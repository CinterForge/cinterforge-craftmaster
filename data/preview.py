"""Foreground PFF or live ZFY preview, with HTTP byte-range support.

The process intentionally remains in the foreground. Closing it (Ctrl-C) closes
its owned HTTP service; it does not leave an orphaned background listener.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import subprocess
import shutil
import base64
import urllib.request
import io
from html import escape
import json
import os
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import socket
import webbrowser
import zipfile
from urllib.parse import parse_qs, quote, unquote, urlsplit


_SERVER_LOG_PAGE = b"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CinterForge CraftMaster - Server Log</title><style>
:root{color-scheme:dark;font-family:system-ui,sans-serif;background:#111c29;color:#edf4fb}*{box-sizing:border-box}
body{margin:0;height:100vh;height:100dvh;display:flex;flex-direction:column}header{background:#172639;border-bottom:1px solid #344c65;padding:14px 18px;display:flex;gap:12px;flex-wrap:wrap;align-items:center}
h1{font-size:1.15rem;margin:0;flex:1 1 220px}select,button{font:inherit;color:inherit;background:#304f71;border:1px solid #6687a9;padding:7px;border-radius:5px}a{color:#9edcff}pre{flex:1;min-height:0;overflow:auto;margin:0;padding:14px 18px;font:13px/1.5 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere}footer{padding:9px 18px;background:#172639;color:#b0c6d7;font-size:.82rem}
</style></head><body><header><h1>CinterForge CraftMaster | Server Log</h1><label>Log <select id="source"><option value="management">CraftMaster</option><option value="java">Java</option><option value="bedrock">Bedrock</option><option value="bedrock-install">Bedrock installation</option><option value="display">Display provider</option></select></label><label><input id="follow" type="checkbox" checked> Live</label><button id="refresh">Refresh</button><a href="/">Report</a></header>
<pre id="output" aria-label="Server log">Loading...</pre><footer id="status" role="status">Connecting...</footer>
<script>(()=>{'use strict';const source=document.getElementById('source'),out=document.getElementById('output'),status=document.getElementById('status'),follow=document.getElementById('follow');let busy=false,sequence=0,pending=false;
async function refresh(){if(busy){pending=true;return;}busy=true;const current=source.value,request=++sequence;try{const r=await fetch('/api/craftmaster/logs?source='+encodeURIComponent(current),{cache:'no-store',signal:AbortSignal.timeout(10000)});if(!r.ok)throw Error('HTTP '+r.status);const j=await r.json();if(request!==sequence||source.value!==current)return;const bottom=out.scrollHeight-out.scrollTop-out.clientHeight<48;const text=j.available?(j.text||'(Log is empty)'):'No log available for this source yet.';if(out.textContent!==text){out.textContent=text;if(bottom&&follow.checked)out.scrollTop=out.scrollHeight;}status.textContent=(j.truncated?'Showing latest 128 KiB. ':'')+'Updated '+new Date().toLocaleTimeString();}catch(e){if(source.value===current)status.textContent='Log unavailable: '+e.message;}finally{busy=false;if(pending){pending=false;void refresh();}}}
source.onchange=()=>{out.textContent='Loading...';void refresh();};document.getElementById('refresh').onclick=()=>void refresh();follow.onchange=()=>{if(follow.checked){out.scrollTop=out.scrollHeight;void refresh();}};void refresh();setInterval(()=>{if(follow.checked&&!busy)void refresh();},2000);})();</script></body></html>"""


class RangeHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def send_head(self):
        self.byte_range = None
        path = Path(self.translate_path(self.path))
        requested = self.headers.get('Range')
        if not requested or not path.is_file():
            return super().send_head()
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', requested)
        if not match or not (match.group(1) or match.group(2)) or (not match.group(1) and path.suffix.lower() != '.mp3'):
            self.send_error(416, 'Unsupported byte range')
            return None
        length = path.stat().st_size
        start = int(match.group(1)) if match.group(1) else max(0, length - int(match.group(2)))
        stop = min(int(match.group(2)) if match.group(1) and match.group(2) else length - 1, length - 1)
        if start >= length or stop < start:
            self.send_response(416)
            self.send_header('Content-Range', f'bytes */{length}')
            self.end_headers()
            return None
        stream = path.open('rb')
        stream.seek(start)
        self.byte_range = (start, stop)
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(str(path)))
        self.send_header('Content-Range', f'bytes {start}-{stop}/{length}')
        self.send_header('Content-Length', str(stop - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.end_headers()
        return stream

    def copyfile(self, source, output):
        if self.byte_range is None:
            return super().copyfile(source, output)
        remaining = self.byte_range[1] - self.byte_range[0] + 1
        while remaining:
            data = source.read(min(1024 * 1024, remaining))
            if not data:
                break
            output.write(data)
            remaining -= len(data)


SOUND_FILES = ('Atlas.mp3', 'Updating.mp3')


def sound_tracks(root: Path) -> list[str]:
    """Expose only the two optional regular world-local MP3s, never links."""
    tracks = []
    for name in SOUND_FILES:
        path = root / 'Sounds' / name
        try:
            if not any(p.is_symlink() for p in (path, *path.parents)) and path.is_file() and path.stat().st_size:
                tracks.append(name)
        except OSError:
            pass
    return tracks


_annotation_lock = threading.RLock()
MAP_ANNOTATION_MAX_REQUEST = 256 * 1024


def map_annotations(folder: Path, edit=None):
    """One world-local annotation document, atomic updates by stable POI key."""
    path = folder / 'MapAnnotations.json'
    if any(p.is_symlink() for p in (folder, *folder.parents, path)) or not folder.is_dir():
        raise ValueError('Unsafe map annotation directory')
    with _annotation_lock:
        data = {}
        if path.exists():
            if not path.is_file() or path.stat().st_size > 1024 * 1024:
                raise ValueError('Invalid map annotations')
            data = json.loads(path.read_text('utf-8'))
            if not isinstance(data, dict):
                raise ValueError('Invalid map annotations')
        if edit is not None:
            if not isinstance(edit, dict) or set(edit) - {'key', 'name', 'color', 'number', 'order', 'hidden', 'bounds'}:
                raise ValueError('Invalid map annotation')
            key = edit.get('key')
            order_key = re.fullmatch(r'place-order:(overworld|nether|end)', key) if isinstance(key, str) else None
            if order_key or key == 'player-order':
                order = edit.get('order')
                pattern = re.compile(r'village:' + order_key.group(1) + r':-?\d{1,10}:-?\d{1,10}' if order_key else r'player:[0-9a-f-]{36}')
                if (set(edit) != {'key', 'order'} or not isinstance(order, list) or len(order) > 4096 or
                        any(not isinstance(k, str) or not pattern.fullmatch(k) for k in order) or
                        len(set(order)) != len(order)):
                    raise ValueError('Invalid place order')
                data[key] = {'order': order}
            else:
                if 'order' in edit:
                    raise ValueError('Invalid place order key')
                if not isinstance(key, str) or not re.fullmatch(r'(?:village:[a-z]+:-?\d+:-?\d+|player:[0-9a-f-]{32,36})', key):
                    raise ValueError('Invalid POI key')
                item = dict(data.get(key, {}))
                if 'name' in edit:
                    if not isinstance(edit['name'], str) or len(edit['name']) > 120 or key.startswith('player:'):
                        raise ValueError('Invalid village name')
                    item['name'] = edit['name']
                if 'color' in edit:
                    if not isinstance(edit['color'], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', edit['color']):
                        raise ValueError('Invalid POI color')
                    item['color'] = edit['color']
                if 'hidden' in edit:
                    if not key.startswith('village:') or type(edit['hidden']) is not bool:
                        raise ValueError('Invalid place visibility')
                    item['hidden'] = edit['hidden']
                if 'bounds' in edit:
                    bounds = edit['bounds']
                    if not key.startswith('village:'):
                        raise ValueError('Invalid village bounds key')
                    if bounds is None:
                        item.pop('bounds', None)
                    else:
                        if (not isinstance(bounds, dict) or set(bounds) != {'minX', 'maxX', 'minZ', 'maxZ'} or
                                any(type(n) is not int or abs(n) > 30000000 for n in bounds.values()) or
                                bounds['minX'] > bounds['maxX'] or bounds['minZ'] > bounds['maxZ']):
                            raise ValueError('Invalid village bounds: use ordered integer block coordinates')
                        item['bounds'] = bounds
                if 'number' in edit:
                    if (not key.startswith('player:') or type(edit['number']) is not int or not 1 <= edit['number'] <= 1000000 or
                            any(k != key and isinstance(v,dict) and v.get('number') == edit['number'] for k,v in data.items())):
                        raise ValueError('Invalid or duplicate player number')
                    item['number'] = edit['number']
                data[key] = item
            raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode('utf-8')
            if len(raw) > 1024 * 1024:
                raise ValueError('Map annotations exceed size limit')
            with tempfile.NamedTemporaryFile(dir=folder, prefix='MapAnnotations-', suffix='.part', delete=False) as stream:
                pending = Path(stream.name)
                stream.write(raw)
            try:
                os.replace(pending, path)
            finally:
                pending.unlink(missing_ok=True)
        return data


_UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
_profile_lock = threading.Lock()


def map_players(folder: Path, *, persist=True):
    path = folder / 'MapPlayers.json'
    if any(p.is_symlink() for p in (path, folder, *folder.parents)) or not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError('Map player inventory unavailable')
    data = json.loads(path.read_text('utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('players'), list):
        raise ValueError('Invalid map player inventory')
    with _annotation_lock:
        edits = map_annotations(folder)
        used = {v['number'] for k,v in edits.items() if k.startswith('player:') and isinstance(v,dict) and type(v.get('number')) is int}
        n = 1
        for player in data['players']:
            if not isinstance(player,dict) or not _UUID.fullmatch(str(player.get('uuid',''))):
                raise ValueError('Invalid map player UUID')
            key = 'player:' + player['uuid']
            number = edits.get(key,{}).get('number')
            if type(number) is not int:
                while n in used: n += 1
                number = n; used.add(n)
                if persist:
                    edits = map_annotations(folder, {'key':key,'number':number})
            player['number'] = number
    return data


@contextmanager
def locked_java_save(source: Path):
    """Hold Java's OS session lock across staging and commit, not just a preflight."""
    lock = source / 'session.lock'
    if lock.is_symlink():
        raise RuntimeError('Unsafe Minecraft session lock')
    # Modern Java saves own this file. An older save may not have one yet.
    with lock.open('a+b') as stream:
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.lockf(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('Quit Minecraft before editing this Java save') from exc
        yield


def edit_map_player(source: Path, folder: Path, binary: Path, edit: dict):
    """Stage native NBT edits and commit only after every record is verified."""
    if (not isinstance(edit, dict) or set(edit) != {'uuid', 'action'} or
            not isinstance(edit['uuid'], str) or not _UUID.fullmatch(edit['uuid']) or
            edit['action'] not in ('delete', 'reset-spawn')):
        raise ValueError('Invalid player operation')
    uuid, action = edit['uuid'], edit['action']
    if folder != source / 'CinterForge' / 'Maps' / source.name:
        raise ValueError('Invalid map source')
    level = source / 'level.dat'
    if (any(p.is_symlink() for p in (level, source, *source.parents, folder, *folder.parents)) or
            not level.is_file() or (source / 'db').is_dir()):
        raise ValueError('Local Java save required')
    with _annotation_lock, locked_java_save(source):
        inventory = map_players(folder)
        if uuid not in {p['uuid'] for p in inventory['players']}:
            raise ValueError('Player not found in map inventory')
        files = []
        for name in ('playerdata','players','players/data','stats','advancements','players/stats','players/advancements'):
            directory = source / name
            if any(p.is_symlink() for p in (directory,directory.parent)):
                raise ValueError('Unsafe player directory')
            if not directory.is_dir():
                continue
            data = name in ('playerdata','players','players/data')
            if action == 'reset-spawn' and not data:
                continue
            # Mirror the existing native scanner, including compact legacy UUIDs.
            for file in directory.iterdir():
                if file.stem.lower().replace('-','') != uuid.replace('-',''):
                    continue
                if file.suffix not in (('.dat','.dat_old') if data else ('.json',)):
                    continue
                if file.is_symlink() or not file.is_file():
                    raise ValueError('Unsafe player record')
                # A .dat_old is removed on deletion; on reset keep its original
                # backup without treating it as an active player record.
                if action == 'reset-spawn' and file.suffix != '.dat':
                    continue
                files.append(file)
        diagnostics = source / 'CinterForge' / 'Diagnostics'
        if diagnostics.is_symlink(): raise ValueError('Unsafe player backup folder')
        diagnostics.mkdir(exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix='PlayerEdit-',dir=diagnostics))
        originals = backup / 'Originals'; originals.mkdir()
        staged = backup / 'Staged'; staged.mkdir()
        plan = []
        def stage(file, embedded=False):
            relative=file.relative_to(source)
            destination=staged/relative
            destination.parent.mkdir(parents=True,exist_ok=True)
            if action=='delete' and not embedded:
                plan.append((file,None));return
            if file.stat().st_size>16*1024*1024:
                raise ValueError('Player NBT exceeds size limit')
            result=subprocess.run([str(binary),'stage-player-edit',str(level),str(file),str(destination),uuid,action],capture_output=True,text=True,timeout=60)
            if embedded and result.returncode==3: return
            if result.returncode or not destination.is_file():
                raise RuntimeError(result.stderr.strip()[-400:] or 'Native player edit failed')
            plan.append((file,destination))
        committed=[]
        map_file=folder/'MapPlayers.json'
        try:
            for file in files: stage(file)
            stage(level,True)
            if not plan: raise ValueError('No matching active player record')
            for file,_ in plan:
                dest=originals/file.relative_to(source);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,dest)
            shutil.copy2(map_file,backup/'MapPlayers.json')
            for file,replacement in plan:
                if replacement is None: file.unlink()
                else: os.replace(replacement,file)
                committed.append(file)
            result=subprocess.run([str(binary),'refresh-map-players',str(source),str(map_file)],capture_output=True,text=True,timeout=60)
            if result.returncode: raise RuntimeError('Could not refresh native player inventory')
            players=map_players(folder)
            if action=='delete' and any(p['uuid']==uuid for p in players['players']):
                raise RuntimeError('Player still present after deletion')
            return players
        except Exception:
            # Restore all changed files, including the inventory, from the
            # transaction's recoverable copies. Never remove the backup.
            for file in reversed(committed):
                saved=originals/file.relative_to(source)
                temp=staged/file.relative_to(source);temp.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(saved,temp);os.replace(temp,file)
            if (backup/'MapPlayers.json').is_file():
                temp=staged/'MapPlayers.json';shutil.copy2(backup/'MapPlayers.json',temp);os.replace(temp,map_file)
            raise

def _profile_directory(folder: Path, uuid: str, *, create=True) -> Path:
    if not _UUID.fullmatch(uuid) or any(p.is_symlink() for p in (folder,*folder.parents)) or not folder.is_dir():
        raise ValueError('Invalid player profile path')
    # An arbitrary UUID cannot be used to make the host perform remote requests.
    if not any(p['uuid'] == uuid for p in map_players(folder, persist=create)['players']):
        raise ValueError('Unknown world player')
    directory = folder / 'Profiles'
    if directory.is_symlink(): raise ValueError('Linked profile directory')
    if create:
        directory.mkdir(exist_ok=True)
    return directory


def _atomic_profile_file(path: Path, raw: bytes):
    if path.is_symlink(): raise ValueError('Linked profile file')
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='Profile-', suffix='.part', delete=False) as stream:
        pending = Path(stream.name); stream.write(raw)
    try: os.replace(pending, path)
    finally: pending.unlink(missing_ok=True)


def map_profile(folder: Path, uuid: str) -> dict:
    """Resolve only a recorded player's real Mojang profile. Network failure is not identity evidence."""
    directory = _profile_directory(folder, uuid)
    cache, skin = directory / (uuid + '.json'), directory / (uuid + '.png')
    if cache.is_symlink() or skin.is_symlink(): raise ValueError('Linked player profile')
    with _profile_lock:
        if cache.is_file() and cache.stat().st_size <= 4096:
            record = json.loads(cache.read_text('utf-8'))
            if isinstance(record,dict) and time.time() - cache.stat().st_mtime < (86400 if record.get('name') else 900):
                return {'name':record.get('name'), 'skin':'Profiles/'+uuid+'.png' if record.get('skin') and skin.is_file() else None}
        result = {'name':None,'skin':False}
        try:
            # Only the fixed public session server and a validated official texture hash.
            # No user-controlled URLs, private credentials or host paths are transmitted.
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self,*args,**kwargs): return None
            opener = urllib.request.build_opener(NoRedirect())
            def get(url,limit):
                with opener.open(urllib.request.Request(url,headers={'User-Agent':'CinterForgeCraftMaster'}),timeout=5) as response:
                    raw=response.read(limit+1)
                    if len(raw)>limit: raise ValueError('Oversized public profile response')
                    return raw
            doc=json.loads(get('https://sessionserver.mojang.com/session/minecraft/profile/'+uuid.replace('-',''),65536))
            if doc.get('id','').lower()!=uuid.replace('-','') or not re.fullmatch(r'[A-Za-z0-9_]{1,32}',str(doc.get('name',''))):
                raise ValueError('Profile identity mismatch')
            result['name']=doc['name']
            for prop in doc.get('properties',[]):
                if prop.get('name')!='textures': continue
                texture=json.loads(base64.b64decode(prop['value'],validate=True))
                if texture.get('profileId','').lower()!=uuid.replace('-',''): continue
                url=texture.get('textures',{}).get('SKIN',{}).get('url','')
                match=re.fullmatch(r'https?://textures\.minecraft\.net/texture/([0-9a-f]{32,64})',url)
                if not match: continue
                raw=get('https://textures.minecraft.net/texture/'+match.group(1),512*1024)
                if not raw.startswith(b'\x89PNG\r\n\x1a\n') or len(raw)<33: raise ValueError('Invalid profile skin PNG')
                _atomic_profile_file(skin,raw);result['skin']=True;break
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        _atomic_profile_file(cache,json.dumps(result).encode('utf-8'))
        return {'name':result['name'],'skin':'Profiles/'+uuid+'.png' if result['skin'] else None}


def map_profile_skin(folder: Path, uuid: str, *, create=True) -> bytes:
    directory = _profile_directory(folder,uuid,create=create)
    path=directory/(uuid+'.png')
    if path.is_symlink() or not path.is_file() or path.stat().st_size>512*1024: raise ValueError('Player skin unavailable')
    return path.read_bytes()


class TestPreview:
    """One owned listener: local authoring or read-only hosted Atlas.

    No separate renderer: the waiting shell embeds the native live map and then
    navigates to the native final HTML. Only the selected world's map assets
    and completed deliverables can be served; no Java or working LevelDB files.
    Hosted reports register other discovered worlds under scoped Atlas URLs.
    """
    def __init__(self, root: Path, world: str, export: str, *, browser: bool = True, hosted=False, port=0, hosted_name=None, hosted_edition='bedrock', hosted_catalog=None, management=None):
        self.management = management
        self.root = root.resolve()
        self.world = world
        self.export = export
        self.browser = browser
        self.hosted = hosted
        self.hosted_name = hosted_name if hosted_name is not None else export
        self.hosted_edition = hosted_edition
        # Hosted reports and management are reachable from other hosts.
        self.bind_address = '0.0.0.0' if hosted else '127.0.0.1'
        self.port = port
        self.phase = 'waiting'
        self.started_ns = time.time_ns()
        self.server = None
        self.thread = None
        self.maps = self.root / 'Maps' / world
        self.catalog = {}
        self.live_conversions = {}
        self.catalog_errors = {}
        self.current_icon = None
        if hosted_catalog is not None:
            self.register_hosted_worlds(hosted_catalog)

    def state(self) -> dict:
        if self.phase == 'complete':
            return {'phase': 'complete', 'url': '/Worlds/' + quote(self.export, safe='') + '/' + quote(self.export + '.htm', safe='')}
        if self.phase == 'failed':
            return {'phase': 'failed'}
        manifest = self.maps / 'LiveMap.json'
        try:
            # A previous conversion is not readiness for the current run.
            if manifest.stat().st_mtime_ns < self.started_ns:
                return {'phase': 'waiting'}
            run = json.loads(manifest.read_text('utf-8'))
            for row in run.get('dimensions', []):
                dim = row.get('name')
                if dim not in ('Overworld', 'Nether', 'End') or row.get('state') == 'waiting':
                    continue
                folder = self.maps / dim
                if ((folder / 'Live Map.htm').is_file() and
                        (folder / 'LiveMap.status').read_text('utf-8').strip() in ('rendering', 'complete')):
                    return {'phase': 'live', 'url': '/Maps/' + quote(self.world, safe='') + '/' + dim + '/Live%20Map.htm?refresh=5'}
        except (OSError, ValueError, TypeError):
            pass
        return {'phase': 'waiting'}

    def allowed(self, url: str) -> bool:
        raw = unquote(urlsplit(url).path)
        if '\\' in raw or not raw.startswith('/'):
            return False
        parts = raw[1:].split('/')
        if any(p in ('', '.', '..') or p.startswith('.') for p in parts):
            return False
        if len(parts) == 2 and parts[0] == 'Sounds':
            return parts[1] in sound_tracks(self.root)
        if parts[:2] == ['Maps', self.world]:
            tail = parts[2:]
            if tail in (['LiveMap.json'], ['MapPlayers.json'], ['MapAnnotations.json']):
                allowed = True
            elif len(tail) >= 2 and tail[0] in ('Overworld', 'Nether', 'End'):
                asset = tail[1:]
                allowed = ((len(asset) == 1 and asset[0] in ('Live Map.htm', 'LiveMap.status', 'LiveMap POIs.json', 'zoomify-viewer.min.js', 'CinterForgeAtlas.js', 'TownNames.json', self.world + ' POIs.json')) or
                           asset == [self.world + ' Zoomify', 'ImageProperties.xml'] or
                           (len(asset) == 4 and asset[:3] == [self.world + ' Zoomify', 'Layers', 'DepthY'] and
                            re.fullmatch(r'r\.-?\d+\.-?\d+\.bin', asset[3])) or
                           (len(asset) == 3 and asset[0] == self.world + ' Zoomify' and
                            re.fullmatch(r'TileGroup\d+', asset[1]) and re.fullmatch(r'\d+-\d+-\d+\.png', asset[2])))
            else:
                allowed = False
        elif parts[:2] == ['Worlds', self.export] and len(parts) == 3:
            allowed = self.phase == 'complete' and parts[2] in (
                {'zoomify-viewer.min.js', 'CinterForgeAtlas.js', 'TownNames.json', self.export + '.htm', self.export + '.mcworld'} |
                {self.export + suffix + ext for suffix in ('', ' Nether', ' End') for ext in ('.pff', '.png')})
        else:
            allowed = False
        if not allowed:
            return False
        return not any(self.root.joinpath(*parts[:i]).is_symlink() for i in range(1, len(parts)+1))

    def hosted_report_asset(self, name: str) -> bytes:
        # Only fixed, staged report resources, never a caller-supplied path.
        report = Path(__file__).resolve().parent / 'BedrockReport'
        asset = report / name
        if not asset.is_file() or any(p.is_symlink() for p in (asset, *asset.parents)):
            raise OSError('Missing staged Bedrock report asset: ' + name)
        return asset.read_bytes()

    def hosted_report(self) -> bytes:
        # Actual desktop report; management controls enabled for the service.
        html = self.hosted_report_asset('views/BedrockReport.html').replace(
            b'<html lang="en">', b'<html lang="en" data-hosted data-management>' if self.management else b'<html lang="en" data-hosted>', 1)
        if self.management:
            link = b'<a id="server-log-link" class="download" style="display:block;text-align:center;margin-top:12px" href="/server-log/" target="_blank" rel="noopener noreferrer">Server Log &#8599;</a>'
            # Controller supplies the link even when reusing the verified Stage.
            marker = next((m for m in (b'<!-- management-log -->', b'<!-- host-resources -->', b'</body>') if m in html), b'</body>')
            html = html.replace(marker, link + marker, 1)
        return html

    def hosted_thumbnail(self) -> str | None:
        export = quote(self.export, safe='')
        image_url = '/Worlds/' + export + '/' + quote(self.export + '.png', safe='')
        thumbnail = self.root / 'Worlds' / self.export / (self.export + '.png')
        if self.phase == 'complete' and self.allowed(image_url) and thumbnail.is_file():
            return image_url
        return None

    @staticmethod
    def safe_file(path: Path) -> bool:
        return path.is_file() and not any(p.is_symlink() for p in (path, *path.parents))

    @staticmethod
    def safe_component(value):
        return (isinstance(value, str) and bool(value) and not value.startswith('.') and
                '/' not in value and '\\' not in value and not any(ord(c) < 32 for c in value))

    def completed_atlas(self):
        return all(self.safe_file(self.root / 'Worlds' / self.export / (self.export + suffix))
                   for suffix in ('.htm', '.pff'))

    def register_hosted_worlds(self, catalog):
        """Keep private paths in the server; expose only opaque IDs and public fields."""
        self.catalog_errors = catalog.get('errors', {})
        for record in catalog['worlds']:
            key, edition = record['id'], record['edition']
            if not re.fullmatch(r'[0-9a-f]{24}', key) or edition not in ('java', 'bedrock') or key in self.catalog:
                raise ValueError('Invalid hosted world inventory identity')
            path = Path(record['path'])
            if not path.is_absolute() or not self.safe_file(path / 'level.dat'):
                continue
            candidates = ('icon.png',) if edition == 'java' else ('world_icon.jpeg', 'world_icon.jpg', 'world_icon.png')
            icon = next((path / name for name in candidates if self.safe_file(path / name)
                         and (path / name).stat().st_size <= 4 * 1024 * 1024), None)
            if record['current']:
                self.current_icon = icon
                continue
            atlas = None
            root = path / 'CinterForge'
            export = record['export']
            if (edition == 'java' and self.safe_component(path.name) and self.safe_component(export)
                    and root.is_dir() and not any(p.is_symlink() for p in (root, *root.parents))):
                candidate = TestPreview(root, path.name, export, browser=False, hosted=True)
                if candidate.completed_atlas():
                    candidate.phase = 'complete'
                    atlas = candidate
            self.catalog[key] = {'name': record['name'], 'edition': edition, 'icon': icon, 'atlas': atlas}

    def replace_management_catalog(self, catalog):
        snapshot = TestPreview(self.root, self.world, self.export, browser=False, hosted=True,
                               hosted_catalog=catalog)
        self.catalog = snapshot.catalog
        self.catalog_errors = snapshot.catalog_errors

    def begin_live_conversion(self, row):
        path = Path(row['path'])
        root = path / 'CinterForge'
        if (row['edition'] != 'java' or not self.safe_component(path.name) or
                not self.safe_component(row['export']) or not self.safe_file(path / 'level.dat') or
                any(p.is_symlink() for p in (root, *root.parents))):
            raise ValueError('Unsafe live conversion source')
        candidate = TestPreview(root, path.name, row['export'], browser=False, hosted=True)
        self.live_conversions[row['id']] = candidate
        return candidate

    def private_host_allowed(self, handler):
        if not self.management or self.bind_address != '127.0.0.1':
            return True
        hosts = handler.headers.get_all('Host', [])
        return len(hosts) == 1 and hosts[0].lower() in (
            f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

    def management_authorized(self, handler, *, write=False):
        # Management is available on LAN and through the deployment proxy.
        # Deployment access control is external; this is not authentication.
        if not self.management or not self.private_host_allowed(handler):
            return False
        if not write:
            return True
        # Preserve same-origin browser writes, including TLS termination at
        # a proxy which preserves the public Host header.
        hosts = handler.headers.get_all('Host', [])
        origins = handler.headers.get_all('Origin', [])
        return (len(hosts) == 1 and len(origins) == 1 and
                origins[0].lower() in ('http://' + hosts[0].lower(),
                                       'https://' + hosts[0].lower()))

    def hosted_inventory(self) -> dict:
        row = {'id': 'hosted', 'command_name': self.hosted_name, 'name': self.hosted_name,
               'edition': self.hosted_edition, 'current': True,
               'thumbnail': self.hosted_thumbnail() is not None or self.current_icon is not None,
               'atlas_ready': self.phase == 'complete', 'downloadable': False,
               'atlas_url': '/' + quote(self.export, safe='') if self.phase == 'complete' else None}
        rows = [] if self.management else [row]
        selected = self.management.inventory() if self.management else {}
        for key, entry in self.catalog.items():
            atlas = entry['atlas']
            rows.append({'id': key, 'command_name': entry['name'], 'name': entry['name'],
                         'edition': entry['edition'], 'current': key == selected.get('selected'), 'downloadable': False,
                         'thumbnail': entry['icon'] is not None or bool(atlas and atlas.hosted_thumbnail()),
                         'atlas_ready': atlas is not None,
                         'atlas_url': '/atlas/' + key + atlas.state()['url'] if atlas else None})
        rows.sort(key=lambda row: (row['command_name'].casefold(), row['id']))
        return {'worlds': [r for r in rows if r['edition'] == 'bedrock'],
                'java_worlds': [r for r in rows if r['edition'] == 'java'],
                'current_world': self.hosted_name, 'current_pack': 'Not reported',
                'running': True, 'java_error': self.catalog_errors.get('java'),
                'bedrock_error': self.catalog_errors.get('bedrock'), **selected}

    def hosted_host_allowed(self, header: str, local_address: str) -> bool:
        # Use the accepted socket's actual local IPv4 address, not a DNS lookup
        # of an untrusted Host header. Permit this machine's local names too.
        hostname = socket.gethostname().rstrip('.').lower()
        short = hostname.split('.')[0]
        names = {local_address, 'localhost', '127.0.0.1', hostname, short, short + '.local'}
        return header.lower() in {f'{name}:{self.server.server_port}' for name in names if name}

    def __enter__(self):
        listener = self
        class Handler(RangeHandler):
            def log_message(self, *args):
                # Tile polling must not drown out the native conversion log.
                pass

            def do_POST(self):
                owner = listener
                if owner.hosted:
                    if not owner.management:
                        self.send_error(405, 'Hosted Atlas is read-only'); return
                    if not owner.management_authorized(self, write=True):
                        self.send_error(403, 'Cross-origin management request'); return
                    try:
                        n = int(self.headers.get('Content-Length', '0'))
                        if not 1 <= n <= MAP_ANNOTATION_MAX_REQUEST or self.headers.get_content_type() != 'application/json':
                            raise ValueError('Invalid management request length or type')
                        payload = json.loads(self.rfile.read(n))
                        match = re.fullmatch(r'/api/craftmaster/manage/([a-z]+(?:-[a-z]+)*)', self.path)
                        atlas = re.fullmatch(r'/atlas/([0-9a-f]{24})/Maps/([^/]+)/(MapAnnotations.json|MapPlayers.json)', self.path)
                        if match:
                            result = owner.management.action(match.group(1), payload)
                        elif atlas:
                            entry = owner.catalog.get(atlas.group(1), {})
                            viewer = entry.get('atlas')
                            if not viewer or unquote(atlas.group(2)) != viewer.world:
                                raise ValueError('Unknown Atlas context')
                            result = owner.management.atlas_edit(atlas.group(1), atlas.group(3), payload)
                        else:
                            self.send_error(404); return
                        body = json.dumps(result).encode('utf-8'); status = 200
                    except (ValueError, OSError, RuntimeError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
                        print('[CRAFTMASTER] Management request failed: ' + str(exc), flush=True)
                        body = json.dumps({'error': str(exc)}).encode('utf-8'); status = 409
                    self.send_response(status); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
                    return
                target = '/Maps/' + quote(owner.world, safe='') + '/MapAnnotations.json'
                if self.path != target or self.headers.get('Origin') != 'http://' + self.headers.get('Host', ''):
                    self.send_error(403); return
                try:
                    n = int(self.headers.get('Content-Length', '0'))
                    if not 1 <= n <= MAP_ANNOTATION_MAX_REQUEST: raise ValueError('Invalid annotation length')
                    data = map_annotations(owner.maps, json.loads(self.rfile.read(n)))
                    body = json.dumps(data).encode('utf-8')
                    self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
                except (ValueError, OSError, TypeError):
                    self.send_error(400, 'Invalid annotation')

            def send_head(self):
                self.byte_range = None
                owner = listener
                self.directory = str(owner.root)
                path = urlsplit(self.path).path
                if not owner.private_host_allowed(self):
                    self.send_error(403, 'Private deployment management requires a loopback Host'); return None
                if path in ('/server-log/', '/api/craftmaster/logs'):
                    if not owner.management_authorized(self):
                        self.send_error(404); return None
                    if path == '/server-log/':
                        body = _SERVER_LOG_PAGE; ctype = 'text/html; charset=utf-8'
                    else:
                        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                        source = query.get('source', [''])[0]
                        if query != {'source': [source]}:
                            self.send_error(400, 'Select one log source'); return None
                        try:
                            body = json.dumps(owner.management.server_logs(source)).encode('utf-8')
                        except ValueError:
                            self.send_error(400, 'Unknown log source'); return None
                        ctype = 'application/json; charset=utf-8'
                    self.send_response(200); self.send_header('Content-Type', ctype)
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                if owner.management and path == '/api/craftmaster/resources':
                    body = json.dumps(owner.management.resources.snapshot()).encode('utf-8')
                    self.send_response(200); self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                live_scope = None
                scoped_key = None
                if owner.management and path.startswith('/published/') and (os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') or owner.bind_address == '127.0.0.1'):
                    # A deployment's independent read-only Atlas snapshot lives in the
                    # selected save, not in the application or a public writable directory.
                    parts = unquote(path).split('/')
                    if len(parts) < 5 or parts[3] != 'Output' or any(not owner.safe_component(part) for part in parts[2:]):
                        self.send_error(404); return None
                    rows = [row for row in owner.management.rows.values() if row['edition'] == 'java' and Path(row['path']).name == parts[2]]
                    if len(rows) != 1:
                        self.send_error(404); return None
                    snapshot = Path(rows[0]['path']) / 'CinterForge/HostedAtlas'
                    relative = '/'.join(parts[4:]); file = snapshot.joinpath(*parts[4:])
                    try:
                        manifest = snapshot / 'AtlasManifest.json'
                        if not owner.safe_file(manifest) or not owner.safe_file(file): raise ValueError('Missing Atlas asset')
                        if relative not in json.loads(manifest.read_text('utf-8'))['files']: raise ValueError('Unlisted Atlas asset')
                    except (OSError, ValueError, KeyError, TypeError):
                        self.send_error(404); return None
                    self.directory = str(snapshot)
                    self.path = '/' + quote(relative, safe='/')
                    return super().send_head()
                if owner.hosted:
                    # Preserve the existing host check for direct read-only shares.
                    # Management also accepts deployer/public hostnames.
                    if not owner.management and not owner.hosted_host_allowed(self.headers.get('Host', ''), self.connection.getsockname()[0]):
                        self.send_error(403); return None
                    if unquote(path) == '/' + owner.export and owner.phase == 'complete':
                        self.send_response(302)
                        self.send_header('Location', owner.state()['url'])
                        self.send_header('Content-Length', '0'); self.end_headers(); return None
                    report_assets = {
                        '/css/card-frames.css': ('css/card-frames.css', 'text/css; charset=utf-8'),
                        '/cards/WorldCard.png': ('cards/WorldCard.png', 'image/png'),
                        '/client/minecraft/CinterForgeBedrockReport.js': ('client/minecraft/CinterForgeBedrockReport.js', 'text/javascript; charset=utf-8'),
                    }
                    if path in ('/', '/bedrock-report/index.html', '/api/bedrock/report') or path in report_assets:
                        try:
                            if path == '/api/bedrock/report':
                                report = owner.hosted_inventory()
                                if owner.management: report['authorized'] = owner.management_authorized(self)
                                body = json.dumps(report).encode('utf-8'); ctype = 'application/json'
                            elif path in report_assets:
                                asset, ctype = report_assets[path]; body = owner.hosted_report_asset(asset)
                            else:
                                body = owner.hosted_report(); ctype = 'text/html; charset=utf-8'
                        except OSError:
                            self.send_error(404, 'Bedrock report resource unavailable'); return None
                        self.send_response(200); self.send_header('Content-Type', ctype)
                        self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                    if owner.management and path.startswith('/packs/'):
                        try:
                            body, ctype = owner.management.gallery(unquote(path[len('/packs/'):]))
                        except (OSError, ValueError, RuntimeError):
                            self.send_error(404, 'Pack gallery resource unavailable'); return None
                        self.send_response(200); self.send_header('Content-Type', ctype)
                        self.send_header('X-Content-Type-Options', 'nosniff')
                        self.send_header('Access-Control-Allow-Origin', 'null')
                        if ctype.startswith('text/html'):
                            self.send_header('Content-Security-Policy', "sandbox allow-scripts; form-action 'none'; base-uri 'none'")
                        self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                    if path == '/api/bedrock/world/icon':
                        query = parse_qs(urlsplit(self.path).query)
                        key = query.get('id', [''])[0]
                        if query != {'id': [key]} or (key not in owner.catalog and (key != 'hosted' or owner.management)):
                            self.send_error(404); return None
                        entry = owner.catalog.get(key, {})
                        atlas = owner if key == 'hosted' else entry.get('atlas')
                        thumbnail = atlas.hosted_thumbnail() if atlas else None
                        icon = owner.current_icon if key == 'hosted' else entry.get('icon')
                        # Every Java world with a completed Atlas uses its latest
                        # generated map thumbnail; save icons are a fallback only.
                        if icon is not None and not thumbnail and owner.safe_file(icon):
                            try:
                                if icon.stat().st_size > 4 * 1024 * 1024:
                                    raise OSError('Oversized world icon')
                                body = icon.read_bytes()
                            except OSError:
                                self.send_error(404); return None
                            self.send_response(200); self.send_header('Content-Type', 'image/png' if icon.suffix == '.png' else 'image/jpeg')
                            self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                        if thumbnail is None:
                            self.send_error(404); return None
                        self.send_response(302)
                        self.send_header('Location', thumbnail if key == 'hosted' else '/atlas/' + key + thumbnail)
                        self.send_header('Content-Length', '0'); self.end_headers(); return None
                    if listener.management and path.startswith('/atlas/'):
                        live_match = re.fullmatch(r'/atlas/([0-9a-f]{24})/live(/(?:test-state|Maps/.+|Sounds/.+)?)', path)
                        if live_match:
                            key, path = live_match.groups()
                            scoped_key = key
                            atlas = listener.live_conversions.get(key)
                            if atlas is None or any(p.is_symlink() for p in (atlas.root, *atlas.root.parents)):
                                self.send_error(404); return None
                            live_scope = '/atlas/' + key + '/live'
                            owner = atlas
                            self.directory = str(owner.root)
                            query = urlsplit(self.path).query
                            self.path = path + ('?' + query if query else '')
                            if path == '/test-state':
                                state = owner.state()
                                if 'url' in state:
                                    prefix = '/atlas/' + key if state['phase'] == 'complete' else live_scope
                                    state['url'] = prefix + state['url']
                                body = json.dumps(state).encode('utf-8')
                                self.send_response(200); self.send_header('Content-Type', 'application/json')
                                self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                    if live_scope is None and path.startswith('/atlas/'):
                        match = re.fullmatch(r'/atlas/([0-9a-f]{24})(/(?:Worlds|Maps|Sounds)/.+)', path)
                        entry = owner.catalog.get(match.group(1)) if match else None
                        atlas = entry.get('atlas') if entry else None
                        if atlas is None or any(p.is_symlink() for p in (atlas.root, *atlas.root.parents)):
                            self.send_error(404); return None
                        # Preserve the native relative URL layout, with a distinct
                        # root for each save. Never change listener-wide state.
                        owner = atlas
                        scoped_key = match.group(1)
                        self.directory = str(owner.root)
                        path = match.group(2)
                        query = urlsplit(self.path).query
                        self.path = path + ('?' + query if query else '')
                    if unquote(path) == '/Maps/' + owner.world + '/MapCapabilities.json':
                        body = b'{"editable":true}' if live_scope is None and listener.management_authorized(self) and owner is not listener else b'{"editable":false}'
                        self.send_response(200); self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                    if live_scope is None and owner.phase != 'complete':
                        self.send_error(404, 'Atlas not available'); return None
                # Use the current authored UI/renderer pair with existing maps,
                # without requiring a conversion just to update their interface.
                viewer_asset = path.rsplit('/', 1)[-1]
                if viewer_asset in ('CinterForgeAtlas.js', 'zoomify-viewer.min.js') and owner.allowed(path):
                    body = (Path(__file__).resolve().parent / viewer_asset).read_bytes()
                    self.send_response(200); self.send_header('Content-Type', 'text/javascript; charset=utf-8')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                if path == '/Sounds/Tracks.json':
                    active = listener.live_conversions.get(scoped_key) if scoped_key else owner
                    updating = bool(active and active.phase not in ('complete', 'failed'))
                    body = json.dumps({'tracks': sound_tracks(owner.root), 'updating': updating}).encode('utf-8')
                    self.send_response(200); self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                if path.startswith('/Sounds/'):
                    if not owner.allowed(path):
                        self.send_error(404); return None
                    return super().send_head()
                if path == '/':
                    body = b'''<!doctype html><html><head><meta charset="utf-8"><title>CraftMaster Test Preview</title>
<style>html,body{margin:0;height:100%;background:#101927;color:white;font:16px system-ui}iframe{width:100%;height:100%;border:0}p{padding:20px}</style></head>
<body><p id="status">Preparing live map... the conversion will appear here.</p><iframe id="map" hidden title="CraftMaster live map"></iframe>
<script>const frame=document.querySelector('#map'),status=document.querySelector('#status');let loaded=false,busy=false;async function poll(){if(busy)return;busy=true;try{const r=await fetch('test-state',{cache:'no-store'}),s=await r.json();if(s.phase==='live'&&!loaded){loaded=true;frame.src=s.url;frame.hidden=false;status.hidden=true;}if(s.phase==='complete'){let dim='';try{const path=frame.contentWindow.location.pathname;dim=path.includes('/Nether/')?'nether':path.includes('/End/')?'end':'';}catch(_){}location.replace(s.url+(dim?'?dimension='+dim:''));}if(s.phase==='failed'){status.hidden=false;status.textContent='Conversion failed; see the Test console.';frame.hidden=true;}}catch(e){if(!loaded)status.textContent='Waiting for the CraftMaster test preview server...';}finally{busy=false;}}setInterval(poll,1000);poll();</script></body></html>'''
                    ctype = 'text/html; charset=utf-8'
                elif unquote(path) == '/Maps/' + owner.world + '/MapPlayers.json':
                    try: body=json.dumps(map_players(owner.maps, persist=not owner.hosted)).encode('utf-8')
                    except (OSError,ValueError,TypeError): self.send_error(404);return None
                    ctype='application/json'
                elif unquote(path).startswith('/Maps/' + owner.world + '/Profiles/'):
                    name=unquote(path).rsplit('/',1)[-1]
                    try:
                        if owner.hosted and name.endswith('.json'):
                            # GET must not write a cache or fetch remote profiles.
                            directory = _profile_directory(owner.maps, name[:-5], create=False)
                            profile = directory / name
                            if profile.is_symlink() or not profile.is_file() or profile.stat().st_size > 4096:
                                raise ValueError('Profile unavailable')
                            record = json.loads(profile.read_text('utf-8'))
                            skin = directory / (name[:-5] + '.png')
                            body = json.dumps({'name': record.get('name'), 'skin': 'Profiles/'+skin.name if record.get('skin') and skin.is_file() and not skin.is_symlink() else None}).encode('utf-8'); ctype='application/json'
                        elif name.endswith('.json'):
                            body=json.dumps(map_profile(owner.maps,name[:-5])).encode('utf-8');ctype='application/json'
                        elif name.endswith('.png'):
                            body=map_profile_skin(owner.maps,name[:-4],create=not owner.hosted);ctype='image/png'
                        else: raise ValueError('Unknown profile asset')
                    except (OSError,ValueError,TypeError): self.send_error(404);return None
                elif unquote(path) == '/Maps/' + owner.world + '/MapAnnotations.json':
                    try:
                        body = json.dumps(map_annotations(owner.maps)).encode('utf-8')
                    except (OSError, ValueError):
                        self.send_error(404); return None
                    ctype = 'application/json'
                elif path == '/test-state':
                    body = json.dumps(owner.state()).encode('utf-8')
                    ctype = 'application/json'
                else:
                    if not owner.allowed(self.path) or (owner.hosted and not Path(self.translate_path(self.path)).is_file()):
                        self.send_error(404)
                        return None
                    return super().send_head()
                self.send_response(200)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                return io.BytesIO(body)

        self.server = ThreadingHTTPServer((self.bind_address, self.port), partial(Handler, directory=str(self.root)))
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.25}, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/'
        print('[CRAFTMASTER PREVIEW] ' + self.url, flush=True)
        if self.browser:
            try:
                if not webbrowser.open(self.url):
                    print('[CRAFTMASTER PREVIEW] Open the URL above in your browser.', flush=True)
            except webbrowser.Error:
                print('[CRAFTMASTER PREVIEW] Open the URL above in your browser.', flush=True)
        return self

    def __exit__(self, kind, error, traceback):
        if kind is not None:
            self.phase = 'failed'
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.thread:
            self.thread.join(timeout=5)

    def complete(self):
        self.phase = 'complete'
        print('[CRAFTMASTER PREVIEW] Final map: ' + self.url.rstrip('/') + self.state()['url'], flush=True)


def serve_worlds_report(discover, *, browser=True):
    """Foreground read-only localhost report using the owner's actual native scan."""
    from html import escape
    from http.server import BaseHTTPRequestHandler
    class ReportHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ('/', '/index.html'):
                self.send_error(404)
                return
            try:
                worlds = discover()
                rows = []
                for world in worlds:
                    title = escape(world['name'])
                    dimensions = escape(', '.join(world.get('dimensions', {})))
                    rows.append(f'<tr><td>{title}</td><td>{dimensions}</td></tr>')
                body = ('<!doctype html><html lang="en"><meta charset="utf-8">'
                        '<meta name="viewport" content="width=device-width,initial-scale=1">'
                        '<title>CinterForge CraftMaster — Worlds</title><style>'
                        'body{font:16px system-ui;max-width:900px;margin:3rem auto;padding:0 1rem;}'
                        'table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:12px;border-bottom:1px solid #aaa}'
                        '</style><h1>CinterForge CraftMaster</h1><h2>Local Java worlds</h2>'
                        '<p>Reload to refresh. Use Cinter convert or Cinter start java in the console.</p>'
                        '<table><thead><tr><th>World</th><th>Dimensions</th></tr></thead><tbody>'
                        + (''.join(rows) or '<tr><td colspan="2">No local saves found</td></tr>') + '</tbody></table></html>').encode('utf-8')
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                self.send_error(500, 'World scan failed')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    with ThreadingHTTPServer(('127.0.0.1', 0), ReportHandler) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print('[CRAFTMASTER] Worlds report: ' + url + ' (Ctrl-C to close)', flush=True)
        if browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=.25)
        except KeyboardInterrupt:
            pass


def serve(folder: Path, *, browser: bool = True,
          live: bool = False, refresh_seconds: int = 5) -> None:
    folder = folder.resolve(strict=True)
    if not folder.is_dir():
        raise ValueError(f'Map folder is not a directory: {folder}')
    if live:
        if not (1 <= refresh_seconds <= 300):
            raise ValueError('Refresh interval must be 1 through 300 seconds')
        if not (folder / 'Live Map.htm').is_file() or not (folder / 'LiveMap.status').is_file() or not list(folder.glob('*/ImageProperties.xml')):
            raise ValueError(f'Live Zoomify tiles are not initialized under {folder}')
        target = 'Maps/' + folder.parent.name + '/' + folder.name + '/Live Map.htm'
        owner = TestPreview(folder.parent.parent.parent, folder.parent.name, '')
        folder = owner.root
        class LiveHandler(RangeHandler):
            def log_message(self, *args):
                pass
            def send_head(self):
                if urlsplit(self.path).path == '/Sounds/Tracks.json':
                    body = json.dumps({'tracks': sound_tracks(owner.root), 'updating': None}).encode('utf-8')
                    self.send_response(200); self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                if not owner.allowed(self.path):
                    self.send_error(404)
                    return None
                viewer_asset = urlsplit(self.path).path.rsplit('/', 1)[-1]
                if viewer_asset in ('CinterForgeAtlas.js', 'zoomify-viewer.min.js'):
                    body = (Path(__file__).resolve().parent / viewer_asset).read_bytes()
                    self.send_response(200); self.send_header('Content-Type', 'text/javascript; charset=utf-8')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                return super().send_head()
    else:
        name = folder.name
        if not (folder / (name + '.htm')).is_file() or not (folder / (name + '.pff')).is_file():
            raise ValueError(f'Completed HTML/PFF map missing under {folder}')
        target = name + '.htm'
        root=folder.parent.parent
        maps=root/'Maps'
        candidates=[p for p in maps.iterdir() if p.is_dir() and not p.is_symlink()] if maps.is_dir() else []
        if len(candidates)==1:
            with TestPreview(root,candidates[0].name,name,browser=browser) as preview:
                preview.complete()
                print('[CRAFTMASTER PREVIEW] Press Ctrl-C to close the owned map server',flush=True)
                try:
                    while True: time.sleep(1)
                except KeyboardInterrupt: pass
            return
    handler = partial(LiveHandler if live else RangeHandler, directory=str(folder))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        url = 'http://127.0.0.1:{}/{}'.format(server.server_port, quote(target, safe='/'))
        if live:
            url += f'?refresh={refresh_seconds}'
        print('[CRAFTMASTER PREVIEW] ' + url, flush=True)
        print('[CRAFTMASTER PREVIEW] Press Ctrl-C to close the owned map server', flush=True)
        if browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()


def serve_hosted_atlas(root: Path, world: str, export: str, *, port=20330, hosted_name=None, hosted_edition='bedrock', hosted_catalog=None):
    """Serve the local inventory and completed maps read-only over host IPv4."""
    import sys
    if (not root.is_dir() or any(p.is_symlink() for p in (root, *root.parents)) or
            any(not value or value in ('.', '..') or '/' in value or '\\' in value for value in (world, export))):
        raise ValueError('Unsafe hosted Atlas source')
    with TestPreview(root, world, export, browser=False, hosted=True, port=port, hosted_name=hosted_name, hosted_edition=hosted_edition, hosted_catalog=hosted_catalog) as preview:
        if preview.completed_atlas():
            preview.complete()
        print('CINTERFORGE_HOSTED_ATLAS_READY', flush=True)
        # A parent-owned stdin pipe supplies the lifetime, including parent death.
        sys.stdin.read(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--world-dir', type=Path)
    source.add_argument('--map-dir', type=Path)
    source.add_argument('--hosted-atlas', type=Path)
    parser.add_argument('--hosted-world')
    parser.add_argument('--hosted-export')
    parser.add_argument('--hosted-name')
    parser.add_argument('--hosted-catalog', type=Path)
    parser.add_argument('--hosted-edition', choices=('java', 'bedrock'), default='bedrock')
    parser.add_argument('--refresh-seconds', type=int, default=5)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if args.hosted_atlas is not None:
        serve_hosted_atlas(args.hosted_atlas, args.hosted_world, args.hosted_export, hosted_name=args.hosted_name, hosted_edition=args.hosted_edition,
                           hosted_catalog=json.loads(args.hosted_catalog.read_text('utf-8')) if args.hosted_catalog else None)
    else:
        serve(args.map_dir or args.world_dir, browser=not args.no_browser,
              live=args.map_dir is not None, refresh_seconds=args.refresh_seconds)
