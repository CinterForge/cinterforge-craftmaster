# Construct the bound Story at absolute or native relative block coordinates.
execute unless data storage cinterforge:construction requests run return run tellraw @s {"text":"CraftMaster Java controller is not ready.","color":"red"}
$execute unless data storage cinterforge:construction {aliases:["$(story)"]} run return run tellraw @s {"text":"This Story is not bound to this world. Attach it in CraftMaster before starting Java.","color":"red"}
execute unless dimension minecraft:overworld run return run tellraw @s {"text":"Construct the Story in the Overworld.","color":"red"}
# Resolve coordinates in the caller's native command context, before the host sees them.
$execute store success storage cinterforge:construction accepted byte 1 positioned $(x) $(y) $(z) align xyz summon minecraft:marker run function cinterforge:construction/enqueue
execute if data storage cinterforge:construction {accepted:1b} run tellraw @s {"text":"Story construction request submitted to CraftMaster.","color":"gold"}
execute unless data storage cinterforge:construction {accepted:1b} run tellraw @s {"text":"Could not resolve construction origin.","color":"red"}
data remove storage cinterforge:construction accepted
