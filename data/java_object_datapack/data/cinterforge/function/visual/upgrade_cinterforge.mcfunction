# Upgrade an empty, explicitly tagged legacy arcade base only. Called after upper-space validation.
execute unless block ~ ~ ~ minecraft:dropper run return 0
execute unless data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"cinterforge"} run return 0
execute if items block ~ ~ ~ container.* * run return 0
execute if data block ~ ~ ~ Items[0] run return 0
execute if data block ~ ~ ~ LootTable run return 0
execute if data block ~ ~ ~ loot_table run return 0
data modify storage cinterforge:visual legacy_components set from block ~ ~ ~ components
execute if block ~ ~ ~ minecraft:dropper[facing=north] run setblock ~ ~ ~ minecraft:lectern[facing=north]
execute if block ~ ~ ~ minecraft:dropper[facing=south] run setblock ~ ~ ~ minecraft:lectern[facing=south]
execute if block ~ ~ ~ minecraft:dropper[facing=east] run setblock ~ ~ ~ minecraft:lectern[facing=east]
execute if block ~ ~ ~ minecraft:dropper[facing=west] run setblock ~ ~ ~ minecraft:lectern[facing=west]
execute if block ~ ~ ~ minecraft:dropper run setblock ~ ~ ~ minecraft:lectern[facing=south]
execute if block ~ ~ ~ minecraft:lectern run data modify block ~ ~ ~ components set from storage cinterforge:visual legacy_components
data remove storage cinterforge:visual legacy_components
