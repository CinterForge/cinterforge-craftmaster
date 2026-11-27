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
    
}

MCSign::MCSign(MCNodeMap &entityNodeMap) : MCTileEntity(entityNodeMap)
{
    villageName = "None";
    for (int i = 0; i < 4; i++)
        text[i] = "";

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



static void ReadBook(MCNodeMap& item, MCSlot& slot)
{
    if (slot.fBlockName != "minecraft:written_book" && slot.fBlockName != "minecraft:writable_book") return;
    MCNode* data = item["tag"];
    if (auto* components = item["components"]; components && components->GetType() == TAG_COMPOUND) {
        auto& fields=static_cast<MCCompoundNode*>(components)->GetNodeMap();
        data=fields[slot.fBlockName=="minecraft:written_book"?"minecraft:written_book_content":"minecraft:writable_book_content"];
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
    if (!cf) return {};
    if(size) *size=MCNBTString((*cf)["size"]);
    return MCNBTString((*cf)["kind"]);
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
static void ReadStoredItems(MCNode* list,std::vector<MCSlot>& result,const std::string& parent,unsigned depth,bool wrapped);
static void ReadStoredItem(MCNodeMap& item,std::vector<MCSlot>& result,int slot,const std::string& path,unsigned depth)
{
    if(depth>32) return;
    const auto id=MCNBTString(item["id"]);
    if(id.empty() || id=="minecraft:air") return;
    auto* count=item["count"]?item["count"]:item["Count"];
    MCSlot info(id,slot,count?int(MCNBTNumber(count)):1);
    if(info.fCount<=0) return;
    info.slotPath=path;
    info.objectKind=MCJavaObjectKind(item,&info.objectSize);
    ReadBook(item,info);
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
    if(slot.objectKind=="terminal") {
        static const std::set<std::string> sizes={"1","2","3","4","sm","med","lg","xl"};
        if(sizes.count(slot.objectSize)) return "cinter:terminal_"+slot.objectSize;
    }
    if(slot.objectKind=="card"||slot.objectKind=="binder"||slot.objectKind=="graphic_novel"||slot.objectKind=="collection"||slot.objectKind=="magazine_rack") return "cinter:"+slot.objectKind;
    if(!slot.objectKind.empty()) return {};
    static const std::map<std::string,std::string> renamed={{"minecraft:writable_book","minecraft:writable_book"},{"minecraft:firework_rocket","minecraft:firework_rocket"},{"minecraft:totem_of_undying","minecraft:totem_of_undying"},{"minecraft:oak_boat","minecraft:boat"}};
    auto it=renamed.find(slot.fBlockName);
    return it==renamed.end()?slot.fBlockName:it->second;
}
static bool WriteItem(EntityNBT& n,const MCSlot& slot,std::map<std::string,size_t>& diag,bool includeSlot=true) {
    const std::string id=ItemName(slot);
    // Keep Java backing items for custom types without a valid Bedrock definition,
    // rather than invent an identifier or discard the stack.
    const std::string name=id.empty()?slot.fBlockName:id;
    if(id.empty()) ++diag["unmapped_custom_item:"+slot.objectKind];
    if(name.empty()||slot.fCount<1||slot.fCount>127||slot.fSlot<0||slot.fSlot>255) return false;
    n.string("Name",name); n.byte("Count",slot.fCount); n.shortInt("Damage",0);
    if(includeSlot) n.byte("Slot",slot.fSlot);
    n.byte("WasPickedUp",0);
    if(!slot.bookPages.empty()||!slot.bookTitle.empty()||!slot.bookAuthor.empty()) {
        if(slot.objectKind.empty()) {
            n.compound("tag"); n.string("title",PlainText(slot.bookTitle)); n.string("author",PlainText(slot.bookAuthor));
            n.list("pages",10,slot.bookPages.size());
            for(const auto& page:slot.bookPages) { n.string("text",PlainText(page)); n.string("photoname",""); n.end(); }
            n.end();
        } else ++diag["custom_content_metadata:"+slot.objectKind];
    }
    if(!slot.nested.empty()) ++diag["nested_item_contents:"+slot.fBlockName];
    if(!slot.objectKind.empty() && slot.objectKind!="terminal" && slot.objectKind!="card" && slot.fCount>1) ++diag["custom_stack_size_unverified:"+slot.objectKind];
    n.end(); return n.valid;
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
bool MCEncodeBedrockEntities(MCNodeList* blocks,MCNodeList* actors,int chunkX,int chunkZ,int dimension,MCBedrockEntityRecords& out) {
    out=MCBedrockEntityRecords{};
    // Only native block-entity schemas for which the basic storage format is
    // known are emitted. Unsupported machinery remains in the Java source.
    static const std::map<std::string,std::string> containers={
        {"minecraft:chest","Chest"},{"Chest","Chest"},{"minecraft:trapped_chest","Chest"},{"minecraft:barrel","Barrel"},
        {"minecraft:hopper","Hopper"},{"minecraft:dispenser","Dispenser"},{"minecraft:dropper","Dropper"},
        {"minecraft:shulker_box","ShulkerBox"},{"minecraft:furnace","Furnace"},{"minecraft:blast_furnace","BlastFurnace"},
        {"minecraft:smoker","Smoker"},{"minecraft:brewing_stand","BrewingStand"}};
    if(blocks) for(auto* node:*blocks) {
        auto* f=CompoundFields(node); if(!f) { ++out.diagnostics["invalid_block_entity"]; continue; }
        auto& fields=*f; const std::string id=MCNBTString(fields["id"]);
        const auto kind=MCJavaObjectKind(fields);
        if(!kind.empty()) { ++out.diagnostics["custom_block_entity:"+kind]; continue; }
        const auto it=containers.find(id);
        const bool sign=id=="Sign"||id=="minecraft:sign"||id=="minecraft:hanging_sign"||id=="minecraft:wall_hanging_sign";
        if(it==containers.end()&&!sign) { ++out.diagnostics["unmapped_block_entity:"+id]; continue; }
        if(!fields["x"]||!fields["y"]||!fields["z"]) return false;
        EntityNBT n; n.compound(""); n.string("id",sign?(id.find("hanging")!=std::string::npos?"HangingSign":"Sign"):it->second);
        n.integer("x",int(MCNBTNumber(fields["x"]))); n.integer("y",int(MCNBTNumber(fields["y"]))); n.integer("z",int(MCNBTNumber(fields["z"]))); n.byte("isMovable",1);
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
            MCChest storage(fields); n.list("Items",10,storage.contents.size());
            for(const auto& slot:storage.contents) if(!WriteItem(n,slot,out.diagnostics)) return false;
            const auto name=PlainText(BookText(fields["CustomName"])); if(!name.empty()) n.string("CustomName",name);
            if(fields["LootTable"]||fields["loot_table"]) ++out.diagnostics["unmapped_loot_table:"+id];
            // State beyond inventories is deliberately reported (e.g. chest
            // pairing, brewing/furnace progress, lock and loot conditions).
            ++out.diagnostics["block_entity_state_not_fully_mapped:"+id];
            auto* items=fields["Items"]?fields["Items"]:fields["items"];
            if(items&&items->GetType()==TAG_LIST) for(auto* item:static_cast<MCListNode*>(items)->GetValue()) if(auto* itemFields=CompoundFields(item)) {
                if((*itemFields)["components"]||(*itemFields)["tag"]) ++out.diagnostics["item_components_not_fully_mapped:"+MCNBTString((*itemFields)["id"])];
            }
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
        const bool custom=HasTag(fields,"cinterforge.cinter")||HasTag(fields,"cinterforge.cinter_visual");
        if(custom||target.empty()) ++out.diagnostics["unmapped_actor:"+(custom?std::string("cinterforge:cinter"):full)];
        else {
            std::vector<float> pos,motion,rotation;
            if(!ReadVector(fields["Pos"],pos,3)) return false;
            if(!ReadVector(fields["Motion"],motion,3)) motion={0,0,0};
            if(!ReadVector(fields["Rotation"],rotation,2)) rotation={0,0};
            if(++ordinal>65535) return false;
            const uint64_t unique=0x8000000000000000ULL|(uint64_t(dimension)<<60)|(uint64_t(chunkX+(1<<21))<<38)|(uint64_t(chunkZ+(1<<21))<<16)|ordinal;
            const uint64_t key=(unique^0xffffffff00000000ULL)+0x100000000ULL;
            std::string storageKey; for(int i=7;i>=0;--i) storageKey.push_back(char(key>>(i*8)));
            EntityNBT n; n.compound(""); n.string("identifier","minecraft:"+target); n.longInt("UniqueID",unique); n.integer("DimensionId",dimension);
            FloatList(n,"Pos",pos); FloatList(n,"Motion",motion); FloatList(n,"Rotation",rotation);
            n.byte("OnGround",int(MCNBTNumber(fields["OnGround"]))); n.byte("Persistent",int(MCNBTNumber(fields["PersistenceRequired"])));
            const auto name=PlainText(BookText(fields["CustomName"])); if(!name.empty()) n.string("CustomName",name);
            n.compound("internalComponents"); n.compound("EntityStorageKeyComponent"); n.string("StorageKey",storageKey); n.end(); n.end();
            if(id=="item") {
                auto* item=CompoundFields(fields["Item"]?fields["Item"]:fields["item"]);
                std::vector<MCSlot> slots; if(item) ReadStoredItem(*item,slots,0,"0",0);
                if(slots.size()!=1) { ++out.diagnostics["unmapped_dropped_item"]; return true; }
                n.compound("Item"); if(!WriteItem(n,slots.front(),out.diagnostics,false)) return false;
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

