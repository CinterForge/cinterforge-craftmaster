// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterForgeTrade =
{
    // Optional presentation. If no dialog is opened, the host renders its default.
    OnOpenDialog: function(Event)
    {
    },

    OnStarted: function(Event)
    {
    },

    OnItemSelected: function(Event)
    {
    },

    OnCompleted: function(Event)
    {
    },

    OnCancelled: function(Event)
    {
    }
};

(function()
{
    CinterForgeTrade.Purchase = function(Player, Person, Item)
    {
        throw new Error('Purchase is automatic; use the offered native buy dialog action');
    };
})();
