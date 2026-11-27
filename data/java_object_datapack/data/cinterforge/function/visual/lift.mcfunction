# Upgrade only previously tagged Rack/workbench displays. Existing block and inventory are untouched.
tp @s ~ ~1 ~
data modify entity @s transformation.translation set value [0f,-1f,0f]
tag @s add cinterforge.visual_lifted
