scoreboard objectives add cf_place dummy
scoreboard objectives add cf_id dummy
scoreboard objectives add cf_visual dummy
scoreboard objectives add cf_last dummy
scoreboard objectives add cf_ray dummy

# Public item aliases (authored CraftU item-artwork.json public_give).
data modify storage cinterforge:public_give items set value {}
data modify storage cinterforge:public_give items."agent" set value {"command":"function cinterforge:standin/give/education_agent"}
data modify storage cinterforge:public_give items."agent egg" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/agent_spawn_egg\",minecraft:custom_name={\"text\":\"Agent Spawn Egg\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"agent_spawn_egg\"}}] 1"}
data modify storage cinterforge:public_give items."all" set value {"command":"function cinterforge:give/all"}
data modify storage cinterforge:public_give items."allow" set value {"command":"function cinterforge:standin/give/allow_block"}
data modify storage cinterforge:public_give items."antidote" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/antidote\",minecraft:custom_name={\"text\":\"Antidote\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"antidote\"}}] 1"}
data modify storage cinterforge:public_give items."arcade" set value {"command":"function cinterforge:give/cinterforge"}
data modify storage cinterforge:public_give items."arrow_of_decay" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/arrow_of_decay\",minecraft:custom_name={\"text\":\"Arrow of Decay\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"arrow_of_decay\"}}] 1"}
data modify storage cinterforge:public_give items."balloon black" set value {"command":"function cinterforge:standin/give/black_balloon"}
data modify storage cinterforge:public_give items."balloon blue" set value {"command":"function cinterforge:standin/give/blue_balloon"}
data modify storage cinterforge:public_give items."balloon brown" set value {"command":"function cinterforge:standin/give/brown_balloon"}
data modify storage cinterforge:public_give items."balloon cyan" set value {"command":"function cinterforge:standin/give/cyan_balloon"}
data modify storage cinterforge:public_give items."balloon gray" set value {"command":"function cinterforge:standin/give/gray_balloon"}
data modify storage cinterforge:public_give items."balloon green" set value {"command":"function cinterforge:standin/give/green_balloon"}
data modify storage cinterforge:public_give items."balloon light_blue" set value {"command":"function cinterforge:standin/give/light_blue_balloon"}
data modify storage cinterforge:public_give items."balloon light_gray" set value {"command":"function cinterforge:standin/give/light_gray_balloon"}
data modify storage cinterforge:public_give items."balloon lime" set value {"command":"function cinterforge:standin/give/lime_balloon"}
data modify storage cinterforge:public_give items."balloon magenta" set value {"command":"function cinterforge:standin/give/magenta_balloon"}
data modify storage cinterforge:public_give items."balloon orange" set value {"command":"function cinterforge:standin/give/orange_balloon"}
data modify storage cinterforge:public_give items."balloon pink" set value {"command":"function cinterforge:standin/give/pink_balloon"}
data modify storage cinterforge:public_give items."balloon purple" set value {"command":"function cinterforge:standin/give/purple_balloon"}
data modify storage cinterforge:public_give items."balloon red" set value {"command":"function cinterforge:standin/give/red_balloon"}
data modify storage cinterforge:public_give items."balloon white" set value {"command":"function cinterforge:standin/give/white_balloon"}
data modify storage cinterforge:public_give items."balloon yellow" set value {"command":"function cinterforge:standin/give/yellow_balloon"}
data modify storage cinterforge:public_give items."binder" set value {"command":"function cinterforge:give/binder"}
data modify storage cinterforge:public_give items."bleach" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/bleach\",minecraft:custom_name={\"text\":\"Bleach\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"bleach\"}}] 1"}
data modify storage cinterforge:public_give items."border" set value {"command":"function cinterforge:standin/give/border_block"}
data modify storage cinterforge:public_give items."camera" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/camera\",minecraft:custom_name={\"text\":\"Camera\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"camera\"}}] 1"}
data modify storage cinterforge:public_give items."camera education" set value {"command":"function cinterforge:standin/give/education_camera"}
data modify storage cinterforge:public_give items."card" set value {"command":"function cinterforge:give/card"}
data modify storage cinterforge:public_give items."cauldron dyed" set value {"command":"function cinterforge:standin/give/dyed_water_cauldron"}
data modify storage cinterforge:public_give items."cauldron potion" set value {"command":"function cinterforge:standin/give/potion_cauldron"}
data modify storage cinterforge:public_give items."chalkboard" set value {"command":"function cinterforge:standin/give/board"}
data modify storage cinterforge:public_give items."chalkboard poster" set value {"command":"function cinterforge:standin/give/poster"}
data modify storage cinterforge:public_give items."chalkboard slate" set value {"command":"function cinterforge:standin/give/slate"}
data modify storage cinterforge:public_give items."cinter" set value {"command":"function cinterforge:give/cinter_spawn_egg"}
data modify storage cinterforge:public_give items."collection" set value {"command":"function cinterforge:give/collection"}
data modify storage cinterforge:public_give items."compound aluminum_oxide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/aluminum_oxide_compound\",minecraft:custom_name={\"text\":\"Aluminum Oxide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"aluminum_oxide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound ammonia" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/ammonia_compound\",minecraft:custom_name={\"text\":\"Ammonia Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"ammonia_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound barium_sulfate" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/barium_sulfate_compound\",minecraft:custom_name={\"text\":\"Barium Sulfate Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"barium_sulfate_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound benzene" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/benzene_compound\",minecraft:custom_name={\"text\":\"Benzene Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"benzene_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound boron_trioxide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/boron_trioxide_compound\",minecraft:custom_name={\"text\":\"Boron Trioxide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"boron_trioxide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound calcium_bromide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/calcium_bromide_compound\",minecraft:custom_name={\"text\":\"Calcium Bromide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"calcium_bromide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound calcium_chloride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/calcium_chloride_compound\",minecraft:custom_name={\"text\":\"Calcium Chloride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"calcium_chloride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound cerium_chloride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/cerium_chloride_compound\",minecraft:custom_name={\"text\":\"Cerium Chloride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"cerium_chloride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound crude_oil" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/crude_oil_compound\",minecraft:custom_name={\"text\":\"Crude Oil Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"crude_oil_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound glue" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/glue_compound\",minecraft:custom_name={\"text\":\"Glue Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"glue_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound hydrogen_peroxide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/hydrogen_peroxide_compound\",minecraft:custom_name={\"text\":\"Hydrogen Peroxide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"hydrogen_peroxide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound iron_sulfide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/iron_sulfide_compound\",minecraft:custom_name={\"text\":\"Iron Sulfide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"iron_sulfide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound latex" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/latex_compound\",minecraft:custom_name={\"text\":\"Latex Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"latex_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound lithium_hydride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/lithium_hydride_compound\",minecraft:custom_name={\"text\":\"Lithium Hydride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"lithium_hydride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound luminol" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/luminol_compound\",minecraft:custom_name={\"text\":\"Luminol Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"luminol_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound magnesium_nitrate" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/magnesium_nitrate_compound\",minecraft:custom_name={\"text\":\"Magnesium Nitrate Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"magnesium_nitrate_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound magnesium_oxide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/magnesium_oxide_compound\",minecraft:custom_name={\"text\":\"Magnesium Oxide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"magnesium_oxide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound mercuric_chloride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/mercuric_chloride_compound\",minecraft:custom_name={\"text\":\"Mercuric Chloride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"mercuric_chloride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound polyethylene" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/polyethylene_compound\",minecraft:custom_name={\"text\":\"Polyethylene Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"polyethylene_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound potassium_chloride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/potassium_chloride_compound\",minecraft:custom_name={\"text\":\"Potassium Chloride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"potassium_chloride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound potassium_iodide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/potassium_iodide_compound\",minecraft:custom_name={\"text\":\"Potassium Iodide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"potassium_iodide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound soap" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/soap_compound\",minecraft:custom_name={\"text\":\"Soap Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"soap_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sodium_acetate" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sodium_acetate_compound\",minecraft:custom_name={\"text\":\"Sodium Acetate Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sodium_acetate_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sodium_chloride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sodium_chloride_compound\",minecraft:custom_name={\"text\":\"Sodium Chloride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sodium_chloride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sodium_fluoride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sodium_fluoride_compound\",minecraft:custom_name={\"text\":\"Sodium Fluoride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sodium_fluoride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sodium_hydride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sodium_hydride_compound\",minecraft:custom_name={\"text\":\"Sodium Hydride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sodium_hydride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sodium_hydroxide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sodium_hydroxide_compound\",minecraft:custom_name={\"text\":\"Lye Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sodium_hydroxide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sodium_hypochlorite" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sodium_hypochlorite_compound\",minecraft:custom_name={\"text\":\"Hypochlorite Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sodium_hypochlorite_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sodium_oxide" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sodium_oxide_compound\",minecraft:custom_name={\"text\":\"Sodium Oxide Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sodium_oxide_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound sulfate" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/sulfate_compound\",minecraft:custom_name={\"text\":\"Sulfate Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"sulfate_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound tungsten_chloride" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/tungsten_chloride_compound\",minecraft:custom_name={\"text\":\"Tungsten Chloride Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"tungsten_chloride_compound\"}}] 1"}
data modify storage cinterforge:public_give items."compound water" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/water_compound\",minecraft:custom_name={\"text\":\"Water Compound\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"water_compound\"}}] 1"}
data modify storage cinterforge:public_give items."constructor" set value {"command":"function cinterforge:standin/give/element_constructor"}
data modify storage cinterforge:public_give items."creator" set value {"command":"function cinterforge:standin/give/compound_creator"}
data modify storage cinterforge:public_give items."deny" set value {"command":"function cinterforge:standin/give/deny_block"}
data modify storage cinterforge:public_give items."element actinium" set value {"command":"function cinterforge:standin/give/element_89"}
data modify storage cinterforge:public_give items."element aluminum" set value {"command":"function cinterforge:standin/give/element_13"}
data modify storage cinterforge:public_give items."element americium" set value {"command":"function cinterforge:standin/give/element_95"}
data modify storage cinterforge:public_give items."element antimony" set value {"command":"function cinterforge:standin/give/element_51"}
data modify storage cinterforge:public_give items."element argon" set value {"command":"function cinterforge:standin/give/element_18"}
data modify storage cinterforge:public_give items."element arsenic" set value {"command":"function cinterforge:standin/give/element_33"}
data modify storage cinterforge:public_give items."element astatine" set value {"command":"function cinterforge:standin/give/element_85"}
data modify storage cinterforge:public_give items."element barium" set value {"command":"function cinterforge:standin/give/element_56"}
data modify storage cinterforge:public_give items."element berkelium" set value {"command":"function cinterforge:standin/give/element_97"}
data modify storage cinterforge:public_give items."element beryllium" set value {"command":"function cinterforge:standin/give/element_4"}
data modify storage cinterforge:public_give items."element bismuth" set value {"command":"function cinterforge:standin/give/element_83"}
data modify storage cinterforge:public_give items."element bohrium" set value {"command":"function cinterforge:standin/give/element_107"}
data modify storage cinterforge:public_give items."element boron" set value {"command":"function cinterforge:standin/give/element_5"}
data modify storage cinterforge:public_give items."element bromine" set value {"command":"function cinterforge:standin/give/element_35"}
data modify storage cinterforge:public_give items."element cadmium" set value {"command":"function cinterforge:standin/give/element_48"}
data modify storage cinterforge:public_give items."element calcium" set value {"command":"function cinterforge:standin/give/element_20"}
data modify storage cinterforge:public_give items."element californium" set value {"command":"function cinterforge:standin/give/element_98"}
data modify storage cinterforge:public_give items."element carbon" set value {"command":"function cinterforge:standin/give/element_6"}
data modify storage cinterforge:public_give items."element cerium" set value {"command":"function cinterforge:standin/give/element_58"}
data modify storage cinterforge:public_give items."element cesium" set value {"command":"function cinterforge:standin/give/element_55"}
data modify storage cinterforge:public_give items."element chlorine" set value {"command":"function cinterforge:standin/give/element_17"}
data modify storage cinterforge:public_give items."element chromium" set value {"command":"function cinterforge:standin/give/element_24"}
data modify storage cinterforge:public_give items."element cobalt" set value {"command":"function cinterforge:standin/give/element_27"}
data modify storage cinterforge:public_give items."element copernicium" set value {"command":"function cinterforge:standin/give/element_112"}
data modify storage cinterforge:public_give items."element copper" set value {"command":"function cinterforge:standin/give/element_29"}
data modify storage cinterforge:public_give items."element curium" set value {"command":"function cinterforge:standin/give/element_96"}
data modify storage cinterforge:public_give items."element darmstadtium" set value {"command":"function cinterforge:standin/give/element_110"}
data modify storage cinterforge:public_give items."element dubnium" set value {"command":"function cinterforge:standin/give/element_105"}
data modify storage cinterforge:public_give items."element dysprosium" set value {"command":"function cinterforge:standin/give/element_66"}
data modify storage cinterforge:public_give items."element einsteinium" set value {"command":"function cinterforge:standin/give/element_99"}
data modify storage cinterforge:public_give items."element erbium" set value {"command":"function cinterforge:standin/give/element_68"}
data modify storage cinterforge:public_give items."element europium" set value {"command":"function cinterforge:standin/give/element_63"}
data modify storage cinterforge:public_give items."element fermium" set value {"command":"function cinterforge:standin/give/element_100"}
data modify storage cinterforge:public_give items."element flerovium" set value {"command":"function cinterforge:standin/give/element_114"}
data modify storage cinterforge:public_give items."element fluorine" set value {"command":"function cinterforge:standin/give/element_9"}
data modify storage cinterforge:public_give items."element francium" set value {"command":"function cinterforge:standin/give/element_87"}
data modify storage cinterforge:public_give items."element gadolinium" set value {"command":"function cinterforge:standin/give/element_64"}
data modify storage cinterforge:public_give items."element gallium" set value {"command":"function cinterforge:standin/give/element_31"}
data modify storage cinterforge:public_give items."element germanium" set value {"command":"function cinterforge:standin/give/element_32"}
data modify storage cinterforge:public_give items."element gold" set value {"command":"function cinterforge:standin/give/element_79"}
data modify storage cinterforge:public_give items."element hafnium" set value {"command":"function cinterforge:standin/give/element_72"}
data modify storage cinterforge:public_give items."element hassium" set value {"command":"function cinterforge:standin/give/element_108"}
data modify storage cinterforge:public_give items."element helium" set value {"command":"function cinterforge:standin/give/element_2"}
data modify storage cinterforge:public_give items."element holmium" set value {"command":"function cinterforge:standin/give/element_67"}
data modify storage cinterforge:public_give items."element hydrogen" set value {"command":"function cinterforge:standin/give/element_1"}
data modify storage cinterforge:public_give items."element indium" set value {"command":"function cinterforge:standin/give/element_49"}
data modify storage cinterforge:public_give items."element iodine" set value {"command":"function cinterforge:standin/give/element_53"}
data modify storage cinterforge:public_give items."element iridium" set value {"command":"function cinterforge:standin/give/element_77"}
data modify storage cinterforge:public_give items."element iron" set value {"command":"function cinterforge:standin/give/element_26"}
data modify storage cinterforge:public_give items."element krypton" set value {"command":"function cinterforge:standin/give/element_36"}
data modify storage cinterforge:public_give items."element lanthanum" set value {"command":"function cinterforge:standin/give/element_57"}
data modify storage cinterforge:public_give items."element lawrencium" set value {"command":"function cinterforge:standin/give/element_103"}
data modify storage cinterforge:public_give items."element lead" set value {"command":"function cinterforge:standin/give/element_82"}
data modify storage cinterforge:public_give items."element lithium" set value {"command":"function cinterforge:standin/give/element_3"}
data modify storage cinterforge:public_give items."element livermorium" set value {"command":"function cinterforge:standin/give/element_116"}
data modify storage cinterforge:public_give items."element lutetium" set value {"command":"function cinterforge:standin/give/element_71"}
data modify storage cinterforge:public_give items."element magnesium" set value {"command":"function cinterforge:standin/give/element_12"}
data modify storage cinterforge:public_give items."element manganese" set value {"command":"function cinterforge:standin/give/element_25"}
data modify storage cinterforge:public_give items."element meitnerium" set value {"command":"function cinterforge:standin/give/element_109"}
data modify storage cinterforge:public_give items."element mendelevium" set value {"command":"function cinterforge:standin/give/element_101"}
data modify storage cinterforge:public_give items."element mercury" set value {"command":"function cinterforge:standin/give/element_80"}
data modify storage cinterforge:public_give items."element molybdenum" set value {"command":"function cinterforge:standin/give/element_42"}
data modify storage cinterforge:public_give items."element moscovium" set value {"command":"function cinterforge:standin/give/element_115"}
data modify storage cinterforge:public_give items."element neodymium" set value {"command":"function cinterforge:standin/give/element_60"}
data modify storage cinterforge:public_give items."element neon" set value {"command":"function cinterforge:standin/give/element_10"}
data modify storage cinterforge:public_give items."element neptunium" set value {"command":"function cinterforge:standin/give/element_93"}
data modify storage cinterforge:public_give items."element nickel" set value {"command":"function cinterforge:standin/give/element_28"}
data modify storage cinterforge:public_give items."element nihonium" set value {"command":"function cinterforge:standin/give/element_113"}
data modify storage cinterforge:public_give items."element niobium" set value {"command":"function cinterforge:standin/give/element_41"}
data modify storage cinterforge:public_give items."element nitrogen" set value {"command":"function cinterforge:standin/give/element_7"}
data modify storage cinterforge:public_give items."element nobelium" set value {"command":"function cinterforge:standin/give/element_102"}
data modify storage cinterforge:public_give items."element oganesson" set value {"command":"function cinterforge:standin/give/element_118"}
data modify storage cinterforge:public_give items."element osmium" set value {"command":"function cinterforge:standin/give/element_76"}
data modify storage cinterforge:public_give items."element oxygen" set value {"command":"function cinterforge:standin/give/element_8"}
data modify storage cinterforge:public_give items."element palladium" set value {"command":"function cinterforge:standin/give/element_46"}
data modify storage cinterforge:public_give items."element phosphorus" set value {"command":"function cinterforge:standin/give/element_15"}
data modify storage cinterforge:public_give items."element platinum" set value {"command":"function cinterforge:standin/give/element_78"}
data modify storage cinterforge:public_give items."element plutonium" set value {"command":"function cinterforge:standin/give/element_94"}
data modify storage cinterforge:public_give items."element polonium" set value {"command":"function cinterforge:standin/give/element_84"}
data modify storage cinterforge:public_give items."element potassium" set value {"command":"function cinterforge:standin/give/element_19"}
data modify storage cinterforge:public_give items."element praseodymium" set value {"command":"function cinterforge:standin/give/element_59"}
data modify storage cinterforge:public_give items."element promethium" set value {"command":"function cinterforge:standin/give/element_61"}
data modify storage cinterforge:public_give items."element protactinium" set value {"command":"function cinterforge:standin/give/element_91"}
data modify storage cinterforge:public_give items."element radium" set value {"command":"function cinterforge:standin/give/element_88"}
data modify storage cinterforge:public_give items."element radon" set value {"command":"function cinterforge:standin/give/element_86"}
data modify storage cinterforge:public_give items."element rhenium" set value {"command":"function cinterforge:standin/give/element_75"}
data modify storage cinterforge:public_give items."element rhodium" set value {"command":"function cinterforge:standin/give/element_45"}
data modify storage cinterforge:public_give items."element roentgenium" set value {"command":"function cinterforge:standin/give/element_111"}
data modify storage cinterforge:public_give items."element rubidium" set value {"command":"function cinterforge:standin/give/element_37"}
data modify storage cinterforge:public_give items."element ruthenium" set value {"command":"function cinterforge:standin/give/element_44"}
data modify storage cinterforge:public_give items."element rutherfordium" set value {"command":"function cinterforge:standin/give/element_104"}
data modify storage cinterforge:public_give items."element samarium" set value {"command":"function cinterforge:standin/give/element_62"}
data modify storage cinterforge:public_give items."element scandium" set value {"command":"function cinterforge:standin/give/element_21"}
data modify storage cinterforge:public_give items."element seaborgium" set value {"command":"function cinterforge:standin/give/element_106"}
data modify storage cinterforge:public_give items."element selenium" set value {"command":"function cinterforge:standin/give/element_34"}
data modify storage cinterforge:public_give items."element silicon" set value {"command":"function cinterforge:standin/give/element_14"}
data modify storage cinterforge:public_give items."element silver" set value {"command":"function cinterforge:standin/give/element_47"}
data modify storage cinterforge:public_give items."element sodium" set value {"command":"function cinterforge:standin/give/element_11"}
data modify storage cinterforge:public_give items."element strontium" set value {"command":"function cinterforge:standin/give/element_38"}
data modify storage cinterforge:public_give items."element sulfur" set value {"command":"function cinterforge:standin/give/element_16"}
data modify storage cinterforge:public_give items."element tantalum" set value {"command":"function cinterforge:standin/give/element_73"}
data modify storage cinterforge:public_give items."element technetium" set value {"command":"function cinterforge:standin/give/element_43"}
data modify storage cinterforge:public_give items."element tellurium" set value {"command":"function cinterforge:standin/give/element_52"}
data modify storage cinterforge:public_give items."element tennessine" set value {"command":"function cinterforge:standin/give/element_117"}
data modify storage cinterforge:public_give items."element terbium" set value {"command":"function cinterforge:standin/give/element_65"}
data modify storage cinterforge:public_give items."element thallium" set value {"command":"function cinterforge:standin/give/element_81"}
data modify storage cinterforge:public_give items."element thorium" set value {"command":"function cinterforge:standin/give/element_90"}
data modify storage cinterforge:public_give items."element thulium" set value {"command":"function cinterforge:standin/give/element_69"}
data modify storage cinterforge:public_give items."element tin" set value {"command":"function cinterforge:standin/give/element_50"}
data modify storage cinterforge:public_give items."element titanium" set value {"command":"function cinterforge:standin/give/element_22"}
data modify storage cinterforge:public_give items."element tungsten" set value {"command":"function cinterforge:standin/give/element_74"}
data modify storage cinterforge:public_give items."element unknown" set value {"command":"function cinterforge:standin/give/element_0"}
data modify storage cinterforge:public_give items."element uranium" set value {"command":"function cinterforge:standin/give/element_92"}
data modify storage cinterforge:public_give items."element vanadium" set value {"command":"function cinterforge:standin/give/element_23"}
data modify storage cinterforge:public_give items."element xenon" set value {"command":"function cinterforge:standin/give/element_54"}
data modify storage cinterforge:public_give items."element ytterbium" set value {"command":"function cinterforge:standin/give/element_70"}
data modify storage cinterforge:public_give items."element yttrium" set value {"command":"function cinterforge:standin/give/element_39"}
data modify storage cinterforge:public_give items."element zinc" set value {"command":"function cinterforge:standin/give/element_30"}
data modify storage cinterforge:public_give items."element zirconium" set value {"command":"function cinterforge:standin/give/element_40"}
data modify storage cinterforge:public_give items."elixir" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/elixir\",minecraft:custom_name={\"text\":\"Elixir\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"elixir\"}}] 1"}
data modify storage cinterforge:public_give items."eye_drops" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/eye_drops\",minecraft:custom_name={\"text\":\"Eye Drops\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"eye_drops\"}}] 1"}
data modify storage cinterforge:public_give items."garbage" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/garbage\",minecraft:custom_name={\"text\":\"Garbage\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"garbage\"}}] 1"}
data modify storage cinterforge:public_give items."glass" set value {"command":"function cinterforge:standin/give/hardened_glass"}
data modify storage cinterforge:public_give items."glass black" set value {"command":"function cinterforge:standin/give/black_hardened_glass"}
data modify storage cinterforge:public_give items."glass blue" set value {"command":"function cinterforge:standin/give/blue_hardened_glass"}
data modify storage cinterforge:public_give items."glass brown" set value {"command":"function cinterforge:standin/give/brown_hardened_glass"}
data modify storage cinterforge:public_give items."glass cyan" set value {"command":"function cinterforge:standin/give/cyan_hardened_glass"}
data modify storage cinterforge:public_give items."glass gray" set value {"command":"function cinterforge:standin/give/gray_hardened_glass"}
data modify storage cinterforge:public_give items."glass green" set value {"command":"function cinterforge:standin/give/green_hardened_glass"}
data modify storage cinterforge:public_give items."glass light_blue" set value {"command":"function cinterforge:standin/give/light_blue_hardened_glass"}
data modify storage cinterforge:public_give items."glass light_gray" set value {"command":"function cinterforge:standin/give/light_gray_hardened_glass"}
data modify storage cinterforge:public_give items."glass lime" set value {"command":"function cinterforge:standin/give/lime_hardened_glass"}
data modify storage cinterforge:public_give items."glass magenta" set value {"command":"function cinterforge:standin/give/magenta_hardened_glass"}
data modify storage cinterforge:public_give items."glass orange" set value {"command":"function cinterforge:standin/give/orange_hardened_glass"}
data modify storage cinterforge:public_give items."glass pink" set value {"command":"function cinterforge:standin/give/pink_hardened_glass"}
data modify storage cinterforge:public_give items."glass purple" set value {"command":"function cinterforge:standin/give/purple_hardened_glass"}
data modify storage cinterforge:public_give items."glass red" set value {"command":"function cinterforge:standin/give/red_hardened_glass"}
data modify storage cinterforge:public_give items."glass white" set value {"command":"function cinterforge:standin/give/white_hardened_glass"}
data modify storage cinterforge:public_give items."glass yellow" set value {"command":"function cinterforge:standin/give/yellow_hardened_glass"}
data modify storage cinterforge:public_give items."glowstick blue" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/blue_glow_stick\",minecraft:custom_name={\"text\":\"Blue Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"blue_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick brown" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/brown_glow_stick\",minecraft:custom_name={\"text\":\"Brown Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"brown_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick cyan" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/cyan_glow_stick\",minecraft:custom_name={\"text\":\"Cyan Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"cyan_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick gray" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/gray_glow_stick\",minecraft:custom_name={\"text\":\"Gray Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"gray_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick green" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/green_glow_stick\",minecraft:custom_name={\"text\":\"Green Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"green_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick light_blue" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/light_blue_glow_stick\",minecraft:custom_name={\"text\":\"Light Blue Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"light_blue_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick lime" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/lime_glow_stick\",minecraft:custom_name={\"text\":\"Lime Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"lime_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick magenta" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/magenta_glow_stick\",minecraft:custom_name={\"text\":\"Magenta Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"magenta_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick orange" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/orange_glow_stick\",minecraft:custom_name={\"text\":\"Orange Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"orange_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick pink" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/pink_glow_stick\",minecraft:custom_name={\"text\":\"Pink Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"pink_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick purple" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/purple_glow_stick\",minecraft:custom_name={\"text\":\"Purple Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"purple_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick red" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/red_glow_stick\",minecraft:custom_name={\"text\":\"Red Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"red_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick white" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/white_glow_stick\",minecraft:custom_name={\"text\":\"White Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"white_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."glowstick yellow" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/yellow_glow_stick\",minecraft:custom_name={\"text\":\"Yellow Glow Stick\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"yellow_glow_stick\"}}] 1"}
data modify storage cinterforge:public_give items."heat_block" set value {"command":"function cinterforge:standin/give/heat_block"}
data modify storage cinterforge:public_give items."ice_bomb" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/ice_bomb\",minecraft:custom_name={\"text\":\"Ice Bomb\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"ice_bomb\"}}] 1"}
data modify storage cinterforge:public_give items."invisible_bedrock" set value {"command":"function cinterforge:standin/give/invisible_bedrock"}
data modify storage cinterforge:public_give items."lab_table" set value {"command":"function cinterforge:standin/give/lab_table"}
data modify storage cinterforge:public_give items."lectern" set value {"command":"give @s minecraft:lectern 1"}
data modify storage cinterforge:public_give items."lingering_potion_of_decay" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/lingering_potion_of_decay\",minecraft:custom_name={\"text\":\"Lingering Potion of Decay\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"lingering_potion_of_decay\"}}] 1"}
data modify storage cinterforge:public_give items."long_mundane_lingering_potion" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/long_mundane_lingering_potion\",minecraft:custom_name={\"text\":\"Long Mundane Lingering Potion\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"long_mundane_lingering_potion\"}}] 1"}
data modify storage cinterforge:public_give items."long_mundane_potion" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/long_mundane_potion\",minecraft:custom_name={\"text\":\"Long Mundane Potion\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"long_mundane_potion\"}}] 1"}
data modify storage cinterforge:public_give items."long_mundane_splash_potion" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/long_mundane_splash_potion\",minecraft:custom_name={\"text\":\"Long Mundane Splash Potion\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"long_mundane_splash_potion\"}}] 1"}
data modify storage cinterforge:public_give items."map" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_1x1\",minecraft:custom_name={\"text\":\"Map 1x1\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_1x1\"}}] 1"}
data modify storage cinterforge:public_give items."map 1" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_1x1\",minecraft:custom_name={\"text\":\"Map 1x1\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_1x1\"}}] 1"}
data modify storage cinterforge:public_give items."map 2" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_2x2\",minecraft:custom_name={\"text\":\"Map 2x2\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_2x2\"}}] 1"}
data modify storage cinterforge:public_give items."map 3" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_3x3\",minecraft:custom_name={\"text\":\"Map 3x3\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_3x3\"}}] 1"}
data modify storage cinterforge:public_give items."map 4" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_4x4\",minecraft:custom_name={\"text\":\"Map 4x4\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_4x4\"}}] 1"}
data modify storage cinterforge:public_give items."map lg" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_4x3\",minecraft:custom_name={\"text\":\"Map 4x3\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_4x3\"}}] 1"}
data modify storage cinterforge:public_give items."map med" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_3x2\",minecraft:custom_name={\"text\":\"Map 3x2\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_3x2\"}}] 1"}
data modify storage cinterforge:public_give items."map non_locator" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/non_locator_map\",minecraft:custom_name={\"text\":\"Non Locator Map\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"non_locator_map\"}}] 1"}
data modify storage cinterforge:public_give items."map sm" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_2x1\",minecraft:custom_name={\"text\":\"Map 2x1\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_2x1\"}}] 1"}
data modify storage cinterforge:public_give items."map xl" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/map_5x4\",minecraft:custom_name={\"text\":\"Map 5x4\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"map_5x4\"}}] 1"}
data modify storage cinterforge:public_give items."novel" set value {"command":"function cinterforge:give/graphic_novel"}
data modify storage cinterforge:public_give items."npc" set value {"command":"function cinterforge:standin/give/education_npc"}
data modify storage cinterforge:public_give items."npc egg" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/npc_spawn_egg\",minecraft:custom_name={\"text\":\"NPC Spawn Egg\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"npc_spawn_egg\"}}] 1"}
data modify storage cinterforge:public_give items."pane" set value {"command":"function cinterforge:standin/give/hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane black" set value {"command":"function cinterforge:standin/give/black_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane blue" set value {"command":"function cinterforge:standin/give/blue_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane brown" set value {"command":"function cinterforge:standin/give/brown_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane cyan" set value {"command":"function cinterforge:standin/give/cyan_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane gray" set value {"command":"function cinterforge:standin/give/gray_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane green" set value {"command":"function cinterforge:standin/give/green_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane light_blue" set value {"command":"function cinterforge:standin/give/light_blue_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane light_gray" set value {"command":"function cinterforge:standin/give/light_gray_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane lime" set value {"command":"function cinterforge:standin/give/lime_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane magenta" set value {"command":"function cinterforge:standin/give/magenta_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane orange" set value {"command":"function cinterforge:standin/give/orange_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane pink" set value {"command":"function cinterforge:standin/give/pink_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane purple" set value {"command":"function cinterforge:standin/give/purple_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane red" set value {"command":"function cinterforge:standin/give/red_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane white" set value {"command":"function cinterforge:standin/give/white_hardened_glass_pane"}
data modify storage cinterforge:public_give items."pane yellow" set value {"command":"function cinterforge:standin/give/yellow_hardened_glass_pane"}
data modify storage cinterforge:public_give items."photograph" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/photograph\",minecraft:custom_name={\"text\":\"Photograph\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"card\"}}] 1"}
data modify storage cinterforge:public_give items."portfolio" set value {"command":"give @s minecraft:written_book[minecraft:item_model=\"cinterforge:craftu/portfolio\",minecraft:custom_name={\"text\":\"Portfolio\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"graphic_novel\"}},minecraft:written_book_content={title:\"Graphic Novel\",author:\"CinterForge\",pages:[{raw:{text:\"An empty CinterForge Graphic Novel. PDF assignment is not yet available.\"}}]}] 1"}
data modify storage cinterforge:public_give items."potion_of_decay" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/potion_of_decay\",minecraft:custom_name={\"text\":\"Potion of Decay\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"potion_of_decay\"}}] 1"}
data modify storage cinterforge:public_give items."rack" set value {"command":"function cinterforge:give/magazine_rack"}
data modify storage cinterforge:public_give items."reducer" set value {"command":"function cinterforge:standin/give/material_reducer"}
data modify storage cinterforge:public_give items."sparkler blue" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/blue_sparkler\",minecraft:custom_name={\"text\":\"Blue Sparkler\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"blue_sparkler\"}}] 1"}
data modify storage cinterforge:public_give items."sparkler green" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/green_sparkler\",minecraft:custom_name={\"text\":\"Green Sparkler\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"green_sparkler\"}}] 1"}
data modify storage cinterforge:public_give items."sparkler orange" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/orange_sparkler\",minecraft:custom_name={\"text\":\"Orange Sparkler\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"orange_sparkler\"}}] 1"}
data modify storage cinterforge:public_give items."sparkler purple" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/purple_sparkler\",minecraft:custom_name={\"text\":\"Purple Sparkler\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"purple_sparkler\"}}] 1"}
data modify storage cinterforge:public_give items."sparkler red" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/red_sparkler\",minecraft:custom_name={\"text\":\"Red Sparkler\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"red_sparkler\"}}] 1"}
data modify storage cinterforge:public_give items."splash_potion_of_decay" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/splash_potion_of_decay\",minecraft:custom_name={\"text\":\"Splash Potion of Decay\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"splash_potion_of_decay\"}}] 1"}
data modify storage cinterforge:public_give items."super_fertilizer" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/super_fertilizer\",minecraft:custom_name={\"text\":\"Super Fertilizer\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"super_fertilizer\"}}] 1"}
data modify storage cinterforge:public_give items."terminal" set value {"command":"function cinterforge:give/terminal_1"}
data modify storage cinterforge:public_give items."terminal 1" set value {"command":"function cinterforge:give/terminal_1"}
data modify storage cinterforge:public_give items."terminal 2" set value {"command":"function cinterforge:give/terminal_2"}
data modify storage cinterforge:public_give items."terminal 3" set value {"command":"function cinterforge:give/terminal_3"}
data modify storage cinterforge:public_give items."terminal 4" set value {"command":"function cinterforge:give/terminal_4"}
data modify storage cinterforge:public_give items."terminal lg" set value {"command":"function cinterforge:give/terminal_lg"}
data modify storage cinterforge:public_give items."terminal med" set value {"command":"function cinterforge:give/terminal_med"}
data modify storage cinterforge:public_give items."terminal sm" set value {"command":"function cinterforge:give/terminal_sm"}
data modify storage cinterforge:public_give items."terminal xl" set value {"command":"function cinterforge:give/terminal_xl"}
data modify storage cinterforge:public_give items."tonic" set value {"command":"give @s minecraft:paper[minecraft:item_model=\"cinterforge:craftu/tonic\",minecraft:custom_name={\"text\":\"Tonic\",\"italic\":false},minecraft:custom_data={cinterforge:{kind:\"craftu_item\",id:\"tonic\"}}] 1"}
data modify storage cinterforge:public_give items."torch blue" set value {"command":"function cinterforge:standin/give/blue_torch"}
data modify storage cinterforge:public_give items."torch green" set value {"command":"function cinterforge:standin/give/green_torch"}
data modify storage cinterforge:public_give items."torch purple" set value {"command":"function cinterforge:standin/give/purple_torch"}
data modify storage cinterforge:public_give items."torch red" set value {"command":"function cinterforge:standin/give/red_torch"}
data modify storage cinterforge:public_give items."torch underwater" set value {"command":"function cinterforge:standin/give/underwater_torch"}
data modify storage cinterforge:public_give items."underwater_tnt" set value {"command":"function cinterforge:standin/give/underwater_tnt"}
