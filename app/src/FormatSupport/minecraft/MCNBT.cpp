/* * -----------------------------------------------------------------------------
 * "THE BEER-WARE LICENSE" (Revision 42):
 * Lukas Niederbremer <webmaster@flippeh.de> and Clark Gaebel <cg.wowus.cg@gmail.com>
 * wrote this file. As long as you retain this notice you can do whatever you
 * want with this stuff. If we meet some day, and you think this stuff is worth
 * it, you can buy us a beer in return.
 * -----------------------------------------------------------------------------
 */


//#include "nbt.h"
#include "CraftMaster/Core/CraftMaster.h"
#include "CraftMaster/Core/CraftMasterTypes.h"
#include "CraftMaster/Assets/CraftMasterDirectory.h"
#include "CraftMaster/Assets/CraftMasterImageLoader.h"
#include "CraftMaster/FormatSupport/minecraft/MCNBTTypes.h"
#include "CraftMaster/FormatSupport/minecraft/MCNBT.h"
#include "CraftMaster/FormatSupport/minecraft/MCNBTWriter.h"
#include "CraftMaster/Assets/CraftMasterZip.h"

#include <stdio.h>
#include <stdlib.h>
#include <cstdint>
#include <map>
#include <string>
#include <vector>
#include <set>
#include <cmath>
#include <algorithm>
#include "CraftMaster/FormatSupport/rapidjson/include/rapidjson/document.h"

MCTileEntity::MCTileEntity(MCNodeMap &entityNodeMap)
{
	MCIntNode *xNode=(MCIntNode*)entityNodeMap["x"];
	MCIntNode *yNode=(MCIntNode*)entityNodeMap["y"];
	MCIntNode *zNode=(MCIntNode*)entityNodeMap["z"];
	
	x = xNode->GetValue();
	y = yNode->GetValue();
	z = zNode->GetValue();
	
	
	MCStringNode *idNode=(MCStringNode*)entityNodeMap["id"];
	entityID = idNode->GetValue();

}


// Modern text components can be strings, compounds or lists. Preserve their
// visible text without serializing unrelated styling/metadata into the index.
static std::string BookText(MCNode* node, unsigned depth = 0)
{
    if (!node || depth > 32) return {};
    if (node->GetType() == TAG_STRING) return static_cast<MCStringNode*>(node)->GetValue();
    if (node->GetType() == TAG_COMPOUND) {
        auto& fields = static_cast<MCCompoundNode*>(node)->GetNodeMap();
        if (fields.count("raw")) return BookText(fields["raw"], depth+1);
        return BookText(fields["text"],depth+1) + BookText(fields["extra"],depth+1);
    }
    if (node->GetType() == TAG_LIST) {
        std::string result;
        for (auto* child : static_cast<MCListNode*>(node)->GetValue()) result += BookText(child,depth+1);
        return result;
    }
    return {};
}

MCSign::MCSign(MCSign &other) {
    
    villageName = "None";
    x = other.x;
    y = other.y;
    z = other.z;
    entityID = other.entityID;

    text[0] = other.text[0];
    text[1] = other.text[1];
    text[2] = other.text[2];
    text[3] = other.text[3];
    for(int i=0;i<4;++i) backText[i]=other.backText[i];
    
}

MCSign::MCSign(MCNodeMap &entityNodeMap) : MCTileEntity(entityNodeMap)
{
    villageName = "None";
    for (int i = 0; i < 4; i++)
        text[i] = "";

    auto* back=entityNodeMap["back_text"];
    if(back && back->GetType()==TAG_COMPOUND) {
        auto* messages=static_cast<MCCompoundNode*>(back)->GetNodeMap()["messages"];
        if(messages && messages->GetType()==TAG_LIST) {
            auto& values=static_cast<MCListNode*>(messages)->GetValue();
            for(size_t i=0;i<values.size() && i<4;++i) backText[i]=BookText(values[i]);
        }
    }

    // Old format
    MCStringNode *text1Node = (MCStringNode*)entityNodeMap["Text1"];
    MCStringNode *text2Node = (MCStringNode*)entityNodeMap["Text2"];
    MCStringNode *text3Node = (MCStringNode*)entityNodeMap["Text3"];
    MCStringNode *text4Node = (MCStringNode*)entityNodeMap["Text4"];

    if (text1Node || text2Node || text3Node || text4Node)
    {
        text[0] = text1Node ? text1Node->GetValue() : "";
        text[1] = text2Node ? text2Node->GetValue() : "";
        text[2] = text3Node ? text3Node->GetValue() : "";
        text[3] = text4Node ? text4Node->GetValue() : "";
        return;
    }

    // New format: front_text.messages
    MCCompoundNode *frontTextNode = (MCCompoundNode*)entityNodeMap["front_text"];
    if (frontTextNode)
    {
        MCNodeMap &frontMap = frontTextNode->GetNodeMap();
        MCListNode *messagesNode = (MCListNode*)frontMap["messages"];
        if (messagesNode)
        {
            std::vector<MCNode*> &msgs = messagesNode->GetValue();
            for (size_t i = 0; i < msgs.size() && i < 4; i++)
            {
                text[i] = BookText(msgs[i]);
            }
        }
    }
}



std::string MCJavaBookID(const std::string& id)
{
    const std::string name = id.find(':') == std::string::npos ? "minecraft:" + id : id;
    if(name=="minecraft:written_book" || name=="minecraft:writable_book" || name=="minecraft:book" || name=="minecraft:enchanted_book") return name;
    return {};
}

static void ReadBook(MCNodeMap& item, MCSlot& slot)
{
    if (slot.fBlockName != "minecraft:written_book" && slot.fBlockName != "minecraft:writable_book") return;
    MCNode* data = item["tag"];
    if (auto* components = item["components"]; components && components->GetType() == TAG_COMPOUND) {
        auto& fields=static_cast<MCCompoundNode*>(components)->GetNodeMap();
        const char* key=slot.fBlockName=="minecraft:written_book"?"written_book_content":"writable_book_content";
        auto* content=fields[std::string("minecraft:")+key];
        if(!content) content=fields[key];
        if(content && content->GetType()==TAG_COMPOUND) data=content;
    }
    if (!data || data->GetType()!=TAG_COMPOUND) return;
    auto& fields=static_cast<MCCompoundNode*>(data)->GetNodeMap();
    slot.bookTitle=BookText(fields["title"]); slot.bookAuthor=BookText(fields["author"]);
    if (auto* pages=fields["pages"];pages && pages->GetType()==TAG_LIST) {
        for (auto* page:static_cast<MCListNode*>(pages)->GetValue()) slot.bookPages.push_back(BookText(page));
    }
}

