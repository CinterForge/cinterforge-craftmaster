# CraftMaster University — Authoring guide

**Developer edition · November 30, 2026**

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
        Campus.json                          # Physical campus and construction entry point
        map.json                             # IF map overrides, not Minecraft placement
        World.json                           # Authored entity inventory; historical IF provenance
        Locations/<id>/data.json
        Characters/<id>/data.json
        Items/<id>/data.json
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

`CINTER_CRAFTU_PROJECT` can point at a different complete project directory. `CINTER_CRAFTU_MODELS` can point at a different Mosaicary root containing `Models/`. Neither is needed with the normal paths above. All four authored content folders must be inside the project Data directory, not copied back into CraftMaster. Use the default shared Builds paths for macOS-managed Linux/Windows compiler guests; host-only absolute overrides are not automatically mapped into those guests. Build materializes verified runtime copies with the existing relative paths. Do not manually edit the generated structure cache or the installed release. For a coherent application snapshot, finish authoring edits before Build. Test and Publish operate on the completed Stage; they do not rehash or audit the authoring tree. The complete current repository already supports this layout.

## 2. The quick editing loop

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
| `craftmaster publish content beta` | Build and publish the content revision to the public beta channel. |
| `craftmaster publish content release` | Build and publish the content revision to the public release channel. |
| `craftmaster setup content local` | Verify and activate the existing local distribution; no build. |
| `craftmaster setup content interserver` | Download the explicitly published InterServer revision over HTTPS using the existing administrator password; verify and activate locally. |
| `craftmaster setup content beta` | Download and activate the latest published beta content; no authoring files or R2 credentials. |
| `craftmaster setup content release` | Download and activate the latest published release content; no authoring files or R2 credentials. |

Publish requires the authoring project, assets and the selected CraftMaster checkout beside the DevTools Builds directory. Setup needs only a compatible installed runtime. The local distribution consists of `Builds/Assets/CraftUContent/Content.zip` and `catalog.json`; both files are required. An installed Terminal reads these from its writable state `Assets/CraftUContent/` or the explicitly selected Assets library, and installs into its own writable application state rather than modifying the authoring library or the installed binary. The shell lifecycle uses the native Stage and its normal Builds state. InterServer Setup uses the configured deployment's public HTTPS host from the existing config; on a consumer without the deployment config, set `CINTER_CRAFTMASTER_INTERSERVER_URL` to the HTTPS origin. Its administrator password is prompted without echo, never included in the command or log. Public beta/release require no password on the consumer; only publish content cleared for public redistribution.

All distributions carry a SHA-256 catalog and the verified immutable content revision. Setup rejects missing, corrupted or incompatible packages and leaves the previously selected content active. It does not install a native application, download schematics separately, compile Inform, stop game servers or modify a Minecraft world. After setup use the Java console reload/reconstruct process above (restart Java first if the client resource pack changed). InterServer retrieval and public CDN publication need live acceptance; the source/installer tests are offline.


## 3. Changing the physical campus

Open `Data/Campus.json`. This is the current physical building placement source. `Data/map.json` represents the IF map and does not drive the Minecraft constructor. The current 424 × 424 `overall_xz` rectangle is `[-212,-212,211,211]`; `land_xz` is `[-204,-204,203,203]`. Both are editable; keep the land inside or equal to the perimeter. No moat margin is required. Adjust explicit block regions and outdoor fixture positions if resizing the site. Coordinates are offsets from the construction origin: X east, Z south, Y up. At origin `(0,64,0)`, ground grade is Y=64 and the origin marks the central monument.

Every entry in `placements` describes a source schematic. To add an outside building, put its `.schem` file anywhere under `Builds/Assets/` (for example `Assets/Schematics/Observatory.schem`). Add a placement to the existing array in `Data/Campus.json`:

```json
{
  "id": "observatory",
  "source_path": "Schematics/Observatory.schem",
  "center_xz": [150, 150]
}
```

The coordinates above are an example; choose a free location within the campus. `source_path` is relative to `Builds/Assets`, not the repo or the project. No metadata sidecar, source ID, SHA-256, dimensions, anchor or bounds need to be written by hand. Existing Mosaicary `source_name` entries still work. Sponge v2 and v3 are supported; old numeric-ID MCEdit `.schematic` files must first be exported as Sponge v2 or v3. The export offset does not move an independent schematic away from its specified center.

