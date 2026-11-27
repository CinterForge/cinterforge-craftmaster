// Portable CLI-only adaptation of the legacy CraftMaster directory API.
// No Steam or WebView dependency; original Minecraft renderer/exporter unchanged.
#include "CraftMaster/Assets/CraftMasterDirectory.h"
#include "CraftMaster/Assets/CraftMasterZip.h"
#include "CraftMaster/FormatSupport/minecraft/MCWorldExportNaming.h"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <cstdlib>
#include <algorithm>
#include <chrono>
#include <mutex>
namespace fs=std::filesystem;
static std::mutex gLogMutex;
static std::string env(const char* name){const char* v=std::getenv(name);return v?v:"";}
static fs::path outputRoot(){ std::string r=env("CINTER_CRAFTMASTER_OUTPUT_ROOT"); return r.empty()?fs::temp_directory_path()/"CraftMaster":fs::path(r); }
static fs::path assetRoot(){ std::string r=env("CINTER_CRAFTMASTER_DATA_DIR");return r.empty()?fs::path("data"):fs::path(r); }
static fs::path javaSaves(){ std::string r=env("CINTER_CRAFTMASTER_JAVA_SAVES_ROOT");return r.empty()?fs::path():fs::path(r); }
static fs::path javaWorld(){ std::string r=env("CINTER_CRAFTMASTER_JAVA_WORLD");return r.empty()?fs::path():fs::path(r); }
std::string MCJoinPath(const std::string& a,const std::string& b){return (fs::path(a)/b).string();}
std::string MCParentPath(const std::string& p){return fs::path(p).parent_path().string();}
int MCLog(std::string message,std::string statePath){
 std::lock_guard<std::mutex> lock(gLogMutex);
 std::cout << "[CraftMaster] " << message << std::endl;
 if(!statePath.empty()){
    std::error_code ec;fs::create_directories(fs::path(statePath).parent_path(),ec);
    std::ofstream f(statePath,std::ios::app);if(f)f<<message<<'\n';
 }return 0;
}
int MCClearLog(){return 0;}
int MCCreateDirectory(std::string path,std::string){std::error_code ec;return fs::create_directories(path,ec)||fs::is_directory(path)?1:0;}
bool FileExists(std::string p){std::error_code ec;return fs::exists(p,ec);}
bool IsDirectory(std::string p){std::error_code ec;return fs::is_directory(p,ec);}
bool RemoveFileOrDirectory(std::string p){std::error_code ec;fs::remove_all(p,ec);return !ec;}
bool CopyFileOrDirectory(std::string source,std::string dest,bool,bool){
 std::error_code ec;fs::path from(source),to(dest);
 if(fs::is_directory(from,ec)){
    fs::create_directories(to,ec); if(ec)return false;
    fs::copy(from,to,fs::copy_options::recursive|fs::copy_options::overwrite_existing,ec);
 }else{
    fs::create_directories(to.parent_path(),ec);if(ec)return false;
    fs::copy_file(from,to,fs::copy_options::overwrite_existing,ec);
 }return !ec;
}
bool ResolvePath(std::string& path){if(path.empty())return false; path=fs::absolute(path).lexically_normal().string();return true;}
int GetDirectoryListing(std::string path,std::vector<std::string>& names,bool onlyDirectories){
 names.clear();std::error_code ec; if(!fs::is_directory(path,ec))return 1;
 for(fs::directory_iterator it(path,fs::directory_options::skip_permission_denied,ec),end; !ec&&it!=end;it.increment(ec)){
    if(!onlyDirectories||it->is_directory(ec)) names.push_back(it->path().filename().string());
 }std::sort(names.begin(),names.end());return ec?1:0;
}
int MCCCollectPathsFromDirectory(std::string path,std::vector<std::string>& files){
 std::error_code ec;files.clear();
 for(fs::recursive_directory_iterator it(path,fs::directory_options::skip_permission_denied,ec),end; !ec&&it!=end;it.increment(ec))
   if(it->is_regular_file(ec)&&!it->is_symlink(ec))files.push_back(it->path().string());
 std::sort(files.begin(),files.end());return ec?1:0;
}
// The standalone CLI resolves these legacy directory hooks to its existing
// output and staged-asset roots; the editor/Steam directory layer is not linked.
void GetCinterForgeDataPath(std::string& out){out=(outputRoot()/"").string();}
void GetCurrentAppResourcesPath(std::string& out){out=(assetRoot()/"").string();}
void GetCraftMasterDataPath(std::string& out){out=outputRoot().string()+static_cast<char>(fs::path::preferred_separator);}
void GetCraftMasterTempPath(std::string& out){out=(outputRoot()/"Temp").string()+static_cast<char>(fs::path::preferred_separator);}
void GetMinecraftSavesPath(std::string& out){out=javaSaves().string()+static_cast<char>(fs::path::preferred_separator);}
void GetCurrentWWWPath(std::string& out){out=assetRoot().string()+static_cast<char>(fs::path::preferred_separator);}
void GetMinecraftPath(std::string& out){out=javaSaves().parent_path().string()+static_cast<char>(fs::path::preferred_separator);}
bool GetMinecraftLatestMinecraftVersionPath(std::string&,std::string&){return false;}
void GetDimensionName(MCDimension d,std::string& out){out=d==kDimensionNether?"Nether":(d==kDimensionEnd?"End":"Overworld");}
MCDimension GetDimensionID(std::string& n){return n=="Nether"?kDimensionNether:(n=="End"?kDimensionEnd:kDimensionOverworld);}
void GetJavaRegionPath(MCDimension dim,std::string& out){
 fs::path old=dim==kDimensionNether?fs::path("DIM-1/region"):dim==kDimensionEnd?fs::path("DIM1/region"):fs::path("region");
 fs::path modern=dim==kDimensionNether?fs::path("dimensions/minecraft/the_nether/region"):dim==kDimensionEnd?fs::path("dimensions/minecraft/the_end/region"):fs::path("dimensions/minecraft/overworld/region");
 auto hasRegions=[](const fs::path& dir){std::error_code ec;if(!fs::is_directory(dir,ec))return false;
   for(fs::directory_iterator it(dir,ec),end;!ec&&it!=end;it.increment(ec))if(it->is_regular_file(ec)&&it->path().extension()==".mca"&&it->file_size(ec)>0&&!ec)return true;
   return false;};
 out=(!javaWorld().empty()&&hasRegions(javaWorld()/old)?old:modern).generic_string();
}
void GetJavaMapRegionPath(std::string worldName,MCDimension dim,std::string& out){
 std::string rel;GetJavaRegionPath(dim,rel);out=(javaSaves()/worldName/rel).string();
}
void GetMapPNGPath(std::string worldName,MCDimension dim,std::string& mapPath,std::string& mapNamePart){
 std::string d;GetDimensionName(dim,d);fs::path folder=outputRoot()/"Maps"/worldName/d;
 std::error_code ec;fs::create_directories(folder,ec);
 mapPath=(folder/worldName).string();mapNamePart=worldName;
}
void GetMapZoomifyPath(std::string worldName,MCDimension dim,std::string& out){
 std::string p,n;GetMapPNGPath(worldName,dim,p,n);out=p+" Zoomify";
}
std::string MCGetCraftMasterAssetVersionRoot(const std::string&){return assetRoot().string();}
std::string MCGetCraftMasterResourcesJSONPath(const std::string&){return (assetRoot()/"Resources.json").string();}
std::string MCGetCraftMasterResourcesNewJSONPath(const std::string&){return (assetRoot()/"ResourcesNew.json").string();}
std::string MCGetCraftMasterAuxValueToBlockStateMapPath(const std::string&){return (assetRoot()/"AuxValueToBlockStateMap.md").string();}
std::string MCGetCraftMasterIntrinsicBlockStatesListPath(const std::string&){return (assetRoot()/"IntrinsicBlockStatesList.md").string();}
std::string MCGetCraftMasterBlockStateAndTraitListingsPath(const std::string&){return (assetRoot()/"BlockStateAndTraitListings.md").string();}
std::string MCGetCraftMasterMergedResourcesOutputRoot(){return (outputRoot()/"ResourceMerges").string();}
std::string MCMakeBedrockExportWorldPath(const std::string& mapPath,const std::string& world,MCDimension){
 return (fs::path(mapPath).parent_path()/(world+" Bedrock Export Overworld")).string();
}
std::string MCMakeBedrockExportMCWorldPath(const std::string& name){const std::string shortName=MCWorldExportBaseName(name);return (outputRoot()/"Worlds"/shortName/(shortName+".mcworld")).string();}
bool MCFindBedrockWorldRoot(const std::string& search,std::string& out){
 out.clear();std::error_code ec;
 if(fs::is_regular_file(fs::path(search)/"level.dat")&&fs::is_regular_file(fs::path(search)/"levelname.txt")){out=search;return true;}
 for(fs::recursive_directory_iterator it(search,fs::directory_options::skip_permission_denied,ec),end;!ec&&it!=end;it.increment(ec)){
   if(!it->is_directory(ec))continue;
   auto n=it->path().filename().string();if(n=="__MACOSX"||(!n.empty()&&n[0]=='.')){it.disable_recursion_pending();continue;}
   if(fs::is_regular_file(it->path()/"level.dat")&&fs::is_regular_file(it->path()/"levelname.txt")){out=it->path().string();return true;}
 }return false;
}
bool MCPrepareBedrockTemplateWorld(const std::string& src,const std::string& out,const std::string& name,const std::string& log){
 const std::string temp=out+"_TemplateExtract";
 RemoveFileOrDirectory(temp);RemoveFileOrDirectory(out);MCCreateDirectory(temp);
 if(MCUnzip(src,temp,"ALL")!=0){MCLog("Template unzip failed",log);return false;}
 std::string worldRoot;
 if(!MCFindBedrockWorldRoot(temp,worldRoot)){MCLog("Template missing level.dat and levelname.txt",log);return false;}
 MCCreateDirectory(out);
 for(const std::string& n:{"level.dat","level.dat_old","levelname.txt","world_icon.jpeg","cinterforge-terminal-import-0.json","cinterforge-terminal-import-1.json","cinterforge-terminal-import-2.json"}){
    if(FileExists(MCJoinPath(worldRoot,n))&&!CopyFileOrDirectory(MCJoinPath(worldRoot,n),MCJoinPath(out,n),false,false))return false;
 }
 MCCreateDirectory(MCJoinPath(out,"db"));
 std::ofstream levelName(MCJoinPath(out,"levelname.txt"),std::ios::binary|std::ios::trunc);levelName<<name;
 levelName.close();RemoveFileOrDirectory(temp);
 return FileExists(MCJoinPath(out,"level.dat"));
}
bool MCCollectBedrockWorldPackageFiles(const std::string& root,std::vector<std::string>& files){
 files.clear();if(!FileExists(MCJoinPath(root,"level.dat"))||!FileExists(MCJoinPath(root,"levelname.txt")))return false;
 for(const std::string& n:{"level.dat","level.dat_old","levelname.txt","world_icon.jpeg","cinterforge-terminal-import-0.json","cinterforge-terminal-import-1.json","cinterforge-terminal-import-2.json"})
    if(FileExists(MCJoinPath(root,n)))files.push_back(MCJoinPath(root,n));
 std::vector<std::string> dbFiles;MCCCollectPathsFromDirectory(MCJoinPath(root,"db"),dbFiles);
 files.insert(files.end(),dbFiles.begin(),dbFiles.end());
 return !dbFiles.empty();
}
std::string urlEncode(const std::string& text,bool encodeSlash){
 static const char* hex="0123456789ABCDEF";
 std::string out;for(unsigned char c:text){
  if((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||c=='-'||c=='_'||c=='.'||c=='~'||(!encodeSlash&&c=='/'))out.push_back(char(c));
  else {out.push_back('%');out.push_back(hex[c>>4]);out.push_back(hex[c&15]);}
 }return out;
}
