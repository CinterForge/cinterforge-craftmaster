"""Atlas's generic authored-design and live-world edit boundary.

The browser never submits a filename, Minecraft command, or NBT path. Design
edits replace existing records in a configured writable project. Live edits
are translated into a small set of guarded Java commands. Published content
revisions remain immutable; applying a design is the existing content lifecycle.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path

try:
    from .world_commands import command_data
    from .craftu_construct import atomic_bytes, construction_plan, normalize_layout, validate_project_records, int_vector, rotation_for, schematic
except ImportError:
    from world_commands import command_data
    from craftu_construct import atomic_bytes, construction_plan, normalize_layout, validate_project_records, int_vector, rotation_for, schematic

DESIGN_FILES = ('people', 'places', 'things', 'layout', 'world', 'walkthrough')



def compact_json(value, depth=0):
    """One logical record per line; preserve insertion order and compact vectors."""
    indentation = '  ' * depth
    if isinstance(value, list) and value and all(isinstance(row, (dict, list)) for row in value):
        records = [indentation + '  ' + json.dumps(row, ensure_ascii=False) for row in value]
        return '[\n' + ',\n'.join(records) + '\n' + indentation + ']'
    if isinstance(value, dict) and depth < 3 and value:
        fields = []
        for key, child in value.items():
            fields.append(indentation + '  ' + json.dumps(key) + ': ' + compact_json(child, depth + 1))
        return '{\n' + ',\n'.join(fields) + '\n' + indentation + '}'
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def read_design(project):
    """Read the six authored files with revision tokens for conflict detection."""
    files, revisions = {}, {}
    root = project / 'Data'
    for name in DESIGN_FILES:
        path = root / (name + '.json')
        if not path.is_file() or path.is_symlink() or root.is_symlink() or path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError('Missing or unsafe authored file: ' + path.name)
        raw = path.read_bytes()
        files[name] = json.loads(raw)
        revisions[name] = hashlib.sha256(raw).hexdigest()
    return files, revisions


def binding_path(world):
    path = world / 'CinterForge' / 'WorldDesign.json'
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Unsafe world design binding')
    return path


def observed_place(layout, origin, position, dimension):
    """Resolve a native player observation, never a client-selected Place.

    Horizontal bounds are inclusive Minecraft block coordinates; a player at
    x=8.9 still occupies block 8. Optional vertical bounds use the same
    relative block convention. An explicitly authored unbounded Place (e.g.
    Flatland) is used only when no bounded Place matches. Overlaps are rejected
    rather than selecting a Place by JSON order. Unconstructed worlds can
    therefore expose the unbounded starting Place without inventing an origin.
    """
    if dimension not in ('overworld', 'minecraft:overworld'):
        return None
    if (not isinstance(position, (list, tuple)) or len(position) != 3 or
            any(type(v) not in (int, float) or not math.isfinite(v) for v in position)):
        raise ValueError('Invalid native player position')
    places = layout.get('places', {})
    if not isinstance(places, dict):
        raise ValueError('Invalid authored Place layout')
    fallback = [key for key, row in places.items() if row.get('unbounded') is True]
    if len(fallback) > 1:
        raise ValueError('Multiple unbounded Places')
    if origin is None:
        return fallback[0] if fallback else None
    origin = int_vector(origin, 3, 'Construction origin')
    x, y, z = (math.floor(value) - base for value, base in zip(position, origin))
    matches = []
    for key, row in places.items():
        if row.get('unbounded') is True or 'bounds_xz' not in row:
            continue
        x0, z0, x1, z1 = int_vector(row['bounds_xz'], 4, 'Place bounds')
        if x0 > x1 or z0 > z1:
            raise ValueError('Inverted Place bounds: ' + key)
        if 'bounds_y' in row:
            y0, y1 = int_vector(row['bounds_y'], 2, 'Place vertical bounds')
            if y0 > y1:
                raise ValueError('Inverted Place vertical bounds: ' + key)
            if not y0 <= y <= y1:
                continue
        if x0 <= x <= x1 and z0 <= z <= z1:
            matches.append(key)
    if len(matches) > 1:
        raise ValueError('Ambiguous observed Place: ' + ', '.join(matches))
    return matches[0] if matches else (fallback[0] if fallback else None)


def bind_design(world, story_id, origin, *, project=None):
    """Store an explicit association between this save and a design origin."""
    if origin is not None:
        int_vector(origin, 3, 'Construction origin')
        if not -64 <= origin[1] <= 319 or max(abs(origin[0]), abs(origin[2])) > 29_999_000:
            raise ValueError('Construction origin is outside the Java world')
    if not isinstance(story_id, str) or not story_id:
        raise ValueError('World design requires a stable story ID')
    record = {'story_id': story_id}
    if origin is not None:
        record['origin'] = list(origin)
    atomic_bytes(binding_path(world), (json.dumps(record, indent=2) + '\n').encode())
    if project is not None:
        data = project / 'Data'
        config = data / 'website.json'
        ref = json.loads(config.read_text(encoding='utf-8')).get('audio','Sounds/Atlas.mp3') if config.is_file() else 'Sounds/Atlas.mp3'
        if ref:
            relative = Path(ref)
            if relative.is_absolute() or '..' in relative.parts or relative.suffix.lower() != '.mp3' or '\\' in ref or ':' in ref:
                raise ValueError('Unsafe authored world audio path')
            track = data / relative
            if track.is_file() and track.stat().st_size:
                if track.is_symlink() or not track.resolve().is_relative_to(data.resolve()):
                    raise ValueError('Unsafe authored world audio')
                destination = world / 'CinterForge/Sounds/Atlas.mp3'
                if destination.is_symlink() or destination.parent.is_symlink() or destination.parent.parent.is_symlink():
                    raise ValueError('Unsafe world soundtrack destination')
                atomic_bytes(destination, track.read_bytes())


def design_binding(world, story_id):
    path = binding_path(world)
    if not path.exists():
        return None
    binding = json.loads(path.read_text(encoding='utf-8'))
    if binding.get('story_id') != story_id or 'origin' not in binding:
        return None
    return int_vector(binding['origin'], 3, 'Saved design origin')


def asset_path(builds, reference):
    if not isinstance(reference, str) or '\\' in reference:
        raise ValueError('Invalid schematic reference')
    relative = Path(reference)
    if relative.is_absolute() or '..' in relative.parts or not relative.parts or relative.parts[0] != 'Assets' or relative.suffix != '.schem':
        raise ValueError('Schematic path must be relative to Builds/Assets')
    path = (builds / relative).resolve()
    if not path.is_relative_to((builds / 'Assets').resolve()):
        raise ValueError('Schematic reference escapes the asset library')
    return path


# Cache only derived geometry, never a second authoring document.
_geometry_cache = {}


def geometry_for_layout(layout, builds):
    dimensions = {}
    for placement in layout['placements']:
        reference = placement.get('path')
        if not reference or reference in dimensions:
            continue
        path = asset_path(builds, reference)
        if not path.is_file():
            continue
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        if key not in _geometry_cache:
            _, size, _ = schematic(path)
            if len(_geometry_cache) > 256:
                _geometry_cache.clear()
            _geometry_cache[key] = size
        dimensions[reference] = _geometry_cache[key]
    return dimensions


def locate_existing_record(files, name, address):
    """Traverse a bounded, existing JSON address. No creation or arbitrary files."""
    if name not in DESIGN_FILES or not isinstance(address, list) or len(address) > 6:
        raise ValueError('Unknown design record')
    current = files[name]
    for part in address:
        if isinstance(current, list) and type(part) is int and 0 <= part < len(current):
            current = current[part]
        elif isinstance(current, dict) and isinstance(part, str) and part in current:
            current = current[part]
        else:
            raise ValueError('Design record no longer exists')
    return current


def replace_existing_record(files, name, address, value):
    previous = locate_existing_record(files, name, address)
    if type(previous) is not type(value):
        raise ValueError('Record type cannot change')
    if isinstance(previous, dict) and 'id' in previous and previous['id'] != value.get('id'):
        raise ValueError('Record identity cannot change')
    if isinstance(previous, list) and len(previous) != len(value) and name != 'walkthrough':
        raise ValueError('This editor changes existing records only')
    if not address:
        if name not in ('world', 'walkthrough'):
            raise ValueError('Select an existing record')
        files[name] = value
    else:
        parent = locate_existing_record(files, name, address[:-1])
        parent[address[-1]] = value


def validate_design(project, files, origin, builds):
    """Cheap structural checks. Full schematic and placement validation is Build."""
    layout = normalize_layout(copy.deepcopy(files['layout']))
    placements = layout['placements']
    if len({row['id'] for row in placements}) != len(placements):
        raise ValueError('Duplicate structure identity')
    for placement in placements:
        rotation_for(placement)
        int_vector(placement['anchor'], 3, 'Structure anchor')
        asset_path(builds, placement['path'])
    for group in ('people', 'places', 'things'):
        if not isinstance(files[group], list):
            raise ValueError('Expected ' + group + ' records')
        for row in files[group]:
            if not isinstance(row, dict) or not isinstance(row.get('name'), str):
                raise ValueError('Each record must have a name')
            if any(field in row for field in ('anchor', 'x-position', 'y-position', 'z-position', 'placement-x', 'placement-y', 'placement-z', 'fixture-x', 'fixture-y', 'fixture-z')):
                raise ValueError('Physical coordinates belong in layout.json')
            if 'emerald-price' in row and (type(row['emerald-price']) is not int or not 1 <= row['emerald-price'] <= 64):
                raise ValueError('Emerald price must be 1–64')
            if 'quantity' in row and (type(row['quantity']) is not int or not 1 <= row['quantity'] <= 64):
                raise ValueError('Quantity must be 1–64')
    validate_project_records(project, files['world'], layout, records=files)
    construction_plan(layout, project / 'Data', origin)
    if not isinstance(files['walkthrough'], list) or not all(isinstance(step, str) for step in files['walkthrough']):
        raise ValueError('Walkthrough must be ordered text instructions')


def edit_design(project, world, builds, edit):
    """Read or edit the explicitly bound, writable design; never a staged revision."""
    if not isinstance(edit, dict):
        raise ValueError('Invalid design request')
    if project is None:
        return {'available': False, 'message': 'No writable authoring project configured. Published content is read-only.'}
    project = project.resolve()
    if 'craftu_construction' in project.parts or 'Content' in project.parts:
        raise ValueError('Published content cannot be edited in place')
    files, revisions = read_design(project)
    story_id = files['world']['story_id']
    origin = design_binding(world, story_id)
    operation = edit.get('operation')
    if operation == 'bind':
        if edit.get('confirm') is not True:
            raise ValueError('Confirm the design and construction origin')
        bind_design(world, story_id, edit.get('origin'), project=project)
        origin = design_binding(world, story_id)
    elif operation == 'save':
        if origin is None:
            raise ValueError('Bind this world to the design first')
        name, address = edit.get('file'), edit.get('address')
        if name not in revisions or edit.get('revision') != revisions[name]:
            raise ValueError('Design changed on disk. Reload before saving.')
        previous_world = copy.deepcopy(files['world'])
        replace_existing_record(files, name, address, edit.get('value'))
        for identity in ('story_id', 'source', 'schema'):
            if files['world'].get(identity) != previous_world.get(identity):
                raise ValueError('World identity and source are not editable here')
        validate_design(project, files, origin, builds)
        path = project / 'Data' / (name + '.json')
        if hashlib.sha256(path.read_bytes()).hexdigest() != revisions[name]:
            raise ValueError('Design changed on disk. Reload before saving.')
        atomic_bytes(path, (compact_json(files[name]) + '\n').encode('utf-8'))
        files, revisions = read_design(project)
    elif operation != 'read':
        raise ValueError('Unknown design operation')
    if origin is None:
        return {'available': True, 'bound': False, 'story': story_id}
    return {'available': True, 'bound': True, 'story': story_id, 'origin': origin,
            'files': files, 'revisions': revisions, 'dimensions': geometry_for_layout(files['layout'], builds)}


def minecraft_text(value, limit):
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ValueError('Invalid Minecraft text length')
    # JSON escaping prevents user-entered newlines or quotes becoming commands.
    return json.dumps(value, ensure_ascii=True)


def live_edit_command(edit):
    """Translate a typed edit into one guarded Java 26.x command.

    Native objects are edited through Java's running command dispatcher, not
    region-file writes. Only exact, currently loaded targets are modified.
    Nested container paths are deliberately not guessed from the POI index.
    """
    if not isinstance(edit, dict):
        raise ValueError('Invalid live-world edit')
    dimension = command_data()['dimensions'].get(edit.get('dimension'))
    if dimension is None:
        raise ValueError('Unknown dimension')
    x, y, z = int_vector(edit.get('position'), 3, 'Object position')
    if not -64 <= y <= 319 or max(abs(x), abs(z)) > 29_999_999:
        raise ValueError('Object is outside world bounds')
    position = f'{x} {y} {z}'
    prefix = f'execute in {dimension} if loaded {position} '
    kind = edit.get('kind')
    if kind == 'villager':
        identity = edit.get('uuid')
        if not isinstance(identity, str) or not re.fullmatch(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}', identity):
            raise ValueError('Select a villager with an indexed UUID')
        guard = f'execute in {dimension} if entity {identity} run '
        if edit.get('action') == 'rename':
            name = minecraft_text(edit.get('name'), 128)
            return guard + f'data modify entity {identity} CustomName set value {{text:{name}}}'
        if edit.get('action') == 'move':
            new_x, new_y, new_z = int_vector(edit.get('destination'), 3, 'Destination')
            if not -64 <= new_y <= 319 or max(abs(new_x), abs(new_z)) > 29_999_999:
                raise ValueError('Destination outside world bounds')
            return f'execute in {dimension} if loaded {new_x} {new_y} {new_z} if entity {identity} run tp {identity} {new_x} {new_y} {new_z}'
        raise ValueError('Select Rename or Move')
    if kind == 'sign':
        side = edit.get('side', 'front')
        if side not in ('front', 'back'):
            raise ValueError('Choose a sign side')
        field = side + '_text'
        lines = edit.get('lines')
        if not isinstance(lines, list) or len(lines) != 4:
            raise ValueError('A sign has four lines')
        messages = '[' + ','.join('{text:' + minecraft_text(line, 384) + '}' for line in lines) + ']'
        properties = ['messages:' + messages]
        color = edit.get('color')
        if color is not None:
            if color not in command_data()['sign_colors']:
                raise ValueError('Invalid sign color')
            properties.append('color:' + minecraft_text(color, 32))
        glowing = edit.get('glowing')
        if glowing is not None:
            if type(glowing) is not bool:
                raise ValueError('Invalid glowing setting')
            properties.append('has_glowing_text:' + ('1b' if glowing else '0b'))
        body = '{' + field + ':{' + ','.join(properties) + '}}'
        return prefix + f'if data block {position} {field} run data merge block {position} {body}'
    if kind in ('book', 'chest'):
        slot = edit.get('slot')
        if type(slot) is not int or not 0 <= slot <= 127:
            raise ValueError('Choose an exact direct inventory slot')
        if kind == 'chest':
            count = edit.get('count')
            item = edit.get('item')
            if type(count) is not int or not 0 <= count <= 64 or not isinstance(item, str) or not re.fullmatch(r'minecraft:[a-z0-9_]+', item):
                raise ValueError('Select a native item and quantity 0–64')
            target = f'Items[{{Slot:{slot}b,id:"{item}"}}]'
            guard = prefix + f'if data block {position} {target} run '
            replacement = edit.get('replacement', item)
            if not isinstance(replacement, str) or not re.fullmatch(r'minecraft:[a-z0-9_]+', replacement):
                raise ValueError('Choose a native replacement item')
            if count and replacement != item:
                return guard + f'item replace block {position} container.{slot} with {replacement} {count}'
            if count == 0:
                return guard + f'data remove block {position} {target}'
            return guard + f'data modify block {position} {target}.count set value {count}'
        book_type = edit.get('book_type')
        if book_type not in ('written_book', 'writable_book'):
            raise ValueError('Select the existing book type')
        if edit.get('path') != str(slot):
            raise ValueError('Nested books need a typed container path; edit the book in Minecraft for now')
        target_type = edit.get('target', 'container')
        if target_type == 'lectern' and slot == 0:
            target = f'Book{{id:"minecraft:{book_type}"}}'
            prefix += f'if block {position} minecraft:lectern '
        elif target_type == 'container':
            target = f'Items[{{Slot:{slot}b,id:"minecraft:{book_type}"}}]'
        else:
            raise ValueError('Invalid book storage target')
        component = 'minecraft:' + book_type + '_content'
        target += '.components.' + json.dumps(component)
        pages = edit.get('pages')
        if not isinstance(pages, list) or not 1 <= len(pages) <= 100:
            raise ValueError('A book has 1–100 pages')
        if book_type == 'written_book':
            page_values = ['{raw:{text:' + minecraft_text(page, 8192) + '}}' for page in pages]
            fields = ['title:{raw:' + minecraft_text(edit.get('title'), 32) + '}',
                      'author:' + minecraft_text(edit.get('author'), 64)]
        else:
            page_values = ['{raw:' + minecraft_text(page, 1024) + '}' for page in pages]
            fields = []
        fields.append('pages:[' + ','.join(page_values) + ']')
        body = '{' + ','.join(fields) + '}'
        command = prefix + f'if data block {position} {target} run data modify block {position} {target} merge value {body}'
        if len(command.encode()) > 30000:
            raise ValueError('Book edit exceeds the safe single-command size; shorten the pages')
        return command
    raise ValueError('Unsupported live-world object')
