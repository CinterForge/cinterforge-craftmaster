#ifndef __MCChunk__
#define __MCChunk__

#include <cstdint>
#include "CraftMaster/Core/CraftMasterTypes.h"
#include "CraftMaster/FormatSupport/minecraft/MCNBT.h"

/*
Chunks are stored in NBT format, with this structure (see Block Format below for the ordering of the blocks within each array):


 The root tag.

 Level: Chunk data.

 xPos: X position of the chunk.

 zPos: Z position of the chunk.

 LastUpdate: Tick when the chunk was last saved.

 LightPopulated: 1 or 0 (true/false) - Unknown.

 TerrainPopulated: 1 or not present (true/false) indicate whether the terrain in this chunk was populated with special things. (Ores, special blocks, trees, dungeons, flowers, waterfalls, etc.) If set to zero then Minecraft will regenerate these features in the blocks that already exist.

 V: Currently always saved as 1 and not actually loaded by the game. Likely a chunk version tag.

 InhabitedTime: The cumulative number of ticks players have been in this chunk. Note that this value increases faster when more players are in the chunk. Used for regional difficulty: increases the chances of mobs spawning with equipment, the chances of that equipment having enchantments, the chances of spiders having potion effects, the chances of mobs having the ability to pick up dropped items, and the chances of zombies having the ability to spawn other zombies when attacked. Note that at values 3600000 and above, regional difficulty is effectively maxed for this chunk. Note that at values 0 and below, the difficulty is capped to a minimum.

 Biomes: May not exist. 256 bytes of biome data, one byte for each vertical column in the chunk.

 HeightMap: 1024 bytes(256 TAG_Int) of heightmap data. 16 × 16.

 Sections: List of Compound tags, each tag is a sub-chunk of sorts.
*/

#define kChunkBoundary 4096

#define Z_CHUNKS_PER_REGION 32
#define X_CHUNKS_PER_REGION 32

#include "MCBlock.h"
#include "MCSchematic.h"

struct MCPaletteEntry
{
    std::string fullName;
    std::string shortName;

    MCBlock* block = NULL;
    int cmBlockIndex = 0;
    bool hasCMBlockIndex = false;

    bool isWater = false;
    bool isAir = false;
    bool isRoof = false;
    bool isTransparent = false;

    // NEW: preserve Java blockstate properties from the palette entry.
    std::map<std::string, std::string> javaStates;
};


struct MCDecodedSection
{
    bool valid = false;
    int sectionY = 0;

    int bitsPerEntry = 0;
    int entriesPerLong = 0;

    std::vector<MCPaletteEntry> palette;

    int64_t* packedData = NULL;
    int packedCount = 0;
};

// Saved merchant offer; player-specific discounts can change in game.
struct MCTradeItem {
    std::string id, enchantments;
    int count=0;
};
struct MCTradeOffer {
    MCTradeItem buy, buyB, sell;
    int uses=0, maxUses=0, demand=0, specialPrice=0;
    double priceMultiplier=0;
};
struct MCVillageEntityPoint
{
    int x=0, z=0, y=0;
    std::string extra, name, uuid;
    bool wandering=false;
    int level=0;
    std::vector<MCTradeOffer> trades;
};
// Saved biome samples use the Java 4-block lattice. Inclusive vertical
// runs keep uniform columns compact; never allocate a biome image.
struct MCBiomeRun {
    int x=0, z=0, minY=0, maxY=0;
    std::string type;
};
// Inclusive block bounds from saved Java structure starts (not references).
struct MCGeneratedStructure {
    std::string type;
    int chunkX=0, chunkZ=0;
    int minX=0, minY=0, minZ=0, maxX=0, maxY=0, maxZ=0;
    bool Valid() const;
};
class MCChunk{
public:
    MCChunk();
    virtual ~MCChunk();
    static MCChunk *Make(int chunkX,int chunkZ);
    
    int InitializeChunk(int chunkX,int chunkZ);
    int Write(char *chunkPath);
    int WritePaddedChunk(FILE *chunkFile);
            
    void SetNodes(MCNodeMap &nodeMap,MCNodeList &nodeList);
    void MakeItAllGold();
    int     GetHeaderIndex();

    virtual void FillBlockIDs(MCImageBuffer &blockIDImage, MCImageBuffer &depthImage, MCRect &worldBounds, MCDimension dim);
    // Optional signed world-Y layer (one sample per depth pixel; INT16_MIN = no surface).
    void FillBlockIDsWithDepth(MCImageBuffer &blockIDImage, MCImageBuffer &depthImage, MCRect &worldBounds, MCDimension dim, int16_t *worldDepth);
    void GetSignsList(std::vector<MCSign *> &signs);
    void GetChestList(std::vector<MCChest *> &chests);
    void GetStructureList(std::vector<MCStructure *> &structures);

    void GetVillageList(std::vector<MCVillageInfo *> &villages);
    bool GetBiomeRuns(std::vector<MCBiomeRun>& runs);
    bool GetGeneratedStructures(std::vector<MCGeneratedStructure>& structures);
    bool GetBuildCandidates(std::vector<MCGeneratedStructure>& builds);
    void GetVillageEntityPoints(std::vector<MCVillageEntityPoint> &villagers,
                                std::vector<MCVillageEntityPoint> &ironGolems);

    void MergeEntityDataFrom(MCChunk *entityChunk);
    MCNodeList* GetRawBlockEntities();
    MCNodeList* GetRawActors();
    int ResolveCMBlockIndexForPaletteName(const std::string& shortName, MCBlock*& outBlock);
    bool GetDecodedSections(std::vector<MCDecodedSection>& outSections);
    bool HasNoTerrainSections() const;

    
    void    FindMinMaxY(MCRect &extractBounds, long &minY, long &maxY);
    void    FillSchematic(MCRect &extractBounds, MCRect &worldBounds, long minY, long maxY, MCSchematic &schematic);
    void Render() {}
    
    int  xPos,zPos;
private:
    
    void ReadJavaPaletteStates(MCCompoundNode* palEntryNode,
                               std::map<std::string, std::string>& outStates);
    bool BuildDecodedSection(MCCompoundNode* sectionNode, MCDecodedSection& outSection, bool resolveBlocks = true);
    MCNodeMap chunkNodeMap;
    MCNodeList chunkNodeList;
    
    MCTileEntityList   tileEntityList;
    
};

#ifdef __cplusplus
extern "C" {
#endif

void GetXZPosFromIndex(int headerIndex, int regionX, int regionZ, int &x, int &z);
void GetXZFromXZPos(int xPos, int zPos, int &x1, int &z1);
void GetXZPosFromXZ(int x1, int z1, int regionX, int regionZ, int &xPos, int &zPos);
int GetHeaderIndexFromXZPos(int xPos, int zPos);


MCNode* FindNodeAny(MCNodeMap& map, const char* a, const char* b = NULL);
#ifdef __cplusplus
}
#endif

#endif