std::string MCNBTString(MCNode* node)
{
    return node && node->GetType()==TAG_STRING ? static_cast<MCStringNode*>(node)->GetValue() : std::string();
}
double MCNBTNumber(MCNode* node)
{
    if (!node) return 0;
    switch(node->GetType()) {
        case TAG_BYTE: return static_cast<MCByteNode*>(node)->GetValue();
        case TAG_SHORT: return static_cast<MCShortNode*>(node)->GetValue();
        case TAG_INT: return static_cast<MCIntNode*>(node)->GetValue();
        case TAG_LONG: return static_cast<MCLongNode*>(node)->GetValue();
        case TAG_FLOAT: return static_cast<MCFloatNode*>(node)->GetValue();
        case TAG_DOUBLE: return static_cast<MCDoubleNode*>(node)->GetValue();
        default: return 0;
    }
}
static MCNodeMap* CompoundFields(MCNode* n) {
    return n && n->GetType()==TAG_COMPOUND ? &static_cast<MCCompoundNode*>(n)->GetNodeMap() : nullptr;
}
std::string MCJavaObjectKind(MCNodeMap& fields,std::string* size)
{
    auto* components=CompoundFields(fields["components"]);
    auto* custom=components?CompoundFields((*components)["minecraft:custom_data"]):nullptr;
    if (!custom) custom=CompoundFields(fields["tag"]);
    auto* cf=custom?CompoundFields((*custom)["cinterforge"]):nullptr;
    if (cf) {
        if(size) *size=MCNBTString((*cf)["size"]);
        return MCNBTString((*cf)["kind"]);
    }
    const auto id=MCNBTString(fields["id"]);
    const auto name=id.empty()?MCNBTString(fields["Name"]):id;
    static const std::set<std::string> sizes={"1","2","3","4","sm","med","lg","xl"};
    if(name.rfind("cinter:terminal_",0)==0 && sizes.count(name.substr(16))) {
        if(size) *size=name.substr(16); return "terminal";
    }
    static const std::set<std::string> kinds={"card","binder","graphic_novel","collection","magazine_rack","cinterforge","cinter_spawn_egg"};
    if(name.rfind("cinter:",0)==0 && kinds.count(name.substr(7))) return name.substr(7);
    return {};
}
std::string MCObjectItemIdentifier(const MCSlot& slot)
{
    static const std::set<std::string> sizes={"1","2","3","4","sm","med","lg","xl"};
    if(slot.objectKind=="terminal" && sizes.count(slot.objectSize)) return "cinter:terminal_"+slot.objectSize;
    static const std::set<std::string> kinds={"card","binder","graphic_novel","collection","magazine_rack","cinterforge","cinter_spawn_egg"};
    if(kinds.count(slot.objectKind)) return "cinter:"+slot.objectKind;
    return slot.fBlockName;
}
bool MCJavaTerminalPlacement(MCNodeMap& fields,std::string& size,int& x,int& y,int& z,int& dx,int& dz)
{
    if(MCNBTString(fields["id"])!="minecraft:item_display") return false;
    auto* item=CompoundFields(fields["item"]);
    if(!item || MCJavaObjectKind(*item,&size)!="terminal") return false;
    static const std::map<std::string,std::pair<int,int>> dimensions={{"1",{1,1}},{"2",{2,2}},{"3",{3,3}},{"4",{4,4}},{"sm",{2,1}},{"med",{3,2}},{"lg",{4,3}},{"xl",{5,4}}};
    auto it=dimensions.find(size); if(it==dimensions.end()) return false;
    auto* p=fields["Pos"]; auto* r=fields["Rotation"];
    if(!p||p->GetType()!=TAG_LIST||!r||r->GetType()!=TAG_LIST) return false;
    const auto& pos=static_cast<MCListNode*>(p)->GetValue(); const auto& rot=static_cast<MCListNode*>(r)->GetValue();
    if(pos.size()!=3||rot.size()!=2) return false;
    for(auto* v:pos) if(!v || (v->GetType()!=TAG_FLOAT&&v->GetType()!=TAG_DOUBLE&&v->GetType()!=TAG_INT) || !std::isfinite(MCNBTNumber(v))) return false;
    const double yaw=MCNBTNumber(rot[0]); if(!std::isfinite(yaw)||std::abs(yaw)>3600||std::abs(MCNBTNumber(rot[1]))>0.01) return false;
    const int quarter=int(std::round(yaw/90)); if(std::abs(yaw-quarter*90)>0.01) return false;
    const int nx[]={0,1,0,-1},nz[]={-1,0,1,0}; const int q=(quarter%4+4)%4;
    dx=nx[q]; dz=nz[q]; const double half=(it->second.first-1)*0.5;
    const double bx=MCNBTNumber(pos[0])+dx*0.5-dz*half;
    const double by=MCNBTNumber(pos[1])-(it->second.second-1)*0.5;
    const double bz=MCNBTNumber(pos[2])+dz*0.5+dx*half;
    if(std::abs(bx)>30000000.0||std::abs(bz)>30000000.0||by<-64||by>=320) return false;
    // Legacy Test Grounds summons use Minecraft's centered integer execute
    // position (+.5 on X/Z), so their display center may be on a cell edge.
    // Resolve exact half-cell ties toward the lower coordinate, then require
    // the actual full backing rectangle at runtime before creating frames.
    auto aligned=[](double v){return std::abs(v*2-std::round(v*2))<0.02;};
    if(!aligned(bx)||!aligned(by)||!aligned(bz)) return false;
    auto cell=[](double v){return int(std::floor(v-0.5+0.0001));};
    x=cell(bx); y=cell(by); z=cell(bz); return y>=-64 && y+it->second.second<=320;
}
bool MCJavaStorageEntity(MCNodeMap& fields)
{
    const auto id=MCNBTString(fields["id"]);
    return fields["Items"] || fields["items"] || fields["Book"] || fields["book"] ||
        id=="Chest" || id=="minecraft:chest" || id=="minecraft:trapped_chest" ||
        id=="minecraft:barrel" || id=="minecraft:lectern" || id=="minecraft:shulker_box" ||
        id=="minecraft:chiseled_bookshelf" || id=="minecraft:hopper" || id=="minecraft:dispenser" ||
        id=="minecraft:dropper" || id=="minecraft:furnace" || id=="minecraft:blast_furnace" ||
        id=="minecraft:smoker" || id=="minecraft:brewing_stand" || id=="minecraft:crafter" ||
        !MCJavaObjectKind(fields).empty();
}
// Look up without adding null entries to the parsed source map.
static MCNode* ItemField(const MCNodeMap* fields,const std::string& key) {
    if(!fields) return nullptr;
    auto it=fields->find(key); return it==fields->end()?nullptr:it->second;
}
namespace { static std::string PlainText(const std::string& raw); }
std::string MCNBTText(MCNode* node) { return PlainText(BookText(node)); }
static bool ItemInteger(MCNode* node,int& value,int maximum) {
    if(!node || (node->GetType()!=TAG_BYTE && node->GetType()!=TAG_SHORT && node->GetType()!=TAG_INT && node->GetType()!=TAG_LONG)) return false;
    const double number=MCNBTNumber(node);
    if(number<0 || number>maximum) return false;
    value=int(number); return true;
}
// Literal text is retained. Rich text, translation keys and formatting are
// not equivalent across editions; report them rather than claiming fidelity.
static bool SimpleItemText(MCNode* node,unsigned depth=0) {
    if(!node || depth>32) return false;
    if(node->GetType()==TAG_STRING) return true;
    if(node->GetType()==TAG_LIST) {
        for(auto* child:static_cast<MCListNode*>(node)->GetValue()) if(!SimpleItemText(child,depth+1)) return false;
        return true;
    }
    if(auto* fields=CompoundFields(node)) {
        if(!ItemField(fields,"text") && !ItemField(fields,"extra")) return false;
        for(const auto& entry:*fields) if(entry.second && ((entry.first!="text" && entry.first!="extra") || !SimpleItemText(entry.second,depth+1))) return false;
        return true;
    }
    return false;
}
static int BedrockEnchantmentID(std::string name) {
    if(name.rfind("minecraft:",0)==0) name.erase(0,10);
    // Bedrock numeric enchantment identifiers, NOT Java legacy numeric IDs.
    // Minecraft Wiki data values; Mojang Bedrock protocol Enchant::Type.
    static const char* ids[]={"protection","fire_protection","feather_falling","blast_protection","projectile_protection","thorns","respiration","depth_strider","aqua_affinity","sharpness","smite","bane_of_arthropods","knockback","fire_aspect","looting","efficiency","silk_touch","unbreaking","fortune","power","punch","flame","infinity","luck_of_the_sea","lure","frost_walker","mending","binding_curse","vanishing_curse","impaling","riptide","loyalty","channeling","multishot","piercing","quick_charge","soul_speed","swift_sneak","wind_burst","density","breach","lunge"};
    for(size_t i=0;i<sizeof(ids)/sizeof(ids[0]);++i) if(name==ids[i]) return int(i);
    return -1;
}
static int BedrockPotionID(std::string name) {
    if(name.rfind("minecraft:",0)==0) name.erase(0,10);
    // Microsoft Creator potion data values. Bedrock-only slots 2 and 36
    // intentionally have no Java equivalent; Java Luck is not Decay.
    static const char* ids[]={"water","mundane",nullptr,"thick","awkward","night_vision","long_night_vision","invisibility","long_invisibility","leaping","long_leaping","strong_leaping","fire_resistance","long_fire_resistance","swiftness","long_swiftness","strong_swiftness","slowness","long_slowness","water_breathing","long_water_breathing","healing","strong_healing","harming","strong_harming","poison","long_poison","strong_poison","regeneration","long_regeneration","strong_regeneration","strength","long_strength","strong_strength","weakness","long_weakness",nullptr,"turtle_master","long_turtle_master","strong_turtle_master","slow_falling","long_slow_falling","strong_slowness","wind_charging","weaving","oozing","infestation"};
    for(size_t i=0;i<sizeof(ids)/sizeof(ids[0]);++i) if(ids[i] && name==ids[i]) return int(i);
    return -1;
}
static void ReadItemMetadata(MCNodeMap& item,MCSlot& slot) {
    auto* components=CompoundFields(ItemField(&item,"components"));
    auto* legacy=CompoundFields(ItemField(&item,"tag"));
    auto* display=CompoundFields(ItemField(legacy,"display"));
    auto warn=[&](const std::string& key){slot.itemDiagnostics.push_back(key);};
    auto choose=[&](const char* modern,const char* old,MCNodeMap* oldFields) {
        auto* node=ItemField(components,modern); return node?node:ItemField(oldFields,old);
    };
    auto number=[&](const char* modern,const char* old,int& value) {
        if(auto* node=choose(modern,old,legacy);node && !ItemInteger(node,value,2147483647)) warn(std::string("invalid_item_component:")+modern);
    };
    number("minecraft:damage","Damage",slot.durabilityDamage);
    number("minecraft:repair_cost","RepairCost",slot.repairCost);
    if(ItemField(&item,"components")&&!components) warn("invalid_item_components");
    if(ItemField(&item,"tag")&&!legacy) warn("invalid_legacy_item_tag");
    const bool potion=slot.fBlockName=="minecraft:potion"||slot.fBlockName=="minecraft:splash_potion"||slot.fBlockName=="minecraft:lingering_potion"||slot.fBlockName=="minecraft:tipped_arrow";
    if(potion) {
        auto* node=choose("minecraft:potion_contents","Potion",legacy);
        const auto* fields=CompoundFields(node);
        const auto name=MCNBTString(fields?ItemField(fields,"potion"):node);
        slot.potionVariant=BedrockPotionID(name);
        if(slot.potionVariant<0) warn("unmapped_item_potion:"+name);
        if(fields) for(const auto& entry:*fields) if(entry.second&&entry.first!="potion") warn("unmapped_item_potion_component:"+entry.first);
        // Legacy custom effects and color are not the vanilla potion variant.
        // They are reported by the general legacy tag audit below.
    }
    const bool written=slot.fBlockName=="minecraft:written_book";
    if(written) {
        auto* modernBook=CompoundFields(ItemField(components,"minecraft:written_book_content"));
        auto* generation=modernBook?ItemField(modernBook,"generation"):ItemField(legacy,"generation");
        if(generation&&!ItemInteger(generation,slot.bookGeneration,2)) warn("unmapped_book_generation");
    }
    auto text=[&](MCNode* node,bool modern,const char* field) {
        if(!SimpleItemText(node)) warn(std::string("partial_item_text:")+field);
        const auto value=BookText(node);
        if(modern) return value;
        // Historical JSON text strings may include styling or translated text.
        if(!value.empty() && (value.front()=='{'||value.front()=='[')) warn(std::string("partial_item_text:")+field);
        return PlainText(value);
    };
    if(auto* node=choose("minecraft:custom_name","Name",display)) {
        slot.hasCustomName=true;
        slot.customName=text(node,ItemField(components,"minecraft:custom_name")!=nullptr,"custom_name");
    }
    if(auto* node=choose("minecraft:lore","Lore",display)) {
        if(node->GetType()!=TAG_LIST) warn("invalid_item_component:minecraft:lore");
        else {
            slot.hasLore=true;
            for(auto* line:static_cast<MCListNode*>(node)->GetValue()) slot.lore.push_back(text(line,ItemField(components,"minecraft:lore")!=nullptr,"lore"));
        }
    }
    auto enchant=[&](const std::string& name,MCNode* node) {
        int level=0; const int id=BedrockEnchantmentID(name);
        if(id<0) {warn("unmapped_item_enchantment:"+name); return;}
        if(!ItemInteger(node,level,255)||level==0) {warn("invalid_item_enchantment:"+name); return;}
        auto inserted=slot.enchantments.emplace(id,level);
        if(!inserted.second && inserted.first->second!=level) warn("conflicting_item_enchantment:"+name);
    };
    // Enchanted books and regular enchantments share Bedrock's ench list.
    for(const auto& pair: {std::pair<const char*,const char*>{"minecraft:enchantments","Enchantments"},{"minecraft:stored_enchantments","StoredEnchantments"}}) {
        auto* node=choose(pair.first,pair.second,legacy);
        if(!node) continue;
        if(ItemField(components,pair.first)) {
            auto* fields=CompoundFields(node);
            if(!fields) {warn(std::string("invalid_item_component:")+pair.first); continue;}
            if(auto* levels=ItemField(fields,"levels")) {
                if(ItemField(fields,"show_in_tooltip")) warn("unmapped_item_component:enchantment_tooltip_visibility");
                fields=CompoundFields(levels);
                if(!fields) {warn(std::string("invalid_item_component:")+pair.first); continue;}
            }
            for(const auto& entry:*fields) if(entry.second) enchant(entry.first,entry.second);
        } else if(node->GetType()==TAG_LIST) {
            for(auto* child:static_cast<MCListNode*>(node)->GetValue()) {
                auto* fields=CompoundFields(child);
                const auto name=MCNBTString(ItemField(fields,"id"));
                if(name.empty()) warn("unmapped_legacy_numeric_enchantment");
                else enchant(name,ItemField(fields,"lvl"));
            }
        } else warn(std::string("invalid_item_component:")+pair.first);
    }
    static const std::set<std::string> mapped={"minecraft:damage","minecraft:repair_cost","minecraft:custom_name","minecraft:lore","minecraft:enchantments","minecraft:stored_enchantments"};
    const bool book=slot.fBlockName=="minecraft:written_book"||slot.fBlockName=="minecraft:writable_book";
    if(components) for(const auto& entry:*components) {
        if(!entry.second || mapped.count(entry.first) || (potion&&entry.first=="minecraft:potion_contents")) continue;
        if(book && (entry.first=="minecraft:written_book_content"||entry.first=="minecraft:writable_book_content")) {warn("partial_item_component:"+entry.first); continue;}
        if(entry.first=="minecraft:container"||entry.first=="minecraft:bundle_contents") {warn("partial_item_component:"+entry.first); continue;}
        warn("unmapped_item_component:"+entry.first);
    }
    if(legacy) for(const auto& entry:*legacy) {
        if(!entry.second||entry.first=="Damage"||entry.first=="RepairCost"||entry.first=="Enchantments"||entry.first=="StoredEnchantments"||(potion&&entry.first=="Potion")||(written&&entry.first=="generation")) continue;
        if(entry.first=="display" && display) {
            for(const auto& field:*display) if(field.second && field.first!="Name" && field.first!="Lore") warn("unmapped_legacy_item_tag:display."+field.first);
            continue;
        }
        warn("unmapped_legacy_item_tag:"+entry.first);
    }
}
static void ReadStoredItems(MCNode* list,std::vector<MCSlot>& result,const std::string& parent,unsigned depth,bool wrapped);
static void ReadStoredItem(MCNodeMap& item,std::vector<MCSlot>& result,int slot,const std::string& path,unsigned depth)
{
    if(depth>32) return;
    const auto javaID=MCNBTString(item["id"]);
    const auto id=javaID.empty()?MCNBTString(item["Name"]):javaID;
    if(id.empty() || id=="minecraft:air") return;
    auto* count=item["count"]?item["count"]:item["Count"];
    const auto bookID=MCJavaBookID(id);
    MCSlot info(bookID.empty()?id:bookID,slot,count?int(MCNBTNumber(count)):1);
    if(info.fCount<=0) return;
    info.slotPath=path;
    info.objectKind=MCJavaObjectKind(item,&info.objectSize);
    ReadBook(item,info);
    ReadItemMetadata(item,info);
    if(auto* components=CompoundFields(item["components"])) {
        ReadStoredItems((*components)["minecraft:container"],info.nested,path,depth+1,true);
        ReadStoredItems((*components)["minecraft:bundle_contents"],info.nested,path,depth+1,false);
        ReadStoredItems((*components)["minecraft:charged_projectiles"],info.nested,path,depth+1,false);
    }
    if(auto* tag=CompoundFields(item["tag"])) {
        if(auto* block=CompoundFields((*tag)["BlockEntityTag"])) ReadStoredItems((*block)["Items"],info.nested,path,depth+1,false);
        ReadStoredItems((*tag)["Items"],info.nested,path,depth+1,false);
    }
    result.push_back(std::move(info));
}
static void ReadStoredItems(MCNode* list,std::vector<MCSlot>& result,const std::string& parent,unsigned depth,bool wrapped)
{
    if(!list || list->GetType()!=TAG_LIST || depth>32) return;
    int index=0;
    for(auto* node:static_cast<MCListNode*>(list)->GetValue()) {
        auto* fields=CompoundFields(node);
        int fallback=index++;
        if(!fields) continue;
        auto* slot=(*fields)["Slot"]?(*fields)["Slot"]:(*fields)["slot"];
        int number=slot?int(MCNBTNumber(slot)):fallback;
        auto* item=wrapped?CompoundFields((*fields)["item"]):fields;
        if(item) ReadStoredItem(*item,result,number,parent.empty()?std::to_string(number):parent+"/"+std::to_string(number),depth);
    }
}
MCChest::MCChest(MCChest &other) {
    x=other.x; y=other.y; z=other.z; entityID=other.entityID;
    contents=other.contents; objectKind=other.objectKind; objectSize=other.objectSize;
    objectDX=other.objectDX; objectDZ=other.objectDZ;
    ordinaryChest=other.ordinaryChest; villageName="None";
}
MCChest::MCChest(MCNodeMap &entityNodeMap) : MCTileEntity(entityNodeMap)
{
    villageName="None";
    objectKind=MCJavaObjectKind(entityNodeMap,&objectSize);
    ordinaryChest=objectKind.empty() && (entityID=="Chest" || entityID=="minecraft:chest" || entityID=="minecraft:trapped_chest" || entityID=="minecraft:barrel");
    auto* items=entityNodeMap["Items"]?entityNodeMap["Items"]:entityNodeMap["items"];
    ReadStoredItems(items,contents,"",0,false);
    if(auto* book=CompoundFields(entityNodeMap["Book"]?entityNodeMap["Book"]:entityNodeMap["book"])) ReadStoredItem(*book,contents,0,"0",0);
}

