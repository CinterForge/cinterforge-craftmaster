"""Shared authored NPC menu and native UI adapters.

The menu is a view, not a second inventory, dialogue engine or achievement
ledger. Production callers must bind action requests to their live handlers.
The explicit console preview never changes gameplay state.
"""
from __future__ import annotations

import json
import math
import time
import re
from pathlib import Path

SCHEMA = 'cinterforge.npc-menu.v1'
PAGE_SIZE = 5
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}\Z')
_DEFAULT_ACTION = object()
JAVA_PLAYER = re.compile(r'[A-Za-z0-9_]{1,16}\Z')


def text(value, limit):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in str(value or '')).split())[:limit]


def menu_for(story, person, people, merchandise, *, page=1):
    if not isinstance(person, str) or not ID.fullmatch(person) or person not in people:
        raise ValueError('Select an authored Person ID')
    if not isinstance(story, str) or not ID.fullmatch(story):
        raise ValueError('Invalid Story ID')
    if type(page) is not int or page < 1:
        raise ValueError('Menu page must be a positive integer')
    row = people[person]
    listings = [r for r in merchandise if r['seller_id'] == person]
    # Authoring order is meaningful. Legacy catalogs with no ordered seller
    # list keep their deterministic existing catalog order.
    order = {key: i for i, key in enumerate(row.get('merchandise_ids', []))}
    listings.sort(key=lambda r: (order.get(r['id'], len(order)), r['id']))
    pages = max(1, (len(listings) + PAGE_SIZE - 1) // PAGE_SIZE)
    if page > pages:
        raise ValueError(f'Menu has only {pages} page(s)')
    items = []
    for item in listings[(page-1)*PAGE_SIZE:page*PAGE_SIZE]:
        key = item['id']
        if not isinstance(key, str) or not ID.fullmatch(key):
            raise ValueError('Invalid merchandise identity')
        price = item['price']
        if price is not None and (type(price) is not int or price < 0):
            raise ValueError('Invalid merchandise price: ' + key)
        items.append({'id': key, 'name': text(item['name'], 72), 'price': price,
                      'currency': text(item['currency'], 48)})
    return {'schema': SCHEMA, 'story': story, 'person': person,
            'name': text(row.get('name') or person, 80),
            'description': text(row.get('description'), 200),
            'page': page, 'pages': pages, 'items': items}


def project_menu(project: Path, person: str, *, page=1):
    # Use the existing authored merchandise/price contract, including the
    # legacy Emerald default and explicit custom currency. No new catalog.
    from lifecycle.story_sessions import catalog_rows, merchandise_catalog, world_currency
    people = catalog_rows(project, 'people')
    things = catalog_rows(project, 'things')
    places = catalog_rows(project, 'places')
    merchandise = merchandise_catalog(people, things, places, world_currency(project))
    return menu_for(project.name, person, people, merchandise, page=page)


def project_purchase_binding(project, person, item, *, shared_data=None):
    """Resolve the live handler's authoritative price and physical identities.

    The client supplies only stable IDs. This function does not debit inventory,
    deliver items or award achievements; those belong to a live transaction.
    """
    from lifecycle.story_sessions import catalog_rows, merchandise_catalog, world_currency
    from lifecycle.minecraft_data import story_item_pack_inputs
    people = catalog_rows(project, 'people')
    things = catalog_rows(project, 'things')
    places = catalog_rows(project, 'places')
    currency = world_currency(project)
    listings = merchandise_catalog(people, things, places, currency)
    listing = next((r for r in listings if r['seller_id'] == person and r['id'] == item), None)
    if listing is None or listing['price'] is None:
        raise ValueError('Item is not available from this seller')
    try:
        _, bindings = story_item_pack_inputs(project)
    except ValueError:
        if (project/'Data/item-artwork.json').is_file(): raise
        bindings = {}
    currency_id = things[item].get('currency_id')
    if currency_id is None and currency.get('native_item') == 'minecraft:emerald':
        candidates = [key for key,row in things.items() if row.get('minecraft_id') == 'minecraft:emerald']
        if len(candidates) == 1: currency_id = candidates[0]
    if currency_id == item:
        raise ValueError('Currency and merchandise must have distinct identities')
    if currency_id in bindings:
        currency_binding = bindings[currency_id]
        if things[currency_id]['name'].casefold() != currency['name'].casefold():
            raise ValueError('Currency identity conflicts with authored world currency')
    elif currency.get('native_item') == 'minecraft:emerald' and currency_id in things and things[currency_id].get('minecraft_id') == 'minecraft:emerald':
        currency_binding = {'java': {'give_item': 'minecraft:emerald', 'match_item': 'minecraft:emerald'}, 'bedrock': {'item': 'minecraft:emerald'}}
    else:
        raise ValueError('Missing distinct authored currency pack binding')
    record = things[item]
    if record.get('content-class') == 'graphic-novel':
        # One shared PDF-backed model, with a distinct native identity per
        # authored Thing on Bedrock and Java custom_data on Java.
        if item in bindings:
            raise ValueError('Graphic Novel must use the shared item definition')
        try:
            from data.craftu_construct import graphic_novel_components, canonical_lobby, bundled_lobby
        except ModuleNotFoundError:
            from craftu_construct import graphic_novel_components, canonical_lobby, bundled_lobby
        if shared_data is None:
            root = Path(__file__).resolve().parents[1]
            # Source authoring and installed execution have different authorities.
            # Never require an editable Projects folder in an installed product.
            if (root/'Cinter').is_file():
                shared_data = canonical_lobby(root)/'Data'
            else:
                shared_data = bundled_lobby(root/'data')/'Data'
        base, components, content = graphic_novel_components(project, record, shared_data)
        # Card identity survives a PDF revision. The stack records the exact
        # content digest; the identity predicate intentionally matches the
        # stable Story/Thing pair rather than one revision of its payload.
        custom = json.dumps({'cinterforge': {'kind':'graphic_novel', 'story':content['story'], 'thing':content['thing']}}, separators=(',',':'))
        from lifecycle.minecraft_data import graphic_novel_bedrock_binding
        bedrock = graphic_novel_bedrock_binding(project,record)
        product = {'java': {'give_item':base+'['+','.join(k+'='+v for k,v in components.items())+']',
                            'match_item':base+'[minecraft:custom_data~'+custom+']'},
                   'bedrock':{'item':bedrock['item']}, 'content':content}
    else:
        product = bindings.get(item) or vanilla_item_binding(record.get('minecraft_id'))
        if product is None:
            raise ValueError('Missing distinct authored item/currency pack binding')
    return {'story':project.name,'person':person,'item':item,'currency':currency_id,
            'price':listing['price'],'quantity':1,'product_binding':product,
            'currency_binding':currency_binding}


def actions(menu):
    """Stable requests, never trusted prices or item stacks from the client."""
    result = []
    for item in menu['items']:
        price = item['price']
        label = (f"Buy {item['name']} - {price} {item['currency']}" if price is not None
                 else f"{item['name']} - price not configured")
        result.append({'kind': 'buy' if price is not None else 'unavailable',
                       'item': item['id'], 'label': label})
    result.append({'kind': 'talk', 'label': 'Talk'})
    if menu['page'] > 1:
        result.append({'kind': 'page', 'page': menu['page']-1, 'label': 'Previous'})
    if menu['page'] < menu['pages']:
        result.append({'kind': 'page', 'page': menu['page']+1, 'label': 'Next'})
    return result


def java_dialog(menu, bind_action, *, preview=False):
    """Native Java multi-action dialog; bind_action is a trusted host adapter.

    Do not emit unhandled custom packets or elevated commands for players.
    """
    body = []
    if menu['description']:
        body.append({'type': 'minecraft:plain_message', 'contents': menu['description'], 'width': 260})
    if menu['pages'] > 1:
        body.append({'type': 'minecraft:plain_message', 'contents': f"Page {menu['page']} of {menu['pages']}"})
    if preview:
        body.append({'type': 'minecraft:plain_message', 'contents': 'UI preview - no purchases, dialogue or achievements are changed.'})
    buttons = []
    for action in actions(menu):
        button = {'label': action['label'], 'width': 280}
        binding = bind_action(action)
        if not isinstance(binding, dict) or not binding.get('type'):
            raise ValueError('NPC action has no native handler: ' + action['kind'])
        button['action'] = binding
        buttons.append(button)
    return {'type': 'minecraft:multi_action', 'title': menu['name'], 'pause': False,
            'body': body, 'columns': 1, 'actions': buttons, 'exit_action': {'label': 'Close'}}


def preview_notice(action):
    return {'type': 'show_dialog', 'dialog': {'type': 'minecraft:notice',
            'title': action['label'], 'body': [{'type': 'minecraft:plain_message',
            'contents': 'Preview only. No live gameplay handler is connected.'}],
            'action': {'label': 'Close'}}}


def preview_command(project, person, edition, player, page=1):
    menu = project_menu(project, person, page=page)
    def encode(obj):
        # Keep a single physical console line, including authored Unicode.
        return json.dumps(obj, ensure_ascii=True, separators=(',', ':'))
    if edition == 'java':
        if not isinstance(player, str) or not JAVA_PLAYER.fullmatch(player):
            raise ValueError('Expected one Java player name (not a selector)')
        return 'dialog show ' + player + ' ' + encode(java_dialog(menu, preview_notice, preview=True))
    if edition == 'bedrock':
        if not isinstance(player, str) or not player.strip() or len(player) > 32 or any(ord(c) < 32 for c in player):
            raise ValueError('Expected one Bedrock player name')
        command = 'scriptevent cinter:npc_ui_preview ' + encode({'player': player, 'menu': menu})
        if len(command.encode('utf-8')) > 2048:
            raise ValueError('NPC preview page exceeds console transport limit')
        return command
    raise ValueError('Expected java or bedrock')


def java_live_dialog(menu, ticket, reply=''):
    """Native custom-click actions, verified on unmodified Mojang 26.3."""
    if not re.fullmatch(r'[a-f0-9]{32}', ticket):
        raise ValueError('Invalid conversation ticket')
    def bind(action):
        payload = {k:v for k,v in action.items() if k != 'label'}
        return {'type': 'minecraft:dynamic/custom', 'id': 'cinterforge:npc/'+ticket,
                'additions': payload}
    dialog = java_dialog(menu, bind)
    if reply:
        dialog['body'].append({'type': 'minecraft:plain_message', 'contents': text(reply, 800), 'width': 280})
    dialog['inputs'] = [{'type': 'minecraft:text', 'key': 'message', 'label': 'Say something', 'max_length': 160, 'width': 280}]
    return dialog


# Authored native Java dialog documents. No custom layout schema; the SDK
# accepts managed button layouts and rewrites custom action IDs at presentation.
DIALOG_NAME = re.compile(r'[a-z0-9_-]+(?:/[a-z0-9_-]+)*\Z')
DIALOG_ACTION = re.compile(r'[a-z0-9_.-]+:[a-z0-9_./-]+\Z')
INPUT_KEY = re.compile(r'[A-Za-z0-9_]{1,64}\Z')
TEXT_BINDING = re.compile(r'\$\{([A-Za-z0-9_-]+)\}')


def dialog_path(name):
    if not isinstance(name, str) or len(name)>128 or not DIALOG_NAME.fullmatch(name):
        raise ValueError('Expected an authored dialog name')
    return 'Source/Dialogs/'+name+'.json'


def dialog_type(value):
    return str(value).removeprefix('minecraft:')


def dialog_buttons(definition):
    kind=dialog_type(definition.get('type'))
    if kind=='multi_action':
        buttons=definition.get('actions')
        if not isinstance(buttons,list) or not buttons or len(buttons)>32:
            raise ValueError('Dialog requires 1–32 actions')
        return [(button,False) for button in buttons]+([(definition['exit_action'],True)] if 'exit_action' in definition else [])
    if kind=='notice':
        return [(definition.setdefault('action',{'label':'OK'}),False)]
    if kind=='confirmation':
        return [(definition.get('yes'),False),(definition.get('no'),True)]
    raise ValueError('Managed dialog supports notice, confirmation and multi_action')


def dialog_inputs(definition):
    inputs=definition.get('inputs',[])
    if not isinstance(inputs,list) or len(inputs)>16:
        raise ValueError('Dialog supports at most 16 inputs')
    result={}
    for row in inputs:
        if not isinstance(row,dict) or not isinstance(row.get('key'),str) or not INPUT_KEY.fullmatch(row['key']) or row['key'] in result:
            raise ValueError('Dialog input keys must be unique identifiers')
        kind=dialog_type(row.get('type'))
        if kind not in ('text','boolean','single_option','number_range'):
            raise ValueError('Unsupported managed dialog input: '+kind)
        if 'label' not in row:raise ValueError('Missing dialog input label')
        if kind=='text' and (type(row.get('max_length',32)) is not int or not 1<=row.get('max_length',32)<=4096):
            raise ValueError('Managed text input max_length must be 1–4096')
        if kind=='single_option':
            options=row.get('options')
            if not isinstance(options,list) or not options or len(options)>128:
                raise ValueError('Invalid dialog choices')
            ids=[v if isinstance(v,str) else v.get('id') if isinstance(v,dict) else None for v in options]
            if any(not isinstance(v,str) or not v or len(v)>256 for v in ids) or len(set(ids))!=len(ids):
                raise ValueError('Invalid or duplicate dialog choice')
        if kind=='number_range':
            minimum,maximum=row.get('start'),row.get('end')
            if any(type(v) not in (int,float) or not math.isfinite(v) for v in (minimum,maximum)) or minimum>=maximum:
                raise ValueError('Invalid dialog range')
            step=row.get('step')
            if step is not None and (type(step) not in (int,float) or not math.isfinite(step) or step<=0):
                raise ValueError('Invalid dialog range step')
        result[row['key']]=row
    return result


def validate_dialog(definition):
    if not isinstance(definition,dict) or 'title' not in definition:
        raise ValueError('Native dialog requires title and type')
    inputs=dialog_inputs(definition)
    for button,exit_action in dialog_buttons(definition):
        if not isinstance(button,dict) or 'label' not in button:
            raise ValueError('Native dialog button requires label')
        action=button.get('action')
        if action is None:continue
        if not isinstance(action,dict) or not isinstance(action.get('type'),str):
            raise ValueError('Invalid native dialog action')
        if dialog_type(action['type']) in ('dynamic/custom','custom'):
            if definition.get('after_action')=='none':raise ValueError('Managed custom actions require close or wait_for_response')
            if not isinstance(action.get('id'),str) or not DIALOG_ACTION.fullmatch(action['id']):
                raise ValueError('Invalid authored custom action ID')
            additions=action.get('additions' if dialog_type(action['type'])=='dynamic/custom' else 'payload',{})
            if not isinstance(additions,dict) or set(additions)&set(inputs):
                raise ValueError('Custom action data must not collide with input keys')
    return definition


def dialog_sources(project):
    from lifecycle.story_sessions import regular
    project=Path(project); folder=project/'Source/Dialogs'; result={}
    if any(p.is_symlink() for p in (folder,folder.parent)):
        raise ValueError('Linked Story Dialogs folder')
    for path in sorted(folder.rglob('*.json')):
        rel=path.relative_to(project).as_posix()
        if any(part.startswith('.') or part=='__MACOSX' for part in Path(rel).parts):continue
        name=path.relative_to(folder).as_posix().removesuffix('.json')
        if dialog_path(name)!=rel:raise ValueError('Invalid dialog member: '+rel)
        source=regular(project,rel)
        if source.stat().st_size>64*1024:raise ValueError('Dialog definition too large: '+rel)
        raw=source.read_text('utf-8-sig')
        validate_dialog(json.loads(raw));result[rel]=raw
    if len(result)>128 or sum(len(v.encode()) for v in result.values())>2*1024*1024:
        raise ValueError('Dialog source closure exceeds runtime limits')
    return result


def checked_dialog_values(values):
    if not isinstance(values,dict) or len(values)>64:
        raise ValueError('Expected dialog text bindings')
    for key,value in values.items():
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',key) or not isinstance(value,(str,int,float)) or isinstance(value,bool) or len(str(value))>1200:
            raise ValueError('Invalid dialog text binding')
    return values


def render_dialog(definition, values):
    """Expand placeholders only in displayed text, never in actions/IDs/commands."""
    checked_dialog_values(values)
    def walk(value, display=False):
        if isinstance(value,str):
            return TEXT_BINDING.sub(lambda m:str(values.get(m[1],'')),value) if display else value
        if isinstance(value,list):return [walk(v,display) for v in value]
        if isinstance(value,dict):
            return {k:(v if k in ('click_event','hover_event','item','payload','additions','initial') or
                       (k=='action' and isinstance(v,dict) and 'label' not in v) else
                       walk(v, (display and k in ('text','extra','with','fallback')) or k in ('title','external_title','contents','label','tooltip','text','display'))) for k,v in value.items()}
        return value
    # Make a private copy: presentation must never modify the accepted definition.
    result=walk(json.loads(json.dumps(definition,allow_nan=False)))
    return validate_dialog(result)


def bind_dialog(definition, values):
    """Each offered button has a one-use capability; inputs never select actions."""
    import secrets
    result=render_dialog(definition,values); inputs=dialog_inputs(result); tokens={}
    for button,is_exit in dialog_buttons(result):
        action=button.get('action')
        if action is None:
            if not is_exit and dialog_type(result.get('type'))!='notice':continue
            action={'type':'minecraft:custom','id':'cinterforge:dialog/close'}
        kind=dialog_type(action.get('type'))
        if kind not in ('dynamic/custom','custom'):continue
        token=secrets.token_hex(16)
        data=action.get('additions' if kind=='dynamic/custom' else 'payload',{})
        tokens[token]={'action':action['id'],'data':data,'exit':is_exit,'inputs':inputs if kind=='dynamic/custom' and not is_exit else {}}
        # Exit actions do not have to submit input values. Static custom
        # supports a close button even when a required field is incomplete.
        button['action']={'type':'minecraft:dynamic/custom' if kind=='dynamic/custom' and not is_exit else 'minecraft:custom','id':'cinterforge:dialog/'+token}
    return result,tokens


def checked_dialog_inputs(spec, payload):
    if not isinstance(payload,dict) or set(payload)!=set(spec):
        raise ValueError('Dialog input keys do not match the offered controls')
    result={}
    for key,row in spec.items():
        value=payload[key];kind=dialog_type(row['type'])
        if kind=='text':
            if not isinstance(value,str) or len(value)>row.get('max_length',32) or ('multiline' not in row and any(c in value for c in '\r\n')):
                raise ValueError('Invalid dialog text input')
        elif kind=='boolean':
            if type(value) not in (int,bool) or value not in (0,1):raise ValueError('Invalid dialog checkbox')
            value=bool(value)
        elif kind=='single_option':
            options=[v if isinstance(v,str) else v['id'] for v in row['options']]
            if value not in options:raise ValueError('Invalid dialog choice')
        elif kind=='number_range':
            if type(value) not in (int,float) or not math.isfinite(value) or not row['start']-1e-5<=value<=row['end']+1e-5:
                raise ValueError('Invalid dialog range value')
            if row.get('step'):
                ticks=(value-row['start'])/row['step']
                if abs(ticks-round(ticks))>1e-4 and abs(value-row['end'])>1e-5:
                    raise ValueError('Invalid dialog range step')
        result[key]=value
    return result


SDK_DIALOG_LOG = re.compile(r'^Received custom click action cinterforge:dialog/([a-f0-9]{32}) with payload (.+)$')
JAVA_DIALOG_LOG = re.compile(r'^Received custom click action cinterforge:npc/([a-f0-9]{32}) with payload (.+)$')


def java_dialog_event(line):
    if not line.startswith('[CINTER_DIALOG] ') or len(line) > 16384:
        return None
    message = json.loads(line[len('[CINTER_DIALOG] '):])
    if not isinstance(message, str):
        return None
    sdk_match=SDK_DIALOG_LOG.fullmatch(message)
    if sdk_match and len(sdk_match[2])<=8192:
        raw=sdk_match[2]
        payload={} if raw in ('null','{}') else decode_event_storage(raw)
        if not isinstance(payload,dict):raise ValueError('Invalid managed dialog payload')
        return {'type':'sdk_dialog_response','ticket':sdk_match[1],'inputs':payload}
    match = JAVA_DIALOG_LOG.fullmatch(message)
    if not match or len(match[2]) > 8192:
        return None
    payload = decode_event_storage(match[2])
    if not isinstance(payload, dict):
        raise ValueError('Invalid native dialog payload')
    kind = payload.get('kind')
    if kind == 'talk':
        message = payload.get('message')
        if not isinstance(message, str) or len(message) > 160:
            raise ValueError('Invalid native dialog text')
        action = {'kind':kind, 'message':message}
    elif kind == 'buy' and isinstance(payload.get('item'),str) and ID.fullmatch(payload['item']):
        action = {'kind':kind, 'item':payload['item']}
    elif kind == 'page' and type(payload.get('page')) is int and payload['page'] > 0:
        action = {'kind':kind, 'page':payload['page']}
    else:
        return None
    return {'type':'dialog_response', 'ticket':match[1], 'action':action}


EVENT_STORAGE = 'cinterforge:construction'
EVENT_CONFIG = 'cinterforge:event_config'
EVENT_ROOT = 'cinterforge:events/'


def event_emit(kind, **fields):
    record = json.dumps({'type':kind, **fields}, ensure_ascii=True, separators=(',',':'))
    return (f'data modify storage {EVENT_CONFIG} event_tmp set value {record}\n'
            f'function {EVENT_ROOT}enqueue\n')


def npc_click_members(people):
    """The native interaction trigger retains the actual authored villager ID."""
    members = {}
    for person in sorted(people):
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,127}', person):
            raise ValueError('Invalid Person resource key')
        resource = 'cinterforge:npc/' + person
        predicate = {'type': 'minecraft:entity_properties', 'entity': 'this',
                     'predicate': {'minecraft:entity_type': 'minecraft:villager',
                                   'minecraft:entity_tags': {'all_of': ['cinterforge.story_person.' + person]}}}
        advancement = {'criteria': {'interact': {'trigger': 'minecraft:player_interacted_with_entity',
            'conditions': {'entity': predicate}}}, 'rewards': {'function': resource}}
        members['data/cinterforge/advancement/npc/'+person+'.json'] = json.dumps(advancement).encode()
        members['data/cinterforge/function/npc/'+person+'.mcfunction'] = (
            'advancement revoke @s only '+resource+'\n'+event_emit('entity_interact',person=person)).encode()
    return members


