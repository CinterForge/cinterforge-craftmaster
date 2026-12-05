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
import xml.etree.ElementTree as ET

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
    root = 'Source/Intermediates' if (project/'Source/Intermediates/candidate.json').is_file() else 'Story'
    return root + '/' + name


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


# The shared author-facing contract. Native transport names remain private.
SDK_HANDLERS = {'CinterMinecraftAPI': ['ServerStarted', 'ServerStopping', 'PlayerJoin', 'PlayerLeave', 'PlayerEnter', 'PlayerExit', 'PlayerMeet', 'PlayerTalk', 'PlayerTrade', 'PlayerInventoryChanged', 'Command'], 'CinterForgePlayer': ['OnJoin', 'OnLeave', 'OnEnter', 'OnExit', 'OnMeet', 'OnInventoryChanged'], 'CinterForgeStory': ['OnStarted', 'OnScoreChanged', 'OnCompleted'], 'CinterForgeConversation': ['OnStarted', 'OnPlayerSpoke', 'OnCharacterSpoke', 'OnEnded'], 'CinterForgeTrade': ['OnStarted', 'OnItemSelected', 'OnCompleted', 'OnCancelled'], 'CinterForgeTerminal': ['OnOpen', 'OnClose', 'OnCommand', 'OnOutput'], 'CinterForgeArcade': ['OnStarted', 'OnCommand', 'OnOutput', 'OnEnded'], 'CinterForgeMap': ['OnOpen', 'OnClose', 'OnPlaceSelected'], 'CinterForgeRack': ['OnOpen', 'OnClose', 'OnSelectNovel'], 'CinterForgeNovel': ['OnOpen', 'OnClose', 'OnPageChanged'], 'CinterForgeBinder': ['OnOpen', 'OnClose', 'OnCardAdded', 'OnCardRemoved', 'OnSelectCard'], 'CinterForgeCard': ['OnDiscovered', 'OnAwarded', 'OnInspect'], 'CinterForgeBox': ['OnOpen', 'OnClose', 'OnSelectBinder', 'OnSelectCard'], 'CinterForgeCamera': ['OnView', 'OnExit', 'OnScreenshot'], 'CinterForgePortfolio': ['OnOpen', 'OnClose', 'OnPhotoAdded', 'OnPhotoRemoved', 'OnPhotoViewed', 'OnNovelAdded', 'OnNovelRemoved', 'OnNovelViewed']}

SDK_EVENTS = {
    'server_started': ('ServerStarted', 'CinterForgeStory', 'OnStarted'),
    'server_stopping': ('ServerStopping', None, None),
    'player_join': ('PlayerJoin', 'CinterForgePlayer', 'OnJoin'),
    'player_leave': ('PlayerLeave', 'CinterForgePlayer', 'OnLeave'),
    'place_enter': ('PlayerEnter', 'CinterForgePlayer', 'OnEnter'),
    'place_exit': ('PlayerExit', 'CinterForgePlayer', 'OnExit'),
    'player_meet': ('PlayerMeet', 'CinterForgePlayer', 'OnMeet'),
    'player_talk': ('PlayerTalk', None, None),
    'player_trade': ('PlayerTrade', None, None),
    'inventory_change': ('PlayerInventoryChanged', 'CinterForgePlayer', 'OnInventoryChanged'),
    'custom': ('Command', None, None),
}
SDK_OBJECT_EVENTS = {
    'score_changed': ('CinterForgeStory', 'OnScoreChanged'),
    'story_completed': ('CinterForgeStory', 'OnCompleted'),
    'card_awarded': ('CinterForgeCard', 'OnAwarded'),
    'conversation_started': ('CinterForgeConversation', 'OnStarted'),
}
SDK_HANDLERS.update({
    'CinterForgeDialog': ['OnOpen', 'OnClose', 'OnAction', 'OnSubmit', 'OnCancel'],
    'CinterForgeScoreboard': ['OnRefresh'],
    'CinterForgeCharacter': ['OnSpawn', 'OnIdle', 'OnPlayerApproach', 'OnPlayerDepart', 'OnInteract', 'OnTalk', 'OnTrade', 'OnMoveCompleted', 'OnTick'],
})
SDK_OBJECT_EVENTS['scoreboard_refresh'] = ('CinterForgeScoreboard', 'OnRefresh')
SDK_OBJECT_EVENTS.update({
    'dialog_open': ('CinterForgeDialog', 'OnOpen'),
    'dialog_close': ('CinterForgeDialog', 'OnClose'),
    'dialog_action': ('CinterForgeDialog', 'OnAction'),
    'dialog_submit': ('CinterForgeDialog', 'OnSubmit'),
    'dialog_cancel': ('CinterForgeDialog', 'OnCancel'),
})
SDK_OBJECT_EVENTS.update({
    'character_'+event: ('CinterForgeCharacter', handler) for event, handler in (
        ('spawn','OnSpawn'), ('idle','OnIdle'), ('approach','OnPlayerApproach'),
        ('depart','OnPlayerDepart'), ('interact','OnInteract'), ('talk','OnTalk'),
        ('trade','OnTrade'), ('move_completed','OnMoveCompleted'), ('tick','OnTick'))
})
STORY_EVENTS = frozenset(SDK_EVENTS) | frozenset(SDK_OBJECT_EVENTS)


