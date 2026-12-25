//
//  CraftMaster
//
//  Copyright (c) 2015 falco. All rights reserved.
//

#ifndef __MCWorld__
#define __MCWorld__

#include "CraftMaster/Core/CraftMasterTypes.h"
#include "CraftMaster/Assets/CraftMasterAsset.h"

#include "CraftMaster/FormatSupport/minecraft/MCNBT.h"
#include "CraftMaster/FormatSupport/minecraft/MCRegion.h"
#include "CraftMaster/FormatSupport/minecraft/MCLevel.h"
#include "CraftMaster/FormatSupport/minecraft/MCBlock.h"
#include "CraftMaster/FormatSupport/minecraft/MCSchematic.h"

/*
	
*/
struct MCBiomeRegion {
    std::string type;
    int anchorX=0, anchorY=0, anchorZ=0; // saved quart coordinates
    int x=0, y=0, z=0; // representative block coordinates
    uint64_t samples=0;
};

struct MCChunkRenderTask
{
    MCChunk* chunk;
    int chunkX;
    int chunkZ;

    MCChunkRenderTask()
        : chunk(NULL), chunkX(0), chunkZ(0)
    {
    }

    MCChunkRenderTask(MCChunk* c, int x, int z)
        : chunk(c), chunkX(x), chunkZ(z)
    {
    }
};



class MCWorld : public MCAsset{
public:
	MCWorld();
	~MCWorld();
    
    //Overridden for Bedrock
    virtual int                 LoadLevel(char *path, std::string folderName, MCDimension dim);
	virtual int					LoadWorld(char *path, std::string folderName, MCDimension dim);
    virtual void                UnloadRegions();
    virtual void                CalculateWorldBounds(MCRect &worldBounds, MCDimension dim,std::string levelName);
    virtual void                CollectRenderableChunks(MCDimension dim, std::vector<MCChunkRenderTask>& outTasks);
    
    
	void						CreateDefaultWorld(std::string worldName);
	int							Write();
    bool                        GenerateMap(MCDimension dim);
    void                        GetMap(MCImageBuffer &map, MCImageBuffer &depth, MCDimension dim);
	void						SaveMapRectToPNG(std::string filePath, MCRect &sourceRect, MCPoint &destSize, MCPoint &imageSize, MCDimension dim, std::string whichMap);
    
    void                        UnloadMap();
    
    
    void                        CopyTexturesToMap(MCImageBuffer* source, MCRect *srcRect, MCImageBuffer* dest, MCRect *destRect);

    // Step 1 - Generate the deptha and block ID buffers
    bool                        GenerateDepthAndBlockIDs(MCDimension dim);
    
    // Step 2 - Generate the contours
    bool                        GenerateContours(MCDimension dim);

    // Step 3 - Use generated maps and create visualizations
    void                        UpdateVisualizations(MCDimension dim, MCImageType whichImage);
    bool                        GenerateColorContoursFromGrayContours(MCDimension dim);
    bool                        GenerateGrid(MCDimension dim);
    bool                        GenerateMapFromBlockIDBuffer(MCDimension dim);
    
    bool                        DumpMaps(std::string filePath,MCDimension dim);
    
	void                        GetMapBounds(MCRect &mapBounds,MCDimension dim,std::string levelName);
    void                        SetMapBounds(MCRect &mapBounds,MCDimension dim);
    
    void                        ExtractSchematic(MCRect &mapBounds,int minY, int maxY,MCDimension dim, std::string fileName, MCSchematic &schematic,std::string &schematicPath);
    

    MCLevel                     *GetLevel() { return fLevel;}
    void                        AssignPOIsToVillages(std::vector<MCVillageInfo*> &villages,std::vector<MCSign*> &signs,std::vector<MCChest*> &chests);
    void                        AssignVillageEntitiesToVillages(std::vector<MCVillageInfo*> &villages,
                                                                std::vector<MCVillageEntityPoint> &villagers,
                                                                std::vector<MCVillageEntityPoint> &ironGolems);
    bool                        WriteEmptyWorldMapPNG(std::string filePath, MCDimension dim);
    
    void                                    GatherPOIsFromAllRegionsOnDisk(MCDimension dim);
private:
    void						ScanRegionDirectory();
	void                        GetBlockIDImage(MCDimension dim, MCImageBuffer &blockIDImage);
	void                        GetContourImage(MCDimension dim, MCImageBuffer &contourImage);
    
    void                        GetColorContourImage(MCDimension dim, MCImageBuffer &contourImage);

    bool                        WritePOIsJSON(std::string partialPath);
    void                        SortSigns();
    void                        SortStructures();
    
    void                        FindSignVolumes(std::map<std::string, MC3DIntBBox> &volumes);
    void                        GetVillageList(std::vector<MCVillageInfo*> &villages, MCDimension dim);
    
	MCLevel									*fLevel;
    

	std::string								fRegionFolderPath;
	
	std::vector<MCRegion*>					fRegionList;
    
