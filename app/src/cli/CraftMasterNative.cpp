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
    if (ec || !fs::is_regular_file(result / (name + ".mcworld")) ||
        !fs::is_regular_file(result / (name + ".png")) ||
        !CopyCompletedFile(data / "zoomify-viewer.min.js", result / "zoomify-viewer.min.js") ||
        !CopyCompletedFile(data / "CinterForgeAtlas.js", result / "CinterForgeAtlas.js") ||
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

// Only transform a staged copy; the map provider owns the Java session lock,
// backup and atomic commit. Refuse any NBT that this reader/writer cannot
// round-trip byte-for-byte before editing it.
namespace {
using NBTTree = std::unique_ptr<nbt_node,decltype(&nbt_free)>;
NBTTree ReadEditableNBT(const fs::path& path) {
    NBTTree tree(nbt_parse_path(path.string().c_str()),nbt_free);
    if (!tree) throw std::runtime_error("Unreadable Java NBT");
    auto raw=nbt_dump_binary(tree.get());
    std::unique_ptr<void,decltype(&std::free)> bytes(raw.data,std::free);
    if(!raw.data || !raw.len) throw std::runtime_error("NBT serialization unavailable");
    gzFile stream=gzopen(path.string().c_str(),"rb");
    if(!stream) throw std::runtime_error("Cannot read original NBT");
    unsigned char chunk[65536]; size_t offset=0; int n=0; bool same=true;
    while((n=gzread(stream,chunk,sizeof(chunk)))>0) {
        if(offset+size_t(n)>raw.len || std::memcmp(raw.data+offset,chunk,size_t(n))) {same=false;break;}
        offset+=size_t(n);
    }
    if(gzclose(stream)!=Z_OK || n<0 || !same || offset!=raw.len) throw std::runtime_error("NBT cannot be round-tripped losslessly; no changes made");
    return tree;
}
nbt_node* MutableChild(nbt_node* node,const char* key) {return const_cast<nbt_node*>(Child(node,key));}
void RemoveChild(nbt_node* node,const char* key) {
    if(!node||node->type!=TAG_COMPOUND||!node->payload.tag_compound)return;
    auto* list=node->payload.tag_compound;
    for(auto* pos=list->entry.flink;pos!=&list->entry;) {
        auto* next=pos->flink;
        auto* item=reinterpret_cast<nbt_list*>(reinterpret_cast<char*>(pos)-offsetof(nbt_list,entry));
        if(item->data&&item->data->name&&!std::strcmp(item->data->name,key)) {list_del(pos);nbt_free(item->data);std::free(item);}
        pos=next;
    }
}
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
void ResetPlayerSpawn(nbt_node* player,const nbt_node* worldData) {
    double xyz[3];ReadInitialSpawn(worldData,xyz);
    auto* pos=MutableChild(player,"Pos"),*dimension=MutableChild(player,"Dimension");
    if(!pos||pos->type!=TAG_LIST||!dimension||!pos->payload.tag_list)throw std::runtime_error("Player position unavailable");
    auto* list=pos->payload.tag_list;int i=0;
    for(auto* p=list->entry.flink;p!=&list->entry;p=p->flink) {
        auto* item=reinterpret_cast<nbt_list*>(reinterpret_cast<char*>(p)-offsetof(nbt_list,entry));
        if(i>=3||!item->data||item->data->type!=TAG_DOUBLE)throw std::runtime_error("Invalid player position");
        item->data->payload.tag_double=xyz[i]+(i==1?0.0:0.5);++i;
    }
    if(i!=3)throw std::runtime_error("Invalid player position");
    if(dimension->type==TAG_STRING) {
        const char* overworld="minecraft:overworld";auto* value=static_cast<char*>(std::malloc(std::strlen(overworld)+1));if(!value)throw std::bad_alloc();std::strcpy(value,overworld);std::free(dimension->payload.tag_string);dimension->payload.tag_string=value;
    } else if(dimension->type==TAG_INT) dimension->payload.tag_int=0;
    else if(dimension->type==TAG_BYTE) dimension->payload.tag_byte=0;
    else throw std::runtime_error("Unsupported player dimension");
    for(const char* key:{"SpawnX","SpawnY","SpawnZ","SpawnAngle","SpawnDimension","SpawnForced","respawn"}) RemoveChild(player,key);
}
}
// Read-only smoke gate using the existing Java NBT reader. The real server
// must have saved the title and initial spawn, not merely accepted stdin.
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
int CraftMasterStagePlayerEdit(const std::string& levelPath,const std::string& inputPath,const std::string& outputPath,const std::string& uuid,const std::string& action) {
    try {
        if(UUID(uuid)!=uuid||(action!="delete"&&action!="reset-spawn"))throw std::runtime_error("Invalid player operation");
        const fs::path level=levelPath,input=inputPath,output=outputPath;
        if(fs::exists(output)||fs::is_symlink(output)||!fs::is_regular_file(level)||!fs::is_regular_file(input))throw std::runtime_error("Invalid staged NBT paths");
        // A level.dat may contain the single-player record; do not touch it if it belongs to another UUID.
        const bool embedded=level==input;
        if(embedded) {
            NBTTree probe(nbt_parse_path(input.string().c_str()),nbt_free);
            if(!probe || !Child(probe.get(),"Data"))throw std::runtime_error("Unreadable world level.dat");
            if(PlayerUUID(Child(Child(probe.get(),"Data"),"Player"))!=uuid)return 3;
        }
        auto tree=ReadEditableNBT(input);
        auto* data=embedded?MutableChild(tree.get(),"Data"):nullptr;
        auto* player=embedded?MutableChild(data,"Player"):tree.get();
        if(embedded&&PlayerUUID(player)!=uuid)return 3;
        if(!player||player->type!=TAG_COMPOUND)throw std::runtime_error("Invalid player record");
        if(!embedded) {const auto id=PlayerUUID(player);if(!id.empty()&&id!=uuid)throw std::runtime_error("Player UUID mismatch");}
        if(action=="delete") {
            if(!embedded)throw std::runtime_error("Only embedded deletion needs NBT transformation");
            RemoveChild(data,"Player");
        } else {
            auto world=NBTTree(embedded?nullptr:nbt_parse_path(level.string().c_str()),nbt_free);
            if(!embedded&&!world)throw std::runtime_error("Unreadable world initial spawn");
            ResetPlayerSpawn(player,embedded?data:Child(world.get(),"Data"));
        }
        FILE* file=std::fopen(output.string().c_str(),"wb");if(!file)throw std::runtime_error("Cannot create staged player NBT");
        const auto result=nbt_dump_file(tree.get(),file,STRAT_GZIP);const int closed=std::fclose(file);
        if(result!=NBT_OK||closed)throw std::runtime_error("Cannot write staged player NBT");
        auto check=ReadEditableNBT(output);
        if(!check)throw std::runtime_error("Cannot verify staged player NBT");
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