bool MCJavaBookDisplay(MCNodeMap& fields, MCChest& book)
{
    const auto entity=MCNBTString(fields["id"]);
    if(entity!="minecraft:item_frame" && entity!="minecraft:glow_item_frame" && entity!="minecraft:item_display") return false;
    auto* item=CompoundFields(fields["Item"]?fields["Item"]:fields["item"]);
    if(!item) return false;
    auto id=MCNBTString((*item)["id"]); if(id.empty()) id=MCNBTString((*item)["Name"]);
    if(MCJavaBookID(id).empty()) return false;
    auto* pos=fields["Pos"];
    if(!pos || pos->GetType()!=TAG_LIST) return false;
    auto& coordinates=static_cast<MCListNode*>(pos)->GetValue();
    if(coordinates.size()!=3) return false;
    int xyz[3];
    for(size_t i=0;i<3;++i) {
        auto* node=coordinates[i];
        if(!node || (node->GetType()!=TAG_DOUBLE && node->GetType()!=TAG_FLOAT)) return false;
        const double v=MCNBTNumber(node); if(!std::isfinite(v)||std::abs(v)>30000000) return false;
        xyz[i]=int(std::floor(v));
    }
    ReadStoredItem(*item,book.contents,0,"0",0);
    if(book.contents.empty() || !book.contents.front().objectKind.empty()) return false;
    book.entityID=entity;book.x=xyz[0];book.y=xyz[1];book.z=xyz[2];book.ordinaryChest=false;book.villageName="None";
    return true;
}

