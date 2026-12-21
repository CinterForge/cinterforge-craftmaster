"""Shared authored NPC menu and native UI adapters.

The menu is a view, not a second inventory, dialogue engine or achievement
ledger. Production callers must bind action requests to their live handlers.
The explicit console preview never changes gameplay state.
"""
from __future__ import annotations
try:
    from data.story_paths import authored_root, authored_member, project_member
except ImportError:
    from story_paths import authored_root, authored_member, project_member

import json
import math
import time
import re
from pathlib import Path
from lifecycle.runtime_api import native_module

ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}\Z')
JAVA_PLAYER = re.compile(r'[A-Za-z0-9_]{1,16}\Z')
ROOM_DIALOG_SECONDS = 5
ROOM_STATUS_SECONDS = 2


def text(value, limit):
    return dialog_service().text(value, limit)


def menu_for(story, person, people, merchandise, *, page=1):
    return dialog_service().menu_for(story, person, people, merchandise, page=page)


def project_menu(project: Path, person: str, *, page=1):
    # Use the existing authored merchandise/price contract, including the
    # legacy Emerald default and explicit custom currency. No new catalog.
    from lifecycle.story_sessions import catalog_rows, merchandise_catalog, world_currency
    people = catalog_rows(project, 'people')
    things = catalog_rows(project, 'things')
    places = catalog_rows(project, 'places')
    merchandise = merchandise_catalog(people, things, places, world_currency(project))
    return menu_for(project.name, person, people, merchandise, page=page)


def project_purchase_binding(project, person, item, *, shared_data=None, edition=None):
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
    _, bindings = story_item_pack_inputs(project)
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
        if edition == 'bedrock':
            from lifecycle.minecraft_data import graphic_novel_bedrock_binding
            bedrock = graphic_novel_bedrock_binding(project,record)
            return {'story':project.name,'person':person,'item':item,'currency':currency_id,
                    'price':listing['price'],'quantity':1,'product_binding':{'bedrock':{'item':bedrock['item']}},
                    'currency_binding':currency_binding}
        try:
            from data.craftu_construct import graphic_novel_components, shared_java_data
        except ModuleNotFoundError:
            from craftu_construct import graphic_novel_components, shared_java_data
        if shared_data is None:
            root = Path(__file__).resolve().parents[1]
            # Source authoring and installed execution have different authorities.
            # Never require an editable Projects folder in an installed product.
            if (root/'Cinter').is_file():
                shared_data = shared_java_data(root)
            else:
                shared_data = root/'data'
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
    return dialog_service().actions(menu)


def java_dialog(menu, bind_action, *, preview=False):
    return dialog_service().java_dialog(menu, bind_action, preview=preview)


def preview_notice(action):
    return dialog_service().preview_notice(action)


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
        command = 'scriptevent cinter:npc_ui_preview ' + encode({'player': player, 'menu': dialog_service().bedrock_view(menu, preview=True)})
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


# Native Java action tickets stay with the trusted host, not the author SDK.
def dialog_service():
    from lifecycle.story_sessions import load_python_sdk
    return load_python_sdk('CinterForgeDialogs')


def bind_dialog(definition, values, *, keep_open=False):
    """Render portable policy, then bind private native action capabilities."""
    dialogs = dialog_service()
    return native_module('Java/Dialogs.py').bind_actions(
        dialogs.render_dialog(definition, values), dialogs=dialogs, keep_open=keep_open)


def java_dialog_event(line):
    envelope = native_module('Java/Dialogs.py').click_envelope(line)
    if envelope is None:
        return None
    route, ticket, raw = envelope
    if route == 'dialog':
        payload = {} if raw in ('null','{}') else decode_event_storage(raw)
        if not isinstance(payload, dict):
            raise ValueError('Invalid managed dialog payload')
        return {'type':'sdk_dialog_response','ticket':ticket,'inputs':payload}
    payload = decode_event_storage(raw)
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
    return {'type':'dialog_response', 'ticket':ticket, 'action':action}


EVENT_STORAGE = 'cinterforge:construction'
EVENT_CONFIG = 'cinterforge:event_config'
EVENT_ROOT = 'cinterforge:events/'


def spatial_service():
    from lifecycle.story_sessions import load_python_sdk
    return load_python_sdk('CinterForgeSpatialEvents')


def event_emit(kind, **fields):
    return spatial_service().event_emit(kind, **fields)


def npc_click_members(people):
    return spatial_service().npc_click_members(people)


def arcade_bindings(project, origin):
    if origin is None:return []
    layout=json.loads((authored_member(authored_root(Path(project)), 'layout.json')).read_text('utf-8'))
    rows=[]
    for key,row in layout.get('things',{}).items():
        if row.get('object') not in ('cinter:arcade','cinterforge:arcade'):continue
        anchor=row['anchor']
        if not ID.fullmatch(key) or len(anchor)!=3 or any(type(n) is not int for n in anchor):
            raise ValueError('Invalid authored Arcade binding: '+key)
        rows.append({'id':key,'position':[a+b for a,b in zip(anchor,origin)],'facing':row.get('facing','north')})
    return rows


def event_volumes(project, origin):
    layout = json.loads((authored_member(authored_root(Path(project)), 'layout.json')).read_text('utf-8'))
    return spatial_service().event_volumes(layout, origin)


def lobby_native_guard(fn):
    """Construction ownership guard, not a shared Story SDK policy."""
    init = ''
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
    return init


def java_event_members(project):
    from lifecycle.story_sessions import catalog_rows
    layout = json.loads((authored_member(authored_root(Path(project)), 'layout.json')).read_text('utf-8'))
    return spatial_service().java_event_members(
        layout, catalog_rows(project, 'people'),
        extra_init=lobby_native_guard if Path(project).name == LOBBY_STORY else None)


def configure_java_volumes(server, project, world):
    from data.world_authoring import design_binding
    origin=design_binding(world,Path(project).name)
    if Path(project).name == LOBBY_STORY and origin is not None:
        from data.craftu_construct import layout_xyz
        layout=json.loads((authored_member(authored_root(Path(project)), 'layout.json')).read_text('utf-8'))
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
    return native_module('Java/Events.py').decode_event_storage(raw)


class NativeInventoryRejected(RuntimeError):
    """The native adapter positively confirmed that no inventory write occurred."""


