//
//  CraftMaster
//
//  Copyright (c) 2015 falco. All rights reserved.
//

#include "CraftMaster/Core/CraftMaster.h"
#include "CraftMaster/Core/CraftMasterTypes.h"
#include "CraftMaster/Assets/CraftMasterDirectory.h"
#include "CraftMaster/Assets/CraftMasterImageLoader.h"
#include "CraftMaster/FormatSupport/minecraft/MCLevel.h"
#include "CraftMaster/FormatSupport/minecraft/MCContourMap.h"
#include "CraftMaster/FormatSupport/minecraft/MCSchematic.h"
#include "CraftMaster/FormatSupport/minecraft/MCWorld.h"
#include "CraftMaster/FormatSupport/minecraft/MCPlayers.h"
#include "CraftMaster/Assets/CraftMasterZip.h"

#include <stdio.h>
#include <stdlib.h>

#include <vector>
#include <algorithm>
#include <sstream>
#include <iomanip>
#include <limits>
#include <memory>
#include <locale>
#include <filesystem>
#include <cmath>
#include <ctime>
#include <numeric>
#include <tuple>
#include <fstream>
#include "CraftMaster/FormatSupport/rapidjson/include/rapidjson/document.h"
#if defined(__GLIBC__)
#include <malloc.h>
#endif

std::string JSONEscape(const std::string &s)
{
    std::string out;
    out.reserve(s.size() + 16);

    for (size_t i = 0; i < s.size(); ++i)
    {
        unsigned char c = (unsigned char)s[i];
        switch (c)
        {
        case '\"':
            out += "\\\"";
            break;
        case '\\':
            out += "\\\\";
            break;
        case '\b':
            out += "\\b";
            break;
        case '\f':
            out += "\\f";
            break;
        case '\n':
            out += "\\n";
            break;
        case '\r':
            out += "\\r";
            break;
        case '\t':
            out += "\\t";
            break;
        default:
            if (c < 0x20)
            {
                char buf[8];
                sprintf(buf, "\\u%04x", (unsigned int)c);
                out += buf;
            }
            else
            {
                out += (char)c;
            }
            break;
        }
    }

    return out;
}

static std::string ComponentText(const rapidjson::Value& node, unsigned depth=0)
{
    if (depth>32) return {};
    if (node.IsString()) return std::string(node.GetString(),node.GetStringLength());
    std::string text;
    if (node.IsArray()) for (const auto& child:node.GetArray()) text+=ComponentText(child,depth+1);
    if (node.IsObject()) {
        if (node.HasMember("text")) text+=ComponentText(node["text"],depth+1);
        if (node.HasMember("extra")) text+=ComponentText(node["extra"],depth+1);
    }
    return text;
}
static std::string ExtractTextComponentString(const std::string &raw)
{
    if (raw.empty() || raw=="null") return {};
    rapidjson::Document doc; doc.Parse(raw.c_str());
    if (!doc.HasParseError() && (doc.IsObject() || doc.IsArray() || doc.IsString())) return ComponentText(doc);
    return raw;
}

static std::string GetSignLine(MCSign *signObject, int index)
{
    if (!signObject || index < 0 || index > 3)
        return "";

    return ExtractTextComponentString(signObject->text[index]);
}

static std::string MakeSignString(MCSign *signObject)
{
    std::string signString;

    for (int i = 0; i < 4; ++i)
    {
        std::string line = GetSignLine(signObject, i);
        if (line.empty())
            continue;

        if (!signString.empty())
            signString += " ";

        signString += line;
    }

    return signString;
}

MCWorld::MCWorld()
{
    fLevel = NULL;
    fOverworldImage.pixels = NULL;
    fNetherImage.pixels = NULL;
    fEndImage.pixels = NULL;
    fOverworldDepth.pixels = NULL;
    fNetherDepth.pixels = NULL;
    fEndDepth.pixels = NULL;
    fOverworldBlockIDs.pixels = NULL;
    fEndBlockIDs.pixels = NULL;
    fOverworldContour.pixels = NULL;
    fNetherContour.pixels = NULL;
    fEndContour.pixels = NULL;
    fOverworldContourColor.pixels = NULL;
    fNetherContourColor.pixels = NULL;
    fEndContourColor.pixels = NULL;
    fFormat = kMCFormatJava;

    memset(&fOverworldImage, 0, sizeof(MCImageBuffer));
    memset(&fNetherImage, 0, sizeof(MCImageBuffer));
    memset(&fEndImage, 0, sizeof(MCImageBuffer));
    memset(&fOverworldDepth, 0, sizeof(MCImageBuffer));
    memset(&fNetherDepth, 0, sizeof(MCImageBuffer));
    memset(&fEndDepth, 0, sizeof(MCImageBuffer));
    memset(&fOverworldBlockIDs, 0, sizeof(MCImageBuffer));
    memset(&fNetherBlockIDs, 0, sizeof(MCImageBuffer));
    memset(&fEndBlockIDs, 0, sizeof(MCImageBuffer));
    // memset(&fOverworldGrid, 0, sizeof(MCImageBuffer));
    // memset(&fNetherGrid, 0, sizeof(MCImageBuffer));
    // memset(&fEndGrid, 0, sizeof(MCImageBuffer));
    memset(&fOverworldContour, 0, sizeof(MCImageBuffer));
    memset(&fNetherContour, 0, sizeof(MCImageBuffer));
    memset(&fEndContour, 0, sizeof(MCImageBuffer));
    memset(&fOverworldContourColor, 0, sizeof(MCImageBuffer));
    memset(&fNetherContourColor, 0, sizeof(MCImageBuffer));
    memset(&fEndContourColor, 0, sizeof(MCImageBuffer));
    memset(&fOverworldMapBounds, 0, sizeof(MCRect));
    memset(&fNetherMapBounds, 0, sizeof(MCRect));
    memset(&fEndMapBounds, 0, sizeof(MCRect));

    UnloadMap();
}

MCWorld::~MCWorld()
{
    UnloadRegions();
    UnloadMap();

    if (fLevel)
        delete fLevel;
    fLevel = NULL;

    ResetPOICollections();
}

void MCWorld::UnloadRegions()
{
    for (size_t i = 0; i < fRegionList.size(); i++)
        delete fRegionList[i];

    fRegionList.clear();
}

void MCWorld::CreateDefaultWorld(std::string worldName)
{
    std::string minecraftSavesPath;
    GetMinecraftSavesPath(minecraftSavesPath);

    fWorldFolderPath = minecraftSavesPath + worldName;
    fName = worldName;

    fLevel = new MCLevel();
    if (fLevel)
        fLevel->CreateDefaultLevel((char *)worldName.c_str());

    for (int i = -1; i < 1; i++)
    {
        for (int j = -1; j < 1; j++)
        {
            MCRegion *region = new MCRegion();
            if (region)
            {
                region->CreateRegion(i, j);
                fRegionList.push_back(region);
            }
        }
    }
}

int MCWorld::Write()
{
    MCCreateDirectory(fWorldFolderPath);

    std::string regionPathSegment("/region");

    std::string regionDirectoryPath = fWorldFolderPath + regionPathSegment;
    MCCreateDirectory(regionDirectoryPath);

    std::string levelFileName("/level.dat");
    std::string levelPath = fWorldFolderPath + levelFileName;

    if (fLevel)
        fLevel->Write((char *)levelPath.c_str());

    for (size_t r = 0; r < fRegionList.size(); r++)
    {
        std::string separator("/");
        std::string fileName;
        fRegionList[r]->GetFileName(fileName);
        std::string regionFilePath = regionDirectoryPath + separator + fileName;
        fRegionList[r]->Write((char *)regionFilePath.c_str());
    }
    return 0;
}

int MCWorld::LoadLevel(char *path, std::string folderName, MCDimension)
{
    if (!path)
        return 1;

    std::string tempString(path);
    fWorldFolderPath = tempString;

    // Load fLevel
    std::string levelFileName("/level.dat");
    std::string levelPath = fWorldFolderPath + levelFileName;

    if (fLevel)
        delete fLevel;

    fLevel = new MCLevel();
    if (fLevel->Read((char *)levelPath.c_str()))
    {
        delete fLevel;
        fLevel = NULL;
        return 1;
    }
    fLevel->GetWorldName(fName);
    fFolderName = folderName;

    UnloadRegions();
    return 0;
}

int MCWorld::LoadWorld(char *path, std::string folderName, MCDimension dim)
{
    if (!path)
        return 1;

    LoadLevel(path, folderName, dim);

    std::string regionPartialPath;
    GetJavaRegionPath(dim, regionPartialPath);

    // std::string regionPartialPath("/DIM-1/region/");

    std::string separator("/");
    fRegionFolderPath = fWorldFolderPath + separator + regionPartialPath;

    std::vector<std::string> regionPathList;
    GetDirectoryListing(fRegionFolderPath, regionPathList);
    if (!regionPathList.size())
    {
        delete fLevel;
        fLevel = NULL;
        return 1;
    }

    for (size_t r = 0; r < regionPathList.size(); r++)
    {
        std::string mapPathPartial, mapNamePart;
        GetMapPNGPath(folderName, dim, mapPathPartial, mapNamePart);
        std::string statePath = mapPathPartial + " Map State.txt";
        std::string progress_message = std::string("Loading Region ") + regionPathList[r];
        MCLog(progress_message, statePath);

        std::string filePath = fRegionFolderPath + separator + regionPathList[r];
        MCRegion *region = MCRegion::LoadRegion(filePath, regionPathList[r]);

        if (region)
            fRegionList.push_back(region);
    }

    if (!fRegionList.size())
    {
        delete fLevel;
        fLevel = NULL;
        return 1;
    }

    return 0;
}

static std::string MCGetParentPath(const std::string &path)
{
    size_t pos = path.find_last_of("/\\");
    if (pos == std::string::npos)
        return "";
    return path.substr(0, pos);
}

static std::string MCJoinLocalPath(const std::string &a, const std::string &b)
{
    if (a.empty())
        return b;

    char last = a[a.size() - 1];
    if (last == '/' || last == '\\')
        return a + b;

#if WIN32
    return a + "\\" + b;
#else
    return a + "/" + b;
#endif
}

static bool MCStringEndsWithLocal(const std::string &value, const std::string &suffix)
{
    if (suffix.size() > value.size())
        return false;
    return value.compare(value.size() - suffix.size(), suffix.size(), suffix) == 0;
}

static std::string MCDeriveMapThumbnailPath(const std::string &worldMapPath)
{
    const std::string suffix = " World Map.png";
    if (MCStringEndsWithLocal(worldMapPath, suffix))
        return worldMapPath.substr(0, worldMapPath.size() - suffix.size()) + " Thumbnail.png";

    std::string folder = MCGetParentPath(worldMapPath);
    if (folder.empty())
        return "";

    return MCJoinLocalPath(folder, "Thumbnail.png");
}

static std::string MCDeriveMapColorContoursPath(const std::string &worldMapPath)
{
    const std::string suffix = " World Map.png";
    if (MCStringEndsWithLocal(worldMapPath, suffix))
        return worldMapPath.substr(0, worldMapPath.size() - suffix.size()) + " Color Contours.png";

    std::string folder = MCGetParentPath(worldMapPath);
    if (folder.empty())
        return "";

    return MCJoinLocalPath(folder, "Color Contours.png");
}

static bool MCAllocateRGBAImage(MCImageBuffer &image, int width, int height)
{
    memset(&image, 0, sizeof(MCImageBuffer));

    if (width <= 0 || height <= 0)
        return false;

    image.imageSize.h = width;
    image.imageSize.v = height;
    image.channels = 4;
    image.bitsPerPixel = 8;
    image.rowBytes = width * 4;

    const long bytesToAllocate = (long)image.rowBytes * (long)image.imageSize.v;
    image.pixels = new unsigned char[bytesToAllocate];
    if (!image.pixels)
        return false;

    memset(image.pixels, 0, bytesToAllocate);
    image.opaqueBounds.left = 0;
    image.opaqueBounds.top = 0;
    image.opaqueBounds.right = width;
    image.opaqueBounds.bottom = height;
    return true;
}

static void MCFreeImageBufferLocal(MCImageBuffer &image)
{
    if (image.pixels)
        delete[] image.pixels;
    memset(&image, 0, sizeof(MCImageBuffer));
}

static bool MCLoadPNGImageLocal(const std::string &path, MCImageBuffer &image)
{
    memset(&image, 0, sizeof(MCImageBuffer));

    if (path.empty() || !FileExists(path))
        return false;

    FILE *pngFile = fopen(path.c_str(), "rb");
    if (!pngFile)
        return false;

    long fileWidth = 0;
    long fileHeight = 0;
    long channels = 0;
    ReadPNG(pngFile, &image.pixels, fileWidth, fileHeight, channels);
    fclose(pngFile);

    if (!image.pixels || fileWidth <= 0 || fileHeight <= 0 || channels <= 0)
    {
        MCFreeImageBufferLocal(image);
        return false;
    }

    image.imageSize.h = (int)fileWidth;
    image.imageSize.v = (int)fileHeight;
    image.channels = (int)channels;
    image.bitsPerPixel = 8;
    image.rowBytes = image.imageSize.h * image.channels;
    image.opaqueBounds.left = 0;
    image.opaqueBounds.top = 0;
    image.opaqueBounds.right = image.imageSize.h;
    image.opaqueBounds.bottom = image.imageSize.v;
    return true;
}

static bool MCFindWorldIconPNGLocal(const std::string &worldFolderPath,
                                    const std::string &worldMapPath,
                                    std::string &outIconPath)
{
    outIconPath.clear();

    std::string dimensionFolder = MCGetParentPath(worldMapPath);
    std::string mapWorldFolder = MCGetParentPath(dimensionFolder);

    std::vector<std::string> candidates;
    if (!mapWorldFolder.empty())
    {
        candidates.push_back(MCJoinLocalPath(mapWorldFolder, "World Icon.png"));
        candidates.push_back(MCJoinLocalPath(mapWorldFolder, "icon.png"));
        candidates.push_back(MCJoinLocalPath(mapWorldFolder, "world_icon.png"));
        candidates.push_back(MCJoinLocalPath(mapWorldFolder, "World Icon.jpeg"));
        candidates.push_back(MCJoinLocalPath(mapWorldFolder, "world_icon.jpeg"));
    }

    if (!worldFolderPath.empty())
    {
        candidates.push_back(MCJoinLocalPath(worldFolderPath, "icon.png"));
        candidates.push_back(MCJoinLocalPath(worldFolderPath, "World Icon.png"));
        candidates.push_back(MCJoinLocalPath(worldFolderPath, "world_icon.png"));
        candidates.push_back(MCJoinLocalPath(worldFolderPath, "World Icon.jpeg"));
        candidates.push_back(MCJoinLocalPath(worldFolderPath, "world_icon.jpeg"));
    }

    for (size_t i = 0; i < candidates.size(); ++i)
    {
        if (FileExists(candidates[i]))
        {
            outIconPath = candidates[i];
            return true;
        }
    }

    return false;
}

static bool MCFindMapFallbackHelpImageLocal(std::string &outHelpPath)
{
    outHelpPath.clear();

    std::string wwwPath;
    GetCurrentWWWPath(wwwPath);

    std::vector<std::string> candidates;
    if (!wwwPath.empty())
    {
        candidates.push_back(MCJoinLocalPath(wwwPath, "Assets/Images/Help.png"));
        candidates.push_back(MCJoinLocalPath(wwwPath, "static/Assets/Images/Help.png"));
    }

    candidates.push_back("./Assets/Images/Help.png");
    candidates.push_back("Assets/Images/Help.png");
    candidates.push_back("CinterForge/CinterForgeWebApp/static/Assets/Images/Help.png");

    for (size_t i = 0; i < candidates.size(); ++i)
    {
        std::string path = candidates[i];
        ResolvePath(path);
        if (FileExists(path))
        {
            outHelpPath = path;
            return true;
        }
    }

    return false;
}

static void MCGetDimensionPlaceholderStyle(MCDimension dim,
                                           unsigned char &borderR,
                                           unsigned char &borderG,
                                           unsigned char &borderB,
                                           unsigned char &tintR,
                                           unsigned char &tintG,
                                           unsigned char &tintB,
                                           int &tintAlpha)
{
    borderR = 64;
    borderG = 128;
    borderB = 255;
    tintR = 0;
    tintG = 0;
    tintB = 0;
    tintAlpha = 0;

    if (dim == kDimensionNether)
    {
        borderR = 220;
        borderG = 48;
        borderB = 36;
        tintR = 150;
        tintG = 24;
        tintB = 20;
        tintAlpha = 82;
    }
    else if (dim == kDimensionEnd)
    {
        borderR = 165;
        borderG = 82;
        borderB = 230;
        tintR = 92;
        tintG = 36;
        tintB = 140;
        tintAlpha = 82;
    }
}

static void MCPutPixelRGBA(MCImageBuffer &image, int x, int y,
                           unsigned char r, unsigned char g, unsigned char b, unsigned char a)
{
    if (!image.pixels || x < 0 || y < 0 || x >= image.imageSize.h || y >= image.imageSize.v)
        return;

    unsigned char *p = image.pixels + y * image.rowBytes + x * image.channels;
    p[0] = r;
    if (image.channels > 1)
        p[1] = g;
    if (image.channels > 2)
        p[2] = b;
    if (image.channels > 3)
        p[3] = a;
}

static void MCBlendPixelRGBA(MCImageBuffer &image, int x, int y,
                             unsigned char r, unsigned char g, unsigned char b, unsigned char a)
{
    if (!image.pixels || x < 0 || y < 0 || x >= image.imageSize.h || y >= image.imageSize.v)
        return;

    unsigned char *p = image.pixels + y * image.rowBytes + x * image.channels;
    int invA = 255 - (int)a;

    p[0] = (unsigned char)(((int)p[0] * invA + (int)r * (int)a) / 255);
    if (image.channels > 1)
        p[1] = (unsigned char)(((int)p[1] * invA + (int)g * (int)a) / 255);
    if (image.channels > 2)
        p[2] = (unsigned char)(((int)p[2] * invA + (int)b * (int)a) / 255);
    if (image.channels > 3)
        p[3] = 255;
}

