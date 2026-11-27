# Executed at the backing block center as its owned visual.
execute unless block ~ ~ ~ minecraft:dropper unless block ~ ~ ~ minecraft:lectern run return run function cinterforge:visual/remove_cinterforge
execute unless data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"cinterforge"} run return run function cinterforge:visual/remove_cinterforge
# Reserve the upper cell only when it is air. Existing non-air blocks are never overwritten.
execute unless entity @s[tag=cinterforge.arcade_upper] unless block ~ ~1 ~ minecraft:air run return run kill @s
execute if block ~ ~1 ~ minecraft:air run setblock ~ ~1 ~ minecraft:barrier
execute unless block ~ ~1 ~ minecraft:barrier run return run kill @s
tag @s add cinterforge.arcade_upper
execute if block ~ ~ ~ minecraft:dropper unless data block ~ ~ ~ Items[0] unless data block ~ ~ ~ LootTable run function cinterforge:visual/upgrade_cinterforge
execute if block ~ ~ ~ minecraft:dropper[facing=north] unless data entity @s {Rotation:[180f,0f]} run data merge entity @s {Rotation:[180f,0f]}
execute if block ~ ~ ~ minecraft:dropper[facing=south] unless data entity @s {Rotation:[0f,0f]} run data merge entity @s {Rotation:[0f,0f]}
execute if block ~ ~ ~ minecraft:dropper[facing=east] unless data entity @s {Rotation:[270f,0f]} run data merge entity @s {Rotation:[270f,0f]}
execute if block ~ ~ ~ minecraft:dropper[facing=west] unless data entity @s {Rotation:[90f,0f]} run data merge entity @s {Rotation:[90f,0f]}
execute if block ~ ~ ~ minecraft:lectern[facing=north] unless data entity @s {Rotation:[180f,0f]} run data merge entity @s {Rotation:[180f,0f]}
execute if block ~ ~ ~ minecraft:lectern[facing=south] unless data entity @s {Rotation:[0f,0f]} run data merge entity @s {Rotation:[0f,0f]}
execute if block ~ ~ ~ minecraft:lectern[facing=east] unless data entity @s {Rotation:[270f,0f]} run data merge entity @s {Rotation:[270f,0f]}
execute if block ~ ~ ~ minecraft:lectern[facing=west] unless data entity @s {Rotation:[90f,0f]} run data merge entity @s {Rotation:[90f,0f]}
