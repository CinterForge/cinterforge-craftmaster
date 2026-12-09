# Internal: @s is the temporary marker at the resolved block origin.
# The host FIFO receives only absolute integers; no coordinate syntax is reimplemented.
data modify storage cinterforge:construction pending set value [I;4,0,0,0]
execute store result storage cinterforge:construction pending[1] int 1 run data get entity @s Pos[0] 1
execute store result storage cinterforge:construction pending[2] int 1 run data get entity @s Pos[1] 1
execute store result storage cinterforge:construction pending[3] int 1 run data get entity @s Pos[2] 1
data modify storage cinterforge:construction requests append from storage cinterforge:construction pending
data remove storage cinterforge:construction pending
kill @s
return 1