static void MCFillPlaceholderBackground(MCImageBuffer &image, MCDimension dim)
{
    unsigned char borderR, borderG, borderB, tintR, tintG, tintB;
    int tintAlpha = 0;
    MCGetDimensionPlaceholderStyle(dim, borderR, borderG, borderB, tintR, tintG, tintB, tintAlpha);

    for (int y = 0; y < image.imageSize.v; ++y)
    {
        for (int x = 0; x < image.imageSize.h; ++x)
        {
            int checker = ((x / 32) + (y / 32)) & 1;
            unsigned char base = checker ? 46 : 34;
            MCPutPixelRGBA(image, x, y, base, base, base, 255);

            if (tintAlpha > 0)
                MCBlendPixelRGBA(image, x, y, tintR, tintG, tintB, (unsigned char)tintAlpha);
        }
    }
}

static void MCDrawPlaceholderBorder(MCImageBuffer &image, MCDimension dim, int thickness)
{
    unsigned char borderR, borderG, borderB, tintR, tintG, tintB;
    int tintAlpha = 0;
    MCGetDimensionPlaceholderStyle(dim, borderR, borderG, borderB, tintR, tintG, tintB, tintAlpha);

    if (thickness < 2)
        thickness = 2;

    for (int y = 0; y < image.imageSize.v; ++y)
    {
        for (int x = 0; x < image.imageSize.h; ++x)
        {
            if (x < thickness || y < thickness || x >= image.imageSize.h - thickness || y >= image.imageSize.v - thickness)
                MCPutPixelRGBA(image, x, y, borderR, borderG, borderB, 255);
        }
    }
}

static void MCDrawScaledIconCentered(MCImageBuffer &dest, const MCImageBuffer &icon)
{
    if (!dest.pixels || !icon.pixels || icon.imageSize.h <= 0 || icon.imageSize.v <= 0)
        return;

    int shorter = dest.imageSize.h < dest.imageSize.v ? dest.imageSize.h : dest.imageSize.v;
    int target = (int)((double)shorter * 0.46);
    if (target < 96 && shorter >= 128)
        target = 96;
    if (target > 1024)
        target = 1024;
    if (target > shorter - 24)
        target = shorter - 24;
    if (target <= 0)
        return;

    int targetW = target;
    int targetH = (int)((double)targetW * (double)icon.imageSize.v / (double)icon.imageSize.h);
    if (targetH > target)
    {
        targetH = target;
        targetW = (int)((double)targetH * (double)icon.imageSize.h / (double)icon.imageSize.v);
    }

    if (targetW <= 0 || targetH <= 0)
        return;

    int left = (dest.imageSize.h - targetW) / 2;
    int top = (dest.imageSize.v - targetH) / 2;

    for (int y = 0; y < targetH; ++y)
    {
        int srcY = (int)((long long)y * icon.imageSize.v / targetH);
        if (srcY < 0)
            srcY = 0;
        if (srcY >= icon.imageSize.v)
            srcY = icon.imageSize.v - 1;

        for (int x = 0; x < targetW; ++x)
        {
            int srcX = (int)((long long)x * icon.imageSize.h / targetW);
            if (srcX < 0)
                srcX = 0;
            if (srcX >= icon.imageSize.h)
                srcX = icon.imageSize.h - 1;

            unsigned char *src = icon.pixels + srcY * icon.rowBytes + srcX * icon.channels;
            unsigned char r = src[0];
            unsigned char g = icon.channels > 1 ? src[1] : src[0];
            unsigned char b = icon.channels > 2 ? src[2] : src[0];
            unsigned char a = icon.channels > 3 ? src[3] : 255;

            MCBlendPixelRGBA(dest, left + x, top + y, r, g, b, a);
        }
    }
}

static bool MCWriteMapThumbnailFromImage(const std::string &thumbnailPath, const MCImageBuffer &source)
{
    if (thumbnailPath.empty() || !source.pixels || source.imageSize.h <= 0 || source.imageSize.v <= 0)
        return false;

    int maxDim = source.imageSize.h > source.imageSize.v ? source.imageSize.h : source.imageSize.v;
    int thumbW = source.imageSize.h;
    int thumbH = source.imageSize.v;

    if (maxDim > 512)
    {
        thumbW = (int)((long long)source.imageSize.h * 512 / maxDim);
        thumbH = (int)((long long)source.imageSize.v * 512 / maxDim);
    }

    if (thumbW <= 0)
        thumbW = 1;
    if (thumbH <= 0)
        thumbH = 1;

    MCImageBuffer thumb;
    if (!MCAllocateRGBAImage(thumb, thumbW, thumbH))
        return false;

    for (int y = 0; y < thumbH; ++y)
    {
        int srcY = (int)((long long)y * source.imageSize.v / thumbH);
        if (srcY >= source.imageSize.v)
            srcY = source.imageSize.v - 1;

        for (int x = 0; x < thumbW; ++x)
        {
            int srcX = (int)((long long)x * source.imageSize.h / thumbW);
            if (srcX >= source.imageSize.h)
                srcX = source.imageSize.h - 1;

            unsigned char *src = source.pixels + srcY * source.rowBytes + srcX * source.channels;
            unsigned char r = src[0];
            unsigned char g = source.channels > 1 ? src[1] : src[0];
            unsigned char b = source.channels > 2 ? src[2] : src[0];
            unsigned char a = source.channels > 3 ? src[3] : 255;
            MCPutPixelRGBA(thumb, x, y, r, g, b, a);
        }
    }

    long err = WritePNG((char *)thumbnailPath.c_str(), thumb);
    MCFreeImageBufferLocal(thumb);
    return err == 0;
}

bool MCWorld::WriteEmptyWorldMapPNG(std::string filePath, MCDimension dim)
{
    MCRect worldBounds(0, 0, 0, 0);
    GetMapBounds(worldBounds, dim, fFolderName);

    const int width = (int)(worldBounds.right - worldBounds.left);
    const int height = (int)(worldBounds.bottom - worldBounds.top);

    if (width <= 0 || height <= 0)
        return false;

    MCImageBuffer placeholderImage;
    if (!MCAllocateRGBAImage(placeholderImage, width, height))
        return false;

    MCFillPlaceholderBackground(placeholderImage, dim);

    std::string iconPath;
    MCImageBuffer iconImage;
    bool didDrawIcon = false;

    if (MCFindWorldIconPNGLocal(fWorldFolderPath, filePath, iconPath) && MCLoadPNGImageLocal(iconPath, iconImage))
    {
        MCDrawScaledIconCentered(placeholderImage, iconImage);
        MCFreeImageBufferLocal(iconImage);
        didDrawIcon = true;
    }

    if (!didDrawIcon)
    {
        std::string helpImagePath;
        if (MCFindMapFallbackHelpImageLocal(helpImagePath) && MCLoadPNGImageLocal(helpImagePath, iconImage))
        {
            MCDrawScaledIconCentered(placeholderImage, iconImage);
            MCFreeImageBufferLocal(iconImage);
            didDrawIcon = true;
        }
    }

    int borderThickness = width < height ? width : height;
    borderThickness = borderThickness / 96;
    if (borderThickness < 3)
        borderThickness = 3;
    if (borderThickness > 18)
        borderThickness = 18;
    MCDrawPlaceholderBorder(placeholderImage, dim, borderThickness);

    long err = WritePNG((char *)filePath.c_str(), placeholderImage);

    if (err == 0)
    {
        // The Forge/card runtime reads the same normal map artifact names for
        // placeholders and completed renders. Keep these files present so the
        // front end never needs special missing-image branches.
        std::string colorContoursPath = MCDeriveMapColorContoursPath(filePath);
        if (!colorContoursPath.empty())
            WritePNG((char *)colorContoursPath.c_str(), placeholderImage);

        std::string thumbnailPath = MCDeriveMapThumbnailPath(filePath);
        if (!thumbnailPath.empty())
            MCWriteMapThumbnailFromImage(thumbnailPath, placeholderImage);
    }

    MCFreeImageBufferLocal(placeholderImage);
    return err == 0;
}

void MCWorld::CalculateWorldBounds(MCRect &worldBounds, MCDimension dim, std::string levelName)
{
    worldBounds.left = 0;
    worldBounds.top = 0;
    worldBounds.right = 0;
    worldBounds.bottom = 0;

    int minX = 99999999;
    int maxX = -99999999;
    int minZ = 99999999;
    int maxZ = -99999999;
    bool foundOne = false;

    int x = 0;
    int z = 0;

    if (levelName == "")
        levelName = fFolderName;

    std::string worldFolderPathString = fWorldFolderPath;

    if (worldFolderPathString == "")
    {
        std::string minecraftSavesPath;
        GetMinecraftSavesPath(minecraftSavesPath);
        worldFolderPathString = minecraftSavesPath + levelName;
    }

    std::string regionPartialPath;
    GetJavaRegionPath(dim, regionPartialPath);

    std::string separator("/");
#if WIN32
    separator = "\\";
#endif

    std::string regionFolderPath = worldFolderPathString + separator + regionPartialPath;

    std::vector<std::string> regionPathList;
    GetDirectoryListing(regionFolderPath, regionPathList);
    if (!regionPathList.size())
        return;

    for (size_t r = 0; r < regionPathList.size(); r++)
    {
        std::string regionPath = regionFolderPath + separator + regionPathList[r];

        if (!ScanPathForRegionXZ(regionPath, x, z))
            continue;

        if (x < minX)
            minX = x;
        if (x > maxX)
            maxX = x;
        if (z < minZ)
            minZ = z;
        if (z > maxZ)
            maxZ = z;
        foundOne = true;
    }

    if (!foundOne)
        return;

    worldBounds.left = (minX * 32) * 16;
    worldBounds.right = ((maxX + 1) * 32) * 16;
    worldBounds.top = (minZ * 32) * 16;
    worldBounds.bottom = ((maxZ + 1) * 32) * 16;
}

bool MCWorld::GenerateGrid(MCDimension)
{
    /*GetCraftMasterContours()->ReadGridJSON();

    MCRect worldBounds(0,0,0,0);
    CalculateWorldBounds(worldBounds, dim, fFolderName);
    if(worldBounds.right-worldBounds.left == 0 ||
        worldBounds.bottom-worldBounds.top == 0)
        return;

    MCImageBuffer blockIDImage;
    GetBlockIDImage(dim, blockIDImage);

     //Grid Image
    MCImageBuffer gridImage;
    gridImage.opaqueBounds = blockIDImage.opaqueBounds;
    gridImage.imageSize.h = worldBounds.right-worldBounds.left;
    gridImage.imageSize.v = worldBounds.bottom-worldBounds.top;

    gridImage.rowBytes = gridImage.imageSize.h*4;
    gridImage.bitsPerPixel = 8;

    int bytesToAllocate = gridImage.rowBytes * gridImage.imageSize.v;

    gridImage.pixels = new unsigned char[bytesToAllocate];

    memset(gridImage.pixels, 0, bytesToAllocate);

    unsigned char *pixelPtr = gridImage.pixels;
    for(int y = 0; y < gridImage.imageSize.v; y++)
    {
        pixelPtr = gridImage.pixels + y*gridImage.rowBytes;
        for(int x = 0; x < gridImage.imageSize.h; x++)
        {
            if((worldBounds.left + x)%GetCraftMasterContours()->GetGridSpacing() == 0 ||
                (worldBounds.top + y)%GetCraftMasterContours()->GetGridSpacing() == 0)
            {
                pixelPtr[0]=GetCraftMasterContours()->GetGridColor().red;
                pixelPtr[1]=GetCraftMasterContours()->GetGridColor().green;
                pixelPtr[2]=GetCraftMasterContours()->GetGridColor().blue;
                pixelPtr[3]=GetCraftMasterContours()->GetGridColor().alpha;
            }

            if(abs(worldBounds.left + x)<GetCraftMasterContours()->GetOriginSize()/2 ||
                abs(worldBounds.top + y)<GetCraftMasterContours()->GetOriginSize()/2)
            {
                pixelPtr[0]=GetCraftMasterContours()->GetOriginColor().red;
                pixelPtr[1]=GetCraftMasterContours()->GetOriginColor().green;
                pixelPtr[2]=GetCraftMasterContours()->GetOriginColor().blue;
                pixelPtr[3]=GetCraftMasterContours()->GetOriginColor().alpha;
            }

            pixelPtr+=4;
        }
    }

    switch(dim)
    {
        case kDimensionOverworld:
            fOverworldGrid = gridImage;
            break;
        case kDimensionNether:
            fNetherGrid = gridImage;
            break;
        case kDimensionEnd:
            fEndGrid = gridImage;
            break;
    }
*/
    return false;
}

bool MCWorld::GenerateDepthAndBlockIDs(MCDimension dim)
{
    MCRect worldBounds(0, 0, 0, 0);
    CalculateWorldBounds(worldBounds, dim, fFolderName);
    if (worldBounds.right - worldBounds.left == 0 ||
        worldBounds.bottom - worldBounds.top == 0)
        return false;

    MCImageBuffer depthImage;
    MCImageBuffer blockIDImage;

    depthImage.imageSize.h = worldBounds.right - worldBounds.left;
    depthImage.imageSize.v = worldBounds.bottom - worldBounds.top;
    depthImage.channels = 2;
    depthImage.rowBytes = 2 * depthImage.imageSize.h;
    depthImage.bitsPerPixel = 8;

    int32 bytesToAllocate = (int32)(depthImage.rowBytes * depthImage.imageSize.v);
    depthImage.pixels = new unsigned char[bytesToAllocate];
    if (!depthImage.pixels)
        return false;
    memset(depthImage.pixels, 0, bytesToAllocate);

    blockIDImage.imageSize.h = worldBounds.right - worldBounds.left;
    blockIDImage.imageSize.v = worldBounds.bottom - worldBounds.top;
    blockIDImage.channels = 4;
    blockIDImage.rowBytes = 4 * blockIDImage.imageSize.h;
    blockIDImage.bitsPerPixel = 8;

    bytesToAllocate = (int32)(blockIDImage.rowBytes * blockIDImage.imageSize.v);
    blockIDImage.pixels = new unsigned char[bytesToAllocate];
    if (!blockIDImage.pixels)
    {
        delete[] depthImage.pixels;
        depthImage.pixels = NULL;
        return false;
    }
    memset(blockIDImage.pixels, 0, bytesToAllocate);

    ResetPOICollections();

    std::vector<MCVillageEntityPoint> allVillagerPoints;
    std::vector<MCVillageEntityPoint> allIronGolemPoints;

    for (size_t i = 0; i < fRegionList.size(); i++)
    {
        std::string fileName;
        fRegionList[i]->GetFileName(fileName);
        MCLog("Rendering Region " + fileName);

        fRegionList[i]->FillBlockIDs(blockIDImage, depthImage, worldBounds, dim);
        fRegionList[i]->GetSignsList(fSigns);
        fRegionList[i]->GetChestList(fChests);
        fRegionList[i]->GetStructureList(fStructures);
        fRegionList[i]->GetVillageList(fVillages);
        fRegionList[i]->GetVillageEntityPoints(allVillagerPoints, allIronGolemPoints);
        GatherRegionTerrainPOIs(*fRegionList[i]);
    }

    AssignVillageEntitiesToVillages(fVillages, allVillagerPoints, allIronGolemPoints);
    AssignPOIsToVillages(fVillages, fSigns, fChests);

    DetermineOpaqueBounds(blockIDImage);
    depthImage.opaqueBounds = blockIDImage.opaqueBounds;

    MCRect mapBounds = worldBounds;

    switch (dim)
    {
    case kDimensionOverworld:
        fOverworldDepth = depthImage;
        fOverworldBlockIDs = blockIDImage;
        fOverworldMapBounds = mapBounds;
        break;
    case kDimensionNether:
        fNetherDepth = depthImage;
        fNetherBlockIDs = blockIDImage;
        fNetherMapBounds = mapBounds;
        break;
    case kDimensionEnd:
        fEndDepth = depthImage;
        fEndBlockIDs = blockIDImage;
        fEndMapBounds = mapBounds;
        break;
    }

    //    GetCraftMasterWorlds()->c();
    return true;
}

// The back of an authored sign carries a stable marker and inclusive absolute
// X/Z bounds. Human-facing text remains on the front. Do not infer places from
// ordinary signs or merge authored buildings into nearby bell villages.
static void ApplyAuthoredPlaces(std::vector<MCVillageInfo*>& villages,const std::vector<MCSign*>& signs)
{
    std::vector<std::unique_ptr<MCVillageInfo>> places, campuses;
    for(const auto* sign:signs) {
        const std::string kind=ExtractTextComponentString(sign->backText[0]);
        if(kind!="[Place]" && kind!="[Campus]") continue;
        auto p=std::make_unique<MCVillageInfo>();
        p->nameForSorting=ExtractTextComponentString(sign->backText[1]);
        if(p->nameForSorting.empty()||p->nameForSorting.size()>256) continue;
        auto coords=[](const std::string& text,int& x,int& z){std::istringstream in(text);std::string extra;return bool(in>>x>>z)&&!(in>>extra)&&std::abs(int64_t(x))<=30000000&&std::abs(int64_t(z))<=30000000;};
        if(!coords(ExtractTextComponentString(sign->backText[2]),p->minX,p->minZ)||!coords(ExtractTextComponentString(sign->backText[3]),p->maxX,p->maxZ)||p->minX>p->maxX||p->minZ>p->maxZ) continue;
        if(int64_t(p->maxX)-p->minX>4096||int64_t(p->maxZ)-p->minZ>4096) continue;
        if(sign->x<p->minX-2||sign->x>p->maxX+2||sign->z<p->minZ-2||sign->z>p->maxZ+2) continue;
        p->bellX=p->minX+(p->maxX-p->minX)/2; p->bellZ=p->minZ+(p->maxZ-p->minZ)/2; p->bellY=sign->y;
        p->authoredPlace=true;
        auto& dest=kind=="[Campus]"?campuses:places;
        if(std::none_of(dest.begin(),dest.end(),[&](const auto& q){return q->bellX==p->bellX&&q->bellZ==p->bellZ;})) dest.push_back(std::move(p));
    }
    auto covered=[&](const MCVillageInfo* v){
        for(const auto& p:campuses) if(p->Contains2D(v->bellX,v->bellZ)) return true;
        for(const auto& p:places) if(p->Contains2D(v->bellX,v->bellZ)) return true;
        return false;
    };
    villages.erase(std::remove_if(villages.begin(),villages.end(),[&](MCVillageInfo* v){if(v->authoredPlace||covered(v)){delete v;return true;}return false;}),villages.end());
    for(auto& p:places) villages.push_back(p.release());
}

