# CraftMaster University — Authoring guide

**Developer edition · December 1, 2026**

The University is a Minecraft Java campus built from an Inform interactive-fiction project, Mosaicary Minecraft schematics, and CinterForge gameplay content. You can change the physical campus, professors, items, and Minecraft functions without rebuilding the native converter for ordinary content edits. This guide describes the new content-only publication workflow, which requires the updated CraftMaster application to be installed once first.

## 1. Where everything lives

On the authoring Mac, the repositories are siblings under `~/Source`. `Builds` is their shared working output and asset area. Keep the editable University project backed up/versioned; do not treat the copy installed on the VPS as the source.

```text
~/Source/
  cinterforge-craftmaster/                  # Minecraft controller and application data
    Cinter
    data/
      craftu_construct.py                   # Construction engine (application code)
      java_server.py                        # Live Java controller (application code)
    docs/CraftUAuthoringGuide.md
  CinterForgeServer/                         # Inform authoring and compiler pipeline
  Builds/
    InteractiveFiction/Projects/STORY-CraftMaster-University/
      Source/CraftMaster University.inform/Source/story.ni
      Data/
        people.json                          # People, roles, biographies, relationships
        places.json                          # Place identities and logical connections
        things.json                          # Merchandise, items, ownership, contents
        layout.json                          # All authored physical placement and construction
        world.json                           # World configuration and source provenance
        walkthrough.json                     # Ordered walkthrough instructions
        map.json                             # Generated logical map (read only)
        java_object_datapack/                # Authored Java functions and gameplay
          data/cinter/function/              # Public commands; campus/ holds construction scripts
          data/cinterforge/function/         # Internal functions
        java_object_resources/               # Java artwork and item models
        bedrock_craftu_resources/            # Bedrock resource content
        craftu/                              # University site and item artwork registry
          item-artwork.json
      Story/                                 # Compiled story and derived world outputs
    Assets/
      Schematics/                            # Independent Sponge v2/v3 schematics
        Observatory.schem
      Mosaicary/Models/<model name>/
        Asset.schem                          # Native Minecraft schematic
        Metadata.json                        # Identity, provenance and source metadata
      Mosaicary/Structures/                  # Generated templates and Index.json
      Mosaicary/MosaicaryStructures.zip       # Generated native structure datapack
      CraftUContent/Content.zip               # Verified content release
      craftu/index.html                      # Portable University website (after Stage or Build content)
```

`CINTER_WORLD_PROJECT` selects the complete project directory. If exactly one project in the fixed `Builds/InteractiveFiction/Projects/` directory contains `Data/layout.json`, it is selected automatically. With multiple candidates, explicitly configure the project. `CINTER_CRAFTU_PROJECT` remains an environment-variable alias. `CINTER_CRAFTU_MODELS` can point at a different Mosaicary root containing `Models/`. Neither is needed with the normal paths above. All four authored content folders must be inside the project Data directory, not copied back into CraftMaster. Use the default shared Builds paths for macOS-managed Linux/Windows compiler guests; host-only absolute overrides are not automatically mapped into those guests. Build materializes verified runtime copies with the existing relative paths. Do not manually edit the generated structure cache or the installed release. For a coherent application snapshot, finish authoring edits before Build. Test and Publish operate on the completed Stage; they do not rehash or audit the authoring tree. The complete current repository already supports this layout.

## 2. The quick editing loop

Open the selected world in the managed Atlas, enter **Edit**, and select **World design**. On the first edit, associate the world with the exact construction origin. No terrain is changed by binding or saving the design. The editor uses the existing search and layer controls; select Structures, Terrain regions, Physical placements, Authored people, Authored places, Authored things, Layout settings, World settings, or Walkthrough. Use the inspector or drag the selected physical footprint and then save. A design save updates only the owning JSON file; the content build and apply steps are explicit. A project must be writable on the host serving Atlas; an immutable published content revision is not a writable project.

