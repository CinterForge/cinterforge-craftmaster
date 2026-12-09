// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterForgeConversation =
{
    // Optional presentation. If no dialog is opened, the host renders its default.
    OnOpenDialog: function(Event)
    {
    },

    OnStarted: function(Event)
    {
    },

    OnPlayerSpoke: function(Event)
    {
    },

    OnCharacterSpoke: function(Event)
    {
    },

    OnEnded: function(Event)
    {
    }
};

(function()
{
    CinterForgeConversation.Talk = function(Player, Person, Text)
    {
        throw new Error('Talk is automatic; use the native talk dialog action');
    };
})();
