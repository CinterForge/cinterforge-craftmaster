/* CraftMaster atlas: Minecraft world metadata, POIs, controls and presentation. */
(() => {
    'use strict';
    const mapCanvas = document.querySelector('#map');
    let atlasEditor = null;
    if (!mapCanvas)
        return;
    if (!window.CinterForgeMap)
        throw Error('CinterForge map renderer missing');
    const live = !!mapCanvas.dataset.zfy;
    const standalone = mapCanvas.dataset.readOnly === "true";
    const requestedDimension = new URLSearchParams(location.search).get('dimension') || 'overworld';
    const links = [...document.querySelectorAll('[data-dimension]')];
    const selected = links.find(link => link.dataset.dimension === requestedDimension) || links[0];
    if (selected)
        selected.setAttribute('aria-current', 'page');
    const packedMapURL = selected?.dataset.pff || mapCanvas.dataset.pff;
    if (!live && !packedMapURL)
        return;
    const mapBase = selected?.dataset.mapBase || mapCanvas.dataset.mapBase || (live ? "./" : ""), dimensionName = live ? decodeURIComponent(location.pathname.split("/").slice(-2, -1)[0] || "Overworld").toLowerCase() : (selected?.dataset.dimension || requestedDimension);
    const liveMapURL = mapCanvas.dataset.zfy, statusElement = document.querySelector('#status'), mapContext = mapCanvas.getContext('2d');
    let normalStatus = statusElement?.textContent || '', tpStatusTimer = 0, gpsFollow = '', gpsText = '';
    const statusText = () => gpsFollow ? gpsText : normalStatus;
    const showStatus = t => {
        normalStatus = t;
        if (statusElement && !statusElement.dataset.tp)
            statusElement.textContent = statusText();
    };
    function showTeleportStatus(text, duration = 0) {
        clearTimeout(tpStatusTimer);
        if (!statusElement) return;
        if (text) { statusElement.dataset.tp = 'true'; statusElement.textContent = text; }
        else { delete statusElement.dataset.tp; statusElement.textContent = statusText(); }
        if (duration) tpStatusTimer = setTimeout(() => showTeleportStatus(''), duration);
    }
    let worldPointsOfInterest = null, liveState = 'waiting', lastTiles = 0, refreshing = false;
    const map = CinterForgeMap.create({
        canvas: mapCanvas, pff: packedMapURL, zfy: liveMapURL, background: '#e8d6a9', onStatus: showStatus, onDraw: () => {
            drawWorldPOIs();
            drawActiveRegion();
            drawNavigator();
            drawVillagePreview();
            focusFromURL();
        }
    });
    const draw = map.draw;
    // Shared masthead for existing and newly exported live/final maps.
    function dimensionThumb(link, label, src) {
        link.classList.add('map-dimension');
        link.style.cssText = 'display:inline-flex;align-items:center;gap:8px;white-space:nowrap';
        const im = document.createElement('img');
        im.alt = '';
        im.width = 48;
        im.height = 36;
        im.style.cssText = 'object-fit:contain;background:#c4a876;border:1px solid #ad946a;border-radius:2px';
        im.src = src;
        const text = document.createElement('span');
        text.textContent = label;
        text.style.cssText = 'padding:0;color:inherit';
        link.replaceChildren(im, text);
        return im;
    }
    function polishHeader() {
        const header = document.querySelector('header');
        if (!header)
            return;
        header.classList.add('atlas-header');
        const old = header.querySelector('h1,strong');
        const title = document.createElement('h1');
        const world = live ? decodeURIComponent(liveMapURL).replace(/ Zoomify$/, '') : old?.textContent || 'World map';
        title.textContent = live ? (world.match(/\(([^()]*)\)\s*$/)?.[1] || world) : world;
        title.style.cssText = 'font:600 clamp(24px,3vw,38px)/1.1 Georgia,serif;letter-spacing:.025em;margin:0;color:#47321f';
        const brand = document.createElement('div');
        brand.style.cssText = 'display:flex;align-items:center;gap:12px;margin-right:auto;min-width:0';
        const logo = document.createElement('img');
        logo.src = 'data:image/png;base64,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';
        logo.alt = 'CinterForge';
        logo.width = 36;
        logo.height = 48;
        logo.style.cssText = 'object-fit:contain;flex-shrink:0';
        const logoLink = document.createElement('a');
        logoLink.href = 'https://cinterforge.com/downloads';
        logoLink.setAttribute('aria-label', 'CinterForge downloads');
        logoLink.style.cssText = 'display:flex;padding:0;border:0!important;background:transparent!important;box-shadow:none';
        logoLink.append(logo);
        const worldStats = document.createElement('div');
        worldStats.className = 'atlas-world-stats';
        worldStats.hidden = true;
        worldStats.setAttribute('aria-label', 'World statistics');
        brand.append(logoLink, title, worldStats);
        if (old)
            old.replaceWith(brand);
        else
            header.prepend(brand);
        for (const id of ['zoom-in', 'zoom-out', 'zoom-fit'])
            document.getElementById(id)?.remove();
        for (const link of links) {
            const label = link.textContent.trim();
            if (link.dataset.pff)
                dimensionThumb(link, label, link.dataset.pff.replace(/\.pff$/i, '.png'));
        }
        const download = header.querySelector('a[data-java-world],a[download]');
        if (download) {
            const hostedSnapshot = standalone && /^\/published\/[^/]+\/Output\//.test(location.pathname);
            if (hostedSnapshot) download.href = 'last-save.zip';
            const publishedWorld = standalone && !hostedSnapshot && download.dataset.javaWorld;
            const label = (publishedWorld || hostedSnapshot) ? 'Download complete Java save (including CraftMaster data)' : 'Download Minecraft world';
            download.setAttribute('aria-label', label);
            download.title = label;
            if (publishedWorld) {
                let pending = false;
                download.addEventListener('click', async event => {
                    event.preventDefault();
                    if (pending) return;
                    pending = true;
                    download.setAttribute('aria-busy', 'true');
                    try {
                        const response = await fetch('../../catalog.json', { cache: 'no-store' });
                        if (!response.ok) throw new Error('World catalog unavailable (HTTP ' + response.status + ')');
                        const catalog = await response.json();
                        const entry = Object.prototype.hasOwnProperty.call(catalog.worlds || {}, publishedWorld) ? catalog.worlds[publishedWorld] : null;
                        if (catalog.schema !== 'cinterforge.craftmaster.java-catalog.v1' ||
                            !entry || !/^[a-f0-9]{64}$/.test(entry.sha256) ||
                            entry.archive !== entry.sha256 + '.zip' ||
                            !Number.isSafeInteger(entry.bytes) || entry.bytes <= 0)
                            throw new Error('No verified published Java save for ' + publishedWorld);
                        const link = document.createElement('a');
                        link.href = '../' + entry.archive;
                        link.download = publishedWorld + '.zip';
                        document.body.append(link);
                        link.click();
                        link.remove();
                    } catch (error) {
                        window.alert('Java save download unavailable: ' + error.message);
                    } finally {
                        pending = false;
                        download.removeAttribute('aria-busy');
                    }
                });
            }
            download.style.cssText = 'display:inline-flex;align-items:center;justify-content:center;width:40px;height:40px;padding:0';
            download.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg>';
        }
    }
    polishHeader();
    function copyServerAddress(address, label) {
        const field = document.createElement('textarea');
        field.value = address; field.style.cssText = 'position:fixed;left:-9999px;top:0';
        document.body.append(field); field.select();
        let copied = false;
        try { copied = document.execCommand('copy'); } catch (_) { } finally { field.remove(); }
        if (!copied) window.prompt('Copy ' + label + ' server address', address);
        return copied;
    }
    // Only the managed VPS Atlas advertises live game addresses, never public R2 snapshots.
    if (!standalone && /^\/atlas\//.test(location.pathname)) {
        fetch('/api/bedrock/report', { cache: 'no-store' }).then(r => r.ok ? r.json() : null).then(report => {
            const addresses = report?.server_addresses, header = document.querySelector('header');
            if (!addresses || !header) return;
            let anchor = header.querySelector('a[data-java-world],a[download]');
            for (const edition of ['java', 'bedrock']) {
                const configured = addresses[edition]; if (!configured) continue;
                const address = location.hostname + (edition === 'java' ? ':25565' : ':19132');
                const label = edition === 'java' ? 'Java' : 'Bedrock';
                const button = document.createElement('button'); button.type = 'button';
                button.title = 'Copy ' + label + ' server address: ' + address; button.setAttribute('aria-label', button.title);
                button.style.cssText = 'display:inline-flex;align-items:center;justify-content:center;gap:2px;padding:4px 6px;min-height:32px';
                button.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>' + (edition === 'java' ? 'J' : 'B');
                button.addEventListener('click', () => { if (copyServerAddress(address, label)) showStatus('Copied ' + label + ': ' + address); });
                if (anchor) anchor.after(button); else header.append(button); anchor = button;
            }
        }).catch(() => { });
    }
    // World-local optional music. The same audio element is reused across
    // tracks (important for WebKit's per-element autoplay permission).
    function createSoundtrack() {
        const header = document.querySelector('header');
        if (!header || location.protocol === 'file:') return { setLiveState() { } };
        const terminalMap = /^\/craftmaster-map\/[0-9a-f]{32}\//.test(location.pathname);
        const base = new URL((standalone ? './' : terminalMap ? '../' : live ? '../../../' : '../../') + 'Sounds/', location.href);
        const names = ['Atlas.mp3', 'Updating.mp3'];
        const audio = new Audio(); audio.loop = true; audio.preload = 'none';
        const button = document.createElement('button'); button.type = 'button'; button.hidden = true;
        const preference = 'cinterforge.atlas.music.muted';
        // Final/live managed URLs share the same session position.
        const positionKey = 'cinterforge.atlas.music.position:' + base.href.replace(/\/live\/Sounds\/$/, '/Sounds/');
        const experienceKey = positionKey + ':started';
        // Every public page load and every explicit browser reload is a new
        // experience. Only automatic managed live/final navigation resumes it.
        const navigationType = window.performance?.getEntriesByType?.('navigation')?.[0]?.type;
        const freshExperience = standalone || navigationType === 'reload' ||
            (navigationType === undefined && window.performance?.navigation?.type === 1);
        let muted = true, position = 0;
        try { muted = localStorage.getItem(preference) !== 'false'; } catch (_) { }
        try {
            if (freshExperience) {
                sessionStorage.setItem(positionKey, '0');
                sessionStorage.setItem(experienceKey, 'true');
            } else {
                position = Number(sessionStorage.getItem(positionKey)) || 0;
            }
        } catch (_) { }
        let tracks = [], current = '', updating = null, liveUpdating = false;
        let blocked = false, failed = '', generation = 0, pending = false, loading = false, leaving = false;
        function visible() {
            if (leaving || document.hidden) return false;
            if (window.parent === window) return true;
            // A native Terminal frame has a different origin. Do not read its DOM.
            try {
                if (!document.referrer || new URL(document.referrer).origin !== location.origin) return true;
                if (window.frameElement && !window.frameElement.getClientRects().length) return false;
            } catch (_) { }
            return true;
        }
        function remember() {
            if (current === names[0] && audio.readyState >= 1 && Number.isFinite(audio.currentTime)) {
                position = audio.currentTime;
                try { sessionStorage.setItem(positionKey, String(position)); } catch (_) { }
            }
        }
        function label() {
            button.hidden = !tracks.length;
            button.textContent = muted || blocked || failed === current && !!current ? '🔇' : '🔊';
            button.title = muted ? 'Unmute music' : blocked ? 'Play music' : failed === current && current ? 'Retry music' : 'Mute music';
            button.setAttribute('aria-label', button.title);
            button.setAttribute('aria-pressed', String(!muted && !blocked && !(failed === current && current)));
        }
        function sync() {
            const wanted = (updating === null ? liveUpdating : updating) ? names[1] : names[0];
            const next = tracks.includes(wanted) ? wanted : '';
            if (next !== current) {
                remember(); audio.pause(); generation++; pending = false; blocked = false; failed = '';
                current = next;
                if (next) audio.src = new URL(next, base).href;
                else { audio.removeAttribute('src'); audio.load(); }
            }
            if (!current || muted || !visible()) {
                remember(); audio.pause(); label(); return;
            }
            if (!blocked && failed !== current && !pending && audio.paused) {
                const token = generation; pending = true;
                // The play call itself is synchronous with a user gesture when
                // invoked from the speaker button or first map interaction.
                Promise.resolve(audio.play()).then(() => {
                    if (token !== generation) return;
                    pending = false; if (muted || !visible()) audio.pause(); label();
                }).catch(error => {
                    if (token !== generation) return;
                    pending = false;
                    if (error?.name === 'NotAllowedError') blocked = true;
                    else if (error?.name !== 'AbortError') failed = current;
                    label();
                });
            }
            label();
        }
        audio.addEventListener('loadedmetadata', () => {
            if (current === names[0] && position > 0 && Number.isFinite(audio.duration)) {
                try { audio.currentTime = position % audio.duration; } catch (_) { }
            }
        });
        audio.addEventListener('error', () => { failed = current; pending = false; label(); });
        button.addEventListener('click', () => {
            if (blocked || failed === current && current) {
                if (failed === current) { failed = ''; audio.load(); }
                muted = false; blocked = false;
            } else muted = !muted;
            if (muted) stopPlaceTour();
            else startPlaceTour();
            try { localStorage.setItem(preference, String(muted)); } catch (_) { }
            sync();
        });
        header.append(button);
        function gesture(event) {
            if (event.target === button || muted || !blocked) return;
            blocked = false; sync();
        }
        document.addEventListener('click', gesture);
        document.addEventListener('keydown', gesture);
        document.addEventListener('visibilitychange', sync);
        window.addEventListener('pagehide', () => { leaving = true; remember(); audio.pause(); });
        window.addEventListener('pageshow', () => { leaving = false; sync(); });
        async function inventory() {
            if (loading) return;
            loading = true;
            try {
                const response = await fetch(new URL('Tracks.json', base), { cache: 'no-store' });
                if (!response.ok) throw Error('Soundtrack unavailable');
                const data = await response.json();
                tracks = names.filter(name => Array.isArray(data.tracks) && data.tracks.includes(name));
                updating = typeof data.updating === 'boolean' ? data.updating : null;
                sync();
            } catch (_) {
                // Missing optional audio or an unavailable status endpoint must
                // never keep update music playing indefinitely.
                tracks = []; updating = null; sync();
            } finally { loading = false; }
        }
        void inventory();
        if (!standalone) setInterval(inventory, 1000);
        // A hidden iframe does not necessarily receive visibilitychange.
        setInterval(sync, 1000);
        return { setLiveState(value) { liveUpdating = value; sync(); } };
    }
    const soundtrack = createSoundtrack();
    const atlasStyle = document.createElement('style');
    atlasStyle.textContent = `
dialog::backdrop{background:rgba(39,29,16,.62)}
html,body{height:100%;overflow:hidden;background:#e9d7ae!important;color:#47321f!important;font:14px Georgia,serif!important}
main{height:100%;min-height:0;overflow:hidden}main>header,main>footer{flex:none}
.atlas-body{display:flex;flex:1 1 0;min-height:0;min-width:0;overflow:hidden}
.atlas-map-pane{position:relative;display:flex;flex:1 1 0;min-width:0;min-height:0;overflow:hidden;padding-right:12px;box-sizing:border-box}
.atlas-map-pane>#map{width:0;min-width:0;height:100%;min-height:0;flex:1 1 0}
.atlas-divider{flex:0 0 9px;align-self:stretch;position:relative;cursor:col-resize;touch-action:none;outline-offset:-2px;background:#e9d7ae;border-left:1px solid #b69b6a;border-right:1px solid #b69b6a;box-sizing:border-box}
.atlas-divider::after{content:'';position:absolute;left:2px;right:2px;top:calc(50% - 18px);height:36px;border-left:1px solid #a58a57;border-right:1px solid #a58a57}
.atlas-divider:hover,.atlas-divider:focus-visible,.atlas-divider.dragging{background:#d1b681}
.atlas-right{display:flex;flex-direction:column;flex:0 0 auto;min-width:0;min-height:0;overflow:hidden;box-sizing:border-box;padding:10px 12px;background:linear-gradient(115deg,#e9d7ac,#f4e7c6 48%,#e6d1a0)}
.atlas-right>*{flex-shrink:0;min-width:0}
.atlas-right>.atlas-village-map{display:block;flex:none;width:100%;height:auto;min-height:0;max-height: min(25vh,260px);object-fit:contain;background:#e8d6a9}
.atlas-right button[aria-pressed=true],.atlas-overlay-bar button[aria-pressed=true]{background:#cbb180!important;border-color:#795b36!important;box-shadow:inset 0 0 0 1px #795b36}
.atlas-right button{padding:3px 6px;line-height:1.2}
.atlas-right .atlas-controls{margin:3px 0!important;flex-wrap:wrap}
.atlas-overlay-bar{display:flex;align-items:center;flex-wrap:wrap;gap:4px;flex:none;min-width:0;padding:5px 14px;background:#e6d2a6;border-top:1px solid #b69b6a;box-sizing:border-box}
.atlas-overlay-bar button{font-size:12px;padding:3px 6px;line-height:1.2;white-space:nowrap}
.atlas-map-controller{display:flex;align-items:center;gap:4px;flex-wrap:wrap;flex:none;max-width:100%;padding-right:8px;margin-right:4px;border-right:1px solid #b69b6a;box-sizing:border-box}
.atlas-map-controller button{min-width:27px;min-height:26px;font-size:15px;font-weight:bold;text-align:center}
.atlas-map-controller button:last-child{font-size:12px;font-weight:normal}
.atlas-layer-controls{display:flex;align-items:center;flex:1 1 240px;flex-wrap:wrap;gap:4px;min-width:0}
.atlas-right .atlas-results{flex:1 1 0;min-height:0;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;padding-right:6px;box-sizing:border-box}
.atlas-result{display:flex;align-items:center;gap:6px;min-width:0;padding:4px 0;border-bottom:1px solid #c6b18a}
.atlas-result-text{flex:1 1 0;min-width:0;overflow-wrap:anywhere}
.atlas-result-text>button{max-width:100%}
.atlas-result-location{font-size:11px;line-height:1.2;overflow-wrap:anywhere;margin-top:2px}
.atlas-result-actions{display:flex;flex:none;align-items:center;gap:3px}
.atlas-result-actions button{white-space:nowrap;font-size:11px;padding:3px 5px}
.atlas-results.signs .atlas-result-actions{flex-direction:column;align-items:stretch}
.atlas-sign{display:grid;grid-template-rows:repeat(4,1fr);background:repeating-linear-gradient(0deg,#b88b53 0px,#b88b53 13px,#a77a45 14px,#c29a61 15px);border:1px solid #805d36;border-radius:2px;padding:3px 4px;text-align:center;box-sizing:border-box;min-width:0;color:#352719;font:12px/1.2 monospace}
.atlas-sign span{display:block;min-height:1.2em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.atlas-right .atlas-pages{flex:none;margin:6px 0 0!important}
@media(max-height:520px){.atlas-right{overflow-y:auto}.atlas-right .atlas-results{flex:1 0 72px}.atlas-right>.atlas-village-map{max-height:20vh}}
.atlas-header{display:flex;align-items:center;gap:10px;padding:12px 18px;background:radial-gradient(ellipse at 45% 0%,#f9edce,#e5cfa0)!important;border-bottom:2px solid #a58a57;flex-wrap:wrap;box-shadow:0 2px 5px #5e432a33}
button,a{background:#f1e3c0!important;color:#523b25!important;border:1px solid #b59a6c!important;border-radius:4px!important;font:inherit;box-shadow:0 1px 2px #684e2d18}
button:hover,a:hover{background:#e2ca96!important}button:disabled{opacity:.55;cursor:default}a[aria-current=page]{background:#cbb180!important;border-color:#795b36!important;box-shadow:inset 0 0 0 1px #795b36}
nav{display:flex;align-items:center;gap:6px;flex-wrap:wrap}nav span{color:#614a30!important}#status{color:#614a30!important}aside p{color:#786142;font-style:italic}aside button{padding:6px 8px}aside input[type=color]{border:1px solid #aa9066;background:#e6d2a6;border-radius:4px}#map{background:#e8d6a9}
.place-row{margin:2px 0!important;gap:4px!important}.place-row button{padding:2px 5px!important;line-height:1.15}.place-row input[type=color]{width:23px!important;height:19px!important}.atlas-nav{position:absolute;left:16px;top:16px;width:176px;max-width:32%;background:#efdfb7;border:1px solid #8e7045;padding:7px;box-shadow:0 3px 12px #46311f55;z-index:2;border-radius:3px;box-sizing:border-box}.atlas-nav canvas{display:block;width:100%;height:104px;min-height:0;cursor:crosshair;touch-action:none}.atlas-nav figcaption{font:italic 12px Georgia,serif;text-align:center;margin-top:4px;color:#62492d}
`;
    atlasStyle.textContent += `
.mobile-atlas-tools{display:none}
.atlas-world-stats{font:13px/1.35 Georgia,serif;color:#614a30;white-space:nowrap}
@media(max-width:760px),(pointer:coarse) and (max-width:1100px){.atlas-world-stats{display:none!important}}
@media(max-width:760px){
html,body{height:100%;height:100dvh}main{height:100%;height:100dvh}
.atlas-header{gap:5px;padding:6px 8px;max-height:28dvh;overflow:auto;box-shadow:none}
.atlas-header>div:first-child{gap:6px!important;min-width:0;flex:1 1 100%}
.atlas-header h1{font-size:22px!important;overflow-wrap:anywhere}
.atlas-header>div:first-child img{width:24px;height:32px}
.atlas-header nav{gap:4px;flex-wrap:nowrap;overflow-x:auto;max-width:100%}
.atlas-header nav .map-dimension{display:flex;align-items:center;gap:3px;flex:none;min-height:34px;padding:4px 6px!important}
.atlas-header nav .map-dimension img{width:30px;height:22px}
.atlas-header button,.atlas-header>a{min-height:36px;padding:5px 8px!important;font-size:12px}
.atlas-body{position:relative;display:block;flex:1 1 0;overflow:hidden}
.atlas-map-pane{position:absolute;inset:0;padding:0;width:100%;height:100%}
.atlas-divider{display:none}
.atlas-body>.atlas-sidebar,.atlas-body>.atlas-right{display:none;position:absolute;inset:0 0 0 auto;width:min(100%,360px)!important;max-width:100%!important;height:100%;z-index:5;overflow:auto;box-shadow:-4px 0 14px #4b331955}
.atlas-body[data-mobile-panel=places]>.atlas-sidebar,.atlas-body[data-mobile-panel=search]>.atlas-right{display:flex;flex-direction:column}
.atlas-body[data-mobile-panel=places]>.atlas-sidebar{display:block}
.atlas-right .atlas-results{min-height:96px;flex:1 1 96px}
.atlas-nav{left:8px;top:8px;width:92px;max-width:28%;padding:3px}.atlas-nav canvas{height:60px}.atlas-nav figcaption{font-size:10px;margin-top:2px}
.atlas-overlay-bar{padding:5px 6px;gap:4px;display:flex;flex-direction:column;align-items:stretch}
.atlas-map-controller{flex:0 0 auto;flex-wrap:nowrap;margin:0;padding:0;border:0;justify-content:center;gap:4px}
.atlas-map-controller button{flex:1;min-width:0;min-height:36px;padding:3px}
.mobile-atlas-tools{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}
.mobile-atlas-tools button{min-height:36px;font-weight:600}
.atlas-layer-controls{display:none;flex:none;max-height:18dvh;overflow:auto}
.atlas-overlay-bar[data-mobile-layers=open] .atlas-layer-controls{display:flex}
main>footer{font-size:11px;padding:0 6px!important;min-height:26px;gap:5px;overflow:hidden}
#status[data-tp]{flex:1;white-space:normal!important;overflow:visible!important}#status[data-tp]+span{display:none}
#status{padding:4px 0!important;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}main>footer>span{white-space:nowrap;margin-left:0!important}
}
`;
    // GPS is a map-only presentation, independent of viewport orientation.
    atlasStyle.textContent += `
main[data-gps=active]>header,main[data-gps=active]>footer,main[data-gps=active]>.atlas-overlay-bar,
main[data-gps=active] .atlas-body>.atlas-sidebar,main[data-gps=active] .atlas-body>.atlas-right,
main[data-gps=active] .atlas-body>.atlas-divider{display:none!important}
main[data-gps=active] .atlas-map-pane{padding:0!important}
main[data-gps=active] .atlas-nav{left:max(8px,env(safe-area-inset-left));top:max(8px,env(safe-area-inset-top));width:clamp(132px,24vw,210px);max-width:40%;padding:5px;pointer-events:none}
main[data-gps=active] .atlas-nav canvas{height:auto;aspect-ratio:320/208}
main[data-gps=active] .atlas-nav figcaption{font-size:13px;font-style:normal;font-weight:600;overflow-wrap:anywhere}
.atlas-player-fallback{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;flex-shrink:0;font-weight:700;background:#e5cfa2;color:#59432c;border:1px solid #b69b6a;box-sizing:border-box}
.atlas-villager-face{display:inline-block;width:19px;height:19px;vertical-align:middle;margin-right:6px;image-rendering:pixelated;background:linear-gradient(#795e43,#795e43) center 65%/4px 7px no-repeat,linear-gradient(#355e39,#355e39) 25% 39%/4px 3px no-repeat,linear-gradient(#355e39,#355e39) 75% 39%/4px 3px no-repeat,#c7ac82;border:1px solid #614a30;box-sizing:border-box}
.atlas-player-presence{flex-shrink:0;font:600 11px/1.2 system-ui,sans-serif;white-space:nowrap;color:#665c50}
.atlas-player-presence[data-state=online]{color:#226b36}
.atlas-player-swatch{width:14px;height:14px;box-sizing:border-box;flex-shrink:0;border-radius:50%;border:2px solid var(--player-color);position:relative}
.atlas-player-swatch[data-state=online]{background:var(--player-color);box-shadow:0 0 0 2px #fff8}
.atlas-player-swatch[data-state=online]::after{content:'';position:absolute;right:-4px;bottom:-3px;width:7px;height:7px;border:1px solid #fff;border-radius:50%;background:#259545}
.atlas-player-swatch:not([data-state=online]){opacity:.55}
.atlas-player-name:not([data-state=online]){color:#746b60}
.atlas-gps-state{display:none;text-align:center;font:600 11px/1.25 system-ui,sans-serif;color:#3e5e31;margin-top:3px;overflow-wrap:anywhere}
main[data-gps=active] .atlas-gps-state{display:block}
.atlas-gps-zoom{display:none;position:absolute;right:max(12px,env(safe-area-inset-right));bottom:max(12px,env(safe-area-inset-bottom));z-index:5;flex-direction:column;gap:6px}
main[data-gps=active] .atlas-gps-zoom{display:flex}
.atlas-gps-zoom button{width:48px;height:48px;padding:0;border:1px solid #967b50;border-radius:8px;background:#f4e7c6;color:#47321f;font:600 27px/1 system-ui,sans-serif;box-shadow:0 2px 8px #392b2140;touch-action:manipulation;cursor:pointer}
.atlas-gps-zoom button:active{background:#d9c292}

@media(orientation:landscape) and (max-height:520px){main[data-gps=active] .atlas-nav{width:clamp(112px,20vw,170px);max-width:32%}main[data-gps=active] .atlas-nav canvas{max-height:25dvh;object-fit:contain}}
`;
    document.head.append(atlasStyle);
    const palette = ['#f97316', '#38bdf8', '#a3e635', '#f472b6', '#a78bfa', '#facc15', '#2dd4bf', '#fb7185'];
    let worldOrigin = null, places = [], people = [], annotations = {}, metadataBusy = false, metadataKey = '', mapRoot = '';
    const profiles = new Map(), profileRetry = new Map();
    let editable = false, editing = false, selectedVillage = '', worldPOIs = [], searchKey = '', worldFolder = '';
    const managedAtlas = /^\/atlas\/[0-9a-f]{24}\//.test(location.pathname);
    const gpsScope = location.pathname.match(/^\/atlas\/[0-9a-f]{24}\//)?.[0];
    const livePeople = new Map(), connectedPeople = new Map();
    let gpsScale = 0, gpsBusy = false, gpsSeen = 0, gpsAnimation = 0, gpsReleased = -Infinity, presenceKnown = false;
    const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    let unavailableEditions = new Set();
    const presence = p => p.online || p.connected ? 'online' : presenceKnown && !unavailableEditions.has(p.edition || 'java') ? 'offline' : 'unknown';
    const gpsPointers = new Set();
    if (managedAtlas && !live) {
        const params = new URLSearchParams(location.search);
        gpsFollow = params.get('gps') || ''; gpsScale = Number(params.get('gpsScale')) || 0;
        if (gpsFollow) gpsText = 'GPS — Finding player…';
    }
    function normalizedDimension(value) {
        return ({overworld:'overworld','minecraft:overworld':'overworld','0':'overworld',nether:'nether',the_nether:'nether','minecraft:nether':'nether','minecraft:the_nether':'nether','-1':'nether',end:'end',the_end:'end','minecraft:end':'end','minecraft:the_end':'end','1':'end'})[String(value)] || null;
    }
    function playerLiveId(p) { return p.edition + ':' + p.name.toLowerCase(); }
    function displayedPeople() {
        const result = people.map(p => ({ ...p }));
        for (const [id, p] of livePeople) {
            // Match Java's existing saved name only if unique; Bedrock and Java
            // identities remain distinct. Never write synthetic IDs to save edits.
            const matches = p.edition === 'java' ? result.filter(q => !q.liveId && q.playerName?.toLowerCase() === p.name.toLowerCase()) : [];
            const fields = { liveId: id, online: p.online, hasPosition: true, dimension: p.dimension, posX: p.x, posY: p.y, posZ: p.z, yaw: p.yaw, edition: p.edition };
            if (matches.length === 1) Object.assign(matches[0], fields);
            else result.push({ uuid: 'live:' + id, playerName: p.name, liveOnly: true, ...fields });
        }
        for (const [id, p] of connectedPeople) {
            const matches = result.filter(q => q.liveId === id || (!q.liveId && (q.edition || 'java') === p.edition && q.playerName?.toLowerCase() === p.name.toLowerCase()));
            if (matches.length === 1) Object.assign(matches[0], { connected: true });
            else result.push({ uuid: 'live:' + id, playerName: p.name, edition: p.edition, liveId: id, liveOnly: true, connected: true, hasPosition: false });
        }
        return result;
    }
    function gpsMessage(text) { gpsText = text; if (statusElement && !statusElement.dataset.tp) statusElement.textContent = text; }
    function syncGPSLayout() {
        const main = body.closest('main');
        if (!main) return;
        if (gpsFollow) {
            setMobilePanel('');
            overlayRow.dataset.mobileLayers = '';
            for (const [key, node] of mobileToggles) if (key === 'layers') node.setAttribute('aria-expanded', 'false');
            main.dataset.gps = 'active';
        } else {
            delete main.dataset.gps;
            navigatorCaption.textContent = navigatorDimension;
            gpsOverviewState.textContent = '';
            navigatorCanvas.setAttribute('aria-label', `${navigatorDimension} map overview; click to navigate`);
        }
    }
    function releaseGPS() {
        if (!gpsFollow) return false;
        const v = map.viewport(), center = v.scale > 0 ? [(mapCanvas.clientWidth / 2 - v.px) / v.scale, (mapCanvas.clientHeight / 2 - v.py) / v.scale] : null;
        gpsFollow = ''; gpsScale = 0; gpsReleased = performance.now(); cancelAnimationFrame(gpsAnimation); gpsAnimation = 0;
        syncGPSLayout();
        if (center && center.every(Number.isFinite)) map.center(...center, 0);
        const url = new URL(location.href); if (url.searchParams.has('gps')) { url.searchParams.delete('gps'); url.searchParams.delete('gpsScale'); history.replaceState(history.state, '', url); }
        metadataKey = ''; refreshLists(); showTeleportStatus('GPS off — released', 2500); draw(); return true;
    }
    function centerGPS(p) {
        if (!worldOrigin || !map.viewport().w || gpsPointers.size) return;
        const view = map.viewport(), x = p.x - worldOrigin.x, z = p.z - worldOrigin.z;
        if (gpsScale > 0) { map.zoom(gpsScale / view.scale); gpsScale = 0; }
        const v = map.viewport(), sx = (mapCanvas.clientWidth / 2 - v.px) / v.scale, sz = (mapCanvas.clientHeight / 2 - v.py) / v.scale;
        // Minecraft yaw 0 faces +Z (south). Rotate terrain so the facing vector
        // points up; choose the shortest turn across the ±180° boundary.
        const a = v.rotation || 0, target = Number.isFinite(p.yaw) ? Math.PI - p.yaw * Math.PI / 180 : a;
        const turn = Math.atan2(Math.sin(target - a), Math.cos(target - a));
        cancelAnimationFrame(gpsAnimation);
        if (Math.hypot(x - sx, z - sz) > 64 || reducedMotion()) { map.center(x, z, target); return; }
        const start = performance.now(), id = gpsFollow;
        const tick = now => { if (gpsFollow !== id || gpsPointers.size) return; const t = Math.min(1, (now - start) / 180); map.center(sx + (x - sx) * t, sz + (z - sz) * t, a + turn * t); if (t < 1) gpsAnimation = requestAnimationFrame(tick); };
        gpsAnimation = requestAnimationFrame(tick);
    }
    const dimensionScale = dimension => dimension === 'nether' ? 8 : 1;
    function updateGPS() {
        if (!gpsFollow) return;
        const p = livePeople.get(gpsFollow);
        if (!p?.online) { gpsMessage('GPS — ' + (p?.name || gpsFollow.split(':').slice(1).join(':')) + ' · waiting for live position'); return; }
        gpsMessage('GPS — Following ' + p.name + ' · ' + [p.x, p.y, p.z].map(Math.floor).join(', ') + ' · ' + p.dimension);
        if (p.dimension !== dimensionName) {
            if (!links.some(link => link.dataset.dimension === p.dimension && link.dataset.pff)) { gpsMessage('GPS — ' + p.name + ' · ' + p.dimension + ' map unavailable'); return; }
            const url = new URL(location.href); url.searchParams.delete('focus'); url.searchParams.delete('alignedView'); url.searchParams.set('dimension', p.dimension); url.searchParams.set('gps', gpsFollow); url.searchParams.set('gpsScale', String(map.viewport().scale * dimensionScale(p.dimension) / dimensionScale(dimensionName))); location.assign(url.href); return;
        }
        centerGPS(p);
    }
    function followPlayer(p) {
        setMobilePanel('');
        if (!p.online || !p.liveId) { if (gpsFollow) releaseGPS(); if (visiblePlayer(p)) frame(p.posX - 32, p.posZ - 32, p.posX + 32, p.posZ + 32); else if(p.hasPosition&&p.dimension&&[p.posX,p.posZ].every(Number.isFinite))goToResult({dimension:p.dimension,x:p.posX,z:p.posZ}); if (p.connected) showTeleportStatus('Online — live position unavailable', 3500); return; }
        stopPlaceTour(); gpsFollow = p.liveId; gpsScale = 0; showTeleportStatus(''); syncGPSLayout(); metadataKey = ''; refreshLists();
        updateGPS(); draw();
    }
    async function refreshPositions() {
        if (!gpsScope || live || gpsBusy || document.hidden) return;
        gpsBusy = true;
        try {
            const response = await fetch(gpsScope + 'positions', { cache: 'no-store', signal: AbortSignal.timeout(4000) });
            if (!response.ok) throw Error('Live positions unavailable');
            const result = await response.json();
            if (result.busy) { if (performance.now() - gpsSeen < 3500) return; throw Error('Live positions unavailable'); }
            if (!Array.isArray(result.players)) throw Error('Invalid positions');
            connectedPeople.clear();
            for (const p of Array.isArray(result.connected) ? result.connected : []) {
                if (['java', 'bedrock'].includes(p.edition) && typeof p.name === 'string' && p.name.length > 0 && p.name.length <= 16) connectedPeople.set(playerLiveId(p), p);
            }
            for (const p of livePeople.values()) p.online = false;
            for (const p of result.players) {
                const dimension=normalizedDimension(p.dimension);
                if (!['java', 'bedrock'].includes(p.edition) || typeof p.name !== 'string' || !dimension || ![p.x, p.y, p.z].every(Number.isFinite)) continue;
                livePeople.set(playerLiveId(p), { ...p, dimension, online: true, seen: performance.now() });
            }
            gpsSeen = performance.now(); presenceKnown = true; unavailableEditions = new Set(Array.isArray(result.unavailable) ? result.unavailable : []);
            for (const [id, p] of livePeople) if (!p.online && id !== gpsFollow && gpsSeen - p.seen > 900000) livePeople.delete(id);
            if (livePeople.size > 400) for (const [id, p] of livePeople) { if (!p.online && id !== gpsFollow) livePeople.delete(id); if (livePeople.size <= 400) break; }
        } catch (_) {
            if (performance.now() - gpsSeen < 3500) return;
            presenceKnown = false; unavailableEditions.clear(); connectedPeople.clear(); for (const p of livePeople.values()) p.online = false;
        } finally { gpsBusy = false; }
        refreshLists(); updateGPS(); draw();
    }
    const manageButton = document.createElement('button'); manageButton.textContent = 'World Report'; manageButton.hidden = true;
    const managePanel = document.createElement('div'); managePanel.hidden = true; managePanel.style.cssText = 'display:flex;flex-wrap:wrap;gap:5px;align-items:center';
    const manageStatus = document.createElement('span'); managePanel.append(manageStatus);
    let managing = false;
    function requestBedrockConsent(terms) {
    return new Promise((resolve, reject) => {
      const dialog = document.createElement('dialog');
      dialog.style.cssText = 'max-width:min(90vw,520px);padding:24px;color:#e6eef8;background:#172639;border:1px solid #6687a9;border-radius:8px';
      dialog.setAttribute('aria-label','Minecraft Bedrock Dedicated Server license');
      const heading=document.createElement('h2');heading.textContent='Minecraft Bedrock Dedicated Server license';
      const note=document.createElement('p');note.textContent='Review the official EULA and Privacy Policy before accepting. Bedrock will start only after you explicitly accept both terms.';
      const links=document.createElement('div');links.style.cssText='display:grid;gap:12px;margin:16px 0;overflow-wrap:anywhere';
      for (const [label,url] of [['Minecraft EULA',terms.eula],['Microsoft Privacy Policy',terms.privacy]]) {
        const link=document.createElement('a');link.textContent=label+' — '+url;link.href=url;link.target='_blank';link.rel='noopener noreferrer';link.style.color='#a8d5ff';links.append(link);
      }
      const controls=document.createElement('div');controls.style.cssText='display:flex;justify-content:flex-end;gap:12px;margin-top:24px';
      const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.autofocus=true;
      const accept=document.createElement('button');accept.type='button';accept.textContent='Accept and start';
      cancel.onclick=()=>dialog.close('cancel');accept.onclick=()=>dialog.close('accept');
      dialog.addEventListener('close',()=>{const accepted=dialog.returnValue==='accept';dialog.remove();resolve(accepted);},{once:true});
      controls.append(cancel,accept);dialog.append(heading,note,links,controls);document.body.append(dialog);
      try {dialog.showModal();cancel.focus();} catch(error) {dialog.remove();reject(error);}
    });
  }

    async function manageAPI(action, payload) {
        const response = await fetch(action ? '/api/craftmaster/manage/' + action : '/api/bedrock/report', { cache: 'no-store', method: action ? 'POST' : 'GET', headers: action ? { 'Content-Type': 'application/json' } : {}, ...(action ? { body: JSON.stringify(payload) } : {}) });
        const result = await response.json().catch(() => null); if (!response.ok || !result) throw Error(result?.error || 'Management request failed (HTTP ' + response.status + ')'); return result;
    }
    async function renderManagement() {
        if (!managedAtlas || !editable || !editing || managing) return;
        try {
            const result = await manageAPI(); if (!result.authorized) return;
            const id = location.pathname.split('/')[2], current = result.java_worlds.some(w => w.id === id && w.current);
            managePanel.replaceChildren(manageStatus); manageStatus.textContent = 'Java: ' + result.java_status + ' · Bedrock: ' + result.bedrock_status;
            const add = (label, action, payload, disabled = false) => { const b = document.createElement('button'); b.textContent = label; b.disabled = disabled; b.onclick = async () => { if (managing) return; managing = true; for (const node of managePanel.querySelectorAll('button')) node.disabled = true; try { const request = await payload(); if (request === null) return; let r = await manageAPI(action, {...request, world:id}); if(action==='start' && r.bedrock_eula){const terms=r.bedrock_eula;if(!await requestBedrockConsent(terms)){showStatus('Start cancelled; Bedrock EULA not accepted.');return;}r=await manageAPI(action,{...request,world:id,accept_bedrock_eula:true});} if(r.bedrock_eula)throw Error('Bedrock consent was not recorded; retry Start.'); if(r.publication){showStatus('Review the world revision in the Admin Console before starting.');return;} showStatus(r.message || label + ' completed'); } catch (e) { showStatus(e.message); } finally { managing = false; void renderManagement(); } }; managePanel.append(b); };
            if (!current) add('Set Current', 'select', () => ({ id }), result.running);
            add('Update Map', 'scan-map', () => ({ id }));
            add('Update for Bedrock', 'convert', () => ({id}));
            for (const edition of ['java', 'bedrock', 'both']) { const running = edition === 'both' ? result.running : ['running', 'starting', 'external'].includes(result[edition + '_status']); add((running ? 'Stop ' : 'Start ') + (edition === 'both' ? 'Server' : edition === 'java' ? 'Java' : 'Bedrock'), running ? 'stop' : 'start', () => ({ edition }), !running && !current); }
        } catch (e) { manageStatus.textContent = e.message; }
    }
    if (managedAtlas) { document.querySelector('header')?.append(manageButton, managePanel); managePanel.style.display = 'none'; }
    manageButton.onclick = () => location.assign('/admin/');
    let enterEdit = managedAtlas && new URLSearchParams(location.search).get('edit') === '1';
    const editButton = document.createElement('button');
    editButton.textContent = 'Edit'; editButton.hidden = true;
    if (!standalone) document.querySelector('header')?.append(editButton);
    editButton.addEventListener('click', () => {
        if (!editable || activePlaceEditor || placeDrag || boundsDrag || orderSaving || annotationWrites) return;
        if (editing && atlasEditor && !atlasEditor.setActive(false)) return;
        editing = !editing;
        if (editing && managedAtlas) atlasEditor?.setActive(true);
        if (!editing && searchTab.startsWith('design_')) searchTab = 'chests';
        updateSearchControls();
        editButton.textContent = editing ? 'Done' : 'Edit';
        manageButton.hidden = !(managedAtlas && editing); managePanel.style.display = managedAtlas && editing ? 'flex' : 'none'; managePanel.hidden = !(managedAtlas && editing); if (editing) void renderManagement();
        metadataKey = ''; refreshLists(); refreshSearch(true); draw();
    });
    let activePlaceEditor = null, annotationRevision = 0;
    let placeDrag = null, orderSaving = false, annotationWrites = 0, boundsDrag = null;
    let annotationQueue = Promise.resolve();
    const sidebar = document.createElement('aside'), body = document.createElement('div'), coords = document.createElement('span');
    body.className = 'atlas-body';
    sidebar.className = 'atlas-sidebar'; sidebar.id = 'atlas-places';
    sidebar.style.cssText = 'width:280px;max-width:38%;flex-shrink:0;overflow:auto;background:linear-gradient(115deg,#e9d7ac,#f4e7c6 48%,#e6d1a0);padding:12px;box-sizing:border-box;border-right:1px solid #b69b6a';
    mapCanvas.parentNode.insertBefore(body, mapCanvas);
    const mapPane = document.createElement('div');
    mapPane.className = 'atlas-map-pane';
    const right = document.createElement('aside'); right.className = 'atlas-right'; right.id = 'atlas-right';
    function panelDivider(panel, other, label, direction, initialWidth, minWidth) {
        const handle = document.createElement('div');
        handle.className = 'atlas-divider'; handle.tabIndex = 0;
        handle.setAttribute('role', 'separator'); handle.setAttribute('aria-orientation', 'vertical');
        handle.setAttribute('aria-label', label); handle.setAttribute('aria-controls', panel.id);
        let preferred = initialWidth, drag = null;
        const limits = () => {
            const available = Math.max(0, body.clientWidth - 18 - other.getBoundingClientRect().width);
            const max = Math.max(0, Math.floor(available - Math.min(180, available * .35)));
            return {min: Math.min(minWidth, max), max};
        };
        function size(width = preferred, remember = false) {
            const {min,max}=limits(), actual=Math.round(Math.max(min, Math.min(max,width)));
            if (remember) preferred=actual;
            panel.style.width=actual+'px';
            for (const [k,v] of [['min',min],['max',max],['now',actual]]) handle.setAttribute('aria-value'+k,String(v));
        }
        handle.addEventListener('pointerdown', e => {
            if (e.button !== 0 || drag) return;
            e.preventDefault(); drag={id:e.pointerId,x:e.clientX,width:panel.getBoundingClientRect().width};
            handle.setPointerCapture(e.pointerId); handle.classList.add('dragging');
        });
        handle.addEventListener('pointermove',e=>{if(drag?.id===e.pointerId) size(drag.width+direction*(e.clientX-drag.x),true);});
        function finish(e){if(drag?.id!==e.pointerId)return;drag=null;handle.classList.remove('dragging');if(handle.hasPointerCapture(e.pointerId))handle.releasePointerCapture(e.pointerId);}
        for (const type of ['pointerup','pointercancel','lostpointercapture']) handle.addEventListener(type,finish);
        handle.addEventListener('keydown', e => {
            if (!['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) return;
            e.preventDefault(); const {min,max}=limits(), step=e.shiftKey?50:10;
            size(e.key==='Home'?min:e.key==='End'?max:panel.getBoundingClientRect().width+direction*(e.key==='ArrowRight'?step:-step),true);
        });
        return {handle,size};
    }
    sidebar.style.maxWidth = 'none';
    const leftResize=panelDivider(sidebar,right,'Resize People, Places and Things panel',1,280,190);
    const rightResize=panelDivider(right,sidebar,'Resize search panel',-1,560,340);
    body.append(sidebar,leftResize.handle,mapPane,rightResize.handle,right);
    function resizePanels(){leftResize.size();rightResize.size();}
    new ResizeObserver(resizePanels).observe(body);
    resizePanels();
    mapPane.append(mapCanvas);
    mapCanvas.style.minWidth = '0';
    mapCanvas.style.height = '100%';
    mapCanvas.style.minHeight = '0';
    mapCanvas.style.flex = '1';
    mapCanvas.style.webkitTouchCallout = 'none';
    mapCanvas.style.userSelect = 'none';
    mapCanvas.style.webkitUserSelect = 'none';
    statusElement?.setAttribute('aria-live', 'polite');
    coords.style.cssText = 'float:right;margin-left:12px';
    statusElement?.after(coords);
    if (statusElement?.parentNode) {
        const footer = document.createElement('footer');
        footer.style.cssText = 'display:flex;align-items:center;justify-content:space-between;padding:0 14px;color:#614a30;background:#e6d2a6;border-top:1px solid #b69b6a';
        statusElement.parentNode.insertBefore(footer, statusElement);
        footer.append(statusElement, coords);
    }
    function section(label) {
        const d = document.createElement('details'), title = document.createElement('summary'), list = document.createElement('div');
        d.open = true;
        title.textContent = label;
        title.style.cssText = 'font:700 17px Georgia,serif;padding:10px 0;cursor:pointer;border-bottom:1px solid #b69b6a';
        d.append(title, list);
        sidebar.append(d);
        return { list, title, label };
    }
    const peopleSection = section('People'), placesSection = section('Places'), thingsSection = section('Things');
    const orderStatus = document.createElement('div');
    orderStatus.setAttribute('role', 'status');
    orderStatus.style.cssText = 'font-size:12px;color:#614a30';
    placesSection.title.after(orderStatus);
    // Project world coordinates onto the generic renderer’s image-space viewport.
    function point(x, z) {
        return map.imageToScreen(x - worldOrigin.x, z - worldOrigin.z);
    }
    function frame(x0, z0, x1, z1) {
        if (worldOrigin)
            map.frame(x0 - worldOrigin.x, z0 - worldOrigin.z, x1 - worldOrigin.x, z1 - worldOrigin.z);
    }
    function drawActiveRegion() {
        const { px, py, scale } = map.viewport();
        if (!worldPointsOfInterest || liveState !== 'rendering')
            return;
        for (const v of worldPointsOfInterest.volumes || []) {
            if (![v.x, v.z, v.sizeX, v.sizeZ, worldPointsOfInterest.originX, worldPointsOfInterest.originZ].every(Number.isFinite))
                continue;
            const x = px + (v.x - worldPointsOfInterest.originX) * scale, y = py + (v.z - worldPointsOfInterest.originZ) * scale, a = v.sizeX * scale, b = v.sizeZ * scale;
            mapContext.save();
            mapContext.strokeStyle = '#fff';
            mapContext.lineWidth = 3;
            mapContext.strokeRect(x, y, a, b);
            mapContext.strokeStyle = '#ffb000';
            mapContext.lineWidth = 2;
            mapContext.strokeRect(x, y, a, b);
            mapContext.restore();
        }
    }
    const navigatorBox = document.createElement('figure'), navigatorCanvas = document.createElement('canvas'), navigatorCaption = document.createElement('figcaption'), gpsOverviewState = document.createElement('div');
    navigatorBox.className = 'atlas-nav';
    navigatorBox.style.margin = '0';
    navigatorCanvas.width = 320;
    navigatorCanvas.height = 208;
    const navigatorDimension = { overworld: 'Overworld', nether: 'Nether', end: 'The End' }[dimensionName] || dimensionName;
    navigatorCanvas.setAttribute('aria-label', `${navigatorDimension} map overview; click to navigate`);
    navigatorCaption.textContent = navigatorDimension;
    gpsOverviewState.className = 'atlas-gps-state'; gpsOverviewState.setAttribute('role', 'status');
    navigatorBox.append(navigatorCanvas, navigatorCaption, gpsOverviewState);
    mapPane.append(navigatorBox);
    const navCtx = navigatorCanvas.getContext('2d');
    let navGeometry = null;
    function drawNavigator() {
        const { w, h, px, py, scale } = map.viewport();
        const followed = gpsFollow ? livePeople.get(gpsFollow) : null;
        const here = followed?.online && followed.dimension === dimensionName && worldOrigin ? followed : null;
        if (gpsFollow) {
            const nearest = here ? closestVillage(here, places.filter(v => !hiddenPlace(v))) : null;
            navigatorCaption.textContent = nearest ? townName(nearest) : here ? 'No mapped village' : 'Locating village…';
            gpsOverviewState.textContent = here ? 'GPS · You are here' : followed?.online ? 'GPS · Map unavailable' : 'GPS · Waiting for player';
            navigatorCanvas.setAttribute('aria-label', nearest ? `GPS overview near ${townName(nearest)}` : 'GPS map overview');
        }
        if (!w || !h || !navCtx)
            return;
        const nw = navigatorCanvas.width, nh = navigatorCanvas.height, ratio = Math.min(nw / w, nh / h), x = (nw - w * ratio) / 2, z = (nh - h * ratio) / 2;
        navGeometry = { ratio, x, z };
        navCtx.fillStyle = '#dfc796';
        navCtx.fillRect(0, 0, nw, nh);
        const im = map.overview();
        if (im)
            navCtx.drawImage(im, x, z, w * ratio, h * ratio);
        navCtx.save();
        navCtx.beginPath();
        navCtx.rect(x, z, w * ratio, h * ratio);
        navCtx.clip();
        // Keep the overview north-up, with the rotated viewport footprint.
        if (map.viewport().rotation) {
            const corners = [[0, 0], [mapCanvas.clientWidth, 0], [mapCanvas.clientWidth, mapCanvas.clientHeight], [0, mapCanvas.clientHeight]].map(([sx, sy]) => map.screenToImage(sx, sy)).map(([mx, mz]) => [x + mx * ratio, z + mz * ratio]);
            navCtx.beginPath(); corners.forEach(([nx, nz], i) => i ? navCtx.lineTo(nx, nz) : navCtx.moveTo(nx, nz)); navCtx.closePath();
            navCtx.strokeStyle = '#fff5d5'; navCtx.lineWidth = 5; navCtx.stroke(); navCtx.strokeStyle = '#805120'; navCtx.lineWidth = 2; navCtx.stroke();
        } else {
            const left = Math.max(x, x - px / scale * ratio), top = Math.max(z, z - py / scale * ratio), right = Math.min(x + w * ratio, x + (mapCanvas.clientWidth - px) / scale * ratio), bottom = Math.min(z + h * ratio, z + (mapCanvas.clientHeight - py) / scale * ratio);
            if (right > left && bottom > top) { navCtx.strokeStyle = '#fff5d5'; navCtx.lineWidth = 5; navCtx.strokeRect(left, top, right - left, bottom - top); navCtx.strokeStyle = '#805120'; navCtx.lineWidth = 2; navCtx.strokeRect(left, top, right - left, bottom - top); }
        }
        navCtx.restore();
        // The PiP marker is the live coordinate, not the viewport center.
        // Draw outside the clip so the ring remains visible at a map edge.
        if (here) {
            const mx = here.x - worldOrigin.x, mz = here.z - worldOrigin.z;
            if (mx >= 0 && mz >= 0 && mx < w && mz < h) {
                const nx = x + mx * ratio, nz = z + mz * ratio;
                navCtx.save(); navCtx.beginPath(); navCtx.arc(nx, nz, 12, 0, 2 * Math.PI);
                navCtx.fillStyle = '#1684f5'; navCtx.fill(); navCtx.strokeStyle = '#fff'; navCtx.lineWidth = 5; navCtx.stroke(); navCtx.restore();
            } else gpsOverviewState.textContent = 'GPS · Outside mapped area';
        }
    }
    navigatorCanvas.addEventListener('pointerdown', e => {
        if (gpsFollow) return;
        const { w, h } = map.viewport();
        if (!navGeometry || !w || !h)
            return;
        const r = navigatorCanvas.getBoundingClientRect(), nx = (e.clientX - r.left) * navigatorCanvas.width / r.width, nz = (e.clientY - r.top) * navigatorCanvas.height / r.height, { ratio, x, z } = navGeometry;
        const mx = Math.max(0, Math.min(w, (nx - x) / ratio)), mz = Math.max(0, Math.min(h, (nz - z) / ratio));
        map.center(mx, mz);
    });
    function placeKey(v) {
        return `village:${v.dimension || dimensionName}:${v.bellX}:${v.bellZ}`;
    }
    const boundFields = [['North (Z)', 'minZ'], ['South (Z)', 'maxZ'], ['West (X)', 'minX'], ['East (X)', 'maxX']];
    function validBounds(b) {
        return b && boundFields.every(([, k]) => Number.isInteger(b[k]) && Math.abs(b[k]) <= 30000000)
            && b.minX <= b.maxX && b.minZ <= b.maxZ;
    }
    function effectiveVillage(v, dimension) {
        const bounds = annotations[placeKey({ ...v, dimension })]?.bounds;
        return { ...v, dimension, ...(validBounds(bounds) ? Object.fromEntries(boundFields.map(([, k]) => [k, bounds[k]])) : {}) };
    }
    function refreshEffectivePlaces() {
        const record = worldPOIs.find(p => p.dimension === dimensionName)?.record;
        places = (record?.villages || []).filter(v => [v.bellX, v.bellZ, v.minX, v.minZ, v.maxX, v.maxZ, v.villagerCount].every(Number.isFinite)).map(raw => {
            const v = effectiveVillage(raw, dimensionName);
            const result = resolveTown(v, Array.isArray(record.signs) ? record.signs : [], worldFolder + ':' + placeKey(v));
            return { ...v, autoName: result.name, nameSource: result.source };
        });
    }
    function placeOrderKey() {
        return `place-order:${dimensionName}`;
    }
    function savedPlaceOrder() {
        const order = annotations[placeOrderKey()]?.order;
        return Array.isArray(order) ? order : [];
    }
    function orderedPlaces() {
        const ranks = new Map(savedPlaceOrder().map((key, index) => [key, index]));
        // Retain the original POI index for marker colors; list order is independent.
        const seen = new Set();
        return places.map((v, i) => ({ v, i })).filter(({ v }) => {
            const key = placeKey(v);
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
        }).sort((a, b) =>
            (ranks.get(placeKey(a.v)) ?? Infinity) - (ranks.get(placeKey(b.v)) ?? Infinity) || a.i - b.i);
    }
    // Editable resource is copied beside both live and completed atlas pages.
    let townNames = null;
    async function loadTownNames() {
        if (townNames)
            return;
        const response = await fetch('TownNames.json', { cache: 'no-store' });
        if (!response.ok)
            throw Error('TownNames.json is unavailable');
        const names = await response.json();
        if (!['prefixes', 'suffixes'].every(k => Array.isArray(names[k]) && names[k].length && names[k].every(s => typeof s === 'string' && s.trim())))
            throw Error('Invalid TownNames.json');
        townNames = names;
    }
    function townHash(key) {
        let h = 2166136261;
        for (const c of key) {
            h ^= c.codePointAt(0);
            h = Math.imul(h, 16777619);
        }
        return h >>> 0;
    }
    function signTownName(text) {
        if (typeof text !== 'string')
            return '';
        const match = text.trim().match(/^(?:welcome\s+to|town\s+of|village\s+of)(?:\s+|\s*[:\-–—]\s*)(.+)$/isu);
        if (!match)
            return '';
        const name = match[1].trim().replace(/[.!?]+$/u, '').trim();
        // Avoid accepting empty labels or entire notices as names. Existing manual names are unrestricted.
        if (name.length > 60 || name.split(/\s+/u).length > 5 || !/^\p{L}[\p{L}\p{M}\p{N} '\u2019-]*$/u.test(name))
            return '';
        return name;
    }
    function resolveTown(v, signs, key) {
        if (v.authoredPlace && typeof v.name === 'string' && v.name.trim()) return { name: v.name.trim(), source: 'Authored place sign' };
        const candidates = [];
        for (const sign of signs) {
            if (!sign || !inVillage(sign, v))
                continue;
            const name = signTownName(sign.text);
            if (name)
                candidates.push({ name, distance: (sign.x - v.bellX) ** 2 + (sign.z - v.bellZ) ** 2, x: sign.x, z: sign.z });
        }
        candidates.sort((a, b) => a.distance - b.distance || a.x - b.x || a.z - b.z || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
        if (candidates.length)
            return { name: candidates[0].name, source: 'Sign within village bounds' };
        if (typeof v.name === 'string' && v.name.trim() && !/^Village[_ ]/i.test(v.name))
            return { name: v.name.trim(), source: 'World POI name' };
        if (!townNames)
            return { name: v.name || 'Village', source: 'Town vocabulary unavailable' };
        const { prefixes: townStarts, suffixes: townEnds } = townNames;
        const hash = townHash(key);
        return { name: townStarts[hash % townStarts.length] + townEnds[Math.floor(hash / townStarts.length) % townEnds.length], source: 'Generated town name' };
    }
    function townName(v) {
        return annotations[placeKey(v)]?.name?.trim() || v.autoName || v.name || 'Village';
    }
    function hiddenPlace(v) { return annotations[placeKey(v)]?.hidden === true; }
    function shownPlace(v) { return editing || !hiddenPlace(v); }
    function colorFor(key, i) {
        return /^#[0-9a-f]{6}$/i.test(annotations[key]?.color || '') ? annotations[key].color : palette[i % palette.length];
    }
    function playerKey(p) {
        return 'player:' + p.uuid;
    }
    // The persisted number is a stable default-order/color seed, not a display rank.
    function playerSeed(p, i) {
        return annotations[playerKey(p)]?.number || p.number || i + 1;
    }
    function orderedPeople() {
        const ranks = new Map((annotations["player-order"]?.order || []).map((key, i) => [key, i]));
        return displayedPeople().map((p, i) => ({ p, seed: playerSeed(p, i) }))
            .sort((a, b) => (ranks.get(playerKey(a.p)) ?? Infinity) - (ranks.get(playerKey(b.p)) ?? Infinity) || a.seed - b.seed);
    }
    function visiblePlayer(p) {
        return p.hasPosition && p.dimension === dimensionName && [p.posX, p.posZ].every(Number.isFinite);
    }
    // Keep labels clear of numbered player markers and previously placed labels.
    // All coordinates here are CSS pixels, independent of canvas pixel density.
    function placeTownLabel(x, y, right, bottom, width, occupied) {
        const height = 18, gap = 4;
        const overlaps = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x &&
            a.y < b.y + b.h && a.y + a.h > b.y;
        const candidate = (left, top) => ({
            x: Math.max(0, Math.min(left, mapCanvas.clientWidth - width)),
            y: Math.max(0, Math.min(top, mapCanvas.clientHeight - height)),
            w: width, h: height
        });
        const preferred = candidate(x + 4, y - height - 1);
        const candidates = [preferred];
        // Try nearby positions first, then progressively further from the village.
        for (const distance of [0, 16, 32, 48, 64]) {
            candidates.push(
                candidate(x - width - gap - distance, y - height - gap - distance),
                candidate(right + gap + distance, y - height - gap - distance),
                candidate(x + 4, bottom + gap + distance),
                candidate(x - width - gap - distance, y),
                candidate(right + gap + distance, y),
                candidate(x + 4, y - height - gap - distance)
            );
        }
        // In very crowded views retain the name rather than suppressing it.
        return candidates.find(box => !occupied.some(other => overlaps(box, other))) || preferred;
    }
    // World POIs are independent of the tile renderer and are redrawn after every frame.
    function drawWorldPOIs() {
        if (!worldOrigin)
            return;
        mapContext.save();
        mapContext.font = '12px system-ui';
        mapContext.lineWidth = 2;
        const labels = [], occupied = [];
        places.forEach((v, i) => {
            if (!shownPlace(v)) return;
            const corners = [[v.minX, v.minZ], [v.maxX + 1, v.minZ], [v.maxX + 1, v.maxZ + 1], [v.minX, v.maxZ + 1]].map(([x, z]) => point(x, z));
            const xs = corners.map(p => p[0]), ys = corners.map(p => p[1]), x = Math.min(...xs), y = Math.min(...ys), x1 = Math.max(...xs), y1 = Math.max(...ys), key = placeKey(v), name = townName(v);
            const color = colorFor(key, i);
            mapContext.strokeStyle = color; mapContext.beginPath(); corners.forEach(([sx, sy], i) => i ? mapContext.lineTo(sx, sy) : mapContext.moveTo(sx, sy)); mapContext.closePath(); mapContext.stroke();
            if (name && x1 >= 0 && y1 >= 0 && x <= mapCanvas.clientWidth && y <= mapCanvas.clientHeight)
                labels.push({ x, y, right: x1, bottom: y1, name, color });
        });
        drawContentMarkers(mapContext, point, mapCanvas.clientWidth, mapCanvas.clientHeight, contentMarkers);
        atlasEditor?.draw(mapContext);
        drawBoundsHandles();
        // Paint offline markers first so a live player at the same position wins.
        const markers = orderedPeople().map((entry, i) => ({ ...entry, i })).sort((a, b) => Number(!!a.p.online) - Number(!!b.p.online));
        for (const { p, seed, i } of markers) {
            if (!visiblePlayer(p)) continue;
            const [x, y] = point(p.posX, p.posZ), color = colorFor(playerKey(p), seed - 1), online = !!p.online;
            if (x < -25 || x > mapCanvas.clientWidth + 25 || y < -25 || y > mapCanvas.clientHeight + 25) continue;
            occupied.push({ x: x - 20, y: y - 20, w: 40, h: 40 }); mapContext.save();
            if (online) {
                const pulse = reducedMotion() ? 0 : (1 + Math.sin(performance.now() / 550)) / 2;
                mapContext.globalAlpha = .15 + .10 * (1 - pulse); mapContext.fillStyle = color; mapContext.beginPath(); mapContext.arc(x, y, 14 + 4 * pulse, 0, 2 * Math.PI); mapContext.fill(); mapContext.globalAlpha = 1;
            }
            mapContext.beginPath(); mapContext.arc(x, y, 10, 0, 2 * Math.PI);
            if (online) { mapContext.fillStyle = color; mapContext.fill(); mapContext.strokeStyle = '#fff'; }
            else { mapContext.globalAlpha = .55; mapContext.strokeStyle = color; }
            mapContext.lineWidth = 2; mapContext.stroke();
            if (online && Number.isFinite(p.yaw)) {
                const a = p.yaw * Math.PI / 180 + (map.viewport().rotation || 0), dx = -Math.sin(a), dy = Math.cos(a);
                mapContext.fillStyle = color; mapContext.beginPath(); mapContext.moveTo(x + dx * 21, y + dy * 21); mapContext.lineTo(x + dx * 11 - dy * 5, y + dy * 11 + dx * 5); mapContext.lineTo(x + dx * 11 + dy * 5, y + dy * 11 - dx * 5); mapContext.closePath(); mapContext.fill(); mapContext.stroke();
            }
            mapContext.fillStyle = online ? '#101927' : '#30271f'; mapContext.textAlign = 'center'; mapContext.textBaseline = 'middle';
            if (!online) { mapContext.globalAlpha = .9; mapContext.strokeStyle = '#fff5dd'; mapContext.lineWidth = 3; mapContext.strokeText(String(i + 1), x, y); }
            mapContext.fillText(String(i + 1), x, y); mapContext.restore();
        }
        // Labels are painted last: a player indicator must never hide a town name.
        mapContext.font = 'bold 13px Georgia,serif';
        mapContext.strokeStyle = '#2f2319';
        mapContext.lineWidth = 3;
        for (const label of labels) {
            const width = Math.ceil(mapContext.measureText(label.name).width) + 6;
            const box = placeTownLabel(label.x, label.y, label.right, label.bottom, width, occupied);
            occupied.push(box);
            mapContext.fillStyle = label.color;
            mapContext.strokeText(label.name, box.x + 3, box.y + 13);
            mapContext.fillText(label.name, box.x + 3, box.y + 13);
        }
        mapContext.restore();
    }
    // Persist only user-owned overrides; generated POIs remain read-only.
    function saveAnnotation(key, change) {
        annotationWrites++;
        const job = annotationQueue.then(() => writeAnnotation(key, change)).finally(() => {
            annotationWrites--;
            annotationRevision++;
        });
        annotationQueue = job.catch(() => { });
        return job;
    }
    async function writeAnnotation(key, change) {
        if (!mapRoot || !editable || !editing) {
            showStatus('Map annotation service is not ready');
            return false;
        }
        try {
            const endpoint = new URL('MapAnnotations.json', mapRoot);
            const headers = { 'Content-Type': 'application/json' };
            // Terminal map IDs are issued by the same-origin server. This
            // non-simple header proves the map context when WebKit omits Origin.
            const issued = endpoint.pathname.match(/^\/craftmaster-map\/([0-9a-f]{32})\/MapAnnotations\.json$/);
            if (issued)
                headers['X-Cinter-Map-Write'] = issued[1];
            const r = await fetch(endpoint, { method: 'POST', mode: 'same-origin', headers, body: JSON.stringify({ key, ...change }) });
            if (!r.ok) {
                // Preserve the draft and show the server's specific rejection.
                let detail = '';
                try { detail = (await r.json()).error || ''; } catch (_) { /* non-JSON error */ }
                throw Error(`Unable to save map annotation (HTTP ${r.status})${detail ? ': ' + detail : ''}`);
            }
            annotations = await r.json();
            refreshEffectivePlaces();
            annotationRevision++;
            metadataKey = '';
            refreshLists();
            refreshSearch(true);
            draw();
            return true;
        }
        catch (e) {
            showStatus(e.message);
            return false;
        }
    }
    function colorSwatch(key, i) { const e = document.createElement("span"); e.style.cssText = `width:12px;height:12px;flex-shrink:0;border-radius:50%;background:${colorFor(key, i)}`; return e; }
    function inputColor(key, i) {
        const e = document.createElement('input');
        e.type = 'color';
        e.value = colorFor(key, i);
        e.title = 'Change marker color';
        e.style.cssText = 'width:28px;height:24px;padding:0;flex-shrink:0';
        e.addEventListener('change', () => saveAnnotation(key, { color: e.value }));
        return e;
    }
    function row(parent) {
        const e = document.createElement('div');
        e.style.cssText = 'display:flex;align-items:center;gap:6px;margin:6px 0;min-width:0';
        parent.append(e);
        return e;
    }
    function labelButton(text, click) {
        const e = document.createElement('button');
        e.type = 'button';
        e.textContent = text;
        e.style.cssText = 'flex:1;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0';
        e.addEventListener('click', click);
        return e;
    }
    // Use an ordinary inline form, not window.prompt(): embedded WebViews may
    // suppress native JavaScript dialogs. A failed write keeps the draft open.
    function editPlaceName(v, placeRow) {
        editPOIName(placeKey(v), townName(v), 'Village name', placeRow);
    }
    function editPOIName(key, currentName, label, placeRow) {
        if (orderSaving || placeDrag) return;
        if (activePlaceEditor) {
            activePlaceEditor.input.focus();
            return;
        }
        const form = document.createElement('form');
        form.style.cssText = 'display:flex;flex-direction:column;gap:4px;padding:4px 2px 8px';
        const input = document.createElement('input');
        input.type = 'text';
        input.maxLength = 120;
        input.value = currentName;
        input.placeholder = 'Blank = automatic name';
        input.setAttribute('aria-label', label);
        input.style.cssText = 'width:100%;box-sizing:border-box;font:inherit;color:inherit;background:#fff4d7;border:1px solid #b59a6c;border-radius:3px;padding:4px';
        const actions = document.createElement('div');
        actions.style.cssText = 'display:flex;gap:4px;justify-content:flex-end';
        const save = document.createElement('button'), cancel = document.createElement('button');
        save.type = 'submit'; save.textContent = 'Save';
        cancel.type = 'button'; cancel.textContent = 'Cancel';
        const status = document.createElement('span');
        status.setAttribute('role', 'status');
        status.style.cssText = 'font-size:12px;color:#8c3024';
        actions.append(save, cancel);
        form.append(input, actions, status);
        placeRow.after(form);
        activePlaceEditor = { input, form };
        const close = () => {
            form.remove();
            activePlaceEditor = null;
            metadataKey = '';
            refreshLists();
        };
        cancel.addEventListener('click', close);
        form.addEventListener('keydown', event => {
            if (event.key === 'Escape') {
                event.preventDefault();
                event.stopPropagation();
                if (!save.disabled) close();
            }
        });
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (save.disabled) return;
            const name = input.value.trim();
            save.disabled = cancel.disabled = input.disabled = true;
            status.textContent = 'Saving…';
            if (await saveAnnotation(key, { name })) {
                close();
            } else {
                save.disabled = cancel.disabled = input.disabled = false;
                status.textContent = 'Could not save. Retry or cancel.';
                input.focus();
            }
        });
        input.focus();
        input.select();
    }
    function visiblePlaceRows(kind = "place") {
        return [...(kind === "player" ? peopleSection : placesSection).list.querySelectorAll(".place-row")].filter(r => kind !== "player" || r.dataset.liveOnly !== "true");
    }
    async function persistPlaceMove(key, destination, restoreFocus = false, kind = "place") {
        if (orderSaving || activePlaceEditor) return;
        const visible = visiblePlaceRows(kind).map(r => r.dataset.placeKey);
        const order = visible.filter(k => k !== key);
        order.splice(destination, 0, key);
        if (order.join('\n') === visible.join('\n')) {
            refreshLists();
            return;
        }
        // Keep temporarily absent villages in their old slots, rather than
        // silently moving them to the bottom if a partial scan omits them.
        const present = new Set(visible);
        let cursor = 0;
        const complete = (kind === "player" ? (annotations["player-order"]?.order || []) : savedPlaceOrder()).map(k => present.has(k) ? order[cursor++] : k);
        complete.push(...order.slice(cursor));
        orderSaving = true;
        orderStatus.textContent = 'Saving order…';
        const ok = await saveAnnotation(kind === "player" ? "player-order" : placeOrderKey(), { order: complete });
        orderSaving = false;
        orderStatus.textContent = ok ? '' : 'Could not save place order. Try again.';
        metadataKey = '';
        refreshLists();
        if (restoreFocus) visiblePlaceRows(kind).find(r => r.dataset.placeKey === key)?.querySelector('.place-drag-handle')?.focus();
    }
    function placeDragHandle(v, r, kind = "place") {
        const key = kind === "player" ? playerKey(v) : placeKey(v), handle = document.createElement('button');
        handle.type = 'button';
        handle.className = 'place-drag-handle';
        handle.textContent = '⠿';
        handle.title = 'Drag to reorder; use Up/Down arrow keys when focused';
        handle.setAttribute('aria-label', `Reorder ${kind === "player" ? (v.playerName || v.uuid) : townName(v)}`);
        handle.style.cssText = 'cursor:grab;touch-action:none;user-select:none;padding:2px 4px;flex-shrink:0';
        let marked = null;
        function clearMarker() {
            if (marked) marked.style.boxShadow = '';
            marked = null;
        }
        function updateTarget(y) {
            const rows = visiblePlaceRows(kind).filter(row => row !== r);
            const bounds = sidebar.getBoundingClientRect();
            if (y < bounds.top + 24) sidebar.scrollTop -= 20;
            else if (y > bounds.bottom - 24) sidebar.scrollTop += 20;
            let index = rows.findIndex(row => {
                const rect = row.getBoundingClientRect();
                return y < (rect.top + rect.bottom) / 2;
            });
            if (index < 0) index = rows.length;
            clearMarker();
            marked = rows[index] || rows[rows.length - 1];
            if (marked) marked.style.boxShadow = index === rows.length ? '0 3px 0 #76522c' : '0 -3px 0 #76522c';
            placeDrag.destination = index;
        }
        handle.addEventListener('pointerdown', event => {
            if (event.button !== 0 || placeDrag || orderSaving || activePlaceEditor || visiblePlaceRows(kind).length < 2) return;
            event.preventDefault();
            handle.focus({ preventScroll: true });
            handle.setPointerCapture(event.pointerId);
            placeDrag = { pointerId: event.pointerId, destination: visiblePlaceRows(kind).indexOf(r), startY: event.clientY, moved: false };
            r.style.opacity = '.55';
            handle.style.cursor = 'grabbing';
        });
        handle.addEventListener('pointermove', event => {
            if (placeDrag?.pointerId !== event.pointerId || !handle.hasPointerCapture(event.pointerId)) return;
            if (Math.abs(event.clientY - placeDrag.startY) > 4) placeDrag.moved = true;
            if (placeDrag.moved) updateTarget(event.clientY);
        });
        function finish(event, commit) {
            if (placeDrag?.pointerId !== event.pointerId) return;
            const { destination, moved } = placeDrag;
            placeDrag = null;
            clearMarker();
            r.style.opacity = '';
            handle.style.cursor = 'grab';
            if (handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
            if (commit && moved) void persistPlaceMove(key, destination, false, kind);
            else refreshLists();
        }
        handle.addEventListener('pointerup', event => finish(event, true));
        handle.addEventListener('pointercancel', event => finish(event, false));
        handle.addEventListener('lostpointercapture', event => finish(event, false));
        handle.addEventListener('keydown', event => {
            if (!['ArrowUp', 'ArrowDown'].includes(event.key) || activePlaceEditor || placeDrag || orderSaving) return;
            event.preventDefault();
            event.stopPropagation();
            const rows = visiblePlaceRows(kind), index = rows.indexOf(r);
            const next = index + (event.key === 'ArrowUp' ? -1 : 1);
            if (next >= 0 && next < rows.length) void persistPlaceMove(key, next, true, kind);
        });
        return handle;
    }
    const atlasFolderOpen = new Map();
    function atlasFolder(parent, key, label, initialOpen = false) {
        const folder = document.createElement('details'), title = document.createElement('summary'), list = document.createElement('div');
        title.textContent = label; title.style.cssText = 'cursor:pointer;font-weight:600;padding:5px 0';
        list.style.paddingLeft = '9px'; folder.dataset.atlasFolder = key; folder.open = atlasFolderOpen.get(key) ?? initialOpen;
        folder.addEventListener('toggle', () => { if(folder.isConnected)atlasFolderOpen.set(key, folder.open); });
        folder.append(title, list); parent.append(folder); return list;
    }
    function villagerKey(p) {
        const id = String(p.uuid || '').replace(/-/g, '').toLowerCase();
        return /^[0-9a-f]{32}$/.test(id) ? 'villager:' + id : '';
    }
    function villagerName(p) {
        const key = villagerKey(p);
        if (key && annotations[key]?.name?.trim()) return annotations[key].name.trim();
        if (p.name) return p.name;
        if (!key) return p.wandering ? 'Unnamed wandering trader' : 'Unnamed villager';
        // Stable names derived from identity, never from mutable coordinates.
        const first = ['Edwin','Martha','Arthur','Beatrice','Thomas','Alice','Oswald','Clara','Hugh','Agnes','Silas','Rowan','Alden','Hazel','Walter','Eleanor','Iris','Gideon','Mabel','Felix','Ada','Milo','Edith','Cora','Finn','Dora','Hugo','Lydia','Nora','Owen','Ruth','Jasper'];
        const last = ['Ash','Baker','Brook','Carter','Clay','Field','Fletcher','Ford','Green','Hill','Holt','Lake','Lane','Miller','Moss','Oak','Reed','Ridge','Rose','Shaw','Smith','Stone','Thorn','Vale','Ward','Wells','West','Wood','Wren','Hawthorn','Alder','Grove'];
        const id = key.slice(9);
        return first[parseInt(id.slice(0,8),16)%first.length] + ' ' + last[parseInt(id.slice(8,16),16)%last.length];
    }
    function biomeKey(p) {
        return `biome:${p.dimension}:${p.type}:${p.anchor.join(':')}`;
    }
    function indexedBiomes() {
        return worldPOIs.flatMap(({record, dimension}) => (Array.isArray(record.biomes) ? record.biomes : []).filter(p =>
            p && typeof p.type === 'string' && /^[a-z0-9_.:/-]{1,256}$/.test(p.type) &&
            Array.isArray(p.anchor) && p.anchor.length === 3 && p.anchor.every(Number.isSafeInteger) &&
            [p.x,p.y,p.z].every(Number.isSafeInteger)).map(p => ({...p,dimension})));
    }
    function biomeName(p) {
        const key=biomeKey(p), custom=annotations[key]?.name?.trim();
        if (custom) return custom;
        // Same stable vocabulary and hash as villages; identity is independent
        // of the moving geographic center and includes biome type and dimension.
        if (!townNames) return `${itemName(p.type)} (${p.anchor.join(', ')})`;
        return resolveTown({name:''},[],worldFolder+':'+key).name;
    }
    function appendBiomeNavigation(parent,p,label='Go To') {
        parent.append(smallButton(label,()=>goToResult(p)));
        // A biome sample is not a safe landing point. Reuse the existing
        // terrain surface height only in the selected Overworld.
        if (p.dimension===dimensionName && p.dimension==='overworld') {
            const tp=smallButton('Surface TP',()=>copyTerrainTP(terrainCommand([p.x,p.z])));
            tp.title='Copy terrain surface TP at biome center X/Z (not the underground biome)'; parent.append(tp);
        }
    }
    function appendBiomePlaces(parent,biomes) {
        const list=atlasFolder(parent,'places-biomes',`Biomes (${biomes.length})`);
        const coverage=worldPOIs.filter(({record})=>record.biomeCoverage);
        const incomplete=coverage.reduce((n,{record})=>n+(record.biomeCoverage.incompleteChunks||0),0);
        if (coverage.length!==worldPOIs.length || incomplete || !coverage.length) {
            const note=document.createElement('div'); note.className='atlas-result-location';
            note.textContent=!coverage.length?'Biome index unavailable; update the world map.':`Saved biome coverage is partial${incomplete?` (${incomplete} incomplete or unsupported chunks)`:''}.`;
            list.append(note);
        }
        const groups=new Map();
        for (const p of biomes) {
            if (!groups.has(p.type)) groups.set(p.type,[]);
            groups.get(p.type).push(p);
        }
        for (const [type,regions] of [...groups].sort(([a],[b])=>itemName(a).localeCompare(itemName(b)))) {
            const folder=atlasFolder(list,'biomes-'+type,`${itemName(type)} (${regions.length})`);
            for (const p of regions.sort((a,b)=>biomeName(a).localeCompare(biomeName(b))||a.x-b.x||a.z-b.z||a.y-b.y)) {
                const r=row(folder), name=biomeName(p);
                const label=labelButton(name,()=>goToResult(p));
                label.title=`${itemName(type)} · ${p.dimension} · ${p.x}, ${p.y}, ${p.z} · Go to Map`;
                r.append(label); appendBiomeNavigation(r,p);
                if (editable && editing) r.append(smallButton('Edit',()=>editPOIName(biomeKey(p),name,'Biome name',r)));
                const coords=document.createElement('div'); coords.className='atlas-result-location';
                coords.textContent=`${p.dimension} · ${p.x}, ${p.y}, ${p.z}`; folder.append(coords);
            }
        }
    }
    function structureKey(p) { return `structure:${p.dimension}:${p.type}:${p.startChunk.join(':')}`; }
    function indexedStructures(kind='generatedStructures') {
        return worldPOIs.flatMap(({record,dimension}) => (Array.isArray(record[kind]) ? record[kind] : []).filter(p =>
            p && typeof p.type==='string' && /^[a-z0-9_.:/-]{1,256}$/.test(p.type) &&
            Array.isArray(p.startChunk) && p.startChunk.length===2 && p.startChunk.every(Number.isSafeInteger) &&
            Array.isArray(p.bounds) && p.bounds.length===6 && p.bounds.every(Number.isSafeInteger) &&
            p.bounds.slice(0,3).every((v,i)=>v<=p.bounds[i+3]) && [p.x,p.y,p.z].every(Number.isSafeInteger)
        ).map(p=>({...p,dimension})));
    }
    function structureName(p) {
        const key=structureKey(p), custom=annotations[key]?.name?.trim();
        if (custom) return custom;
        return townNames ? `${resolveTown({name:''},[],worldFolder+':'+key).name} ${itemName(p.type)}` : `${itemName(p.type)} (${p.startChunk.join(', ')})`;
    }
    function structureBoundsText(p) {
        const b=p.bounds;
        return `${p.dimension} · ${b[3]-b[0]+1} × ${b[4]-b[1]+1} × ${b[5]-b[2]+1} blocks · XYZ ${b.slice(0,3).join(', ')} to ${b.slice(3).join(', ')}`;
    }
    function goToStructure(p) {
        if (p.dimension===dimensionName) { const b=p.bounds; frame(b[0]-4,b[2]-4,b[3]+5,b[5]+5); }
        else goToResult(p);
    }
    function appendStructureNavigation(parent,p) {
        parent.append(smallButton('Go To',()=>goToStructure(p)));
        if (p.dimension===dimensionName && p.dimension==='overworld') {
            const tp=smallButton('Surface TP',()=>copyTerrainTP(terrainCommand([p.x,p.z])));
            tp.title='Copy terrain surface TP at structure center X/Z, not a guaranteed safe landing'; parent.append(tp);
        }
    }
    function appendStructurePlaces(parent,structures) {
        const list=atlasFolder(parent,'places-structures',`Structures (${structures.length})`);
        const generated=atlasFolder(list,'structures-generated',`Generated (${structures.length})`);
        const coverage=worldPOIs.filter(({record})=>record.structureCoverage);
        const incomplete=coverage.reduce((n,{record})=>n+(record.structureCoverage.incompleteChunks||0),0);
        if (!coverage.length || coverage.length!==worldPOIs.length || incomplete) {
            const note=document.createElement('div'); note.className='atlas-result-location';
            note.textContent=!coverage.length?'Structure index unavailable; update the world map.':`Saved structure coverage is partial${incomplete?` (${incomplete} incomplete or unsupported chunks)`:''}.`;
            generated.append(note);
        }
        const groups=new Map();
        for (const p of structures) { if (!groups.has(p.type)) groups.set(p.type,[]); groups.get(p.type).push(p); }
        for (const [type,entries] of [...groups].sort(([a],[b])=>itemName(a).localeCompare(itemName(b)))) {
            const folder=atlasFolder(generated,'structures-generated-'+type,`${itemName(type)} (${entries.length})`);
            for (const p of entries.sort((a,b)=>structureName(a).localeCompare(structureName(b)))) {
                const r=row(folder), name=structureName(p), label=labelButton(name,()=>goToStructure(p));
                label.title=structureBoundsText(p); r.append(label); appendStructureNavigation(r,p);
                if (editable && editing) r.append(smallButton('Edit',()=>editPOIName(structureKey(p),name,'Structure name',r)));
                const coords=document.createElement('div');coords.className='atlas-result-location';coords.textContent=structureBoundsText(p);folder.append(coords);
            }
        }
    }
    // Group by actual dimension-local village bounds, never by a nearby village
    // across a dimension. Records beyond every village remain independently visible.
    function groupByVillage(entries) {
        const villages = new Map(worldPOIs.map(({record,dimension})=>[dimension,dimensionVillages(record,dimension)]));
        const groups = new Map();
        for (const p of entries) {
            const v=closestVillage(p,(villages.get(p.dimension)||[]).filter(v=>inVillage(p,v)));
            if(v && !shownPlace(v)) continue;
            const key=v?placeKey(v):'outside:'+p.dimension;
            if(!groups.has(key))groups.set(key,{name:(v?townName(v):'Outside villages')+' · '+p.dimension,entries:[]});
            groups.get(key).entries.push(p);
        }
        return [...groups].sort((a,b)=>a[0].startsWith('outside:')-b[0].startsWith('outside:') || a[1].name.localeCompare(b[1].name));
    }
    function populateOnOpen(list, render) {
        const detail=list.parentElement; let populated=false;
        const populate=()=>{if(!detail.open||populated)return;populated=true;render();};
        detail.addEventListener('toggle',populate);populate();
    }
    function appendVillageGroups(parent,key,entries,render) {
        for(const [id,group] of groupByVillage(entries)) {
            const list=atlasFolder(parent,key+'-'+id,`${group.name} (${group.entries.length})`);
            populateOnOpen(list,()=>render(list,group.entries));
        }
    }
    function appendBuildPlaces(parent,builds) {
        const folder=atlasFolder(parent,'places-builds',`Builds (${builds.length})`);
        const note=document.createElement('div'); note.className='atlas-result-location';
        const coverage=worldPOIs.filter(({record})=>record.buildCoverage);
        note.textContent=!coverage.length?'Build index unavailable; update the world map.':
            'Possible player builds · estimated bounds, not verified authorship.' + (coverage.length!==worldPOIs.length || coverage.some(({record})=>record.buildCoverage.incompleteChunks) ? ' Partial terrain coverage.' : '');
        folder.append(note);
        appendVillageGroups(folder,'builds-village',builds,(list,entries)=>{
            for (const p of entries.sort((a,b)=>structureName(a).localeCompare(structureName(b)))) {
                const r=row(list), name=structureName(p), label=document.createElement('span');
                label.textContent=name; label.style.cssText='flex:1;min-width:0;overflow-wrap:anywhere'; label.title=structureBoundsText(p);
                r.append(label,smallButton('Go To',()=>goToStructure(p)));
                if(editable && editing)r.append(smallButton('Edit',()=>editPOIName(structureKey(p),name,'Build name',r)));
                const coords=document.createElement('div');coords.className='atlas-result-location';coords.textContent=structureBoundsText(p);list.append(coords);
            }
        });
    }
    const thingGroups=[['signs','Signs'],['books','Books'],['chests','Chests']];
    const cinterThingGroups=[['collections','Collection Boxes'],['terminals','Terminals'],['binders','Binders'],['cards','Cards'],['graphic_novels','Graphic Novels'],['magazine_racks','Magazine Racks']];
    function indexedThings(kind) {
        return worldPOIs.flatMap(({record,dimension})=>(Array.isArray(record[kind])?record[kind]:[])
            .filter(p=>p && [p.x,p.y,p.z].every(Number.isFinite)).map(p=>({...p,dimension})))
            .filter(p=>editing || !places.some(v=>v.dimension===p.dimension && hiddenPlace(v) && inVillage(p,v)));
    }
    function thingLabel(kind,label,p) {
        if (kind==='signs') return (p.lines || [p.text]).filter(Boolean).join(' / ') || 'Blank sign';
        if (kind==='chests') return `Chest (${(p.contents || []).length} slots)`;
        if (kind==='books' || kind==='graphic_novels') return (p.title || (kind==='books'?(p.item?itemName(p.item):'Untitled book'):'Untitled graphic novel')) + (p.count>1?' × '+p.count:'');
        return `${label}${p.size?' '+p.size:''}${p.count>1?' × '+p.count:''}${p.placed===false?' · Stored':''}`;
    }
    function appendThingRows(list,kind,label,entries) {
        for(const p of entries) {
            const r=row(list); r.style.flexWrap='wrap';
            const b=labelButton(thingLabel(kind,label,p),()=>goToResult(p)); b.title=`${p.dimension} · ${p.x}, ${p.y}, ${p.z}`;
            r.append(b,smallButton('Go To',()=>goToResult(p)),smallButton('TP',()=>copyResult(p)));
            if(kind==='books'||kind==='graphic_novels')r.append(smallButton('Read',()=>showBook(p)));
            if(kind==='chests') {
                const inventory=atlasFolder(list,`thing-chest-${p.dimension}:${p.x}:${p.y}:${p.z}`,'Contents');
                populateOnOpen(inventory,()=>{for(const item of p.contents||[]){const line=document.createElement('div');line.className='atlas-result-location';line.textContent=`${itemName(item.item)} × ${item.count}`;inventory.append(line);}});
            }
        }
    }
    function appendThings(parent,groups) {
        for(const [kind,label,entries] of groups) {
            const list=atlasFolder(parent,'things-'+kind,`${label} (${entries.length})`);
            populateOnOpen(list,()=>{
                if(!entries.length){const empty=document.createElement('div');empty.className='atlas-result-location';empty.textContent=worldPOIs.some(({record})=>Array.isArray(record[kind]))?'No indexed objects':'Index unavailable';list.append(empty);return;}
                if(['signs','books','chests'].includes(kind))appendVillageGroups(list,'things-'+kind,entries,(folder,items)=>appendThingRows(folder,kind,label,items));
                else appendThingRows(list,kind,label,entries);
            });
        }
    }
    function refreshThings(groups,cinterGroups,portfolioURL) {
        const list=thingsSection.list;
        list.replaceChildren();
        const count=groups.concat(cinterGroups).reduce((n,g)=>n+g[2].length,0);
        thingsSection.title.textContent=`Things (${count})`;
        const portfolio=atlasFolder(list,'things-portfolio','Portfolio');
        if (portfolioURL) {const link=document.createElement('a');link.href=portfolioURL;link.textContent='Open Portfolio';portfolio.append(link);}
        else {const note=document.createElement('div');note.className='atlas-result-location';note.textContent='Portfolio unavailable for this map';portfolio.append(note);}
        appendThings(list,groups);
        const cinter=atlasFolder(list,'things-cinterforge',`CinterForge (${cinterGroups.reduce((n,g)=>n+g[2].length,0)})`);
        appendThings(cinter,cinterGroups);
    }
    function refreshLists() {
        const shownPeople = displayedPeople();
        const biomes = indexedBiomes();
        const structures = indexedStructures();
        const builds = indexedStructures('builds');
        const things=thingGroups.map(([kind,label])=>[kind,label,indexedThings(kind)]);
        const cinterThings=cinterThingGroups.map(([kind,label])=>[kind,label,indexedThings(kind)]);
        const portfolioURL=document.querySelector('header a[href="/portfolio"]')?.getAttribute('href') || '';
        const indexedPeople = worldPOIs.flatMap(({record,dimension}) => (record.villagers || []).filter(p => [p.x,p.y,p.z].every(Number.isFinite)).map(p => ({...p,dimension})));
        const key = JSON.stringify([presenceKnown, [...unavailableEditions], places, biomes, structures, builds, things, cinterThings, portfolioURL, worldPOIs.map(({record,dimension})=>[dimension,record.biomeCoverage,record.structureCoverage,record.buildCoverage]), indexedPeople, shownPeople.map(p => p.liveId ? { ...p, posX: 0, posY: 0, posZ: 0, yaw: 0 } : p), annotations, editing, gpsFollow]);
        if (key === metadataKey)
            return;
        // Metadata polling must never replace an open editor or discard a draft.
        if (activePlaceEditor || placeDrag || orderSaving || (sidebar.contains(document.activeElement) && document.activeElement.tagName === 'INPUT'))
            return;
        metadataKey = key;
        const scrollTop = sidebar.scrollTop;
        for (const folder of sidebar.querySelectorAll('details[data-atlas-folder]')) atlasFolderOpen.set(folder.dataset.atlasFolder,folder.open);
        placesSection.list.replaceChildren();
        peopleSection.list.replaceChildren();
        const ordered = orderedPlaces().filter(({ v }) => shownPlace(v));
        placesSection.title.textContent = `Places (${ordered.length + biomes.length + structures.length + builds.length})`;
        peopleSection.title.textContent = `People (${shownPeople.length}${presenceKnown ? ` · ${shownPeople.filter(p => presence(p) === 'online').length} online${unavailableEditions.size ? ' · partial' : ''}` : ''})`;
        const villageList = atlasFolder(placesSection.list, 'places-villages', `Villages (${ordered.length})`);
        ordered.forEach(({ v, i }) => {
            const k = placeKey(v), r = row(villageList), name = townName(v);
            r.classList.add('place-row');
            r.dataset.placeKey = k;
            const label = labelButton(`${name} (${v.villagerCount})`, () => { selectedVillage = k; frame(v.minX, v.minZ, v.maxX + 1, v.maxZ + 1); refreshSearch(); draw(); });
            label.title = `${name} (${v.villagerCount}) · ${annotations[k]?.name ? 'Custom name' : v.nameSource}`;
            if (editing) r.append(placeDragHandle(v, r), inputColor(k, i));
            else r.append(colorSwatch(k, i));
            r.append(label);
            if (hiddenPlace(v)) r.style.opacity = ".65";
            if (!editing) return;
            const hide = document.createElement("button"); hide.type = "button"; hide.textContent = hiddenPlace(v) ? "Show" : "Hide";
            hide.title = "Toggle visibility in View mode"; hide.onclick = () => saveAnnotation(k, { hidden: !hiddenPlace(v) }); r.append(hide);
            const edit = document.createElement('button');
            edit.type = 'button';
            edit.textContent = 'Edit';
            edit.addEventListener('click', () => editPlaceName(v, r));
            r.append(edit);
        });
        appendBiomePlaces(placesSection.list,biomes);
        appendStructurePlaces(placesSection.list,structures);
        appendBuildPlaces(placesSection.list,builds);
        refreshThings(things,cinterThings,portfolioURL);
        const playerList = atlasFolder(peopleSection.list, 'people-players', `Players (${shownPeople.length})`);
        orderedPeople().forEach(({ p, seed }, i) => {
            const k = playerKey(p), n = i + 1, r = row(playerList);
            r.classList.add("place-row"); r.dataset.placeKey = k; if (p.liveOnly) r.dataset.liveOnly = "true";
            if (editing && !p.liveOnly) r.append(placeDragHandle(p, r, "player"), inputColor(k, seed - 1));
            else { const swatch = document.createElement('span'); swatch.className = 'atlas-player-swatch'; swatch.dataset.state = presence(p); swatch.style.setProperty('--player-color', colorFor(k, seed - 1)); swatch.setAttribute('aria-hidden', 'true'); r.append(swatch); }
            if (p.skin) {
                const face = document.createElement('span'), im = document.createElement('img');
                face.style.cssText = 'width:28px;height:28px;position:relative;overflow:hidden;flex-shrink:0';
                im.alt = 'Player skin';
                im.src = new URL(p.skin, mapRoot);
                im.style.cssText = 'position:absolute;width:224px;max-width:none;height:auto;left:-28px;top:-28px;image-rendering:pixelated';
                face.append(im);
                r.append(face);
            } else {
                const face = document.createElement('span'); face.className = 'atlas-player-fallback'; face.setAttribute('aria-hidden', 'true'); face.textContent = p.playerName ? String(p.playerName).slice(0, 1).toUpperCase() : '?'; r.append(face);
            }
            const state = presence(p), stateLabel = state === 'online' ? 'Online' : state === 'offline' ? 'Offline' : managedAtlas && !live ? 'Unknown' : 'Saved';
            const b = labelButton(`${n}. ${p.playerName || p.uuid}${p.edition === 'bedrock' ? ' (Bedrock)' : ''}`, () => {
                const current = displayedPeople().find(q => p.liveId ? q.liveId === p.liveId : q.uuid === p.uuid);
                if (current) followPlayer(current);
            });
            b.classList.add('atlas-player-name'); b.dataset.state = state;
            b.setAttribute('aria-label', `${b.textContent} · ${stateLabel}`);
            b.title = p.online ? 'Online — follow live position' : p.connected ? 'Online — live position unavailable' : p.hasPosition ? `${stateLabel} — ${p.dimension}: last known position` : `${stateLabel} — last position unavailable`;
            b.disabled = !p.online && !p.connected && !(p.hasPosition&&p.dimension&&[p.posX,p.posZ].every(Number.isFinite));
            if (p.liveId && p.liveId === gpsFollow) { b.setAttribute('aria-pressed', 'true'); b.style.background = '#c9e2b0'; b.style.fontWeight = 'bold'; }
            const badge = document.createElement('span'); badge.className = 'atlas-player-presence'; badge.dataset.state = state; badge.textContent = stateLabel; badge.setAttribute('aria-hidden', 'true'); r.append(b, badge);
            // Player save-file mutations are intentionally unavailable. Live
            // player operations must go through the Minecraft command interface.
        });
        if (!ordered.length) {
            const e = document.createElement('p');
            e.textContent = 'No detected villages';
            villageList.append(e);
        }
        if (!shownPeople.length) {
            const e = document.createElement('p');
            e.textContent = 'No player records available';
            playerList.append(e);
        }
        const residents = indexedPeople.filter(p => !p.wandering), traders = indexedPeople.filter(p => p.wandering);
        const residentList = atlasFolder(peopleSection.list, 'people-villagers', `Villagers (${residents.length})`);
        const traderList = atlasFolder(peopleSection.list, 'people-traders', `Wandering Traders (${traders.length})`);
        const groups = new Map();
        function personRow(parent,p,town) {
            const trades = Array.isArray(p.trades) ? p.trades : [];
            const list = atlasFolder(parent, 'people-merchant-'+merchantFolderKey(p), `${villagerName(p)} (${trades.length})`);
            const info = document.createElement('div'); info.className = 'atlas-result-location';
            info.textContent = `${itemName(p.profession)}${p.level ? ' · Level '+p.level : ''} · ${town} · ${p.x}, ${p.y}, ${p.z}`;
            list.append(info);
            const r = row(list);
            r.style.flexWrap = 'wrap';
            r.append(smallButton('Go To', () => goToResult(p)),smallButton('TP', () => copyResult(p)));
            if (editable && editing && villagerKey(p)) r.append(smallButton('Edit', () => editPOIName(villagerKey(p),villagerName(p),'Person name',r)));
            appendMerchantTrades(list,p);
        }
        for (const {record,dimension} of worldPOIs) {
            const villages = dimensionVillages(record, dimension);
            for (const p of residents.filter(p => p.dimension === dimension)) {
                const village = closestVillage(p,villages.filter(v => inVillage(p,v)));
                if (village && !shownPlace(village)) continue;
                const key = village ? placeKey(village) : 'outside:'+dimension;
                if (!groups.has(key)) groups.set(key,{name:(village ? townName(village) : 'Outside villages')+' · '+dimension,people:[]});
                groups.get(key).people.push(p);
            }
        }
        for (const [key,group] of groups) {
            const list = atlasFolder(residentList,'people-'+key,`${group.name} (${group.people.length})`);
            for (const p of group.people.sort((a,b)=>villagerName(a).localeCompare(villagerName(b)))) personRow(list,p,group.name);
        }
        for (const p of traders) personRow(traderList,p,p.dimension);
        sidebar.scrollTop = scrollTop;
    }
    // World statistics use the existing save snapshot, not the selected village
    // or the live player feed. PFF bounds are the mapped Overworld rectangle.
    let overworldArea = null, worldStatsBusy = false;
    const compactStats = matchMedia('(max-width:760px), (pointer:coarse) and (max-width:1100px)');
    async function refreshWorldStats() {
        const node = document.querySelector('.atlas-world-stats');
        if (!node || compactStats.matches || worldStatsBusy || live) return;
        if (dimensionName === 'overworld') {
            const { w, h } = map.viewport();
            if (w > 0 && h > 0) overworldArea = w * h;
        } else if (overworldArea === null) {
            const url = links.find(link => link.dataset.dimension === 'overworld')?.dataset.pff;
            if (url && CinterForgeMap.pffDimensions) {
                worldStatsBusy = true;
                try { const { w, h } = await CinterForgeMap.pffDimensions(url); overworldArea = w * h; }
                catch (_) { /* unavailable map geometry is not a zero area */ }
                finally { worldStatsBusy = false; }
            }
        }
        const records = worldPOIs.filter(({ record }) => Array.isArray(record.villages));
        const villages = new Map();
        for (const { record, dimension } of records) for (const v of record.villages) {
            if (Number.isFinite(v.bellX) && Number.isFinite(v.bellZ))
                villages.set(placeKey({ ...v, dimension }), v);
        }
        const population = records.reduce((total, { record }) => total + (Array.isArray(record.villagers) ? record.villagers.filter(p => !p.wandering).length : (record.villages || []).reduce((n, v) => n + (Number.isFinite(v.villagerCount) ? v.villagerCount : 0), 0)), 0);
        const dates = [...villages.values()].map(v => v.firstSeen).filter(v => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)).sort();
        const populationText = document.createElement('span');
        populationText.textContent = 'Population: ' + (records.length ? population.toLocaleString() : 'Unknown');
        populationText.title = 'Indexed villager population from the last map scan';
        const areaText = document.createElement('span');
        areaText.textContent = 'Area: ' + (overworldArea === null ? 'Unknown' : overworldArea.toLocaleString() + ' m²');
        areaText.title = 'Mapped Overworld bounding rectangle, including gaps';
        const dateText = document.createElement('div');
        dateText.textContent = 'Discovered: ' + (dates[0] || 'Unknown');
        dateText.title = 'Earliest recorded village discovery; not the world creation date';
        node.replaceChildren(populationText, document.createTextNode(' · '), areaText, dateText);
        node.hidden = false;
    }
    compactStats.addEventListener('change', () => void refreshWorldStats());
    // Fetch the current dimension’s POIs, players and persisted annotation overrides.
    async function refreshMetadata() {
        if (metadataBusy || !mapBase)
            return;
        metadataBusy = true;
        const revision = annotationRevision;
        try {
            try {
                await loadTownNames();
            }
            catch (e) {
                showStatus(e.message);
            }
            const base = new URL(mapBase, location.href);
            mapRoot = new URL('../', base).href;
            const folder = live ? decodeURIComponent(liveMapURL).replace(/ Zoomify$/, '') : decodeURIComponent(new URL(mapRoot).pathname.split('/').slice(-2, -1)[0]);
            const json = async (u) => {
                try {
                    const r = await fetch(u, { cache: 'no-store' });
                    return r.ok ? await r.json() : null;
                }
                catch (_) {
                    return null;
                }
            };
            const [geometry, po, players, edits, capability] = await Promise.all([json(new URL('LiveMap%20POIs.json', base)), json(new URL(encodeURIComponent(folder + ' POIs.json'), base)), json(new URL('MapPlayers.json', mapRoot)), json(new URL('MapAnnotations.json', mapRoot)), standalone ? null : json(new URL('MapCapabilities.json', mapRoot))]);
            editable = !standalone && capability?.editable === true;
            editButton.hidden = !editable; manageButton.hidden = !(managedAtlas && editable && editing); managePanel.style.display = managedAtlas && editable && editing ? 'flex' : 'none'; managePanel.hidden = !(managedAtlas && editable && editing); if (editable && editing) void renderManagement();
            if (!editable && editing) { editing = false; atlasEditor?.revoke(); editButton.textContent = 'Edit'; metadataKey = ''; if (searchTab.startsWith('design_')) searchTab = 'chests'; updateSearchControls(); }
            const dimensions = ['Overworld', 'Nether', 'End'];
            const records = await Promise.all(dimensions.map(name => name.toLowerCase() === dimensionName ? po : json(new URL(name + '/' + encodeURIComponent(folder + ' POIs.json'), mapRoot))));
            worldPOIs = records.map((record, i) => ({ record, dimension: dimensions[i].toLowerCase() })).filter(x => x.record);
            if (geometry && [geometry.originX, geometry.originZ].every(Number.isFinite))
                worldOrigin = { x: geometry.originX, z: geometry.originZ };
            worldFolder = folder;
            if (!annotationWrites && revision === annotationRevision) people = (players?.players || []).filter(p => typeof p.uuid === 'string').map(p => ({ ...p, dimension: normalizedDimension(p.dimension), ...(profiles.get(p.uuid) || {}) }));
            for (const p of people) {
                if (!profiles.get(p.uuid)?.skin && Date.now() >= (profileRetry.get(p.uuid) || 0)) {
                    profileRetry.set(p.uuid, Date.now() + 60000);
                    fetch(new URL('Profiles/' + p.uuid + '.json', mapRoot), { cache: 'no-store' }).then(r => r.ok ? r.json() : null).then(profile => {
                        if (!profile)
                            return;
                        const actual = { ...(profiles.get(p.uuid) || {}) };
                        if (profile.name)
                            actual.playerName = profile.name;
                        if (profile.skin)
                            actual.skin = profile.skin;
                        profiles.set(p.uuid, actual);
                        const found = people.find(x => x.uuid === p.uuid);
                        if (found)
                            Object.assign(found, actual);
                        refreshLists();
                        draw();
                    }).catch(() => {
                    });
                }
            }
            // A poll that began before a successful write must not overwrite it.
            // A transient failed GET must not erase saved edits either.
            if (!annotationWrites && revision === annotationRevision && edits && typeof edits === 'object')
                annotations = edits;
            refreshEffectivePlaces();
            void refreshWorldStats();
            refreshLists();
            refreshSearch();
            draw();
            if (enterEdit && editable) {
                enterEdit = false;
                if (!editing) editButton.click();
                const url = new URL(location.href); url.searchParams.delete("edit");
                history.replaceState(history.state, "", url);
            }
        }
        finally {
            metadataBusy = false;
        }
    }
    // Village information and searchable POIs share the existing map inventory.
    const villageTitle = document.createElement('h2'), villageCanvas = document.createElement('canvas'), villageStats = document.createElement('div');
    villageTitle.style.cssText = 'font-size:18px;margin:0 0 8px';
    villageCanvas.width = 640; villageCanvas.height = 340;
    villageCanvas.className = 'atlas-village-map';
    villageCanvas.setAttribute('aria-label', 'Selected village map and bounds');
    villageStats.style.cssText = 'line-height:1.6;margin:8px 0;border-bottom:1px solid #b69b6a;padding-bottom:8px';
    right.append(villageTitle, villageCanvas, villageStats);
    const scopeRow = row(right), tabRow = row(right), searchRow = row(right), filterRow = row(right);
    for (const controls of [scopeRow, tabRow, searchRow, filterRow]) controls.className = 'atlas-controls';
    const overlayRow = document.createElement('div');
    overlayRow.className = 'atlas-overlay-bar';
    overlayRow.setAttribute('role', 'group');
    overlayRow.setAttribute('aria-label', 'Map navigation and content overlays');
    const controller = document.createElement('div'), layerControls = document.createElement('div');
    controller.className = 'atlas-map-controller'; controller.setAttribute('role', 'group'); controller.setAttribute('aria-label', 'Map navigation');
    layerControls.className = 'atlas-layer-controls'; layerControls.setAttribute('role', 'group'); layerControls.setAttribute('aria-label', 'Map content overlays');
    const mobileTools = document.createElement('div'); mobileTools.className = 'mobile-atlas-tools';
    const mobileToggles = [];
    function setMobilePanel(name) { body.dataset.mobilePanel = name; for (const [key, node] of mobileToggles) if (key !== 'layers') node.setAttribute('aria-expanded', String(name === key)); }
    function mobilePanel(name) { setMobilePanel(body.dataset.mobilePanel === name ? '' : name); }
    for (const [name, label, controls] of [['places', 'People / Places', 'atlas-places'], ['search', 'Search', 'atlas-right'], ['layers', 'Layers', 'atlas-layers']]) {
        const button = document.createElement('button'); button.type = 'button'; button.textContent = label; button.setAttribute('aria-controls', controls); button.setAttribute('aria-expanded', 'false');
        button.onclick = () => { if (name === 'layers') { const open = overlayRow.dataset.mobileLayers !== 'open'; overlayRow.dataset.mobileLayers = open ? 'open' : ''; button.setAttribute('aria-expanded', String(open)); } else mobilePanel(name); };
        mobileToggles.push([name, button]); mobileTools.append(button);
    }
    layerControls.id = 'atlas-layers';
    overlayRow.append(controller, mobileTools, layerControls);
    body.after(overlayRow);
    const resultPane = document.createElement('div'), pageRow = row(document.createElement('div'));
    pageRow.className = 'atlas-pages';
    resultPane.className = 'atlas-results'; right.append(resultPane, pageRow);
    pageRow.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:3px;margin-top:8px';
    let scope = 'world', searchTab = 'chests', contentMarkers = [];
    // Future portable objects join the existing dimension POI feed when their owners
    // implement indexing. Missing arrays mean no index, never invented locations.
    const contentKinds = { generatedStructures: { label: 'Structures', searchOnly: true }, builds: { label: 'Builds', searchOnly: true }, biomes: { label: 'Biomes', searchOnly: true }, villagers: { label: 'Villagers', color: '#a8c96a' }, trades: { label: 'Trades', color: '#39ad76' }, chests: { label: 'Chests', color: '#ffd24a' }, signs: { label: 'Signs', color: '#55e8ff' }, books: { label: 'Books', color: '#f78bd4' }, terminals: { label: 'Terminals', color: '#83f28e' }, binders: { label: 'Binders', color: '#ff9b51' }, cards: { label: 'Cards', color: '#bca4ff' }, graphic_novels: { label: 'Graphic Novels', color: '#ff8fa5' }, collections: { label: 'Collections', color: '#6ab0ef' }, magazine_racks: { label: 'Magazine Racks', color: '#c9ab78' }, arcades: { label: 'CinterForge Arcades', color: '#ff783b' } };
    Object.assign(contentKinds, window.CinterForgeAtlasEditor?.layers || {});
    const enabledContentKinds = new Set(['villagers']);
    const searchStates = Object.fromEntries(Object.keys(contentKinds).map(k => [k, { query: '', page: 0, dimension: 'all', minCount: 0, nonempty: false, author: '', tradeDirection: 'buy', tradeSort: 'availability' }]));
    function smallButton(text, fn) { const b = document.createElement('button'); b.type = 'button'; b.textContent = text; b.onclick = fn; return b; }
    function panMap(dx, dz) {
        const { w, h, px, py, scale } = map.viewport();
        if (!w || !h || !scale || !mapCanvas.clientWidth || !mapCanvas.clientHeight) return;
        map.center((mapCanvas.clientWidth / 2 - px + dx * mapCanvas.clientWidth / 4) / scale, (mapCanvas.clientHeight / 2 - py + dz * mapCanvas.clientHeight / 4) / scale);
    }
    for (const [text, label, action] of [
        ['←', 'Pan west', () => panMap(-1, 0)], ['↑', 'Pan north', () => panMap(0, -1)],
        ['↓', 'Pan south', () => panMap(0, 1)], ['→', 'Pan east', () => panMap(1, 0)],
        ['+', 'Zoom in', () => map.zoom(1.3)], ['−', 'Zoom out', () => map.zoom(1 / 1.3)],
        ['Home', 'Fit entire dimension', () => map.fit()]
    ]) {
        const b = smallButton(text, action); b.title = label; b.setAttribute('aria-label', label); controller.append(b);
    }
    // GPS retains only these two map controls. Their events do not reach the canvas.
    const gpsZoom = document.createElement('div'); gpsZoom.className = 'atlas-gps-zoom';
    gpsZoom.setAttribute('role', 'group'); gpsZoom.setAttribute('aria-label', 'GPS zoom');
    for (const [text, label, factor] of [['+', 'Zoom in', 1.3], ['−', 'Zoom out', 1 / 1.3]]) {
        const b = smallButton(text, () => { if (gpsFollow) { map.zoom(factor); updateGPS(); draw(); } });
        b.title = label; b.setAttribute('aria-label', label); gpsZoom.append(b);
    }
    mapPane.append(gpsZoom);
    function isDesignLayer(kind) { return kind.startsWith('design_'); }
    function designLayersAvailable() { return managedAtlas && editing && !!atlasEditor?.isAvailable(); }
    function updateSearchControls() {
        for (const [k, b] of scopeButtons) b.setAttribute('aria-pressed', String(scope === k));
        for (const [kind, button] of tabButtons) {
            button.setAttribute('aria-pressed', String(searchTab === kind));
            button.hidden = isDesignLayer(kind) && !designLayersAvailable();
        }
        searchInput.placeholder = { generatedStructures: 'Search structure names or types…', biomes: 'Search biome names or types…', villagers: 'Search villager names or professions…', trades: 'Search trade items or enchantments…', chests: 'Search item names…', signs: 'Search sign text…', books: 'Search book text…' }[searchTab] || `Search ${contentKinds[searchTab].label.toLowerCase()}…`;
        searchInput.value = searchStates[searchTab].query;
        const state = searchStates[searchTab]; dimensionFilter.value = state.dimension;
        minCount.hidden = searchTab !== 'chests'; minCount.value = String(state.minCount || '');
        signFilter.hidden = searchTab !== 'signs'; signFilter.value = state.nonempty ? 'nonempty' : 'all';
        authorFilter.hidden = searchTab !== 'books' && searchTab !== 'graphic_novels'; authorFilter.value = state.author;
        tradeDirection.hidden = tradeSort.hidden = searchTab !== 'trades'; tradeDirection.value = state.tradeDirection; tradeSort.value = state.tradeSort;
    }
    const scopeButtons = ['village', 'world'].map(k => [k, smallButton(k === 'village' ? 'Place' : 'World', () => { scope = k; searchStates[searchTab].page = 0; updateSearchControls(); refreshSearch(true); draw(); })]);
    for (const [, b] of scopeButtons) { b.style.flex = '1'; scopeRow.append(b); }
    const overlayButton = smallButton('Show all', () => {
        const availableKinds = Object.keys(contentKinds).filter(kind => !contentKinds[kind].searchOnly && (!isDesignLayer(kind) || designLayersAvailable()));
        const all = availableKinds.every(kind => enabledContentKinds.has(kind));
        enabledContentKinds.clear();
        if (!all) {
            for (const kind of availableKinds) enabledContentKinds.add(kind);
        }
        updateOverlayControls(); refreshContentMarkers(); draw();
    });
    overlayButton.setAttribute('aria-label', 'Show all content overlays');
    overlayButton.title = 'Toggle all content overlays at every height in the selected scope';
    layerControls.append(overlayButton);
    const overlayButtons = Object.entries(contentKinds).filter(([,kind])=>!kind.searchOnly).map(([kind, { label, color }]) => {
        const entry = smallButton(label, () => {
            if (enabledContentKinds.has(kind)) enabledContentKinds.delete(kind); else enabledContentKinds.add(kind);
            updateOverlayControls(); refreshContentMarkers(); draw();
        });
        entry.setAttribute('aria-label', label + ' overlay');
        const dot = document.createElement('span'); dot.style.cssText = `display:inline-block;width:7px;height:7px;background:${color};border:1px solid #352719;margin-right:3px`; entry.prepend(dot); layerControls.append(entry); return [kind, entry];
    });
    function updateOverlayControls() {
        const availableKinds = Object.keys(contentKinds).filter(kind => !contentKinds[kind].searchOnly && (!isDesignLayer(kind) || designLayersAvailable()));
        const all = availableKinds.every(kind => enabledContentKinds.has(kind));
        overlayButton.textContent = all ? 'Hide all' : 'Show all';
        overlayButton.setAttribute('aria-label', all ? 'Hide all content overlays' : 'Show all content overlays');
        overlayButton.setAttribute('aria-pressed', all ? 'true' : enabledContentKinds.size ? 'mixed' : 'false');
        const record = worldPOIs.find(p => p.dimension === dimensionName)?.record;
        for (const [kind, b] of overlayButtons) {
            b.hidden = isDesignLayer(kind) && !designLayersAvailable();
            const available = isDesignLayer(kind) ? designLayersAvailable() : kind === 'trades' ? record?.villagers?.some(p => Array.isArray(p.trades)) : Array.isArray(record?.[kind]);
            b.setAttribute('aria-pressed', String(enabledContentKinds.has(kind)));
            b.title = available ? `Toggle ${contentKinds[kind].label.toLowerCase()} locations` : `${contentKinds[kind].label} not indexed in this dimension yet`;
            b.style.opacity = available ? '1' : '.65';
        }
    }
    updateOverlayControls();
    const tabButtons = Object.keys(contentKinds).map(k => [k, smallButton(contentKinds[k].label, () => { searchTab = k; if (k==='biomes' || k==='generatedStructures' || k==='builds') scope='world'; updateSearchControls(); refreshSearch(true); })]);
    tabRow.style.flexWrap = 'wrap';
    for (const [, b] of tabButtons) { b.style.flex = '1 0 auto'; tabRow.append(b); }
    const searchInput = document.createElement('input'); searchInput.type = 'search'; searchInput.style.cssText = 'min-width:0;flex:1;padding:6px';
    searchInput.addEventListener('input', () => { const state = searchStates[searchTab]; state.query = searchInput.value; state.page = 0; refreshSearch(true); });
    const filtersButton = smallButton('Filter', () => { filterRow.hidden = !filterRow.hidden; filterRow.style.display = filterRow.hidden ? 'none' : 'flex'; });
    searchRow.append(searchInput, filtersButton);
    filterRow.hidden = true; filterRow.style.display = 'none';
    const dimensionFilter = document.createElement('select'); dimensionFilter.setAttribute('aria-label', 'Dimension filter');
    for (const k of ['all', 'overworld', 'nether', 'end']) { const o = document.createElement('option'); o.value = k; o.textContent = k === 'all' ? 'All dimensions' : k[0].toUpperCase() + k.slice(1); dimensionFilter.append(o); }
    dimensionFilter.onchange = () => { const state = searchStates[searchTab]; state.dimension = dimensionFilter.value; state.page = 0; refreshSearch(true); }; filterRow.append(dimensionFilter);
    const minCount = document.createElement('input'); minCount.type = 'number'; minCount.min = '1'; minCount.placeholder = 'Min count'; minCount.title = 'Minimum item quantity per chest'; minCount.style.cssText = 'min-width:0;width:90px'; minCount.oninput = () => { const state = searchStates.chests; state.minCount = Math.max(0, Number(minCount.value) || 0); state.page = 0; refreshSearch(true); };
    const signFilter = document.createElement('select'); signFilter.setAttribute('aria-label', 'Sign text filter'); for (const [value, label] of [['all', 'All signs'], ['nonempty', 'With text']]) { const o = document.createElement('option'); o.value = value; o.textContent = label; signFilter.append(o); } signFilter.onchange = () => { searchStates.signs.nonempty = signFilter.value === 'nonempty'; searchStates.signs.page = 0; refreshSearch(true); };
    const authorFilter = document.createElement('input'); authorFilter.placeholder = 'Author'; authorFilter.setAttribute('aria-label', 'Book author filter'); authorFilter.style.cssText = 'min-width:0;width:100px'; authorFilter.oninput = () => { searchStates.books.author = authorFilter.value; searchStates.books.page = 0; refreshSearch(true); }; filterRow.append(minCount, signFilter, authorFilter);
    function tradeFilter(label, options, field) {
        const select = document.createElement('select'); select.setAttribute('aria-label', label);
        for (const [value,text] of options) { const o=document.createElement('option'); o.value=value; o.textContent=text; select.append(o); }
        select.onchange=()=>{searchStates.trades[field]=select.value;searchStates.trades.page=0;refreshSearch(true);};
        filterRow.append(select); return select;
    }
    const tradeDirection = tradeFilter('Trade direction',[['buy','Buy items'],['sell','Sell items']],'tradeDirection');
    const tradeSort = tradeFilter('Trade order',[['availability','Availability'],['price','Emerald price'],['name','Trader name']],'tradeSort');
    updateSearchControls();
    function activeVillage() {
        const candidates = orderedPlaces().filter(({ v }) => shownPlace(v));
        let found = candidates.find(({ v }) => placeKey(v) === selectedVillage);
        if (!found) { found = candidates[0]; selectedVillage = found ? placeKey(found.v) : ''; }
        return found;
    }
    function drawVillagePreview() {
        const v = activeVillage(), c = villageCanvas.getContext('2d');
        if (!v || !worldOrigin || !map.viewport().w || !map.paintRegion) { c.fillStyle = '#e8d6a9'; c.fillRect(0, 0, villageCanvas.width, villageCanvas.height); return; }
        const p = map.paintRegion(c, villageCanvas.width, villageCanvas.height, v.v.minX - worldOrigin.x, v.v.minZ - worldOrigin.z, v.v.maxX + 1 - worldOrigin.x, v.v.maxZ + 1 - worldOrigin.z);
        c.strokeStyle = '#352719'; c.lineWidth = 7; c.strokeRect(p.x, p.y, p.w, p.h); c.strokeStyle = colorFor(placeKey(v.v), v.i); c.lineWidth = 4; c.strokeRect(p.x, p.y, p.w, p.h);
        const ratio = p.w / (v.v.maxX - v.v.minX + 1);
        drawContentMarkers(c, (x, z) => [p.x + (x - v.v.minX) * ratio, p.y + (z - v.v.minZ) * ratio], villageCanvas.width, villageCanvas.height, contentMarkers.filter(m => inVillage(m, v.v)), villageCanvas.width / Math.max(1, villageCanvas.clientWidth));
    }
    function itemName(id) {
        const value = String(id || '');
        const sizes = { '1': '1 × 1', '2': '2 × 2', '3': '3 × 3', '4': '4 × 4', sm: '2 × 1', med: '3 × 2', lg: '4 × 3', xl: '5 × 4' };
        const terminal = value.match(/^cinter:terminal_(1|2|3|4|sm|med|lg|xl)$/);
        if (terminal) return 'CinterForge Terminal ' + sizes[terminal[1]];
        const names = { 'cinter:card': 'Card', 'cinter:binder': 'Binder', 'cinter:graphic_novel': 'Graphic Novel', 'cinter:collection': 'Collection', 'cinter:magazine_rack': 'Magazine Rack', 'cinter:cinterforge': 'CinterForge Arcade', 'cinter:cinter_spawn_egg': 'Cinter Spawn Egg' };
        return names[value] || value.replace(/^minecraft:/, '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
    }
    // A village is an inclusive horizontal footprint through the entire dimension.
    // Never compare a POI's Y against the terrain height or a villager's elevation.
    function inVillage(p, v) { return Number.isFinite(p.x) && Number.isFinite(p.z) && p.x >= v.minX && p.x <= v.maxX && p.z >= v.minZ && p.z <= v.maxZ; }
    function inContentScope(p, villages) {
        if (!p || ![p.x, p.y, p.z].every(Number.isFinite)) return false;
        if (!editing && villages.some(v => hiddenPlace(v) && inVillage(p, v))) return false;
        return scope === 'world' || villages.some(v => shownPlace(v) && placeKey(v) === selectedVillage && inVillage(p, v));
    }
    function refreshContentMarkers() {
        contentMarkers = [];
        if (!enabledContentKinds.size) return;
        const record = worldPOIs.find(p => p.dimension === dimensionName)?.record;
        if (!record) return;
        // All indexed locations, not the paginated or text-filtered search results.
        // A book and its chest may share a block; retain both types in one marker.
        const positions = new Map();
        for (const kind of enabledContentKinds) for (const p of kind === 'trades' ? (record.villagers || []).filter(p => p.trades?.length) : Array.isArray(record[kind]) ? record[kind] : []) {
            if (!inContentScope(p, places)) continue;
            const key = `${p.x}:${p.z}`;
            if (!positions.has(key)) positions.set(key, { x: p.x, z: p.z, kinds: new Set(), names: [] });
            const marker = positions.get(key); marker.kinds.add(kind); if (kind === 'villagers') marker.names.push(villagerName(p));
        }
        contentMarkers = [...positions.values()];
    }
    function drawContentMarkers(c, project, width, height, markers, pixelScale = 1) {
        if (!enabledContentKinds.size) return;
        c.save();
        const size = 4 * pixelScale;
        c.lineWidth = pixelScale; c.strokeStyle = '#352719';
        for (const { x, z, kinds, names } of markers) {
            const [sx, sy] = project(x + .5, z + .5);
            if (sx < -size * 2 || sx > width + size * 2 || sy < -size * 2 || sy > height + size * 2) continue;
            let index = 0;
            for (const kind of kinds) {
                // Tiny adjacent squares only when multiple categories share X/Z.
                const left = sx + (index++ - (kinds.size - 1) / 2) * (size + pixelScale) - size / 2, top = sy - size / 2;
                if (kind === 'villagers') {
                    const r = 5 * pixelScale; c.fillStyle = '#c7ac82'; c.fillRect(left - r / 2, top - r / 2, r * 2, r * 2); c.strokeRect(left - r / 2, top - r / 2, r * 2, r * 2);
                    c.fillStyle = '#385839'; c.fillRect(left, top, r / 2, pixelScale); c.fillRect(left + r, top, r / 2, pixelScale); c.fillStyle = '#8b6747'; c.fillRect(left + r / 2, top + pixelScale, r / 2, 3 * pixelScale);
                    if (names?.length && map.viewport().scale >= 4 && pixelScale === 1) { c.font = '11px system-ui'; const label = names[0] + (names.length > 1 ? ` +${names.length - 1}` : ''); c.lineWidth = 3; c.strokeStyle = '#fff4d0'; c.strokeText(label, sx + 9, sy - 6); c.fillStyle = '#352719'; c.fillText(label, sx + 9, sy - 6); c.lineWidth = pixelScale; c.strokeStyle = '#352719'; }
                } else { c.fillStyle = contentKinds[kind].color; c.fillRect(left, top, size, size); c.strokeRect(left, top, size, size); }
            }
        }
        c.restore();
    }
    function dimensionVillages(record, dimension) {
        if (dimension === dimensionName) return places;
        return (record.villages || []).filter(v => [v.bellX, v.bellZ, v.minX, v.minZ, v.maxX, v.maxZ].every(Number.isFinite)).map(raw => { const v = effectiveVillage(raw, dimension); return { ...v, autoName: resolveTown(v, record.signs || [], worldFolder + ':' + placeKey(v)).name }; });
    }
    function closestVillage(p, villages) { let nearest = null, distance = Infinity; for (const v of villages) { const d = (p.x - v.bellX) ** 2 + (p.z - v.bellZ) ** 2; if (d < distance) { distance = d; nearest = v; } } return nearest; }
    function searchResults() {
        const state = searchStates[searchTab];
        const query = state.query.trim().toLowerCase();
        const results = [];
        if (isDesignLayer(searchTab)) return atlasEditor?.searchable(searchTab, query) || [];
        if (searchTab==='generatedStructures' || searchTab==='builds') return indexedStructures(searchTab).filter(p =>
            (state.dimension==='all' || state.dimension===p.dimension) &&
            (scope==='world' || (p.dimension===dimensionName && inContentScope(p,places))) &&
            `${structureName(p)} ${p.type} ${itemName(p.type)}`.toLowerCase().includes(query)
        ).map(p=>({...p,name:structureName(p)})).sort((a,b)=>a.name.localeCompare(b.name));
        if (searchTab==='biomes') return indexedBiomes().filter(p =>
            (state.dimension==='all' || state.dimension===p.dimension) &&
            (scope==='world' || (p.dimension===dimensionName && inContentScope(p,places))) &&
            `${biomeName(p)} ${p.type} ${itemName(p.type)}`.toLowerCase().includes(query)
        ).map(p=>({...p,name:biomeName(p)})).sort((a,b)=>a.name.localeCompare(b.name)||a.x-b.x||a.z-b.z||a.y-b.y);
        for (const { record, dimension } of worldPOIs) {
            if (state.dimension !== 'all' && state.dimension !== dimension) continue;
            const villages = dimensionVillages(record, dimension);
            const visible = villages.filter(shownPlace);
            for (const p of record[searchTab === 'trades' ? 'villagers' : searchTab] || []) {
                if (!inContentScope(p, villages)) continue;
                const member = scope === 'village' ? visible.find(v => placeKey(v) === selectedVillage) : closestVillage(p, visible.filter(v => inVillage(p, v)));
                const nearest = member || closestVillage(p, visible), town = member ? townName(member) : nearest ? 'Near ' + townName(nearest) : 'No place';
                if (searchTab === 'villagers') {
                    if ((villagerName(p) + ' ' + itemName(p.profession)).toLowerCase().includes(query)) results.push({ ...p, dimension, town });
                } else if (searchTab === 'trades') {
                    for (const t of p.trades || []) {
                        if (!t.buy?.count || !t.sell?.count || !Number.isFinite(t.maxUses) || !Number.isFinite(t.uses)) continue;
                        const items = state.tradeDirection === 'buy' ? [t.sell] : [t.buy,t.buyB];
                        if (!items.some(i => i?.count && `${i.item} ${itemName(i.item)} ${i.enchantments || ''} ${itemName(i.enchantments)}`.toLowerCase().includes(query))) continue;
                        const {trades, ...merchant} = p;
                        results.push({...merchant,dimension,town,trade:t,remaining:Math.max(0,t.maxUses-t.uses)});
                    }
                } else if (searchTab === 'chests') {
                    // Combine matching stacks in this chest, not across locations.
                    // Editing needs the actual slot, not an aggregated chest total.
                    // The read-only viewer preserves the convenient aggregated view.
                    if (editing && managedAtlas) {
                        for (const slot of p.contents || []) {
                            if (typeof slot.item !== 'string' || !Number.isFinite(slot.count)) continue;
                            if (slot.count < state.minCount || !(itemName(slot.item) + ' ' + slot.item).toLowerCase().includes(query)) continue;
                            results.push({ x: p.x, y: p.y, z: p.z, dimension, town, ...slot });
                        }
                    } else {
                        const counts = new Map();
                        for (const slot of p.contents || []) {
                            if (typeof slot.item !== 'string' || !Number.isFinite(slot.count)) continue;
                            counts.set(slot.item, (counts.get(slot.item) || 0) + slot.count);
                        }
                        for (const [item, count] of counts) {
                            if (count >= state.minCount && (itemName(item) + ' ' + item).toLowerCase().includes(query)) {
                                results.push({ x: p.x, y: p.y, z: p.z, dimension, town, item, count });
                            }
                        }
                    }
                } else if (searchTab === 'signs') {
                    const text = (Array.isArray(p.lines) ? p.lines.join('\n') : String(p.text || '')) + '\n' + (p.backLines || []).join('\n'); if ((!state.nonempty || text.trim()) && text.toLowerCase().includes(query)) results.push({ ...p, dimension, town });
                } else if (searchTab === 'books' || searchTab === 'graphic_novels') {
                    const text = (Array.isArray(p.pages) ? p.pages.join('\n') : String(p.text || '')); if ((text + ' ' + (p.title || '') + ' ' + itemName(p.item || '')).toLowerCase().includes(query) && String(p.author || '').toLowerCase().includes(state.author.trim().toLowerCase())) results.push({ ...p, dimension, town });
                } else if (`${contentKinds[searchTab].label} ${p.size || ''} ${p.title || ''} ${p.placed ? 'placed' : 'stored'} ${p.path || ''}`.toLowerCase().includes(query)) results.push({ ...p, dimension, town });
            }
        }
        if (searchTab === 'trades') {
            const price = p => {
                const t=p.trade;
                const item=state.tradeDirection==='buy'?t.buy:t.sell;
                return item.item==='minecraft:emerald' ? (state.tradeDirection==='buy'?savedTradeCount(t):item.count) : Infinity;
            };
            results.sort((a,b)=>state.tradeSort==='name'?villagerName(a).localeCompare(villagerName(b)):
                state.tradeSort==='price'?(price(a)-price(b)||b.remaining-a.remaining):b.remaining-a.remaining);
        }
        return results;
    }
    function savedTradeCount(t) {
        // The live client can apply player-specific discounts. Emerald stack
        // limit is known; for other items retain the base count, not a guess.
        if (t.buy.item !== 'minecraft:emerald') return t.buy.count;
        const adjustment = Math.max(0,Math.floor(t.buy.count*t.demand*t.priceMultiplier)) + t.specialPrice;
        return Number.isFinite(adjustment) ? Math.min(64,Math.max(1,t.buy.count+adjustment)) : t.buy.count;
    }
    function tradeItemText(item,count=item.count) {
        return `${count} × ${itemName(item.item)}${item.enchantments ? ' ('+itemName(item.enchantments)+')' : ''}`;
    }
    function tradeDescription(t) {
        return `${tradeItemText(t.buy,savedTradeCount(t))}${t.buyB?.count?' + '+tradeItemText(t.buyB):''} → ${tradeItemText(t.sell)}`;
    }
    function merchantFolderKey(p) {
        return villagerKey(p) || `${p.dimension}:${p.x}:${p.y}:${p.z}`;
    }
    function appendMerchantTrades(parent,p) {
        const trades = Array.isArray(p.trades) ? p.trades : [];
        if (!trades.length) {
            const empty = document.createElement('div'); empty.className = 'atlas-result-location';
            empty.textContent = Array.isArray(p.trades) ? 'No saved offers' : 'Trade index unavailable';
            parent.append(empty); return;
        }
        for (const t of trades) {
            const remaining = Math.max(0,t.maxUses-t.uses);
            const line = document.createElement('div'); line.className = 'atlas-result-location';
            line.style.cssText = 'padding:3px 0;overflow-wrap:anywhere';
            const title = document.createElement('strong'); title.textContent = tradeDescription(t);
            const stock = document.createElement('div'); stock.textContent = `${remaining} trades left · ${remaining*t.sell.count} output items (saved)`;
            line.append(title,stock); parent.append(line);
        }
    }
    function goToResult(p) {
        if (p.dimension === dimensionName) { frame(p.x - 16, p.z - 16, p.x + 17, p.z + 17); return; }
        const url = new URL(location.href); const label = { overworld: 'Overworld', nether: 'Nether', end: 'End' }[p.dimension];
        if(!label || (!live && !links.some(link=>link.dataset.dimension===p.dimension&&link.dataset.pff))) {showTeleportStatus('Destination map unavailable',5000);return;}
        if (live) url.pathname = url.pathname.replace(/\/(Overworld|Nether|End)\//, '/' + label + '/'); else url.searchParams.set('dimension', p.dimension);
        url.searchParams.delete('gps'); url.searchParams.delete('gpsScale'); url.searchParams.delete('alignedView'); url.searchParams.set('follow', '0'); url.searchParams.set('focus', `${p.x},${p.z}`); location.href = url.href;
    }
    async function copyResult(p) {
        const command = dimensionTP(p.dimension,p.x,p.y,p.z); if(!command){showTeleportStatus('Destination coordinates unavailable',5000);return;}
        await copyTerrainTP(Promise.resolve(command), command);
    }
    function addLocation(entry, text, p) {
        const caption = document.createElement('div'); caption.className = 'atlas-result-location'; caption.textContent = `${p.town} · ${p.dimension} · ${p.x}, ${p.y}, ${p.z}`; text.append(caption);
        const actions = document.createElement('div');
        actions.className = 'atlas-result-actions';
        actions.append(smallButton('Go to Map', () => goToResult(p)), smallButton('Copy TP', () => copyResult(p)));
        const edit = atlasEditor?.liveButton(searchTab, p);
        if (edit) actions.append(edit);
        entry.append(actions);
    }
    function showBook(p) {
        const dialog = document.createElement('dialog'), title = document.createElement('h2'), content = document.createElement('div'); title.textContent = p.title || (p.item?itemName(p.item):'Untitled book'); content.style.cssText = 'white-space:pre-wrap;overflow:auto;max-height:55vh;max-width:520px'; content.textContent = (p.author ? 'By ' + p.author + '\n\n' : '') + (p.pages?.length ? p.pages.join('\n\n') : p.text || 'No saved readable pages.'); dialog.append(title, content, smallButton('Close', () => dialog.close())); dialog.addEventListener('close', () => dialog.remove()); document.body.append(dialog); dialog.showModal();
    }
    function editVillageBounds(v, draft = v) {
        if (!editable || !editing || annotationWrites) return;
        const key = placeKey(v), dialog = document.createElement('dialog'), form = document.createElement('form');
        const title = document.createElement('h2'); title.textContent = 'Village bounds — ' + townName(v);
        const inputs = {}, fields = document.createElement('div'); fields.style.cssText = 'display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px';
        for (const [label, k] of boundFields) {
            const field = document.createElement('label'), input = document.createElement('input');
            field.textContent = label; input.type = 'number'; input.step = '1'; input.min = '-30000000'; input.max = '30000000'; input.required = true; input.value = String(draft[k]); input.style.cssText = 'display:block;width:100%;box-sizing:border-box';
            field.append(input); fields.append(field); inputs[k] = input;
        }
        const status = document.createElement('div'); status.setAttribute('role', 'status'); status.style.cssText = 'margin:8px 0;color:#8c3024';
        const actions = document.createElement('div'); actions.style.cssText = 'display:flex;gap:6px;flex-wrap:wrap';
        const save = document.createElement('button'); save.type = 'submit'; save.textContent = 'Save';
        const cancel = smallButton('Cancel', () => dialog.close());
        const reset = smallButton('Reset to detected bounds', () => commit(null));
        const hadOverride = validBounds(annotations[key]?.bounds); reset.disabled = !hadOverride;
        let busy = false;
        async function commit(bounds) {
            if (busy) return;
            if (bounds !== null && !validBounds(bounds)) { status.textContent = 'North must be ≤ South and West must be ≤ East. Use integer block coordinates.'; return; }
            busy = true; save.disabled = cancel.disabled = reset.disabled = true; Object.values(inputs).forEach(e => e.disabled = true);
            if (await saveAnnotation(key, { bounds })) {
                dialog.close();
                const updated = places.find(p => placeKey(p) === key);
                if (updated && selectedVillage === key) frame(updated.minX, updated.minZ, updated.maxX + 1, updated.maxZ + 1);
            } else {
                status.textContent = 'Could not save bounds. Your draft is retained.';
                busy = false; save.disabled = cancel.disabled = false; reset.disabled = !hadOverride; Object.values(inputs).forEach(e => e.disabled = false);
            }
        }
        form.addEventListener('submit', e => { e.preventDefault(); commit(Object.fromEntries(boundFields.map(([, k]) => [k, inputs[k].valueAsNumber]))); });
        dialog.addEventListener('cancel', e => { if (busy) e.preventDefault(); });
        dialog.addEventListener('close', () => dialog.remove());
        actions.append(save, reset, cancel); form.append(title, fields, status, actions); dialog.append(form); document.body.append(dialog); dialog.showModal();
    }
    function refreshSearch(force = false) {
        const selected = activeVillage(), v = selected?.v;
        updateOverlayControls(); refreshContentMarkers();
        villageTitle.textContent = v ? townName(v) : 'No place selected';
        villageStats.textContent = v ? `Population: ${v.villagerCount} · Area: ${((v.maxX - v.minX + 1) * (v.maxZ - v.minZ + 1)).toLocaleString()} m²` : 'Select a place to view its information.';
        if (v) {
            const date = document.createElement('div'); date.textContent = 'Discovered: ' + (v.firstSeen || 'Unknown'); villageStats.append(date);
            const bounds = document.createElement('div'); bounds.textContent = `N (Z): ${v.minZ} · S (Z): ${v.maxZ} · W (X): ${v.minX} · E (X): ${v.maxX}`; bounds.style.cssText = 'font-size:12px;overflow-wrap:anywhere'; villageStats.append(bounds);
            if (validBounds(annotations[placeKey(v)]?.bounds)) { const note = document.createElement('span'); note.textContent = 'Manual bounds '; villageStats.append(note); }
            if (editable && editing) { villageStats.append(smallButton('Edit bounds', () => editVillageBounds(v))); const hint = document.createElement('div'); hint.style.fontSize = '11px'; hint.textContent = 'Or drag a boundary edge or corner on the main map, then save.'; villageStats.append(hint); }
        }
        const state = searchStates[searchTab], results = searchResults(), pages = Math.max(1, Math.ceil(results.length / 20)); state.page = Math.max(0, Math.min(state.page, pages - 1));
        const key = JSON.stringify([scope, searchTab, state, selectedVillage, editing, results.length, results.slice(state.page * 20, state.page * 20 + 20)]); if (!force && key === searchKey) return; searchKey = key;
        resultPane.replaceChildren(); resultPane.classList.toggle('signs', searchTab === 'signs'); resultPane.style.display = searchTab === 'signs' ? 'grid' : 'block'; resultPane.style.gridTemplateColumns = 'repeat(2,minmax(0,1fr))'; resultPane.style.alignContent = 'start'; resultPane.style.gap = '8px';
        for (const p of results.slice(state.page * 20, state.page * 20 + 20)) {
            const entry = document.createElement('div'), text = document.createElement('div'); entry.className = 'atlas-result'; text.className = 'atlas-result-text'; entry.append(text); resultPane.append(entry);
            if (isDesignLayer(searchTab)) { atlasEditor?.renderResult(entry, text, p); continue; }
            if (searchTab==='generatedStructures' || searchTab==='builds') {
                const name=document.createElement('strong'), details=document.createElement('div');
                name.textContent=p.name; details.textContent=structureBoundsText(p); text.append(name,details);
                const actions=document.createElement('div'); actions.className='atlas-result-actions';appendStructureNavigation(actions,p);entry.append(actions);continue;
            }
            if (searchTab==='biomes') {
                const name=document.createElement('strong'), type=document.createElement('div');
                name.textContent=p.name; type.textContent=`${itemName(p.type)} · ${p.dimension} · ${p.x}, ${p.y}, ${p.z}`; text.append(name,type);
                const actions=document.createElement('div'); actions.className='atlas-result-actions'; appendBiomeNavigation(actions,p,'Go to Map'); entry.append(actions);
                continue;
            }
            if (searchTab === 'villagers') { const name = document.createElement('strong'); name.textContent = villagerName(p); const profession = document.createElement('div'); profession.textContent = (itemName(p.profession) || 'Unknown profession') + (p.level ? ` · Level ${p.level}` : '') + ' · Saved location'; const face = document.createElement('span'); face.className = 'atlas-villager-face'; face.setAttribute('aria-hidden', 'true'); name.prepend(face); text.append(name, profession); }
            else if (searchTab === 'trades') {
                const t=p.trade, title=document.createElement('strong'), details=document.createElement('div'), stock=document.createElement('div');
                title.textContent = tradeDescription(t);
                details.textContent = `${villagerName(p)} · ${itemName(p.profession)}`;
                stock.textContent = `${p.remaining} trades left · ${p.remaining*t.sell.count} output items · Last indexed (${t.buy.item==='minecraft:emerald'?'saved price estimate':'base input price'}; actual prices may vary)`;
                text.append(title,details,stock);
            }
            else if (searchTab === 'signs') { const sign = document.createElement('div'); sign.className = 'atlas-sign'; const lines = Array.isArray(p.lines) ? p.lines : [p.text || '']; for (let i = 0; i < 4; i++) { const line = document.createElement('span'); line.textContent = lines[i] || ''; sign.append(line); } text.append(sign); }
            else if (searchTab === 'books' || searchTab === 'graphic_novels') { text.append(labelButton(thingLabel(searchTab,contentKinds[searchTab].label,p), () => showBook(p))); }
            else { const title = document.createElement('strong'); title.textContent = searchTab === 'chests' ? `${itemName(p.item)} × ${p.count}` : `${contentKinds[searchTab].label}${p.size ? ' ' + p.size : ''} × ${p.count} · ${p.placed ? 'Placed' : 'Stored ' + (p.path || '')}`; text.append(title); }
            addLocation(entry, text, p);
            if (searchTab === 'villagers') {
                const list=atlasFolder(entry,'trade-inventory-'+merchantFolderKey(p),`Trades (${p.trades?.length || 0})`);
                appendMerchantTrades(list,p);
            }
        }
        if (!results.length) { const e = document.createElement('p'); e.textContent = searchTab==='builds' && !worldPOIs.some(({record})=>Array.isArray(record.builds)) ? 'Build index unavailable; update the world map.' : searchTab==='generatedStructures' && !worldPOIs.some(({record})=>Array.isArray(record.generatedStructures)) ? 'Structure index unavailable; update the world map.' : searchTab==='biomes' && !worldPOIs.some(({record})=>Array.isArray(record.biomes)) ? 'Biome index unavailable; update the world map.' : searchTab === 'trades' && !worldPOIs.some(({record}) => record.villagers?.some(p => Array.isArray(p.trades))) ? 'Trade index unavailable or no merchants indexed; update the world map with the new converter.' : searchTab === 'villagers' && !worldPOIs.some(({ record }) => Array.isArray(record.villagers)) ? 'Villager index unavailable; update the world map with the new converter.' : searchTab === 'books' && !worldPOIs.some(({ record }) => Array.isArray(record.books)) ? 'Book index unavailable; update this world with a book-capable converter.' : 'No matching results'; resultPane.append(e); }
        pageRow.replaceChildren(); const prev = smallButton('‹', () => { state.page--; refreshSearch(true); }), next = smallButton('›', () => { state.page++; refreshSearch(true); }), first = smallButton('«', () => { state.page = 0; refreshSearch(true); }), last = smallButton('»', () => { state.page = pages - 1; refreshSearch(true); }); first.disabled = prev.disabled = state.page === 0; last.disabled = next.disabled = state.page === pages - 1; const indicator = document.createElement('span'); indicator.style.fontSize = '11px'; indicator.textContent = `${results.length ? state.page * 20 + 1 : 0}–${Math.min(results.length, (state.page + 1) * 20)} of ${results.length} · ${state.page + 1}/${pages}`; pageRow.append(first, prev, indicator, next, last); resultPane.scrollTop = 0;
    }
    function boundsHandles() {
        if (gpsFollow || !editable || !editing || !worldOrigin || !map.viewport().w || annotationWrites) return null;
        const v = activeVillage()?.v;
        if (!v) return null;
        const b = boundsDrag?.draft || v;
        const [left, top] = point(b.minX, b.minZ), [right, bottom] = point(b.maxX + 1, b.maxZ + 1);
        return { v, b, left, top, right, bottom };
    }
    function drawBoundsHandles() {
        const h = boundsHandles(); if (!h) return;
        const { left, top, right, bottom } = h;
        mapContext.save(); mapContext.strokeStyle = '#fff6da'; mapContext.lineWidth = 1; mapContext.setLineDash([5, 3]);
        mapContext.strokeRect(left, top, right - left, bottom - top); mapContext.setLineDash([]);
        mapContext.fillStyle = '#fff6da'; mapContext.strokeStyle = '#352719';
        for (const x of [left, (left + right) / 2, right]) for (const y of [top, (top + bottom) / 2, bottom]) {
            if (x === (left + right) / 2 && y === (top + bottom) / 2) continue;
            mapContext.fillRect(x - 3, y - 3, 6, 6); mapContext.strokeRect(x - 3, y - 3, 6, 6);
        }
        mapContext.restore();
    }
    function boundsHit(e) {
        const h = boundsHandles(); if (!h) return null;
        const rect = mapCanvas.getBoundingClientRect(), x = e.clientX - rect.left, y = e.clientY - rect.top, tolerance = 7;
        const { left, top, right, bottom } = h;
        if (x < left - tolerance || x > right + tolerance || y < top - tolerance || y > bottom + tolerance) return null;
        const dx = Math.abs(x - left) <= Math.abs(x - right) ? 'minX' : 'maxX', dz = Math.abs(y - top) <= Math.abs(y - bottom) ? 'minZ' : 'maxZ';
        const edgeX = Math.min(Math.abs(x - left), Math.abs(x - right)) <= tolerance ? dx : null;
        const edgeZ = Math.min(Math.abs(y - top), Math.abs(y - bottom)) <= tolerance ? dz : null;
        return edgeX || edgeZ ? { v: h.v, edgeX, edgeZ } : null;
    }
    mapCanvas.addEventListener('pointerdown', e => {
        if (atlasEditor?.pointerDown(e)) return;
        if (boundsDrag) { e.preventDefault(); e.stopImmediatePropagation(); return; }
        if (e.button !== 0) return;
        const hit = boundsHit(e); if (!hit) return;
        e.preventDefault(); e.stopImmediatePropagation();
        // Recenter at the existing center to stop any camera flight without moving the viewport.
        const { px, py, scale } = map.viewport(); map.center((mapCanvas.clientWidth / 2 - px) / scale, (mapCanvas.clientHeight / 2 - py) / scale);
        const original = Object.fromEntries(boundFields.map(([, k]) => [k, hit.v[k]]));
        boundsDrag = { ...hit, id: e.pointerId, startX: e.clientX, startY: e.clientY, scale: map.viewport().scale, original, draft: { ...original } };
        mapCanvas.setPointerCapture(e.pointerId); draw();
    }, true);
    mapCanvas.addEventListener('pointermove', e => {
        if (atlasEditor?.pointerMove(e)) return;
        if (!boundsDrag) { const hit = boundsHit(e); mapCanvas.style.cursor = hit ? (hit.edgeX && hit.edgeZ ? ((hit.edgeX === 'minX') === (hit.edgeZ === 'minZ') ? 'nwse-resize' : 'nesw-resize') : hit.edgeX ? 'ew-resize' : 'ns-resize') : ''; return; }
        const d = boundsDrag; e.preventDefault(); e.stopImmediatePropagation(); if (d.id !== e.pointerId) return;
        const clamp = n => Math.max(-30000000, Math.min(30000000, n));
        const { original, draft, edgeX, edgeZ } = d;
        if (edgeX) { const x = clamp(original[edgeX] + Math.round((e.clientX - d.startX) / d.scale)); draft[edgeX] = edgeX === 'minX' ? Math.min(x, original.maxX) : Math.max(x, original.minX); }
        if (edgeZ) { const z = clamp(original[edgeZ] + Math.round((e.clientY - d.startY) / d.scale)); draft[edgeZ] = edgeZ === 'minZ' ? Math.min(z, original.maxZ) : Math.max(z, original.minZ); }
        draw();
    }, true);
    function endBoundsDrag(e, commit) {
        if (atlasEditor?.pointerEnd(e, commit)) return;
        const d = boundsDrag; if (!d || d.id !== e.pointerId) return;
        e.preventDefault(); e.stopImmediatePropagation(); boundsDrag = null; mapCanvas.style.cursor = '';
        if (mapCanvas.hasPointerCapture(d.id)) mapCanvas.releasePointerCapture(d.id);
        draw();
        const current = activeVillage()?.v;
        if (commit && editable && editing && current && placeKey(current) === placeKey(d.v) && boundFields.every(([, k]) => current[k] === d.original[k]) && boundFields.some(([, k]) => d.draft[k] !== d.original[k])) editVillageBounds(current, d.draft);
    }
    mapCanvas.addEventListener('pointerup', e => endBoundsDrag(e, true), true);
    for (const type of ['pointercancel', 'lostpointercapture']) mapCanvas.addEventListener(type, e => endBoundsDrag(e, false), true);
    mapCanvas.addEventListener('wheel', e => { if (boundsDrag || atlasEditor?.isDragging()) { e.preventDefault(); e.stopImmediatePropagation(); } }, { capture: true, passive: false });
    window.addEventListener('keydown', e => { if (e.key === 'Escape' && boundsDrag) { e.preventDefault(); e.stopImmediatePropagation(); const id = boundsDrag.id; boundsDrag = null; mapCanvas.style.cursor = ''; if (mapCanvas.hasPointerCapture(id)) mapCanvas.releasePointerCapture(id); draw(); } }, true);
    const initialMapParams = new URLSearchParams(location.search);
    let pendingFocus = initialMapParams.get('focus');
    let pendingAlignedView=initialMapParams.get('alignedView');
    function focusFromURL() {
        if(!worldOrigin||!map.viewport().w)return;
        if(pendingAlignedView){
            const [x,z,scale]=pendingAlignedView.split(',').map(Number);pendingAlignedView=null;
            if([x,z,scale].every(Number.isFinite)&&scale>0&&!gpsFollow){map.zoom(scale/map.viewport().scale);map.center(x-worldOrigin.x,z-worldOrigin.z,0);}
        }else if(pendingFocus){const coords=pendingFocus.split(',').map(Number);pendingFocus=null;if(coords.length===2&&coords.every(Number.isFinite))frame(coords[0]-16,coords[1]-16,coords[0]+17,coords[1]+17);}
    }
    function alignedDimensionView(target) {
        const view=map.viewport();if(!worldOrigin||!view.w||!view.scale)return null;
        const [x,z]=map.screenToImage(mapCanvas.clientWidth/2,mapCanvas.clientHeight/2);
        const ratio=dimensionScale(dimensionName)/dimensionScale(target);
        return [(worldOrigin.x+x)*ratio,(worldOrigin.z+z)*ratio,view.scale/ratio];
    }
    for(const link of links)link.addEventListener('click',event=>{
        const target=link.dataset.dimension;if(live||target===dimensionName||!link.dataset.pff||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
        const aligned=alignedDimensionView(target);if(!aligned)return;
        event.preventDefault();const url=new URL(link.href,location.href);url.searchParams.set('alignedView',aligned.join(','));location.assign(url.href);
    });
    // Reuse the same ordered Places and camera flight as manual navigation.
    let tourTimer = 0, touring = false, tourIndex = 0;
    function stopPlaceTour() {
        if (!touring) return;
        touring = false; clearTimeout(tourTimer); tourTimer = 0;
        const { w, px, py, scale } = map.viewport();
        if (w && scale) map.center((mapCanvas.clientWidth / 2 - px) / scale, (mapCanvas.clientHeight / 2 - py) / scale);
    }
    function startPlaceTour() {
        if (gpsFollow || live || (new URLSearchParams(location.search).has('focus') || initialMapParams.has('alignedView')) || editing || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
        touring = true; tourIndex = 0;
        function visit() {
            if (!touring) return;
            if (document.hidden || !worldOrigin || !map.viewport().w || metadataBusy) {
                tourTimer = setTimeout(visit, 500); return;
            }
            const candidates = orderedPlaces().filter(({ v }) => !hiddenPlace(v));
            if (!candidates.length) { stopPlaceTour(); return; }
            const { v } = candidates[tourIndex++ % candidates.length];
            selectedVillage = placeKey(v);
            frame(v.minX - 16, v.minZ - 16, v.maxX + 17, v.maxZ + 17);
            refreshSearch();
            draw();
            tourTimer = setTimeout(visit, 6500);
        }
        tourTimer = setTimeout(visit, 0);
    }
    // Capture before the renderer handles the same user gesture; don't swallow it.
    for (const type of ['pointerdown', 'wheel', 'click']) {
        mapCanvas.addEventListener(type, stopPlaceTour, { capture: true, passive: true });
        navigatorCanvas.addEventListener(type, stopPlaceTour, { capture: true, passive: true });
        sidebar.addEventListener(type, stopPlaceTour, { capture: true, passive: true });
    }
    window.addEventListener('keydown', event => {
        if (['Escape', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', '+', '-', 'Home'].includes(event.key)) stopPlaceTour();
    }, true);
    document.querySelector('header')?.addEventListener('pointerdown', stopPlaceTour, true);
    window.addEventListener('pagehide', stopPlaceTour);
    function worldPoint(e) {
        const { w, h, px, py, scale } = map.viewport();
        if (!worldOrigin || !w || !h)
            return null;
        const box = mapCanvas.getBoundingClientRect(), [x, z] = map.screenToImage(e.clientX - box.left, e.clientY - box.top);
        if (x < 0 || z < 0 || x >= w || z >= h)
            return null;
        return [Math.floor(worldOrigin.x + x), Math.floor(worldOrigin.z + z)];
    }
    const depths = new Map();
    let hoverSerial = 0;
    // Signed little-endian height tiles use -32768 for unknown terrain.
    function depthAt(x, z) {
        const { generation } = map.viewport();
        if (!mapBase || !mapRoot)
            return Promise.resolve(null);
        const rx = Math.floor(x / 512), rz = Math.floor(z / 512), folder = live ? decodeURIComponent(liveMapURL).replace(/ Zoomify$/, '') : decodeURIComponent(new URL(mapRoot).pathname.split('/').slice(-2, -1)[0]);
        const base = new URL(mapBase, location.href), url = new URL((standalone ? 'DepthY/' : encodeURIComponent(folder + ' Zoomify') + '/Layers/DepthY/') + 'r.' + rx + '.' + rz + '.bin', base).href, key = url + (live ? '@' + generation : '');
        let record = depths.get(key);
        if (live && record?.missing && Date.now() - record.missing > 5000) {
            depths.delete(key);
            record = null;
        }
        if (!record) {
            record = { view: null, promise: null };
            record.promise = fetch(url, { cache: 'no-store' }).then(r => r.ok ? r.arrayBuffer() : null).then(bytes => {
                if (bytes?.byteLength === 512 * 512 * 2)
                    record.view = new DataView(bytes);
                else
                    record.missing = Date.now();
                return record.view;
            }).catch(() => {
                record.missing = Date.now();
                return null;
            });
            depths.set(key, record);
            while (depths.size > 12)
                depths.delete(depths.keys().next().value);
        }
        const offset = 2 * ((z - rz * 512) * 512 + (x - rx * 512));
        const sample = view => {
            if (!view)
                return null;
            const y = view.getInt16(offset, true);
            return y === -32768 ? null : y;
        };
        return record.view ? Promise.resolve(sample(record.view)) : record.promise.then(sample);
    }
    mapCanvas.addEventListener('pointermove', e => {
        const p = worldPoint(e), serial = ++hoverSerial;
        coords.textContent = p ? `X: ${p[0]}  Y: —  Z: ${p[1]}` : '';
        if (p)
            depthAt(...p).then(y => {
                if (serial === hoverSerial)
                    coords.textContent = `X: ${p[0]}  Y: ${y ?? '—'}  Z: ${p[1]}`;
            });
    });
    mapCanvas.addEventListener('pointerleave', () => {
        hoverSerial++;
        coords.textContent = '';
    });
    function dimensionTP(dimension,x,y,z) {
        const d={overworld:'overworld',nether:'the_nether',end:'the_end'}[normalizedDimension(dimension)];
        return d&&[x,y,z].every(Number.isFinite)?`/execute in minecraft:${d} run tp @s ${x} ${y} ${z}`:null;
    }
    const terrainCommand = p => depthAt(...p).then(y => y === null ? null : dimensionTP(dimensionName,p[0],y+1,p[1]));
    // A selected, attached field gives iOS a synchronous clipboard path even
    // when the asynchronous Clipboard API is unavailable or rejects the write.
    function copySelectedText(command) {
        const field = document.createElement('textarea'), previous = document.activeElement;
        field.value = command;
        field.readOnly = true;
        field.setAttribute('aria-hidden', 'true');
        field.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;pointer-events:none;font-size:16px';
        document.body.append(field);
        try {
            field.focus({ preventScroll: true });
            field.select();
            field.setSelectionRange(0, command.length);
            return document.execCommand('copy') === true;
        } catch (_) {
            return false;
        } finally {
            field.remove();
            if (previous && previous !== document.body && previous.isConnected)
                previous.focus({ preventScroll: true });
        }
    }
    async function copyTerrainTP(result, readyCommand) {
        let command = readyCommand;
        try {
            if (command) {
                if (navigator.clipboard?.writeText) {
                    try { await navigator.clipboard.writeText(command); }
                    catch (error) { if (!copySelectedText(command)) throw error; }
                } else if (!copySelectedText(command)) throw Error('Clipboard unavailable');
            } else if (navigator.clipboard?.write && typeof ClipboardItem === 'function') {
                await navigator.clipboard.write([new ClipboardItem({
                    'text/plain': result.then(value => {
                        if (!value) throw Error('Terrain height unavailable');
                        return new Blob([value], { type: 'text/plain' });
                    })
                })]);
                command = await result;
            } else {
                command = await result;
                if (!command) throw Error('Terrain height unavailable');
                if (!copySelectedText(command)) {
                    if (!navigator.clipboard?.writeText) throw Error('Clipboard unavailable');
                    await navigator.clipboard.writeText(command);
                }
            }
            if (!command) throw Error('Terrain height unavailable');
            showTeleportStatus(`Copied: ${command}`, 10000);
        } catch (_) {
            command = command || await result;
            showTeleportStatus(command ? `Copy failed: ${command}` : 'Terrain height unavailable; update the map first.', 10000);
        }
    }
    // Resolve height as soon as a finger touches terrain. Copy on touchend,
    // using the same clipboard helper as the explicit Copy TP buttons.
    // Keep gesture tracking separate from the renderer's pan/pinch handling.
    let tpTap = null, lastTouchEnd = -Infinity;
    const tapSlop = 8;
    function cancelTPTap() { tpTap = null; }
    const moved = (tap, touch) => Math.hypot(touch.clientX - tap.x, touch.clientY - tap.y) > tapSlop;
    mapCanvas.addEventListener('touchstart', e => {
        cancelTPTap();
        if (e.touches.length !== 1 || boundsDrag) return;
        const touch = e.changedTouches[0], p = worldPoint(touch);
        if (!gpsFollow && (!p || boundsHit(touch))) return;
        const tap = { id: touch.identifier, x: touch.clientX, y: touch.clientY, command: undefined, result: gpsFollow ? Promise.resolve(null) : terrainCommand(p) };
        tpTap = tap;
        tap.result.then(command => { tap.command = command; });
    }, { passive: true });
    // A second finger anywhere cancels the tap, including across map edges.
    document.addEventListener('touchstart', e => { if (e.touches.length > 1) cancelTPTap(); }, { capture: true, passive: true });
    mapCanvas.addEventListener('touchmove', e => {
        if (!tpTap) return;
        const touch = [...e.touches].find(t => t.identifier === tpTap.id);
        if (e.touches.length !== 1 || !touch || moved(tpTap, touch)) cancelTPTap();
    }, { passive: true });
    mapCanvas.addEventListener('touchend', e => {
        lastTouchEnd = performance.now();
        const tap = tpTap;
        cancelTPTap();
        if (!tap) return;
        const touch = [...e.changedTouches].find(t => t.identifier === tap.id);
        if (!touch || e.touches.length || moved(tap, touch)) return;
        if (e.cancelable) e.preventDefault();
        if (releaseGPS()) return;
        if (tap.command === null) { showTeleportStatus('Terrain height unavailable; update the map first.', 10000); return; }
        showTeleportStatus('Copying TP…');
        // A pending sample uses a promised ClipboardItem where supported,
        // so the clipboard request itself starts during the user's gesture.
        void copyTerrainTP(tap.result, tap.command);
    }, { passive: false });
    mapCanvas.addEventListener('touchcancel', () => { lastTouchEnd = performance.now(); cancelTPTap(); });
    mapCanvas.addEventListener('pointercancel', cancelTPTap);
    mapCanvas.addEventListener('contextmenu', e => { if (tpTap || performance.now() - lastTouchEnd < 800) e.preventDefault(); });
    window.addEventListener('blur', cancelTPTap);
    window.addEventListener('pagehide', cancelTPTap);
    document.addEventListener('visibilitychange', () => { if (document.hidden) cancelTPTap(); });
    // Pointer tracking is independent of the existing renderer. A tap releases
    // following; a two-finger gesture or wheel zoom keeps following enabled.
    let gpsDown = null;
    mapCanvas.addEventListener('pointerdown', e => { gpsPointers.add(e.pointerId); if (gpsPointers.size === 1) gpsDown = { id: e.pointerId, x: e.clientX, y: e.clientY }; else gpsDown = null; cancelAnimationFrame(gpsAnimation); });
    mapCanvas.addEventListener('pointermove', e => { if (gpsDown?.id === e.pointerId && Math.hypot(e.clientX - gpsDown.x, e.clientY - gpsDown.y) > 8) gpsDown = null; });
    mapCanvas.addEventListener('pointerup', e => { const tap = gpsDown?.id === e.pointerId; gpsPointers.delete(e.pointerId); gpsDown = null; if (tap && e.pointerType !== 'touch' && gpsFollow) releaseGPS(); });
    for (const type of ['pointercancel', 'lostpointercapture']) mapCanvas.addEventListener(type, e => { gpsPointers.delete(e.pointerId); gpsDown = null; });
    mapCanvas.addEventListener('dblclick', e => {
        if (e.sourceCapabilities?.firesTouchEvents || e.pointerType === 'touch' || performance.now() - lastTouchEnd < 800 || performance.now() - gpsReleased < 500) return;
        if (releaseGPS()) return;
        const p = worldPoint(e);
        if (p) void copyTerrainTP(terrainCommand(p));
    });
    syncGPSLayout();
    // Recenter immediately after viewport rotation, without changing zoom.
    new ResizeObserver(() => { if (gpsFollow) updateGPS(); }).observe(mapCanvas);
    void refreshMetadata();
    if (managedAtlas && !live) {
void refreshPositions(); setInterval(refreshPositions, 1000);
        setInterval(() => { if (!document.hidden && !reducedMotion() && [...livePeople.values()].some(p => p.online && p.dimension === dimensionName)) draw(); }, 180);
    }
    if (!standalone) setInterval(refreshMetadata, 5000);
    // Follow the conversion’s dimension/status and refresh live tiles without resetting pan/zoom.
    async function initializeLive() {
        await map.initialize();
        const params = new URLSearchParams(location.search), raw = Number(params.get('refresh'));
        const seconds = Number.isFinite(raw) && raw >= 1 && raw <= 300 ? raw : 5;
        const current = decodeURIComponent(location.pathname.split('/').slice(-2, -1)[0] || 'Overworld');
        const allowed = ['Overworld', 'Nether', 'End'];
        const nav = document.querySelector('#dimensions');
        const following = params.get('follow') !== '0';
        const dimensionURL = (name, follow) => {
            const q = new URLSearchParams(params);
            q.set('follow', follow ? '1' : '0');
            return `../${name}/Live%20Map.htm?${q}`;
        };
        let navKey = '';
        async function navigation() {
            if (!mapCanvas.dataset.dimensions)
                return null;
            const response = await fetch(mapCanvas.dataset.dimensions, { cache: 'no-store' });
            if (!response.ok)
                return null;
            const run = await response.json();
            const entries = (run.dimensions || []).filter(item => allowed.includes(item.name));
            const ready = await Promise.all(entries.map(async (item) => {
                if (item.name === current || item.state === 'complete')
                    return true;
                if (item.state === 'waiting')
                    return false;
                try {
                    const r = await fetch(`../${item.name}/LiveMap.status`, { cache: 'no-store' });
                    return r.ok && ['rendering', 'complete'].includes((await r.text()).trim());
                }
                catch (_) {
                    return false;
                }
            }));
            const key = JSON.stringify([entries, ready, run.active]);
            if (nav && key !== navKey) {
                navKey = key;
                nav.replaceChildren();
                entries.forEach((item, i) => {
                    const link = document.createElement(ready[i] ? 'a' : 'span');
                    const label = item.name + (run.active === item.name ? ' •' : '');
                    if (ready[i]) {
                        link.href = dimensionURL(item.name, false);
                        dimensionThumb(link, label, `../${item.name}/${liveMapURL}/TileGroup0/0-0-0.png?v=${Math.floor(Date.now() / 5000)}`);
                    }
                    else
                        link.textContent = label;
                    if (item.name === current)
                        link.setAttribute('aria-current', 'page');
                    nav.append(link);
                });
                if (!following && allowed.includes(current)) {
                    const follow = document.createElement('a');
                    follow.textContent = 'Follow active';
                    follow.href = dimensionURL(current, true);
                    nav.append(follow);
                }
            }
            const index = entries.findIndex(item => item.name === run.active);
            if ((following || !entries.some(item => item.name === current)) && run.phase === 'rendering' && index >= 0 && ready[index] && run.active !== current) {
                location.replace(dimensionURL(run.active, true));
            }
            return run;
        }
        async function refresh() {
            if (refreshing)
                return;
            refreshing = true;
            try {
                let state = 'waiting', run = null;
                try {
                    run = await navigation();
                }
                catch (_) {
                }
                try {
                    const response = await fetch(mapCanvas.dataset.status, { cache: 'no-store' });
                    if (response.ok)
                        state = (await response.text()).trim();
                }
                catch (_) {
                }
                if (run?.phase === 'failed')
                    state = 'failed';
                const changed = state !== liveState;
                liveState = state;
                soundtrack.setLiveState(run ? run.phase === 'rendering' : state === 'rendering');
                worldPointsOfInterest = null;
                if (state === 'rendering' && mapCanvas.dataset.pois) {
                    try {
                        const r = await fetch(mapCanvas.dataset.pois, { cache: 'no-store' });
                        if (r.ok)
                            worldPointsOfInterest = await r.json();
                    }
                    catch (_) {
                    }
                }
                const now = Date.now();
                if (changed || (state === 'rendering' && now - lastTiles >= seconds * 1000)) {
                    await map.refresh();
                    lastTiles = now;
                    for (const image of nav?.querySelectorAll('img') || []) {
                        const url = new URL(image.src, location.href);
                        url.searchParams.set('v', String(Math.floor(now / 5000)));
                        image.src = url.href;
                    }
                }
                draw();
                const active = worldPointsOfInterest?.volumes?.[0]?.name;
                showStatus(state === 'rendering' ? (active || 'Live Zoomify · preparing or updating tiles') : state === 'complete' ? (run?.phase === 'rendering' ? 'Dimension complete · other dimensions converting' : 'Map complete') : state === 'failed' || state === 'cancelled' ? `Conversion ${state} · tiles preserved` : 'Waiting for conversion…');
            }
            catch (e) {
                worldPointsOfInterest = null;
                draw();
                showStatus(e.message);
            }
            finally {
                refreshing = false;
            }
        }
        setInterval(refresh, 1000);
        await refresh();
    }
    // Authoring uses the same search, layers, canvas and authenticated Atlas
    // routes. The public viewer does not instantiate editing functionality.
    if (managedAtlas && !standalone && window.CinterForgeAtlasEditor) {
        atlasEditor = window.CinterForgeAtlasEditor.create({
            header: document.querySelector('header'),
            inspectorHost: resultPane,
            canvas: mapCanvas,
            canEdit: () => editable && editing,
            mapRoot: () => mapRoot,
            dimension: () => dimensionName,
            mapReady: () => !!worldOrigin && !gpsFollow && !!map.viewport().w,
            layerEnabled: kind => enabledContentKinds.has(kind),
            enableLayer: kind => enabledContentKinds.add(kind),
            scale: () => map.viewport().scale,
            worldAtPointer: worldPoint,
            point,
            frame,
            draw,
            status: showStatus,
            refresh: () => { updateSearchControls(); refreshSearch(true); draw(); },
        });
    }
    updateSearchControls();
    if (live) {
        if (location.protocol === 'file:')
            showStatus('Live map needs the CraftMaster localhost preview server.');
        else
            initializeLive().catch(e => showStatus(e.message));
    }
    else if (location.protocol === 'file:') {
        showStatus('Open this map through the CraftMaster HTTP preview server. Local file URLs do not support PFF byte ranges.');
    }
    else
        map.initialize().then(refreshWorldStats).catch(e => {
            showStatus(e.message);
        });
})();
