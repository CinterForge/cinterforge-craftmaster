// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterForgeDialog =
{
    OnOpen: function(Event)
    {
    },

    OnClose: function(Event)
    {
    },

    OnAction: function(Event)
    {
    },

    OnSubmit: function(Event)
    {
    },

    OnCancel: function(Event)
    {
    }
};

(function()
{
    function DialogOperation(Operation, Player, Dialog, Values)
    {
        if (typeof Player !== 'string' || !Player)
            throw new Error('Dialog operation requires a player and active event');
        if (Operation !== 'Close' && (typeof Dialog !== 'string' || !/^[a-z0-9_-]+(?:\/[a-z0-9_-]+)*$/.test(Dialog)))
            throw new Error('Expected an authored dialog name');
        if (Values !== undefined && (Values === null || typeof Values !== 'object' || Array.isArray(Values)))
            throw new Error('Expected dialog text bindings');
        CinterMinecraftAPI.QueueOperation({DialogOperation:Operation, Player:Player, Dialog:Dialog || null, Values:Values || {}});
    }
    CinterForgeDialog.Open = function(Player, Dialog, Values)
    {
        DialogOperation('Open', Player, Dialog, Values);
    };
    CinterForgeDialog.Close = function(Player)
    {
        DialogOperation('Close', Player);
    };
    CinterForgeDialog.Update = function(Player, Dialog, Values)
    {
        DialogOperation('Update', Player, Dialog, Values);
    };
})();
