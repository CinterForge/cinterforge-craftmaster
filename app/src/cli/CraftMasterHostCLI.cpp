#include "CraftMaster/Core/CraftMaster.h"
#include "CraftMaster/FormatSupport/minecraft/MCWorlds.h"
#include "CraftMaster/FormatSupport/minecraft/MCBlocks.h"
#include "CraftMaster/FormatSupport/minecraft/MCContours.h"
#include <iostream>
#include <string>

CraftMasterWorlds::CraftMasterWorlds() : fCurrentDimension(kDimensionOverworld), fWorldsInitialized(false) {}
CraftMasterWorlds::~CraftMasterWorlds() {}
void CraftMasterWorlds::SetCurrentWorldAndDimension(std::string name){fCurrentWorldName=name;fCurrentDimension=kDimensionOverworld;}
int CraftMasterWorlds::LoadCurrentMap(){return 1;}

CraftMasterWorlds* GetCraftMasterWorlds(){static CraftMasterWorlds worlds;return &worlds;}
CraftMasterBlocks* GetCraftMasterBlocks(){static CraftMasterBlocks blocks;return &blocks;}
CraftMasterContours* GetCraftMasterContours(){static CraftMasterContours contours;return &contours;}

void CraftMasterPrepareNative(const std::string& worldName){
    GetCraftMasterWorlds()->SetCurrentWorldAndDimension(worldName);
    std::string version=GetCraftMasterBlocks()->Initialize();
    GetCraftMasterContours()->Initialize("26.1");
    std::cout<<"[CRAFTMASTER] Block definitions loaded version="<<version<<std::endl;
}

