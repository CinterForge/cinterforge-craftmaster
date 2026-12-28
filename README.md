# CinterForge CraftMaster

**Plan checkpoint: December 16, 2026 (Drop 83 delivered; Drop 84 unfinished).** The target contracts below supersede conflicting older design text. They are not release certification. Current native evidence: Terminal compiled on macOS; Stories published; Plugins built, staged and tested before R2 publication failed; Assets sync conflict, UCReg separation, end-to-end Plugins publication and installed Terminal launch remain open. Do not publish or expose unfinished features as available.

### Private library synchronization (target, not yet accepted)

Stories and Assets use the native CinterForge Projects and Assets roots. `content internal` synchronizes only sibling Builds `Templates`, `SharedCode`, `Lagomorph`, `Research` and `RAG`. Exclude the **entire Registry tree** from inventory, transfer, and deletion scope, including old manifests; never remove existing local Registry data during migration. Exclude operational logs, Finder debris and generated application/toolchain output. The independent UCReg lifecycle belongs to Plugins, not CraftMaster or Terminal.

For private Stories, Assets and Content, identical SHA-256 hashes skip. Where bytes differ, compare original source modification timestamps preserved across staging and transfers: newer replaces older in either direction on Setup or Publish. Do not require `--replace` or create conflict copies when order is known. Equal or unavailable trustworthy timestamps with different bytes require an explicit diagnostic; never guess using staging timestamps. Verify transferred hashes and fail on actual errors. The delivered Drop 83 still uses the earlier conflict policy and includes Registry; the Drop 84 candidate is unfinished. Existing deletion protections and explicit scoped operations remain separate from this file-version policy.

### Product boundary

CraftMaster and its commands belong to CinterForge Publisher; Terrain Atelier belongs to Voxel with shared local Babylon. Java commands remain canonical and Bedrock translates through the RuntimeSDK. Stories publication passed; Assets conflict fix is pending. Acceptance fixtures belong in `Builds/CraftMaster/Acceptance`, not a top-level Acceptance folder.

**[Explore your world — CraftMaster Atlas User Guide](docs/AtlasUserGuide.md)**

**[Build and play — Minecraft Add-On User Guide](docs/MinecraftAddOnUserGuide.md)**

Standalone native C++ command-line Minecraft world scanner, terrain mapper, and Java-to-Bedrock exporter. The actual CraftMaster `MCWorld` / `MCMapRenderJob` / `MCBedrockWorld` sources perform the combined render and Bedrock chunk export. **No diagnostic map renderer or placeholder exporter is included.** A foreground-only local preview server is available on demand; it is not a separate conversion API or background daemon. Terminal and the hosted Linux deployment will consume the same CraftMaster-owned hosting and conversion products. The full hosting migration is in progress.

## Source dependencies

LevelDB is a native source-library dependency of CraftMaster, not a separately deployed product. Online CraftMaster Setup clones the maintained `CinterForge/cinterforge-leveldb` fork when the sibling checkout is absent. Existing checkouts are used unchanged (no pull, reset or branch switch):

```
Source/
  cinterforge-craftmaster/
  cinterforge-leveldb/
  Builds/                     # generated next to the source checkouts
```

CraftMaster Setup checks for the actual LevelDB fork's CMake project and headers. A failed clone leaves no partial checkout. Build and offline guest Setup never clone; Terminal delegates acquisition to CraftMaster only when building local CraftMaster source. Consumers of a published CraftMaster build need no LevelDB checkout. Set `CINTER_LEVELDB_SOURCE=/path/to/cinterforge-leveldb` if the fork is not alongside this repository. The native compiler environment also needs CMake, C/C++17 toolchains, zlib and libarchive development libraries. CMake compiles CraftMaster's **bundled libpng 1.0** because its ABI is incompatible with system libpng 1.6. The native CLI statically links the original renderer/exporter, the LevelDB fork and the older PNG sources; it never silently substitutes a fake database writer.

The source and dependency were compiled and tested here on **Linux x86-64**. No claim is made that macOS or Windows builds have been executed in this environment; the platform lifecycle remains in place for Terminal to orchestrate with its existing native/guest toolchains.

## Minecraft reference data and block parity

CraftMaster owns its Mojang acquisition and conversion mapping generators;
Plugins owns RAG indexing, not the native conversion database. The recovered
Java acquisition uses the original `net.minecraft.data.Main --all` invocation
and pins the official Java 26.3 metadata/server jar. Setup generates the full block and registry reports from that JAR and seals their hashes in a version-specific local datagen receipt; Build verifies the receipt offline. No truncated RAG
records are used for block-state inference.

```sh
./Cinter setup data        # acquisition/validation only; no native compile or world conversion
./Cinter build data        # offline reference inventory and mapping generation when complete
```

Normal `setup mac|linux|win` and `build mac|linux|win` also perform these
operations. The Terminal-managed networkless compiler guest consumes the
host-acquired and host-generated data; it never downloads Minecraft data.

* All shared reference downloads, generated tables and coverage reports live under
  `minecraft/saves/CinterForge/ReferenceData/`. Setup creates a separate 26.3 reference cache, leaving the 26.2 cache intact. Missing data requires Java 25+ and the pinned official acquisition. Coverage counts come from the actual 26.3 datagen reports.
* The recovered original 26.1 conversion inputs, authored CSV, workbook, Wiki
  tables and Microsoft reference documents are source resources in `data/mappings/`.
  `Recovery.json` records the original archive member and checksum. Setup verifies
  the recovered tables and input identities and copies reference tables into saves.
* Build projects the recovered enriched Resources.json onto the existing Java IDs
  and block indices and writes `ReferenceData/RuntimeMappings/ResourcesNew.json`.
  It retains original rule/default data; duplicate IDs follow the original native
  last-row-wins behavior, recorded in MappingCoverage.json. No recovered visual
  attributes or block indices replace the current Resources.json. Name-only mappings
  do not invent visual indices. `ReferenceCoverage.json` now inventories every
  block in the verified Java registry, each legal property value, syntactically
  applicable explicit rules, native special handling (bookshelf occupancy,
  shulker facing and secondary water storage), unaccounted values, ignored rule
  indices, recovered state-domain mismatches and Bedrock target IDs absent from
  the recovered Wiki inventory. Its totals are **rule applicability**, not a
  percentage of successful native conversions. Default assignments are not
  counted as property translations. The recovered Bedrock data is not a live
  registry; a missing ID or mismatched value requires review, and a matching
  ID/value still requires native acceptance. The existing offline guest compares
  the generated report against the host report; no new command or download.
* Build generates the per-target resource closure under
  `saves/CinterForge/ReferenceData/Runtime/<target>/data/`. Stage copies those
  verified resources beside the executable in the software distribution so installed
  apps work offline. The staged resource copies are software deliverables, not save caches. All world artifacts, test fixtures,
  reports, generated tables and scratch remain in Java saves. The networkless
  compiler guest mounts only the host's `CinterForge/ReferenceData` at
  `/craftmaster-reference`, via the offline-only `CINTER_CRAFTMASTER_REFERENCE_ROOT`
  setting. This is a compiler input/output workspace, not a saves directory.
  Guest smoke fixtures use its disposable Linux home; real world discovery,
  conversion, installation, Test and Publish run on native hosts. Native saves
  resolve to macOS `~/Library/Application Support/minecraft/saves`, Windows
  `%APPDATA%/.minecraft/saves`, or Linux `~/.minecraft/saves`. Terminal passes
  the native host saves path only to host lifecycle subprocesses to avoid its
  synthetic toolchain HOME. Neither the compiler mount nor the host override
  is embedded in the staged application. Paths under Builds are rejected.
* Test runs the actual native exporter and verifies that it loaded the recovered
  tables and overlay. Software Publish requires acceptance for both binary and
  runtime resource hashes. World Publish still packages only existing save data.

### Recovered mapping generators

The five original generators remain under `lifecycle/mappings/`. Normal Build uses
 the recovered authoritative conversion snapshot; `./Cinter build mappings` uses
 the recovered editable CSV, workbook and state CSV to generate a review candidate
 in `ReferenceData/ReviewedMappings/` (requires openpyxl). It does not silently
 replace the recovered snapshot: the generator output is not byte- or coverage-
 equivalent to the original enriched data. Review changes before promoting a
 complete overlay to `data/ResourcesNew.json`. `./Cinter build draft-mappings`
 runs the earlier extract/build/merge pipeline using the recovered Wiki HTML,
 reference tables, full Java report and manual overrides; draft data lives in
 `ReferenceData/DraftMappings/`. The optional network scraper writes to
 `ReferenceData/WikiMappings/`. No network scraping runs during ordinary Build.

