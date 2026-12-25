#include <algorithm>
#include <cmath>
//
//  CraftMaster
//
//  Copyright (c) 2015 falco. All rights reserved.
//

#include "CraftMaster/Core/CraftMaster.h"
#include "CraftMaster/FormatSupport/minecraft/MCChunk.h"
#include "CraftMaster/FormatSupport/minecraft/MCNBT.h"
#include "CraftMaster/FormatSupport/minecraft/MCNBTWriter.h"



#include <stdio.h>
#include <stdlib.h>


MCChunk::MCChunk() 
{
}

MCChunk::~MCChunk()
{
    for (auto* entity : tileEntityList) delete entity;
    // The flat NBT reader's TAG_END sentinels are not children of the root
    // compound (the owning MCListNode tree owns all the other nodes). Release
    // these standalone sentinels before destroying the root. Large modern
    // worlds otherwise leak one sentinel per nested compound in every chunk.
    for (MCNode* node : chunkNodeList)
        if (node && node->GetType() == TAG_INVALID)
            delete node;
    if (!chunkNodeList.empty())
        delete chunkNodeList.front();
}
    
MCChunk *MCChunk::Make(int chunkX,int chunkZ)
{
    MCChunk *tempChunk=new MCChunk;
    tempChunk->InitializeChunk(chunkX,chunkZ);
    return tempChunk;
}

void MCChunk::ReadJavaPaletteStates(MCCompoundNode* palEntryNode,
                                  std::map<std::string, std::string>& outStates)
{
    outStates.clear();
    if (!palEntryNode)
        return;

    MCNodeMap& palMap = palEntryNode->GetNodeMap();
    MCCompoundNode* propsNode = (MCCompoundNode*)FindNodeAny(palMap, "Properties", "properties");
    if (!propsNode)
        return;

    MCNodeMap& propsMap = propsNode->GetNodeMap();
    for (MCNodeMap::iterator it = propsMap.begin(); it != propsMap.end(); ++it)
    {
        const std::string key = it->first;
        MCNode* node = it->second;
        if (!node)
            continue;

        switch (node->GetType())
        {
            case TAG_STRING:
                outStates[key] = ((MCStringNode*)node)->GetValue();
                break;

            case TAG_BYTE:
                outStates[key] = (((MCByteNode*)node)->GetValue() != 0) ? "true" : "false";
                break;

            case TAG_SHORT:
                outStates[key] = std::to_string((int)((MCShortNode*)node)->GetValue());
                break;

            case TAG_INT:
                outStates[key] = std::to_string(((MCIntNode*)node)->GetValue());
                break;

            case TAG_LONG:
                outStates[key] = std::to_string((long long)((MCLongNode*)node)->GetValue());
                break;

            default:
                break;
        }
    }
}


void MCChunk::SetNodes(MCNodeMap &nodeMap, MCNodeList &nodeListi)
{
    chunkNodeMap = nodeMap;
    chunkNodeList = nodeListi;

    // Java 1.13-1.17 stores chunk contents under the root Level compound.
    // Keep the original root node list for ownership, but decode its Level map.
    MCNode* levelNode = FindNodeAny(chunkNodeMap, "Level", "level");
    if (levelNode && levelNode->GetType() == TAG_COMPOUND)
        chunkNodeMap = static_cast<MCCompoundNode*>(levelNode)->GetNodeMap();

    MCListNode *tileList = nullptr;

    auto it = chunkNodeMap.find("TileEntities");
    if (it != chunkNodeMap.end())
        tileList = (MCListNode*)it->second;

    if (!tileList)
    {
        auto it2 = chunkNodeMap.find("block_entities");
        if (it2 != chunkNodeMap.end())
            tileList = (MCListNode*)it2->second;
    }

    if (!tileList)
        return;

    std::vector<MCNode*> &nodeList2 = tileList->GetValue();
    if (nodeList2.empty())
        return;

    for (size_t i = 0; i < nodeList2.size(); i++)
    {
        MCCompoundNode *entityNodes = (MCCompoundNode*)nodeList2[i];
        if (!entityNodes)
            continue;

        MCNodeMap &entityNodeMap = entityNodes->GetNodeMap();
        MCStringNode *idNode = (MCStringNode*)entityNodeMap["id"];
        if (!idNode)
            continue;

        const std::string id = idNode->GetValue();
        MCTileEntity *entityNode = nullptr;

        // Signs
        if (id == "Sign" ||
            id == "minecraft:sign" ||
            id == "minecraft:sign_standing" ||
            id == "minecraft:sign_wall" ||
            id == "minecraft:hanging_sign" ||
            id == "minecraft:wall_hanging_sign")
        {
            entityNode = new MCSign(entityNodeMap);
        }
        // Structure blocks
        else if (id == "Structure" ||
                 id == "minecraft:structure_block")
        {
            entityNode = new MCStructure(entityNodeMap);
        }
        // Storage we want counted like chests
        else if (MCJavaStorageEntity(entityNodeMap))
        {
            entityNode = new MCChest(entityNodeMap);
        }
        // Village bells
        else if (id == "minecraft:bell" || id == "Bell")
        {
            entityNode = new MCVillageInfo(entityNodeMap);
        }
        else
        {
            entityNode = new MCTileEntity(entityNodeMap);
        }

        tileEntityList.push_back(entityNode);
    }
}
void MCChunk::GetSignsList(std::vector<MCSign *> &signs)
{
    for (size_t i = 0; i < tileEntityList.size(); i++)
    {
        if (!tileEntityList[i])
            continue;

        const std::string &id = tileEntityList[i]->entityID;

        if (id == "Sign" ||
            id == "minecraft:sign" ||
            id == "minecraft:sign_standing" ||
            id == "minecraft:sign_wall" ||
            id == "minecraft:hanging_sign" ||
            id == "minecraft:wall_hanging_sign")
        {
            MCSign *newSign = new MCSign(*(MCSign*)tileEntityList[i]);
            signs.push_back(newSign);
        }
    }
}
MCNodeList* MCChunk::GetRawBlockEntities()
{
    auto* n=FindNodeAny(chunkNodeMap,"block_entities","TileEntities");
    return n && n->GetType()==TAG_LIST ? &static_cast<MCListNode*>(n)->GetValue() : nullptr;
}
MCNodeList* MCChunk::GetRawActors()
{
    auto* n=FindNodeAny(chunkNodeMap,"entities","Entities");
    return n && n->GetType()==TAG_LIST ? &static_cast<MCListNode*>(n)->GetValue() : nullptr;
}
void MCChunk::GetChestList(std::vector<MCChest *> &chests)
{
    for (size_t i = 0; i < tileEntityList.size(); i++)
    {
        if (!tileEntityList[i])
            continue;

        if(auto* storage=dynamic_cast<MCChest*>(tileEntityList[i]))
            chests.push_back(new MCChest(*storage));
    }
    auto* list=FindNodeAny(chunkNodeMap,"entities","Entities");
    if(!list || list->GetType()!=TAG_LIST) return;
    for(auto* node:static_cast<MCListNode*>(list)->GetValue()) {
        if(!node || node->GetType()!=TAG_COMPOUND) continue;
        auto& fields=static_cast<MCCompoundNode*>(node)->GetNodeMap();
        // Index displayed vanilla books using the ordinary storage reader, without
        // representing their entity as a real chest or editable block container.
        const auto actorID=MCNBTString(fields["id"]);
        if(actorID=="minecraft:item_frame" || actorID=="minecraft:glow_item_frame" || actorID=="minecraft:item_display") {
            auto* book=new MCChest();
            if(MCJavaBookDisplay(fields,*book)) { chests.push_back(book); continue; }
            delete book;
        }
        if(actorID!="minecraft:item_display") continue;
        std::string size; int x=0,y=0,z=0,dx=0,dz=0;
        if(!MCJavaTerminalPlacement(fields,size,x,y,z,dx,dz)) continue;
        auto* terminal=new MCChest();
        terminal->entityID="minecraft:item_display"; terminal->ordinaryChest=false;
        terminal->objectKind="terminal"; terminal->objectSize=size;
        terminal->x=x; terminal->y=y; terminal->z=z;
        terminal->objectDX=dx; terminal->objectDZ=dz;
        terminal->villageName="None";
        chests.push_back(terminal);
    }
}

void MCChunk::GetStructureList(std::vector<MCStructure *> &structures)
{
    for(size_t i=0;i<tileEntityList.size();i++)
    {
        if(tileEntityList[i]->entityID == "Structure" || tileEntityList[i]->entityID == "minecraft:structure_block")
        {
            MCStructure *newStructure = new MCStructure(*(MCStructure*)tileEntityList[i]);
            structures.push_back(newStructure);
        }
    }
}

void MCChunk:: GetVillageList(std::vector<MCVillageInfo *> &villages)
{
    for (size_t i = 0; i < tileEntityList.size(); i++)
    {
        MCTileEntity *entity = tileEntityList[i];
        if (!entity)
            continue;

        if (entity->entityID == "minecraft:bell" || entity->entityID == "Bell")
        {
            MCVillageInfo *village = new MCVillageInfo();
            village->bellX = entity->x;
            village->bellY = entity->y;
            village->bellZ = entity->z;

            // Seed bounds from the bell. Region/world passes refine these.
            village->minX = entity->x - 32;
            village->maxX = entity->x + 32;
            village->minZ = entity->z - 32;
            village->maxZ = entity->z + 32;

            village->bellCount = 1;

            // IMPORTANT: world-level POI assignment depends on this.
            village->nameForSorting =
                "Village_" + std::to_string(village->bellX) + "_" + std::to_string(village->bellZ);

            MCLog("Village emitted bell=(" +
                  std::to_string(village->bellX) + "," +
                  std::to_string(village->bellY) + "," +
                  std::to_string(village->bellZ) + ")" +
                  " bounds=(" +
                  std::to_string(village->minX) + "," +
                  std::to_string(village->minZ) + ")-(" +
                  std::to_string(village->maxX) + "," +
                  std::to_string(village->maxZ) + ")" +
                  " villagers=" + std::to_string(village->villagerCount) +
                  " golems=" + std::to_string(village->ironGolemCount));

            villages.push_back(village);
        }
    }
}
void MCChunk::MergeEntityDataFrom(MCChunk *entityChunk)
{
    if (!entityChunk)
        return;

    MCNodeMap &entityMap = entityChunk->chunkNodeMap;

    auto it2 = entityMap.find("entities");
    if (it2 != entityMap.end())
        chunkNodeMap["entities"] = it2->second;
    
    auto it = entityMap.find("Entities");
    if (it != entityMap.end())
        chunkNodeMap["Entities"] = it->second;

}

