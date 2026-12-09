# Only remove the reserved upper collision block belonging to this display.
execute if entity @s[tag=cinterforge.arcade_upper] if block ~ ~1 ~ minecraft:barrier run setblock ~ ~1 ~ minecraft:air
kill @s