Drop 109 corrects source mappings for flowing fluid depth, redstone power,
pressure plates, piston and sign orientation, persistent leaves, furnace and
redstone variants, snow and candle counts, bamboo growth and other state rules.
The native v9 subchunk writer emits a separate air/source-water palette only
where explicit Java `waterlogged=true` voxels occur; the primary terrain layer
remains intact and the existing Bedrock map reader retains primary solids.
Implicit aquatic-block water, edition-specific physics, extended pistons and
other unaccounted states still need review. Native state serialization, the new
water layer, block entities, entities and cross-version conversion fidelity
still need native parity acceptance. No successful whole-registry coverage
measurement can be inferred from the offline tests.

Drop 110 extends the existing common Java item reader and Bedrock NBT writer
for all currently supported item holders. It translates explicit durability
and repair cost, visible custom names and lore, named enchantments (including
stored enchantments), standard potion/tipped-arrow variants, and supported
written-book copy generations. Bedrock root `Damage` selects the variant;
`tag.Damage` holds durability. Unknown components, invalid values and partial
text conversion have specific counted `ENTITY CONVERSION WARNING` keys in
the existing conversion log. These counts cover rewritten chunks only, not
whole-world completeness. Collection retains the native placement-compatible
name and existing recursive storage; regular Bundles, full item ID/variant
and block-item data, custom potion effects, rich text, other metadata and
player inventory migration remain incomplete. Java remains the source of
truth. The Bedrock conversion fingerprint is v11; terrain tiles and Atlas
POI cache formats are unchanged. Native Bedrock item reload and gameplay are
still required to establish acceptance.

## Server project

[Java server and Minecraft Terminal project plan and status](docs/ServerProject.md) — current implementation, native smoke instructions, remaining work and acceptance gates.

## Native CLI

```sh
CinterForgeCraftMaster --version
CinterForgeCraftMaster capabilities --json
CinterForgeCraftMaster worlds --json --root "<Java saves directory>" --output "<Java world path>/CinterForge/Worlds.json"
CinterForgeCraftMaster players --json --root "<Java saves directory>" --output "<Java world path>/CinterForge/Players.json"
CinterForgeCraftMaster export-name --world-folder "Candlewood (Candlewood)"  # prints Candlewood
CinterForgeCraftMaster convert --world "<Java world path>" --data-dir "<Java saves directory>/CinterForge/ReferenceData/Runtime/<target>/data" --dimensions all [--open|--no-open]
```

Use the staged distribution data directory or the verified Build resource directory, not the stripped source data directory. The CLI preserves the original Java world and recognizes both legacy `region/`, `DIM-1/region`, `DIM1/region` and the namespaced `dimensions/minecraft/{overworld,the_nether,the_end}/region` layouts. It skips absent dimensions, never silently substitutes a different world, and exports all present dimensions into one Bedrock LevelDB world. It loads `Resources.json`, `Contours.json` and `MCTemplate.mcworld` from the provided `--data-dir`. The renderer writes a full Zoomify pyramid of 512×512 PNG tiles; it does not assemble a full-world PNG. The separate thumbnail is small and is used as a Bedrock world icon. The exporter uses the supplied Minecraft-compatible LevelDB fork.

Normal conversion logs show dimension, region/tile progress, elapsed time and warnings/errors, rather than every block mapping or successful chunk write. Set `CINTER_CRAFTMASTER_TRACE_EXPORT=1` only when detailed native palette and chunk diagnostics are needed.

## Output structure

```text
.minecraft/saves/
  Candlewood (Candlewood)/
    level.dat
    region/                     # original Java terrain
    CinterForge/
      Worlds/
        Candlewood/
          Candlewood.mcworld
          Candlewood.pff
          Candlewood.png
          Candlewood.htm
          zoomify-viewer.min.js  # generic CinterForgeMap renderer
          CinterForgeAtlas.js   # Minecraft atlas integration
          TownNames.json       # editable naming vocabulary
      Maps/
        Candlewood (Candlewood)/
          Overworld/            # ZFY tiles, working LevelDB, progress/state
          Nether/
          End/
      JavaSourceFiles.json      # local source fingerprint
      Bedrock/                  # Terminal's derived serving source cache
```

For `Worlds/<name>/<name>.mcworld`, `.pff`, `.png` and `.htm`, `<name>` is the final nonempty parenthesized suffix of the Java save folder, or its whole folder name when there is no suffix. `Candlewood (Candlewood)` becomes `Worlds/Candlewood/Candlewood.mcworld`. Maps still use the original Java world folder name. Persistent unpacked Zoomify ZFY tiles, region metadata, intermediate images, and the working LevelDB remain under `Maps`, never under `Worlds`.

The generated HTML references the adjacent PFF via HTTP byte-range reads; it does not require Zoomify's legacy PFF servlet or copy the vendor JavaScript. Interactive native `convert` commands open a foreground map preview automatically when stdout is an interactive terminal; `--open` forces this, and `--no-open` suppresses it during automated jobs. `./Cinter preview Candlewood` opens the same locally hosted preview later. Its HTTP server listens only on localhost and stops when the owning command ends (Ctrl-C). The `.htm` page travels inside the Java save package and is served locally by the existing preview server. When opened using `file://`, select the adjacent PFF file in the viewer to grant the browser file access.

## Lifecycle

```sh
./Cinter setup mac
./Cinter build mac
./Cinter stage mac
./Cinter test mac
# On macOS, the same standalone lifecycle automatically uses the shared AMD64 guest:
./Cinter setup linux
./Cinter build linux
./Cinter stage linux
./Cinter test linux
# Windows uses Cinter.cmd
```

`setup` provisions the real LevelDB source, native compiler/toolchain and Minecraft reference dependencies. `build` compiles the actual exporter and assembles its resources, recording resource hashes as it copies them. `stage` copies the completed Build output and checks required runtime entrypoints. `test` uses the staged product, not live source or Build directories; it never recursively audits the checkout or searches user saves. Publish packages only declared Stage members and verifies the actual archive before upload. `test mac` (like the other targets) runs a small real Java fixture: two adjacent regions from `atest.zip` (516 chunks), real world/player inventory, initial Bedrock and Zoomify conversion, and one incremental edit. The full regression suite is not part of the routine lifecycle. An additional local Java save is converted only when explicitly specified, e.g., `./Cinter test mac "Candlewood (Candlewood)"`. Missing optional Candlewood content does not fail the standalone tests or silently select another world. On macOS, the ordinary foreign-target lifecycle delegates Setup and Build to the existing shared DevTools AMD64 guest. Test runs the same small real converter fixture on Linux x64 and, for Windows x64, runs the staged PE executable under the existing verified Wine environment using the accepted Server Windows RuntimeEnv interpreter. The compiler guest receives only the non-world ReferenceData and the isolated per-target fixture directory, never playable user saves. The Windows Build records its recursive SDK DLL closure, Stage copies it, and Test receipts bind the declared closure to the accepted executable; Publish verifies the actual package bytes. A generic cross-compiler-only invocation still cannot certify target execution. All lifecycle stages stream subprocess stdout and stderr to the console **as they run** while teeing the same output into the persistent `Builds/Logs/CinterForgeCraftMaster/Lifecycle/` log. Long builds and conversions print a heartbeat every 15 seconds; the native renderer also reports dimension, phase, chunk counts, percent, and elapsed time. Compiled binaries, toolchains and lifecycle logs go under sibling `Builds/`. ALL world conversion data, including acceptance fixtures and their receipts, stays under Minecraft Java saves: fixtures in `saves/CinterForge/Acceptance/<platform>/`, each conversion in its save’s `CinterForge/`. The native CLI rejects other conversion output roots. No dependency downloads occur in Build, Stage, or Test.

### Standalone real fixture acceptance

```sh
python3 tests/accept_atest.py \
  --cli ../Builds/Applications/CinterForgeCraftMaster/Stage/linux/bin/CinterForgeCraftMaster \
  --fixture tests/fixtures/atest.zip \
  --data-dir data \
  --acceptance-root "$HOME/.minecraft/saves/CinterForge/Acceptance/linux"
```

This extracts `atest` into a disposable test input, generates both inventory JSONs, clears stale output for that fixture, invokes the original **native C++** combined render/export, validates `.mcworld`, `.pff`, `.png`, `.htm`, and the viewer asset, checks map/depth/contour PNGs, rejects a template-only export, and hashes every Java input file before and after.

