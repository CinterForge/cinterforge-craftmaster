// CraftMaster standalone command-line entry point.
// Native CLI: invokes the original CraftMaster renderer/exporter.
// Inventory commands perform real, read-only scans of local Java Minecraft saves.
#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#include <cerrno>
#endif
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>
#include "../FormatSupport/minecraft/MCWorldExportNaming.h"

namespace fs = std::filesystem;
int CraftMasterIdentifireCLI(int argc, char** argv);
int CraftMasterConvertNative(const std::string& javaPath);
int CraftMasterVerifyJavaSpawn(const std::string&,const std::string&,int);
int CraftMasterRefreshMapPlayers(const std::string&,const std::string&);
int CraftMasterTestAtlasMerchants();
#ifdef _WIN32
static void setEnv(const char* k, const std::string& v) { _putenv_s(k, v.c_str()); }
#else
static void setEnv(const char* k, const std::string& v) { setenv(k,v.c_str(),1); }
#endif

static std::string quote(const std::string& s) {
    std::string escaped = "\"";
    for (unsigned char c : s) {
        switch (c) {
            case '\\': escaped += "\\\\"; break;
            case '"': escaped += "\\\""; break;
            case '\n': escaped += "\\n"; break;
            case '\r': escaped += "\\r"; break;
            case '\t': escaped += "\\t"; break;
            default:
                if (c < 32) {
                    const char* hex = "0123456789abcdef";
                    escaped += "\\u00";
                    escaped += hex[c >> 4];
                    escaped += hex[c & 15];
                } else escaped += static_cast<char>(c);
        }
    }
    return escaped + '"';
}

static fs::path defaultWorlds() {
#ifdef _WIN32
    const char* home = std::getenv("APPDATA");
    return home ? fs::path(home) / ".minecraft" / "saves" : fs::path();
#elif defined(__APPLE__)
    const char* home = std::getenv("HOME");
    return home ? fs::path(home) / "Library/Application Support/minecraft/saves" : fs::path();
#else
    const char* home = std::getenv("HOME");
    return home ? fs::path(home) / ".minecraft/saves" : fs::path();
#endif
}

static bool isRegular(const fs::path& path) {
    std::error_code ec;
    return fs::is_regular_file(path, ec) && !fs::is_symlink(path, ec);
}

static std::vector<fs::path> javaWorlds(const fs::path& root) {
    std::vector<fs::path> result;
    std::error_code ec;
    if (!fs::is_directory(root, ec)) return result;
    for (fs::directory_iterator it(root, fs::directory_options::skip_permission_denied, ec), end;
         !ec && it != end; it.increment(ec)) {
        if (it->is_directory(ec) && !it->is_symlink(ec) && isRegular(it->path() / "level.dat"))
            result.push_back(it->path());
    }
    std::sort(result.begin(), result.end(), [](const fs::path& a, const fs::path& b) {
        return a.filename().string() < b.filename().string();
    });
    return result;
}

static bool hasRegionFiles(const fs::path& directory) {
    std::error_code ec;
    if (!fs::is_directory(directory, ec)) return false;
    for (fs::directory_iterator it(directory, fs::directory_options::skip_permission_denied, ec), end;
         !ec && it != end; it.increment(ec)) {
        if (it->is_regular_file(ec) && !it->is_symlink(ec) &&
            it->path().extension() == ".mca" && it->file_size(ec)>0 && !ec) return true;
    }
    return false;
}

// Dimensions is an object to match CraftMasterWorlds::ReadWorldsJSON's canonical format.
static std::string makeWorldsJSON(const fs::path& root) {
    auto worlds = javaWorlds(root);
    std::string result = "{\n  \"schema\":\"cinterforge.craftmaster.worlds.v1\",\n  \"current_world_name\":\"\",\n  \"worlds\":[";
    for (size_t i = 0; i < worlds.size(); ++i) {
        const fs::path& world = worlds[i];
        if (i) result += ',';
        result += "\n    {\"name\":" + quote(world.filename().string()) +
                  ",\"folder_name\":" + quote(world.filename().string()) +
                  ",\"display_name\":" + quote(world.filename().string()) +
                  ",\"path\":" + quote(world.string()) +
                  ",\"format\":\"java\",\"type\":\"java\",\"dimensions\":{";
        // Both the vanilla Java directory scheme and namespaced dimension
        // folders are found in real worlds. Never count POI or entity region
        // files as terrain.
        const std::vector<std::pair<std::string, std::vector<fs::path>>> dims = {
            {"overworld", {"region", "dimensions/minecraft/overworld/region"}},
            {"nether", {"DIM-1/region", "dimensions/minecraft/the_nether/region"}},
            {"end", {"DIM1/region", "dimensions/minecraft/the_end/region"}}
        };
        bool first = true;
        for (const auto& d : dims) {
            fs::path region;
            for (const auto& candidate : d.second) {
                if (hasRegionFiles(world / candidate)) { region = candidate; break; }
            }
            if (region.empty()) continue;
            if (!first) result += ',';
            first = false;
            result += quote(d.first) + ":{\"dimension\":" + quote(d.first) +
                      ",\"has_region_data\":true,\"region_path\":" + quote(region.generic_string()) +
                      ",\"map_status\":\"pending\"}";
        }
        result += "}}";
    }
    result += "\n  ]\n}\n";
    return result;
}

