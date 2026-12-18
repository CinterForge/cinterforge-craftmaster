cmake_minimum_required(VERSION 3.18)
project(CinterForgeCraftMaster VERSION 0.2.0 LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Reuse the separately managed LevelDB source; Setup provisions this checkout.
if(NOT CINTER_LEVELDB_SOURCE)
  if(DEFINED ENV{CINTER_LEVELDB_SOURCE})
    set(CINTER_LEVELDB_SOURCE "$ENV{CINTER_LEVELDB_SOURCE}")
  elseif(EXISTS "${CMAKE_SOURCE_DIR}/../cinterforge-leveldb/CMakeLists.txt")
    set(CINTER_LEVELDB_SOURCE "${CMAKE_SOURCE_DIR}/../cinterforge-leveldb")
  endif()
endif()
if(NOT EXISTS "${CINTER_LEVELDB_SOURCE}/CMakeLists.txt")
  message(FATAL_ERROR "Missing cinterforge-leveldb source. Provision in Setup and set CINTER_LEVELDB_SOURCE.")
endif()
set(LEVELDB_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(LEVELDB_BUILD_BENCHMARKS OFF CACHE BOOL "" FORCE)
set(LEVELDB_INSTALL OFF CACHE BOOL "" FORCE)
add_subdirectory("${CINTER_LEVELDB_SOURCE}" "${CMAKE_BINARY_DIR}/leveldb" EXCLUDE_FROM_ALL)

# LevelDB intentionally enables -Werror for its own compilation, but exports
# that flag as PUBLIC when Clang thread-safety checks are supported. Do not
# impose LevelDB's warning policy on legacy CraftMaster source files.
# Removing only the INTERFACE flag keeps LevelDB's own compile options intact.
get_target_property(_craft_leveldb_interface leveldb INTERFACE_COMPILE_OPTIONS)
if(_craft_leveldb_interface)
  list(REMOVE_ITEM _craft_leveldb_interface "-Werror")
  set_property(TARGET leveldb PROPERTY INTERFACE_COMPILE_OPTIONS "${_craft_leveldb_interface}")
endif()

# The legacy authored include paths are CraftMaster/<module>/<file>.
# Publish that layout in the build tree, without modifying the original source.
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/include/CraftMaster")
file(COPY "${CMAKE_SOURCE_DIR}/app/src/" DESTINATION "${CMAKE_CURRENT_BINARY_DIR}/include/CraftMaster")
set(MC "${CMAKE_SOURCE_DIR}/app/src/FormatSupport/minecraft")
set(ASSET "${CMAKE_SOURCE_DIR}/app/src/Assets")
set(FORMAT "${CMAKE_SOURCE_DIR}/app/src/FormatSupport")
file(GLOB MC_SOURCES "${MC}/*.cpp")
# The native Terminal converter does not expose the legacy schematic/3D editor.
# Do not link its GUI-only implementation into the standalone CLI.
list(REMOVE_ITEM MC_SOURCES
  "${MC}/MCPlayers.cpp" "${MC}/MCWorlds.cpp" "${MC}/MCSchematic.cpp")
add_executable(CinterForgeCraftMaster
  app/src/cli/CraftMasterCLI.cpp
  app/src/cli/CraftMasterIdentifireCLI.cpp
  app/src/Core/CinterForgeCardRecognitionIndex.cpp
  app/src/Core/CraftMasterCardRecognitionRanking.cpp
  app/src/cli/CraftMasterNative.cpp
  app/src/cli/CraftMasterDirectoryCLI.cpp
  app/src/cli/CraftMasterZipCLI.cpp
  app/src/cli/CraftMasterHostCLI.cpp
  ${MC_SOURCES}
  ${ASSET}/CraftMasterImageLoader.cpp
  ${ASSET}/CraftMasterImageProcessing.cpp
  ${ASSET}/CraftMasterMarchingSquares.cpp
  ${ASSET}/CraftMasterPalettes.cpp
  ${ASSET}/CraftMasterAsset.cpp
  ${ASSET}/CraftMasterPacker.cpp
  ${FORMAT}/cnbt/buffer.c
  ${FORMAT}/cnbt/nbt_loading.c
  ${FORMAT}/cnbt/nbt_parsing.c
  ${FORMAT}/cnbt/nbt_treeops.c
  ${FORMAT}/cnbt/nbt_util.c
)
# Keep the legacy schematic implementations in the original app but omit
# their unused entry points from this converter-only executable.
target_compile_definitions(CinterForgeCraftMaster PRIVATE CINTER_CRAFTMASTER_CLI=1)
target_include_directories(CinterForgeCraftMaster PRIVATE
 "${CMAKE_CURRENT_BINARY_DIR}/include"
 "${FORMAT}/cnbt" "${MC}" "${ASSET}")
find_package(ZLIB REQUIRED)
find_package(Threads REQUIRED)
# Use the libpng 1.0.48 source shipped with CraftMaster. Its png_struct
# layout is incompatible with the host system libpng 1.6 ABI.
file(GLOB CRAFTMASTER_PNG_SOURCES "${FORMAT}/libpng/*.c")
list(REMOVE_ITEM CRAFTMASTER_PNG_SOURCES
  "${FORMAT}/libpng/pngvcrd.c" "${FORMAT}/libpng/pnggccrd.c")
add_library(craftmaster_png STATIC ${CRAFTMASTER_PNG_SOURCES})
target_include_directories(craftmaster_png PRIVATE "${FORMAT}/libpng")
target_link_libraries(craftmaster_png PUBLIC ZLIB::ZLIB)
find_package(LibArchive REQUIRED)
target_link_libraries(CinterForgeCraftMaster PRIVATE leveldb ZLIB::ZLIB Threads::Threads craftmaster_png LibArchive::LibArchive)
if(NOT MSVC)
  # Legacy CraftMaster code must not fail solely because compiler warnings are
  # promoted to errors. Preserve warnings and keep genuine errors fatal.
  set_property(TARGET CinterForgeCraftMaster PROPERTY COMPILE_WARNING_AS_ERROR OFF)
  target_compile_options(CinterForgeCraftMaster PRIVATE
    -Wno-deprecated-declarations -ffunction-sections -fdata-sections -Wno-error)
  if(APPLE)
    target_link_options(CinterForgeCraftMaster PRIVATE -Wl,-dead_strip)
  else()
    target_link_options(CinterForgeCraftMaster PRIVATE -Wl,--gc-sections)
  endif()
endif()
install(TARGETS CinterForgeCraftMaster RUNTIME DESTINATION bin)
# Lifecycle Build prepares the content-verified runtime closure. Direct CMake
# builds without that closure may compile for debugging, but cannot install a broken package.
if(CINTER_CRAFTMASTER_BUILD_DATA)
  install(DIRECTORY "${CINTER_CRAFTMASTER_BUILD_DATA}/" DESTINATION data)
else()
  install(CODE "message(FATAL_ERROR \"Missing verified CraftMaster data closure; run ./Cinter build and stage for the target.\")")
endif()