**Recorded actual Linux test:** 9,645 Overworld chunks written to Bedrock LevelDB, generated `atest.mcworld` and `atest.png`, and all requested Overworld maps. It passed `tests/accept_atest.py` and native `./Cinter test linux` after Setup, Build and Stage. `atest` has no populated Nether/End terrain directories; those dimension conversions have not been exercised by this test. A Bedrock server import/run test, full state/entity fidelity and native macOS/Windows executions are still outstanding. These limitations are not hidden by the passing fixture test.

## Incremental maps and completed dimensions

The 512×512 Zoomify base tiles use the existing colored-contour image layer, and all coarser levels are generated from those tiles. Unexplored terrain and live placeholders are transparent; real black blocks remain opaque. The native `kMCMapFormatVersion` (currently 4) is independent of Bedrock and POI cache signatures. Each dimension records its initialized format and geometry in `MapFormatVersion.txt` inside its Zoomify cache. Missing or different versions invalidate all base and pyramid tiles on the next conversion; the existing per-region receipts and `PendingBase` journal support resuming completed region work after interruption. PFFs and bounded thumbnails are regenerated without discarding the Bedrock archive or annotations. Bump this constant whenever rendered pixel or tile-format semantics change. Every present dimension receives a packed PFF and a small thumbnail: `<name>.pff`/`.png`, `<name> Nether.pff`/`.png`, and `<name> End.pff`/`.png`. The completed HTTP viewer has dimension navigation without a PFF-download or local-file chooser.

Unchanged Java regions reuse their native map tiles, Bedrock records and POI summaries. On macOS/Linux the content fingerprint cache checks file identity, length, and modification/change times at nanosecond resolution; on Windows it reads the region content to verify the hash. Changed regions are decoded once for the work they need. Deleted regions are removed from Bedrock. A change in Java `level.dat` alone does not invalidate all terrain; this does not implement new Java metadata or player conversion. A changed PFF or Bedrock world still requires archive packaging; a clean verified Bedrock archive is retained. Quit Minecraft before converting.

## Live conversion preview

Run `./Cinter test mac "Candlewood (Candlewood)"` (or the corresponding native target). After the small native acceptance fixtures pass, Test opens one localhost Python HTTP preview in your browser before converting the selected world. The live viewer switches to each active Overworld, Nether or End map as it becomes available; clicking a dimension holds that view. A highlighted 512×512 region uses the existing world-coordinate volume POI format, in the separate live-only `LiveMap POIs.json` file. Cached regions are not falsely highlighted as converted. Tile refresh continues while converting; the region outline clears when the region finishes. On successful conversion and output verification, the same browser tab navigates to the final `<world>.htm`, with PFF byte-range support. Press Enter or Ctrl-C in the interactive Test console when finished viewing; the owned server then closes. Noninteractive tests do not wait for the browser; set `CINTER_CRAFTMASTER_TEST_PREVIEW=0` for headless test execution. No preview server is spawned by Terminal-managed conversions: they use Terminal's existing restricted HTTP route.

## Java world publication and installation

`data/PublishedWorlds.json` is the explicit publication allowlist. Each entry specifies the native export `name`, exact Java save `folder`, and authorized `channels`. Candlewood is authorized for internal, beta and release. Unlisted worlds are never uploaded; an internal-only world cannot be published to beta or release. The public inventory contains only published entries for its own channel. Removing an entry from a catalog is not revocation of an already downloaded or publicly accessible historical object.

From either the CraftMaster repository or the Terminal repository (which delegates to CraftMaster's host CLI):

```sh
./Cinter publish world                            # local approved inventory
./Cinter publish world Candlewood all             # all authorized channels
./Cinter publish world Candlewood internal
./Cinter publish world Candlewood beta
./Cinter publish world Candlewood release
./Cinter publish atlas Candlewood beta            # update only the public Atlas and media
./Cinter publish atlas "CinterForge TestGrounds" beta
./Cinter worlds internal                          # remote channel catalog
./Cinter worlds beta
./Cinter worlds release
./Cinter setup worlds internal                    # install channel saves only
./Cinter setup worlds beta
./Cinter setup worlds release
./Cinter setup worlds beta Candlewood             # exactly one world
./Cinter setup worlds beta Candlewood <sha256>    # require catalog revision
```

Quit Minecraft Java and stop any conversion first. Publish needs no staged native CLI and never converts, updates, or requires a Bedrock conversion. It snapshots the approved Java save and whatever portable CraftMaster data already exists (maps, state/progress, working LevelDB, `.mcworld`, PFF, thumbnail and viewer), and uploads a content-addressed ZIP. Missing or outdated conversions are allowed; convert explicitly before publication if desired. Existing conversion provenance is retained without falsely marking a stale conversion as current. The catalog is committed only after SHA-256/length verification of the upload. Internal uses authenticated `cdn-assets-dev`; beta and release use public `cinterforge` with separate channel paths. Do not include private player information in a world approved for a public channel. Local session locks, logs containing machine paths, host-local inventory/receipts, local pack selection/downloads, serving caches, and diagnostic archives are not portable CraftMaster data and are not published. `./Cinter publish craftmaster` publishes native software only.

When a completed map exists, the same world publication also exports a standalone, read-only Atlas into `<Java save>/CinterForge/Output/` and uploads that directory separately under `Worlds/<channel>/<world>/Output/` (release and internal omit the channel segment). Open `<world>.htm` there. The site uses the original packed `.pff` files for every available dimension, thumbnails, viewer scripts, and relative metadata and terrain-height files. The unpacked ZFY render cache is not part of the website. The existing Java ZIP retains its original contents; the generated `Output` export is excluded to avoid duplicating it. No Terminal server is required, and editing is disabled. A save with no completed map is still publishable as a ZIP.

`publish atlas` is a CraftMaster-only publication scope: it refreshes the completed map website, annotations, scripts and optional `CinterForge/Sounds/Atlas.mp3` and `Updating.mp3`, transferring only changed or missing web objects. It does not create/upload either world archive or change the Java catalog. A complete canonical world must already be published on the chosen channel. Stop world servers and conversion before publishing. The public HTML includes channel-specific Open Graph and social-card metadata referencing the generated Overworld thumbnail, with content-versioned image URLs. Sharing the Atlas link in Discord can show the world title, description and actual map without running JavaScript. The download continues to point to the last complete published save; use `publish world` when the save itself should be updated. The public Atlas opens with Play (or Continue without music when music is present), then tours visible Places in saved order until user map interaction; reduced-motion preferences suppress the tour.

Explicit native `test mac "CinterForge TestGrounds"` reuses the canonical save, generating it only when absent. The explicit native acceptance fixture retains its fixed identity; ordinary hosting, installation, synchronization and approved publication do not depend on a world name.

Setup uses the selected channel catalog and exact archive/member hashes, verifies portable safe paths, and installs the full save directly in the standard Minecraft Java saves directory. Run Setup with Minecraft and Bedrock stopped. Ordinary Setup refreshes release by default, even when toolchain Setup is already current; set `CINTER_CRAFTMASTER_WORLD_CHANNEL=internal` or `beta` to select a different channel. Internal requires the existing private bucket credentials. An unavailable catalog before first publication is reported by ordinary Setup; explicit `setup worlds` fails if it cannot fetch the catalog. Existing untracked or locally changed Java saves are preserved; explicit Setup reports conflicts rather than overwriting them. Unmodified installed saves can receive newer published revisions; identical installed revisions are not reinstalled. Generated conversion data is replaced only as part of such an update; local packs/serving caches/diagnostics are preserved. No real world data is written into Builds.

For an isolated hosted instance, set the existing `CINTER_CRAFTMASTER_SAVES_ROOT` to its persistent saves directory outside Builds. Select one catalog name and optionally its exact current archive SHA-256. A missing name or changed pinned revision fails before any package download, never falling back to another world or the whole catalog. This is initial world acquisition, not a restore-over-live-world operation. Restarting a hosted instance must preserve its live data rather than run catalog installation again.

Terminal automatically discovers the installed Java worlds. `bedrock Candlewood` in the installed app checks the public beta catalog, installs or updates only the named Java save using the same CraftMaster-owned `world_artifacts.py` installer as Setup, updates missing/stale conversion output, and starts Bedrock. Build includes the canonical Python module in the runtime data closure; Stage and Terminal verify its SHA-256. No source checkout, credential file, or developer paths are needed. Local Java edits and independently edited map annotations are preserved. `craftmaster Candlewood` updates the local conversion; `bedrock world Candlewood` selects it and `bedrock start` retains the existing local launch behavior. Terminal's writable running server copy remains in its designated Bedrock runtime tree. The old direct public `.mcworld` fallback is retired. Previous on-disk legacy caches are not automatically deleted.


### World map annotations

The HTTP-served live and final viewers expose collapsible Places and People panels, using the existing world POIs and the Java player inventory. Names for villages and marker colors are stored in the world’s `CinterForge/Maps/<save folder>/MapAnnotations.json`; Player identities and default color seeds persist by Java UUID; displayed numbers follow the saved People order. Player positions come from saved Java NBT; public Mojang names/skins are resolved when available. Unknown profiles are not fabricated. Mouse hover reads the signed terrain Y from the per-region `Layers/DepthY/r.<x>.<z>.bin` layer (512×512 little-endian int16 samples; −32768 means unavailable). Double-click copies `tp @s X Y Z` without a slash, with Y one block above the sampled terrain depth, in the player’s current dimension. No command is copied for missing terrain. This is a mapped terrain height, not a collision or safe-landing check; water, ceilings and other hazards are not evaluated. Existing caches without DepthY are refreshed once; the Bedrock terrain cache is independent. The map header uses the existing CinterForge artwork, dimension thumbnails and a download icon (completed maps); scroll to zoom, drag to pan, and press Escape to fit. A clickable picture-in-picture overview shows the current viewport, and selecting a village or person smoothly zooms out, pans, and zooms in (honoring reduced-motion preferences). Both views use the parchment atlas theme. People appears above Places. Town names prefer manual annotations, then matching `Welcome to`, `Town of` or `Village of` signs within the detected bounds (nearest bell wins), then a deterministic curated name based on the world and village identity. Clear a manual name to restore automatic naming; generated names require no extra storage or network service.

A publication retry reuses a content-addressed package already present in R2 if its size matches, verifies its SHA-256 through authenticated R2 and verifies public GET access before publishing the catalog. A public CDN rejection prints the URL and requires correction of the CDN access policy; it is not a conversion failure.

The authored `data/TownNames.json` contains editable `prefixes` and `suffixes` arrays; Setup validates and stages the resource. Both generated viewers copy it beside their HTML. The deterministic generator uses the same hash and vocabulary order as before; changing the arrays can change automatically generated names, never manual names. `data/zoomify-viewer.min.js` is the CinterForge-owned PFF/ZFY renderer (legacy filename retained); Minecraft metadata, annotations and presentation belong in `data/CinterForgeAtlas.js`. Bundled third-party Zoomify sources are not modified or used by this renderer.

The renderer and atlas are readable, unminified authored JavaScript. `CinterForgeMap.create({canvas,pff,zfy,onDraw,onStatus,background})` owns tile decoding, viewport geometry, pointer/keyboard navigation and camera flights. `viewport()` returns full-resolution image width/height (`w`, `h`), CSS-pixel offsets (`px`, `py`), scale and live tile generation. `frame()` and `center()` accept image-space coordinates; the atlas translates Minecraft X/Z with the POI origin before calling them. `overview()` exposes the smallest decoded tile; `refresh()` updates live geometry and invalidates tiles without discarding the view when dimensions are unchanged. The atlas alone owns Minecraft data, POI overlays, signed height sampling, world-specific controls, labels, and annotation persistence. No separate renderer or third-party library is required. The legacy `.min.js` filename is deliberately retained for existing HTTP routes and published pages; no minification is performed.

### Atlas view/edit and search

The shared Atlas defaults to View. Terminal's issued map route supplies `MapCapabilities.json` (`editable: true` only for a verified Java save in the platform's saves root). `MapAnnotations.json` persists marker colors, manual village names, `hidden` village flags, per-dimension place order and world-wide `player-order`; stable UUID player number seeds retain default colors, while the sidebar and map markers share contiguous display numbers based on the world-wide People order. Hidden bounds are filtered from map overlays, village list, selected-village information and all three search tabs in View. Edit shows hidden places and includes their results. All search tabs use 20 results per page and retain their own search/filter state. Books index written/writable books in the existing chest/barrel storage inventory and lecterns; signs export their four front lines. Village `firstSeen` is the first recorded CraftMaster observation (UTC), not a claimed historical founding date. Existing maps need one update to refresh POI metadata; cache schema `CraftMasterPOI/2` invalidates only old POI summaries, not valid rendered tiles.

