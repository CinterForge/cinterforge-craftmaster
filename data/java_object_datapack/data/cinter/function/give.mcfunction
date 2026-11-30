data remove storage cinterforge:public_give request
$data modify storage cinterforge:public_give request set from storage cinterforge:public_give items."$(item)"
execute unless data storage cinterforge:public_give request run tellraw @s {"text":"Unknown item. Use /function cinter:help or the CraftU directory."}
execute if data storage cinterforge:public_give request run function cinterforge:give/dispatch with storage cinterforge:public_give request