namespace {
MCNode* MerchantField(const MCNodeMap& fields, const char* key, const char* legacy=nullptr) {
    auto it=fields.find(key);
    if (it!=fields.end() && it->second) return it->second;
    if (!legacy) return nullptr;
    it=fields.find(legacy);
    return it==fields.end()?nullptr:it->second;
}
const MCNodeMap* TradeFields(MCNode* n) {
    return n && n->GetType()==TAG_COMPOUND ? &static_cast<MCCompoundNode*>(n)->GetNodeMap() : nullptr;
}
int TradeInteger(MCNode* n, int fallback=0) {
    if (!n || (n->GetType()!=TAG_BYTE && n->GetType()!=TAG_SHORT && n->GetType()!=TAG_INT && n->GetType()!=TAG_LONG)) return fallback;
    const double value=MCNBTNumber(n);
    return value>=-2147483648.0 && value<=2147483647.0 ? int(value) : fallback;
}
MCTradeItem ReadTradeItem(MCNode* n) {
    MCTradeItem item;
    const auto* fields=TradeFields(n);
    if (!fields) return item;
    item.id=MCNBTString(MerchantField(*fields,"id"));
    // Modern Java item stacks and trade costs omit a quantity of one.
    // Explicit invalid counts still fail; an absent/empty buyB is not an item.
    auto* count=MerchantField(*fields,"count","Count");
    item.count=count ? TradeInteger(count) : 1;
    if (item.count<=0 || item.id=="minecraft:air" || item.id.empty()) return {};
    auto append=[&](const std::string& id,int level) {
        if (id.empty() || level<=0) return;
        if (!item.enchantments.empty()) item.enchantments += ", ";
        item.enchantments += id+" "+std::to_string(level);
    };
    if (auto* components=TradeFields(MerchantField(*fields,"components"))) {
        for (const auto* key:{"minecraft:stored_enchantments","minecraft:enchantments"}) {
            const auto* enchant=TradeFields(MerchantField(*components,key));
            if (!enchant) continue;
            const auto* levels=TradeFields(MerchantField(*enchant,"levels"));
            if (!levels) levels=enchant;
            for (const auto& e:*levels) append(e.first,TradeInteger(e.second));
        }
    }
    if (auto* tag=TradeFields(MerchantField(*fields,"tag"))) {
        for (const auto* key:{"StoredEnchantments","Enchantments"}) {
            auto* list=MerchantField(*tag,key);
            if (!list || list->GetType()!=TAG_LIST) continue;
            for (auto* e:static_cast<MCListNode*>(list)->GetValue()) {
                const auto* enchant=TradeFields(e);
                if (enchant) append(MCNBTString(MerchantField(*enchant,"id")),TradeInteger(MerchantField(*enchant,"lvl")));
            }
        }
    }
    return item;
}
void ReadMerchantOffers(const MCNodeMap& fields, MCVillageEntityPoint& point) {
    const auto* offers=TradeFields(MerchantField(fields,"Offers","offers"));
    auto* recipes=offers ? MerchantField(*offers,"Recipes","recipes") : nullptr;
    if (!recipes || recipes->GetType()!=TAG_LIST) return;
    for (auto* n:static_cast<MCListNode*>(recipes)->GetValue()) {
        const auto* recipe=TradeFields(n);
        if (!recipe) continue;
        MCTradeOffer offer;
        offer.buy=ReadTradeItem(MerchantField(*recipe,"buy"));
        offer.buyB=ReadTradeItem(MerchantField(*recipe,"buyB","buy_b"));
        offer.sell=ReadTradeItem(MerchantField(*recipe,"sell"));
        // Minecraft's saved TradeOffer codec omits default values. In
        // particular untraded offers have uses=0 and maxUses defaults to 4.
        auto* uses=MerchantField(*recipe,"uses");
        auto* maxUses=MerchantField(*recipe,"maxUses","max_uses");
        offer.uses=uses ? TradeInteger(uses,-1) : 0;
        offer.maxUses=maxUses ? TradeInteger(maxUses,-1) : 4;
        offer.demand=TradeInteger(MerchantField(*recipe,"demand"));
        offer.specialPrice=TradeInteger(MerchantField(*recipe,"specialPrice","special_price"));
        offer.priceMultiplier=MCNBTNumber(MerchantField(*recipe,"priceMultiplier","price_multiplier"));
        if (!std::isfinite(offer.priceMultiplier) || offer.priceMultiplier<0 || offer.buy.count<=0 || offer.sell.count<=0 || offer.uses<0 || offer.maxUses<0) continue;
        point.trades.push_back(std::move(offer));
    }
}
} // namespace

bool MCGeneratedStructure::Valid() const
{
    // Reject invalid coordinates and inverted boxes before arithmetic/serialization.
    return !type.empty() && type.size()<=256 && type.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_.:/-")==std::string::npos &&
        chunkX>=-1875000 && chunkX<=1875000 && chunkZ>=-1875000 && chunkZ<=1875000 &&
        minX>=-30000000 && maxX<=30000000 && minZ>=-30000000 && maxZ<=30000000 &&
        minY>=-2048 && maxY<=2047 && minX<=maxX && minY<=maxY && minZ<=maxZ;
}

bool MCChunk::GetGeneratedStructures(std::vector<MCGeneratedStructure>& out)
{
    const auto* structures=TradeFields(FindNodeAny(chunkNodeMap,"structures","Structures"));
    if (!structures) return false;
    const auto* starts=TradeFields(MerchantField(*structures,"starts","Starts"));
    if (!starts) return false;
    bool complete=true;
    for (const auto& pair:*starts) {
        const auto* start=TradeFields(pair.second);
        if (!start) { complete=false; continue; }
        auto* id=MerchantField(*start,"id");
        if (!id || id->GetType()!=TAG_STRING) { complete=false; continue; }
        std::string type=static_cast<MCStringNode*>(id)->GetValue();
        if (type=="INVALID" || type=="invalid" || type=="minecraft:invalid") continue;
        // Legacy vanilla start IDs use capitalized names, unlike modern IDs.
        for (char& c:type) if (c>='A' && c<='Z') c=char(c-'A'+'a');
        MCGeneratedStructure result;
        result.type=type; result.chunkX=xPos; result.chunkZ=zPos;
        auto* cx=MerchantField(*start,"ChunkX","chunkX"), *cz=MerchantField(*start,"ChunkZ","chunkZ");
        // Starts belong to their owning chunk, not a referenced chunk.
        if ((cx && (cx->GetType()!=TAG_INT || TradeInteger(cx)!=xPos)) ||
            (cz && (cz->GetType()!=TAG_INT || TradeInteger(cz)!=zPos))) { complete=false; continue; }
        bool bounded=false;
        auto include=[&](MCNode* n) {
            if (!n || n->GetType()!=TAG_INT_ARRAY) return false;
            auto* a=static_cast<MCIntArrayNode*>(n);
            if (a->GetDataSize()!=6) return false;
            const int* b=a->GetValue();
            MCGeneratedStructure box=result;
            box.minX=b[0];box.minY=b[1];box.minZ=b[2];box.maxX=b[3];box.maxY=b[4];box.maxZ=b[5];
            if (!box.Valid()) return false;
            if (!bounded) { result=box;bounded=true; }
            else {
                result.minX=std::min(result.minX,box.minX);result.minY=std::min(result.minY,box.minY);result.minZ=std::min(result.minZ,box.minZ);
                result.maxX=std::max(result.maxX,box.maxX);result.maxY=std::max(result.maxY,box.maxY);result.maxZ=std::max(result.maxZ,box.maxZ);
            }
            return true;
        };
        auto* bb=MerchantField(*start,"BB","bb");
        if (bb && !include(bb)) { complete=false; continue; }
        auto* children=MerchantField(*start,"Children","children");
        if (children) {
            if (children->GetType()!=TAG_LIST) { complete=false; continue; }
            bool valid=true;
            for (auto* child:static_cast<MCListNode*>(children)->GetValue()) {
                const auto* fields=TradeFields(child);
                if (!fields || !include(MerchantField(*fields,"BB","bb"))) { valid=false; break; }
            }
            // Do not publish an incomplete box as a complete extraction bound.
            if (!valid) { complete=false; continue; }
        }
        if (bounded) out.push_back(std::move(result));
        else complete=false;
    }
    return complete;
}

// Modern Java sections contain 64 biome palette entries (Y,Z,X order).
// A one-entry palette has no packed data. A mixed palette uses padded longs,
// unlike block states it has a minimum of one bit per entry.
bool MCChunk::GetBiomeRuns(std::vector<MCBiomeRun>& runs)
{
    auto* sections=FindNodeAny(chunkNodeMap,"sections","Sections");
    if (!sections || sections->GetType()!=TAG_LIST) return false;
    std::map<int,std::vector<std::string>> decoded;
    bool complete=true;
    for (auto* node:static_cast<MCListNode*>(sections)->GetValue()) {
        const auto* fields=TradeFields(node);
        if (!fields) { complete=false; continue; }
        auto* biome=MerchantField(*fields,"biomes");
        // Lighting-only sections may not carry terrain or biomes.
        if (!biome) { if (MerchantField(*fields,"block_states","Palette")) complete=false; continue; }
        const auto* paletteFields=TradeFields(biome);
        auto* sy=MerchantField(*fields,"Y","y");
        if (!paletteFields || !sy || (sy->GetType()!=TAG_BYTE && sy->GetType()!=TAG_INT)) { complete=false; continue; }
        const int y=sy->GetType()==TAG_BYTE ? int(int8_t(static_cast<MCByteNode*>(sy)->GetValue())) : TradeInteger(sy);
        auto* p=MerchantField(*paletteFields,"palette");
        if (!p || p->GetType()!=TAG_LIST || y < -128 || y > 127 || decoded.count(y)) { complete=false; continue; }
        std::vector<std::string> palette;
        for (auto* entry:static_cast<MCListNode*>(p)->GetValue()) {
            if (!entry || entry->GetType()!=TAG_STRING) { palette.clear(); break; }
            auto id=static_cast<MCStringNode*>(entry)->GetValue();
            if (id.empty() || id.size()>256) { palette.clear(); break; }
            palette.push_back(std::move(id));
        }
        if (palette.empty() || palette.size()>64) { complete=false; continue; }
        std::vector<std::string> cells(64,palette[0]);
        if (palette.size()>1) {
            int bits=1; while ((1u<<bits)<palette.size()) ++bits;
            const int perLong=64/bits;
            auto* d=MerchantField(*paletteFields,"data");
            if (!d || d->GetType()!=TAG_LONG_ARRAY) { complete=false; continue; }
            auto* packed=static_cast<MCLongArrayNode*>(d);
            if (packed->GetDataSize()!=(64+perLong-1)/perLong) { complete=false; continue; }
            bool valid=true;
            for (int i=0;i<64;++i) {
                const auto value=(uint64_t(packed->GetValue()[i/perLong])>>((i%perLong)*bits))&((1u<<bits)-1);
                if (value>=palette.size()) { valid=false; break; }
                cells[i]=palette[value];
            }
            if (!valid) { complete=false; continue; }
        }
        decoded.emplace(y,std::move(cells));
    }
    // Join consecutive sections within each column before caching.
    for (int z=0;z<4;++z) for (int x=0;x<4;++x) {
        MCBiomeRun run;
        for (const auto& section:decoded) for (int y=0;y<4;++y) {
            const int qy=section.first*4+y;
            const auto& type=section.second[(y*4+z)*4+x];
            if (!run.type.empty() && run.type==type && run.maxY+1==qy) { run.maxY=qy; continue; }
            if (!run.type.empty()) runs.push_back(std::move(run));
            run={xPos*4+x,zPos*4+z,qy,qy,type};
        }
        if (!run.type.empty()) runs.push_back(std::move(run));
    }
    return complete && !decoded.empty();
}