For existing live native signs, direct-slot books, chest stacks, or indexed villagers, choose **Edit live** in the corresponding search results. Start the selected Java world first. All live changes use guarded Java commands executed by Minecraft, never direct save-file writes. Front and back sign text, color/glow, native book title/author/pages, chest item/count and villager rename/move are supported by the new source paths. Old POI indexes may require a map refresh. A nested book is not editable through this initial command implementation. Unsupported operations fail explicitly.


From `~/Source/cinterforge-craftmaster`, after the one-time application upgrade:

```bash
./Cinter build content
./Cinter publish content interserver
```

The first command is optional when publishing: Publish builds and validates the content again. Build content runs the existing schematic converter, reuses cached unchanged templates, packages the project records and all four project-owned content folders, verifies archive hashes and generates a complete construction plan without touching a world. Publish transfers the small content ZIP over the existing configured SSH connection. It does not build C++, stage Linux, upload a world or stop Java. The ZIP is also in the normal `Builds/Assets` publication tree; the direct InterServer command itself uses SSH, not a Cloudflare download.

In the running **InterServer CraftMaster Java console**, select/host `CinterForge University`, then:

```text
cinter:reload_content
```

This installs/reloads the new Java datapacks without clearing terrain. For a layout, professor, furniture or merchandise change, explicitly reconstruct at the existing campus origin:

```text
cinter:construct_craftu 0 64 0
```

Alternatively, as an operator **inside Minecraft chat**:

```mcfunction
/function cinter:construct_craftu {x:0,y:64,z:0}
```

Do not enter Minecraft commands into the macOS shell. The console command syntax is not the same as Minecraft chat. `cinter:cancel` in the console (or `/function cinter:cancel` in chat) cancels an active construction between batches; it does not undo already placed blocks.

**Back up the world first.** A construction request clears/rebuilds the whole 424 × 424 site, including player changes and nonplayer entities within the construction area. Move everyone outside it and ensure the selected world and origin are correct. Publish and reload by themselves do not reconstruct the campus. No automatic rebuilding occurs on startup. Building-by-building incremental reconstruction is not yet implemented.

Watch for `Content plan verified`, `CraftU content activated`, and `Live CraftU content verified` (or the already-loaded revision), followed by construction progress. If the bundle changes Java resource-pack textures or models, stop and restart Java once to advertise the new pack to clients before applying it. Never bypass a failed validation.

For a local test against a current compatible native Stage use `./Cinter publish content local` instead of `interserver`, then the same Java console commands. Keep a disposable local University world for experimentation.

### Content Setup and Publish from CinterForge Terminal

After installing the compatible CraftMaster application and Terminal update, use the same commands in the Terminal prompt or, in the CraftMaster repository, replace the leading `craftmaster` with `./Cinter`:

| Command | Purpose |
| --- | --- |
| `craftmaster publish content local` | Build/validate the authored project, write the local distribution and activate it in the authoring host's CraftMaster state. |
| `craftmaster publish content interserver` | Build and transfer the content to the configured InterServer over its existing authenticated SSH connection; activate it there. |
| `craftmaster publish content beta` | Publish the content revision and complete InteractiveFiction Projects tree to the public beta channel. |
| `craftmaster publish content release` | Publish the content revision and complete InteractiveFiction Projects tree to the public release channel. |
| `craftmaster setup content local` | Verify and activate the existing local distribution; no build. |
| `craftmaster setup content interserver` | Download the explicitly published InterServer revision over HTTPS using the existing administrator password; verify and activate locally. |
| `craftmaster setup content beta` | Download and activate beta content; restore the complete published Projects tree. No R2 credentials. |
| `craftmaster setup content release` | Download and activate release content; restore the complete published Projects tree. No R2 credentials. |

