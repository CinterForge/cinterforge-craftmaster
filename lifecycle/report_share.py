"""Share the current world or first actual report card; no world rendering or VPS browser."""
from __future__ import annotations

import base64
import hashlib
from html import escape
import json
import os
import selectors
import signal
import time
from pathlib import Path
import re
import shutil
import struct
import tempfile

PUBLIC = 'https://cinterforge.ucreg.io/CinterForgeCraftMaster/Deployments/'
SIZE = (438, 680)


def preview_world(report):
    worlds = report.get('java_worlds', []) + report.get('worlds', [])
    selected = report.get('selected')
    if selected:
        for world in worlds:
            if world.get('id') == selected:
                return world
    return worlds[0] if worlds else None


def card_key(host):
    # Host is configured by the deployer, never taken from an untrusted header.
    if not isinstance(host, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', host):
        raise ValueError('Invalid deployment share hostname')
    return 'report-cards/' + host.lower() + '.png'


def metadata(world, url, image):
    title = world['command_name'] + ' | CinterForge CraftMaster'
    desc = 'Explore ' + world['command_name'] + ' in CraftMaster and join in Minecraft Java or Bedrock.'
    tags = {'og:type':'website', 'og:site_name':'CinterForge CraftMaster', 'og:title':title,
            'og:description':desc, 'og:url':url, 'og:image':image, 'og:image:type':'image/png',
            'og:image:width':str(SIZE[0]), 'og:image:height':str(SIZE[1]), 'og:image:alt':title}
    return ('\n' + '\n'.join(f'<meta property="{k}" content="{escape(v, quote=True)}">' for k,v in tags.items()) +
            '\n<meta name="twitter:card" content="summary_large_image">\n' +
            '\n'.join(f'<meta name="twitter:{k}" content="{escape(v, quote=True)}">' for k,v in
                      [('title',title),('description',desc),('image',image)]) + '\n')


def report_metadata(html, report, host, image_host=None):
    world = preview_world(report)
    if not host or not world: return html
    block = metadata(world, 'http://' + host + ':20330/', PUBLIC + card_key(image_host or host))
    return html.replace(b'</head>', block.encode('utf-8') + b'</head>', 1)


def share_page(world, report_url, share_url, image):
    title = escape(world['command_name'] + ' | CinterForge CraftMaster')
    url = escape(report_url, quote=True)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>'+title+'</title>'+metadata(world,share_url,image)+'</head>'
            '<body style="background:#111c29;color:#edf4fb;font:16px system-ui;text-align:center">'
            '<h1>'+title+'</h1><a href="'+url+'"><img style="max-width:90%;height:auto" width="438" height="680" src="'+escape(image,quote=True)+'" alt="'+title+'"></a>'
            '<p><a style="color:#8bdcff" href="'+url+'">Open CraftMaster report</a></p></body></html>').encode('utf-8')


def _data_url(raw, mime):
    return 'data:' + mime + ';base64,' + base64.b64encode(raw).decode('ascii')


