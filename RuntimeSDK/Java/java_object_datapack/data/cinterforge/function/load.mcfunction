# Never carry a fixture construction authorization across reload/startup.
data remove storage cinterforge:testgrounds armed
scoreboard objectives add cf_place dummy
scoreboard objectives add cf_id dummy
scoreboard objectives add cf_visual dummy
scoreboard objectives add cf_last dummy
scoreboard objectives add cf_ray dummy

# Public item aliases (built-in Lobby Essentials).
data modify storage cinterforge:public_give items set value {}
data modify storage cinterforge:public_give items."all" set value {"command":"function cinterforge:give/all"}
data modify storage cinterforge:public_give items."arcade" set value {"command":"function cinterforge:give/cinterforge"}
data modify storage cinterforge:public_give items."binder" set value {"command":"function cinterforge:give/binder"}
data modify storage cinterforge:public_give items."card" set value {"command":"function cinterforge:give/card"}
data modify storage cinterforge:public_give items."cinter" set value {"command":"function cinterforge:give/cinter_spawn_egg"}
data modify storage cinterforge:public_give items."collection" set value {"command":"function cinterforge:give/collection"}
data modify storage cinterforge:public_give items."lectern" set value {"command":"give @s minecraft:lectern 1"}
data modify storage cinterforge:public_give items."novel" set value {"command":"function cinterforge:give/graphic_novel"}
data modify storage cinterforge:public_give items."rack" set value {"command":"function cinterforge:give/magazine_rack"}
data modify storage cinterforge:public_give items."terminal" set value {"command":"function cinterforge:give/terminal_1"}
data modify storage cinterforge:public_give items."terminal 1" set value {"command":"function cinterforge:give/terminal_1"}
data modify storage cinterforge:public_give items."terminal 2" set value {"command":"function cinterforge:give/terminal_2"}
data modify storage cinterforge:public_give items."terminal 3" set value {"command":"function cinterforge:give/terminal_3"}
data modify storage cinterforge:public_give items."terminal 4" set value {"command":"function cinterforge:give/terminal_4"}
data modify storage cinterforge:public_give items."terminal lg" set value {"command":"function cinterforge:give/terminal_lg"}
data modify storage cinterforge:public_give items."terminal med" set value {"command":"function cinterforge:give/terminal_med"}
data modify storage cinterforge:public_give items."terminal sm" set value {"command":"function cinterforge:give/terminal_sm"}
data modify storage cinterforge:public_give items."terminal xl" set value {"command":"function cinterforge:give/terminal_xl"}