void MCChunk::GetVillageEntityPoints(std::vector<MCVillageEntityPoint> &villagers,
                                     std::vector<MCVillageEntityPoint> &ironGolems)
{
    auto* nodeList=GetRawActors();
    if (!nodeList) return;
    for (auto* node:*nodeList) {
        const auto* fields=TradeFields(node);
        if (!fields) continue;
        const auto id=MCNBTString(MerchantField(*fields,"id"));
        const bool isVillager=id=="Villager" || id=="minecraft:villager";
        const bool isTrader=id=="minecraft:wandering_trader" || id=="WanderingTrader";
        const bool isIronGolem=id=="VillagerGolem" || id=="minecraft:iron_golem";
        if (!isVillager && !isTrader && !isIronGolem) continue;
        auto* pos=MerchantField(*fields,"Pos","pos");
        if (!pos || pos->GetType()!=TAG_LIST) continue;
        const auto& coords=static_cast<MCListNode*>(pos)->GetValue();
        if (coords.size()!=3) continue;
        bool valid=true;
        for(auto* n:coords) if(!n || (n->GetType()!=TAG_DOUBLE && n->GetType()!=TAG_FLOAT && n->GetType()!=TAG_INT && n->GetType()!=TAG_LONG && n->GetType()!=TAG_SHORT && n->GetType()!=TAG_BYTE)) valid=false;
        if(!valid) continue;
        const double x=MCNBTNumber(coords[0]), y=MCNBTNumber(coords[1]), z=MCNBTNumber(coords[2]);
        if (!std::isfinite(x)||!std::isfinite(y)||!std::isfinite(z)||std::abs(x)>30000000||std::abs(z)>30000000||std::abs(y)>1000000) continue;
        MCVillageEntityPoint point;
        point.x=int(std::floor(x)); point.y=int(std::floor(y)); point.z=int(std::floor(z));
        if (isIronGolem) { ironGolems.push_back(point); continue; }
        std::string profession="none", biome="plains";
        int level=1;
        const auto* data=TradeFields(MerchantField(*fields,"VillagerData","villagerdata"));
        if (!data) data=TradeFields(MerchantField(*fields,"villager_data"));
        if (data) {
            const auto p=MCNBTString(MerchantField(*data,"profession")), b=MCNBTString(MerchantField(*data,"type"));
            if (!p.empty()) profession=p;
            if (!b.empty()) biome=b;
            level=TradeInteger(MerchantField(*data,"level"),1);
        }
        point.name=MCNBTText(MerchantField(*fields,"CustomName","custom_name"));
        auto* uuid=MerchantField(*fields,"UUID","uuid");
        if(uuid && uuid->GetType()==TAG_INT_ARRAY) {
            auto* array=static_cast<MCIntArrayNode*>(uuid);
            if(array->GetDataSize()==4) {
                char value[33]; const auto* ids=array->GetValue();
                snprintf(value,sizeof(value),"%08x%08x%08x%08x",(unsigned)ids[0],(unsigned)ids[1],(unsigned)ids[2],(unsigned)ids[3]);
                point.uuid=value;
            }
        } else {
            auto* most=MerchantField(*fields,"UUIDMost"), *least=MerchantField(*fields,"UUIDLeast");
            if(most && least && most->GetType()==TAG_LONG && least->GetType()==TAG_LONG) {
                char value[33];
                snprintf(value,sizeof(value),"%016llx%016llx",(unsigned long long)static_cast<MCLongNode*>(most)->GetValue(),(unsigned long long)static_cast<MCLongNode*>(least)->GetValue());
                point.uuid=value;
            }
        }
        point.wandering=isTrader;
        point.level=isTrader?0:level;
        if (isTrader) profession="wandering_trader";
        point.extra=biome+"|"+profession+"|"+std::to_string(point.level);
        ReadMerchantOffers(*fields,point);
        villagers.push_back(std::move(point));
    }
}


int MCChunk::InitializeChunk(int chunkX,int chunkZ)
{
/*
TAG_Compound("")
{
    TAG_Compound("Level")
    {
        TAG_Byte("LightPopulated"): 1
        TAG_Byte_Array("Biomes"): [ 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 4 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 4 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 4 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 4 4 2 2 2 2 2 2 2 2 2 2 2 2 2 2 4 4 2 2 2 2 2 2 2 2 2 2 2 2 2 2 4 4 4 2 2 2 4 4 2 2 2 2 2 2 2 2 4 4 4 4 4 4 4 4 2 2 2 2 2 2 2 2 4 4 4 4 4 4 4 4 2 2 2 2 2 2 2 2 ]
        TAG_List("Entities") [TAG_END]
        {
        }
        TAG_List("TileEntities") [TAG_END]
        {
        }
        
        TAG_Int("xPos"): 0
        TAG_Int("zPos"): 0
        
        Tag_Int_Array("HeightMap"): [ 70 70 70 70 70 70 71 71 71 71 71 71 71 71 71 71 70 70 70 70 70 70 71 71 71 71 71 71 71 71 71 71 70 70 70 70 70 70 70 71 71 71 71 71 71 71 71 71 70 70 70 70 70 70 70 71 71 71 71 71 71 71 71 71 70 70 70 70 70 70 70 71 71 71 71 71 71 71 71 71 70 70 70 70 70 70 71 71 71 71 71 71 71 71 71 71 70 70 70 70 70 71 71 71 71 71 71 71 71 71 71 71 70 70 70 71 71 71 71 71 71 71 71 71 71 71 71 71 70 70 71 71 71 71 71 71 71 71 71 71 71 71 71 71 70 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 70 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 71 72 72 72 72 77 77 77 71 71 71 71 71 71 71 71 71 72 72 72 72 77 79 77 77 71 71 71 71 71 71 71 71 72 72 72 72 ]
        
        TAG_List("Sections") [TAG_COMPOUND]
        {
            TAG_Compound("<null>")
            {
                TAG_Byte_Array("Data"): []
                TAG_Byte_Array("SkyLight"): []
                TAG_Byte_Array("BlockLight"): []
                TAG_Byte("Y"): 0
                TAG_Byte_Array("Blocks"): []
            }
            
        }
        TAG_Byte("V"): 1
        TAG_Long("LastUpdate"): 19
        TAG_Byte("TerrainPopulated"): 1
        TAG_Long("InhabitedTime"): 0
    }
}*/

    xPos = chunkX;
    zPos = chunkZ;
    
//Chunks are 16x16x16 - and there can be up to 16 of them stacked in y
    
    int sceneX=16;
    int sceneY=16;
    int sceneZ=16;
    
    int chunkSize = sceneX*sceneY*sceneZ;
    
    char *blocks=NULL;
    char *data=NULL;
    char *biomes = NULL;
    int *heights = NULL;
    
    

//Create default chunk nodes
    MCCompoundNode *rootNode = new MCCompoundNode;
    chunkNodeList.push_back(rootNode);
    
    MCNodeList rootNodeList;
    MCCompoundNode *levelNode = new MCCompoundNode;
    levelNode->SetName((char*)"Level");
    rootNodeList.push_back(levelNode);
    rootNode->SetValue(rootNodeList);
    
    MCNodeList levelNodeList;
    
    MCListNode *entities = new MCListNode;
    entities->SetName((char*)"Entities");
    //entities->SetListType(TAG_BYTE);
    
    MCListNode *tileEntities = new MCListNode;
    tileEntities->SetName((char*)"TileEntities");
    //tileEntities->SetListType(TAG_BYTE);
    
    MCListNode *sections = new MCListNode;
    sections->SetName((char*)"Sections");
    sections->SetListType(TAG_COMPOUND);
    
    
    //Default biomes
    biomes = new char[sceneX * sceneZ];
    for(int i = 0; i < sceneX * sceneZ; i++)
        biomes[i]=1;

    //Default heights
    heights = new int[sceneX * sceneZ];
    
    for(int i = 0; i < sceneX * sceneZ; i++)
        heights[i]=4;//Assume it's flat for now

    std::vector<MCNode*>    nbtChunks;
    for(int chunk=0;chunk < 2; chunk++)
    {
        blocks = (char*) new char[chunkSize];
        data = (char*) new char[chunkSize];
        
        if(!blocks || !data)
            {
            return 0;
            }
        for(int y = 0; y < sceneY; y++)
            {
            for(int xz = 0; xz < sceneX * sceneZ; xz++)
                blocks[xz + y*sceneX * sceneZ] = (y%5)+1;
            }
        //else
        //    memset(blocks,0,chunkSize);
            
        memset(data,0,chunkSize);
    
        MCCompoundNode *chunkNBT = new MCCompoundNode;
        chunkNBT->SetName((char*)"<null>");
        
        MCNodeList chunkNodeList2;
        chunkNodeList2.push_back(MCByteNode::Make((char*)"Y", chunk));
        chunkNodeList2.push_back(MCByteArrayNode::Make((char*)"Data", (unsigned char*)data, chunkSize/2));
        chunkNodeList2.push_back(MCByteArrayNode::Make((char*)"Blocks", (unsigned char*)blocks, chunkSize));
        chunkNodeList2.push_back(MCByteArrayNode::Make((char*)"SkyLight", (unsigned char*)data, chunkSize/2));
        chunkNodeList2.push_back(MCByteArrayNode::Make((char*)"BlockLight", (unsigned char*)data, chunkSize/2));
        
        chunkNBT->SetValue(chunkNodeList2);
        nbtChunks.push_back(chunkNBT);
        delete []blocks;
        delete []data;
    }
    
    sections->SetValue(nbtChunks);
    
    levelNodeList.push_back(MCByteNode::Make((char*)"V", 1));
    levelNodeList.push_back(MCByteNode::Make((char*)"LightPopulated", 0));
    levelNodeList.push_back(MCByteNode::Make((char*)"TerrainPopulated", 1));
    levelNodeList.push_back(MCByteArrayNode::Make((char*)"Biomes", (unsigned char*)biomes, sceneX * sceneZ));
    levelNodeList.push_back(MCIntArrayNode::Make((char*)"HeightMap", heights, sceneX * sceneZ));
    levelNodeList.push_back(entities);
    levelNodeList.push_back(tileEntities);
    levelNodeList.push_back(MCIntNode::Make((char*)"xPos", xPos));
    levelNodeList.push_back(MCIntNode::Make((char*)"zPos", zPos));
    levelNodeList.push_back(MCLongNode::Make((char*)"LastUpdate", 240));
    levelNodeList.push_back(MCLongNode::Make((char*)"InhabitedTime", 0));
    levelNodeList.push_back(sections);
    
    
    levelNode->SetValue(levelNodeList);
    delete []biomes;
    delete []heights;
        
    return 0;
}
int MCChunk::Write(char *chunkPath)
{
    FILE *chunkFile = fopen(chunkPath, "wb");
    SaveNBT(chunkFile, chunkNodeList, STRAT_INFLATE);
    fflush(chunkFile);
    fclose(chunkFile);
    return 0;
}


