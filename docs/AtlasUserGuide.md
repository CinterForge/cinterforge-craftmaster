# CinterForge CraftMaster — Your Minecraft World, Rediscovered

Every Minecraft world has a story. The first village you found, the castle you spent a month building, the chest full of diamonds you could swear was *right here somewhere*. CraftMaster Atlas brings those stories together in one interactive, searchable map.

Explore your terrain from above, find friends and villages, hunt for supplies, read signs and rediscover forgotten books — without having to wander through thousands of blocks first.

![CraftMaster Atlas showing a selected village, its boundary, players and searchable chest contents](images/atlas-village.png)

*The screenshots in this guide use Candlewood as an example Minecraft world. The same tools work with your own supported Java Edition saves.*

## Quick start

1. Open **CinterForge Terminal**.
2. At the terminal prompt, enter `craftmaster` followed by the name of your Minecraft Java world. For a name containing spaces, use quotation marks:

   ```sh
   craftmaster "My World"
   ```

3. CraftMaster opens an interactive map tab and processes the world. Watch the terrain appear as the map tiles are generated.
4. Explore! Select a village, zoom into a favorite build, or search for a missing item.

Already have a map? Open it again and use **Update for Bedrock** in Terminal's world toolbar when you want to refresh its terrain and searchable world data. CraftMaster reuses existing map tiles where possible, updating changed regions rather than rebuilding everything on every visit.

The map is a snapshot of saved Minecraft data, not a live tracker of every movement or inventory change. Save your changes in Minecraft before updating.

## Your world at a glance

The Atlas is divided into three areas:

| Area | What you'll find |
| --- | --- |
| Left panel | People and Places — your players and detected villages. |
| Center map | Interactive terrain, player markers, village boundaries and a miniature navigation map. |
| Right panel | Selected village information and searchable Chests, Signs and Books. |

Drag the divider between the map and the right panel to make more room for your search results. Scroll the lists independently without moving the entire map. The bottom status bar reports map progress and coordinates.

### Explore all three dimensions

Use the dimension buttons at the top of the Atlas to switch between the **Overworld**, **Nether** and **The End**. Each dimension has its own terrain and miniature map. The dimension thumbnails become available as the corresponding maps are generated.

- **Pan:** drag the main map to move around.
- **Zoom:** scroll over the terrain to zoom in or out.
- **Navigate:** click a location in the small map at the upper-left to center the main map there.
- **Locate:** click a player or village in the left panel to frame its position in the current dimension.
- **Coordinates:** hover over the map to see X, Y and Z in the status bar. Y is shown when terrain height is available.
- **Teleport:** double-click a terrain location to copy a teleport command when its height is known. Run that command in the corresponding Minecraft dimension.

The ungenerated areas blend into the parchment background rather than appearing as black borders. Zoom in close and follow the rivers, roads and buildings you recognize from your adventures.

During processing, **Follow active** (when available) lets you follow the dimension currently being converted.

## People — where did everyone go?

The People list shows discovered player records, with a player name or identifier, a numbered color marker and a skin portrait when available.

Each marker represents the player's **last saved position**. Select a player to zoom to that location. If the player is in another dimension, switch to that dimension first. A player without saved position information cannot be located on the map.

The number in the list matches the number on the map. Reordering players in Edit mode changes their display numbers, while their assigned colors stay with them.

## Places — discover your villages

CraftMaster detects villages in the world and outlines them on the map. Village names may come from discovered signs, existing world data or automatically generated names, and you can give them your own names in Edit mode.

Select a village in the Places list to zoom to it. The right panel also displays:

- **Village name** — the selected village's name.
- **Village preview** — a separate miniature map framed around the village, with its colored boundary clearly outlined and surrounding terrain visible.
- **Population** — the detected villager count.
- **Area** — the village's bounding-box footprint in square meters, not the sum of its building footprints.
- **Discovered** — the date CraftMaster first recorded the village, not its historical founding date. Older records may initially show Unknown.

- **Bounds** — inclusive North (minimum Z), South (maximum Z), West (minimum X), and East (maximum X) block coordinates.

In Edit mode, select a village and click **Edit bounds**. Enter the four integer coordinates and save. The main outline, preview, area, and Village searches use the saved rectangle; expand it to include outlying structures and their indexed contents. **Reset to detected bounds** removes the manual override without changing the village name, color, or visibility. Overrides are saved with the existing world-local map annotations, keyed by dimension and bell location. The detected POI remains unchanged. A moved or removed bell may result in a new village identity; bounds do not migrate automatically. Shared/read-only maps display saved bounds but cannot change them.

The preview stays focused on the selected village while you explore elsewhere on the main map.

## Search your world

Ever lost a favorite tool in a storage room? Trying to remember what somebody wrote on a sign? The Atlas turns saved world content into a searchable collection.

Choose your search scope above the three tabs:

- **Village:** search within the selected village's bounds.
- **World:** search the available indexed data across all three dimensions.

Choose **Chests**, **Signs** or **Books**. An empty search displays all matching records in the selected scope. Search is case-insensitive. Use **Filter** to refine the results; each tab has its own search and filter settings. The bottom navigation shows up to 20 results per page, with first, previous, next and last-page controls.

### Chests — the ultimate treasure hunt