def capture_html(root, report, icon):
    """Use the existing report markup, CSS, art and JS, with a frozen real inventory.

    Only local trusted source JS is executed. No access to the live service from
    the capture browser, and no management operation is possible.
    """
    world = preview_world(report)
    if not world: raise ValueError('No world card to capture')
    report = dict(report, java_worlds=[world] if world['edition']=='java' else [],
                  worlds=[world] if world['edition']!='java' else [], authorized=True)
    html = (root/'views/BedrockReport.html').read_text('utf-8').replace('<html lang="en">','<html lang="en" data-hosted data-management data-card-capture>',1)
    css = (root/'css/card-frames.css').read_text('utf-8').replace('../cards/WorldCard.png',_data_url((root/'cards/WorldCard.png').read_bytes(),'image/png'))
    css += '\nhtml,body{margin:0!important;padding:0!important;overflow:hidden!important;width:438px;height:680px}header,aside,footer,main h2,.group>p,main .admin-tabs,.resource-strip{display:none!important}.report-layout{display:block!important;margin:0!important;padding:0!important;width:438px!important;max-width:none!important}main{margin:0!important;padding:0!important;width:438px!important;max-width:none!important;display:block!important;overflow:visible!important}.workspace-content{padding:0!important;overflow:visible!important}.group.cf-world-grid{display:block!important;margin:0!important;padding:0!important}.group.cf-world-grid:empty{display:none!important}.group.cf-world-grid article.cf-card{width:219px!important;max-width:219px!important;zoom:2;filter:none!important;margin:0!important}'
    html = html.replace('<link rel="stylesheet" href="../css/card-frames.css">','<style>'+css+'</style>')
    icon_url = _data_url(icon,'image/png' if icon.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg') if icon else ''
    snapshot = base64.b64encode(json.dumps(report,ensure_ascii=False).encode()).decode()
    bootstrap = '''<script>
const frozen=JSON.parse(new TextDecoder().decode(Uint8Array.from(atob('''+json.dumps(snapshot)+'''),c=>c.charCodeAt(0))));
window.fetch=async(url,options)=>{if(url!='/api/bedrock/report'||options.method!=='GET')throw Error('Capture is read only');return {ok:true,json:async()=>frozen};};
window.setInterval=()=>0;
const imgSrc=Object.getOwnPropertyDescriptor(HTMLImageElement.prototype,'src');
Object.defineProperty(HTMLImageElement.prototype,'src',{...imgSrc,set(value){imgSrc.set.call(this,value.startsWith('/api/bedrock/world/icon?')?'''+json.dumps(icon_url)+''':value)}});
</script>'''
    script = (root/'client/minecraft/CinterForgeBedrockReport.js').read_text('utf-8')
    html = html.replace('<script src="/client/minecraft/CinterForgeBedrockReport.js" defer></script>',bootstrap+'<script>'+script+'</script>')
    return html.replace('<head>','<head><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:; connect-src \'none\'">',1)


def browser():
    for name in ('chromium','chromium-browser','google-chrome','google-chrome-stable','microsoft-edge'):
        found=shutil.which(name)
        if found: return found
    for name in ('Google Chrome.app/Contents/MacOS/Google Chrome','Chromium.app/Contents/MacOS/Chromium','Microsoft Edge.app/Contents/MacOS/Microsoft Edge','Brave Browser.app/Contents/MacOS/Brave Browser'):
        path=Path('/Applications')/name
        if path.is_file(): return str(path)
    raise RuntimeError('Report card capture needs an existing Chrome, Chromium, Edge or Brave browser; no browser was installed automatically')


def _capture_browser(executable, html, scratch):
    """Talk to the existing Chromium browser over its private DevTools pipe.

    No browser automation package, debugging TCP port, or public/local HTTP
    server. The browser receives only the self-contained trusted document.
    """
    import fcntl
    def pipe():
        a,b=os.pipe()
        try: return (fcntl.fcntl(a,fcntl.F_DUPFD_CLOEXEC,10), fcntl.fcntl(b,fcntl.F_DUPFD_CLOEXEC,10))
        finally: os.close(a);os.close(b)
    incoming,send=pipe();receive,outgoing=pipe()
    args=[executable,'--headless','--no-first-run','--no-default-browser-check',
          '--disable-background-networking','--disable-dev-shm-usage','--disable-gpu',
          '--remote-debugging-pipe','--user-data-dir='+str(scratch/'Profile'),'about:blank']
    pid=None;buffer=b'';seq=0;deadline=time.monotonic()+35
    try:
        with (scratch/'browser.log').open('wb') as log:
            actions=[(os.POSIX_SPAWN_DUP2,log.fileno(),1),(os.POSIX_SPAWN_DUP2,log.fileno(),2),
                     (os.POSIX_SPAWN_DUP2,incoming,3),(os.POSIX_SPAWN_DUP2,outgoing,4)]
            # Duplicating the pipe handles to 3 and 4 is Chromium's documented
            # transport. All original descriptors are close-on-exec.
            pid=os.posix_spawn(executable,args,os.environ.copy(),file_actions=actions,setpgroup=0)
        os.close(incoming);incoming=None;os.close(outgoing);outgoing=None
        os.set_blocking(send,False)
        with selectors.DefaultSelector() as sel, selectors.DefaultSelector() as writable:
            writable.register(send,selectors.EVENT_WRITE)
            sel.register(receive,selectors.EVENT_READ)
            def call(method,params=None,session=None):
                nonlocal seq,buffer
                seq+=1; request={'id':seq,'method':method,'params':params or {}}
                if session: request['sessionId']=session
                data=json.dumps(request).encode()+b'\0'
                while data:
                    if not writable.select(max(0,deadline-time.monotonic())): raise RuntimeError('Report card browser timed out')
                    try: n=os.write(send,data)
                    except BlockingIOError: continue
                    data=data[n:]
                while True:
                    while b'\0' in buffer:
                        line,buffer=buffer.split(b'\0',1)
                        if not line: continue
                        msg=json.loads(line)
                        if msg.get('id')!=seq: continue
                        if 'error' in msg: raise RuntimeError('Report card browser: '+str(msg['error'].get('message','command failed')))
                        return msg['result']
                    if not sel.select(max(0,deadline-time.monotonic())): raise RuntimeError('Report card browser timed out')
                    part=os.read(receive,65536)
                    if not part: raise RuntimeError('Report card browser closed unexpectedly')
                    buffer+=part
                    if len(buffer)>32*1024**2: raise RuntimeError('Oversized report card browser response')
            target=call('Target.createTarget',{'url':'about:blank'})['targetId']
            session=call('Target.attachToTarget',{'targetId':target,'flatten':True})['sessionId']
            call('Page.enable',session=session)
            call('Emulation.setDeviceMetricsOverride',{'width':SIZE[0],'height':SIZE[1],'deviceScaleFactor':1,'mobile':False},session)
            frame=call('Page.getFrameTree',session=session)['frameTree']['frame']['id']
            call('Page.setDocumentContent',{'frameId':frame,'html':html},session)
            expression="""(async()=>{for(let i=0;i<100;i++){const card=document.querySelector('article.cf-card');if(card){await document.fonts.ready;await Promise.all([...card.querySelectorAll('img')].map(img=>img.decode()));const r=card.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,title:card.querySelector('h3').textContent};}await new Promise(r=>setTimeout(r,50));}throw Error('First report card missing');})()"""
            result=call('Runtime.evaluate',{'expression':expression,'awaitPromise':True,'returnByValue':True},session)
            if 'exceptionDetails' in result: raise RuntimeError('First report card did not render')
            rect=result['result'].get('value',{})
            if (rect.get('width'),rect.get('height'))!=SIZE or not rect.get('title'):
                raise RuntimeError('Unexpected first report card layout')
            image=call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':True,
                'clip':{'x':rect['x'],'y':rect['y'],'width':SIZE[0],'height':SIZE[1],'scale':1}},session)['data']
            return base64.b64decode(image,validate=True)
    finally:
        for fd in (incoming,send,receive,outgoing):
            if fd is not None: os.close(fd)
        if pid is not None:
            # Close the dedicated disposable browser, never the user's browser.
            try: os.killpg(pid,signal.SIGTERM)
            except ProcessLookupError: pass
            for _ in range(20):
                if os.waitpid(pid,os.WNOHANG)[0]: break
                time.sleep(.05)
            else:
                try: os.killpg(pid,signal.SIGKILL)
                except ProcessLookupError: pass
                os.waitpid(pid,0)


def capture(driver, report, icon):
    if os.name != 'posix': raise RuntimeError('Report card capture requires a macOS or Linux publisher')
    work=driver.ROOT/'Intermediates/Deployment';work.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ReportCard-',dir=work) as tmp:
        scratch=Path(tmp)
        html=capture_html(driver.REPO/'data/BedrockReport',report,icon)
        driver.say('Rendering server preview card: '+preview_world(report)['command_name'])
        raw=_capture_browser(browser(),html,scratch)
        if raw[:16]!=b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' or struct.unpack('>II',raw[16:24])!=SIZE:
            raise RuntimeError('Unexpected report card screenshot dimensions')
        return raw