void MCWorld::AssignVillageEntitiesToVillages(std::vector<MCVillageInfo *> &villages,
                                              std::vector<MCVillageEntityPoint> &villagerPoints,
                                              std::vector<MCVillageEntityPoint> &ironGolemPoints)
{
    ApplyAuthoredPlaces(villages,fSigns);
    fIndexedVillagers=villagerPoints;
    const int villageAttachDistance = 96;
    const int villageAttachDistanceSq = villageAttachDistance * villageAttachDistance;

    // Reset all cached counts/bounds before rebuilding.
    for (size_t i = 0; i < villages.size(); i++)
    {
        MCVillageInfo *v = villages[i];
        if (!v)
            continue;

        v->villagerCount = 0;
        v->ironGolemCount = 0;
        v->chestCount = 0;
        v->signCount = 0;
        v->totalChestItems = 0;
        v->villagersByProfession.clear();

        // Authored place bounds are exact, not bell-radius estimates.
        if(v->authoredPlace) continue;
        // Re-seed the bounds from the bell.
        v->minX = v->bellX - 32;
        v->maxX = v->bellX + 32;
        v->minZ = v->bellZ - 32;
        v->maxZ = v->bellZ + 32;

        if (v->nameForSorting.empty())
        {
            v->nameForSorting =
                "Village_" + std::to_string(v->bellX) + "_" + std::to_string(v->bellZ);
        }
    }

    for (size_t i = 0; i < villagerPoints.size(); i++)
    {
        if (villagerPoints[i].wandering) continue; // Traders are not village residents.
        int bestIndex = -1;
        int64_t bestDistSq = villageAttachDistanceSq + 1;
        bool authored=false;
        for (size_t j = 0; j < villages.size(); j++)
        {
            const auto* v=villages[j];
            const int64_t dx=int64_t(v->bellX)-villagerPoints[i].x, dz=int64_t(v->bellZ)-villagerPoints[i].z;
            const int64_t distSq=dx*dx+dz*dz;
            if(v->authoredPlace) {
                if(!v->Contains2D(villagerPoints[i].x,villagerPoints[i].z)) continue;
                if(!authored||distSq<bestDistSq) {authored=true;bestDistSq=distSq;bestIndex=int(j);}
            } else if(!authored&&distSq<bestDistSq) {bestDistSq=distSq;bestIndex=int(j);}
        }

        if (bestIndex >= 0 && (authored || bestDistSq <= villageAttachDistanceSq))
        {
            MCVillageInfo *v = villages[bestIndex];
            v->AddVillager(villagerPoints[i].extra);

            if (villagerPoints[i].x < v->minX)
                v->minX = villagerPoints[i].x;
            if (villagerPoints[i].z < v->minZ)
                v->minZ = villagerPoints[i].z;
            if (villagerPoints[i].x > v->maxX)
                v->maxX = villagerPoints[i].x;
            if (villagerPoints[i].z > v->maxZ)
                v->maxZ = villagerPoints[i].z;
        }
    }

    for (size_t i = 0; i < ironGolemPoints.size(); i++)
    {
        int bestIndex = -1;
        int64_t bestDistSq = villageAttachDistanceSq + 1;
        bool authored=false;
        for (size_t j = 0; j < villages.size(); j++)
        {
            const auto* v=villages[j];
            const int64_t dx=int64_t(v->bellX)-ironGolemPoints[i].x, dz=int64_t(v->bellZ)-ironGolemPoints[i].z;
            const int64_t distSq=dx*dx+dz*dz;
            if(v->authoredPlace) {
                if(!v->Contains2D(ironGolemPoints[i].x,ironGolemPoints[i].z)) continue;
                if(!authored||distSq<bestDistSq) {authored=true;bestDistSq=distSq;bestIndex=int(j);}
            } else if(!authored&&distSq<bestDistSq) {bestDistSq=distSq;bestIndex=int(j);}
        }

        if (bestIndex >= 0 && (authored || bestDistSq <= villageAttachDistanceSq))
        {
            MCVillageInfo *v = villages[bestIndex];
            v->ironGolemCount++;

            if (ironGolemPoints[i].x < v->minX)
                v->minX = ironGolemPoints[i].x;
            if (ironGolemPoints[i].z < v->minZ)
                v->minZ = ironGolemPoints[i].z;
            if (ironGolemPoints[i].x > v->maxX)
                v->maxX = ironGolemPoints[i].x;
            if (ironGolemPoints[i].z > v->maxZ)
                v->maxZ = ironGolemPoints[i].z;
        }
    }

    // Final padding for POI assignment.
    for (size_t i = 0; i < villages.size(); i++)
    {
        MCVillageInfo *v = villages[i];
        if (!v)
            continue;

        if(v->authoredPlace) continue;
        const int finalPOIPadding = 24;
        v->minX -= finalPOIPadding;
        v->minZ -= finalPOIPadding;
        v->maxX += finalPOIPadding;
        v->maxZ += finalPOIPadding;
    }
}

void MCWorld::AssignPOIsToVillages(std::vector<MCVillageInfo *> &villages,
                                   std::vector<MCSign *> &signs,
                                   std::vector<MCChest *> &chests)
{
    // Reset only POI-derived counts before recounting.
    for (size_t i = 0; i < villages.size(); i++)
    {
        MCVillageInfo *v = villages[i];
        if (!v)
            continue;

        v->signCount = 0;
        v->chestCount = 0;
        v->totalChestItems = 0;

        if (v->nameForSorting.empty())
        {
            v->nameForSorting =
                "Village_" + std::to_string(v->bellX) + "_" + std::to_string(v->bellZ);
        }
    }

    for (size_t i = 0; i < signs.size(); i++)
    {
        MCSign *s = signs[i];
        if (!s)
            continue;

        s->villageName = "None";

        int bestIndex = -1;
        int bestDistSq = 0;

        for (size_t v = 0; v < villages.size(); v++)
        {
            MCVillageInfo *village = villages[v];
            if (!village)
                continue;

            if (!village->Contains2D(s->x, s->z))
                continue;

            int dx = village->bellX - s->x;
            int dz = village->bellZ - s->z;
            int distSq = dx * dx + dz * dz;

            if (bestIndex < 0 || distSq < bestDistSq)
            {
                bestIndex = (int)v;
                bestDistSq = distSq;
            }
        }

        if (bestIndex >= 0)
        {
            MCVillageInfo *village = villages[bestIndex];
            s->villageName = village->nameForSorting;
            village->AddSign();
        }
    }

    for (size_t i = 0; i < chests.size(); i++)
    {
        MCChest *c = chests[i];
        if (!c)
            continue;

        c->villageName = "None";

        int bestIndex = -1;
        int bestDistSq = 0;

        for (size_t v = 0; v < villages.size(); v++)
        {
            MCVillageInfo *village = villages[v];
            if (!village)
                continue;

            if (!village->Contains2D(c->x, c->z))
                continue;

            int dx = village->bellX - c->x;
            int dz = village->bellZ - c->z;
            int distSq = dx * dx + dz * dz;

            if (bestIndex < 0 || distSq < bestDistSq)
            {
                bestIndex = (int)v;
                bestDistSq = distSq;
            }
        }

        if (bestIndex >= 0)
        {
            MCVillageInfo *village = villages[bestIndex];
            c->villageName = village->nameForSorting;
            if (c->ordinaryChest) village->AddChest((int)c->contents.size());
        }
    }
}

bool MCWorld::GenerateContours(MCDimension dim)
{
    MCImageBuffer depthImage;
    switch (dim)
    {
    case kDimensionOverworld:
        depthImage = fOverworldDepth;
        break;
    case kDimensionNether:
        depthImage = fNetherDepth;
        break;
    case kDimensionEnd:
        depthImage = fEndDepth;
        break;
    }

    // Use the bounds of the currently allocated depth buffer. Streaming
    // renders one region at a time; re-querying the whole-world extent here
    // would reintroduce the enormous contour allocation.
    MCRect worldBounds(0, 0, 0, 0);
    GetMapBounds(worldBounds, dim, fFolderName);
    if (!depthImage.pixels || worldBounds.right - worldBounds.left != depthImage.imageSize.h ||
        worldBounds.bottom - worldBounds.top != depthImage.imageSize.v)
        return false;

    MCImageBuffer contourImage;

    // Contours
    // We'll operate on a smaller image - at least for now
    contourImage.imageSize.h = worldBounds.right - worldBounds.left;
    contourImage.imageSize.v = worldBounds.bottom - worldBounds.top;
    contourImage.rowBytes = contourImage.imageSize.h * ((int)2);
    contourImage.channels = 2;

    int bytesToAllocate = (int32)(contourImage.rowBytes * contourImage.imageSize.v);
    contourImage.pixels = new unsigned char[bytesToAllocate];
    if (!contourImage.pixels)
    {
        return false;
    }
    contourImage.bitsPerPixel = 8;
    memset(contourImage.pixels, 0, bytesToAllocate);
    MCRect destRect;
    destRect.top = 0;
    destRect.left = 0;
    destRect.right = contourImage.imageSize.h;
    destRect.bottom = contourImage.imageSize.v;

    MCRect sourceRect(0, 0, 0, 0);

    sourceRect.right = depthImage.imageSize.h;
    sourceRect.bottom = depthImage.imageSize.v;

    // Box blur
    MCCopyImage(&depthImage, &sourceRect, &contourImage, &destRect);
    if (!MCBlurImage16(&contourImage, 8))
    {
        // If Blur fails, this means the image is too dark - probably superflat.
        // Posterize & Level
        // Num levels
        MCPosterizeImage16(&contourImage, GetCraftMasterContours()->GetMinContour(), GetCraftMasterContours()->GetMaxContour(), GetCraftMasterContours()->GetNumContourLevels());

        // Find edges and highlight/darken boundaries
        int brightnessIncrease = 64;
        MCHighlightContours16(&contourImage, 1, brightnessIncrease);
    }
    contourImage.opaqueBounds = depthImage.opaqueBounds;

    switch (dim)
    {
    case kDimensionOverworld:
        fOverworldContour = contourImage;
        break;
    case kDimensionNether:
        fNetherContour = contourImage;
        break;
    case kDimensionEnd:
        fEndContour = contourImage;
        break;
    }
    return true;
}

void MCWorld::GetBlockIDImage(MCDimension dim, MCImageBuffer &blockIDImage)
{
    FILE *pngFile;

    std::string blockIDAddition = "Block IDs";
    std::string mapPath;
    GetMapPNGPath(GetCraftMasterWorlds()->GetCurrentWorldName(), dim, mapPath, blockIDAddition);

    long channels = 0;
    switch (dim)
    {
    case kDimensionOverworld:
        if (!fOverworldBlockIDs.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fOverworldBlockIDs.pixels, fOverworldBlockIDs.imageSize.h, fOverworldBlockIDs.imageSize.v, channels);
                fOverworldBlockIDs.rowBytes = fOverworldBlockIDs.imageSize.h * 4;
                fOverworldBlockIDs.channels = 4;
                fclose(pngFile);
                DetermineOpaqueBounds(fOverworldBlockIDs);
            }
        }
        blockIDImage = fOverworldBlockIDs;
        break;
    case kDimensionNether:
        if (!fNetherBlockIDs.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fNetherBlockIDs.pixels, fNetherBlockIDs.imageSize.h, fNetherBlockIDs.imageSize.v, channels);
                fNetherBlockIDs.rowBytes = fNetherBlockIDs.imageSize.h * 4;
                fNetherBlockIDs.channels = 4;
                fclose(pngFile);
                DetermineOpaqueBounds(fNetherBlockIDs);
            }
        }
        blockIDImage = fNetherBlockIDs;
        break;
    case kDimensionEnd:
        if (!fEndBlockIDs.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fEndBlockIDs.pixels, fEndBlockIDs.imageSize.h, fEndBlockIDs.imageSize.v, channels);
                fEndBlockIDs.rowBytes = fEndBlockIDs.imageSize.h * 4;
                fEndBlockIDs.channels = 4;
                fclose(pngFile);
                DetermineOpaqueBounds(fEndBlockIDs);
            }
        }
        blockIDImage = fEndBlockIDs;
        break;
    }
}

#ifndef CINTER_CRAFTMASTER_CLI
void MCWorld::ExtractSchematic(MCRect &extractBounds, int minY_i, int maxY_i, MCDimension dim, std::string fileName, MCSchematic &schematic, std::string &schematicPath)
{
    // Send a message back to the render process with the list of file paths.
    // std::string intputPath = file_paths[0];

    // Get the file name
    // std::string inputFileName = intputPath.substr(intputPath.find_last_of("\\/") + 1);

    std::string folderName = fileName.substr(0, fileName.find_last_of("."));

    // Get minecraft saves dir
    std::string modelFolderPath("./Data/3D/");
    MCCreateDirectory(modelFolderPath);

    // Construct dest path
    std::string modelDestFolderPath = modelFolderPath + folderName;

    MCCreateDirectory(modelDestFolderPath);

    std::string wwwPath;
    GetCurrentWWWPath(wwwPath);

    std::string modelDestPath = wwwPath + modelDestFolderPath.substr(2) + "/" + fileName;

    int sceneX = (int32)extractBounds.right - (int32)extractBounds.left;
    int sceneZ = (int32)extractBounds.bottom - (int32)extractBounds.top;

    GetCraftMasterWorlds()->LoadCurrentMap();

    // Scan through the regions and fill in the pixels
    int minY = 0;
    int maxY = 0;
    /*
    bool doTest=false;

    if(!doTest)
    {
        maxY=0;
        minY = 255;
        for(size_t i=0;i<fRegionList.size();i++)
        {
            fRegionList[i]->FindMinMaxY(extractBounds, minY,maxY);

        }
        maxY++;
        minY++;
    }

    if(minY > maxY)
    {
        minY=0;
        maxY=0;
        doTest=true;
    }*/

    minY = minY_i;
    maxY = maxY_i;
    int sceneY = maxY - minY + 1;

    // int numBlocks = sceneX*sceneY*sceneZ;
    schematic.AllocateSchematic(sceneX, sceneY, sceneZ);

    MCRect worldBounds;
    GetMapBounds(worldBounds, dim, fFolderName);

    for (size_t i = 0; i < fRegionList.size(); i++)
    {
        fRegionList[i]->FillSchematic(extractBounds, worldBounds, minY, maxY, schematic);
    }

    schematic.SaveSchematic(modelDestPath);
    schematicPath = modelDestPath;

    UnloadRegions();
}
#endif  // CINTER_CRAFTMASTER_CLI

bool MCWorld::GenerateMapFromBlockIDBuffer(MCDimension dim)
{
    GetCraftMasterBlocks()->ReadBlocksJSON();

    MCImageBuffer blockIDImage;
    switch (dim)
    {
    case kDimensionOverworld:
        blockIDImage = fOverworldBlockIDs;
        break;
    case kDimensionNether:
        blockIDImage = fNetherBlockIDs;
        break;
    case kDimensionEnd:
        blockIDImage = fEndBlockIDs;
        break;
    }

    if (!blockIDImage.pixels)
        return false;

    MCRect worldBounds(0, 0, 0, 0);
    CalculateWorldBounds(worldBounds, dim, fFolderName);
    if (worldBounds.right - worldBounds.left == 0 ||
        worldBounds.bottom - worldBounds.top == 0)
        return false;

    MCImageBuffer worldImage;
    worldImage.opaqueBounds = blockIDImage.opaqueBounds;
    worldImage.imageSize.h = worldBounds.right - worldBounds.left;
    worldImage.imageSize.v = worldBounds.bottom - worldBounds.top;
    worldImage.channels = 4;
    worldImage.rowBytes = worldImage.imageSize.h * 4;
    worldImage.bitsPerPixel = 8;

    long bytesToAllocate = worldImage.rowBytes * worldImage.imageSize.v;

    worldImage.pixels = new unsigned char[bytesToAllocate];
    if (!worldImage.pixels)
        return false;
    memset(worldImage.pixels, 0, bytesToAllocate);

    for (int y = 0; y < worldImage.imageSize.v; y++)
    {
        unsigned char *pixelPtr = worldImage.pixels + y * worldImage.rowBytes;
        unsigned char *blockPtr = blockIDImage.pixels + y * blockIDImage.rowBytes;

        for (int x = 0; x < worldImage.imageSize.h; x++)
        {
            if (blockPtr[3])
            {
                int cmIndex = blockPtr[0] | (blockPtr[1] << 8);
                MCBlock *blockNode = GetCraftMasterBlocks()->GetBlockByIndex(cmIndex);

                if (blockNode)
                {
                    MCColor24 pixelColor = blockNode->GetBlockColor();
                    pixelPtr[0] = pixelColor.red;
                    pixelPtr[1] = pixelColor.green;
                    pixelPtr[2] = pixelColor.blue;
                    pixelPtr[3] = 255;
                }
            }

            pixelPtr += 4;
            blockPtr += 4;
        }
    }

    DetermineOpaqueBounds(worldImage);

    switch (dim)
    {
    case kDimensionOverworld:
        if (fOverworldImage.pixels)
            delete[] fOverworldImage.pixels;
        fOverworldImage = worldImage;
        break;

    case kDimensionNether:
        if (fNetherImage.pixels)
            delete[] fNetherImage.pixels;
        fNetherImage = worldImage;
        break;

    case kDimensionEnd:
        if (fEndImage.pixels)
            delete[] fEndImage.pixels;
        fEndImage = worldImage;
        break;
    }

    return true;
}
bool MCWorld::GenerateMap(MCDimension dim)
{
    if (!GenerateDepthAndBlockIDs(dim))
        return false;
    return GenerateContours(dim);
}