The existing manifest-verified CraftMaster 0.2.0 provider (`data/preview.py`) owns Java player changes. Terminal delegates `POST MapPlayers.json` with a UUID and `delete` or `reset-spawn` under the same authorized map scope as annotations. The provider holds Java's session lock, calls the native `stage-player-edit` CLI on staged copies and verifies the NBT round trip before committing; `refresh-map-players` regenerates the canonical map inventory. Unknown/malformed NBT, missing spawn coordinates, open worlds and overlapping Terminal conversion jobs are errors, not fallback writes. Rollback originals remain in `<Java save>/CinterForge/Diagnostics/PlayerEdit-*`, excluded from published packages by the existing Diagnostics rule. Reset clears personal spawn and returns current position to the world spawn without deleting inventories/stats; Delete removes the active player records, stats and advancements, including a matching embedded `level.dat` Player. Neither operation edits the generated Bedrock save directly; Update for Bedrock propagates Java-derived changes. The standalone preview without an authorized Terminal provider is read-only in the Atlas.

### Routine Test versus TestGrounds generation

Routine `./Cinter test mac` and `./Cinter all all` run only the two-region real-world acceptance (initial conversion and one incremental update) without creating a new 1024 × 1024 Java world. Full `tests/accept_atest.py` (without its internal `--smoke` option) and `tests/accept_incremental.py` remain direct developer regression scripts, never automatic publication gates. Routine Test covers the real Overworld fixture, not actual Nether/End gameplay or standalone hosting. To explicitly create, host, verify and convert the publishable TestGrounds save, use the existing optional world selector: `./Cinter test mac "CinterForge TestGrounds"`. This reserves the exact canonical TestGrounds name for the original generation acceptance path; other explicitly selected worlds still use their normal conversion preview. This is a developer acceptance path only, not a special hosting or publication mode. Existing saves are not deleted or replaced. Terminal continues hosting copies of the existing Setup-verified publication.


### Hosted-world container (planned additional target)

The planned Linux amd64 `container` target will compose the existing CraftMaster Linux converter and Atlas, Server RuntimeEnv/services, standalone CinterForge runtime, Endstone/MediaPlayer and pinned official Java/Bedrock server acquisition into a single portable image. Publish the accepted image archive to the existing CraftMaster R2 channel alongside, but independently from, world packages and native executables. It is intended for a conventional Linux Docker host or low-cost VPS; no desktop or DevTools are installed at runtime. Initial deployment selects exactly one published world, using the named-world/pin installer above. Durable customer state and private verified backups remain separate from the image and the public world catalog. The `container` lifecycle, actual native service acceptance, provider adapters and backup/restore are not implemented yet. See Server's `RuntimeArchitecture.md` for ownership and release gates.

## Standalone CLI and built-in packs (hosting migration)

After a current native Build and Stage, use the existing lifecycle entry point:

```sh
./Cinter                         # foreground CraftMaster Admin Console (Worlds)
./Cinter worlds local            # native Java inventory in console
./Cinter convert "Candlewood"    # existing converter + verified Atlas/export
./Cinter start java "Candlewood" # foreground Java console; type stop to save
./Cinter start java "Candlewood" --check # isolated readiness/clean shutdown check
```

A world name must match the native discovery inventory uniquely. Setup owns Java acquisition and EULA acceptance. Existing Java datapack settings are preserved. The report is read-only, Java-only for now, and closes with Ctrl-C. Standalone Bedrock local development launch is implemented using the Server deployment candidate and existing migrated host controller (see below); explicit pack selection and release acceptance remain pending. It never falls back to bare BDS. Native macOS Java 26.2 readiness and clean shutdown were user-verified; 26.3 and LAN client discovery remain pending. Normal Java hosting announces the ready server using Minecraft LAN multicast and prints the connection address; isolated checks do not announce. Back up saves before upgrading to 26.3.

CraftMaster owns Essentials for Java and Bedrock. Every normal Java world receives the same construction commands; no Test Grounds selection or special hosting mode. The existing Server-compatible Bedrock Essentials 1.0.34 and fixture-pack payload remain unchanged; Bedrock construction command migration is deferred.

### Watch CraftMaster University construct itself