namespace {
// Bedrock chunk block entities and actor values use uncompressed LE NBT.
struct EntityNBT {
    std::string data;
    void number(uint64_t v,unsigned n) { for(unsigned i=0;i<n;++i) data.push_back(char(v>>(8*i))); }
    void name(const std::string& s) { if(s.size()>65535) { valid=false; return; } number(s.size(),2); data+=s; }
    void header(unsigned type,const std::string& key) { number(type,1); name(key); }
    void compound(const std::string& key) { header(10,key); }
    void end() { number(0,1); }
    void byte(const std::string& key,int value) { header(1,key); number(value,1); }
    void shortInt(const std::string& key,int value) { header(2,key); number(value,2); }
    void integer(const std::string& key,int value) { header(3,key); number(value,4); }
    void longInt(const std::string& key,uint64_t value) { header(4,key); number(value,8); }
    void string(const std::string& key,const std::string& value) { header(8,key); name(value); }
    void list(const std::string& key,unsigned type,size_t count) { header(9,key); number(type,1); number(count,4); }
    void floating(float v) { uint32_t bits; std::memcpy(&bits,&v,4); number(bits,4); }
    bool valid=true;
};
static std::string PlainComponent(const rapidjson::Value& v,unsigned depth=0) {
    if(depth>32) return {};
    if(v.IsString()) return {v.GetString(),v.GetStringLength()};
    std::string result;
    if(v.IsArray()) for(const auto& child:v.GetArray()) result+=PlainComponent(child,depth+1);
    if(v.IsObject()) {
        if(v.HasMember("text")) result+=PlainComponent(v["text"],depth+1);
        if(v.HasMember("extra")) result+=PlainComponent(v["extra"],depth+1);
    }
    return result;
}
static std::string PlainText(const std::string& raw) {
    rapidjson::Document doc; doc.Parse(raw.c_str());
    return !doc.HasParseError() && (doc.IsString()||doc.IsObject()||doc.IsArray()) ? PlainComponent(doc) : raw;
}
static std::string ItemName(const MCSlot& slot) {
    if(slot.objectKind=="cinter_spawn_egg" || slot.objectKind=="cinterforge") return MCObjectItemIdentifier(slot);
    // Collection pickup must keep the entire native shulker payload. Rack
    // uses its custom block item, whose placement adapter installs native slots.
    if(slot.objectKind=="collection") return "minecraft:undyed_shulker_box";
    if(slot.objectKind=="magazine_rack") return "cinter:magazine_rack";
    if(slot.objectKind=="terminal"||slot.objectKind=="card"||slot.objectKind=="binder"||slot.objectKind=="graphic_novel") {
        auto id=MCObjectItemIdentifier(slot); if(id.rfind("cinter:",0)==0) return id;
    }
    if(!slot.objectKind.empty()) return {};
    if(slot.fBlockName=="minecraft:tipped_arrow" && slot.potionVariant>=0) return "minecraft:arrow";
    static const std::map<std::string,std::string> renamed={{"minecraft:writable_book","minecraft:writable_book"},{"minecraft:firework_rocket","minecraft:firework_rocket"},{"minecraft:totem_of_undying","minecraft:totem_of_undying"},{"minecraft:oak_boat","minecraft:boat"}};
    auto it=renamed.find(slot.fBlockName);
    return it==renamed.end()?slot.fBlockName:it->second;
}
// Keep lazy vanilla loot, rather than converting an unopened chest to an empty chest.
// Only known cross-edition table paths are accepted; a Java RNG seed is not
// a promise of identical randomized loot on Bedrock.
static void WriteLoot(EntityNBT& n,MCNodeMap& fields,std::map<std::string,size_t>& diag,const std::string& id,const std::string& prefix) {
    auto* table=fields["LootTable"]?fields["LootTable"]:fields["loot_table"];
    if(!table) return;
    const auto source=MCNBTString(table);
    static const std::map<std::string,std::string> renamed={
        {"buried_treasure","buriedtreasure"},{"jungle_temple_dispenser","dispenser_trap"},
        {"shipwreck_map","shipwreck"},{"shipwreck_supply","shipwrecksupply"},{"shipwreck_treasure","shipwrecktreasure"}};
    static const std::set<std::string> shared={"abandoned_mineshaft","ancient_city","ancient_city_ice_box","bastion_bridge","bastion_hoglin_stable","bastion_other","bastion_treasure","desert_pyramid","end_city_treasure","igloo_chest","jungle_temple","nether_bridge","pillager_outpost","ruined_portal","simple_dungeon","spawn_bonus_chest","stronghold_corridor","stronghold_crossing","stronghold_library","underwater_ruin_big","underwater_ruin_small","woodland_mansion","village/village_armorer","village/village_butcher","village/village_cartographer","village/village_desert_house","village/village_fletcher","village/village_mason","village/village_plains_house","village/village_savanna_house","village/village_shepherd","village/village_snowy_house","village/village_taiga_house","village/village_tannery","village/village_temple","village/village_toolsmith","village/village_weaponsmith"};
    if(source.rfind("minecraft:chests/",0)!=0) { ++diag[prefix+id]; return; }
    const auto path=source.substr(17); const auto alias=renamed.find(path);
    if(alias==renamed.end()&&!shared.count(path)) { ++diag[prefix+id]; return; }
    n.string("LootTable","loot_tables/chests/"+(alias==renamed.end()?path:alias->second)+".json");
    auto* seed=fields["LootTableSeed"]?fields["LootTableSeed"]:fields["loot_table_seed"];
    uint64_t bits=seed&&seed->GetType()==TAG_LONG?uint64_t(static_cast<MCLongNode*>(seed)->GetValue()):uint64_t(int64_t(MCNBTNumber(seed)));
    n.integer("LootTableSeed",int32_t(uint32_t(bits)^uint32_t(bits>>32)));
}
static void WriteEmptyItem(EntityNBT& n,int slot=-1) {
    n.string("Name",""); n.byte("Count",0); n.shortInt("Damage",0); n.byte("WasPickedUp",0);
    if(slot>=0) n.byte("Slot",slot); n.end();
}
static bool WriteItem(EntityNBT& n,const MCSlot& slot,std::map<std::string,size_t>& diag,bool includeSlot=true,unsigned depth=0) {
    if(depth>32) return false;
    const std::string id=ItemName(slot);
    // Keep Java backing items for custom types without a valid Bedrock definition,
    // rather than invent an identifier or discard the stack.
    const std::string name=id.empty()?slot.fBlockName:id;
    if(id.empty()) ++diag["unmapped_custom_item:"+slot.objectKind];
    if(name.empty()||slot.fCount<1||slot.fCount>127||slot.fSlot<0||slot.fSlot>255) return false;
    const int variant=slot.potionVariant>=0?slot.potionVariant+(slot.fBlockName=="minecraft:tipped_arrow"?1:0):0;
    n.string("Name",name); n.byte("Count",slot.fCount); n.shortInt("Damage",variant);
    if(includeSlot) n.byte("Slot",slot.fSlot);
    n.byte("WasPickedUp",0);
    const bool book=!slot.bookPages.empty()||!slot.bookTitle.empty()||!slot.bookAuthor.empty()||slot.bookGeneration>=0;
    // Binder contents are native dynamic-container data. Only the supported
    // Card weight rule is assumed here; arbitrary items remain diagnosed.
    int cardCount=0; bool binder=slot.objectKind=="binder"&&slot.nested.size()<=64;
    for(const auto& child:slot.nested) { if(child.objectKind!="card"||!child.nested.empty()||child.fCount<1||child.fCount>64) binder=false; else cardCount+=child.fCount; }
    binder=binder&&cardCount<=64;
    const bool shulker=(slot.objectKind.empty()||slot.objectKind=="collection")&&(name=="minecraft:shulker_box"||name.find("_shulker_box")!=std::string::npos)&&!slot.nested.empty();
    const bool nativeStorage=slot.objectKind=="collection";
    for(const auto& warning:slot.itemDiagnostics) ++diag[warning+":"+slot.fBlockName];
    const bool metadata=slot.durabilityDamage>=0||slot.repairCost>=0||slot.hasCustomName||slot.hasLore||!slot.enchantments.empty();
    if(book||binder||shulker||nativeStorage||metadata) {
        n.compound("tag");
        if(book) {
            n.string("title",PlainText(slot.bookTitle)); n.string("author",PlainText(slot.bookAuthor));
            if(slot.bookGeneration>=0) n.integer("generation",slot.bookGeneration);
            n.list("pages",10,slot.bookPages.size());
            for(const auto& page:slot.bookPages) { n.string("text",PlainText(page)); n.string("photoname",""); n.end(); }
            if(!slot.objectKind.empty()) ++diag["custom_content_metadata:"+slot.objectKind];
        }
        if(binder) {
            n.integer("bundle_weight",4+cardCount);
            n.list("storage_item_component_content",10,64);
            for(size_t i=0;i<64;++i) {
                if(i>=slot.nested.size()) WriteEmptyItem(n,int(i));
                else { auto child=slot.nested[i]; child.fSlot=int(i); if(!WriteItem(n,child,diag,true,depth+1)) return false; }
            }
        }
        // Root Damage is the Bedrock item variant; durability is tag.Damage.
        if(slot.durabilityDamage>=0) n.integer("Damage",slot.durabilityDamage);
        if(slot.repairCost>=0) n.integer("RepairCost",slot.repairCost);
        if(!slot.enchantments.empty()) {
            n.list("ench",10,slot.enchantments.size());
            for(const auto& entry:slot.enchantments) {n.shortInt("id",entry.first); n.shortInt("lvl",entry.second); n.end();}
        }
        if(nativeStorage||slot.hasCustomName||slot.hasLore) {
            n.compound("display");
            if(nativeStorage) {
                // The native Collection placement adapter still requires this name.
                if(slot.hasCustomName && slot.customName!="CinterForge Collection") ++diag["collection_custom_name_replaced"];
                n.string("Name","CinterForge Collection");
            } else if(slot.hasCustomName) n.string("Name",slot.customName);
            if(slot.hasLore) {n.list("Lore",8,slot.lore.size()); for(const auto& line:slot.lore) n.name(line);}
            n.end();
        }
        if(nativeStorage) ++diag[slot.objectKind+"_native_storage_without_custom_art"];
        if(shulker) {
            n.list("Items",10,slot.nested.size());
            for(const auto& child:slot.nested) if(!WriteItem(n,child,diag,true,depth+1)) return false;
        }
        n.end();
    }
    if(!slot.nested.empty()&&!binder&&!shulker) ++diag["nested_item_contents:"+slot.fBlockName];
    if(!slot.objectKind.empty() && slot.objectKind!="terminal" && slot.objectKind!="card" && slot.fCount>1 && !(slot.objectKind=="graphic_novel"&&slot.fCount<=16) && !(slot.objectKind=="magazine_rack"&&slot.fCount<=64) && !(slot.objectKind=="cinter_spawn_egg"&&slot.fCount<=64)) ++diag["custom_stack_size_unverified:"+slot.objectKind];
    n.end(); return n.valid;
}
// Bedrock equipment lists have a fixed positional schema (head to feet).
// Current Java saves use a named equipment compound; old saves use arrays.
static MCNode* ListEntry(MCNode* node,size_t i) {
    if(!node||node->GetType()!=TAG_LIST) return nullptr;
    auto& list=static_cast<MCListNode*>(node)->GetValue();
    return i<list.size()?list[i]:nullptr;
}
static bool WriteEquipmentItem(EntityNBT& n,MCNode* node,std::map<std::string,size_t>& diag) {
    std::vector<MCSlot> items;
    if(auto* fields=CompoundFields(node)) {
        ReadStoredItem(*fields,items,0,"0",0);
    }
    if(items.empty()) {
        n.string("Name",""); n.byte("Count",0); n.shortInt("Damage",0); n.byte("WasPickedUp",0); n.end();
        return n.valid;
    }
    return WriteItem(n,items.front(),diag,false);
}
static bool WriteEquipment(EntityNBT& n,MCNodeMap& f,std::map<std::string,size_t>& diag) {
    auto* modern=CompoundFields(f["equipment"]);
    auto* armor=f["ArmorItems"]; auto* hands=f["HandItems"];
    if(modern||armor) {
        n.list("Armor",10,4);
        const char* names[]={"head","chest","legs","feet"};
        for(size_t i=0;i<4;++i) if(!WriteEquipmentItem(n,modern?(*modern)[names[i]]:ListEntry(armor,3-i),diag)) return false;
    }
    if(modern||hands) {
        n.list("Mainhand",10,1);
        if(!WriteEquipmentItem(n,modern?(*modern)["mainhand"]:ListEntry(hands,0),diag)) return false;
        n.list("Offhand",10,1);
        if(!WriteEquipmentItem(n,modern?(*modern)["offhand"]:ListEntry(hands,1),diag)) return false;
    }
    if((modern&&((*modern)["body"]||(*modern)["saddle"]))||f["body_armor_item"]||f["SaddleItem"]) ++diag["unmapped_body_or_saddle_equipment"];
    return n.valid;
}
static bool HasTag(MCNodeMap& fields,const std::string& tag) {
    auto* n=fields["Tags"];
    if(!n||n->GetType()!=TAG_LIST) return false;
    for(auto* v:static_cast<MCListNode*>(n)->GetValue()) if(MCNBTString(v)==tag) return true;
    return false;
}
static bool ReadVector(MCNode* n,std::vector<float>& values,size_t count) {
    if(!n||n->GetType()!=TAG_LIST) return false;
    const auto& list=static_cast<MCListNode*>(n)->GetValue();
    if(list.size()!=count) return false;
    for(auto* v:list) {
        if(!v||(v->GetType()!=TAG_FLOAT&&v->GetType()!=TAG_DOUBLE&&v->GetType()!=TAG_INT)) return false;
        const double x=MCNBTNumber(v); if(!std::isfinite(x)) return false;
        values.push_back(float(x));
    }
    return true;
}
static void FloatList(EntityNBT& n,const std::string& name,const std::vector<float>& v) {
    n.list(name,5,v.size()); for(float f:v) n.floating(f);
}
}
bool MCEncodeBedrockEntities(MCNodeList* blocks,MCNodeList* actors,int chunkX,int chunkZ,int dimension,MCBedrockEntityRecords& out,const std::map<std::array<int,3>,int>& shulkerFacing) {
    out=MCBedrockEntityRecords{};
    // Only native block-entity schemas for which the basic storage format is
    // known are emitted. Unsupported machinery remains in the Java source.
    static const std::map<std::string,std::string> containers={
        {"minecraft:chest","Chest"},{"Chest","Chest"},{"minecraft:trapped_chest","Chest"},{"minecraft:barrel","Barrel"},
        {"minecraft:hopper","Hopper"},{"minecraft:dispenser","Dispenser"},{"minecraft:dropper","Dropper"},
        {"minecraft:shulker_box","ShulkerBox"},{"minecraft:furnace","Furnace"},{"minecraft:blast_furnace","BlastFurnace"},
        {"minecraft:smoker","Smoker"},{"minecraft:brewing_stand","BrewingStand"},
        {"minecraft:chiseled_bookshelf","ChiseledBookshelf"},{"minecraft:lectern","Lectern"},
        {"minecraft:decorated_pot","DecoratedPot"},{"minecraft:mob_spawner","MobSpawner"},
        {"minecraft:sculk_sensor","SculkSensor"},{"minecraft:calibrated_sculk_sensor","CalibratedSculkSensor"},
        {"minecraft:sculk_catalyst","SculkCatalyst"},{"minecraft:sculk_shrieker","SculkShrieker"}};
    struct StorageVisual { std::string kind; std::array<int,3> pos; };
    std::set<std::array<int,3>> arcadeUpperOwners, rackVisualOwners;
    if(actors) for(auto* actor:*actors) if(auto* fields=CompoundFields(actor)) {
        if(MCNBTString((*fields)["id"])!="minecraft:item_display") continue;
        const bool arcade=HasTag(*fields,"cinterforge.visual.cinterforge") && HasTag(*fields,"cinterforge.arcade_upper");
        const bool rack=HasTag(*fields,"cinterforge.visual.magazine_rack") && HasTag(*fields,"cinterforge.visual_lifted");
        if(!arcade&&!rack) continue;
        std::vector<float> pos;
        if(!ReadVector((*fields)["Pos"],pos,3)) continue;
        const std::array<int,3> owner={int(std::floor(pos[0])),int(std::floor(pos[1]))-(HasTag(*fields,"cinterforge.visual_lifted")?1:0),int(std::floor(pos[2]))};
        if(arcade) arcadeUpperOwners.insert(owner);
        if(rack) rackVisualOwners.insert(owner);
    }
    std::vector<StorageVisual> storageVisuals;
    if(blocks) for(auto* node:*blocks) {
        auto* f=CompoundFields(node); if(!f) { ++out.diagnostics["invalid_block_entity"]; continue; }
        auto& fields=*f; const std::string id=MCNBTString(fields["id"]);
        auto kind=MCJavaObjectKind(fields);
        if(kind.empty() && id=="minecraft:chiseled_bookshelf" && fields["x"] && fields["y"] && fields["z"]) {
            const std::array<int,3> owner={int(MCNBTNumber(fields["x"])),int(MCNBTNumber(fields["y"])),int(MCNBTNumber(fields["z"]))};
            if(rackVisualOwners.count(owner)) {kind="magazine_rack"; ++out.diagnostics["rack_identity_from_java_visual"];}
        }
        if(!kind.empty()) ++out.diagnostics["custom_block_entity:"+kind];
        const auto it=containers.find(id);
        const bool sign=id=="Sign"||id=="minecraft:sign"||id=="minecraft:hanging_sign"||id=="minecraft:wall_hanging_sign";
        if(it==containers.end()&&!sign) { ++out.diagnostics["unmapped_block_entity:"+id]; continue; }
        if(!fields["x"]||!fields["y"]||!fields["z"]) return false;
        const bool customStorage=(kind=="collection" && id=="minecraft:shulker_box") ||
                                 (kind=="magazine_rack" && id=="minecraft:chiseled_bookshelf");
        const bool arcade=kind=="cinterforge" && id=="minecraft:lectern";
        if(customStorage||arcade) storageVisuals.push_back({kind,{int(MCNBTNumber(fields["x"])),int(MCNBTNumber(fields["y"])),int(MCNBTNumber(fields["z"]))}});
        EntityNBT n; n.compound(""); n.string("id",sign?(id.find("hanging")!=std::string::npos?"HangingSign":"Sign"):it->second);
        n.integer("x",int(MCNBTNumber(fields["x"]))); n.integer("y",int(MCNBTNumber(fields["y"]))); n.integer("z",int(MCNBTNumber(fields["z"]))); n.byte("isMovable",1);
        if(id=="minecraft:shulker_box") {
            const std::array<int,3> pos={int(MCNBTNumber(fields["x"])),int(MCNBTNumber(fields["y"])),int(MCNBTNumber(fields["z"]))};
            const auto facing=shulkerFacing.find(pos);
            if(facing!=shulkerFacing.end() && facing->second>=0 && facing->second<=5) n.byte("facing",facing->second);
            else ++out.diagnostics["missing_shulker_facing"];
        }
        if(sign) {
            MCSign text(fields);
            auto side=[&](const std::string& sideName,bool front) {
                std::string value;
                auto* sideFields=CompoundFields(fields[front?"front_text":"back_text"]);
                if(front) { for(int i=0;i<4;++i) { if(i) value+='\n'; value+=PlainText(text.text[i]); } }
                else if(sideFields) if(auto* msgs=(*sideFields)["messages"]; msgs&&msgs->GetType()==TAG_LIST) {
                    bool first=true; for(auto* page:static_cast<MCListNode*>(msgs)->GetValue()) { if(!first) value+='\n'; first=false; value+=PlainText(BookText(page)); }
                }
                n.compound(sideName); n.string("Text",value); n.byte("HideGlowOutline",0); n.integer("SignTextColor",int(0xff000000u));
                n.byte("IgnoreLighting",sideFields?int(MCNBTNumber((*sideFields)["has_glowing_text"])):0); n.byte("PersistFormatting",1); n.end();
            };
            side("FrontText",true); side("BackText",false); n.byte("IsWaxed",int(MCNBTNumber(fields["is_waxed"])));
        } else {
            MCChest storage(fields);
            auto shortField=[&](const char* to,const char* modern,const char* old) {
                auto* value=fields[modern]?fields[modern]:fields[old];
                if(value) n.shortInt(to,int(std::clamp(MCNBTNumber(value),-32768.0,32767.0)));
            };
            if(id=="minecraft:lectern") {
                if(!storage.contents.empty()) {
                    n.compound("book"); if(!WriteItem(n,storage.contents.front(),out.diagnostics,false)) return false;
                    n.byte("hasBook",1); n.integer("totalPages",int(storage.contents.front().bookPages.size()));
                    n.integer("page",int(MCNBTNumber(fields["Page"]?fields["Page"]:fields["page"]))/2);
                } else n.byte("hasBook",0);
            } else if(id=="minecraft:chiseled_bookshelf") {
                n.list("Items",10,6);
                for(int i=0;i<6;++i) {
                    const auto item=std::find_if(storage.contents.begin(),storage.contents.end(),[i](const MCSlot& x){return x.fSlot==i;});
                    if(item==storage.contents.end()) WriteEmptyItem(n);
                    else if(!WriteItem(n,*item,out.diagnostics,false)) return false;
                }
                if(fields["last_interacted_slot"]) n.integer("LastInteractedSlot",int(MCNBTNumber(fields["last_interacted_slot"])));
            } else if(id=="minecraft:mob_spawner") {
                auto* spawn=CompoundFields(fields["SpawnData"]?fields["SpawnData"]:fields["spawn_data"]);
                if(spawn) {
                    auto* entity=CompoundFields((*spawn)["entity"]); auto mob=MCNBTString(entity?(*entity)["id"]:(*spawn)["id"]);
                    static const std::map<std::string,std::string> names={{"minecraft:zombified_piglin","minecraft:zombie_pigman"},{"minecraft:evoker","minecraft:evocation_illager"},{"minecraft:villager","minecraft:villager_v2"},{"minecraft:zombie_villager","minecraft:zombie_villager_v2"}};
                    const auto alias=names.find(mob); if(alias!=names.end()) mob=alias->second;
                    static const std::set<std::string> supported={"minecraft:zombie","minecraft:skeleton","minecraft:spider","minecraft:cave_spider","minecraft:blaze","minecraft:silverfish","minecraft:magma_cube","minecraft:creeper","minecraft:pig","minecraft:zombie_pigman","minecraft:evocation_illager","minecraft:villager_v2","minecraft:zombie_villager_v2"};
                    if(supported.count(mob)) n.string("EntityIdentifier",mob); else ++out.diagnostics["unmapped_spawner_actor:"+mob];
                } else ++out.diagnostics["missing_spawner_actor"];
                for(const char* key:{"Delay","SpawnRange","MinSpawnDelay","MaxSpawnDelay","SpawnCount","RequiredPlayerRange","MaxNearbyEntities"}) shortField(key,key,key);
                if(fields["SpawnPotentials"]||fields["spawn_potentials"]) ++out.diagnostics["spawner_potentials_not_fully_mapped"];
            } else if(id=="minecraft:decorated_pot") {
                n.byte("animation",0);
                auto* sherds=fields["sherds"]?fields["sherds"]:fields["shards"];
                auto* sides=CompoundFields(sherds); n.list("sherds",8,4);
                const char* order[]={"back","left","right","front"};
                for(size_t i=0;i<4;++i) {
                    auto* side=sides?(*sides)[order[i]]:ListEntry(sherds,i);
                    auto* item=CompoundFields(side); auto name=MCNBTString(item?(*item)["id"]:side);
                    n.name(name.empty()?"minecraft:brick":name);
                }
                if(auto* item=CompoundFields(fields["item"])) {
                    std::vector<MCSlot> slots; ReadStoredItem(*item,slots,0,"0",0);
                    if(!slots.empty()) { n.compound("item"); if(!WriteItem(n,slots.front(),out.diagnostics,false)) return false; }
                }
            } else if(id.find("sculk_")!=std::string::npos) {
                // Reinitialize native listeners; pending Java vibrations and
                // catalyst charge are not represented as equivalent state.
                if(id=="minecraft:sculk_sensor"||id=="minecraft:calibrated_sculk_sensor") {
                    n.compound("VibrationListener"); n.compound("selector"); n.end(); n.end();
                }
            } else {
                if(id=="minecraft:brewing_stand") {
                    const int mapping[]={1,2,3,0,4};
                    for(auto& slot:storage.contents) if(slot.fSlot>=0&&slot.fSlot<5) slot.fSlot=mapping[slot.fSlot];
                    shortField("CookTime","brew_time","BrewTime"); shortField("FuelAmount","fuel","Fuel");
                    n.shortInt("FuelTotal",fields["total_fuel"]?int(MCNBTNumber(fields["total_fuel"])):20);
                }
                if(id=="minecraft:furnace"||id=="minecraft:blast_furnace"||id=="minecraft:smoker") {
                    shortField("BurnTime","lit_time_remaining","BurnTime"); shortField("CookTime","cooking_time_spent","CookTime"); shortField("BurnDuration","lit_total_time","CookTimeTotal");
                }
                n.list("Items",10,storage.contents.size());
                for(const auto& slot:storage.contents) if(!WriteItem(n,slot,out.diagnostics)) return false;
            }
            const auto name=customStorage?(kind=="collection"?"CinterForge Collection":"CinterForge Magazine Rack"):PlainText(BookText(fields["CustomName"]));
            if(!name.empty()) n.string("CustomName",name);
            WriteLoot(n,fields,out.diagnostics,id,"unmapped_loot_table:");
            // State beyond inventories is deliberately reported (e.g. chest
            // pairing, brewing/furnace progress, lock and loot conditions).
            ++out.diagnostics["block_entity_state_not_fully_mapped:"+id];
        }
        n.end(); if(!n.valid) return false; out.blockEntities+=n.data;
    }
    // Native modern actor records, restricted to known Bedrock identifiers.
    // Position, motion, rotation, name and persistence are common schema;
    // type-specific states, ownership, equipment, trade data and links need
    // separate translation, never a blind Java compound copy.
    static const std::set<std::string> same={"allay","armadillo","axolotl","bat","bee","blaze","bogged","breeze","camel","cat","cave_spider","chicken","cod","cow","creeper","dolphin","donkey","drowned","elder_guardian","ender_dragon","enderman","endermite","fox","frog","ghast","glow_squid","goat","guardian","hoglin","horse","husk","iron_golem","llama","magma_cube","mooshroom","mule","ocelot","panda","parrot","phantom","pig","piglin","piglin_brute","pillager","polar_bear","pufferfish","rabbit","ravager","salmon","sheep","shulker","silverfish","skeleton","skeleton_horse","slime","snow_golem","spider","squid","stray","strider","tadpole","trader_llama","tropicalfish","turtle","vex","warden","witch","wither","wither_skeleton","wolf","zoglin","zombie","zombie_horse","armor_stand","minecart","chest_minecart","hopper_minecart","tnt_minecart","item"};
    static const std::map<std::string,std::string> aliases={{"villager","villager_v2"},{"zombie_villager","zombie_villager_v2"},{"evoker","evocation_illager"},{"vindicator","vindicator"},{"wandering_trader","wandering_trader"},{"tropical_fish","tropicalfish"},{"zombified_piglin","zombie_pigman"}};
    // Coordinates inside Minecraft's world border fit signed 22-bit chunks.
    // Reserve a deterministic 64-bit negative identifier namespace for
    // exported actors; dimension + X + Z + ordinal is injective there.
    if(chunkX<-(1<<21)||chunkX>=(1<<21)||chunkZ<-(1<<21)||chunkZ>=(1<<21)||dimension<0||dimension>2) return false;
    size_t ordinal=0;
    auto visit=[&](auto&& self,MCNode* actor)->bool {
        auto* f=CompoundFields(actor); if(!f) { ++out.diagnostics["invalid_actor"]; return true; }
        auto& fields=*f; const auto full=MCNBTString(fields["id"]);
        const auto id=full.rfind("minecraft:",0)==0?full.substr(10):std::string();
        const auto alias=aliases.find(id);
        const auto target=alias!=aliases.end()?alias->second:same.count(id)?id:std::string();
        const bool visual=HasTag(fields,"cinterforge.cinter_visual") || HasTag(fields,"cinterforge.visual.collection") || HasTag(fields,"cinterforge.visual.magazine_rack") || HasTag(fields,"cinterforge.visual.cinterforge");
        const bool custom=id=="villager" && HasTag(fields,"cinterforge.cinter");
        // The Java display is merely a follower of the real librarian. Only
        // the real tagged villager becomes the canonical Bedrock Cinter actor.
        if(visual) return true;
        if(!custom && target.empty()) ++out.diagnostics["unmapped_actor:"+full];
        else {
            std::vector<float> pos,motion,rotation;
            if(!ReadVector(fields["Pos"],pos,3)) return false;
            if(!ReadVector(fields["Motion"],motion,3)) motion={0,0,0};
            if(!ReadVector(fields["Rotation"],rotation,2)) rotation={0,0};
            if(++ordinal>65535) return false;
            const uint64_t unique=0x8000000000000000ULL|(uint64_t(dimension)<<60)|(uint64_t(chunkX+(1<<21))<<38)|(uint64_t(chunkZ+(1<<21))<<16)|ordinal;
            const uint64_t key=(unique^0xffffffff00000000ULL)+0x100000000ULL;
            std::string storageKey; for(int i=7;i>=0;--i) storageKey.push_back(char(key>>(i*8)));
            EntityNBT n; n.compound(""); n.string("identifier",custom?"cinter:cinter":"minecraft:"+target); n.longInt("UniqueID",unique); n.integer("DimensionId",dimension);
            FloatList(n,"Pos",pos); FloatList(n,"Motion",motion); FloatList(n,"Rotation",rotation);
            n.byte("OnGround",int(MCNBTNumber(fields["OnGround"]))); n.byte("Persistent",custom?1:int(MCNBTNumber(fields["PersistenceRequired"])));
            const auto name=PlainText(BookText(fields["CustomName"])); if(!name.empty()) n.string("CustomName",name);
            // Preserve authored Person identity through the existing native
            // conversion; Bedrock's interaction hook must not guess by name.
            if(id=="villager") {
                std::vector<std::string> tags;
                auto* sourceTags=fields["Tags"];
                if(sourceTags&&sourceTags->GetType()==TAG_LIST) {
                    for(auto* value:static_cast<MCListNode*>(sourceTags)->GetValue()) {
                        const auto tag=MCNBTString(value);
                        if(tag.rfind("cinterforge.story_person.",0)==0 && tag.size()<=152)
                            tags.push_back(tag);
                    }
                }
                if(!tags.empty()) { n.list("Tags",8,tags.size()); for(const auto& tag:tags) n.name(tag); }
            }
            n.compound("internalComponents"); n.compound("EntityStorageKeyComponent"); n.string("StorageKey",storageKey); n.end(); n.end();
            if(id=="item") {
                auto* item=CompoundFields(fields["Item"]?fields["Item"]:fields["item"]);
                std::vector<MCSlot> slots; if(item) ReadStoredItem(*item,slots,0,"0",0);
                if(slots.size()!=1) { ++out.diagnostics["unmapped_dropped_item"]; return true; }
                n.compound("Item"); if(!WriteItem(n,slots.front(),out.diagnostics,false)) return false;
                if(fields["Age"]) n.shortInt("Age",int(MCNBTNumber(fields["Age"])));
                if(fields["Health"]) n.shortInt("Health",int(MCNBTNumber(fields["Health"])));
            } else if(custom) {
                // Java villager offers and job-site brain are not native Cinter
                // entity state. Retain them in Java; do not copy incompatible NBT.
                ++out.diagnostics["cinter_java_librarian_state_not_mapped"];
            } else {
                if(!WriteEquipment(n,fields,out.diagnostics)) return false;
                // Minecart and villager slots have the same index semantics in
                // both editions; horse-family slots require a separate mapping.
                auto* inventory=fields["Items"]?fields["Items"]:fields["Inventory"];
                if(inventory) {
                    if(id=="chest_minecart"||id=="hopper_minecart"||id=="villager") {
                        std::vector<MCSlot> slots;
                        ReadStoredItems(inventory,slots,"",0,false);
                        n.list("ChestItems",10,slots.size());
                        for(const auto& slot:slots) if(!WriteItem(n,slot,out.diagnostics)) return false;
                    } else ++out.diagnostics["unmapped_actor_inventory:"+full];
                }
                if(id=="chest_minecart"||id=="hopper_minecart") WriteLoot(n,fields,out.diagnostics,full,"unmapped_actor_loot_table:");
                else if(fields["LootTable"]||fields["loot_table"]) ++out.diagnostics["unmapped_actor_loot_table:"+full];
            }
            n.end(); if(!n.valid) return false;
            out.actors.emplace_back(storageKey,std::move(n.data));
            ++out.diagnostics["actor_state_not_fully_mapped:"+full];
        }
        if(auto* passengers=fields["Passengers"]; passengers&&passengers->GetType()==TAG_LIST) {
            ++out.diagnostics["unmapped_passenger_links:"+full];
            for(auto* passenger:static_cast<MCListNode*>(passengers)->GetValue()) if(!self(self,passenger)) return false;
        }
        return true;
    };
    if(actors) for(auto* actor:*actors) if(!visit(visit,actor)) return false;
    for(const auto& visual:storageVisuals) {
        if(++ordinal>65535) return false;
        const uint64_t unique=0x8000000000000000ULL|(uint64_t(dimension)<<60)|(uint64_t(chunkX+(1<<21))<<38)|(uint64_t(chunkZ+(1<<21))<<16)|ordinal;
        const uint64_t key=(unique^0xffffffff00000000ULL)+0x100000000ULL;
        std::string storageKey; for(int i=7;i>=0;--i) storageKey.push_back(char(key>>(i*8)));
        EntityNBT n; n.compound(""); n.string("identifier","cinter:"+visual.kind+"_visual"); n.longInt("UniqueID",unique); n.integer("DimensionId",dimension);
        const bool lifted=visual.kind=="magazine_rack";
        FloatList(n,"Pos",{float(visual.pos[0])+0.5f,float(visual.pos[1])+(lifted?1.0f:0.0f),float(visual.pos[2])+0.5f});
        FloatList(n,"Motion",{0,0,0}); FloatList(n,"Rotation",{0,0}); n.byte("Persistent",1); n.byte("OnGround",0);
        if(lifted) { n.list("Tags",8,1); n.name("cinterforge.visual_lifted"); }
        if(visual.kind=="cinterforge" && arcadeUpperOwners.count(visual.pos)) {
            n.list("Tags",8,1); n.name("cinterforge.arcade_upper");
        }
        n.compound("internalComponents"); n.compound("EntityStorageKeyComponent"); n.string("StorageKey",storageKey); n.end(); n.end(); n.end();
        if(!n.valid) return false;
        out.actors.emplace_back(storageKey,std::move(n.data));
    }
    return true;
}