Publish requires the authoring project, assets and the selected CraftMaster checkout beside the DevTools Builds directory. Setup needs only a compatible installed runtime. The local distribution consists of `Builds/Assets/CraftUContent/Content.zip` and `catalog.json`; both files are required. An installed Terminal reads these from its writable state `Assets/CraftUContent/` or the explicitly selected Assets library, and installs into its own writable application state rather than modifying the authoring library or the installed binary. The shell lifecycle uses the native Stage and its normal Builds state. InterServer Setup uses the configured deployment's public HTTPS host from the existing config; on a consumer without the deployment config, set `CINTER_CRAFTMASTER_INTERSERVER_URL` to the HTTPS origin. Its administrator password is prompted without echo, never included in the command or log. Public beta/release require no password on the consumer; only publish content cleared for public redistribution.

Public content publication also publishes the individual files of `Builds/InteractiveFiction/Projects/` into the `cinterforge` bucket at `InteractiveFiction/beta/Projects/` (beta) or `InteractiveFiction/Projects/` (release). The adjacent `Projects.json` lists file checksums and sizes for explicit Setup. Browser entry point: `https://cinterforge.ucreg.io/InteractiveFiction/beta/Projects/STORY-CraftMaster-University/Data/craftu/index.html`. Publish transfers new or changed objects, captures one stable file at a time, and records the checksum of the bytes actually uploaded. Local changes after capture are picked up on the next publication; unstable files are reported as deferred. This is not a whole-project atomic snapshot. Setup restores changed or missing published files, replacing changed published paths but preserving unrelated local-only files. Local and InterServer content commands do not contact this public project distribution. Only publish projects cleared for public redistribution.

Explicit Setup and Publish verify content checksums. The content manifest does not bind content to a particular application hash; Java launch does not audit Stage, JDK, JAR, content inventories or content/engine compatibility. Content may be modified after installation. A real launch error is reported by Minecraft; content-pack preparation errors are logged without blocking Java launch. Existing EULA and concurrent-world access protection remain. Integrity checks belong to the explicit lifecycle, not normal Java startup. It does not install a native application, download schematics separately, compile Inform, stop game servers or modify a Minecraft world. After setup use the Java console reload/reconstruct process above (restart Java first if the client resource pack changed). InterServer retrieval and public CDN publication need live acceptance; the source/installer tests are offline.


## 3. Changing the physical campus

Use Atlas Edit → World design → Structures or Terrain regions. The fixed `Data/layout.json` is the physical authoring authority. `Data/map.json` is generated logical topology. All physical coordinates are offsets from the construction origin: X east, Y up, Z south. At origin `(0,64,0)`, the ground grade is Y=64. The current project uses `overall_xz` `[-212,-212,211,211]` and `land_xz` `[-204,-204,203,203]`. Adjust the explicit construction regions and outdoor fixture positions if resizing the site.

Each schematic placement is a compact, stable record:

```json
{"anchor": [150, 0, 150], "id": "observatory", "path": "Assets/Schematics/Observatory.schem"}
```

This is an example, not a current University placement. The fixed path is relative to Builds; schematic dimensions, bounds and hashes are derived from the asset, not authored. The editor changes existing placements; new-object creation is deferred. A missing asset can display only the anchor until its actual geometry becomes available. Optional placement fields include `rotation` (0, 90, 180, 270), `scale_xyz`, `source_grade_y`, `location_id`, `roof_color`, `lighting`, `dorm_beds`, and `roof_lighting`. The existing construction engine validates exact placement, collisions, floor heights and furniture at content Build. Generated `ResolvedLayout.json` is a runtime manifest, not a second authoring source.

Run `./Cinter publish content local` or `./Cinter publish content interserver` after the one-time compatible application upgrade. Unchanged schematics reuse verified templates; changed bytes automatically regenerate the affected variants. Then reconstruct the campus as described above. No application rebuild is needed for subsequent schematic edits.

### Construction entry point and manual controls

`construct_craftu.mcfunction` is the existing public Minecraft entry point. It queues the request; the application streams the ordered plan defined by `layout.json` at the requested origin. The entire physical authoring definition belongs to the University, not Inform. Inform Build and CraftMaster content publishing never write `layout.json`.