	MCImageBuffer							fOverworldImage;
	MCImageBuffer							fNetherImage;
	MCImageBuffer							fEndImage;
    
    
    MCImageBuffer							fOverworldContourColor;
    MCImageBuffer							fNetherContourColor;
    MCImageBuffer							fEndContourColor;
    
	void									ViewWorld(char *path){ /*Load level and fill cache*/ }
	void									MoveUser(int x, int y, int z) { /*Move camera, Update cache (if necessary, in thread)*/ }
	void									UpdateCache(int dx, int dz) {}
	void									Render() {}
	
	MCPoint									fUserLocation;
	MCRect									fCacheBounds;
	std::vector<MCRegionArray>				fRegionCache;
    
    //Grid
    //MCImageBuffer							fOverworldGrid;
    //MCImageBuffer							fNetherGrid;
    //MCImageBuffer							fEndGrid;
    
    MCRect                                  fOverworldMapBounds;
    MCRect                                  fNetherMapBounds;
    MCRect                                  fEndMapBounds;
    
	std::string								GetChestString(int x,int y,int z,std::vector<MCChest *> &chests, std::string chestName);
	
	void									SaveChestAsPalette(std::string chestName, MCChest &chest);


    std::vector<MCSign*>                    fSigns;
    std::vector<MCChest*>                   fChests;
    std::vector<MCStructure*>               fStructures;
    std::vector<MCVillageInfo*>             fVillages;
    std::vector<MCVillageEntityPoint>       fIndexedVillagers;
    std::vector<MCBiomeRun>                 fBiomeRuns;
    size_t                                 fBiomeChunks=0, fBiomeIncomplete=0;
    std::vector<MCGeneratedStructure> fGeneratedStructures;
    size_t fStructureIncomplete=0;
    std::vector<MCGeneratedStructure> fBuildCandidates;
    size_t fBuildIncomplete=0;
    void WriteBuildPOIs(FILE* f);
    void GatherRegionTerrainPOIs(MCRegion& region);
    void GatherChunkTerrainPOIs(MCChunk& chunk);
    void WriteGeneratedStructurePOIs(FILE* f);
    void WriteBiomePOIs(FILE* f, const std::string& previousPath);
     
public:
    
    bool                                    PrepareEmptyMapBuffers(MCDimension dim, MCRect& worldBounds);
    bool                                    RegenerateWorldImageFromBlockIDs(MCDimension dim);
    void                                    GetWorkingBuffers(MCDimension dim, MCImageBuffer*& worldImage, MCImageBuffer*& depthImage, MCImageBuffer*& blockIDImage);
    
    bool                                    GenerateMapFromBlockIDBufferRect(MCDimension dim, const MCRect& pixelRect);
    void                                    GetWorkingContourBuffers(MCDimension dim, MCImageBuffer*& contours, MCImageBuffer*& colorContours);
    bool                                    DumpCurrentWorldMapOnly(std::string filePath, MCDimension dim);
    
    MCImageBuffer                            fOverworldDepth;
    MCImageBuffer                            fNetherDepth;
    MCImageBuffer                            fEndDepth;
    
    MCImageBuffer                            fOverworldBlockIDs;
    MCImageBuffer                            fNetherBlockIDs;
    MCImageBuffer                            fEndBlockIDs;
    
    
    MCImageBuffer                            fOverworldContour;
    MCImageBuffer                            fNetherContour;
    MCImageBuffer                            fEndContour;
    
    std::string                                fWorldFolderPath;
    MCWorldFormat                           fFormat;
    std::string                                fFolderName;
    
public:
    //Accumulator
    std::vector<MCBiomeRegion> CollectBiomeRegions(const std::vector<MCBiomeRegion>& previous = {});
    const std::vector<MCGeneratedStructure>& GeneratedStructures() const { return fGeneratedStructures; }
    void ResetPOICollections();
    void AccumulatePOIsFromChunk(
        MCChunk* chunk,
        std::vector<MCVillageEntityPoint>& villagerPoints,
        std::vector<MCVillageEntityPoint>& ironGolemPoints);
    void FinalizePOICollections(
        std::vector<MCVillageEntityPoint>& villagerPoints,
        std::vector<MCVillageEntityPoint>& ironGolemPoints);
    bool                        WritePOIsOnly(std::string partialPath, MCDimension dim);
    std::vector<MCGeneratedStructure> CollectBuildCandidates() const;
    static constexpr const char* RegionPOISchema = "CraftMasterPOI/11";
    static std::string          EncodeRegionPOIs(MCRegion& region, const std::string& fingerprint);
    bool                        AppendRegionPOIs(const std::string& encoded, const std::string& fingerprint,
                                                std::vector<MCVillageEntityPoint>& villagers,
                                                std::vector<MCVillageEntityPoint>& golems);
    bool                        WriteCollectedPOIs(const std::string& partialPath);
    
};

std::string JSONEscape(const std::string& s);

#ifdef __cplusplus
extern "C" {
#endif
	
int SetWorldSpawnPoint(std::string worldName, MC3DPoint spawnPoint);

MCImageType GetImageTypeFromImageTypeString(std::string whichImageString);


#ifdef __cplusplus
}
#endif

#endif
