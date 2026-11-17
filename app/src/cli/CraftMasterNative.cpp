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
    bool rendered = false;
    for (MCDimension dim : {kDimensionOverworld, kDimensionNether, kDimensionEnd}) {
        std::string regionSuffix;
        GetJavaRegionPath(dim, regionSuffix);
        const fs::path regionDir = source / regionSuffix;
        std::error_code listingError;
        bool hasTerrain = false;
        if (fs::is_directory(regionDir, listingError)) {
            for (fs::directory_iterator it(regionDir, fs::directory_options::skip_permission_denied, listingError), end;
                 !listingError && it != end; it.increment(listingError)) {
                if (it->is_regular_file(listingError) && it->path().extension() == ".mca") {
                    hasTerrain = true;
                    break;
                }
            }
        }
        if (!hasTerrain) {
            std::cout << "CRAFTMASTER dimension " << int(dim) << " absent; skipping" << std::endl;
            continue;
        }
        std::cout << "CRAFTMASTER dimension: " << int(dim) << std::endl;
        MCWorld world;
        std::string worldPath = source.string();
        if (world.LoadWorld(&worldPath[0], name, dim) != 0) {
            std::cerr << "Cannot load Java world dimension " << int(dim) << '\n';
            return 1;
        }
        MCMapRenderJob job;
        if (!job.Start(&world, dim, name)) return 1;
        // The renderer already runs in its own thread. Poll its authoritative
        // atomic counters to stream useful progress without touching its logic.
        const auto began = std::chrono::steady_clock::now();
        auto last_report = began;
        int last_chunks = -1;
        while (!job.IsFinished()) {
            std::this_thread::sleep_for(std::chrono::seconds(2));
            const auto now = std::chrono::steady_clock::now();
            const int completed = job.GetChunksCompleted();
            const int total = job.GetChunkCount();
            if (completed != last_chunks || now - last_report >= std::chrono::seconds(10)) {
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
        std::cout << "CRAFTMASTER completed dimension " << int(dim)
                  << " chunks=" << job.GetChunksCompleted() << std::endl;
    }
    return rendered ? 0 : 1;
}
