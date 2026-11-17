# CinterForge CraftMaster

Standalone native C++ command-line Minecraft world scanner, terrain mapper, and Java-to-Bedrock exporter. The actual CraftMaster `MCWorld` / `MCMapRenderJob` / `MCBedrockWorld` sources perform the combined render and Bedrock chunk export. **No diagnostic map renderer, placeholder exporter, or separate HTTP server is included.** Terminal will manage this executable as a subprocess.

## Source dependencies

This repository keeps LevelDB in its independently maintained sibling repository, `cinterforge-leveldb`. Place both checkouts under the same parent directory:

```
Source/
  cinterforge-craftmaster/
  cinterforge-leveldb/
  Builds/                     # generated next to the source checkouts
```

CraftMaster Setup checks for the actual LevelDB fork's CMake project and headers. Set `CINTER_LEVELDB_SOURCE=/path/to/cinterforge-leveldb` if the fork is not alongside this repository. The native compiler environment also needs CMake, C/C++17 toolchains, zlib and libarchive development libraries. CMake compiles CraftMaster's **bundled libpng 1.0** because its ABI is incompatible with system libpng 1.6. The native CLI statically links the original renderer/exporter, the LevelDB fork and the older PNG sources; it never silently substitutes a fake database writer.

The source and dependency were compiled and tested here on **Linux x86-64**. No claim is made that macOS or Windows builds have been executed in this environment; the platform lifecycle remains in place for Terminal to orchestrate with its existing native/guest toolchains.

## Native CLI

```sh
CinterForgeCraftMaster --version
CinterForgeCraftMaster capabilities --json
CinterForgeCraftMaster worlds --json --root "<Java saves directory>" --output "<Builds>/CraftMaster/Worlds.json"
CinterForgeCraftMaster players --json --root "<Java saves directory>" --output "<Builds>/CraftMaster/Players.json"
CinterForgeCraftMaster export-name --world-folder "Candlewood (Candlewood)"  # prints Candlewood
CinterForgeCraftMaster convert --world "<Java world path>" --data-dir data --output-root "<Builds>/CraftMaster" --dimensions all
```

The CLI preserves the original Java world and recognizes both legacy `region/`, `DIM-1/region`, `DIM1/region` and the namespaced `dimensions/minecraft/{overworld,the_nether,the_end}/region` layouts. It skips absent dimensions, never silently substitutes a different world, and exports all present dimensions into one Bedrock LevelDB world. It loads `Resources.json`, `Contours.json` and `MCTemplate.mcworld` from the provided `--data-dir`. The existing renderer progressively writes its PNGs and also creates a depth map, contour maps, and zoom/pyramid artifacts. The exporter uses the supplied Minecraft-compatible LevelDB fork.

## Output structure

```
Builds/CraftMaster/
  Worlds.json
  Players.json
  Worlds/
    Candlewood.mcworld
    Candlewood.png              # generated thumbnail
    atest.mcworld
    atest.png
  Maps/
    atest/
      Overworld/
        atest World Map.png
        atest Depth.png
        atest Contour.png
        atest Color Contours.png
        atest Thumbnail.png
        atest Zoomify/...       # progressive tiles
        atest Bedrock Export Overworld/  # staged LevelDB export
      Nether/                   # only if terrain exists
      End/                      # only if terrain exists
```

For `Worlds/<name>.mcworld` and `.png`, `<name>` is the final nonempty parenthesized suffix of the Java save folder, or its whole folder name when there is no suffix; thus `Candlewood (Candlewood)` becomes `Candlewood.mcworld`, not `Candlewood (Candlewood).mcworld`. Maps still use the original Java world folder name.

## Lifecycle

```sh
./Cinter setup mac
./Cinter build mac
./Cinter stage mac
./Cinter test mac
# Later, through Terminal's existing Linux/Windows build environments:
./Cinter setup linux
./Cinter build linux
./Cinter stage linux
./Cinter test linux
# Windows uses Cinter.cmd
```

`setup` verifies the real LevelDB source, native compiler/toolchain, and three assets. `build` compiles the actual exporter and tests CLI/world inventory. `stage` *only* copies the compiled executable and assets, and rejects a placeholder converter. `test mac` generates `Worlds.json` / `Players.json` from Java saves and converts **Candlewood (Candlewood)** from the standard local Java saves directory. It **fails** when Candlewood is absent; it never substitutes the latest or another world. `test linux` and `test win` (on their native hosts) use `tests/fixtures/atest.zip` for a reproducible real conversion test. Cross-target Stage can verify an artifact, but Test correctly reports SKIPPED unless the actual executable runs natively. All lifecycle stages stream subprocess stdout and stderr to the console **as they run** while teeing the same output into the persistent `Builds/Logs/CinterForgeCraftMaster/Lifecycle/` log. Long builds and conversions print a heartbeat every 15 seconds; the native renderer also reports dimension, phase, chunk counts, percent, and elapsed time. Persistent logs and generated outputs go under the sibling `Builds/` tree. No dependency downloads occur in Build, Stage, or Test.

### Standalone real fixture acceptance

```sh
python3 tests/accept_atest.py \
  --cli ../Builds/CinterForgeCraftMaster/Stage/linux/bin/CinterForgeCraftMaster \
  --fixture tests/fixtures/atest.zip \
  --data-dir data \
  --builds-root ../Builds
```

This extracts `atest` into a disposable test input, generates both inventory JSONs, deletes stale `.mcworld` / thumbnail, invokes the original **native C++** combined render/export, verifies ZIP CRC and nonempty LevelDB data, checks the map/depth/contour PNGs, rejects a template-only export, and hashes every Java input file before and after.

**Recorded actual Linux test:** 9,645 Overworld chunks written to Bedrock LevelDB, generated `atest.mcworld` and `atest.png`, and all requested Overworld maps. It passed `tests/accept_atest.py` and native `./Cinter test linux` after Setup, Build and Stage. `atest` has no populated Nether/End terrain directories; those dimension conversions have not been exercised by this test. A Bedrock server import/run test, full state/entity fidelity and native macOS/Windows executions are still outstanding. These limitations are not hidden by the passing fixture test.

## CDN publishing

CraftMaster preserves `./Cinter publish craftmaster [dryrun|internal|beta|release]` and the established Terminal channel semantics, with its own prefix `CinterForgeCraftMaster/Distribution/`: internal `cdn-assets-dev`, beta `cinterforge/.../beta`, and release `cinterforge` production prefix. Stable filenames are `CinterForgeCraftMaster-{mac,linux,win}.zip`. Publish requires all three accepted native artifacts and uses upload-last manifest plus SHA-256 verification. No publish was performed as part of this delivery.
