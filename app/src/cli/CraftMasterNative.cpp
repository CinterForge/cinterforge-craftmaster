// CLI integration with the original CraftMaster renderer/exporter.
#include "CraftMaster/FormatSupport/minecraft/MCWorld.h"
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
        !CopyCompletedFile(data / "zoomify-viewer.min.js", result / "zoomify-viewer.min.js"))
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
                          ".pff\">" + label + "</a>";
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
