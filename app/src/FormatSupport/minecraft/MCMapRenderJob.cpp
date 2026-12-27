//
//  CraftMaster
//
//  Copyright (c) 2015 falco. All rights reserved.
//

#include "CraftMaster/Core/CraftMaster.h"
#include "CraftMaster/Assets/CraftMasterDirectory.h"
#include "CraftMaster/Assets/CraftMasterZip.h"
#include "CraftMaster/Assets/CraftMasterImageLoader.h"
#include "CraftMaster/FormatSupport/minecraft/MCWorld.h"
#include "CraftMaster/FormatSupport/minecraft/MCChunk.h"
#include "CraftMaster/FormatSupport/minecraft/MCRegion.h"
#include "CraftMaster/FormatSupport/minecraft/MCBedrockWorld.h"
#include "CraftMaster/FormatSupport/minecraft/MCMapRenderJob.h"
#include "CraftMaster/FormatSupport/minecraft/MCWorldExportNaming.h"

#include <chrono>
#include <filesystem>
#if defined(__GLIBC__)
#include <malloc.h> // malloc_trim after freeing each decoded Anvil region
#endif
#include <system_error>
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdint.h>
#include <map>
#include <set>
#include <tuple>
#include <new>
#include <memory>
#include <limits>
#include <cstdlib>
#include <cstring>
#include <sys/stat.h>

namespace
{
const int kMCZoomifyTileSize = 512;
const uint32_t kMCZoomifyPFFVersion = 106;
const uint32_t kMCZoomifyPFFHeaderPayloadSize = 4;
const size_t kMCZoomifyPFFHeaderSize = 1064;

struct MCZoomifyLevelInfo
{
    int width;
    int height;
    int tilesWide;
    int tilesHigh;
    int firstGlobalTile;
};

static std::string MCPathJoinLocal(const std::string& left, const std::string& right)
{
#ifdef WIN32
    const char separator = '\\';
#else
    const char separator = '/';
#endif
    if (left.empty())
        return right;
    if (left[left.size() - 1] == '/' || left[left.size() - 1] == '\\')
        return left + right;
    return left + separator + right;
}

struct MCRegionSourceStateLocal
{
    int x;
    int z;
    uint64_t size;
    int64_t modified;
    std::string path;
};

static std::string MCRegionKeyLocal(int x, int z)
{
    return std::to_string(x) + "," + std::to_string(z);
}

static bool MCCollectRegionSourceStatesLocal(const std::string& worldName,
                                             MCDimension dimension,
                                             std::vector<MCRegionSourceStateLocal>& states, bool allowEmpty = false)
{
    states.clear();
    std::string regionFolder;
    GetJavaMapRegionPath(worldName, dimension, regionFolder);
    std::vector<std::string> names;
    if (GetDirectoryListing(regionFolder, names) != 0) return false;
    size_t emptyPlaceholders = 0;
    for (const std::string& name : names)
    {
        // Finder and AppleDouble metadata are never world data.
        if (name == ".DS_Store" || name == "__MACOSX" || name.rfind("._", 0) == 0) continue;
        // The legacy filename scanner accepted .mca.backup and silently
        // ignored small/truncated files. Never let either turn a corrupt
        // input into a successful incremental update or a deleted region.
        if (std::filesystem::path(name).extension() != ".mca") continue;
        int x=0, z=0, parsed=0;
        if (std::sscanf(name.c_str(),"r.%d.%d.mca%n",&x,&z,&parsed)!=2 ||
            parsed != (int)name.size())
        {
            std::cerr << "Invalid Java region filename: " << name << std::endl;
            return false;
        }
        const std::string path = MCPathJoinLocal(regionFolder,name);
        struct stat info;
        if (stat(path.c_str(),&info)!=0 || !S_ISREG(info.st_mode))
        {
            std::cerr << "Missing or unreadable Java region: " << path << std::endl;
            return false;
        }
        // Old Minecraft editors/saves leave zero-length .mca placeholders.
        // They contain no Anvil header or chunk records and are not terrain.
        // Nonempty truncated files remain errors: do not hide damaged worlds.
        if (info.st_size == 0)
        {
            ++emptyPlaceholders;
            continue;
        }
        if (info.st_size < 8192)
        {
            std::cerr << "Truncated nonempty Java region (needs 8192-byte header): "
                      << path << std::endl;
            return false;
        }
        // Validate each location-table range before entering the legacy NBT
        // decoder; a truncated sector must never be quietly skipped.
        std::ifstream file(path,std::ios::binary);
        unsigned char table[4096];
        if (!file.read(reinterpret_cast<char*>(table),sizeof(table)))
        {
            std::cerr << "Unreadable Java region location table: " << path << std::endl;
            return false;
        }
        for (int i=0;i<1024;++i)
        {
            const size_t pos=4*(size_t)i;
            const uint32_t sector=((uint32_t)table[pos]<<16) |
                                  ((uint32_t)table[pos+1]<<8) | table[pos+2];
            const uint32_t count=table[pos+3];
            if ((!sector && count) || (sector && (!count || sector<2 ||
                 (uint64_t(sector)+count)*4096>uint64_t(info.st_size))))
            {
                std::cerr << "Invalid Java region chunk sector " << i
                          << " in " << path << std::endl;
                return false;
            }
        }
        MCRegionSourceStateLocal state;
        state.x=x;
        state.z=z;
        state.size=(uint64_t)info.st_size;
        state.modified=(int64_t)info.st_mtime;
        state.path=path;
        states.push_back(state);
    }
    if (emptyPlaceholders)
        std::cerr << "[CraftMaster] Skipped " << emptyPlaceholders
                  << " zero-byte Java region placeholders in " << regionFolder << std::endl;
    std::sort(states.begin(),states.end(),[](const MCRegionSourceStateLocal& a,
                                              const MCRegionSourceStateLocal& b)
    {
        return a.z==b.z ? a.x<b.x : a.z<b.z;
    });
    for (size_t i=1;i<states.size();++i)
        if (states[i].x==states[i-1].x && states[i].z==states[i-1].z)
        {
            std::cerr << "Duplicate Java region coordinates in " << regionFolder << std::endl;
            return false;
        }
    return allowEmpty || !states.empty();
}

static int MCCountDirtyRegionsLocal(const std::string& mapStateJSONPath,
                                    const std::vector<MCRegionSourceStateLocal>& current)
{
    std::map<std::string, std::pair<uint64_t, int64_t> > previous;
    std::ifstream input(mapStateJSONPath.c_str(), std::ios::binary);
    if (input)
    {
        std::ostringstream buffer;
        buffer << input.rdbuf();
        rapidjson::Document document;
        document.Parse(buffer.str().c_str());
        if (!document.HasParseError() && document.IsObject() &&
            document.HasMember("regions") && document["regions"].IsArray())
        {
            const rapidjson::Value& regions = document["regions"];
            for (rapidjson::SizeType i = 0; i < regions.Size(); ++i)
            {
                const rapidjson::Value& item = regions[i];
                if (!item.IsObject() || !item.HasMember("x") || !item["x"].IsInt() ||
                    !item.HasMember("z") || !item["z"].IsInt() ||
                    !item.HasMember("size") || !item["size"].IsUint64() ||
                    !item.HasMember("modified") || !item["modified"].IsInt64())
                    continue;
                previous[MCRegionKeyLocal(item["x"].GetInt(), item["z"].GetInt())] =
                    std::make_pair(item["size"].GetUint64(), item["modified"].GetInt64());
            }
        }
    }

    int dirty = 0;
    std::set<std::string> seen;
    for (size_t i = 0; i < current.size(); ++i)
    {
        const std::string key = MCRegionKeyLocal(current[i].x, current[i].z);
        seen.insert(key);
        std::map<std::string, std::pair<uint64_t, int64_t> >::const_iterator found = previous.find(key);
        if (found == previous.end() || found->second.first != current[i].size ||
            found->second.second != current[i].modified)
            ++dirty;
    }
    for (std::map<std::string, std::pair<uint64_t, int64_t> >::const_iterator it = previous.begin();
         it != previous.end(); ++it)
    {
        if (seen.find(it->first) == seen.end())
            ++dirty;
    }
    return dirty;
}

static bool MCReadFileBytesLocal(const std::string& path, std::vector<unsigned char>& bytes)
{
    bytes.clear();
    std::ifstream input(path.c_str(), std::ios::binary);
    if (!input)
        return false;
    input.seekg(0, std::ios::end);
    const std::streamoff size = input.tellg();
    input.seekg(0, std::ios::beg);
    if (size < 0)
        return false;
    bytes.resize((size_t)size);
    if (size > 0)
        input.read((char*)&bytes[0], size);
    return input.good() || input.eof();
}

static bool MCWriteBytesAtomicLocal(const std::string& path, const unsigned char* data, size_t size, bool& changed)
{
    changed = true;
    std::vector<unsigned char> oldBytes;
    if (MCReadFileBytesLocal(path, oldBytes) && oldBytes.size() == size &&
        (size == 0 || memcmp(&oldBytes[0], data, size) == 0))
    {
        changed = false;
        return true;
    }

    const std::string tempPath = path + ".tmp";
    {
        std::ofstream output(tempPath.c_str(), std::ios::binary | std::ios::trunc);
        if (!output)
            return false;
        if (size > 0)
            output.write((const char*)data, (std::streamsize)size);
        output.flush();
        if (!output.good())
        {
            output.close();
            remove(tempPath.c_str());
            return false;
        }
    }
#ifdef WIN32
    remove(path.c_str());
#endif
    if (rename(tempPath.c_str(), path.c_str()) != 0)
    {
        remove(tempPath.c_str());
        return false;
    }
    return true;
}

static bool MCWriteTextAtomicLocal(const std::string& path, const std::string& text, bool& changed)
{
    return MCWriteBytesAtomicLocal(path, (const unsigned char*)text.data(), text.size(), changed);
}

static std::vector<MCZoomifyLevelInfo> MCBuildZoomifyLevelsLocal(int width, int height)
{
    std::vector<MCZoomifyLevelInfo> reversed;
    int currentWidth = std::max(1, width);
    int currentHeight = std::max(1, height);
    for (;;)
    {
        MCZoomifyLevelInfo level;
        level.width = currentWidth;
        level.height = currentHeight;
        level.tilesWide = (int)(((int64_t)currentWidth + kMCZoomifyTileSize - 1) / kMCZoomifyTileSize);
        level.tilesHigh = (int)(((int64_t)currentHeight + kMCZoomifyTileSize - 1) / kMCZoomifyTileSize);
        level.firstGlobalTile = 0;
        reversed.push_back(level);
        if (currentWidth <= kMCZoomifyTileSize && currentHeight <= kMCZoomifyTileSize)
            break;
        currentWidth = std::max(1, (currentWidth + 1) / 2);
        currentHeight = std::max(1, (currentHeight + 1) / 2);
    }

    std::reverse(reversed.begin(), reversed.end());
    int64_t firstTile = 0;
    for (size_t i = 0; i < reversed.size(); ++i)
    {
        const int64_t tileCount = (int64_t)reversed[i].tilesWide * reversed[i].tilesHigh;
        if (firstTile + tileCount > INT32_MAX)
            return std::vector<MCZoomifyLevelInfo>();
        reversed[i].firstGlobalTile = (int)firstTile;
        firstTile += tileCount;
    }
    return reversed;
}

static std::string MCTilePathLocal(const std::string& root,
                                   const std::vector<MCZoomifyLevelInfo>& levels,
                                   int level, int x, int y)
{
    const MCZoomifyLevelInfo& info = levels[(size_t)level];
    const int globalTile = info.firstGlobalTile + y * info.tilesWide + x;
    const int tileGroup = globalTile / 256;
    std::ostringstream name;
    name << level << "-" << x << "-" << y << ".png";
    return MCPathJoinLocal(MCPathJoinLocal(root, std::string("TileGroup") + std::to_string(tileGroup)), name.str());
}

static void MCWriteBE32Local(std::ostream& output, uint32_t value)
{
    unsigned char bytes[4] = {
        (unsigned char)((value >> 24) & 0xff),
        (unsigned char)((value >> 16) & 0xff),
        (unsigned char)((value >> 8) & 0xff),
        (unsigned char)(value & 0xff)
    };
    output.write((const char*)bytes, 4);
}

static void MCWriteBE64Local(std::ostream& output, uint64_t value)
{
    unsigned char bytes[8] = {
        (unsigned char)((value >> 56) & 0xff),
        (unsigned char)((value >> 48) & 0xff),
        (unsigned char)((value >> 40) & 0xff),
        (unsigned char)((value >> 32) & 0xff),
        (unsigned char)((value >> 24) & 0xff),
        (unsigned char)((value >> 16) & 0xff),
        (unsigned char)((value >> 8) & 0xff),
        (unsigned char)(value & 0xff)
    };
    output.write((const char*)bytes, 8);
}

static uint32_t MCReadBE32Local(const unsigned char* bytes)
{
    return ((uint32_t)bytes[0] << 24) |
           ((uint32_t)bytes[1] << 16) |
           ((uint32_t)bytes[2] << 8) |
           (uint32_t)bytes[3];
}

static uint64_t MCReadBE64Local(const unsigned char* bytes)
{
    uint64_t value = 0;
    for (int i = 0; i < 8; ++i)
        value = (value << 8) | (uint64_t)bytes[i];
    return value;
}

static bool MCValidatePFFLocal(const std::string& pffPath,
                               int width,
                               int height,
                               int totalTiles)
{
    std::ifstream input(pffPath.c_str(), std::ios::binary);
    if (!input)
        return false;
    input.seekg(0, std::ios::end);
    const std::streamoff fileSize = input.tellg();
    if (fileSize < (std::streamoff)(kMCZoomifyPFFHeaderSize + (size_t)totalTiles * 8))
        return false;
    input.seekg(0, std::ios::beg);
    std::vector<unsigned char> header(kMCZoomifyPFFHeaderSize);
    input.read((char*)&header[0], (std::streamsize)header.size());
    if (input.gcount() != (std::streamsize)header.size())
        return false;
    if (MCReadBE32Local(&header[4]) != kMCZoomifyPFFVersion ||
        MCReadBE32Local(&header[108]) != (uint32_t)kMCZoomifyTileSize ||
        MCReadBE32Local(&header[124]) != (uint32_t)totalTiles ||
        MCReadBE32Local(&header[1052]) != (uint32_t)width ||
        MCReadBE32Local(&header[1056]) != (uint32_t)height)
        return false;

    input.seekg((std::streamoff)kMCZoomifyPFFHeaderSize + (std::streamoff)(totalTiles - 1) * 8,
                std::ios::beg);
    unsigned char finalOffsetBytes[8];
    input.read((char*)finalOffsetBytes, 8);
    if (input.gcount() != 8)
        return false;
    return MCReadBE64Local(finalOffsetBytes) == (uint64_t)fileSize;
}

static bool MCBuildZoomifyAndPFFLocal(const MCImageBuffer& worldImage,
                                      const std::string& zoomifyRoot,
                                      const std::string& pffPath,
                                      const std::string& mapStateJSONPath,
                                      const std::vector<MCRegionSourceStateLocal>& regionStates,
                                      int dirtyRegionCount,
                                      const std::string& statePath)
{
    if (!worldImage.pixels || worldImage.imageSize.h <= 0 || worldImage.imageSize.v <= 0 ||
        worldImage.channels < 3)
        return false;

    const int width = (int)worldImage.imageSize.h;
    const int height = (int)worldImage.imageSize.v;
    const std::vector<MCZoomifyLevelInfo> levels = MCBuildZoomifyLevelsLocal(width, height);
    if (levels.empty())
        return false;

    MCCreateDirectory(zoomifyRoot);
    const int totalTiles = levels.back().firstGlobalTile +
                           levels.back().tilesWide * levels.back().tilesHigh;
    for (int tileGroup = 0; tileGroup <= (totalTiles - 1) / 256; ++tileGroup)
        MCCreateDirectory(MCPathJoinLocal(zoomifyRoot, std::string("TileGroup") + std::to_string(tileGroup)));

    int changedTiles = 0;
    for (size_t levelIndex = 0; levelIndex < levels.size(); ++levelIndex)
    {
        const MCZoomifyLevelInfo& level = levels[levelIndex];
        for (int y = 0; y < level.tilesHigh; ++y)
        {
            for (int x = 0; x < level.tilesWide; ++x)
            {
                const int left = x * kMCZoomifyTileSize;
                const int top = y * kMCZoomifyTileSize;
                const int tileWidth = std::min(kMCZoomifyTileSize, level.width - left);
                const int tileHeight = std::min(kMCZoomifyTileSize, level.height - top);

                // The existing scale routines already crop through sourceRect.
                // Map this Zoomify tile directly back to the full-resolution image.
                const long sourceLeft = (long)(((int64_t)left * width) / level.width);
                const long sourceTop = (long)(((int64_t)top * height) / level.height);
                const long sourceRight = std::min((long)width,
                    (long)((((int64_t)(left + tileWidth) * width) + level.width - 1) / level.width));
                const long sourceBottom = std::min((long)height,
                    (long)((((int64_t)(top + tileHeight) * height) + level.height - 1) / level.height));

                MCImageBuffer tile;
                memset((void*)&tile, 0, sizeof(tile));
                tile.imageSize.h = tileWidth;
                tile.imageSize.v = tileHeight;
                tile.channels = worldImage.channels;
                tile.bitsPerPixel = worldImage.bitsPerPixel;
                tile.rowBytes = tileWidth * tile.channels;
                const size_t tileByteCount = (size_t)tile.rowBytes * (size_t)tileHeight;
                tile.pixels = new (std::nothrow) unsigned char[tileByteCount];
                if (!tile.pixels)
                {
                    MCLog("Zoomify tile allocation failed.", statePath);
                    return false;
                }
                memset(tile.pixels, 0, tileByteCount);

                MCImageBuffer mutableWorldImage = worldImage;
                MCRect sourceRect;
                sourceRect.left = sourceLeft;
                sourceRect.top = sourceTop;
                sourceRect.right = sourceRight;
                sourceRect.bottom = sourceBottom;

                MCRect destinationRect;
                destinationRect.left = 0;
                destinationRect.top = 0;
                destinationRect.right = tileWidth;
                destinationRect.bottom = tileHeight;
                const long scaleResult = worldImage.channels == 2
                    ? MCScaleImageBilinear16(&mutableWorldImage, &sourceRect, &tile, &destinationRect, false)
                    : MCScaleImageBilinear(&mutableWorldImage, &sourceRect, &tile, &destinationRect, false);

                const std::string tilePath = MCTilePathLocal(zoomifyRoot, levels, (int)levelIndex, x, y);
                const long writeResult = scaleResult == 0
                    ? WritePNG(const_cast<char*>(tilePath.c_str()), tile)
                    : 1;
                delete [] tile.pixels;

                if (scaleResult != 0)
                {
                    MCLog("Zoomify tile crop/scale failed.", statePath);
                    return false;
                }
                if (writeResult != 0)
                {
                    MCLog(std::string("Zoomify tile write failed: ") + tilePath, statePath);
                    return false;
                }
                ++changedTiles;
            }
        }
    }

    std::ostringstream properties;
    properties << "<IMAGE_PROPERTIES WIDTH=\"" << width
               << "\" HEIGHT=\"" << height
               << "\" NUMTILES=\"" << totalTiles
               << "\" NUMIMAGES=\"1\" VERSION=\"1.8\" TILESIZE=\""
               << kMCZoomifyTileSize << "\" />";
    bool propertiesChanged = false;
    if (!MCWriteTextAtomicLocal(MCPathJoinLocal(zoomifyRoot, "ImageProperties.xml"),
                                properties.str(), propertiesChanged))
        return false;

    std::vector<std::string> pffTilePaths;
    for (int levelIndex = (int)levels.size() - 1; levelIndex >= 0; --levelIndex)
    {
        const MCZoomifyLevelInfo& level = levels[(size_t)levelIndex];
        for (int y = 0; y < level.tilesHigh; ++y)
            for (int x = 0; x < level.tilesWide; ++x)
                pffTilePaths.push_back(MCTilePathLocal(zoomifyRoot, levels, levelIndex, x, y));
    }
    if ((int)pffTilePaths.size() != totalTiles)
        return false;

    const bool existingPFFValid = MCValidatePFFLocal(pffPath, width, height, totalTiles);
    bool rebuildPFF = changedTiles > 0 || propertiesChanged || !existingPFFValid;
    if (!rebuildPFF)
    {
        MCLog("Zoomify cache unchanged; existing validated PFF retained.", statePath);
        std::ostringstream stateJSON;
        stateJSON << "{\n"
                  << "  \"format\": \"cinterforge.minecraft.map-cache\",\n"
                  << "  \"version\": 1,\n"
                  << "  \"renderer_signature\": \"craftmaster-zoomify-v1-png-512\",\n"
                  << "  \"image_width\": " << width << ",\n"
                  << "  \"image_height\": " << height << ",\n"
                  << "  \"tile_size\": " << kMCZoomifyTileSize << ",\n"
                  << "  \"level_count\": " << levels.size() << ",\n"
                  << "  \"tile_count\": " << totalTiles << ",\n"
                  << "  \"dirty_tile_count\": 0,\n"
                  << "  \"dirty_region_count\": " << dirtyRegionCount << ",\n"
                  << "  \"pff_valid\": true,\n"
                  << "  \"regions\": [\n";
        for (size_t regionIndex = 0; regionIndex < regionStates.size(); ++regionIndex)
        {
            const MCRegionSourceStateLocal& region = regionStates[regionIndex];
            stateJSON << "    {\"x\":" << region.x << ",\"z\":" << region.z
                      << ",\"size\":" << region.size << ",\"modified\":" << region.modified << "}";
            if (regionIndex + 1 < regionStates.size()) stateJSON << ",";
            stateJSON << "\n";
        }
        stateJSON << "  ]\n}\n";
        bool stateChanged = false;
        return MCWriteTextAtomicLocal(mapStateJSONPath, stateJSON.str(), stateChanged);
    }

    std::vector<uint64_t> endOffsets;
    endOffsets.reserve(pffTilePaths.size());
    uint64_t currentOffset = (uint64_t)kMCZoomifyPFFHeaderSize + (uint64_t)totalTiles * 8ULL;
    std::vector<uint64_t> tileSizes;
    tileSizes.reserve(pffTilePaths.size());
    for (size_t i = 0; i < pffTilePaths.size(); ++i)
    {
        std::ifstream tile(pffTilePaths[i].c_str(), std::ios::binary);
        if (!tile)
            return false;
        tile.seekg(0, std::ios::end);
        const std::streamoff tileSize = tile.tellg();
        if (tileSize <= 0)
            return false;
        tileSizes.push_back((uint64_t)tileSize);
        currentOffset += (uint64_t)tileSize;
        endOffsets.push_back(currentOffset);
    }

    const std::string tempPFFPath = pffPath + ".tmp";
    {
        std::ofstream output(tempPFFPath.c_str(), std::ios::binary | std::ios::trunc);
        if (!output)
            return false;
        const unsigned char zeros[1064] = {0};
        output.write((const char*)zeros, sizeof(zeros));
        output.seekp(4, std::ios::beg);
        MCWriteBE32Local(output, kMCZoomifyPFFVersion);
        output.seekp(108, std::ios::beg);
        MCWriteBE32Local(output, kMCZoomifyTileSize);
        output.seekp(116, std::ios::beg);
        MCWriteBE32Local(output, kMCZoomifyPFFHeaderPayloadSize);
        output.seekp(124, std::ios::beg);
        MCWriteBE32Local(output, (uint32_t)totalTiles);
        output.seekp(1052, std::ios::beg);
        MCWriteBE32Local(output, (uint32_t)width);
        MCWriteBE32Local(output, (uint32_t)height);
        output.seekp((std::streamoff)kMCZoomifyPFFHeaderSize, std::ios::beg);
        for (size_t i = 0; i < endOffsets.size(); ++i)
            MCWriteBE64Local(output, endOffsets[i]);

        std::vector<char> copyBuffer(1024 * 1024);
        for (size_t i = 0; i < pffTilePaths.size(); ++i)
        {
            std::ifstream tile(pffTilePaths[i].c_str(), std::ios::binary);
            if (!tile)
                return false;
            while (tile)
            {
                tile.read(&copyBuffer[0], (std::streamsize)copyBuffer.size());
                const std::streamsize count = tile.gcount();
                if (count > 0)
                    output.write(&copyBuffer[0], count);
            }
        }
        output.flush();
        if (!output.good())
        {
            output.close();
            remove(tempPFFPath.c_str());
            return false;
        }
    }

    std::ifstream validation(tempPFFPath.c_str(), std::ios::binary);
    validation.seekg(0, std::ios::end);
    const uint64_t finalSize = (uint64_t)validation.tellg();
    if (endOffsets.empty() || finalSize != endOffsets.back())
    {
        validation.close();
        remove(tempPFFPath.c_str());
        MCLog("PFF validation failed: final size does not match final tile offset.", statePath);
        return false;
    }
    validation.close();
#ifdef WIN32
    remove(pffPath.c_str());
#endif
    if (rename(tempPFFPath.c_str(), pffPath.c_str()) != 0)
    {
        remove(tempPFFPath.c_str());
        return false;
    }

    if (!MCValidatePFFLocal(pffPath, width, height, totalTiles))
    {
        MCLog("PFF validation failed after atomic publication.", statePath);
        return false;
    }

    std::ostringstream stateJSON;
    stateJSON << "{\n"
              << "  \"format\": \"cinterforge.minecraft.map-cache\",\n"
              << "  \"version\": 1,\n"
              << "  \"renderer_signature\": \"craftmaster-zoomify-v1-png-512\",\n"
              << "  \"image_width\": " << width << ",\n"
              << "  \"image_height\": " << height << ",\n"
              << "  \"tile_size\": " << kMCZoomifyTileSize << ",\n"
              << "  \"level_count\": " << levels.size() << ",\n"
              << "  \"tile_count\": " << totalTiles << ",\n"
              << "  \"dirty_tile_count\": " << changedTiles << ",\n"
              << "  \"dirty_region_count\": " << dirtyRegionCount << ",\n"
              << "  \"pff_valid\": true,\n"
              << "  \"regions\": [\n";
    for (size_t regionIndex = 0; regionIndex < regionStates.size(); ++regionIndex)
    {
        const MCRegionSourceStateLocal& region = regionStates[regionIndex];
        stateJSON << "    {\"x\":" << region.x << ",\"z\":" << region.z
                  << ",\"size\":" << region.size << ",\"modified\":" << region.modified << "}";
        if (regionIndex + 1 < regionStates.size()) stateJSON << ",";
        stateJSON << "\n";
    }
    stateJSON << "  ]\n}\n";
    bool stateChanged = false;
    if (!MCWriteTextAtomicLocal(mapStateJSONPath, stateJSON.str(), stateChanged))
        return false;

    std::ostringstream complete;
    complete << "Zoomify export complete: levels=" << levels.size()
             << " tiles=" << totalTiles
             << " changedTiles=" << changedTiles
             << " pff=" << pffPath;
    MCLog(complete.str(), statePath);
    return true;
}
}


