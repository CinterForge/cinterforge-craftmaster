execute unless entity @s[tag=cinterforge.cinter_initialized] run function cinterforge:cinter/init
execute unless entity @s[tag=cinterforge.cinter_initialized] run return 0
# Cinter is a controlled character; never enable native villager AI.
execute unless data entity @s {NoAI:1b} run data merge entity @s {NoAI:1b}
execute if data entity @s Offers.Recipes[{sell:{id:"minecraft:dropper",components:{"minecraft:custom_data":{cinterforge:{kind:"cinterforge"}}}}}] run data modify entity @s Offers.Recipes[{sell:{id:"minecraft:dropper",components:{"minecraft:custom_data":{cinterforge:{kind:"cinterforge"}}}}}].sell.id set value "minecraft:lectern"
effect give @s minecraft:invisibility 2 0 true
scoreboard players operation #owner cf_id = @s cf_id
scoreboard players set #found cf_id 0
execute as @e[type=minecraft:item_display,tag=cinterforge.cinter_visual,distance=..6] if score @s cf_id = #owner cf_id run scoreboard players set #found cf_id 1
execute if score #found cf_id matches 0 positioned ~ ~1 ~ summon minecraft:item_display run function cinterforge:cinter/init_visual
execute as @e[type=minecraft:item_display,tag=cinterforge.cinter_visual,distance=..6] if score @s cf_id = #owner cf_id unless data entity @s {teleport_duration:1} run data merge entity @s {teleport_duration:1}
execute positioned ~ ~1 ~ rotated as @s rotated ~ 0 as @e[type=minecraft:item_display,tag=cinterforge.cinter_visual,distance=..6] if score @s cf_id = #owner cf_id run tp @s ~ ~ ~ ~ ~
execute if entity @e[type=minecraft:item_display,tag=cinterforge.visual.cinterforge,distance=..5] if data entity @s Offers.Recipes[{uses:64}] run data modify entity @s Offers.Recipes[].uses set value 0
