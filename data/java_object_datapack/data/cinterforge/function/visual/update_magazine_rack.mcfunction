execute unless block ~ ~ ~ minecraft:chiseled_bookshelf run return run kill @s
execute unless data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"magazine_rack"} run return run kill @s
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[facing=north] unless data entity @s {Rotation:[180f,0f]} run data merge entity @s {Rotation:[180f,0f]}
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[facing=south] unless data entity @s {Rotation:[0f,0f]} run data merge entity @s {Rotation:[0f,0f]}
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[facing=east] unless data entity @s {Rotation:[270f,0f]} run data merge entity @s {Rotation:[270f,0f]}
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[facing=west] unless data entity @s {Rotation:[90f,0f]} run data merge entity @s {Rotation:[90f,0f]}
scoreboard players set @s cf_visual 0
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[slot_0_occupied=true] run scoreboard players add @s cf_visual 1
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[slot_1_occupied=true] run scoreboard players add @s cf_visual 2
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[slot_2_occupied=true] run scoreboard players add @s cf_visual 4
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[slot_3_occupied=true] run scoreboard players add @s cf_visual 8
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[slot_4_occupied=true] run scoreboard players add @s cf_visual 16
execute if block ~ ~ ~ minecraft:chiseled_bookshelf[slot_5_occupied=true] run scoreboard players add @s cf_visual 32
execute if score @s cf_visual = @s cf_last run return 0
execute store result storage cinterforge:visual mask int 1 run scoreboard players get @s cf_visual
function cinterforge:visual/model_magazine_rack with storage cinterforge:visual
scoreboard players operation @s cf_last = @s cf_visual