def sdk_sources(project):
    """Author scripts only: website, generated output and native packs are not V8 input."""
    project = Path(project)
    scripts = project / 'Source/JavaScript'
    if any(p.is_symlink() for p in (scripts, scripts.parent)):
        raise ValueError('Linked Story JavaScript folder')
    paths = list(scripts.rglob('*.js')) if scripts.is_dir() else []
    data = project / 'Data'
    legacy = list(data.glob('*.js')) + list((data / 'Scripts').rglob('*.js'))
    if any(not any(part.startswith('.') or part == '__MACOSX' for part in p.relative_to(project).parts) for p in legacy):
        raise ValueError('Story JavaScript has moved to Source/JavaScript; open the editable Story in Code to migrate it')
    result = {}
    for path in sorted(paths):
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


def sdk_event(payload):
    kind = payload['type']
    routes = []
    if kind in SDK_EVENTS:
        method, obj, handler = SDK_EVENTS[kind]
        routes.append(('CinterMinecraftAPI', method))
        if obj:
            routes.append((obj, handler))
        if kind == 'player_talk':
            routes.append(('CinterForgeConversation', 'OnPlayerSpoke' if payload.get('direction') == 'PlayerToCharacter' else 'OnCharacterSpoke'))
        if kind == 'player_trade':
            phase = {'Started':'OnStarted', 'Selected':'OnItemSelected', 'Completed':'OnCompleted', 'Cancelled':'OnCancelled'}.get(payload.get('phase'))
            if phase:
                routes.append(('CinterForgeTrade', phase))
    else:
        obj, method = SDK_OBJECT_EVENTS[kind]
        routes.append((obj, method))
    event = {''.join(part[:1].upper()+part[1:] for part in key.split('_')): value
             for key, value in payload.items() if key != 'type'}
    event['Type'] = SDK_EVENTS[kind][0] if kind in SDK_EVENTS else SDK_OBJECT_EVENTS[kind][1]
    return event, routes


