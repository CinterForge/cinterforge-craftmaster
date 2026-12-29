"""Foreground PFF or live ZFY preview, with HTTP byte-range support.

The process intentionally remains in the foreground. Closing it (Ctrl-C) closes
its owned HTTP service; it does not leave an orphaned background listener.
"""
from __future__ import annotations
try:
    from data.story_paths import authored_root, authored_member, project_member
except ImportError:
    from story_paths import authored_root, authored_member, project_member

import argparse
import secrets
import hashlib
from http.cookies import SimpleCookie, CookieError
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


_WORLD_CARD_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>CraftMaster | Current World</title>
<style>
:root{color-scheme:dark;background:#111c29;color:#eef5ff;font-family:system-ui,sans-serif}*{box-sizing:border-box}body{margin:0;height:100vh;height:100dvh;display:grid;grid-template-rows:minmax(0,1fr) auto;overflow:hidden}main{display:grid;place-items:center;min-height:0;container-type:size;padding:4px}.world-card{position:relative;width:min(100%,calc(100cqh * 219 / 340));aspect-ratio:219/340;container-type:inline-size;background:url('/cards/WorldCard.png') center/100% 100% no-repeat;isolation:isolate}.slot{position:absolute;display:flex;align-items:center;justify-content:center;text-align:center;min-width:0;overflow:hidden;line-height:1.1}.current{left:3%;top:3.2%;width:24%;height:11.2%;font-size:4.4cqw;font-weight:750;color:#d1f6dc;flex-direction:column}.action{color:#fff;text-decoration:none;cursor:pointer;border:1px solid #b8d3ff99;border-radius:7%;background:#18233ccb;font:700 5.5cqw/1.1 system-ui,sans-serif;box-shadow:inset 0 0 0 1px #ebf5ff33;transition:filter .15s}.action:not([aria-disabled=true]):not(:disabled){animation:invitation 4.8s ease-in-out infinite}.action:focus-visible{outline:2px solid white;outline-offset:-3px}.action:hover:not([aria-disabled=true]):not(:disabled){filter:brightness(1.18)}.action[aria-disabled=true],.action:disabled{opacity:.65;cursor:default;animation:none}.top-action{left:75%;top:4.1%;width:20%;height:9.5%;font-size:3.8cqw;clip-path:polygon(20% 0,80% 0,100% 25%,100% 75%,80% 100%,20% 100%,0 75%,0 25%);animation-delay:1s!important}.map{left:11%;top:14.8%;width:78%;height:51.4%;padding:0;background:#161d35c4;animation-delay:.5s!important}.map img{width:100%;height:100%;object-fit:contain;display:block}.map img[hidden]{display:none}.map-label{position:absolute;bottom:3%;left:50%;transform:translateX(-50%);border:1px solid #c3d7f6aa;border-radius:999px;padding:2% 8%;background:#122034e8;color:white;font-size:5.4cqw;white-space:nowrap}.details{left:9%;top:68.1%;width:82%;height:11%;flex-direction:column;color:#172139;gap:2%;padding:0 2%}.details strong{font-size:6.1cqw;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.details small{font-size:3.5cqw;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.java,.bedrock{top:81%;height:11.7%;width:43%;flex-direction:column;gap:5%;background:#24304ed9;font-size:6.1cqw}.java{left:6.4%;animation-delay:1.5s!important}.bedrock{right:6.4%;animation-delay:2s!important}.edition-state{font-size:3.4cqw;font-weight:600;color:#d4e0ef}.online .edition-state{color:#b4f8c5}.brand{left:12%;top:94%;width:76%;height:3.2%;font-size:2.7cqw;letter-spacing:.09em;background:#353753;color:#e2e9ff;font-weight:650}.status{min-height:3rem;max-height:28dvh;overflow:auto;padding:9px 16px max(9px,env(safe-area-inset-bottom));border-top:1px solid #40506c;background:#172433;color:#d9e5f5;text-align:center;font-size:clamp(12px,1.4vw,15px);line-height:1.35;overflow-wrap:anywhere}.status a,.portfolio-link{color:#d7ebff}.portfolio-link{display:block;text-align:center;padding:10px;background:#172433;font-weight:600}@keyframes invitation{0%,72%,100%{box-shadow:inset 0 0 0 1px #edf4ff30}84%{box-shadow:inset 0 0 0 2px #d8e8ffb0,0 0 8px #9cbaff70}}@media(prefers-reduced-motion:reduce){.action{animation:none!important;transition:none}}@media(max-width:600px){main{padding:0}.status{font-size:12px;padding-inline:8px}}
</style></head><body><main><article class="world-card" id="world-card" data-world="__WORLD_DATA__" aria-label="Current Minecraft world"><div class="slot current" aria-label="Current world">✓<span>Current</span></div><a class="slot action top-action" id="top-action" aria-disabled="true">Download</a><a class="slot action map" id="map" aria-label="Open world Atlas"><img id="thumbnail" alt="" hidden><span class="map-label">Map ↗</span></a><div class="slot details"><strong id="world-name"></strong><small id="world-state"></small></div><button class="slot action java" id="java" type="button">Java<span class="edition-state"></span></button><button class="slot action bedrock" id="bedrock" type="button">Bedrock<span class="edition-state"></span></button><div class="slot brand">CRAFTMASTER · CINTERFORGE</div></article></main><footer>__PORTFOLIO_LINK__<div class="status" id="status" role="status" aria-live="polite">Select Java or Bedrock to copy the server address, or select the image to explore the map.</div></footer>
<script>(()=>{'use strict';const $=id=>document.getElementById(id),world=JSON.parse($('world-card').dataset.world),status=$('status');const mobile=/Android|iPhone|iPad|iPod/i.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);$('world-name').textContent=world.name;$('world-state').textContent=(world.java.online||world.bedrock.online?'Server online':'Servers offline')+' · '+(world.download?'Save available':'Map available');$('map').href=world.map;$('map').onclick=()=>{status.textContent='Opening world Atlas…';};if(world.thumbnail){const img=$('thumbnail');img.hidden=false;img.src=world.thumbnail;img.onerror=()=>{img.hidden=true;};}const top=$('top-action');if(mobile&&world.bedrock.online&&world.bedrock.host){top.textContent='Play';top.href='minecraft://connect?serverUrl='+encodeURIComponent(world.bedrock.host)+'&serverPort='+world.bedrock.port;top.setAttribute('aria-disabled','false');top.onclick=()=>{status.textContent='Opening Minecraft Bedrock. If it does not open, add the server using the Bedrock button.';};}else if(world.download){top.textContent='Download';top.href=world.download;top.download='';top.setAttribute('aria-disabled','false');top.onclick=()=>{status.textContent='Downloading the last saved complete Java + Bedrock world ZIP…';};}else{top.textContent=mobile?'Play':'Download';top.title=mobile?'Bedrock is offline; no downloadable save is available':'No permitted last save is available';}
async function copy(text){if(navigator.clipboard?.writeText){try{await navigator.clipboard.writeText(text);return true;}catch(_){}}const field=document.createElement('textarea');field.value=text;field.style.cssText='position:fixed;left:-9999px;top:0';document.body.append(field);field.select();try{return document.execCommand('copy');}catch(_){return false;}finally{field.remove();}}
for(const edition of ['java','bedrock']){const node=$(edition),connection=world[edition];node.classList.toggle('online',connection.online);node.querySelector('.edition-state').textContent=(connection.online?'Online':'Offline')+' · Copy';node.disabled=!connection.host;node.setAttribute('aria-label','Copy '+edition+' server address');node.onclick=async()=>{const address=connection.host+':'+connection.port,ok=await copy(address);const instructions=edition==='java'?'Open Minecraft Java → Multiplayer → Add Server. Paste '+address+'.':'Open Minecraft Bedrock → Play → Servers → Add Server. Address: '+connection.host+' · Port: '+connection.port+'.';status.textContent=(ok?'Copied '+address+'. ':'Copy manually: '+address+'. ')+instructions+(connection.online?'':' The server is currently offline.');};}
if(!world.java.online&&!world.bedrock.online)status.textContent='Servers are offline. You can still explore the map'+(world.download?' or download the last save':'')+'. Select Java or Bedrock to copy a server address.';})();</script></body></html>"""


class RangeHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Accept-Ranges', 'bytes')
        super().end_headers()

    def send_head(self):
        self.byte_range = None
        path = Path(self.translate_path(self.path))
        requested = self.headers.get('Range') if self.command == 'GET' and not self.headers.get('If-Range') else None
        if not requested or not path.is_file():
            return super().send_head()
        stream = path.open('rb')
        length = os.fstat(stream.fileno()).st_size
        match = re.fullmatch(r'bytes=([0-9]*)-([0-9]*)', requested)
        start, stop = length, length - 1
        if match and any(match.groups()):
            first, last = match.groups()
            try:
                start = int(first) if first else max(0, length - int(last))
                stop = min(int(last) if first and last else length - 1, length - 1)
            except ValueError:
                start = length
        if start >= length or stop < start:
            stream.close()
            self.send_response(416)
            self.send_header('Content-Range', f'bytes */{length}')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return None
        stream.seek(start)
        self.byte_range = (start, stop)
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(str(path)))
        self.send_header('Content-Range', f'bytes {start}-{stop}/{length}')
        self.send_header('Content-Length', str(stop - start + 1))
        self.end_headers()
        return stream

    def copyfile(self, source, output):
        try:
            if self.byte_range is None:
                return super().copyfile(source, output)
            remaining = self.byte_range[1] - self.byte_range[0] + 1
            while remaining:
                data = source.read(min(1024 * 1024, remaining))
                if not data:
                    break
                output.write(data)
                remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Browser navigation/refresh may abandon a tile or PFF response.
            # The caller still closes the source; do not report a server fault.
            self.close_connection = True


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
                if not isinstance(key, str) or not re.fullmatch(r'(?:village:[a-z]+:-?\d+:-?\d+|player:[0-9a-f-]{32,36}|villager:[0-9a-f]{32}|biome:(?:overworld|nether|end):[a-z0-9_.:/-]{1,256}:-?\d{1,8}:-?\d{1,4}:-?\d{1,8}|structure:(?:overworld|nether|end):[a-z0-9_.:/-]{1,256}:-?\d{1,7}:-?\d{1,7})', key):
                    raise ValueError('Invalid POI key')
                if key.startswith(('villager:', 'biome:', 'structure:')) and set(edit) != {'key', 'name'}:
                    raise ValueError('Person, biome and structure annotations support names only')
                item = dict(data.get(key, {}))
                if 'name' in edit:
                    if not isinstance(edit['name'], str) or len(edit['name']) > 120 or key.startswith('player:'):
                        raise ValueError('Invalid POI name')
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
        self.runtime_api = None
        self.admin_verifier = None
        self.admin_sessions = {}
        self.admin_lock = threading.Lock()
        self.admin_attempts = []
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
        self.failure_message = ''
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
            result = {'phase': 'failed'}
            if self.failure_message:
                result['message'] = self.failure_message
            return result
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
                allowed = ((len(asset) == 1 and asset[0] in ('Live Map.htm', 'LiveMap.status', 'LiveMap POIs.json', 'zoomify-viewer.min.js', 'CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js', 'TownNames.json', self.world + ' POIs.json')) or
                           asset == [self.world + ' Zoomify', 'ImageProperties.xml'] or
                           (len(asset) == 4 and asset[:3] == [self.world + ' Zoomify', 'Layers', 'DepthY'] and
                            re.fullmatch(r'r\.-?\d+\.-?\d+\.bin', asset[3])) or
                           (len(asset) == 3 and asset[0] == self.world + ' Zoomify' and
                            re.fullmatch(r'TileGroup\d+', asset[1]) and re.fullmatch(r'\d+-\d+-\d+\.png', asset[2])))
            else:
                allowed = False
        elif parts[:2] == ['Worlds', self.export] and len(parts) == 3:
            allowed = self.phase == 'complete' and parts[2] in (
                {'zoomify-viewer.min.js', 'CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js', 'TownNames.json', self.export + '.htm', self.export + '.mcworld'} |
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
            # A fresh HTML response must load matching staged JS and CSS, not
            # older unversioned assets from an earlier mobile Admin release.
            for name, url in (('client/minecraft/CinterForgeBedrockReport.js', '/client/minecraft/CinterForgeBedrockReport.js'),
                              ('css/card-frames.css', '../css/card-frames.css')):
                revision = hashlib.sha256(self.hosted_report_asset(name)).hexdigest()[:16]
                raw = url.encode('ascii')
                html = html.replace(raw + b'"', raw + b'?v=' + revision.encode('ascii') + b'"', 1)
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

    def owner_loopback(self, handler):
        # Local credentials/owner operations are not authorized by Origin alone.
        hosts=handler.headers.get_all('Host',[])
        return (handler.client_address[0] in ('127.0.0.1','::1') and len(hosts)==1
                and hosts[0].lower() in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
                and not any(handler.headers.get(k) for k in ('Forwarded','X-Forwarded-For','X-Forwarded-Host','X-Real-IP','X-Forwarded-Proto')))

    def publisher_allowed(self, handler):
        if not self.owner_loopback(handler) or os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'):
            return False
        authorizer = getattr(self, 'publisher_authorizer', None)
        # Standalone authoring lifecycle remains a trusted local owner. The
        # installed controller always supplies the Terminal authority callback.
        return authorizer(handler) if authorizer is not None else True

    def admin_https(self, handler):
        # Only a same-machine TLS terminator may assert HTTPS. Its public Host
        # must be the configured deployment host; direct HTTP clients cannot spoof it.
        host=os.environ.get('CINTER_DEPLOY_PUBLIC_HOST','').lower()
        return bool(os.environ.get('CINTER_DEPLOY_ADMIN_HTTPS_PROXY')=='1' and host and handler.client_address[0] in ('127.0.0.1','::1')
                    and handler.headers.get_all('Host',[]) in ([host],[host+':443'])
                    and handler.headers.get_all('X-Forwarded-Proto',[])==['https'])

    def same_origin(self, handler, *, https=False):
        hosts=handler.headers.get_all('Host',[]); origins=handler.headers.get_all('Origin',[])
        return len(hosts)==len(origins)==1 and origins[0].lower()==('https://' if https else 'http://')+hosts[0].lower()

    def session_key(self, handler):
        try:
            cookies=SimpleCookie(); cookies.load(handler.headers.get('Cookie',''))
            token=cookies['craftmaster_admin'].value
            if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token): return None
            return hashlib.sha256(token.encode('ascii')).hexdigest()
        except (CookieError,KeyError,ValueError): return None

    def management_authorized(self, handler, *, write=False):
        if not self.management or not self.private_host_allowed(handler): return False
        if self.owner_loopback(handler): return not write or self.same_origin(handler)
        if not self.admin_https(handler): return False
        if write and not self.same_origin(handler,https=True): return False
        key=self.session_key(handler)
        with self.admin_lock:
            return self.admin_sessions.get(key,0)>time.monotonic()

    def login(self, handler, password):
        from lifecycle.deployment import verify_admin_password
        if not self.admin_https(handler) or not self.same_origin(handler,https=True): return 403,None
        with self.admin_lock:
            now=time.monotonic()
            self.admin_attempts=[t for t in self.admin_attempts if now-t<60]
            if len(self.admin_attempts)>=10: return 429,None
            self.admin_attempts.append(now)
            if not verify_admin_password(self.admin_verifier,password): return 403,None
            self.admin_sessions={k:v for k,v in self.admin_sessions.items() if v>now}
            if len(self.admin_sessions)>=128: return 429,None
            token=secrets.token_urlsafe(32)
            self.admin_sessions[hashlib.sha256(token.encode('ascii')).hexdigest()]=now+12*3600
            return 303,token

    @staticmethod
    def admin_destination(value):
        # A login can resume only Admin or an Atlas editor entry point.
        return isinstance(value, str) and (
            value in ("/admin/", "/editor") or re.fullmatch(r"/admin/edit/[0-9a-f]{24}", value)
        )

    def login_page(self, handler, destination="/admin/"):
        if self.admin_https(handler) and self.admin_verifier:
            action='<form method="post" action="/admin/login"><input type="hidden" name="next" value="'+escape(destination, quote=True)+'"><label>Administrator password <input type="password" name="password" required autocomplete="current-password" maxlength="1024"></label><button>Sign in</button></form>'
        else:
            action='<p>Remote administration requires a configured password and HTTPS. Use the trusted local console or SSH tunnel.</p>'
        return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CraftMaster | Administration</title></head><body style="background:#111c29;color:#edf4fb;font:16px system-ui;padding:2rem"><main style="max-width:32rem;margin:auto"><h1>CraftMaster</h1><h2>Server administration</h2>'+action+'</main></body></html>').encode('utf-8')

    def editable_atlas_url(self, key):
        row = self.management.rows.get(key, {})
        atlas = self.catalog.get(key, {}).get("atlas")
        if row.get("edition") == "java" and atlas and atlas.completed_atlas() and atlas.phase == "complete":
            return "/atlas/" + key + atlas.state()["url"]
        return None

    def current_live_atlas(self, key):
        if key != self.management.selected or self.management.rows.get(key, {}).get('edition') != 'java':
            return None
        atlas = self.live_conversions.get(key)
        if atlas and not any(p.is_symlink() for p in (atlas.root, *atlas.root.parents)):
            return atlas
        return None

    def current_atlas_url(self, handler):
        """Select the current world, never an arbitrary or private public map."""
        key = self.management.selected
        if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{24}', key):
            return None
        row = self.management.rows.get(key, {})
        if row.get('edition') != 'java':
            return None
        # Selection is independent of either game server's lifetime. The
        # current completed Atlas is the public landing page as well as the
        # owner view; it does not require a separately exported HostedAtlas.
        url = self.editable_atlas_url(key)
        if url:
            return url
        live = self.current_live_atlas(key)
        if live and live.phase not in ('failed', 'complete'):
            return '/atlas/' + key + '/live/'
        if not (os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') or self.bind_address == '127.0.0.1'):
            return None
        folder = Path(row['path'])
        export = row.get('export')
        if not self.safe_component(folder.name) or not self.safe_component(export):
            return None
        snapshot = folder / 'CinterForge/HostedAtlas'
        page = export + '.htm'
        manifest = snapshot / 'AtlasManifest.json'
        try:
            if (self.safe_file(manifest) and self.safe_file(snapshot / page) and
                    page in json.loads(manifest.read_text('utf-8'))['files']):
                return '/published/' + quote(folder.name, safe='') + '/Output/' + quote(page, safe='')
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def current_world_card(self, handler):
        """Expose only the current world's connection and map metadata."""
        url = self.current_atlas_url(handler)
        if not url:
            return None
        key = self.management.selected
        row = self.management.rows[key]
        entry = self.catalog.get(key, {})
        atlas = entry.get('atlas')
        inventory = self.management.inventory()
        try:
            host = os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') or urlsplit('http://' + handler.headers.get('Host', '')).hostname or ''
        except ValueError:
            host = ''
        download = None
        if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') or self.management_authorized(handler):
            from lifecycle.deployment import saved_hosted_world
            try:
                folder = Path(row['path'])
                if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') and saved_hosted_world(folder, public=True):
                    download = '/published/' + quote(folder.name, safe='') + '/Output/last-save.zip'
                elif self.management_authorized(handler) and saved_hosted_world(folder):
                    download = '/api/craftmaster/world/save/' + key
            except (OSError, ValueError, RuntimeError, TypeError):
                pass
        card = {'name': row['name'], 'map': url, 'download': download,
                'thumbnail': '/api/bedrock/world/icon?id=' + key if entry.get('icon') or (atlas and atlas.hosted_thumbnail()) else None}
        for edition, default in (('java', 25565), ('bedrock', 19132)):
            port = inventory.get('server_ports', {}).get(edition, default)
            if type(port) is not int or not 1 <= port <= 65535:
                port = default
            card[edition] = {'host': host, 'port': port,
                             'online': inventory.get(edition + '_status') == 'running' and inventory.get(edition + '_world_id') == key}
        portfolio_link = '<a class="portfolio-link" href="/portfolio">Portfolio</a>' if self.world_portfolio_url(row) else ''
        return (_WORLD_CARD_PAGE.replace('__PORTFOLIO_LINK__', portfolio_link)
                .replace('__WORLD_DATA__', escape(json.dumps(card), quote=True)).encode('utf-8'))

    def public_current_asset(self, path):
        """Anonymous GET/HEAD is limited to the selected public Atlas.

        Use only existing scoped viewer routes for the selected public world,
        including the live rendition during an update. Never expose raw saves,
        private worlds, management APIs, or game-world archives.
        """
        live = re.fullmatch(r'/atlas/([0-9a-f]{24})/live(/(?:test-state|Maps/.+|Sounds/.+)?)', path)
        if live:
            key, relative = live.groups()
            atlas = self.current_live_atlas(key)
            if atlas is None or relative is None:
                return False
            if relative in ('/', '/test-state'):
                return True
            # Only allow assets recognized by the existing scoped renderer.
            # Capabilities is synthesized as read-only for a live conversion.
            if unquote(relative) == '/Maps/' + atlas.world + '/MapCapabilities.json':
                return True
            if relative == '/Sounds/Tracks.json':
                return True
            return atlas.allowed(relative)
        match = re.fullmatch(r'/atlas/([0-9a-f]{24})(/(?:Worlds|Maps|Sounds)/.+)', path)
        if not match or match.group(1) != self.management.selected:
            return False
        key, relative = match.groups()
        if not self.editable_atlas_url(key):
            return False
        atlas = self.catalog[key]['atlas']
        raw = unquote(relative)
        if raw.startswith('/Worlds/'):
            # The native .mcworld is never an anonymous download.
            return not raw.lower().endswith('.mcworld') and atlas.allowed(relative)
        if raw.startswith('/Sounds/'):
            return raw == '/Sounds/Tracks.json' or atlas.allowed(relative)
        base = '/Maps/' + atlas.world + '/'
        if not raw.startswith(base):
            return False
        tail = raw[len(base):]
        if tail in ('MapPlayers.json', 'MapAnnotations.json', 'MapCapabilities.json'):
            return True
        if re.fullmatch(r'Profiles/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.(?:json|png)', tail):
            return True  # Existing read-only profile handler validates files.
        parts = tail.split('/')
        if parts[0] not in ('Overworld', 'Nether', 'End'):
            return False
        if len(parts) == 2 and parts[1] in ('LiveMap POIs.json', atlas.world + ' POIs.json'):
            return atlas.allowed(relative)
        return (len(parts) == 5 and parts[1:4] == [atlas.world + ' Zoomify', 'Layers', 'DepthY']
                and atlas.allowed(relative))

    def https_admin_url(self, handler, path):
        # Redirect old :20330 links only for explicit administration actions.
        # Use the configured certificate name, never a caller-provided Host.
        if self.owner_loopback(handler) or self.admin_https(handler) or not self.admin_verifier:
            return None
        if os.environ.get('CINTER_DEPLOY_ADMIN_HTTPS_PROXY') != '1':
            return None
        from lifecycle.deployment import _https_hostname
        try:
            host, _ = _https_hostname(os.environ.get('CINTER_DEPLOY_PUBLIC_HOST', ''))
        except ValueError:
            return None
        return 'https://' + host + path

    def world_portfolio_url(self, row):
        # A Java save is the canonical owner even before its first photograph.
        if row.get('edition') == 'java' and row.get('path') and Path(row['path']).is_dir():
            return '/portfolio'
        return None

    def portfolio_world(self, query):
        key = self.management.selected
        row = self.management.rows.get(key, {})
        if not self.world_portfolio_url(row):
            raise ValueError('No current Java world')
        if query.get('world', [key]) != [key]:
            raise ValueError('Current world changed; refresh Portfolio')
        return key, row, Path(row['path']).resolve()

    def atlas_portfolio_link(self, html, row):
        url = self.world_portfolio_url(row)
        return html.replace('</header>', '<a href="' + url + '">Portfolio</a></header>', 1) if url else html

    @staticmethod
    def atlas_admin_link(html, edit_key=None):
        # Old generated maps can use the current editor without reconversion.
        if 'CinterForgeAtlasEditor.js' not in html:
            html = html.replace('<script src="CinterForgeAtlas.js"', '<script src="CinterForgeAtlasEditor.js" defer></script><script src="CinterForgeAtlas.js"', 1)
        # Only management-served HTML is decorated; static exports remain portable.
        if 'id="atlas-admin"' not in html:
            html = html.replace('</header>', '<a id="atlas-admin" href="/admin/">Admin</a></header>', 1)
        if isinstance(edit_key, str) and re.fullmatch(r'[0-9a-f]{24}', edit_key) and 'id="atlas-public-edit"' not in html:
            html = html.replace('</header>', '<a id="atlas-public-edit" href="/admin/edit/' + edit_key + '">Edit</a></header>', 1)
        return html

    def story_project(self, key):
        """Locate the explicitly bound Story project.

        Local authoring only: do not expose arbitrary project files or treat a
        stale generated site as the current build. The path comes from the
        owner's saved attachment, never a browser-supplied project directory.
        """
        from lifecycle.story_sessions import regular
        row = self.management.world(key)
        if row['edition'] != 'java':
            raise ValueError('A bound Java world is required')
        binding = Path(row['path']) / 'CinterForge/WorldDesign.json'
        if not self.safe_file(binding):
            raise ValueError('No bound Story')
        story = json.loads(binding.read_text('utf-8'))['story_id']
        if not isinstance(story, str) or not re.fullmatch(r'STORY-[A-Za-z0-9_-]+', story):
            raise ValueError('Invalid Story binding')
        selected = self.management.manager._world_settings().get('management_story_projects', {}).get(key)
        project = Path(selected) if selected else self.management.story_sessions.projects / story
        if project.name != story or not project.is_absolute():
            raise ValueError('Bound project unavailable')
        config = json.loads(regular(project, project_member(project, 'world.json')).read_text('utf-8'))
        if config.get('story_id') != story:
            raise ValueError('Bound project identity mismatch')
        return project, config

    def story_game(self, key):
        from lifecycle.story_sessions import regular
        project, _ = self.story_project(key)
        game = project / ('Game' if (project / 'Game').exists() else 'Play')
        manifest = json.loads(regular(project, game.name + '/manifest.json').read_text('utf-8'))
        if (manifest.get('schema'), manifest.get('kind'), manifest.get('story_id'), manifest.get('entry')) != (
                'cinterforge.if.packs.v4', 'playable-pack', project.name, 'index.html'):
            raise ValueError('Build the bound Story Game first')
        regular(project, game.name + '/index.html')
        return game

    def story_site(self, key):
        from lifecycle.story_sessions import regular
        project, config = self.story_project(key)
        manifest = json.loads(regular(project, 'Site/site-manifest.json').read_text('utf-8'))
        # The existing Server-generated manifest identifies its Inform source.
        source = config.get('source')
        if not source:
            from lifecycle.story_sessions import semantic_member
            receipt = json.loads(regular(project, semantic_member(project, 'candidate.json')).read_text('utf-8'))
            source = receipt['source_entry']
        if (manifest.get('schema') != 'cinterforge.story.site.v1' or
                hashlib.sha256(regular(project, source).read_bytes()).hexdigest() != manifest.get('source_sha256')):
            raise ValueError('Story website is stale; rebuild and stage the Story')
        regular(project, 'Site/index.html')
        return project / 'Site'

    def hosted_inventory(self, *, owner_access=False, admin_access=False) -> dict:
        row = {'id': 'hosted', 'command_name': self.hosted_name, 'name': self.hosted_name,
               'edition': self.hosted_edition, 'current': True,
               'thumbnail': self.hosted_thumbnail() is not None or self.current_icon is not None,
               'atlas_ready': self.phase == 'complete', 'downloadable': False,
               'atlas_url': '/' + quote(self.export, safe='') if self.phase == 'complete' else None}
        rows = [] if self.management else [row]
        selected = self.management.inventory() if self.management else {}
        for key, entry in self.catalog.items():
            atlas = entry['atlas']
            live = self.live_conversions.get(key) if self.management and (owner_access or admin_access) else None
            updating = bool(live and live.phase not in ('complete', 'failed'))
            rows.append({'id': key, 'command_name': entry['name'], 'name': entry['name'],
                         'edition': entry['edition'], 'current': key == selected.get('selected'), 'downloadable': False,
                         'thumbnail': entry['icon'] is not None or bool(atlas and atlas.hosted_thumbnail()),
                         'atlas_ready': updating or atlas is not None,
                         'atlas_updating': updating,
                         'atlas_url': ('/atlas/' + key + '/live/' if updating else
                                       '/atlas/' + key + atlas.state()['url'] if atlas else None)})
        if self.management and (owner_access or admin_access):
            # Only explicit HostedAtlas snapshots can be linked publicly, never live admin Atlas URLs.
            for item in rows:
                entry=self.management.rows.get(item['id'],{})
                if entry.get('edition')!='java': continue
                folder=Path(entry['path']); item['folder']=folder.name; export=entry.get('export',item['name'])
                binding=folder/'CinterForge/WorldDesign.json'
                try:
                    if self.safe_file(binding):
                        story=json.loads(binding.read_text('utf-8')).get('story_id')
                        if isinstance(story,str) and re.fullmatch(r'STORY-[A-Za-z0-9_-]+',story):
                            item['story_id']=story
                            if owner_access:
                                try:
                                    self.story_site(item['id'])
                                    item['website_url']='/story-site/'+item['id']+'/index.html'
                                except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                                    item['website_status']='Build and stage the bound Story website first.'
                                try:
                                    self.story_game(item['id'])
                                    item['game_url']='/story-game/'+item['id']+'/index.html'
                                except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                                    item['game_status']='Build the bound Story Game first.'
                except (OSError,ValueError,AttributeError): pass
                if not self.safe_component(folder.name) or not self.safe_component(export): continue
                archive=folder/'CinterForge/Worlds'/export/(export+'.mcworld')
                cache=folder/'CinterForge/Bedrock'/export/'level.dat'
                item['bedrock_conversion']=self.safe_file(archive) or self.safe_file(cache)
                manifest=folder/'CinterForge/HostedAtlas/AtlasManifest.json'
                try:
                    if self.safe_file(manifest) and self.safe_file(manifest.parent/(export+'.htm')) and export+'.htm' in json.loads(manifest.read_text('utf-8'))['files']:
                        item['public_atlas_url']='/published/'+quote(folder.name,safe='')+'/Output/'+quote(export+'.htm',safe='')
                except (OSError,ValueError,KeyError,TypeError): pass

            from lifecycle.deployment import saved_hosted_world
            for item in rows:
                entry=self.management.rows.get(item['id'],{})
                if entry.get('edition')!='java': continue
                try: saved=saved_hosted_world(Path(entry['path']))
                except (OSError,ValueError,RuntimeError,TypeError): saved=None
                if saved:
                    _,record=saved
                    item['last_save']={'bytes':record['bytes'],'saved_at':record.get('saved_at'),
                        'url':'/api/craftmaster/world/save/'+item['id'],'public':record.get('public') is True}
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

            def runtime_rest(self, method, path):
                from lifecycle.runtime_api import handle
                status, result = handle(listener, self, method, path)
                try:
                    body = json.dumps(result, ensure_ascii=True, allow_nan=False).encode('utf-8')
                    if len(body) > 1024 * 1024:
                        raise ValueError('Response exceeds limit')
                except (TypeError, ValueError):
                    status, body = 500, b'{"error":"Invalid Runtime API response"}'
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                return io.BytesIO(body)

            def do_POST(self):
                owner = listener
                path = urlsplit(self.path).path
                if path.startswith('/api/v1/'):
                    with self.runtime_rest('POST', path) as body:
                        self.wfile.write(body.read())
                    return
                if owner.hosted:
                    if not owner.management:
                        self.send_error(405, 'Hosted Atlas is read-only'); return
                    from data import portfolio
                    portfolio_request = re.fullmatch(r'/portfolio/(upload|edit)', urlsplit(self.path).path)
                    if portfolio_request:
                        if not owner.management_authorized(self, write=True):
                            self.send_error(403, 'Portfolio editing requires authorized same-origin access'); return
                        try:
                            fields = parse_qs(urlsplit(self.path).query, max_num_fields=8)
                            if not fields.get('world'):
                                raise ValueError('Missing current world; refresh Portfolio')
                            _, _, world = owner.portfolio_world(fields)
                            minecraft_id = fields.get('minecraft_id', [''])[0]
                            length = int(self.headers.get('Content-Length', '0'))
                            if portfolio_request.group(1) == 'upload':
                                if not 1 <= length <= portfolio.MAX_IMAGE_BYTES:
                                    raise ValueError('Photograph exceeds upload limit')
                                content = self.rfile.read(length)
                                if len(content) != length:
                                    raise ValueError('Incomplete photograph upload')
                                result = portfolio.import_world_photo(world, minecraft_id, content,
                                    fields.get('caption', [''])[0])
                            else:
                                if not 1 <= length <= 16384 or self.headers.get_content_type() != 'application/json':
                                    raise ValueError('Invalid photograph edit')
                                result = portfolio.edit_world_photo(world, minecraft_id, json.loads(self.rfile.read(length)))
                            status = 200
                        except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
                            result = {'error': str(exc)}; status = 400
                        body = json.dumps(result).encode('utf-8')
                        self.send_response(status); self.send_header('Content-Type', 'application/json')
                        self.send_header('Cache-Control', 'no-store')
                        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
                        return
                    if self.path in ('/admin/login','/admin/logout'):
                        if not owner.admin_https(self) or not owner.same_origin(self,https=True):
                            self.send_error(403); return
                        destination = '/admin/'
                        if self.path=='/admin/logout':
                            with owner.admin_lock: owner.admin_sessions.pop(owner.session_key(self),None)
                            token=''; status=303
                        else:
                            try:
                                n=int(self.headers.get('Content-Length','0'))
                                if not 1<=n<=8192 or self.headers.get_content_type()!='application/x-www-form-urlencoded': raise ValueError()
                                fields=parse_qs(self.rfile.read(n).decode('utf-8'),strict_parsing=True,max_num_fields=2)
                                if set(fields) not in ({'password'}, {'password','next'}) or any(len(v)!=1 for v in fields.values()): raise ValueError()
                                destination=fields.get('next',['/admin/'])[0]
                                if not owner.admin_destination(destination): raise ValueError()
                                status,token=owner.login(self,fields['password'][0])
                            except (ValueError,UnicodeError): self.send_error(400); return
                        if status!=303: self.send_error(status,'Login failed; retry later' if status==429 else 'Invalid credentials'); return
                        self.send_response(303); self.send_header('Location','/' if self.path=='/admin/logout' else destination)
                        self.send_header('Set-Cookie','craftmaster_admin='+token+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age='+('43200' if token else '0'))
                        self.send_header('Content-Length','0'); self.end_headers(); return
                    if not owner.management_authorized(self, write=True):
                        self.send_error(403, 'Cross-origin management request'); return
                    payload = None
                    try:
                        n = int(self.headers.get('Content-Length', '0'))
                        if not 1 <= n <= MAP_ANNOTATION_MAX_REQUEST or self.headers.get_content_type() != 'application/json':
                            raise ValueError('Invalid management request length or type')
                        payload = json.loads(self.rfile.read(n))
                        match = re.fullmatch(r'/api/craftmaster/manage/([a-z]+(?:-[a-z]+)*)', self.path)
                        atlas = re.fullmatch(r'/atlas/([0-9a-f]{24})/Maps/([^/]+)/(MapAnnotations.json|MapPlayers.json|WorldDesign.json|WorldObject.json)', self.path)
                        if match:
                            if (match.group(1) in ('pull-publish','java-connection-observation') or match.group(1).startswith(('hosting-', 'story-', 'library-', 'online-world-'))) and not owner.owner_loopback(self):
                                self.send_error(403,'Use the trusted local owner console (SSH tunnel for hosted worlds)');return
                            action = match.group(1)
                            if (action == 'pull-publish' or action.startswith('hosting-') or
                                    action in ('library-publish', 'discord-update')) and not owner.publisher_allowed(self):
                                self.send_error(403, 'Publisher entitlement required'); return
                            result = owner.management.action(action, payload)
                        elif atlas:
                            entry = owner.catalog.get(atlas.group(1), {})
                            viewer = entry.get('atlas')
                            if not viewer or unquote(atlas.group(2)) != viewer.world:
                                raise ValueError('Unknown Atlas context')
                            result = owner.management.atlas_edit(atlas.group(1), atlas.group(3), payload)
                        else:
                            self.send_error(404); return
                        body = json.dumps(result).encode('utf-8'); status = 200
                    except (ValueError, OSError, RuntimeError, TypeError, KeyError, IndexError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
                        # Identify the actual edition that reached the server, rather than
                        # leaving an ambiguous Setup message in the shared footer.
                        message = str(exc)
                        if (self.path == '/api/craftmaster/manage/start' and
                                isinstance(payload, dict) and
                                payload.get('edition') in ('java', 'bedrock', 'both')):
                            edition = {'java':'Java', 'bedrock':'Bedrock', 'both':'Java and Bedrock'}[payload['edition']]
                            message = 'Start ' + edition + ' failed: ' + message
                        print('[CRAFTMASTER] Management request failed: ' + message, flush=True)
                        body = json.dumps({'error': message}).encode('utf-8'); status = 409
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
                if path.startswith('/api/v1/'):
                    return self.runtime_rest(self.command, path)
                if not owner.private_host_allowed(self):
                    self.send_error(403, 'Private deployment management requires a loopback Host'); return None
                if owner.management and (path == '/portfolio' or path.startswith('/portfolio/')):
                    from data import portfolio
                    try:
                        fields = parse_qs(urlsplit(self.path).query, max_num_fields=8)
                        key, row, world = owner.portfolio_world(fields)
                        minecraft_id = portfolio.text_field(fields.get('minecraft_id', [''])[0], 128)
                        if path in ('/portfolio', '/portfolio/'):
                            body = Path(__file__).with_name('portfolio.html').read_bytes()
                            content_type = 'text/html; charset=utf-8'
                        elif path == '/portfolio/photos.json':
                            result = {'world': key, 'world_name': row.get('name', world.name),
                                      'editable': bool(minecraft_id and owner.management_authorized(self)),
                                      'minecraft_id': minecraft_id, 'photos': []}
                            if minecraft_id:
                                result['photos'] = portfolio.world_gallery(world, minecraft_id)['photos']
                            else:
                                result['world_photo_count'] = portfolio.world_photo_count(world)
                            body = json.dumps(result).encode('utf-8')
                            content_type = 'application/json'
                        elif path.startswith('/portfolio/images/') and minecraft_id and fields.get('world'):
                            file = portfolio.world_photo_file(world, minecraft_id, path.rsplit('/', 1)[-1])
                            if path != '/portfolio/images/' + file.name or not file.is_file():
                                raise ValueError('Photograph not found')
                            self.send_response(200); self.send_header('Content-Type', self.guess_type(str(file)))
                            self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff')
                            self.send_header('Content-Length', str(file.stat().st_size)); self.end_headers()
                            return file.open('rb')
                        else:
                            raise ValueError('Portfolio file not found')
                    except (ValueError, OSError, TypeError, KeyError):
                        self.send_error(404, 'No current world or Portfolio file available'); return None
                    self.send_response(200); self.send_header('Content-Type', content_type)
                    self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                if owner.management and path.startswith('/projects/'):
                    # Old page bookmarks open the current world's personal library.
                    from data import portfolio
                    if re.fullmatch(r'/projects/(' + portfolio.PROJECT_NAME + r')/(?:portfolio\.html|' + re.escape(portfolio.PAGE_PATH) + r')', path):
                        self.send_response(302); self.send_header('Location', '/portfolio')
                        self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', '0'); self.end_headers()
                        return None
                    self.send_error(404); return None
                content = re.fullmatch(r'/api/craftmaster/content/(catalog\.json|[a-f0-9]{64}\.zip)',path)
                if owner.management and content:
                    if not owner.management_authorized(self):
                        self.send_error(403); return None
                    try:
                        from lifecycle import minecraft_data as cm
                        directory=cm.content_root(Path(os.environ['CINTER_BUILDS_ROOT']))/'Distribution'
                        catalog=directory/'catalog.json'
                        if not owner.safe_file(catalog): raise ValueError('No published content')
                        record=cm.content_catalog(cm.json_read(catalog))
                        name=content.group(1)
                        # Immutable revision files are retained; only the explicitly published current one is served.
                        if name not in ('catalog.json',record['sha256']+'.zip'): raise ValueError('Unknown content revision')
                        file=directory/name
                        if not owner.safe_file(file): raise ValueError('Missing published content')
                        if name!='catalog.json' and file.stat().st_size!=record['bytes']: raise ValueError('Invalid content size')
                    except (OSError,ValueError,KeyError,RuntimeError,TypeError):
                        self.send_error(404); return None
                    self.send_response(200)
                    self.send_header('Content-Type','application/json' if name=='catalog.json' else 'application/zip')
                    self.send_header('Content-Length',str(file.stat().st_size)); self.send_header('Cache-Control','no-store')
                    self.end_headers(); return file.open('rb')
                positions = re.fullmatch(r'/atlas/([0-9a-f]{24})/positions',path)
                if owner.management and positions:
                    key=positions.group(1)
                    # Same visibility boundary as the current public Atlas. Other
                    # worlds require admin access; published static snapshots are offline.
                    if key not in owner.management.rows or (not owner.management_authorized(self) and
                            (key != owner.management.selected or not (owner.editable_atlas_url(key) or owner.current_live_atlas(key)))):
                        self.send_error(403); return None
                    body=json.dumps(owner.management.players.live_positions(key),allow_nan=False).encode('utf-8')
                    self.send_response(200); self.send_header('Content-Type','application/json')
                    self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body)))
                    self.end_headers(); return io.BytesIO(body)
                if owner.management and path == '/api/craftmaster/world/status':
                    # A published TLS host can expose current game readiness without
                    # exposing its admin inventory, player data or credentials.
                    if not owner.admin_https(self):
                        self.send_error(403); return None
                    result=owner.management.public_world_status()
                    if result is None:
                        self.send_error(404, 'No current world'); return None
                    body=json.dumps(result).encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type','application/json')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(len(body)))
                    self.end_headers(); return io.BytesIO(body)
                if owner.management and path == '/api/craftmaster/world/discord':
                    # Connection metadata for the current public world; admins
                    # may inspect another world. No private Discord credentials.
                    query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                    world_ids = query.get('id')
                    if world_ids is not None and (len(world_ids) != 1 or not re.fullmatch(r'[0-9a-f]{24}', world_ids[0])):
                        self.send_error(400, 'Invalid world ID'); return None
                    key = world_ids[0] if world_ids is not None else owner.management.selected
                    if key != owner.management.selected and not owner.management_authorized(self):
                        self.send_error(403); return None
                    if not key:
                        self.send_error(404, 'No current world'); return None
                    try:
                        body = json.dumps(owner.management.world_discord(key)).encode('utf-8')
                    except (OSError, ValueError, TypeError, RuntimeError):
                        self.send_error(404, 'Discord settings unavailable'); return None
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers(); return io.BytesIO(body)
                if owner.management and path == '/':
                    body = owner.current_world_card(self)
                    if body is None:
                        if owner.management_authorized(self):
                            self.send_response(302); self.send_header('Location', '/admin/')
                            self.send_header('Content-Length', '0'); self.end_headers(); return None
                        # Visitors should never be sent to a login just because
                        # the current map has not finished its first update.
                        self.send_error(404, 'No current world map available'); return None
                    self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(body)))
                    self.end_headers(); return io.BytesIO(body)
                # Stable shortcuts resolve the current selection on every visit.
                # Redirect to the existing world-scoped URLs so relative Atlas
                # assets and all existing authorization rules continue to work.
                if owner.management and path in ('/admin', '/atlas', '/atlas/', '/editor/'):
                    if path == '/admin':
                        destination = '/admin/'
                    elif path == '/editor/':
                        destination = '/editor'
                    else:
                        destination = owner.current_atlas_url(self)
                        if not destination:
                            self.send_error(404, 'No current world with an available Atlas'); return None
                    self.send_response(302)
                    self.send_header('Location', destination)
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return None
                if owner.management and (path in ('/admin/', '/bedrock-report/index.html', '/admin/login', '/editor') or
                                         re.fullmatch(r'/admin/edit/[0-9a-f]{24}', path)):
                    secure = owner.https_admin_url(self, path if owner.admin_destination(path) else '/admin/')
                    if secure:
                        self.send_response(302); self.send_header('Location', secure)
                        self.send_header('Content-Length', '0'); self.end_headers(); return None
                if owner.management and (path == '/editor' or re.fullmatch(r'/admin/edit/[0-9a-f]{24}', path)):
                    if owner.management_authorized(self):
                        key = owner.management.selected if path == '/editor' else path.rsplit('/', 1)[-1]
                        url = owner.editable_atlas_url(key)
                        if not url:
                            self.send_error(404, 'Editable Atlas unavailable'); return None
                        self.send_response(302); self.send_header('Location',url+'?edit=1')
                        self.send_header('Cache-Control','no-store'); self.send_header('Content-Length','0'); self.end_headers(); return None
                    body=owner.login_page(self,path)
                    self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8')
                    self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body))); self.end_headers(); return io.BytesIO(body)
                # Default deny except the current read-only Atlas and explicit
                # published snapshots. All writes still require authorization.
                anonymous = bool(owner.management and not owner.management_authorized(self))
                current_public = anonymous and owner.public_current_asset(path)
                # Public landing art and current thumbnail only; no inventory or other world icons.
                landing_asset = path == '/cards/WorldCard.png' or (
                    path == '/api/bedrock/world/icon' and owner.management and
                    owner.current_atlas_url(self) and parse_qs(urlsplit(self.path).query) == {'id': [owner.management.selected]})
                if anonymous and not current_public and not landing_asset and not path.startswith('/published/'):
                    if path in ('/admin/', '/bedrock-report/index.html', '/admin/login'):
                        body=owner.login_page(self)
                        self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
                        self.send_header('Content-Length',str(len(body)));self.end_headers();return io.BytesIO(body)
                    self.send_error(403);return None
                if owner.management and path.startswith(('/story-site/', '/story-game/')):
                    # The built website is authored HTML/JS. Isolate its origin
                    # exactly as for the existing sandboxed pack gallery, so it
                    # cannot read or issue privileged Admin requests.
                    if not owner.owner_loopback(self):
                        self.send_error(403); return None
                    parts = unquote(path).split('/')
                    try:
                        if len(parts) < 4 or not re.fullmatch(r'[0-9a-f]{24}', parts[2]) or any(not owner.safe_component(p) for p in parts[3:]):
                            raise ValueError('Invalid site asset')
                        is_game = parts[1] == 'story-game'
                        site = owner.story_game(parts[2]) if is_game else owner.story_site(parts[2])
                        if not is_game and parts[3:] == ['__cinter_revision']:
                            body = hashlib.sha256((site/'site-manifest.json').read_bytes()).hexdigest().encode('ascii')
                            self.send_response(200); self.send_header('Content-Type','text/plain')
                            self.send_header('Access-Control-Allow-Origin','null')
                            self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body)))
                            self.end_headers(); return io.BytesIO(body)
                        file = site.joinpath(*parts[3:])
                        if not owner.safe_file(file):
                            raise ValueError('Site asset unavailable')
                        content = file.read_bytes() if file.suffix.lower() in ('.html','.htm') else None
                        if content is not None and is_game:
                            stream = io.BytesIO(content)
                        elif content is not None:
                            revision = hashlib.sha256((site/'site-manifest.json').read_bytes()).hexdigest()
                            # Same local, read-only sandbox; no privileged host APIs or credentials.
                            script = ('<script>(function(){var Revision='+json.dumps(revision)+';'
                                      'var Url="/story-site/'+parts[2]+'/__cinter_revision";'
                                      'setInterval(function(){if(document.hidden)return;fetch(Url,{cache:"no-store",credentials:"omit"})'
                                      '.then(function(Response){return Response.ok?Response.text():Revision;})'
                                      '.then(function(Value){if(/^[a-f0-9]{64}$/.test(Value)&&Value!==Revision)location.reload();})'
                                      '.catch(function(){});},2000);})();</script>').encode('utf-8')
                            head = re.search(br'<head(?:\s[^>]*)?>',content,re.I)
                            if head:content=content[:head.end()]+script+content[head.end():]
                            else:content+=script
                            stream = io.BytesIO(content)
                        else:
                            stream = file.open('rb')
                    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                        self.send_error(404, 'Build and stage the bound Story output first'); return None
                    self.send_response(200)
                    self.send_header('Content-Type', self.guess_type(str(file)))
                    self.send_header('Content-Length', str(len(content) if content is not None else file.stat().st_size))
                    self.send_header('Cache-Control','no-store')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Access-Control-Allow-Origin', 'null')
                    scope = 'http://' + self.headers['Host'] + '/' + parts[1] + '/' + parts[2] + '/'
                    if not is_game:
                        self.send_header('Content-Security-Policy', "sandbox allow-scripts allow-downloads; form-action 'none'; base-uri 'none'; object-src 'none'")
                    else:
                        self.send_header('Content-Security-Policy', "sandbox allow-scripts allow-downloads; default-src 'none'; script-src " + scope + " 'unsafe-inline' 'wasm-unsafe-eval'; style-src " + scope + " 'unsafe-inline'; img-src " + scope + " data: blob:; font-src " + scope + " data:; media-src " + scope + " blob: data:; connect-src " + scope + "; worker-src " + scope + " blob:; frame-src " + scope + "; form-action 'none'; base-uri 'none'; object-src 'none'")
                    self.end_headers(); return stream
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
                if owner.management:
                    private=re.fullmatch(r'/api/craftmaster/world/save/([0-9a-f]{24})',path)
                    public=re.fullmatch(r'/published/([^/]+)/Output/last-save\.zip',unquote(path)) if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') else None
                    if private or public:
                        if private and not owner.management_authorized(self):
                            self.send_error(403);return None
                        rows=[r for r in owner.management.rows.values() if r['edition']=='java' and
                            (r['id']==private.group(1) if private else Path(r['path']).name==public.group(1))]
                        if len(rows)!=1: self.send_error(404);return None
                        try:
                            from lifecycle.deployment import saved_hosted_world
                            saved=saved_hosted_world(Path(rows[0]['path']),public=bool(public))
                            if not saved: raise FileNotFoundError('No saved world')
                            archive,record=saved
                            stream=archive.open('rb')
                        except (OSError,ValueError,RuntimeError,TypeError):
                            self.send_error(404,'Saved world unavailable');return None
                        self.send_response(200);self.send_header('Content-Type','application/zip')
                        self.send_header('Content-Disposition',"attachment; filename=World.zip; filename*=UTF-8''"+quote(record['folder']+'-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime(record.get('saved_at',0)))+'.zip',safe=''))
                        self.send_header('Content-Length',str(record['bytes']));self.send_header('X-Content-Type-Options','nosniff')
                        self.send_header('Cache-Control','no-store')
                        self.end_headers();return stream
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
                    # Older hosted Atlas exports intentionally removed the download
                    # anchor. Restore the existing viewer's icon only when the owner
                    # has explicitly shared a committed snapshot; no map regeneration.
                    if '/' not in relative and relative.endswith('.htm'):
                        try:
                            html = file.read_text('utf-8')
                        except (OSError, UnicodeError):
                            self.send_error(404); return None
                        try:
                            from lifecycle.deployment import saved_hosted_world
                            if (saved_hosted_world(Path(rows[0]['path']), public=True) and
                                    'data-read-only="true"' in html and 'last-save.zip' not in html):
                                html = html.replace('</header>', '<a href="last-save.zip" download>Download Minecraft world</a></header>', 1)
                        except (OSError, ValueError, RuntimeError, TypeError):
                            pass
                        html = owner.atlas_portfolio_link(html, rows[0])
                        body = owner.atlas_admin_link(html, rows[0].get('id')).encode('utf-8')
                        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                        self.send_header('Cache-Control', 'no-store')
                        self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                    self.directory = str(snapshot)
                    self.path = '/' + quote(relative, safe='/')
                    return super().send_head()
                if owner.management and path.startswith('/published/'):
                    self.send_error(404);return None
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
                    if path in ('/', '/admin/', '/admin/login', '/bedrock-report/index.html', '/api/bedrock/report') or path in report_assets:
                        try:
                            if path == '/api/bedrock/report':
                                report = owner.hosted_inventory(owner_access=owner.owner_loopback(self),admin_access=owner.management_authorized(self))
                                if owner.management:
                                    report['authorized'] = owner.management_authorized(self)
                                    report['owner_access'] = owner.owner_loopback(self)
                                    report['publisher_access'] = owner.publisher_allowed(self)
                                body = json.dumps(report).encode('utf-8'); ctype = 'application/json'
                            elif path in report_assets:
                                asset, ctype = report_assets[path]; body = owner.hosted_report_asset(asset)
                            else:
                                body = owner.hosted_report(); ctype = 'text/html; charset=utf-8'
                                if owner.management and not owner.owner_loopback(self):
                                    body=body.replace(b'<!-- management-logout -->',b'<form class="logout-form" method="post" action="/admin/logout"><button>Logout</button></form>',1)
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
                                if state['phase'] == 'failed':
                                    if anonymous:
                                        state.pop('message', None)  # Operational diagnostics are admin-only.
                                    previous = listener.catalog.get(key, {}).get('atlas')
                                    if previous and previous.completed_atlas():
                                        state['previous_url'] = '/atlas/' + key + previous.state()['url']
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
                if (listener.management and scoped_key and live_scope is None and
                        path == owner.state().get('url') and owner.allowed(path)):
                    file = owner.root / 'Worlds' / owner.export / (owner.export + '.htm')
                    try:
                        if not owner.safe_file(file): raise OSError('Missing Atlas')
                        html = file.read_text('utf-8')
                        if current_public or listener.management_authorized(self):
                            # The existing Atlas download icon always targets the
                            # last complete save; it never triggers a fresh archive.
                            # Public permission is checked on every download request.
                            download = ('/published/' + quote(owner.world, safe='') + '/Output/last-save.zip'
                                        if current_public else '/api/craftmaster/world/save/' + scoped_key)
                            html = re.sub(r'href="[^"<>]*\.mcworld"(?=\s+download)',
                                          lambda _: 'href="' + download + '"', html, count=1)
                        html = listener.atlas_portfolio_link(html, listener.management.rows.get(scoped_key, {}))
                        body = listener.atlas_admin_link(html, scoped_key if current_public else None).encode('utf-8')
                    except (OSError, UnicodeError):
                        self.send_error(404); return None
                    self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', str(len(body))); self.end_headers(); return io.BytesIO(body)
                # Use the current authored UI/renderer pair with existing maps,
                # without requiring a conversion just to update their interface.
                viewer_asset = path.rsplit('/', 1)[-1]
                if viewer_asset in ('CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js', 'zoomify-viewer.min.js') and owner.allowed(path):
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
<script>const frame=document.querySelector('#map'),status=document.querySelector('#status');let loaded=false,busy=false;async function poll(){if(busy)return;busy=true;try{const r=await fetch('test-state',{cache:'no-store'}),s=await r.json();if(s.phase==='live'&&!loaded){loaded=true;frame.src=s.url;frame.hidden=false;status.hidden=true;}if(s.phase==='complete'){let dim='';try{const path=frame.contentWindow.location.pathname;dim=path.includes('/Nether/')?'nether':path.includes('/End/')?'end':'';}catch(_){}location.replace(s.url+(dim?'?dimension='+dim:''));}if(s.phase==='failed'){status.hidden=false;status.textContent=s.message||'Conversion failed; see the server log.';frame.hidden=true;if(s.previous_url){const link=document.createElement('a');link.href=s.previous_url;link.textContent='Open existing Atlas (may be stale)';link.style.cssText='display:block;color:#a8d5ff;margin-top:12px';status.append(link);}}}catch(e){if(!loaded)status.textContent='Waiting for the CraftMaster test preview server...';}finally{busy=false;}}setInterval(poll,1000);poll();</script></body></html>'''
                    ctype = 'text/html; charset=utf-8'
                elif unquote(path) == '/Maps/' + owner.world + '/MapPlayers.json':
                    try: body=json.dumps(map_players(owner.maps, persist=not owner.hosted)).encode('utf-8')
                    except (OSError,ValueError,TypeError): self.send_error(404);return None
                    ctype='application/json'
                elif unquote(path).startswith('/Maps/' + owner.world + '/Profiles/'):
                    name=unquote(path).rsplit('/',1)[-1]
                    try:
                        if owner.hosted and name.endswith(('.json','.png')):
                            # Public and managed GETs remain read-only. Reuse the
                            # already verified management profile cache if the
                            # world-local profile has not been populated.
                            uuid=name[:-5] if name.endswith('.json') else name[:-4]
                            directory=_profile_directory(owner.maps,uuid,create=False)
                            profile=directory/(uuid+'.json'); skin=directory/(uuid+'.png')
                            record={}; raw=None
                            if owner.safe_file(profile) and profile.stat().st_size<=4096:
                                record=json.loads(profile.read_text('utf-8'))
                            if not isinstance(record,dict): raise ValueError('Invalid world profile')
                            if record.get('skin') and owner.safe_file(skin) and 33<=skin.stat().st_size<=512*1024:
                                candidate=skin.read_bytes()
                                if candidate[:8]==b'\x89PNG\r\n\x1a\n' and candidate[12:16]==b'IHDR': raw=candidate
                            actual=record.get('name')
                            if listener.management and (not actual or raw is None):
                                try:
                                    cached_name,cached_skin=listener.management.players.atlas_cached_profile(uuid)
                                    actual=actual or cached_name; raw=raw or cached_skin
                                except (OSError,ValueError,TypeError,AttributeError): pass
                            if name.endswith('.png'):
                                if raw is None: raise ValueError('Profile skin unavailable')
                                body=raw;ctype='image/png'
                            else:
                                if not actual and raw is None and not record: raise ValueError('Profile unavailable')
                                body=json.dumps({'name':actual,'skin':'Profiles/'+uuid+'.png' if raw is not None else None}).encode('utf-8');ctype='application/json'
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
                if viewer_asset in ('CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js', 'zoomify-viewer.min.js'):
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