def event_volumes(project, origin):
    """Resolve exactly the same inclusive block bounds as observed_place."""
    layout=json.loads((Path(project)/'Data/layout.json').read_text('utf-8'))
    places=layout.get('places',{})
    if not isinstance(places,dict): raise ValueError('Invalid Place layout')
    rows=[]; fallback=None
    for key,row in places.items():
        if not ID.fullmatch(key): raise ValueError('Invalid Place ID: '+key)
        if row.get('unbounded') is True:
            if fallback is not None: raise ValueError('Multiple unbounded Places')
            fallback=key
            continue
        if 'bounds_xz' not in row: continue
        x0,z0,x1,z1=row['bounds_xz']; y0,y1=row.get('bounds_y',[-30000000,30000000])
        if any(type(v) is not int for v in (x0,z0,x1,z1,y0,y1)) or x0>x1 or z0>z1 or y0>y1:
            raise ValueError('Invalid Place volume: '+key)
        rows.append((key,(x0,y0,z0,x1,y1,z1)))
    bounds=[]
    if origin is not None:
        for key, box in rows:
            bounds.append({'id':key,'min':[box[i]+origin[i] for i in range(3)],'max':[box[i+3]+origin[i] for i in range(3)]})
    return rows,fallback,bounds


def java_event_members(project):
    """Generate native spatial transitions, advancements and a shared FIFO.

    Only online players are evaluated; their block position stays in Minecraft.
    No per-player or per-NPC console state observation is needed.
    """
    from lifecycle.story_sessions import catalog_rows
    rows,fallback,_=event_volumes(project,None)
    people=catalog_rows(project,'people')
    result=npc_click_members(people)
    place_ids=[key for key,_ in rows]+([fallback] if fallback else [])
    indices={key:i+1 for i,key in enumerate(place_ids)}
    def fn(name, content, namespace='cinterforge'):
        path=f'data/{namespace}/function/{name}.mcfunction'
        result[path]=content.encode()
    fn('events/enqueue',
       f'execute if entity @s[type=minecraft:player] run data modify storage {EVENT_CONFIG} event_tmp.player_uuid set from entity @s UUID\n'
       f'execute store result score #queue cf_evt run data get storage {EVENT_STORAGE} events\n'
       f'execute if score #queue cf_evt matches 0..1023 run data modify storage {EVENT_STORAGE} events append from storage {EVENT_CONFIG} event_tmp\n'
       f'execute if score #queue cf_evt matches 1024.. run data modify storage {EVENT_STORAGE} event_overflow set value 1b\n')
    fn('event',f'$data modify storage {EVENT_CONFIG} event_tmp set value {{type:"custom",custom:$(event)}}\nfunction {EVENT_ROOT}enqueue\n',namespace='cinter')
    fn('events/dialog',f'$data modify storage {EVENT_CONFIG} event_tmp set value {{type:"npc_action",action:$(event)}}\nfunction {EVENT_ROOT}enqueue\n')
    # An advancement reward knows the acting player, not arbitrary target
    # details. NPC-specific rewards above carry the stable authored identity.
    for kind,trigger in [('block_interact','any_block_use'),('inventory_change','inventory_changed'),('dimension_change','changed_dimension')]:
        resource=EVENT_ROOT+kind
        result[f'data/cinterforge/advancement/events/{kind}.json']=json.dumps({'criteria':{'event':{'trigger':'minecraft:'+trigger}},'rewards':{'function':resource}}).encode()
        fn('events/'+kind,'advancement revoke @s only '+resource+'\n'+event_emit(kind))
    # General entity events do not have a portable target payload. For NPCs
    # the separate reward above supplies the authored identity; avoid doubles
    # by using the generic signal only for Stories without an NPC catalog.
    if not people:
        kind='entity_interact';resource=EVENT_ROOT+kind
        result[f'data/cinterforge/advancement/events/{kind}.json']=json.dumps({'criteria':{'event':{'trigger':'minecraft:player_interacted_with_entity'}},'rewards':{'function':resource}}).encode()
        fn('events/'+kind,'advancement revoke @s only '+resource+'\n'+event_emit(kind))
    init=''.join(f'scoreboard objectives add {key} dummy\n' for key in ('cf_evt','cf_evt_place','cf_evt_next','cf_evt_hits','cf_evt_x','cf_evt_y','cf_evt_z'))
    init+='scoreboard players reset * cf_evt_place\n'
    init+=f'data remove storage {EVENT_STORAGE} event_overflow\n'
    init+=f'data modify storage {EVENT_STORAGE} events set value []\nschedule function {EVENT_ROOT}scan 10t replace\n'
    if Path(project).name == LOBBY_STORY:
        # The native guard is independent of the shared visual-sync function.
        # It retires displaced old vendors when their chunks eventually load,
        # and prevents native AI from moving the current vendor.
        init+=f'schedule function {EVENT_ROOT}lobby_vendor 1t replace\n'
        fn('events/lobby_vendor',
           f'execute if score #lobby_vendor cf_id matches 1.. if data storage {EVENT_CONFIG} lobby_vendor run function {EVENT_ROOT}lobby_vendor_guard\n'
           f'schedule function {EVENT_ROOT}lobby_vendor 1t replace\n')
        selector='@e[type=minecraft:villager,tag=cinterforge.story_person.cinter,distance=0..]'
        guard=''.join(f'execute in {dimension} as {selector} unless score @s cf_id = #lobby_vendor cf_id run kill @s\n'
                      for dimension in ('minecraft:overworld','minecraft:the_nether','minecraft:the_end'))
        current=f'execute in minecraft:overworld as {selector} if score @s cf_id = #lobby_vendor cf_id'
        guard+=current+' unless data entity @s {NoAI:1b} run data merge entity @s {NoAI:1b}\n'
        fn('events/lobby_vendor_guard',guard)
    # Native lifecycle detection stays in Minecraft; only transitions and a
    # bounded 20-tick heartbeat near players cross the existing event FIFO.
    if people:
        init+=f'schedule function {EVENT_ROOT}characters 1t replace\n'
        guard=''; pulse=''; presence=''
        for person in sorted(people):
            selector=f'@e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=0..]'
            base=f'execute in minecraft:overworld as {selector} at @s '
            guard+=base+'unless entity @s[tag=cinterforge.character] run tag @s add cinterforge.character\n'
            guard+=base+'unless data entity @s {NoAI:1b} run data merge entity @s {NoAI:1b}\n'
            pulse+=base+f'unless entity @s[tag=cinterforge.character_spawned] run function {EVENT_ROOT}character/{person}/spawn\n'
            pulse+=base+f'if entity @p[distance=..16] run function {EVENT_ROOT}character/{person}/pulse\n'
            near=f'@e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=..6]'
            tag='cinterforge.near.'+person
            presence+=f'execute as @a at @s if entity {near} unless entity @s[tag={tag}] run function {EVENT_ROOT}character/{person}/approach\n'
            presence+=f'execute as @a[tag={tag}] at @s unless entity {near} run function {EVENT_ROOT}character/{person}/depart\n'
            fn(f'events/character/{person}/spawn', 'tag @s add cinterforge.character_spawned\n'+event_emit('character_spawn',person=person))
            fn(f'events/character/{person}/pulse',event_emit('character_tick',person=person,ticks=20)+event_emit('character_idle',person=person,ticks=20))
            fn(f'events/character/{person}/approach',f'tag @s add {tag}\n'+event_emit('character_approach',person=person))
            fn(f'events/character/{person}/depart',f'tag @s remove {tag}\n'+event_emit('character_depart',person=person))
        fn('events/characters', guard+f'schedule function {EVENT_ROOT}characters 1t replace\n')
        init+=f'schedule function {EVENT_ROOT}character_pulse 20t replace\n'
        fn('events/character_pulse',pulse+presence+f'schedule function {EVENT_ROOT}character_pulse 20t replace\n')
    fn('events/init',init)
    fn('events/scan',f'execute as @a at @s run function {EVENT_ROOT}player\nschedule function {EVENT_ROOT}scan 10t replace\n')
    fn('events/first',event_emit('player_join')+'scoreboard players set @s cf_evt_place 0\n')
    player=f'execute unless score @s cf_evt_place matches 0.. run function {EVENT_ROOT}first\nscoreboard players set @s cf_evt_next 0\nscoreboard players set @s cf_evt_hits 0\n'
    if fallback: player+=f'execute if dimension minecraft:overworld run scoreboard players set @s cf_evt_next {indices[fallback]}\n'
    if rows: player+=f'execute if dimension minecraft:overworld if data storage {EVENT_CONFIG} event_bounds run function {EVENT_ROOT}volumes with storage {EVENT_CONFIG} event_bounds\n'
    player+='execute if score @s cf_evt_hits matches 2.. run scoreboard players set @s cf_evt_next 0\n'
    player+=f'execute unless score @s cf_evt_place = @s cf_evt_next run function {EVENT_ROOT}transition\n'
    fn('events/player',player)
    volumes=''.join(f'execute store result score @s cf_evt_{axis} run data get entity @s Pos[{i}] 1\n' for i,axis in enumerate('xyz'))
    transition=''
    for i,(key,_) in enumerate(rows):
        n=indices[key]
        volumes+='$execute '+' '.join(f'if score @s cf_evt_{axis} matches $(p{i}{axis})' for axis in 'xyz')+f' run function {EVENT_ROOT}match_{n}\n'
        fn(f'events/match_{n}',f'scoreboard players set @s cf_evt_next {n}\nscoreboard players add @s cf_evt_hits 1\n')
    if rows: fn('events/volumes',volumes)
    for key,n in indices.items():
        fn(f'events/exit_{n}',event_emit('place_exit',place=key))
        fn(f'events/enter_{n}',event_emit('place_enter',place=key))
        transition+=f'execute if score @s cf_evt_place matches {n} run function {EVENT_ROOT}exit_{n}\n'
    for key,n in indices.items():
        transition+=f'execute if score @s cf_evt_next matches {n} run function {EVENT_ROOT}enter_{n}\n'
    transition+='scoreboard players operation @s cf_evt_place = @s cf_evt_next\n'
    fn('events/transition',transition)
    return result


