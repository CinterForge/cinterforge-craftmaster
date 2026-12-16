"""CraftMaster-owned provisional Story sessions over the accepted Server RuntimeEnv.

No Minecraft mutations here: this is the local authoring/Terminal contract. The
same Server engine runs in its own verified interpreter, not a copied engine.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from functools import lru_cache
from types import ModuleType

try:
    from data.story_paths import authored_root, authored_member, project_member, organized_source, semantic_directory
except ImportError:
    from story_paths import authored_root, authored_member, project_member, organized_source, semantic_directory

SCHEMA = 'cinterforge.craftmaster.story-session.v1'
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}\Z')


def regular(root, relative):
    rel = PurePosixPath(relative)
    if rel.is_absolute() or '..' in rel.parts or '\\' in relative or ':' in relative or any(ord(c) < 32 or ord(c) == 127 for c in relative):
        raise ValueError('Unsafe Story member')
    path = root.joinpath(*rel.parts)
    if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Missing or linked Story member: ' + relative)
    return path


def read_json(root, relative):
    return json.loads(regular(root, relative).read_text('utf-8'))


def semantic_member(project, name):
    folder = semantic_directory(project)
    if not organized_source(project / 'Source') and not (folder / 'candidate.json').is_file():
        folder = project / 'Story'
    return (folder / name).relative_to(project).as_posix()


def candidate(project):
    receipt = read_json(project, semantic_member(project, 'candidate.json'))
    if receipt.get('schema') != 'cinterforge.inform7.build-candidate.v1' or receipt.get('story_id') != project.name:
        raise ValueError('Incompatible Story candidate; run Story Build')
    if (receipt.get('native_profile_supported') is not True or receipt.get('native_diagnostics')
            or (receipt.get('compiler_world') or {}).get('identity_resolved') is False):
        raise ValueError('Unsupported Story candidate; run Story Build')
    source = regular(project, receipt['source_entry'])
    if hashlib.sha256(source.read_bytes()).hexdigest() != receipt['source_sha256']:
        raise ValueError('Story source changed; run Story Build')
    path = regular(project, semantic_member(project, 'native_game.json'))
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != receipt['files']['native_game.json']:
        raise ValueError('Native game candidate hash mismatch; run Story Build')
    model = json.loads(data)
    if (model.get('schema') != 'cinterforge.native-game.profile.v1' or model.get('diagnostics') or
            model.get('source_sha256') != receipt['source_sha256']):
        raise ValueError('Incompatible native profile; run Story Build')
    return model


def compiled_story_sources(project):
    """Return the verified members of an existing Server Build product.

    CraftMaster only packages this closure; it never compiles Inform or
    inserts generated files into an editable project seed. The Server's
    StoryProduct performs the complete source/semantic verification when
    the runtime opens the product.
    """
    candidate(project)  # rejects missing/stale source and unsupported profiles
    receipt_path = regular(project, semantic_member(project, 'candidate.json'))
    receipt = json.loads(receipt_path.read_text('utf-8'))
    if receipt.get('compiler_world', {}).get('fresh_translation') is not True or receipt['compiler_world'].get('identity_resolved') is not True:
        raise ValueError('Compiler-resolved Story evidence required; run Story Build')
    files = receipt['files']
    required = {'native_game.json', 'semantic.json', 'reference.ulx',
                'reconciliation.json', 'website.html', 'website.css'}
    if not required <= files.keys():
        raise ValueError('Incomplete compiled Story product')
    result = {'candidate.json': receipt_path}
    for name, expected in files.items():
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9]+', name) or not re.fullmatch(r'[a-f0-9]{64}', str(expected)):
            raise ValueError('Invalid compiled Story member')
        path = regular(project, semantic_member(project, name))
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('Compiled Story member hash mismatch: ' + name)
        result[name] = path
    return result


# Native event names accepted at the trust boundary. SDK JS owns handler routing.
STORY_EVENTS = frozenset({
    'arcade_interact', 'arcade_command', 'arcade_output', 'arcade_ended',
    'card_awarded',
    'character_approach',
    'character_depart',
    'character_idle',
    'character_interact',
    'character_move_completed',
    'character_spawn',
    'character_talk',
    'character_tick',
    'character_trade',
    'conversation_started',
    'talk_dialog',
    'trade_dialog',
    'custom',
    'dialog_action',
    'dialog_cancel',
    'dialog_close',
    'dialog_open',
    'dialog_submit',
    'inventory_change',
    'place_enter',
    'place_exit',
    'player_join',
    'player_leave',
    'player_meet',
    'player_talk',
    'player_trade',
    'score_changed',
    'scoreboard_refresh',
    'server_started',
    'server_stopping',
    'story_completed',
})

def sdk_sources(project):
    """Author scripts only: website, generated output and native packs are not V8 input."""
    project = Path(project)
    scripts = authored_member(project / 'Source', 'JavaScript')
    if any(p.is_symlink() for p in (scripts, scripts.parent)):
        raise ValueError('Linked Story JavaScript folder')
    paths = list(scripts.rglob('*.js')) if scripts.is_dir() else []
    data = project / 'Data'
    legacy = list(data.glob('*.js')) + list((data / 'Scripts').rglob('*.js'))
    if any(not any(part.startswith('.') or part == '__MACOSX' for part in p.relative_to(project).parts) for p in legacy):
        raise ValueError('Story JavaScript has moved to ' + str(scripts.relative_to(project)) + '; open the editable Story in Code to migrate it')
    # Entity-local behavior is explicit metadata, never a recursive scan of
    # resource folders (which may contain native or Website JavaScript).
    root = authored_root(project)
    source_prefix = root.relative_to(project).as_posix() + '/'
    for group, folder in (('people', 'People'), ('places', 'Places'), ('things', 'Things')):
        catalog = project_member(project, group + '.json')
        if not (project/catalog).is_file():
            continue
        rows = read_json(project, catalog)
        if not isinstance(rows, list):
            continue  # Existing legacy record collections do not declare entity scripts.
        portable = [row for row in rows if isinstance(row, dict) and 'entity' in row]
        for row in resolve_portable_catalog(project, catalog, portable):
            relative = row.get('javascript')
            if relative is not None:
                prefix = authored_member(root, folder + '/' + row['id']).relative_to(root).as_posix() + '/'
                if not relative.startswith(prefix) or not relative.endswith('.js'):
                    raise ValueError('Invalid entity JavaScript binding: ' + str(relative))
                paths.append(regular(project, source_prefix + relative))
    result = {}
    for path in sorted(set(paths)):
        relative = path.relative_to(project).as_posix()
        if any(part.startswith('.') or part == '__MACOSX' for part in Path(relative).parts):
            continue
        source = regular(project, relative)
        if source.stat().st_size > 256 * 1024:
            raise ValueError('SDK source too large: ' + relative)
        result[relative] = source.read_text('utf-8-sig')
    if len(result) > 256 or sum(len(v.encode('utf-8')) for v in result.values()) > 2 * 1024 * 1024:
        raise ValueError('SDK source closure exceeds runtime limits')
    return result


def sdk_revision(sources):
    return hashlib.sha256(json.dumps(sources, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def shared_sdk_root(project=None, *, data=None):
    """Resolve the owner SDK only; an editable Story cannot shadow shared code."""
    from lifecycle import runtime_api
    local = Path(__file__).absolute().parent
    if data is None:
        data = runtime_api.installed_data
    if data is not None:
        root = Path(data)/'Projects/RuntimeSDK'
    elif local.name == 'lifecycle' and (local.parent/'Cinter').is_file():
        builds = Path(os.environ.get('CINTER_BUILDS_ROOT') or local.parent.parent/'Builds')
        root = builds/'Applications/CinterForgeCraftMaster/RuntimeSDK/Stage/RuntimeSDK'
    else:
        # Installed controller modules live either in data/ or data/lifecycle/.
        root = (local.parent if local.name == 'lifecycle' else local)/'Projects/RuntimeSDK'
    if not root.is_dir() or any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError('Missing or unsafe owner RuntimeSDK: '+str(root)+'; Build and Stage the owner')
    return root


@lru_cache(maxsize=8)
def _python_sdk_module(source, content):
    module = ModuleType(Path(source).stem)
    module.__file__ = source
    exec(compile(content, source, 'exec'), module.__dict__)
    return module


def load_python_sdk(name, data=None):
    """Load verified owner SDK code, never executable Python from Projects.

    The configured shared Assets root or packaged runtime is operator-owned.
    Keep this lazy so missing optional SDK services cannot prevent server start.
    """
    members = {'CinterForgeStoryData': 'Python/Services/CinterForgeStoryData.py',
               'CinterForgeDialogs': 'Python/Services/CinterForgeDialogs.py',
               'CinterForgeStoryEvents': 'Python/Services/CinterForgeStoryEvents.py',
               'CinterForgeSpatialEvents': 'Python/Services/CinterForgeSpatialEvents.py'}
    relative = members[name]
    root = shared_sdk_root(data=data)
    manifest = read_json(root, 'Manifest.json')
    source = regular(root, relative)
    content = source.read_bytes()
    if (not isinstance(manifest, dict) or manifest.get('schema') != 'cinterforge.runtime-sdk.v1'
            or not isinstance(manifest.get('files'), dict) or manifest['files'].get(relative) != hashlib.sha256(content).hexdigest()):
        raise ValueError('Python SDK manifest mismatch; synchronize SDK: '+relative)
    return _python_sdk_module(str(source), content)


def shared_sdk_sources(project):
    root = shared_sdk_root(project)
    manifest = read_json(root, 'Manifest.json')
    if manifest.get('schema') != 'cinterforge.runtime-sdk.v1':
        raise ValueError('Unsupported RuntimeSDK manifest')
    result = {}
    for relative in manifest['load_order']:
        if 'RuntimeSDK/'+relative in result or not relative.endswith('.js') or relative not in manifest['files']:
            raise ValueError('Invalid RuntimeSDK load order')
        path = regular(root, relative)
        if path.stat().st_size > 256 * 1024:
            raise ValueError('RuntimeSDK source too large: '+relative)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != manifest['files'][relative]:
            raise ValueError('RuntimeSDK release member changed; synchronize SDK: '+relative)
        result['RuntimeSDK/'+relative] = data.decode('utf-8-sig')
    if len(result) > 256 or sum(len(v.encode('utf-8')) for v in result.values()) > 2 * 1024 * 1024:
        raise ValueError('RuntimeSDK source closure exceeds runtime limits')
    return result


def sdk_bootstrap(project):
    """Real shared SDK source for host and source-level tests."""
    return '\n'.join(shared_sdk_sources(project).values())


def StoryEventWorker(project):
    """Connect the portable SDK worker to the trusted owner's inputs."""
    service = load_python_sdk('CinterForgeStoryEvents')
    return service.StoryEventWorker(
        project, sources=lambda root: {**shared_sdk_sources(root), **sdk_sources(root)},
        revision=sdk_revision, dialogs=load_python_sdk('CinterForgeDialogs'),
        regular=regular, allowed_events=STORY_EVENTS,
        dialog_folder=authored_member(project / 'Source', 'Dialogs'))


