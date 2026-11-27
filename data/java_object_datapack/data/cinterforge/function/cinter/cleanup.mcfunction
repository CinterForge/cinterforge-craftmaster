scoreboard players operation #owner cf_id = @s cf_id
scoreboard players set #found cf_id 0
execute as @e[type=minecraft:villager,tag=cinterforge.cinter,distance=..6] if score @s cf_id = #owner cf_id run scoreboard players set #found cf_id 1
execute if score #found cf_id matches 0 run kill @s
