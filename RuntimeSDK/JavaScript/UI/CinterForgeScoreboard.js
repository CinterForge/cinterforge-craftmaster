// Shared RuntimeSDK. Story-specific callbacks belong in Story source.
var CinterForgeScoreboard =
{
    OnRefresh: function(Event)
    {
    }
};

(function()
{
    function HUDCommand(Command)
    {
        CinterMinecraftAPI.QueueUICommand(Command);
    }
    function Bedrock()
    {
        return CinterMinecraftAPI.GetEdition() === 'bedrock';
    }
    function Native(Operation, Arguments)
    {
        CinterMinecraftAPI.QueueOperation({ScoreboardOperation: Operation, Arguments: Arguments || {}});
    }
    // Translate portable literal components to Bedrock's native text styling.
    // Keep the Java component path unchanged; unsupported Bedrock styles degrade.
    var Colors = {black:'0',dark_blue:'1',dark_green:'2',dark_aqua:'3',dark_red:'4',dark_purple:'5',gold:'6',gray:'7',dark_gray:'8',blue:'9',green:'a',aqua:'b',red:'c',light_purple:'d',yellow:'e',white:'f'};
    var RGB = ['000000','0000aa','00aa00','00aaaa','aa0000','aa00aa','ffaa00','aaaaaa','555555','5555ff','55ff55','55ffff','ff5555','ff55ff','ffff55','ffffff'];
    function ColorCode(Color)
    {
        if (Object.prototype.hasOwnProperty.call(Colors, Color)) return Colors[Color];
        if (typeof Color !== 'string' || !/^#[0-9a-f]{6}$/i.test(Color)) return 'f';
        var Best = 0, Distance = Infinity;
        RGB.forEach(function(Hex, Index) {
            var D = 0;
            for (var C = 0; C < 3; C++) D += Math.pow(parseInt(Color.slice(1+2*C,3+2*C),16)-parseInt(Hex.slice(2*C,2*C+2),16),2);
            if (D < Distance) { Distance=D; Best=Index; }
        });
        return Best.toString(16);
    }
    function BedrockText(Text)
    {
        HUDText(Text);
        function Render(Component, Style)
        {
            if (Array.isArray(Component)) return Component.map(function(Child){return Render(Child,Style);}).join('');
            if (typeof Component === 'string') Component = {text:Component};
            if (!Component || typeof Component !== 'object') return '';
            var Current = Object.assign({},Style);
            ['color','bold','italic','obfuscated'].forEach(function(Key){if (Component[Key] !== undefined) Current[Key]=Component[Key];});
            var Literal = String(Component.text !== undefined ? Component.text : (Component.fallback || Component.translate || '')).replace(/[\x00-\x1f\x7f§]/g,' ');
            var Code = '§r§'+ColorCode(Current.color)+(Current.bold?'§l':'')+(Current.italic?'§o':'')+(Current.obfuscated?'§k':'');
            return (Literal ? Code+Literal : '') + (Array.isArray(Component.extra)?Component.extra.map(function(Child){return Render(Child,Current);}).join(''):'');
        }
        // Keep each operation safely under the console framing limit. Never split a formatting code.
        var Value = Array.from(Render(Text,{})).slice(0,120).join('').replace(/§$/,'');
        return Value || ' ';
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
        if (typeof Player !== 'string' || (Bedrock() ? (!Player.trim() || Player.length > 64 || /^@/.test(Player) || /[\x00-\x1f\x7f§]/.test(Player)) : !/^[A-Za-z0-9_]{1,16}$/.test(Player)))
            throw new Error('Expected a native player name');
        return Player;
    }
    CinterForgeScoreboard.Show = function()
    {
        if (Bedrock()) return Native('Show');
        HUDCommand('scoreboard objectives setdisplay sidebar cf_hud');
    };
    CinterForgeScoreboard.Hide = function()
    {
        if (Bedrock()) return Native('Hide');
        HUDCommand('scoreboard objectives setdisplay sidebar');
    };
    CinterForgeScoreboard.SetTitle = function(Text)
    {
        if (Bedrock()) return Native('SetTitle', {Text: BedrockText(Text)});
        HUDCommand('scoreboard objectives modify cf_hud displayname ' + HUDText(Text));
    };
    CinterForgeScoreboard.SetLine = function(Row, Text, Value)
    {
        var Holder = HUDRow(Row);
        if (Bedrock()) return Native('SetLine', {Row: Row, Text: BedrockText(Text), Value: Value === undefined || Value === null ? null : BedrockText(typeof Value === 'number' ? String(Value) : Value)});
        var Name = HUDText(Text);
        var Format = Value === undefined || Value === null ? 'blank' :
            'fixed ' + HUDText(typeof Value === 'number' ? String(Value) : Value);
        HUDCommand('scoreboard players set ' + Holder + ' cf_hud ' + (1000016 - Row));
        HUDCommand('scoreboard players display name ' + Holder + ' cf_hud ' + Name);
        HUDCommand('scoreboard players display numberformat ' + Holder + ' cf_hud ' + Format);
    };
    CinterForgeScoreboard.RemoveLine = function(Row)
    {
        var Holder = HUDRow(Row);
        if (Bedrock()) return Native('RemoveLine', {Row: Row});
        HUDCommand('scoreboard players reset ' + Holder + ' cf_hud');
    };
    CinterForgeScoreboard.Clear = function()
    {
        if (Bedrock()) return Native('Clear');
        HUDCommand('scoreboard players reset * cf_hud');
    };
    CinterForgeScoreboard.SetPlayerScore = function(Player, Score)
    {
        if (!Number.isInteger(Score) || Score < -2147483648 || Score > 1000000)
            throw new Error('Public HUD score must be an integer between -2147483648 and 1000000');
        HUDPlayer(Player);
        if (Bedrock()) return Native('SetPlayerScore', {Player: Player, Score: Score});
        HUDCommand('scoreboard players set ' + Player + ' cf_hud ' + Score);
    };
    CinterForgeScoreboard.RemovePlayerScore = function(Player)
    {
        HUDPlayer(Player);
        if (Bedrock()) return Native('RemovePlayerScore', {Player: Player});
        HUDCommand('scoreboard players reset ' + Player + ' cf_hud');
    };
})();