MCStructure::MCStructure(std::string structureName,int x_i, int y_i, int z_i,int width, int height, int length, int rotation_i)
{

    x = x_i;
    y = y_i;
    z = z_i;
	
    entityID = "";
	
    name = structureName;
    author = "";
    metadata = "";
    posX = 0;
    posY = 0;
    posZ = 0;
    sizeX = width;
    sizeY = height;
    sizeZ = length;
	
	if(rotation_i == 90)
		rotation = "CLOCKWISE_90";
	else  if(rotation_i == 180)
		rotation = "CLOCKWISE_180";
	else  if(rotation_i == 270)
		rotation = "COUNTERCLOCKWISE_90";
	else
		rotation = "NONE";
		
    mirror = "NONE";
    mode = "LOAD";
    ignoreEntities = 1;
	
	
    integrity = 1.0f;
    powered = 0;
    showair = 1;
    showboundingbox = 1;
    seed = 0;
}


MCStructure::MCStructure(MCStructure &other) {

    x = other.x;
    y = other.y;
    z = other.z;
    entityID = other.entityID;
	
    name = other.name;
    author = other.author;
    metadata = other.metadata;
    posX = other.posX;
    posY = other.posY;
    posZ = other.posZ;
    sizeX = other.sizeX;
    sizeY = other.sizeY;
    sizeZ = other.sizeZ;
    rotation = other.rotation;
    mirror = other.mirror;
    mode = other.mode;
    ignoreEntities = other.ignoreEntities;
	
	
    integrity = other.integrity;
    powered = other.powered;
    showair = other.showair;
    showboundingbox = other.showboundingbox;
    seed = other.seed;
}