void MCWorld::GetMap(MCImageBuffer &map, MCImageBuffer &depth, MCDimension dim)
{
    switch (dim)
    {
    case kDimensionOverworld:
        map = fOverworldImage;
        depth = fOverworldDepth;
        break;
    case kDimensionNether:
        map = fNetherImage;
        depth = fNetherDepth;
        break;
    case kDimensionEnd:
        map = fEndImage;
        depth = fEndDepth;
        break;
    }
    return;
}

void MCWorld::UnloadMap()
{
    if (fOverworldImage.pixels)
        delete[] fOverworldImage.pixels;
    memset(&fOverworldImage, 0, sizeof(MCImageBuffer));
    fOverworldImage.pixels = NULL;

    if (fNetherImage.pixels)
        delete[] fNetherImage.pixels;
    memset(&fNetherImage, 0, sizeof(MCImageBuffer));
    fNetherImage.pixels = NULL;

    if (fEndImage.pixels)
        delete[] fEndImage.pixels;
    memset(&fEndImage, 0, sizeof(MCImageBuffer));
    fEndImage.pixels = NULL;

    if (fOverworldDepth.pixels)
        delete[] fOverworldDepth.pixels;
    memset(&fOverworldDepth, 0, sizeof(MCImageBuffer));
    fOverworldDepth.pixels = NULL;

    if (fNetherDepth.pixels)
        delete[] fNetherDepth.pixels;
    memset(&fNetherDepth, 0, sizeof(MCImageBuffer));
    fNetherDepth.pixels = NULL;

    if (fEndDepth.pixels)
        delete[] fEndDepth.pixels;
    memset(&fEndDepth, 0, sizeof(MCImageBuffer));
    fEndDepth.pixels = NULL;

    if (fOverworldBlockIDs.pixels)
        delete[] fOverworldBlockIDs.pixels;
    memset(&fOverworldBlockIDs, 0, sizeof(MCImageBuffer));
    fOverworldBlockIDs.pixels = NULL;

    if (fNetherBlockIDs.pixels)
        delete[] fNetherBlockIDs.pixels;
    memset(&fNetherBlockIDs, 0, sizeof(MCImageBuffer));
    fNetherBlockIDs.pixels = NULL;

    if (fEndBlockIDs.pixels)
        delete[] fEndBlockIDs.pixels;
    memset(&fEndBlockIDs, 0, sizeof(MCImageBuffer));
    fEndBlockIDs.pixels = NULL;

    /*
    if(fOverworldGrid.pixels)
        delete []fOverworldGrid.pixels;
    memset(&fOverworldGrid, 0, sizeof(MCImageBuffer));

    if(fNetherGrid.pixels)
        delete []fNetherGrid.pixels;
    memset(&fNetherGrid, 0, sizeof(MCImageBuffer));

    if(fEndGrid.pixels)
        delete []fEndGrid.pixels;
    memset(&fEndGrid, 0, sizeof(MCImageBuffer));
    */
    if (fOverworldContour.pixels)
        delete[] fOverworldContour.pixels;
    memset(&fOverworldContour, 0, sizeof(MCImageBuffer));
    fOverworldContour.pixels = NULL;

    if (fNetherContour.pixels)
        delete[] fNetherContour.pixels;
    memset(&fNetherContour, 0, sizeof(MCImageBuffer));
    fNetherContour.pixels = NULL;

    if (fEndContour.pixels)
        delete[] fEndContour.pixels;
    memset(&fEndContour, 0, sizeof(MCImageBuffer));
    fEndContour.pixels = NULL;

    if (fOverworldContourColor.pixels)
        delete[] fOverworldContourColor.pixels;
    memset(&fOverworldContourColor, 0, sizeof(MCImageBuffer));
    fOverworldContourColor.pixels = NULL;

    if (fNetherContourColor.pixels)
        delete[] fNetherContourColor.pixels;
    memset(&fNetherContourColor, 0, sizeof(MCImageBuffer));
    fNetherContourColor.pixels = NULL;

    if (fEndContourColor.pixels)
        delete[] fEndContourColor.pixels;
    memset(&fEndContourColor, 0, sizeof(MCImageBuffer));
    fEndContourColor.pixels = NULL;
}

void MCWorld::GetContourImage(MCDimension dim, MCImageBuffer &contourImage)
{
    FILE *pngFile;

    std::string blockIDAddition = "Contour";
    std::string mapPath;
    GetMapPNGPath(GetCraftMasterWorlds()->GetCurrentWorldName(), dim, mapPath, blockIDAddition);

    long channels = 0;
    switch (dim)
    {
    case kDimensionOverworld:
        if (!fOverworldContour.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fOverworldContour.pixels, fOverworldContour.imageSize.h, fOverworldContour.imageSize.v, channels);
                fOverworldContour.rowBytes = fOverworldContour.imageSize.h * 2;

                fOverworldContour.channels = 2;
                fclose(pngFile);
                DetermineOpaqueBounds(fOverworldContour);
            }
        }
        contourImage = fOverworldContour;
        break;
    case kDimensionNether:
        if (!fNetherContour.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fNetherContour.pixels, fNetherContour.imageSize.h, fNetherContour.imageSize.v, channels);
                fNetherContour.rowBytes = fNetherContour.imageSize.h * 2;
                fNetherContour.channels = 2;
                fclose(pngFile);
                DetermineOpaqueBounds(fNetherContour);
            }
        }
        contourImage = fNetherContour;
        break;
    case kDimensionEnd:
        if (!fEndContour.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fEndContour.pixels, fEndContour.imageSize.h, fEndContour.imageSize.v, channels);
                fEndContour.rowBytes = fEndContour.imageSize.h * 2;
                fEndContour.channels = 2;
                fclose(pngFile);
                DetermineOpaqueBounds(fEndContour);
            }
        }
        contourImage = fEndContour;
        break;
    }
}

void MCWorld::GetColorContourImage(MCDimension dim, MCImageBuffer &contourImage)
{
    FILE *pngFile;

    std::string blockIDAddition = "Color Contours";
    std::string mapPath;
    GetMapPNGPath(GetCraftMasterWorlds()->GetCurrentWorldName(), dim, mapPath, blockIDAddition);

    long channels = 0;
    switch (dim)
    {
    case kDimensionOverworld:
        if (!fOverworldContour.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fOverworldContour.pixels, fOverworldContour.imageSize.h, fOverworldContour.imageSize.v, channels);
                fOverworldContour.rowBytes = fOverworldContour.imageSize.h * 4;

                fOverworldContour.channels = 4;
                fclose(pngFile);
                DetermineOpaqueBounds(fOverworldContour);
            }
        }
        contourImage = fOverworldContour;
        break;
    case kDimensionNether:
        if (!fNetherContour.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fNetherContour.pixels, fNetherContour.imageSize.h, fNetherContour.imageSize.v, channels);
                fNetherContour.rowBytes = fNetherContour.imageSize.h * 4;
                fNetherContour.channels = 4;
                fclose(pngFile);
                DetermineOpaqueBounds(fNetherContour);
            }
        }
        contourImage = fNetherContour;
        break;
    case kDimensionEnd:
        if (!fEndContour.pixels)
        {
            pngFile = fopen(mapPath.c_str(), "rb");
            if (pngFile)
            {
                ReadPNG(pngFile, &fEndContour.pixels, fEndContour.imageSize.h, fEndContour.imageSize.v, channels);
                fEndContour.rowBytes = fEndContour.imageSize.h * 4;
                fEndContour.channels = 4;
                fclose(pngFile);
                DetermineOpaqueBounds(fEndContour);
            }
        }
        contourImage = fEndContour;
        break;
    }
}
bool MCWorld::GenerateColorContoursFromGrayContours(MCDimension dim)
{
    GetCraftMasterContours()->ReadContoursJSON();

    MCImageBuffer contourImage;
    GetContourImage(dim, contourImage);

    MCImageBuffer map;
    MCImageBuffer depth;
    GetMap(map, depth, dim);

    unsigned char *currentPixel = depth.pixels;

    long long imageAverage = 0;
    long numPixels = 0; // depth.imageSize.h * depth.imageSize.v;
    for (int y = 0; y < depth.imageSize.v; y++)
    {
        for (int x = 0; x < depth.imageSize.h; x++)
        {
            currentPixel = depth.pixels + y * depth.rowBytes + x * 2;
            if (currentPixel[1])
            {
                imageAverage += *currentPixel;
                numPixels++;
            }
        }
    }
    if (numPixels)
        imageAverage /= numPixels;

    MCRect sourceRect(0, 0, 0, 0);
    MCPoint destSize;

    destSize.h = contourImage.imageSize.h;
    sourceRect.right = contourImage.imageSize.h;

    destSize.v = contourImage.imageSize.v;
    sourceRect.bottom = contourImage.imageSize.v;

    int bytesToAllocate = 0;
    // static
    MCImageBuffer destImage;

    memset(&destImage, 0, sizeof(MCImageBuffer));

    destImage.imageSize = destSize;
    destImage.rowBytes = destImage.imageSize.h * ((int)4);
    destImage.bitsPerPixel = 8;
    destImage.channels = 4;

    bytesToAllocate = (int32)(destImage.rowBytes * destImage.imageSize.v);
    destImage.pixels = new unsigned char[bytesToAllocate];
    if (!destImage.pixels)
    {
        return false;
    }
    memset(destImage.pixels, 0, bytesToAllocate);

    MCRect destRect;
    destRect.top = 0;
    destRect.left = 0;
    destRect.right = destSize.h;
    destRect.bottom = destSize.v;

    // Contour
    MCCopyImage(&map, &destRect, &destImage, &destRect);

    long sourceRowBytes = contourImage.rowBytes;

    long destRowBytes = destImage.rowBytes;
    unsigned char *destBaseAddr = destImage.pixels;

    long destWidth = destImage.imageSize.h;
    long destHeight = destImage.imageSize.v;

    //    int pixelBytesDest = (int)(destRowBytes/destWidth);
    long pixelBytesSource = sourceRowBytes / contourImage.imageSize.h;

    long srcWidth = sourceRect.right - sourceRect.left;
    long srcHeight = sourceRect.bottom - sourceRect.top;

    if (destWidth == 0 || destHeight == 0 || srcWidth == 0 || srcHeight == 0)
        return false;

    float hStep, vStep;
    float hIndex = 0, vIndex = 0;
    int i;
    int j;

    hStep = ((float)(srcWidth)) / (float)destWidth;
    vStep = ((float)(srcHeight)) / (float)destHeight;

    for (i = 0; i < destHeight; i++)
    {

        unsigned char *destPixel32 = (unsigned char *)destBaseAddr;
        hIndex = 0;

        for (j = 0; j < destWidth; j++)
        {
            unsigned short *sourcePixel16;
            // int endHIndexInt=(hIndex+hStep);
            // int endVIndexInt=(vIndex+vStep);
            int vIndexInt = (int)vIndex;
            int hIndexInt = (int)hIndex;
            if (vIndexInt < 0)
                vIndexInt = 0;
            if (hIndexInt < 0)
                hIndexInt = 0;

            unsigned int gray = 0, alpha = 0;

            sourcePixel16 = (unsigned short *)(contourImage.pixels + (sourceRect.top + (int)vIndexInt) * sourceRowBytes + (sourceRect.left + (int)hIndexInt) * pixelBytesSource);

            gray = (*sourcePixel16 & 0x00ff);
            alpha = (*sourcePixel16 & 0xff00) >> 8;

            if (imageAverage < 10 || dim == kDimensionNether)
                gray = 255;
            else
                gray = std::min(gray + 128, 255u);

            int channelValue = (destPixel32[0] * gray) / 255;

            if (channelValue > 255)
                channelValue = 255;
            destPixel32[0] = channelValue;

            channelValue = (destPixel32[1] * gray) / 255;

            if (channelValue > 255)
                channelValue = 255;
            destPixel32[1] = channelValue;

            channelValue = (destPixel32[2] * gray) / 255;

            if (channelValue > 255)
                channelValue = 255;
            destPixel32[2] = channelValue;

            // Preserve the terrain coverage alpha copied from map. Contours
            // shade RGB only; ungenerated chunks must remain transparent.

            destPixel32 += 4;
            hIndex += hStep;
        }
        vIndex += vStep;
        destBaseAddr += destRowBytes;
    }

    destImage.opaqueBounds = contourImage.opaqueBounds;

    switch (dim)
    {
    case kDimensionOverworld:
        fOverworldContourColor = destImage;
        break;
    case kDimensionNether:
        fNetherContourColor = destImage;
        break;
    case kDimensionEnd:
        fEndContourColor = destImage;
        break;
    }
    return true;
}

void MCWorld::SetMapBounds(MCRect &mapBounds, MCDimension dim)
{
    if (dim == kDimensionOverworld)
    {
        fOverworldMapBounds = mapBounds;
    }
    else if (dim == kDimensionNether)
    {
        fNetherMapBounds = mapBounds;
    }
    else if (dim == kDimensionEnd)
    {
        fEndMapBounds = mapBounds;
    }
}

void MCWorld::GetMapBounds(MCRect &mapBounds, MCDimension dim, std::string levelName)
{

    if (dim == kDimensionOverworld)
    {
        mapBounds = fOverworldMapBounds;
    }
    else if (dim == kDimensionNether)
    {
        mapBounds = fNetherMapBounds;
    }
    else if (dim == kDimensionEnd)
    {
        mapBounds = fEndMapBounds;
    }

    if (mapBounds.right == mapBounds.left)
        CalculateWorldBounds(mapBounds, dim, levelName);
}

bool MCWorld::DumpMaps(std::string filePath, MCDimension dim)
{
    MCImageBuffer worldImage;
    MCImageBuffer depthImage;
    MCImageBuffer blockIDImage;
    // MCImageBuffer gridImage;
    MCImageBuffer contourImage;
    MCImageBuffer contourColorImage;
    switch (dim)
    {
    case kDimensionOverworld:
        worldImage = fOverworldImage;
        depthImage = fOverworldDepth;
        blockIDImage = fOverworldBlockIDs;
        // gridImage = fOverworldGrid;
        contourImage = fOverworldContour;
        contourColorImage = fOverworldContourColor;
        break;
    case kDimensionNether:
        worldImage = fNetherImage;
        depthImage = fNetherDepth;
        blockIDImage = fNetherBlockIDs;
        // gridImage = fNetherGrid;
        contourImage = fNetherContour;
        contourColorImage = fNetherContourColor;
        break;
    case kDimensionEnd:
        worldImage = fEndImage;
        depthImage = fEndDepth;
        blockIDImage = fEndBlockIDs;
        // gridImage = fEndGrid;
        contourImage = fEndContour;
        contourColorImage = fEndContourColor;
        break;
    }
    if (!blockIDImage.pixels || !blockIDImage.imageSize.h)
    {
        GetBlockIDImage(dim, blockIDImage);
    }

    DetermineOpaqueBounds(blockIDImage);

    MCPoint destSize;
    MCRect sourceRect(0, 0, 0, 0);

    destSize.h = blockIDImage.imageSize.h;
    sourceRect.right = destSize.h;

    destSize.v = blockIDImage.imageSize.v;
    sourceRect.bottom = destSize.v;
    //
    //    sourceRect.left += blockIDImage.opaqueBounds.left;
    //    sourceRect.top += blockIDImage.opaqueBounds.top;
    //    sourceRect.right += blockIDImage.opaqueBounds.left;
    //    sourceRect.bottom += blockIDImage.opaqueBounds.top;

    long bytesToAllocate = 0;
    // static
    MCImageBuffer destImage;

    bool resizeImage = false;
    MCRect destRect;
    destRect.top = 0;
    destRect.left = 0;
    destRect.right = destSize.h;
    destRect.bottom = destSize.v;
    if (destRect.left != sourceRect.left ||
        destRect.right != sourceRect.right ||
        destRect.top != sourceRect.top ||
        destRect.bottom != sourceRect.bottom)
    {
        resizeImage = true;
        destImage.imageSize = destSize;
        destImage.rowBytes = destImage.imageSize.h * ((int)4);
        destImage.bitsPerPixel = 8;
        destImage.channels = 4;
        bytesToAllocate = destImage.rowBytes * destImage.imageSize.v;
        destImage.pixels = new unsigned char[bytesToAllocate];
        if (!destImage.pixels)
        {
            return false;
        }
        memset(destImage.pixels, 0, bytesToAllocate);
    }
    else
    {
        destImage = worldImage;
    }

    std::string partialPath = filePath;

    // Color Map
    if (worldImage.pixels && worldImage.imageSize.h)
    {
        if (resizeImage)
        {
            MCScaleImageBilinear(&worldImage, &sourceRect, &destImage, &destRect, false);
        }
        else
        {
            destImage = worldImage;
        }

        std::string worldMapAddition = " World Map.png";
        filePath = partialPath + worldMapAddition;
        WritePNGClamped((char *)filePath.c_str(), destImage, 2048);
    }

    // Block IDs
    if (blockIDImage.pixels && blockIDImage.imageSize.h)
    {
        destImage.channels = 4;
        destImage.rowBytes = destImage.imageSize.h * ((int)4);
        memset(destImage.pixels, 0, bytesToAllocate);

        if (resizeImage)
        {
            MCScaleImageBilinear(&blockIDImage, &sourceRect, &destImage, &destRect, false);
        }
        else
        {
            destImage = blockIDImage;
        }
        std::string blockIDAddition = " Block IDs.png";
        filePath = partialPath + blockIDAddition;
        WritePNGClamped((char *)filePath.c_str(), destImage, 2048);
    }

    // Depth
    if (depthImage.pixels && depthImage.imageSize.h)
    {
        destImage.channels = 2;
        destImage.rowBytes = destImage.imageSize.h * ((int)2);
        memset(destImage.pixels, 0, bytesToAllocate);

        if (resizeImage)
        {
            MCScaleImageBilinear16(&depthImage, &sourceRect, &destImage, &destRect, false);
        }
        else
        {
            destImage = depthImage;
        }

        std::string depthAddition = " Depth.png";
        filePath = partialPath + depthAddition;
        WritePNGClamped((char *)filePath.c_str(), destImage, 2048);
    }
    /*
    //Grid
    if(gridImage.pixels && gridImage.imageSize.h)
    {
        destImage.rowBytes = destImage.imageSize.h*((int)4);
        memset(destImage.pixels, 0, bytesToAllocate);
        MCScaleImageBilinear(&gridImage, &sourceRect, &destImage, &destRect, false);

        std::string gridAddition = " Grid.png";
        filePath = partialPath + gridAddition;
        WritePNGClamped((char*)filePath.c_str(), destImage, 2048);
    }
    */
    // Color Contour
    if (contourColorImage.pixels && contourColorImage.imageSize.h)
    {
        destImage.channels = 4;
        destImage.rowBytes = destImage.imageSize.h * ((int)4);
        memset(destImage.pixels, 0, bytesToAllocate);

        if (resizeImage)
        {
            MCScaleImageBilinear(&contourColorImage, &sourceRect, &destImage, &destRect, false);
        }
        else
        {
            destImage = contourColorImage;
        }

        std::string contourAddition = " Color Contours.png";
        filePath = partialPath + contourAddition;
        WritePNGClamped((char *)filePath.c_str(), destImage, 2048);
    }
    else
    {
        GetColorContourImage(dim, contourColorImage);
        destImage = contourColorImage;
        sourceRect.right = contourColorImage.imageSize.h;
        sourceRect.bottom = contourColorImage.imageSize.v;
    }

    // Contours
    if (contourImage.pixels && contourImage.imageSize.h)
    {

        // Contours
        destImage.rowBytes = destImage.imageSize.h * ((int)2);
        memset(destImage.pixels, 0, bytesToAllocate);

        if (resizeImage)
        {
            MCScaleImageBilinear16(&contourImage, &sourceRect, &destImage, &destRect, false);
        }
        else
        {
            destImage = contourImage;
        }

        std::string contourAddition1 = " Contour.png";
        filePath = partialPath + contourAddition1;
        WritePNGClamped((char *)filePath.c_str(), destImage, 2048);
    }
    // Thumbnail
    if (contourColorImage.pixels && contourColorImage.imageSize.h)
    {
        // float aspect = ((float)sourceRect.right-sourceRect.left)/((float)sourceRect.bottom-sourceRect.top);
        float scale = 1;
        long width = sourceRect.right - sourceRect.left;
        destRect = sourceRect;
        while (width > 512)
        {
            scale *= 2;
            width /= 2;
        }

        destImage.imageSize.h = (int)(((float)destImage.imageSize.h) / scale);
        destImage.imageSize.v = (int)(((float)destImage.imageSize.v) / scale);

        destRect.left = (int)(((float)destRect.left) / scale);
        destRect.right = (int)(((float)destRect.right) / scale);
        destRect.top = (int)(((float)destRect.top) / scale);
        destRect.bottom = (int)(((float)destRect.bottom) / scale);
        bytesToAllocate = (destImage.imageSize.h * destImage.imageSize.v) * destImage.channels;
        if (!destImage.pixels)
        {
            destImage.pixels = new unsigned char[bytesToAllocate];
        }

        // Contour1
        destImage.channels = 4;
        destImage.bitsPerPixel = 8;
        destImage.rowBytes = destImage.imageSize.h * ((int)destImage.channels);
        memset(destImage.pixels, 0, bytesToAllocate);
        MCScaleImageBilinear(&contourColorImage, &sourceRect, &destImage, &destRect, false);

        std::string contourAddition1 = " Thumbnail.png";
        filePath = partialPath + contourAddition1;
        WritePNGClamped((char *)filePath.c_str(), destImage, 2048);
    }

    if (destImage.pixels && resizeImage)
        delete[] destImage.pixels;

    WritePOIsJSON(partialPath);
    return true;
}

