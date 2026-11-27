execute unless entity @e[type=minecraft:item_display,tag=cinterforge.terminal.3,distance=..8,sort=nearest,limit=1] run return run tellraw @s {text:"No matching Terminal nearby.",color:"red"}
execute store success score @s cf_place run give @s minecraft:paper[minecraft:item_model="cinterforge:terminal_3",minecraft:custom_name={text:"CinterForge Terminal 3 x 3",italic:false},minecraft:custom_data={cinterforge:{kind:"terminal",size:"3"}}] 1
execute if score @s cf_place matches 1 run kill @e[type=minecraft:item_display,tag=cinterforge.terminal.3,distance=..8,sort=nearest,limit=1]
