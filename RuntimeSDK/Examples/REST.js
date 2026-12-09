// Load JavaScript/Core/CinterMinecraftAPI.js in the local owner console first.
// Run in an HTTP-capable same-origin browser, not a synchronous Story event.
async function ListServers()
{
    return await CinterMinecraftAPI.RestRequest("GET", "/capabilities");
}
async function ListPlayers(Edition)
{
    var State = await ListServers();
    return await CinterMinecraftAPI.RestRequest("POST", "/commands", {
        edition: Edition, world: State.world, command: "list", language: "java"
    });
}
async function ReadAPIReference()
{
    return await CinterMinecraftAPI.RestRequest("GET", "/openapi.json");
}

// After locally approving Examples/Extension.py for the selected world
// under the namespace "lobby", reload and invoke its documented API.
async function ReloadApprovedExtensions()
{
    return await CinterMinecraftAPI.RestRequest("POST", "/extensions/reload", {});
}
async function LobbyGreeting()
{
    return await CinterMinecraftAPI.RestRequest("GET", "/extensions/lobby/hello");
}