bool MCWorld::WritePOIsOnly(std::string partialPath, MCDimension dim)
{
    GatherPOIsFromAllRegionsOnDisk(dim);
    return WritePOIsJSON(partialPath);
}
std::string MCWorld::GetChestString(int x, int y, int z, std::vector<MCChest *> &chests, std::string chestName)
{
    // We are looking for chests at this location
    std::string chestContentsString = "[";
    for (int i = 0; i < (int)chests.size(); i++)
    {
        if (chests[i]->x == x &&
            chests[i]->y == y &&
            chests[i]->z == z)
        {
            for (int slot = 0; slot < chests[i]->contents.size(); slot++)
            {
                MCBlock *block = GetCraftMasterBlocks()->FindBlockWithKey(chests[i]->contents[slot].fBlockName);
                if (!block)
                    continue;

                char blockColorString[256];

                sprintf(blockColorString, "#%02x%02x%02x",
                        block->GetBlockColor().red,
                        block->GetBlockColor().green,
                        block->GetBlockColor().blue);

                chestContentsString += "{";
                chestContentsString += "\"name\":\"" + block->GetBlockName() + "\",";
                chestContentsString += "\"block\":\"" + chests[i]->contents[slot].fBlockName + "\",";
                chestContentsString += "\"slot\":" + std::to_string(chests[i]->contents[slot].fSlot) + ",";
                chestContentsString += "\"count\":" + std::to_string(chests[i]->contents[slot].fCount);
                chestContentsString += "}";
                if (slot < chests[i]->contents.size() - 1)
                    chestContentsString += ",";
            }

            SaveChestAsPalette(chestName, *chests[i]);
            break;
        }
    }
    chestContentsString += "]";
    return chestContentsString;
}

void MCWorld::SaveChestAsPalette(std::string chestName, MCChest &chest)
{
    std::string palettesPath;
    GetCraftMasterDataPath(palettesPath);
#if WIN32
    palettesPath += "Palettes\\Chests\\";
#else
    palettesPath += "Palettes/Chests/";
#endif
    MCCreateDirectory(palettesPath);

    std::string worldChestPath = palettesPath +
                                 GetCraftMasterWorlds()->GetCurrentWorldName() + "/";

    MCCreateDirectory(worldChestPath);

    std::string chestFolderPath = worldChestPath +
                                  chestName + "/";

    RemoveFileOrDirectory(chestFolderPath);
    MCCreateDirectory(chestFolderPath);
    //
    //	for(size_t i=0;i<chest.contents.size();i++)
    //	{
    //		std::string srcPath = "./CraftMaster/Minecraft/thumbs/" + chest.contents[i].fName + ".png";
    //		std::string destPath = chestFolderPath + chest.contents[i].fName + ".png";
    //
    //		CopyFileOrDirectory(srcPath,destPath,false);
    //	}
}
bool EntitySorter(MCTileEntity *i, MCTileEntity *j)
{
    if (!i)
        return false;
    if (!j)
        return false;

    if (i->nameForSorting < j->nameForSorting)
        return true;
    if (j->nameForSorting < i->nameForSorting)
        return false;

    if (i->z < j->z)
        return true;
    if (j->z < i->z)
        return false;

    if (i->y < j->y)
        return true;
    if (j->y < i->y)
        return false;

    if (i->x < j->x)
        return true;
    if (j->x < i->x)
        return false;

    return false;
}

void MCWorld::SortSigns()
{
    for (int i = 0; i < (int)fSigns.size(); i++)
        fSigns[i]->nameForSorting = fSigns[i]->text[0] + fSigns[i]->text[2] + fSigns[i]->text[3];

    if (fSigns.size())
        std::sort(fSigns.begin(), fSigns.end(), EntitySorter);
}

void MCWorld::SortStructures()
{
    for (int i = 0; i < (int)fStructures.size(); i++)
        fStructures[i]->nameForSorting = fStructures[i]->name;

    if (fStructures.size())
        std::sort(fStructures.begin(), fStructures.end(), EntitySorter);
}

void MCWorld::GetVillageList(std::vector<MCVillageInfo *> &villages, MCDimension)
{
    for (size_t i = 0; i < fRegionList.size(); i++)
    {
        MCRegion *region = fRegionList[i];
        if (region)
            region->GetVillageList(villages);
    }
}

bool MCWorld::WritePOIsJSON(std::string partialPath)
{
    SortSigns();
    SortStructures();

    std::string filePath = partialPath + " POIs.json";
    MCLog("WritePOIsJSON begin " + filePath);

    std::map<std::pair<int,int>,std::string> firstSeen;
    std::string previousPath=filePath;
    const std::string partSuffix=".part POIs.json";
    if(previousPath.size()>=partSuffix.size()&&previousPath.compare(previousPath.size()-partSuffix.size(),partSuffix.size(),partSuffix)==0)
        previousPath.replace(previousPath.size()-partSuffix.size(),partSuffix.size()," POIs.json");
    { std::ifstream previous(previousPath,std::ios::binary); if(previous) {
        std::ostringstream bytes;bytes<<previous.rdbuf();rapidjson::Document old;old.Parse(bytes.str().c_str());
        if(old.IsObject()&&old.HasMember("villages")&&old["villages"].IsArray()) for(const auto& v:old["villages"].GetArray()) {
            if(v.IsObject()&&v.HasMember("bellX")&&v["bellX"].IsInt()&&v.HasMember("bellZ")&&v["bellZ"].IsInt()&&v.HasMember("firstSeen")&&v["firstSeen"].IsString()) {
                std::string date=v["firstSeen"].GetString();if(date.size()==10)firstSeen[{v["bellX"].GetInt(),v["bellZ"].GetInt()}]=date;
            }
        }
    }}
    std::time_t now=std::time(nullptr);std::tm utc{};
#ifdef _WIN32
    gmtime_s(&utc,&now);
#else
    gmtime_r(&now,&utc);
#endif
    char today[16]={};std::strftime(today,sizeof(today),"%Y-%m-%d",&utc);

    FILE *f = fopen(filePath.c_str(), "wb");
    if (!f)
    {
        MCLog("WritePOIsJSON failed fopen " + filePath);
        return false;
    }

    fprintf(f, "{\n");
    WriteBiomePOIs(f, previousPath);
    WriteGeneratedStructurePOIs(f);
    WriteBuildPOIs(f);

    /****************************************
     * VILLAGES
     ****************************************/
    fprintf(f, "  \"villages\": [\n");
    bool firstVillage = true;
    for (int i = 0; i < (int)fVillages.size(); i++)
    {
        MCVillageInfo *village = fVillages[i];
        if (!village)
            continue;

        if (!firstVillage)
            fprintf(f, ",\n");
        firstVillage = false;

        std::string villageName = village->nameForSorting;
        if (villageName == "")
            villageName = "Village_" + std::to_string(village->bellX) + "_" + std::to_string(village->bellZ);

        fprintf(f,
                "    {\"name\": \"%s\", "
                "\"bellX\": %d, \"bellY\": %d, \"bellZ\": %d, "
                "\"minX\": %d, \"minZ\": %d, \"maxX\": %d, \"maxZ\": %d, "
                "\"villagerCount\": %d, \"ironGolemCount\": %d, \"bellCount\": %d, "
                "\"chestCount\": %d, \"signCount\": %d, \"totalChestItems\": %d, "
                "\"villagersByProfession\": {",
                JSONEscape(villageName).c_str(),
                village->bellX,
                village->bellY,
                village->bellZ,
                village->minX,
                village->minZ,
                village->maxX,
                village->maxZ,
                village->villagerCount,
                village->ironGolemCount,
                village->bellCount,
                village->chestCount,
                village->signCount,
                village->totalChestItems);

        bool firstProfession = true;
        for (std::map<std::string, int>::iterator it = village->villagersByProfession.begin();
             it != village->villagersByProfession.end();
             ++it)
        {
            if (!firstProfession)
                fprintf(f, ",");
            firstProfession = false;

            fprintf(f, "\"%s\": %d",
                    JSONEscape(it->first).c_str(),
                    it->second);
        }

        const auto found=firstSeen.find({village->bellX,village->bellZ});
        fprintf(f, "},\"firstSeen\":\"%s\",\"authoredPlace\":%s}",JSONEscape(found==firstSeen.end()?today:found->second).c_str(),village->authoredPlace?"true":"false");
    }
    fprintf(f, "\n  ]");

    fprintf(f, ",\n  \"villagers\": [");
    bool firstVillager=true;
    for(const auto& p:fIndexedVillagers) {
        const auto split=p.extra.find('|'), end=p.extra.rfind('|');
        const std::string profession=split!=std::string::npos&&end>split?p.extra.substr(split+1,end-split-1):"none";
        fprintf(f,"%s{\"x\":%d,\"y\":%d,\"z\":%d,\"name\":\"%s\",\"uuid\":\"%s\",\"profession\":\"%s\",\"wandering\":%s,\"level\":%d,\"trades\":[",firstVillager?"":" ,",p.x,p.y,p.z,JSONEscape(p.name).c_str(),JSONEscape(p.uuid).c_str(),JSONEscape(profession).c_str(),p.wandering?"true":"false",p.level);
        auto item=[&](const MCTradeItem& a) {
            fprintf(f,"{\"item\":\"%s\",\"count\":%d,\"enchantments\":\"%s\"}",JSONEscape(a.id).c_str(),a.count,JSONEscape(a.enchantments).c_str());
        };
        for(size_t j=0;j<p.trades.size();++j) {
            const auto& t=p.trades[j];
            fprintf(f,"%s{\"buy\":",j?",":""); item(t.buy);
            fprintf(f,",\"buyB\":"); item(t.buyB);
            fprintf(f,",\"sell\":"); item(t.sell);
            fprintf(f,",\"uses\":%d,\"maxUses\":%d,\"demand\":%d,\"specialPrice\":%d,\"priceMultiplier\":%.9g}",t.uses,t.maxUses,t.demand,t.specialPrice,t.priceMultiplier);
        }
        fprintf(f,"]}");
        firstVillager=false;
    }
    fprintf(f,"]");

    /****************************************
     * SIGNS
     ****************************************/
    fprintf(f, ",\n  \"signs\": [\n");
    bool firstSign = true;
    for (int i = 0; i < (int)fSigns.size(); i++)
    {
        MCSign *sign = fSigns[i];
        if (!sign)
            continue;

        std::string text1 = GetSignLine(sign, 0);
        std::string text2 = GetSignLine(sign, 1);
        std::string text3 = GetSignLine(sign, 2);
        std::string text4 = GetSignLine(sign, 3);

        if (!firstSign)
            fprintf(f, ",\n");
        firstSign = false;

        std::string signText = MakeSignString(sign);
        std::string villageName = sign->villageName;
        if (villageName == "")
            villageName = "None";

        fprintf(f,
                "    {\"x\": %d, \"y\": %d, \"z\": %d, \"text\": \"%s\", \"village\": \"%s\", \"lines\": [\"%s\",\"%s\",\"%s\",\"%s\"], \"backLines\": [\"%s\",\"%s\",\"%s\",\"%s\"]}",
                sign->x,
                sign->y,
                sign->z,
                JSONEscape(signText).c_str(),
                JSONEscape(villageName).c_str(), JSONEscape(text1).c_str(), JSONEscape(text2).c_str(),
                JSONEscape(text3).c_str(), JSONEscape(text4).c_str(),
                JSONEscape(ExtractTextComponentString(sign->backText[0])).c_str(),
                JSONEscape(ExtractTextComponentString(sign->backText[1])).c_str(),
                JSONEscape(ExtractTextComponentString(sign->backText[2])).c_str(),
                JSONEscape(ExtractTextComponentString(sign->backText[3])).c_str());
    }
    fprintf(f, "\n  ]");

    /****************************************
     * CHESTS
     ****************************************/
    fprintf(f, ",\n  \"chests\": [\n");
    bool firstChest = true;
    for (int i = 0; i < (int)fChests.size(); i++)
    {
        MCChest *chest = fChests[i];
        if (!chest)
            continue;

        // Empty storage locations also belong in the Atlas content overlay.
        if (!chest->ordinaryChest)
            continue;

        if (!firstChest)
            fprintf(f, ",\n");
        firstChest = false;

        std::string villageName = chest->villageName;
        if (villageName == "")
            villageName = "None";

        fprintf(f,
                "    {\"x\": %d, \"y\": %d, \"z\": %d, \"village\": \"%s\", \"contents\": [",
                chest->x,
                chest->y,
                chest->z,
                JSONEscape(villageName).c_str());

        for (int j = 0; j < (int)chest->contents.size(); j++)
        {
            if (j != 0)
                fprintf(f, ",");

            const MCSlot &slot = chest->contents[j];

            fprintf(f,
                    "{\"slot\": %d, \"count\": %d, \"item\": \"%s\", \"nativeItem\": \"%s\"}",
                    slot.fSlot,
                    slot.fCount,
                    JSONEscape(MCObjectItemIdentifier(slot)).c_str(),
                    JSONEscape(slot.fBlockName).c_str());
        }

        fprintf(f, "]}");
    }
    fprintf(f, "\n  ]");

    // Object identities are the authored custom_data, never visual guesses.
    const std::pair<const char*,const char*> layers[]={{"books",""},{"terminals","terminal"},{"cards","card"},{"binders","binder"},{"graphic_novels","graphic_novel"},{"collections","collection"},{"magazine_racks","magazine_rack"},{"arcades","cinterforge"}};
    for(const auto& layer:layers) {
        fprintf(f, ",\n  \"%s\": [\n",layer.first);
        bool first=true;
        for(const auto* chest:fChests) {
            if(!chest) continue;
            auto emit=[&](const std::string& kind,const std::string& size,const std::string& path,int count,const MCSlot* slot){
                if(!first) fprintf(f,",\n"); first=false;
                std::string title=slot?ExtractTextComponentString(slot->bookTitle):std::string();
                const bool displayed=chest->entityID=="minecraft:item_frame" || chest->entityID=="minecraft:glow_item_frame" || chest->entityID=="minecraft:item_display";
                const char* target=displayed?"display":(chest->entityID=="minecraft:lectern" || chest->entityID=="Lectern")?"lectern":"container";
                fprintf(f,"    {\"x\":%d,\"y\":%d,\"z\":%d,\"dx\":%d,\"dz\":%d,\"kind\":\"%s\",\"size\":\"%s\",\"path\":\"%s\",\"slot\":%d,\"count\":%d,\"placed\":%s,\"title\":\"%s\",\"author\":\"%s\",\"item\":\"%s\",\"target\":\"%s\",\"pages\":[",chest->x,chest->y,chest->z,chest->objectDX,chest->objectDZ,JSONEscape(kind).c_str(),JSONEscape(size).c_str(),JSONEscape(path).c_str(),slot?slot->fSlot:-1,count,slot?"false":"true",JSONEscape(title).c_str(),JSONEscape(slot?slot->bookAuthor:std::string()).c_str(),
                    JSONEscape(slot ? slot->fBlockName : std::string()).c_str(),
                    target);
                if(slot) for(size_t i=0;i<slot->bookPages.size();++i) fprintf(f,"%s\"%s\"",i?",":"",JSONEscape(ExtractTextComponentString(slot->bookPages[i])).c_str());
                fprintf(f,"]}");
            };
            if(*layer.second && chest->objectKind==layer.second) emit(chest->objectKind,chest->objectSize,"",1,nullptr);
            auto visit=[&](auto&& self,const MCSlot& slot)->void {
                bool ordinaryBook=slot.objectKind.empty() && !MCJavaBookID(slot.fBlockName).empty();
                if((*layer.second && slot.objectKind==layer.second ) || (!*layer.second && ordinaryBook)) emit(slot.objectKind,slot.objectSize,slot.slotPath,slot.fCount,&slot);
                for(const auto& child:slot.nested) self(self,child);
            };
            for(const auto& slot:chest->contents) visit(visit,slot);
        }
        fprintf(f,"\n  ]");
    }

    /****************************************
     * STRUCTURES
     ****************************************/
    fprintf(f, ",\n  \"structures\": [\n");
    for (int i = 0; i < (int)fStructures.size(); i++)
    {
        if (i != 0)
            fprintf(f, ",\n");

        fprintf(f,
                "    {\"x\": %d, \"y\": %d, \"z\": %d, "
                "\"name\": \"%s\", \"author\": \"%s\", \"metadata\": \"%s\", "
                "\"posX\": %d, \"posY\": %d, \"posZ\": %d, "
                "\"sizeX\": %d, \"sizeY\": %d, \"sizeZ\": %d, "
                "\"rotation\": \"%s\", \"mirror\": \"%s\", \"mode\": \"%s\", "
                "\"ignoreEntities\": %d, \"integrity\": %f, \"powered\": %d, "
                "\"showair\": %d, \"showboundingbox\": %d, \"seed\": %ld}",
                fStructures[i]->x,
                fStructures[i]->y,
                fStructures[i]->z,
                JSONEscape(fStructures[i]->name).c_str(),
                JSONEscape(fStructures[i]->author).c_str(),
                JSONEscape(fStructures[i]->metadata).c_str(),
                fStructures[i]->posX,
                fStructures[i]->posY,
                fStructures[i]->posZ,
                fStructures[i]->sizeX,
                fStructures[i]->sizeY,
                fStructures[i]->sizeZ,
                JSONEscape(fStructures[i]->rotation).c_str(),
                JSONEscape(fStructures[i]->mirror).c_str(),
                JSONEscape(fStructures[i]->mode).c_str(),
                fStructures[i]->ignoreEntities,
                fStructures[i]->integrity,
                fStructures[i]->powered,
                fStructures[i]->showair,
                fStructures[i]->showboundingbox,
                fStructures[i]->seed);
    }
    fprintf(f, "\n  ]");

    /****************************************
     * VOLUMES
     ****************************************/
    std::map<std::string, MC3DIntBBox> volumes;
    FindSignVolumes(volumes);

    fprintf(f, ",\n  \"volumes\": [\n");
    bool firstVolume = true;
    typedef std::map<std::string, MC3DIntBBox>::iterator iterator_bboxes;
    for (iterator_bboxes it = volumes.begin(); it != volumes.end(); ++it)
    {
        if (!firstVolume)
            fprintf(f, ",\n");
        firstVolume = false;

        MC3DIntBBox volumeBBox = it->second;
        std::string volumeName = it->first;

        fprintf(f,
                "    {\"x\": %d, \"y\": %d, \"z\": %d, "
                "\"sizeX\": %d, \"sizeY\": %d, \"sizeZ\": %d, "
                "\"name\": \"%s\"}",
                volumeBBox.min.x,
                volumeBBox.min.y,
                volumeBBox.min.z,
                volumeBBox.max.x - volumeBBox.min.x,
                volumeBBox.max.y - volumeBBox.min.y,
                volumeBBox.max.z - volumeBBox.min.z,
                JSONEscape(volumeName).c_str());
    }
    fprintf(f, "\n  ]\n");

    fprintf(f, "}\n");
    const bool ok=fflush(f)==0 && !ferror(f);
    const bool closed=fclose(f)==0;
    if (!ok || !closed) return false;
    MCLog("WritePOIsJSON wrote " + filePath);
    return true;
}