Use any backed-up Java world, preferably a disposable copy. Keep the current authored project in `~/Library/Application Support/CinterForge/Projects/STORY-CraftMaster-University` and the Mosaicary models under `CINTERFORGE_ROOT/Assets/Mosaicary/Models` (or override the respective source roots using `CINTER_CRAFTU_PROJECT` and `CINTER_CRAFTU_MODELS`). Run normal `./Cinter setup mac` (or the existing native target), Build and Stage before hosting. Setup scans Mosaicary `Models`, converts new/changed Sponge v3 schematics and prepares the scale variants requested by the authored campus. Generated files mirror the model tree in `../Builds/Applications/CinterForgeCraftMaster/Intermediates/Mosaicary/Structures/` with an index, relative `construct.mcfunction` per variant and a native `MosaicaryStructures.zip` datapack beside the mirror. Every Java host installs that verified pack before Java starts; no construction occurs on startup. Start Java normally, join from Minecraft (use your normal operator commands to enter Creative mode if desired), then issue `cinter:construct_craftu x y z` in the CraftMaster **Java console** (not the vanilla client chat). Coordinates are the central monument X/Z and finished grass grade Y. The 424×424 site must be deliberately chosen; existing content inside the footprint is overwritten. Global spawn and game mode are unchanged. For example, `cinter:construct_craftu 256 64 0` plans a surface-only campus with a shallow moat; inspect your disposable site's terrain before choosing it.

The controller generates one absolute-coordinate mcfunction in the selected Java save’s `CinterForge` folder and streams bounded command batches to the live Overworld. The surface-only campus uses a shallow foundation, large bounded above-ground clearing fills, grass, perimeter and paths before filling the three-block-deep contained moat. No shared basement, aquarium windows, underground lights or dormitory access ladders are constructed. Original schematic foundations are retained. Setup prepares reusable sparse outdoor hanging-lantern row templates. Java 26.x temporarily raises `max_block_modifications` to 1,048,576 if needed; the controller verifies and restores the original rule on normal completion or cancellation while the server remains running. Large fills are sent individually with completion barriers. A hard server crash can leave the temporary rule in the save; check it before resuming. Native `place template` calls replace the previous per-block building fills. Dry buildings are partitioned into at most 48×8×48 sections, wet buildings into one-block-high sections with solids before liquids. Original block states and typed block/entity NBT are encoded using the source DataVersion; Java handles version migration. The templates are non-air overlays on prepared terrain (padding/voids do not clear surrounding blocks); scaling copies source inventory contents only once. Direct model functions use the source minimum-coordinate anchor, e.g. `execute positioned 100 64 100 run function mosaicary:european_long_house/1x1x1` in already loaded chunks. CraftU instead streams individual sections in force-loaded windows and checks each placement result. Workstations precede named faculty. Nearby players receive progress and native block/piston/water sounds without artificial cinematic delays. `cinter:cancel_construct_craftu` requests cancellation between batches, leaving partial construction; Stop cancels and saves. Do not run the command at a valuable site or repeat on a populated site without restoring a clean backup. The construction stream places authored equipment chests and demonstration objects, four chemistry benches and selected departmental furnishings, then assigns all 511 in-scope merchandise offers to the 30 faculty (eight Whiteboards deferred). Authored prices are preserved and each purchase supplies one item; custom items retain the existing Essentials identities and artwork or an explicitly identified inventory-only proxy. Java verifies the offer count for each seller. No catalog-wide variant display is constructed. Native gameplay, actual trade/placement behavior, PDF/Card payload linking and Bedrock conversion remain acceptance work. Restart Java after Setup refreshes the pack.

### Official Bedrock server prerequisites

Native platform Setup (`./Cinter setup mac`, `./Cinter setup linux`, or `./Cinter setup win`, including the existing All lifecycle) requests explicit installation-scoped Bedrock EULA consent and acquires the version-pinned official Bedrock server archive into `Builds/Applications/CinterForgeCraftMaster/Server/Bedrock/Downloads/`. macOS uses the Linux x64 archive; native Windows uses the Windows x64 archive. A matching previously downloaded Terminal cache archive is moved and reused during Setup. Bedrock acquisition does not generate or start a world. Offline native Setup requires existing consent and the verified archive; compiler guests, foreign-target Setup and Terminal’s delegated converter lifecycle (`CINTER_CRAFTMASTER_SKIP_WORLD_SETUP=1`) do not acquire the standalone hosting archive. Terminal retains its own consent flow. Build/Test do not download the archive, and it is not redistributed with the CLI. The standalone local Endstone display path below consumes this archive; clean-machine provider acquisition, full runtime services and CLI/container distribution remain in progress.

### Native Java runtime ownership

`./Cinter setup data` (or native platform Setup) now provisions the existing pinned Temurin JDK and verifies/acquires the official Java server JAR using CraftMaster's owner code. macOS retains the previously established shared Mac JDK; Windows and Linux use the existing installation-scoped verified JDK layout under `Builds/Applications/CinterForgeCraftMaster/Server/Java/JDK/`. Setup reuses the verified Java reference JAR where present. Offline compiler guests still use the existing verified reference-data mount and do not install a hosting runtime. `./Cinter start java "Candlewood"` requires consent and the prepared pinned JDK/JAR; it never downloads or silently substitutes a PATH Java executable. The exact owner module `data/CinterForgeJava.py` is included in the existing Stage inventory and verified by Terminal before it loads or invokes the module. Terminal retains only its authorized HTTP/PTY session adapter. The native distributions and actual Java launch on each platform remain to be verified.


### Owner distribution (Drop 16)

The software publisher selects Mac, Linux and Windows artifacts by default and requires matching real conversion and incremental acceptance receipts before upload. A foreign-target Stage integrity check is not acceptance. On the macOS developer host, `./Cinter all all publish beta` automatically uses the existing sibling CinterForgeTerminal toolchain producer and shared Builds/Toolchains (no Terminal application build or user-supplied toolchain environment variable). Windows fixture acceptance under Wine is explicitly marked `wine-x64` in the receipt and distribution manifest and is sufficient only for beta/internal/dryrun, not release. Linux guest execution is marked `linux-x64-guest`. `./Cinter publish beta` packages already accepted targets; publication stops if any target fails. Native Windows machine and clean-machine distribution acceptance are separate. No world republish is necessary for software-only changes. Terminal restores the owner ZIP into the existing shared Stage location when no local CraftMaster checkout exists. HOPE-DEV has passed real Mac and Linux conversion and incremental acceptance. Routine Test no longer rehashes source, authoring assets or Build/Stage resource trees before or after the fixture. It reads the staged manifest and runs the small real conversion; incidental Finder metadata and unrelated source edits cannot invalidate an already built product. Windows fixture Test retains the UTF-8 Unix locale (`LANG` and `LC_ALL` set to `C.UTF-8`) and UTF-8 Python output. Windows conversion and complete beta publication remain to be verified.


### Bedrock hosting ownership (Drop 19)

The existing staged `data/CinterForgeBedrockAccess.py` now owns the managed-world copy, Run package refresh and selected Add-On utility-command generation (`/function cinter/makechests`), in addition to the existing pack installers, official transport and LAN scan. Terminal delegates these operations to the exact owner Stage module. The standalone developer lifecycle also uses the shared copy and refresh routines, preserving played worlds and settings when an official package changes. All preparation is for stopped managed copies; native Bedrock provider and VM launch, display runtime and standalone `./Cinter start bedrock <world>` remain incomplete. No Java hosting, BDS version, consent, public CLI or publication changes. Build and Stage CraftMaster before rebuilding Terminal, and use a newly published compatible CraftMaster Stage on machines without local owner source.

### Bedrock provider preparation and launch checks (Drop 21)

The CraftMaster owner module now also supplies the exact supported BDS receipt checks, the current property-aware Mac LinuxKit launch command validation, and installation of the verified Endstone/MediaPlayer file closure into the existing Run directory. Terminal's Setup caller loads the BDS pin through the existing local-or-published CraftMaster owner interface; its desktop adapter still owns the actual authored display/IF bridge, metadata, IO cleanup and session. The provider source and existing signed LinuxKit output remain at their current Terminal dependency locations; the new provider installation helper accepts an explicit source path for future standalone use. Provider acquisition, VM production and standalone launch supervision are not yet extracted. No new public command, version pin, package path or Java hosting change. Rebuild and Stage CraftMaster before rebuilding Terminal. The standalone Bedrock release gate remains closed until the actual Server/Endstone provider and native launch acceptance are complete.


### Standalone Bedrock display (local developer acceptance)

After Server Build/Stage has produced matching `CinterForgeRuntime-0.1.0.zip` artifacts and Server RuntimeEnv has passed its independent Test, close any existing Bedrock host. Run the ordinary CraftMaster native lifecycle (macOS example):

