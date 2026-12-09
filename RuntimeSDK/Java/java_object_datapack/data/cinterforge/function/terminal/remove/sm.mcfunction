execute unless entity @e[type=minecraft:item_display,tag=cinterforge.terminal.sm,distance=..8,sort=nearest,limit=1] run return run tellraw @s {text:"No matching Terminal nearby.",color:"red"}
execute store success score @s cf_place run give @s minecraft:paper[minecraft:item_model="cinterforge:terminal_sm",minecraft:custom_name={text:"CinterForge Terminal 2 x 1",italic:false},minecraft:custom_data={cinterforge:{kind:"terminal",size:"sm"}}] 1
execute if score @s cf_place matches 1 run kill @e[type=minecraft:item_display,tag=cinterforge.terminal.sm,distance=..8,sort=nearest,limit=1]