bool ExtractSignText(MCSign *signObject, int key, std::string &signText)
{
    std::string delimiter = " ";
    bool foundNonNULL = false;
    std::string jsonString = "";
    // var jsonObject=new Object();

    if (signObject->text[key] != std::string("null"))
    {
        if (foundNonNULL)
            signText += delimiter;
        foundNonNULL = true;

        jsonString = signObject->text[key];

        std::vector<std::string> signsStrings = MCSplitStringSTD(jsonString, '\"');
        std::string textString;
        if (signsStrings.size() >= 2)
            textString = signsStrings[signsStrings.size() - 2];
        else
            textString = jsonString;

        MCTrimLeft((char *)(textString.c_str()));
        MCTrimRight((char *)(textString.c_str()));

        signText += textString;
    }

    return foundNonNULL;
}

void MCWorld::GetWorkingBuffers(MCDimension dim, MCImageBuffer *&worldImage, MCImageBuffer *&depthImage, MCImageBuffer *&blockIDImage)
{
    worldImage = NULL;
    depthImage = NULL;
    blockIDImage = NULL;

    switch (dim)
    {
    case kDimensionOverworld:
        worldImage = &fOverworldImage;
        depthImage = &fOverworldDepth;
        blockIDImage = &fOverworldBlockIDs;
        break;
    case kDimensionNether:
        worldImage = &fNetherImage;
        depthImage = &fNetherDepth;
        blockIDImage = &fNetherBlockIDs;
        break;
    case kDimensionEnd:
        worldImage = &fEndImage;
        depthImage = &fEndDepth;
        blockIDImage = &fEndBlockIDs;
        break;
    }
}
void MCWorld::GetWorkingContourBuffers(MCDimension dim,
                                       MCImageBuffer*& contours, MCImageBuffer*& colorContours)
{
    contours = nullptr;
    colorContours = nullptr;
    switch (dim)
    {
        case kDimensionOverworld:
            contours = &fOverworldContour;
            colorContours = &fOverworldContourColor;
            break;
        case kDimensionNether:
            contours = &fNetherContour;
            colorContours = &fNetherContourColor;
            break;
        case kDimensionEnd:
            contours = &fEndContour;
            colorContours = &fEndContourColor;
            break;
    }
}

void MCWorld::FindSignVolumes(std::map<std::string, MC3DIntBBox> &volumes)
{

    // Gather Up The Chests and Volumes
    std::vector<std::string> chestNames;
    std::vector<MC3DIntPoint> chestLocations;

    std::map<std::string, MC3DIntBBox> signsMap;

    MC3DIntPoint location;

    for (size_t i = 0; i < fSigns.size(); i++)
    {
        MCSign *signObject = fSigns[i];

        std::string signString = MakeSignString(signObject);
        if (signString != "")
        {
            location.x = signObject->x;
            location.y = signObject->y;
            location.z = signObject->z;

            // Check for matching sign name
            if (signsMap.find(signString) == signsMap.end())
            {
                MC3DIntBBox volume;
                volume.min.x = location.x + 1;
                volume.min.y = location.y + 1;
                volume.min.z = location.z + 1;
                volume.max = volume.min;

                signsMap[signString] = volume;
            }
            else
            {
                if (location.x + 1 < signsMap[signString].min.x)
                    signsMap[signString].min.x = location.x + 1;
                if (location.y + 1 < signsMap[signString].min.y)
                    signsMap[signString].min.y = location.y + 1;
                if (location.z + 1 < signsMap[signString].min.z)
                    signsMap[signString].min.z = location.z + 1;

                if (location.x > signsMap[signString].max.x)
                    signsMap[signString].max.x = location.x;
                if (location.y > signsMap[signString].max.y)
                    signsMap[signString].max.y = location.y;
                if (location.z > signsMap[signString].max.z)
                    signsMap[signString].max.z = location.z;
            }
        }
    }

    // Iterate over the signs map and add any signs whose "MineCraft Volume" is >= 1
    typedef std::map<std::string, MC3DIntBBox>::iterator iterator_bboxes;

    for (iterator_bboxes it_signs = signsMap.begin(); it_signs != signsMap.end(); it_signs++)
    {
        MC3DIntBBox signBBox = it_signs->second;
        if (signBBox.MinecraftVolume() >= 1)
        {
            volumes[it_signs->first] = signBBox;
        }
    }
}

void MCWorld::UpdateVisualizations(MCDimension dim, MCImageType whichImage)
{
    std::string mapPathPartial, mapNamePart;
    GetMapPNGPath(fFolderName, dim, mapPathPartial, mapNamePart);
    std::string statePath = mapPathPartial + " Map State.txt";

    if (whichImage == kImageTypeAll)
    {
        // This is the critical step that populates:
        // fSigns, fChests, fStructures, fVillages
        if (!GenerateDepthAndBlockIDs(dim))
        {
            MCLog("GenerateDepthAndBlockIDs failed", statePath);
            return;
        }

        if (!GenerateMapFromBlockIDBuffer(dim))
        {
            MCLog("GenerateMapFromBlockIDBuffer failed", statePath);
            return;
        }

        MCLog("Unloading Regions.", statePath);
        UnloadRegions();

        MCLog("Generating Contours.", statePath);
        if (!GenerateContours(dim))
        {
            MCLog("GenerateContours failed", statePath);
            return;
        }

        if (!GenerateColorContoursFromGrayContours(dim))
        {
            MCLog("GenerateColorContoursFromGrayContours failed", statePath);
            return;
        }

        MCLog("Contours Generated", statePath);
    }
    else if (whichImage == kImageTypeMap)
    {
        if (!GenerateDepthAndBlockIDs(dim))
        {
            MCLog("GenerateDepthAndBlockIDs failed", statePath);
            return;
        }

        if (!GenerateMapFromBlockIDBuffer(dim))
        {
            MCLog("GenerateMapFromBlockIDBuffer failed", statePath);
            return;
        }
    }
    else if (whichImage == kImageTypeContour)
    {
        if (!GenerateContours(dim))
        {
            MCLog("GenerateContours failed", statePath);
            return;
        }

        if (!GenerateColorContoursFromGrayContours(dim))
        {
            MCLog("GenerateColorContoursFromGrayContours failed", statePath);
            return;
        }
    }
    else if (whichImage == kImageTypeGrid)
    {
        GenerateGrid(dim);
    }
}

void MCWorld::SaveMapRectToPNG(std::string filePath, MCRect &sourceRect, MCPoint &destSize, MCPoint &, MCDimension dim, std::string whichMap)
{

    MCImageBuffer worldImage;
    MCImageBuffer depthImage;
    MCImageBuffer blockIDImage;
    // MCImageBuffer gridImage;
    MCImageBuffer contourImage;
    MCImageBuffer contourColorImage;
    switch (dim)
    {
    case kDimensionOverworld:
        worldImage = fOverworldImage;
        depthImage = fOverworldDepth;
        blockIDImage = fOverworldBlockIDs;
        // gridImage = fOverworldGrid;
        contourImage = fOverworldContour;
        contourColorImage = fOverworldContourColor;
        break;
    case kDimensionNether:
        worldImage = fNetherImage;
        depthImage = fNetherDepth;
        blockIDImage = fNetherBlockIDs;
        // gridImage = fNetherGrid;
        contourImage = fNetherContour;
        contourColorImage = fNetherContourColor;
        break;
    case kDimensionEnd:
        worldImage = fEndImage;
        depthImage = fEndDepth;
        blockIDImage = fEndBlockIDs;
        // gridImage = fEndGrid;
        contourImage = fEndContour;
        contourColorImage = fEndContourColor;
        break;
    }

    if (!strncmp(whichMap.c_str(), "Map", 8))
        worldImage = worldImage;
    else if (!strncmp(whichMap.c_str(), "Contour", 8))
        worldImage = contourColorImage;
    // else if(!strncmp(whichMap.c_str(),"Grid",8))
    //     worldImage = gridImage;

    sourceRect.left += worldImage.opaqueBounds.left;
    sourceRect.top += worldImage.opaqueBounds.top;
    sourceRect.right += worldImage.opaqueBounds.left;
    sourceRect.bottom += worldImage.opaqueBounds.top;

    int bytesToAllocate = 0;
    // static
    MCImageBuffer destImage;
    if (bytesToAllocate == 0)
        memset(&destImage, 0, sizeof(MCImageBuffer));

    destImage.imageSize = destSize;
    destImage.rowBytes = destImage.imageSize.h * ((int)4);
    destImage.bitsPerPixel = 8;

    bytesToAllocate = (int32)destImage.rowBytes * (int32)destImage.imageSize.v;
    destImage.pixels = new unsigned char[bytesToAllocate];
    memset(destImage.pixels, 0, bytesToAllocate);

    MCRect destRect;
    destRect.top = 0;
    destRect.left = 0;
    destRect.right = destSize.h;
    destRect.bottom = destSize.v;

    if (sourceRect.right > worldImage.imageSize.h - 1)
        sourceRect.right = worldImage.imageSize.h - 1;
    if (sourceRect.bottom > worldImage.imageSize.v - 1)
        sourceRect.bottom = worldImage.imageSize.v - 1;

    MCScaleImageBilinear(&worldImage, &sourceRect, &destImage, &destRect, false);

    WritePNG((char *)filePath.c_str(), destImage);

    if (destImage.pixels)
        delete[] destImage.pixels;
}

int SetWorldSpawnPoint(std::string worldName, MC3DPoint spawnPoint)
{
    std::string minecraftSavesPath;
    GetMinecraftSavesPath(minecraftSavesPath);

    std::string levelFileName("/level.dat");
    std::string levelFileName2("/level.dat spawn_changed");
    std::string levelPath = minecraftSavesPath + worldName + levelFileName;
    std::string levelPath2 = minecraftSavesPath + worldName + levelFileName2;

    return SetSpawnPoint((char *)levelPath.c_str(), (char *)levelPath2.c_str(), false, spawnPoint);
}

MCImageType GetImageTypeFromImageTypeString(std::string whichImageString)
{
    MCImageType whichImage = kImageTypeAll;
    if (!strncmp(whichImageString.c_str(), "Contours", 256))
        whichImage = kImageTypeContour;
    else if (!strncmp(whichImageString.c_str(), "Grid", 256))
        whichImage = kImageTypeGrid;
    else if (!strncmp(whichImageString.c_str(), "Map", 256))
        whichImage = kImageTypeMap;

    return whichImage;
}

bool MCWorld::PrepareEmptyMapBuffers(MCDimension dim, MCRect &worldBounds)
{
    const int width = (int)(worldBounds.right - worldBounds.left);
    const int height = (int)(worldBounds.bottom - worldBounds.top);

    if (width <= 0 || height <= 0)
        return false;

    auto FreeImage = [](MCImageBuffer &image)
    {
        if (image.pixels)
            delete[] image.pixels;
        memset(&image, 0, sizeof(MCImageBuffer));
    };

    auto AllocImage = [](MCImageBuffer &image, int w, int h, int channels) -> bool
    {
        memset(&image, 0, sizeof(MCImageBuffer));
        image.imageSize.h = w;
        image.imageSize.v = h;
        image.channels = channels;
        image.bitsPerPixel = 8;
        image.rowBytes = w * channels;

        const long bytesToAllocate = (long)image.rowBytes * (long)image.imageSize.v;
        image.pixels = new unsigned char[bytesToAllocate];
        if (!image.pixels)
            return false;

        memset(image.pixels, 0, bytesToAllocate);
        image.opaqueBounds.left = 0;
        image.opaqueBounds.top = 0;
        image.opaqueBounds.right = 0;
        image.opaqueBounds.bottom = 0;
        return true;
    };

    MCImageBuffer worldImage;
    MCImageBuffer depthImage;
    MCImageBuffer blockIDImage;

    if (!AllocImage(worldImage, width, height, 4))
        return false;

    if (!AllocImage(depthImage, width, height, 2))
    {
        delete[] worldImage.pixels;
        return false;
    }

    if (!AllocImage(blockIDImage, width, height, 4))
    {
        delete[] worldImage.pixels;
        delete[] depthImage.pixels;
        return false;
    }

    switch (dim)
    {
    case kDimensionOverworld:
        FreeImage(fOverworldImage);
        FreeImage(fOverworldDepth);
        FreeImage(fOverworldBlockIDs);
        fOverworldImage = worldImage;
        fOverworldDepth = depthImage;
        fOverworldBlockIDs = blockIDImage;
        break;

    case kDimensionNether:
        FreeImage(fNetherImage);
        FreeImage(fNetherDepth);
        FreeImage(fNetherBlockIDs);
        fNetherImage = worldImage;
        fNetherDepth = depthImage;
        fNetherBlockIDs = blockIDImage;
        break;

    case kDimensionEnd:
        FreeImage(fEndImage);
        FreeImage(fEndDepth);
        FreeImage(fEndBlockIDs);
        fEndImage = worldImage;
        fEndDepth = depthImage;
        fEndBlockIDs = blockIDImage;
        break;
    }

    SetMapBounds(worldBounds, dim);
    return true;
}

