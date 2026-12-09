// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterMinecraftAPI =
{
    ServerStarted: function(Event)
    {
    },

    ServerStopping: function(Event)
    {
    },

    PlayerJoin: function(Event)
    {
    },

    PlayerLeave: function(Event)
    {
    },

    PlayerEnter: function(Event)
    {
    },

    PlayerExit: function(Event)
    {
    },

    PlayerMeet: function(Event)
    {
    },

    PlayerTalk: function(Event)
    {
    },

    PlayerTrade: function(Event)
    {
    },

    PlayerInventoryChanged: function(Event)
    {
    },

    Command: function(Event)
    {
    }
};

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
    // Private event-scoped transport used by the SDK classes. The native host
    // independently validates command batches, actions and authoritative state.
    Bind(CinterMinecraftAPI, 'RunCommand', RunCommand);
    Bind(CinterMinecraftAPI, 'GetEdition', function() { return Edition; });
    Bind(CinterMinecraftAPI, 'QueueUICommand', function(Command) { QueueCommand(Command, true); });
    Bind(CinterMinecraftAPI, 'QueueOperation', function(Operation)
    {
        if (Commands === null || Commands.length >= 96)
            throw new Error('Story event command limit or no active event');
        Commands.push(Operation);
    });
    Bind(CinterMinecraftAPI, 'GetNativeEvent', function() { return Native === null ? null : Native.Event; });
    Bind(CinterMinecraftAPI, 'RequestNativeAction', NativeAction);
    Bind(CinterMinecraftAPI, 'GetPlayerState', function(Player)
    {
        return JSON.parse(JSON.stringify(PlayerState(Player)));
    });
    // The SDK owns event routing; native hosts supply only validated raw events.
    var EventRoutes = {
        "server_started": [["CinterMinecraftAPI", "ServerStarted"], ["CinterForgeStory", "OnStarted"]],
        "server_stopping": [["CinterMinecraftAPI", "ServerStopping"]],
        "player_join": [["CinterMinecraftAPI", "PlayerJoin"], ["CinterForgePlayer", "OnJoin"]],
        "player_leave": [["CinterMinecraftAPI", "PlayerLeave"], ["CinterForgePlayer", "OnLeave"]],
        "place_enter": [["CinterMinecraftAPI", "PlayerEnter"], ["CinterForgePlayer", "OnEnter"]],
        "place_exit": [["CinterMinecraftAPI", "PlayerExit"], ["CinterForgePlayer", "OnExit"]],
        "player_meet": [["CinterMinecraftAPI", "PlayerMeet"], ["CinterForgePlayer", "OnMeet"]],
        "player_talk": [["CinterMinecraftAPI", "PlayerTalk"]],
        "player_trade": [["CinterMinecraftAPI", "PlayerTrade"]],
        "inventory_change": [["CinterMinecraftAPI", "PlayerInventoryChanged"], ["CinterForgePlayer", "OnInventoryChanged"]],
        "custom": [["CinterMinecraftAPI", "Command"]],
        "arcade_interact": [["CinterForgeArcade", "OnStarted"]],
        "arcade_command": [["CinterForgeArcade", "OnCommand"]],
        "arcade_output": [["CinterForgeArcade", "OnOutput"]],
        "arcade_ended": [["CinterForgeArcade", "OnEnded"]],
        "score_changed": [["CinterForgeStory", "OnScoreChanged"]],
        "story_completed": [["CinterForgeStory", "OnCompleted"]],
        "card_awarded": [["CinterForgeCard", "OnAwarded"]],
        "conversation_started": [["CinterForgeConversation", "OnStarted"]],
        "talk_dialog": [["CinterForgeConversation", "OnOpenDialog"]],
        "trade_dialog": [["CinterForgeTrade", "OnOpenDialog"]],
        "scoreboard_refresh": [["CinterForgeScoreboard", "OnRefresh"]],
        "dialog_open": [["CinterForgeDialog", "OnOpen"]],
        "dialog_close": [["CinterForgeDialog", "OnClose"]],
        "dialog_action": [["CinterForgeDialog", "OnAction"]],
        "dialog_submit": [["CinterForgeDialog", "OnSubmit"]],
        "dialog_cancel": [["CinterForgeDialog", "OnCancel"]],
        "character_spawn": [["CinterForgeCharacter", "OnSpawn"]],
        "character_idle": [["CinterForgeCharacter", "OnIdle"]],
        "character_approach": [["CinterForgeCharacter", "OnPlayerApproach"]],
        "character_depart": [["CinterForgeCharacter", "OnPlayerDepart"]],
        "character_interact": [["CinterForgeCharacter", "OnInteract"]],
        "character_talk": [["CinterForgeCharacter", "OnTalk"]],
        "character_trade": [["CinterForgeCharacter", "OnTrade"]],
        "character_move_completed": [["CinterForgeCharacter", "OnMoveCompleted"]],
        "character_tick": [["CinterForgeCharacter", "OnTick"]]
    };
    var RequiredHandlers = {
        "CinterMinecraftAPI": ["ServerStarted", "ServerStopping", "PlayerJoin", "PlayerLeave", "PlayerEnter", "PlayerExit", "PlayerMeet", "PlayerTalk", "PlayerTrade", "PlayerInventoryChanged", "Command"],
        "CinterForgePlayer": ["OnJoin", "OnLeave", "OnEnter", "OnExit", "OnMeet", "OnInventoryChanged"],
        "CinterForgeStory": ["OnStarted", "OnScoreChanged", "OnCompleted"],
        "CinterForgeConversation": ["OnOpenDialog", "OnStarted", "OnPlayerSpoke", "OnCharacterSpoke", "OnEnded"],
        "CinterForgeTrade": ["OnOpenDialog", "OnStarted", "OnItemSelected", "OnCompleted", "OnCancelled"],
        "CinterForgeTerminal": ["OnOpen", "OnClose", "OnCommand", "OnOutput"],
        "CinterForgeArcade": ["OnStarted", "OnCommand", "OnOutput", "OnEnded"],
        "CinterForgeMap": ["OnOpen", "OnClose", "OnPlaceSelected"],
        "CinterForgeRack": ["OnOpen", "OnClose", "OnSelectNovel"],
        "CinterForgeNovel": ["OnOpen", "OnClose", "OnPageChanged"],
        "CinterForgeBinder": ["OnOpen", "OnClose", "OnCardAdded", "OnCardRemoved", "OnSelectCard"],
        "CinterForgeCard": ["OnDiscovered", "OnAwarded", "OnInspect"],
        "CinterForgeBox": ["OnOpen", "OnClose", "OnSelectBinder", "OnSelectCard"],
        "CinterForgeCamera": ["OnView", "OnExit", "OnScreenshot"],
        "CinterForgePortfolio": ["OnOpen", "OnClose", "OnPhotoAdded", "OnPhotoRemoved", "OnPhotoViewed", "OnNovelAdded", "OnNovelRemoved", "OnNovelViewed"],
        "CinterForgeDialog": ["OnOpen", "OnClose", "OnAction", "OnSubmit", "OnCancel"],
        "CinterForgeScoreboard": ["OnRefresh"],
        "CinterForgeCharacter": ["OnSpawn", "OnIdle", "OnPlayerApproach", "OnPlayerDepart", "OnInteract", "OnTalk", "OnTrade", "OnMoveCompleted", "OnTick"]
    };
    function RouteEvent(Payload)
    {
        if (!Payload || !Object.prototype.hasOwnProperty.call(EventRoutes, Payload.type))
            throw new Error('Unknown Story event');
        var Routes = EventRoutes[Payload.type].map(function(Route) { return Route.slice(); });
        if (Payload.type === 'player_talk')
            Routes.push(['CinterForgeConversation', Payload.direction === 'PlayerToCharacter' ? 'OnPlayerSpoke' : 'OnCharacterSpoke']);
        if (Payload.type === 'player_trade')
        {
            var Phases = {Started:'OnStarted', Selected:'OnItemSelected', Completed:'OnCompleted', Cancelled:'OnCancelled'};
            if (Object.prototype.hasOwnProperty.call(Phases, Payload.phase))
                Routes.push(['CinterForgeTrade', Phases[Payload.phase]]);
        }
        var Event = {};
        Object.keys(Payload).forEach(function(Key)
        {
            if (Key !== 'type' && Key !== '_snapshot')
                Event[Key.split('_').map(function(Part) { return Part.charAt(0).toUpperCase()+Part.slice(1); }).join('')] = Payload[Key];
        });
        Event.Type = Routes[0][1];
        return {Event:Event, Routes:Routes};
    }
    // Private worker protocol. No public Story API or native authorization changes.
    Object.defineProperty(globalThis, '__CinterForgeDescribeEvent', {value:RouteEvent});
    Object.defineProperty(globalThis, '__CinterForgeValidateSDK', {value:function()
    {
        Object.keys(RequiredHandlers).forEach(function(Name)
        {
            RequiredHandlers[Name].forEach(function(Handler)
            {
                if (!globalThis[Name] || typeof globalThis[Name][Handler] !== 'function')
                    throw new Error('Missing SDK handler: '+Name+'.'+Handler);
            });
        });
        return JSON.stringify(RequiredHandlers['CinterMinecraftAPI']);
    }});
    Object.defineProperty(globalThis, '__CinterForgeDispatch', {value:function(Payload, Snapshot, NativeKind)
    {
        var Routed = RouteEvent(Payload);
        var Event = Routed.Event, Routes = Routed.Routes;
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

// Owner-console REST client. The synchronous Story event worker does not have
// fetch; its existing RunCommand queue remains the supported Story transport.
CinterMinecraftAPI.RestRequest = async function(Method, Path, Payload)
{
    if (typeof fetch !== "function")
        throw new Error("REST requires an HTTP-capable JavaScript host");
    if (!["GET", "POST"].includes(Method) || typeof Path !== "string" ||
        !/^\/[a-z][a-z0-9_./-]*$/.test(Path) || Path.includes("..") || Path.includes("//"))
        throw new Error("Invalid Runtime API request");
    var Options = {method: Method, credentials: "same-origin", cache: "no-store"};
    if (Method === "POST")
    {
        Options.headers = {"Content-Type": "application/json"};
        Options.body = JSON.stringify(Payload);
    }
    var Response = await fetch("/api/v1" + Path, Options);
    var Result = await Response.json();
    if (!Response.ok) throw new Error(Result.error || "Runtime API HTTP " + Response.status);
    return Result;
};