def configure_java_volumes(server, project, world):
    from data.world_authoring import design_binding
    origin=design_binding(world,Path(project).name)
    if Path(project).name == LOBBY_STORY and origin is not None:
        from data.craftu_construct import layout_xyz
        layout=json.loads((Path(project)/'Data/layout.json').read_text('utf-8'))
        x,y,z=layout_xyz(layout['people']['cinter']['anchor'],origin)
        anchor={'x':x+.5,'y':y,'z':z+.5}
        server.send(f'data modify storage {EVENT_CONFIG} lobby_vendor set value '+json.dumps(anchor,separators=(',',':')))
    else:
        server.send(f'data remove storage {EVENT_CONFIG} lobby_vendor')
    _,_,bounds=event_volumes(project,origin)
    if not bounds:
        server.send(f'data remove storage {EVENT_CONFIG} event_bounds')
        return
    values={f'p{i}{axis}':f"{row['min'][j]}..{row['max'][j]}" for i,row in enumerate(bounds) for j,axis in enumerate('xyz')}
    server.send(f'data modify storage {EVENT_CONFIG} event_bounds set value '+json.dumps(values,separators=(',',':')))


# A deliberately bounded decoder for the native SNBT mailbox (not a save/NBT
# reader). Accept compound/list, typed arrays, finite numbers and strings.
def decode_event_storage(raw):
    if len(raw)>2*1024*1024: raise ValueError('Story event mailbox too large')
    import math
    pos=0
    # Read quoted strings separately so escaped quotes are never delimiters.
    def next_token():
        nonlocal pos
        while pos<len(raw) and raw[pos].isspace(): pos+=1
        if pos>=len(raw): return None
        ch=raw[pos];pos+=1
        if ch in '{}[]:,;': return ch
        if ch in '"\'':
            chars=[]
            while pos<len(raw):
                c=raw[pos];pos+=1
                if c==ch:return ('string',''.join(chars))
                if c=='\\':
                    if pos>=len(raw):break
                    c=raw[pos];pos+=1
                    if c not in (ch,'\\'):raise ValueError('Invalid SNBT escape')
                chars.append(c)
            raise ValueError('Unterminated SNBT string')
        start=pos-1
        while pos<len(raw) and not raw[pos].isspace() and raw[pos] not in '{}[]:,;':pos+=1
        return ('word',raw[start:pos])
    pending=next_token()
    def pop():
        nonlocal pending
        value=pending;pending=next_token();return value
    def expect(value):
        if pop()!=value:raise ValueError('Invalid SNBT event mailbox')
    def parse(depth=0):
        if depth>20:raise ValueError('Story event mailbox nesting limit')
        item=pop()
        if item=='{':
            result={}
            while pending!='}':
                key=pop()
                if not isinstance(key,tuple):raise ValueError('Invalid SNBT key')
                if key[1] in result:raise ValueError('Duplicate SNBT key')
                expect(':');result[key[1]]=parse(depth+1)
                if pending=='}':break
                expect(',')
            expect('}');return result
        if item=='[':
            result=[]
            if pending in (('word','I'),('word','B'),('word','L')):pop();expect(';')
            while pending!=']':
                result.append(parse(depth+1))
                if pending==']':break
                expect(',')
            expect(']');return result
        if not isinstance(item,tuple):raise ValueError('Invalid SNBT value')
        value=item[1]
        if item[0]=='string':return value
        if re.fullmatch(r'[+-]?\d+[bBsSlL]?',value):return int(value.rstrip('bBsSlL'))
        if re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[fFdD]?',value):
            number=float(value.rstrip('fFdD'))
            if not math.isfinite(number):raise ValueError('Nonfinite SNBT number')
            return number
        if value in ('true','false'):return value=='true'
        return value
    value=parse()
    if pending is not None:raise ValueError('Trailing SNBT event data')
    return value




