# CinterForge CraftMaster — Your Minecraft World, Rediscovered

Every Minecraft world has a story. The first village you found, the castle you spent a month building, the chest full of diamonds you could swear was *right here somewhere*. CraftMaster Atlas brings those stories together in one interactive, searchable map.

Explore your terrain from above, find friends and villages, hunt for supplies, read signs and rediscover forgotten books — without having to wander through thousands of blocks first.

![CraftMaster Atlas showing a selected village, its boundary, players and searchable chest contents](images/atlas-village.png)

*The screenshots in this guide use Candlewood as an example Minecraft world. The same tools work with your own supported Java Edition saves.*

## Explore the live worlds

**Explore the live worlds:** [Explore CinterForge Test Grounds](https://cinterforge.ucreg.io/CinterForgeCraftMaster/Worlds/beta/CinterForge%20TestGrounds/Output/CinterForge%20TestGrounds.htm) · [Explore Candlewood](https://cinterforge.ucreg.io/CinterForgeCraftMaster/Worlds/beta/Candlewood/Output/Candlewood.htm).

Open either public Atlas in your browser to explore the saved world without launching Minecraft. Its download button retrieves the latest verified Java save ZIP for that publication channel, including portable CraftMaster maps and the published Bedrock export. Local serving caches and diagnostics are not included.

## Quick start

**Download CinterForge Terminal (public alpha):** [macOS — Apple silicon](https://cinterforge.ucreg.io/CinterForgeTerminal/Distribution/beta/CinterForgeTerminal-mac.dmg) · [Windows — x64](https://cinterforge.ucreg.io/CinterForgeTerminal/Distribution/beta/CinterForgeTerminal-win-msi.zip) · [Linux — x64](https://cinterforge.ucreg.io/CinterForgeTerminal/Distribution/beta/CinterForgeTerminal-linux.zip).

1. Open **CinterForge Terminal**.
2. At the terminal prompt, enter `craftmaster` followed by the name of your Minecraft Java world. For a name containing spaces, use quotation marks:

   ```sh
   craftmaster "My World"
   ```

3. CraftMaster checks the beta catalog, selects the world and opens the management report. Try `craftmaster Candlewood` or `craftmaster testgrounds` to install a published world. Open **Map** for a completed Atlas, or **Update for Bedrock** to generate or refresh it. Watch the terrain appear as the map tiles are generated.
4. Explore! Select a village, zoom into a favorite build, or search for a missing item.

Already have a map? Open it again and use **Update for Bedrock** in Terminal's world toolbar when you want to refresh its terrain and searchable world data. CraftMaster reuses existing map tiles where possible, updating changed regions rather than rebuilding everything on every visit.

The terrain, villages and searchable content are snapshots of saved Minecraft data. Save your changes in Minecraft before updating the terrain. Live player positions are a separate overlay on the managed Atlas; they do not regenerate the map.

### GPS — second-screen navigation

Open the hosted world's Atlas on your phone beside Minecraft. In **People / Places**, tap an online player (marked **Online**) to follow their character. The map centers on the player and follows live positions at approximately one-second intervals, retaining the current zoom. The People panel closes, and the header, footer, ordinary navigation buttons and side panels disappear. Only floating **+ / −** zoom buttons remain in the lower right. The main map follows the selected player and rotates heading-up as the character turns (the overview remains north-up); the existing overview shows the closest visible village name and a blue **You are here** dot at the actual live position. If the player has no live position or is outside the mapped area, the overview reports that instead of showing a misleading dot. The map-only layout fits portrait and landscape screens. Where a mapped dimension is available, following continues into that dimension. Use the floating zoom buttons or pinch to zoom without releasing GPS.

Tap the map once to release GPS, return to north-up, and restore the normal controls and status bar, which briefly displays **GPS off — released**. That tap does not copy a teleport command. Further terrain taps copy TP as before (desktop uses double-click). Tap another online player to follow them instead. If the position feed stops responding or a player leaves, GPS waits for a fresh position rather than claiming the stale marker is live. Saved positions remain available when a player is offline. The People list displays Online or Offline separately from the player name and retains assigned colors; bright pulsing filled map markers with a facing arrow identify online players, while hollow faded markers identify last known positions. An unavailable live feed shows Unknown, and a static map shows Saved, rather than claiming presence. Reduced-motion settings suppress marker pulsing and camera animation.

The live feed is available on the managed current-world Atlas, including its public read-only view; other managed worlds require administrator access. Standalone published map exports remain snapshots. Both managed Java and Bedrock are supported by the candidate implementation; actual native position sampling and iPhone acceptance must be verified on the host.

## Your world at a glance

The Atlas is divided into three areas:

| Area | What you'll find |
| --- | --- |
| Left panel | People and Places — your players and detected villages. |
| Center map | Interactive terrain, player markers, village boundaries and a miniature navigation map. |
| Right panel | Selected village information and searchable content across all ten indexed layers. |

On desktop, the world title includes the indexed villager population across detected villages, mapped Overworld bounding area (including unexplored gaps), and earliest recorded village discovery date. These are snapshot statistics; the discovery date is not the world creation date. Unknown data stays Unknown. The extra statistics are hidden on phones in both orientations, and the whole header remains hidden during GPS.

Drag the divider between the map and the right panel to make more room for your search results. Scroll the lists independently without moving the entire map. The bottom status bar reports map progress and coordinates.

### Explore all three dimensions

Use the dimension buttons at the top of the Atlas to switch between the **Overworld**, **Nether** and **The End**. Each dimension has its own terrain and miniature map. The dimension thumbnails become available as the corresponding maps are generated.

- **Pan:** drag the main map or use the four arrow buttons at the left of the bottom toolbar. Each click moves one quarter of the current view in that direction.
- **Zoom:** scroll over the terrain or use the **+** and **−** buttons to zoom around the center of the map.
- **Home:** click **Home** to fit the entire current dimension, just like Escape. This does not change the selected village or overlay layers.
- **Navigate:** click a location in the small map at the upper-left to center the main map there.
- **Locate:** click a player or village in the left panel to frame its position in the current dimension.
- **Coordinates:** hover over the map to see X, Y and Z in the status bar. Y is shown when terrain height is available.
- **Teleport:** double-click a terrain location on desktop, or single-tap terrain on a touch screen. Dragging, pinching and editing bounds do not copy. The status bar confirms a successful copy, with no dialog. If the terrain height is unavailable or the browser denies clipboard access, the status bar reports the failure instead of claiming success. Run the command in the corresponding Minecraft dimension.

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

In Edit mode, select a village and click **Edit bounds**. Enter the four integer coordinates and save. Alternatively, drag an edge or corner of the selected village on the main map; release to review the new coordinates in the same Save/Cancel dialog. Escape during a drag cancels the draft. The main outline, preview, area, and Village searches use the saved rectangle; expand it to include outlying structures and their indexed contents. **Reset to detected bounds** removes the manual override without changing the village name, color, or visibility. Overrides are saved with the existing world-local map annotations, keyed by dimension and bell location. The detected POI remains unchanged. A moved or removed bell may result in a new village identity; bounds do not migrate automatically. Shared/read-only maps display saved bounds but cannot change them.

The preview stays focused on the selected village while you explore elsewhere on the main map.

## Search your world

Ever lost a favorite tool in a storage room? Trying to remember what somebody wrote on a sign? The Atlas turns saved world content into a searchable collection.

Choose your search scope above the three tabs:

- **Village:** search the full vertical column of the selected village, including every indexed location from underground to the highest saved blocks. The X/Z boundaries are inclusive; Y never limits village membership.
- **World:** search the available indexed data across all three dimensions.

The overlay toolbar spans the bottom of Atlas, above the coordinate/status bar, and wraps on narrow windows. **Show all** / **Hide all** toggles every content layer. Toggle **Chests**, **Signs**, **Books**, **Terminals**, **Binders**, or **Cards** independently. Small, unlabeled color-coded squares mark indexed locations in the chosen scope: gold, cyan, pink, green, orange, and violet respectively. The converter reads actual mounted Terminals and tagged stored content. Missing indexes on older exports are shown dimmed and have an explanatory tooltip, not fabricated positions. The main map shows the current dimension; the village preview shows the selected village’s contents. The overlay is independent of search text, tab, filters and page. Locations sharing X/Z at different heights can overlap on the overhead map; search results retain the exact Y coordinate. Existing hidden-village behavior in View mode is preserved. Empty chests appear in the overlay after conversion with the updated exporter, but do not produce item-search hits.

Choose any of the ten content tabs. An empty search displays all matching records in the selected scope. Search is case-insensitive. Use **Filter** to refine the results; each tab has its own search and filter settings. The bottom navigation shows up to 20 results per page, with first, previous, next and last-page controls.

### Chests — the ultimate treasure hunt

Search by item name, such as `diamond`, `oak planks` or `iron ingot`. You can also search Minecraft item identifiers. The list displays the item name, its quantity at that chest location, its containing village (or a separately labeled nearby village if outside the bounds), the dimension and coordinates. Matching stacks at one chest are combined; items at separate locations remain separate results.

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

### CinterForge object layers

Graphic Novels, Collections and Magazine Racks have their own small overlay indicators in addition to ordinary Books, Chests, Signs, Terminals, Binders and Cards. World/Village scope uses the full saved vertical volume within the selected X/Z footprint. Layers for objects without a location index are marked unavailable; no example or invented positions are displayed. The authored Java artwork and empty Bedrock equivalents are documented in [the object resource pack](../../Builds/InteractiveFiction/Projects/STORY-CraftMaster-University/Data/java_object_resources/README.md).

### Find your CinterForge objects

Update the world to regenerate its POI index. Search and display all ten saved Java object layers: Chests, Signs, Books, Terminals, Cards, Binders, Graphic Novels, Collections, Magazine Racks, and CinterForge Arcades. Terminals and Arcades mark placed objects; Cinter and his egg are excluded. Tagged items in saved storage are indexed recursively (including Collection → Binder → Card), with their containing block coordinates, count, and nested slot path. The Graphic Novel tab searches the saved text and author. These indexes describe saved Java world data, not live Bedrock inventories.