```sh
./Cinter setup mac
./Cinter build mac
./Cinter stage mac
./Cinter start bedrock "Candlewood"
```

`start bedrock` selects an existing uniquely named native Bedrock save first; otherwise it resolves the existing Java inventory and uses the verified world-local conversion (or converts if missing). A saved managed Bedrock copy is reused on subsequent launches; Java originals and played Bedrock data are not overwritten by the start command. Use `convert` explicitly to refresh Java output; that does not overwrite a played managed copy. Quit any game editing the source save before importing. The CraftMaster foreground console owns the session; type `stop` for a controlled shutdown. A process lock excludes overlapping CraftMaster CLI hosting commands. Keep Terminal's Bedrock server stopped to avoid port conflicts.

Local development prerequisites: Server Setup `BedrockDisplay` provider for the BDS target, the staged ServerSDK Endstone launch adapter, and on macOS the already staged LinuxKit/Rosetta guest and relay. The Server candidate's manifest, exact Build/Stage digest, package pins and provider member hashes are verified before use; no downloads happen in Start. CraftMaster installs only the Server standalone entry point, existing MediaPlayer, Essentials packs and structure slots in its own Run tree. Bare BDS and coexisting desktop display adapter are refused. It reports actual BDS, MediaPlayer, mount and standalone runtime startup markers before announcing display startup readiness; client placement, input, restart persistence and LAN connectivity require real acceptance. Use a disposable existing world for initial acceptance. This is not a standalone RuntimeEnv service deployment yet: Endstone's pinned provider Python remains separate, local Terminal dependencies are still required, and IF, maps, Cards, Books, Binders, published provider acquisition and clean-machine/container acceptance remain pending. No changes to the working Java or desktop Terminal paths are intended.


#### Server RuntimeEnv dependency (Drop 36)

Ordinary native CraftMaster Setup now acquires **only RuntimeEnv**, version 0.1.0, for Mac ARM64, Linux x64 or Windows x64. The canonical artifact remains `Builds/Applications/CinterForgeServer/Environments/<platform>/<arch>/RuntimeEnv.zip`. For an existing complete sibling Server checkout, Setup consumes the matching Build/Stage archives and owner Test receipt. If they disagree or are incomplete, Setup asks Server to reconcile only the affected RuntimeEnv: restore verified accepted bytes when the Build is damaged, or stage and accept a valid newer Build. Missing producer inputs are prepared by the existing scoped Server lifecycle. No manual Server command or fallback to older remote bytes; Start and Test remain read-only with respect to dependency preparation. Without a local checkout, Setup reads the Server beta platform manifest at `https://cinterforge.ucreg.io/CinterForgeServer/Distribution/beta/Environments/<platform>/<arch>/manifest.json` and acquires only its content-addressed RuntimeEnv ZIP into the same shared Builds location. It checks exact version, target, profile, size, SHA-256, scoped Test receipt and archive identity. Offline Setup requires previously verified local or cached publication inputs. The normal CraftMaster Setup receipt binds the selected archive; Bedrock Start verifies it without network access. Foreign compiler guests and Terminal's delegated converter Setup skip standalone hosting acquisition. No CinterEnv is downloaded.

For Mac hosting, runtime services are intended to run on the native Mac host; the Linux BDS/Endstone provider keeps its separate interpreter. A Linux container consumes the Linux RuntimeEnv instead. The archive is acquired and verified, not extracted or launched by this pass. Actual IF, Atlas and other runtime service supervision, local display provider replacement, and clean-machine Bedrock acceptance are still pending. Scoped Server beta Test limitations (including Mac minimum OS and Linux/Windows native closure) are retained in the receipt, not represented as production acceptance.


### Persistent CraftMaster management (Drop 59 candidate)

After ordinary native Setup, Build and Stage, stop existing Terminal/direct Java and Bedrock hosting, then run:

```sh
./Cinter start craftmaster
```

The existing report stays on port 20330 even when both game servers are stopped. Open `http://localhost:20330/` on the host or `http://<host-address>:20330/` from another machine. The same management controls and Atlas Edit are available immediately, without a login or token, including through a cloud HTTPS proxy that preserves the public Host header. Browser writes retain same-origin JSON request checks. CraftMaster does not authenticate visitors; restrict access to the management listener using deployment infrastructure before exposing it to untrusted networks. Existing direct Bedrock hosting and published read-only Atlas shares are unchanged. The selected world is persisted in existing Bedrock manager settings. Use Refresh to discover additional worlds. Existing cards, Atlas and direct `start java` / `start bedrock` remain available. Stop both owned servers before world selection or pack changes. Managed Java remains running during Update Map and Update for Bedrock; see the Deployment Guide for the live-save protocol and current limitations. For a Java world, convert before Bedrock start if no verified conversion exists. Update for Bedrock opens the existing live Zoomify preview in a browser tab on port 20330 and switches to the completed Atlas on success. Allow the browser to open the preview tab. Failed conversions retain their existing failure state and are not reported as successful. Replacing independent Bedrock gameplay requires explicit confirmation and retains a backup; no two-way merge.

Packs uses the existing `Builds/Assets/MCAddons` content and gallery; missing published resources and selected add-ons use the existing beta Assets index and SHA-256 checks. Pack generation remains in Terminal. The existing world-local `CinterForge/Packs/current.json` and selected Add-On installer are reused. Essentials and provider startup remain on the existing standalone path. Packs is browsable while servers are running; stop both to change selections. Every world uses its own normal hosting settings. The Essentials Java console command `cinter:construct_testgrounds x y z` constructs the fixture disk at explicit feet coordinates; it clears existing blocks and non-player entities inside the selected disk. Bedrock construction command migration is deferred; the existing Server-compatible pack contract is unchanged. No construction on startup. The report displays the native Essentials bridge and command-registration markers and last status message; Test Communications sends the existing status event through the console and waits for the script log response. An operator can also issue `/scriptevent cinter:status Hello` inside Bedrock and see the message on the report. While connected to the selected Bedrock server, click Op Player and enter the exact Bedrock gamertag. CraftMaster sends the native `op` command through the owned console; verify the result in Minecraft. No custom permission store. Native fixture and communications acceptance remain pending.

This is a source candidate tested with offline HTTP/process fixtures, not native gameplay or cloud acceptance. Container packaging, persistent volumes (including the managed Bedrock run save and settings), provider deployer integration, actual Java/Bedrock/Terminal placement and input, Java Test Grounds and all-platform beta publication remain release gates.


### In-world IF and Atlas (Drop 64 candidate)

Use the current Server Bedrock hosting candidate published through the ordinary Server lifecycle; CraftMaster Setup acquires it and the existing RuntimeEnv. Start `./Cinter start craftmaster`, select an existing Java-source world with a completed Atlas and a Bedrock Terminal already placed, start Bedrock and connect as an operator. Java-authored Terminal conversion is not implemented yet. `craftmaster` opens the associated map; `craftmaster <world>` selects another local Java Atlas. Use the existing zoom/pan/home/dimension/exit controls. The display reads existing PFF or ZFY tiles, POIs, annotation overrides and player positions, without generating a new map. `games` lists the existing 16-title catalog and `play zork1` starts the Lockard JS engine in RuntimeEnv. The game consumes input until its own quit; story acquisition uses the catalog URLs and caches under `Builds/InteractiveFiction/Titles`. Existing CONV/Quetzal autosave format uses the corresponding `Builds/InteractiveFiction/Saves/<story>/Bedrock/<screen>/autosave.conv.json` for standalone hosting. No desktop app or Steam installation is required. Existing desktop IF path is unchanged. Native gameplay acceptance remains pending.


### Java Essentials add-on (Drop 83)

