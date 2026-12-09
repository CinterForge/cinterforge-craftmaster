// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterForgePlayer =
{
    OnJoin: function(Event)
    {
    },

    OnLeave: function(Event)
    {
    },

    OnEnter: function(Event)
    {
    },

    OnExit: function(Event)
    {
    },

    OnMeet: function(Event)
    {
    },

    OnInventoryChanged: function(Event)
    {
    }
};

CinterForgePlayer.GetScore = function(Player)
{
    return CinterMinecraftAPI.GetPlayerState(Player).Score;
};
CinterForgePlayer.GetStoryInventory = function(Player)
{
    return CinterMinecraftAPI.GetPlayerState(Player).Inventory;
};