# All JS is evaluated in a single context. Only a bounded, synchronous command
# buffer crosses the private pipe. No filesystem, OS, player JS, or Node API.
SDK_BRIDGE = r"""
(function()
{
    var Commands = null;
    var State = null;
    var CurrentPlayer = null;
    var Native = null;
    var Edition = null;
    var RawCommandCount = 0;
    function PlayerState(Player)
    {
        if (State === null || Player !== CurrentPlayer)
            throw new Error("No committed Story state for this player in the current event");
        return State;
    }
    function QueueCommand(Command, UI)
    {
        if (Commands === null)
            throw new Error('RunCommand is available only during an event');
        if (typeof Command !== 'string' || !Command.trim() || Command.length > 1800 || /[\x00-\x1f\x7f]/.test(Command))
            throw new Error('Expected one Minecraft command');
        // A full 15-row sidebar may need three native commands per row.
        // Preserve the original raw-command budget and bound all UI output.
        if (Commands.length >= 96 || (!UI && RawCommandCount >= 32))
            throw new Error('Story event command limit');
        if (!UI) RawCommandCount++;
        Commands.push(Command);
    }
    function RunCommand(Command)
    {
        QueueCommand(Command, false);
    }
    // Native actions are requests to the host's existing semantic transaction
    // owner. They are never Minecraft commands or direct inventory mutations.
    function NativeAction(Kind, Player, Arguments)
    {
        if (Native === null || Kind !== Native.Kind || Player !== CurrentPlayer || !Player)
            throw new Error('Native operation is not available in this event');
        if (Native.Operation !== null)
            throw new Error('Only one native action may be requested per event');
        Native.Operation = {Kind:Kind, Player:Player, Arguments:Arguments};
    }
    function Bind(ObjectInstance, Name, Method)
    {
        Object.defineProperty(ObjectInstance, Name, {value:Method, writable:false, configurable:false, enumerable:true});
    }
    // Shared native Java sidebar; cf_story remains a separate score projection.
    // The fake holders contain dots (not legal Java player names) and do not
    // start with #, which would make them invisible in the sidebar.
    function HUDCommand(Command)
    {
        if (Edition !== 'java')
            throw new Error('Formatted scoreboard SDK is currently Java only');
        QueueCommand(Command, true);
    }
    function HUDText(Text)
    {
        if (typeof Text !== 'string' && (Text === null || typeof Text !== 'object'))
            throw new Error('Expected a native Minecraft text component');
        var Value = JSON.stringify(Text);
        if (!Value || Value.length > 1400)
            throw new Error('Scoreboard text component too large');
        return Value;
    }
    function HUDRow(Row)
    {
        if (!Number.isInteger(Row) || Row < 1 || Row > 15)
            throw new Error('Scoreboard row must be an integer from 1 to 15');
        return 'cf.hud.' + (Row < 10 ? '0' : '') + Row;
    }
    function HUDPlayer(Player)
    {
        if (typeof Player !== 'string' || !/^[A-Za-z0-9_]{1,16}$/.test(Player))
            throw new Error('Expected a Java player name');
        return Player;
    }
    Bind(CinterForgeScoreboard, 'Show', function()
    {
        HUDCommand('scoreboard objectives setdisplay sidebar cf_hud');
    });
    Bind(CinterForgeScoreboard, 'Hide', function()
    {
        HUDCommand('scoreboard objectives setdisplay sidebar');
    });
    Bind(CinterForgeScoreboard, 'SetTitle', function(Text)
    {
        HUDCommand('scoreboard objectives modify cf_hud displayname ' + HUDText(Text));
    });
    Bind(CinterForgeScoreboard, 'SetLine', function(Row, Text, Value)
    {
        var Holder = HUDRow(Row);
        var Name = HUDText(Text);
        var Format = Value === undefined || Value === null ? 'blank' :
            'fixed ' + HUDText(typeof Value === 'number' ? String(Value) : Value);
        HUDCommand('scoreboard players set ' + Holder + ' cf_hud ' + (1000016 - Row));
        HUDCommand('scoreboard players display name ' + Holder + ' cf_hud ' + Name);
        HUDCommand('scoreboard players display numberformat ' + Holder + ' cf_hud ' + Format);
    });
    Bind(CinterForgeScoreboard, 'RemoveLine', function(Row)
    {
        HUDCommand('scoreboard players reset ' + HUDRow(Row) + ' cf_hud');
    });
    Bind(CinterForgeScoreboard, 'Clear', function()
    {
        HUDCommand('scoreboard players reset * cf_hud');
    });
    Bind(CinterForgeScoreboard, 'SetPlayerScore', function(Player, Score)
    {
        if (!Number.isInteger(Score) || Score < -2147483648 || Score > 1000000)
            throw new Error('Public HUD score must be an integer between -2147483648 and 1000000');
        HUDCommand('scoreboard players set ' + HUDPlayer(Player) + ' cf_hud ' + Score);
    });
    Bind(CinterForgeScoreboard, 'RemovePlayerScore', function(Player)
    {
        HUDCommand('scoreboard players reset ' + HUDPlayer(Player) + ' cf_hud');
    });
    function CharacterOperation(Operation, Character, Arguments)
    {
        if (Commands === null || Commands.length >= 96 || typeof Character !== 'string' || !/^[a-z0-9][a-z0-9_-]{0,127}$/.test(Character))
            throw new Error('Character operation requires an authored Person ID and active event');
        Commands.push({CharacterOperation:Operation, Character:Character, Arguments:Arguments});
    }
    Bind(CinterForgeCharacter, 'MoveTo', function(Character, X, Y, Z)
    {
        if (![X,Y,Z].every(Number.isFinite)) throw new Error('Expected finite absolute coordinates');
        CharacterOperation('MoveTo', Character, {X:X,Y:Y,Z:Z});
    });
    Bind(CinterForgeCharacter, 'LookAt', function(Character, Player)
    {
        if (typeof Player !== 'string' || !Player) throw new Error('Expected a player name');
        CharacterOperation('LookAt', Character, {Player:Player});
    });
    Bind(CinterForgeCharacter, 'LookAtNearestPlayer', function(Character)
    {
        CharacterOperation('LookAtNearestPlayer', Character, {});
    });
    Bind(CinterForgeCharacter, 'SetRotation', function(Character, Yaw, Pitch)
    {
        if (![Yaw,Pitch].every(Number.isFinite) || Pitch < -90 || Pitch > 90) throw new Error('Invalid rotation');
        CharacterOperation('SetRotation', Character, {Yaw:Yaw,Pitch:Pitch});
    });
    function DialogOperation(Operation, Player, Dialog, Values)
    {
        if (Commands === null || typeof Player !== 'string' || !Player)
            throw new Error('Dialog operation requires a player and active event');
        if (Commands.length >= 96)
            throw new Error('Story event command limit');
        if (Operation !== 'Close' && (typeof Dialog !== 'string' || !/^[a-z0-9_-]+(?:\/[a-z0-9_-]+)*$/.test(Dialog)))
            throw new Error('Expected an authored dialog name');
        if (Values !== undefined && (Values === null || typeof Values !== 'object' || Array.isArray(Values)))
            throw new Error('Expected dialog text bindings');
        Commands.push({DialogOperation:Operation, Player:Player, Dialog:Dialog || null, Values:Values || {}});
    }
    Bind(CinterForgeDialog, 'Open', function(Player, Dialog, Values)
    {
        DialogOperation('Open', Player, Dialog, Values);
    });
    Bind(CinterForgeDialog, 'Close', function(Player)
    {
        DialogOperation('Close', Player);
    });
    Bind(CinterForgeDialog, 'Update', function(Player, Dialog, Values)
    {
        DialogOperation('Update', Player, Dialog, Values);
    });
    Bind(CinterForgeStory, 'EnterPlace', function(Player, Place)
    {
        if (Native === null || Place !== Native.Event.Place)
            throw new Error('EnterPlace requires the observed Place');
        NativeAction('EnterPlace', Player, {Place:Place});
    });
    Bind(CinterForgeStory, 'PerformAction', function(Player, Action, Noun)
    {
        if (typeof Action !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(Action) ||
            typeof Noun !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(Noun))
            throw new Error('PerformAction requires an authored action and entity ID');
        if (Native === null || (Native.Event.Type !== 'Command' && Noun !== Native.Event.Person))
            throw new Error('PerformAction requires the observed Person or an authored Command event');
        NativeAction('PerformAction', Player, {Action:Action, Noun:Noun});
    });
    Bind(CinterForgeConversation, 'Talk', function(Player, Person, Text)
    {
        if (Native === null || Person !== Native.Event.Person || Text !== Native.Event.Text)
            throw new Error('Talk requires the received conversation input');
        NativeAction('Talk', Player, {Person:Person, Text:Text});
    });
    Bind(CinterForgeTrade, 'Purchase', function(Player, Person, Item)
    {
        if (Native === null || Person !== Native.Event.Person || Item !== Native.Event.Item)
            throw new Error('Purchase requires the offered merchandise selection');
        NativeAction('Purchase', Player, {Person:Person, Item:Item});
    });
    Object.defineProperty(CinterMinecraftAPI, 'RunCommand', {value:RunCommand, writable:false, configurable:false, enumerable:true});
    Object.defineProperty(CinterForgePlayer, 'GetScore', {value:function(Player) { return PlayerState(Player).Score; }, writable:false, configurable:false, enumerable:true});
    Object.defineProperty(CinterForgePlayer, 'GetStoryInventory', {value:function(Player) { return JSON.parse(JSON.stringify(PlayerState(Player).Inventory)); }, writable:false, configurable:false, enumerable:true});
    Object.defineProperty(globalThis, '__CinterForgeDispatch', {value:function(Event, Routes, Snapshot, NativeKind)
    {
        if (NativeKind && CinterForgeStory.AuthorControlsActions !== true)
            return JSON.stringify({Authored:false});
        Native = NativeKind ? {Kind:NativeKind, Event:Event, Operation:null} : null;
        Commands = [];
        RawCommandCount = 0;
        Edition = Event.Edition;
        State = Snapshot || null;
        CurrentPlayer = Event.Player;
        try
        {
            Routes.forEach(function(Route)
            {
                var ObjectInstance = globalThis[Route[0]];
                var Handler = ObjectInstance[Route[1]];
                if (typeof Handler !== 'function') throw new Error('Missing SDK handler: '+Route.join('.'));
                var Result = Handler.call(ObjectInstance, Event);
                if (Result && typeof Result.then === 'function')
                    throw new Error('Use synchronous SDK event handlers');
            });
            return JSON.stringify(Native === null ? Commands :
                {Authored:true, Commands:Commands, Operation:Native.Operation});
        }
        finally
        {
            Commands = null;
            Edition = null;
            State = null;
            CurrentPlayer = null;
            Native = null;
        }
    }, writable:false, configurable:false});
})();
"""