| Field | Meaning |
| --- | --- |
| `id` | Unique stable placement identifier; retain existing IDs when replacing buildings that contain faculty and furnishings. |
| `source_path` | Asset-relative schematic path. Use this or the existing `source_name` model directory. |
| `center_xz` | Center in campus-relative Minecraft X/Z coordinates. Change only this to move the building. |
| `scale_xyz` | Optional; defaults to `[1,1,1]`. Native height is required. |
| `source_grade_y` | Optional; defaults to the lowest non-air source layer. Override to align a different floor with grass grade. |
| `location_id` | Optional association with an existing IF location; retain existing IDs or use an unambiguous association. |
| `rotation` | Optional clockwise rotation: `0`, `90`, `180`, `270`. Default `0`. Bounds and template placement are calculated automatically. |
| `elevation` | Optional vertical offset from the campus grade, in blocks. Default `0`. |
| `lighting` | Optional boolean for automatic interior/roof lighting for this structure. Default `true`. |
| `dorm_beds` | Optional boolean for the existing Soviet high-rise bed template; disable when replacing that dorm type. |
| `source_url`, `author`, `license`, `license_url` | Optional provenance; retain accurate credits and verify redistribution rights before publishing third-party assets. |

CraftMaster computes the source digest, identity, dimensions, bounds and anchor and seals them into the generated runtime content, without modifying your authored JSON. Any older derived values are refreshed automatically. For a replacement, use the new path and keep the ID and center; remove an old `source_grade_y` if you want the automatic ground alignment. Layout overlap, campus bounds, Java height and existing faculty/furniture placement still validate. The default Soviet high-rise bed template is specific to that model; other dorm models can use their own furniture or a project script. Automatic furniture and faculty placement is validated against the selected physical model.

Run `./Cinter publish content local` or `./Cinter publish content interserver` after the one-time compatible application upgrade. Unchanged schematics reuse verified templates; changed bytes automatically regenerate the affected variants. Then reconstruct the campus as described above. No application rebuild is needed for subsequent schematic edits.

### Construction entry point and manual controls

`construct_craftu.mcfunction` is the existing public Minecraft entry point. It queues the request; the application streams the ordered plan defined by `Campus.json` at the requested origin. The entire physical authoring definition belongs to the University, not Inform. Inform Build and CraftMaster content publishing never write `Campus.json`.

`construction.steps` is the ordered construction program. The default University now specifies its terrain entirely in project data, not in Python. The names of the regions are chosen by the author, not predefined engine stages:

```json
["cleanup", {"region":"moat_floor"}, {"region":"foundation"}, {"region":"clear"},
 {"region":"grade"}, {"region":"walls"}, {"region":"moat"}, {"region":"paths"},
 {"region":"water"}, "buildings", "furnishings", "labels", "workstations", "faculty", "final_cleanup"]
```

The remaining string entries call the existing engine operations. `workstations` must precede `faculty`. `cleanup` removes non-player entities in the rebuild area; `final_cleanup` removes hostile mobs and dropped items. The original terrain strings `foundation`, `terrain`, `water` are supported for old projects only; do not mix their legacy geometry with the new region-based recipe.

**No wall or moat:** delete the four `{"region":"moat_floor"}`, `{"region":"walls"}`, `{"region":"moat"}` and `{"region":"water"}` references from `steps`. Keep grading, foundation and roads. This affects future construction; it does not automatically erase walls or fill a moat already built. Add an explicit repair region or script if needed. If you want roads or grading to cover the former moat footprint too, edit those regions. A smaller construction program can omit any other operation, including cleanup, for targeted updates.

**New construction geometry:** add any named region to `construction.regions`, then reference it at the desired point in `steps`. A region is an ordered list of inclusive block cuboids, for example:

