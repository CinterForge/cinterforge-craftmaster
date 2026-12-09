// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterForgeCharacter =
{
    OnSpawn: function(Event)
    {
    },

    OnIdle: function(Event)
    {
    },

    OnPlayerApproach: function(Event)
    {
    },

    OnPlayerDepart: function(Event)
    {
    },

    OnInteract: function(Event)
    {
    },

    OnTalk: function(Event)
    {
    },

    OnTrade: function(Event)
    {
    },

    OnMoveCompleted: function(Event)
    {
    },

    OnTick: function(Event)
    {
    }
};

(function()
{
    function CharacterOperation(Operation, Character, Arguments)
    {
        if (typeof Character !== 'string' || !/^[a-z0-9][a-z0-9_-]{0,127}$/.test(Character))
            throw new Error('Character operation requires an authored Person ID and active event');
        CinterMinecraftAPI.QueueOperation({CharacterOperation:Operation, Character:Character, Arguments:Arguments});
    }
    CinterForgeCharacter.MoveTo = function(Character, X, Y, Z)
    {
        if (![X,Y,Z].every(Number.isFinite)) throw new Error('Expected finite absolute coordinates');
        CharacterOperation('MoveTo', Character, {X:X,Y:Y,Z:Z});
    };
    CinterForgeCharacter.LookAt = function(Character, Player)
    {
        if (typeof Player !== 'string' || !Player) throw new Error('Expected a player name');
        CharacterOperation('LookAt', Character, {Player:Player});
    };
    CinterForgeCharacter.LookAtNearestPlayer = function(Character)
    {
        CharacterOperation('LookAtNearestPlayer', Character, {});
    };
    CinterForgeCharacter.SetRotation = function(Character, Yaw, Pitch)
    {
        if (![Yaw,Pitch].every(Number.isFinite) || Pitch < -90 || Pitch > 90) throw new Error('Invalid rotation');
        CharacterOperation('SetRotation', Character, {Yaw:Yaw,Pitch:Pitch});
    };
})();