MCStructure::MCStructure(MCNodeMap &entityNodeMap) : MCTileEntity(entityNodeMap)
{
	name=((MCStringNode*)entityNodeMap["name"])->GetValue();
	author=((MCStringNode*)entityNodeMap["author"])->GetValue();
	metadata=((MCStringNode*)entityNodeMap["metadata"])->GetValue();
	posX=((MCIntNode*)entityNodeMap["posX"])->GetValue();
	posY=((MCIntNode*)entityNodeMap["posY"])->GetValue();
	posZ=((MCIntNode*)entityNodeMap["posZ"])->GetValue();
	sizeX=((MCIntNode*)entityNodeMap["sizeX"])->GetValue();
	sizeY=((MCIntNode*)entityNodeMap["sizeY"])->GetValue();
	sizeZ=((MCIntNode*)entityNodeMap["sizeZ"])->GetValue();
	rotation=((MCStringNode*)entityNodeMap["rotation"])->GetValue();
	mirror=((MCStringNode*)entityNodeMap["mirror"])->GetValue();
	mode=((MCStringNode*)entityNodeMap["mode"])->GetValue();
	ignoreEntities=((MCByteNode*)entityNodeMap["ignoreEntities"])->GetValue();
	
	powered=((MCByteNode*)entityNodeMap["powered"])->GetValue();
	showair=((MCByteNode*)entityNodeMap["showair"])->GetValue();
	showboundingbox=((MCByteNode*)entityNodeMap["showboundingbox"])->GetValue();
	
	
	integrity=((MCFloatNode*)entityNodeMap["integrity"])->GetValue();
	seed=(long)((MCLongNode*)entityNodeMap["seed"])->GetValue();

}