class NativeInventoryRejected(RuntimeError):
    """The native adapter positively confirmed that no inventory write occurred."""


class LiveNpcSession:
    """One existing Story worker, one native player and one durable transaction journal.

    The edition adapter owns native inventory verification and projection. It
    must raise on uncertain execution; we leave the journal in place and never
    automatically replay a possibly completed debit or starting grant.
    """
    def __init__(self, project, worker, state_path, apply_inventory, project_state, *, edition):
        self.project, self.worker = project, worker
        self.path = Path(state_path)
        self.pending = self.path.with_suffix('.pending.json')
        self.apply_inventory, self.project_state = apply_inventory, project_state
        self.edition = edition
        self.menu = None
        if self.pending.exists():
            raise RuntimeError('Unresolved native Story transaction; reconcile before retrying')
        if self.path.exists():
            import hashlib
            saved = json.loads(self.path.read_text('utf-8'))
            current = worker.request('snapshot', {})
            request = {'snapshot': saved}
            # The owner retains verified pinned products from earlier server
            # runs. Use an exact receipt match, never the newest directory.
            if saved['native']['model'] != current['native']['model']:
                for product in sorted(self.path.parent.glob('sdk-*/Product')):
                    receipt = product / 'candidate.json'
                    if (any(p.is_symlink() for p in (product.parent, product, receipt))
                            or not receipt.is_file()):
                        continue
                    if hashlib.sha256(receipt.read_bytes()).hexdigest() == saved.get('candidate'):
                        request['previous_product'] = str(product)
                        break
            worker.request('restore', request)
            restored = worker.request('snapshot', {})
            if restored != saved:
                # Atomic receipt rebind only after full logical validation.
                # No inventory grants, transaction replay, or Minecraft writes.
                self._write(self.path, restored)
        else:
            state = worker.request('state', {})
            inventory = state.get('inventory_counts', {key: 1 for key in state['inventory']})
            changes = [{'entity_id': key, 'before': 0, 'after': count} for key, count in inventory.items()]
            snapshot = worker.request('snapshot', {})
            self._physical(changes, snapshot, None)
        self.project_state(worker.request('state', {}))

    @staticmethod
    def _write(path, value):
        # Keep native state receipts outside authored projects. Do not write NBT.
        import tempfile
        import os
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            scratch = Path(stream.name)
            stream.write(json.dumps(value, ensure_ascii=False).encode())
            stream.flush()
            os.fsync(stream.fileno())
        try:
            scratch.replace(path)
        finally:
            scratch.unlink(missing_ok=True)

    def _physical(self, changes, snapshot, token):
        if self.pending.exists():
            raise RuntimeError('Unresolved native Story transaction; reconcile before retrying')
        if changes:
            self._write(self.pending, {'changes': changes, 'candidate_snapshot': snapshot})
        try:
            if changes:
                self.apply_inventory(changes)
            if token:
                self.worker.request('commit', {'token': token})
            self._write(self.path, snapshot)
        except BaseException as error:
            if token:
                try:
                    self.worker.request('abort', {'token': token})
                except (RuntimeError, ValueError, OSError):
                    pass
            if isinstance(error, NativeInventoryRejected):
                self.pending.unlink(missing_ok=True)
            raise
        self.pending.unlink(missing_ok=True)

    def transition(self, operation, payload, *, check=None):
        if self.pending.exists():
            raise RuntimeError('Unresolved native Story transaction; reconcile before retrying')
        prepared = self.worker.request(operation, payload)
        if prepared is None:
            return None
        token = prepared['token']
        transition = prepared['transition']
        try:
            if check:
                check(transition)
        except BaseException:
            self.worker.request('abort', {'token': token})
            raise
        self._physical(transition['inventory_count_changes'], prepared['candidate_snapshot'], token)
        self.project_state(self.worker.request('state', {}))
        return transition

    def enter(self, place):
        if place is not None:
            return self.transition('prepare-place', {'place': place})

    def open(self, person, page=1, *, meet_action=_DEFAULT_ACTION):
        menu = project_menu(self.project, person, page=page)
        # Meet the actual character using the authored action, rather than
        # granting a separate "NPC clicked" achievement.
        row = self.worker.request('state', {})
        if not row.get('finished') and meet_action is not None:
            from lifecycle.story_sessions import catalog_rows
            action = (catalog_rows(self.project,'people')[person].get('talk_action','talking')
                      if meet_action is _DEFAULT_ACTION else meet_action)
            self.transition('prepare-action', {'action': action, 'args': {'noun': person}})
        self.menu = menu
        return menu

    def dispatch(self, person, action, *, shared_data=None, perform=True):
        if self.pending.exists():
            raise RuntimeError('Unresolved native Story transaction; reconcile before retrying')
        if self.menu is None or self.menu['person'] != person:
            raise ValueError('Open this character before requesting an action')
        kind = action['kind']
        if kind == 'page':
            self.menu = project_menu(self.project, person, page=action['page'])
            return self.menu, ''
        if kind == 'talk':
            if not perform: return self.menu, ''
            reply = self.worker.request('talk', {'character': person, 'message': action['message']})
            return self.menu, reply['reply']
        if kind != 'buy' or action.get('item') not in {item['id'] for item in self.menu['items']}:
            raise ValueError('Unavailable menu action')
        item = action['item']
        if not perform: return self.menu, 'Purchase not requested by the Story.'
        binding = project_purchase_binding(self.project, person, item, shared_data=shared_data)
        if not binding['product_binding'].get(self.edition) or not binding['currency_binding'].get(self.edition):
            raise ValueError('This merchandise has no native item binding for '+self.edition)
        def check(transition):
            # A refused Story purchase is not an authorization to debit. On a
            # successful purchase, both the item and currency delta must agree
            # with the authored catalog, not with a client-supplied price.
            changes = {r['entity_id']: r['after'] - r['before'] for r in transition['inventory_count_changes']}
            if not changes:
                return
            expected = {item: binding['quantity']}
            if binding['price']:
                expected[binding['currency']] = -binding['price']
            if changes != expected or not transition['result']['accepted']:
                raise ValueError('Story purchase and merchandise bindings disagree')
        from lifecycle.story_sessions import catalog_rows
        action = catalog_rows(self.project,'things')[item].get('purchase_action','purchasing')
        transition = self.transition('prepare-action', {'action': action, 'args': {'noun': item}}, check=check)
        return self.menu, transition['result']['output']