// Streaming map pipeline.  This works from individual Java .mca files and is
// intentionally independent of MCWorld::LoadWorld's resident region collection.
namespace
{
namespace fs = std::filesystem;
// Bump only for changes that invalidate rendered map pixels/format. The
// Bedrock export and POI cache have their own independent signatures.
static constexpr int kMCMapFormatVersion = 4;
using MCTileCoord = std::pair<int, int>;

static uint64_t MCHashFileStream(const std::string& path, bool& ok)
{
    std::ifstream file(path, std::ios::binary);
    ok = (bool)file;
    uint64_t hash = UINT64_C(14695981039346656037);
    char buffer[65536];
    while (file)
    {
        file.read(buffer, sizeof(buffer));
        const std::streamsize n = file.gcount();
        for (std::streamsize i = 0; i < n; ++i)
        {
            hash ^= (unsigned char)buffer[i];
            hash *= UINT64_C(1099511628211);
        }
    }
    ok = ok && file.eof() && !file.bad();
    return hash;
}

static std::string MCHexStream(uint64_t value)
{
    char buf[24];
    snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)value);
    return buf;
}

static std::string MCStreamAssetSignature()
{
    // Assets are semantic inputs, not just build dependencies.  A change must
    // invalidate cached pixels even if none of the .mca files changed.
    const char* data = std::getenv("CINTER_CRAFTMASTER_DATA_DIR");
    std::string signature = "craftmaster-map-format-" + std::to_string(kMCMapFormatVersion);
    for (const char* name : {"Resources.json", "ResourcesNew.json", "Contours.json"})
    {
        const std::string file = MCPathJoinLocal(data ? data : "", name);
        bool valid = false;
        const uint64_t hash = MCHashFileStream(file, valid);
        signature += std::string(":") + name + ":" + (valid ? MCHexStream(hash) : "absent");
    }
    return signature;
}

// The map's tile receipts and the exported Bedrock database have different
// validity lifetimes. The Bedrock manifest is committed only after the entire
// archive is verified and promoted; it is never updated per-region mid-run.
using MCBedrockRegionKey = std::tuple<int,int,int>; // dimension, region X, region Z
struct MCBedrockSnapshotLocal
{
    std::string signature, sourceID, levelHash, archiveHash;
    std::map<MCBedrockRegionKey,std::string> regions;
};

static std::string MCStreamHashText(const std::string& value)
{
    uint64_t hash=UINT64_C(14695981039346656037);
    for (unsigned char ch : value) { hash ^= ch; hash *= UINT64_C(1099511628211); }
    return MCHexStream(hash);
}

// A local metadata receipt is only a shortcut to the already-computed content
// hash. Use nanosecond modification AND change timestamps, device and inode;
// copying/installing a world or editing with a restored mtime misses this cache.
// Windows uses content hashes because the portable stat lacks reliable change time.
static std::string MCStreamFileIdentity(const std::string& path)
{
#if defined(_WIN32)
    (void)path;
    return {};
#else
    struct stat st;
    if (stat(path.c_str(),&st)!=0 || !S_ISREG(st.st_mode)) return {};
#if defined(__APPLE__)
    const auto m = st.st_mtimespec, c = st.st_ctimespec;
#else
    const auto m = st.st_mtim, c = st.st_ctim;
#endif
    std::ostringstream out;
    out << st.st_dev << ':' << st.st_ino << ':' << st.st_size << ':'
        << m.tv_sec << ':' << m.tv_nsec << ':' << c.tv_sec << ':' << c.tv_nsec;
    return out.str();
#endif
}

static bool MCStreamRegionContentHash(const std::string& path,const fs::path& receipt,
                                      std::string& hash, bool& reused)
{
    reused=false;
    const std::string identity=MCStreamFileIdentity(path);
    if (!identity.empty())
    {
        std::ifstream in(receipt,std::ios::binary);
        std::string token, previous, extra;
        if (std::getline(in,token) && std::getline(in,previous) && !std::getline(in,extra) &&
            token==identity && previous.size()==16 &&
            previous.find_first_not_of("0123456789abcdef")==std::string::npos)
        {
            hash=previous;
            reused=true;
            return MCStreamFileIdentity(path)==identity;
        }
    }
    bool valid=false;
    hash=MCHexStream(MCHashFileStream(path,valid));
    if (!valid || (!identity.empty() && MCStreamFileIdentity(path)!=identity)) return false;
    if (!identity.empty())
    {
        bool changed=false;
        if (!MCWriteTextAtomicLocal(receipt.string(),identity+"\n"+hash+"\n",changed)) return false;
    }
    return true;
}

