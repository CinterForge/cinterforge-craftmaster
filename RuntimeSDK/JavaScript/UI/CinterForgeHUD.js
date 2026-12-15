// Shared HUD model boundary. The scoreboard widget currently uses the accepted native sidebar adapter.
// CSS is a browser authoring preview, not a native Minecraft renderer.
var CinterForgeHUD = {
    RenderScoreboard: function(Model, Players)
    {
        if (!Model || !Array.isArray(Model.rows) || Model.rows.length > 15 || !Array.isArray(Players))
            throw new Error('Invalid HUD scoreboard model');
        CinterForgeScoreboard.Clear();
        CinterForgeScoreboard.SetTitle(Model.title);
        Model.rows.forEach(function(Row, Index) {
            CinterForgeScoreboard.SetLine(Index + 1, Row.text, Row.value);
        });
        Players.forEach(function(Player) {
            CinterForgeScoreboard.SetPlayerScore(Player.Player, Player.Score);
        });
        CinterForgeScoreboard.Show();
    }
};
