# CraftMaster Java server / CinterForge Terminal project

**Replacement Drop 01 — macOS-first.** This replaces the rejected cross-platform Java Server Drop 01 in full. Apply this drop to the baseline preceding that rejected drop. Earlier experimental Terminal Endstone/display drops are not prerequisites for this milestone and are not included. No edits to Terminal or Hope.

## Project sequence and status

| Milestone | Repository and scope | Required acceptance | Status |
|---|---|---|---|
| 1. Mac Java provider | CraftMaster, native macOS only | Setup acquires official pinned Java 26.2 server and Temurin 25.0.5.1+2; native CLI creates and serves Java saves | Mac Setup/Build/Stage and Java hosting passed; latest native log verifies title, Survival and persisted spawn (0,64,0) |
| 2. Mac complete world smoke | CraftMaster, macOS only | Existing native conversion regressions; actual generated 1024 × 1024 standard Overworld, centered spawn and clearing; clean Java hosting/restart; Bedrock conversion and PFF/Atlas | Latest Mac Test passed in 158.5s; generation, construction checks, server restart, 4,096 converted chunks and 1024 × 1024 PFF passed. Java client visual inspection and Bedrock spawn/game-mode parity remain open. |
| 3. Mac smoke publication | CraftMaster, macOS only | Publish exactly the tested Java save, converted .mcworld and PFF Atlas to beta; verify public ZIP and read-only Atlas; retain receipt | Authenticated Output upload and cache purge succeeded; public verification returned HTTP 403. Stable public naming and precise HTTP diagnostics implemented; live retry pending. |
| 4. Cross-platform integration | Terminal, after milestones 1–3 pass | Extend existing Win/Linux managed environments; stage Java runtime and shared server support; Java equivalents to existing Bedrock commands; installed runtime acceptance | Initial Terminal Drop 01 implemented; native cross-platform acceptance pending |
| 5. Bedrock display provider | Shared CraftMaster server support consumed through Terminal | Reconcile prior Endstone 0.11.16, MediaPlayer 2.3.1 and BDS 1.26.65 experiments; real provider compatibility on all hosts | Deferred, not validated |
| 6. Minecraft CinterForge Terminal | Terminal, existing communications behavior pack | Create placeable object, greet on placement, show actual welcome/prompt, build oak wall with one-block trim using the exact converted smoke world, click to align camera and enter 2D mode; restore controls on exit | Deferred |
| 7. Applications and combined smoke | Terminal, consuming CraftMaster's exact smoke artifacts | Existing game catalog, playable text IF, host-controlled graphical games, map update/display, simple map key navigation, Back. One visible view; no card screens; restricted command routing; no unrestricted host shell. Verify all three desktop hosts and actual vanilla Minecraft clients | Deferred |

Product name remains **CinterForge Terminal** on every platform. Java is the canonical creation/editing format. No new renderer, new behavior pack or client modification. PFF remains final output and ZFY remains the working cache. Existing cross-platform conversion/build interfaces are preserved; new Java server execution and mandatory Java smoke are restricted to native macOS. No Windows/Linux Java provisioning, Terminal command changes or native Bedrock provider changes in this drop.

## What this replacement implements

