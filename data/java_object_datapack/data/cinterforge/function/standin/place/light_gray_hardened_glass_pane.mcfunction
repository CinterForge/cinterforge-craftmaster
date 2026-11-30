execute unless items entity @s weapon.mainhand minecraft:paper[minecraft:custom_data~{cinterforge:{kind:"education_standin",id:"light_gray_hardened_glass_pane"}}] run return run tellraw @s {text:"Hold the matching CraftU stand-in in your main hand.",color:"red"}
execute if entity @s[y_rotation=-45..45] align xyz positioned ~0.5 ~0.5 ~0.5 rotated 0 0 run return run function cinterforge:standin/mount/light_gray_hardened_glass_pane {yaw:0}
execute if entity @s[y_rotation=45..135] align xyz positioned ~0.5 ~0.5 ~0.5 rotated 90 0 run return run function cinterforge:standin/mount/light_gray_hardened_glass_pane {yaw:90}
execute if entity @s[y_rotation=-135..-45] align xyz positioned ~0.5 ~0.5 ~0.5 rotated -90 0 run return run function cinterforge:standin/mount/light_gray_hardened_glass_pane {yaw:-90}
execute if entity @s[y_rotation=135..180] align xyz positioned ~0.5 ~0.5 ~0.5 rotated 180 0 run return run function cinterforge:standin/mount/light_gray_hardened_glass_pane {yaw:180}
execute if entity @s[y_rotation=-180..-135] align xyz positioned ~0.5 ~0.5 ~0.5 rotated 180 0 run return run function cinterforge:standin/mount/light_gray_hardened_glass_pane {yaw:180}