void		MCStructure::FreeNodeList()
{
	for(size_t i=0;i<fNodeList.size();i++)
	{
		//delete fNodeList[i];
	}
	fNodeList.clear();
}

void		MCStructure::SetRotation(int rotation_i)
{
	switch(rotation_i)
	{
		case 90:
			rotation="CLOCKWISE_90";
			break;
		case 270:
			rotation="COUNTERCLOCKWISE_90";
			break;
		case 180:
			rotation="CLOCKWISE_180";
			break;
		default:
			rotation="NONE";
			break;
	}
}

MCNodeList	&MCStructure::GetNodeList()
{
	FreeNodeList();
	
	MCStringNode *nameNode=new MCStringNode();
	nameNode->SetName("name");
	nameNode->SetValue(name);
	fNodeList.push_back(nameNode);
	
	
	MCStringNode *authorNode=new MCStringNode();
	authorNode->SetName("author");
	authorNode->SetValue(author);
	fNodeList.push_back(authorNode);
	
	
	MCStringNode *metadataNode=new MCStringNode();
	metadataNode->SetName("metadata");
	metadataNode->SetValue(metadata);
	fNodeList.push_back(metadataNode);
	
	
	MCIntNode *xNode=new MCIntNode();
	xNode->SetName("sizeX");
	xNode->SetValue(sizeX);
	fNodeList.push_back(xNode);
	
	MCIntNode *yNode=new MCIntNode();
	xNode->SetName("sizeY");
	yNode->SetValue(sizeY);
	fNodeList.push_back(yNode);
	
	MCIntNode *zNode=new MCIntNode();
	xNode->SetName("sizeZ");
	zNode->SetValue(sizeZ);
	fNodeList.push_back(zNode);
	
	
	MCIntNode *xpNode=new MCIntNode();
	xpNode->SetName("posX");
	xpNode->SetValue(posX);
	fNodeList.push_back(xpNode);
	
	MCIntNode *ypNode=new MCIntNode();
	ypNode->SetName("posY");
	ypNode->SetValue(posY);
	fNodeList.push_back(ypNode);
	
	MCIntNode *zpNode=new MCIntNode();
	zpNode->SetName("posZ");
	zpNode->SetValue(posZ);
	fNodeList.push_back(zpNode);
	
	
	MCStringNode *rotationNode=new MCStringNode();
	rotationNode->SetName("rotation");
	rotationNode->SetValue(rotation);
	fNodeList.push_back(rotationNode);
	
	
	MCStringNode *mirrorNode=new MCStringNode();
	mirrorNode->SetName("mirror");
	mirrorNode->SetValue(mirror);
	fNodeList.push_back(mirrorNode);
	
	
	MCStringNode *modeNode=new MCStringNode();
	modeNode->SetName("mode");
	modeNode->SetValue(mode);
	fNodeList.push_back(modeNode);
	
	
	MCByteNode *ignoreEntitiesNode=new MCByteNode();
	ignoreEntitiesNode->SetName("ignoreEntities");
	ignoreEntitiesNode->SetValue(ignoreEntities);
	fNodeList.push_back(ignoreEntitiesNode);
	
	
	MCByteNode *poweredNode=new MCByteNode();
	poweredNode->SetName("powered");
	poweredNode->SetValue(powered);
	fNodeList.push_back(poweredNode);
	
	
	MCByteNode *showboundingboxNode=new MCByteNode();
	showboundingboxNode->SetName("showboundingbox");
	showboundingboxNode->SetValue(showboundingbox);
	fNodeList.push_back(showboundingboxNode);
	
	MCByteNode *showairNode=new MCByteNode();
	showairNode->SetName("showair");
	showairNode->SetValue(showair);
	fNodeList.push_back(showairNode);
	
	
	MCFloatNode *integrityNode=new MCFloatNode();
	integrityNode->SetName("integrity");
	integrityNode->SetValue(integrity);
	fNodeList.push_back(integrityNode);
	
	
	MCLongNode *seedNode=new MCLongNode();
	seedNode->SetName("seed");
	seedNode->SetValue(seed);
	fNodeList.push_back(seedNode);
	
	return fNodeList;
}

std::string MCStructure::GetVariantKey()
{
	std::string tempString = "{";
			
	tempString += "metadata:\""+this->metadata+"\",";
	tempString += "mirror:\""+this->mirror+"\",";
	tempString += "author:\""+this->author+"\",";
	tempString += "rotation:\""+this->rotation+"\",";
	tempString += "id:\"Structure\",";
	tempString += "name:\""+this->name+"\",";
	tempString += "mode:\""+this->mode+"\",";
	
	tempString += "ignoreEntities:"+std::to_string(this->ignoreEntities)+"b,";
	tempString += "powered:"+std::to_string(this->powered)+"b,";
	tempString += "seed:"+std::to_string(this->seed)+"L,";
	tempString += "integrity:"+std::to_string(this->integrity)+"f,";
	tempString += "showair:"+std::to_string(this->showair)+"b,";
	tempString += "showboundingbox:"+std::to_string(this->showboundingbox)+"b,";
	tempString += "posX:"+std::to_string(this->posX)+",";
	tempString += "posY:"+std::to_string(this->posY)+",";
	tempString += "posZ:"+std::to_string(this->posZ)+",";
	tempString += "sizeX:"+std::to_string(this->sizeX)+",";
	tempString += "sizeY:"+std::to_string(this->sizeY)+",";
	tempString += "sizeZ:"+std::to_string(this->sizeZ);
	
	
	tempString = tempString + " }";
	
	return tempString;
}


MCCommand::MCCommand(std::string command_i)
{
	command = command_i;
	trackOutput = true;
	mode = "SEQUENCE";
	conditional = false;
	automatic = true;
}

MCCommand::~MCCommand()
{
	FreeNodeList();
}
void		MCCommand::FreeNodeList()
{
	for(size_t i=0;i<fNodeList.size();i++)
	{
		//delete fNodeList[i];
	}
	fNodeList.clear();
}

MCVillageInfo::MCVillageInfo(MCVillageInfo &other)
{
    x = other.x;
    y = other.y;
    z = other.z;
    entityID = other.entityID;
    nameForSorting = other.nameForSorting;

    bellX = other.bellX;
    bellY = other.bellY;
    bellZ = other.bellZ;

    minX = other.minX;
    minZ = other.minZ;
    maxX = other.maxX;
    maxZ = other.maxZ;

    villagerCount = other.villagerCount;
    ironGolemCount = other.ironGolemCount;
    bellCount = other.bellCount;
    authoredPlace = other.authoredPlace;

    chestCount = other.chestCount;
    signCount = other.signCount;
    totalChestItems = other.totalChestItems;

    villagersByProfession = other.villagersByProfession;
}

MCVillageInfo::MCVillageInfo(MCNodeMap &entityNodeMap) : MCTileEntity(entityNodeMap)
{
    bellX = x;
    bellY = y;
    bellZ = z;

    minX = x;
    minZ = z;
    maxX = x;
    maxZ = z;

    villagerCount = 0;
    ironGolemCount = 0;
    bellCount = 1;

    nameForSorting = "Village_" + std::to_string(bellX) + "_" + std::to_string(bellZ);
}
MCNodeList	&MCCommand::GetNodeList()
{
	FreeNodeList();
	
	
	MCStringNode *commandNode=new MCStringNode();
	commandNode->SetName("Command");
	commandNode->SetValue(command);
	fNodeList.push_back(commandNode);
	
	
	MCStringNode *modeNode=new MCStringNode();
	modeNode->SetName("mode");
	modeNode->SetValue(mode);
	fNodeList.push_back(modeNode);
	
	
	MCStringNode *customNameNode=new MCStringNode();
	customNameNode->SetName("CustomName");
	customNameNode->SetValue("@");
	fNodeList.push_back(customNameNode);
	
	
	MCStringNode *idNode=new MCStringNode();
	idNode->SetName("id");
	idNode->SetValue("Control");
	fNodeList.push_back(idNode);
	
	MCByteNode *trackOutputNode=new MCByteNode();
	trackOutputNode->SetName("TrackOutput");
	trackOutputNode->SetValue(trackOutput);
	fNodeList.push_back(trackOutputNode);
	
	MCIntNode *successNode=new MCIntNode();
	successNode->SetName("successCount");
	successNode->SetValue(1);
	fNodeList.push_back(successNode);
	
	
	MCByteNode *conditionMetNode=new MCByteNode();
	conditionMetNode->SetName("conditionMet");
	conditionMetNode->SetValue(1);
	fNodeList.push_back(conditionMetNode);
	
	MCByteNode *autoNode=new MCByteNode();
	autoNode->SetName("auto");
	autoNode->SetValue(automatic);
	fNodeList.push_back(autoNode);
	
	
	MCByteNode *poweredNode=new MCByteNode();
	poweredNode->SetName("powered");
	poweredNode->SetValue(0);
	fNodeList.push_back(poweredNode);
	
	return fNodeList;
}