`construction.steps` is the ordered construction program. The default University now specifies its terrain entirely in project data, not in Python. The names of the regions are chosen by the author, not predefined engine stages:

```json
["cleanup", {"region":"moat_floor"}, {"region":"foundation"}, {"region":"clear"},
 {"region":"grade"}, {"region":"walls"}, {"region":"moat"}, {"region":"paths"},
 {"region":"water"}, "buildings", "furnishings", "labels", "workstations", "faculty", "final_cleanup"]
```

The remaining string entries call the existing engine operations. `workstations` must precede `faculty`. `cleanup` removes non-player entities in the rebuild area; `final_cleanup` removes hostile mobs and dropped items. Terrain is always described by named region records; the old hardcoded terrain stages are no longer accepted.

**No wall or moat:** delete the four `{"region":"moat_floor"}`, `{"region":"walls"}`, `{"region":"moat"}` and `{"region":"water"}` references from `steps`. Keep grading, foundation and roads. This affects future construction; it does not automatically erase walls or fill a moat already built. Add an explicit repair region or script if needed. If you want roads or grading to cover the former moat footprint too, edit those regions. A smaller construction program can omit any other operation, including cleanup, for targeted updates.

**New construction geometry:** add any named region to `construction.regions`, then reference it at the desired point in `steps`. A region is an ordered list of inclusive block cuboids, for example:

```json
"plaza": [
  {"from": [20, 0, 20], "to": [30, 0, 30], "block": "minecraft:polished_andesite"}
]
```

Insert `{"region":"plaza"}` in `steps` to build it. The same primitive handles walls, foundation, clearing, excavating, water, paths, platforms, one-block decorations and other authored cuboids. Use `minecraft:air` to remove blocks. X, Y and Z are offsets from the construction origin; `"world_top"` and `"world_bottom"` can replace a Y offset for the fixed Java height limits. Bounds are validated and large fills automatically split into loaded windows. The region name is reported in construction progress. Region data is never rewritten by Inform or the content builder. For arbitrary Minecraft logic, use the existing `.mcfunction` steps below. Neither new region names nor new scripts require application code changes.

| Campus setting | Controls |
| --- | --- |
| `overall_xz`, `land_xz` | Campus perimeter and building land; no required moat margin. |
| `construction.regions` | Author-defined block cuboids, materials and heights; referenced in `steps`. |
| `construction.outdoor_lighting`, `building_lighting`, `dorm_beds` | Enable/disable the built-in lantern grid, building light overlays and Soviet high-rise bed template. |
| `construction.bell_xyz`, `camera_xyz`, `sign_xyz` | Exact campus-relative positions of the existing outdoor bell, camera and welcome sign. |
| `construction.map_labels` | Generate named building signs and campus boundary marker (default true). |
| Placement `atlas_name`, `atlas_sign_xyz` | Optional map label (false disables it) and exact campus-relative sign position next to the building. |
| `construction.department_furnishings` | Map of logical room IDs to lists of native Minecraft furnishing block names (without `minecraft:`). |
| `construction.faculty`, `construction.fixtures` | Exact physical placement overrides by stable character/fixture ID. |

For example, a manual faculty override (edit the coordinates to clear adjacent cells in the selected building):

```json
"faculty": {
  "alan-turing": { "position_xyz": [-137, 1, 102], "facing": "east" }
},
"fixtures": {
  "chemistry-building-equipment-chest": { "position_xyz": [-140, 1, -113], "facing": "east" }
}
```

These are fields inside `construction`. Coordinates use Minecraft X/Y/Z relative to the construction origin, not Inform X/Y/Z. Faculty `position_xyz` is the NPC feet; the adjacent lectern faces the NPC. Fixture `facing` points toward the interaction cell. Optional `placement_id` selects a different physical building without changing the logical Inform location. Exact overrides take precedence over automatic floor selection and are rejected if obstructed or outside the building. The engine does not silently move an explicitly overridden position. For custom script-built rooms, keep automatic furnishing/faculty stages disabled if their cells cannot be validated from the schematics.

