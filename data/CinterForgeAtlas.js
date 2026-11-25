/* CraftMaster atlas: Minecraft world metadata, POIs, controls and presentation. */
(() => {
    'use strict';
    const cv = document.querySelector('#map');
    if (!cv)
        return;
    if (!window.CinterForgeMap)
        throw Error('CinterForge map renderer missing');
    const live = !!cv.dataset.zfy;
    const dim = new URLSearchParams(location.search).get('dimension') || 'overworld';
    const links = [...document.querySelectorAll('[data-dimension]')];
    const selected = links.find(link => link.dataset.dimension === dim) || links[0];
    if (selected)
        selected.setAttribute('aria-current', 'page');
    const p = selected?.dataset.pff || cv.dataset.pff;
    if (!live && !p)
        return;
    const mapBase = selected?.dataset.mapBase || cv.dataset.mapBase || (live ? "./" : ""), dimName = live ? decodeURIComponent(location.pathname.split("/").slice(-2, -1)[0] || "Overworld").toLowerCase() : dim;
    const root = cv.dataset.zfy, s = document.querySelector('#status'), ctx = cv.getContext('2d');
    const msg = t => {
        if (s)
            s.textContent = t;
    };
    let poi = null, liveState = 'waiting', lastTiles = 0, refreshing = false;
    const map = CinterForgeMap.create({ canvas: cv, pff: p, zfy: root, background: '#e8d6a9', onStatus: msg, onDraw: () => {
            drawWorldPOIs();
            drawActiveRegion();
            drawNavigator();
        } });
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
        const world = live ? decodeURIComponent(root).replace(/ Zoomify$/, '') : old?.textContent || 'World map';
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
        brand.append(logo, title);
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
        const download = header.querySelector('a[download]');
        if (download) {
            download.setAttribute('aria-label', 'Download Minecraft world');
            download.title = 'Download Minecraft world';
            download.style.cssText = 'display:inline-flex;align-items:center;justify-content:center;width:40px;height:40px;padding:0';
            download.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg>';
        }
    }
    polishHeader();
    const atlasStyle = document.createElement('style');
    atlasStyle.textContent = `
html,body{background:#e9d7ae!important;color:#47321f!important;font:14px Georgia,serif!important}
.atlas-header{display:flex;align-items:center;gap:10px;padding:12px 18px;background:radial-gradient(ellipse at 45% 0%,#f9edce,#e5cfa0)!important;border-bottom:2px solid #a58a57;flex-wrap:wrap;box-shadow:0 2px 5px #5e432a33}
button,a{background:#f1e3c0!important;color:#523b25!important;border:1px solid #b59a6c!important;border-radius:4px!important;font:inherit;box-shadow:0 1px 2px #684e2d18}
button:hover,a:hover{background:#e2ca96!important}button:disabled{opacity:.55;cursor:default}a[aria-current=page]{background:#cbb180!important;border-color:#795b36!important;box-shadow:inset 0 0 0 1px #795b36}
nav{display:flex;align-items:center;gap:6px;flex-wrap:wrap}nav span{color:#614a30!important}#status{color:#614a30!important}aside p{color:#786142;font-style:italic}aside button{padding:6px 8px}aside input[type=color]{border:1px solid #aa9066;background:#e6d2a6;border-radius:4px}#map{background:#e8d6a9}
.place-row{margin:2px 0!important;gap:4px!important}.place-row button{padding:2px 5px!important;line-height:1.15}.place-row input[type=color]{width:23px!important;height:19px!important}.atlas-nav{position:absolute;right:16px;bottom:16px;width:176px;max-width:32%;background:#efdfb7;border:1px solid #8e7045;padding:7px;box-shadow:0 3px 12px #46311f55;z-index:2;border-radius:3px;box-sizing:border-box}.atlas-nav canvas{display:block;width:100%;height:104px;min-height:0;cursor:crosshair;touch-action:none}.atlas-nav figcaption{font:italic 12px Georgia,serif;text-align:center;margin-top:4px;color:#62492d}
`;
    document.head.append(atlasStyle);
    const palette = ['#f97316', '#38bdf8', '#a3e635', '#f472b6', '#a78bfa', '#facc15', '#2dd4bf', '#fb7185'];
    let worldOrigin = null, places = [], people = [], annotations = {}, metadataBusy = false, metadataKey = '', mapRoot = '';
    const profiles = new Map();
    let activePlaceEditor = null, annotationRevision = 0;
    let placeDrag = null, orderSaving = false, annotationWrites = 0;
    let annotationQueue = Promise.resolve();
    const sidebar = document.createElement('aside'), body = document.createElement('div'), coords = document.createElement('span');
    body.style.cssText = 'display:flex;flex:1;min-height:0;min-width:0';
    sidebar.style.cssText = 'width:280px;max-width:38%;flex-shrink:0;overflow:auto;background:linear-gradient(115deg,#e9d7ac,#f4e7c6 48%,#e6d1a0);padding:12px;box-sizing:border-box;border-right:1px solid #b69b6a';
    cv.parentNode.insertBefore(body, cv);
    const mapPane = document.createElement('div');
    mapPane.style.cssText = 'position:relative;display:flex;flex:1;min-width:0;min-height:0;overflow:hidden';
    body.append(sidebar, mapPane);
    mapPane.append(cv);
    cv.style.minWidth = '0';
    cv.style.height = '100%';
    cv.style.minHeight = '0';
    cv.style.flex = '1';
    coords.style.cssText = 'float:right;margin-left:12px';
    s?.after(coords);
    if (s?.parentNode) {
        const footer = document.createElement('footer');
        footer.style.cssText = 'display:flex;align-items:center;justify-content:space-between;padding:0 14px;color:#614a30;background:#e6d2a6;border-top:1px solid #b69b6a';
        s.parentNode.insertBefore(footer, s);
        footer.append(s, coords);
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
    const peopleSection = section('People'), placesSection = section('Places');
    const orderStatus = document.createElement('div');
    orderStatus.setAttribute('role', 'status');
    orderStatus.style.cssText = 'font-size:12px;color:#614a30';
    placesSection.title.after(orderStatus);
    // Project world coordinates onto the generic renderer’s image-space viewport.
    function point(x, z) {
        const { px, py, scale } = map.viewport();
        return [px + (x - worldOrigin.x) * scale, py + (z - worldOrigin.z) * scale];
    }
    function frame(x0, z0, x1, z1) {
        if (worldOrigin)
            map.frame(x0 - worldOrigin.x, z0 - worldOrigin.z, x1 - worldOrigin.x, z1 - worldOrigin.z);
    }
    function drawActiveRegion() {
        const { px, py, scale } = map.viewport();
        if (!poi || liveState !== 'rendering')
            return;
        for (const v of poi.volumes || []) {
            if (![v.x, v.z, v.sizeX, v.sizeZ, poi.originX, poi.originZ].every(Number.isFinite))
                continue;
            const x = px + (v.x - poi.originX) * scale, y = py + (v.z - poi.originZ) * scale, a = v.sizeX * scale, b = v.sizeZ * scale;
            ctx.save();
            ctx.strokeStyle = '#fff';
            ctx.lineWidth = 3;
            ctx.strokeRect(x, y, a, b);
            ctx.strokeStyle = '#ffb000';
            ctx.lineWidth = 2;
            ctx.strokeRect(x, y, a, b);
            ctx.restore();
        }
    }
    const navigatorBox = document.createElement('figure'), navigatorCanvas = document.createElement('canvas'), navigatorCaption = document.createElement('figcaption');
    navigatorBox.className = 'atlas-nav';
    navigatorBox.style.margin = '0';
    navigatorCanvas.width = 320;
    navigatorCanvas.height = 208;
    navigatorCanvas.setAttribute('aria-label', 'Map overview; click to navigate');
    navigatorCaption.textContent = 'Overview';
    navigatorBox.append(navigatorCanvas, navigatorCaption);
    mapPane.append(navigatorBox);
    const navCtx = navigatorCanvas.getContext('2d');
    let navGeometry = null;
    function drawNavigator() {
        const { w, h, px, py, scale } = map.viewport();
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
        const left = Math.max(x, x - px / scale * ratio), top = Math.max(z, z - py / scale * ratio), right = Math.min(x + w * ratio, x + (cv.clientWidth - px) / scale * ratio), bottom = Math.min(z + h * ratio, z + (cv.clientHeight - py) / scale * ratio), vw = right - left, vh = bottom - top;
        if (vw <= 0 || vh <= 0) {
            navCtx.restore();
            return;
        }
        navCtx.strokeStyle = '#fff5d5';
        navCtx.lineWidth = 5;
        navCtx.strokeRect(left, top, vw, vh);
        navCtx.strokeStyle = '#805120';
        navCtx.lineWidth = 2;
        navCtx.strokeRect(left, top, vw, vh);
        navCtx.restore();
    }
    navigatorCanvas.addEventListener('pointerdown', e => {
        const { w, h } = map.viewport();
        if (!navGeometry || !w || !h)
            return;
        const r = navigatorCanvas.getBoundingClientRect(), nx = (e.clientX - r.left) * navigatorCanvas.width / r.width, nz = (e.clientY - r.top) * navigatorCanvas.height / r.height, { ratio, x, z } = navGeometry;
        const mx = Math.max(0, Math.min(w, (nx - x) / ratio)), mz = Math.max(0, Math.min(h, (nz - z) / ratio));
        map.center(mx, mz);
    });
    function placeKey(v) {
        return `village:${dimName}:${v.bellX}:${v.bellZ}`;
    }
    function placeOrderKey() {
        return `place-order:${dimName}`;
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
        const candidates = [];
        for (const sign of signs) {
            if (!sign || ![sign.x, sign.z].every(Number.isFinite) || sign.x < v.minX || sign.x > v.maxX || sign.z < v.minZ || sign.z > v.maxZ)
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
    function colorFor(key, i) {
        return /^#[0-9a-f]{6}$/i.test(annotations[key]?.color || '') ? annotations[key].color : palette[i % palette.length];
    }
    function playerKey(p) {
        return 'player:' + p.uuid;
    }
    function playerNumber(p, i) {
        return annotations[playerKey(p)]?.number || p.number || i + 1;
    }
    function visiblePlayer(p) {
        return p.hasPosition && p.dimension === dimName && [p.posX, p.posZ].every(Number.isFinite);
    }
    // Keep labels clear of numbered player markers and previously placed labels.
    // All coordinates here are CSS pixels, independent of canvas pixel density.
    function placeTownLabel(x, y, right, bottom, width, occupied) {
        const height = 18, gap = 4;
        const overlaps = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x &&
            a.y < b.y + b.h && a.y + a.h > b.y;
        const candidate = (left, top) => ({
            x: Math.max(0, Math.min(left, cv.clientWidth - width)),
            y: Math.max(0, Math.min(top, cv.clientHeight - height)),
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
        ctx.save();
        ctx.font = '12px system-ui';
        ctx.lineWidth = 2;
        const labels = [], occupied = [];
        places.forEach((v, i) => {
            const [x, y] = point(v.minX, v.minZ), [x1, y1] = point(v.maxX + 1, v.maxZ + 1), key = placeKey(v), name = townName(v);
            const color = colorFor(key, i);
            ctx.strokeStyle = color;
            ctx.strokeRect(x, y, Math.max(2, x1 - x), Math.max(2, y1 - y));
            if (name && x1 >= 0 && y1 >= 0 && x <= cv.clientWidth && y <= cv.clientHeight)
                labels.push({ x, y, right: x1, bottom: y1, name, color });
        });
        people.forEach((p, i) => {
            if (!visiblePlayer(p))
                return;
            const [x, y] = point(p.posX, p.posZ);
            // Reserve the circle, its outline and a small clearance around it.
            occupied.push({ x: x - 13, y: y - 13, w: 26, h: 26 });
            ctx.fillStyle = colorFor(playerKey(p), playerNumber(p, i) - 1);
            ctx.beginPath();
            ctx.arc(x, y, 10, 0, 2 * Math.PI);
            ctx.fill();
            ctx.strokeStyle = '#152235';
            ctx.stroke();
            ctx.fillStyle = '#101927';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(String(playerNumber(p, i)), x, y);
            ctx.textAlign = 'left';
            ctx.textBaseline = 'alphabetic';
        });
        // Labels are painted last: a player indicator must never hide a town name.
        ctx.font = 'bold 13px Georgia,serif';
        ctx.strokeStyle = '#2f2319';
        ctx.lineWidth = 3;
        for (const label of labels) {
            const width = Math.ceil(ctx.measureText(label.name).width) + 6;
            const box = placeTownLabel(label.x, label.y, label.right, label.bottom, width, occupied);
            occupied.push(box);
            ctx.fillStyle = label.color;
            ctx.strokeText(label.name, box.x + 3, box.y + 13);
            ctx.fillText(label.name, box.x + 3, box.y + 13);
        }
        ctx.restore();
    }
    // Persist only user-owned overrides; generated POIs remain read-only.
    function saveAnnotation(key, change) {
        annotationWrites++;
        const job = annotationQueue.then(() => writeAnnotation(key, change)).finally(() => {
            annotationWrites--;
            annotationRevision++;
        });
        annotationQueue = job.catch(() => {});
        return job;
    }
    async function writeAnnotation(key, change) {
        if (!mapRoot) {
            msg('Map annotation service is not ready');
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
            annotationRevision++;
            metadataKey = '';
            refreshLists();
            draw();
            return true;
        }
        catch (e) {
            msg(e.message);
            return false;
        }
    }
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
        input.value = townName(v);
        input.placeholder = 'Blank = automatic name';
        input.setAttribute('aria-label', 'Village name');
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
            if (await saveAnnotation(placeKey(v), { name })) {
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
    function visiblePlaceRows() {
        return [...placesSection.list.querySelectorAll('.place-row')];
    }
    async function persistPlaceMove(key, destination, restoreFocus = false) {
        if (orderSaving || activePlaceEditor) return;
        const visible = visiblePlaceRows().map(r => r.dataset.placeKey);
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
        const complete = savedPlaceOrder().map(k => present.has(k) ? order[cursor++] : k);
        complete.push(...order.slice(cursor));
        orderSaving = true;
        orderStatus.textContent = 'Saving order…';
        const ok = await saveAnnotation(placeOrderKey(), { order: complete });
        orderSaving = false;
        orderStatus.textContent = ok ? '' : 'Could not save place order. Try again.';
        metadataKey = '';
        refreshLists();
        if (restoreFocus) visiblePlaceRows().find(r => r.dataset.placeKey === key)?.querySelector('.place-drag-handle')?.focus();
    }
    function placeDragHandle(v, r) {
        const key = placeKey(v), handle = document.createElement('button');
        handle.type = 'button';
        handle.className = 'place-drag-handle';
        handle.textContent = '⠿';
        handle.title = 'Drag to reorder; use Up/Down arrow keys when focused';
        handle.setAttribute('aria-label', `Reorder ${townName(v)}`);
        handle.style.cssText = 'cursor:grab;touch-action:none;user-select:none;padding:2px 4px;flex-shrink:0';
        let marked = null;
        function clearMarker() {
            if (marked) marked.style.boxShadow = '';
            marked = null;
        }
        function updateTarget(y) {
            const rows = visiblePlaceRows().filter(row => row !== r);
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
            if (event.button !== 0 || placeDrag || orderSaving || activePlaceEditor || visiblePlaceRows().length < 2) return;
            event.preventDefault();
            handle.focus({ preventScroll: true });
            handle.setPointerCapture(event.pointerId);
            placeDrag = { pointerId: event.pointerId, destination: visiblePlaceRows().indexOf(r), startY: event.clientY, moved: false };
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
            if (commit && moved) void persistPlaceMove(key, destination);
            else refreshLists();
        }
        handle.addEventListener('pointerup', event => finish(event, true));
        handle.addEventListener('pointercancel', event => finish(event, false));
        handle.addEventListener('lostpointercapture', event => finish(event, false));
        handle.addEventListener('keydown', event => {
            if (!['ArrowUp', 'ArrowDown'].includes(event.key) || activePlaceEditor || placeDrag || orderSaving) return;
            event.preventDefault();
            event.stopPropagation();
            const rows = visiblePlaceRows(), index = rows.indexOf(r);
            const next = index + (event.key === 'ArrowUp' ? -1 : 1);
            if (next >= 0 && next < rows.length) void persistPlaceMove(key, next, true);
        });
        return handle;
    }
    function refreshLists() {
        const key = JSON.stringify([places, people, annotations]);
        if (key === metadataKey)
            return;
        // Metadata polling must never replace an open editor or discard a draft.
        if (activePlaceEditor || placeDrag || orderSaving || (sidebar.contains(document.activeElement) && document.activeElement.tagName === 'INPUT'))
            return;
        metadataKey = key;
        const scrollTop = sidebar.scrollTop;
        placesSection.list.replaceChildren();
        peopleSection.list.replaceChildren();
        const ordered = orderedPlaces();
        placesSection.title.textContent = `Places (${ordered.length})`;
        peopleSection.title.textContent = `People (${people.length})`;
        ordered.forEach(({ v, i }) => {
            const k = placeKey(v), r = row(placesSection.list), name = townName(v);
            r.classList.add('place-row');
            r.dataset.placeKey = k;
            const label = labelButton(`${name} (${v.villagerCount})`, () => frame(v.minX, v.minZ, v.maxX + 1, v.maxZ + 1));
            label.title = `${name} (${v.villagerCount}) · ${annotations[k]?.name ? 'Custom name' : v.nameSource}`;
            r.append(placeDragHandle(v, r), inputColor(k, i), label);
            const edit = document.createElement('button');
            edit.type = 'button';
            edit.textContent = 'Edit';
            edit.addEventListener('click', () => editPlaceName(v, r));
            r.append(edit);
        });
        people.forEach((p, i) => {
            const k = playerKey(p), n = playerNumber(p, i), r = row(peopleSection.list);
            r.append(inputColor(k, n - 1));
            if (p.skin) {
                const face = document.createElement('span'), im = document.createElement('img');
                face.style.cssText = 'width:28px;height:28px;position:relative;overflow:hidden;flex-shrink:0';
                im.alt = 'Player skin';
                im.src = new URL(p.skin, mapRoot);
                im.style.cssText = 'position:absolute;width:224px;max-width:none;height:auto;left:-28px;top:-28px;image-rendering:pixelated';
                face.append(im);
                r.append(face);
            }
            const b = labelButton(`${n}. ${p.playerName || p.uuid}`, () => {
                if (visiblePlayer(p))
                    frame(p.posX - 32, p.posZ - 32, p.posX + 32, p.posZ + 32);
            });
            b.title = p.hasPosition ? `${p.dimension}: ${Math.floor(p.posX)}, ${Math.floor(p.posY)}, ${Math.floor(p.posZ)}` : 'Last position unavailable';
            b.disabled = !visiblePlayer(p);
            r.append(b);
        });
        if (!places.length) {
            const e = document.createElement('p');
            e.textContent = 'No detected villages';
            placesSection.list.append(e);
        }
        if (!people.length) {
            const e = document.createElement('p');
            e.textContent = 'No player records available';
            peopleSection.list.append(e);
        }
        sidebar.scrollTop = scrollTop;
    }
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
                msg(e.message);
            }
            const base = new URL(mapBase, location.href);
            mapRoot = new URL('../', base).href;
            const folder = live ? decodeURIComponent(root).replace(/ Zoomify$/, '') : decodeURIComponent(new URL(mapRoot).pathname.split('/').slice(-2, -1)[0]);
            const json = async (u) => {
                try {
                    const r = await fetch(u, { cache: 'no-store' });
                    return r.ok ? await r.json() : null;
                }
                catch (_) {
                    return null;
                }
            };
            const [geometry, po, players, edits] = await Promise.all([json(new URL('LiveMap%20POIs.json', base)), json(new URL(encodeURIComponent(folder + ' POIs.json'), base)), json(new URL('MapPlayers.json', mapRoot)), json(new URL('MapAnnotations.json', mapRoot))]);
            if (geometry && [geometry.originX, geometry.originZ].every(Number.isFinite))
                worldOrigin = { x: geometry.originX, z: geometry.originZ };
            places = (po?.villages || []).filter(v => [v.bellX, v.bellZ, v.minX, v.minZ, v.maxX, v.maxZ, v.villagerCount].every(Number.isFinite)).map(v => {
                const result = resolveTown(v, Array.isArray(po?.signs) ? po.signs : [], folder + ':' + placeKey(v));
                return { ...v, autoName: result.name, nameSource: result.source };
            });
            people = (players?.players || []).filter(p => typeof p.uuid === 'string').map(p => ({ ...p, ...(profiles.get(p.uuid) || {}) }));
            for (const p of people) {
                if (!profiles.has(p.uuid)) {
                    profiles.set(p.uuid, {});
                    fetch(new URL('Profiles/' + p.uuid + '.json', mapRoot), { cache: 'no-store' }).then(r => r.ok ? r.json() : null).then(profile => {
                        if (!profile)
                            return;
                        const actual = {};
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
            refreshLists();
            draw();
        }
        finally {
            metadataBusy = false;
        }
    }
    function worldPoint(e) {
        const { w, h, px, py, scale } = map.viewport();
        if (!worldOrigin || !w || !h)
            return null;
        const box = cv.getBoundingClientRect(), x = (e.clientX - box.left - px) / scale, z = (e.clientY - box.top - py) / scale;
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
        const rx = Math.floor(x / 512), rz = Math.floor(z / 512), folder = live ? decodeURIComponent(root).replace(/ Zoomify$/, '') : decodeURIComponent(new URL(mapRoot).pathname.split('/').slice(-2, -1)[0]);
        const base = new URL(mapBase, location.href), url = new URL(encodeURIComponent(folder + ' Zoomify') + '/Layers/DepthY/r.' + rx + '.' + rz + '.bin', base).href, key = url + (live ? '@' + generation : '');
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
    cv.addEventListener('pointermove', e => {
        const p = worldPoint(e), serial = ++hoverSerial;
        coords.textContent = p ? `X: ${p[0]}  Y: —  Z: ${p[1]}` : '';
        if (p)
            depthAt(...p).then(y => {
                if (serial === hoverSerial)
                    coords.textContent = `X: ${p[0]}  Y: ${y ?? '—'}  Z: ${p[1]}`;
            });
    });
    cv.addEventListener('pointerleave', () => {
        hoverSerial++;
        coords.textContent = '';
    });
    cv.addEventListener('dblclick', async (e) => {
        const p = worldPoint(e);
        if (!p)
            return;
        const result = depthAt(...p).then(y => y === null ? null : `tp @s ${p[0]} ${y + 1} ${p[1]}`);
        let command;
        try {
            if (navigator.clipboard?.write && typeof ClipboardItem === 'function') {
                await navigator.clipboard.write([new ClipboardItem({ 'text/plain': result.then(value => {
                            if (!value)
                                throw Error('Terrain height unavailable');
                            return new Blob([value], { type: 'text/plain' });
                        }) })]);
                command = await result;
            }
            else {
                command = await result;
                if (!command) {
                    msg('Terrain height unavailable; update the map first.');
                    return;
                }
                if (navigator.clipboard?.writeText)
                    await navigator.clipboard.writeText(command);
                else {
                    const field = document.createElement('textarea');
                    field.value = command;
                    document.body.append(field);
                    field.select();
                    const ok = document.execCommand('copy');
                    field.remove();
                    if (!ok)
                        throw Error('Clipboard unavailable');
                }
            }
            msg(`Copied: ${command} (terrain Y + 1; current dimension)`);
        }
        catch (_) {
            command = await result;
            if (command)
                prompt('Copy teleport command (terrain Y + 1; current dimension)', command);
            else
                msg('Terrain height unavailable; update the map first.');
        }
    });
    void refreshMetadata();
    setInterval(refreshMetadata, 5000);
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
            if (!cv.dataset.dimensions)
                return null;
            const response = await fetch(cv.dataset.dimensions, { cache: 'no-store' });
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
                        dimensionThumb(link, label, `../${item.name}/${root}/TileGroup0/0-0-0.png?v=${Math.floor(Date.now() / 5000)}`);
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
                    const response = await fetch(cv.dataset.status, { cache: 'no-store' });
                    if (response.ok)
                        state = (await response.text()).trim();
                }
                catch (_) {
                }
                if (run?.phase === 'failed')
                    state = 'failed';
                const changed = state !== liveState;
                liveState = state;
                poi = null;
                if (state === 'rendering' && cv.dataset.pois) {
                    try {
                        const r = await fetch(cv.dataset.pois, { cache: 'no-store' });
                        if (r.ok)
                            poi = await r.json();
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
                const active = poi?.volumes?.[0]?.name;
                msg(state === 'rendering' ? (active || 'Live Zoomify · preparing or updating tiles') : state === 'complete' ? (run?.phase === 'rendering' ? 'Dimension complete · other dimensions converting' : 'Map complete') : state === 'failed' || state === 'cancelled' ? `Conversion ${state} · tiles preserved` : 'Waiting for conversion…');
            }
            catch (e) {
                poi = null;
                draw();
                msg(e.message);
            }
            finally {
                refreshing = false;
            }
        }
        setInterval(refresh, 1000);
        await refresh();
    }
    if (live) {
        if (location.protocol === 'file:')
            msg('Live map needs the CraftMaster localhost preview server.');
        else
            initializeLive().catch(e => msg(e.message));
    }
    else if (location.protocol === 'file:') {
        msg('Open this map through the CraftMaster HTTP preview server. Local file URLs do not support PFF byte ranges.');
    }
    else
        map.initialize().catch(e => {
            msg(e.message);
        });
})();
