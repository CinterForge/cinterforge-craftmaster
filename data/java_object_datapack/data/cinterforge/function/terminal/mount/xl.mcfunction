execute unless items entity @s weapon.mainhand minecraft:paper[minecraft:custom_data~{cinterforge:{kind:"terminal",size:"xl"}}] run return 0
execute unless block ^0 ^0 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^0 ^0 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^0 ^1 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^0 ^1 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^0 ^2 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^0 ^2 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^0 ^3 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^0 ^3 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^1 ^0 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^1 ^0 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^1 ^1 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^1 ^1 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^1 ^2 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^1 ^2 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^1 ^3 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^1 ^3 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^2 ^0 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^2 ^0 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^2 ^1 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^2 ^1 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^2 ^2 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^2 ^2 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^2 ^3 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^2 ^3 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^3 ^0 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^3 ^0 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^3 ^1 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^3 ^1 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^3 ^2 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^3 ^2 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^3 ^3 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^3 ^3 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^4 ^0 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^4 ^0 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^4 ^1 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^4 ^1 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^4 ^2 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^4 ^2 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute unless block ^4 ^3 ^0 minecraft:air run return run tellraw @s {text:"Terminal footprint must be clear air.",color:"red"}
execute if block ^4 ^3 ^1 minecraft:air run return run tellraw @s {text:"Terminal requires a backing wall.",color:"red"}
execute positioned ^2 ^1.5 ^0.5 if entity @e[type=minecraft:item_display,tag=cinterforge.terminal,distance=..7] run return run tellraw @s {text:"Another CinterForge Terminal is too close.",color:"red"}
$execute positioned ^2 ^1.5 ^0.5 store success score @s cf_place run summon minecraft:item_display ~ ~ ~ {Tags:["cinterforge.terminal","cinterforge.terminal.xl"],Rotation:[$(yaw)f,0f],billboard:"fixed",item_display:"none",item:{id:"minecraft:paper",count:1,components:{"minecraft:item_model":"cinterforge:terminal_xl_display","minecraft:custom_data":{cinterforge:{kind:"terminal",size:"xl"}}}},transformation:{translation:[0f,0f,0f],left_rotation:[0f,0f,0f,1f],right_rotation:[0f,0f,0f,1f],scale:[5f,4f,1f]},view_range:4f}
execute if score @s cf_place matches 1 run item modify entity @s weapon.mainhand cinterforge:consume_one
execute if score @s cf_place matches 1 run tellraw @s {text:"CinterForge Terminal placed.",color:"green"}