### Atlas labels and villagers

The `labels` stage creates a readable sign beside each physical building. Its back text identifies the place and exact world-coordinate bounds; the entrance sign marks the campus boundary. Atlas uses these markers as named places instead of inferring overlapping bell-centered villages within the campus. Normal villages outside the campus retain the existing detection algorithm. The right-hand Villagers tab lists saved NPC names, professions and locations separately from players; select a villager to locate it on the map. Unnamed NPCs use a generic label. Player names and skins use existing saved profile data when available.

To label an already constructed campus without clearing terrain, temporarily set `construction.steps` to `["labels"]`, publish content and run the construction command at the same origin. Save the Java world and update its Atlas using the existing map update workflow. Restore the normal stage list before the next full construction. The stage uses the current layout; do not run it against a different physical campus. The new Atlas index requires a compatible native converter deployment once; older cached POI records are refreshed on update. Live map and in-game acceptance remain outstanding.

### Project-owned Minecraft scripts

Add a native Minecraft function to:

```text
Data/java_object_datapack/data/cinter/function/campus/garden_bench.mcfunction
```

An optional `garden_bench` example ships with the project. To run it, add the following object to `construction.steps`, for example immediately after `"furnishings"`:

```json
{
  "function": "cinter:campus/garden_bench",
  "at_xyz": [20, 1, 20],
  "bounds_xz": [20, 20, 21, 20]
}
```

The example is not active in the default campus. Choose a clear location. The script runs in the Java Overworld at the exact campus-relative origin specified by `at_xyz`; relative `~` commands therefore move with the campus. `bounds_xz` declares the inclusive campus-relative horizontal area the script accesses, aligned to loaded chunks by the controller. Each script window is limited to 256 chunks; split larger jobs into separate script steps. Keep all operations in the declared window and world height. The bounds are a chunk-loading contract, not a sandbox for trusted operator-authored Minecraft functions. End a script with `return 1` on verified success and `return fail` otherwise (the sample checks its placed blocks). A missing function or failed result stops construction; cancellation is checked between stages/batches, not inside a running native function. No Python, shell, new application file or host-side script is needed. Publish and reconstruct with the existing commands; there is no separate script publication step.

Custom scripts can define landscaping, additional paths, decorations, walls, lighting, furniture, blocks and native commands. They are not included in the constructor's schematic collision/automatic furniture model. Use them at the right stage and test in a disposable world. The built-in campus-specific furnishing recipes remain available; they are not a free-form universal entity importer. Java-native execution and rotated-template visual acceptance remain to be tested live.

## 4. Editing the story, professors, rooms and merchandise

The authored narrative is `Source/CraftMaster University.inform/Source/story.ni` inside the project. Open it in the CinterForge Code/Inform editor or an ordinary text editor. It describes locations and connections, people, biographies, object relationships, prices, interaction rules and the interactive-fiction goal. Source changes need the existing Inform Build and Play workflow. This produces the playable story and its SVG/glTF outputs independently of Minecraft.

The data consumed by Minecraft is separate from the compiled Z-machine story:

- `Data/people.json`: people, names, biographies, roles, place and workstation associations, merchandise links.
- `Data/places.json`: place identity, descriptions and connections.
- `Data/things.json`: seller, price, quantity, item identity, holder and contents. Unsupported sale entries are explicitly marked `deferred`.
- `Data/layout.json`: physical XYZ/rotation, placement hints, named regions, fixture and faculty overrides, construction program and furnishings.
- `Data/world.json`: configuration, start location and source provenance, without a duplicate entity inventory.
- `Data/walkthrough.json`: ordered gameplay instructions.
- `Data/map.json`: generated Inform map, preserved separately from authored placement.
- `Data/craftu/item-artwork.json`: item artwork, native representation and Java give-function references.

