"""Foreground localhost PFF or live ZFY preview, with HTTP byte-range support.

The process intentionally remains in the foreground. Closing it (Ctrl-C) closes
its owned HTTP service; it does not leave an orphaned background listener.
"""
from __future__ import annotations

import argparse
import base64
import urllib.request
import io
import json
import os
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import webbrowser
from urllib.parse import quote, unquote, urlsplit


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
        match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested)
        if not match:
            self.send_error(416, 'Unsupported byte range')
            return None
        length = path.stat().st_size
        start = int(match.group(1))
        stop = min(int(match.group(2)) if match.group(2) else length - 1, length - 1)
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
            if not isinstance(edit, dict) or set(edit) - {'key', 'name', 'color', 'number', 'order'}:
                raise ValueError('Invalid map annotation')
            key = edit.get('key')
            order_key = re.fullmatch(r'place-order:(overworld|nether|end)', key) if isinstance(key, str) else None
            if order_key:
                order = edit.get('order')
                pattern = re.compile(r'village:' + order_key.group(1) + r':-?\d{1,10}:-?\d{1,10}')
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


def map_players(folder: Path):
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
                edits = map_annotations(folder, {'key':key,'number':number})
            player['number'] = number
    return data


def _profile_directory(folder: Path, uuid: str) -> Path:
    if not _UUID.fullmatch(uuid) or any(p.is_symlink() for p in (folder,*folder.parents)) or not folder.is_dir():
        raise ValueError('Invalid player profile path')
    # An arbitrary UUID cannot be used to make the host perform remote requests.
    if not any(p['uuid'] == uuid for p in map_players(folder)['players']):
        raise ValueError('Unknown world player')
    directory = folder / 'Profiles'
    if directory.is_symlink(): raise ValueError('Linked profile directory')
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


def map_profile_skin(folder: Path, uuid: str) -> bytes:
    directory = _profile_directory(folder,uuid)
    path=directory/(uuid+'.png')
    if path.is_symlink() or not path.is_file() or path.stat().st_size>512*1024: raise ValueError('Player skin unavailable')
    return path.read_bytes()


class TestPreview:
    """One owned localhost listener, live first, final after acceptance.

    No separate renderer: the waiting shell embeds the native live map and then
    navigates to the native final HTML. Only the selected world's map assets
    and completed deliverables can be served; no Java or working LevelDB files.
    """
    def __init__(self, root: Path, world: str, export: str, *, browser: bool = True):
        self.root = root.resolve()
        self.world = world
        self.export = export
        self.browser = browser
        self.phase = 'waiting'
        self.started_ns = time.time_ns()
        self.server = None
        self.thread = None
        self.maps = self.root / 'Maps' / world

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

    def __enter__(self):
        owner = self
        class Handler(RangeHandler):
            def log_message(self, *args):
                # Tile polling must not drown out the native conversion log.
                pass

            def do_POST(self):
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
                path = urlsplit(self.path).path
                if path == '/':
                    body = b'''<!doctype html><html><head><meta charset="utf-8"><title>CraftMaster Test Preview</title>
<style>html,body{margin:0;height:100%;background:#101927;color:white;font:16px system-ui}iframe{width:100%;height:100%;border:0}p{padding:20px}</style></head>
<body><p id="status">Preparing live map... the conversion will appear here.</p><iframe id="map" hidden title="CraftMaster live map"></iframe>
<script>const frame=document.querySelector('#map'),status=document.querySelector('#status');let loaded=false,busy=false;async function poll(){if(busy)return;busy=true;try{const r=await fetch('/test-state',{cache:'no-store'}),s=await r.json();if(s.phase==='live'&&!loaded){loaded=true;frame.src=s.url;frame.hidden=false;status.hidden=true;}if(s.phase==='complete'){let dim='';try{const path=frame.contentWindow.location.pathname;dim=path.includes('/Nether/')?'nether':path.includes('/End/')?'end':'';}catch(_){}location.replace(s.url+(dim?'?dimension='+dim:''));}if(s.phase==='failed'){status.hidden=false;status.textContent='Conversion failed; see the Test console.';frame.hidden=true;}}catch(e){if(!loaded)status.textContent='Waiting for the CraftMaster test preview server...';}finally{busy=false;}}setInterval(poll,1000);poll();</script></body></html>'''
                    ctype = 'text/html; charset=utf-8'
                elif unquote(path) == '/Maps/' + owner.world + '/MapPlayers.json':
                    try: body=json.dumps(map_players(owner.maps)).encode('utf-8')
                    except (OSError,ValueError,TypeError): self.send_error(404);return None
                    ctype='application/json'
                elif unquote(path).startswith('/Maps/' + owner.world + '/Profiles/'):
                    name=unquote(path).rsplit('/',1)[-1]
                    try:
                        if name.endswith('.json'):
                            body=json.dumps(map_profile(owner.maps,name[:-5])).encode('utf-8');ctype='application/json'
                        elif name.endswith('.png'):
                            body=map_profile_skin(owner.maps,name[:-4]);ctype='image/png'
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
                    if not owner.allowed(self.path):
                        self.send_error(404)
                        return None
                    return super().send_head()
                self.send_response(200)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                return io.BytesIO(body)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(self.root)))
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
                if not owner.allowed(self.path):
                    self.send_error(404)
                    return None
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--world-dir', type=Path)
    source.add_argument('--map-dir', type=Path)
    parser.add_argument('--refresh-seconds', type=int, default=5)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    serve(args.map_dir or args.world_dir, browser=not args.no_browser,
          live=args.map_dir is not None, refresh_seconds=args.refresh_seconds)