def arcade_bitmap(output, *, page=None, mode="if", resolution=None, fps=None, sample=None, display_pixels=None):
    """Rasterize the current Arcade transcript in the existing RuntimeEnv.

    A fixed, monospaced 40-column, 12-row Terminal-colored viewport. This is
    a server-generated bitmap of the session output, not a browser screenshot.
    The full transcript remains with the interpreter. No host font lookup.
    """
    import base64
    import textwrap
    from PIL import Image, ImageDraw, ImageFont
    started = time.perf_counter()
    font = ImageFont.load_default_imagefont()
    columns, rows, cell_width, cell_height = 40, 12, 6, 11
    width, height = columns*cell_width+4, 135
    if resolution is not None:
        if resolution!=1024:raise ValueError('Unsupported Arcade experiment resolution')
        # Rasterize text at full source resolution using the existing embedded
        # bitmap font at 3x scale, with a larger 56-column/30-row viewport.
        columns,rows,cell_width,cell_height=56,30,18,33
        width=height=1024
        if display_pixels is not None:
            if display_pixels!=128:raise ValueError('Unsupported native Arcade layout')
            columns,rows,cell_width,cell_height=20,10,6,11
            width=height=128
    # Pillow's embedded bitmap font is Latin-1. Preserve common punctuation
    # explicitly and visibly substitute unsupported characters in the image.
    output = str(output).translate(str.maketrans({'—':'-','–':'-','’':"'",'“':'"','”':'"','…':'...'}))
    output = output.encode('latin-1','replace').decode('latin-1')
    lines = []
    for line in output.expandtabs(4).split('\n'):
        lines.extend(textwrap.wrap(line,columns,replace_whitespace=False,drop_whitespace=False) or [''])
    pages = max(1,(len(lines)+rows-1)//rows)
    if page is None:page = 1 if mode=='menu' else pages
    if type(page) is not int or not 1<=page<=pages:
        raise ValueError('Invalid Arcade screen page')
    # New game output shows the most recent page. A catalog opens at the top.
    # Earlier and later screens are accessible without submitting a command.
    lines = lines[(page-1)*rows:page*rows]
    bitmap = Image.new('1',(width,height),0)
    draw = ImageDraw.Draw(bitmap)
    for y,line in enumerate(lines):
        if resolution is None or display_pixels is not None:
            draw.text((2,1+y*cell_height),line,font=font,fill=1)
        else:
            strip=Image.new('1',(columns*6,11),0)
            ImageDraw.Draw(strip).text((0,0),line,font=font,fill=1)
            bitmap.paste(strip.resize((columns*cell_width,cell_height),Image.Resampling.NEAREST),(4,4+y*cell_height))
    if resolution is not None:
        # Tiny diagnostic in the upper right. Reserve a dark background so
        # even a full-width first line cannot obscure it.
        label='-- FPS' if fps is None else f'{fps:.1f} FPS'
        if sample is not None:label+=f' {sample:02d}'
        if display_pixels is not None:
            # Reserve the bottom line for the diagnostic on the tiny tile.
            draw.text((max(0,width-2-6*len(label)),116),label,font=font,fill=1)
            bitmap=bitmap.resize((1024,1024),Image.Resampling.NEAREST);width=height=1024
        else:
            draw.rectangle((width-100,0,width-1,12),fill=0)
            draw.text((width-4-6*len(label),1),label,font=font,fill=1)
    pixels = bitmap.convert('L').point([0]+[1]*255).tobytes()
    result={'width':width,'height':height,'palette':['#001400','#66ff66'],
            'pixels':base64.b64encode(pixels).decode('ascii'),'page':page,'pages':pages}
    if display_pixels is not None:
        # PNG encoding belongs to the Story worker, where Pillow is already
        # supplied by RuntimeEnv. The management controller is stdlib-only.
        from io import BytesIO
        image=Image.frombytes('P',(width,height),pixels)
        image.putpalette([0,20,0,102,255,102]+[0]*762)
        out=BytesIO();image.save(out,format='PNG')
        result['png']=base64.b64encode(out.getvalue()).decode('ascii')
    result['render_ms']=round((time.perf_counter()-started)*1000,3)
    return result


class LiveStoryWorker:
    """Private host protocol for the Server-owned live transaction engine.

    Unlike owner-preview, all state transitions are explicit preparations.
    Only the native host can commit after verifying Minecraft side effects.
    Snapshots are for host-owned durable persistence, not browser input.
    """
    def __init__(self, project, tools, product_dir, identity, player_id, session_id, *, pinned=False):
        from cf.ifserver.engine.story_session import StoryProduct, StorySession
        product = StoryProduct(product_dir, identity=identity, project=None if pinned else project)
        self.arcade = None
        self.arcade_tools = tools
        self.arcade_state = Path.cwd().parent/'Arcade'/player_id
        self.session = StorySession(product, player_id=player_id, session_id=session_id,
                                    provisional=True, dialogue_runtime=tools / 'Dialogue',
                                    dialogue_project=project)

    def view(self):
        return self.session.view()

    def request(self, action, payload):
        session = self.session
        if action == 'state':
            return session.view()
        if action == 'snapshot':
            return session.snapshot()
        if action == 'restore':
            snapshot = payload['snapshot']
            previous = None
            if (snapshot['native']['model'] != session.game.identity
                    and payload.get('previous_product')):
                from cf.ifserver.engine.story_session import StoryProduct
                previous = StoryProduct(Path(payload['previous_product']),
                                        identity=snapshot['candidate'])
            return session.restore(snapshot, previous_product=previous)
        if action in ('arcade-open','arcade-command'):
            if self.arcade is None:
                from cf.runtime.if_runtime import GamesOnlySession
                self.arcade = GamesOnlySession(self.arcade_tools, session.product, self.arcade_state)
            result = self.arcade.open() if action=='arcade-open' else self.arcade.submit(payload['command'])
            if payload.get('bitmap') is True:
                result = {**result,'bitmap':arcade_bitmap(result['output'],mode=result['mode'],resolution=1024,display_pixels=payload.get('display_pixels'))}
            return result
        if action == 'arcade-frame':
            return arcade_bitmap(payload['output'],page=payload['page'],resolution=1024,
                                fps=payload.get('fps'),sample=payload.get('sample'),display_pixels=payload.get('display_pixels'))
        if action == 'room-presentation':
            return session.room_presentation()
        if action == 'prepare-room-visit':
            return session.prepare_room_visit()
        if action == 'prepare-command':
            return session.prepare_command(payload['command'])
        if action == 'prepare-place':
            return session.prepare_place_entry(payload['place'])
        if action == 'prepare-action':
            return session.prepare_action(payload['action'], **payload.get('args', {}))
        if action == 'commit':
            return session.commit_action(payload['token'])
        if action == 'abort':
            return session.abort_action(payload['token'])
        if action == 'talk':
            return session.talk(payload['character'], payload['message'])
        raise ValueError('Unknown private live Story operation')

    def close(self):
        if getattr(self,'arcade',None) is not None:self.arcade.close()
        self.session.close()


def resolve_portable_catalog(project, relative, rows):
    if not isinstance(rows, list) or not any(isinstance(row, dict) and 'entity' in row for row in rows):
        return rows
    try:
        from lifecycle.runtime_api import native_module
    except ModuleNotFoundError:
        from runtime_api import native_module
    resolver = native_module('Common/InteractiveFiction/StoryEntities.py')
    return resolver.resolve_catalog(authored_root(project), Path(relative).stem, rows)


def catalog_rows(project, filename):
    def read_catalog(root, relative):
        return resolve_portable_catalog(root, relative, read_json(root, relative))
    return load_python_sdk('CinterForgeStoryData').catalog_rows(
        project, filename, read_json=read_catalog, id_pattern=ID,
        project_member=project_member)


def world_currency(project):
    return load_python_sdk('CinterForgeStoryData').world_currency(
        project, read_json=read_json, regular=regular,
        project_member=project_member, authored_root=authored_root)


def merchandise_catalog(people, things, places, currency):
    return load_python_sdk('CinterForgeStoryData').merchandise_catalog(
        people, things, places, currency)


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


def character_script(project, person, key):
    return load_python_sdk('CinterForgeStoryData').character_script(
        project, person, key, regular=regular, id_pattern=ID,
        project_member=project_member, authored_root=authored_root)


class StorySession:
    """Runs inside the accepted RuntimeEnv; one logical game/player per session."""
    def __init__(self, project, tools):
        from cf.ifserver.engine.native_game import NativeGame
        from cf.ifserver.data.project_source import verify_inform7_candidate_source
        receipt = read_json(project, semantic_member(project, 'candidate.json'))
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
                text = character_script(project, self.people.get(key, {}), key)
                if text is not None:
                    self.scripts[key] = text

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


def worker(bundle, project, live=None):
    # The installed worker is invoked with -I; explicitly expose only its
    # sibling trusted CraftMaster package, never the authored project.
    local=Path(__file__).resolve().parent
    sys.path.insert(0,str(local.parent if local.name=='lifecycle' else local))
    sys.path.insert(0, str(bundle/'CinterForgeServer'))
    # Reserve stdout for the line protocol, including when upstream logs.
    output = sys.stdout
    sys.stdout = sys.stderr
    try:
        if live and live.get('events_only') is True and live.get('verify_product'):
            from cf.ifserver.engine.story_session import StoryProduct
            StoryProduct(Path(live['verify_product']), identity=live['identity'], project=project)
        session = (StoryEventWorker(project) if live and live.get('events_only') is True else
                   LiveStoryWorker(project, bundle/'Tools', Path(live['product']),
                                   live['identity'], live['player_id'], live['session_id'], pinned=live.get('pinned') is True)
                   if live is not None else StorySession(project, bundle/'Tools'))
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
    def __init__(self, python, project, scratch, *, live=None):
        bundle = (python.parent if python.name == 'python.exe' else python.parent.parent) / 'iftoolchain'
        env = {k:v for k,v in os.environ.items() if not k.startswith(('PYTHON','DYLD_','LD_')) and k != 'VIRTUAL_ENV'}
        env.update(TMPDIR=str(scratch), TMP=str(scratch), TEMP=str(scratch), XDG_CACHE_HOME=str(scratch))
        self.log_path = scratch/'session.log'
        self.log = self.log_path.open('ab')
        try:
            command = [str(python), '-B', '-I', str(Path(__file__).resolve()),
                       '--worker', str(bundle), str(project)]
            if live is not None:
                command.append(json.dumps(live, ensure_ascii=True))
            self.proc = subprocess.Popen(command, cwd=scratch, env=env,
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
                if not (project/semantic_member(project, 'candidate.json')).is_file():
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
    if len(sys.argv) not in (4, 5) or sys.argv[1] != '--worker':
        raise SystemExit('Internal Story worker only')
    worker(Path(sys.argv[2]), Path(sys.argv[3]), json.loads(sys.argv[4]) if len(sys.argv) == 5 else None)