class LiveNpcSession:
    """One Story worker and one committed player snapshot.

    Native command failures abort only the uncommitted logical action and
    propagate the actual error. No durable pending lock, replay or recovery.
    """
    def __init__(self, project, worker, state_path, apply_inventory, project_state, *, edition):
        self.project, self.worker = project, worker
        self.path = Path(state_path)
        self.apply_inventory, self.project_state = apply_inventory, project_state
        self.edition = edition
        self.menu = None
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
        try:
            if changes:
                self.apply_inventory(changes)
        except BaseException:
            # Discard only the in-memory, uncommitted logical proposal.
            # Do not retry, compensate or infer native inventory state.
            if token:
                self.worker.request('abort', {'token': token})
            raise
        if token:
            self.worker.request('commit', {'token': token})
        self._write(self.path, snapshot)

    def transition(self, operation, payload, *, check=None):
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
            def check(transition):
                if not transition['result']['accepted'] or transition['room'] != place:
                    raise RuntimeError('Story Place entry rejected: '+place+': '+transition['result'].get('output',''))
            return self.transition('prepare-place', {'place': place}, check=check)

    def open(self, person, page=1):
        menu = project_menu(self.project, person, page=page)
        # Meet the actual character using the authored action, rather than
        # granting a separate "NPC clicked" achievement.
        row = self.worker.request('state', {})
        if not row.get('finished'):
            from lifecycle.story_sessions import catalog_rows
            action = catalog_rows(self.project,'people')[person].get('talk_action','talking')
            self.transition('prepare-action', {'action': action, 'args': {'noun': person}})
        self.menu = menu
        return menu

    def dispatch(self, person, action, *, shared_data=None):
        if self.menu is None or self.menu['person'] != person:
            raise ValueError('Open this character before requesting an action')
        kind = action['kind']
        if kind == 'page':
            self.menu = project_menu(self.project, person, page=action['page'])
            return self.menu, ''
        if kind == 'talk':
            reply = self.worker.request('talk', {'character': person, 'message': action['message']})
            return self.menu, reply['reply']
        if kind != 'buy' or action.get('item') not in {item['id'] for item in self.menu['items']}:
            raise ValueError('Unavailable menu action')
        item = action['item']
        binding = project_purchase_binding(self.project, person, item, shared_data=shared_data, edition=self.edition)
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
        self.arcade_chat = {}
        self.dialog_depth = 0
        self.character_depth = 0
        self.event_worker = None
        self.active_places = {}
        self.active_players = set()
        self.native_names = {}
        self.room_status = {}
        self.next_room_status = 0.0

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
            self.adapter.reset_scoreboard()
            self.refresh_scoreboard('Reload')
            for player,view in list(self.dialog_views.items()):
                if 'story_mode' in view:continue
                if view.get('npc_mode'):
                    self.close_sdk_dialog(player,'Reload')
                    self.present_npc(player,view['person'],view['npc_mode'],view['reply'])
                else:self.show_sdk_dialog(player,view['name'],view['values'],person=view['person'],reply=view['reply'])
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
                payload.setdefault('maximum_score',state.get('maximum_score'))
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
            elif isinstance(command,dict) and 'ScoreboardOperation' in command:
                if self.edition!='bedrock' or set(command)!={'ScoreboardOperation','Arguments'}:
                    raise ValueError('Invalid native scoreboard operation')
                self.adapter.validate_scoreboard(command)
                result.append(command)
            elif isinstance(command,dict):
                if set(command)!={'DialogOperation','Player','Dialog','Values'} or command['DialogOperation'] not in ('Open','Close','Update'):
                    raise ValueError('Invalid SDK dialog operation')
                if self.edition!='java':raise ValueError('Managed native dialog SDK currently requires Java')
                if not isinstance(command['Player'],str) or not JAVA_PLAYER.fullmatch(command['Player']):raise ValueError('Invalid dialog recipient')
                dialogs = dialog_service()
                if command['DialogOperation']!='Close':dialogs.dialog_path(command['Dialog'])
                dialogs.checked_dialog_values(command['Values']);result.append(command)
            elif isinstance(command,str) and len(command)<=1800:
                result.append(translate_java(command,self.edition))
            else:raise ValueError('Invalid authored event command')
        return result

    def send_commands(self, commands, *, person=None, reply=None):
        for command in commands:
            if isinstance(command,dict) and 'CharacterOperation' in command:
                if self.character_depth>=4:raise RuntimeError('Recursive Character movement limit')
                moved=self.adapter.character_operation(command)
                if moved is True:
                    self.character_depth+=1
                    try:self.emit('character_move_completed',person=command['Character'],position=command['Arguments'])
                    finally:self.character_depth-=1
            elif isinstance(command,dict) and 'ScoreboardOperation' in command:
                self.adapter.scoreboard_operation(command)
            elif isinstance(command,dict):
                player=command['Player'];op=command['DialogOperation']
                if player not in self.active_players:raise ValueError('Dialog recipient is not active')
                if op=='Close':self.close_sdk_dialog(player,'Closed',clear=True)
                else:
                    previous=self.dialog_views.get(player,{})
                    target_person=person if person is not None else previous.get('person') if op=='Update' else None
                    self.show_sdk_dialog(player,command['Dialog'],command['Values'],person=target_person,reply=previous.get('reply','') if reply is None else reply)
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
        if name in ('default/talk','default/trade'):
            if person is None:raise ValueError('Default NPC dialog requires a character')
            definition=dialog_service().default_npc_dialog(self.session(player).menu,name.split('/')[1])
        else:
            definition=self.sdk_worker().request('dialog-definition',{'name':name})
        values=dict(dialog_service().checked_dialog_values(values));bindings=dict(values)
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
                binding=project_purchase_binding(self.project,person,priced['id'],shared_data=self.data)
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
            self.dialog_views.pop(player,None)
            return
        entry=view['tokens'][ticket];person=view['person'];name=view['name']
        values=dialog_service().checked_dialog_inputs(entry['inputs'],inputs)
        action=entry['action'];data=entry['data']
        if 'story_mode' in view:
            self.dialog_views.pop(player,None)
            if entry['exit'] or action=='cinterforge:story/close':return
            if action=='cinterforge:story/open' and view['story_mode']=='room':self.show_story_terminal(player);return
            if action=='cinterforge:story/command' and view['story_mode']=='terminal':self.story_command(player,values['command']);return
            raise ValueError('Story dialog action was not offered')
        if person is not None and not entry['exit'] and action in ('cinterforge:npc/talk','cinterforge:npc/buy','cinterforge:npc/page') and not self.adapter.near_person(player,person):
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
        if person is not None and action in ('cinterforge:dialog/talk','cinterforge:dialog/trade'):
            if player not in self.dialog_views:
                self.present_npc(player,person,action.rsplit('/',1)[1],view['reply'])
            return
        native=None
        if person is not None and action=='cinterforge:npc/talk' and isinstance(values.get('message'),str) and len(values['message'])<=160:
            native={'kind':'talk','message':values['message']}
        elif person is not None and action=='cinterforge:npc/buy' and isinstance(data.get('item'),str):
            native={'kind':'buy','item':data['item']}
        elif person is not None and action=='cinterforge:npc/page' and type(data.get('page')) is int:
            native={'kind':'page','page':data['page']}
        if native is not None:
            menu=self.session(player).menu
            selection={k:v for k,v in native.items() if k!='message'}
            if selection not in [{k:v for k,v in a.items() if k!='label'} for a in actions(menu)]:
                raise ValueError('NPC dialog did not offer an available action')
            try:self.dispatch_npc_action(player,person,native,None,'overworld')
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
            self.send_commands(self.translated_commands(commands),person=fields.get('person'),reply=fields.get('reply'))
        except (OSError,ValueError,RuntimeError,KeyError,ImportError) as error:
            import traceback
            print('CraftMaster SDK event '+kind+' failed: '+str(error)+'\n'+traceback.format_exc(),flush=True)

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

        Only explicit custom events use the legacy opt-in action request.
        Ordinary gameplay never calls this method.
        Ticket, proximity, stock and transaction checks stay host-owned.
        """
        if kind!='custom':raise ValueError('Baseline actions are engine-owned')
        result = self.sdk_worker().request('native-event',self.event_payload(kind,player,fields))
        if result == {'Authored':False}: return None
        if not isinstance(result,dict) or result.get('Authored') is not True or set(result)!={'Authored','Commands','Operation'}:
            raise ValueError('Invalid authored native action result')
        op = result['Operation']
        if op is not None:
            if not isinstance(op,dict) or set(op)!={'Kind','Player','Arguments'} or op['Kind']!='PerformAction' or op['Player']!=player:
                raise ValueError('Invalid authored native action identity')
            args=op['Arguments']
            valid=(isinstance(args,dict) and set(args)=={'Action','Noun'} and
                   all(isinstance(v,str) and ID.fullmatch(v) for v in args.values()))
            if not valid:raise ValueError('Invalid authored native action arguments')
        return op,self.translated_commands(result['Commands'])

    def emit_transition(self, player, before, after):
        if before.get('score') != after.get('score'):
            self.emit('score_changed',player,previous_score=before['score'],score=after['score'],
                      delta=after['score']-before['score'],maximum_score=after.get('maximum_score'))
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
        if self.edition=='bedrock':self.arcade_chat.pop(player,None)
        else:
            if self.arcade_chat.pop(player,None) is not None:self.adapter.arcade_chat_focus(player,False)
        self.room_status.pop(player,None)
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
        self.join(player)
        session=self.session(player)
        before = session.worker.request('state',{})
        transition = None
        if not before.get('finished'):
            transition = session.enter(place)
        after=session.worker.request('state',{})
        if not before.get('finished') and after.get('room')!=place:
            raise RuntimeError('Story Place entry did not commit: '+place)
        # Do not clear the committed membership/status for a rejected move.
        if old:self.place_exit(player,old)
        self.active_places[player]=place
        self.emit('place_enter',player,place=place)
        entry = None
        if after.get('room') == place:
            entry = transition.get('room_entry') if transition else None
            if entry is None:
                entry = session.transition('prepare-room-visit',{})['room_entry']
                after = session.worker.request('state',{})
        # Initial physical observation is also a committed transition. Emit
        # after it, otherwise starting Place/Thing awards are silently lost.
        self.emit_transition(player,before,after)
        if entry is not None:
            self.present_room(player,entry)

    def place_exit(self, player, place):
        if self.active_places.get(player)!=place:return
        self.active_places.pop(player,None)
        self.room_status.pop(player,None)
        self.adapter.room_status(player,'')
        self.emit('place_exit',player,place=place)

    def present_room(self, player, entry, *, announce=True):
        self.room_status[player] = entry['name']
        self.adapter.room_status(player,entry['name'])
        if announce and entry['first_visit'] and entry['description']:
            self.show_story_view(player,entry['name'],entry['description'],mode='room')

    def show_story_view(self, player, title, body, *, mode):
        # Render the same Story, never an Arcade game.
        if mode not in ('room','terminal'):raise ValueError('Invalid Story presentation mode')
        if self.edition == 'bedrock':
            import secrets
            ticket=secrets.token_hex(16)
            self.adapter.story_view(player,ticket,title,body,mode)
            self.tickets[player]=(ticket,'story-'+mode,time.monotonic()+300,'story')
            return
        if not JAVA_PLAYER.fullmatch(player):raise ValueError('Invalid Story dialog recipient')
        actions=[]
        def button(label,action,dynamic=False):
            return {'label':label,'action':{'type':'minecraft:dynamic/custom' if dynamic else 'minecraft:custom','id':'cinterforge:story/'+action}}
        definition={'type':'minecraft:multi_action','title':{'text':'${StoryTitle}','color':'gold'},
                    'body':[{'type':'minecraft:plain_message','contents':{'text':'${StoryBody}'},'width':300}],
                    'actions':actions,'exit_action':button('Continue in Minecraft','close')}
        if mode=='room':
            definition['body'].append({'type':'minecraft:plain_message','contents':{'text':f'Automatically closes after {ROOM_DIALOG_SECONDS} seconds','color':'gray'},'width':300})
            actions.extend([button('Play in Terminal','open'),button('Continue in Minecraft','close')])
        else:
            definition['inputs']=[{'type':'minecraft:text','key':'command','label':'Command','max_length':180,'width':300}]
            actions.extend([button('Submit','command',True),button('Continue in Minecraft','close')])
        rendered,tokens=bind_dialog(definition,{'StoryTitle':title,'StoryBody':body})
        self.close_sdk_dialog(player,'Replaced')
        self.tickets.pop(player,None)
        self.adapter.server.send('dialog show '+player+' '+json.dumps(rendered,ensure_ascii=True,separators=(',',':')))
        self.dialog_views[player]={'name':'story/'+mode,'person':None,'values':{},'reply':'','tokens':tokens,
            'story_mode':mode,'expiry':time.monotonic()+(ROOM_DIALOG_SECONDS if mode=='room' else 300)}

    def show_story_terminal(self,player,output=None):
        entry=self.session(player).worker.request('room-presentation',{})
        if output is None:output=entry['name']+'\n'+entry['description']
        self.show_story_view(player,'CinterForge Terminal',output,mode='terminal')

    def story_command(self,player,command):
        # Prepare parser action, verify physical movement, commit once.
        if player not in self.active_players:raise ValueError('Story player is not active')
        if not isinstance(command,str) or not command.strip() or len(command)>180 or any(ord(c)<32 for c in command):
            raise ValueError('Invalid Story command')
        session=self.session(player)
        before=session.worker.request('state',{})
        if self.active_places.get(player)!=before['room']:
            raise ValueError('Physical and Story locations differ; movement not permitted')
        if command.strip().casefold() in ('look','l'):
            self.show_story_terminal(player);return
        if before['finished']:raise ValueError('Story is complete; movement is unavailable')
        prepared=session.worker.request('prepare-command',{'command':command})
        token=prepared['token'];transition=prepared['transition'];result=transition['result']
        if not result['accepted']:
            session.worker.request('abort',{'token':token})
            self.show_story_terminal(player,result['output'] or 'Movement refused by the Story');return
        try:
            if transition['room']==before['room'] or transition['inventory_count_changes']:
                raise ValueError('Only movement and LOOK are supported by the synchronized Terminal prototype')
            # Reject any movement whose rules also change physically bound
            # Things or People. The player is the only allowed ownership change.
            if len(transition['ownership_changes'])!=1 or transition['ownership_changes'][0]['before']!=before['room'] or transition['ownership_changes'][0]['after']!=transition['room']:
                raise ValueError('Text movement requires additional native effects that are not yet supported')
            # The existing native engine owns credited/uncredited flags and
            # score. Other changes (doors, props, etc.) require native adapters.
            old=session.worker.request('snapshot',{})['native']['state']
            new=prepared['candidate_snapshot']['native']['state']
            if old['properties']!=new['properties'] or any(set(old['states'].get(k,[])) - {'credited','uncredited'} != set(new['states'].get(k,[])) - {'credited','uncredited'} for k in old['states'].keys()|new['states'].keys()):
                raise ValueError('Text movement has unsupported native state effects')
            from data.world_authoring import design_binding,int_vector
            layout=json.loads((authored_member(authored_root(self.project), 'layout.json')).read_text('utf-8'))
            destination=spatial_service().place_destination(layout,design_binding(self.world,self.project.name),transition['room'],int_vector=int_vector)
            self.adapter.teleport_story_player(player,destination,transition['room'])
        except BaseException:
            session.worker.request('abort',{'token':token})
            raise
        session._physical([],prepared['candidate_snapshot'],token)
        after=session.worker.request('state',{})
        session.project_state(after)
        old_place=self.active_places[player]
        self.active_places[player]=after['room']
        self.emit('place_exit',player,place=old_place)
        self.emit('place_enter',player,place=after['room'])
        self.emit_transition(player,before,after)
        entry=transition['room_entry']
        self.present_room(player,entry,announce=False)
        output=result['output'] or entry['name']
        if entry['first_visit'] and entry['description']:
            output+='\n'+entry['description']
        self.show_story_terminal(player,output)

    def bedrock_story_action(self,player,ticket,action,command=None):
        lease=self.tickets.get(player)
        if not lease or lease[0]!=ticket or lease[2]<time.monotonic() or lease[3]!='story':
            if action=='close':return
            raise ValueError('Expired Story dialog')
        self.tickets.pop(player)
        if action=='close':return
        if action=='open' and lease[1]=='story-room':self.show_story_terminal(player);return
        if action=='command' and lease[1]=='story-terminal':self.story_command(player,command);return
        raise ValueError('Story dialog action was not offered')

    def tick_room_views(self):
        # Presentation timers only; no native position/state polling.
        if self.edition!='java':return
        now=time.monotonic()
        for player,view in list(self.arcade_chat.items()):
            if now>=view['expiry'] or not self.adapter.server.chat_ready:
                self.close_arcade_chat(player)
        for player,view in list(self.dialog_views.items()):
            if view.get('story_mode')=='room' and now>=view['expiry']:
                self.close_sdk_dialog(player,'Timeout',clear=True)
        if now>=self.next_room_status:
            self.next_room_status=now+ROOM_STATUS_SECONDS
            for player,name in list(self.room_status.items()):
                self.adapter.room_status(player,name)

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
                        and not snapshot.exists()):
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
        layout = json.loads((authored_member(authored_root(self.project), 'layout.json')).read_text('utf-8'))
        origin = design_binding(self.world, self.project.name)
        place = observed_place(layout, origin, position, dimension)
        session = self.session(player)
        if place and self.active_places.get(player)!=place:self.place_enter(player,place)
        return session

    def arcade_geometry(self, key):
        from data.world_authoring import design_binding
        origin=design_binding(self.world,self.project.name)
        if origin is None:raise ValueError('Arcade has no constructed world binding')
        row=json.loads((authored_member(authored_root(self.project), 'layout.json')).read_text('utf-8'))['things'][key]
        return row,origin

    def arcade_benchmark(self, player, key, result, worker):
        """One explicit full-frame throughput sample, no timer or game command.

        Each batch has a native console receipt. No claim of client-side FPS.
        Stop on the first transport error; retain the last successfully sent image.
        """
        row,origin=self.arcade_geometry(key)
        result=dict(result);page=result['bitmap']['page'];fps=None
        started=time.perf_counter()
        for sample in range(1,7):
            frame=worker.request('arcade-frame',{'output':result['output'],'page':page,'fps':fps,'sample':sample,**self.arcade_render_options()})
            self.deliver_arcade_frame(player,key,row,origin,frame)
            fps=sample/max(time.perf_counter()-started,1e-9)
        message=f'Arcade benchmark {key}: 6 full 1024x1024 source frames; {fps:.2f} FPS (worker + encoding + native receipt)'
        if self.edition=='java':self.adapter.server.log(message)
        else:print(message,flush=True)
        result['bitmap']=worker.request('arcade-frame',{'output':result['output'],'page':page,'fps':fps,**self.arcade_render_options()})
        return result

    def arcade_render_options(self):
        # Same 1024-square source, text layout fitted to the physical map tile.
        return {'display_pixels':128} if self.edition=='bedrock' else {}

    def deliver_arcade_frame(self, player, key, row, origin, frame):
        if self.edition=='bedrock':
            self.adapter.arcade_frame(player,key,self.arcade_chat[player]['screen'],frame)
        else:self.adapter.arcade_screen(key,row,origin,frame)

    def show_arcade(self, player, key, result):
        view=self.arcade_chat.get(player)
        if view is None or view['key']!=key:raise ValueError('No active Arcade chat session')
        row,origin=self.arcade_geometry(key)
        self.deliver_arcade_frame(player,key,row,origin,result['bitmap'])
        view['result']=result
        view['expiry']=time.monotonic()+300

    def close_arcade_chat(self, player, *, restore=True):
        view=self.arcade_chat.pop(player,None)
        if view is None:return
        if self.edition=='bedrock':
            self.adapter.arcade_release(player,view['key'],view['screen'])
        else:self.adapter.arcade_chat_focus(player,False,view['key'])
        if restore and player in self.active_players:
            self.adapter.error(player,'Arcade closed. Normal chat restored.')

    def arcade_chat_input(self, player, command):
        view=self.arcade_chat.get(player)
        if view is None or player not in self.active_players:
            if self.edition=='java':self.adapter.arcade_chat_focus(player,False)
            return
        try:
            if not self.adapter.near_arcade(player,view['key']):
                self.close_arcade_chat(player,restore=False)
                self.adapter.error(player,'Arcade closed. Move closer to use it again.')
                return
            command=command.strip()
            if len(command)>180:
                self.adapter.error(player,'Arcade commands are limited to 180 characters.');return
            if command==':exit':self.close_arcade_chat(player);return
            key=view['key'];worker=self.session(player).worker
            if command==':fps':result=self.arcade_benchmark(player,key,view['result'],worker)
            elif command in (':prev',':next','<','>'):
                result=dict(view['result']); frame=result['bitmap']
                page=max(1,min(frame['pages'],frame['page']+(-1 if command in (':prev','<') else 1)))
                result['bitmap']=worker.request('arcade-frame',{'output':result['output'],'page':page,**self.arcade_render_options()})
            else:
                result=worker.request('arcade-command',{'command':command,'bitmap':True,**self.arcade_render_options()})
                self.emit('arcade_command',player,object=key,command=command)
                self.emit('arcade_output',player,object=key,output=result['output'])
                if result.get('finished'):self.emit('arcade_ended',player,object=key)
            self.show_arcade(player,key,result)
        except (OSError,ValueError,RuntimeError,KeyError,ImportError) as error:
            self.close_arcade_chat(player)
            self.adapter.error(player,error)
            raise

    def open_arcade(self, player, key, position, screen=None):
        layout=json.loads((authored_member(authored_root(self.project), 'layout.json')).read_text('utf-8'))
        if layout.get('things',{}).get(key,{}).get('object') not in ('cinter:arcade','cinterforge:arcade'):
            raise ValueError('Unknown Arcade')
        if not self.adapter.near_arcade(player,key):raise ValueError('Move closer to the Arcade')
        if player in self.arcade_chat:
            self.close_arcade_chat(player)
            if self.edition=='java':return
        if any(view['key']==key for view in self.arcade_chat.values()):
            if self.edition=='bedrock':self.adapter.arcade_release(player,key,screen)
            raise ValueError('Arcade is already in use')
        if self.edition=='bedrock' and not re.fullmatch(r'cinter_[a-f0-9]{32}',screen or ''):
            raise ValueError('Invalid native Arcade screen')
        if self.edition=='java' and not self.adapter.server.chat_ready:raise ValueError('Native Java chat hook unavailable; see server log')
        self.arcade_chat[player]={'key':key,'screen':screen,'expiry':time.monotonic()+300}
        try:
            self.join(player)
            session=self.position(player,position,'overworld')
            self.examine_arcade(player,key,session)
            self.close_sdk_dialog(player,'Replaced',clear=self.edition=='java')
            if self.edition=='java':self.adapter.server.send('dialog clear '+player)
            self.tickets.pop(player,None)
            self.show_arcade(player,key,session.worker.request('arcade-open',{'bitmap':True,**self.arcade_render_options()}))
            if self.edition=='java':self.adapter.arcade_chat_focus(player,True,key)
            self.adapter.error(player,'Open chat: type command, send. :prev / :next / :fps / :exit')
        except (OSError,ValueError,RuntimeError,KeyError,ImportError):
            self.close_arcade_chat(player);raise

    def examine_arcade(self, player, key, session):
        from lifecycle.story_sessions import catalog_rows
        before=session.worker.request('state',{})
        action=catalog_rows(self.project,'things')[key].get('examine_action','examining')
        if not before.get('finished'):
            session.transition('prepare-action',{'action':action,'args':{'noun':key}})
        self.emit('arcade_interact',player,object=key)
        self.emit_transition(player,before,session.worker.request('state',{}))

    def open(self, player, person, position, dimension):
        if not self.adapter.near_person(player, person):
            raise ValueError('Move closer to the selected character')
        self.join(player)
        self.close_arcade_chat(player,restore=False)
        self.close_sdk_dialog(player,'Replaced')
        session = self.position(player, position, dimension)
        before = session.worker.request('state',{})
        menu = session.open(person)
        after = session.worker.request('state',{})
        # The shared discovery ledger identifies first committed encounters,
        # whether or not the author awards points for this Person.
        old = {(row['category'],row['entity_id']) for row in before.get('earned_cards',[])}
        if ('people',person) not in old and any(row['category']=='people' and row['entity_id']==person for row in after.get('earned_cards',[])):
            self.emit('player_meet',player,person=person)
        self.emit_transition(player,before,after)
        self.emit('conversation_started',player,person=person)
        self.emit('character_interact',player,person=person)
        if menu['items']:self.emit('player_trade',player,person=person,phase='Started')
        if player not in self.dialog_views:self.present_npc(player,person,'talk','')

    def present_npc(self, player, person, mode, reply):
        """Optional presentation only; no author callback owns a transaction."""
        menu=self.session(player).menu
        if not menu or menu['person']!=person:raise ValueError('No active NPC menu')
        if mode not in ('talk','trade'):raise ValueError('Unknown NPC presentation')
        if self.edition=='java':
            self.emit(mode+'_dialog',player,person=person,reply=reply,menu=menu)
            if player not in self.dialog_views:
                self.show_sdk_dialog(player,'default/'+mode,{},person=person,reply=reply)
            self.dialog_views[player]['npc_mode']=mode
        else:
            self.show(player,menu,reply)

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
        if not current or current[0] != ticket or current[2] < time.monotonic() or not isinstance(current[3],list):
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

    def dispatch_npc_action(self,player,person,action,position,dimension):
        session = self.position(player, position, dimension) if position is not None else self.session(player)
        before = session.worker.request('state',{})
        kind=None; fields={}
        if action['kind']=='talk':
            kind='player_talk';fields=dict(person=person,direction='PlayerToCharacter',speaker=player,recipient=person,text=action['message'])
        elif action['kind']=='buy':
            kind='player_trade';fields=dict(person=person,phase='Selected',item=action['item'])
        menu, reply = session.dispatch(person, action, shared_data=self.data)
        after = session.worker.request('state',{})
        if kind is not None:self.emit(kind,player,**fields)
        if action['kind']=='talk':
            self.emit('player_talk',player,person=person,direction='CharacterToPlayer',speaker=person,recipient=player,text=reply)
            self.emit('character_talk',player,person=person,text=action['message'],reply=reply)
        elif action['kind']=='buy' and before.get('inventory_counts',before['inventory']) != after.get('inventory_counts',after['inventory']):
            self.emit('player_trade',player,person=person,phase='Completed',item=action['item'])
            self.emit('character_trade',player,person=person,phase='Completed',item=action['item'])
        self.emit_transition(player,before,after)
        if player not in self.dialog_views:
            self.present_npc(player,person,'talk' if action['kind']=='talk' else 'trade',reply)

    def close(self):
        for session in self.sessions.values():
            session.worker.close()
        self.sessions.clear()
        self.tickets.clear()
        self.dialog_views.clear()
        self.arcade_chat.clear()
        self.active_places.clear()
        self.room_status.clear()
        self.active_players.clear()
        self.native_names.clear()
        if self.event_worker is not None:self.event_worker.close();self.event_worker=None


def vanilla_item_binding(native):
    if isinstance(native, str) and re.fullmatch(r'minecraft:[a-z0-9_]+', native):
        return {'java':{'give_item':native,'match_item':native},'bedrock':{'item':native}}
    return None


def inventory_binding(project, key, data, *, edition=None):
    """Resolve actual native item identities from the existing pack registry."""
    from lifecycle.story_sessions import catalog_rows
    from lifecycle.minecraft_data import story_item_pack_inputs
    _, bindings = story_item_pack_inputs(project)
    if key in bindings:
        return bindings[key]
    thing = catalog_rows(project, 'things')[key]
    if thing.get('content-class') == 'graphic-novel':
        return project_purchase_binding(project, thing['seller_id'], key,
            shared_data=Path(data), edition=edition)['product_binding']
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
        # Remove only our old projected objectives; this also hides any
        # previous CinterForge sidebar without clearing unrelated objectives.
        java_npc_batch(self.server,['scoreboard objectives remove cf_story', 'scoreboard objectives add cf_story dummy',
            'scoreboard objectives add cf_npc_count dummy'])
        self.reset_scoreboard()

    def reset_scoreboard(self):
        java_npc_batch(self.server,['scoreboard objectives remove cf_hud', 'scoreboard objectives add cf_hud dummy'])

    def verified(self, condition):
        return native_module('Java/Commands.py', self.data).verified(
            self.server, condition, batch_operation=java_npc_batch)

    def near_person(self, player, person):
        if not JAVA_PLAYER.fullmatch(player) or not ID.fullmatch(person):
            return False
        return self.verified(f'execute at {player} if entity @e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=..6]')

    def near_arcade(self, player, key):
        return bool(JAVA_PLAYER.fullmatch(player) and ID.fullmatch(key) and self.verified(
            f'execute at {player} if entity @e[type=minecraft:interaction,tag=cinterforge.story_arcade.{key},distance=..6]'))

    def arcade_chat_focus(self, player, active, key=None):
        if not JAVA_PLAYER.fullmatch(player):raise ValueError('Invalid Arcade player')
        if key is not None and not ID.fullmatch(key):raise ValueError('Invalid Arcade focus identity')
        if active:
            if key is None:raise ValueError('Missing Arcade focus identity')
            epoch=self.server.chat_epoch
            if not self.server.chat_ready or not isinstance(epoch,int) or epoch<=0:raise ValueError('Native Java chat hook unavailable')
            java_npc_batch(self.server,[f'tag {player} add cinterforge.arcade_focus.{key}',f'scoreboard players set {player} cf_arcade_chat {epoch}'])
            if not self.verified(f'execute if score {player} cf_arcade_chat matches {epoch}'):
                raise RuntimeError('Arcade chat focus not established')
        else:
            java_npc_batch(self.server,[f'scoreboard players reset {player} cf_arcade_chat']+([f'tag {player} remove cinterforge.arcade_focus.{key}'] if key is not None else []))

    def arcade_screen(self, key, row, origin, frame):
        """Project the current frame onto the authored cabinet using commands only.

        Geometry derives from cinterforge.json's north screen face (3..13,
        19..27, z=3.85), item-display 180-degree model rotation and the
        construction scale/translation. The 1024 square is fitted to the
        rectangular cabinet panel. Keep each band after the player exits.
        """
        if not ID.fullmatch(key):raise ValueError('Invalid Arcade screen identity')
        facing=row.get('facing','north')
        directions={'south':(0,1,0),'north':(0,-1,180),'east':(1,0,270),'west':(-1,0,90)}
        if facing not in directions:raise ValueError('Invalid Arcade screen facing')
        dx,dz,yaw=directions[facing]
        x,y,z=[a+b for a,b in zip(row['anchor'],origin)]
        # Leave the overlay slightly in front of the recessed screen texture.
        center_x=x+.5+dx*.272;center_z=z+.5+dz*.272
        sx=(10/16*1.008)/(1024*.025);sy=(8/16*1.008)/(1026*.025)
        top=y+.5+(27-8)/16*1.008
        commands=[]
        started=time.perf_counter()
        renderer=native_module('Java/Dialogs.py',self.data)
        for i,contents in enumerate(renderer.bitmap_screen_strips(frame)):
            # Vanilla text displays anchor at the bottom of a line and add a
            # one-pixel x origin offset. Align the strips on the panel.
            py=top-(i+1)*9*.025*sy
            px=center_x-dz*.025*sx;pz=center_z+dx*.025*sx
            coords=f'{px:.8f} {py:.8f} {pz:.8f}'
            tag=f'cinterforge.arcade_screen.{key}.{i}'
            selector=f'@e[type=minecraft:text_display,tag={tag},distance=..0.02,limit=1]'
            prefix=f'execute in minecraft:overworld positioned {coords} '
            payload=json.dumps(contents,ensure_ascii=False,separators=(',',':'))
            # JSON component syntax is also accepted SNBT (no quoted booleans).
            props=(f'{{text:{payload},line_width:1030,alignment:"left",billboard:"fixed",'
                   f'Rotation:[{yaw}f,0f],shadow:0b,see_through:0b,default_background:0b,background:0,'
                   f'brightness:{{block:15,sky:15}},view_range:1f,transformation:{{translation:[0f,0f,0f],'
                   f'left_rotation:[0f,0f,0f,1f],right_rotation:[0f,0f,0f,1f],scale:[{sx:.10f}f,{sy:.10f}f,1f]}}}}')
            commands.append(prefix+f'unless entity {selector} run summon minecraft:text_display ~ ~ ~ {{Tags:["{tag}","cinterforge.arcade_screen"]}}')
            commands.append(prefix+f'run data merge entity {selector} '+props)
        if any(len(c.encode('utf-8'))>65536 for c in commands):raise ValueError('Arcade screen strip exceeds console transport limit')
        encoded=time.perf_counter()
        java_npc_batch(self.server,commands)
        finished=time.perf_counter()
        self.server.log(f'Arcade {key}: {frame["width"]}x{frame["height"]}; '
                        f'render={frame.get("render_ms",0):.2f}ms encode={(encoded-started)*1000:.2f}ms '
                        f'console={(finished-encoded)*1000:.2f}ms bytes={sum(len(c.encode("utf-8"))+1 for c in commands)} '
                        f'frame={((finished-started)*1000+frame.get("render_ms",0)):.2f}ms')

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

    def room_status(self,player,name):
        if not JAVA_PLAYER.fullmatch(player):raise ValueError('Invalid room status recipient')
        self.server.send('title '+player+' actionbar '+json.dumps({'text':name,'color':'gold'},ensure_ascii=True))

    def teleport_story_player(self,player,position,place):
        if not JAVA_PLAYER.fullmatch(player):raise ValueError('Invalid Story movement recipient')
        x,y,z=position; xyz=' '.join(str(v) for v in position)
        feet=f'{math.floor(x)} {math.floor(y)} {math.floor(z)}';head=f'{math.floor(x)} {math.floor(y)+1} {math.floor(z)}';floor=f'{math.floor(x)} {math.floor(y)-1} {math.floor(z)}'
        if not self.verified(f'execute in minecraft:overworld if block {feet} minecraft:air if block {head} minecraft:air unless block {floor} minecraft:air unless block {floor} minecraft:lava unless block {floor} minecraft:water'):
            raise RuntimeError('Story arrival anchor is obstructed or unsupported: '+place)
        java_npc_batch(self.server,[f'execute in minecraft:overworld run tp {player} {xyz}'])
        if not self.verified(f'execute in minecraft:overworld positioned {xyz} if entity @a[name={player},distance=..0.25]'):
            raise RuntimeError('Story teleport could not be verified: '+place)

    def count_is(self, player, item, expected):
        return native_module('Java/Commands.py', self.data).count_is(
            self.server, player, item, expected, batch_operation=java_npc_batch, confirm=self.verified)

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
                raise RuntimeError(f'Native inventory count not confirmed for {player}: {row!r} ({binding["match_item"]})')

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


def java_npc_batch(server, commands):
    return native_module('Java/Commands.py').batch(server, commands)


def java_event_player(server, host, event, *, position_needed=False):
    return native_module('Java/Events.py').observe_player(
        server, host.native_names, event, batch=java_npc_batch, position_needed=position_needed)


def java_dispatch_event(server,host,event):
    kind=event.get('type')
    if kind=='arcade_chat':
        host.arcade_chat_input(event['player'],event['command']);return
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
            server.send('scoreboard players reset '+player+' cf_evt_ack')
            host.leave(player)
        return
    player,position=java_event_player(server,host,event,position_needed=kind in ('npc_action','arcade_interact') or (kind=='entity_interact' and bool(event.get('person'))))
    if event.get('player_uuid') is not None and player is None:return # left before delivery
    if kind=='custom':
        host.custom(player,event.get('custom'));return
    if player is None:return
    if kind=='player_join':host.join(player);return
    if kind=='place_enter':
        host.place_enter(player,event['place'])
        if 'index' in event:
            rows,fallback,_=event_volumes(host.project,None)
            ids=[key for key,_ in rows]+([fallback] if fallback else [])
            index=event['index']
            if type(index) is int and 1<=index<=len(ids) and ids[index-1]==event['place']:
                server.send(f'execute as {player} if score @s cf_evt_place matches {index} run scoreboard players set @s cf_evt_ack {index}')
        return
    if kind=='arcade_interact':host.open_arcade(player,event['object'],position);return
    if kind=='arcade_depart':
        view=host.arcade_chat.get(player)
        if view and view['key']==event['object']:
            host.arcade_chat.pop(player,None)
            host.adapter.error(player,'Arcade closed. Normal chat restored.')
        return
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
        self.manager.console_command('scoreboard objectives remove cf_story')
        self.manager.console_command('scoreboard objectives add cf_story dummy "Story Score"')
        self.manager.console_command('scoreboard objectives setdisplay sidebar cf_story descending')

    def send(self, action, payload):
        transport = native_module('Bedrock/Transport.py', self.data)
        channel = 'cinter:npc_ui_'+action
        # Configuration and presentation must be acknowledged in order. A
        # successful PTY write does not mean BDS executed the script event.
        confirmed = action in ('config','people','volumes','arcades','ready','scoreboard','scoreboard_reset','story_teleport','story_view','arcade_frame')
        if confirmed:
            import uuid
            token = uuid.uuid4().hex
            path = self.manager._log_path()
            offset = path.stat().st_size
            payload = {**payload, '_receipt':token}
        self.manager.console_command(transport.encode_event(channel, payload, self.nonce))
        if confirmed:
            try:
                receipt = transport.wait_receipt(path, offset, 'CINTERFORGE_NPC_COMMAND_RECEIPT', self.nonce, token)
            except RuntimeError as error:
                raise RuntimeError('Bedrock Story '+action+' was not acknowledged: '+str(error)) from error
            if receipt.get('action') != channel or receipt.get('status') != 'ok':
                raise RuntimeError('Bedrock Story '+action+' rejected: '+str(receipt.get('error','invalid native receipt')))
            print('Bedrock Story acknowledged: '+action+((' '+payload['ScoreboardOperation']) if action=='scoreboard' else ''),flush=True)

    @staticmethod
    def validate_scoreboard(command):
        operation, args = command['ScoreboardOperation'], command['Arguments']
        shapes = {'Show':set(), 'Hide':set(), 'Clear':set(), 'SetTitle':{'Text'},
                  'SetLine':{'Row','Text','Value'}, 'RemoveLine':{'Row'},
                  'SetPlayerScore':{'Player','Score'}, 'RemovePlayerScore':{'Player'}}
        if not isinstance(operation,str) or operation not in shapes or not isinstance(args,dict) or set(args)!=shapes[operation]:
            raise ValueError('Invalid Bedrock scoreboard operation')
        if 'Row' in args and (type(args['Row']) is not int or not 1<=args['Row']<=15):
            raise ValueError('Invalid scoreboard row')
        for key in ('Text','Value'):
            if key in args and not (key=='Value' and args[key] is None):
                value=args[key]
                if not isinstance(value,str) or len(value)>120 or re.search(r'[\x00-\x1f\x7f]',value):
                    raise ValueError('Invalid scoreboard text')
        if 'Player' in args:
            name=args['Player']
            if not isinstance(name,str) or not name.strip() or len(name)>64 or name.startswith('@') or re.search(r'[\x00-\x1f\x7f§]',name):
                raise ValueError('Invalid scoreboard player')
        if 'Score' in args and (type(args['Score']) is not int or not -2147483648<=args['Score']<=1000000):
            raise ValueError('Invalid scoreboard score')

    def scoreboard_operation(self, command):
        self.validate_scoreboard(command)
        self.send('scoreboard',command)

    def reset_scoreboard(self):
        # Private lifecycle operation. Never clear the authoritative cf_story.
        self.send('scoreboard_reset',{})

    def near_person(self, player, person):
        # Only the native before-event/form handler supplies this observation.
        # No browser route or player scriptevent accepts these requests.
        return self.observed == (player, person)

    def near_arcade(self, player, key):
        return self.observed == (player,'arcade',key)

    def arcade_frame(self,player,key,screen,frame):
        import base64, uuid
        import struct
        if not re.fullmatch(r'cinter_[a-f0-9]{32}',screen or ''):raise ValueError('Invalid Arcade screen')
        if (frame['width'],frame['height'])!=(1024,1024):raise ValueError('Invalid Arcade source resolution')
        raw=base64.b64decode(frame['png'],validate=True)
        if (len(raw)<33 or len(raw)>4*1024*1024 or raw[:16]!=b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' or
                struct.unpack('>II',raw[16:24])!=(1024,1024)):
            raise ValueError('Invalid Arcade PNG')
        token=uuid.uuid4().hex
        io=self.manager.run_root/'.cinter/display-io'
        path=io/(token+'.arcade.png');temp=io/(token+'.arcade.tmp')
        started=time.perf_counter()
        try:
            temp.write_bytes(raw);temp.replace(path)
            size=path.stat().st_size
            self.send('arcade_frame',{'player':player,'object':key,'screen':screen,'frame':token})
            print(f'Arcade {key}: 1024x1024 source; 128x128 native tile; {size} bytes; delivery={(time.perf_counter()-started)*1000:.2f}ms',flush=True)
        finally:
            temp.unlink(missing_ok=True);path.unlink(missing_ok=True)

    def arcade_release(self,player,key,screen):
        self.send('arcade_release',{'player':player,'object':key,'screen':screen})

    def room_status(self,player,name):
        self.send('room_status',{'player':player,'name':name})

    def story_view(self,player,ticket,title,body,mode):
        if mode=='room':body+=f'\n\nAutomatically closes after {ROOM_DIALOG_SECONDS} seconds'
        view={'title':title,'body':body,'buttons':[{'label':'Play in Terminal' if mode=='room' else 'Enter command'}, {'label':'Continue in Minecraft'}]}
        if mode=='terminal':
            view['buttons'][0]['input']={'label':'Command','placeholder':'look, north, enter lobby…','maxLength':180}
        payload={'player':player,'ticket':ticket,'mode':mode,'seconds':ROOM_DIALOG_SECONDS,'view':view}
        # Do not silently truncate authored narrative or split the text into chat.
        wire='scriptevent cinter:npc_ui_story_view '+json.dumps({**payload,'nonce':self.nonce,'_receipt':'0'*32},ensure_ascii=True,separators=(',',':'))
        if len(wire.encode('utf-8'))>2048 or len(body)>1600 or len(title)>80:
            raise ValueError('Story narrative exceeds native Bedrock form transport limit')
        self.send('story_view',payload)

    def teleport_story_player(self,player,position,place):
        self.send('story_teleport',{'player':player,'position':position,'place':place})

    def inventory_rows(self, project, changes):
        rows = []
        for row in changes:
            binding = inventory_binding(project, row['entity_id'], self.data, edition='bedrock').get('bedrock')
            if not binding:
                raise ValueError('Missing native Bedrock identity: '+row['entity_id'])
            rows.append({'item':binding['item'], 'before':row['before'], 'after':row['after']})
        return rows

    def inventory(self, player, project, changes):
        import uuid
        rows = self.inventory_rows(project, changes)
        path = self.manager._log_path()
        offset = path.stat().st_size
        token = uuid.uuid4().hex
        self.send('inventory', {'player':player,'token':token,'changes':rows})
        receipt = native_module('Bedrock/Transport.py', self.data).wait_receipt(
            path, offset, 'CINTERFORGE_NPC_RECEIPT', self.nonce, token)
        if receipt.get('status') == 'ok': return
        raise RuntimeError(f'Bedrock inventory failed for {player}: {rows!r}: {receipt.get("error", "Invalid native receipt")}')

    def project_state(self, player, state):
        self.send('score', {'player':player,'score':int(state['score'])})

    def show(self, player, menu, ticket, reply):
        # Avoid exceeding the existing 2048-byte console transport. Leave all
        # item identities and price labels intact; only shorten reply display.
        reply = text(reply,800)
        while True:
            payload = {'player':player,'menu':dialog_service().bedrock_view(menu, reply=reply),'ticket':ticket}
            command = 'scriptevent cinter:npc_ui_show '+json.dumps({**payload,'nonce':self.nonce},ensure_ascii=True,separators=(',',':'))
            if len(command.encode('utf-8')) <= 2048 or not reply:
                break
            reply = reply[:len(reply)//2]
        self.send('show',payload)

    def error(self, player, message):
        self.send('error', {'player':player,'message':str(message)[:300]})


def bedrock_script_event(line, marker, nonce):
    return native_module('Bedrock/Transport.py').decode_event(line, marker, nonce)


def bedrock_poll_npcs(host, path, offset):
    """Drain native content-log notifications, never query the native world."""
    records, next_offset = native_module('Bedrock/Transport.py').read_events(
        path, offset, 'CINTERFORGE_NPC_REQUEST', host.adapter.nonce)
    for event in records:
        player = None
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
                elif event_type=='place_enter':
                    # Verify the transition evidence against the same authored
                    # construction frame. No external position polling.
                    from data.world_authoring import observed_place, design_binding
                    layout=json.loads((authored_member(authored_root(host.project), 'layout.json')).read_text('utf-8'))
                    origin=design_binding(host.world,host.project.name)
                    observed=observed_place(layout,origin,event['position'],event['dimension'])
                    if observed!=event['place']:
                        raise ValueError(f"Bedrock Place observation disagrees with authored volume: reported={event['place']} resolved={observed} origin={origin}")
                    host.place_enter(player,event['place'])
                    print(f"Bedrock Story Place accepted: player={player} place={event['place']} position={event['position']}",flush=True)
                elif event_type=='place_exit':host.place_exit(player,event['place'])
                elif event_type in ('entity_interact','block_interact','inventory_change','dimension_change'):
                    fields={k:v for k,v in event.items() if k in ('entity','block','position','dimension','item','count','slot','from','to')}
                    host.emit(event_type,player,**fields)
            elif player is not None and kind=='story_action':
                host.bedrock_story_action(player,event['ticket'],event['action'],event.get('command'))
            elif player is not None and kind in ('arcade_open','arcade_chat','arcade_close'):
                key=event['object'];screen=event['screen']
                host.adapter.observed=(player,'arcade',key)
                view=host.arcade_chat.get(player)
                if kind=='arcade_open':host.open_arcade(player,key,event['position'],screen)
                elif view and view['key']==key and view['screen']==screen:
                    if kind=='arcade_close':host.arcade_chat.pop(player,None)
                    else:host.arcade_chat_input(player,event['command'])
            elif player is not None and kind in ('open','action'):
                position,dimension=event['position'],event['dimension']
                person=event['person']
                host.adapter.observed=(player,person)
                if kind=='open':
                    host.emit('entity_interact',player,person=person)
                    host.open(player,person,position,dimension)
                else:host.dispatch(player,event['ticket'],event['action'],position,dimension)
        except (OSError,ValueError,RuntimeError,KeyError,TypeError) as error:
            import traceback
            print(f'Bedrock Story event failed: {event!r}: {error}',flush=True)
            print(traceback.format_exc(),flush=True)
            if player is not None and event.get('kind')!='story_action' and event.get('type') not in ('place_enter','place_exit'):
                try:host.adapter.error(player,error)
                except (OSError,ValueError,RuntimeError):
                    print('Bedrock error notification failed: '+traceback.format_exc(),flush=True)
        finally:host.adapter.observed=None
    return next_offset
