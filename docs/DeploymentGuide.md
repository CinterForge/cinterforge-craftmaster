# CinterForge CraftMaster — Deployment Guide

**Purpose:** Deploy an existing native Linux CraftMaster release to a hosted server, operate Java and Bedrock worlds in its browser report, move complete worlds between local and remote saves, and publish a discoverable DNS name and illustrated world listing.

## 1. Configure a VPS

Use an already provisioned Ubuntu/Debian x86-64 systemd VPS (Python 3.11+). InterServer is one provider; there is no vendor-specific deployment API. Keep credentials in the existing local `~/cfdev/config.json` (owner-only permissions). Merge the following members into the existing JSON; retain the existing Cloudflare R2 provider settings. Replace placeholders. Accept both Minecraft EULAs only after agreeing to them.

```json
{
  "deployments": {
    "interserver": {
      "provider": "interserver",
      "host": "162.35.53.75",
      "publicHost": "candlewood.ucreg.io",
      "sshUser": "root",
      "sshPort": 22,
      "sshPassword": "YOUR_VPS_PASSWORD",
      "platform": "linux",
      "architecture": "x86_64",
      "installRoot": "/opt/cinterforge",
      "dataRoot": "/srv/cinterforge",
      "sourceChannel": "beta",
      "buildSource": "cloudflare",
      "worlds": ["Candlewood"],
      "acceptJavaEula": true,
      "acceptBedrockEula": true,
      "javaMemoryMiB": 2048
    }
  },
  "deploymentDns": {
    "zone": "ucreg.io",
    "zoneId": "CLOUDFLARE_ZONE_ID",
    "apiToken": "CLOUDFLARE_DNS_EDIT_TOKEN"
  }
}
```

