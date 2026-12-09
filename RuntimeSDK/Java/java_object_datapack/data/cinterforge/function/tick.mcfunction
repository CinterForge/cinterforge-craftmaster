execute as @e[type=minecraft:villager,tag=cinterforge.cinter] at @s run function cinterforge:cinter/sync
execute as @e[type=minecraft:item_display,tag=cinterforge.cinter_visual] at @s run function cinterforge:cinter/cleanup
execute as @e[type=minecraft:item_display,tag=cinterforge.visual.collection] at @s run function cinterforge:visual/update_collection
execute as @e[type=minecraft:item_display,tag=cinterforge.visual.magazine_rack] at @s unless entity @s[tag=cinterforge.visual_lifted] run function cinterforge:visual/lift
execute as @e[type=minecraft:item_display,tag=cinterforge.visual.magazine_rack] at @s positioned ~ ~-1 ~ run function cinterforge:visual/update_magazine_rack
execute as @e[type=minecraft:item_display,tag=cinterforge.visual.cinterforge] at @s unless entity @s[tag=cinterforge.visual_lifted] run function cinterforge:visual/lift
execute as @e[type=minecraft:item_display,tag=cinterforge.visual.cinterforge] at @s positioned ~ ~-1 ~ run function cinterforge:visual/update_cinterforge
execute as @a[tag=cinterforge.visual_pending] at @s run function cinterforge:visual/attach
# Faculty lectern skins must not survive removal of their native job site.
execute as @e[type=minecraft:item_display,tag=craftu.lectern] at @s unless block ~ ~ ~ minecraft:lectern run kill @s
execute as @e[type=minecraft:item_display,tag=craftu.lectern] at @s unless data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"craftu_workstation"} run kill @s
execute as @e[type=minecraft:item_display,tag=craftu.standin.solid] at @s unless block ~ ~ ~ minecraft:barrier run kill @s
