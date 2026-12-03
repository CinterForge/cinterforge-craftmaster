"""CraftMaster-owned provisional Story sessions over the accepted Server RuntimeEnv.

No Minecraft mutations here: this is the local authoring/Terminal contract. The
same Server engine runs in its own verified interpreter, not a copied engine.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import queue
import re
import secrets
import subprocess
import sys
import threading
import time

SCHEMA = 'cinterforge.craftmaster.story-session.v1'
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}\Z')


def regular(root, relative):
    rel = PurePosixPath(relative)
    if rel.is_absolute() or '..' in rel.parts or '\\' in relative or ':' in relative:
        raise ValueError('Unsafe Story member')
    path = root.joinpath(*rel.parts)
    if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Missing or linked Story member: ' + relative)
    return path


def read_json(root, relative):
    return json.loads(regular(root, relative).read_text('utf-8'))


def candidate(project):
    receipt = read_json(project, 'Story/candidate.json')
    if receipt.get('schema') != 'cinterforge.inform7.build-candidate.v1' or receipt.get('story_id') != project.name:
        raise ValueError('Incompatible Story candidate; run Story Build')
    if receipt.get('native_profile_supported') is not True or receipt.get('native_diagnostics'):
        raise ValueError('Unsupported Story candidate; run Story Build')
    source = regular(project, receipt['source_entry'])
    if hashlib.sha256(source.read_bytes()).hexdigest() != receipt['source_sha256']:
        raise ValueError('Story source changed; run Story Build')
    path = regular(project, 'Story/native_game.json')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != receipt['files']['native_game.json']:
        raise ValueError('Native game candidate hash mismatch; run Story Build')
    model = json.loads(data)
    if (model.get('schema') != 'cinterforge.native-game.profile.v1' or model.get('diagnostics') or
            model.get('source_sha256') != receipt['source_sha256']):
        raise ValueError('Incompatible native profile; run Story Build')
    return model


def catalog_rows(project, filename):
    relative = 'Data/' + filename + '.json'
    if not (project / relative).exists():
        return {}
    rows = read_json(project, relative)
    if not isinstance(rows, list):
        raise ValueError('Invalid ' + filename + ' catalog')
    result = {}
    for row in rows:
        key = row.get('id') if isinstance(row, dict) else None
        if not isinstance(key, str) or not ID.fullmatch(key) or key in result:
            raise ValueError('Invalid or duplicate ' + filename + ' ID: ' + str(key))
        result[key] = row
    return result


def world_currency(project):
    """Read the three authored currency properties; legacy worlds use emeralds.

    A custom currency is configuration only until physical pack/commerce bindings
    are implemented. Never substitute emeralds silently for a configured item.
    """
    world = read_json(project, 'Data/world.json') if (project/'Data/world.json').exists() else {}
    if not isinstance(world, dict):
        raise ValueError('Invalid world configuration')
    if 'currency' not in world:
        return {'name': 'Emerald', 'icon': None, 'exchange_rate': 1, 'native_item': 'minecraft:emerald'}
    c = world['currency']
    if not isinstance(c, dict) or set(c) != {'name', 'icon', 'exchange_rate'}:
        raise ValueError('Currency requires name, icon and exchange_rate')
    name, icon, rate = c['name'], c['icon'], c['exchange_rate']
    if (not isinstance(name, str) or not name.strip() or len(name) > 80 or
            not isinstance(icon, str) or not icon.lower().endswith('.png') or
            type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0):
        raise ValueError('Invalid world currency')
    image = regular(project, 'Data/' + icon)
    with image.open('rb') as stream:
        if stream.read(8) != b'\x89PNG\r\n\x1a\n':
            raise ValueError('Currency icon must be a PNG')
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


# A small shared RiveScript extension, not a separate dialogue engine. Object
# macros see a fresh read-only preview snapshot; no Python/OS/network bindings.
# Character files can invoke these same macros directly.
CONTEXT_RIVE = """! version = 2.0

// Narrow catalog questions take precedence over the Standard Brain's
// general conversational patterns. Keep broad who/where queries at normal
// priority so personal-memory rules remain available.
+ where can i buy *{weight=50}
- <call>cinter_find_merchandise <star></call>

+ who sells *{weight=50}
- <call>cinter_find_merchandise <star></call>

+ what do you sell{weight=50}
- <call>cinter_my_merchandise</call>