// short
void MCSwap2(void *v)
{
    char    in[2], out[2];
    memcpy(in, v, 2);
    out[0] = in[1];
    out[1] = in[0];
    memcpy(v, out, 2);
}
// int and float
void MCSwap4(void *v)
{
    char    in[4], out[4];
    memcpy(in, v, 4);
    out[0] = in[3];
    out[1] = in[2];
    out[2] = in[1];
    out[3] = in[0];
    memcpy(v, out, 4);
}
// long double
void MCSwap8(void *v)
{
    char    in[8], out[8];
    memcpy(in, v, 8);
    out[0] = in[7];
    out[1] = in[6];
    out[2] = in[5];
    out[3] = in[4];
    out[4] = in[3];
    out[5] = in[2];
    out[6] = in[1];
    out[7] = in[0];
    memcpy(v, out, 8);
}

MCNode::MCNode() 
{
	std::string tempString((char*)"");
	nodeName = tempString;
	fParentIsList = false;
}
MCNode::~MCNode() 
{
}
	
void	MCNode::SetName(const char *name)	
{
	if(!name) 
		return; 
	std::string tempString(name);
	nodeName.reserve(strlen(name) + 1);
	nodeName = tempString;
}
	

MCEndNode	*MCEndNode::Make()
{
	MCEndNode * tempNode = new MCEndNode;
	return tempNode;
}

MCByteNode	*MCByteNode::Make(char *name,unsigned char value)
{
	MCByteNode * tempNode = new MCByteNode;
	tempNode->SetName(name);
	tempNode->SetValue(value);
	return tempNode;
}

MCShortNode	*MCShortNode::Make(char *name,short value)  
{ 
	MCShortNode * tempNode = new MCShortNode;
	tempNode->SetName(name);
	tempNode->SetValue(value);
	return tempNode;
}


MCIntNode	*MCIntNode::Make(char *name,int32 value)  
{ 
	MCIntNode * tempNode = new MCIntNode;
	tempNode->SetName(name);
	tempNode->SetValue(value);
	return tempNode;
}


MCLongNode	*MCLongNode::Make(char *name,int64_t value)  
{ 
	MCLongNode * tempNode = new MCLongNode;
	tempNode->SetName(name);
	tempNode->SetValue(value);
	return tempNode;
}


MCFloatNode	*MCFloatNode::Make(char *name,float value)  
{ 
	MCFloatNode * tempNode = new MCFloatNode;
	tempNode->SetName(name);
	tempNode->SetValue(value);
	return tempNode;
}


MCDoubleNode	*MCDoubleNode::Make(char *name,double value)  
{ 
	MCDoubleNode * tempNode = new MCDoubleNode;
	tempNode->SetName(name);
	tempNode->SetValue(value);
	return tempNode;
}

MCByteArrayNode	*MCByteArrayNode::Make(char *name,unsigned char *value, long dataSize)  
{ 
	MCByteArrayNode * tempNode = new MCByteArrayNode;
	tempNode->SetName(name);
	tempNode->SetValue(value, dataSize);
	return tempNode;
}

void MCByteArrayNode::SetValue(unsigned char *value, long size) 
{ 
	data = new unsigned char[size];
	memcpy(data,value, size);
	dataSize = size; 
}

void MCLongArrayNode::SetValue(int64 *value, long size)
{
    data = new int64[size];
    dataSize = size*8;
    memcpy(data,value, dataSize);
}

MCLongArrayNode    *MCLongArrayNode::Make(char *name,int64 *value, long dataSize)
{
    MCLongArrayNode * tempNode = new MCLongArrayNode;
    tempNode->SetName(name);
    tempNode->SetValue(value, dataSize);
    return tempNode;
}


void MCIntArrayNode::SetValue(int *value, long size)
{ 
	data = new int[size];
	dataSize = size*4; 
	memcpy(data,value, dataSize);
}

MCIntArrayNode	*MCIntArrayNode::Make(char *name,int *value, long dataSize)
{ 
	MCIntArrayNode * tempNode = new MCIntArrayNode;
	tempNode->SetName(name);
	tempNode->SetValue(value, dataSize);
	return tempNode;
}
MCStringNode	*MCStringNode::Make(char *name, char *value)  
{ 
	MCStringNode * tempNode = new MCStringNode;
	tempNode->SetName(name);
	tempNode->SetValue(value);
	return tempNode;
}

void MCListNode::SetValue(const std::vector<MCNode*>  &value)
{ 
	data = value; 
	for(unsigned int i=0;i<(int)data.size();i++)
	{
		nodeMap[data[i]->GetName()] = data[i];
	}
}



MCListNode::MCListNode(const MCListNode &other)
{
	nodeType = other.nodeType;
	listType= other.listType;
	nodeName=other.nodeName;
	fParentIsList=other.fParentIsList;
	
	for(unsigned int i=0;i<(int)other.data.size();i++)
	{
		data.push_back(other.data[i]->Copy());
		nodeMap[data[i]->GetName()] = data[i];
	}
}


MCCompoundNode::MCCompoundNode(const MCCompoundNode &other)
{
	nodeType = other.nodeType;
	listType= other.listType;
	nodeName=other.nodeName;
	fParentIsList=other.fParentIsList;
	
	for(unsigned int i=0;i<(int)other.data.size();i++)
	{
		data.push_back(other.data[i]->Copy());
		nodeMap[data[i]->GetName()] = data[i];
	}
}


void	MCNode::WriteHeader(FILE *file) 
{ 
	unsigned short	shortToWrite;
	
	unsigned char	NBTType=nodeType;
	fwrite(&NBTType, 1, 1, file);
	
	char			stringToWrite[256];
	strncpy(stringToWrite, nodeName.c_str(), 255);
	
	shortToWrite=(unsigned short)strlen(stringToWrite);
		
	MCSwap2((void*)&shortToWrite);
	fwrite(&shortToWrite, 2, 1, file);
	MCSwap2((void*)&shortToWrite);
	
	if(shortToWrite)
		fwrite(stringToWrite, 1, shortToWrite, file);
}


//Write out your stuff
void	MCEndNode::WriteNode(FILE *) 
{ 
	//WriteNBTEndList(file);
}
void	MCByteNode::WriteNode(FILE *file) 
{
	if(!fParentIsList)
		WriteHeader(file);

	fwrite(&data, 1, 1, file);
}

void	MCShortNode::WriteNode(FILE *file)  
{ 
	
	if(!fParentIsList)
		WriteHeader(file);
	
	unsigned short	shortToWrite;	
	shortToWrite=data;
	MCSwap2((void*)&shortToWrite);
	fwrite(&shortToWrite, 2, 1, file);
}


void	MCIntNode::WriteNode(FILE *file)  
{ 
	if(!fParentIsList)
		WriteHeader(file);
	
	int	dataToWrite;	
	dataToWrite=data;
	MCSwap4((void*)&dataToWrite);
	fwrite(&dataToWrite, 4, 1, file);
}


void	MCLongNode::WriteNode(FILE *file)  
{ 
	if(!fParentIsList)
		WriteHeader(file);
	
	std::uint64_t	dataToWrite = static_cast<std::uint64_t>(data);
	MCSwap8((void*)&dataToWrite);
	fwrite(&dataToWrite, 8, 1, file);
}


void	MCFloatNode::WriteNode(FILE *file)  
{ 
	if(!fParentIsList)
		WriteHeader(file);
	
	float	dataToWrite;	
	dataToWrite=data;
	MCSwap4((void*)&dataToWrite);
	fwrite(&dataToWrite, 4, 1, file);
}


void	MCDoubleNode::WriteNode(FILE *file)  
{ 
	if(!fParentIsList)
		WriteHeader(file);
	
	double	dataToWrite;	
	dataToWrite=data;
	MCSwap8((void*)&dataToWrite);
	fwrite(&dataToWrite, 8, 1, file);
}

void	MCByteArrayNode::WriteNode(FILE *file)  
{ 
	if(!fParentIsList)
		WriteHeader(file);
	
	unsigned int intToWrite=(unsigned int )dataSize;
	MCSwap4(&intToWrite);
	fwrite(&intToWrite, 4, 1, file);
	if(dataSize)
		fwrite(data, 1, dataSize, file);

}

void	MCIntArrayNode::WriteNode(FILE *file)  
{ 
	if(!fParentIsList)
		WriteHeader(file);
	
	int intToWrite=(int )dataSize/4;
	MCSwap4(&intToWrite);
	fwrite(&intToWrite, 4, 1, file);
	MCSwap4(&intToWrite);
	
	int i;
	for(i=0;i<intToWrite;i++)
		MCSwap4(&data[i]);
		
	if(intToWrite)
		fwrite(data, 1, dataSize, file);
	
	for(i=0;i<intToWrite;i++)
		MCSwap4(&data[i]);

}

void    MCLongArrayNode::WriteNode(FILE *file)
{
    if(!fParentIsList)
        WriteHeader(file);
    
    int intToWrite=(int )dataSize/8;
    MCSwap4(&intToWrite);
    fwrite(&intToWrite, 4, 1, file);
    MCSwap4(&intToWrite);
    
    int i;
    for(i=0;i<intToWrite;i++)
        MCSwap8(&data[i]);
        
    if(intToWrite)
        fwrite(data, 1, dataSize, file);
    
    for(i=0;i<intToWrite;i++)
        MCSwap8(&data[i]);

}
void	MCStringNode::WriteNode(FILE *file)
{ 
	if(!fParentIsList)
		WriteHeader(file);
	
	unsigned short	shortToWrite;
	char			stringToWrite[256];
	
	strncpy(stringToWrite, data.c_str(), 255);
	shortToWrite=(unsigned short)strlen(stringToWrite);
		
	MCSwap2((void*)&shortToWrite);
	fwrite(&shortToWrite, 2, 1, file);
	MCSwap2((void*)&shortToWrite);
	
	if(shortToWrite)
		fwrite(stringToWrite, 1, shortToWrite, file);

}

void	MCListNode::WriteNode(FILE *file)  
{ 
	if(!fParentIsList)
		WriteHeader(file);

	//List Type = Byte
	fwrite(&listType, 1, 1, file);
	
	//Number of nodes in the list
	unsigned int listLength = (unsigned int)data.size();
	MCSwap4(&listLength);
	fwrite(&listLength, 4, 1, file);
	MCSwap4(&listLength);
		
	for(unsigned int i=0;i<listLength;i++)
	{
		data[i]->SetParentIsList(true);
		data[i]->WriteNode(file);
	}
}
void	MCCompoundNode::WriteNode(FILE *file)  
{
	unsigned int listLength = (unsigned int)data.size();
	if(!fParentIsList)
		WriteHeader(file);
		
	for(unsigned int i=0;i<listLength;i++)
	{
		data[i]->WriteNode(file);
	}
	
	unsigned char charToWrite=0;
	fwrite(&charToWrite, 1, 1, file);
}



int MC3DIntBBox::MinecraftVolume()
{
	size.x = max.x-min.x;
	size.y = max.y-min.y;
	size.z = max.z-min.z;
	
	//Minecraft volumes dont include the min or max block
	if(size.x) size.x--;
	if(size.y) size.y--;
	if(size.z) size.z--;
	
    return size.x*size.y*size.z;
}