void MCChunk::MakeItAllGold()
{
    MCListNode *sectionList = (MCListNode*)chunkNodeMap[(const char*)"Sections"];
    if(sectionList)
    {
        std::vector<MCNode*> &nodeList = sectionList->GetValue();
        for(int i=0;i<(int)nodeList.size();i++)
        {
            MCCompoundNode *sectionNodes = (MCCompoundNode*)nodeList[i];
            if(sectionNodes)
            {
                MCNodeMap &sectionNodeMap = sectionNodes->GetNodeMap();
                MCByteArrayNode *blockNode=(MCByteArrayNode*)sectionNodeMap["Blocks"];
                if(blockNode)
                {
                    unsigned char *blockArray = blockNode->GetValue();
                    if(blockArray)
                    {
                        long numBlocks = blockNode->GetDataSize();
                        for(int j=0; j<numBlocks;j++)
                        {
                            if(blockArray[j])
                            {
                                blockArray[j] = 41;
                            }
                        }
                    }
                }
            }
            
        }
    }
}

void GetXZPosFromIndex(int headerIndex, int regionX, int regionZ, int &x, int &z)
{
    int z1 = headerIndex / 32;
    int x1 = headerIndex - z1*32;
    
    int chunkX0 = regionX*X_CHUNKS_PER_REGION;
    int chunkZ0 = regionZ*Z_CHUNKS_PER_REGION;
    
    x = chunkX0 + x1;
    z = chunkZ0 + z1;
}

void GetXZFromXZPos(int xPos, int zPos, int &x1, int &z1)
{
    x1 = xPos;
    z1 = zPos;
    
    x1 = x1%32;
    z1 = z1%32;
    
    if(x1 < 0)
        x1 += 32;
    if(z1 < 0)
        z1 += 32;

}

void GetXZPosFromXZ(int x1, int z1, int regionX, int regionZ, int &xPos, int &zPos)
{
    xPos = regionX*32+x1;
    zPos = regionZ*32+z1;

}
int GetHeaderIndexFromXZPos(int xPos, int zPos)
{
    int x,z;
    
    GetXZFromXZPos( xPos, zPos, x, z);
    
    int headerIndex = x + z * 32;
    
    return headerIndex;
}
int MCChunk::GetHeaderIndex()
{
    return GetHeaderIndexFromXZPos(xPos, zPos);
}

int MCChunk::WritePaddedChunk(FILE *chunkFile)
{
    size_t startLocation = ftell(chunkFile);
    
    int32 chunkLength=0;
    fwrite(&chunkLength, 4, 1, chunkFile);
    
    unsigned char compressionType = STRAT_INFLATE;
    fwrite(&compressionType, 1, 1, chunkFile);
    
    
    int bytesWritten = SaveNBT(chunkFile, chunkNodeList, (nbt_compression_strategy)compressionType);
    
    int paddingSize = kChunkBoundary - (bytesWritten % kChunkBoundary) - 5;
    char paddingBuffer[kChunkBoundary];
    memset(paddingBuffer,0,kChunkBoundary);
    fwrite(paddingBuffer, paddingSize, 1, chunkFile);
    
    chunkLength = bytesWritten;// + 1;//5 + paddingSize;
    
    size_t endLocation = ftell(chunkFile);
    fseek(chunkFile,(long)startLocation,SEEK_SET);
    MCSwap4(&chunkLength);
    fwrite(&chunkLength, 4, 1, chunkFile);
    MCSwap4(&chunkLength);
    fseek(chunkFile,(long)endLocation,SEEK_SET);
    
    return chunkLength;
}


