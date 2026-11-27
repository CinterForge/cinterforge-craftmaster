# CinterForge Minecraft Add-On — Player's Guide

Turn a Minecraft world into a place filled with stories, collectible artwork, useful objects and interactive displays. CinterForge adds six kinds of objects that connect the world you build in **Minecraft Java Edition** with the enhanced experience you can play in **Minecraft Bedrock Edition** through CraftMaster.

The idea is simple: build and organize your world in Java, then use CraftMaster to bring the same world and its content to life in Bedrock. A village might have a public Terminal with a map of the surrounding area, a shop stocked with collectible Cards, and a reading room with Graphic Novels and Binders.

> **Availability:** This guide describes the intended complete add-on experience. The current Drop 78 contains Java artwork and models and basic Bedrock object definitions. Java placement, portable content identity, custom object conversion and the new reading and inventory interactions are still under development. The existing Bedrock Terminal is functional with the appropriate CinterForge hosting runtime; the new content objects are not yet playable as described below. See [What is available today?](#what-is-available-today) before trying these features in a world.

## Meet the six CinterForge objects

| Object | What it is for |
| --- | --- |
| ![Terminal](../data/java_object_resources/Artwork/terminal_sm.png) **Terminal** | A computer or wall display for maps, interactive fiction and CinterForge commands. |
| ![Graphic Novel](../data/java_object_resources/Artwork/graphic_novel.png) **Graphic Novel** | An illustrated document or story that can be carried, read and displayed. |
| ![Card](../data/java_object_resources/Artwork/card.png) **Card** | A collectible piece of portable content, such as a building, model, world or content pack. |
| ![Binder](../data/java_object_resources/Artwork/binder.png) **Binder** | A trading-card album for storing and organizing Cards. |
| ![Collection](../data/java_object_resources/Artwork/collection.png) **Collection** | A stackable box of Binders, for keeping related card albums together. |
| ![Magazine Rack](../data/java_object_resources/Artwork/magazine_rack.png) **Magazine Rack** | A stackable shelf displaying up to six Graphic Novels. |

The add-on is designed to live alongside ordinary Minecraft items and blocks. Your regular books, paper, bundles, shulker boxes and bookshelves remain available and keep their normal appearance and behavior.

## Part 1 — Build and play in Java Edition

Java is the starting point for creating the world and arranging its content. The goal is to let you use familiar Minecraft inventory and building interactions, with CinterForge artwork and content attached to specific objects. A compatible resource pack supplies the visuals; the accompanying data pack will supply the custom placement and object behavior. No client mod is intended.

### Terminal — a computer for your world

![CinterForge Terminal](../data/java_object_resources/Artwork/terminal_med.png)

Place a flat Terminal screen against a wall. Use a small display beside a desk, a larger one in a village meeting room, or a large outdoor screen in a public square. Terminals use the same eight sizes and matching inventory icons in both editions.

| Icon | Size | Width × height (blocks) |
| --- | --- | --- |
| ![1](../data/java_object_resources/Artwork/terminal_1.png) | 1 | 1 × 1 |
| ![2](../data/java_object_resources/Artwork/terminal_2.png) | 2 | 2 × 2 |
| ![3](../data/java_object_resources/Artwork/terminal_3.png) | 3 | 3 × 3 |
| ![4](../data/java_object_resources/Artwork/terminal_4.png) | 4 | 4 × 4 |
| ![Small](../data/java_object_resources/Artwork/terminal_sm.png) | Small (`sm`) | 2 × 1 |
| ![Medium](../data/java_object_resources/Artwork/terminal_med.png) | Medium (`med`) | 3 × 2 |
| ![Large](../data/java_object_resources/Artwork/terminal_lg.png) | Large (`lg`) | 4 × 3 |
| ![Extra large](../data/java_object_resources/Artwork/terminal_xl.png) | Extra large (`xl`) | 5 × 4 |

In Java, a placed Terminal is intended to be a recognizable screen with its own location, dimensions and orientation. It lets you design the room or building around the screen before conversion. The full interactive display is a Bedrock feature; Java is not expected to run the Bedrock Terminal software.

### Graphic Novel — stories worth keeping

A Graphic Novel is a CinterForge document presented in Java as a written book with a distinctive illustrated cover. It might contain a comic, a village history, an illustrated adventure, a travel guide or instructions for a treasure hunt.

The intended authoring workflow starts with a PDF. In CraftMaster Atlas, associate the PDF with a book in your Java world. Java receives a readable written-book version of the document using supported text, formatting and links. You can open and read this version using the familiar Minecraft book interface.

The original PDF is kept with the world, so illustrations and page layouts that cannot be displayed by the native Java book are not lost. Moving the book from a chest to a player's inventory, a lectern or a Magazine Rack is intended to preserve its connection to the original document.

Ordinary Minecraft books do not need a PDF and are not automatically turned into Graphic Novels.

### Card — collect something you can use

Cards look like collectible trading cards and are intended to be carried in Java as custom-artwork paper items. Each refers to an actual CinterForge Card, which may contain a model, a structure, a world, a pack or another supported kind of content.

For example, collect a series of architectural Cards for buildings you want to add to a village. Keep them in a chest, exchange them with another player, or organize them in a Binder. A Card's identity and original content are meant to travel with it rather than depend on the chest where it was first found.

The original CinterForge Card file is preserved with the world. The in-game artwork identifies the object; it is not a replacement for the original Card or its embedded payload. Deploying content from a Card requires the supported action and appropriate permissions. Not every Card is a building, and not every Card can be placed like a block.

### Binder — organize your Cards

A Binder looks like a traditional hardcover trading-card album, complete with binding rings and card-pocket pages. Inside Java it uses native Bundle inventory mechanics, not a new client inventory screen.

The intended experience is to put Cards into the Binder, carry the album, and retrieve individual Cards when you need them. You might have a Binder for village buildings, another for creatures, and another for adventure supplies.

Java's native Bundle capacity and stacking rules apply to this representation. The album artwork does not turn it into an unlimited container, and the enhanced graphical card-page viewer belongs to the Bedrock experience.

### Collection — a box of Binders

![Collection](../data/java_object_resources/Artwork/collection.png)

A Collection is a one-block box with upright Binder spines visible at the front. Its flat sides, top and bottom let you stack several Collections together to build a wall of albums or arrange them throughout a store or reading room.

The intended Java storage mechanism is the Shulker Box: place a Collection, open it to organize Binders, then pick it up with its contents. The decorative binder positions in the artwork do not define the inventory capacity; native Shulker Box rules apply.

A Collection groups Binders; a Binder groups Cards. This gives you a physical way to organize CinterForge content in a world, without turning your ordinary Minecraft storage into a different product.

### Magazine Rack — display your Graphic Novels

![Empty Magazine Rack](../data/java_object_resources/Artwork/magazine_rack_empty.png)
![Stocked Magazine Rack](../data/java_object_resources/Artwork/magazine_rack.png)

The Magazine Rack is a standard one-block shelf with two rows of three recessed, angled magazine slots. Nothing projects beyond the block, so you can stack racks side by side or one above another.

It is intended to use the Chiseled Bookshelf's familiar six-slot interaction: insert a Graphic Novel into an available slot and remove it when you want to read it. Empty slots remain visible, and each slot's artwork follows whether it is occupied. The illustrated covers in the model are representative artwork; displaying an individual PDF's actual cover is not yet implemented.

Build a village newsstand, a comic shop, a reading room or a wall of local histories. Unlike a Collection, which organizes Binders, the Magazine Rack is specifically designed for displaying readable Graphic Novels.

## Part 2 — Discover and organize your world with CraftMaster Atlas

Atlas connects the objects in your world to their actual locations. Choose a dimension and explore the whole world or a selected village.

- Village boundaries describe a horizontal footprint through **the entire vertical volume of the world**, from underground rooms to the highest saved buildings. A sign in a basement or a book in a cave counts as part of its village when its X/Z coordinates fall within the village boundaries. Surface visibility is not required.
- Small, unobtrusive overlay indicators can be independently shown or hidden for each object type. The existing chest, sign and ordinary book layers are joined by controls for Terminals, Graphic Novels, Cards, Binders, Collections and Magazine Racks as their location indexes become available.
- Search the contents of a selected village or the world, and use the existing location and coordinate tools to find an indexed object in Minecraft. A map indicator is not a large text label; the detailed information belongs in the Atlas panels.
- Edit village boundaries to include outlying buildings and underground areas that belong to the village. Save the changes with the world.

Atlas indexes saved world data. It cannot show content that has not been saved or indexed, and several objects at different heights may share the same horizontal map position. Custom content layers without a working location index do not display invented positions. See the [Atlas User Guide](AtlasUserGuide.md) for map controls and current search behavior.

## Part 3 — Bring your world to life in Bedrock Edition

Once your Java world is ready, CraftMaster's **Update for Bedrock** workflow converts the world for Bedrock play. The intended custom-content conversion preserves the objects you placed, their orientations and their stored content, using the matching CinterForge Bedrock add-on.

Stop active servers and close the Java world before making offline save edits or conversion updates. Keep a backup, particularly before testing new content features. Use CinterForge Test Grounds or another disposable world rather than your only copy of an important world.

### Interactive Terminals

A Java Terminal is intended to become a functional Bedrock CinterForge Terminal at the corresponding location and size. You will also be able to place Terminals directly in Bedrock using the existing CinterForge add-on.

On a compatible managed Bedrock installation, an authorized player can already use `/cinter:terminal med` to obtain the medium Terminal. Place it on a suitable wall and interact with the display. The add-on's existing command help lists the supported sizes.

Inside a functional Terminal, the existing runtime provides the following commands where the required hosting components and content are available:

| Command | Purpose |
| --- | --- |
| `help` | See the available Terminal commands. |
| `games` | List the supported interactive-fiction stories. |
| `play <title>` | Start an available story and enter its commands on the Terminal. |
| `craftmaster` | Open the current world's Atlas map. |
| `exit` | Leave Terminal input focus. |

A large Terminal can become a map display in your village hall. The standalone runtime provides map navigation controls for panning, zooming, fitting the map and selecting the Overworld, Nether or End. Returning to the Terminal restores the command view. The implementation also supports saving the screen's map or story state across ordinary restarts of the same managed installation; full native acceptance of those behaviors remains pending.

### Read the original Graphic Novel

Instead of being limited to the native Java book's text representation, the enhanced Bedrock reader is intended to show the original PDF, including its illustrations and layout. Turn pages, zoom in on artwork and pan across a page.

Internal document links and other supported link destinations should retain their meaning when the page is zoomed or panned. Whether a standard Bedrock client can open an external website directly remains unverified; the reader must not promise that behavior until it is supported.

The same Graphic Novel should remain recognizable whether carried in your inventory or retrieved from a Magazine Rack.

### Examine and use Cards

Bedrock is intended to show the original Card face and its associated information when you examine a Card. Supported Cards can offer actions appropriate to their contents. A structure Card, for example, could offer to place a building in a permitted location, respecting orientation and existing blocks.

Viewing a Card does not automatically deploy its content. Deployment requires a supported action, permission and any applicable placement or consumption rules. You should be able to carry, exchange and organize Cards without damaging the original file.

### Browse a Binder as a card album

The enhanced Binder viewer is intended to display pages of actual Card artwork, like flipping through a trading-card album. Browse the Cards, examine one, retrieve it for use, or store another Card in the Binder. Reorder the album without losing or duplicating Cards.

This richer viewer uses the same underlying collection organization as CinterForge's existing Collection application. It is not simply a picture of an album: the contents must represent the actual inventory.

### Open a Collection or browse a Magazine Rack

The matching Bedrock Collection is intended to retain its Binders and their contents, while the Magazine Rack retains its six Graphic Novel positions. Place them together to create stores, village archives, exhibition rooms and personal collections. The enhanced readers and Binder viewers should be accessible through the corresponding objects once implemented.

Both blocks keep their one-block, stackable appearance. A decorated block must not become an empty substitute for an occupied Java container during conversion.

## An example: build a village media center

In Java, design a public building with a large Terminal on its main wall. Stack Magazine Racks near the entrance for Graphic Novels about the village. Arrange Collections of architectural and adventure Cards along another wall, and carry a Binder of your favorite Cards. Place ordinary signs and books throughout the building, including underground rooms.

In Atlas, adjust the village boundary to cover the entire building and turn on the relevant location overlays. After conversion, the intended Bedrock experience is a working public map display, illustrated Graphic Novels you can read, and browsable albums of content you can take into your next adventure. The building and its content remain part of the same Minecraft world.

## What is available today?

| Feature | Current Drop 78 status |
| --- | --- |
| Existing Bedrock Terminal | Existing placement, command and display implementation; standalone map and story acceptance still pending. |
| Java object artwork | Included for all six object types and eight Terminal sizes; native visual acceptance pending. |
| Java data pack | Custom placement, object identity and automatic installation not yet implemented. |
| Bedrock Graphic Novel, Card and Binder | Basic inert item definitions; no enhanced reading or inventory functionality yet. |
| Bedrock Collection and Magazine Rack | Empty block definitions; no functional storage or occupied-slot synchronization yet. |
| Java-to-Bedrock conversion of custom objects | Not implemented; existing native conversion remains unchanged. |
| Atlas village bounds and overlays | Existing coordinate editing, new drag editing and overlay controls; native visual acceptance pending. Custom content location indexes are pending. |

For a visual preview on the project's supported Java 26.3 target, the [Java resource pack instructions](../data/java_object_resources/README.md) explain how to enable the artwork and preview an item model. This does not create a persistent CinterForge content object. The full Java data pack and lossless conversion must be completed before using the planned workflow with valuable world content.

**Build in Java. Discover with Atlas. Play in Bedrock.**

## Drop 102 — Converted Terminals

Update the disposable Java Test Grounds for Bedrock after refreshing the local Server deployment candidate and rebuilding/staging CraftMaster. CinterForge Essentials behavior pack 1.0.22 or newer is required. Start Bedrock, connect as an operator with sufficient free inventory slots, and right-click a converted Terminal backing wall on its exposed display face, with an empty hand. The existing provider creates the display frames; no additional Terminal item is consumed. The backing rectangle must satisfy the existing placement validation. Subsequent interaction uses the usual Terminal controls. The converted-world archive records placement anchors; the mounted world records completed imports to avoid repeated initialization.

Atlas now distinguishes tagged stored Terminal variants and Arcades and uses canonical custom item labels in chest contents. Tagged Collections retain native top-level shulker inventories during conversion. Nested custom inventories, native Rack/Arcade behavior and Cinter's published asset integration remain incomplete. Native in-game mounting is pending acceptance; do not replace valuable worlds with this experimental conversion.

### Bedrock conversion diagnostics and Binder storage

The converter reports grouped diagnostic counts for rewritten chunks of each dimension; set `CINTER_CRAFTMASTER_TRACE_EXPORT=1` to retain individual chunk warnings. This is not a lossless-conversion certificate. Known vanilla lazy chest/minecart loot tables retain their Bedrock table references; randomized results can differ. Native records now retain ordinary lectern books, six bookshelf slots, pot decorations, basic spawners, furnace/brewing progress and initialized sculk listeners. Custom Binder accepts up to 64 Cards using native bundle interaction. Converted Binders inside placed Collection backing shulkers retain Card contents in the encoded data. Custom Collection and Rack placement/interaction, Cinter, Arcade, and other unmapped state still require native implementation and testing.


## Drop 105 — Native Cinter and storage parity candidate

Reconvert only the disposable Java Test Grounds after refreshing the Server local deployment and CraftMaster build. Behavior pack 1.0.25, resource pack 1.0.7 and optional Test Grounds 1.0.5 are required. The existing incremental export signature advances to v7; terrain tile caches are unchanged. No Java source or world edits are required.

The canonical supplied Blockify Cinter geometry, textures, animation clips and controllers are reused in Essentials. Tagged Java Cinter villagers convert to `cinter:cinter`; their Java display followers are suppressed to avoid a duplicate actor. The `cinter:cinter_spawn_egg` placer uses the existing Java egg artwork and spawns that entity. Cinter has a native economy trade table with the same fifteen initial prices and quantities as the Java stock; existing per-villager trade use counts, worksite attraction, restock and other Java-specific state are not migrated. Native animation, actor loading, persistence and trading still require a real Bedrock client test.

Chest, trapped chest and lectern facing now follows Java cardinal state. Chiseled bookshelves retain facing and the six-slot occupied mask, and Graphic Novels are tagged for native bookshelf eligibility. Shulker facing comes from the matching source voxel. Converted Collection and Rack inventory items use named native shulker and bookshelf backing items rather than the previously decorative custom blocks; filled Collection contents are recursively encoded, including Binders. This deliberately prioritizes actual native storage over custom item/block artwork. The native Collection/Rack skins, custom identity after ordinary placement/breaking, and custom rack rendering remain incomplete. There is no global vanilla resource override.

The Arcade now has its canonical inventory identifier `cinter:cinterforge` and existing marquee artwork. It places a vanilla lectern backing only, not a complete Arcade cabinet or interactive Terminal. The Arcade geometry, custom placement identity and behavior remain outstanding. The existing Terminal, Graphic Novel, Card and Binder components are otherwise retained. Do not treat these source changes and offline fixtures as native Bedrock acceptance.


## Drop 106 — Functional Bedrock storage candidate

Essentials behavior 1.0.26, Resources 1.0.8, optional Test Grounds 1.0.6; incremental Bedrock export v8. The authored Java object models and textures supply the new Bedrock geometry. Persistent noncolliding visual entities are emitted only for Java block entities marked `collection` or `magazine_rack`; ordinary shulkers and bookshelves are not reskinned. Native block inventories remain authoritative. The script reads occupancy from those native containers; it does not copy, serialize, or reconstruct their contents. The 27-slot Collection displays up to four occupied Binder/Graphic Novel positions and the Rack displays each of its six native slot bits. Collection front follows the existing Java fixed-front design; Rack front follows native shelf direction.

- Magazine Rack: place the custom `cinter:magazine_rack` inventory item (up to 64 per stack). The placement adapter installs a native six-slot chiseled bookshelf with the corresponding orientation and its persistent visual. Click the six front positions to insert or retrieve Graphic Novels using native interaction. To recover the custom item, first remove all books, then break the empty Rack. An occupied Rack deliberately refuses player pickup; Creative empty pickup removes it without producing a drop. This controlled pickup does not reproduce native axe durability/loot behavior, and protection-plugin interoperability has not been tested.
- Collection: open the named native shulker to access all 27 slots; break and place again through native shulker mechanics so nested Binders and their Cards are not re-created. Its converted placed block receives the canonical name and visual marker; normal placement of a named Collection reattaches its marker. The older `cinter:collection` decorative item is an empty acquisition token: hold exactly one, click a block once to convert it to the native named Collection, then click again to place. Filled Collection item artwork and a distinct persistent item identifier independent of its name are not implemented. Do not rename it if it is to be recognized on placement.
- Atlas remains Java-authoritative: existing custom indexes and original contents remain unchanged. Live Bedrock inventory indexing and external Collection import/export are still outstanding. This drop does not implement the Arcade cabinet.

After applying the overlay, stop the managed servers, rebuild/stage/test the Server deployment candidate from the current CraftMaster assets, then Setup/Build/Stage CraftMaster mac. Start CraftMaster and update Bedrock on the disposable Java Test Grounds. Verify all four Rack facings, every slot including retrieval and reinsertion of actual Graphic Novels, filled pickup refusal and empty Rack pickup/replacement; open a converted Collection, verify the nested Binder/64 Cards, break/pick up/place and reopen it; restart the server and recheck both objects and ordinary containers. Verify the Cinter character and trading, egg and Arcade inventory item are installed (prior installer omitted these definitions), plus existing Terminal, Book, Card and Binder behavior. Native rendering, ray selection, custom item registration, actual native bookshelf insertion, shulker name survival and full inventory persistence through real BDS restarts remain acceptance gates. Explosions, command replacement and third-party plugins are not covered by the scripted Rack pickup path. Do not use valuable worlds until these checks pass.


## Drop 107 — Arcade workstation candidate

Essentials behavior 1.0.27, Resources 1.0.9, optional Test Grounds 1.0.7; incremental Bedrock export v9. The Arcade is Cinter's two-block-high librarian workstation, not a new game interpreter. The existing Java cabinet's 21 model elements and six textures supply the Bedrock visual. Place the canonical `cinter:cinterforge` item with both the destination and upper cell clear. The actual native Lectern is retained below the dedicated upper collision block. Converted tagged Lecterns get a persistent cabinet marker; only a Java barrier with matching source ownership evidence may be replaced. Ordinary Lecterns and unrelated blocks are unaffected. An obstructed cabinet retains its native backing and reports the obstruction rather than overwriting another block.

The native Lectern remains the book inventory owner. Empty pickup returns the custom Arcade in Survival; Creative produces no item. If the native inventory is occupied or cannot be inspected, pickup is refused. Remove the book first. Cinter now has a native movement goal for the dedicated Arcade upper cell. Trade prices and original character assets remain unchanged; restocking and remaining trade-use migration are not implemented. There is no independent Arcade game engine. Test placement and pickup in four directions, occupation/refusal, obstruction without overwriting, native lectern interaction, Cinter attraction, and persistence through restart on the disposable Java Test Grounds. Native client rendering, ray selection, lectern inventory API, block collision, pathfinding and plugin behavior have not been accepted. Continue to preserve Drop 106 storage semantics; no new filled-storage portability or live Bedrock Atlas indexing was added.

## Drop 108 — Cinter workstation restocking candidate

Essentials behavior 1.0.28, unchanged Resources 1.0.9, optional Test Grounds 1.0.8. Cinter's existing native movement goal reports a completed stay at an Arcade. The bridge checks that a nearby marked cabinet still has its native Lectern and dedicated upper collision cell, then requests Bedrock's native `minecraft:trade_resupply` component. The existing fifteen offers, persistent economy trade table and canonical character files are unchanged. Restock is limited to one attempt during each of two daytime work windows (ticks 2000–5999 and 6000–9999); the persistent actor-local window prevents duplicate attempts after restart or backward time changes. Missed work windows are not replayed. Ordinary Lecterns, an obstructed Arcade or an isolated upper collision block cannot resupply Cinter. Native restock, actual stock usage, pathfinding, day scheduling and persistence still require real BDS/client acceptance. Existing Java trade-use migration and filled Rack/Collection portability remain outstanding. No conversion output format changed; existing v9 conversion cache remains valid.

Carried native Collections now also receive a `cinterforge:collection` item dynamic property on empty token acquisition, or on initial player join and receipt of a canonically named native shulker. The adapter changes only the existing native inventory slot's metadata, never rebuilds a filled stack or moves its contents. Placement recognizes this property even if the carried item's name differs; the original name is still recognized for compatibility. Preservation of the property through an anvil operation, native block placement and pickup, other inventories, and restart needs native testing. Do not rely on renaming filled Collections yet. Fully custom filled-item artwork and lossless name-independent identity across the entire place/break cycle remain outstanding.


## Drop 111 — live Bedrock rendering and trade regression candidate

Essentials behavior 1.0.29, Resources 1.0.10, Test Grounds 1.0.9; conversion v12. The user’s live run confirmed Cinter and the Arcade cabinet appear, but the cabinet faced backwards relative to the native chest and shelf, the Rack still showed vanilla bookshelf artwork, and Cinter’s native trade screen repeatedly dismissed itself. Cinter’s size is intentionally unchanged. The cabinet and Rack use native facing values without the previous half-turn, while Collection retains its observed front. The Rack’s visual is lifted one cell (matching the existing Java approach) and its model translated back down; a legacy marker can migrate without changing the real shelf or books. A matching tagged lifted Java Rack display supplies identity only if the native bookshelf lacks custom metadata. Ordinary shelves remain unchanged. The native Cinter movement component is constant; the original Idle/Walk keyframes now loop according to actual movement, without periodic server-side movement group removal. The original 15 trades, geometry and texture are retained. These changes target the reported issues; actual stock-client rendering (including stacked Racks) and sustained trading are not yet verified. Rebuild/stage/test the Server candidate, Setup/Build/Stage CraftMaster, update the disposable Java Test Grounds, and verify front orientation, occupied/empty Rack, insertion and retrieval, and a completed trade.


## Drop 115 — Cinter walking speed

Essentials behavior 1.0.31, unchanged Resources 1.0.11, optional Test Grounds 1.0.11. Reduce constant native movement from 0.25 to 0.10 for both wandering and Arcade approach (goal multipliers remain 1.0). Retain movement-driven Idle/Walk animation selection, native trading and restocking without timer-driven movement component replacement. The new speed is a tuning candidate requiring live Bedrock testing. The supplied original one-block Blockify export remains unchanged; a newly saved two-block canonical export is required for size correction. No world reconversion required for this behavior-only update.


## Drop 116 — Cinter's two-block export

The latest user-supplied canonical Blockify export has actual geometry bounds 28 × 32 × 10 model units, with a native collision box 1.75 blocks wide and two blocks tall. Essentials uses the exported geometry, texture and both animation clips; the existing movement-driven controller, constant 0.10 movement value, native trading and restocking remain intact. No scale multiplier is applied. The wider collision box may require additional clearance for pathfinding. Essentials behavior 1.0.32, Resources 1.0.12 and optional Test Grounds 1.0.12 refresh the existing pack identities. No conversion format change; refresh the local deployment and reconnect, then verify the existing and newly spawned Cinter actors, movement, trade, and Arcade approach.

### Cinter body migration (Drop 118)

Essentials behavior 1.0.33, Resources 1.0.13, Test Grounds 1.0.13. Cinter uses movement 0.17, full scale 1.0 and the canonical two-block model under a revised client geometry binding. The existing storage bridge applies the matching body components once to each loaded Cinter and verifies native movement/scale before recording completion. No actor replacement or trade reset; unloaded Cinter actors migrate as their chunks load. Inspect `CINTERFORGE_CINTER_BODY_READY` in the BDS log, and `CINTER_PACK_VERIFIED` in CraftMaster output. Actual native rendering and saved-actor migration require live confirmation; if the client still displays the old model, remove only the obsolete cached Essentials resource pack in the client and reconnect. Do not replace a world solely for this update.