LOBBY_STORY = 'STORY-Lets-All-Go-to-the-Lobby'


def reset_lobby_sessions(world, project):
    """Retire the Java Lobby's saved state only; never edit Minecraft save NBT.

    Keep a recovery copy outside the active session tree. Offline players will
    clear their exact Story items on the first successful join after reset.
    """
    import uuid
    if Path(project).name != LOBBY_STORY:
        raise ValueError('Reset is only supported for the Lobby')
    state = Path(world)/'CinterForge/StorySessions'/LOBBY_STORY/'java'
    archive = Path(world)/'CinterForge/StorySessionResets'/LOBBY_STORY/'java'
    for p in (state, archive, *state.parents, *archive.parents):
        if p.is_symlink(): raise ValueError('Linked Lobby session reset path')
    if state.exists():
        archive.mkdir(parents=True,exist_ok=True)
        state.rename(archive/uuid.uuid4().hex)
    state.mkdir(parents=True,exist_ok=True)
    LiveNpcSession._write(state/'reset.json',{'story_id':LOBBY_STORY,'edition':'java'})


class NativeNpcHost:
    """World-scoped live worker owner shared by the two native UI adapters."""
    def __init__(self, world, project, data, python, edition, adapter):
        import hashlib
        from lifecycle.story_sessions import semantic_member
        self.world, self.project, self.data = Path(world), Path(project), Path(data)
        self.python, self.edition, self.adapter = Path(python), edition, adapter
        local = self.project / semantic_member(self.project, 'candidate.json')
        bundled = self.data / 'StoryProducts' / self.project.name / 'candidate.json'
        receipt = local if local.is_file() else bundled
        if not receipt.is_file():
            raise RuntimeError('Build and Stage the bound Story before using live NPCs')
        self.product = receipt.parent
        self.pinned_product = None
        self.identity = hashlib.sha256(receipt.read_bytes()).hexdigest()
        self.sessions, self.tickets = {}, {}
        self.dialog_views = {}
        self.dialog_depth = 0
        self.character_depth = 0
        self.event_worker = None
        self.active_places = {}
        self.active_players = set()
        self.native_names = {}

    def sdk_worker(self):
        from lifecycle.story_sessions import Child
        import tempfile
        if self.event_worker is None:
            scratch_root = self.world/'CinterForge/StorySessions'/self.project.name/self.edition
            scratch_root.mkdir(parents=True,exist_ok=True)
            scratch = Path(tempfile.mkdtemp(prefix='sdk-',dir=scratch_root))
            # Pin the running compiled closure so subsequent Build operations cannot
            # invalidate reconnecting players. The Server verifies it against the
            # original authored source before the first SDK context is accepted.
            live = {'events_only':True}
            if self.pinned_product is None:
                import hashlib
                from lifecycle.story_sessions import regular
                receipt = self.product/'candidate.json'
                raw = receipt.read_bytes()
                if hashlib.sha256(raw).hexdigest()!=self.identity:
                    raise RuntimeError('Running Story product changed before SDK initialization')
                pinned = scratch/'Product'
                pinned.mkdir()
                (pinned/'candidate.json').write_bytes(raw)
                for name, digest in json.loads(raw)['files'].items():
                    if not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9]+',name):
                        raise ValueError('Invalid compiled Story member')
                    blob = regular(self.product,name).read_bytes()
                    if hashlib.sha256(blob).hexdigest()!=digest:
                        raise ValueError('Running Story product changed: '+name)
                    (pinned/name).write_bytes(blob)
                live.update(verify_product=str(pinned),identity=self.identity)
            else:
                pinned = self.pinned_product
            worker = Child(self.python,self.project,scratch,live=live)
            try:
                worker.receive()
            except BaseException:
                worker.close()
                raise
            self.event_worker = worker
            self.pinned_product = pinned
        return self.event_worker

    def reload_api(self):
        """Reload scripts, not the Minecraft server, packs, or Story sessions."""
        result = self.sdk_worker().request('reload',{})
        if result.get('changed'):
            self.refresh_scoreboard('Reload')
            for player,view in list(self.dialog_views.items()):
                self.show_sdk_dialog(player,view['name'],view['values'],person=view['person'],reply=view['reply'])
        if self.edition == 'java':
            self.adapter.server.send('tellraw @a {"text":"CinterForge API Updated","color":"green"}')
        else:
            self.adapter.manager.console_command('tellraw @a {"rawtext":[{"text":"CinterForge API Updated"}]}')
        return result

    def event_payload(self, kind, player, fields):
        payload={'type':kind,'story':self.project.name,'edition':self.edition,'player':player,**fields}
        if player is not None:
            import hashlib
            key = hashlib.sha256((self.edition+'\0'+player.casefold()).encode()).hexdigest()
            session = self.sessions.get(key)
            if session is not None:
                state = session.worker.request('state',{})
                payload['_snapshot'] = {'Score':state['score'], 'Inventory':state.get('inventory_counts',state['inventory'])}
        return payload

    def translated_commands(self, commands):
        from data.world_commands import translate_java
        if not isinstance(commands,list) or len(commands)>96:
            raise ValueError('Invalid authored event command list')
        result=[]
        for command in commands:
            if isinstance(command,dict) and 'CharacterOperation' in command:
                from lifecycle.story_sessions import catalog_rows
                if set(command)!={'CharacterOperation','Character','Arguments'} or command['Character'] not in catalog_rows(self.project,'people'):
                    raise ValueError('Invalid authored Character operation')
                if self.edition!='java':raise ValueError('Character movement adapter is not yet implemented for Bedrock')
                validate_character_operation(command)
                result.append(command)
            elif isinstance(command,dict):
                if set(command)!={'DialogOperation','Player','Dialog','Values'} or command['DialogOperation'] not in ('Open','Close','Update'):
                    raise ValueError('Invalid SDK dialog operation')
                if self.edition!='java':raise ValueError('Managed native dialog SDK currently requires Java')
                if not isinstance(command['Player'],str) or not JAVA_PLAYER.fullmatch(command['Player']):raise ValueError('Invalid dialog recipient')
                if command['DialogOperation']!='Close':dialog_path(command['Dialog'])
                checked_dialog_values(command['Values']);result.append(command)
            elif isinstance(command,str) and len(command)<=1800:
                result.append(translate_java(command,self.edition))
            else:raise ValueError('Invalid authored event command')
        return result

    def send_commands(self, commands, *, person=None):
        for command in commands:
            if isinstance(command,dict) and 'CharacterOperation' in command:
                if self.character_depth>=4:raise RuntimeError('Recursive Character movement limit')
                moved=self.adapter.character_operation(command)
                if moved is True:
                    self.character_depth+=1
                    try:self.emit('character_move_completed',person=command['Character'],position=command['Arguments'])
                    finally:self.character_depth-=1
            elif isinstance(command,dict):
                player=command['Player'];op=command['DialogOperation']
                if player not in self.active_players:raise ValueError('Dialog recipient is not active')
                if op=='Close':self.close_sdk_dialog(player,'Closed',clear=True)
                else:
                    previous=self.dialog_views.get(player,{})
                    target_person=person if person is not None else previous.get('person') if op=='Update' else None
                    self.show_sdk_dialog(player,command['Dialog'],command['Values'],person=target_person,reply=previous.get('reply',''))
            elif self.edition=='java':self.adapter.server.send(command)
            else:self.adapter.manager.console_command(command)

    def close_sdk_dialog(self, player, reason, *, clear=False):
        previous=self.dialog_views.pop(player,None)
        if previous is None:return
        if clear:self.adapter.server.send('dialog clear '+player)
        self.emit('dialog_close',player,dialog=previous['name'],reason=reason,person=previous['person'])

    def show_sdk_dialog(self, player, name, values, *, person=None, reply=''):
        if self.edition!='java' or not JAVA_PLAYER.fullmatch(player):raise ValueError('Managed Java dialog recipient required')
        if self.dialog_depth>=4:raise RuntimeError('Recursive dialog presentation limit')
        definition=self.sdk_worker().request('dialog-definition',{'name':name})
        values=dict(checked_dialog_values(values));bindings=dict(values)
        if person is not None:
            session=self.session(player);menu=session.menu
            if not menu or menu['person']!=person:raise ValueError('NPC dialog has no active character menu')
            bindings.update(Name=menu['name'],Description=menu['description'],Reply=text(reply,800))
            for item in menu['items']:
                bindings['Price_'+item['id']]=str(item['price']) if item['price'] is not None else 'Unavailable'
                bindings['Name_'+item['id']]=item['name']
            # Read the committed Story inventory; the transaction still verifies physical inventory.
            priced=next((item for item in menu['items'] if item['price'] is not None),None)
            if priced is not None:
                binding=project_purchase_binding(self.project,person,priced['id'],shared_data=self.data/'Projects/STORY-Lets-All-Go-to-the-Lobby/Data')
                counts=session.worker.request('state',{}).get('inventory_counts',{})
                bindings.update(Balance=counts.get(binding['currency'],0),Currency=priced['currency'])
        rendered,tokens=bind_dialog(definition,bindings)
        command='dialog show '+player+' '+json.dumps(rendered,ensure_ascii=True,separators=(',',':'),allow_nan=False)
        if len(command)>65536:raise ValueError('Rendered dialog exceeds console transport limit')
        self.dialog_depth+=1
        try:
            self.close_sdk_dialog(player,'Replaced')
            self.tickets.pop(player,None)
            self.adapter.server.send(command)
            self.dialog_views[player]={'name':name,'values':values,'person':person,'reply':reply,'tokens':tokens,'expiry':time.monotonic()+300}
            self.emit('dialog_open',player,dialog=name,person=person)
        finally:self.dialog_depth-=1

    def sdk_dialog_response(self, ticket, inputs):
        matches=[(player,view) for player,view in self.dialog_views.items() if ticket in view['tokens']]
        if len(matches)!=1:return
        player,view=matches[0]
        if player not in self.active_players or time.monotonic()>view['expiry']:
            self.dialog_views.pop(player,None);return
        entry=view['tokens'][ticket];person=view['person'];name=view['name']
        values=checked_dialog_inputs(entry['inputs'],inputs)
        action=entry['action'];data=entry['data']
        if person is not None and not entry['exit'] and action in ('cinterforge:npc/talk','cinterforge:npc/buy') and not self.adapter.near_person(player,person):
            self.close_sdk_dialog(player,'OutOfRange',clear=True)
            self.adapter.error(player,'Move closer to the selected character');return
        # Revoke every button in this presentation before invoking any author handler.
        self.dialog_views.pop(player,None)
        self.emit('dialog_close',player,dialog=name,reason='Action',person=person)
        fields={'dialog':name,'person':person,'action':action,'inputs':values,'data':data}
        self.emit('dialog_action',player,**fields)
        if entry['exit']:
            self.emit('dialog_cancel',player,dialog=name,reason='Exit',person=person);return
        if entry['inputs']:self.emit('dialog_submit',player,**fields)
        native=None
        if person is not None and action=='cinterforge:npc/talk' and isinstance(values.get('message'),str) and len(values['message'])<=160:
            native={'kind':'talk','message':values['message']}
        elif person is not None and action=='cinterforge:npc/buy' and isinstance(data.get('item'),str):
            native={'kind':'buy','item':data['item']}
        if native is not None:
            menu=self.session(player).menu
            selection={k:v for k,v in native.items() if k!='message'}
            if selection not in [{k:v for k,v in a.items() if k!='label'} for a in actions(menu)]:
                raise ValueError('NPC dialog did not offer an available action')
            try:self.dispatch_npc_action(player,person,native,None,'overworld',dialog_view=view)
            except (OSError,ValueError,RuntimeError,KeyError,ImportError) as error:
                self.adapter.error(player,error)
                print('Story event failed: '+str(error),flush=True)
                if player not in self.dialog_views:self.show_sdk_dialog(player,name,view['values'],person=person,reply='Request failed; see the CraftMaster log.')

    def emit(self, kind, player=None, **fields):
        from lifecycle.story_sessions import STORY_EVENTS
        if kind not in STORY_EVENTS:
            return  # Private native transport event, not a Story SDK event.
        try:
            commands=self.sdk_worker().request('event',self.event_payload(kind,player,fields))
            self.send_commands(self.translated_commands(commands),person=fields.get('person'))
        except (OSError,ValueError,RuntimeError,KeyError,ImportError) as error:
            print('CraftMaster SDK event '+kind+' failed: '+str(error),flush=True)

    def refresh_scoreboard(self, reason):
        # Public scores only. Do not expose per-player inventory or quest state
        # to a shared native sidebar. Reload reconstructs from committed data.
        players = []
        for player in sorted(self.active_players):
            payload = self.event_payload('scoreboard_refresh', player, {})
            snapshot = payload.get('_snapshot')
            if snapshot is not None:
                players.append({'Player': player, 'Score': snapshot['Score']})
        self.emit('scoreboard_refresh', reason=reason, players=players)

    def native_plan(self, kind, player, **fields):
        """Dispatch an authored native action exactly once, before side effects.

        Legacy projects keep existing behavior. An opted-in Story must request
        an operation explicitly. Never fall back after a script or validation
        error. Ticket, proximity, stock and transaction checks stay host-owned.
        """
        result = self.sdk_worker().request('native-event',self.event_payload(kind,player,fields))
        if result == {'Authored':False}: return None
        if not isinstance(result,dict) or result.get('Authored') is not True or set(result)!={'Authored','Commands','Operation'}:
            raise ValueError('Invalid authored native action result')
        op = result['Operation']
        if op is not None:
            expected={'place_enter':'EnterPlace','conversation_started':'PerformAction','player_talk':'Talk',
                      'player_trade':'Purchase','custom':'PerformAction'}[kind]
            if not isinstance(op,dict) or set(op)!={'Kind','Player','Arguments'} or op['Kind']!=expected or op['Player']!=player:
                raise ValueError('Invalid authored native action identity')
            args=op['Arguments']
            if expected=='EnterPlace': valid=args=={'Place':fields['place']}
            elif expected=='Talk': valid=args=={'Person':fields['person'],'Text':fields['text']}
            elif expected=='Purchase': valid=args=={'Person':fields['person'],'Item':fields['item']}
            else:
                valid=(isinstance(args,dict) and set(args)=={'Action','Noun'} and
                       all(isinstance(v,str) and ID.fullmatch(v) for v in args.values()) and
                       (kind=='custom' or args['Noun']==fields['person']))
            if not valid:raise ValueError('Invalid authored native action arguments')
        return op,self.translated_commands(result['Commands'])

    def emit_transition(self, player, before, after):
        if before.get('score') != after.get('score'):
            self.emit('score_changed',player,previous_score=before.get('score'),score=after.get('score'))
        old = {(row['category'],row['entity_id']) for row in before.get('earned_cards',[])}
        for card in after.get('earned_cards',[]):
            if (card['category'],card['entity_id']) not in old:
                self.emit('card_awarded',player,card=card)
        if after.get('won') and not before.get('won'):
            self.emit('story_completed',player,score=after.get('score'))

    def custom(self, player, payload):
        if not isinstance(payload,dict) or not isinstance(payload.get('name'),str) or not ID.fullmatch(payload['name']):
            raise ValueError('Custom Story event requires a valid name')
        fields={'name':payload['name'],'data':payload.get('data')}
        plan=self.native_plan('custom',player,**fields) if player is not None else None
        if plan is None:
            self.emit('custom',player,**fields)
            return
        op,commands=plan
        if op is not None:
            session=self.session(player)
            before=session.worker.request('state',{})
            args=op['Arguments']
            if not before.get('finished'):
                session.transition('prepare-action',{'action':args['Action'],'args':{'noun':args['Noun']}})
            self.emit_transition(player,before,session.worker.request('state',{}))
        self.send_commands(commands)

    def join(self, player):
        if player in self.active_players:return
        self.session(player)
        self.active_players.add(player)
        self.emit('player_join',player)

    def leave(self, player):
        import hashlib
        self.native_names={key:name for key,name in self.native_names.items() if name!=player}
        if player not in self.active_players:return
        self.active_players.discard(player)
        place=self.active_places.pop(player,None)
        if place:self.emit('place_exit',player,place=place)
        self.emit('player_leave',player)
        self.close_sdk_dialog(player,'Disconnected')
        self.tickets.pop(player,None)
        key=hashlib.sha256((self.edition+'\0'+player.casefold()).encode()).hexdigest()
        session=self.sessions.pop(key,None)
        if session:session.worker.close()

    def place_enter(self, player, place):
        from lifecycle.story_sessions import catalog_rows
        if place not in catalog_rows(self.project,'places'):raise ValueError('Unknown authored Place')
        if self.active_places.get(player)==place:return
        old=self.active_places.get(player)
        if old:self.place_exit(player,old)
        self.join(player)
        session=self.session(player)
        before = session.worker.request('state',{})
        plan=self.native_plan('place_enter',player,place=place)
        if not before.get('finished') and (plan is None or plan[0] is not None):session.enter(place)
        self.active_places[player]=place
        if plan is None:self.emit('place_enter',player,place=place)
        else:self.send_commands(plan[1])
        self.emit_transition(player,before,session.worker.request('state',{}))

    def place_exit(self, player, place):
        if self.active_places.get(player)!=place:return
        self.active_places.pop(player,None)
        self.emit('place_exit',player,place=place)

    def session(self, player):
        import hashlib
        import tempfile
        from lifecycle.story_sessions import Child
        if not isinstance(player, str) or not player.strip() or len(player) > 64 or any(ord(c)<32 for c in player):
            raise ValueError('Invalid native player identity')
        key = hashlib.sha256((self.edition+'\0'+player.casefold()).encode()).hexdigest()
        if key not in self.sessions:
            if len(self.sessions) >= 32:
                raise RuntimeError('Live Story session limit reached')
            state = self.world/'CinterForge/StorySessions'/self.project.name/self.edition
            state.mkdir(parents=True, exist_ok=True)
            scratch = Path(tempfile.mkdtemp(prefix='worker-',dir=state))
            child = Child(self.python, self.project, scratch, live={'product':str(self.pinned_product or self.product), 'pinned':self.pinned_product is not None,
                'identity':self.identity,'player_id':key,'session_id':key})
            try:
                child.receive()
                snapshot = state/(key+'.json')
                if (self.edition == 'java' and self.project.name == LOBBY_STORY
                        and (state/'reset.json').is_file()
                        and not snapshot.exists() and not snapshot.with_suffix('.pending.json').exists()):
                    self.adapter.reset_lobby_inventory(player, self.project)
                session = LiveNpcSession(self.project, child, snapshot,
                    lambda changes: self.adapter.inventory(player, self.project, changes),
                    lambda view: self.adapter.project_state(player, view), edition=self.edition)
            except BaseException:
                child.close()
                raise
            self.sessions[key] = session
        return self.sessions[key]

    def position(self, player, position, dimension):
        try:
            from data.world_authoring import observed_place, design_binding
        except ModuleNotFoundError:
            from world_authoring import observed_place, design_binding
        layout = json.loads((self.project/'Data/layout.json').read_text('utf-8'))
        origin = design_binding(self.world, self.project.name)
        place = observed_place(layout, origin, position, dimension)
        session = self.session(player)
        if place and self.active_places.get(player)!=place:self.place_enter(player,place)
        return session

    def open(self, player, person, position, dimension):
        if not self.adapter.near_person(player, person):
            raise ValueError('Move closer to the selected character')
        self.join(player)
        self.close_sdk_dialog(player,'Replaced')
        session = self.position(player, position, dimension)
        before = session.worker.request('state',{})
        plan=self.native_plan('conversation_started',player,person=person)
        meet_action=_DEFAULT_ACTION if plan is None else (plan[0]['Arguments']['Action'] if plan[0] is not None else None)
        menu = session.open(person,meet_action=meet_action)
        after = session.worker.request('state',{})
        # The existing semantic achievement ledger identifies first credited encounters.
        # An uncredited Person has no durable first-meeting observation yet.
        old = {(row['category'],row['entity_id']) for row in before.get('earned_cards',[])}
        if ('people',person) not in old and any(row['category']=='people' and row['entity_id']==person for row in after.get('earned_cards',[])):
            self.emit('player_meet',player,person=person)
        self.emit_transition(player,before,after)
        if plan is None:self.emit('conversation_started',player,person=person)
        else:self.send_commands(plan[1],person=person)
        self.emit('character_interact',player,person=person)
        if menu['items']:self.emit('player_trade',player,person=person,phase='Started')
        if player not in self.dialog_views:self.show(player, menu, '')

    def show(self, player, menu, reply):
        import secrets
        import time
        ticket = secrets.token_hex(16)
        offered = [{k:v for k,v in action.items() if k!='label'} for action in actions(menu)]
        self.tickets[player] = (ticket, menu['person'], time.monotonic()+300, offered)
        self.adapter.show(player, menu, ticket, reply)

    def dispatch(self, player, ticket, action, position, dimension):
        import time
        current = self.tickets.get(player)
        if not current or current[0] != ticket or current[2] < time.monotonic():
            raise ValueError('Expired NPC interaction; open the character again')
        self.tickets.pop(player)
        offered = current[3]
        selection = {k:v for k,v in action.items() if k!='message'}
        if selection not in offered:
            raise ValueError('Action was not offered in this dialog')
        person = current[1]
        if not self.adapter.near_person(player, person):
            raise ValueError('Move closer to the selected character')
        return self.dispatch_npc_action(player,person,action,position,dimension)

    def dispatch_npc_action(self,player,person,action,position,dimension,*,dialog_view=None):
        session = self.position(player, position, dimension) if position is not None else self.session(player)
        before = session.worker.request('state',{})
        kind=None; fields={}; plan=None
        if action['kind']=='talk':
            kind='player_talk';fields=dict(person=person,direction='PlayerToCharacter',speaker=player,recipient=person,text=action['message'])
        elif action['kind']=='buy':
            kind='player_trade';fields=dict(person=person,phase='Selected',item=action['item'])
        if kind is not None:
            plan=self.native_plan(kind,player,**fields)
            if plan is None:self.emit(kind,player,**fields)
        perform=plan is None or plan[0] is not None
        menu, reply = session.dispatch(person, action, shared_data=self.data/'Projects/STORY-Lets-All-Go-to-the-Lobby/Data',perform=perform)
        after = session.worker.request('state',{})
        if plan is not None:self.send_commands(plan[1],person=person)
        if action['kind']=='talk' and perform:
            self.emit('player_talk',player,person=person,direction='CharacterToPlayer',speaker=person,recipient=player,text=reply)
            self.emit('character_talk',player,person=person,text=action['message'],reply=reply)
        elif action['kind']=='buy' and before.get('inventory_counts',before['inventory']) != after.get('inventory_counts',after['inventory']):
            self.emit('player_trade',player,person=person,phase='Completed',item=action['item'])
            self.emit('character_trade',player,person=person,phase='Completed',item=action['item'])
        self.emit_transition(player,before,after)
        if player not in self.dialog_views:
            if dialog_view is not None:self.show_sdk_dialog(player,dialog_view['name'],dialog_view['values'],person=person,reply=reply)
            else:self.show(player, menu, reply)

    def close(self):
        for session in self.sessions.values():
            session.worker.close()
        self.sessions.clear()
        self.tickets.clear()
        self.dialog_views.clear()
        self.active_places.clear()
        self.active_players.clear()
        self.native_names.clear()
        if self.event_worker is not None:self.event_worker.close();self.event_worker=None


