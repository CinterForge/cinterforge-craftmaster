execute unless entity @e[type=minecraft:item_display,tag=cinterforge.terminal.lg,distance=..8,sort=nearest,limit=1] run return run tellraw @s {text:"No matching Terminal nearby.",color:"red"}
execute store success score @s cf_place run give @s minecraft:paper[minecraft:item_model="cinterforge:terminal_lg",minecraft:custom_name={text:"CinterForge Terminal 4 x 3",italic:false},minecraft:custom_data={cinterforge:{kind:"terminal",size:"lg"}}] 1
execute if score @s cf_place matches 1 run kill @e[type=minecraft:item_display,tag=cinterforge.terminal.lg,distance=..8,sort=nearest,limit=1]
