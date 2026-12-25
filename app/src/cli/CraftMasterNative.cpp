// CLI integration with the original CraftMaster renderer/exporter.
#include "CraftMaster/FormatSupport/minecraft/MCWorld.h"
#include "CraftMaster/FormatSupport/cnbt/nbt.h"
#include "CraftMaster/FormatSupport/rapidjson/include/rapidjson/document.h"
#include <cmath>
#include <iomanip>
#include <memory>
#include <map>
#include <regex>
#include "CraftMaster/FormatSupport/minecraft/MCMapRenderJob.h"
#include "CraftMaster/Assets/CraftMasterDirectory.h"
#include <filesystem>
#include <chrono>
#include <thread>
#include <iostream>
#include <cstdlib>
#include <string>
#include <fstream>
#include <sstream>
#include <utility>
#include <vector>
#include <cstring>
#include <algorithm>
#include <cctype>
#include <stdexcept>
#include <zlib.h>
#include "CraftMaster/FormatSupport/minecraft/MCWorldExportNaming.h"

namespace {
namespace fs = std::filesystem;

std::string EscapeHTML(const std::string& value)
{
    std::string escaped;
    for (char ch : value) {
        switch (ch) {
            case '&': escaped += "&amp;"; break;
            case '<': escaped += "&lt;"; break;
            case '>': escaped += "&gt;"; break;
            case '\"': escaped += "&quot;"; break;
            case '\'': escaped += "&#x27;"; break;
            default: escaped += ch; break;
        }
    }
    return escaped;
}

bool CopyCompletedFile(const fs::path& source, const fs::path& destination)
{
    std::error_code ec;
    if (!fs::is_regular_file(source, ec) || fs::file_size(source, ec) == 0 || ec)
        return false;
    // A clean incremental conversion must not rewrite byte-identical final
    // artifacts. Keep their timestamps stable for CDN uploads and tests.
    if (fs::is_regular_file(destination,ec) && !ec &&
        fs::file_size(source,ec)==fs::file_size(destination,ec) && !ec)
    {
        std::ifstream a(source,std::ios::binary), b(destination,std::ios::binary);
        char left[65536],right[65536];
        bool identical=(bool)a && (bool)b;
        while (identical && a && b)
        {
            a.read(left,sizeof(left)); b.read(right,sizeof(right));
            if (a.gcount()!=b.gcount() ||
                (a.gcount() && memcmp(left,right,(size_t)a.gcount())!=0))
                identical=false;
        }
        if (identical && a.eof() && b.eof()) return true;
    }
    const fs::path pending = destination.string() + ".part";
    fs::copy_file(source, pending, fs::copy_options::overwrite_existing, ec);
    if (ec) return false;
    fs::rename(pending, destination, ec);
#ifdef _WIN32
    if (ec && fs::exists(destination)) {
        fs::remove(destination, ec);
        if (!ec) fs::rename(pending, destination, ec);
    }
#endif
    if (ec) { fs::remove(pending); return false; }
    return true;
}

// A world-level run receipt coordinates the single live viewer across dimensions.
// It contains only canonical dimension labels, never paths supplied by a browser.
struct LiveMapRun {
    fs::path folder;
    std::vector<MCDimension> dimensions;
    std::vector<MCDimension> completed;
    std::string active;
    bool finished=false;
    bool Write(const char* phase) const {
        std::error_code ec;
        fs::create_directories(folder,ec);
        if (ec) return false;
        const fs::path dest=folder/"LiveMap.json", pending=folder/"LiveMap.json.part";
        {
            std::ofstream out(pending,std::ios::binary|std::ios::trunc);
            out << "{\"phase\":\"" << phase << "\",\"active\":\"" << active << "\",\"dimensions\":[";
            bool first=true;
            for (MCDimension dim : dimensions) {
                std::string label; GetDimensionName(dim,label);
                if (!first) out << ',';
                first=false;
                out << "{\"name\":\"" << label << "\",\"state\":\""
                    << (std::find(completed.begin(),completed.end(),dim)!=completed.end() ? "complete" :
                        label==active ? "rendering" : "waiting") << "\"}";
            }
            out << "]}\n";
            out.close();
            if (!out) return false;
        }
        fs::rename(pending,dest,ec);
#ifdef _WIN32
        if (ec && fs::exists(dest)) { fs::remove(dest,ec); if (!ec) fs::rename(pending,dest,ec); }
#endif
        return !ec;
    }
    ~LiveMapRun() { if (!finished) { active.clear(); Write("failed"); } }
};

// The legacy GUI player collector requires a desktop-only bridge. The CLI
// uses the same linked cnbt reader, scoped to the selected Java save only.
const nbt_node* Child(const nbt_node* tree,const char* name) {
    if(!tree || tree->type!=TAG_COMPOUND || !tree->payload.tag_compound)return nullptr;
    const auto* list=tree->payload.tag_compound;
    for(const list_head* pos=list->entry.flink;pos!=&list->entry;pos=pos->flink) {
        const auto* item=reinterpret_cast<const nbt_list*>(reinterpret_cast<const char*>(pos)-offsetof(nbt_list,entry));
        if(item->data && item->data->name && !std::strcmp(item->data->name,name))return item->data;
    }
    return nullptr;
}
std::string UUID(std::string value) {
    value.erase(std::remove(value.begin(),value.end(),'-'),value.end());
    if(value.size()!=32 || !std::all_of(value.begin(),value.end(),[](unsigned char c){return std::isxdigit(c)!=0;}))return {};
    std::transform(value.begin(),value.end(),value.begin(),[](unsigned char c){return char(std::tolower(c));});
    return value.substr(0,8)+"-"+value.substr(8,4)+"-"+value.substr(12,4)+"-"+value.substr(16,4)+"-"+value.substr(20);
}
std::string PlayerUUID(const nbt_node* player) {
    auto* id=Child(player,"UUID");
    std::ostringstream hex;hex<<std::hex<<std::setfill('0');
    if(id && id->type==TAG_INT_ARRAY && id->payload.tag_int_array.length==4) {
        for(int i=0;i<4;i++)hex<<std::setw(8)<<uint32_t(id->payload.tag_int_array.data[i]);
        return UUID(hex.str());
    }
    if(id && id->type==TAG_STRING && id->payload.tag_string)return UUID(id->payload.tag_string);
    auto* a=Child(player,"UUIDMost"),*b=Child(player,"UUIDLeast");
    if(a&&b&&a->type==TAG_LONG&&b->type==TAG_LONG) {
        hex<<std::setw(16)<<uint64_t(a->payload.tag_long)<<std::setw(16)<<uint64_t(b->payload.tag_long);return UUID(hex.str());
    }
    return {};
}
struct MapPlayer {std::string name,dimension;bool hasPosition=false;double pos[3]={};fs::file_time_type stamp{};};
void Position(MapPlayer& player,const nbt_node* tree,fs::file_time_type stamp) {
    if(!tree || (player.hasPosition && stamp<=player.stamp))return;
    auto* pos=Child(tree,"Pos"),*dim=Child(tree,"Dimension");
    if(!pos||pos->type!=TAG_LIST||!pos->payload.tag_list||!dim)return;
    double values[3]={};int count=0;
    const auto* list=pos->payload.tag_list;
    for(const list_head* p=list->entry.flink;p!=&list->entry&&count<3;p=p->flink) {
        const auto* item=reinterpret_cast<const nbt_list*>(reinterpret_cast<const char*>(p)-offsetof(nbt_list,entry));
        if(!item->data||item->data->type!=TAG_DOUBLE)return;
        values[count++]=item->data->payload.tag_double;
    }
    if(count!=3||!std::all_of(values,values+3,[](double n){return std::isfinite(n);}))return;
    std::string d;
    if(dim->type==TAG_STRING&&dim->payload.tag_string)d=dim->payload.tag_string;
    else if(dim->type==TAG_INT)d=std::to_string(dim->payload.tag_int);
    else if(dim->type==TAG_BYTE)d=std::to_string(dim->payload.tag_byte);
    if(d=="minecraft:overworld"||d=="0")d="overworld";
    else if(d=="minecraft:the_nether"||d=="-1")d="nether";
    else if(d=="minecraft:the_end"||d=="1")d="end";
    if(d!="overworld"&&d!="nether"&&d!="end")return;
    player.hasPosition=true;player.stamp=stamp;player.dimension=d;std::copy(values,values+3,player.pos);
}
bool WriteMapPlayers(const fs::path& source,const fs::path& target) {
    std::map<std::string,MapPlayer> players;
    std::map<std::string,std::string> names;
    std::error_code ec;
    for(const fs::path& cache:{source/"usercache.json",source.parent_path().parent_path()/"usercache.json"}) {
        if(!fs::is_regular_file(cache,ec)||fs::is_symlink(cache,ec)||fs::file_size(cache,ec)>16*1024*1024||ec)continue;
        std::ifstream in(cache);std::ostringstream text;text<<in.rdbuf();rapidjson::Document d;d.Parse(text.str().c_str());
        if(!d.IsArray())continue;
        for(const auto& row:d.GetArray())if(row.IsObject()&&row.HasMember("uuid")&&row["uuid"].IsString()&&row.HasMember("name")&&row["name"].IsString()) {
            std::string id=UUID(row["uuid"].GetString()),name=row["name"].GetString();
            if(!id.empty()&&std::regex_match(name,std::regex("[A-Za-z0-9_]{1,32}")))names.emplace(id,name);
        }
    }
    auto read=[&](const fs::path& file){return std::unique_ptr<nbt_node,decltype(&nbt_free)>(nbt_parse_path(file.string().c_str()),nbt_free);};
    for(const std::string dir:{"playerdata","players","players/data","stats","advancements","players/stats","players/advancements"}) {
        const fs::path folder=source/dir;
        if(!fs::is_directory(folder,ec)||fs::is_symlink(folder,ec)||fs::is_symlink(folder.parent_path(),ec))continue;
        const bool data=dir=="playerdata"||dir=="players"||dir=="players/data";
        for(fs::directory_iterator it(folder,fs::directory_options::skip_permission_denied,ec),end;!ec&&it!=end;it.increment(ec)) {
            if(!it->is_regular_file(ec)||it->is_symlink(ec))continue;
            auto file=it->path();if(file.extension()!=(data?".dat":".json"))continue;
            auto id=UUID(file.stem().string());if(id.empty())continue;
            auto& player=players[id];
            if(data&&it->file_size(ec)<=16*1024*1024&&!ec) {
                auto time=it->last_write_time(ec);if(ec||(player.hasPosition&&player.stamp>=time))continue;
                auto tree=read(file);Position(player,tree.get(),time);
            }
        }
    }
    const auto level=source/"level.dat";
    if(fs::is_regular_file(level,ec)&&!fs::is_symlink(level,ec)&&fs::file_size(level,ec)<=16*1024*1024&&!ec) {
        auto tree=read(level);auto* local=Child(Child(tree.get(),"Data"),"Player");auto id=PlayerUUID(local);
        auto stamp=fs::last_write_time(level,ec);if(!id.empty()&&!ec)Position(players[id],local,stamp);
    }
    std::ostringstream json;json.imbue(std::locale::classic());json<<"{\"players\":[";bool first=true;
    for(auto& row:players) {
        if(!first)json<<',';first=false;auto& p=row.second;
        json<<"{\"uuid\":\""<<row.first<<"\",\"playerName\":\""<<names[row.first]<<"\",\"dimension\":\""<<p.dimension<<"\",\"hasPosition\":"<<(p.hasPosition?"true":"false");
        if(p.hasPosition)json<<std::setprecision(17)<<",\"posX\":"<<p.pos[0]<<",\"posY\":"<<p.pos[1]<<",\"posZ\":"<<p.pos[2];json<<'}';
    }
    json<<"]}\n";const auto value=json.str();
    fs::create_directories(target.parent_path(),ec);if(ec||fs::is_symlink(target,ec))return false;
    {std::ifstream in(target,std::ios::binary);if(in&&std::string(std::istreambuf_iterator<char>(in),{})==value)return true;}
    const auto pending=fs::path(target.string()+".part");
    {std::ofstream out(pending,std::ios::binary|std::ios::trunc);out<<value;out.close();if(!out)return false;}
    fs::rename(pending,target,ec);
#ifdef _WIN32
    if(ec&&fs::exists(target)){fs::remove(target,ec);if(!ec)fs::rename(pending,target,ec);}
#endif
    return !ec;
}

bool FinishWorldDeliverables(const std::string& folderName, const std::vector<MCDimension>& dimensions)
{
    const char* rootValue = std::getenv("CINTER_CRAFTMASTER_OUTPUT_ROOT");
    const char* dataValue = std::getenv("CINTER_CRAFTMASTER_DATA_DIR");
    if (!rootValue || !dataValue) return false;
    const fs::path root(rootValue), data(dataValue);
    const std::string name = MCWorldExportBaseName(folderName);
    const fs::path result = root / "Worlds" / name;
    std::error_code ec;
    fs::create_directories(result, ec);
    const char* mode = std::getenv("CINTER_CRAFTMASTER_MAP_ONLY");
    const bool mapOnly = mode && std::string(mode) == "1";
    if (ec || (!mapOnly && !fs::is_regular_file(result / (name + ".mcworld"))) ||
        !fs::is_regular_file(result / (name + ".png")) ||
        !CopyCompletedFile(data / "zoomify-viewer.min.js", result / "zoomify-viewer.min.js") ||
        !CopyCompletedFile(data / "CinterForgeAtlas.js", result / "CinterForgeAtlas.js") ||
        !CopyCompletedFile(data / "CinterForgeAtlasEditor.js", result / "CinterForgeAtlasEditor.js") ||
        !CopyCompletedFile(data / "TownNames.json", result / "TownNames.json"))
        return false;
    std::ifstream input(data / "world-template.htm", std::ios::binary);
    if (!input) return false;
    std::ostringstream buffer;
    buffer << input.rdbuf();
    std::string html = buffer.str();
    if (html.find("@WORLD@") == std::string::npos) return false;
    const std::string safeName = EscapeHTML(name);
    // URL references must encode '#' and '%' separately from HTML text.
    const char* hex = "0123456789ABCDEF";
    std::string urlName;
    for (unsigned char ch : name) {
        if ((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
            (ch >= '0' && ch <= '9') || ch == '-' || ch == '_' || ch == '.' || ch == '~')
            urlName += (char)ch;
        else {
            urlName += '%'; urlName += hex[ch >> 4]; urlName += hex[ch & 15];
        }
    }
    std::string dimensionLinks;
    const std::string mapBase = "../../Maps/" + EscapeHTML([&](){std::string v; for(unsigned char c: folderName) { if ((std::isalnum(c) && c<128) || c=='-' || c=='_' || c=='.' || c=='~') v+=char(c); else { v+='%'; v+=hex[c>>4]; v+=hex[c&15]; }} return v;}());
    for (MCDimension dim : {kDimensionOverworld,kDimensionNether,kDimensionEnd}) {
        std::string label;
        GetDimensionName(dim,label);
        const bool overworld = dim == kDimensionOverworld;
        const std::string suffix = overworld ? "" : " " + label;
        const std::string key = overworld ? "overworld" : (dim == kDimensionNether ? "nether" : "end");
        const fs::path map = root / "Maps" / folderName / label;
        if (std::find(dimensions.begin(),dimensions.end(),dim)==dimensions.end()) {
            // Only remove our known obsolete dimension deliverables.
            if (!overworld) {
                fs::remove(result / (name+suffix+".pff"),ec); if (ec) return false;
                fs::remove(result / (name+suffix+".png"),ec); if (ec) return false;
            }
            continue;
        }
        if (!CopyCompletedFile(map / (folderName + " Zoomify.pff"), result / (name+suffix+".pff")) ||
            !CopyCompletedFile(map / (folderName + " Thumbnail.png"), result / (name+suffix+".png")))
            return false;
        dimensionLinks += "<a href=\"?dimension=" + key + "\" data-dimension=\"" + key +
                          "\" data-pff=\"" + urlName + (overworld ? "" : "%20" + label) +
                          ".pff\" data-map-base=\"" + mapBase + "/" + label + "/\">" + label + "</a>";
    }
    const size_t nav = html.find("@DIMENSIONS@");
    if (nav == std::string::npos) return false;
    html.replace(nav,12,dimensionLinks);
    size_t offset = 0;
    while ((offset = html.find("@WORLD_URL@", offset)) != std::string::npos) {
        html.replace(offset, 11, urlName);
        offset += urlName.size();
    }
    offset = 0;
    while ((offset = html.find("@WORLD@", offset)) != std::string::npos) {
        html.replace(offset, 7, safeName);
        offset += safeName.size();
    }
    const fs::path htmlFile = result / (name + ".htm");
    {
        std::ifstream existing(htmlFile,std::ios::binary);
        if (existing && std::string(std::istreambuf_iterator<char>(existing),
                                    std::istreambuf_iterator<char>())==html)
        {
            std::cout << "CRAFTMASTER world deliverables unchanged: " << result << std::endl;
            return true;
        }
    }
    const fs::path pending = result / (name + ".htm.part");
    {
        std::ofstream output(pending, std::ios::binary | std::ios::trunc);
        if (!output || !(output << html)) return false;
    }
    fs::rename(pending, htmlFile, ec);
#ifdef _WIN32
    if (ec && fs::exists(htmlFile)) {
        fs::remove(htmlFile, ec);
        if (!ec) fs::rename(pending, htmlFile, ec);
    }
#endif
    if (ec) return false;
    std::cout << "CRAFTMASTER world deliverables: " << result << std::endl;
    return true;
}
}

// Read-only Java spawn verification.
namespace {
using NBTTree = std::unique_ptr<nbt_node,decltype(&nbt_free)>;
void ReadInitialSpawn(const nbt_node* data,double (&pos)[3]) {
    const auto* spawn=Child(data,"spawn");
    if(spawn&&spawn->type==TAG_COMPOUND) {
        const auto* xyz=Child(spawn,"pos"),*dimension=Child(spawn,"dimension");
        if(xyz&&xyz->type==TAG_INT_ARRAY&&xyz->payload.tag_int_array.length==3&&dimension&&dimension->type==TAG_STRING&&std::string(dimension->payload.tag_string)=="minecraft:overworld") {
            for(int i=0;i<3;++i)pos[i]=xyz->payload.tag_int_array.data[i];return;
        }
        throw std::runtime_error("Unsupported initial spawn format or dimension");
    }
    const char* names[]={"SpawnX","SpawnY","SpawnZ"};
    for(int i=0;i<3;++i) {const auto* value=Child(data,names[i]);if(!value||value->type!=TAG_INT)throw std::runtime_error("Initial world spawn unavailable");pos[i]=value->payload.tag_int;}
}
}
// Read-only smoke gate using the existing Java NBT reader. The real server
// must have saved the title and initial spawn, not merely accepted stdin.
// Exercise the actual merchant NBT reader and versioned incremental POI
// cache from the ordinary native self-test. No user save is touched.
int CraftMasterTestAtlasMerchants() {
    auto compound=[](const char* name,MCNodeList fields) {
        auto* n=new MCCompoundNode; n->SetName(name); n->SetValue(fields); return n;
    };
    auto list=[](const char* name,nbt_type type,MCNodeList entries) {
        auto* n=new MCListNode; n->SetName(name); n->SetListType(type); n->SetValue(entries); return n;
    };
    auto str=[](const char* name,const char* value) {
        auto* n=new MCStringNode; n->SetName(name); n->SetValue(value); return n;
    };
    auto number=[](const char* name,int value) {
        auto* n=new MCIntNode; n->SetName(name); n->SetValue(value); return n;
    };
    auto real=[](const char* name,double value) {
        auto* n=new MCDoubleNode; n->SetName(name); n->SetValue(value); return n;
    };
    auto uuid=[](int seed) {
        auto* n=new MCIntArrayNode; n->SetName("UUID"); int value[]={seed,2,3,4}; n->SetValue(value,4); return n;
    };
    auto position=[&](){return list("Pos",TAG_DOUBLE,{real("",-12.25),real("",64.0),real("",32.75)});};
    auto stack=[&](const char* key,const char* id,int count) {return compound(key,{str("id",id),number("count",count)});};
    auto* enchant=compound("minecraft:stored_enchantments",{number("minecraft:mending",1)});
    auto* output=compound("sell",{str("id","minecraft:enchanted_book"),number("count",1),compound("components",{enchant})});
    auto* offer=compound("",{stack("buy","minecraft:emerald",12),stack("buyB","minecraft:book",1),output,number("uses",3),number("maxUses",8),number("demand",2),number("specialPrice",-1),real("priceMultiplier",0.05)});
    auto* defaultOffer=compound("",{compound("buy",{str("id","minecraft:emerald")}),compound("buyB",{str("id","minecraft:book")}),compound("sell",{str("id","minecraft:bookshelf")})});
    auto* unusedOffer=compound("",{stack("buy","minecraft:paper",24),compound("sell",{str("id","minecraft:emerald")}),number("maxUses",16)});
    auto* invalidOffer=compound("",{stack("buy","minecraft:emerald",0),stack("sell","minecraft:book",1)});
    auto* villager=compound("",{str("id","minecraft:villager"),uuid(1),position(),str("CustomName","{\"text\":\"Edwin\"}"),compound("VillagerData",{str("profession","minecraft:librarian"),str("type","minecraft:plains"),number("level",3)}),compound("Offers",{list("Recipes",TAG_COMPOUND,{offer,defaultOffer,unusedOffer,invalidOffer})})});
    auto* traderOffer=compound("",{stack("buy","minecraft:emerald",6),stack("sell","minecraft:blue_ice",1),number("uses",5),number("maxUses",5)});
    auto* trader=compound("",{str("id","minecraft:wandering_trader"),uuid(5),position(),compound("Offers",{list("Recipes",TAG_COMPOUND,{traderOffer})})});
    auto* golem=compound("",{str("id","minecraft:iron_golem"),position()});
    auto* root=compound("",{list("Entities",TAG_COMPOUND,{villager,trader,golem})});
    MCNodeList roots={root};
    MCRegion region; region.SetLocation(0,0);
    auto* chunk=new MCChunk; region.chunks[0][0]=chunk;
    chunk->SetNodes(root->GetNodeMap(),roots);
    std::vector<MCVillageEntityPoint> merchants,golems;
    region.GetVillageEntityPoints(merchants,golems);
    auto valid=[&](const auto& people,const auto& guards) {
        if(people.size()!=2 || guards.size()!=1) return false;
        const auto& v=people[0]; const auto& t=people[1];
        if(v.name!="Edwin" || v.uuid!="00000001000000020000000300000004" || v.x!=-13 || v.y!=64 || v.z!=32 || v.level!=3 || v.wandering || v.trades.size()!=3 || !t.wandering || t.trades.size()!=1) return false;
        const auto& a=v.trades[0];const auto& b=t.trades[0];
        const auto& defaults=v.trades[1]; const auto& unused=v.trades[2];
        if(defaults.buy.count!=1 || defaults.buyB.count!=1 || defaults.sell.count!=1 || defaults.uses!=0 || defaults.maxUses!=4 || defaults.sell.id!="minecraft:bookshelf" || unused.buy.count!=24 || unused.sell.count!=1 || unused.buyB.count!=0 || unused.uses!=0 || unused.maxUses!=16) return false;
        return a.buy.id=="minecraft:emerald" && a.buy.count==12 && a.buyB.id=="minecraft:book" && a.buyB.count==1 && a.sell.id=="minecraft:enchanted_book" && a.sell.enchantments=="minecraft:mending 1" && a.maxUses-a.uses==5 && a.demand==2 && a.specialPrice==-1 && std::abs(a.priceMultiplier-0.05)<1e-6 && b.sell.id=="minecraft:blue_ice" && b.maxUses==b.uses;
    };
    if(!valid(merchants,golems)) {std::cerr<<"Atlas merchant NBT self-test failed\n";return 1;}
    const auto encoded=MCWorld::EncodeRegionPOIs(region,"atlas-fixture");
    MCWorld indexed; merchants.clear();golems.clear();
    if(!indexed.AppendRegionPOIs(encoded,"atlas-fixture",merchants,golems) || !valid(merchants,golems)) {std::cerr<<"Atlas merchant cache self-test failed\n";return 1;}
    auto oldCache=encoded; oldCache.replace(0,std::string(MCWorld::RegionPOISchema).size(),"CraftMasterPOI/8");
    if(indexed.AppendRegionPOIs(oldCache,"atlas-fixture",merchants,golems) || merchants.size()!=2 || golems.size()!=1) {std::cerr<<"Stale trade cache was accepted\n";return 1;}
    if(indexed.AppendRegionPOIs(encoded.substr(0,encoded.size()-4),"atlas-fixture",merchants,golems) || merchants.size()!=2 || golems.size()!=1) {std::cerr<<"Truncated Atlas merchant cache was accepted\n";return 1;}
    std::cout<<"Atlas merchant NBT and incremental cache: PASS\n";
    auto* page=compound("",{str("raw","A discovered journal")});
    auto* book=compound("Book",{str("id","written_book"),compound("components",{compound("written_book_content",{compound("title",{str("raw","Candlewood journal")}),str("author","Author"),list("pages",TAG_COMPOUND,{page})})})});
    auto* lectern=compound("",{str("id","minecraft:lectern"),number("x",10),number("y",64),number("z",12),book});
    auto* chest=compound("",{str("id","minecraft:chest"),number("x",13),number("y",64),number("z",15),list("Items",TAG_COMPOUND,{compound("",{str("id","minecraft:book"),number("count",3)}),compound("",{str("id","minecraft:enchanted_book")})})});
    auto* frame=compound("",{str("id","minecraft:item_frame"),position(),compound("Item",{str("id","minecraft:writable_book"),compound("tag",{list("pages",TAG_STRING,{str("","Frame notes")})})})});
    auto* bookRoot=compound("",{list("block_entities",TAG_COMPOUND,{lectern,chest}),list("Entities",TAG_COMPOUND,{frame})});
    MCNodeList bookRoots={bookRoot}; MCRegion bookRegion;bookRegion.SetLocation(0,0);auto* bookChunk=new MCChunk;bookRegion.chunks[0][0]=bookChunk;bookChunk->SetNodes(bookRoot->GetNodeMap(),bookRoots);
    std::vector<MCChest*> bookSources;bookRegion.GetChestList(bookSources);
    bool booksOK=bookSources.size()==3 && bookSources[0]->contents.size()==1 && bookSources[1]->contents.size()==2 && bookSources[2]->contents.size()==1;
    if(booksOK) {
        const auto& journal=bookSources[0]->contents[0]; const auto& ordinary=bookSources[1]->contents[0];const auto& notes=bookSources[2]->contents[0];
        booksOK=journal.fBlockName=="minecraft:written_book" && journal.fCount==1 && journal.bookTitle=="Candlewood journal" && journal.bookPages==std::vector<std::string>{"A discovered journal"} && ordinary.fCount==3 && MCJavaBookID(ordinary.fBlockName)=="minecraft:book" && !bookSources[2]->ordinaryChest && bookSources[2]->x==-13 && notes.bookPages==std::vector<std::string>{"Frame notes"};
    }
    for(auto* source:bookSources)delete source;
    if(!booksOK){std::cerr<<"Atlas book storage/display self-test failed\n";return 1;}
    MCWorld bookWorld;merchants.clear();golems.clear();
    if(!bookWorld.AppendRegionPOIs(MCWorld::EncodeRegionPOIs(bookRegion,"books"),"books",merchants,golems)){std::cerr<<"Atlas book cache self-test failed\n";return 1;}
    std::cout<<"Atlas book storage, display, and incremental cache: PASS\n";
    // Exercise negative coordinates, mixed palettes with padded long arrays,
    // cave/custom types, disconnected regions, cross-region merging and IDs.
    auto terrain=[&](MCRegion& owner,int slot,int chunkX,bool mixed) {
        auto* y=new MCByteNode; y->SetName("Y"); y->SetValue(-1);
        MCNodeList fields={list("palette",TAG_STRING,{str("","minecraft:forest")})};
        if (mixed) {
            delete fields[0];
            fields={list("palette",TAG_STRING,{str("","minecraft:forest"),str("","example:cave"),str("","minecraft:plains"),str("","minecraft:desert"),str("","minecraft:ocean")})};
            // Three bits, 21 entries per long, and unused bits at the end.
            int64 packed[4]={1,0,0,1}; // first and last sample, disconnected
            auto* data=new MCLongArrayNode; data->SetName("data"); data->SetValue(packed,4); fields.push_back(data);
        }
        auto* section=compound("",{y,compound("biomes",fields)});
        auto* tree=compound("",{list("sections",TAG_COMPOUND,{section})});
        MCNodeList roots={tree}; auto* chunk=new MCChunk;
        chunk->xPos=chunkX; chunk->zPos=0; chunk->SetNodes(tree->GetNodeMap(),roots); owner.chunks[0][slot]=chunk;
    };
    MCRegion east,west; east.SetLocation(0,0); west.SetLocation(-1,0);
    terrain(east,0,0,true); terrain(east,2,2,false); terrain(west,31,-1,false);
    const auto a=MCWorld::EncodeRegionPOIs(east,"east"), b=MCWorld::EncodeRegionPOIs(west,"west");
    MCWorld biomeWorld; merchants.clear(); golems.clear();
    if (!biomeWorld.AppendRegionPOIs(a,"east",merchants,golems)) return 1;
    const auto before=biomeWorld.CollectBiomeRegions();
    auto sampleCount=[](const auto& rs,const std::string& type) {uint64_t n=0; for (const auto& r:rs) if (r.type==type) n+=r.samples; return n;};
    if (before.size()!=4 || sampleCount(before,"minecraft:forest")!=126 || sampleCount(before,"example:cave")!=2) {std::cerr<<"Atlas biome decoding failed\n";return 1;}
    if (!biomeWorld.AppendRegionPOIs(b,"west",merchants,golems)) return 1;
    const auto after=biomeWorld.CollectBiomeRegions(before);
    bool stable=false;
    for (const auto& prior:before) if (prior.type=="minecraft:forest" && prior.samples==62)
        for (const auto& r:after) if (r.type==prior.type && r.samples==126 && r.anchorX==prior.anchorX && r.anchorY==prior.anchorY && r.anchorZ==prior.anchorZ) stable=true;
    if (!stable || after.size()!=4 || sampleCount(after,"minecraft:forest")!=190 || sampleCount(after,"example:cave")!=2) {std::cerr<<"Atlas biome region merge/identity failed\n";return 1;}
    for (const auto& r:after) if (r.y>=0 || r.y< -16) {std::cerr<<"Atlas biome negative Y failed\n";return 1;}
    if (biomeWorld.AppendRegionPOIs(b.substr(0,b.size()-4),"west",merchants,golems) || sampleCount(biomeWorld.CollectBiomeRegions(),"minecraft:forest")!=190) {std::cerr<<"Truncated biome cache was accepted\n";return 1;}
    std::cout<<"Atlas biome NBT, cross-region merge, disconnected regions and stable anchors: PASS\n";
    auto bb=[](std::initializer_list<int> values) {
        auto* n=new MCIntArrayNode; n->SetName("BB"); std::vector<int> b(values);n->SetValue(b.data(),b.size());return n;
    };
    auto* start=compound("minecraft:stronghold",{str("id","minecraft:stronghold"),number("ChunkX",-2),number("ChunkZ",3),
        list("Children",TAG_COMPOUND,{compound("",{bb({-40,-30,48,-16,0,61})}),compound("",{bb({-20,-20,60,3,9,80})})})});
    auto* invalid=compound("minecraft:village_plains",{str("id","INVALID")});
    auto* malformed=compound("example:bad",{str("id","example:bad"),bb({0,2,0,0,1,0})});
    auto* rootStructure=compound("",{compound("structures",{compound("starts",{start,invalid,malformed}),compound("References",{})})});
    MCRegion structures;structures.SetLocation(-1,0);auto* structureChunk=new MCChunk;
    structures.chunks[3][30]=structureChunk;structureChunk->xPos=-2;structureChunk->zPos=3;
    MCNodeList structureNodes={rootStructure};structureChunk->SetNodes(rootStructure->GetNodeMap(),structureNodes);
    std::vector<MCGeneratedStructure> found;
    if (structureChunk->GetGeneratedStructures(found) || found.size()!=1 || found[0].type!="minecraft:stronghold" || found[0].chunkX!=-2 || found[0].chunkZ!=3 || found[0].minX!=-40 || found[0].minY!=-30 || found[0].maxX!=3 || found[0].maxY!=9 || found[0].maxZ!=80) {std::cerr<<"Generated structure bounds/invalid start test failed\n";return 1;}
    auto cache=MCWorld::EncodeRegionPOIs(structures,"structures");MCWorld structureWorld;merchants.clear();golems.clear();
    if (!structureWorld.AppendRegionPOIs(cache,"structures",merchants,golems) || structureWorld.GeneratedStructures().size()!=1 || structureWorld.GeneratedStructures()[0].minY!=-30) {std::cerr<<"Structure cache test failed\n";return 1;}
    if (structureWorld.AppendRegionPOIs(cache.substr(0,cache.size()-4),"structures",merchants,golems) || structureWorld.GeneratedStructures().size()!=1) {std::cerr<<"Truncated structure cache accepted\n";return 1;}
    std::cout<<"Atlas generated structure starts, child union, invalid starts and cache: PASS\n";
    auto buildChunk=[&](MCRegion& owner,int slot,int cx,const std::string& material) {
        auto* sec=compound("",{number("Y",4),compound("block_states",{list("palette",TAG_STRING,{str("",material.c_str())})})});
        auto* root=compound("",{list("sections",TAG_COMPOUND,{sec})});
        auto* chunk=new MCChunk;chunk->xPos=cx;chunk->zPos=0;MCNodeList nodes={root};chunk->SetNodes(root->GetNodeMap(),nodes);owner.chunks[0][slot]=chunk;
    };
    MCRegion buildEast,buildWest;buildEast.SetLocation(0,0);buildWest.SetLocation(-1,0);
    buildChunk(buildEast,0,0,"minecraft:oak_planks");buildChunk(buildWest,31,-1,"minecraft:glass");buildChunk(buildEast,2,2,"minecraft:stone");
    MCWorld buildWorld;
    auto eastCache=MCWorld::EncodeRegionPOIs(buildEast,"build-east"), westCache=MCWorld::EncodeRegionPOIs(buildWest,"build-west");
    if (!buildWorld.AppendRegionPOIs(eastCache,"build-east",merchants,golems) || !buildWorld.AppendRegionPOIs(westCache,"build-west",merchants,golems)) return 1;
    const auto builds=buildWorld.CollectBuildCandidates();
    if (builds.size()!=1 || builds[0].minX!=-16 || builds[0].maxX!=15 || builds[0].minY!=64 || builds[0].maxY!=79) {std::cerr<<"Atlas build candidate merge/natural control failed\n";return 1;}
    if (buildWorld.AppendRegionPOIs(westCache.substr(0,westCache.size()-4),"build-west",merchants,golems)) return 1;
    std::cout<<"Atlas build material, cross-region merge, natural control and cache: PASS\n";

    return 0;
}

int CraftMasterVerifyJavaSpawn(const std::string& levelPath,const std::string& name,int y) {
    try {
        NBTTree tree(nbt_parse_path(levelPath.c_str()),nbt_free);
        const auto* data=tree?Child(tree.get(),"Data"):nullptr;
        if(!data)throw std::runtime_error("Unreadable generated Java level.dat");
        const auto* title=Child(data,"LevelName");
        if(!title||title->type!=TAG_STRING||std::string(title->payload.tag_string)!=name)
            throw std::runtime_error("Generated Java world title does not match save name");
        double xyz[3];ReadInitialSpawn(data,xyz);
        if(xyz[0]!=0||xyz[1]!=y||xyz[2]!=0)throw std::runtime_error("Generated Java world spawn does not match clearing center");
        const auto* mode=Child(data,"GameType");
        if(!mode||mode->type!=TAG_INT||mode->payload.tag_int!=0)
            throw std::runtime_error("Generated Java world is not Survival");
        std::cout<<"Verified persisted Java title, Survival and spawn (0,"<<y<<",0)\n";
        return 0;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
int CraftMasterRefreshMapPlayers(const std::string& source,const std::string& output) {
    return WriteMapPlayers(fs::path(source),fs::path(output))?0:1;
}

// Native CLI preview is opt-in. Lifecycle Test owns its separate Python preview
// for an explicitly selected real world; Terminal uses its existing HTTP server.
int CraftMasterOpenPreview(const std::string& dataDir, const std::string& root, const std::string& folderName)
{
    namespace fs = std::filesystem;
    const std::string name = MCWorldExportBaseName(folderName);
    const fs::path script = fs::path(dataDir) / "preview.py";
    const fs::path directory = fs::path(root) / "Worlds" / name;
    if (!fs::is_regular_file(script)) {
        std::cerr << "Map preview requires the staged preview.py asset" << std::endl;
        return 1;
    }
    // Quote POSIX shell arguments; preview is an explicit user action only.
    auto quote = [](const std::string& value) {
#ifdef _WIN32
        if (value.find('"') != std::string::npos) throw std::runtime_error("Invalid preview path");
        return std::string("\"") + value + "\"";
#else
        std::string escaped = "'";
        for (char ch : value) escaped += ch == '\'' ? "'\\''" : std::string(1, ch);
        return escaped + "'";
#endif
    };
#ifdef _WIN32
    const std::string python = "python";
#else
    const std::string python = "python3";
#endif
    const std::string command = python + " " + quote(script.string()) +
        " --world-dir " + quote(directory.string());
    std::cout << "CRAFTMASTER launching PFF map preview (Ctrl-C to close)" << std::endl;
    const int result = std::system(command.c_str());
    return result == 0 ? 0 : 1;
}

void CraftMasterPrepareNative(const std::string& worldName);
int CraftMasterConvertNative(const std::string& javaPath)
{
    namespace fs = std::filesystem;
    const fs::path source = fs::absolute(fs::path(javaPath));
    const std::string name = source.filename().string();
    if (!fs::is_regular_file(source / "level.dat")) {
        std::cerr << "Missing Java world level.dat: " << source << '\n';
        return 1;
    }
    #ifdef _WIN32
    _putenv_s("CINTER_CRAFTMASTER_JAVA_WORLD",source.string().c_str());
    #else
    setenv("CINTER_CRAFTMASTER_JAVA_WORLD",source.string().c_str(),1);
    #endif
    CraftMasterPrepareNative(name);
    // The final .mcworld is promoted only after every present dimension has
    // succeeded; one conversion owns one working LevelDB across dimensions.
    std::vector<MCDimension> presentDimensions;
    for (MCDimension dim : {kDimensionOverworld,kDimensionNether,kDimensionEnd}) {
        std::string suffix;
        GetJavaRegionPath(dim,suffix);
        const fs::path folder=source/suffix;
        std::error_code ec;
        if (!fs::is_directory(folder,ec)) continue;
        for (fs::directory_iterator it(folder,fs::directory_options::skip_permission_denied,ec),end;
             !ec && it!=end;it.increment(ec)) {
            if (it->is_regular_file(ec) && it->path().extension()==".mca" && it->file_size(ec)>0 && !ec) {
                presentDimensions.push_back(dim);
                break;
            }
        }
        if (ec) { std::cerr << "Cannot list Java dimension " << int(dim) << '\n'; return 1; }
    }
    if (presentDimensions.empty()) return 1;
#ifdef _WIN32
    _putenv_s("CINTER_CRAFTMASTER_FIRST_DIMENSION",std::to_string(presentDimensions.front()).c_str());
    _putenv_s("CINTER_CRAFTMASTER_FINAL_DIMENSION",std::to_string(presentDimensions.back()).c_str());
#else
    setenv("CINTER_CRAFTMASTER_FIRST_DIMENSION",std::to_string(presentDimensions.front()).c_str(),1);
    setenv("CINTER_CRAFTMASTER_FINAL_DIMENSION",std::to_string(presentDimensions.back()).c_str(),1);
#endif
    const char* output=std::getenv("CINTER_CRAFTMASTER_OUTPUT_ROOT");
    if (!output) return 1;
    LiveMapRun live{fs::path(output)/"Maps"/name,presentDimensions};
    // Reset only transient status; never invalidate tiles or conversion receipts.
    for (MCDimension dim : presentDimensions) {
        std::string label; GetDimensionName(dim,label);
        const fs::path dir=live.folder/label;
        std::error_code ec;
        fs::remove(dir/"LiveMap.status",ec);
        if (ec) return 1;
        fs::remove(dir/"LiveMap POIs.json",ec);
        if (ec) return 1;
    }
    if (!live.Write("rendering")) return 1;
    if (!WriteMapPlayers(source,live.folder/"MapPlayers.json")) {
        std::cerr << "Could not write Java map player inventory" << std::endl; return 1;
    }
    bool rendered = false;
    for (MCDimension dim : presentDimensions) {
        GetDimensionName(dim,live.active);
        if (!live.Write("rendering")) return 1;
        std::cout << "CRAFTMASTER dimension: " << int(dim) << std::endl;
        MCWorld world;
        std::string worldPath = source.string();
        if (world.LoadLevel(&worldPath[0], name, dim) != 0) {
            std::cerr << "Cannot load Java world dimension " << int(dim) << '\n';
            return 1;
        }
        MCMapRenderJob job;
        if (!job.StartStreaming(&world, dim, name)) return 1;
        // The renderer already runs in its own thread. Poll its authoritative
        // atomic counters to stream useful progress without touching its logic.
        const auto began = std::chrono::steady_clock::now();
        auto last_report = began;
        int last_chunks = -1;
        while (!job.IsFinished()) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
            const auto now = std::chrono::steady_clock::now();
            const int completed = job.GetChunksCompleted();
            const int total = job.GetChunkCount();
            if (now - last_report >= std::chrono::seconds(2) &&
                (completed != last_chunks || now - last_report >= std::chrono::seconds(10))) {
                const auto elapsed = std::chrono::duration_cast<std::chrono::seconds>(now - began).count();
                std::cout << "[CraftMaster] CONVERT dimension=" << int(dim)
                          << " phase=" << int(job.GetPhase())
                          << " chunks=" << completed << "/" << total
                          << " percent=" << (total > 0 ? job.GetPercentComplete() : 0.0)
                          << " elapsed=" << elapsed << "s" << std::endl;
                last_chunks = completed;
                last_report = now;
            }
        }
        job.Join();
        if (job.GetPhase() != kRenderPhaseDone) {
            std::cerr << "Render/export failed for dimension " << int(dim) << '\n';
            return 1;
        }
        rendered = true;
        live.completed.push_back(dim);
        live.active.clear();
        if (!live.Write("rendering")) return 1;
        std::cout << "CRAFTMASTER completed dimension " << int(dim)
                  << " chunks=" << job.GetChunksCompleted() << std::endl;
    }
    if (!rendered) return 1;
    if (!FinishWorldDeliverables(name,presentDimensions)) {
        std::cerr << "Failed to finalize world PFF and viewer deliverables" << std::endl;
        return 1;
    }
    if (!live.Write("complete")) return 1;
    live.finished=true;
    return 0;
}

// The finished Worlds directory contains only user-facing products. Intermediate
// ZFY tiles and source/LevelDB working state remain in Maps. This is called only
// when all selected dimensions have been converted without an error.