def vanilla_item_binding(native):
    if isinstance(native, str) and re.fullmatch(r'minecraft:[a-z0-9_]+', native):
        return {'java':{'give_item':native,'match_item':native},'bedrock':{'item':native}}
    return None


def inventory_binding(project, key, data):
    """Resolve actual native item identities from the existing pack registry."""
    from lifecycle.story_sessions import catalog_rows
    from lifecycle.minecraft_data import story_item_pack_inputs
    try:
        _, bindings = story_item_pack_inputs(project)
    except ValueError:
        if (project/'Data/item-artwork.json').is_file(): raise
        bindings = {}
    if key in bindings:
        return bindings[key]
    thing = catalog_rows(project, 'things')[key]
    if thing.get('content-class') == 'graphic-novel':
        return project_purchase_binding(project, thing['seller_id'], key,
            shared_data=Path(data)/'Projects/STORY-Lets-All-Go-to-the-Lobby/Data')['product_binding']
    binding = vanilla_item_binding(thing.get('minecraft_id'))
    if binding: return binding
    raise ValueError('No physical Story inventory binding for '+key)


def validate_character_operation(command):
    op,args=command['CharacterOperation'],command['Arguments']
    fields={'MoveTo':{'X','Y','Z'},'LookAt':{'Player'},'LookAtNearestPlayer':set(),'SetRotation':{'Yaw','Pitch'}}
    if op not in fields or not isinstance(args,dict) or set(args)!=fields[op]:raise ValueError('Invalid Character operation arguments')
    if op=='LookAt':
        if not isinstance(args['Player'],str) or not JAVA_PLAYER.fullmatch(args['Player']):raise ValueError('Invalid Character look target')
    elif op in ('MoveTo','SetRotation'):
        if any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>30000000 for v in args.values()):raise ValueError('Invalid Character coordinates')
        if op=='MoveTo' and not -64<=args['Y']<=319:raise ValueError('Character Y outside Java world')
        if op=='SetRotation' and not -90<=args['Pitch']<=90:raise ValueError('Invalid Character pitch')


