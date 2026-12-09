# CinterForge Java object artwork

CraftMaster-owned authored resource pack for the pinned Java 26.4 target (resource format 104.0). Copy this folder to Java's resourcepacks directory to inspect the artwork; no vanilla item/block definitions are overridden. `assets/minecraft/atlases/items.json` adds the exact CinterForge object sprites to the vanilla items atlas; the custom `textures/object/` directory is not scanned by default. All authored item and item-display models use that single atlas. The `Artwork` folder holds individual PNGs and the supplied logo. `assets/cinterforge` holds modern item definitions, model JSON and surface textures. Build/Stage carries the entire directory in the CraftMaster data closure. The shared Java controller now installs the companion data pack and serves the required resource-pack ZIP over HTTP with its SHA-1 on every managed Java server start. See the player guide for the first playable test.

## Terminal sizes

Exact original Bedrock inventory PNGs, not newly drawn replacements. Each `cinterforge:terminal_<id>` item model uses the original 32x32 sprite. `cinterforge:terminal_<id>_display` is a thin north-facing 16x16x1 model with a derived face texture (screen only, no icon stand); scale the display X/Y by the width/height in blocks, retain depth, and use display context `none`. Rotate for other wall orientations. Existing Bedrock identifiers are `cinter:terminal_<id>`; the legacy arbitrary-size Terminal item is unchanged.

| ID | Width x height | Derived texture pixels |
|---|---|---|
| 1 | 1 x 1 | 32 x 32 |
| 2 | 2 x 2 | 64 x 64 |
| 3 | 3 x 3 | 96 x 96 |
| 4 | 4 x 4 | 128 x 128 |
| sm | 2 x 1 | 64 x 32 |
| med | 3 x 2 | 96 x 64 |
| lg | 4 x 3 | 128 x 96 |
| xl | 5 x 4 | 160 x 128 |

## Portable content

| Java model | Intended native carrier | Bedrock placeholder |
|---|---|---|
| cinterforge:graphic_novel | Written book | cinter:graphic_novel (inert item) |
| cinterforge:card | Paper | cinter:card (inert item) |
| cinterforge:binder | Bundle | cinter:binder (inert item) |
| cinterforge:collection | Shulker box | cinter:collection (empty solid block) |
| cinterforge:magazine_rack | Chiseled bookshelf | cinter:magazine_rack (empty solid block) |

The Binder looks like a card album, not a sack. The Collection is a stackable book box with four decorative binder positions, not an inventory capacity limit. The Magazine Rack is a stackable one-block shelf with six independent angled magazine positions. Models include empty and individual slot geometry and `magazine_rack_00` through `magazine_rack_63` occupancy permutations; bit order is top left through top right, then bottom left through bottom right. No protruding components.

For manual Java visual inspection after enabling the resource pack, apply `minecraft:item_model` to the appropriate native carrier (e.g. `/give @s minecraft:paper[minecraft:item_model="cinterforge:card"]`). This selects artwork only. Use the data-pack give functions for typed object metadata. The current metadata identifies object kind and Terminal size, not an actual PDF or Card payload. Do not use display model IDs as content identities.

Bedrock counterparts live in the existing Essentials behavior/resource packs, not a new pack. They register inert items and empty cube visuals only; they do not read PDFs or cards, have functional inventories, or have slot/facing synchronization. Do not convert populated native Java containers into these empty blocks or inert items: the converter does not yet recognize custom identities. Keep native conversion behavior unchanged until an identity-aware, lossless conversion path exists. Existing Bedrock Terminal definitions/scripts/icons remain intact. Pack versions: Essentials 1.0.21, Resources 1.0.5, Test Grounds 1.0.1, with unchanged UUIDs and coordinated dependency versions. Standalone Server deployment candidates must be rebuilt/published to acquire the new pack contents; older candidates continue to use their original pack closure.

Native Java client and Bedrock server rendering/registration, Terminal command placement, storage metadata round trips, PDF/Card/Collection payload persistence and actual Java-to-Bedrock conversion remain unverified. Collections and Magazine Racks use native block visuals once placed in this first pass; the custom in-world models and slot synchronization are still pending. No custom object has been placed into a user world by this delivery.

### Drop 90 placed visuals and Cinter

Original inventory assets are unchanged. The `magazine_rack_placed_0` through `_63` and `collection_placed_0` through `_4` item models add opaque display facades over native storage blocks. The six rack occupancy bits select its model; the Collection shows up to four Binder spines based on actual native contents. Facades are additive, do not replace vanilla block textures, and cannot hide the native Shulker Box lid while it opens. The Cinter item model is a stationary villager-shaped display with original blue/orange colors and a branded badge. The egg and CinterForge workbench have their own item models. The native Cinter villager is tagged, uses the normal trading UI, and has a separate display model. No native profession or workstation POI is registered. All added textures use the additive items atlas. Actual Java 26.4 rendering and trades need native acceptance.
