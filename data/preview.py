"""Foreground localhost PFF or live ZFY preview, with HTTP byte-range support.

The process intentionally remains in the foreground. Closing it (Ctrl-C) closes
its owned HTTP service; it does not leave an orphaned background listener.
"""
from __future__ import annotations

import argparse
import io
import json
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
            if tail == ['LiveMap.json']:
                allowed = True
            elif len(tail) >= 2 and tail[0] in ('Overworld', 'Nether', 'End'):
                asset = tail[1:]
                allowed = ((len(asset) == 1 and asset[0] in ('Live Map.htm', 'LiveMap.status', 'LiveMap POIs.json', 'zoomify-viewer.min.js')) or
                           asset == [self.world + ' Zoomify', 'ImageProperties.xml'] or
                           (len(asset) == 3 and asset[0] == self.world + ' Zoomify' and
                            re.fullmatch(r'TileGroup\d+', asset[1]) and re.fullmatch(r'\d+-\d+-\d+\.png', asset[2])))
            else:
                allowed = False
        elif parts[:2] == ['Worlds', self.export] and len(parts) == 3:
            allowed = self.phase == 'complete' and parts[2] in (
                {'zoomify-viewer.min.js', self.export + '.htm', self.export + '.mcworld'} |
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

            def send_head(self):
                self.byte_range = None
                path = urlsplit(self.path).path
                if path == '/':
                    body = b'''<!doctype html><html><head><meta charset="utf-8"><title>CraftMaster Test Preview</title>
<style>html,body{margin:0;height:100%;background:#101927;color:white;font:16px system-ui}iframe{width:100%;height:100%;border:0}p{padding:20px}</style></head>
<body><p id="status">Preparing live map... the conversion will appear here.</p><iframe id="map" hidden title="CraftMaster live map"></iframe>
<script>const frame=document.querySelector('#map'),status=document.querySelector('#status');let loaded=false,busy=false;async function poll(){if(busy)return;busy=true;try{const r=await fetch('/test-state',{cache:'no-store'}),s=await r.json();if(s.phase==='live'&&!loaded){loaded=true;frame.src=s.url;frame.hidden=false;status.hidden=true;}if(s.phase==='complete'){let dim='';try{const path=frame.contentWindow.location.pathname;dim=path.includes('/Nether/')?'nether':path.includes('/End/')?'end':'';}catch(_){}location.replace(s.url+(dim?'?dimension='+dim:''));}if(s.phase==='failed'){status.hidden=false;status.textContent='Conversion failed; see the Test console.';frame.hidden=true;}}catch(e){if(!loaded)status.textContent='Waiting for the CraftMaster test preview server...';}finally{busy=false;}}setInterval(poll,1000);poll();</script></body></html>'''
                    ctype = 'text/html; charset=utf-8'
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