```json
"plaza": [
  {"from_xyz": [20, 0, 20], "to_xyz": [30, 0, 30], "block": "minecraft:polished_andesite"}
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

- `Data/Locations/<id>/data.json`: names, connections, authored coordinates and room/floor relationships.
- `Data/Characters/<id>/data.json`: faculty names, biographies, initial location, authored placement, workstation and merchandise IDs. For example, `marie-curie/data.json` links the Chemistry Building, her workstation and eight merchandise records.
- `Data/Items/<id>/data.json`: seller, `emerald-price`, product identity, native/custom Minecraft representation, location and container relationships. For example, `alan-turing-supply/data.json` describes a paper trade for two emeralds.
- `Data/World.json`: explicit entity inventory (`entities.Locations`, `entities.Characters`, `entities.Items`), start location and historical source provenance. The `counts` values are informational snapshots; actual record counts are computed.
- `Data/Campus.json`: independent physical construction authority; Inform compilation never rewrites it.
- `Data/craftu/item-artwork.json` in the University project: each item ID maps to its inventory art and gameplay candidate identity.

The story's coordinate convention differs from Minecraft: the authored horizontal Y coordinate corresponds to negative Minecraft Z, and the authored vertical Z is an elevation. Let the existing conversion logic translate coordinates rather than blindly copying the three values.

**Story editing workflow:** edit `story.ni`, then use Inform/Code Build and Play. Review the generated game, SVG and glTF. Manually maintain any corresponding Minecraft records. CraftMaster does not compile Inform, generate new characters or rooms, or rewrite authored data. A change to Inform alone does not require a Minecraft rebuild; the old `World.json` source hash is historical provenance, not a gate or proof of semantic consistency. The content archive still verifies the actual bytes of every member.

**Adding or removing records:** use stable IDs. Add/remove the corresponding `Data/Locations`, `Data/Characters` or `Data/Items` record and its entry in `World.json`'s `entities` inventory. Keep connections, initial holders/locations, seller/list/workstation links and `Campus.json` references consistent. Add/remove matching item artwork entries in `Data/craftu/item-artwork.json`; a new faculty workstation may reference existing artwork through `workstation_model`. Supply any new models, textures or physical placement overrides explicitly. Update authored website pages if applicable. Removing an entity also requires removing or reassigning every record that references it. No fixed record counts or manual SHA updates are required. Existing faculty construction expects a workstation and a nonempty supported merchandise list. University-specific demonstration fixtures still require their records when the furnishings stage is enabled.

Run `./Cinter build content` to validate before publishing. Errors identify missing/unlisted records, dangling references, missing artwork or invalid placements. The compiler's semantic graph and Minecraft data are not automatically compared: the designer must reconcile IF changes with the Minecraft inventory. No generated Minecraft data is written over the project.

## 5. Editing Minecraft functions and objects

In the University project, edit the authored pack files under `Data/java_object_datapack/data/`. Public functions are under `cinter/function/`, internal implementation under `cinterforge/function/`. Minecraft commands inside `.mcfunction` files omit the leading slash. Keep public function names and the controller's storage protocol intact. For an ordinary function edit, publish content and run `cinter:reload_content`; a full reconstruction is unnecessary unless the change affects objects already placed in the campus.

Models, textures and item definitions live under `Data/java_object_resources/assets/cinterforge/`. Use the existing `Data/craftu/item-artwork.json` registry to link artwork to current item IDs. Publish content for these changes too, but restart Java to deliver the new client resource pack. Existing player inventory or already placed objects may need explicit replacement; publishing does not automatically migrate them.

The portable University directory is `Builds/Assets/craftu/index.html` after Stage or Build content. The content ZIP contains the complete authored website, both Java packs and the Bedrock resource pack (including derived icons). The existing Assets publication workflow publishes the portable website. Java datapacks can reload live; changes to client models/textures require a Java restart. Bedrock resource activation and Java-to-Bedrock gameplay parity remain separate work.

## 6. Which operation do I need?

| Change | Action |
| --- | --- |
| Move/swap a native building or edit a supported placement | Edit Campus.json; publish content; reconstruct. |
| Edit an existing price, professor or fixture record | Edit matching records; publish content; reconstruct. Keep story source synchronized. |
| Change an authored Minecraft function | Publish content; reload Java datapacks. |
| Add/change model geometry or inventory texture | Update source asset/registry; publish content; restart Java if the resource pack changed. |
| Edit story | Inform Build/Play; manually reconcile any Minecraft data changes, then publish content if needed. |
| Change construction stages, scripts, rotation, elevation or physical overrides | Edit Campus.json and/or project `.mcfunction` files; publish content and reconstruct. |
| Add/remove supported characters, rooms or items | Update records, World.json inventory and all links/artwork; publish content and reconstruct. |
| Change the entire saved world or preserve arbitrary manual builds | Normal world Save/Push/Pull, not content publishing. |
| Update converter/controller/management code | Normal Setup, Build, Stage, application Publish. |

## 7. One-time installation and troubleshooting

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