struct PlayerRecord {
    std::set<std::string> worlds;
    bool playerdata = false;
    bool stats = false;
    bool advancements = false;
};

static std::string makePlayersJSON(const fs::path& root) {
    std::map<std::string, PlayerRecord> players;
    const auto worlds = javaWorlds(root);
    for (const auto& world : worlds) {
        for (const auto& source : std::vector<std::string>{"playerdata", "players", "stats", "advancements"}) {
            const fs::path dir = world / source;
            std::error_code ec;
            if (!fs::is_directory(dir, ec)) continue;
            for (fs::directory_iterator it(dir, fs::directory_options::skip_permission_denied, ec), end;
                 !ec && it != end; it.increment(ec)) {
                if (!it->is_regular_file(ec) || it->is_symlink(ec)) continue;
                const auto& path = it->path();
                if (((source == "playerdata" || source == "players") && path.extension() != ".dat") ||
                    ((source == "stats" || source == "advancements") && path.extension() != ".json")) continue;
                const std::string id = path.stem().string();
                if (id.empty()) continue;
                PlayerRecord& record = players[id];
                record.worlds.insert(world.filename().string());
                if (source == "playerdata" || source == "players") record.playerdata = true;
                if (source == "stats") record.stats = true;
                if (source == "advancements") record.advancements = true;
            }
        }
    }
    std::string out = "{\n  \"schema\":\"cinterforge.craftmaster.players.v1\",\n  \"skins\":[],\n  \"players\":[";
    size_t index = 0;
    for (const auto& pair : players) {
        if (index) out += ',';
        out += "\n    {\"id\":" + std::to_string(index++) + ",\"uuid\":" + quote(pair.first) +
               ",\"playerName\":null,\"names\":[],\"worlds\":[";
        bool first = true;
        for (const auto& w : pair.second.worlds) {
            if (!first) out += ',';
            first = false;
            out += quote(w);
        }
        out += "],\"sources\":[],\"skins\":[],\"hasPlayerdata\":" +
               std::to_string(int(pair.second.playerdata)) + ",\"hasStats\":" +
               std::to_string(int(pair.second.stats)) + ",\"hasAdvancements\":" +
               std::to_string(int(pair.second.advancements)) + "}";
    }
    out += "\n  ],\n  \"candidateNamesFromLogs\":[]\n}\n";
    return out;
}

static void writeAtomic(const fs::path& output, const std::string& json) {
    if (output.empty()) throw std::runtime_error("output path cannot be empty");
    fs::create_directories(output.parent_path());
    const fs::path pending = output.string() + ".tmp";
    {
        std::ofstream stream(pending, std::ios::binary | std::ios::trunc);
        if (!stream) throw std::runtime_error("cannot create " + pending.string());
        stream.write(json.data(), static_cast<std::streamsize>(json.size()));
        stream.flush();
        if (!stream) throw std::runtime_error("cannot write " + pending.string());
    }
    std::error_code ec;
    fs::rename(pending, output, ec);
#ifdef _WIN32
    if (ec && fs::exists(output)) {
        fs::remove(output);
        ec.clear();
        fs::rename(pending, output, ec);
    }
#endif
    if (ec) throw std::runtime_error("cannot commit " + output.string() + ": " + ec.message());
}

