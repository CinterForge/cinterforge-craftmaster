execute unless block ~ ~ ~ minecraft:shulker_box run return run kill @s
execute unless data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"collection"} run return run kill @s
execute unless data entity @s {Rotation:[0f,0f]} run data merge entity @s {Rotation:[0f,0f]}
scoreboard players set @s cf_visual 0
execute if items block ~ ~ ~ container.0 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.1 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.2 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.3 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.4 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.5 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.6 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.7 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.8 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.9 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.10 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.11 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.12 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.13 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.14 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.15 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.16 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.17 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.18 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.19 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.20 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.21 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.22 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.23 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.24 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.25 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if items block ~ ~ ~ container.26 minecraft:bundle[minecraft:custom_data~{cinterforge:{kind:"binder"}}] run scoreboard players add @s cf_visual 1
execute if score @s cf_visual matches 4.. run scoreboard players set @s cf_visual 4
execute if score @s cf_visual = @s cf_last run return 0
execute store result storage cinterforge:visual mask int 1 run scoreboard players get @s cf_visual
function cinterforge:visual/model_collection with storage cinterforge:visual
scoreboard players operation @s cf_last = @s cf_visual