- Setup obtains a pinned, checksum-verified Eclipse Temurin JDK for the actual Mac architecture under `Builds/Toolchains/Java/mac/<architecture>/25.0.5.1+2/`. The official archive pins are from [Temurin's release assets](https://github.com/adoptium/temurin25-binaries/releases/expanded_assets/jdk-25.0.5.1%2B2). This uses the existing data acquisition helper. It does not use Homebrew or install a system-wide JDK. Setup reuses the existing Mojang JAR and report pins. Build verifies the Setup runtime receipt and stages the controller, default command file and shared version-pin module using the existing runtime resource manifest. No upstream Mojang JAR is redistributed in the application ZIP.
- Native `generate` and `serve` delegate to the staged Java server controller. They start the real Mojang Java server, never a custom terrain generator. New commands reject execution on other platforms in this milestone. The local developer runtime is managed in Builds; redistribution/installed-product runtime acquisition is deferred to Terminal integration. Python 3 is provided by the existing lifecycle interpreter during Test.
- Test retains the real atest and incremental gates and adds the Java smoke as a required native macOS gate, not an optional smoke flag. Setup asks for explicit EULA and Privacy Policy acceptance using the existing Bedrock developer flow (type `accept` once); Test requires the saved installation receipt and never accepts automatically. Generation uses a fixed smoke seed (`12345`) for reproducibility; normal CLI generation uses a random seed unless specified. The server generates chunks in bounded batches, requires positive loaded-chunk evidence, saves, shuts down, checks every requested chunk location in region headers and removes only exterior halo regions from this newly generated save. The tested extent is X/Z −512 through +511, 64 × 64 chunks (4,096). This is a pregenerated area, not a permanent world border.
- The authored `data/JavaGenerate.mcfunction` defines a 32-block-radius grass clearing, a two-block-high cobblestone perimeter inset one block (radius 31), 12 floor torches on a 16-block lattice offset eight blocks from spawn, Survival, and zero respawn spread. Vertical coordinates are expanded from the server's original `motion_blocking_no_leaves` surface at X/Z=0, measured before editing. Natural ground is extended up to the platform using per-column `ocean_floor` heights; the top three support layers are dirt and the surface is grass, except dirt foundations beneath opaque perimeter blocks (grass would decay under the wall). Air is cleared above the floor before the wall and torches are placed. If the center of the selected seed is water, the platform is raised above it and supported from the natural floor; the seed and center are unchanged, so it can still be an island. No fixed Y=64 or Y=80. The server uses the full 26.2 spawn command with yaw and pitch. Smoke checks the saved title, exact selected spawn, Survival, zero respawn spread, all perimeter blocks and all torch positions, grass and sampled headroom before shutdown and after restart using the native NBT reader and actual server block checks. The existing conversion and PFF validation run against that exact save; no Nether or End PFF and a 1024 × 1024 Overworld PFF are required. No actual client login is certified by this automated readiness check.
- Publish uses the existing explicit world publication path and existing Cloudflare cache purge. `CinterForge TestGrounds` is approved for **beta only** (not release). It resolves the exact top-level save from the successful Mac Test receipt, not a guessed or newest save. Each successive smoke uses the next free numbered local name, preserving all previous local saves. Publication uses the single approved public name `CinterForge TestGrounds`; the catalog points to the exact numbered save and its unchanged conversion output. Publish rejects a stale binary/resources receipt, changed Java content or changed final output. It packages the existing Java save including portable CraftMaster outputs and separately uploads the existing self-contained PFF-backed read-only Atlas via `Output`. Public package, catalog, HTML and PFF bytes are checked; no reconversion. The existing Candlewood inventory and publication are unchanged.

## Run this milestone on the Mac

Apply the replacement ZIP over the existing sibling workspace. Quit Minecraft, Terminal and running servers. From `cinterforge-craftmaster`:

```sh
./Cinter setup mac
./Cinter build mac
./Cinter stage mac
./Cinter test mac
./Cinter publish world "CinterForge TestGrounds" beta
```

The existing Cloudflare config and cache-purge token must be present for publication. No purge of Builds, no Windows/Linux guest, no Terminal build, no prior display-adapter ZIP. The normal `all mac` command can run the first four phases with the same one-time interactive Setup acceptance. Publication is explicit as with other worlds; ordinary software `publish` remains separate. If Test fails, do not publish or begin Terminal integration. Test and Publish produce their normal lifecycle logs in Builds. Setup can retain existing validated caches. The new native Java Test requirement is deliberate; until Terminal integration, do not run Terminal's full lifecycle as a substitute for this Mac milestone.

On a successful Test the receipt is under the existing Mac acceptance workspace:

`<Java saves>/CinterForge/Acceptance/mac/JavaSmoke.json`

The generated Java save lives directly in `<Java saves>/CinterForge TestGrounds` (or `CinterForge TestGrounds 2`, `CinterForge TestGrounds 3`, etc., if occupied), with its own `CinterForge/` artifacts. The acceptance directory contains test receipts, not the playable smoke save. Existing saves, including Candlewood, are not used for the new smoke. `acceptance.json` records the same successful receipt. After verified beta publication, `PublishedSmoke.json` records the exact Test receipt, archive hash and object keys. The intended map URL is:

`https://cinterforge.ucreg.io/CinterForgeCraftMaster/Worlds/beta/CinterForge%20TestGrounds/Output/CinterForge%20TestGrounds.htm`

This is the stable URL for every numbered smoke save. It is not known to exist until publication succeeds. These receipts are the handoff to Terminal, not substitutes for the future actual Bedrock and client acceptance.

## Native CLI examples (Mac)

After Stage, use the staged executable and data. `--java` selects the managed executable from the Setup receipt. The example uses a separate new save, not the smoke result.

```sh
CLI="../Builds/CinterForgeCraftMaster/Stage/mac/bin/CinterForgeCraftMaster"
DATA="../Builds/CinterForgeCraftMaster/Stage/mac/data"
RUN="../Builds/CinterForgeCraftMaster/Server/Java"
JAVA=$(python3 -c 'import json; print(json.load(open("../Builds/CinterForgeCraftMaster/Setup/mac.json"))["mac_java_runtime"]["java"])')
WORLD="$HOME/Library/Application Support/minecraft/saves/Generated World"
"$CLI" generate --world "$WORLD" --data-dir "$DATA" --server-root "$RUN" --java "$JAVA" --size 1024 --seed 12345
"$CLI" serve --world "$WORLD" --edition java --data-dir "$DATA" --server-root "$RUN" --java "$JAVA"
```

Generation accepts a new absolute save path only, optional `--commands PATH`, `--seed`, `--size` (centered, 1024-aligned multiples), `--memory-mib`; serve accepts `--port` (initial configuration, default TCP 25565), `--memory-mib`, and `--check` for readiness and shutdown. EULA consent is installation-scoped, stored once in `Builds/CinterForgeCraftMaster/Server/Java/eula-acceptance.json`; each server run writes Mojang’s required `eula.txt` only after validating that receipt. Direct CLI invocation with another managed `--server-root` requires separate explicit consent. No environment variable or per-world flag is used. Declining or running noninteractively without a valid receipt stops before server acquisition/launch. No server binaries, config or logs are written into the Java save. Direct CLI execution requires Python 3; explicit `--java` avoids relying on an unrelated system JDK.

## Drop 02 — EULA parity with Bedrock

Mac Setup now displays the official Java EULA, privacy and download links and requires the exact interactive response `accept`, reusing a persistent installation receipt on later runs. Native Test requires that receipt without prompting or downloading. The native server controller creates its required `eula.txt` only after consent. No changes to generation, conversion, mapping, publication, platform scope or Terminal. The milestone statuses above are unchanged: actual Mac acceptance and publication are still pending.

## Drop 03 — macOS JDK extraction compatibility

The first native Setup attempt on the developer Mac successfully recorded EULA consent and downloaded the pinned Temurin archive, but failed because its Python 3.11 interpreter does not accept `TarFile.extractall(filter=...)`. Setup now extracts the checksum-verified archive in a fresh staging directory using the built-in `/usr/bin/tar` (macOS bsdtar with default path protections, no archive ownership or special permissions). A failed extraction does not install a runtime. Existing validated downloads and the EULA receipt are reused. No change to runtime pins, platform scope, lifecycle commands, or the world-generation plan. Resume with `./Cinter all mac`, then publish the tested smoke as before. Native Setup completion and all later native gates remain pending.

## Drop 04 — CinterForge TestGrounds

Reduced the default and smoke generation extent to 1024 × 1024. Every Test allocates a new playable top-level Java save, preserving all previous worlds and incomplete runs. The canonical smoke selector for Publish is now `CinterForge TestGrounds`; the exact tested save name determines the uploaded folder, package and Atlas name. Publish remains beta-only for this smoke family. Generation uses the existing authored default command file, now with a solid two-block-high cobblestone ring inset one block from the grass radius and 12 ground torches on a 16-block grid offset from the spawn. Java is Survival. The existing general Bedrock converter's Creative defaults have not been changed in this drop. Native execution and publication remain pending; no changes to Terminal or other platforms.

## Validation ledger

- 43 existing and extended offline Python tests passed (including explicit consent, decline, noninteractive refusal, receipt reuse, invalid receipt rejection, and refusal before runtime acquisition), including the Mac runtime pin/platform gate, cached archive extraction without Python tar filters, archive traversal rejection, smoke publication rejection on changed data, non-overwriting save naming, and authored clearing/wall/torch command geometry. These fixtures test logic only; they do not certify a Minecraft server.
- C++17 syntax checks of the changed CLI with the Mac compile branch selected and with the non-Mac guard passed on Linux. Python source syntax passed.
- Verified the authored clearing has 3,209 grass columns, 244 two-block-high wall columns and 12 torches. The generation plan covers exactly 4,096 unique chunks.
- **Not performed:** native macOS build, successful native JDK extraction and validation, actual Mojang Java server generation or hosting, real conversion of the generated world, Cloudflare publication, Endstone/MediaPlayer runtime acceptance, client acceptance. Current environment is Linux, has Java 21 and does not have the separate LevelDB checkout or the pinned server JAR. This is a source implementation and a path to real acceptance on Mac, not a completed or published product.

## Publication ordering correction

The Candlewood developer publication log confirms authenticated R2 ZIP upload, SHA-256 verification and cache purge succeeded, but public ZIP GET returned HTTP 403 before the Atlas upload. The existing PFF-backed `Output` upload and its verification/cache purge now precede the downloadable ZIP upload and catalog update. For the smoke world, the existing public HTML/PFF checks also run before ZIP upload. ZIP packaging, catalog integrity gates, channel paths and all lifecycle commands remain unchanged. The offline retry regression now exercises a complete three-dimension web export, confirms Output survives a ZIP HTTP 403, and verifies the retry reuses the unchanged ZIP and web assets. All 43 offline tests passed; live CDN access remains unverified. Mac Java smoke and Terminal milestones remain as recorded above.

## Drop 05 — Java world display name

The developer's Mac run of `./Cinter all mac` passed in 158.6 seconds. Java generation, hosting, native Bedrock conversion and PFF verification passed. The Minecraft Singleplayer screenshot shows the save directory `CinterForge TestGrounds` but internal world title `world`. The controller passed `--world` without setting `level-name` in the generation server properties. This drop sets the latter to the selected save folder name for generation only, including numbered TestGrounds names. It does not rename, replace or delete existing saves. Existing worlds may be renamed in Minecraft's Edit menu, but changing the tested save's metadata invalidates its publication receipt; use a fresh Test for publication of the corrected name. Setup/Build/Stage/Test must restage the updated controller through the normal `./Cinter all mac` lifecycle. Native title verification and beta publication remain pending. No Terminal or Windows/Linux changes; downstream milestones remain deferred.

## Drop 05 — terrain-relative spawn and client corrections (complete replacement of the interrupted title-only change)

The developer log shows the earlier Mac `all` completed generation in 117.6s, hosting and conversion, with 4,096 saved target chunks and a 1024 × 1024 PFF. The subsequent Singleplayer screenshots revealed a title of `world`, spawn on distant terrain, a fixed-Y grass disk and missing cobblestone/torches. The log shows the old grass-only command list and a rejected `setworldspawn 0 64 0 0` with `Incomplete (expected 2 coordinates)`. Its old command-completion barrier and grass-only block checks incorrectly allowed Test to pass. The current source now rejects the syntax error, generates relative to the natural surface at X/Z=0 and fills support to the natural solid terrain. It preserves the 12345 smoke seed and exact center: if the origin is water it will create a raised supported island, not choose a different seed or relocate spawn. Every new save receives its numbered save name as `level-name`; existing saves are not changed.

The generated spawn height is recorded only after successful native NBT verification in the existing managed per-world generation runtime under Builds. The hosting check uses that exact expected height to verify persisted title/spawn/Survival and reruns the positive wall, torch, grass, respawn-radius and headroom checks after restart. Native CLI invokes its own read-only NBT verifier through the existing staged Python controller; no extra runtime dependency or new platform work. The world ZIP/Output publication ordering correction remains intact. The existing Bedrock converter still defaults to Creative and computes its own spawn; these separate conversion issues are not addressed by this Java correction.

Validation for this drop: 46 offline regression tests passed, including expanded clearing geometry at multiple elevations, support-column coverage, title settings, response parsing for dry and wet surface heights, and rejection of the actual spawn syntax error. C++17 syntax checks passed for the macOS CLI branch and native NBT implementation on Linux. The full pinned Java/Mac server, native Mac build/conversion, client inspection of this revised world and beta publication have not been performed here. The earlier native Test is not acceptance of this correction; run `./Cinter all mac` again, inspect the new numbered world, and publish the latest passing TestGrounds smoke before starting the Terminal phase.

## Drop 06 — stable TestGrounds publication

The latest native Mac Test passed (158.5s). The log verifies Java title, Survival, spawn (0,64,0) and post-restart construction checks, and a 4096-chunk Bedrock conversion with a 1024 × 1024 PFF. Publish uploaded the numbered Output and purged the cache, then failed a public HTTP GET with 403. An external web check could retrieve the numbered HTML page; this does not establish why the Python request was denied or prove the PFF/ZIP is publicly readable.

Publish now uses the approved stable public name for Output, its HTML/PFF/PNG/mcworld filenames, the world ZIP prefix and the catalog entry. The source save, original conversion basename and internal map-relative paths are preserved. The package records the actual conversion basename when different from the catalog name, and the shared installer verifies and restores that exact conversion receipt. Terminal must package the updated shared installer on its next build. No old local saves or remote objects are deleted; prior numbered catalog aliases are no longer retained. Existing non-smoke publication names and channels are unchanged. Public HTTP requests identify the CraftMaster application explicitly; HTTP failures report the exact URL, status and Cloudflare ray/mitigation headers if present. All public checksum gates remain mandatory. Cloudflare access rules may still need correction; no credentials or live upload access are available here.

For this publisher-only update, explicit world Publish can reuse the previous staged, tested publisher resource hash, but all other native inputs, runtime resources, staged binary, test receipts, source-save hashes and output hashes must still match. Build/Stage/Test continue requiring current source. Retry `./Cinter publish world "CinterForge TestGrounds" beta` before rebuilding or regenerating. The existing successful smoke receipt remains authoritative.

48 offline tests passed, including stable numbered-save publication and exact conversion installation, simulated public HTTP 403 refusal and retry, and narrowly scoped publisher-only provenance. No live Cloudflare upload or native Mac run was performed for this drop. Bedrock still exports Creative mode and a terrain-derived spawn (latest log: 8,66,8); this requires a separate converter fix and new native conversion acceptance, not a publication-time mutation of the tested artifact. No Terminal files changed.


## Drop 07 — publication receipt recovery

The developer reported HTTP 403 followed by a separate missing `Acceptance/mac/acceptance.json` on retry. Source inspection shows Stage unconditionally removed the aggregate receipt even when its binary and resources were identical. Publish itself did not delete that aggregate; the exact action which removed it on the developer host is not established. Stage now retains valid acceptance when target, version, binary and resource hashes match, and still invalidates it for a changed stage.

World Publish can recover from the earlier deletion using the existing current `JavaSmoke.json` and a matching native per-run `JavaSmoke/<run-id>/JavaSmoke.json`, plus passing `TestResult.json` and `IncrementalResult.json`. The exact staged binary and resources, approved save path, closed save, dimensions, Java file hashes and conversion artifact hashes must still match. No receipt is synthesized, no arbitrary historical save is selected, and no application distribution acceptance is granted by recovery. An existing conflicting aggregate receipt remains a hard failure. A failed publication retry no longer deletes an earlier successful publication receipt.

Retry `./Cinter publish world "CinterForge TestGrounds" beta` without Setup/Build/Stage/Test or regeneration. The existing stable destination and Output-first order remain unchanged. Public Atlas, package and catalog GET verification remains mandatory. The catalog GET now also logs the URL and Cloudflare response diagnostics on HTTP errors. External HTTP checks were unavailable from this environment (DNS failure and web fetch inaccessible); the CDN 403 root cause remains unknown and requires a live retry and, if necessary, inspection of the relevant Cloudflare Security Event by Ray ID. No remote permissions were changed.

48 offline regression tests passed, including receipt recovery and rejection for changed binaries, altered Java saves and converted artifacts, rejection without matching native evidence, rejection of conflicting aggregate receipt, and Stage preservation/invalidation. No native Mac retest or live publication performed. Bedrock spawn/Survival and Terminal milestones remain as recorded above.

## Terminal TestGrounds native installation repair

The public catalog name stays `CinterForge TestGrounds`, while the catalog
folder and packaged conversion may retain the original numbered save name.
The shared beta installer now permits exact-match adoption of the original
publisher save at that catalog path: verify the downloaded package, compare
its complete Java file inventory and all packaged CraftMaster artifact hashes
to the existing local save, then install only the verified publication
manifest and install receipt. A differing local save is refused and never
overwritten. Ordinary world installation behavior is unchanged. Terminal's
world-only `./Cinter setup testgrounds` uses this same installer; the special
`bedrock testgrounds` command uses the native conversion export name and
prepares the normal managed server save. No additional conversion or
publication is required. Native Mac server acceptance remains pending.

## Routine acceptance cost — Nov 26, 2026

Supersedes earlier automatic-generation instructions. Routine native Test retains atest and incremental conversion acceptance; it no longer generates the full 4096-chunk TestGrounds world. Explicit `./Cinter test mac "CinterForge TestGrounds"` runs the original complete generation/hosting/conversion path and records the exact acceptance proof required by world publication. Existing worlds are untouched. No new lifecycle commands or files. Terminal's separate real Java hosting smoke continues to use the published fixture, without generation. Native macOS acceptance of this change remains pending.

## Drop 78 — Village Bounds and Java object artwork (2026-11-27)

Preserve Drop 77 Terminal and native hosting. CraftMaster has the previously implemented coordinate editor plus edge/corner dragging and tiny independent content overlay controls. Inclusive X/Z village footprint spans every Y; empty storage locations are exported. Existing block entity index only; no invented Terminal/Card/Binder/Graphic Novel/Collection/Magazine Rack locations. Bell identity remapping and native visual acceptance remain outstanding. Browser automation was blocked by administrator policy in this environment; 26 existing world-artifact fixture tests and extracted scope checks passed before the artwork integration.

User directed Java-first authoring and requested a complete CraftMaster repository delivery with artwork. `data/java_object_resources/` owns the Java resource pack, individual artwork, models and textures. Use the exact eight existing Bedrock Terminal icons, with derived wall faces for their established dimensions. Graphic Novel is a written book, Card paper, Binder a visually recognizable card album using Bundle mechanics, Collection a stackable box of binders using Shulker Box mechanics, Magazine Rack a stackable six-slot Chiseled Bookshelf representation. The Java pack is visual only; no functional data pack or identity-aware conversion is implemented. The existing Bedrock Essentials packs now include inert Graphic Novel/Card/Binder items and empty Collection/Magazine Rack blocks with matching textures. The existing installer validates and copies these files. No change to ordinary item/block mappings; never replace a populated native container with an empty custom placeholder. Coordinated version bumps preserve UUIDs; older verified standalone candidates remain compatible, and need a refreshed Server deployment to gain the new definitions. See the resource pack README for exact paths, IDs and limitations.

Next: native Java resource loading and data-pack mechanics, exact metadata and location indexing, then lossless conversion and enhanced runtime behavior. No purge, new lifecycle command, Server source modification, or user-world change.


## CraftU live construction and Mosaicary Setup — 2026-11-30

CraftMaster owns the local schematic conversion and native placement stream. The optional `Builds/Assets/Mosaicary/Models` directory is an explicit authored Setup input; the Server-owned `Builds/InteractiveFiction/Projects/STORY-CraftMaster-University/Data/Campus.json` requests additional scale variants and verifies source hashes. Setup (including `setup data`) converts Sponge v3 inputs to original-DataVersion Java structure NBT in the generated `Builds/Assets/Mosaicary/Structures` mirror and installs no world terrain. Hash-verified unchanged variants are reused. The index and ZIP pack contain only current model variants; no dependency download, new lifecycle command, source-repository cache or CinterForge Server changes. TestGrounds startup installs the prepared pack, preserving unrelated datapacks, but does not build or reset the fixture. `cinter:construct_testgrounds` and `cinter:construct_craftu x y z` are explicit console commands. CraftU uses the exact cached template sections, bounded loaded windows, native placement success checks, and existing progress/sounds/cancellation. Source block/entity payloads are retained as typed NBT, with original coordinates and UUID removed; actual DataFixer/native gameplay and scaling of multiblock functional objects require acceptance. The non-air overlay preserves the preceding terrain behavior. The 144 current models and 10 additional scale variants generate 556 templates; the sample campus plan at (256,64,0) uses 105 template placements versus 46,816 old building fills, with 20,212 total commands versus 66,923. Existing TestGrounds fixture and Candlewood remain untouched. Merchandise/trades and live Java/Bedrock acceptance remain open.


## CraftMaster-only construction optimization — 2026-11-30

The earlier proposed Server/Terminal migration is not accepted. Keep the original Server-compatible Bedrock Essentials 1.0.34 and the original fixture-pack payload; no Server or Terminal changes are required by this drop. The CraftMaster Java console construction commands remain independent of world name and no special TestGrounds UI or automatic startup construction is used. Setup prepares 30 sparse native lantern utility templates (25 ceiling-grid sizes and five lamp-row lengths), in addition to the 556 model templates. Large bounded fills replace repeated excavation: one logical excavation and surface clear partitioned by loaded chunk windows and a 1,048,576 block cap; temporary `max_block_modifications` is read, verified and restored while the live server remains available. The 0,64,0 plan emits 1,749 construction commands, excluding console barriers and chunk management, with 21 structures and 30 faculty/workstation pairs. The generated plan uses 961 template placements (105 building placements and 856 lighting placements). Original Minecraft world content outside the chosen site and global spawn/game mode are not intentionally changed. Offline checks are not native server or merchandise acceptance. Full CraftMaster source snapshot supplied at user request.

## CraftU surface-only construction — 2026-11-30

User removed the common campus basement. The live Java construction generator now builds the surface campus, retains the authored model foundations, uses a three-water-block-deep contained moat, and omits the common underground excavation, floors, windows, ceiling lanterns and dormitory access ladders. The authored IF project and directory are not rewritten by this Minecraft construction change. Setup retains the five outdoor hanging-lantern row utilities and removes retired ceiling-grid utilities from the generated pack and managed cache. The 0,64,0 plan emits 435 construction commands: 32 foundation, 146 surface and moat containment, 16 water, 105 buildings, 46 outdoor lighting, 60 workstations, 30 faculty. Chunk loading and barriers are additional. All 21 structures and 30 faculty/workstation pairs remain planned; 47 reference-data tests pass. Native Java gameplay and full merchandise/trade acceptance are still pending. CraftMaster-only full source drop; Server and Terminal are untouched by this revision.

## CraftU faculty merchandise and furnishing construction — 2026-11-30

The current Story project in `Builds/InteractiveFiction/Projects/STORY-CraftMaster-University` is the authority for sellers, prices, entity IDs, and equipment chest contents. The CraftMaster construction generator now compiles 511 of 519 merchandise records into 30 native Java villager offer lists; eight Whiteboards remain deferred. Existing stand-in and Essentials give definitions supply the actual native base item, model and custom data. Inventory-only placeholders preserve product identity without claiming Education behavior or linked CinterForge payloads. Native candidate mappings are retained (four ambiguous mappings still require acceptance). One item per purchase is used because the authoring data has no per-purchase quantity. The stream verifies each faculty offer count, uses bounded batches for large lists, and places actual authored equipment/chests/demonstrations plus selected department furnishings, not every merchandise variant. Three authored Dean reserves contain 1,728 emeralds each; the generator finds a clear supported cell on the actual schematic floor. Greek Architecture remains unchanged. All construction is still explicit; no Server or Terminal source changes. Native Java and Bedrock gameplay remain unverified.

## CraftU deployed construction closure — 2026-11-30

Build now includes only the current Server-authored Campus/World records, referenced Inform source and entity records, the campus's referenced Mosaicary schematic/metadata pairs, and the Setup-verified structure index and native datapack under `data/craftu_construction`. These are generated Build resources with the existing per-file receipt and Stage manifest, not new authored copies. Named Linux Publish requires a verified self-contained closure even if local authoring inputs cannot be resolved; when present, current authoring inputs must match the staged bytes. The VPS verifies the complete extracted closure before replacing the active release, then again before activating the new service. Java logs the actual prepared pack source. The staged Java controller uses these inputs and installs the same prepared pack on startup; it does not require an authoring workspace on the VPS. Local source-based fallback remains for legacy stages without the closure. Unrelated converter-only builds without authored inputs remain supported. No new commands, no world push, no automatic construction.

## Project-owned University content — 2026-11-30

The uploaded University project is authoritative for all four migrated folders: `Data/java_object_datapack`, `Data/java_object_resources`, `Data/bedrock_craftu_resources`, `Data/craftu`. Setup validates them there; Build seals them into its ordinary runtime resource inventory and Stage preserves the installed names. The separate content publisher reads the same source, prepares Mosaicary structures, seals the full revision, and exports the portable site. No duplicate authored copy in CraftMaster. Native application inputs remain independently hashed; content changes are checked against resource receipts, and local Java hosting can use a matching independently activated revision. Normal application Stage/Test/Publish still require the complete exact Build. Native and live InterServer acceptance remain outstanding.


## Lightweight application lifecycle — current

Routine Test runs only the staged native conversion/incremental fixture. The older live-source fingerprint gates, guest replays, recursive Build/Stage audits and optional user-save enumeration have been removed. Setup owns dependencies; Build copies and hashes the actual runtime resources once; Stage assembles the application. Publish uses only the declared Stage members and verifies the package itself; unrelated authoring edits or Finder metadata are not publication inputs. Explicit TestGrounds and selected-world testing remain available. Receiver-side archive and content integrity checks remain intact. This supersedes the older source-provenance gates described above.


## Built-in Lobby and Story resource ownership (2026-12-03)

The sole authored Lobby project is `Builds/InteractiveFiction/Projects/STORY-Lets-All-Go-to-the-Lobby`. CraftMaster Build consumes its Data and authored Source, bundling them under the product’s `data/Projects/` resource directory. There is no second authored project inside the CraftMaster repository. Stage copies the already-built resource closure using the existing Build receipt, without reading the canonical project. Terminal consumes the platform's packaged CraftMaster Stage and seeds only a missing Lobby into the user's chosen Projects folder, regardless of other projects, preserving existing edits and the separate Assets library. There is no Terminal-owned CraftU starter archive.

Lobby is the server welcome Story and one-of-each-object acceptance fixture. Other Stories may depend on the base resources, never on each other. CraftMaster University remains the comprehensive native Java/Bedrock binding development project; Candlewood is a Minecraft-world narrative; Dracula is the full literary game. During migration the existing University pack and construction closure remain an optional compatibility overlay when that project is installed. Without University, Build can inventory the built-in Java Essentials and skip the University site/structure closure. The explicit University content publisher continues to require its own authored project. Removal of the remaining compatibility overlay and live Story-world selection/installation are separate work.

The bundled source intentionally omits stale generated Inform candidates and Play/Site output. The editable Lobby must be built by the existing Server compiler. This resource ownership change alone is not live Minecraft acceptance. Map rendering, bound-world construction, persistent physical transactions/scoreboard/collection and Java-to-Bedrock parity remain required.

## Standalone bound Story construction

CraftMaster Build packages the canonical Lobby authored project from the shared
`Builds/InteractiveFiction/Projects` directory. Stage installs that Build output.
Terminal does not participate in this lifecycle. With the desired Java save closed:

```sh
./Cinter story attach STORY-Lets-All-Go-to-the-Lobby "CinterForge Lobby"
./Cinter start java "CinterForge Lobby"
```

Join the running server as an operator and execute the native Java function:

```mcfunction
/function cinter:construct {story:"lobby",x:0,y:64,z:0}
/function cinter:construct {story:"lobby",x:"~",y:"~",z:"~-10"}
```

Use either absolute integer coordinates or quoted native relative coordinates. The second example positions the Lobby ten blocks north of the caller. The datapack resolves the coordinates in the caller's Java command context, and passes only integer block coordinates to CraftMaster. Attachment does not construct the Lobby. Start with an empty flat Java world.

The Story argument must match the bound identity or its alias. The XYZ origin
translates the authored geometry; there is deliberately no whole-Story rotation.
The start location anchor and facing set the world spawn. Stop Java before
converting the closed save with `./Cinter convert "CinterForge Lobby"`. Native
Java construction and converted Bedrock gameplay require real client acceptance.

## Installed Story attachment command

Build includes the existing `lifecycle/story_sessions.py` alongside
`minecraft_data.py` and `world_artifacts.py` in the runtime resource closure.
The packaged command `python -B data/minecraft_data.py story attach <project>
<Java-save>` verifies the Stage resource hashes and delegates to the same
`attach_story_item_packs` used by `./Cinter story attach`. Terminal passes an
explicit selected editable Story; the standalone Lobby attachment continues
to use the bundled Lobby snapshot. No duplicated pack builder or repository
Projects directory. Native save lock and identity checks remain in the owner.