+ where is *
- <call>cinter_where <star></call>

+ who is *
- <call>cinter_who <star></call>
"""

CONTEXT_JS = r"""
var cinterContext = null;
function cinterNorm(value) {
    return String(value || '').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
}
function cinterNames(row) {
    return [row.id, row.name, row.minecraft_id ? row.minecraft_id.split(':').pop() : '',
            ...(Array.isArray(row.aliases) ? row.aliases : [])].map(cinterNorm);
}
function cinterMatches(rows, args) {
    const q = cinterNorm(args.join(' '));
    if (!q) return [];
    const exact = rows.filter(r => cinterNames(r).includes(q));
    return exact.length ? exact : rows.filter(r => cinterNames(r).some(n => (' '+n+' ').includes(' '+q+' ')));
}
function cinterPrice(row) {
    return row.price === null ? ' (price not configured)' : ' ('+row.price+' '+row.currency+(row.price===1?'':'s')+')';
}
bot.setSubroutine('cinter_find_merchandise', function(rs,args) {
    const rows = cinterMatches(cinterContext.merchandise,args);
    if (!rows.length) return 'I do not know a workstation that lists that item.';
    return rows.slice(0,5).map(r => r.name+cinterPrice(r)+': '+r.workstation+' in '+r.location+'.').join(' ')
        +(rows.length>5?' There are more matches; ask for a specific item.':'');
});
bot.setSubroutine('cinter_my_merchandise', function() {
    const rows = cinterContext.merchandise.filter(r => r.seller_id===cinterContext.character);
    return rows.length ? 'My workstation lists '+rows.slice(0,10).map(r=>r.name+cinterPrice(r)).join(', ')
        +(rows.length>10?' and '+(rows.length-10)+' other items.':'.') : 'My workstation has no listed merchandise.';
});
bot.setSubroutine('cinter_where', function(rs,args) {
    const rows = cinterMatches(cinterContext.entities,args);
    if (rows.length!==1) return rows.length?'Which one do you mean?':'I do not know that person, place or thing.';
    const row=rows[0];
    return row.location ? row.name+' is in '+row.location+'.' : 'I do not know the current location of '+row.name+'.';
});
bot.setSubroutine('cinter_who', function(rs,args) {
    const rows=cinterMatches(cinterContext.entities.filter(r=>r.category==='person'),args);
    if (rows.length!==1) return rows.length?'Which person do you mean?':'I do not know that person.';
    const row=rows[0];
    return row.name+(row.biography?': '+row.biography:row.description?': '+row.description:'.');
});
"""


class StorySession:
    """Runs inside the accepted RuntimeEnv; one logical game/player per session."""
    def __init__(self, project, tools):
        from cf.ifserver.engine.native_game import NativeGame
        from cf.ifserver.data.project_source import verify_inform7_candidate_source
        receipt = read_json(project, 'Story/candidate.json')
        evidence = receipt.get('compiler_world', {})
        if evidence.get('fresh_translation') is not True or evidence.get('identity_resolved') is not True:
            raise ValueError('Compiler-resolved Story evidence required; run Story Build')
        verify_inform7_candidate_source(project, receipt)
        self.project, self.tools = project, tools
        self.model = candidate(project)
        self.game = NativeGame(self.model, provisional=True)
        self.bots = {}
        # Stable semantic IDs only; no compiler-object-number joins.
        self.people = catalog_rows(project, 'people')
        self.things = catalog_rows(project, 'things')
        self.places = catalog_rows(project, 'places')
        self.entities = self.model['entities']
        self.currency = world_currency(project)
        self.merchandise = merchandise_catalog(self.people, self.things, self.places, self.currency)
        self.scripts = {}
        for key, entity in self.entities.items():
            if entity['category'] == 'person' and key != self.model['player'] and ID.fullmatch(key):
                relative = 'Data/Dialogue/' + key + '.rive'
                if (project / relative).exists():
                    self.scripts[key] = regular(project, relative).read_text('utf-8-sig')

    def label(self, key):
        return self.entities.get(key, {}).get('name', key or 'unknown')

    def context(self, key):
        state = self.game.state
        rows = []
        for eid, entity in self.entities.items():
            props = state['properties'].get(eid, {})
            person = self.people.get(eid, {})
            parent = state['parents'].get(eid)
            rows.append({'id': eid, 'name': self.label(eid), 'category': entity['category'],
                         'description': props.get('description', person.get('description', '')),
                         'biography': person.get('biography-text', props.get('biography-text', '')),
                         'location': self.label(parent) if parent else None,
                         'properties': {**person, **props}, 'state': state['states'].get(eid, [])})
        return {'character': key, 'entities': rows, 'merchandise': self.merchandise,
                'currency': self.currency, 'state': self.game.snapshot(),
                'scope': 'owner-preview'}

    def view(self):
        return {'schema': SCHEMA, 'story': self.project.name, 'provisional': True,
                'minecraft_bound': False, 'persistent': False,
                'room': self.game.room, 'state': self.game.snapshot(),
                'currency': self.currency,
                'people': [{'id': k, 'name': e['name']} for k, e in self.entities.items()
                           if e.get('category') == 'person' and k != self.model['player']]}

    def talk(self, key, message):
        from cf.ifserver.engine.conversation import Conversation
        if (not isinstance(key, str) or not ID.fullmatch(key) or key == self.model['player'] or
                self.entities.get(key, {}).get('category') != 'person'):
            raise ValueError('Select a stable Person ID')
        if not isinstance(message, str) or not message.strip() or len(message) > 4096:
            raise ValueError('Invalid dialogue message')
        if key not in self.bots:
            entity = self.entities[key]
            person = {**entity.get('compiler', {}).get('properties', {}), **self.people.get(key, {})}
            person.setdefault('name', entity['name'])
            person.setdefault('fullname', person['name'])
            person.setdefault('job', person.get('profession-name', 'unknown'))
            person.setdefault('location', self.entities.get(self.game.state['parents'].get(key), {}).get('name', 'unknown'))
            # Do not present Standard Brain's example identity/preferences as
            # historical facts when a character has no authored value.
            for field in ('age','birthday','sex','city','eyes','hair','hairlen','color','band','book','author','website'):
                if person.get(field) in (None, ''):
                    person[field] = 'unknown'
            bot = Conversation(self.tools / 'Dialogue', person)
            try:
                bot.ctx.eval(CONTEXT_JS, timeout_sec=5)
                if bot.ctx.eval('bot.stream('+json.dumps(CONTEXT_RIVE)+')', timeout_sec=5) is False:
                    raise RuntimeError('Invalid shared CraftMaster dialogue')
                if key in self.scripts:
                    text = self.scripts[key]
                    if bot.ctx.eval('bot.stream('+json.dumps(text)+')', timeout_sec=10) is False:
                        raise RuntimeError('Invalid character dialogue')
                bot.ctx.eval('bot.setVariable("master","cinterforge-runtime");bot.sortReplies()', timeout_sec=30)
            except BaseException:
                bot.close()
                raise
            self.bots[key] = bot
        bot = self.bots[key]
        # Owner-only preview gets logical state, not the Minecraft live state.
        # Serialize data as data, never concatenate it into executable source.
        state = self.game.state
        fields = {'game_player_location': self.label(self.game.room),
                  'game_character_location': self.label(state['parents'].get(key)),
                  'game_score': str(state['score']),
                  'game_scenes': json.dumps(state['scenes'], ensure_ascii=False),
                  'game_state': json.dumps(state, ensure_ascii=False)}
        bot.ctx.eval('void(cinterContext='+json.dumps(self.context(key),ensure_ascii=True)+')', timeout_sec=5)
        bot.ctx.eval('bot.setVariable("location",'+json.dumps(fields['game_character_location'])+')', timeout_sec=5)
        bot.set_user_vars('preview', fields)
        return {'reply': bot.reply('preview', message), 'character': key, **self.view()}

    def request(self, action, payload):
        if action == 'state':
            return self.view()
        if action == 'catalog':
            return {'schema': SCHEMA, 'story': self.project.name, 'currency': self.currency,
                    'merchandise': self.merchandise, 'live_stock': False, 'provisional': True}
        if action == 'talk':
            return self.talk(payload.get('character'), payload.get('message'))
        if action == 'command':
            command = payload.get('command')
            if not isinstance(command, str) or not command.strip() or len(command) > 4096:
                raise ValueError('Invalid game command')
            result = self.execute(self.game.command, command)
        elif action == 'action':
            name, args = payload.get('action'), payload.get('args', {})
            if not isinstance(name, str) or not isinstance(args, dict) or any(
                    k not in ('noun', 'second', 'direction') or not isinstance(v, str) for k, v in args.items()):
                raise ValueError('Invalid native action')
            result = self.execute(self.game.act, name, **args)
        else:
            raise ValueError('Unknown Story session operation')
        return {'result': result, **self.view()}

    def execute(self, fn, *args, **kwargs):
        before = self.game.snapshot()
        try:
            return fn(*args, **kwargs)
        except Exception:
            self.game.restore(before)
            raise

    def close(self):
        for bot in self.bots.values():
            bot.close()
        self.bots.clear()


def worker(bundle, project):
    sys.path.insert(0, str(bundle/'CinterForgeServer'))
    # Reserve stdout for the line protocol, including when upstream logs.
    output = sys.stdout
    sys.stdout = sys.stderr
    try:
        session = StorySession(project, bundle/'Tools')
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, ImportError) as exc:
        print(json.dumps({'error': str(exc)}), file=output, flush=True)
        return
    try:
        print(json.dumps({'ok': session.view()}), file=output, flush=True)
        for line in sys.stdin:
            try:
                req = json.loads(line)
                result = {'ok': session.request(req['action'], req['payload'])}
            except (ValueError, KeyError, TypeError, RuntimeError, OSError, ImportError) as exc:
                result = {'error': str(exc)}
            print(json.dumps(result, ensure_ascii=True), file=output, flush=True)
    finally:
        session.close()


class Child:
    def __init__(self, python, project, scratch):
        bundle = (python.parent if python.name == 'python.exe' else python.parent.parent) / 'iftoolchain'
        env = {k:v for k,v in os.environ.items() if not k.startswith(('PYTHON','DYLD_','LD_')) and k != 'VIRTUAL_ENV'}
        env.update(TMPDIR=str(scratch), TMP=str(scratch), TEMP=str(scratch), XDG_CACHE_HOME=str(scratch))
        self.log_path = scratch/'session.log'
        self.log = self.log_path.open('ab')
        try:
            self.proc = subprocess.Popen([str(python), '-B', '-I', str(Path(__file__).resolve()),
                                          '--worker', str(bundle), str(project)], cwd=scratch, env=env,
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
                                         encoding='utf-8', text=True, bufsize=1)
        except BaseException:
            self.log.close()
            raise
        self.lines = queue.Queue()
        self.last = time.monotonic()
        def read():
            for line in self.proc.stdout:
                self.lines.put(line)
            self.lines.put(None)
        threading.Thread(target=read, daemon=True).start()

    def receive(self):
        try:
            line = self.lines.get(timeout=120)
            if line is None:
                raise RuntimeError('Story worker exited; see ' + str(self.log_path))
            result = json.loads(line)
        except (queue.Empty, ValueError) as exc:
            self.close()
            raise RuntimeError('Story worker failed or timed out; see ' + str(self.log_path)) from exc
        if 'error' in result:
            raise ValueError(result['error'])
        self.last = time.monotonic()
        return result['ok']

    def request(self, action, payload):
        self.proc.stdin.write(json.dumps({'action': action, 'payload': payload})+'\n')
        self.proc.stdin.flush()
        return self.receive()

    def close(self):
        if self.proc.stdin and not self.proc.stdin.closed:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill(); self.proc.wait()
        if self.proc.stdout and not self.proc.stdout.closed:
            self.proc.stdout.close()
        self.log.close()


class Sessions:
    """Bounded local development sessions owned by CraftMaster management."""
    def __init__(self, projects, scratch, runtime):
        self.projects, self.scratch, self.runtime = projects, scratch, runtime
        self.sessions = {}

    def action(self, operation, payload):
        for token, child in list(self.sessions.items()):
            if child.proc.poll() is not None or time.monotonic()-child.last > 1800:
                self.sessions.pop(token).close()
        if operation == 'list':
            rows = []
            for project in sorted(self.projects.glob('STORY-*')):
                if not project.is_dir() or project.is_symlink():
                    continue
                if not (project/'Story/candidate.json').is_file():
                    continue
                try:
                    candidate(project)
                    rows.append({'id': project.name, 'available': True})
                except (ValueError, OSError, KeyError, TypeError) as exc:
                    rows.append({'id': project.name, 'available': False, 'error': str(exc)})
            return {'schema': SCHEMA, 'stories': rows, 'provisional': True}
        if operation == 'open':
            if payload.get('provisional') is not True:
                raise ValueError('Explicit provisional Story session required')
            story = payload.get('story')
            if not isinstance(story, str) or not ID.fullmatch(story) or not story.startswith('STORY-'):
                raise ValueError('Invalid Story ID')
            project = self.projects/story
            candidate(project)
            if len(self.sessions) >= 8:
                raise RuntimeError('Close an existing Story session first')
            token = secrets.token_hex(24)
            scratch = self.scratch/token
            scratch.mkdir(parents=True, exist_ok=False)
            child = Child(self.runtime(), project, scratch)
            try:
                view = child.receive()
            except BaseException:
                child.close(); raise
            self.sessions[token] = child
            return {'session': token, **view}
        token = payload.get('session')
        if not isinstance(token, str) or token not in self.sessions:
            raise ValueError('Unknown Story session')
        if operation == 'close':
            self.sessions.pop(token).close()
            return {'closed': True}
        if operation not in ('state', 'catalog', 'command', 'action', 'talk'):
            raise ValueError('Unknown Story session operation')
        child = self.sessions[token]
        try:
            return child.request(operation, payload)
        except (BrokenPipeError, OSError, RuntimeError):
            self.sessions.pop(token, None)
            child.close()
            raise

    def close(self):
        for child in self.sessions.values():
            child.close()
        self.sessions.clear()


def smoke(sessions):
    """Real owner RuntimeEnv subprocesses, not a fake conversation or game."""
    for story, room, next_room, character in (
            ('STORY-CraftMaster-University', 'front-gate', 'moat-bridge', 'alan-turing'),
            ('STORY-Dracula', 'harkers-room', 'guest-corridor', 'dracula')):
        opened = sessions.action('open', {'story': story, 'provisional': True})
        token = opened['session']
        try:
            if opened['room'] != room or opened['minecraft_bound']:
                raise RuntimeError('Unexpected Story preview startup: ' + story)
            result = sessions.action('command', {'session': token, 'command': 'north'})
            if result['room'] != next_room:
                raise RuntimeError('Native Story movement failed: ' + story)
            answer = sessions.action('talk', {'session': token, 'character': character,
                                              'message': 'My name is Ada'})
            if 'ada' not in answer['reply'].casefold():
                raise RuntimeError('Standard Brain dialogue failed: ' + story)
            recall = sessions.action('talk', {'session': token, 'character': character,
                                              'message': 'What is my name?'})
            if 'ada' not in recall['reply'].casefold():
                raise RuntimeError('Conversation memory failed: ' + story)
            if story == 'STORY-CraftMaster-University':
                catalog = sessions.action('catalog', {'session': token})
                row = next((r for r in catalog['merchandise'] if r['name'] == 'Redstone Dust'), None)
                if not row or row['seller_id'] == character:
                    raise RuntimeError('CraftU cross-department catalog unavailable')
                for question in ('Where can I buy redstone dust?', 'Who sells redstone dust?'):
                    referral = sessions.action('talk', {'session': token, 'character': character,
                                                        'message': question})
                    if row['workstation'].casefold() not in referral['reply'].casefold():
                        raise RuntimeError('RiveScript merchandise referral failed for '
                                           + repr(question) + ': ' + referral['reply'])
                own = sessions.action('talk', {'session': token, 'character': character,
                                               'message': 'What do you sell?'})
                own_rows = [r for r in catalog['merchandise'] if r['seller_id'] == character]
                if not own_rows or own_rows[0]['name'].casefold() not in own['reply'].casefold():
                    raise RuntimeError('RiveScript own workstation listing failed: ' + own['reply'])
                recall = sessions.action('talk', {'session': token, 'character': character,
                                                  'message': 'What is my name?'})
                if 'ada' not in recall['reply'].casefold():
                    raise RuntimeError('Conversation memory lost after merchandise lookup: ' + recall['reply'])
            if sessions.action('state', {'session': token})['state'] != result['state']:
                raise RuntimeError('Read-only conversation changed authoritative game state')
            print('CraftMaster Story preview PASS: '+story+'; native action and Standard Brain conversation', flush=True)
        finally:
            sessions.action('close', {'session': token})


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != '--worker':
        raise SystemExit('Internal Story worker only')
    worker(Path(sys.argv[2]), Path(sys.argv[3]))
