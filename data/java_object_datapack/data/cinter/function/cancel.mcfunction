execute unless data storage cinterforge:construction requests run return run tellraw @s {"text":"CraftMaster Java controller is not ready.","color":"red"}
data modify storage cinterforge:construction requests append value [I;3,0,0,0]
tellraw @s {"text":"Construction request submitted to CraftMaster.","color":"gold"}
