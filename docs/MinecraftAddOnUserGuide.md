# CinterForge Minecraft Add-On — Player's Guide

Turn a Minecraft world into a place filled with stories, collectible artwork, useful objects and interactive displays. CinterForge adds six kinds of objects that connect the world you build in **Minecraft Java Edition** with the enhanced experience you can play in **Minecraft Bedrock Edition** through CraftMaster.

The idea is simple: build and organize your world in Java, then use CraftMaster to bring the same world and its content to life in Bedrock. A village might have a public Terminal with a map of the surrounding area, a shop stocked with collectible Cards, and a reading room with Graphic Novels and Binders.

> **Availability:** Drop 90 adds placed Collection and Magazine Rack display facades, Cinter, his CinterForge workbench and his spawn egg. The original item textures and native container mechanics are retained. Native acceptance of these new objects is pending. Payload authoring, custom object indexing and conversion, and enhanced Bedrock interactions remain future work.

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

### Try the objects in Test Grounds

1. Start CraftMaster management, select your designated disposable CinterForge TestGrounds save, enable the **Java Test Grounds** checkbox, then click **Start Java**. Wait for **Java Test Grounds ready**. Join it with the pinned Java 26.3 client in Creative mode; returning players are also switched to Creative and spawn protection is disabled for the fixture session. Accept the required server resource pack; Minecraft downloads the current artwork itself. A second manual installation is unnecessary. Server resource packs must be Enabled or Prompt in the multiplayer entry.
2. At the spawn showroom, inspect the eight sized oak walls plus a recessed demonstration wall, each with a mounted Terminal. The chest at `(4, surface Y, -5)` holds one legal stack of each of the 15 test item types, including Cinter eggs and CinterForge workbenches, plus 64 emeralds. Beside it are a Collection with 27 Binders, each containing 64 test Cards (1,728 total), and a Magazine Rack with six Graphic Novels. Custom display facades cover the native blocks. Cinter and his workbench stand beside the containers. Each enabled start clears and reconstructs the whole original radius-32 test disk, including ground, support and perimeter. Players are not killed; normal saves cannot enable the reset.
3. In the management report click **Op Java Player** and enter your exact Java player name. Use only a trusted management network. Open Minecraft chat and run `/function cinterforge:give/all` to receive one of each of the five content objects and all eight Terminal sizes, plus Cinter’s spawn egg and his CinterForge workbench. Use `/function cinterforge:give/card` again for extra Cards, or `/function cinterforge:give/graphic_novel` for more novels. These are empty/test items, not imported authored content.
4. Open the Graphic Novel as a written book. Use the Binder like a native Bundle; insert Cards and retrieve them. Place the Collection (native Shulker Box) and put Binders inside. Place the Magazine Rack (native Chiseled Bookshelf) and insert Graphic Novels in its six slots. Their custom display facades track Binder count (up to four visible spines) and the six independent Rack slots. The Shulker Box opening animation may expose its native lid. If an automatic placement misses, aim at the tagged block and use `/function cinterforge:visual/attach`.
5. Build a solid vertical wall with enough clear space in front. Hold a matching Terminal item, stand in the air cell at the lower-right corner of the intended screen and face the wall straight on. For example, `/function cinterforge:terminal/place/sm` attempts to mount a 2 × 1 screen, extending to your left and upwards. Use `1`, `2`, `3`, `4`, `sm`, `med`, `lg` or `xl` for the other sizes. You can also use `/execute positioned X Y Z run function cinterforge:terminal/place/sm` at exact block coordinates while facing the wall. A successful mount consumes one item from the held stack. This prototype requires separation from other Terminals, and supports placement against non-air backing blocks. To retrieve a nearby matching size, use `/function cinterforge:terminal/remove/sm` (choose the size carefully: it removes the nearest matching display within eight blocks). Native right-click Terminal mounting is not implemented yet.
6. Stop Java normally, restart it and reconnect. Enabled Test Grounds resets every time. Disable the flag to test persistence. Ordinary worlds retain their objects and terrain. The old standalone Bedrock fixture generator is no longer enabled. Do not convert these test objects expecting enhanced Bedrock equivalents yet; lossless custom-object conversion is still pending.