Search by item name, such as `diamond`, `oak planks` or `iron ingot`. You can also search Minecraft item identifiers. The list displays the item name, its quantity at that chest location, the closest known village, the dimension and coordinates. Matching stacks at one chest are combined; items at separate locations remain separate results.

Use **Filter** to select a dimension or set a minimum item count per chest. For example, search for `iron ingot` and set the minimum count to `32` to find bigger supplies.

Click **Go to Map** to jump to a result, or **Copy TP** to copy a dimension-aware Java Edition teleport command.

### Signs — rediscover the messages left behind

![World-wide sign search with four-line sign cards and map navigation controls](images/atlas-signs.png)

Search the saved sign text — a place name, a road marker, a warning, or a friend's message. Signs are displayed in a two-column grid, with four lines of text on a wooden background, along with their locations.

Use **Filter** to choose a dimension or switch from **All signs** to **With text** to leave empty signs out of the results. Try searching for `treasure`, `welcome` or the name of a favorite landmark.

Each sign has **Go to Map** and **Copy TP**, making it easy to find the original in Minecraft.

### Books — uncover the stories in your world

![Books tab showing discovered book titles, their locations and navigation controls](images/atlas-books.png)

Find written stories, journals and notes by searching book text or titles. Click a title to open the book reader and read its indexed contents, including the author when recorded. Books without a title appear as **Untitled book**.

Use **Filter** to search by author or narrow the results to a dimension. CraftMaster indexes supported saved books in locations such as chests, barrels and lecterns; it is not an inventory of every book a player may be carrying.

If an older map has no book index yet, update the world to populate it.

### From search result to adventure

**Go to Map** moves the Atlas to the result's coordinates, switching dimensions when needed. It does not move your Minecraft character.

**Copy TP** copies a Java Edition command similar to:

```mcfunction
/execute in minecraft:overworld run tp @s 120 64 -250
```

Paste it into Minecraft chat when you have permission to teleport. The coordinates refer to the indexed object and may be inside a chest, wall or other obstacle. Check the destination and adjust the coordinates to a safe nearby position if necessary. The Atlas does not guarantee a safe landing or execute the command for you.

## Make the map your own

![Atlas in Edit mode showing player reorder handles, color controls, Reset Spawn, Delete and village visibility controls](images/atlas-edit.png)

The Atlas opens in View mode, so you can explore without accidentally changing things. For a verified local Java save in Terminal, click **Edit** at the top-right to reveal the editing controls. Click **Done** when finished to return to View mode.

### Organize your People and Places

| Control | People | Places |
| --- | --- | --- |
| Drag handle | Reorder players and renumber markers | Reorder villages |
| Color swatch | Change player marker color | Change village color |
| Edit | — | Rename a village |
| Hide / Show | — | Control village visibility in View mode |
| Reset Spawn | Return a player to the initial world spawn | — |
| Delete | Remove a player's saved world records | — |

Drag the reorder handle up or down. You can also focus it and use the Up and Down arrow keys. Choose a color that makes a player or village easy to spot. To rename a village, click its **Edit** button and save the new name.

Order, colors, names and visibility are saved with the world. Done hides the controls; it is not a separate Save or Undo button.

### Hide places from view

Want to keep the map focused on your favorite villages? Use **Hide** beside a place in Edit mode. In View mode the hidden village disappears from the Places list and map annotations, and chest items, signs and books inside its bounds are excluded from search results and counts. The surrounding terrain itself is still visible.

Return to Edit mode to see hidden places and their searchable content, and use **Show** to bring a village back. Hiding is a presentation preference, not a security feature or deletion of world content.

### Manage players in a local world

> **Important:** Reset Spawn and Delete modify the actual Java Edition save. Close the world in Minecraft and stop any active conversion or server using the world before editing. Keep a backup of your save and confirm that you selected the right player.

**Reset Spawn** returns the selected player's saved position to the initial world spawn in the Overworld and clears their personal bed or respawn-anchor location. Inventory, experience and other progress are retained.

**Delete** removes the selected player's saved player data, statistics and advancements from the Java world. It is not a ban or removal of that person's Minecraft account. If they join again, Minecraft can create a new player record. The operation requires confirmation.

CraftMaster keeps recovery copies of affected records under the local save's `CinterForge/Diagnostics` directory. These are not a substitute for a full world backup. There is no automatic Undo button for these operations.

If you also play a generated Bedrock version, use **Update for Bedrock** to propagate the Java-derived changes. Editing the Java save does not directly modify a running Bedrock server's player records.

## Explore shared maps

Published Atlas maps are read-only: explore the terrain, villages and players, search the indexed content and read books without access to the original local Java save. Edit controls are available only when Terminal has verified an editable local Java save. The standalone preview is read-only.

## A few tips before your next adventure

| If you want to… | Try this |
| --- | --- |
| Find a missing supply | World → Chests → search its item name. |
| Find an old message | World → Signs → search a word you remember. |
| Read a discovered journal | Books → click the title. |
| Explore the area around your village | Select it, then pan or zoom the main map. |
| Hide a village from search and map annotations | Edit → Hide → Done. |
| See changes made since your last map update | Save your world in Minecraft, then refresh with Update for Bedrock. |
| Locate a player in another dimension | Switch dimensions and select their name. |

**Your world is full of discoveries. CraftMaster Atlas helps you find them again.**
