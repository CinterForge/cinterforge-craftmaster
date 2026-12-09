// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterForgeStory =
{
    // Legacy opt-in for explicit custom Command events only.
    // Baseline gameplay is always owned by the engine.
    AuthorControlsActions: false,
    OnStarted: function(Event)
    {
    },

    OnScoreChanged: function(Event)
    {
    },

    OnCompleted: function(Event)
    {
    }
};

(function()
{
    CinterForgeStory.EnterPlace = function(Player, Place)
    {
        throw new Error('EnterPlace is automatic; observe OnEnter instead');
    };
    CinterForgeStory.PerformAction = function(Player, Action, Noun)
    {
        if (typeof Action !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(Action) ||
            typeof Noun !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(Noun))
            throw new Error('PerformAction requires an authored action and entity ID');
        var Event = CinterMinecraftAPI.GetNativeEvent();
        if (!Event || (Event.Type !== 'Command' && Noun !== Event.Person && Noun !== Event.Object))
            throw new Error('PerformAction requires the observed entity or an authored Command event');
        CinterMinecraftAPI.RequestNativeAction('PerformAction', Player, {Action:Action, Noun:Noun});
    };
})();
