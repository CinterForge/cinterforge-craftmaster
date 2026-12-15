"""Trusted authored dialog validation, display binding and input checking.

Uses the existing safe file resolver provided by the host. Native presentation,
capability tickets and proximity/transaction enforcement belong to the adapter.
"""
import json
import math
import re
from pathlib import Path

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


def dialog_sources(project, *, regular, folder=None):
    project=Path(project)
    folder = Path(folder) if folder is not None else project / 'Source/Dialogs'
    result = {}
    if any(p.is_symlink() for p in (folder,folder.parent)):
        raise ValueError('Linked Story Dialogs folder')
    for path in sorted(folder.rglob('*.json')):
        rel=path.relative_to(project).as_posix()
        if any(part.startswith('.') or part=='__MACOSX' for part in Path(rel).parts):continue
        name=path.relative_to(folder).as_posix().removesuffix('.json')
        key = dialog_path(name)
        if folder / (name + '.json') != path: raise ValueError('Invalid dialog member: ' + rel)
        source=regular(project,rel)
        if source.stat().st_size>64*1024:raise ValueError('Dialog definition too large: '+rel)
        raw=source.read_text('utf-8-sig')
        validate_dialog(json.loads(raw));result[key]=raw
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




# Shared Story NPC menu policy; no native form, ticket or transaction access.
SCHEMA = "cinterforge.npc-menu.v1"
PAGE_SIZE = 5
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}\Z")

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



def bedrock_view(menu, *, preview=False, reply=''):
    """Compact host-authored native presentation; actions contain stable IDs only.

    The native renderer returns the index and optional input, never a price.
    The host still authorizes every action using its ticket and live catalog.
    """
    body = [menu['description'], text(reply, 800)]
    if menu['pages'] > 1:
        body.append(f"Page {menu['page']} of {menu['pages']}")
    if preview:
        body.append('UI preview - no purchases, dialogue or achievements are changed.')
    buttons = []
    for action in actions(menu):
        button = {'label': action['label'], 'action': {k:v for k,v in action.items() if k != 'label'}}
        if action['kind'] == 'talk' and not preview:
            button['input'] = {'label':'Say something', 'placeholder':'Your message', 'maxLength':160}
        buttons.append(button)
    buttons.append({'label':'Close', 'action':None})
    return {'schema':'cinterforge.npc-view.v1', 'story':menu['story'], 'person':menu['person'],
            'title':menu['name'], 'body':'\n'.join(filter(None, body)), 'buttons':buttons}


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



def default_npc_dialog(menu, mode):
    """Default Java Talk/Trade view; native capabilities are bound by the host."""
    if mode not in ('talk','trade'):
        raise ValueError('Unknown NPC dialog mode')
    def button(label, action, data=None, *, dynamic=False):
        row={'type':'minecraft:dynamic/custom' if dynamic else 'minecraft:custom','id':action}
        if data is not None:row['additions' if dynamic else 'payload']=data
        return {'label':label,'action':row,'width':260}
    result={'type':'minecraft:multi_action','title':menu['name']+' — '+mode.title(),
            'pause':False,'after_action':'close','columns':1,
            'body':[{'type':'minecraft:plain_message','contents':menu['description'],'width':280},
                    {'type':'minecraft:plain_message','contents':'${Reply}','width':280}],
            'actions':[], 'exit_action':{'label':'Done'}}
    if mode=='talk':
        result['inputs']=[{'type':'minecraft:text','key':'message','label':'Say something','max_length':160,'width':280}]
        result['actions'].append(button('Send','cinterforge:npc/talk',dynamic=True))
        if menu['items']:result['actions'].append(button('Trade','cinterforge:dialog/trade'))
    else:
        if any(item['price'] is not None for item in menu['items']):
            result['body'].append({'type':'minecraft:plain_message','contents':'Your balance: ${Balance} ${Currency}','width':280})
        for action in actions(menu):
            if action['kind']=='buy':
                result['actions'].append(button(action['label'],'cinterforge:npc/buy',{'item':action['item']}))
            elif action['kind']=='page':
                result['actions'].append(button(action['label'],'cinterforge:npc/page',{'page':action['page']}))
        result['actions'].append(button('Talk','cinterforge:dialog/talk'))
    return result