bool MCWorld::DumpCurrentWorldMapOnly(std::string filePath, MCDimension dim)
{
    MCImageBuffer worldImage;

    switch (dim)
    {
    case kDimensionOverworld:
        worldImage = fOverworldImage;
        break;
    case kDimensionNether:
        worldImage = fNetherImage;
        break;
    case kDimensionEnd:
        worldImage = fEndImage;
        break;
    }

    if (!worldImage.pixels || !worldImage.imageSize.h || !worldImage.imageSize.v)
        return false;

    std::string folderPath(filePath);
    std::string separator("/");
#if WIN32
    separator = "\\";
#endif
    folderPath = folderPath.substr(0, folderPath.find_last_of(separator));
    MCCreateDirectory(folderPath);

    return WritePNGClamped((char *)filePath.c_str(), worldImage, 2048) == 0;
}
bool MCWorld::GenerateMapFromBlockIDBufferRect(MCDimension dim, const MCRect &pixelRect)
{
    if (!GetCraftMasterBlocks()->HasBlockList())
        GetCraftMasterBlocks()->ReadBlocksJSON();

    MCImageBuffer *worldImage = NULL;
    MCImageBuffer *depthImage = NULL;
    MCImageBuffer *blockIDImage = NULL;
    GetWorkingBuffers(dim, worldImage, depthImage, blockIDImage);

    if (!worldImage || !blockIDImage || !worldImage->pixels || !blockIDImage->pixels)
        return false;

    const int width = (const int)worldImage->imageSize.h;
    const int height = (const int)worldImage->imageSize.v;

    const int left = std::max(0, (int)pixelRect.left);
    const int top = std::max(0, (int)pixelRect.top);
    const int right = std::min(width, (int)pixelRect.right);
    const int bottom = std::min(height, (int)pixelRect.bottom);

    if (left >= right || top >= bottom)
        return false;

    for (int y = top; y < bottom; ++y)
    {
        unsigned char *pixelPtr = worldImage->pixels + y * worldImage->rowBytes + left * 4;
        unsigned char *blockPtr = blockIDImage->pixels + y * blockIDImage->rowBytes + left * 4;

        for (int x = left; x < right; ++x)
        {
            pixelPtr[0] = 0;
            pixelPtr[1] = 0;
            pixelPtr[2] = 0;
            pixelPtr[3] = 0;

            if (blockPtr[3])
            {
                const int idx = blockPtr[0] | (blockPtr[1] << 8);
                MCBlock *blockNode = GetCraftMasterBlocks()->GetBlockByIndex(idx);

                if (blockNode)
                {
                    MCColor24 pixelColor = blockNode->GetBlockColor();
                    pixelPtr[0] = pixelColor.red;
                    pixelPtr[1] = pixelColor.green;
                    pixelPtr[2] = pixelColor.blue;
                    pixelPtr[3] = 255;
                }
            }

            pixelPtr += 4;
            blockPtr += 4;
        }
    }

    return true;
}

void MCWorld::GatherPOIsFromAllRegionsOnDisk(MCDimension dim)
{
    ResetPOICollections();

    std::vector<MCVillageEntityPoint> allVillagerPoints;
    std::vector<MCVillageEntityPoint> allIronGolemPoints;

    std::string regionPartialPath;
    GetJavaRegionPath(dim, regionPartialPath);

    std::string separator("/");
#if WIN32
    separator = "\\";
#endif

    fRegionFolderPath = fWorldFolderPath + separator + regionPartialPath;

    std::vector<std::string> regionPathList;
    GetDirectoryListing(fRegionFolderPath, regionPathList);
    if (!regionPathList.size())
        return;

    for (size_t r = 0; r < regionPathList.size(); r++)
    {
        std::string filePath = fRegionFolderPath + separator + regionPathList[r];
        MCRegion *region = MCRegion::LoadRegion(filePath, regionPathList[r]);
        if (!region)
            continue;

        region->GetSignsList(fSigns);
        region->GetChestList(fChests);
        region->GetStructureList(fStructures);
        region->GetVillageList(fVillages);
        region->GetVillageEntityPoints(allVillagerPoints, allIronGolemPoints);
        GatherRegionTerrainPOIs(*region);

        delete region;
#if defined(__GLIBC__)
        // POI discovery is an independent second pass. Return the decoded
        // Anvil allocations before loading another region; keeping fragmented
        // per-region memory beside the large Bedrock export is not bounded.
        malloc_trim(0);
#endif
    }

    AssignVillageEntitiesToVillages(fVillages, allVillagerPoints, allIronGolemPoints);
    AssignPOIsToVillages(fVillages, fSigns, fChests);
}
// -----------------------------------------------------------------------------
// Java-first implementation: enumerate chunks from loaded regions.
// Bedrock world can override later and feed chunk tasks directly.
// -----------------------------------------------------------------------------
void MCWorld::CollectRenderableChunks(MCDimension /*dim*/, std::vector<MCChunkRenderTask> &outTasks)
{
    outTasks.clear();

    // fRegionList is already the loaded-world traversal source used by the current
    // synchronous generation path.
    for (size_t i = 0; i < fRegionList.size(); ++i)
    {
        MCRegion *region = fRegionList[i];
        if (!region)
            continue;

        for (int z = 0; z < Z_CHUNKS_PER_REGION; ++z)
        {
            for (int x = 0; x < X_CHUNKS_PER_REGION; ++x)
            {
                // This assumes MCRegion keeps the same 32x32 chunk storage it uses
                // today in FillBlockIDs / FillSchematic traversal.
                MCChunk *chunk = region->chunks[z][x];
                if (!chunk)
                    continue;

                outTasks.push_back(MCChunkRenderTask(chunk, chunk->xPos, chunk->zPos));
            }
        }
    }

    std::sort(outTasks.begin(), outTasks.end(),
              [](const MCChunkRenderTask &a, const MCChunkRenderTask &b)
              {
                  if (a.chunkZ != b.chunkZ)
                      return a.chunkZ < b.chunkZ;
                  return a.chunkX < b.chunkX;
              });
}

bool MCWorld::RegenerateWorldImageFromBlockIDs(MCDimension dim)
{
    GetCraftMasterBlocks()->ReadBlocksJSON();

    MCImageBuffer *worldImage = NULL;
    MCImageBuffer *blockIDImage = NULL;

    switch (dim)
    {
    case kDimensionOverworld:
        worldImage = &fOverworldImage;
        blockIDImage = &fOverworldBlockIDs;
        break;
    case kDimensionNether:
        worldImage = &fNetherImage;
        blockIDImage = &fNetherBlockIDs;
        break;
    case kDimensionEnd:
        worldImage = &fEndImage;
        blockIDImage = &fEndBlockIDs;
        break;
    }

    if (!worldImage || !blockIDImage || !worldImage->pixels || !blockIDImage->pixels)
        return false;

    const int width = (int)worldImage->imageSize.h;
    const int height = (int)worldImage->imageSize.v;

    if (width <= 0 || height <= 0)
        return false;

    for (int y = 0; y < height; ++y)
    {
        unsigned char *pixelPtr = worldImage->pixels + y * worldImage->rowBytes;
        unsigned char *blockPtr = blockIDImage->pixels + y * blockIDImage->rowBytes;

        for (int x = 0; x < width; ++x)
        {
            pixelPtr[0] = 0;
            pixelPtr[1] = 0;
            pixelPtr[2] = 0;
            pixelPtr[3] = 0;

            if (blockPtr[3])
            {
                int cmIndex = blockPtr[0] | (blockPtr[1] << 8);
                MCBlock *blockNode = GetCraftMasterBlocks()->GetBlockByIndex(cmIndex);

                if (blockNode)
                {
                    MCColor24 pixelColor = blockNode->GetBlockColor();
                    pixelPtr[0] = pixelColor.red;
                    pixelPtr[1] = pixelColor.green;
                    pixelPtr[2] = pixelColor.blue;
                    pixelPtr[3] = 255;
                }
            }

            pixelPtr += 4;
            blockPtr += 4;
        }
    }

    DetermineOpaqueBounds(*worldImage);
    return true;
}

void MCWorld::GatherChunkTerrainPOIs(MCChunk& chunk)
{
    ++fBiomeChunks;
    if (!chunk.GetBiomeRuns(fBiomeRuns)) ++fBiomeIncomplete;
    if (!chunk.GetGeneratedStructures(fGeneratedStructures)) ++fStructureIncomplete;
    if (!chunk.GetBuildCandidates(fBuildCandidates)) ++fBuildIncomplete;
}

void MCWorld::GatherRegionTerrainPOIs(MCRegion& region)
{
    for (auto& row:region.chunks) for (auto* chunk:row) if (chunk) GatherChunkTerrainPOIs(*chunk);
}

std::vector<MCGeneratedStructure> MCWorld::CollectBuildCandidates() const
{
    // Exclude evidence intersecting known generated starts. This is conservative:
    // real construction within a generated village may also be excluded.
    std::map<std::pair<int,int>,MCGeneratedStructure> cells;
    for (const auto& p:fBuildCandidates) {
        bool generated=false;
        for (const auto& g:fGeneratedStructures) {
            if (p.minX<=g.maxX && p.maxX>=g.minX && p.minY<=g.maxY && p.maxY>=g.minY && p.minZ<=g.maxZ && p.maxZ>=g.minZ) { generated=true; break; }
        }
        if (!generated) cells.emplace(std::make_pair(p.chunkX,p.chunkZ),p);
    }
    std::vector<MCGeneratedStructure> result;
    auto near=[](const auto& a,const auto& b) {
        return a.minX<=b.maxX+2 && a.maxX+2>=b.minX && a.minZ<=b.maxZ+2 && a.maxZ+2>=b.minZ && a.minY<=b.maxY+2 && a.maxY+2>=b.minY;
    };
    while (!cells.empty()) {
        auto first=cells.begin(); auto bounds=first->second;
        std::vector<MCGeneratedStructure> queue{bounds}; cells.erase(first);
        for (size_t i=0;i<queue.size();++i) {
            const auto p=queue[i];
            bounds.minX=std::min(bounds.minX,p.minX); bounds.maxX=std::max(bounds.maxX,p.maxX);
            bounds.minY=std::min(bounds.minY,p.minY); bounds.maxY=std::max(bounds.maxY,p.maxY);
            bounds.minZ=std::min(bounds.minZ,p.minZ); bounds.maxZ=std::max(bounds.maxZ,p.maxZ);
            for (const auto& d:std::vector<std::pair<int,int>>{{-1,0},{1,0},{0,-1},{0,1}}) {
                auto it=cells.find({p.chunkX+d.first,p.chunkZ+d.second});
                if (it!=cells.end() && near(p,it->second)) { queue.push_back(it->second); cells.erase(it); }
            }
        }
        result.push_back(bounds);
    }
    return result;
}

void MCWorld::WriteBuildPOIs(FILE* f)
{
    fprintf(f,"  \"buildCoverage\": {\"chunks\":%zu,\"incompleteChunks\":%zu},\n  \"builds\": [\n",fBiomeChunks,fBuildIncomplete);
    bool first=true;
    for (const auto& p:CollectBuildCandidates()) {
        fprintf(f,"%s    {\"type\":\"minecraft:build\",\"startChunk\":[%d,%d],\"bounds\":[%d,%d,%d,%d,%d,%d],\"x\":%d,\"y\":%d,\"z\":%d}",first?"":",\n",p.chunkX,p.chunkZ,p.minX,p.minY,p.minZ,p.maxX,p.maxY,p.maxZ,p.minX+(p.maxX-p.minX)/2,p.minY+(p.maxY-p.minY)/2,p.minZ+(p.maxZ-p.minZ)/2);
        first=false;
    }
    fprintf(f,"\n  ],\n");
}

void MCWorld::WriteGeneratedStructurePOIs(FILE* f)
{
    // One start per type/owning chunk. Deterministic order across cache hits.
    std::map<std::tuple<std::string,int,int>,MCGeneratedStructure> starts;
    for (const auto& p:fGeneratedStructures) {
        auto it=starts.emplace(std::make_tuple(p.type,p.chunkX,p.chunkZ),p);
        if (!it.second) {
            auto& b=it.first->second;
            b.minX=std::min(b.minX,p.minX);b.minY=std::min(b.minY,p.minY);b.minZ=std::min(b.minZ,p.minZ);
            b.maxX=std::max(b.maxX,p.maxX);b.maxY=std::max(b.maxY,p.maxY);b.maxZ=std::max(b.maxZ,p.maxZ);
        }
    }
    fprintf(f,"  \"structureCoverage\": {\"chunks\":%zu,\"incompleteChunks\":%zu},\n  \"generatedStructures\": [\n",fBiomeChunks,fStructureIncomplete);
    bool first=true;
    for (const auto& entry:starts) {
        const auto& p=entry.second;
        const int x=p.minX+(p.maxX-p.minX)/2, y=p.minY+(p.maxY-p.minY)/2, z=p.minZ+(p.maxZ-p.minZ)/2;
        fprintf(f,"%s    {\"type\":\"%s\",\"startChunk\":[%d,%d],\"x\":%d,\"y\":%d,\"z\":%d,\"bounds\":[%d,%d,%d,%d,%d,%d]}",first?"":",\n",JSONEscape(p.type).c_str(),p.chunkX,p.chunkZ,x,y,z,p.minX,p.minY,p.minZ,p.maxX,p.maxY,p.maxZ);
        first=false;
    }
    fprintf(f,"\n  ],\n");
}

std::vector<MCBiomeRegion> MCWorld::CollectBiomeRegions(const std::vector<MCBiomeRegion>& previous)
{
    // Merge six-connected samples across chunk and region boundaries. Work on
    // compact vertical spans, not a full 3D array or a raster of the world.
    auto& runs=fBiomeRuns;
    std::sort(runs.begin(),runs.end(),[](const auto& a,const auto& b) {
        return std::tie(a.x,a.z,a.minY,a.maxY,a.type)<std::tie(b.x,b.z,b.minY,b.maxY,b.type);
    });
    const size_t n=runs.size();
    std::vector<size_t> parents(n);
    std::vector<unsigned char> rank(n,0);
    std::iota(parents.begin(),parents.end(),size_t(0));
    auto root=[&](size_t i) { while (parents[i]!=i) { parents[i]=parents[parents[i]]; i=parents[i]; } return i; };
    auto join=[&](size_t a,size_t b) {
        a=root(a); b=root(b); if (a==b) return;
        if (rank[a]<rank[b]) std::swap(a,b);
        parents[b]=a; if (rank[a]==rank[b]) ++rank[a];
    };
    using Column=std::pair<int,int>;
    auto column=[](const MCBiomeRun& b) { return Column(b.x,b.z); };
    auto start=[&](Column key) {
        return size_t(std::lower_bound(runs.begin(),runs.end(),key,[&](const auto& b,const Column& c){return column(b)<c;})-runs.begin());
    };
    for (size_t i=0;i<n;) {
        const auto c=column(runs[i]);
        size_t end=i+1; while (end<n && column(runs[end])==c) ++end;
        for (size_t a=i+1;a<end;++a)
            if (runs[a-1].type==runs[a].type && runs[a-1].maxY+1==runs[a].minY) join(a-1,a);
        for (const Column& other:{Column(c.first-1,c.second),Column(c.first,c.second-1)}) {
            size_t a=i,b=start(other);
            while (a<end && b<n && column(runs[b])==other) {
                if (runs[a].maxY<runs[b].minY) {++a; continue;}
                if (runs[b].maxY<runs[a].minY) {++b; continue;}
                if (runs[a].type==runs[b].type) join(a,b);
                if (runs[a].maxY<runs[b].maxY) ++a; else ++b;
            }
        }
        i=end;
    }
    struct Region {
        int ax=0,ay=0,az=0, cx=0,cy=0,cz=0;
        bool oldAnchor=false;
        uint64_t count=0;
        double sx=0,sy=0,sz=0, distance=std::numeric_limits<double>::infinity();
        std::string type;
    };
    std::map<size_t,Region> regions;
    for (size_t i=0;i<n;++i) {
        const auto& b=runs[i]; auto& region=regions[root(i)];
        if (!region.count) {region.ax=b.x;region.ay=b.minY;region.az=b.z;region.type=b.type;}
        const uint64_t count=b.maxY-b.minY+1;
        region.count+=count;
        region.sx+=double(b.x)*count; region.sz+=double(b.z)*count;
        region.sy+=(double(b.minY)+b.maxY)*0.5*count;
    }
    // Existing identities survive growth even if the geometric center moves.
    // On a merge, retain the lexicographically first surviving anchor; on a
    // split, only the component containing the old anchor retains that ID.
    for (const auto& p:previous) {
        const int x=p.anchorX,y=p.anchorY,z=p.anchorZ; const Column c(x,z);
        for (size_t i=start(c);i<n && column(runs[i])==c;++i) {
            const auto& b=runs[i]; if (b.type!=p.type || y<b.minY || y>b.maxY) continue;
            auto& region=regions.at(root(i));
            if (!region.oldAnchor || std::tie(x,z,y)<std::tie(region.ax,region.az,region.ay)) {
                region.ax=x; region.ay=y; region.az=z; region.oldAnchor=true;
            }
            break;
        }
    }
    // Choose an actual sample nearest the centroid, not an empty midpoint
    // between disconnected arms. This is a map location, not a safe spawn.
    for (auto& entry:regions) { auto& r=entry.second; r.sx/=r.count; r.sy/=r.count; r.sz/=r.count; }
    for (size_t i=0;i<n;++i) {
        const auto& b=runs[i]; auto& r=regions.at(root(i));
        const int y=std::clamp(int(std::round(r.sy)),b.minY,b.maxY);
        const double dx=b.x-r.sx,dy=y-r.sy,dz=b.z-r.sz,d=dx*dx+dy*dy+dz*dz;
        if (d<r.distance) {r.distance=d;r.cx=b.x;r.cy=y;r.cz=b.z;}
    }
    std::vector<MCBiomeRegion> result;
    result.reserve(regions.size());
    for (const auto& entry:regions) {
        const auto& r=entry.second;
        result.push_back({r.type,r.ax,r.ay,r.az,r.cx*4+2,r.cy*4+2,r.cz*4+2,r.count});
    }
    std::sort(result.begin(),result.end(),[](const auto& a,const auto& b) {
        return std::tie(a.type,a.anchorX,a.anchorZ,a.anchorY)<std::tie(b.type,b.anchorX,b.anchorZ,b.anchorY);
    });
    return result;
}

