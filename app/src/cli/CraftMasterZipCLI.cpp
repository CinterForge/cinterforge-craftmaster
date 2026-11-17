// Native, standalone ZIP support for the existing CraftMaster MCZip/MCUnzip API.
// Never invoke an external archiver; preserve the original exporter call sites.
#include "CraftMaster/Assets/CraftMasterZip.h"
#include <archive.h>
#include <archive_entry.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <vector>
#include <array>
namespace fs=std::filesystem;
static bool archiveAdd(struct archive* a,const fs::path& file,const std::string& relative) {
    std::error_code ec;
    if (!fs::is_regular_file(file, ec)) return false;
    struct archive_entry* e=archive_entry_new();
    archive_entry_set_pathname(e, relative.c_str());
    archive_entry_set_size(e, static_cast<la_int64_t>(fs::file_size(file)));
    archive_entry_set_filetype(e, AE_IFREG);
    archive_entry_set_perm(e, 0644);
    int rc=archive_write_header(a,e);
    if (rc == ARCHIVE_OK) {
        std::ifstream input(file,std::ios::binary); std::array<char,65536> buf;
        while (input) { input.read(buf.data(),buf.size()); auto n=input.gcount();
            if (n>0 && archive_write_data(a,buf.data(),static_cast<size_t>(n))!=n) { rc=ARCHIVE_FAILED; break; }
        }
    }
    archive_entry_free(e); return rc==ARCHIVE_OK;
}
extern "C" int MCZip(std::string zipPath,std::vector<std::string>& files,std::string& root) {
    struct archive* a=archive_write_new(); archive_write_set_format_zip(a);
    if (archive_write_open_filename(a,zipPath.c_str())!=ARCHIVE_OK) { archive_write_free(a);return 0; }
    bool ok=true;
    for(const auto& f:files) {
        std::error_code ec; fs::path rel=fs::relative(f,root,ec);
        if (ec || rel.empty() || rel.string().find("..")!=std::string::npos || !archiveAdd(a,f,rel.generic_string())) {ok=false;break;}
    }
    if (archive_write_close(a)!=ARCHIVE_OK) ok=false;
    archive_write_free(a);return ok?1:0;
}
extern "C" int MCZipDirectory(std::string zipPath,std::string directoryPath) {
    std::vector<std::string> files; std::error_code ec;
    for(fs::recursive_directory_iterator it(directoryPath,fs::directory_options::skip_permission_denied,ec),end;!ec&&it!=end;it.increment(ec))
        if(it->is_regular_file(ec)&&!it->is_symlink(ec)) files.push_back(it->path().string());
    return MCZip(zipPath,files,directoryPath);
}
extern "C" int MCUnzip(std::string zipPath,std::string unzipPath,std::string skipExtension) {
    struct archive* a=archive_read_new(); archive_read_support_filter_all(a);archive_read_support_format_zip(a);
    if(archive_read_open_filename(a,zipPath.c_str(),16384)!=ARCHIVE_OK){archive_read_free(a);return 1;}
    fs::create_directories(unzipPath);
    bool ok=true; struct archive_entry* e=nullptr;
    while (archive_read_next_header(a,&e)==ARCHIVE_OK) {
        fs::path rel(archive_entry_pathname(e));
        if(rel.is_absolute() || rel.empty()) {ok=false;break;}
        bool safe=true;for(const auto& c:rel)if(c=="..")safe=false;
        if(!safe || archive_entry_filetype(e)==AE_IFLNK){ok=false;break;}
        fs::path dst=fs::path(unzipPath)/rel;
        if(archive_entry_filetype(e)==AE_IFDIR){fs::create_directories(dst);continue;}
        if(archive_entry_filetype(e)!=AE_IFREG){archive_read_data_skip(a);continue;}
        if(!skipExtension.empty()&&dst.extension()==skipExtension){archive_read_data_skip(a);continue;}
        fs::create_directories(dst.parent_path());std::ofstream out(dst,std::ios::binary|std::ios::trunc);
        if(!out){ok=false;break;}
        std::array<char,65536> buf;
        for(;;){ la_ssize_t n=archive_read_data(a,buf.data(),buf.size());if(n<0){ok=false;break;}if(n==0)break;out.write(buf.data(),n); }
        if(!out||!ok){ok=false;break;}
    }
    archive_read_close(a);archive_read_free(a);return ok?0:1;
}