Use Atlas to edit the existing records. The saved JSON is intentionally readable and versionable, but manual editing is not the normal workflow. The compiler's logical graph and authored Minecraft records are not automatically synchronized. Use Inform Build/Play for narrative changes; validate any corresponding Minecraft design changes in Atlas. Adding/removing authored records through the UI is deferred. Stable IDs and existing links must be preserved. Use `./Cinter build content` to validate the current complete design, assets and construction before publishing.

## 5. Editing Minecraft functions and objects

In the University project, edit the authored pack files under `Data/java_object_datapack/data/`. Public functions are under `cinter/function/`, internal implementation under `cinterforge/function/`. Minecraft commands inside `.mcfunction` files omit the leading slash. Keep public function names and the controller's storage protocol intact. For an ordinary function edit, publish content and run `cinter:reload_content`; a full reconstruction is unnecessary unless the change affects objects already placed in the campus.

Models, textures and item definitions live under `Data/java_object_resources/assets/cinterforge/`. Use the existing `Data/craftu/item-artwork.json` registry to link artwork to current item IDs. Publish content for these changes too, but restart Java to deliver the new client resource pack. Existing player inventory or already placed objects may need explicit replacement; publishing does not automatically migrate them.

The portable University directory is `Builds/Assets/craftu/index.html` after Stage or Build content. The content ZIP contains the complete authored website, both Java packs and the Bedrock resource pack (including derived icons). The existing Assets publication workflow publishes the portable website. Java datapacks can reload live; changes to client models/textures require a Java restart. Bedrock resource activation and Java-to-Bedrock gameplay parity remain separate work.

## 6. Which operation do I need?

| Change | Action |
| --- | --- |
| Move/swap a native building or edit a supported placement | Edit in Atlas; save design; publish content; explicitly reconstruct. |
| Edit an existing price, professor or fixture record | Edit matching records; publish content; reconstruct. Keep story source synchronized. |
| Change an authored Minecraft function | Publish content; reload Java datapacks. |
| Add/change model geometry or inventory texture | Update source asset/registry; publish content; restart Java if the resource pack changed. |
| Edit story | Inform Build/Play; manually reconcile any Minecraft data changes, then publish content if needed. |
| Change construction stages, scripts, rotation, elevation or physical overrides | Edit the existing layout in Atlas and/or project `.mcfunction` files; publish content and reconstruct. |
| Add/remove supported characters, rooms or items | New-object authoring is deferred; maintain the fixed schema and references during developer migration. |
| Change the entire saved world or preserve arbitrary manual builds | Normal world Save/Push/Pull, not content publishing. |
| Update converter/controller/management code | Normal Setup, Build, Stage, application Publish. |

## 7. Command compatibility and acceptance

Java world representation and Java command syntax are the canonical authoring contract. Java commands run natively; the existing Bedrock management console has an explicit Java compatibility selection and a native Bedrock selection. `data/WorldCommands.json` is trusted engine-owned command metadata. `data/world_commands.py` translates the initial conservative common subset (`list`, time, weather, simple named-player teleport and `say`); all other Java syntax is rejected for Bedrock instead of being guessed. Missing Java functionality will need live Bedrock behavior-pack/API support. This source drop does not provide complete `.mcfunction` portability or native Bedrock parity. Existing Java-to-Bedrock conversion stays separate. Direct native player-save edits have been removed, including offline deletion/reset. Unsupported offline operations do not fall back to NBT writes.

The initial Atlas editor and Java command generation have offline tests; native application compilation, browser drag/persistence acceptance, actual live Java command execution, full University construction and Bedrock translation/behavior-pack acceptance remain required. No model library was included with the supplied repository and Story archives. The current engine still contains general construction routines (including its existing dorm/faculty/furnishing algorithms); additional content-driven generalization is not represented as complete.

## 8. One-time installation and troubleshooting

The authoring machine needs the current CraftMaster repository, the current University project (including all four moved folders), the Mosaicary model library and a configured InterServer profile. Stop both game servers only for the one-time application deployment, then from the CraftMaster repository run:

```bash
./Cinter setup linux && \
./Cinter build linux && \
./Cinter stage linux && \
./Cinter publish interserver YOUR_ADMIN_PASSWORD
```

