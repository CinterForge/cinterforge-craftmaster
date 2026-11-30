execute unless items entity @s weapon.mainhand minecraft:paper[minecraft:custom_data~{cinterforge:{kind:"education_standin",id:"material_reducer"}}] run return 0
execute unless block ^0 ^0 ^0 minecraft:air run return run tellraw @s {text:"Stand-in footprint must be clear air.",color:"red"}
execute positioned ^0 ^0 ^0 if entity @e[type=minecraft:item_display,tag=craftu.standin,distance=..0.2] run return run tellraw @s {text:"Stand-in already present.",color:"red"}
$execute store success score @s cf_place run summon minecraft:item_display ~ ~ ~ {Tags:["craftu.standin","craftu.standin.material_reducer","craftu.standin.solid"],Rotation:[$(yaw)f,0f],billboard:"fixed",item_display:"none",item:{id:"minecraft:paper",count:1,components:{"minecraft:item_model":"cinterforge:standin/material_reducer","minecraft:custom_data":{cinterforge:{kind:"education_standin",id:"material_reducer"}}}},transformation:{translation:[0f,0f,0f],left_rotation:[0f,0f,0f,1f],right_rotation:[0f,0f,0f,1f],scale:[1f,1f,1f]},view_range:3f}
execute if score @s cf_place matches 1 store success score @s cf_place run setblock ~ ~ ~ minecraft:barrier
execute unless score @s cf_place matches 1 run kill @e[type=minecraft:item_display,tag=craftu.standin.material_reducer,distance=..0.2]
execute if score @s cf_place matches 1 run item modify entity @s weapon.mainhand cinterforge:consume_one