void    MCChunk::FindMinMaxY(MCRect &extractBounds, long &minYArea, long &maxYArea)
{
    
    long chunkX = xPos*16;
    long chunkZ = zPos*16;
    
    long startX = extractBounds.left - chunkX;
    if(startX > 16) return;
    
    long endX = extractBounds.right - chunkX;
    if(endX < 0) return;
    
    long startZ = extractBounds.top - chunkZ;
    if(startZ > 16) return;
    
    long endZ = extractBounds.bottom - chunkZ;
    if(endZ < 0) return;

    //If we made it this far, this chunk is in the extraction bounds
    if(startX < 0 )
        startX = 0;
    
    if(startZ < 0 )
        startZ = 0;
    
    if(endX > 16 )
        endX = 16;
        
    if(endZ > 16 )
        endZ = 16;
    
    
    MCNodeMap sectionNodeMap;
    MCByteArrayNode *blockNode;
    MCByteArrayNode *dataNode;
    MCByteNode *yNode;
    unsigned char *blockArray;
    unsigned char *dataArray;
    MCCompoundNode *sectionNodes;
    long x,y,z;
    long sectionYValue;
    bool hitAir[16][16];
    long maxY[16][16];
    long sectionIndex[16][16];
    for(z=0; z< 16;z++)
    {
        for(x=0; x< 16;x++)
        {
            maxY[x][z] = 0;
            hitAir[x][z] = false;
            sectionIndex[x][z] = 0;
        }
        
    }
    
    MCListNode *sectionList = (MCListNode*)chunkNodeMap[(const char*)"Sections"];
    if(sectionList)
    {
        std::vector<MCNode*> &nodeList = sectionList->GetValue();
        if(!nodeList.size())
            return;
            
        for(int i=(int)nodeList.size()-1;i>=0;i--)
        {
            sectionNodes = (MCCompoundNode*)nodeList[nodeList.size()-i-1];
            if(sectionNodes)
            {
                sectionNodeMap = sectionNodes->GetNodeMap();
                dataNode=(MCByteArrayNode*)sectionNodeMap["Data"];
                blockNode=(MCByteArrayNode*)sectionNodeMap["Blocks"];
                yNode=(MCByteNode*)sectionNodeMap["Y"];
                sectionYValue = yNode->GetValue();
                
                if(blockNode)
                {
                    blockArray = blockNode->GetValue();
                    dataArray = dataNode->GetValue();
                    
                    if(blockArray)
                    {
                        
                        for(y=0;y<16;y++)
                        {
                            for(z=startZ;z<endZ;z++)
                            {
                                for(x=startX;x<endX;x++)
                                {
                                    long blockIndex = x + z*16 + y*16*16;
                        
                        
                                    unsigned char blockID = blockArray[blockIndex];
                                    unsigned char dataValue = dataArray[blockIndex/2];
                                    
                                    if(blockIndex % 2)
                                        dataValue = ((dataArray[blockIndex/2] & 0xf0) >> 4);
                                    else
                                        dataValue = dataArray[blockIndex/2] & 0x0f;
                                    
                                    bool isTransparent = false;
                                    
                                    //MCBlock *blockPtr = GetCraftMasterBlocks()->GetBlock(blockID,dataValue);
                                    
                                    //if(blockPtr && blockPtr->GetBlockColor().alpha == 0)
                                    if(blockID == 0)
                                        isTransparent = true;
                                    
                                    long currentY = y + 16*sectionYValue;
                                    
                                    if(!isTransparent &&
                                        currentY > maxY[x][z])                //Y is bigger than old Y
                                    {
                                        maxY[x][z] = currentY;
                                        sectionIndex[x][z] = (int)(nodeList.size()-i-1);
                                    }
                                    else if (isTransparent)                //Y is smaller than old Y
                                    {
                                        hitAir[x][z] = true;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    
    for(z=startZ; z< endZ;z++)
    {
        for(x=startX; x< endX;x++)
        {
            if(maxY[x][z] > maxYArea)
                maxYArea = maxY[x][z];
            if(maxY[x][z] < minYArea)
                minYArea = maxY[x][z];
        }
        
    }
}

int MCChunk::ResolveCMBlockIndexForPaletteName(const std::string& shortName, MCBlock*& outBlock)
{
    outBlock = NULL;

    std::string minecraftID = "minecraft:" + shortName;
    outBlock = GetCraftMasterBlocks()->GetBlockByMinecraftID(minecraftID);

    if (!outBlock)
        return 0;

    return outBlock->GetBlockID();
}

#ifndef CINTER_CRAFTMASTER_CLI
void    MCChunk::FillSchematic(MCRect &extractBounds, MCRect &, long minY, long maxY, MCSchematic &schematic)
{
    
    long chunkX = xPos*16;
    long chunkZ = zPos*16;
    
    long startX = extractBounds.left - chunkX;
    if(startX > 16) return;
    
    long endX = extractBounds.right - chunkX;
    if(endX < 0) return;
    
    long startZ = extractBounds.top - chunkZ;
    if(startZ > 16) return;
    
    long endZ = extractBounds.bottom - chunkZ;
    if(endZ < 0) return;

    
    //If we made it this far, this chunk is in the extraction bounds
    if(startX < 0 )
        startX = 0;
    
    if(startZ < 0 )
        startZ = 0;
    
    if(endX > 16 )
        endX = 16;
        
    if(endZ > 16 )
        endZ = 16;
    
    
    MCNodeMap sectionNodeMap;
    MCCompoundNode *blockNode;
    MCByteArrayNode *dataNode;
    MCByteNode *yNode1;
    MCNodeList blockArray;
    unsigned char *dataArray;
    MCCompoundNode *sectionNodes;
    long x,y,z;
    long sectionYValue;
    if(!chunkNodeMap.size())
        return;
    
    MCListNode *sectionList = (MCListNode*)chunkNodeMap[(const char*)"Sections"];
    if(sectionList)
    {
        std::vector<MCNode*> &nodeList = sectionList->GetValue();
        if(!nodeList.size())
            return;
            
        for(int i=(int)nodeList.size()-1;i>=0;i--)
        {
            sectionNodes = (MCCompoundNode*)nodeList[nodeList.size()-i-1];
            if(sectionNodes)
            {
                sectionNodeMap = sectionNodes->GetNodeMap();
                dataNode=(MCByteArrayNode*)sectionNodeMap["Data"];
                blockNode=(MCCompoundNode*)sectionNodeMap["Blocks"];
                yNode1=(MCByteNode*)sectionNodeMap["Y"];
                sectionYValue = yNode1->GetValue();
                long currentY = 16*sectionYValue;
                long startY = minY - currentY;
                long endY = maxY - currentY+1;
                
                if(startY >= 16)
                    continue;
                if(endY < 0)
                    continue;
                if(endY > 16)
                    endY = 16;
                if(startY < 0)
                    startY = 0;
                    
                if(blockNode)
                {
                    blockArray = blockNode->GetValue();
                    dataArray = dataNode->GetValue();
                    
                    if(blockArray.size())
                    {
                        
                        for(y=startY;y<endY;y++)
                        {
                            for(z=startZ;z<endZ;z++)
                            {
                                for(x=startX;x<endX;x++)
                                {
                                    long blockIndex = x + z*16 + y*16*16;
                                    long dataIndex = blockIndex/2;
                        
                                    std::string blockName = blockArray[blockIndex]->GetName();
                                    unsigned char dataValue;
                                    
                                    if(blockIndex % 2)
                                        dataValue = ((dataArray[dataIndex] & 0xf0) >> 4);
                                    else
                                        dataValue = dataArray[dataIndex] & 0x0f;
                                    
                            
                                    long schematicY = currentY + y - minY;
                                    long schematicX = chunkX + x - extractBounds.left;
                                    long schematicZ = chunkZ + z - extractBounds.top;
                                    
                                    int sceneX,sceneY,sceneZ;
                                    schematic.GetDimensions(sceneX,sceneY,sceneZ);
                                    
                                    long numBlocks = sceneX*sceneY*sceneZ;
                                    long schematicIndex = schematicX + schematicZ*sceneX + schematicY*sceneX*sceneZ;
                                    if(schematicIndex >= numBlocks)
                                        return;
                                    if(schematicIndex < 0)
                                        return;
                                    schematic.SetBlockAndDataValue((int)schematicIndex,blockName,dataValue);


                                }
                            }
                        }
                    }
                }
            }
        }
    }
    
    MCListNode *tileList = (MCListNode*)chunkNodeMap[(const char*)"TileEntities"];
    
    if(tileList)
    {
        std::vector<MCNode*> &tileNodeList = tileList->GetValue();
        
        for(int t=0;t<(int)tileNodeList.size();t++)
        {
            MCCompoundNode *tileEntityNodes = (MCCompoundNode*)tileNodeList[t]->Copy();
            if(tileEntityNodes)
            {
                MCNodeMap &tileEntityNodeMap = tileEntityNodes->GetNodeMap();
                
                MCIntNode *tileXNode=(MCIntNode*)tileEntityNodeMap["x"];
                MCIntNode *tileYNode=(MCIntNode*)tileEntityNodeMap["y"];
                MCIntNode *tileZNode=(MCIntNode*)tileEntityNodeMap["z"];
                if(tileXNode)
                {
                    int x1 = tileXNode->GetValue();
                    int y1 = tileYNode->GetValue();
                    int z1 = tileZNode->GetValue();
                    
                    if(x1 >= extractBounds.left &&
                        x1 <= extractBounds.right &&
                        y1 >= minY &&
                        y1 <= maxY &&
                        z1 >= extractBounds.top &&
                        z1 <= extractBounds.bottom)
                    {
                        
                        long schematicY = y1 - minY;
                        long schematicX = x1 - extractBounds.left;
                        long schematicZ = z1 - extractBounds.top;
                        
                        tileXNode->SetValue((int)schematicX);
                        tileYNode->SetValue((int)schematicY);
                        tileZNode->SetValue((int)schematicZ);
                        
                        schematic.AddTileEntity((MCCompoundNode*)tileEntityNodes);
                    }
                }
            }
        }
    }
    
    MCListNode *entityList = (MCListNode*)chunkNodeMap[(const char*)"Entities"];
    
    if(entityList)
    {
        std::vector<MCNode*> &nodeList = entityList->GetValue();
            
        for(int e=0;e<(int)nodeList.size();e++)
        {
            MCCompoundNode *entityNodes = (MCCompoundNode*)nodeList[e]->Copy();
            if(entityNodes)
            {
                MCNodeMap &entityNodeMap = entityNodes->GetNodeMap();
                
                
                MCIntNode *xNode=(MCIntNode*)entityNodeMap["x"];
                MCIntNode *yNode=(MCIntNode*)entityNodeMap["y"];
                MCIntNode *zNode=(MCIntNode*)entityNodeMap["z"];
                if(xNode)
                {
                    x = xNode->GetValue();
                    y = yNode->GetValue();
                    z = zNode->GetValue();
                    
                    if(x >= extractBounds.left &&
                        x <= extractBounds.right &&
                        y >= minY &&
                        y <= maxY &&
                        z >= extractBounds.top &&
                        z <= extractBounds.bottom)
                    {
                        
                        long schematicY = y - minY;
                        long schematicX = x - extractBounds.left;
                        long schematicZ = z - extractBounds.top;
                        
                        xNode->SetValue((int)schematicX);
                        yNode->SetValue((int)schematicY);
                        zNode->SetValue((int)schematicZ);
                        
                        schematic.AddEntity((MCCompoundNode*)entityNodes);
                    }
                }
            }
        }
    }
    
}
#endif  // CINTER_CRAFTMASTER_CLI

//
//void MCChunk::FillBlockIDs(MCImageBuffer &blockIDImage, MCImageBuffer &depthImage, MCRect &worldBounds, MCDimension dim)
//{
//    bool hitAir[16][16];
//    bool hitWater[16][16];
//    int maxY[16][16];
//    int maxWaterY[16][16];
//    int sectionIndex[16][16];
//    int sectionIndexWater[16][16];
//    int x,y,z;
//    int blockIndex=0;
//    MCCompoundNode *sectionNodes;
//    MCByteArrayNode *blockNode;
//    MCByteArrayNode *dataNode;
//    MCByteNode *yNode;
//    unsigned char *blockArray;
//    unsigned char *dataArray;
//    int sectionYValue;
//    
//    for(x=0;x<16;x++)
//    {
//        for(z=0;z<16;z++)
//        {
//            maxY[x][z] = 0;
//            maxWaterY[x][z]=0;
//            hitAir[x][z] = false;
//            hitWater[x][z] = false;
//            sectionIndex[x][z] = 0;
//            sectionIndexWater[x][z] = 0;
//        }
//    }
//    
//    MCListNode *sectionList = (MCListNode*)chunkNodeMap[(const char*)"Sections"];
//    if(sectionList)
//    {
//        std::vector<MCNode*> &nodeList = sectionList->GetValue();
//        if(!nodeList.size())
//            return;
//            
//        for(int i=(int)nodeList.size()-1;i>=0;i--)
//        {
//            sectionNodes = (MCCompoundNode*)nodeList[nodeList.size()-i-1];
//            if(sectionNodes)
//            {
//                MCNodeMap &sectionNodeMap = sectionNodes->GetNodeMap();
//                dataNode=(MCByteArrayNode*)sectionNodeMap["Data"];
//                blockNode=(MCByteArrayNode*)sectionNodeMap["Blocks"];
//                yNode=(MCByteNode*)sectionNodeMap["Y"];
//                sectionYValue = yNode->GetValue();
//                
//                if(blockNode)
//                {
//                    blockArray = blockNode->GetValue();
//                    dataArray = dataNode->GetValue();
//                    blockIndex=0;
//                    if(blockArray)
//                    {
//                        
//                        for(y=0;y<16;y++)
//                        {
//                            for(z=0;z<16;z++)
//                            {
//                                for(x=0;x<16;x++)
//                                {
//                                    
//                                    int blockID = blockArray[blockIndex];
//                                    int dataValue = dataArray[blockIndex/2];
//                                    
//                                    if(blockIndex % 2)
//                                        dataValue = ((dataArray[blockIndex/2] & 0xf0) >> 4);
//                                    else
//                                        dataValue = dataArray[blockIndex/2] & 0x0f;
//                                    
//                                    bool isTransparent = false;
//                                    
//                                    MCBlock *blockPtr = GetCraftMasterBlocks()->GetBlockByIndex(blockID);
//                                    
//                                    if(blockPtr == NULL || blockPtr->GetBlockColor().alpha == 0)
//                                        isTransparent = true;
//                                    
//                                        
//                                    if(!isTransparent &&     //Not air
//                                        (dim != kDimensionNether || (!hitAir[x][z])) &&
//                                        (y + 16*sectionYValue) > maxY[x][z])                //Y is bigger than old Y
//                                    {
//                                        maxY[x][z] = y + 16*sectionYValue;
//                                        sectionIndex[x][z] = (int)(nodeList.size()-i-1);
//                                    }
//                                    else if (isTransparent)
//                                        hitAir[x][z] = true;
//                                    
//                                    if(!isTransparent && blockID != 8 && blockID != 9 &&     //Not air
//                                        (dim != kDimensionNether || (!hitWater[x][z])) &&
//                                        (y + 16*sectionYValue) > maxWaterY[x][z])                //Y is bigger than old Y
//                                    {
//                                        maxWaterY[x][z] = y + 16*sectionYValue;
//                                        sectionIndexWater[x][z] = (int)(nodeList.size()-i-1);
//                                    }
//                                    else if(isTransparent || blockID == 8 || blockID == 9)
//                                    {
//                                        hitWater[x][z] = true;
//                                    }
//                                    
//                                        
//                                    blockIndex++;
//                                }
//                            }
//                        }
//                    }
//                }
//            }
//        }
//        
//        //We're done scanning the blocks
//        //Render the map
//        int chunkX = xPos*16;
//        int chunkZ = zPos*16;
//        
//        for(x=0;x<16;x++)
//        {
//            for(z=0;z<16;z++)
//            {
//                sectionNodes = (MCCompoundNode*)nodeList[sectionIndex[x][z]];
//                if(sectionNodes)
//                {
//                    MCNodeMap &sectionNodeMap = sectionNodes->GetNodeMap();
//                    blockNode=(MCByteArrayNode*)sectionNodeMap["Blocks"];
//                    dataNode=(MCByteArrayNode*)sectionNodeMap["Data"];
//                    if(blockNode)
//                    {
//                        
//                        blockArray = blockNode->GetValue();
//                        dataArray = dataNode->GetValue();
//                        if(blockArray)
//                        {
//                            yNode=(MCByteNode*)sectionNodeMap["Y"];
//                            sectionYValue = yNode->GetValue();
//                            y = maxY[x][z] - sectionYValue*16;
//                            blockIndex = x + z*16 + y*16*16;
//    
//                            if(blockIndex < 0)
//                                blockIndex = 0;
//                                
//                            unsigned char blockID = blockArray[blockIndex];
//                            unsigned char dataValue = dataArray[blockIndex/2];
//                            
//                            if(blockIndex % 2)
//                                dataValue = ((dataArray[blockIndex/2] & 0xf0) >> 4);
//                            else
//                                dataValue = dataArray[blockIndex/2] & 0x0f;
//                            
//                            
//                           // MCBlock *blockPtr=GetCraftMasterBlocks()->GetBlock(blockID,dataValue);
//                            
//                            long worldX = chunkX + x - worldBounds.left;
//                            long worldZ = chunkZ + z - worldBounds.top;
//                            
//                            unsigned char *blockIDPtr=blockIDImage.pixels + 4*worldX + worldZ * blockIDImage.rowBytes;
//                            
//                            blockIDPtr[0]=blockID%255;
//                            blockIDPtr[1]=blockID/255;
//                            blockIDPtr[2]=dataValue;
//                            //if(blockPtr)
//                            //    blockIDPtr[3]=blockPtr->GetBlockColor().alpha;
//                            //else
//                                blockIDPtr[3]=255;
//                        }
//                    }
//                }
//            }
//        }
//        
//        for(x=0;x<16;x++)
//        {
//            for(z=0;z<16;z++)
//            {
//                sectionNodes = (MCCompoundNode*)nodeList[sectionIndexWater[x][z]];
//                if(sectionNodes)
//                {
//                    MCNodeMap &sectionNodeMap = sectionNodes->GetNodeMap();
//                    blockNode=(MCByteArrayNode*)sectionNodeMap["Blocks"];
//                    dataNode=(MCByteArrayNode*)sectionNodeMap["Data"];
//                    if(blockNode)
//                    {
//                        
//                        blockArray = blockNode->GetValue();
//                        dataArray = dataNode->GetValue();
//                        if(blockArray)
//                        {
//                            
//                            long worldX = chunkX + x - worldBounds.left;
//                            long worldZ = chunkZ + z - worldBounds.top;
//                            
//                            unsigned char *depthPtr=depthImage.pixels + 2*worldX + worldZ * depthImage.rowBytes;
//                            
//                            depthPtr[0]=maxWaterY[x][z];
//                            depthPtr[1]=255;
//                        }
//                    }
//                }
//            }
//        }
//    }
//}


static std::string StripMinecraftNamespace(const std::string& s)
{
    const std::string prefix = "minecraft:";
    if (s.rfind(prefix, 0) == 0)
        return s.substr(prefix.size());
    return s;
}

MCNode* FindNodeAny(MCNodeMap& map, const char* a, const char* b)
{
    auto it = map.find(a);
    if (it != map.end())
        return it->second;

    if (b)
    {
        it = map.find(b);
        if (it != map.end())
            return it->second;
    }

    return NULL;
}


static int CeilLog2Int(int v)
{
    int bits = 0;
    int x = v - 1;
    while (x > 0)
    {
        x >>= 1;
        bits++;
    }
    return bits;
}
#include <deque>
static std::deque<std::vector<int64_t> > gLegacySectionPackedStorage;

static void ClearLegacySectionPackedStorage()
{
    gLegacySectionPackedStorage.clear();
}

static bool GetLegacySectionBlockAndData(MCCompoundNode* sectionNode,
                                         int voxelIndex,
                                         int& outBlockID,
                                         int& outDataValue)
{
    outBlockID = 0;
    outDataValue = 0;

    if (!sectionNode)
        return false;

    MCNodeMap& sectionMap = sectionNode->GetNodeMap();
    MCByteArrayNode* blocksNode = (MCByteArrayNode*)FindNodeAny(sectionMap, "Blocks", "blocks");
    if (!blocksNode)
        return false;

    unsigned char* blockArray = blocksNode->GetValue();
    if (!blockArray)
        return false;

    const long blockCount = blocksNode->GetDataSize();
    if (voxelIndex < 0 || voxelIndex >= blockCount)
        return false;

    outBlockID = (unsigned char)blockArray[voxelIndex];

    MCByteArrayNode* dataNode = (MCByteArrayNode*)FindNodeAny(sectionMap, "Data", "data");
    if (dataNode)
    {
        unsigned char* dataArray = dataNode->GetValue();
        if (dataArray)
        {
            const long dataIndex = voxelIndex / 2;
            if (dataIndex < dataNode->GetDataSize())
            {
                const unsigned char packed = dataArray[dataIndex];
                if (voxelIndex & 1)
                    outDataValue = (packed >> 4) & 0x0f;
                else
                    outDataValue = packed & 0x0f;
            }
        }
    }

    return true;
}

static bool BuildLegacyDecodedSection(MCCompoundNode* sectionNode, MCDecodedSection& outSection)
{
    if (!sectionNode)
        return false;

    MCNodeMap& sectionMap = sectionNode->GetNodeMap();

    MCNode* yAnyNode = FindNodeAny(sectionMap, "Y", "y");
    if (!yAnyNode)
        return false;

    if (yAnyNode->GetType() == TAG_BYTE)
        outSection.sectionY = ((MCByteNode*)yAnyNode)->GetValue();
    else if (yAnyNode->GetType() == TAG_INT)
        outSection.sectionY = ((MCIntNode*)yAnyNode)->GetValue();
    else if (yAnyNode->GetType() == TAG_SHORT)
        outSection.sectionY = ((MCShortNode*)yAnyNode)->GetValue();
    else
        return false;

    std::map<std::string, int> paletteLookup;
    std::vector<int> voxelPaletteIndices(4096, 0);

    for (int voxelIndex = 0; voxelIndex < 4096; ++voxelIndex)
    {
        int blockID = 0;
        int dataValue = 0;
        if (!GetLegacySectionBlockAndData(sectionNode, voxelIndex, blockID, dataValue))
            return false;

        MCPaletteEntry entry;
        MCBlock* block = NULL;

        if (blockID == 0)
        {
            entry.fullName = "minecraft:air";
            entry.shortName = "air";
            entry.isAir = true;
            entry.isTransparent = true;
        }
        else
        {
            block = GetCraftMasterBlocks()->GetBlockByIndex(blockID);
            if (block && !block->GetMinecraftID().empty())
                entry.fullName = block->GetMinecraftID();
            else
                entry.fullName = "minecraft:air";

            entry.shortName = StripMinecraftNamespace(entry.fullName);
            entry.block = block;
            entry.cmBlockIndex = block ? block->GetBlockID() : 0;
            entry.hasCMBlockIndex = (block != NULL);
            entry.isWater = (entry.fullName == "minecraft:water");
            entry.isAir = (entry.fullName == "minecraft:air" ||
                           entry.fullName == "minecraft:cave_air" ||
                           entry.fullName == "minecraft:void_air");
            entry.isRoof = (entry.fullName == "minecraft:bedrock");

            unsigned char alpha = 0;
            if (block)
                alpha = block->GetBlockColor().alpha;

            entry.isTransparent = (!block || entry.isAir || alpha == 0);
        }

        std::string paletteKey = entry.fullName + "|" + std::to_string(dataValue);
        std::map<std::string, int>::iterator found = paletteLookup.find(paletteKey);
        int paletteIndex = 0;
        if (found == paletteLookup.end())
        {
            paletteIndex = (int)outSection.palette.size();
            outSection.palette.push_back(entry);
            paletteLookup[paletteKey] = paletteIndex;
        }
        else
        {
            paletteIndex = found->second;
        }

        voxelPaletteIndices[(size_t)voxelIndex] = paletteIndex;
    }

    if (outSection.palette.empty())
        return false;

    const int paletteSize = (int)outSection.palette.size();
    if (paletteSize == 1)
    {
        outSection.bitsPerEntry = 0;
        outSection.entriesPerLong = 0;
        outSection.packedData = NULL;
        outSection.packedCount = 0;
        outSection.valid = true;
        return true;
    }

    outSection.bitsPerEntry = CeilLog2Int(paletteSize);
    if (outSection.bitsPerEntry < 4)
        outSection.bitsPerEntry = 4;

    outSection.entriesPerLong = 64 / outSection.bitsPerEntry;
    if (outSection.entriesPerLong <= 0)
        return false;

    const int packedCount = (4096 + outSection.entriesPerLong - 1) / outSection.entriesPerLong;
    gLegacySectionPackedStorage.push_back(std::vector<int64_t>((size_t)packedCount, 0));
    std::vector<int64_t>& packed = gLegacySectionPackedStorage.back();

    const uint64_t mask = (1ULL << outSection.bitsPerEntry) - 1ULL;
    for (int voxelIndex = 0; voxelIndex < 4096; ++voxelIndex)
    {
        const int longIndex = voxelIndex / outSection.entriesPerLong;
        const int indexInLong = voxelIndex % outSection.entriesPerLong;
        const int bitOffset = indexInLong * outSection.bitsPerEntry;
        const uint64_t v = ((uint64_t)voxelPaletteIndices[(size_t)voxelIndex]) & mask;
        packed[(size_t)longIndex] |= (int64_t)(v << bitOffset);
    }

    outSection.packedData = packed.data();
    outSection.packedCount = packedCount;
    outSection.valid = true;
    return true;
}

static bool BuildSectionPalette(MCCompoundNode* blockStatesNode, std::vector<MCPaletteEntry>& outPalette)
{
    outPalette.clear();
    if (!blockStatesNode)
        return false;

    MCNodeMap& bsMap = blockStatesNode->GetNodeMap();
    MCListNode* paletteNode = (MCListNode*)FindNodeAny(bsMap, "palette", "Palette");
    if (!paletteNode)
        return false;

    std::vector<MCNode*>& rawPalette = paletteNode->GetValue();
    if (rawPalette.empty())
        return false;

    for (size_t i = 0; i < rawPalette.size(); ++i)
    {
        MCCompoundNode* palEntryNode = (MCCompoundNode*)rawPalette[i];
        if (!palEntryNode)
            continue;

        MCNodeMap& palMap = palEntryNode->GetNodeMap();
        MCStringNode* nameNode = (MCStringNode*)FindNodeAny(palMap, "Name");
        if (!nameNode)
            continue;

        MCPaletteEntry e;
        e.fullName = nameNode->GetValue();
        e.shortName = StripMinecraftNamespace(e.fullName);
        e.isWater = (e.fullName == "minecraft:water");
        e.isAir = (e.fullName == "minecraft:air" || e.fullName == "minecraft:cave_air" || e.fullName == "minecraft:void_air");
        e.isRoof = (e.fullName == "minecraft:bedrock");
        e.block = GetCraftMasterBlocks()->FindBlockByName(e.shortName);

        // Keep your existing transparency rule:
        // if block missing or alpha == 0 -> treat as transparent
        e.isTransparent = (!e.block || e.block->GetBlockColor().alpha == 0);

        outPalette.push_back(e);
    }

    return !outPalette.empty();
}

static int DecodePaletteIndex(const MCDecodedSection& section, int voxelIndex)
{
    if (!section.valid || section.palette.empty())
        return -1;

    if (section.palette.size() == 1)
        return 0;

    if (!section.packedData || section.packedCount <= 0 || section.entriesPerLong <= 0)
        return -1;

    int longIndex = voxelIndex / section.entriesPerLong;
    int indexInLong = voxelIndex % section.entriesPerLong;

    if (longIndex < 0 || longIndex >= section.packedCount)
        return -1;

    uint64_t word = (uint64_t)section.packedData[longIndex];
    int bitOffset = indexInLong * section.bitsPerEntry;

    uint64_t mask = (1ULL << section.bitsPerEntry) - 1ULL;
    int paletteIndex = (int)((word >> bitOffset) & mask);

    if (paletteIndex < 0 || paletteIndex >= (int)section.palette.size())
        return -1;

    return paletteIndex;
}

// Modern on-disk packed index decoding.
// Since 1.16, entries do not cross long boundaries; if there isn't enough room
// in the current 64-bit word, the next entry starts at bit 0 of the next word. :contentReference[oaicite:1]{index=1}
static bool DecodeBlockStateIndex(
    const int64_t* packedLongs,
    int packedLongCount,
    int paletteSize,
    int voxelIndex,
    int& outIndex)
{
    outIndex = 0;

    if (paletteSize <= 0)
        return false;

    if (paletteSize == 1)
    {
        outIndex = 0;
        return true;
    }

    int bitsPerEntry = CeilLog2Int(paletteSize);
    if (bitsPerEntry < 4)
        bitsPerEntry = 4;

    if (!packedLongs || packedLongCount <= 0)
        return false;

    int entriesPerLong = 64 / bitsPerEntry;
    if (entriesPerLong <= 0)
        return false;

    int longIndex = voxelIndex / entriesPerLong;
    int indexInLong = voxelIndex % entriesPerLong;

    if (longIndex < 0 || longIndex >= packedLongCount)
        return false;

    uint64_t word = (uint64_t)packedLongs[longIndex];
    int bitOffset = indexInLong * bitsPerEntry;

    uint64_t mask;
    if (bitsPerEntry == 64)
        mask = ~0ULL;
    else
        mask = (1ULL << bitsPerEntry) - 1ULL;

    outIndex = (int)((word >> bitOffset) & mask);

    if (outIndex < 0 || outIndex >= paletteSize)
        return false;

    return true;
}

static bool GetModernSectionBlock(
    MCCompoundNode* sectionNodes,
    int x,
    int y,
    int z,
    MCPaletteEntry& outEntry)
{
    if (!sectionNodes)
        return false;

    MCNodeMap& sectionNodeMap = sectionNodes->GetNodeMap();
    MCCompoundNode* blockStatesNode =
        (MCCompoundNode*)FindNodeAny(sectionNodeMap, "block_states", "BlockStates");
    if (!blockStatesNode)
        return false;

    std::vector<MCPaletteEntry> palette;
    if (!BuildSectionPalette(blockStatesNode, palette))
        return false;

    // 0..4095, same coordinate packing your old code used
    int voxelIndex = x + z * 16 + y * 16 * 16;

    if (palette.size() == 1)
    {
        outEntry = palette[0];
        return true;
    }

    MCNodeMap& bsMap = blockStatesNode->GetNodeMap();
    MCLongArrayNode* dataNode = (MCLongArrayNode*)FindNodeAny(bsMap, "data", "Data");

    // In the single-palette case data may be omitted; for multi-palette it should exist.
    if (!dataNode)
        return false;

    int64_t* packed = reinterpret_cast<int64_t*>(dataNode->GetValue());
    int packedCount = (int)dataNode->GetDataSize();

    int paletteIndex = 0;
    if (!DecodeBlockStateIndex(packed, packedCount, (int)palette.size(), voxelIndex, paletteIndex))
        return false;

    outEntry = palette[paletteIndex];
    return true;
}


bool MCChunk::BuildDecodedSection(MCCompoundNode* sectionNode, MCDecodedSection& outSection, bool resolveBlocks)
{
    outSection = MCDecodedSection();

    if (!sectionNode)
        return false;

    MCNodeMap& sectionMap = sectionNode->GetNodeMap();

    MCNode* yAnyNode = FindNodeAny(sectionMap, "Y", "y");
    if (!yAnyNode)
        return false;

    if (yAnyNode->GetType() == TAG_BYTE)
        outSection.sectionY = ((MCByteNode*)yAnyNode)->GetValue();
    else if (yAnyNode->GetType() == TAG_INT)
        outSection.sectionY = ((MCIntNode*)yAnyNode)->GetValue();
    else if (yAnyNode->GetType() == TAG_SHORT)
        outSection.sectionY = ((MCShortNode*)yAnyNode)->GetValue();
    else
        return false;

    // Java 1.18+: nested block_states.palette/data. Java 1.13-1.17:
    // Palette and BlockStates are direct fields of each section. Older
    // numeric Blocks/Data sections are handled by BuildLegacyDecodedSection.
    MCNode* blockStatesBase = FindNodeAny(sectionMap, "block_states", "BlockStates");
    const bool nestedStates = blockStatesBase && blockStatesBase->GetType() == TAG_COMPOUND;
    if (blockStatesBase && !nestedStates && blockStatesBase->GetType() != TAG_LONG_ARRAY)
        return false;
    MCNodeMap& blockStatesMap = nestedStates
        ? static_cast<MCCompoundNode*>(blockStatesBase)->GetNodeMap() : sectionMap;
    MCNode* paletteBase = nestedStates
        ? FindNodeAny(blockStatesMap, "palette", "Palette")
        : FindNodeAny(sectionMap, "Palette", "palette");
    if (!paletteBase || paletteBase->GetType() != TAG_LIST)
        return resolveBlocks && BuildLegacyDecodedSection(sectionNode, outSection);
    MCListNode* paletteNode = static_cast<MCListNode*>(paletteBase);

    std::vector<MCNode*>& paletteNodes = paletteNode->GetValue();
    if (paletteNodes.empty())
        return resolveBlocks && BuildLegacyDecodedSection(sectionNode, outSection);

    outSection.palette.reserve(paletteNodes.size());

    for (size_t i = 0; i < paletteNodes.size(); ++i)
    {
        MCNode* paletteEntry = paletteNodes[i];
        if (!paletteEntry)
            return false;

        MCCompoundNode* palEntryNode = NULL;
        MCStringNode* nameNode = NULL;
        if (paletteEntry->GetType() == TAG_STRING)
        {
            // Some Java region writers encode the palette as a list of
            // block-name strings rather than a list of compounds.
            nameNode = static_cast<MCStringNode*>(paletteEntry);
        }
        else if (paletteEntry->GetType() == TAG_COMPOUND)
        {
            palEntryNode = static_cast<MCCompoundNode*>(paletteEntry);
            MCNodeMap& palMap = palEntryNode->GetNodeMap();
            MCNode* nameBase = FindNodeAny(palMap, "Name", "name");
            if (!nameBase)
                nameBase = FindNodeAny(palMap, "id");
            if (!nameBase)
            {
                // Some palette compounds use an unnamed TAG_String for
                // the block identifier. This is present in Candlewood.
                MCNodeMap::iterator unnamed = palMap.find("");
                if (unnamed != palMap.end())
                    nameBase = unnamed->second;
            }
            if (!nameBase || nameBase->GetType() != TAG_STRING)
                return false;
            nameNode = static_cast<MCStringNode*>(nameBase);
        }
        else
            return false;

        MCPaletteEntry entry;
        entry.fullName = nameNode->GetValue();
        if (entry.fullName.empty())
            return false;
        entry.shortName = StripMinecraftNamespace(entry.fullName);

        entry.isWater = (entry.fullName == "minecraft:water");
        entry.isAir = (entry.fullName == "minecraft:air" ||
                       entry.fullName == "minecraft:cave_air" ||
                       entry.fullName == "minecraft:void_air");
        entry.isRoof = (entry.fullName == "minecraft:bedrock");

        if (resolveBlocks) entry.cmBlockIndex = ResolveCMBlockIndexForPaletteName(entry.shortName, entry.block);
        entry.hasCMBlockIndex = (entry.block != NULL);

        unsigned char alpha = 0;
        if (entry.block)
            alpha = entry.block->GetBlockColor().alpha;

        entry.isTransparent =
            (!entry.block ||
             entry.isAir ||
             alpha == 0);

        if (palEntryNode)
            ReadJavaPaletteStates(palEntryNode, entry.javaStates);
        outSection.palette.push_back(entry);
    }

    if (outSection.palette.empty())
        return resolveBlocks && BuildLegacyDecodedSection(sectionNode, outSection);

    int paletteSize = (int)outSection.palette.size();

    if (paletteSize == 1)
    {
        outSection.bitsPerEntry = 0;
        outSection.entriesPerLong = 0;
        outSection.packedData = NULL;
        outSection.packedCount = 0;
        outSection.valid = true;
        return true;
    }

    outSection.bitsPerEntry = CeilLog2Int(paletteSize);
    if (outSection.bitsPerEntry < 4)
        outSection.bitsPerEntry = 4;

    outSection.entriesPerLong = 64 / outSection.bitsPerEntry;

    MCNode* dataBase = nestedStates
        ? FindNodeAny(blockStatesMap, "data", "Data")
        : FindNodeAny(sectionMap, "BlockStates", "blockstates");
    if (!dataBase || dataBase->GetType() != TAG_LONG_ARRAY)
        return false;
    MCLongArrayNode* dataNode = static_cast<MCLongArrayNode*>(dataBase);
    const int packedCount = (int)dataNode->GetDataSize();
    int64_t* packedData = reinterpret_cast<int64_t*>(dataNode->GetValue());
    if (!packedData)
        return false;

    const int paddedCount = (4096 + outSection.entriesPerLong - 1) / outSection.entriesPerLong;
    const int continuousCount = (4096 * outSection.bitsPerEntry + 63) / 64;
    if (packedCount == paddedCount)
    {
        // 1.16+ long-aligned encoding. Both downstream renderers use this.
        outSection.packedData = packedData;
        outSection.packedCount = packedCount;
    }
    else if (!nestedStates && packedCount == continuousCount)
    {
        // 1.13-1.15 packed indices can straddle 64-bit boundaries. Repack
        // into the existing long-aligned layout rather than changing the
        // renderer and Bedrock export indexing contracts.
        const uint64_t mask = (1ULL << outSection.bitsPerEntry) - 1ULL;
        gLegacySectionPackedStorage.push_back(std::vector<int64_t>((size_t)paddedCount, 0));
        std::vector<int64_t>& aligned = gLegacySectionPackedStorage.back();
        for (int voxelIndex = 0; voxelIndex < 4096; ++voxelIndex)
        {
            const int bit = voxelIndex * outSection.bitsPerEntry;
            const int wordIndex = bit / 64;
            const int shift = bit % 64;
            uint64_t index = ((uint64_t)packedData[wordIndex]) >> shift;
            if (shift + outSection.bitsPerEntry > 64)
                index |= ((uint64_t)packedData[wordIndex + 1]) << (64 - shift);
            index &= mask;
            if (index >= (uint64_t)paletteSize)
                return false;
            const int targetWord = voxelIndex / outSection.entriesPerLong;
            const int targetShift = (voxelIndex % outSection.entriesPerLong) * outSection.bitsPerEntry;
            aligned[(size_t)targetWord] |= (int64_t)(index << targetShift);
        }
        outSection.packedData = aligned.data();
        outSection.packedCount = paddedCount;
    }
    else
        return false;

    outSection.valid = true;
    return true;
}



// Conservative saved-block evidence, not a claim of player provenance.
static bool AtlasBuildMaterial(const std::string& id)
{
    if (id.compare(0,10,"minecraft:")!=0) return false;
    const auto name=id.substr(10);
    auto ends=[&](const char* suffix) { const std::string x(suffix); return name.size()>=x.size() && name.compare(name.size()-x.size(),x.size(),x)==0; };
    return ends("_planks") || ends("_glass") || ends("_glass_pane") || ends("_concrete") ||
        ends("_glazed_terracotta") || ends("_bricks") || ends("_bookshelf") ||
        ends("_stairs") || ends("_door") || ends("_trapdoor") || ends("_fence") || ends("_fence_gate") ||
        name=="glass" || name=="glass_pane" || name=="bricks" || name=="bookshelf" || name=="stone_bricks" || name=="rail" || ends("_rail");
}

bool MCChunk::GetBuildCandidates(std::vector<MCGeneratedStructure>& builds)
{
    auto* sections=FindNodeAny(chunkNodeMap,"sections","Sections");
    if (!sections || sections->GetType()!=TAG_LIST) return false;
    bool complete=true, seen=false;
    MCGeneratedStructure p; p.type="minecraft:build"; p.chunkX=xPos; p.chunkZ=zPos;
    int count=0;
    // One coarse candidate per chunk; neighboring evidence is joined globally.
    // No full voxel volume or second region scan is needed.
    ClearLegacySectionPackedStorage();
    for (auto* node:static_cast<MCListNode*>(sections)->GetValue()) {
        if (!node || node->GetType()!=TAG_COMPOUND) { complete=false; continue; }
        auto* section=static_cast<MCCompoundNode*>(node);
        auto& fields=section->GetNodeMap();
        if (!FindNodeAny(fields,"block_states","Palette") && !FindNodeAny(fields,"Blocks")) continue;
        MCDecodedSection decoded;
        if (!BuildDecodedSection(section,decoded,false)) { complete=false; continue; }
        seen=true;
        const int sy=decoded.sectionY>127 && decoded.sectionY<=255 ? decoded.sectionY-256 : decoded.sectionY;
        if (sy < -128 || sy > 127) { complete=false; continue; }
        std::vector<bool> material; for (const auto& e:decoded.palette) material.push_back(AtlasBuildMaterial(e.fullName));
        if (std::find(material.begin(),material.end(),true)==material.end()) continue;
        for (int i=0;i<4096;++i) {
            const int pi=DecodePaletteIndex(decoded,i);
            if (pi<0) { complete=false; continue; }
            if (!material[pi]) continue;
            const int x=xPos*16+(i&15), y=sy*16+(i>>8), z=zPos*16+((i>>4)&15);
            if (!count++) { p.minX=p.maxX=x; p.minY=p.maxY=y; p.minZ=p.maxZ=z; }
            else { p.minX=std::min(p.minX,x);p.maxX=std::max(p.maxX,x);p.minY=std::min(p.minY,y);p.maxY=std::max(p.maxY,y);p.minZ=std::min(p.minZ,z);p.maxZ=std::max(p.maxZ,z); }
        }
    }
    if (count>=12 && p.Valid()) builds.push_back(p);
    return seen && complete;
}

bool MCChunk::HasNoTerrainSections() const
{
    // Empty or missing section lists occur in valid ungenerated Java chunks.
    // An existing nonempty list with unreadable sections is NOT an empty chunk:
    // it must continue to fail rather than silently drop world content.
    auto it=chunkNodeMap.find("sections");
    if (it==chunkNodeMap.end()) it=chunkNodeMap.find("Sections");
    if (it==chunkNodeMap.end()) return true;
    if (!it->second || it->second->GetType()!=TAG_LIST) return false;
    return ((MCListNode*)it->second)->GetValue().empty();
}

bool MCChunk::GetDecodedSections(std::vector<MCDecodedSection>& outSections)
{
    outSections.clear();
    ClearLegacySectionPackedStorage();

    MCListNode* sectionList = (MCListNode*)FindNodeAny(chunkNodeMap, "sections", "Sections");
    if (!sectionList)
        return false;

    std::vector<MCNode*>& nodeList = sectionList->GetValue();
    if (nodeList.empty())
        return false;

    outSections.resize(nodeList.size());

    bool anyValid = false;
    for (size_t i = 0; i < nodeList.size(); ++i)
    {
        MCNode* rawSection = nodeList[i];
        if (!rawSection || rawSection->GetType() != TAG_COMPOUND)
            continue;
        MCCompoundNode* sectionNode = static_cast<MCCompoundNode*>(rawSection);
        if (BuildDecodedSection(sectionNode, outSections[i]))
            anyValid = true;
    }

    if (!anyValid)
    {
        // Preserve the real failure rather than silently exporting air.
        // A bounded description identifies an unsupported Java NBT layout
        // without dumping large palettes or entire region files into logs.
        fprintf(stderr, "[CraftMaster] Java chunk (%d,%d) has %zu undecodable sections:",
                xPos, zPos, nodeList.size());
        for (size_t i = 0; i < nodeList.size() && i < 3; ++i)
        {
            MCNode* rawSection = nodeList[i];
            if (!rawSection || rawSection->GetType() != TAG_COMPOUND)
            {
                fprintf(stderr, " [section %zu type=%d]", i,
                        rawSection ? (int)rawSection->GetType() : -1);
                continue;
            }
            MCNodeMap& fields = static_cast<MCCompoundNode*>(rawSection)->GetNodeMap();
            fprintf(stderr, " [section %zu", i);
            size_t count = 0;
            for (MCNodeMap::const_iterator it = fields.begin();
                 it != fields.end() && count < 12; ++it, ++count)
                fprintf(stderr, " %s:%d", it->first.c_str(),
                        it->second ? (int)it->second->GetType() : -1);
            fprintf(stderr, "]");
        }
        fprintf(stderr, "\n");
    }
    return anyValid;
}

void MCChunk::FillBlockIDs(MCImageBuffer &blockIDImage, MCImageBuffer &depthImage, MCRect &worldBounds, MCDimension dim)
{
    FillBlockIDsWithDepth(blockIDImage, depthImage, worldBounds, dim, nullptr);
}

void MCChunk::FillBlockIDsWithDepth(MCImageBuffer &blockIDImage, MCImageBuffer &depthImage, MCRect &worldBounds, MCDimension dim, int16_t *worldDepth)
{
    bool hitAir[16][16];
    bool hitRoof[16][16];
    bool hitWater[16][16];
    int maxY[16][16];
    int maxWaterY[16][16];
    int sectionIndex[16][16];
    int sectionIndexWater[16][16];

    for (int x = 0; x < 16; x++)
    {
        for (int z = 0; z < 16; z++)
        {
            maxY[x][z] = -999;
            maxWaterY[x][z] = -999;
            hitAir[x][z] = false;
            hitRoof[x][z] = false;
            hitWater[x][z] = false;
            sectionIndex[x][z] = -1;
            sectionIndexWater[x][z] = -1;
        }
    }

    MCListNode* sectionList = (MCListNode*)FindNodeAny(chunkNodeMap, "sections", "Sections");
    if (!sectionList)
        return;

    std::vector<MCNode*>& nodeList = sectionList->GetValue();
    if (nodeList.empty())
        return;

    // Decode all sections once
    std::vector<MCDecodedSection> decodedSections(nodeList.size());

    for (size_t i = 0; i < nodeList.size(); ++i)
    {
        MCCompoundNode* sectionNode = (MCCompoundNode*)nodeList[i];
        BuildDecodedSection(sectionNode, decodedSections[i]);
    }

    // Scan top-down for visible blocks
    for (int i = (int)decodedSections.size() - 1; i >= 0; --i)
    {
        const MCDecodedSection& section = decodedSections[i];
        if (!section.valid)
            continue;

        int sectionBaseY = section.sectionY * 16;

        for (int y = 15; y >= 0; --y)
        {
            for (int z = 0; z < 16; ++z)
            {
                for (int x = 0; x < 16; ++x)
                {
                    int voxelIndex = x + z * 16 + y * 16 * 16;
                    int paletteIndex = DecodePaletteIndex(section, voxelIndex);
                    if (paletteIndex < 0)
                        continue;

                    const MCPaletteEntry& entry = section.palette[paletteIndex];
                    int worldY = sectionBaseY + y;

                    bool isTransparent = entry.isTransparent;
                    bool isWater = entry.isWater;
//                    printf("%s\n",entry.shortName.c_str());
                    
                    if (dim == kDimensionNether)
                    {
                        
                        if(entry.isRoof) {
                            hitRoof[x][z] = true;
                            continue;
                        }
                        
                        if (!hitRoof[x][z])
                            continue;
                        
                        if(entry.isAir) {
                            hitAir[x][z] = true;
                            continue;
                        }
                        if (!hitAir[x][z])
                            continue;
                        
                        if (!entry.isAir && worldY > maxY[x][z])
                        {
                            maxY[x][z] = worldY;
                            sectionIndex[x][z] = i;
                            maxWaterY[x][z] = worldY;
                            sectionIndexWater[x][z] = i;
                        }
                        
                    } else {
                        if (!isTransparent && worldY > maxY[x][z])
                        {
                            maxY[x][z] = worldY;
                            sectionIndex[x][z] = i;
                        }
                        
                        if (!isTransparent &&
                            !isWater &&
                            !hitWater[x][z] &&
                            worldY > maxWaterY[x][z])
                        {
                            maxWaterY[x][z] = worldY;
                            sectionIndexWater[x][z] = i;
                        }
                        else if (isWater)
                        {
//                            hitWater[x][z] = true;
                        }
                    }
                }
            }
        }
    }

    int chunkX = xPos * 16;
    int chunkZ = zPos * 16;

    // Write top visible block IDs
    for (int x = 0; x < 16; ++x)
    {
        for (int z = 0; z < 16; ++z)
        {
            int secIdx = sectionIndex[x][z];
            if (secIdx < 0)
                continue;

            const MCDecodedSection& section = decodedSections[secIdx];
            if (!section.valid)
                continue;

            int localY = maxY[x][z] - section.sectionY * 16;
            if (localY < 0 || localY > 15)
                continue;

            int voxelIndex = x + z * 16 + localY * 16 * 16;
            int paletteIndex = DecodePaletteIndex(section, voxelIndex);
            if (paletteIndex < 0)
                continue;

            const MCPaletteEntry& entry = section.palette[paletteIndex];

            long worldX = chunkX + x - worldBounds.left;
            long worldZ = chunkZ + z - worldBounds.top;
            if (worldX < 0 || worldZ < 0 ||
                worldX >= blockIDImage.imageSize.h ||
                worldZ >= blockIDImage.imageSize.v)
                continue;

            unsigned char* blockIDPtr = blockIDImage.pixels + 4 * worldX + worldZ * blockIDImage.rowBytes;

//            int blockID = 0;
//            int dataValue = 0;
//            
//            if (entry.block)
//                blockID = entry.block->GetBlockID();
//
//            blockIDPtr[0] = blockID & 0xff;
//            blockIDPtr[1] = (blockID >> 8) & 0xff;
//            blockIDPtr[2] = dataValue;
//            blockIDPtr[3] = 255;
            
            
            int blockIndex = 0;
            int dataValue = 0;

            if (entry.hasCMBlockIndex)
                blockIndex = entry.cmBlockIndex;

            blockIDPtr[0] = blockIndex & 0xff;
            blockIDPtr[1] = (blockIndex >> 8) & 0xff;
            blockIDPtr[2] = dataValue;
            blockIDPtr[3] = entry.hasCMBlockIndex ? 255 : 0;
        }
    }

    // Write depth image
    for (int x = 0; x < 16; ++x)
    {
        for (int z = 0; z < 16; ++z)
        {
//            if (sectionIndexWater[x][z] < 0)
//                continue;

            long worldX = chunkX + x - worldBounds.left;
            long worldZ = chunkZ + z - worldBounds.top;
            if (worldX < 0 || worldZ < 0 ||
                worldX >= depthImage.imageSize.h ||
                worldZ >= depthImage.imageSize.v)
                continue;

            unsigned char* depthPtr = depthImage.pixels + 2 * worldX + worldZ * depthImage.rowBytes;
            // Preserve the exact pre-clamp depth; the legacy contour image remains unchanged.
            if (worldDepth && sectionIndexWater[x][z] >= 0 && maxWaterY[x][z] > INT16_MIN && maxWaterY[x][z] <= INT16_MAX)
                worldDepth[worldZ * depthImage.imageSize.h + worldX] = static_cast<int16_t>(maxWaterY[x][z]);
            depthPtr[0] = (unsigned char)std::max(0, std::min(255, maxWaterY[x][z]));
            depthPtr[1] = 255;
        }
    }
}
