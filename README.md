# CinterForge CraftMaster

Standalone native C++ command-line Minecraft world scanner, terrain mapper, and Java-to-Bedrock exporter. The actual CraftMaster `MCWorld` / `MCMapRenderJob` / `MCBedrockWorld` sources perform the combined render and Bedrock chunk export. **No diagnostic map renderer or placeholder exporter is included.** A foreground-only local preview server is available on demand; it is not a separate conversion API or background daemon. Terminal will manage this executable as a subprocess.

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
CinterForgeCraftMaster convert --world "<Java world path>" --data-dir data --output-root "<Builds>/CraftMaster" --dimensions all [--open|--no-open]
```

The CLI preserves the original Java world and recognizes both legacy `region/`, `DIM-1/region`, `DIM1/region` and the namespaced `dimensions/minecraft/{overworld,the_nether,the_end}/region` layouts. It skips absent dimensions, never silently substitutes a different world, and exports all present dimensions into one Bedrock LevelDB world. It loads `Resources.json`, `Contours.json` and `MCTemplate.mcworld` from the provided `--data-dir`. The renderer writes a full Zoomify pyramid of 512×512 PNG tiles; it does not assemble a full-world PNG. The separate thumbnail is small and is used as a Bedrock world icon. The exporter uses the supplied Minecraft-compatible LevelDB fork.

## Output structure

```
Builds/CraftMaster/
  Worlds.json
  Players.json
  Worlds/
    Candlewood/
      Candlewood.mcworld        # converted Bedrock world
      Candlewood.pff            # packed Zoomify map from cached ZFY tiles
      Candlewood.png            # world thumbnail
      Candlewood.htm            # browser map with world download link
      zoomify-viewer.min.js     # original small PFF/Range viewer
    atest/
      atest.mcworld
      atest.pff
      atest.png
      atest.htm
      zoomify-viewer.min.js
  Maps/
    atest/
      Overworld/
        atest Zoomify/...       # progressive 512×512 tiles with black placeholders
        atest Bedrock Export Overworld/  # staged LevelDB export
      Nether/                   # only if terrain exists
      End/                      # only if terrain exists
```

For `Worlds/<name>/<name>.mcworld`, `.pff`, `.png` and `.htm`, `<name>` is the final nonempty parenthesized suffix of the Java save folder, or its whole folder name when there is no suffix. `Candlewood (Candlewood)` becomes `Worlds/Candlewood/Candlewood.mcworld`. Maps still use the original Java world folder name. Persistent unpacked Zoomify ZFY tiles, region metadata, intermediate images, and the working LevelDB remain under `Maps`, never under `Worlds`.

The generated HTML references the adjacent PFF via HTTP byte-range reads; it does not require Zoomify's legacy PFF servlet or copy the vendor JavaScript. Interactive native `convert` commands open a foreground map preview automatically when stdout is an interactive terminal; `--open` forces this, and `--no-open` suppresses it during automated jobs. `./Cinter preview Candlewood` opens the same locally hosted preview later. Its HTTP server listens only on localhost and stops when the owning command ends (Ctrl-C). The published `.htm` page works as a static CDN site provided HTTP 206 byte ranges are supported. When opened using `file://`, select the adjacent PFF file in the viewer to grant the browser file access.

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

`setup` verifies the real LevelDB source, native compiler/toolchain, Minecraft conversion assets, and the bundled viewer/preview assets. `build` compiles the actual exporter and tests CLI/world inventory. `stage` *only* copies the compiled executable and assets, and rejects a placeholder converter. `test mac` (like the other targets) runs the mandatory `atest` and incremental conversion tests. An additional local Java save is converted only when explicitly specified, e.g., `./Cinter test mac "Candlewood (Candlewood)"`. Missing optional Candlewood content does not fail the standalone tests or silently select another world. Cross-target Stage can verify an artifact, but Test correctly reports SKIPPED unless the actual executable runs natively. All lifecycle stages stream subprocess stdout and stderr to the console **as they run** while teeing the same output into the persistent `Builds/Logs/CinterForgeCraftMaster/Lifecycle/` log. Long builds and conversions print a heartbeat every 15 seconds; the native renderer also reports dimension, phase, chunk counts, percent, and elapsed time. Persistent logs and generated outputs go under the sibling `Builds/` tree. No dependency downloads occur in Build, Stage, or Test.

