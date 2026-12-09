# Check a single loaded block; only authored identities may acquire a display.
execute if block ~ ~ ~ minecraft:shulker_box if data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"collection"} align xyz positioned ~0.5 ~0.5 ~0.5 run function cinterforge:visual/attach_collection
execute if block ~ ~ ~ minecraft:chiseled_bookshelf if data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"magazine_rack"} align xyz positioned ~0.5 ~0.5 ~0.5 run function cinterforge:visual/attach_magazine_rack
execute if block ~ ~ ~ minecraft:dropper if data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"cinterforge"} align xyz positioned ~0.5 ~0.5 ~0.5 run function cinterforge:visual/attach_cinterforge
execute if block ~ ~ ~ minecraft:lectern if data block ~ ~ ~ components."minecraft:custom_data".cinterforge{kind:"cinterforge"} align xyz positioned ~0.5 ~0.5 ~0.5 run function cinterforge:visual/attach_cinterforge