- `host` is the real VPS IPv4 address for SSH and DNS registration. `publicHost` is the stable address used for Java resource packs and the management URL. It can be the IP or an explicit DNS name. For Candlewood the example uses the desired name. A DNS name is registered when its matching configured world is published. Use the IP if you intend to remove the alias while continuing to host Java.
- The deployment target name (`interserver`) selects the host, not the software version or world. Add other targets with unique names, their own addresses and credentials. A VPS runs one CraftMaster management service with one Java and one Bedrock hosting slot.
- Password authentication is unattended on macOS/Linux with OpenSSH 8.4+. Optional `sshKey` instead of `sshPassword` supports existing keys. Verify the VPS SSH host fingerprint once using `ssh root@162.35.53.75`; then enter `exit`. Host identity verification is distinct from client authentication.
- `buildSource` selects `cloudflare` (already published Linux package, downloaded by VPS from `sourceChannel`) or `stage` (existing verified local Linux Stage). `sourceChannel` selects `beta` or `release`; published Server dependency acquisition retains its existing pins. `worlds` lists exact names to acquire from the selected public world catalog during Setup. Use `[]` when pushing a local-only world.
- `deploymentDns` is optional; omit it to deploy with an IP without automatic public discovery. The token needs DNS Edit for the specified zone, and existing R2 credentials need read/write access to bucket `cinterforge`. `zoneId` and `apiToken` may fall back to the existing R2 provider's `cache_zone_id` and `cache_api_token` **only if those authorize the same zone and DNS operations**. No credentials are uploaded to the VPS or discovery catalog.
- `javaMemoryMiB` is the Java heap, not total VPS memory. Size it and disk capacity for both servers, conversion, downloads and backups. Review the [Minecraft EULA](https://www.minecraft.net/en-us/eula) and [privacy policy](https://www.minecraft.net/en-us/privacy).

## 2. Install or update the server

From the `cinterforge-craftmaster` checkout:

```sh
./Cinter setup interserver
./Cinter publish interserver
```

Setup installs the native prerequisites and configured published worlds if absent. It never overwrites existing edited saves. Publish installs the selected verified Linux package and enables/restarts the systemd service, preserving persistent worlds and attempting rollback on startup failure. It does not compile or run conversion acceptance. The combined existing deployment command is `./Cinter all linux publish interserver` (remote Setup then Publish; no local build or test). Use standalone Publish for routine updates to a prepared server.

`buildSource: "cloudflare"` deploys the existing release, not unpublished local changes. For new UI or executable source changes not yet in Cloudflare, create the current Linux Stage using `./Cinter build linux` and `./Cinter stage linux` as needed (Setup if missing), select `buildSource: "stage"`, and Publish. The regular Cloudflare product release lifecycle and explicit tests still retain their normal acceptance requirements. Do not expect an older published package to contain newly authored UI controls.

Successful application publication opens the report in the default browser. The direct fallback is `http://162.35.53.75:20330/`. For the example DNS alias use `http://candlewood.ucreg.io:20330/` after DNS propagation. No SSH tunnel or local Python web server is necessary. The report is HTTP, not HTTPS; DNS registration does not install TLS certificates.

## 3. Network access

| Service | Port/protocol |
|---|---|
| CinterForge HTTP service range (including CraftMaster 20330 and Java resource packs 20331) | TCP 20300–20399 |
| Minecraft Java | TCP 25565 |
| Minecraft Bedrock | TCP and UDP 19132; default UDP gameplay allocation |

Publish adds these allow rules when UFW is installed. Native VPS Bedrock starts set `transport=nethernet`, `server-port=19132`, and an empty `server-ip` (all interfaces), preserving unrelated settings. No custom UDP range or public-IP mapping is imposed; by default the server chooses ephemeral UDP ports. Preserve any existing explicit `server-udp-ports` setting and ensure the corresponding firewall rules match if one is configured. Allow outbound UDP and return traffic. See [Mojang's current setup guide](https://help.minecraft.net/hc/en-us/articles/49914677714957). If Terracotta persists, inspect the actual startup logs, TCP listener and provider/host firewall. Publish does not enable UFW, change unrelated rules, or control the provider firewall. Management listens on all IPv4 interfaces, with the existing same-origin write checks but **no login or authorization boundary against Internet visitors**. If reachable publicly, anyone who can access the report may operate the game servers and edit Atlas. Use network access control or externally managed authentication if required; no new authentication system is installed. Do not expose credentials in URLs. Restrict SSH root/password access appropriately.

## 4. Deploy and edit worlds

| Action | Command or control |
|---|---|
| Acquire published world | Add name to `worlds`, then `./Cinter setup interserver` |
| Push current local world | `./Cinter publish world Candlewood interserver` |
| Retrieve entire remote world | `./Cinter setup worlds interserver Candlewood` |
| Publish standalone read-only Atlas snapshot | `./Cinter publish atlas Candlewood interserver` |
| Open management | Browse the host report, select Candlewood |
| Collaboratively edit | Start Java; connect at `candlewood.ucreg.io:25565` |
| Convert on VPS | Stop both servers, select **Update for Bedrock** |
| Serve Bedrock | Confirm conversion replacement when prompted; Start Bedrock; connect at `candlewood.ucreg.io:19132` |

Close local Minecraft before pushing its save. World upload installs a new world without stopping either remote game or the management service. Replacement of an existing world checks that neither edition is hosting that specific world, both before upload and again at commit. The running management controller must support the world-transfer guard for existing-world replacement; a new world can be added even to an older controller. Retrieval, replacing a conversion and updating application software retain their existing stop requirements. Java is authoritative for collaborative edits. Bedrock runs from the one world-local playable directory using the validated direct server-world reference. The converter still owns its existing incremental working data, Atlas and `.mcworld` artifacts; the playable LevelDB is not copied again for hosting. Bedrock gameplay is retained separately; it is not merged back into Java automatically.

Transfers include all world-local CinterForge content, maps, annotations, portable objects, packs and playable Bedrock data. They use full verified ZIP snapshots with progress. Conflicting local/remote revisions are refused; no last-writer-wins. Retrieval writes into the platform's Java saves folder. Backups preserve the replaced directory. To work locally, retrieve, edit in Java, close the game, then push the edited save back. Stop only remote servers hosting the target world before pushing it again. New or inactive worlds do not interrupt unrelated gameplay. Upload refreshes the report inventory, but does not select, start or convert the world. To resolve conflicting edits, keep a separate backup and reconcile manually rather than forcing an overwrite. Untracked worlds must be retrieved before replacing them.

## 5. Public DNS and deployed-world directory

When `deploymentDns` is configured, Publish registers the configured worlds after successful application deployment, and Publish World registers the explicitly pushed world. The registry reads the hosted report and copies its existing thumbnail into the public R2 bucket (HTTPS directory pages cannot reliably load HTTP VPS images directly). It uses the hosted Atlas URL if ready. No new world rendering or world archive is needed for this discovery operation.

```sh
# Register/refresh an already-hosted world, including updated Atlas link/thumbnail.
./Cinter publish domain Candlewood interserver
# Remove a single world's mapping and directory entry.
./Cinter unpublish world Candlewood interserver
# Remove every registered world for this named deployment.
./Cinter unpublish interserver
```

Names use lowercase ASCII letters, numbers and hyphens, e.g. `candlewood.ucreg.io`. Automatic allocation uses the world's short slug, then a stable eight-character identity suffix if occupied. Explicit matching `publicHost` names must be available or already owned by the deployment. Existing unrelated DNS records are not changed. The same registered world reuses its alias; changing its IP or explicit alias requires unpublishing first. All records are DNS-only A records, not Cloudflare-proxied, so Minecraft and 203xx ports connect directly to the VPS. No CNAME or proxy is substituted. DNS propagation can delay first access.

Public bucket `cinterforge`, dedicated prefix `CinterForgeCraftMaster/Deployments/`:

- Directory: `https://cinterforge.ucreg.io/CinterForgeCraftMaster/Deployments/index.html`
- Registry: `https://cinterforge.ucreg.io/CinterForgeCraftMaster/Deployments/deployed_worlds.json`
- Thumbnails: `thumbs/` (content-versioned existing hosted thumbnails; no image means fallback card).

The responsive directory reads the JSON registry, offers search, Atlas and report links, and small Java/Bedrock address-copy controls. Listing means deployed, not currently running. Worlds on a single host share the fixed game ports; the management report selects which world is running. The directory is public and intentionally exposes hostnames, game addresses, and report/Atlas links. Register only worlds intended for discovery. The registry does not contain passwords, key paths or local world paths. The map link opens the hosted viewer, which may have edit controls. Registry writes use conditional R2 updates to avoid losing concurrent changes; retry a conflicting registration. DNS and R2 are separate services, so if one operation fails after the other succeeds, rerun the same command to reconcile. Unpublish removes only owned DNS records and registry entries, not worlds, application, systemd service, firewall rules, Cloudflare world downloads, or unrelated records. Versioned thumbnail objects may remain unreferenced; unpublish is not secure data erasure. The raw VPS IP remains accessible.

### Discord and social previews

Publish Domain captures the **current world card in the actual CraftMaster report**, or its first world card if no world is selected (Java cards precede Bedrock cards), using the report's authored WorldCard artwork, live inventory and existing world icon. A temporary headless Chrome, Chromium, Edge or Brave on the macOS/Linux publisher renders the existing report HTML/CSS/JS. No browser is installed automatically, no browser or new credentials are needed on the VPS, and no world conversion or transfer occurs. If no supported browser is available, normal registration continues and a preview warning is logged.

After installing this controller update, run `./Cinter publish domain Candlewood interserver` to refresh the HTTPS card and share page without stopping Minecraft. The printed `Discord share:` URL (also in `deployed_worlds.json` as `shareUrl`) points to the current content-versioned image and a clickable report link. This is the reliable fallback if a crawler cannot access direct HTTP on port 20330. Re-run Publish Domain after changing the current world or thumbnail; this is a publication snapshot, not continuous background monitoring.

To add Open Graph metadata to the direct VPS report itself, stop both game servers and run `./Cinter publish interserver` once with the existing Stage or Cloudflare package. The controller supplies the metadata around the existing staged viewer; no Build, Stage, Test, world transfer or new TLS configuration is necessary. Discord can cache old direct URL previews or decline nonstandard ports, so use the printed HTTPS share URL if necessary. Unpublishing the DNS alias removes its share page and registry entry; previously published card image objects may remain unreferenced, just like versioned thumbnails.

## 6. Troubleshooting and verification

- `Host key verification failed`: verify the VPS fingerprint once as described above. No client key is required for password mode.
- `Permission denied`: verify the configured SSH password and server's password login policy.
- If the report cannot be reached, check `ssh root@162.35.53.75 'systemctl status cinterforge-craftmaster; ss -ltn; df -h; free -h'` and provider firewall rules. For service logs: `ssh root@162.35.53.75 'journalctl -u cinterforge-craftmaster -n 100 --no-pager'`.
- If DNS registration fails, verify zone ID, DNS Edit token, R2 provider credentials, and collisions. After correcting the problem, use Publish Domain; do not re-upload the world unnecessarily.
- `./Cinter test interserver` is an explicit optional native deployment test; routine VPS Publish does not invoke it. Use disposable TestGrounds for real client validation. No test output is a substitute for successful Java and Bedrock client connections.

**Status:** Drop 131 live log confirmed Ubuntu setup, Cloudflare Candlewood acquisition, Linux package deployment and management readiness (one Java world, zero Bedrock worlds). Drop 132 changes direct HTTP access, deployment source selection and DNS/directory management. Those new paths still require live VPS and Cloudflare acceptance; this guide describes the new candidate, not proof they have already been deployed.

## Live server resources

The main CraftMaster report now includes RAM used/total and available, CPU utilization and logical core count, world-save volume capacity and available space, and Java/Bedrock resident process-tree memory estimates. The resource strip reads the actual host (the VPS for a deployed report), refreshes every five seconds independently of conversion, and uses the existing port 20330. Yellow starts at 75% utilization and red at 90%; these are illustrative pressure thresholds, not automatic upgrade decisions. Look for sustained high CPU or low available RAM during representative gameplay/conversion. Memory uses Linux MemAvailable, Windows physical available memory, or an estimated reclaimable-memory figure on macOS; per-game RSS can double-count shared pages and is not JVM heap size. macOS Bedrock VM memory is unavailable rather than a misleading launcher estimate. A stopped game is labeled Stopped. Failed or unsupported measurements are shown as unavailable; failed requests mark the strip stale. CPU requires two samples.

For a deployed server, stop both games and run ordinary `./Cinter publish <deployment>`; the verified controller supplies the resource endpoint and panel while reusing the existing application package. No world conversion or transfer, new service, port, credentials or native acceptance run is required. For local development, refresh the native Build/Stage before starting CraftMaster so its staged preview contains the new endpoint.


## Update for Bedrock while hosting

From the CraftMaster report or Atlas Edit mode, Update for Bedrock confirms the operation and gracefully stops owned Java and Bedrock sessions that are running or starting. It updates the selected Java conversion, preserves the existing explicit choice about replacing playable Bedrock gameplay, and requests restart of exactly the previously active sessions against their original worlds. Initially stopped sessions remain stopped. Failed or externally managed sessions must be resolved first. A conversion or restart error is displayed; no forced shutdown or silent restart on another save. CraftMaster remains online.

The Atlas welcome dialog's Continue without music choice now also skips the automatic Places tour; muting during a tour stops it. Manual map navigation remains available.

These two viewer changes are application-package assets: use the current Linux Build/Stage with `buildSource: "stage"` for deployment, or a newly published Cloudflare package. An older Cloudflare package will still have the old viewer controls. The planned automatic Live Atlas background update is not part of this drop.

### Report layout

CinterForge CraftMaster has a centered title with the original CinterForge and CraftMaster logos linking to the website and source repository. All Java and Bedrock saves appear in one grid (edition is labeled on each card). The current-world thumbnail and administration controls occupy the left panel; the live resource strip sits below the branded header. The center has Worlds, Bedrock and Java tabs, and the right panel has independent Bedrock and Java property editors. The server and operation status remains in the bottom bar. On narrow screens the workspace adapts to the available width. The first-card Discord capture excludes the surrounding interface. This changes packaged report HTML and JavaScript: build/stage the current Linux application and deploy with `buildSource: "stage"`, or publish a new Cloudflare package first.

World cards prefer the latest completed Atlas Overworld PNG, including non-selected Java worlds. The Minecraft save icon is only a fallback when no generated map thumbnail exists. The report refreshes its inventory and thumbnail without caching; a completed conversion updates the image. Automatic Atlas-only live rendering remains outstanding.

### Server logs

The administration panel's **Server Log** link opens a separate tab at `/server-log/`. Select CraftMaster, Java, Bedrock, Bedrock installation or Display provider. Live refresh runs every two seconds and can be disabled. Refresh manually at any time, including while a management operation is in progress. Only the latest 128 KiB of the selected managed log is returned; unavailable logs are reported explicitly. No arbitrary file paths or system journal are exposed. Log access follows the existing management access policy; on a public, unrestricted management listener, these diagnostics are also public to visitors. Use external access control if the logs must remain private.

To diagnose a failure that happened before the viewer was installed, inspect the existing Bedrock server and installation logs on the VPS under `Builds/Logs/CinterForgeCraftMaster/Bedrock`, or inspect the `cinterforge-craftmaster.service` journal via SSH. A republish is not needed to read those existing logs.

### Named direct Bedrock hosting (Linux VPS)

The actual playable Bedrock save remains at `Worlds/<Java folder>/CinterForge/Bedrock/<export name>`. The BDS `Run/worlds/<export name>` entry is a checked filesystem reference to that directory, and `server.properties` uses `level-name=<export name>`. For Candlewood, both are named Candlewood. An old hashed link is removed on the next stopped-world selection only after its exact destination has been verified and the named link established. Independent gameplay directories or a conflicting link are retained and reported, never overwritten implicitly. Desktop managed copies are unchanged.

Start Bedrock uses an existing verified playable save directly, even when the Atlas is incomplete or the downloadable archive is absent. If the playable save does not exist, the existing world-local `.mcworld` is extracted once into the playable directory; no second BDS copy is created. If neither exists, use Update for Bedrock. Explicitly replacing Bedrock gameplay updates that same named directory, retaining the existing rollback/backup policy. An ordinary start does not hash the entire archive or validate unrelated map tiles.

Drop 139 alone can reuse the verified application package. For the cumulative Drop 140 workspace, use the current application package as described below. Open Server Log and select CraftMaster before retrying Start Bedrock; the Bedrock log may not exist if preparation fails before launch.


### Administration workspace (Drop 140)

Worlds retains the existing world-card grid. Bedrock and Java center tabs show the selected edition's native log and command prompt; commands go to the running managed Minecraft process, not a shell. Follow controls automatic scrolling; use the independent Stop controls for graceful shutdown. The right-side property editor reads the actual saved server configuration for its edition and current world. Stop that edition, edit properties, then Update to save. Start uses the saved settings. Load discards unsaved edits and reloads saved settings. Drafts are independent across editions. A stale saved-file revision or changed world is rejected rather than overwritten. Java's full native property file becomes available after first launch; before that, the known initial hosting defaults are shown. Runtime-owned fields are explicitly marked managed (world identity, required hosting bindings/ports and other enforced runtime settings); password values are not echoed, but can be replaced or explicitly cleared. World gamerules in level.dat are not server.properties fields.

The existing external access policy is unchanged. An unrestricted public management listener allows visitors to read logs, issue Minecraft administration commands and change server settings. Restrict management access to trusted administrators externally before exposing these controls to untrusted visitors.

Drop 140 includes the Drop 138 log viewer and Drop 139 direct named Bedrock hosting corrections. Application release and controller paths use stable names (Releases/linux, Controllers/Deployment and Controllers/CinterForgeCraftMaster), with validated staging and rollback; existing legacy directories are retained.

**Deployment:** apply over Drop 137 or later; stop both Minecraft servers. Set the existing interserver deployment's buildSource to stage in ~/cfdev/config.json. From cinterforge-craftmaster run:

```sh
./Cinter setup linux && ./Cinter build linux && ./Cinter stage linux && ./Cinter publish interserver
```

Setup is needed because the packaged data changed. Do not use an older Cloudflare package. No CinterForgeServer or Terminal rebuild, Test, purge, world upload or conversion is needed to deploy. The automatic Live Atlas map-only background renderer remains outstanding.


### Drop 143 — Players, spawn startup and mobile connections

Players discovers known authenticated Java accounts from world player data, Java cache and native access lists, and Bedrock accounts from observed native connection logs and native access lists. Add Player resolves Java UUIDs through Mojang or Bedrock XUIDs through the Geyser profile API when available. Unresolved accounts are retained but cannot receive ID-based permissions until resolved. Skin thumbnails use Mojang textures or Geyser's cached Bedrock texture where available, with a Steve fallback; no live Endstone skin-change capture is included. Distinct platform identities are never merged based on spelling. Java and Bedrock policies are persisted in the selected save's `CinterForge/PlayerAccess` directory and materialized before each managed launch. Bedrock Disallow requires enabling that world's allowlist while stopped; check the allowlist before enabling it. Existing known native permission files are imported only for their identified world. Java live changes use the native console and verify the native result; Bedrock live changes submit reload commands. No public management authentication change is included. Restrict management access to trusted administrators; never expose it indiscriminately.

The Bedrock managed and standalone startup sequences submit `gamerule spawnradius 0` once the native console is ready and, for Java-derived saves, `setworldspawn` with the Java saved overworld coordinates. This does not change personal spawn data or require conversion. Native confirmation, safe spawn and the interval between opening the listener and applying commands still require a live-client acceptance test. The native converter's separate work-in-progress is not shipped.

Mobile connection panel shows the current world's name and thumbnail, Bedrock connection status, Play Minecraft, Add to Minecraft, Copy Address and Atlas. Desktop retains the workspace, Java copy address and Bedrock connection controls as applicable. The existing page hostname and configured native port supply the destination. Administration is collapsed on narrow screens. Microsoft's documented Bedrock deep links require an installed compatible client; actual Windows/iOS/Android connection handling is unverified. No Java launcher or console broadcaster.

Deployment: apply over Drop 142, stop both managed Minecraft servers, retain `buildSource: "stage"`, run `./Cinter setup linux && ./Cinter build linux && ./Cinter stage linux && ./Cinter publish interserver`. No CinterForgeServer or Terminal rebuild, purge, world upload or conversion. Live Atlas remains outstanding.