static bool MCStreamCurrentBedrockSnapshot(MCBedrockSnapshotLocal& state)
{
    const char* path=std::getenv("CINTER_CRAFTMASTER_JAVA_WORLD");
    const char* data=std::getenv("CINTER_CRAFTMASTER_DATA_DIR");
    if (!path || !data) return false;
    std::error_code ec;
    const fs::path source=fs::weakly_canonical(path,ec);
    if (ec) return false;
    bool valid=false;
    state.sourceID=MCStreamHashText(source.filename().generic_string());
    state.levelHash=MCHexStream(MCHashFileStream((source/"level.dat").string(),valid));
    if (!valid) return false;
    state.signature="craftmaster-bedrock-incremental-v12";
    for (const char* file : {"Resources.json","ResourcesNew.json",
                             "AuxValueToBlockStateMap.md","IntrinsicBlockStatesList.md",
                             "BlockStateAndTraitListings.md"})
    {
        bool found=false;
        const uint64_t hash=MCHashFileStream((fs::path(data)/file).string(),found);
        state.signature+=std::string(":")+file+":"+(found?MCHexStream(hash):"absent");
    }
    state.signature=MCStreamHashText(state.signature);
    state.regions.clear();
    const fs::path receipts=source/"CinterForge"/"Maps"/source.filename()/"Working"/"SourceFingerprints";
    fs::create_directories(receipts,ec);
    if (ec) return false;
    size_t reused=0, hashed=0;
    for (int dim : {kDimensionOverworld,kDimensionNether,kDimensionEnd})
    {
        std::string folder;
        GetJavaMapRegionPath(source.filename().string(),dim,folder);
        ec.clear();
        const bool exists=fs::exists(folder,ec);
        if (ec) return false;
        if (!exists) continue;
        std::vector<MCRegionSourceStateLocal> regions;
        if (!MCCollectRegionSourceStatesLocal(source.filename().string(),dim,regions,true)) return false;
        for (const auto& region : regions)
        {
            std::string hash;
            bool cached=false;
            const fs::path receipt=receipts/(std::to_string(dim)+"."+std::to_string(region.x)+"."+std::to_string(region.z)+".txt");
            if (!MCStreamRegionContentHash(region.path,receipt,hash,cached)) return false;
            if (cached) ++reused; else ++hashed;
            const fs::path terrain(region.path);
            const fs::path entity=terrain.parent_path().parent_path()/"entities"/terrain.filename();
            std::string entityHash="none";
            ec.clear();
            if (fs::exists(entity,ec)) {
                const auto length=fs::file_size(entity,ec);
                if (ec || (length && length<8192)) return false;
                if (length) {
                    bool entityCached=false;
                    if (!MCStreamRegionContentHash(entity.string(),receipt.string()+".entity",entityHash,entityCached)) return false;
                    if (entityCached) ++reused; else ++hashed;
                }
            }
            if (ec) return false;
            if (!state.regions.emplace(MCBedrockRegionKey(dim,region.x,region.z),hash+":"+entityHash).second)
                return false;
        }
    }
    MCLog("SOURCE fingerprints: metadata_reused="+std::to_string(reused)+" content_hashed="+std::to_string(hashed));
    return !state.regions.empty();
}

static bool MCStreamReadBedrockSnapshot(const fs::path& file,MCBedrockSnapshotLocal& state)
{
    std::ifstream in(file,std::ios::binary);
    std::string line;
    if (!std::getline(in,line) || line!="CraftMasterBedrock/1") return false;
    auto readField=[&](const char* label,std::string& field)->bool
    {
        if (!std::getline(in,line)) return false;
        const std::string prefix=std::string(label)+" ";
        if (line.compare(0,prefix.size(),prefix)!=0) return false;
        field=line.substr(prefix.size());
        return !field.empty();
    };
    if (!readField("signature",state.signature) ||
        !readField("source",state.sourceID) ||
        !readField("level",state.levelHash) ||
        !readField("archive",state.archiveHash)) return false;
    state.regions.clear();
    while (std::getline(in,line))
    {
        int dim=0, x=0, z=0;
        std::string hash,tag,extra;
        std::istringstream field(line);
        if (!(field>>tag>>dim>>x>>z>>hash) || tag!="region" ||
            (field>>extra) || dim<kDimensionOverworld || dim>kDimensionEnd ||
            !state.regions.emplace(MCBedrockRegionKey(dim,x,z),hash).second)
            return false;
    }
    return in.eof() && !state.regions.empty();
}

static bool MCStreamWriteBedrockSnapshot(const fs::path& file,
                                         const MCBedrockSnapshotLocal& state)
{
    std::ostringstream out;
    out << "CraftMasterBedrock/1\n"
        << "signature " << state.signature << "\n"
        << "source " << state.sourceID << "\n"
        << "level " << state.levelHash << "\n"
        << "archive " << state.archiveHash << "\n";
    for (const auto& entry : state.regions)
        out << "region " << std::get<0>(entry.first) << ' '
            << std::get<1>(entry.first) << ' '
            << std::get<2>(entry.first) << ' ' << entry.second << "\n";
    std::error_code ec;
    fs::create_directories(file.parent_path(),ec);
    if (ec) return false;
    bool changed=false;
    return MCWriteTextAtomicLocal(file.string(),out.str(),changed);
}

static bool MCStreamArchiveMatches(const std::string& path,const std::string& expected)
{
    if (expected.empty()) return false;
    static std::string lastPath,lastIdentity,lastHash;
    const std::string identity=MCStreamFileIdentity(path);
    if (!identity.empty() && path==lastPath && identity==lastIdentity)
        return lastHash==expected;
    bool valid=false;
    const uint64_t hash=MCHashFileStream(path,valid);
    if (!valid || (!identity.empty() && identity!=MCStreamFileIdentity(path))) return false;
    lastPath=path; lastIdentity=identity; lastHash=MCHexStream(hash);
    return lastHash==expected;
}

static bool MCStreamImageHeaderValid(const std::string& path, int width, int height)
{
    std::ifstream in(path, std::ios::binary);
    unsigned char header[24];
    if (!in.read((char*)header, sizeof(header))) return false;
    const unsigned char magic[8] = {137,80,78,71,13,10,26,10};
    if (memcmp(header, magic, 8) != 0) return false;
    return (int)MCReadBE32Local(header + 16) == width &&
           (int)MCReadBE32Local(header + 20) == height;
}

static bool MCStreamPNGAtomic(const std::string& path, MCImageBuffer& image)
{
    if (!image.pixels || image.channels < 1 || image.channels > 4 ||
        image.imageSize.h <= 0 || image.imageSize.v <= 0)
        return false;
    const std::string pending = path + ".part";
    if (WritePNG(const_cast<char*>(pending.c_str()), image) != 0)
    {
        remove(pending.c_str());
        return false;
    }
#ifdef WIN32
    remove(path.c_str());
#endif
    if (rename(pending.c_str(), path.c_str()) != 0)
    {
        remove(pending.c_str());
        return false;
    }
    return true;
}

static void MCStreamImageFree(MCImageBuffer& image)
{
    // ReadPNG returns a malloc-owned pixel buffer, not a new[] allocation.
    std::free(image.pixels);
    memset(&image, 0, sizeof(image));
}

static bool MCStreamImageLoad(const std::string& path, MCImageBuffer& image)
{
    memset(&image, 0, sizeof(image));
    FILE* file = fopen(path.c_str(), "rb");
    if (!file) return false;
    long width = 0, height = 0, channels = 0;
    // Legacy ReadPNG takes ownership of FILE* and closes it on every path.
    // Closing it again here caused a reproducible double-free after rendering.
    ReadPNG(file, &image.pixels, width, height, channels);
    if (!image.pixels || width <= 0 || height <= 0 || channels < 1 || channels > 4)
    {
        MCStreamImageFree(image);
        return false;
    }
    image.imageSize.h = width;
    image.imageSize.v = height;
    image.channels = (int)channels;
    image.rowBytes = width * channels;
    image.bitsPerPixel = 8;
    return true;
}

static bool MCStreamPackPFF(const std::string& root, const std::string& outputPath,
                            const std::vector<MCZoomifyLevelInfo>& levels, bool changed,
                            const std::string& logPath)
{
    const int width = levels.back().width, height = levels.back().height;
    const int count = levels.back().firstGlobalTile +
                      levels.back().tilesWide * levels.back().tilesHigh;
    if (!changed && MCValidatePFFLocal(outputPath, width, height, count))
    {
        MCLog("Streaming PFF: unchanged, keeping validated artifact.", logPath);
        return true;
    }
    // Preserve the original Zoomify PFF v106 header/index and reversed level
    // tile ordering.  Tile byte streams are copied in bounded 1 MiB blocks.
    std::vector<std::string> paths;
    std::vector<uint64_t> ends;
    uint64_t end = kMCZoomifyPFFHeaderSize + (uint64_t)count * 8;
    for (int l = (int)levels.size()-1; l >= 0; --l)
        for (int y = 0; y < levels[(size_t)l].tilesHigh; ++y)
            for (int x = 0; x < levels[(size_t)l].tilesWide; ++x)
            {
                const std::string tile = MCTilePathLocal(root, levels, l, x, y);
                std::error_code ec;
                const uintmax_t size = fs::file_size(tile, ec);
                if (ec || !size) { MCLog("PFF missing tile: " + tile, logPath); return false; }
                paths.push_back(tile);
                end += (uint64_t)size;
                ends.push_back(end);
            }
    if ((int)paths.size() != count) return false;
    const std::string pending = outputPath + ".tmp";
    {
        std::ofstream out(pending, std::ios::binary | std::ios::trunc);
        if (!out) return false;
        const unsigned char empty[kMCZoomifyPFFHeaderSize] = {0};
        out.write((const char*)empty, sizeof(empty));
        out.seekp(4); MCWriteBE32Local(out, kMCZoomifyPFFVersion);
        out.seekp(108); MCWriteBE32Local(out, kMCZoomifyTileSize);
        out.seekp(116); MCWriteBE32Local(out, kMCZoomifyPFFHeaderPayloadSize);
        out.seekp(124); MCWriteBE32Local(out, (uint32_t)count);
        out.seekp(1052); MCWriteBE32Local(out, (uint32_t)width);
        out.seekp(1056); MCWriteBE32Local(out, (uint32_t)height);
        out.seekp((std::streamoff)kMCZoomifyPFFHeaderSize);
        for (uint64_t e : ends) MCWriteBE64Local(out, e);
        std::vector<char> buf(1024 * 1024);
        for (const std::string& tilePath : paths)
        {
            std::ifstream in(tilePath, std::ios::binary);
            if (!in) { out.close(); remove(pending.c_str()); return false; }
            while (in)
            {
                in.read(buf.data(), (std::streamsize)buf.size());
                const std::streamsize n = in.gcount();
                if (n > 0) out.write(buf.data(), n);
            }
        }
        out.flush();
        if (!out.good()) { out.close(); remove(pending.c_str()); return false; }
    }
    // Check the pending artifact before promotion; a failed run cannot damage
    // the last valid packed PFF.
    if (!MCValidatePFFLocal(pending, width, height, count))
    {
        remove(pending.c_str());
        return false;
    }
#ifdef WIN32
    remove(outputPath.c_str());
#endif
    if (rename(pending.c_str(), outputPath.c_str()) != 0)
    {
        remove(pending.c_str());
        return false;
    }
    return true;
}

// A fixed-capacity child-tile cache: image memory does not scale with the
// number of tile columns, tile rows or pyramid levels.
struct MCStreamTileCache
{
    struct Slot { MCTileCoord coord; MCImageBuffer image; uint64_t touch; };
    std::vector<Slot> slots;
    uint64_t clock = 0;
    const std::string& root;
    const std::vector<MCZoomifyLevelInfo>& levels;
    int level;
    bool failed = false;
    MCStreamTileCache(const std::string& r, const std::vector<MCZoomifyLevelInfo>& l, int n)
        : root(r), levels(l), level(n) {}
    ~MCStreamTileCache() { for (Slot& s : slots) MCStreamImageFree(s.image); }
    const MCImageBuffer* get(int tx, int ty)
    {
        if (tx < 0 || ty < 0 || tx >= levels[(size_t)level].tilesWide ||
            ty >= levels[(size_t)level].tilesHigh) return nullptr;
        const MCTileCoord key(tx,ty);
        for (Slot& slot : slots)
            if (slot.coord == key) { slot.touch = ++clock; return &slot.image; }
        const std::string path = MCTilePathLocal(root, levels, level, tx, ty);
        MCImageBuffer image;
        if (!MCStreamImageLoad(path, image)) { failed = true; return nullptr; }
        if (slots.size() == 12)
        {
            auto oldest = std::min_element(slots.begin(), slots.end(), [](const Slot& a, const Slot& b)
            { return a.touch < b.touch; });
            MCStreamImageFree(oldest->image);
            *oldest = Slot{key, image, ++clock};
            return &oldest->image;
        }
        slots.push_back(Slot{key, image, ++clock});
        return &slots.back().image;
    }
    bool sample(int64_t sx, int64_t sy, unsigned char* pixel)
    {
        pixel[0] = pixel[1] = pixel[2] = pixel[3] = 0;
        if (sx < 0 || sy < 0 || sx >= levels[(size_t)level].width ||
            sy >= levels[(size_t)level].height) return true;
        const MCImageBuffer* tile = get((int)(sx / 512), (int)(sy / 512));
        if (!tile) return false;
        const int localX = (int)(sx % 512), localY = (int)(sy % 512);
        if (localX >= tile->imageSize.h || localY >= tile->imageSize.v) { failed = true; return false; }
        const unsigned char* p = tile->pixels + localY*tile->rowBytes + localX*tile->channels;
        for (int c = 0; c < tile->channels; ++c) pixel[c] = p[c];
        if (tile->channels == 3) pixel[3] = 255;
        return true;
    }
};

static bool MCStreamRenderParent(const std::string& root,
                                 const std::vector<MCZoomifyLevelInfo>& levels,
                                 int parentLevel, int tx, int ty,
                                 MCStreamTileCache& cache)
{
    const MCZoomifyLevelInfo& info = levels[(size_t)parentLevel];
    const int width = std::min(512, info.width - tx * 512);
    const int height = std::min(512, info.height - ty * 512);
    if (width <= 0 || height <= 0) return false;
    std::vector<unsigned char> pixels((size_t)width * height * 4, 0);
    const int weight[5] = {1,4,6,4,1};
    for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x)
        {
            const int64_t sx = ((int64_t)tx * 512 + x) * 2;
            const int64_t sy = ((int64_t)ty * 512 + y) * 2;
            uint64_t sum[4] = {0,0,0,0};
            // Separable 5x5 Gaussian; pre-multiplied alpha avoids dark fringes.
            for (int dy = -2; dy <= 2; ++dy)
                for (int dx = -2; dx <= 2; ++dx)
                {
                    unsigned char p[4];
                    if (!cache.sample(sx + dx, sy + dy, p)) return false;
                    const int w = weight[dx+2] * weight[dy+2];
                    sum[3] += (uint64_t)p[3] * w;
                    for (int c = 0; c < 3; ++c)
                        sum[c] += (uint64_t)p[c] * p[3] * w;
                }
            unsigned char* out = pixels.data() + ((size_t)y * width + x) * 4;
            out[3] = (unsigned char)((sum[3] + 128) / 256);
            for (int c = 0; c < 3; ++c)
                out[c] = sum[3] ? (unsigned char)std::min<uint64_t>(255, (sum[c] + sum[3]/2) / sum[3]) : 0;
        }
    MCImageBuffer output;
    memset(&output, 0, sizeof(output));
    output.imageSize.h = width;
    output.imageSize.v = height;
    output.channels = 4;
    output.rowBytes = width * 4;
    output.bitsPerPixel = 8;
    output.pixels = pixels.data();
    return MCStreamPNGAtomic(MCTilePathLocal(root, levels, parentLevel, tx, ty), output);
}