// The staged server controller owns Mojang process supervision. Pass argv
// directly (not via a shell), exactly like a native command invocation.
static int runJavaServer(int argc, char** argv) {
#ifdef __APPLE__
    fs::path data;
    for (int i=2; i+1<argc; ++i) {
        if (std::string(argv[i]) == "--data-dir") data=argv[i+1];
    }
    if (data.empty() || !fs::is_regular_file(data / "java_server.py")) {
        std::cerr << "generate/serve require --data-dir containing the staged java_server.py\n";
        return 2;
    }
    const char* configured=std::getenv("CINTER_CRAFTMASTER_PYTHON");
    std::string python=configured && *configured ? configured : "python3";
    std::vector<std::string> values{python,"-B",fs::absolute(data / "java_server.py").string()};
    for (int i=1; i<argc; ++i) values.emplace_back(argv[i]);
    values.emplace_back("--native-cli"); values.emplace_back(argv[0]);
    std::vector<char*> args; for(auto& value:values) args.push_back(value.data()); args.push_back(nullptr);
    // Replace this foreground process, so the existing lifecycle cancellation
    // is delivered directly to the Python supervisor rather than orphaning it.
    execvp(python.c_str(),args.data());
    std::cerr<<"Cannot start Java server controller: "<<errno<<'\n';
    return 1;
#else
    (void)argc; (void)argv;
    std::cerr << "Java server runtime is currently supported on macOS only\n";
    return 2;
#endif
}

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cerr << "Usage: CinterForgeCraftMaster --version | capabilities --json | worlds|players --json [--root PATH] [--output FILE] | self-test --data-dir PATH | convert ... | generate|serve --world PATH --data-dir PATH ...\n";
        return 2;
    }
    const std::string command = argv[1];
    if (command == "identifire") return CraftMasterIdentifireCLI(argc, argv);
    if (command == "generate" || command == "serve") return runJavaServer(argc, argv);
    if (command == "--version" || command == "version") {
        std::cout << "CinterForgeCraftMaster 0.2.0\n";
        return 0;
    }
    // Private provider commands: transform only a new staging file; the caller
    // holds the save lock and owns the transaction.
    if (command == "verify-java-spawn" && argc == 5) {
        try {
            size_t end=0; const int y=std::stoi(argv[4],&end);
            if (end!=std::string(argv[4]).size() || y < -60 || y > 317) return 2;
            return CraftMasterVerifyJavaSpawn(argv[2],argv[3],y);
        } catch (const std::exception&) { return 2; }
    }
    if (command == "refresh-map-players" && argc == 4)
        return CraftMasterRefreshMapPlayers(argv[2],argv[3]);
    if (command == "export-name") {
        if (argc != 4 || std::string(argv[2]) != "--world-folder") {
            std::cerr << "Usage: export-name --world-folder NAME\n";
            return 2;
        }
        try { std::cout << MCWorldExportBaseName(argv[3]) << "\n"; }
        catch (const std::invalid_argument& error) {
            std::cerr << error.what() << "\n";
            return 2;
        }
        return 0;
    }
    if (command == "capabilities") {
        std::cout << "{\"schema\":\"cinterforge.craftmaster.capabilities.v1\",\"world_discovery\":true,\"world_inventory\":true,\"player_inventory\":true,\"java_to_bedrock\":true,\"maps\":true,\"dimensions\":[\"overworld\",\"nether\",\"end\"]}\n";
        return 0;
    }
    if (command == "worlds" || command == "players") {
        fs::path root = defaultWorlds();
        fs::path output;
        for (int i = 2; i < argc; ++i) {
            const std::string option = argv[i];
            if (option == "--root" && i + 1 < argc) root = fs::path(argv[++i]);
            else if (option == "--output" && i + 1 < argc) output = fs::path(argv[++i]);
            else if (option != "--json") { std::cerr << "Unknown inventory option: " << option << '\n'; return 2; }
        }
        if (root.empty()) { std::cerr << "Minecraft saves root was not found\n"; return 1; }
        try {
            const std::string result = command == "worlds" ? makeWorldsJSON(root) : makePlayersJSON(root);
            if (!output.empty()) {
                writeAtomic(output, result);
                std::cout << "Wrote " << output << "\n";
            } else std::cout << result;
        } catch (const std::exception& exc) {
            std::cerr << "CraftMaster inventory failed: " << exc.what() << '\n';
            return 1;
        }
        return 0;
    }
    if (command == "self-test") {
        fs::path data;
        for (int i = 2; i < argc; ++i) {
            if (std::string(argv[i]) == "--data-dir" && i + 1 < argc) data = argv[++i];
            else { std::cerr << "Usage: self-test --data-dir PATH\n"; return 2; }
        }
        if (data.empty()) { std::cerr << "A data directory is required\n"; return 2; }
        for (const auto& name : {"Resources.json", "Contours.json", "MCTemplate.mcworld"}) {
            std::error_code ec;
            if (!fs::is_regular_file(data / name, ec) || fs::file_size(data / name, ec) == 0) {
                std::cerr << "Missing/empty CraftMaster asset: " << (data / name) << '\n';
                return 1;
            }
        }
        // Validate the common file naming contract even before the legacy
        // LevelDB exporter is linked to this standalone CLI.
        if (MCWorldExportBaseName("Candlewood (Candlewood)") != "Candlewood" ||
            MCWorldExportBaseName("FlatLand") != "FlatLand" ||
            MCWorldExportBaseName("FalcoWorld 2_0 (FalcoWorld 2_0)") != "FalcoWorld 2_0") {
            std::cerr << "Bedrock .mcworld naming contract failed\n";
            return 1;
        }
        if (CraftMasterTestAtlasMerchants()!=0) return 1;
        std::cout << "CraftMaster CLI assets and export-name rules: PASS\n";
        return 0;
    }
    if (command == "convert" || command == "render") {
        fs::path world, data, outputRoot;
        bool mapOnly = false;
#ifdef _WIN32
        bool openPreview = _isatty(_fileno(stdout)) != 0;
#else
        bool openPreview = isatty(fileno(stdout)) != 0;
#endif
        std::string dimensions = "all";
        for (int i = 2; i < argc; ++i) {
            const std::string option = argv[i];
            if (option == "--world" && i + 1 < argc) world = argv[++i];
            else if (option == "--data-dir" && i + 1 < argc) data = argv[++i];
            else if (option == "--output-root" && i + 1 < argc) outputRoot = argv[++i];
            else if (option == "--map-only") mapOnly = true;
            else if (option == "--dimensions" && i + 1 < argc) dimensions = argv[++i];
            else if (option == "--open") openPreview = true;
            else if (option == "--no-open") openPreview = false;
            else { std::cerr << "Unknown conversion argument: " << option << '\n';return 2; }
        }
        if (world.empty() || data.empty() || dimensions != "all") {
            std::cerr << "Usage: convert --world JAVA_PATH --data-dir ASSET_DIR [--output-root JAVA_PATH/CinterForge] --dimensions all\n";
            return 2;
        }
        if (!fs::is_regular_file(data / "Resources.json") ||
            !fs::is_regular_file(data / "Contours.json") ||
            !fs::is_regular_file(data / "MCTemplate.mcworld")) {
            std::cerr << "Required CraftMaster assets are missing from " << data << '\n';return 1;
        }
        try {
            world = fs::canonical(world);
            fs::path outputOwner = world;
            if (outputRoot.empty()) outputRoot = outputOwner / "CinterForge";
            outputRoot = fs::absolute(outputRoot).lexically_normal();
            if (outputRoot != outputOwner / "CinterForge")
                throw std::runtime_error("CraftMaster output must be inside the owning Java save: " + (outputOwner / "CinterForge").string());
            if (fs::is_symlink(outputRoot)) throw std::runtime_error("linked CraftMaster output root");
            fs::create_directories(outputRoot);
            setEnv("CINTER_CRAFTMASTER_DATA_DIR",fs::absolute(data).string());
            setEnv("CINTER_CRAFTMASTER_OUTPUT_ROOT",outputRoot.string());
            setEnv("CINTER_CRAFTMASTER_JAVA_SAVES_ROOT",world.parent_path().string());
            setEnv("CINTER_CRAFTMASTER_MAP_ONLY",mapOnly ? "1" : "0");
            const int code = CraftMasterConvertNative(world.string());
            if (code != 0 || !openPreview) return code;
            // A locally opened file:// page cannot byte-range fetch a PFF.
            // Preview runs an owned foreground HTTP server with Range support.
            extern int CraftMasterOpenPreview(const std::string&, const std::string&, const std::string&);
            return CraftMasterOpenPreview(data.string(), outputRoot.string(), world.filename().string());
        } catch(const std::exception& ex) {
            std::cerr << "CraftMaster conversion failed: " << ex.what() << '\n';return 1;
        }
    }
    std::cerr << "Unknown CraftMaster command: " << command << '\n';
    return 2;
}