### Place Cinter in Candlewood

Start Candlewood normally, with Test Grounds unavailable. After granting yourself operator access, run `/function cinterforge:give/cinter_spawn_egg` and `/function cinterforge:give/cinterforge`. Right-click the ground with the egg where you want Cinter. He walks using native villager AI, trades through the native interface, and offers all 13 original items plus spawn eggs and workbenches for emeralds. Place an unclaimed CinterForge workstation nearby on accessible ground. Its native Lectern backing lets Cinter claim it and walk to it during normal villager working hours. Keep the path clear; he still roams and follows the normal villager schedule. The existing five-block trade replenishment also remains. Vanilla librarians can claim the cabinet and Cinter can claim ordinary lecterns, so use a dedicated shop if you want a particular pairing. No vanilla profession or workstation appearance is replaced. His blue-skinned, orange-hatted visible model follows his movement and orientation, but is an item-display companion rather than a native animated entity model. Enclose him in a shop if you want him to stay there. The workstation is a two-block-tall retro arcade cabinet with a custom model, CinterForge logo screen, marquee and controls. Leave the block above clear when placing it. Its native Lectern base and reserved invisible upper collision block are managed as one display; break the base to remove it. If the upper space is occupied, the tagged base remains and can be repaired after clearing the obstruction with `/function cinterforge:visual/attach`. It uses the existing librarian POI, not a new registered profession. An empty, tagged legacy Dropper base upgrades automatically when its display updates; any old base with stored items or a pending loot table is left intact. Ordinary worlds are not reset.

The resource pack is served from the Java host on a dynamically allocated HTTP port for the life of the server. LAN clients must be able to reach that port as well as the Minecraft game port. An existing unrelated server resource pack is not silently overwritten; it must be deliberately merged first. The world data pack is installed with other data packs preserved. If you previously explicitly disabled the CinterForge data pack, re-enable `file/CinterForgeEssentials.zip` using Minecraft's native `/datapack enable` command.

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

| Feature | Current Drop 84 status |
| --- | --- |
| Existing Bedrock Terminal | Existing placement, command and display implementation; standalone map and story acceptance still pending. |
| Java object artwork | Included for all six object types and eight Terminal sizes; native visual acceptance pending. |
| Java data and resource packs | Automatic installation and required HTTP download; typed test-item commands and command-based Terminal placement; actual native acceptance pending. |
| Java storage blocks | Native place/open/store behavior; custom placed appearance and occupancy synchronization pending. |
| Bedrock Graphic Novel, Card and Binder | Basic inert item definitions; no enhanced reading or inventory functionality yet. |
| Bedrock Collection and Magazine Rack | Empty block definitions; no functional storage or occupied-slot synchronization yet. |
| Java-to-Bedrock conversion of custom objects | Not implemented; existing native conversion remains unchanged. |
| Atlas village bounds and overlays | Existing coordinate editing, new drag editing and overlay controls; native visual acceptance pending. Custom content location indexes are pending. |

Use the Test Grounds instructions above for the first native Java acceptance. The [resource pack specifications](../data/java_object_resources/README.md) describe the model assets. Full PDF/Card identity, lossless conversion and the enhanced Bedrock experience are not yet implemented; do not use valuable content for this test.

**Build in Java. Discover with Atlas. Play in Bedrock.**

### Drop 99 conversion status

Atlas indexes saved Java custom objects and nested inventories. Native Bedrock conversion now has initial block entity (storage/signs) and actor serialization for common vanilla types, and entity-region changes invalidate conversion reuse. Warnings in the map state log identify unsupported actor/block entity types, incomplete metadata, nested content, and passenger links. This is an initial conversion implementation, not complete edition parity: native save loading, object-specific state, nested Bedrock inventory semantics, functional converted Terminals, placed custom blocks, and the Cinter UCI entity require further implementation or verification. Keep the Java source world.