static bool MCStreamPyramid(const std::string& root,
                            const std::vector<MCZoomifyLevelInfo>& levels,
                            std::set<MCTileCoord> dirtyBase, bool& changed,
                            const std::string& logPath)
{
    for (int l = (int)levels.size() - 2; l >= 0; --l)
    {
        std::set<MCTileCoord> dirtyParents;
        const MCZoomifyLevelInfo& parent = levels[(size_t)l];
        for (const MCTileCoord& changedChild : dirtyBase)
            for (int dy = -1; dy <= 1; ++dy)
                for (int dx = -1; dx <= 1; ++dx)
                {
                    const int cx = changedChild.first + dx, cy = changedChild.second + dy;
                    if (cx < 0 || cy < 0) continue;
                    const int px = cx / 2, py = cy / 2;
                    if (px < parent.tilesWide && py < parent.tilesHigh)
                        dirtyParents.insert(MCTileCoord(px, py));
                }
        for (int y = 0; y < parent.tilesHigh; ++y)
            for (int x = 0; x < parent.tilesWide; ++x)
                if (!MCStreamImageHeaderValid(MCTilePathLocal(root, levels, l, x, y),
                      std::min(512, parent.width - x * 512), std::min(512, parent.height - y * 512)))
                    dirtyParents.insert(MCTileCoord(x,y));
        MCStreamTileCache cache(root, levels, l+1);
        for (const MCTileCoord& tile : dirtyParents)
            if (!MCStreamRenderParent(root, levels, l, tile.first, tile.second, cache))
            {
                MCLog("Gaussian pyramid generation failed at level " + std::to_string(l), logPath);
                return false;
            }
        changed = changed || !dirtyParents.empty();
        MCLog("Gaussian pyramid level=" + std::to_string(l) +
              " dirty=" + std::to_string(dirtyParents.size()) +
              " total=" + std::to_string(parent.tilesWide * parent.tilesHigh), logPath);
        dirtyBase.swap(dirtyParents);
    }
    return true;
}

static std::string MCStreamRegionReceipt(const std::string& cache,
                                          const MCRegionSourceStateLocal& region)
{
    return MCPathJoinLocal(MCPathJoinLocal(cache,"RegionState"),
                           "r." + std::to_string(region.x) + "." + std::to_string(region.z) + ".txt");
}

static bool MCStreamReadText(const std::string& path, std::string& text)
{
    std::ifstream in(path, std::ios::binary);
    if (!in) return false;
    std::ostringstream buf; buf << in.rdbuf();
    text = buf.str();
    return in.good() || in.eof();
}

static bool MCStreamBlankTile(const std::string& path, int width, int height)
{
    std::vector<unsigned char> pixels((size_t)width * height * 4, 0);
    MCImageBuffer tile{};
    tile.imageSize.h = width;
    tile.imageSize.v = height;
    tile.channels = 4;
    tile.bitsPerPixel = 8;
    tile.rowBytes = width * 4;
    tile.pixels = pixels.data();
    return MCStreamPNGAtomic(path, tile);
}

static bool MCStreamWriteProperties(const std::string& root,
                                    const std::vector<MCZoomifyLevelInfo>& levels,
                                    bool& changed);

// Unrendered and absent terrain are both transparent. PendingBase and the
// versioned source receipts distinguish placeholders from completed tiles.
static bool MCStreamTransparentPlaceholder(const std::string& path, int width, int height,
                                     std::map<MCTileCoord, std::vector<unsigned char>>& samples)
{
    const MCTileCoord dimensions(width,height);
    const auto sample = samples.find(dimensions);
    if (sample != samples.end())
    {
        bool changed=false;
        return MCWriteBytesAtomicLocal(path,sample->second.data(),sample->second.size(),changed);
    }
    std::vector<unsigned char> pixels((size_t)width*height*4,0);
    MCImageBuffer image{};
    image.imageSize.h=width;
    image.imageSize.v=height;
    image.channels=4;
    image.bitsPerPixel=8;
    image.rowBytes=width*4;
    image.pixels=pixels.data();
    if (!MCStreamPNGAtomic(path,image)) return false;
    return MCReadFileBytesLocal(path,samples[dimensions]);
}

// Live maps use the same minified viewer as completed PFF maps, but load the
// unpacked ZFY tiles directly. The page stays under Maps, never Worlds.
static bool MCStreamPrepareLiveViewer(const std::string& zoomifyRoot,
                                      const std::string& folder,
                                      const std::vector<MCZoomifyLevelInfo>& levels)
{
    const char* data=std::getenv("CINTER_CRAFTMASTER_DATA_DIR");
    if (!data) return false;
    bool changed=false;
    for (const char* asset : {"zoomify-viewer.min.js", "CinterForgeAtlas.js", "CinterForgeAtlasEditor.js", "TownNames.json"}) {
        std::vector<unsigned char> bytes;
        if (!MCReadFileBytesLocal(MCPathJoinLocal(data,asset),bytes) || bytes.empty() ||
            !MCWriteBytesAtomicLocal(MCPathJoinLocal(folder,asset),bytes.data(),bytes.size(),changed)) return false;
    }
    const std::string name=fs::path(zoomifyRoot).filename().string();
    const char* hex="0123456789ABCDEF";
    std::string urlName;
    for (unsigned char ch : name)
        if ((ch>='a' && ch<='z') || (ch>='A' && ch<='Z') ||
            (ch>='0' && ch<='9') || ch=='-' || ch=='_' || ch=='.' || ch=='~')
            urlName+=(char)ch;
        else { urlName+='%'; urlName+=hex[ch>>4]; urlName+=hex[ch&15]; }
    std::ostringstream html;
    html << "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
         << "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
         << "<title>CraftMaster Live Zoomify Map</title><style>"
         << "html,body{margin:0;height:100%;background:#e8d6a9;color:#47321f;font:14px Georgia,serif}"
         << "main{height:100%;display:flex;flex-direction:column}header{display:flex;align-items:center;"
         << "gap:12px;padding:10px 16px;background:#efe0b9;flex-wrap:wrap}"
         << "button,nav a{color:#523b25;background:#e9d6ac;border:1px solid #b59a6c;border-radius:6px;padding:7px 10px;cursor:pointer;text-decoration:none}nav{display:flex;gap:6px}nav a[aria-current=page]{background:#cbb180}nav span{color:#614a30;padding:7px}"
         << "canvas{display:block;touch-action:none;flex:1;width:100%;min-height:120px}"
         << "#status{padding:8px 14px;color:#614a30}</style></head>"
         << "<body><main><header><strong>CraftMaster — Live Zoomify</strong>"
         << "<nav id=\"dimensions\" aria-label=\"Map dimensions\"></nav>"
         << "<span>Live region progress</span></header>"
         << "<canvas id=\"map\" data-zfy=\"" << urlName
         << "\" data-status=\"LiveMap.status\" data-pois=\"LiveMap%20POIs.json\" data-map-base=\"./\" data-dimensions=\"../LiveMap.json\" aria-label=\"Live Zoomify map\"></canvas>"
         << "<div id=\"status\" role=\"status\">Preparing tiles…</div></main>"
         << "<script src=\"zoomify-viewer.min.js\" defer></script><script src=\"CinterForgeAtlasEditor.js\" defer></script><script src=\"CinterForgeAtlas.js\" defer></script></body></html>";
    if (!MCWriteTextAtomicLocal(MCPathJoinLocal(folder,"Live Map.htm"),html.str(),changed))
        return false;
    return MCStreamWriteProperties(zoomifyRoot,levels,changed);
}

static std::string MCStreamLayerPath(const std::string& root, const std::string& layer,
                                     int regionX, int regionZ)
{
    return MCPathJoinLocal(MCPathJoinLocal(MCPathJoinLocal(root,"Layers"),layer),
                           "r." + std::to_string(regionX) + "." + std::to_string(regionZ) + ".png");
}

static bool MCStreamWriteLayer(const std::string& root, const std::string& layer,
                               int regionX, int regionZ, MCImageBuffer& image)
{
    if (!image.pixels || image.imageSize.h != 512 || image.imageSize.v != 512)
        return false;
    const fs::path folder = fs::path(root)/"Layers"/layer;
    std::error_code ec;
    fs::create_directories(folder, ec);
    return !ec && MCStreamPNGAtomic(MCStreamLayerPath(root,layer,regionX,regionZ),image);
}

// Exact, signed depth samples (little-endian int16, INT16_MIN means no terrain).
static std::string MCStreamDepthYPath(const std::string& root, int x, int z)
{
    return (fs::path(root)/"Layers"/"DepthY"/("r."+std::to_string(x)+"."+std::to_string(z)+".bin")).string();
}
static bool MCStreamWriteDepthY(const std::string& path, const std::vector<int16_t>& depths)
{
    if (depths.size()!=512*512) return false;
    std::error_code ec;
    fs::create_directories(fs::path(path).parent_path(),ec);
    if (ec) return false;
    std::vector<unsigned char> bytes(depths.size()*2);
    for (size_t i=0;i<depths.size();++i) {
        const uint16_t value=static_cast<uint16_t>(depths[i]);
        bytes[2*i]=static_cast<unsigned char>(value & 255);
        bytes[2*i+1]=static_cast<unsigned char>(value >> 8);
    }
    bool changed=false;
    return MCWriteBytesAtomicLocal(path,bytes.data(),bytes.size(),changed);
}

// A bounded preview for depth, block identifiers and both contour layers.
// Categorical block IDs are sampled, never averaged. The separate ZFY color
// pyramid applies the Gaussian filtering to continuous map-color pixels.
static bool MCStreamLayerOverview(const std::string& root, const std::string& layer,
                                   const std::map<MCTileCoord, MCRegionSourceStateLocal>& source,
                                   int minRX, int minRZ, int fullWidth, int fullHeight,
                                   int channels, const std::string& outputPath)
{
    if (channels != 2 && channels != 4) return false;
    const int width = std::min(512,fullWidth);
    const int height = std::min(512,fullHeight);
    std::vector<unsigned char> pixels((size_t)width*height*channels,0);
    // Group the original nearest-neighbour samples by source tile. A scanline
    // traversing more than eight tiles repeatedly evicted and decoded the same
    // PNGs on every row. Tile-major traversal decodes each needed tile once,
    // retaining the exact sample coordinates and bounded image memory.
    struct SampleSpan { int tile, begin, end; };
    auto samples=[](int full, int count, std::vector<int>& offsets) {
        std::vector<SampleSpan> spans;
        offsets.resize(count);
        for (int p=0;p<count;++p) {
            const int64_t sample=std::min<int64_t>(full-1,((int64_t)p*full + full/2)/count);
            const int tile=int(sample/512);
            offsets[p]=int(sample%512);
            if (spans.empty() || spans.back().tile!=tile) spans.push_back({tile,p,p+1});
            else spans.back().end=p+1;
        }
        return spans;
    };
    std::vector<int> xOffsets,yOffsets;
    const auto xs=samples(fullWidth,width,xOffsets), ys=samples(fullHeight,height,yOffsets);
    for (const auto& y:ys) for (const auto& x:xs) {
        const MCTileCoord key(minRX+x.tile,minRZ+y.tile);
        if (source.find(key)==source.end()) continue;
        MCImageBuffer tile{};
        if (!MCStreamImageLoad(MCStreamLayerPath(root,layer,key.first,key.second),tile)) return false;
        if (tile.channels!=channels || tile.imageSize.h!=512 || tile.imageSize.v!=512) {
            MCStreamImageFree(tile);
            return false;
        }
        for (int py=y.begin;py<y.end;++py) for (int px=x.begin;px<x.end;++px) {
            const unsigned char* p=tile.pixels+yOffsets[py]*tile.rowBytes+xOffsets[px]*channels;
            memcpy(pixels.data()+((size_t)py*width+px)*channels,p,channels);
        }
        MCStreamImageFree(tile);
    }
    MCImageBuffer output{};
    output.imageSize.h=width;
    output.imageSize.v=height;
    output.bitsPerPixel=8;
    output.channels=channels;
    output.rowBytes=width*channels;
    output.pixels=pixels.data();
    return MCStreamPNGAtomic(outputPath,output);
}

static bool MCStreamWriteProperties(const std::string& root,
                                    const std::vector<MCZoomifyLevelInfo>& levels,
                                    bool& changed)
{
    const int total = levels.back().firstGlobalTile + levels.back().tilesWide * levels.back().tilesHigh;
    std::ostringstream xml;
    xml << "<IMAGE_PROPERTIES WIDTH=\"" << levels.back().width
        << "\" HEIGHT=\"" << levels.back().height << "\" NUMTILES=\"" << total
        << "\" NUMIMAGES=\"1\" VERSION=\"1.8\" TILESIZE=\"512\" />";
    return MCWriteTextAtomicLocal(MCPathJoinLocal(root, "ImageProperties.xml"), xml.str(), changed);
}
} // namespace

MCMapRenderJob::MCMapRenderJob()
    : fWorld(NULL),
      fDimension(kDimensionOverworld),
      fCancelRequested(false),
      fRunning(false),
      fChunkCount(0),
      fChunksCompleted(0),
      fPhase(kRenderPhaseIdle),
      fFlushRowSpan(128)
{
    memset((void*)&fWorldBounds, 0, sizeof(MCRect));
}

bool MCMapRenderJob::StartStreaming(MCWorld* world, MCDimension dim, const std::string& worldFolderName)
{
    if (!world || fRunning) return false;
    fWorld = world;
    fDimension = dim;
    fWorldFolderName = worldFolderName;
    fCancelRequested = false;
    fRunning = true;
    fChunkCount = 0;
    fChunksCompleted = 0;
    fPhase = kRenderPhaseIdle;
    GetMapPNGPath(fWorldFolderName, fDimension, fMapPathPartial, fMapNamePart);
    fStatePath = fMapPathPartial + " Map State.txt";
    fWorker = std::thread(&MCMapRenderJob::WorkerMainStreaming, this);
    return true;
}

MCMapRenderJob::~MCMapRenderJob()
{
    Cancel();
    Join();
}
void MCMapRenderJob::SetFlushRowSpan(int rowSpan)
{
    if (rowSpan < 1)
        rowSpan = 1;
    fFlushRowSpan = rowSpan;
}
bool MCMapRenderJob::Start(MCWorld* world, MCDimension dim, const std::string& worldFolderName)
{
    if (!world || fRunning)
        return false;

    fWorld = world;
    fDimension = dim;
    fWorldFolderName = worldFolderName;
    fCancelRequested = false;
    fRunning = true;
    fChunkCount = 0;
    fChunksCompleted = 0;
    fPhase = kRenderPhaseIdle;

    GetMapPNGPath(fWorldFolderName, fDimension, fMapPathPartial, fMapNamePart);
    fStatePath = fMapPathPartial + " Map State.txt";

    fWorker = std::thread(&MCMapRenderJob::WorkerMain, this);
    return true;
}

void MCMapRenderJob::Cancel()
{
    fCancelRequested = true;
}

void MCMapRenderJob::Join()
{
    if (!fWorker.joinable())
        return;

    // Never try to join yourself.
    if (std::this_thread::get_id() == fWorker.get_id())
        return;

    try
    {
        fWorker.join();
    }
    catch (const std::system_error& e)
    {
        MCLog(std::string("MCMapRenderJob::Join exception: ") + e.what(), fStatePath);
    }
}

bool MCMapRenderJob::IsFinished() const
{
    const int phase = fPhase.load();
    return phase == kRenderPhaseDone ||
           phase == kRenderPhaseFailed ||
           phase == kRenderPhaseCancelled;
}

bool MCMapRenderJob::IsRunning() const
{
    return fRunning.load();
}

int MCMapRenderJob::GetChunkCount() const
{
    return fChunkCount.load();
}

int MCMapRenderJob::GetChunksCompleted() const
{
    return fChunksCompleted.load();
}