class JavaNpcAdapter:
    """Commands against the existing real Java console; never touch save NBT."""
    def __init__(self, server, data):
        self.server, self.data = server, data
        java_npc_batch(self.server,['scoreboard objectives add cf_story dummy', 'scoreboard objectives add cf_npc_count dummy',
            'scoreboard objectives add cf_hud dummy', 'scoreboard objectives setdisplay sidebar cf_story'])

    def verified(self, condition):
        import uuid
        marker = 'cinterforge:npc_check_'+uuid.uuid4().hex
        lines = java_npc_batch(self.server,[condition+' run data get storage '+marker])
        return any('Storage '+marker+' has the following contents:' in line for line in lines)

    def near_person(self, player, person):
        if not JAVA_PLAYER.fullmatch(player) or not ID.fullmatch(person):
            return False
        return self.verified(f'execute at {player} if entity @e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=..6]')

    def character_operation(self, command):
        validate_character_operation(command)
        person=command['Character']; op=command['CharacterOperation']; args=command['Arguments']
        if not ID.fullmatch(person):raise ValueError('Invalid native Character identity')
        target=f'@e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=0..,limit=1]'
        prefix=f'execute in minecraft:overworld as {target} at @s '
        if op=='MoveTo':
            xyz=' '.join(str(float(args[k])) for k in ('X','Y','Z'))
            java_npc_batch(self.server,[prefix+'run tp @s '+xyz])
            if not self.verified(f'execute in minecraft:overworld positioned {xyz} if entity @e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=..0.05]'):
                raise RuntimeError('Character move could not be confirmed')
            return True
        if op=='LookAt':
            player=f"@a[name={args['Player']},distance=0..,limit=1]"
            self.server.send(prefix+'if entity '+player+' run rotate @s facing entity '+player+' eyes')
        elif op=='LookAtNearestPlayer':self.server.send(prefix+'if entity @p[distance=..6] run rotate @s facing entity @p[distance=..6] eyes')
        else:self.server.send(prefix+f"run rotate @s {args['Yaw']} {args['Pitch']}")
        return False

    def count_is(self, player, item, expected):
        java_npc_batch(self.server,['scoreboard players set #count cf_npc_count -1',
            f'execute store result score #count cf_npc_count run clear {player} {item} 0'])
        return self.verified(f'execute if score #count cf_npc_count matches {expected}')

    def inventory(self, player, project, changes):
        # Resolve and confirm every before count before issuing ANY mutation.
        rows = [(r, inventory_binding(project, r['entity_id'], self.data)['java']) for r in changes]
        for row, binding in rows:
            if not self.count_is(player, binding['match_item'], row['before']):
                raise NativeInventoryRejected('Native inventory differs from the Story; reconcile before buying')
        for row, binding in sorted(rows, key=lambda pair: pair[0]['after'] >= pair[0]['before']):
            delta = row['after']-row['before']
            if delta:
                command = (f'give {player} {binding["give_item"]} {delta}' if delta>0 else
                           f'clear {player} {binding["match_item"]} {-delta}')
                java_npc_batch(self.server,[command])
        for row, binding in rows:
            if not self.count_is(player, binding['match_item'], row['after']):
                raise RuntimeError('Native purchase not confirmed; transaction journal retained')

    def reset_lobby_inventory(self, player, project):
        if not JAVA_PLAYER.fullmatch(player) or Path(project).name != LOBBY_STORY:
            raise ValueError('Invalid Lobby inventory reset recipient')
        # Resolve the precise Story custom_data predicates before writing. Never
        # clear an unqualified vanilla carrier (paper, book, etc.).
        items = [inventory_binding(project,key,self.data)['java']['match_item']
                 for key in ('gold-coin','popcorn','graphic-novel')]
        if any('minecraft:custom_data' not in item for item in items):
            raise ValueError('Unsafe Lobby inventory reset binding')
        java_npc_batch(self.server,[f'clear {player} {item}' for item in items])
        if any(not self.count_is(player,item,0) for item in items):
            raise RuntimeError('Lobby inventory reset could not be verified')

    def project_state(self, player, state):
        self.server.send(f'scoreboard players set {player} cf_story {int(state["score"])}')

    def show(self, player, menu, ticket, reply):
        self.server.send('dialog show '+player+' '+json.dumps(java_live_dialog(menu,ticket,reply),ensure_ascii=True,separators=(',',':')))

    def error(self, player, message):
        self.server.send('tellraw '+player+' '+json.dumps({'text':str(message)[:300]},ensure_ascii=True))


