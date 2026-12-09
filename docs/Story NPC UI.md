# Story NPC UI

All authored People use one menu contract. A person without merchandise has Talk only; a seller has the items and prices from the existing authored merchandise catalog, followed by Talk. Menus are pages of up to five items, preserving the authored seller order. The menu is a view of stable Story, Person and Thing identities, not another inventory, merchant engine or achievement ledger. The player's balance, Card ownership and transaction eligibility must come from live state once connected. A missing custom-currency price is not silently converted to emeralds.

## Native UI adapters

- Java: `lifecycle/npc_ui.py` generates a native `minecraft:multi_action` dialog. `java_dialog` requires a trusted action binding for every button. It does not execute arbitrary author commands or grant permission to the player.
- Bedrock: `data/bedrock_status_bridge/scripts/npc_ui.js` renders an `ActionFormData` menu and passes only stable IDs and the selected intent to a supplied dispatcher. A missing dispatcher is an error. The form never modifies inventory or awards points. The Essentials pack depends on stable `@minecraft/server-ui` 2.0.0.
- Local Story preview sessions expose `story-npc-menu` with a session token, `character` ID and optional `page`. This returns the menu descriptor and is explicitly not Minecraft-bound.

## Native UI inspection (read-only)

From the CraftMaster repository with the project under `Builds/InteractiveFiction/Projects`, generate the console command for an online player:

```sh
./Cinter npc preview java STORY-Lets-All-Go-to-the-Lobby cinter PlayerName
./Cinter npc preview bedrock STORY-Lets-All-Go-to-the-Lobby cinter "Player Name"
```

Submit the resulting single command in the appropriate server's administrative console. Java uses `dialog show`; Bedrock uses a server-only `cinter:npc_ui_preview` script event. Bedrock needs the updated Essentials pack. The preview displays authored menu labels and explicitly reports that gameplay actions are not connected. It does not award the Person Card, buy items, open a simulated dialogue or change world state. For a multi-page catalog, append the requested page number to the preview command. Preview page buttons do not navigate automatically; production page intents must be bound by the live dispatcher.

## Remaining live integration

Bind actual authored villager interactions to the shared native menu; connect Talk to the existing story-owned RiveScript dialogue runtime with live player context and Buy to an authoritative inventory transaction; supply real item artwork, player balance and Card status once the resource/collection bindings exist. Validate that a player remains eligible to act after a menu opens. Keep vanilla villager behavior unchanged until these live bindings exist. Award achievements independently of purchases or opening a preview, and put Cards into the personal Story Binder through the existing collection infrastructure. No Lobby-specific runtime code.

Native installed Java/Bedrock rendering and interaction acceptance remain required. Source fixture tests are not live Minecraft acceptance.

## Story-owned native item resources

The existing `Data/item-artwork.json` registry binds an authored Thing ID to its Java carrier (`java_item`), model (`java_model`), canonical PNG (`texture`), Bedrock native item (`bedrock_item`) and icon (`bedrock_icon`). Java uses the exact Story and Thing identity in `minecraft:custom_data`; an ordinary vanilla carrier is not the story item. Bedrock uses the authored native item identifier. The standalone packs belong to the selected story, not the global Essentials pack. A new story's exported Bedrock pack UUIDs are deterministic for its Story ID. Only one story's custom-item pack should be active per world until cross-story item namespace isolation is implemented.

`./Cinter build story-packs <STORY-id>` exports `JavaResources.zip`, `BedrockBehavior.mcpack`, `BedrockResources.mcpack`, and `ItemBindings.json` to the project's `Source/Intermediates/Minecraft/`. The Bedrock icons are derived byte-for-byte from the Java artwork. It is an explicit pack export, not automatic installation or live world mutation. The authored Bedrock behavior and resource manifests and Java model/atlas files are validated before export. The resulting receipt identifies the real item predicates and archives; the runtime must verify the active pack bindings before using them.

`project_purchase_binding` resolves the seller's authored listing and its explicitly declared `currency_id`, and refuses a missing or contradictory pack binding. For Java, a PDF-backed Graphic Novel uses the existing shared book model, stable Story/Thing identity and content hash; rack stock and vendor purchases use the same book stack. Bedrock PDF-backed purchase binding remains unsupported and fails closed. It is limited to explicitly bound story items and shared PDF-backed books; the existing CraftU vanilla trade implementation is unchanged. It does not execute a transaction or make purchases available in the live dialog. A real handler must revalidate proximity, stock, inventory, active story and pack state, then perform the transaction using the canonical command adapter. Scoring remains based on possession, not this purchase request.

### Installing the Story item packs into a world

With the Java world stopped, run `./Cinter story attach <STORY-id> <Java-save-folder> [x y z]` from CraftMaster. An unbound world requires an explicit construction origin; a bound world reuses its existing origin and rejects a different Story. This exports the item packs and stores the portable archive at `CinterForge/StoryPacks.zip` beside `WorldDesign.json` in the Java save. It does not construct terrain, spawn entities or start a game.

On Java server startup the Story resource archive is merged into the served Essentials resource pack, preserving unrelated Essentials assets. Bedrock hosting installs the Story behavior and resource packs independently of optional Add-Ons. The full Java save publication includes the binding and Story archive; a standalone `.mcworld` export alone is not yet verified to include them. If Story resources cannot be resolved, hosting reports the problem and continues without installing the new resources. The shared Bedrock installer must be included in the rebuilt Server runtime before testing Terminal hosting.

This command is an explicit stopped-world operation; automatic construction, NPC transactions, personal collection, and Arcade/Map interactions remain separate runtime work.

## December 4, 2026 — CraftMaster Runtime SDK

The installed Terminal documentation `CinterForge CraftMaster Runtime SDK.md` supersedes the previous nine-file event draft. See that reference for the eleven public events, thirteen object templates, vanilla custom-dialog DEBUG return path, command events, supported runtime operations and live JavaScript reload. Build and Run targets the exact bound Java owner without restart, with a single success message. Native object coverage and full live acceptance remain outstanding. Content refresh and construction remain separate operations; never reset a save for a script edit.

## Bedrock baseline acceptance

CraftMaster-hosted Bedrock conversions use the saved Java gamerules at server
startup (including the Java 26.1+ `data/minecraft/game_rules.dat` file). Only
shared native gamerules are transferred; missing values are not invented. Java
structure generation and individual Java-only spawning rules require separate
conversion support. Legacy frozen daylight time is transferred when available;
modern world-clock time and the exported archive metadata still require parity.
The Bedrock native Story score sidebar displays the committed score, not the
formatted Java SDK HUD. Player game reset and native object presentation remain
separate acceptance items.