double MCMapRenderJob::GetPercentComplete() const
{
    const int total = fChunkCount.load();
    if (total <= 0)
        return 0.0;

    return (100.0 * (double)fChunksCompleted.load()) / (double)total;
}

MCMapRenderPhase MCMapRenderJob::GetPhase() const
{
    return (MCMapRenderPhase)fPhase.load();
}
bool MCMapRenderJob::FlushCurrentMapToDisk(bool finalFlush)
{
    std::lock_guard<std::mutex> lock(fImageMutex);

    MCImageBuffer* worldImage = NULL;
    MCImageBuffer* depthImage = NULL;
    MCImageBuffer* blockIDImage = NULL;
    fWorld->GetWorkingBuffers(fDimension, worldImage, depthImage, blockIDImage);

    if (!worldImage || !worldImage->pixels)
        return true;

    std::string worldMapPath = fMapPathPartial + " World Map.png";
    if (!fWorld->DumpCurrentWorldMapOnly(worldMapPath, fDimension))
    {
        MCLog("DumpCurrentWorldMapOnly failed.", fStatePath);
        return false;
    }

    if (finalFlush)
        MCLog("Final world-map flush complete.", fStatePath);

    return true;
}
bool MCMapRenderJob::FlushFinalArtifactsToDisk()
{
    std::lock_guard<std::mutex> lock(fImageMutex);

    MCLog("Generating final contour images.", fStatePath);

    if (!fWorld->GenerateContours(fDimension))
    {
        MCLog("GenerateContours failed.", fStatePath);
        return false;
    }

    if (!fWorld->GenerateColorContoursFromGrayContours(fDimension))
    {
        MCLog("GenerateColorContoursFromGrayContours failed.", fStatePath);
        return false;
    }

    MCLog("Writing final map artifacts.", fStatePath);

    if (!fWorld->DumpMaps(fMapPathPartial, fDimension))
    {
        MCLog("DumpMaps failed.", fStatePath);
        return false;
    }

    MCLog("Final map artifacts written.", fStatePath);
    return true;
}

bool MCMapRenderJob::ShouldFlushAfterChunkRect(const MCRect& chunkRect, int& lastFlushedBandBottom) const
{
    int rowSpan = fFlushRowSpan;
    if (rowSpan < 1)
        rowSpan = 1;

    const int chunkBottom = (int)chunkRect.bottom;
    const int completedBandBottom = (chunkBottom / rowSpan) * rowSpan;

    if (completedBandBottom <= lastFlushedBandBottom)
        return false;

    lastFlushedBandBottom = completedBandBottom;
    return true;
}

void MCMapRenderJob::WorkerMain()
{
    auto fail = [this](const char* msg)
    {
        MCLog(msg, fStatePath);
        fPhase = kRenderPhaseFailed;
        fRunning = false;
    };

    auto getChunkRect = [this](MCChunk* chunk) -> MCRect
    {
        MCRect r;
        r.left   = chunk->xPos * 16 - fWorldBounds.left;
        r.top    = chunk->zPos * 16 - fWorldBounds.top;
        r.right  = r.left + 16;
        r.bottom = r.top + 16;
        return r;
    };

    const std::string mapStateJSONPath = fMapPathPartial + " Map State.json";
    std::vector<MCRegionSourceStateLocal> regionStates;
    MCCollectRegionSourceStatesLocal(fWorldFolderName, fDimension, regionStates);
    const int dirtyRegionCount = MCCountDirtyRegionsLocal(mapStateJSONPath, regionStates);
    {
        std::ostringstream dirtyMessage;
        dirtyMessage << "Region source state: total=" << regionStates.size()
                     << " dirty=" << dirtyRegionCount;
        MCLog(dirtyMessage.str(), fStatePath);
    }

    MCLog("Progressive render started.", fStatePath);

    fPhase = kRenderPhaseCalculatingBounds;

    MCRect bounds(0,0,0,0);
    fWorld->GetMapBounds(bounds, fDimension, fWorldFolderName);

    if (bounds.right <= bounds.left || bounds.bottom <= bounds.top)
        fWorld->CalculateWorldBounds(bounds, fDimension, fWorldFolderName);

    fWorldBounds = bounds;

    {
        std::lock_guard<std::mutex> lock(fImageMutex);
        if (!fWorld->PrepareEmptyMapBuffers(fDimension, fWorldBounds))
        {
            fail("PrepareEmptyMapBuffers failed.");
            return;
        }
    }

    /*
        Clear the startup placeholder as soon as real rendering begins.

        Dirty/missing maps now get a visible placeholder image written by the
        backend so Forge never shows a broken/transparent map. Once the render
        worker owns the map buffers, immediately flush the empty working map to
        disk so progress views switch from placeholder -> live progressive map.
    */
    if (!FlushCurrentMapToDisk(false))
    {
        fail("Initial world-map clear flush failed.");
        return;
    }

    if (fCancelRequested)
    {
        MCLog("WorkerMain: cancelled after PrepareEmptyMapBuffers.", fStatePath);
        fPhase = kRenderPhaseCancelled;
        fRunning = false;
        return;
    }

    MCLog("WorkerMain: before initial FlushCurrentMapToDisk(false).", fStatePath);
    fPhase = kRenderPhaseWritingInitialImage;

    if (!FlushCurrentMapToDisk(false))
    {
        fail("Initial transparent map write failed.");
        return;
    }
    MCLog("WorkerMain: after initial FlushCurrentMapToDisk(false).", fStatePath);

    MCLog("WorkerMain: before CollectRenderableChunks.", fStatePath);
    std::vector<MCChunkRenderTask> tasks;
    fWorld->CollectRenderableChunks(fDimension, tasks);
    fChunkCount = (int)tasks.size();

    if (tasks.empty())
    {
        // A selected Java world reaching the worker with no tasks means the
        // world was not loaded correctly.  Do not publish a successful
        // completion state: that would release Forge to save a card containing
        // missing map artifacts.
        fail("No renderable chunks found after world load.");
        return;
    }

    MCBedrockWorld bedrockWriter;
    bool bedrockExportEnabled = false;
    std::string bedrockWorldPath;
    std::string bedrockMCWorldPath;
    std::string bedrockThumbnailPath;

    {
        const std::string templatePath =
            MCJoinPath(MCGetCraftMasterAssetVersionRoot("26.1"), "MCTemplate.mcworld");

        MCLog(std::string("CraftMaster version assets: ") + MCGetCraftMasterAssetVersionRoot("26.1"), fStatePath);
        MCLog(std::string("Bedrock template path: ") + templatePath, fStatePath);

        if (!FileExists(templatePath))
        {
            fail("Bedrock export template does not exist under Builds/CraftMaster/Versions/26.1.");
            return;
        }

        std::string overworldMapPathPartial, overworldMapNamePart;
        GetMapPNGPath(fWorldFolderName, kDimensionOverworld, overworldMapPathPartial, overworldMapNamePart);
        bedrockWorldPath = MCMakeBedrockExportWorldPath(overworldMapPathPartial, fWorldFolderName, kDimensionOverworld);

        // Keep the working LevelDB staging world under Maps, but publish ALL
        // finished .mcworld archives and PNG thumbnails in CraftMaster/Worlds.
        // "Candlewood (Candlewood)" -> "Candlewood"; "FlatLand" -> "FlatLand".
        std::string exportWorldName;
        try { exportWorldName = MCWorldExportBaseName(fWorldFolderName); }
        catch (const std::invalid_argument& error)
        {
            MCLog(error.what(), fStatePath);
            fail("Invalid Java world export basename.");
            return;
        }

        // Two distinct Java saves must never silently overwrite one another
        // just because their parenthesized export names match.
        std::string javaSavesPath;
        GetMinecraftSavesPath(javaSavesPath);
        std::vector<std::string> javaSaveNames;
        GetDirectoryListing(javaSavesPath, javaSaveNames);
        for (const std::string& other : javaSaveNames)
        {
            if (other == fWorldFolderName || !FileExists(MCJoinPath(MCJoinPath(javaSavesPath, other), "level.dat")))
                continue;
            try
            {
                if (MCWorldExportBaseName(other) == exportWorldName)
                {
                    MCLog("Bedrock output name collision with Java save: " + other, fStatePath);
                    fail("Two Java saves produce the same Bedrock .mcworld filename.");
                    return;
                }
            }
            catch (const std::invalid_argument&) { /* An unrelated invalid save name. */ }
        }

        std::string craftRoot;
        GetCraftMasterDataPath(craftRoot);
        const std::filesystem::path worldsRoot = std::filesystem::path(craftRoot) / "Worlds" / exportWorldName;
        std::error_code directoryError;
        std::filesystem::create_directories(worldsRoot, directoryError);
        if (directoryError || !std::filesystem::is_directory(worldsRoot))
        {
            fail("Could not create CraftMaster/Worlds output directory.");
            return;
        }
        bedrockMCWorldPath = MCMakeBedrockExportMCWorldPath(fWorldFolderName);
        bedrockThumbnailPath = (worldsRoot / (exportWorldName + ".png")).string();
        if (fDimension == kDimensionOverworld || !FileExists(MCJoinPath(bedrockWorldPath, "level.dat")))
        {
            if (!bedrockWriter.InitFromTemplate(templatePath, bedrockWorldPath, exportWorldName, fStatePath))
            {
                fail("InitFromTemplate for Bedrock export failed.");
                return;
            }
            MCLog("Bedrock export initialized from template.", fStatePath);
        }
        else
        {
            if (!bedrockWriter.OpenExistingExportWorld(bedrockWorldPath, exportWorldName, fDimension, fStatePath))
            {
                fail("Opening existing staged Bedrock world for additional dimension failed.");
                return;
            }
            MCLog("Bedrock export opened existing staging world for additional dimension.", fStatePath);
        }

        bedrockExportEnabled = true;
        MCLog(std::string("Bedrock export staging path: ") + bedrockWorldPath, fStatePath);
        MCLog(std::string("Bedrock export archive path: ") + bedrockMCWorldPath, fStatePath);
    }

    fPhase = kRenderPhaseRenderingChunks;

    MCImageBuffer* worldImage = NULL;
    MCImageBuffer* depthImage = NULL;
    MCImageBuffer* blockIDImage = NULL;

    MCLog("WorkerMain: before GetWorkingBuffers.", fStatePath);
    fWorld->GetWorkingBuffers(fDimension, worldImage, depthImage, blockIDImage);
    MCLog("WorkerMain: after GetWorkingBuffers.", fStatePath);

    if (!blockIDImage || !depthImage || !worldImage ||
        !blockIDImage->pixels || !depthImage->pixels || !worldImage->pixels)
    {
        fail("Working images not allocated.");
        return;
    }

    int lastFlushedBandBottom = -1;

    for (size_t i = 0; i < tasks.size(); ++i)
    {
        if (fCancelRequested)
        {
            MCLog("Progressive render cancelled.", fStatePath);
            if (bedrockExportEnabled)
                MCLog("Bedrock export cancelled with partial staged world left on disk for debugging.", fStatePath);
            fPhase = kRenderPhaseCancelled;
            fRunning = false;
            return;
        }

        MCChunk* chunk = tasks[i].chunk;
        if (!chunk)
        {
            ++fChunksCompleted;
            continue;
        }

        const MCRect chunkRect = getChunkRect(chunk);

        {
            std::lock_guard<std::mutex> lock(fImageMutex);

            chunk->FillBlockIDs(*blockIDImage, *depthImage, fWorldBounds, fDimension);

            if (!fWorld->GenerateMapFromBlockIDBufferRect(fDimension, chunkRect))
            {
                fail("GenerateMapFromBlockIDBufferRect failed.");
                return;
            }
        }

        if (bedrockExportEnabled)
        {
            if (!bedrockWriter.ExportRenderableChunk(chunk, fDimension))
            {
                char msg[256];
                sprintf(msg,
                        "Bedrock chunk export failed for chunk (%d,%d).",
                        chunk->xPos,
                        chunk->zPos);
                fail(msg);
                return;
            }
        }

        ++fChunksCompleted;

        if (ShouldFlushAfterChunkRect(chunkRect, lastFlushedBandBottom))
        {
            MCLog("WorkerMain: before progressive FlushCurrentMapToDisk(false).", fStatePath);
            if (!FlushCurrentMapToDisk(false))
            {
                fail("Progressive map flush failed.");
                return;
            }
            MCLog("WorkerMain: after progressive FlushCurrentMapToDisk(false).", fStatePath);
        }
    }

    fPhase = kRenderPhaseWritingFinalImages;

    MCLog("WorkerMain: before final FlushCurrentMapToDisk(true).", fStatePath);
    if (!FlushCurrentMapToDisk(true))
    {
        fail("Final progressive map write failed.");
        return;
    }
    MCLog("WorkerMain: after final FlushCurrentMapToDisk(true).", fStatePath);

    MCLog("WorkerMain: before FlushFinalArtifactsToDisk.", fStatePath);
    if (!FlushFinalArtifactsToDisk())
    {
        fail("Final artifact generation failed.");
        return;
    }
    MCLog("WorkerMain: after FlushFinalArtifactsToDisk.", fStatePath);

    {
        std::lock_guard<std::mutex> lock(fImageMutex);
        MCImageBuffer* worldImage = NULL;
        MCImageBuffer* depthImage = NULL;
        MCImageBuffer* blockIDImage = NULL;
        fWorld->GetWorkingBuffers(fDimension, worldImage, depthImage, blockIDImage);
        if (!worldImage || !worldImage->pixels)
        {
            fail("Zoomify export failed: final world image is unavailable.");
            return;
        }

        std::string zoomifyRoot;
        GetMapZoomifyPath(fWorldFolderName, fDimension, zoomifyRoot);
        const std::string pffPath = zoomifyRoot + ".pff";
        MCLog(std::string("Building persistent Zoomify cache at: ") + zoomifyRoot, fStatePath);
        if (!MCBuildZoomifyAndPFFLocal(*worldImage, zoomifyRoot, pffPath, mapStateJSONPath,
                                           regionStates, dirtyRegionCount, fStatePath))
        {
            fail("Zoomify/PFF artifact generation failed.");
            return;
        }
    }

    {
        char msg[256];
        sprintf(msg, "Chunks completed = %d / %d",
                fChunksCompleted.load(),
                fChunkCount.load());
        MCLog(msg, fStatePath);
    }

    if (bedrockExportEnabled)
    {
        bedrockWriter.ReportEntityDiagnostics(fStatePath);
        if (!bedrockWriter.PackageToMCWorld(bedrockMCWorldPath, fStatePath))
        {
            fail("Bedrock mcworld packaging failed.");
            return;
        }

        // The existing renderer already creates a proper, reduced PNG; copy
        // that artifact next to the .mcworld (do not generate another map).
        std::string overworldMapPathPartial, overworldMapNamePart;
        GetMapPNGPath(fWorldFolderName, kDimensionOverworld, overworldMapPathPartial, overworldMapNamePart);
        const std::filesystem::path sourceThumbnail = overworldMapPathPartial + " Thumbnail.png";
        const std::filesystem::path pendingThumbnail = bedrockThumbnailPath + ".part";
        std::error_code copyError;
        if (!std::filesystem::is_regular_file(sourceThumbnail))
        {
            fail("Bedrock export thumbnail was not generated in the Overworld maps directory.");
            return;
        }
        std::filesystem::copy_file(sourceThumbnail, pendingThumbnail,
                                   std::filesystem::copy_options::overwrite_existing, copyError);
        if (copyError)
        {
            fail("Copying Bedrock export thumbnail into CraftMaster/Worlds failed.");
            return;
        }
        std::filesystem::rename(pendingThumbnail, bedrockThumbnailPath, copyError);
#ifdef WIN32
        if (copyError && std::filesystem::exists(bedrockThumbnailPath))
        {
            std::error_code removeError;
            std::filesystem::remove(bedrockThumbnailPath, removeError);
            if (!removeError)
            {
                copyError.clear();
                std::filesystem::rename(pendingThumbnail, bedrockThumbnailPath, copyError);
            }
        }
#endif
        if (copyError)
        {
            fail("Publishing Bedrock thumbnail failed.");
            return;
        }

        MCLog("Bedrock export finished.", fStatePath);
        MCLog(std::string("Bedrock staging world: ") + bedrockWorldPath, fStatePath);
        MCLog(std::string("Bedrock export archive: ") + bedrockMCWorldPath, fStatePath);
        MCLog(std::string("Bedrock export thumbnail: ") + bedrockThumbnailPath, fStatePath);
    }

    MCLog("Progressive render finished.", fStatePath);
    fPhase = kRenderPhaseDone;
    fRunning = false;
}

