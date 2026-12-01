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
        Campus.json                          # Minecraft building layout
        map.json                             # IF map overrides, not Minecraft placement
        World.json                           # Derived world manifest and source hash
        Locations/<id>/data.json
        Characters/<id>/data.json
        Items/<id>/data.json
        java_object_datapack/                # Authored Java functions and gameplay
          data/cinter/function/              # Public commands
          data/cinterforge/function/         # Internal functions
        java_object_resources/               # Java artwork and item models
        bedrock_craftu_resources/            # Bedrock resource content
        craftu/                              # University site and item artwork registry
          item-artwork.json
      Story/                                 # Compiled story and derived world outputs
    Assets/
      Schematics/                              # Independent Sponge v2/v3 schematics
      Observatory.schem
    Mosaicary/Models/<model name>/
        Asset.schem                          # Native Minecraft schematic
        Metadata.json                        # Identity, provenance and source metadata
      Mosaicary/Structures/                  # Generated templates and Index.json
      Mosaicary/MosaicaryStructures.zip       # Generated native structure datapack
      CraftUContent/Content.zip               # Verified content release
      craftu/index.html                      # Portable University website (after Stage or Build content)
```

`CINTER_CRAFTU_PROJECT` can point at a different complete project directory. `CINTER_CRAFTU_MODELS` can point at a different Mosaicary root containing `Models/`. Neither is needed with the normal paths above. All four authored content folders must be inside the project Data directory, not copied back into CraftMaster. Use the default shared Builds paths for macOS-managed Linux/Windows compiler guests; host-only absolute overrides are not automatically mapped into those guests. Build materializes verified runtime copies with the existing relative paths. Do not manually edit the generated structure cache or the installed release. Do not move or edit source assets while a native Build is running: the receipt rejects any change. After moving these four directories, apply the project-ownership patch and rerun normal Setup.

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

## 3. Changing the physical campus

Open `Data/Campus.json`. This is the current physical building placement source. `Data/map.json` represents the IF map and does not drive the Minecraft constructor. Preserve the 424 × 424 `overall_xz` rectangle `[-212,-212,211,211]`, and the `land_xz` rectangle `[-204,-204,203,203]`. Coordinates are offsets from the construction origin: X east, Z south, Y up. At origin `(0,64,0)`, ground grade is Y=64 and the origin marks the central monument.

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
| `location_id` | Optional association with an existing IF location. |
| `source_url`, `author`, `license`, `license_url` | Optional provenance; retain accurate credits and verify redistribution rights before publishing third-party assets. |

CraftMaster computes the source digest, identity, dimensions, bounds and anchor and seals them into the generated runtime content, without modifying your authored JSON. Any older derived values are refreshed automatically. For a replacement, use the new path and keep the ID and center; remove an old `source_grade_y` if you want the automatic ground alignment. Layout overlap, campus bounds, Java height and existing faculty/furniture placement still validate. The four existing Soviet high-rise dormitories have special furnishing rules and are not arbitrary interchangeable dorm models yet.

Run `./Cinter publish content local` or `./Cinter publish content interserver` after the one-time compatible application upgrade. Unchanged schematics reuse verified templates; changed bytes automatically regenerate the affected variants. Then reconstruct the campus as described above. No application rebuild is needed for subsequent schematic edits.

European modular pieces can be selected from the existing library. For now, a separate non-overlapping native schematic can be described as a separate placement if its asset and footprint validate; arbitrary rotation, exact multi-section assembly rules and independently specified vertical origins are not implemented in this schema. Do not add a `rotation` property expecting it to take effect. A model with a different orientation needs a prepared native schematic or future engine support.

The constructor still generates perimeter, moat, roads, beds, lights, equipment and sheltered faculty positions procedurally. `Campus.json` is authoritative for the schematic placements (bounds are derived from the actual geometry), but is **not yet an exact manifest of every block, furnishing, light and orientation**. The requirement to control all of those from data is open work. Inspect the planned output and in-game result before accepting a layout.

## 4. Editing the story, professors, rooms and merchandise

The authored narrative is `Source/CraftMaster University.inform/Source/story.ni` inside the project. Open it in the CinterForge Code/Inform editor or an ordinary text editor. It describes locations and connections, people, biographies, object relationships, prices, interaction rules and the interactive-fiction goal. Source changes need a real Inform build and derived-data refresh.

The data consumed by Minecraft is separate from the compiled Z-machine story:

- `Data/Locations/<id>/data.json`: names, connections, authored coordinates and room/floor relationships.
- `Data/Characters/<id>/data.json`: faculty names, biographies, initial location, authored placement, workstation and merchandise IDs. For example, `marie-curie/data.json` links the Chemistry Building, her workstation and eight merchandise records.
- `Data/Items/<id>/data.json`: seller, `emerald-price`, product identity, native/custom Minecraft representation, location and container relationships. For example, `alan-turing-supply/data.json` describes a paper trade for two emeralds.
- `Data/World.json`: source filename, SHA-256, record counts and world manifest.
- `Data/Campus.json`: physical schematic placement, also tied to the source SHA-256.
- `Data/craftu/item-artwork.json` in the University project: each item ID maps to its inventory art and gameplay candidate identity.

The story's coordinate convention differs from Minecraft: the authored horizontal Y coordinate corresponds to negative Minecraft Z, and the authored vertical Z is an elevation. Let the existing conversion logic translate coordinates rather than blindly copying the three values.

**Story editing workflow:** edit and save `story.ni`, run the existing Inform/Code Build and Play to validate the narrative, then refresh the CraftU-specific derived world/entity records and campus linkage from the updated source. Review locations, IDs, prices, item mappings and placement, run `./Cinter build content`, publish, and reconstruct as above. The Server repository has a story-build pipeline (`cf/ifserver/maintenance/story_build.py`), but its ability to rebuild this entire University-specific Minecraft data closure is not established. There is no verified one-command story-to-live-Minecraft rebuild yet. Editing story text alone will be rejected by the content builder if the derived source hashes disagree. Do not hand-edit hashes to suppress that check.

For a quick Minecraft-only experiment, a same-ID price or metadata change in the current entity JSON can be published without altering Inform source, provided the rest of the closure validates. Record the corresponding story change for the eventual source rebuild so the two experiences stay aligned. Current validation expects exactly 66 locations, 30 characters and 682 item records with complete item artwork coverage; adding/removing records or introducing a new gameplay identity requires updating the dependent manifests/mappings and possibly the application validator. The build plans 511 sale offers, with eight Whiteboard variants deferred. It is not a free-form arbitrary-entity importer yet.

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
| Edit story | Inform build plus validated derived-data refresh; publish content. Automated full refresh is outstanding. |
| Add entities beyond current supported counts or change construction behavior | Update application/validators as required; deploy application once. |
| Change the entire saved world or preserve arbitrary manual builds | Normal world Save/Push/Pull, not content publishing. |
| Update converter/controller/management code | Normal Setup, Build, Stage, application Publish. |

## 7. One-time installation and troubleshooting

The authoring machine needs the current CraftMaster patch, the current University project (including all four moved folders), the Mosaicary model library and a configured InterServer profile. Stop both game servers only for the one-time application deployment, then from the CraftMaster repository run:

```bash
./Cinter setup linux && \
./Cinter build linux && \
./Cinter stage linux && \
./Cinter publish interserver YOUR_ADMIN_PASSWORD
```

Use a new password rather than one exposed in a pasted log. Start Java on InterServer, select the University world and use the content workflow above. Do not publish/push the world again just to install content. Design can operate Minecraft and test from a normal client; publishing requires access to the configured authoring host and SSH credentials. Operator privileges are required for Minecraft chat commands. A layout change is not automatically safe for a populated world.

If the builder says source hashes disagree, regenerate the derived data properly. If it reports invalid bounds or missing models, fix the authored placement metadata. If the receiver reports an engine mismatch, deploy the compatible application once before publishing content. If Java reload fails, inspect the Java log; the controller restores the previous datapack files and requests a reload, but this is not a world rollback. Prior content revisions are retained under `Builds/CinterForgeCraftMaster/Content/<sha256>`; `Active.json` identifies the selected revision. There is not yet a public rollback command. Re-publish known-good source content to return to it; restore a world backup if terrain has already changed.

## 8. Acceptance status

The package builder, archive closure checks, activation, simulated Java reload and construction-plan generation have been exercised offline. The new direct publication command and actual Minecraft reload/reconstruction still need live InterServer acceptance. The native-scale candidate generated a 1,012-command plan for 22 structures, 30 faculty/workstation pairs and 511 offers without modifying terrain. The older layout generated 1,039 commands. Neither plan count proves the visual result, pathing, doors or furniture are correct in live Minecraft. Verify those with Design after publishing, and only then consider the new layout accepted.