class StoryEventWorker:
    """One persistent V8 context per Story/edition host, atomically replaced on reload."""
    def __init__(self, project):
        self.project = Path(project)
        self.host = self.ctx = None
        self.revision = None
        self.reload()

    def reload(self):
        from py_mini_racer import mini_racer
        sources = sdk_sources(self.project)
        from lifecycle.npc_ui import dialog_sources
        definitions = dialog_sources(self.project)
        revision = sdk_revision({**sources, **definitions})
        if revision == self.revision:
            return {'revision':revision, 'changed':False}
        host = mini_racer()
        ctx = host.__enter__()
        try:
            # Defaults let older projects run without replacing their source.
            for name, handlers in SDK_HANDLERS.items():
                ctx.eval('var '+name+' = {'+','.join(h+':function(Event){}' for h in handlers)+'};', timeout_sec=2)
            for relative, source in sources.items():
                try:
                    ctx.eval(source+'\n//# sourceURL='+relative, timeout_sec=2)
                except Exception as error:
                    raise ValueError(relative+': '+str(error)) from error
            for name, handlers in SDK_HANDLERS.items():
                for handler in handlers:
                    if ctx.eval('typeof '+name+'.'+handler+' === "function"', timeout_sec=2) is not True:
                        raise ValueError('Missing SDK handler: '+name+'.'+handler)
            ctx.eval(SDK_BRIDGE, timeout_sec=2)
        except Exception as error:
            host.__exit__(None,None,None)
            raise RuntimeError(str(error)) from error
        old = self.host
        self.host, self.ctx, self.revision = host, ctx, revision
        self.dialogs = definitions
        if old is not None:
            old.__exit__(None,None,None)
        return {'revision':revision, 'changed':True}

    def view(self):
        return {'event_handlers':SDK_HANDLERS['CinterMinecraftAPI'], 'revision':self.revision}

    def request(self, action, payload):
        if action == 'reload':
            return self.reload()
        if action == 'dialog-definition':
            from lifecycle.npc_ui import dialog_path
            name = dialog_path(payload.get('name'))
            if name not in self.dialogs:
                raise ValueError('Unknown authored dialog: ' + name)
            return json.loads(self.dialogs[name])
        if action not in ('event', 'native-event') or not isinstance(payload, dict) or payload.get('type') not in STORY_EVENTS:
            raise ValueError('Unknown Story event')
        expected = None
        if action == 'native-event':
            expected = {'place_enter':'EnterPlace', 'conversation_started':'PerformAction',
                        'player_talk':'Talk', 'player_trade':'Purchase', 'custom':'PerformAction'}.get(payload['type'])
            if (expected is None or not payload.get('player') or
                    (payload['type']=='player_talk' and payload.get('direction')!='PlayerToCharacter') or
                    (payload['type']=='player_trade' and payload.get('phase')!='Selected')):
                raise ValueError('Invalid native action event')
        snapshot = payload.get('_snapshot')
        event, routes = sdk_event({k:v for k,v in payload.items() if k != '_snapshot'})
        data = json.dumps(event, ensure_ascii=True, allow_nan=False)
        if len(data) > 64 * 1024:
            raise ValueError('Story event payload is too large')
        try:
            expression = '__CinterForgeDispatch('+data+','+json.dumps(routes)+','+json.dumps(snapshot, ensure_ascii=True, allow_nan=False)+','+json.dumps(expected)+')'
            return json.loads(self.ctx.eval(expression, timeout_sec=2))
        except Exception as error:
            raise RuntimeError('SDK event '+event['Type']+' failed: '+str(error)) from error

    def close(self):
        if self.host is not None:
            host, self.host = self.host, None
            self.ctx = None
            host.__exit__(None,None,None)