void MCWorld::WriteBiomePOIs(FILE* f, const std::string& previousPath)
{
    std::vector<MCBiomeRegion> anchors;
    std::ifstream previous(previousPath,std::ios::binary);
    if (previous) {
        std::ostringstream bytes; bytes<<previous.rdbuf(); rapidjson::Document old; old.Parse(bytes.str().c_str());
        if (old.IsObject()&&old.HasMember("biomes")&&old["biomes"].IsArray()) for (const auto& p:old["biomes"].GetArray()) {
            if (!p.IsObject() || !p.HasMember("type") || !p["type"].IsString() || !p.HasMember("anchor") || !p["anchor"].IsArray()) continue;
            const auto& a=p["anchor"]; if (a.Size()!=3 || !a[0].IsInt() || !a[1].IsInt() || !a[2].IsInt()) continue;
            anchors.push_back({p["type"].GetString(),a[0].GetInt(),a[1].GetInt(),a[2].GetInt()});
        }
    }
    const auto regions=CollectBiomeRegions(anchors);
    fprintf(f,"  \"biomeCoverage\": {\"chunks\":%zu,\"incompleteChunks\":%zu},\n  \"biomes\": [\n",fBiomeChunks,fBiomeIncomplete);
    bool first=true;
    for (const auto& r:regions) {
        fprintf(f,"%s    {\"type\":\"%s\",\"anchor\":[%d,%d,%d],\"x\":%d,\"y\":%d,\"z\":%d,\"samples\":%llu}",first?"":",\n",JSONEscape(r.type).c_str(),r.anchorX,r.anchorY,r.anchorZ,r.x,r.y,r.z,(unsigned long long)r.samples);
        first=false;
    }
    fprintf(f,"\n  ],\n");
}

void MCWorld::ResetPOICollections()
{
    for (size_t i = 0; i < fSigns.size(); i++)
        delete fSigns[i];
    fSigns.clear();

    for (size_t i = 0; i < fChests.size(); i++)
        delete fChests[i];
    fChests.clear();

    for (size_t i = 0; i < fStructures.size(); i++)
        delete fStructures[i];
    fStructures.clear();

    for (size_t i = 0; i < fVillages.size(); i++)
        delete fVillages[i];
    fVillages.clear();
    fIndexedVillagers.clear();
    fBiomeRuns.clear();
    fGeneratedStructures.clear();
    fBuildCandidates.clear();
    fBuildIncomplete=0;
    fStructureIncomplete=0;
    fBiomeChunks=fBiomeIncomplete=0;
}

void MCWorld::AccumulatePOIsFromChunk(
    MCChunk *chunk,
    std::vector<MCVillageEntityPoint> &villagerPoints,
    std::vector<MCVillageEntityPoint> &ironGolemPoints)
{
    if (!chunk)
        return;

    chunk->GetSignsList(fSigns);
    chunk->GetChestList(fChests);
    chunk->GetStructureList(fStructures);
    chunk->GetVillageList(fVillages);
    chunk->GetVillageEntityPoints(villagerPoints, ironGolemPoints);
    GatherChunkTerrainPOIs(*chunk);
}

void MCWorld::FinalizePOICollections(
    std::vector<MCVillageEntityPoint> &villagerPoints,
    std::vector<MCVillageEntityPoint> &ironGolemPoints)
{
    AssignVillageEntitiesToVillages(fVillages, villagerPoints, ironGolemPoints);
    AssignPOIsToVillages(fVillages, fSigns, fChests);
}

// Compact raw POI records, before cross-region village assignment. This is a
// derived cache, not a new public format. Quoted strings preserve full sign
// JSON, item IDs and structure metadata; source fingerprints gate reuse.
std::string MCWorld::EncodeRegionPOIs(MCRegion& region,const std::string& fingerprint)
{
    MCWorld raw;
    std::vector<MCVillageEntityPoint> villagers,golems;
    region.GetSignsList(raw.fSigns);
    region.GetChestList(raw.fChests);
    region.GetStructureList(raw.fStructures);
    region.GetVillageSeeds(raw.fVillages);
    region.GetVillageEntityPoints(villagers,golems);
    raw.GatherRegionTerrainPOIs(region);
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(std::numeric_limits<float>::max_digits10);
    out << RegionPOISchema << ' ' << fingerprint << '\n';
    auto pos=[&](char kind,const MCTileEntity* p) {
        out << kind << ' ' << p->x << ' ' << p->y << ' ' << p->z;
    };
    for (const auto* p : raw.fSigns) {
        pos('S',p);
        for (const auto& line:p->text) out << ' ' << std::quoted(line);
        for (const auto& line:p->backText) out << ' ' << std::quoted(line);
        out << '\n';
    }
    for (const auto* p : raw.fChests) {
        pos('C',p); out << ' ' << std::quoted(p->entityID) << ' ' << std::quoted(p->objectKind) << ' ' << std::quoted(p->objectSize) << ' ' << p->objectDX << ' ' << p->objectDZ << ' ' << p->ordinaryChest << ' ' << p->contents.size();
        auto writeSlot=[&](auto&& self,const MCSlot& slot)->void {
            out << ' ' << slot.fSlot << ' ' << slot.fCount << ' ' << std::quoted(slot.fBlockName)
                << ' ' << std::quoted(slot.objectKind) << ' ' << std::quoted(slot.objectSize) << ' ' << std::quoted(slot.slotPath)
                << ' ' << std::quoted(slot.bookTitle) << ' ' << std::quoted(slot.bookAuthor) << ' ' << slot.bookPages.size();
            for (const auto& page:slot.bookPages) out << ' ' << std::quoted(page);
            out << ' ' << slot.nested.size();
            for(const auto& child:slot.nested) self(self,child);
        };
        for(const auto& slot:p->contents) writeSlot(writeSlot,slot);
        out << '\n';
    }
    for (const auto* p : raw.fStructures) {
        pos('T',p);
        out << ' ' << std::quoted(p->name) << ' ' << std::quoted(p->author) << ' ' << std::quoted(p->metadata)
            << ' ' << p->posX << ' ' << p->posY << ' ' << p->posZ
            << ' ' << p->sizeX << ' ' << p->sizeY << ' ' << p->sizeZ
            << ' ' << std::quoted(p->rotation) << ' ' << std::quoted(p->mirror) << ' ' << std::quoted(p->mode)
            << ' ' << int(p->ignoreEntities) << ' ' << p->integrity << ' ' << int(p->powered)
            << ' ' << int(p->showair) << ' ' << int(p->showboundingbox) << ' ' << p->seed << '\n';
    }
    for (const auto* p : raw.fVillages)
        out << "B " << p->bellX << ' ' << p->bellY << ' ' << p->bellZ
            << ' ' << p->minX << ' ' << p->minZ << ' ' << p->maxX << ' ' << p->maxZ
            << ' ' << p->bellCount << ' ' << std::quoted(p->nameForSorting) << '\n';
    auto points=[&](char kind,const std::vector<MCVillageEntityPoint>& list) {
        for (const auto& p:list) {
            out << kind << ' ' << p.x << ' ' << p.z << ' ' << p.y << ' ' << std::quoted(p.extra) << ' ' << std::quoted(p.name) << ' ' << std::quoted(p.uuid) << ' ' << p.wandering << ' ' << p.level << ' ' << p.trades.size();
            auto item=[&](const MCTradeItem& a) { out << ' ' << std::quoted(a.id) << ' ' << a.count << ' ' << std::quoted(a.enchantments); };
            for (const auto& t:p.trades) {
                item(t.buy); item(t.buyB); item(t.sell);
                out << ' ' << t.uses << ' ' << t.maxUses << ' ' << t.demand << ' ' << t.specialPrice << ' ' << t.priceMultiplier;
            }
            out << '\n';
        }
    };
    points('V',villagers); points('G',golems);
    out << "D " << raw.fBiomeChunks << ' ' << raw.fBiomeIncomplete << ' ' << raw.fStructureIncomplete << ' ' << raw.fBuildIncomplete << '\n';
    for (const auto& p:raw.fGeneratedStructures)
        out << "J " << std::quoted(p.type) << ' ' << p.chunkX << ' ' << p.chunkZ << ' '
            << p.minX << ' ' << p.minY << ' ' << p.minZ << ' ' << p.maxX << ' ' << p.maxY << ' ' << p.maxZ << '\n';
    for (const auto& p:raw.fBuildCandidates)
        out << "K " << p.chunkX << ' ' << p.chunkZ << ' ' << p.minX << ' ' << p.minY << ' ' << p.minZ << ' ' << p.maxX << ' ' << p.maxY << ' ' << p.maxZ << '\n';
    for (const auto& b:raw.fBiomeRuns)
        out << "I " << b.x << ' ' << b.z << ' ' << b.minY << ' ' << b.maxY << ' ' << std::quoted(b.type) << '\n';
    out << "END\n";
    return out.str();
}

bool MCWorld::AppendRegionPOIs(const std::string& encoded,const std::string& fingerprint,
                                std::vector<MCVillageEntityPoint>& villagers,
                                std::vector<MCVillageEntityPoint>& golems)
{
    // Parse into a temporary owner so a malformed cache cannot partially
    // mutate the accumulated world records. Only transfer after END and EOF.
    MCWorld raw;
    std::vector<MCVillageEntityPoint> localVillagers,localGolems;
    std::istringstream in(encoded);
    in.imbue(std::locale::classic());
    std::string header,kind;
    if (!std::getline(in,header) || header!=std::string(RegionPOISchema)+" "+fingerprint) return false;
    auto pos=[&](MCTileEntity* p) { return bool(in >> p->x >> p->y >> p->z); };
    size_t records=0;
    bool biomeCoverage=false;
    while (in >> kind) {
        if (kind=="END") {
            std::string extra;
            if (in >> extra || !biomeCoverage) return false;
            fSigns.insert(fSigns.end(),raw.fSigns.begin(),raw.fSigns.end()); raw.fSigns.clear();
            fChests.insert(fChests.end(),raw.fChests.begin(),raw.fChests.end()); raw.fChests.clear();
            fStructures.insert(fStructures.end(),raw.fStructures.begin(),raw.fStructures.end()); raw.fStructures.clear();
            MCRegion::MergeVillageSeeds(fVillages,raw.fVillages); raw.fVillages.clear();
            villagers.insert(villagers.end(),localVillagers.begin(),localVillagers.end());
            golems.insert(golems.end(),localGolems.begin(),localGolems.end());
            fBiomeChunks+=raw.fBiomeChunks; fBiomeIncomplete+=raw.fBiomeIncomplete;
            fStructureIncomplete+=raw.fStructureIncomplete;
            fBuildIncomplete+=raw.fBuildIncomplete;
            fBuildCandidates.insert(fBuildCandidates.end(),raw.fBuildCandidates.begin(),raw.fBuildCandidates.end());
            fGeneratedStructures.insert(fGeneratedStructures.end(),std::make_move_iterator(raw.fGeneratedStructures.begin()),std::make_move_iterator(raw.fGeneratedStructures.end()));
            fBiomeRuns.insert(fBiomeRuns.end(),std::make_move_iterator(raw.fBiomeRuns.begin()),std::make_move_iterator(raw.fBiomeRuns.end()));
            return true;
        }
        if (++records>1000000) return false;
        if (kind=="S") {
            auto p=std::make_unique<MCSign>();
            if (!pos(p.get())) return false;
            for (auto& line:p->text) if (!(in >> std::quoted(line))) return false;
            for (auto& line:p->backText) if (!(in >> std::quoted(line))) return false;
            raw.fSigns.push_back(p.release());
        } else if (kind=="C") {
            auto p=std::make_unique<MCChest>();
            size_t count=0;
            if (!pos(p.get()) || !(in >> std::quoted(p->entityID) >> std::quoted(p->objectKind) >> std::quoted(p->objectSize) >> p->objectDX >> p->objectDZ >> p->ordinaryChest >> count) || count>100000) return false;
            size_t total=0;
            auto readSlot=[&](auto&& self,std::vector<MCSlot>& dest,unsigned depth)->bool {
                if(depth>32 || ++total>1000000) return false;
                int slot=0,n=0;std::string item;
                if(!(in>>slot>>n>>std::quoted(item))) return false;
                MCSlot book(item,slot,n);size_t pages=0,children=0;
                if(!(in>>std::quoted(book.objectKind)>>std::quoted(book.objectSize)>>std::quoted(book.slotPath)>>std::quoted(book.bookTitle)>>std::quoted(book.bookAuthor)>>pages)||pages>10000) return false;
                for(size_t page=0;page<pages;++page){std::string text;if(!(in>>std::quoted(text)))return false;book.bookPages.push_back(std::move(text));}
                if(!(in>>children)||children>100000) return false;
                for(size_t j=0;j<children;++j) if(!self(self,book.nested,depth+1)) return false;
                dest.push_back(std::move(book));return true;
            };
            for(size_t i=0;i<count;++i) if(!readSlot(readSlot,p->contents,0)) return false;
            raw.fChests.push_back(p.release());
        } else if (kind=="T") {
            auto p=std::make_unique<MCStructure>();
            int ignore,powered,air,box;
            if (!pos(p.get()) || !(in >> std::quoted(p->name) >> std::quoted(p->author) >> std::quoted(p->metadata)
                >> p->posX >> p->posY >> p->posZ >> p->sizeX >> p->sizeY >> p->sizeZ
                >> std::quoted(p->rotation) >> std::quoted(p->mirror) >> std::quoted(p->mode)
                >> ignore >> p->integrity >> powered >> air >> box >> p->seed)) return false;
            p->ignoreEntities=(char)ignore; p->powered=(char)powered;
            p->showair=(char)air; p->showboundingbox=(char)box;
            raw.fStructures.push_back(p.release());
        } else if (kind=="B") {
            auto p=std::make_unique<MCVillageInfo>();
            if (!(in >> p->bellX >> p->bellY >> p->bellZ >> p->minX >> p->minZ >> p->maxX >> p->maxZ
                >> p->bellCount >> std::quoted(p->nameForSorting)) || p->bellCount!=1) return false;
            raw.fVillages.push_back(p.release());
        } else if (kind=="D") {
            if (biomeCoverage || !(in>>raw.fBiomeChunks>>raw.fBiomeIncomplete>>raw.fStructureIncomplete>>raw.fBuildIncomplete) || raw.fBuildIncomplete>raw.fBiomeChunks || raw.fBiomeChunks>1024 || raw.fBiomeIncomplete>raw.fBiomeChunks || raw.fStructureIncomplete>raw.fBiomeChunks) return false;
            biomeCoverage=true;
        } else if (kind=="J") {
            MCGeneratedStructure p;
            if (!(in>>std::quoted(p.type)>>p.chunkX>>p.chunkZ>>p.minX>>p.minY>>p.minZ>>p.maxX>>p.maxY>>p.maxZ) || !p.Valid()) return false;
            raw.fGeneratedStructures.push_back(std::move(p));
        } else if (kind=="K") {
            MCGeneratedStructure p; p.type="minecraft:build";
            if (!(in>>p.chunkX>>p.chunkZ>>p.minX>>p.minY>>p.minZ>>p.maxX>>p.maxY>>p.maxZ) || !p.Valid() || p.minX<p.chunkX*16 || p.maxX>p.chunkX*16+15 || p.minZ<p.chunkZ*16 || p.maxZ>p.chunkZ*16+15) return false;
            raw.fBuildCandidates.push_back(std::move(p));
        } else if (kind=="I") {
            MCBiomeRun b;
            if (!(in>>b.x>>b.z>>b.minY>>b.maxY>>std::quoted(b.type)) || b.x < -7500000 || b.x > 7500000 || b.z < -7500000 || b.z > 7500000 || b.minY < -512 || b.maxY > 511 || b.minY>b.maxY || b.type.empty() || b.type.size()>256) return false;
            raw.fBiomeRuns.push_back(std::move(b));
        } else if (kind=="V" || kind=="G") {
            MCVillageEntityPoint p;
            size_t count=0;
            if (!(in >> p.x >> p.z >> p.y >> std::quoted(p.extra) >> std::quoted(p.name) >> std::quoted(p.uuid) >> p.wandering >> p.level >> count) || count>10000) return false;
            auto item=[&](MCTradeItem& a) { return bool(in >> std::quoted(a.id) >> a.count >> std::quoted(a.enchantments)) && a.count>=0; };
            for(size_t j=0;j<count;++j) {
                MCTradeOffer t;
                if(!item(t.buy)||!item(t.buyB)||!item(t.sell)||!(in>>t.uses>>t.maxUses>>t.demand>>t.specialPrice>>t.priceMultiplier)||!std::isfinite(t.priceMultiplier)||t.priceMultiplier<0||t.uses<0||t.maxUses<0||t.buy.count<=0||t.sell.count<=0) return false;
                p.trades.push_back(std::move(t));
            }
            (kind=="V"?localVillagers:localGolems).push_back(p);
        } else return false;
    }
    return false;
}

bool MCWorld::WriteCollectedPOIs(const std::string& partialPath)
{
    namespace fs=std::filesystem;
    const std::string pending=partialPath+".part";
    if (!WritePOIsJSON(pending)) return false;
    const fs::path temp=pending+" POIs.json",target=partialPath+" POIs.json";
    std::error_code ec;
#ifdef _WIN32
    fs::remove(target,ec);
    if (ec) return false;
#endif
    fs::rename(temp,target,ec);
    return !ec;
}