Every Java server started by the CraftMaster controller now installs the CinterForge data pack and advertises a required SHA-1-identified resource pack over its own lifetime-scoped HTTP endpoint. Players download it on join; no manual resource-pack copying. See [Minecraft Add-On User Guide](docs/MinecraftAddOnUserGuide.md#try-the-objects-in-test-grounds) for the Test Grounds commands, native mechanics and current limitations. Native client acceptance remains pending.

### Cinter and placed storage models

The Java Essentials candidate includes Cinter (mobile custom merchant), the CinterForge workbench, and a native Cinter spawn egg. His native villager trading screen offers all 13 original items plus spawn eggs and workbenches for emeralds. A nearby CinterForge workbench replenishes exhausted offers; its native Lectern backing is a real librarian job site, so Cinter can claim it and pathfind to it during normal work hours. The custom cabinet is not a separately registered Java profession or POI; ordinary librarians can also claim unclaimed cabinets, and Cinter can claim ordinary lecterns. The Collection and Magazine Rack retain native storage blocks under custom item-display facades. All six Rack slots drive occupancy-specific models; Collection displays up to four visible Binder spines. Custom placements trigger a deferred bounded search for tagged blocks; `/function cinterforge:visual/attach` repairs nearby tagged blocks. The Rack samples natural light above its backing block. CinterForge is a two-block-tall custom arcade cabinet with a logo CRT, marquee and controls. Its tagged Lectern base retains the custom model and item identity; an owned invisible barrier reserves the upper cell. Empty, explicitly tagged older Dropper bases upgrade in place; occupied legacy containers are not converted. Existing Cinter trades update the cabinet item without resetting the other offers. Place with one clear block above, and break the lower block to remove the cabinet. Occupied upper cells are not overwritten; clear the space and run the nearby visual repair function if needed. Test Grounds chest also contains 64 emeralds. Cinter uses native villager AI and a blue-skinned, orange-hatted following display model. Native render, trading and placement acceptance is still required.

## Named Linux hosting targets (Drop 131 candidate)

See the [Deployment Guide](docs/DeploymentGuide.md) for SSH/password configuration, direct Cloudflare or verified Stage deployment, public HTTP services, world round trips, remote conversion, direct Bedrock hosting, DNS aliases, and the deployed-world directory. The deployment lifecycle does not require repeated conversion tests; explicit Test and standard Cloudflare product release acceptance remain available.

### CraftU inventory artwork

The University project directory (`Data/craftu/index.html`) references the canonical item PNGs in `Data/java_object_resources/assets/cinterforge/textures/item/craftu/` directly. `Data/craftu/item-artwork.json` links every authored item record to its artwork, candidate identity and optional Java item model / Bedrock icon key. Repeated Cards and other inventory types share textures. Native Minecraft items retain their vanilla game appearance; the directory uses original illustrative previews, not redistributed Mojang textures.

The existing Java resource pack includes the new `cinterforge:craftu/<item>` visual models. Build also copies the same canonical PNG bytes into `data/bedrock_craftu_resources/textures/items/` in the runtime resource closure, using its independent resource manifest and atlas. Stage copies that verified closure, including the website. The existing Server-owned Bedrock Essentials pack is unchanged. The new Bedrock pack is prepared but not yet automatically activated; item definitions, gameplay, trade bindings and conversion identity are later acceptance tasks. No new lifecycle command or acquisition dependency is introduced.

### CraftU Java Education stand-ins

The existing Essentials Java packs now contain 192 static placed variants sharing 15 geometry families. Inventory icons are unchanged. The placed models and textures live under `assets/cinterforge/{items/standin,models/object/standin,textures/object/standin}`; the canonical item-artwork records identify the placed model and the corresponding give/place/remove functions. No additional pack or lifecycle target is required. Build's existing resource inventory includes these files, and Stage installs that verified closure. Restart the Java server to refresh the installed datapack and served resource pack.

For an operator testing a stand-in, `/function cinterforge:standin/give/element_constructor` gives the inventory item. Hold it and run `/execute positioned X Y Z run function cinterforge:standin/place/element_constructor` at a clear block; the placement consumes one matching item and uses the player's cardinal facing. `/execute positioned X Y Z run function cinterforge:standin/remove/element_constructor` returns the matching item and removes its display at that cell. Replace `element_constructor` with a catalog variant ID. Full cubes and solid cabinet models use a barrier backing; thin objects, balloons, characters and other non-cube shapes are decorative displays without collision. These are operator-command placement proxies, not ordinary right-click-placeable Java blocks or Education gameplay. No native Bedrock mapping, connected pane behavior, NPC AI, chemistry or trade activation is claimed. Native game acceptance remains required. Whiteboard is outside the new modeling scope. Server and Bedrock pack sources are unchanged.

### CraftU Java model viewer

Open **Java models** in the University directory, or the **View model** links in merchandise tables and faculty workstation sections. Open the portable site at `Builds/Applications/CinterForgeCraftMaster/RuntimeSDK/Distribution/craftu/index.html`, or serve the University project Data directory over HTTP: from the CraftMaster checkout run `python3 -m http.server 8000 --bind 127.0.0.1 --directory "$HOME/Library/Application Support/CinterForge/Projects/STORY-CraftMaster-University/Data"`, then open `http://127.0.0.1:8000/craftu/`. The staged runtime `data` directory works the same way. No CDN, Three.js or external rendering service is used.

The viewer-only loader (`Data/craftu/minecraft-model.js`) reads actual Java item definitions, inherited model JSON and PNGs from `java_object_resources`, including explicit/default face UVs, cuboid rotation, texture references, generated inventory sprites and alpha textures. It does not implement dynamic item selectors, blockstate multipart/variants, entity models, animated textures, or Minecraft's exact generated sprite extrusion. Terminal previews show the existing display tile rather than a complete multi-tile installation. Native model dependencies such as `minecraft:block/lectern` are not redistributed; use the viewer's optional local Java assets directory selector to supply extracted client assets, which stay in the browser. Missing dependencies are reported, not replaced with guessed geometry.

The standalone site vendors only the exact existing CinterForgeServer IFPlayer Babylon.js 9.26.1 browser bundle, SHA-256 `2aa5ca3f8c6710f0a9e6db0eabf0772a1c950a431241a1197c5e7f68f33bc6d6`, with its Apache-2.0 license and original provenance. This is a portable copy of the same pinned third-party artifact, not a fork or separate rendering engine; no live sibling/Server dependency. Setup verifies its hash and the existing Build/Stage resource closure includes the site and pack files. Update the copy and integrity pin together only when the canonical CinterForge Babylon version changes.

### University project content ownership

All four authored folders (`java_object_datapack`, `java_object_resources`, `bedrock_craftu_resources`, `craftu`) live under `CinterForge/Projects/STORY-CraftMaster-University/Data/`. `CINTER_CRAFTU_PROJECT` overrides the project root. The repository retains infrastructure only. See [University authoring guide](docs/CraftUAuthoringGuide.md) for the content-only editing/publishing cycle.

### Content distribution and Java launch

`./Cinter publish sdk internal|beta|release|interserver` publishes the verified RuntimeSDK and complete CraftU construction bundle from the native Stage. Run the normal native Setup, Build and Stage first when authored resources change. Publish reads the sealed Stage only; it does not read editable Projects or Assets. `./Cinter setup sdk <channel>` installs that SDK and activates the construction resources. Projects and Assets are separately synchronized; CraftU remains authored in Projects. The local SDK archive is under `Builds/Applications/CinterForgeCraftMaster/RuntimeSDK/Distribution`. Use the existing public host `https://cinterforge.ucreg.io/`. Setup, Build, Test and Publish own integrity checks; normal Java startup does not validate application or content hashes, JDK or JAR hashes, or Stage receipts. Minecraft reports actual runtime failures. EULA and exclusive world access remain enforced. See `docs/CraftUAuthoringGuide.md`.

## Complete Assets and Stories library synchronization

Assets (`CINTERFORGE_ROOT/Assets`) and Stories (`CINTERFORGE_ROOT/Projects`)
can be synchronized independently with Cloudflare or any configured SSH hosting
target. On macOS these default to `~/Library/Application Support/CinterForge/Assets`
and `~/Library/Application Support/CinterForge/Projects`. The existing Assets index
and Projects manifest formats and Cloudflare paths are unchanged. A hosted target
retains its separate persistent `dataRoot/Builds/Assets` and `dataRoot/Projects`
library roots; they survive application upgrades. For private author-to-author
synchronization use the authenticated `internal` channel, not beta or release.
Publish with `./Cinter publish assets internal` and `./Cinter publish stories internal`;
download with `./Cinter setup assets internal` and `./Cinter setup stories internal`.
Both authors require access to the private bucket. Review `report` for differences
before publishing an existing library from its new native location.

```sh
./Cinter report assets beta
./Cinter report stories interserver
./Cinter setup assets interserver
./Cinter setup stories interserver
./Cinter publish assets beta interserver
./Cinter publish stories beta interserver
./Cinter publish assets beta interserver --select 'Schematics/LightPost.schem'
./Cinter publish stories beta interserver --select STORY-CraftMaster-University
```

Replace `interserver` with an existing configured deployment name. Setup takes
one source; Publish accepts multiple destinations. A stacked publication pins
the local inventory and refuses to publish mismatched revisions. Scope selection
is an exact asset path, folder, unambiguous UCI, or Story folder. For an older
single-destination Story command, the positional project selection remains valid.

Report classifies additions, edits and deletions as upload/download/conflict/
current using the last synchronized manifest for that endpoint. Transfers use
verified SHA-256 file records and skip unchanged files. The local and remote
copies are preserved when both have diverged. Pull before publishing if remote
changes must be retained. An explicitly selected `--replace` makes the source
copy authoritative within that scope, including deletion of destination-only
files; review `report` first. An empty remote source cannot replace a populated
local library. Finder/AppleDouble metadata and transport receipts are excluded.
The private per-endpoint receipts are under `Builds/Applications/CinterForgeCraftMaster/Sync`.
Cloudflare publishing and server publishing are separate commits, not a
cross-provider atomic transaction; retry failed destinations independently.

### Hot construction updates

```sh
./Cinter publish sdk interserver
./Cinter publish sdk beta interserver
```

Packages the construction archive once using the verified native Stage and publishes/activates the same archive. No automatic Assets or Projects synchronization, and no Java or Bedrock restart. Use `./Cinter setup sdk local` to install the local archive; the running packaged application is not replaced by SDK publication.

Private developer content synchronization (same commands in Terminal and CraftMaster):

```sh
./Cinter publish content internal
./Cinter setup content internal
```

See the current private library synchronization target above; the delivered Drop 83 still includes Registry.

Software publication is separate:

```sh
./Cinter all linux publish beta interserver
./Cinter publish internal beta interserver
./Cinter deploy beta interserver
```

The first builds once, then publishes the accepted Linux application and matching
controller to Cloudflare and the configured server. Deploy retrieves and verifies
published Linux artifacts without a local Stage or compilation. Existing server
administrative authentication and game-server-idle deployment requirements remain.
World synchronization still uses the existing complete-save SSH transfer and
Cloudflare catalog mechanisms, including their world locks and preservation of
server-local administration; this change does not yet unify the two World
archive formats. Terminal Services-menu and aggregate operations are deferred.

## Story and Services integration — Terminal handoff (Phase 3A)

CraftMaster hosts the provisional native Story session contract on its existing
management listener (port 20330). Server owns the compiler, native engine and
RiveScript Standard Brain; CraftMaster runs the engine inside the verified,
relocated Server RuntimeEnv. No alternate interpreter, separate HTTP listener,
new download, or client mod is introduced. An accepted RuntimeEnv with the
Standard Brain Test probe is required **only when opening a Story session**.

After the current Server release succeeds, run CraftMaster `./Cinter setup mac`
(or the native target), `./Cinter build mac`, `./Cinter stage mac`, then:

```sh
./Cinter test story
./Cinter start craftmaster
```

`test story` is an explicit native-host offline integration smoke; it requires the
current built CraftU and Dracula projects under `CinterForge/Projects`.
It starts actual packaged RuntimeEnv workers, executes north in both native
models, tests Standard Brain name recall, tests a cross-department Redstone Dust
referral, checks that dialogue does not mutate native game state, and closes the
workers. It does not start Minecraft, write either project, or certify gameplay.
The ordinary native converter Test remains separate and unchanged.

### Management contract for Terminal

All calls below are JSON `POST /api/craftmaster/manage/<operation>` on the same
existing management service. They require the trusted loopback owner and matching
Origin (not the public Atlas, hosted admin browser, or forwarded request). Error
responses report the actual cause. Terminal should use its host-side bridge rather
than cross-origin browser fetches, and report long operation progress through the
existing logs. No credentials are returned in source listings.

| Operation | Request fields |
|---|---|
| `story-list` | `{}` — source candidates; full freshness and runtime checks on open |
| `story-open` | `story`, `provisional: true` — returns opaque session token and state |
| `story-state` | `session` |
| `story-command` | `session`, `command` — native game text command |
| `story-action` | `session`, `action`, `args` — stable noun/second/direction operands |
| `story-catalog` | `session` — all authored merchandise, workstation, seller, location, price and currency |
| `story-talk` | `session`, `character` (stable Person ID), `message` — returns reply and session state |
| `story-close` | `session` — releases owned worker |
| `library-sources` | `{}` — existing channel and configured server names |
| `library-report` | `kind` (`assets` or `stories`), `destination`, optional `selection` |
| `library-setup` | same fields — download using existing conflict-aware synchronization |
| `library-publish` | same fields — upload using existing conflict-aware synchronization |

Library transfer is per destination and uses canonical library roots. Explicit
`replace: true` additionally requires `confirm: true`; normal transfers preserve
conflicting edits. Existing CLI multi-destination publication, hosting profile
operations, world transfer, conversion, server console, properties and Atlas
endpoints are unchanged. Terminal still owns Services-menu aggregation, source
selection, configuration UI, custom library-root handling and host-side dispatch.

Sessions are isolated owner previews (one logical player per session, separate
conversation per character), limited to eight and reaped on later calls after 30
minutes of inactivity. They are nonpersistent and **not Minecraft-bound**.
Story source/extension and native-model hashes must match the candidate. The
engine remains experimental until complete semantic coverage and acceptance.
The dialogue context is a fresh read-only logical snapshot, not live physical
state or a public character knowledge policy. Character `.rive` extensions are
optional at `Data/Dialogue/<stable-person-id>.rive`; unknown authored values are
not fabricated. The common CraftMaster query macros answer `where can I buy …`,
`who sells …`, `what do you sell`, `where is …`, and `who is …`. All NPCs query the
same authored workstation catalog, not separate copies or actual stock counts.

World currency is optional `Data/world.json` property `currency` with exactly
`name`, `icon` (Data-relative PNG), and `exchange_rate` (units per emerald).
Omission means native Emerald at 1:1. A custom currency is configuration-only
in this phase: the interface does not claim a native item, exchange service or
live balance. Existing emerald prices remain unchanged; a custom currency needs
an explicit `price` for a quoted listing until the conversion policy is completed.
No current world configuration, existing trade or authored character is changed.

Phase 3B still owns live player authentication and persistence, physical event
and action dispatch, knowledge filtering, actual purchases and exchanges,
custom currency packs, per-character dialogue/defaults, website/phone live play,
Java/Bedrock dialogs and full manifestation fidelity. Terminal can wrap the
provisional session and management APIs now without representing them as live
Minecraft gameplay. Companion remains untouched.

## RuntimeSDK ownership

The canonical [RuntimeSDK](RuntimeSDK/README.md) belongs here. Run Server, CraftMaster and Terminal `./Cinter all all` in that order. Native CraftMaster Setup reconciles the local ServerSDK and Bedrock hosting dependency through the existing Server producer without rebuilding accepted RuntimeEnv/CinterEnv. The normal CraftMaster Build produces RuntimeSDK against the staged ServerSDK, packages both, and Stage distributes the verified RuntimeSDK into sibling Builds/Applications/CinterForgeCraftMaster/RuntimeSDK/Stage/RuntimeSDK. For SDK edits on macOS, run `./Cinter build mac` then `./Cinter stage mac`; `./Cinter all mac` and `./Cinter all all` also include these phases. Setup does not build the SDK. No manual SDK commands are required. Terminal consumes the staged owner products, not its own SDK source copy. All Stories share the installed SDK; Code mounts it read-only. The editable Lobby lives only in the configured Projects collection (default `CinterForge/Projects`; alternate absolute root `CINTERFORGE_PROJECTS_ROOT`). Build bundles its authored inputs; first-run seeding never replaces an existing Story. The new Build-time dependency is CraftMaster RuntimeSDK/Lobby seed v1 → configured Projects, with missing or unsafe inputs failing Build. Stage reads sealed outputs only. Terminal Build delegates `./Cinter status resources <target>` to CraftMaster (Build receipt v2, manifest-verified resource bytes) and invokes the owning Build/Stage when its resource closure is stale; missing ServerSDK inputs require the Server owner lifecycle first.

### Native ServerSDK primitives

The generic Java console driver and bounded Java-to-Bedrock command translator are now produced by CinterForgeServer's `ServerSDK`. Build and Stage that owner before CraftMaster Build. The packaged native controller imports those fixed executable modules from its installed `data/ServerSDK` closure. The application still owns world selection, construction, Atlas, authorization and native dialog/transaction integration. The old `data/world_commands.py` import is a compatibility delegate, not a second translator. Full Bedrock script and host migration remains pending.

Bedrock's generic event/chat transport, bounded player-position sampling and native inventory primitive now come from the same ServerSDK Stage. ServerSDK's behavior pack composes them with its display, storage and NPC modules; both Build producers seal the exact same native script inventory. Do not copy Stage JavaScript into the source behavior pack. The private wire format and pack UUIDs remain unchanged.