JAVA_POSITION = re.compile(r'^\[\d{2}:\d{2}:\d{2}\] \[Server thread/INFO\]: ([A-Za-z0-9_]{1,16}) has the following entity data: \[(-?[0-9.eE+]+)d, (-?[0-9.eE+]+)d, (-?[0-9.eE+]+)d\]$')


def java_npc_batch(server, commands):
    # Receipts are queried only for actual events or native transactions.
    import uuid
    marker='cinterforge:npc_done_'+uuid.uuid4().hex
    for command in commands: server.send(command)
    server.send('data get storage '+marker)
    return server.wait(lambda line: 'Storage '+marker+' has the following contents:' in line, 10)


def java_event_player(server, host, event, *, position_needed=False):
    """Resolve the native UUID only after Minecraft actually emits an event."""
    import uuid
    value=event.get('player_uuid')
    if value is None:return None,None
    if not isinstance(value,list) or len(value)!=4 or any(type(i) is not int or not -2**31<=i<2**31 for i in value):
        raise ValueError('Invalid native player UUID')
    identity=str(uuid.UUID(bytes=b''.join((i & 0xffffffff).to_bytes(4,'big') for i in value)))
    if not position_needed and identity in host.native_names:return host.native_names[identity],None
    scope=' at @s if dimension minecraft:overworld' if position_needed else ''
    server.npc_observing=True
    try:lines=java_npc_batch(server,['execute as '+identity+scope+' run data get entity @s Pos'])
    finally:server.npc_observing=False
    for line in lines:
        match=JAVA_POSITION.fullmatch(line.replace(': System chat: ',': ',1))
        if match:
            host.native_names[identity]=match[1]
            return match[1],tuple(float(v) for v in match.groups()[1:])
    return None,None


def java_dispatch_event(server,host,event):
    kind=event.get('type')
    if kind in ('character_spawn','character_tick','character_idle','character_approach','character_depart'):
        from lifecycle.story_sessions import catalog_rows
        person=event.get('person')
        if person not in catalog_rows(host.project,'people'):return
        player,_=java_event_player(server,host,event)
        if kind in ('character_approach','character_depart') and player is None:return
        if kind=='character_idle' and (any(view.get('person')==person and view['expiry']>time.monotonic() for view in host.dialog_views.values()) or any(lease[1]==person and lease[2]>time.monotonic() for lease in host.tickets.values())):return
        host.emit(kind,player,person=person,**({'ticks':20} if kind in ('character_idle','character_tick') else {}));return
    if kind=='sdk_dialog_response':
        host.sdk_dialog_response(event['ticket'],event['inputs']);return
    if kind=='dialog_response':
        # Vanilla's DEBUG record lacks a sender UUID. The single-use high-entropy
        # action ID is a bearer capability, not an independent identity proof.
        # Never print it or accept a player identity in the untrusted payload.
        matches=[player for player,lease in host.tickets.items() if lease[0]==event['ticket']]
        if len(matches)==1 and matches[0] in host.active_players:
            host.dispatch(matches[0],event['ticket'],event['action'],None,'overworld')
        return
    if kind in ('player_join','player_leave') and 'player' in event:
        player=event.get('player')
        if not isinstance(player,str) or not JAVA_PLAYER.fullmatch(player):raise ValueError('Invalid native presence identity')
        if kind=='player_join':host.join(player)
        else:
            server.send('scoreboard players reset '+player+' cf_evt_place')
            host.leave(player)
        return
    player,position=java_event_player(server,host,event,position_needed=kind=='npc_action' or (kind=='entity_interact' and bool(event.get('person'))))
    if event.get('player_uuid') is not None and player is None:return # left before delivery
    if kind=='custom':
        host.custom(player,event.get('custom'));return
    if player is None:return
    if kind=='player_join':host.join(player);return
    if kind=='place_enter':host.place_enter(player,event['place']);return
    if kind=='place_exit':host.place_exit(player,event['place']);return
    if kind=='entity_interact' and event.get('person'):
        person=event['person']
        host.emit('entity_interact',player,person=person)
        host.open(player,person,position,'overworld');return
    if kind=='npc_action':
        action=event.get('action')
        if not isinstance(action,dict) or not re.fullmatch(r'[a-f0-9]{32}',str(action.get('ticket',''))):raise ValueError('Invalid native dialog ticket')
        action=dict(action);ticket=action.pop('ticket')
        host.dispatch(player,ticket,action,position,'overworld');return
    if kind in ('entity_interact','block_interact','inventory_change','dimension_change'):
        host.emit(kind,player)




class BedrockNpcAdapter:
    """Existing console transport, with native script receipts for inventory."""
    def __init__(self, manager, data):
        self.manager, self.data = manager, data
        import secrets
        self.observed = None
        self.nonce = secrets.token_hex(24)
        self.manager.console_command('scoreboard objectives add cf_story dummy')

    def send(self, action, payload):
        command = 'scriptevent cinter:npc_ui_'+action+' '+json.dumps({**payload,'nonce':self.nonce}, ensure_ascii=True, separators=(',',':'))
        if len(command.encode('utf-8')) > 2048:
            raise ValueError('NPC native message exceeds Bedrock console limit')
        self.manager.console_command(command)

    def near_person(self, player, person):
        # Only the native before-event/form handler supplies this observation.
        # No browser route or player scriptevent accepts these requests.
        return self.observed == (player, person)

    def inventory(self, player, project, changes):
        import time
        import uuid
        rows = []
        for row in changes:
            binding = inventory_binding(project, row['entity_id'], self.data).get('bedrock')
            if not binding:
                raise ValueError('Missing native Bedrock identity: '+row['entity_id'])
            rows.append({'item':binding['item'], 'before':row['before'], 'after':row['after']})
        path = self.manager._log_path()
        offset = path.stat().st_size
        token = uuid.uuid4().hex
        self.send('inventory', {'player':player,'token':token,'changes':rows})
        deadline = time.monotonic()+10
        while time.monotonic()<deadline:
            with path.open('rb') as stream:
                stream.seek(offset)
                raw = stream.read(256*1024).decode('utf-8','replace')
            for line in raw[:raw.rfind('\n')+1].splitlines():
                receipt = bedrock_script_event(line,'CINTERFORGE_NPC_RECEIPT',self.nonce)
                if not receipt or receipt.get('token')!=token: continue
                if receipt.get('status')=='ok': return
                if receipt.get('status')=='rejected': raise NativeInventoryRejected(str(receipt.get('error','Native inventory rejected')))
                raise RuntimeError('Bedrock native transaction '+str(receipt.get('status'))+': '+str(receipt.get('error','')))
            time.sleep(.05)
        raise RuntimeError('Bedrock native inventory receipt timed out; do not retry blindly')

    def project_state(self, player, state):
        self.send('score', {'player':player,'score':int(state['score'])})

    def show(self, player, menu, ticket, reply):
        # Avoid exceeding the existing 2048-byte console transport. Leave all
        # item identities and price labels intact; only shorten reply display.
        payload = {'player':player,'menu':menu,'ticket':ticket,'reply':text(reply,800)}
        while len(json.dumps(payload,ensure_ascii=True,separators=(',',':')).encode('utf-8'))>1880 and payload['reply']:
            payload['reply']=payload['reply'][:len(payload['reply'])//2]
        self.send('show',payload)

    def error(self, player, message):
        self.send('error', {'player':player,'message':str(message)[:300]})


def bedrock_script_event(line, marker, nonce):
    # Require the native scripting envelope and private per-launch nonce.
    # A player's ordinary chat line containing the marker is not a request.
    match = re.fullmatch(r'(?:\[[^\r\n]+?\]\s*)?\[Scripting\]\s*'+re.escape(marker)+r':(\{.*\})',line)
    if not match: return None
    try: value=json.loads(match[1])
    except ValueError: return None
    return value if isinstance(value,dict) and value.get('nonce')==nonce else None


def bedrock_poll_npcs(host, path, offset):
    """Drain native content-log notifications, never query the native world."""
    with path.open('rb') as stream:
        stream.seek(offset)
        raw = stream.read(256*1024)
    complete = raw.rfind(b'\n')+1
    for line in raw[:complete].decode('utf-8','replace').splitlines():
        player = None
        event = bedrock_script_event(line,'CINTERFORGE_NPC_REQUEST',host.adapter.nonce)
        if not event: continue
        try:
            player = event.get('player')
            if player is not None and (not isinstance(player,str) or not player.strip() or len(player)>64): continue
            kind = event['kind']
            if kind=='event':
                event_type=event['type']
                if event_type=='custom':host.custom(player,{'name':event.get('name'),'data':event.get('data')})
                elif player is None:continue
                elif event_type=='player_join':host.join(player)
                elif event_type=='player_leave':host.leave(player)
                elif event_type=='place_enter':host.place_enter(player,event['place'])
                elif event_type=='place_exit':host.place_exit(player,event['place'])
                elif event_type in ('entity_interact','block_interact','inventory_change','dimension_change'):
                    fields={k:v for k,v in event.items() if k in ('entity','block','position','dimension','item','count','slot','from','to')}
                    host.emit(event_type,player,**fields)
            elif player is not None and kind in ('open','action'):
                position,dimension=event['position'],event['dimension']
                person=event['person']
                host.adapter.observed=(player,person)
                if kind=='open':
                    host.emit('entity_interact',player,person=person)
                    host.open(player,person,position,dimension)
                else:host.dispatch(player,event['ticket'],event['action'],position,dimension)
        except (OSError,ValueError,RuntimeError,KeyError,TypeError) as error:
            print('Bedrock Story event failed: '+str(error),flush=True)
            if player is not None:
                try:host.adapter.error(player,error)
                except (OSError,ValueError,RuntimeError):pass
        finally:host.adapter.observed=None
    return offset+complete