class LiveStoryWorker:
    """Private host protocol for the Server-owned live transaction engine.

    Unlike owner-preview, all state transitions are explicit preparations.
    Only the native host can commit after verifying Minecraft side effects.
    Snapshots are for host-owned durable persistence, not browser input.
    """
    def __init__(self, project, tools, product_dir, identity, player_id, session_id, *, pinned=False):
        from cf.ifserver.engine.story_session import StoryProduct, StorySession
        product = StoryProduct(product_dir, identity=identity, project=None if pinned else project)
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
        self.session.close()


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

    The live commerce adapter resolves a distinct authored item binding.
    Never substitute emeralds silently for a configured item.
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
            not isinstance(icon, str) or not icon.lower().endswith(('.png', '.svg')) or
            type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0):
        raise ValueError('Invalid world currency')
    image = regular(project, 'Data/' + icon)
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
    """Honor the authored character dialogue link; keep legacy paths readable."""
    if not isinstance(key, str) or not ID.fullmatch(key):
        raise ValueError('Invalid dialogue Person ID')
    explicit = person.get('dialogue')
    if explicit is not None:
        if not isinstance(explicit, str) or not explicit.startswith('Dialogue/') or not explicit.endswith('.rive'):
            raise ValueError('Invalid authored dialogue binding')
        return regular(project, 'Data/' + explicit).read_text('utf-8-sig')
    for relative in ('Data/Dialogue/Characters/' + key + '.rive', 'Data/Dialogue/' + key + '.rive'):
        if (project / relative).exists():
            return regular(project, relative).read_text('utf-8-sig')
    return None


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