Use a new password rather than one exposed in a pasted log. Start Java on InterServer, select the University world and use the content workflow above. Do not publish/push the world again just to install content. Design can operate Minecraft and test from a normal client; publishing requires access to the configured authoring host and SSH credentials. Operator privileges are required for Minecraft chat commands. A layout change is not automatically safe for a populated world.

If the builder reports an inventory mismatch or a missing reference, reconcile the named record and its links. Do not alter hashes to bypass archive integrity checks. If it reports invalid bounds or missing models, fix the authored placement metadata. If the receiver reports an engine mismatch, deploy the compatible application once before publishing content. If Java reload fails, inspect the Java log; the controller restores the previous datapack files and requests a reload, but this is not a world rollback. Prior content revisions are retained under `Builds/CinterForgeCraftMaster/Content/<sha256>`; `Active.json` identifies the selected revision. There is not yet a public rollback command. Re-publish known-good source content to return to it; restore a world backup if terrain has already changed.

## 8. Acceptance status

The package builder, archive closure checks, activation, simulated Java reload and construction-plan generation have been exercised offline. The new direct publication command and actual Minecraft reload/reconstruction still need live InterServer acceptance. The migrated default campus, now using project-owned block regions and Atlas labels, generated a 1,034-command plan for 22 structures, 30 faculty/workstation pairs and 511 offers without modifying terrain. The older layout generated 1,039 commands. Offline tests also generate a rotated/elevated building, exact faculty and fixture positions and an ordered script step. Variable record inventories and independently changed Inform source are also tested offline. Neither plan count proves the visual result, pathing, doors or furniture are correct in live Minecraft. Verify those with Design after publishing, and only then consider the new layout accepted.

### Filesystem metadata is never content

Finder `.DS_Store` files may appear at any depth, at any time, including after content activation. Exclude them from discovery, payload inventories, manifests, hashes, copying, packaging and verification. Treat AppleDouble `._*`, `__MACOSX` archive sidecars and the Finder custom folder icon `Icon\r` (literal carriage return) the same way. Exclude these metadata entries before portable filename validation. This must be consistent on both the producer and consumer sides: a user must not need to remove Finder metadata to start a server or republish content. Do not relax integrity checks for actual payload files, path traversal, symlinks or special files. Regression tests must inject metadata after publication and verify that real missing, extra and modified files are still rejected.

### Project Portfolio

The gallery page is `Data/craftu/portfolio.html`; the original photographs and the
shared gallery manifest live under `Data/craftu/portfolio/images/` and
`Data/craftu/portfolio/photos.json`. Per-photographer folders under
`Data/craftu/portfolio/users/` hold references to shared originals, not copies.
All photos and photographer galleries can be browsed together or individually. The public project
publication serves the same gallery read-only. Open the live gallery at
`http://localhost:20330/projects/STORY-CraftMaster-University/Data/craftu/portfolio.html`
(or on the authenticated hosted management origin). A world with a saved design
binding gets a Portfolio link in its managed Atlas. Uploads require existing
management authorization and same-origin requests; the photographer field is
an attribution label, not an authenticated player identity. Desktop and mobile
file pickers and desktop drag-and-drop accept PNG, JPEG, WebP and GIF images
(up to 25 MB each). Browsers control the initial file-picker folder.

The gallery uses SHA-256 of the original image bytes as its identity and merges
photographer associations on repeated imports. Removing an entry hides it from
the gallery without deleting original bytes or published links. The managed
page reflects changes immediately; the static Cloudflare copy reflects the last
explicit project publication. The detached Assets/craftu portable export does not carry mutable photo data;
open the original project or managed Atlas to view photographs. Native Bedrock photo extraction and automatic
cross-host synchronization of mutable gallery records are separate work.
Explicit project Setup restores the photo library into a new/empty project,
but preserves a populated local library (including known users after removals).
It does not merge independent hosts. Photo data is excluded from application
content bundles and detached portable site copies.
