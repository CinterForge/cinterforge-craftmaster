/* World authoring for the existing Atlas. No Minecraft commands or filesystem
 * paths originate in this module. Drafts are design records; live objects are
 * guarded requests to the running server. The viewer supplies projection,
 * navigation, search, layer visibility and its existing authenticated endpoint.
 */
(() => {
    'use strict';

    const layers = {
        design_structures: {label: 'Structures', color: '#357ebd'},
        design_regions: {label: 'Fills', color: '#bc8438'},
        design_positions: {label: 'Physical placements', color: '#7058ad'},
        design_people: {label: 'Authored people', color: '#846c46'},
        design_places: {label: 'Authored places', color: '#458856'},
        design_things: {label: 'Authored things', color: '#9a5379'},
        design_layout: {label: 'Layout settings', color: '#526d76'},
        design_world: {label: 'World settings', color: '#526d76'},
        design_walkthrough: {label: 'Walkthrough', color: '#526d76'},
    };
    const liveKinds = new Set(['signs', 'books', 'chests', 'villagers']);

    function element(tag, text) {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function button(label, action) {
        const node = element('button', label);
        node.type = 'button';
        node.addEventListener('click', action);
        return node;
    }

    function clone(value) {
        return structuredClone(value);
    }

    function getRecord(root, address) {
        let value = root;
        for (const key of address) value = value[key];
        return value;
    }

    function create(viewer) {
        const inspector = element('section');
        inspector.className = 'atlas-authoring-inspector';
        inspector.hidden = true;
        inspector.style.cssText = 'padding:8px 0;max-height:45vh;overflow:auto;border-bottom:1px solid #b69b6a';
        viewer.inspectorHost.before(inspector);
        const designButton = button('World design', loadDesign);
        designButton.hidden = true;
        viewer.header.append(designButton);

        let design = null;
        let selection = null;
        let draft = null;
        let drag = null;
        let busy = false;
        let status = null;
        let active = false;
        let inputs = [];

        function recordValue(record) {
            return getRecord(design.files[record.file], record.address);
        }

        function dirty() {
            if (!selection) return false;
            const value = clone(draft);
            if (selection.layer === 'design_structures' && value.rotation === 0 && recordValue(selection).rotation === undefined) delete value.rotation;
            return JSON.stringify(value) !== JSON.stringify(recordValue(selection));
        }

        function mayDiscard() {
            return !busy && (!dirty() || window.confirm('Discard the unsaved design changes?'));
        }

        async function request(endpoint, body) {
            if (!viewer.canEdit()) throw Error('Atlas Edit mode is required.');
            const response = await fetch(new URL(endpoint, viewer.mapRoot()), {
                method: 'POST', mode: 'same-origin', cache: 'no-store',
                headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
            });
            const result = await response.json();
            if (!response.ok) throw Error(result.error || 'Edit rejected (HTTP ' + response.status + ')');
            return result;
        }

        function record(layer, file, address, label) {
            return {layer, file, address, label, key: file + ':' + JSON.stringify(address)};
        }

        // Enumerate the fixed authoring schema, not a University-specific roster.
        // Every record retains its exact file and JSON address for saving.
        function records(layer) {
            if (!active || !design?.bound) return [];
            const files = design.files;
            const layout = files.layout;
            const result = [];
            if (layer === 'design_structures') {
                for (const [index, placement] of (layout.placements || []).entries()) {
                    result.push(record(layer, 'layout', ['placements', index], placement.id));
                }
                if (layout.schema === 'cinterforge.world.layout.v2') {
                    for (const group of ['places', 'things']) for (const [name, row] of Object.entries(layout[group] || {})) {
                        if (row.path) result.push(record(layer, 'layout', [group, name], name));
                    }
                }
            } else if (layer === 'design_regions') {
                const fillKey = 'fills' in layout.construction ? 'fills' : 'regions';
                for (const [name, regions] of Object.entries(layout.construction[fillKey] || {})) {
                    for (const [index, region] of regions.entries()) {
                        result.push(record(layer, 'layout', ['construction', fillKey, name, index], `${name} ${index + 1} — ${region.block}`));
                    }
                }
            } else if (layer === 'design_positions') {
                for (const [group, positions] of Object.entries(layout.positions || (layout.schema === 'cinterforge.world.layout.v2' ? {places: layout.places, people: layout.people, things: layout.things} : {}))) {
                    for (const name of Object.keys(positions)) {
                        if (!layout.positions && positions[name].path) continue;
                        result.push(record(layer, 'layout', layout.positions ? ['positions', group, name] : [group, name], group + ' — ' + name));
                    }
                }
            } else if (layer === 'design_layout') {
                for (const key of Object.keys(layout)) {
                    if (['schema', 'placements', 'positions', 'construction', 'places', 'people', 'things'].includes(key)) continue;
                    result.push(record(layer, 'layout', [key], key));
                }
                for (const key of Object.keys(layout.construction || {})) {
                    if (key === 'fills' || key === 'regions') continue;
                    result.push(record(layer, 'layout', ['construction', key], key));
                }
            } else if (layer === 'design_world') {
                result.push(record(layer, 'world', [], 'World configuration'));
            } else if (layer === 'design_walkthrough') {
                for (const [index, step] of files.walkthrough.entries()) {
                    result.push(record(layer, 'walkthrough', [index], `${index + 1}. ${step}`));
                }
            } else {
                const file = layer.replace('design_', '');
                for (const [index, value] of files[file].entries()) {
                    result.push(record(layer, file, [index], value.name || value.id));
                }
            }
            return result;
        }

        function valueFor(record) {
            return selection?.key === record.key ? draft : recordValue(record);
        }

        function footprint(record) {
            const value = valueFor(record);
            const [originX, , originZ] = design.origin;
            if (record.layer === 'design_regions') {
                return [originX + value.from[0], originZ + value.from[2], originX + value.to[0] + 1, originZ + value.to[2] + 1];
            }
            if (record.layer === 'design_layout' && record.address.length === 1 && ['land_xz', 'overall_xz'].includes(record.address[0])) {
                return [originX + value[0], originZ + value[1], originX + value[2] + 1, originZ + value[3] + 1];
            }
            if (record.layer === 'design_layout' && record.address[0] === 'construction' && record.address[1].endsWith('_xyz') && Array.isArray(value) && value.length === 3) {
                return [originX + value[0], originZ + value[2], originX + value[0] + 1, originZ + value[2] + 1];
            }
            let anchor = value?.anchor;
            if (!anchor && ['people', 'places', 'things'].includes(record.file)) {
                anchor = (design.files.layout.positions?.[record.file] || design.files.layout[record.file])?.[value.id]?.anchor;
            }
            if (!Array.isArray(anchor)) return null;
            let width = 1;
            let depth = 1;
            if (record.layer === 'design_structures') {
                const size = design.dimensions[value.path];
                if (size) {
                    const scale = value.scale_xyz || [1, 1, 1];
                    width = size[0] * scale[0];
                    depth = size[2] * scale[2];
                    if ([90, 270].includes(value.rotation || 0)) [width, depth] = [depth, width];
                }
            }
            const x = originX + anchor[0] - Math.floor(width / 2);
            const z = originZ + anchor[2] - Math.floor(depth / 2);
            return [x, z, x + width, z + depth];
        }

        function searchable(layer, query) {
            const matches = [];
            for (const entry of records(layer)) {
                const value = recordValue(entry);
                if ((entry.label + ' ' + JSON.stringify(value)).toLowerCase().includes(query)) matches.push(entry);
            }
            return matches;
        }

        function showStatus(message) {
            if (status) status.textContent = message;
            viewer.status(message);
        }

        function renderResult(entry, text, record) {
            text.append(element('strong', record.label));
            const actions = element('div');
            actions.className = 'atlas-result-actions';
            const bounds = footprint(record);
            if (bounds) actions.append(button('Go to Map', () => viewer.frame(...bounds)));
            actions.append(button('Edit', () => select(record)));
            entry.append(actions);
        }

        function select(record) {
            if (selection?.key === record.key) return true;
            if (!mayDiscard()) return false;
            selection = record;
            draft = clone(recordValue(record));
            renderInspector();
            viewer.draw();
            return true;
        }

        function setValue(address, value) {
            if (address.length === 0) draft = value;
            else getRecord(draft, address.slice(0, -1))[address.at(-1)] = value;
            viewer.draw();
        }

        function appendFields(parent, value, address = [], name = 'Value') {
            if (value !== null && typeof value === 'object') {
                const section = element('fieldset');
                section.style.cssText = 'margin:4px 0;padding:5px;min-width:0;border:1px solid #b69b6a';
                section.append(element('legend', name));
                const coordinate = Array.isArray(value) && value.length === 3 && value.every(Number.isFinite)
                    && ['anchor', 'from', 'to', 'position_xyz', 'bell_xyz', 'camera_xyz', 'sign_xyz'].includes(String(address.at(-1) || selection.address.at(-1)));
                for (const [key, child] of Object.entries(value)) {
                    const childKey = Array.isArray(value) ? Number(key) : key;
                    const childName = coordinate ? ['X', 'Y', 'Z'][childKey] : String(key);
                    appendFields(section, child, [...address, childKey], childName);
                }
                parent.append(section);
                return;
            }
            const field = element('label', name);
            field.style.cssText = 'display:block;margin:4px 0;overflow-wrap:anywhere';
            const longText = typeof value === 'string' && (value.length > 90 || ['description', 'text'].includes(name));
            const control = element(longText ? 'textarea' : 'input');
            if (typeof value === 'boolean') {
                control.type = 'checkbox';
                control.checked = value;
            } else {
                if (!longText) control.type = typeof value === 'number' ? 'number' : 'text';
                if (typeof value === 'number') control.step = Number.isInteger(value) ? '1' : 'any';
                control.value = value === null ? '' : String(value);
                control.style.cssText = 'display:block;width:100%;box-sizing:border-box';
            }
            const identity = address.length === 1 && ['id', 'schema', 'story_id', 'source'].includes(name);
            control.disabled = identity || value === null;
            control.addEventListener('input', () => {
                if (typeof value === 'number' && !Number.isFinite(control.valueAsNumber)) return;
                const updated = typeof value === 'boolean' ? control.checked : typeof value === 'number' ? control.valueAsNumber : control.value;
                setValue(address, updated);
            });
            inputs.push({address, control});
            field.append(control);
            parent.append(field);
        }

        function renderInspector() {
            inspector.hidden = false;
            inspector.replaceChildren();
            inputs = [];
            inspector.append(element('h3', selection.label));
            inspector.append(element('p', 'Design only — save does not change the live Minecraft world.'));
            const fields = element('div');
            if (selection.layer === 'design_structures' && draft.rotation === undefined) {
                // Offer the default without serializing a redundant override.
                draft.rotation = 0;
            }
            appendFields(fields, draft);
            if (selection.layer === 'design_structures' && !design.dimensions[draft.path]) {
                fields.prepend(element('p', 'Schematic geometry unavailable: showing anchor only.'));
            }
            status = element('p');
            const save = button('Save design', async () => {
                if (busy) return;
                for (const {control} of inputs) {
                    if (!control.disabled && !control.checkValidity()) { control.reportValidity(); return; }
                }
                busy = true;
                save.disabled = true;
                for (const {control} of inputs) control.disabled = true;
                try {
                    const value = clone(draft);
                    if (selection.layer === 'design_structures' && value.rotation === 0) delete value.rotation;
                    design = await request('WorldDesign.json', {operation: 'save', file: selection.file,
                        address: selection.address, value, revision: design.revisions[selection.file]});
                    draft = clone(recordValue(selection));
                    renderInspector();
                    showStatus('Design saved. Apply using the content lifecycle.');
                    viewer.refresh();
                } catch (error) {
                    showStatus(error.message);
                    // Restore enabled fields, retaining the unsaved draft.
                    const message = error.message;
                    renderInspector();
                    showStatus(message);
                } finally { busy = false; viewer.draw(); }
            });
            const close = button('Close', () => {
                if (!mayDiscard()) return;
                selection = null;
                draft = null;
                inspector.hidden = true;
                viewer.draw();
            });
            inspector.append(fields, status, save, close);
        }

        async function loadDesign() {
            if (!active || !mayDiscard()) return;
            designButton.disabled = true;
            try {
                const loaded = await request('WorldDesign.json', {operation: 'read'});
                if (!active || !viewer.canEdit()) return;
                design = loaded;
                selection = null;
                draft = null;
                inspector.hidden = true;
                if (!design.available) throw Error(design.message);
                if (!design.bound) {
                    showBinding();
                    return;
                }
                viewer.status('World design loaded: ' + design.story);
                viewer.enableLayer('design_structures');
                viewer.refresh();
            } catch (error) {
                viewer.status(error.message);
            } finally { designButton.disabled = false; }
        }

        function showBinding() {
            inspector.hidden = false;
            inspector.replaceChildren(element('h3', 'Bind world design'), element('p', 'Associate ' + design.story + ' with the exact construction origin of this world. This does not construct anything.'));
            const coordinates = [];
            for (const axis of ['X', 'Y', 'Z']) {
                const label = element('label', axis + ' ');
                const input = element('input');
                input.type = 'number'; input.step = '1'; input.required = true;
                input.style.width = '90px';
                coordinates.push(input); label.append(input); inspector.append(label);
            }
            status = element('p');
            inspector.append(status, button('Bind design', async () => {
                const origin = coordinates.map(input => input.valueAsNumber);
                if (!origin.every(Number.isInteger)) { showStatus('Enter the exact X, Y and Z origin.'); return; }
                if (!window.confirm('Bind this world to the specified design and origin?')) return;
                try {
                    design = await request('WorldDesign.json', {operation: 'bind', origin, confirm: true});
                    inspector.hidden = true;
                    viewer.enableLayer('design_structures');
                    viewer.refresh();
                } catch (error) { showStatus(error.message); }
            }));
        }

        function setActive(value) {
            if (!value && !mayDiscard()) return false;
            active = value;
            designButton.hidden = !active;
            if (!active) {
                selection = null; draft = null; design = null; inspector.hidden = true;
            } else void loadDesign();
            return true;
        }

        function revoke() {
            active = false;
            selection = null;
            draft = null;
            design = null;
            drag = null;
            inspector.hidden = true;
            designButton.hidden = true;
        }

        function visibleRecords() {
            const result = [];
            if (!active || !design?.bound || viewer.dimension() !== 'overworld') return result;
            for (const layer of Object.keys(layers)) {
                if (!viewer.layerEnabled(layer)) continue;
                for (const entry of records(layer)) {
                    if (footprint(entry)) result.push(entry);
                }
            }
            return result;
        }

        function draw(context) {
            if (!viewer.mapReady()) return;
            for (const record of visibleRecords()) {
                const bounds = footprint(record);
                const [left, top] = viewer.point(bounds[0], bounds[1]);
                const corners = [viewer.point(bounds[0], bounds[1]), viewer.point(bounds[2], bounds[1]), viewer.point(bounds[2], bounds[3]), viewer.point(bounds[0], bounds[3])];
                context.save();
                context.strokeStyle = layers[record.layer].color;
                context.fillStyle = layers[record.layer].color;
                context.globalAlpha = 0.18;
                context.beginPath();
                context.moveTo(...corners[0]);
                for (const corner of corners.slice(1)) context.lineTo(...corner);
                context.closePath();
                context.fill();
                context.globalAlpha = 1;
                context.lineWidth = selection?.key === record.key ? 3 : 1;
                context.stroke();
                if (selection?.key === record.key) {
                    context.font = 'bold 12px system-ui';
                    context.fillText(record.label, left, top - 5);
                }
                context.restore();
            }
        }

        function hit(event) {
            const position = viewer.worldAtPointer(event);
            if (!position) return null;
            const [x, z] = position;
            const tolerance = 4 / viewer.scale();
            const entries = visibleRecords().reverse();
            for (const entry of entries) {
                const [left, top, right, bottom] = footprint(entry);
                if (x >= left - tolerance && x <= right + tolerance && z >= top - tolerance && z <= bottom + tolerance) return entry;
            }
            return null;
        }

        function consume(event) {
            event.preventDefault();
            event.stopImmediatePropagation();
        }

        function pointerDown(event) {
            if (!active || !design?.bound || event.button !== 0 || busy || !viewer.mapReady()) return false;
            const record = hit(event);
            if (!record) return false;
            consume(event);
            if (!select(record)) return true;
            // Semantic records never gain coordinates. Move their layout records instead.
            if (record.file !== 'layout' || !['design_structures', 'design_positions', 'design_regions'].includes(record.layer)) return true;
            const scale = viewer.scale();
            if (!scale) return true;
            drag = {pointerId: event.pointerId, start: viewer.worldAtPointer(event), original: clone(draft)};
            viewer.canvas.setPointerCapture(event.pointerId);
            return true;
        }

        function pointerMove(event) {
            if (!drag) return false;
            consume(event);
            if (event.pointerId !== drag.pointerId) return true;
            const position = viewer.worldAtPointer(event);
            if (!position || !drag.start) return true;
            const dx = Math.round(position[0] - drag.start[0]);
            const dz = Math.round(position[1] - drag.start[1]);
            draft = clone(drag.original);
            if (draft.anchor) {
                draft.anchor[0] += dx; draft.anchor[2] += dz;
            } else {
                draft.from[0] += dx; draft.from[2] += dz;
                draft.to[0] += dx; draft.to[2] += dz;
            }
            for (const {address, control} of inputs) {
                const value = getRecord(draft, address);
                if (typeof value === 'number') control.value = String(value);
            }
            viewer.draw();
            return true;
        }

        function pointerEnd(event, commit) {
            if (!drag || event.pointerId !== drag.pointerId) return false;
            consume(event);
            if (!commit) draft = drag.original;
            drag = null;
            if (viewer.canvas.hasPointerCapture(event.pointerId)) viewer.canvas.releasePointerCapture(event.pointerId);
            renderInspector(); viewer.draw();
            return true;
        }

        // Live editing uses existing search results, not an independent inventory.
        function liveButton(kind, object) {
            if (!active || !liveKinds.has(kind)) return null;
            if (kind === 'villagers' && !object.uuid) return null;
            if (kind === 'books' && (!['minecraft:written_book','minecraft:writable_book'].includes(object.item) || !['lectern','container'].includes(object.target) || object.path !== String(object.slot))) return null;
            if (kind === 'chests' && (!Number.isInteger(object.slot) || !object.nativeItem)) return null;
            return button('Edit live', () => editLive(kind, object));
        }

        function editLive(kind, object) {
            const dialog = element('dialog');
            dialog.style.cssText = 'max-width:min(560px,90vw);max-height:85vh;overflow:auto';
            dialog.append(element('h3', 'Edit live ' + kind.replace(/s$/, '')), element('p', `${object.dimension}: ${object.x}, ${object.y}, ${object.z}. Java must be running and the target loaded.`));
            const payload = {kind: {signs:'sign', books:'book', chests:'chest', villagers:'villager'}[kind], dimension: object.dimension, position: [object.x, object.y, object.z]};
            const readers = [];
            function field(label, initial, set, options = {}) {
                const wrapper = element('label', label);
                wrapper.style.cssText = 'display:block;margin:6px 0';
                const input = element(options.multiline ? 'textarea' : 'input');
                if (options.number) {input.type = 'number'; input.min = options.coordinate ? '-30000000' : '0'; input.max = options.coordinate ? '30000000' : '64'; input.step = '1';}
                input.value = initial ?? '';
                input.style.cssText = 'display:block;width:100%;box-sizing:border-box';
                wrapper.append(input); dialog.append(wrapper);
                readers.push(() => set(options.number ? input.valueAsNumber : input.value));
                return input;
            }
            if (kind === 'villagers') {
                payload.uuid = object.uuid;
                const action = element('select');
                for (const choice of ['rename', 'move']) {
                    const option = element('option', choice === 'rename' ? 'Rename' : 'Move');
                    option.value = choice;
                    action.append(option);
                }
                dialog.append(action);
                readers.push(() => { payload.action = action.value; });
                field('Name (Rename only)', object.name, value => {payload.name = value;});
                payload.destination = [object.x, object.y, object.z];
                for (const [index, axis] of ['X', 'Y', 'Z'].entries()) {
                    field(axis + ' (Move only)', payload.destination[index], value => {payload.destination[index] = value;}, {number:true, coordinate:true});
                }
            } else if (kind === 'signs') {
                payload.side = 'front'; payload.lines = ['', '', '', ''];
                const sideSelector = element('select');
                for (const side of ['front', 'back']) {
                    const option = element('option', side);
                    option.value = side;
                    sideSelector.append(option);
                }
                dialog.append(sideSelector);
                const lineInputs = [];
                for (let index = 0; index < 4; index++) {
                    lineInputs.push(field('Line ' + (index + 1), object.lines?.[index], value => {payload.lines[index] = value;}));
                }
                sideSelector.addEventListener('change', () => {
                    payload.side = sideSelector.value;
                    const lines = payload.side === 'front' ? object.lines : object.backLines;
                    for (let index = 0; index < 4; index++) lineInputs[index].value = lines?.[index] || '';
                });
                field('Color (blank leaves unchanged)', '', value => {if (value) payload.color = value; else delete payload.color;});
                field('Glowing (true/false, blank leaves unchanged)', '', value => {
                    if (!value) delete payload.glowing;
                    else if (['true','false'].includes(value)) payload.glowing = value === 'true';
                    else throw Error('Glowing must be true or false.');
                });
            } else if (kind === 'books') {
                payload.book_type = object.item.replace('minecraft:', '');
                payload.slot = object.slot; payload.path = object.path; payload.target = object.target;
                if (payload.book_type === 'written_book') {
                    field('Title', object.title, value => {payload.title = value;});
                    field('Author', object.author, value => {payload.author = value;});
                }
                payload.pages = [];
                const pages = object.pages?.length ? object.pages : [''];
                const pageInputs = [];
                const pageArea = element('div');
                dialog.append(pageArea);
                function addPage(text) {
                    if (pageInputs.length >= 100) return;
                    const input = element('textarea');
                    input.style.cssText = 'display:block;width:100%;min-height:90px;box-sizing:border-box';
                    input.value = text;
                    const wrapper = element('label', 'Page ' + (pageInputs.length + 1));
                    wrapper.append(input);
                    pageArea.append(wrapper);
                    pageInputs.push(input);
                }
                for (const page of pages) addPage(page);
                dialog.append(button('Add page', () => addPage('')), button('Remove last page', () => {
                    if (pageInputs.length <= 1) return;
                    pageInputs.pop().parentElement.remove();
                }));
                readers.push(() => { payload.pages = pageInputs.map(input => input.value); });
            } else {
                payload.slot = object.slot; payload.item = object.nativeItem;
                field('Item ID (changing this replaces the stack)', object.nativeItem, value => {payload.replacement = value;});
                field('Quantity', object.count, value => {payload.count = value;}, {number:true});
            }
            const feedback = element('p');
            const save = button('Apply to Minecraft', async () => {
                save.disabled = true;
                try {
                    for (const read of readers) read();
                    const result = await request('WorldObject.json', payload);
                    feedback.textContent = result.message;
                    viewer.status(result.message);
                } catch (error) { feedback.textContent = error.message; save.disabled = false; }
            });
            dialog.append(feedback, save, button('Close', () => dialog.close()));
            dialog.addEventListener('close', () => dialog.remove());
            document.body.append(dialog); dialog.showModal();
        }

        return {setActive, revoke, records, searchable, renderResult, draw, pointerDown, pointerMove, pointerEnd,
            liveButton, isDragging: () => !!drag, isAvailable: () => active && !!design?.bound};
    }

    window.CinterForgeAtlasEditor = {layers, create};
})();