void MCMapRenderJob::WorkerMainStreaming()
{
    fs::path liveStatus, livePOIs;
    auto fail = [this,&liveStatus,&livePOIs](const std::string& why)
    {
        if (!liveStatus.empty())
        {
            bool changed=false;
            MCWriteTextAtomicLocal(liveStatus.string(),"failed\n",changed);
            std::error_code ec; fs::remove(livePOIs,ec);
        }
        MCLog("STREAM FAIL: " + why, fStatePath);
        fPhase = kRenderPhaseFailed;
        fRunning = false;
    };
    std::vector<MCRegionSourceStateLocal> regions;
    if (!MCCollectRegionSourceStatesLocal(fWorldFolderName, fDimension, regions))
    {
        fail("No Java .mca regions for selected dimension.");
        return;
    }
    int minRX = regions[0].x, maxRX = regions[0].x;
    int minRZ = regions[0].z, maxRZ = regions[0].z;
    std::map<MCTileCoord, MCRegionSourceStateLocal> byCoord;
    for (const MCRegionSourceStateLocal& state : regions)
    {
        minRX = std::min(minRX,state.x); maxRX = std::max(maxRX,state.x);
        minRZ = std::min(minRZ,state.z); maxRZ = std::max(maxRZ,state.z);
        byCoord[MCTileCoord(state.x,state.z)] = state;
    }
    const int64_t fullWidth = ((int64_t)maxRX - minRX + 1) * 512;
    const int64_t fullHeight = ((int64_t)maxRZ - minRZ + 1) * 512;
    if (fullWidth <= 0 || fullHeight <= 0 || fullWidth > INT32_MAX || fullHeight > INT32_MAX)
    {
        fail("Map dimensions exceed the supported Zoomify/PFF coordinate range.");
        return;
    }
    const std::vector<MCZoomifyLevelInfo> levels = MCBuildZoomifyLevelsLocal((int)fullWidth,(int)fullHeight);
    if (levels.empty()) { fail("Map exceeds maximum supported PFF tile count."); return; }
    const int totalTiles = levels.back().firstGlobalTile +
                           levels.back().tilesWide * levels.back().tilesHigh;
    if (totalTiles <= 0)
    {
        fail("Invalid pyramid tile count.");
        return;
    }
    std::string zoomifyRoot;
    GetMapZoomifyPath(fWorldFolderName, fDimension, zoomifyRoot);
    const std::string mapFolder=fs::path(fMapPathPartial).parent_path().string();
    liveStatus=fs::path(mapFolder)/"LiveMap.status";
    livePOIs=fs::path(mapFolder)/"LiveMap POIs.json";
    // Same world-coordinate volume POI format as MCWorld::WritePOIsJSON.
    // The live-only document is separate from the authored permanent POIs.
    auto activeRegion = [&](bool active,int rx=0,int rz=0) -> bool {
        std::ostringstream out;
        out << "{\"originX\":" << int64_t(minRX)*512 << ",\"originZ\":" << int64_t(minRZ)*512
            << ",\"volumes\":[";
        if (active) out << "{\"name\":\"Processing region " << rx << ", " << rz
                        << "\",\"x\":" << int64_t(rx)*512 << ",\"y\":0,\"z\":" << int64_t(rz)*512
                        << ",\"sizeX\":512,\"sizeY\":0,\"sizeZ\":512}";
        out << "]}\n";
        bool changed=false;
        return MCWriteTextAtomicLocal(livePOIs.string(),out.str(),changed);
    };
    // The old composite preview is obsolete: live viewers read ZFY tiles.
    std::error_code oldPreviewError;
    fs::remove(fs::path(mapFolder)/"Progress.png",oldPreviewError);
    if (oldPreviewError) { fail("Cannot remove obsolete Progress.png preview."); return; }
    fs::create_directories(MCPathJoinLocal(zoomifyRoot,"RegionState"));
    const fs::path pendingRoot = fs::path(zoomifyRoot) / "PendingBase";
    fs::create_directories(pendingRoot);
    // A dirty tile receipt can be committed before the pyramid is rebuilt.
    // Persistent pending markers ensure a crash cannot leave an old valid-
    // looking parent tile whose child changed in a previous attempt.
    std::set<MCTileCoord> pendingFromLastRun;
    std::error_code pendingEc;
    for (fs::directory_iterator it(pendingRoot,pendingEc),end;
         !pendingEc && it!=end; it.increment(pendingEc))
    {
        int tx=0,ty=0;
        if (sscanf(it->path().filename().string().c_str(),"%d.%d.dirty",&tx,&ty) == 2 && tx>=0 && ty>=0)
            pendingFromLastRun.insert(MCTileCoord(tx,ty));
    }
    if (pendingEc) { fail("Cannot scan unfinished pyramid journal."); return; }
    auto markPending = [&pendingRoot](int tx,int ty) -> bool
    {
        const fs::path marker = pendingRoot / (std::to_string(tx)+"."+std::to_string(ty)+".dirty");
        bool changed=false;
        return MCWriteTextAtomicLocal(marker.string(),"dirty\n",changed);
    };
    for (int g = 0; g <= (totalTiles-1)/256; ++g)
        fs::create_directories(MCPathJoinLocal(zoomifyRoot,"TileGroup" + std::to_string(g)));
    const std::string geometry = std::to_string(minRX) + "," + std::to_string(minRZ) + "," +
                                 std::to_string(maxRX) + "," + std::to_string(maxRZ);
    const std::string signature = MCStreamAssetSignature() + ":" + geometry;
    const std::string geometryPath = MCPathJoinLocal(zoomifyRoot,"StreamingGeometry.txt");
    std::string previousGeometry;
    const bool geometryChanged = !MCStreamReadText(geometryPath, previousGeometry) ||
                                 previousGeometry != geometry + "\n";
    // This is the initialized cache format/geometry, not a completion flag.
    // Commit it only after every old tile has been invalidated and journaled.
    // On interruption, completed new-format region receipts can then be reused;
    // PendingBase keeps their ancestors and packed outputs dirty until complete.
    const std::string formatPath = MCPathJoinLocal(zoomifyRoot,"MapFormatVersion.txt");
    const std::string formatState = std::to_string(kMCMapFormatVersion) + "\n" + geometry + "\n";
    std::string previousFormat;
    const bool resetMapCache = !MCStreamReadText(formatPath,previousFormat) || previousFormat != formatState;
    if (resetMapCache)
    {
        MCLog("MAP format/geometry changed: invalidating all map tiles (format=" +
              std::to_string(kMCMapFormatVersion) + ")",fStatePath);
        // Invalidate existing source receipts even if a placeholder happens to
        // hash identically to an old finished tile. Keep removed-region receipts
        // for the normal deleted-region cleanup below.
        for (const auto& region : regions)
        {
            std::error_code error;
            fs::remove(MCStreamRegionReceipt(zoomifyRoot,region),error);
            if (error) { fail("Cannot invalidate old map region receipt."); return; }
        }
    }
    // Materialize the entire image pyramid before decoding any Java chunks.
    // Missing or stale tiles are seeded transparent and journaled.
    std::map<MCTileCoord,std::vector<unsigned char>> transparentSamples;
    std::set<MCTileCoord> initialDirtyBase=pendingFromLastRun;
    size_t placeholders=0;
    for (size_t li=0;li<levels.size();++li)
    {
        const MCZoomifyLevelInfo& level=levels[li];
        const int down=(int)levels.size()-1-(int)li;
        for (int ty=0;ty<level.tilesHigh;++ty)
            for (int tx=0;tx<level.tilesWide;++tx)
            {
                const std::string path=MCTilePathLocal(zoomifyRoot,levels,(int)li,tx,ty);
                const int width=std::min(512,level.width-tx*512);
                const int height=std::min(512,level.height-ty*512);
                if (!resetMapCache && MCStreamImageHeaderValid(path,width,height)) continue;
                const int bx=(int)std::min<int64_t>(levels.back().tilesWide-1,(int64_t)tx*(1LL<<down));
                const int by=(int)std::min<int64_t>(levels.back().tilesHigh-1,(int64_t)ty*(1LL<<down));
                if (!markPending(bx,by) ||
                    !MCStreamTransparentPlaceholder(path,width,height,transparentSamples))
                { fail("Cannot initialize transparent Zoomify tile: " + path); return; }
                initialDirtyBase.insert(MCTileCoord(bx,by));
                ++placeholders;
            }
    }
    bool formatChanged=false;
    if (!MCWriteTextAtomicLocal(formatPath,formatState,formatChanged))
    { fail("Cannot commit initialized map format version."); return; }
    if (!MCStreamPrepareLiveViewer(zoomifyRoot,mapFolder,levels))
    { fail("Cannot prepare live ZFY viewer under " + mapFolder); return; }
    bool statusChanged=false;
    if (!activeRegion(false)) { fail("Cannot initialize live region POIs."); return; }
    if (!MCWriteTextAtomicLocal(liveStatus.string(),"rendering\n",statusChanged))
    { fail("Cannot write live ZFY status."); return; }
    MCLog("MAP ZFY tiles: " + zoomifyRoot + " (transparent placeholders=" +
          std::to_string(placeholders) + ")",fStatePath);
    MCLog("MAP live viewer: " + (fs::path(mapFolder)/"Live Map.htm").string() +
          " (refresh every 5 seconds; ?refresh=N)",fStatePath);
    int64_t progressChunks = 0;
    for (const MCRegionSourceStateLocal& state : regions)
    {
        // Count only present chunk records from the .mca location header,
        // without inflating the resident world data.
        std::ifstream header(state.path, std::ios::binary);
        char locations[4096];
        if (!header.read(locations,sizeof(locations))) { fail("Region header unreadable: " + state.path); return; }
        for (int i = 0; i < 1024; ++i)
            if (locations[4*i] || locations[4*i+1] || locations[4*i+2]) ++progressChunks;
    }
    if (progressChunks <= 0 || progressChunks > INT32_MAX)
    {
        fail("No valid Java chunks, or chunk count exceeds progress counter.");
        return;
    }
    fChunkCount = (int)progressChunks;
    fChunksCompleted = 0;
    MCLog("STREAM regions=" + std::to_string(regions.size()) +
          " map=" + std::to_string(fullWidth) + "x" + std::to_string(fullHeight) +
          " geometry_changed=" + (geometryChanged ? "yes" : "no"), fStatePath);

    // The Bedrock writer still uses the existing production mapping code.
    // This replaces the old full-world resident task list with one region at
    // a time, without changing chunk conversion semantics.
    const char* mode = std::getenv("CINTER_CRAFTMASTER_MAP_ONLY");
    const bool mapOnly = mode && std::string(mode) == "1";
    MCBedrockWorld bedrock;
    const std::string templatePath = MCJoinPath(MCGetCraftMasterAssetVersionRoot("26.1"),"MCTemplate.mcworld");
    if (!mapOnly && !FileExists(templatePath)) { fail("Missing Bedrock template: " + templatePath); return; }
    std::string overworldPathPartial, overworldNamePart;
    GetMapPNGPath(fWorldFolderName, kDimensionOverworld, overworldPathPartial, overworldNamePart);
    const std::string bedrockWorking = MCMakeBedrockExportWorldPath(overworldPathPartial,fWorldFolderName,kDimensionOverworld);
    const std::string bedrockArchive = MCMakeBedrockExportMCWorldPath(fWorldFolderName);
    std::string exportName;
    try { exportName = MCWorldExportBaseName(fWorldFolderName); }
    catch (const std::exception& e) { fail(e.what()); return; }
    std::string dataRoot;
    GetCraftMasterDataPath(dataRoot);
    const fs::path worldOutput = fs::path(dataRoot) / "Worlds" / exportName;
    std::error_code ec;
    fs::create_directories(worldOutput,ec);
    if (ec) { fail("Cannot create Worlds output folder."); return; }
    // One disposable working database per entire conversion. The source is
    // always the last fully verified public archive, never a leftover folder
    // from a failed previous attempt. Maps and Bedrock maintain independent
    // fingerprints and publication receipts.
    MCBedrockSnapshotLocal currentBedrock, previousBedrock;
    if (!MCStreamCurrentBedrockSnapshot(currentBedrock))
    { fail("Cannot fingerprint complete Java world for Bedrock incremental update."); return; }
    const fs::path snapshotPath = fs::path(dataRoot) / "Maps" / fWorldFolderName /
                                   "Working" / "BedrockState.txt";
    const bool receiptFound = !mapOnly && MCStreamReadBedrockSnapshot(snapshotPath,previousBedrock);
    const bool configMatches = receiptFound &&
        previousBedrock.signature==currentBedrock.signature &&
        previousBedrock.sourceID==currentBedrock.sourceID;
    // Java updates level.dat on every play session. This exporter initializes
    // Bedrock metadata from the template and actual terrain, not that Java NBT.
    // A level.dat-only change therefore must not invalidate every chunk.
    const bool archiveMatches = configMatches &&
        MCStreamArchiveMatches(bedrockArchive,previousBedrock.archiveHash);
    const bool snapshotValid = configMatches && archiveMatches;
    size_t changedBedrockRegions=0, removedBedrockRegions=0;
    for (const auto& currentRegion : currentBedrock.regions)
    {
        const auto old = previousBedrock.regions.find(currentRegion.first);
        if (!snapshotValid || old==previousBedrock.regions.end() ||
            old->second!=currentRegion.second)
            ++changedBedrockRegions;
    }
    if (snapshotValid)
        for (const auto& oldRegion : previousBedrock.regions)
            if (currentBedrock.regions.find(oldRegion.first)==currentBedrock.regions.end())
                ++removedBedrockRegions;
    const bool bedrockNeedsExport = !mapOnly && (!snapshotValid || changedBedrockRegions!=0 ||
                                      removedBedrockRegions!=0);
    const char* firstDim = std::getenv("CINTER_CRAFTMASTER_FIRST_DIMENSION");
    const char* lastDim = std::getenv("CINTER_CRAFTMASTER_FINAL_DIMENSION");
    const bool first = firstDim ? std::atoi(firstDim)==fDimension :
                        fDimension==kDimensionOverworld ||
                        !fs::exists(fs::path(bedrockWorking)/"level.dat");
    const bool last = !lastDim || std::atoi(lastDim)==fDimension;
    // Native dimensions execute serially within one conversion process. Reject
    // a source change between dimensions rather than seal a mixed snapshot.
    static MCBedrockSnapshotLocal initialSource;
    if (first) initialSource=currentBedrock;
    else if (initialSource.regions!=currentBedrock.regions ||
             initialSource.levelHash!=currentBedrock.levelHash ||
             initialSource.sourceID!=currentBedrock.sourceID ||
             initialSource.signature!=currentBedrock.signature)
    { fail("Java world changed between dimensions; close Minecraft and retry."); return; }

    bool initialized = !bedrockNeedsExport;
    if (bedrockNeedsExport && first)
    {
        // Never let an interrupted update leave a dirty/locked working DB
        // that is reused next time. The published archive is immutable here.
        fs::remove_all(bedrockWorking,ec);
        if (ec) { fail("Cannot clear old owned working Bedrock folder."); return; }
        if (snapshotValid)
        {
            fs::create_directories(bedrockWorking,ec);
            if (ec || MCUnzip(bedrockArchive,bedrockWorking,"")!=0)
            { fail("Could not restore validated Bedrock archive to one working copy."); return; }
            initialized = bedrock.OpenExistingExportWorld(bedrockWorking,exportName,fDimension,fStatePath);
        }
        else initialized = bedrock.InitFromTemplate(templatePath,bedrockWorking,exportName,fStatePath);
    }
    else if (bedrockNeedsExport) initialized = bedrock.OpenExistingExportWorld(bedrockWorking,exportName,fDimension,fStatePath);
    if (bedrockNeedsExport && first && initialized) for(int dim=0;dim<3;++dim) {
        fs::remove(fs::path(bedrockWorking)/("cinterforge-terminal-import-"+std::to_string(dim)+".json"),ec);
        if(ec) { fail("Cannot clear stale converted Terminal manifest."); return; }
    }
    if (!initialized) { fail("Cannot initialize Bedrock working database."); return; }
    // Print the *number of regions* before any decoding, not a boolean.
    // The old dirty_regions=1 log concealed the distinction between one
    // edited region and a first run involving hundreds of regions.
    std::string baseReason = "validated";
    if (!receiptFound) baseReason = "no completed Bedrock receipt";
    else if (!configMatches) baseReason = "source/configuration changed";
    else if (!archiveMatches) baseReason = "published .mcworld missing or mismatched";
    if (!mapOnly) MCLog("BEDROCK baseline=" + baseReason +
          " source_regions=" + std::to_string(currentBedrock.regions.size()) +
          " update_regions=" + std::to_string(changedBedrockRegions) +
          " delete_regions=" + std::to_string(removedBedrockRegions) +
          " mode=" + std::string(snapshotValid?"incremental":"full rebuild") +
          " first=" + std::to_string(first) + " final=" + std::to_string(last),fStatePath);

    fPhase = kRenderPhaseRenderingChunks;
    std::set<MCTileCoord> changedBase = initialDirtyBase;
    std::set<MCTileCoord> liveDirtyBase=initialDirtyBase;
    auto lastLiveRefresh=std::chrono::steady_clock::now();
    auto refreshLive = [&](bool force) -> bool
    {
        if (liveDirtyBase.empty()) return true;
        const auto now=std::chrono::steady_clock::now();
        if (!force && now-lastLiveRefresh<std::chrono::seconds(3)) return true;
        bool previewChanged=false;
        if (!MCStreamPyramid(zoomifyRoot,levels,liveDirtyBase,previewChanged,fStatePath))
            return false;
        liveDirtyBase.clear();
        lastLiveRefresh=std::chrono::steady_clock::now();
        MCLog("MAP live ZFY pyramid refreshed: " + zoomifyRoot,fStatePath);
        return true;
    };
    const fs::path poiRoot=fs::path(zoomifyRoot)/"POIState";
    fs::create_directories(poiRoot,ec);
    if (ec) { fail("Cannot create region POI cache."); return; }
    // Match the original POI collector's lexicographic region order, including
    // its cross-region bell clustering; never aggregate in tile traversal order.
    struct POIReceipt { fs::path cache; std::string fingerprint, source; };
    std::map<std::string,POIReceipt> poiReceipts;
    size_t poiDecoded=0,poiReused=0;
    auto entityHash = [&](const std::string& source,std::string& result)->bool
    {
        const fs::path terrain(source);
        const fs::path entity=terrain.parent_path().parent_path()/"entities"/terrain.filename();
        std::error_code error;
        const bool exists=fs::exists(entity,error);
        if (error) return false;
        if (!exists) { result="none"; return true; }
        const auto size=fs::file_size(entity,error);
        if (error) return false;
        if (size==0) { result="none"; return true; }
        if (size<8192) return false;
        bool cached=false;
        return MCStreamRegionContentHash(entity.string(),poiRoot/(terrain.filename().string()+".entity.txt"),result,cached);
    };
    size_t rerendered = 0, reused = 0, replacedBedrock=0, reusedBedrock=0;
    const MCZoomifyLevelInfo& base = levels.back();
    // One transparent tile can be reused for empty gaps, but it must never be
    // used for a failed/undecodable nonempty .mca region.
    for (int tileZ = 0; tileZ < base.tilesHigh; ++tileZ)
        for (int tileX = 0; tileX < base.tilesWide; ++tileX)
        {
            if (fCancelRequested)
            {
                bool statusChanged=false;
                activeRegion(false);
                MCWriteTextAtomicLocal(liveStatus.string(),"cancelled\n",statusChanged);
                fPhase = kRenderPhaseCancelled;
                fRunning = false;
                return;
            }
            const MCTileCoord sourceKey(minRX + tileX, minRZ + tileZ);
            const auto found = byCoord.find(sourceKey);
            const std::string tilePath = MCTilePathLocal(zoomifyRoot,levels,(int)levels.size()-1,tileX,tileZ);
            if (found == byCoord.end())
            {
                // Preserve known empty space unless a region was removed or
                // the tile no longer validates. Missing tiles are left blank
                // in the new progress image (never sampled from stale cache).
                if (resetMapCache || initialDirtyBase.count(MCTileCoord(tileX,tileZ)) ||
                    !MCStreamImageHeaderValid(tilePath,512,512))
                {
                    if (!markPending(tileX,tileZ)) { fail("Cannot journal empty-tile change."); return; }
                    if (!MCStreamBlankTile(tilePath,512,512)) { fail("Failed writing empty source tile."); return; }
                    changedBase.insert(MCTileCoord(tileX,tileZ));
                    liveDirtyBase.insert(MCTileCoord(tileX,tileZ));
                }
                if (!refreshLive(false)) { fail("Cannot refresh live ZFY pyramid."); return; }
                continue;
            }
            const MCRegionSourceStateLocal& source = found->second;
            const MCBedrockRegionKey bedrockKey(fDimension,source.x,source.z);
            const auto currentBedrockRegion=currentBedrock.regions.find(bedrockKey);
            if (currentBedrockRegion==currentBedrock.regions.end())
            { fail("Missing current Bedrock source fingerprint: " + source.path); return; }
            const std::string hash=currentBedrockRegion->second.substr(0,currentBedrockRegion->second.find(':'));
            const std::string receipt = MCStreamRegionReceipt(zoomifyRoot,source);
            const std::string expectedPrefix = signature + ":" + hash + ":";
            std::string previous;
            bool tileReadable = false;
            const uint64_t oldTileHash = MCHashFileStream(tilePath,tileReadable);
            const std::string depthYPath = MCStreamDepthYPath(zoomifyRoot,source.x,source.z);
            bool depthReadable = false;
            const uint64_t oldDepthHash = MCHashFileStream(depthYPath,depthReadable);
            std::error_code depthError;
            const bool depthValid = depthReadable && fs::file_size(depthYPath,depthError)==512*512*2 && !depthError;
            const bool mapDirty = !tileReadable || !depthValid ||
                 !MCStreamReadText(receipt,previous) ||
                 previous != expectedPrefix + MCHexStream(oldTileHash) + ":" + MCHexStream(oldDepthHash) + "\n" ||
                 !MCStreamImageHeaderValid(tilePath,512,512);
            const auto oldBedrockRegion=previousBedrock.regions.find(bedrockKey);
            const bool bedrockDirty = !mapOnly && (!snapshotValid ||
                oldBedrockRegion==previousBedrock.regions.end() ||
                oldBedrockRegion->second!=currentBedrockRegion->second);
            std::string entities;
            if (!entityHash(source.path,entities))
            { fail("Cannot fingerprint Java entity region for "+source.path); return; }
            const std::string poiFingerprint=hash+":"+entities;
            if (poiFingerprint!=currentBedrockRegion->second)
            { fail("Java entity region changed during conversion: " + source.path); return; }
            std::string fileName=fs::path(source.path).filename().string();
            const fs::path poiFile=poiRoot/(fileName+".poi");
            std::string cachedPOI;
            const bool poiRead=MCStreamReadText(poiFile.string(),cachedPOI);
            // Check the complete header (including newline) and terminal marker.
            const std::string poiHeader=std::string(MCWorld::RegionPOISchema)+" "+poiFingerprint+"\n";
            const bool poiNeedsDecode=!poiRead || cachedPOI.compare(0,poiHeader.size(),poiHeader)!=0 ||
                cachedPOI.size()<4 || cachedPOI.compare(cachedPOI.size()-4,4,"END\n")!=0;
            poiReceipts.emplace(fileName,POIReceipt{poiFile,poiFingerprint,source.path});
            if (!mapDirty && !bedrockDirty && !poiNeedsDecode)
            {
                // No decode, map rendering or LevelDB writing for a clean
                // region. Count its source chunks for accurate progress.
                std::ifstream header(source.path,std::ios::binary);
                char table[4096];
                if (!header.read(table,sizeof(table)))
                { fail("Could not count reused source chunks: " + source.path); return; }
                for (int i=0;i<1024;++i)
                    if (table[4*i] || table[4*i+1] || table[4*i+2]) ++fChunksCompleted;
                ++reused; ++reusedBedrock; ++poiReused;
                continue;
            }
            if (!activeRegion(true,source.x,source.z)) { fail("Cannot publish active region POI."); return; }
            std::string sourcePath = source.path;
            std::unique_ptr<MCRegion> region(MCRegion::LoadRegion(sourcePath,fileName));
            if (!region) { fail("Region decoder failed: " + source.path); return; }
            // Verify the decoder did not silently drop a source chunk whose
            // location header says it is present.
            std::ifstream regionHeader(source.path, std::ios::binary);
            char locationTable[4096];
            if (!regionHeader.read(locationTable, sizeof(locationTable)))
            { fail("Source region header unreadable: " + source.path); return; }
            int presentChunks = 0, decodedChunks = 0;
            for (int i=0;i<1024;++i)
                if (locationTable[i*4] || locationTable[i*4+1] || locationTable[i*4+2]) ++presentChunks;
            for (int z=0;z<32;++z)
                for (int x=0;x<32;++x)
                    if (region->chunks[z][x]) ++decodedChunks;
            if (presentChunks != decodedChunks)
            {
                fail("Region contains " + std::to_string(presentChunks) +
                     " source chunk records but only " + std::to_string(decodedChunks) +
                     " decoded chunks: " + source.path);
                return;
            }
            if (poiNeedsDecode)
            {
                const std::string encoded=MCWorld::EncodeRegionPOIs(*region,poiFingerprint);
                std::string finalEntities;
                if (!entityHash(source.path,finalEntities) || finalEntities!=entities)
                { fail("Java entity region changed during conversion: "+source.path); return; }
                bool wrote=false;
                if (!MCWriteTextAtomicLocal(poiFile.string(),encoded,wrote))
                { fail("Cannot commit region POI cache: "+source.path); return; }
                ++poiDecoded;
            }
            else ++poiReused;
            if (bedrockDirty && snapshotValid)
            {
                size_t removedRecords=0;
                if (!bedrock.RemoveExportedRegion(source.x,source.z,fDimension,removedRecords))
                { fail("Could not remove stale Bedrock region records: " + source.path); return; }
                MCLog("BEDROCK replaced region " + std::to_string(source.x) + "," +
                      std::to_string(source.z) + " removed_records=" +
                      std::to_string(removedRecords),fStatePath);
            }
            MCImageBuffer* color = nullptr;
            MCImageBuffer* depth = nullptr;
            MCImageBuffer* blocks = nullptr;
            // MCRect's historical constructor takes (top, bottom, left, right),
            // not the conventional (left, top, right, bottom) order.
            MCRect tileBounds(source.z * 512, (source.z+1) * 512,
                              source.x * 512, (source.x+1) * 512);
            std::vector<int16_t> exactDepth;
            if (mapDirty)
            {
                exactDepth.assign(512*512,INT16_MIN);
                if (!fWorld->PrepareEmptyMapBuffers(fDimension,tileBounds))
                {
                    fail("Unable to allocate one 512x512 region map buffer.");
                    return;
                }
                fWorld->GetWorkingBuffers(fDimension,color,depth,blocks);
                if (!color || !depth || !blocks || !color->pixels || !depth->pixels || !blocks->pixels)
                {
                    fail("Region working images unavailable."); return;
                }
            }
            for (int z = 0; z < 32; ++z)
                for (int x = 0; x < 32; ++x)
                {
                    MCChunk* chunk = region->chunks[z][x];
                    if (!chunk) continue;
                    if (mapDirty)
                    {
                        MCRect local(chunk->zPos * 16 - tileBounds.top,
                                     chunk->zPos * 16 + 16 - tileBounds.top,
                                     chunk->xPos * 16 - tileBounds.left,
                                     chunk->xPos * 16 + 16 - tileBounds.left);
                        chunk->FillBlockIDsWithDepth(*blocks,*depth,tileBounds,fDimension,exactDepth.data());
                        if (!fWorld->GenerateMapFromBlockIDBufferRect(fDimension,local))
                        {
                            fail("Block-color conversion failed for chunk " + std::to_string(chunk->xPos) +
                                 "," + std::to_string(chunk->zPos));
                            return;
                        }
                    }
                    if (bedrockDirty && !bedrock.ExportRenderableChunk(chunk,fDimension))
                    {
                        fail("Bedrock conversion failed for chunk " + std::to_string(chunk->xPos) +
                             "," + std::to_string(chunk->zPos));
                        return;
                    }
                    ++fChunksCompleted;
                }
            // Reject concurrent Java-world edits. A receipt must describe
            // precisely the bytes used to produce this cached region tile.
            bool stillReadable = false;
            const uint64_t finalHash = MCHashFileStream(source.path,stillReadable);
            if (!stillReadable || MCHexStream(finalHash) != hash)
            {
                fail("Java region changed during conversion: " + source.path);
                return;
            }
            // Commit a tile only when its entire source region has decoded and
            // converted successfully.  Source receipts are written *last*.
            if (mapDirty)
            {
                if (!markPending(tileX,tileZ)) { fail("Cannot journal changed-region tile."); return; }
                // Preserve the legacy authored depth/block/contour semantics
                // as independent region-aligned layers in Maps. Never blur
                // categorical block identifiers through the color pyramid.
                if (!fWorld->GenerateContours(fDimension) ||
                    !fWorld->GenerateColorContoursFromGrayContours(fDimension))
                {
                    fail("Existing CraftMaster contour renderer failed on region " + source.path);
                    return;
                }
                MCImageBuffer* contours=nullptr;
                MCImageBuffer* colorContours=nullptr;
                fWorld->GetWorkingContourBuffers(fDimension,contours,colorContours);
                if (!contours || !colorContours || !contours->pixels || !colorContours->pixels ||
                    !MCStreamWriteLayer(zoomifyRoot,"Depth",source.x,source.z,*depth) ||
                    !MCStreamWriteDepthY(depthYPath,exactDepth) ||
                    !MCStreamWriteLayer(zoomifyRoot,"BlockIDs",source.x,source.z,*blocks) ||
                    !MCStreamWriteLayer(zoomifyRoot,"Contour",source.x,source.z,*contours) ||
                    !MCStreamWriteLayer(zoomifyRoot,"ColorContours",source.x,source.z,*colorContours))
                {
                    fail("Unable to persist a region supporting map layer.");
                    return;
                }
                if (!MCStreamPNGAtomic(tilePath,*colorContours))
                {
                    fail("Unable to persist finished 512x512 tile: " + tilePath);
                    return;
                }
                bool tileHashOK = false;
                const uint64_t savedTileHash = MCHashFileStream(tilePath,tileHashOK);
                bool depthHashOK=false;
                const uint64_t savedDepthHash=MCHashFileStream(depthYPath,depthHashOK);
                if (!tileHashOK || !depthHashOK) { fail("Cannot validate completed cached base/depth tile."); return; }
                bool receiptChanged = false;
                if (!MCWriteTextAtomicLocal(receipt,
                        expectedPrefix + MCHexStream(savedTileHash) + ":" + MCHexStream(savedDepthHash) + "\n",receiptChanged))
                {
                    fail("Unable to commit per-region cache receipt."); return;
                }
                changedBase.insert(MCTileCoord(tileX,tileZ));
                liveDirtyBase.insert(MCTileCoord(tileX,tileZ));
                ++rerendered;
            }
            else ++reused;
            if (bedrockDirty) ++replacedBedrock;
            else ++reusedBedrock;
            if (!refreshLive(false)) { fail("Cannot refresh live ZFY pyramid."); return; }
            if (mapDirty) fWorld->UnloadMap();
            // Reclaim the completed region's decoded NBT before moving to the
            // next one. On glibc, release fragmented free malloc arenas back
            // to the OS periodically; multi-million-section worlds must not
            // grow RSS for each completed region.
            region.reset();
            if (!activeRegion(false)) { fail("Cannot clear active region POI."); return; }
#if defined(__GLIBC__)
            if ((reused + rerendered) % 8 == 0)
                malloc_trim(0);
#endif
        }
    // Handle region removal even if the world bounding rectangle did not
    // change; a deleted source must not leave an old colored base tile.
    const fs::path stateDir = fs::path(zoomifyRoot) / "RegionState";
    for (fs::directory_iterator it(stateDir,ec), end; !ec && it != end; it.increment(ec))
    {
        if (!it->is_regular_file() || it->path().extension() != ".txt") continue;
        int x=0,z=0;
        if (sscanf(it->path().filename().string().c_str(),"r.%d.%d.txt",&x,&z) != 2) continue;
        if (byCoord.find(MCTileCoord(x,z)) != byCoord.end()) continue;
        if (x>=minRX && x<=maxRX && z>=minRZ && z<=maxRZ)
        {
            const int tx=x-minRX,ty=z-minRZ;
            if (!markPending(tx,ty)) { fail("Cannot journal removed-region change."); return; }
            if (!MCStreamBlankTile(MCTilePathLocal(zoomifyRoot,levels,(int)levels.size()-1,tx,ty),512,512))
            {
                fail("Could not invalidate a deleted region tile."); return;
            }
            changedBase.insert(MCTileCoord(tx,ty));
            liveDirtyBase.insert(MCTileCoord(tx,ty));
        }
        fs::remove(MCStreamDepthYPath(zoomifyRoot,x,z),ec);
        if (ec) { fail("Failed to remove deleted-region signed depth."); return; }
        fs::remove(it->path(),ec);
        if (ec) { fail("Failed to remove deleted-region receipt."); return; }
    }
    if (!refreshLive(true)) { fail("Cannot finalize live ZFY pyramid."); return; }
    MCLog("STREAM base tiles: dirty=" + std::to_string(rerendered) +
          " clean=" + std::to_string(reused) +
          " affected=" + std::to_string(changedBase.size()) +
          " Bedrock replaced=" + std::to_string(replacedBedrock) +
          " Bedrock reused=" + std::to_string(reusedBedrock),fStatePath);

    fPhase = kRenderPhaseWritingFinalImages;
    MCLog("STREAM finalizing: packaging map tiles and PFF",fStatePath);
    bool changed = !changedBase.empty();
    bool propertyChanged = false;
    if (!MCStreamWriteProperties(zoomifyRoot,levels,propertyChanged))
    {
        fail("Zoomify ImageProperties.xml write failed."); return;
    }
    changed = changed || propertyChanged || geometryChanged;
    const std::string pffPath = zoomifyRoot + ".pff";
    if (!MCStreamPackPFF(zoomifyRoot,pffPath,levels,changed,fStatePath))
    {
        fail("Streaming PFF packaging or validation failed."); return;
    }
    for (const auto& layer : std::vector<std::pair<std::string,std::pair<int,std::string>>>{
             {"Depth",{2," Depth.png"}}, {"BlockIDs",{4," Block IDs.png"}},
             {"Contour",{2," Contour.png"}}, {"ColorContours",{4," Color Contours.png"}}})
    {
        const std::string output = fMapPathPartial + layer.second.second;
        if (changed || !fs::is_regular_file(output))
        {
            MCLog("STREAM finalizing: composing " + layer.first + " overview",fStatePath);
            if (!MCStreamLayerOverview(zoomifyRoot,layer.first,byCoord,
                    minRX,minRZ,(int)fullWidth,(int)fullHeight,layer.second.first,output))
            {
                fail("Could not compose genuine bounded map overview for layer " + layer.first);
                return;
            }
        }
    }
    // POI metadata is assembled from compact raw per-region summaries. Only
    // a dirty/missing region is decoded; preserve the original global merge.
    const std::string poiPath=fMapPathPartial+" POIs.json";
    std::ostringstream poiIndex;
    for (const auto& entry:poiReceipts)
        poiIndex << entry.first << ' ' << entry.second.fingerprint << '\n';
    const fs::path poiIndexPath=poiRoot/"Index.txt";
    std::string oldPOIIndex;
    if (poiDecoded || !fs::is_regular_file(poiPath) ||
        !MCStreamReadText(poiIndexPath.string(),oldPOIIndex) || oldPOIIndex!=poiIndex.str())
    {
        MCLog("STREAM finalizing: merging cached POI regions",fStatePath);
        fWorld->ResetPOICollections();
        std::vector<MCVillageEntityPoint> villagers,golems;
        for (const auto& entry:poiReceipts)
        {
            const auto& receipt=entry.second;
            std::string encoded;
            if (!MCStreamReadText(receipt.cache.string(),encoded) ||
                !fWorld->AppendRegionPOIs(encoded,receipt.fingerprint,villagers,golems))
            {
                // Damaged derived cache: repair this region only.
                std::string path=receipt.source,name=entry.first;
                int rx=0,rz=0;
                if (sscanf(name.c_str(),"r.%d.%d.mca",&rx,&rz)!=2 || !activeRegion(true,rx,rz))
                { fail("Cannot publish active POI recovery region: "+path); return; }
                std::unique_ptr<MCRegion> region(MCRegion::LoadRegion(path,name));
                if (!region) { fail("Cannot recover region POI cache: "+path); return; }
                encoded=MCWorld::EncodeRegionPOIs(*region,receipt.fingerprint);
                std::string finalEntities;
                bool terrainOK=false;
                const std::string finalTerrain=MCHexStream(MCHashFileStream(path,terrainOK));
                if (!terrainOK || !entityHash(path,finalEntities) ||
                    finalTerrain+":"+finalEntities!=receipt.fingerprint)
                { fail("Java region changed during POI recovery: "+path); return; }
                ++poiDecoded;
                if (poiReused) --poiReused;

                bool wrote=false;
                if (!fWorld->AppendRegionPOIs(encoded,receipt.fingerprint,villagers,golems) ||
                    !MCWriteTextAtomicLocal(receipt.cache.string(),encoded,wrote))
                { fail("Cannot recover region POI records: "+path); return; }
                if (!activeRegion(false)) { fail("Cannot clear active region POI."); return; }
            }
        }
        MCLog("STREAM finalizing: assigning village objects",fStatePath);
        fWorld->FinalizePOICollections(villagers,golems);
        MCLog("STREAM finalizing: writing world POI index",fStatePath);
        if (!fWorld->WriteCollectedPOIs(fMapPathPartial))
        { fail("Streaming POI export failed."); return; }
        bool indexChanged=false;
        if (!MCWriteTextAtomicLocal(poiIndexPath.string(),poiIndex.str(),indexChanged))
        { fail("Cannot commit POI index."); return; }
    }
    if(bedrockNeedsExport) {
        std::string poiData;
        if(!MCStreamReadText(poiPath,poiData)) { fail("Cannot read Terminal placement source."); return; }
        rapidjson::Document doc; doc.Parse(poiData.c_str());
        if(!doc.IsObject() || !doc.HasMember("terminals") || !doc["terminals"].IsArray()) { fail("Invalid Terminal placement source."); return; }
        std::ostringstream seeds; seeds << "["; bool firstSeed=true;
        for(const auto& t:doc["terminals"].GetArray()) {
            if(!t.IsObject()||!t.HasMember("placed")||!t["placed"].IsBool()||!t["placed"].GetBool()) continue;
            if(!t.HasMember("size")||!t["size"].IsString()) { fail("Invalid Terminal size."); return; }
            const std::string size=t["size"].GetString();
            static const std::set<std::string> sizes={"1","2","3","4","sm","med","lg","xl"};
            if(!sizes.count(size)) { fail("Unknown Terminal size."); return; }
            for(const char* k:{"x","y","z","dx","dz"}) if(!t.HasMember(k)||!t[k].IsInt()) { fail("Invalid Terminal anchor."); return; }
            if(std::abs(t["dx"].GetInt())+std::abs(t["dz"].GetInt())!=1) { fail("Invalid Terminal facing."); return; }
            seeds << (firstSeed?"":",") << "{\"size\":\"" << size << "\",\"x\":" << t["x"].GetInt() << ",\"y\":" << t["y"].GetInt() << ",\"z\":" << t["z"].GetInt() << ",\"dx\":" << t["dx"].GetInt() << ",\"dz\":" << t["dz"].GetInt() << "}";
            firstSeed=false;
        }
        seeds << "]\n"; bool seedChanged=false;
        if(!MCWriteTextAtomicLocal((fs::path(bedrockWorking)/("cinterforge-terminal-import-"+std::to_string(int(fDimension))+".json")).string(),seeds.str(),seedChanged)) { fail("Cannot write converted Terminal placements."); return; }
    }
    MCLog("POI regions: decoded="+std::to_string(poiDecoded)+" reused="+std::to_string(poiReused),fStatePath);
    // Zoomify is the sole map output. Only copy its coarsest (at most
    // 512x512) tile as the Bedrock world-icon thumbnail. Never assemble or
    // publish a full-world PNG alongside the incremental ZFY tile pyramid.
    const std::string overview = MCTilePathLocal(zoomifyRoot,levels,0,0,0);
    const fs::path thumb = fMapPathPartial + " Thumbnail.png";
    if (changed || !fs::is_regular_file(thumb))
    {
        const fs::path pending = thumb.string() + ".part";
        fs::copy_file(overview,pending,fs::copy_options::overwrite_existing,ec);
        if (ec) { fail("Cannot create bounded Bedrock thumbnail."); return; }
#ifdef WIN32
        fs::remove(thumb,ec);
        ec.clear();
#endif
        fs::rename(pending,thumb,ec);
        if (ec) { fail("Cannot publish Bedrock thumbnail."); return; }
    }
    // Clean up the former composite preview for an older cached run.
    const fs::path obsoleteWorldMap = fMapPathPartial + " World Map.png";
    fs::remove(obsoleteWorldMap,ec);
    if (ec) { fail("Cannot remove obsolete world-map PNG."); return; }
    // Geometry/manifest becomes authoritative only after all pyramid tiles
    // and the PFF have been verified, never after a partial pyramid.
    bool changedGeometry = false;
    if (!MCWriteTextAtomicLocal(geometryPath,geometry + "\n",changedGeometry))
    {
        fail("Could not commit completed tile geometry."); return;
    }

    // Clear the journal only after the complete pyramid and packed PFF have
    // both passed validation, and all map overviews/geometry are committed.
    // A crash at any earlier point is restart-safe.
    for (fs::directory_iterator it(pendingRoot,ec),end; !ec && it!=end; it.increment(ec))
    {
        if (it->path().extension() != ".dirty") continue;
        fs::remove(it->path(),ec);
        if (ec) { fail("Cannot clear completed pyramid journal."); return; }
    }
    if (ec) { fail("Cannot enumerate completed pyramid journal."); return; }

    MCLog("STREAM finalizing: committing map artifacts",fStatePath);
    if (bedrockNeedsExport) bedrock.ReportEntityDiagnostics(fStatePath);
    if (last)
    {
        MCBedrockSnapshotLocal finalSource;
        if (!MCStreamCurrentBedrockSnapshot(finalSource) || finalSource.regions!=currentBedrock.regions ||
            finalSource.levelHash!=currentBedrock.levelHash || finalSource.signature!=currentBedrock.signature)
        { fail("Java world changed during conversion; close Minecraft and retry."); return; }
        if (!mapOnly && snapshotValid)
        {
            // Removed Java regions must delete their old LevelDB chunks,
            // including regions in dimensions no longer present in source.
            for (const auto& oldRegion : previousBedrock.regions)
                if (currentBedrock.regions.find(oldRegion.first)==currentBedrock.regions.end())
                {
                    size_t removedRecords=0;
                    const int dim=std::get<0>(oldRegion.first);
                    const int rx=std::get<1>(oldRegion.first);
                    const int rz=std::get<2>(oldRegion.first);
                    if (!bedrock.RemoveExportedRegion(rx,rz,dim,removedRecords))
                    { fail("Could not delete Bedrock chunks from removed Java region."); return; }
                    MCLog("BEDROCK deleted source region " + std::to_string(dim) + ":" +
                          std::to_string(rx) + "," + std::to_string(rz) +
                          " records=" + std::to_string(removedRecords),fStatePath);
                }
        }
        if (bedrockNeedsExport)
        {
            MCLog("STREAM finalizing: packaging Bedrock world",fStatePath);
            if (!bedrock.PackageToMCWorld(bedrockArchive,fStatePath))
            { fail("Bedrock mcworld packaging failed."); return; }
            bool archiveHashOK=false;
            currentBedrock.archiveHash=MCHexStream(MCHashFileStream(bedrockArchive,archiveHashOK));
            if (!archiveHashOK || !MCStreamWriteBedrockSnapshot(snapshotPath,currentBedrock))
            { fail("Could not commit verified Bedrock archive cache manifest."); return; }
        }
        else if (!mapOnly)
        {
            currentBedrock.archiveHash=previousBedrock.archiveHash;
            if (!MCStreamWriteBedrockSnapshot(snapshotPath,currentBedrock))
            { fail("Could not refresh Bedrock source provenance."); return; }
            MCLog("BEDROCK unchanged: retained verified .mcworld without repackaging.",fStatePath);
        }
    }
    // The public thumbnail comes from the Overworld. Promote it only after
    // the final dimension and archive packaging succeeded, so a later-dimension
    // failure cannot update one public product while leaving another old.
    if (last)
    {
        std::string overworldPartial,overworldName;
        GetMapPNGPath(fWorldFolderName,kDimensionOverworld,overworldPartial,overworldName);
        const fs::path sourceThumb=overworldPartial+" Thumbnail.png";
        const fs::path destThumb=worldOutput/(exportName+".png");
        if (!fs::is_regular_file(sourceThumb))
        { fail("Overworld thumbnail missing from working Maps output."); return; }
        bool leftOK=false,rightOK=false;
        const uint64_t leftHash=MCHashFileStream(sourceThumb.string(),leftOK);
        const uint64_t rightHash=MCHashFileStream(destThumb.string(),rightOK);
        if (!leftOK) { fail("Cannot validate rendered world thumbnail."); return; }
        if (!rightOK || leftHash!=rightHash ||
            fs::file_size(sourceThumb)!=fs::file_size(destThumb))
        {
            const fs::path pending=destThumb.string()+".part";
            fs::copy_file(sourceThumb,pending,fs::copy_options::overwrite_existing,ec);
            if (ec) { fail("Cannot stage world thumbnail."); return; }
#ifdef WIN32
            fs::remove(destThumb,ec); ec.clear();
#endif
            fs::rename(pending,destThumb,ec);
            if (ec) { fail("Cannot publish world thumbnail."); return; }
        }
    }
    if (!activeRegion(false)) { fail("Cannot finalize live region POIs."); return; }
    if (!MCWriteTextAtomicLocal(liveStatus.string(),"complete\n",statusChanged))
    { fail("Cannot finalize live ZFY status."); return; }
    MCLog("STREAM done: regions=" + std::to_string(regions.size()) +
          " reused=" + std::to_string(reused) +
          " rendered=" + std::to_string(rerendered) +
          " PFF=" + pffPath, fStatePath);
    fPhase = kRenderPhaseDone;
    fRunning = false;
}
