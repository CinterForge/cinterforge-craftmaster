"""Read-only Story catalog, authored currency and merchandise service.

The trusted host supplies its existing validated file readers and identity
pattern. No Minecraft access, game state changes or transaction execution.
"""
from pathlib import Path

import math
import xml.etree.ElementTree as ET


def catalog_rows(project, filename, *, read_json, id_pattern, project_member):
    relative = project_member(project, filename + '.json')
    if not (project / relative).exists():
        return {}
    rows = read_json(project, relative)
    if not isinstance(rows, list):
        raise ValueError('Invalid ' + filename + ' catalog')
    result = {}
    for row in rows:
        key = row.get('id') if isinstance(row, dict) else None
        if not isinstance(key, str) or not id_pattern.fullmatch(key) or key in result:
            raise ValueError('Invalid or duplicate ' + filename + ' ID: ' + str(key))
        result[key] = row
    return result


def world_currency(project, *, read_json, regular, project_member, authored_root):
    """Read the three authored currency properties; legacy worlds use emeralds.

    The live commerce adapter resolves a distinct authored item binding.
    Never substitute emeralds silently for a configured item.
    """
    relative = project_member(project, 'world.json')
    world = read_json(project, relative) if (project / relative).is_file() else {}
    if not isinstance(world, dict):
        raise ValueError('Invalid world configuration')
    if 'currency' not in world:
        return {'name': 'Emerald', 'icon': None, 'exchange_rate': 1, 'native_item': 'minecraft:emerald'}
    c = world['currency']
    if not isinstance(c, dict) or set(c) != {'name', 'icon', 'exchange_rate'}:
        raise ValueError('Currency requires name, icon and exchange_rate')
    name, icon, rate = c['name'], c['icon'], c['exchange_rate']
    if (not isinstance(name, str) or not name.strip() or len(name) > 80 or
            not isinstance(icon, str) or not icon.lower().endswith(('.png', '.svg')) or
            type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0):
        raise ValueError('Invalid world currency')
    image = regular(project, (authored_root(project) / icon).relative_to(project).as_posix())
    # Website currency artwork can be SVG; Minecraft item textures remain PNG.
    if image.suffix.lower() == '.png':
        with image.open('rb') as stream:
            if stream.read(8) != b'\x89PNG\r\n\x1a\n':
                raise ValueError('Currency icon must be a PNG')
    else:
        # Accept authored static SVG artwork, not executable documents or DTDs.
        try:
            artwork = image.read_text(encoding='utf-8-sig')
            if '<!DOCTYPE' in artwork.upper() or '<!ENTITY' in artwork.upper():
                raise ValueError('SVG document types and entities are not allowed')
            svg = ET.fromstring(artwork)
            if svg.tag != '{http://www.w3.org/2000/svg}svg':
                raise ValueError('Missing SVG root')
            for element in svg.iter():
                if element.tag.rsplit('}', 1)[-1].lower() in ('script', 'foreignobject'):
                    raise ValueError('Active SVG content is not allowed')
                if any(key.rsplit('}', 1)[-1].lower().startswith('on') for key in element.attrib):
                    raise ValueError('SVG event handlers are not allowed')
        except (ET.ParseError, UnicodeError, ValueError) as exc:
            raise ValueError('Currency icon must be a static SVG') from exc
    return {'name': name, 'icon': icon, 'exchange_rate': rate, 'native_item': None}


def merchandise_catalog(people, things, places, currency):
    """Shared authored listings, not live stock or a new simulated inventory."""
    listings = []
    for key, item in sorted(things.items()):
        if 'emerald-price' not in item and 'price' not in item:
            continue
        seller = item.get('seller_id')
        person = people.get(seller)
        if person is None:
            raise ValueError('Unknown merchandise seller: ' + key)
        station_key = person.get('workstation_id')
        station = things.get(station_key)
        if station is None or station.get('assigned_worker_id') != seller:
            raise ValueError('Unresolved merchandise workstation: ' + key)
        location = station.get('initial_location_id')
        if location not in places:
            raise ValueError('Unknown workstation location: ' + key)
        price = item.get('price', item.get('emerald-price'))
        if type(price) is not int or price < 0:
            raise ValueError('Invalid merchandise price: ' + key)
        # Existing emerald prices are authoritative in the default currency.
        # Custom currency conversion/rounding and actual purchases are 3B.
        if currency['native_item'] is None and 'price' not in item:
            price = None
        listings.append({'id': key, 'name': item['name'], 'seller_id': seller,
                         'seller': person['name'], 'workstation_id': station_key,
                         'workstation': station['name'], 'location_id': location,
                         'location': places[location]['name'], 'price': price,
                         'currency': currency['name'], 'minecraft_id': item.get('minecraft_id'),
                         'aliases': item.get('aliases', [])})
    return listings


def character_script(project, person, key, *, regular, id_pattern, project_member, authored_root):
    """Honor the authored character dialogue link; keep legacy paths readable."""
    if not isinstance(key, str) or not id_pattern.fullmatch(key):
        raise ValueError('Invalid dialogue Person ID')
    explicit = person.get('dialogue')
    if explicit is not None:
        if (not isinstance(explicit, str) or not explicit.startswith(tuple(
                    (project / project_member(project, role)).relative_to(authored_root(project)).as_posix() + '/'
                    for role in ('Dialogue', 'People/' + key)))
                or not explicit.endswith('.rive')):
            raise ValueError('Invalid authored dialogue binding')
        return regular(project, (authored_root(project) / explicit).relative_to(project).as_posix()).read_text('utf-8-sig')
    for relative in (project_member(project, 'Dialogue/Characters/' + key + '.rive'), project_member(project, 'Dialogue/' + key + '.rive')):
        if (project / relative).exists():
            return regular(project, relative).read_text('utf-8-sig')
    return None