### Standalone real fixture acceptance

```sh
python3 tests/accept_atest.py \
  --cli ../Builds/CinterForgeCraftMaster/Stage/linux/bin/CinterForgeCraftMaster \
  --fixture tests/fixtures/atest.zip \
  --data-dir data \
  --builds-root ../Builds
```

This extracts `atest` into a disposable test input, generates both inventory JSONs, clears stale output for that fixture, invokes the original **native C++** combined render/export, validates `.mcworld`, `.pff`, `.png`, `.htm`, and the viewer asset, checks map/depth/contour PNGs, rejects a template-only export, and hashes every Java input file before and after.

**Recorded actual Linux test:** 9,645 Overworld chunks written to Bedrock LevelDB, generated `atest.mcworld` and `atest.png`, and all requested Overworld maps. It passed `tests/accept_atest.py` and native `./Cinter test linux` after Setup, Build and Stage. `atest` has no populated Nether/End terrain directories; those dimension conversions have not been exercised by this test. A Bedrock server import/run test, full state/entity fidelity and native macOS/Windows executions are still outstanding. These limitations are not hidden by the passing fixture test.

## CDN publishing

`./Cinter publish craftmaster [dryrun|internal|beta|release]` publishes **the accepted native build plus every complete world folder**. The native ZIP goes to `CinterForgeCraftMaster/Distribution/` and world files go to `CinterForgeCraftMaster/Worlds/<name>/` (beta uses a `/beta/` channel partition). Internal uses `cdn-assets-dev`, beta and release use the public `cinterforge` bucket. The standalone repo publishes only its native platform (macOS on the development Mac); Terminal will own the three-platform build lifecycle. World upload includes `.mcworld`, `.pff`, `.png`, `.htm`, and `zoomify-viewer.min.js`, but **never any file from Maps/**. The publisher validates each world, roundtrip-verifies uploads, checks public CDN bytes for public channels, then commits the manifest last. Dryrun validates everything and probes both buckets read-only but never uploads. No remote publish was performed here.

**Important pending work:** Native world conversion still currently retains entire decoded regions and full-world buffers. The bounded-memory region renderer, persistent source fingerprints, incremental Bedrock LevelDB writer, and image-only PNG/JPG conversion remain to be implemented and tested before claiming large-world acceptance. The current package/viewer work does not imply these are fixed.

### Converted Bedrock worlds in Terminal

When `./Cinter test mac "<Java world>"` or
`./Cinter publish world "<Java world>" <channel>` successfully converts and
validates an explicitly selected Java save, CraftMaster also installs the
converted `.mcworld` as a normal Bedrock save into Terminal's existing
`CuratedWorlds` directory. This does **not** run or install a Bedrock server.

For repository development, the default destination is
`<workspace>/Builds/Servers/Bedrock/CuratedWorlds/`. To target an installed
Terminal, explicitly set `CINTER_STEAMAPPS` to the actual `steamapps` directory;
CraftMaster then installs to
`steamapps/common/CinterForge/Servers/Bedrock/CuratedWorlds/`. An existing world
not owned by CraftMaster is never overwritten. Repeated conversions of the same
world update their own installed copy atomically. The mandatory `atest` and
incremental regression tests never install worlds into Terminal.

Terminal's `bedrock` command lists **Bedrock worlds only**. It does not scan
Java saves or convert them. `bedrock <world>` launches the selected Bedrock
world, retaining the existing published-world download fallback for names
not yet installed.

