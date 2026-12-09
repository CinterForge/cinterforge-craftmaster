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
      "buildSource": "stage",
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

- `host` is the real VPS IPv4 address for SSH and DNS registration. `publicHost` is the stable address used for Java resource packs and the management URL. It can be the IP or an explicit DNS name. For Candlewood the example uses the desired name. The HTTPS certificate requires that the selected DNS name already resolve publicly to the VPS; publishing the application does not create DNS records. Omit `publicHost` to use the SSH host (normally the public IPv4 address), without a domain or Cloudflare credentials. Use the IP if you intend to remove the alias while continuing to host Java.
- The deployment target name (`interserver`) selects the host, not the software version or world. Add other targets with unique names, their own addresses and credentials. A VPS runs one CraftMaster management service with one Java and one Bedrock hosting slot.
- Password authentication is unattended on macOS/Linux with OpenSSH 8.4+. Optional `sshKey` instead of `sshPassword` supports existing keys. Verify the VPS SSH host fingerprint once using `ssh root@162.35.53.75`; then enter `exit`. Host identity verification is distinct from client authentication.
- Application deployment now always uploads the verified local Linux Stage directly over SSH. The legacy `buildSource` setting is retained for reading existing configurations but does not select Cloudflare application deployment. `sourceChannel` selects `beta` or `release`; published Server dependency acquisition retains its existing pins. `worlds` lists exact names to acquire from the selected public world catalog during Setup. Use `[]` when pushing a local-only world.
- `deploymentDns` is optional; omit it to deploy with an IP without automatic public discovery. The token needs DNS Edit for the specified zone, and existing R2 credentials need read/write access to bucket `cinterforge`. `zoneId` and `apiToken` may fall back to the existing R2 provider's `cache_zone_id` and `cache_api_token` **only if those authorize the same zone and DNS operations**. No credentials are uploaded to the VPS or discovery catalog.
- `javaMemoryMiB` is the Java heap, not total VPS memory. Size it and disk capacity for both servers, conversion, downloads and backups. Review the [Minecraft EULA](https://www.minecraft.net/en-us/eula) and [privacy policy](https://www.minecraft.net/en-us/privacy).

## 2. Install or update the server

From the `cinterforge-craftmaster` checkout:

```sh
./Cinter setup interserver
./Cinter publish interserver 'YOUR_ADMIN_PASSWORD'
```

Setup installs the native prerequisites and configured published worlds if absent. It never overwrites existing edited saves. Publish installs the selected verified Linux package and enables/restarts the systemd service, preserving persistent worlds and attempting rollback on startup failure. It does not compile or run conversion acceptance. The combined deployment command `./Cinter all linux publish interserver <admin_pass>` runs local Linux Setup, Build, Stage and the ordinary lightweight Test, then remote Setup and Publish. A failed local phase stops the command before contacting the deployment host. Standalone Publish deploys an already staged Linux application; it packages and checks required resources locally before SSH. Runtime startup does not perform package validation.

Every publication requires the separate shared administration password, even when repeating the same password. A freshly salted PBKDF2 verifier is transferred over the verified SSH transport and installed in the root-owned service configuration (0640, service group). The service restart clears sessions. The plaintext is not written into lifecycle logs, receipts, preferences or remote configuration. CLI arguments can still be visible in process listings and shell history; the local Hosting tab uses masked password and confirmation fields instead. It currently requires the existing Linux Stage and an already provisioned target. No developer Cloudflare file is required for a remembered SSH key/agent profile.

Build and Stage the current Linux package before publishing changed UI assets. The application archive travels directly over SSH. No automatic DNS or R2 world publication is performed during application deployment or direct world upload. Use the existing explicit Atlas/domain publication operations for public discovery.

**Management security and automatic HTTPS (Drop 150):** every application Publish provisions and verifies a dedicated Caddy service automatically, then enables HTTPS password login in the root-owned service configuration. The existing `adminHttpsProxy` input is accepted for backwards compatibility but is no longer a manual switch required for Publish. The same deployment engine is used by the Hosting tab and CLI. It acquires the pinned Linux x86-64 Caddy 2.11.9 release from [the upstream GitHub release](https://github.com/caddyserver/caddy/releases/tag/v2.11.9), verifies its pinned SHA-256 before extracting only the regular executable, and reuses the verified archive. Caddy obtains a publicly trusted Let's Encrypt certificate and renews it automatically. Public IPv4 addresses use the ACME `shortlived` profile; public DNS names use the normal profile. The dedicated service uses systemd's unprivileged dynamic user and private persistent certificate state (`StateDirectory=cinterforge-craftmaster-https`); the root-owned executable and Caddyfile live inside the configured install root's `HTTPS` directory. No unrelated web server configuration or system trust store is modified. Caddy's administration API is disabled. Its reverse proxy uses the exact public Host and overwrites/removes untrusted forwarding headers; it does not turn Internet requests into password-free localhost requests.

Publish waits for certificate verification on the server, checks that the actual HTTPS endpoint shows the login form and denies anonymous/spoofed-header access to the private management API, and then repeats that check from the publishing machine. Failed acquisition or on-host verification aborts deployment and restores the previous owned service/application configuration; a failed final external check reports that the application was installed but public reachability is not verified. It does not silently use HTTP or an untrusted certificate. A provider firewall blocking TCP 80 or 443, a conflicting service on those ports, an unreachable CA/download service or a public name that does not resolve to this server can require owner intervention. No new user settings are required on a prepared public VPS. Caddy certificates and the verified dependency archive are retained across publications. Sessions are in-memory, expire after 12 hours, use Secure/HttpOnly/SameSite=Strict cookies, and are cleared by logout or deployment restart. Login attempts remain globally limited to ten per minute. Actual loopback requests with loopback Host retain full administration. Direct remote HTTP cannot log in or read management endpoints; existing read-only public Atlas snapshots and opt-in last-save downloads remain available on the old HTTP port for compatibility. Use the HTTPS management URL printed after a successful Publish. Stable current-world shortcuts are `/admin` (management with the current world selected), `/atlas` (public Atlas), and `/editor` (authorized Atlas Edit mode). They follow the current selection without hardcoded world names or IDs; the map and editor return not found if there is no available current-world Atlas.

If HTTPS provisioning is blocked, use a trusted SSH tunnel for owner access to the prior working deployment. Example (use a free local port if 20330 is already occupied):

```sh
ssh -N -L 20330:127.0.0.1:20330 root@YOUR_SERVER
```

Open `http://127.0.0.1:20330/` while connected. The current loopback Host check expects port 20330 on the remote service; if using another local port, use an appropriate trusted local forwarding arrangement rather than relaxing the Host check. Plain HTTP on the public host shows only the locked administration entry page. The existing explicit `/published/.../Output/` Atlas snapshots and opt-in last-save downloads remain public. Existing DNS discovery entries pointing to private live `/atlas/` URLs require republishing the explicit Atlas/domain links; deleting a DNS entry alone does not revoke a previously uploaded public snapshot.

## 3. Network access

| Service | Port/protocol |
|---|---|
| HTTPS / ACME and HTTP redirect | TCP 443 and 80 |
| CinterForge HTTP service range (including CraftMaster 20330 and Java resource packs 20331) | TCP 20300–20399 |
| Minecraft Java | TCP 25565 |
| Minecraft Bedrock | TCP and UDP 19132; default UDP gameplay allocation |

Application Publish adds these allow rules, including TCP 80 and 443, when UFW is installed. Native VPS Bedrock starts set `transport=nethernet`, `server-port=19132`, and an empty `server-ip` (all interfaces), preserving unrelated settings. No custom UDP range or public-IP mapping is imposed; by default the server chooses ephemeral UDP ports. Preserve any existing explicit `server-udp-ports` setting and ensure the corresponding firewall rules match if one is configured. Allow outbound UDP and return traffic. See [Mojang's current setup guide](https://help.minecraft.net/hc/en-us/articles/49914677714957). If Terracotta persists, inspect the actual startup logs, TCP listener and provider/host firewall. Publish does not enable UFW, change unrelated rules, or control the provider firewall. Management listens on all IPv4 interfaces but denies remote administration unless an authenticated HTTPS session is present. The automatic reverse proxy and certificate issuance still require live VPS acceptance; the fixture checks do not prove public TLS reachability. Do not expose credentials in URLs. Restrict SSH root/password access appropriately.

## 4. Deploy and edit worlds

| Action | Command or control |
|---|---|
| Acquire published world | Add name to `worlds`, then `./Cinter setup interserver` |
| Push current local world | `./Cinter publish world Candlewood interserver` |
| Retrieve entire remote world | `./Cinter setup worlds interserver Candlewood` |
| Publish standalone read-only Atlas snapshot | `./Cinter publish atlas Candlewood interserver` |
| Open management | Browse the host report, select Candlewood |
| Collaboratively edit | Start Java; connect at `candlewood.ucreg.io:25565` |
| Convert on VPS | Select **Update for Bedrock**; Java stays running |
| Serve Bedrock | Confirm conversion replacement when prompted; Start Bedrock; connect at `candlewood.ucreg.io:19132` |

Close local Minecraft before pushing its save. World upload installs a new world without stopping either remote game or the management service. Replacement of an existing world checks that neither edition is hosting that specific world, both before upload and again at commit. The running management controller must support the world-transfer guard for existing-world replacement; a new world can be added even to an older controller. Retrieval, replacing a conversion and updating application software retain their existing stop requirements. Java is authoritative for collaborative edits. Bedrock runs from the one world-local playable directory using the validated direct server-world reference. The converter still owns its existing incremental working data, Atlas and `.mcworld` artifacts; the playable LevelDB is not copied again for hosting. Bedrock gameplay is retained separately; it is not merged back into Java automatically.

Transfers include all world-local CinterForge content, maps, annotations, portable objects, packs and playable Bedrock data. They use full verified ZIP snapshots with progress. Conflicting local/remote revisions are refused; no last-writer-wins. Retrieval writes into the platform's Java saves folder. Backups preserve the replaced directory. To work locally, retrieve, edit in Java, close the game, then push the edited save back. Stop only remote servers hosting the target world before pushing it again. New or inactive worlds do not interrupt unrelated gameplay. Upload refreshes the report inventory, but does not select, start or convert the world. To resolve conflicting edits, keep a separate backup and reconcile manually rather than forcing an overwrite. Untracked worlds must be retrieved before replacing them.

## 5. Public DNS and deployed-world directory

When `deploymentDns` is configured, explicit Publish Domain registers only the requested world. Application and world transfer do not automatically publish it. The registry reads the private hosted inventory and thumbnail through authenticated SSH and copies the selected world’s thumbnail into public R2. It links only the explicitly published read-only Atlas snapshot, if available. No new world rendering or world archive is needed for this discovery operation.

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

The responsive directory reads the JSON registry, offers search, Atlas and report links, and small Java/Bedrock address-copy controls. Listing means deployed, not currently running. Worlds on a single host share the fixed game ports; the management report selects which world is running. The directory is public and intentionally exposes hostnames, game addresses, and report/Atlas links. Register only worlds intended for discovery. The registry does not contain passwords, key paths or local world paths. The map link opens the explicitly published read-only viewer, when available. Management is separate and requires HTTPS login remotely. Registry writes use conditional R2 updates to avoid losing concurrent changes; retry a conflicting registration. DNS and R2 are separate services, so if one operation fails after the other succeeds, rerun the same command to reconcile. Unpublish removes only owned DNS records and registry entries, not worlds, application, systemd service, firewall rules, Cloudflare world downloads, or unrelated records. Versioned thumbnail objects may remain unreferenced; unpublish is not secure data erasure. The raw VPS IP remains accessible.

### Discord and social previews

Publish Domain captures the **current world card in the actual CraftMaster report**, or its first world card if no world is selected (Java cards precede Bedrock cards), using the report's authored WorldCard artwork, live inventory and existing world icon. A temporary headless Chrome, Chromium, Edge or Brave on the macOS/Linux publisher renders the existing report HTML/CSS/JS. No browser is installed automatically, no browser or new credentials are needed on the VPS, and no world conversion or transfer occurs. If no supported browser is available, normal registration continues and a preview warning is logged.

After installing this controller update, run `./Cinter publish domain Candlewood interserver` to refresh the HTTPS card and share page without stopping Minecraft. The printed `Discord share:` URL (also in `deployed_worlds.json` as `shareUrl`) points to the current content-versioned image and a clickable report link. This is the reliable fallback if a crawler cannot access direct HTTP on port 20330. Re-run Publish Domain after changing the current world or thumbnail; this is a publication snapshot, not continuous background monitoring.

To add Open Graph metadata to the direct VPS report itself, stop both game servers and run `./Cinter publish interserver <admin_pass>` with the current verified Linux Stage. The controller supplies the metadata around the existing staged viewer; no Build, Stage, Test, world transfer or new TLS configuration is necessary. Discord can cache old direct URL previews or decline nonstandard ports, so use the printed HTTPS share URL if necessary. Unpublishing the DNS alias removes its share page and registry entry; previously published card image objects may remain unreferenced, just like versioned thumbnails.

## 6. Troubleshooting and verification

- `Host key verification failed`: verify the VPS fingerprint once as described above. No client key is required for password mode.
- `Permission denied`: verify the configured SSH password and server's password login policy.
- If the report cannot be reached, check `ssh root@162.35.53.75 'systemctl status cinterforge-craftmaster; ss -ltn; df -h; free -h'` and provider firewall rules. For service logs: `ssh root@162.35.53.75 'journalctl -u cinterforge-craftmaster -n 100 --no-pager'`.
- If DNS registration fails, verify zone ID, DNS Edit token, R2 provider credentials, and collisions. After correcting the problem, use Publish Domain; do not re-upload the world unnecessarily.
- `./Cinter test interserver` is an explicit optional native deployment test; routine VPS Publish does not invoke it. Use disposable TestGrounds for real client validation. No test output is a substitute for successful Java and Bedrock client connections.

**Historical status (before Drop 149 authentication):** Drop 131 live log confirmed Ubuntu setup, Cloudflare Candlewood acquisition, Linux package deployment and management readiness (one Java world, zero Bedrock worlds). Drop 132 changes direct HTTP access, deployment source selection and DNS/directory management. Those new paths still require live VPS and Cloudflare acceptance; this guide describes the new candidate, not proof they have already been deployed.

## Live server resources

The main CraftMaster report now includes RAM used/total and available, CPU utilization and logical core count, world-save volume capacity and available space, and Java/Bedrock resident process-tree memory estimates. The resource strip reads the actual host (the VPS for a deployed report), refreshes every five seconds independently of conversion, and uses the existing port 20330. Yellow starts at 75% utilization and red at 90%; these are illustrative pressure thresholds, not automatic upgrade decisions. Look for sustained high CPU or low available RAM during representative gameplay/conversion. Memory uses Linux MemAvailable, Windows physical available memory, or an estimated reclaimable-memory figure on macOS; per-game RSS can double-count shared pages and is not JVM heap size. macOS Bedrock VM memory is unavailable rather than a misleading launcher estimate. A stopped game is labeled Stopped. Failed or unsupported measurements are shown as unavailable; failed requests mark the strip stale. CPU requires two samples.

For a deployed server, stop both games and run ordinary `./Cinter publish <deployment> <admin_pass>`; the verified controller supplies the resource endpoint and panel while reusing the existing application package. No world conversion or transfer, new service, port, credentials or native acceptance run is required. For local development, refresh the native Build/Stage before starting CraftMaster so its staged preview contains the new endpoint.


## Update while hosting

In Admin, click a world once to make it current (stop both servers first when switching worlds). The left Tools pane contains the current map, Java and Bedrock Start/Stop, Update and Save, Push and Pull, automatic Map and Bedrock checkboxes, and a download icon for the last complete save. Update immediately refreshes Atlas and the Bedrock conversion, without a second replacement action or a new browser tab. The automatic Map and Bedrock settings are independent, default off, and do not replace playable gameplay in the background. Server properties are edited on the right with Save and Load. On phones the same controls are stacked in one scrollable page with touch-sized buttons; no separate Manage mode is required. The Bedrock console records UPDATE REQUESTED, UPDATE COMPLETE (with the actual archive path), or UPDATE FAILED. Update also replaces the playable Bedrock save after successful conversion, even when the archive is unchanged. It may restart only the affected Bedrock server. Managed Java stays online. CraftMaster flushes Java, disables autosaving, flushes again, scans the original save without copying it, then restores autosaving and flushes in a finally path. The current native pass holds that save window through rendering/conversion; bounded dirty-region read windows are not implemented yet.

Independent Auto Atlas and Auto Bedrock archive switches default to off and use metadata-only dirty checks and load thresholds in `data/BedrockUpdate.json`. Automatic work yields by canceling the native pass on excessive load, restoring autosaving, and retrying when capacity returns. It does not suspend a process with autosaving disabled or deploy over independent Bedrock gameplay. Manual updates bypass the load gate. Externally managed Java sessions are not eligible for the managed live-save protocol. Native live-server acceptance is required before production use.

The Atlas welcome dialog's Continue without music choice now also skips the automatic Places tour; muting during a tour stops it. Manual map navigation remains available.

These two viewer changes are application-package assets: use the current Linux Build/Stage with `buildSource: "stage"` for deployment, or a newly published Cloudflare package. An older Cloudflare package will still have the old viewer controls. Independent automatic Atlas and Bedrock updates are available in the live-scan development drop.

### Report layout

CinterForge CraftMaster has a centered title with the original CinterForge and CraftMaster logos linking to the website and source repository. All Java and Bedrock saves appear in one grid (edition is labeled on each card). The current-world thumbnail and administration controls occupy the left panel; the live resource strip sits below the branded header. The center has Worlds, Bedrock and Java tabs, and the right panel has independent Bedrock and Java property editors. The server and operation status remains in the bottom bar. On narrow screens the workspace adapts to the available width. The first-card Discord capture excludes the surrounding interface. This changes packaged report HTML and JavaScript: build/stage the current Linux application and deploy with `buildSource: "stage"`, or publish a new Cloudflare package first.

World cards prefer the latest completed Atlas Overworld PNG, including non-selected Java worlds. The Minecraft save icon is only a fallback when no generated map thumbnail exists. The report refreshes its inventory and thumbnail without caching; a completed conversion updates the image. Automatic Atlas-only refresh is independently configurable.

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

Players discovers known authenticated Java accounts from world player data, Java cache and native access lists, and Bedrock accounts from observed native connection logs and native access lists. Add Player resolves Java UUIDs through Mojang. Bedrock gamertags can be registered without external lookup: join using the exact account name and CraftMaster learns the authenticated XUID from the native console, then applies pending OP. Optional external XUID lookup and manual entry of a verified XUID are available. Remove from list hides an offline stale account from the management inventory until it reconnects or is explicitly added; it does not revoke access, cancel pending permissions or erase saved gameplay. Change access permissions separately before removing a record if necessary. Skin thumbnails use Mojang textures or Geyser's cached Bedrock texture where available, with a Steve fallback; no live Endstone skin-change capture is included. Distinct platform identities are never merged based on spelling. Java and Bedrock policies are persisted in the selected save's `CinterForge/PlayerAccess` directory and materialized before each managed launch. Bedrock Disallow requires enabling that world's allowlist while stopped; check the allowlist before enabling it. Existing known native permission files are imported only for their identified world. Java live changes use the native console and verify the native result; Bedrock live changes submit reload commands. No public management authentication change is included. Restrict management access to trusted administrators; never expose it indiscriminately.

The Bedrock managed and standalone startup sequences submit `gamerule spawnradius 0` once the native console is ready and, for Java-derived saves, `setworldspawn` with the Java saved overworld coordinates. This does not change personal spawn data or require conversion. Native confirmation, safe spawn and the interval between opening the listener and applying commands still require a live-client acceptance test. The native converter's separate work-in-progress is not shipped.

Mobile connection panel shows the current world's name and thumbnail, Bedrock connection status, Play Minecraft, Add to Minecraft, Copy Address and Atlas. Desktop retains the workspace, Java copy address and Bedrock connection controls as applicable. The existing page hostname and configured native port supply the destination. Administration is collapsed on narrow screens. Microsoft's documented Bedrock deep links require an installed compatible client; actual Windows/iOS/Android connection handling is unverified. No Java launcher or console broadcaster.

Deployment: apply over Drop 142, stop both managed Minecraft servers, retain `buildSource: "stage"`, run `./Cinter setup linux && ./Cinter build linux && ./Cinter stage linux && ./Cinter publish interserver`. No CinterForgeServer or Terminal rebuild, purge, world upload or conversion. Live Atlas remains outstanding.


## Drop 149 — administration boundary

The earlier dated deployment recipes above are historical; every new InterServer application publish now requires the administrator password. Existing world transfers remain separate. The Hosting Publish CraftMaster action uses the same direct staged-package publisher. A fresh-host in-app Setup, bundled Linux payload for ordinary installed clients, live HTTPS acceptance, server-wide gameplay access registry, publication visibility UI and unified revision inventory remain outstanding. No live TLS, VPS or DNS/R2 acceptance has been performed for this change.


Drop 150 supersedes manual proxy configuration in earlier sections. The existing Publish command and Hosting button require the administration password on every deployment. No Cloudflare application intermediary or additional public lifecycle command. Source tests cover provisioning, safe extraction, failure rollback and verification behavior; a live certificate and actual Caddy binary/configuration were not available in the engineering environment.

## Drop 151 — Atlas-first entry and administration

The same root URL is used on localhost and on the hosted HTTPS endpoint. If the current Java world has a completed Atlas, the root redirects to that map (the live editable copy for authorized visitors; the existing explicitly published snapshot for anonymous visitors). If no accessible current Atlas exists, it redirects to `/admin/`. The existing Atlas toolbar adds Admin; Edit on a hosted public snapshot opens the same password form and resumes the selected world's live Atlas in Edit mode after successful login. Localhost and existing authenticated sessions skip the prompt. The server continues to authorize every private read/write, and only allows login continuations to the Admin workspace or a valid world-ID-scoped Edit route. An unavailable live Atlas produces an error after authorization rather than editing the public snapshot. Static Cloudflare exports and the existing download control are unchanged. Legacy direct HTTP cannot accept passwords; use the verified HTTPS endpoint. The HTTPS publication check explicitly probes `/admin/`, not the public root.

Apply over Drop 150. For the local workspace, stop the servers and management service, then `./Cinter build mac && ./Cinter stage mac` and `./Cinter start craftmaster`. For the hosted workspace, stop both game servers and run `./Cinter setup linux && ./Cinter build linux && ./Cinter stage linux && ./Cinter publish interserver '<admin_pass>'`. No world conversion or unrelated product rebuild. Browser acceptance: verify current map/no-map fallback, local Admin/Edit, remote Admin/Edit login and resume, Done, shared session, logout, existing read-only Atlas/download, and desktop/mobile layout. Do not infer live TLS or native acceptance from fixture HTTP checks.

## Drop 152 — Current Atlas without login, even with both games stopped

Supersedes the Drop 151 anonymous snapshot prerequisite. Selecting a current Java world with an existing completed Atlas is sufficient to expose that **read-only map** on the hosted root URL. No running Java or Bedrock server, separate HostedAtlas export, world publication or conversion is required. Local and remote visitors use the same scoped map path. Only the selected completed Atlas and its existing final viewer assets are available anonymously; other private worlds, live conversion pages, management APIs, game-world archives and writes remain protected. Explicit published snapshots for other worlds continue to work. A public download control points to the existing explicitly shared last-save ZIP, never the raw .mcworld; an unshared or missing save remains unavailable. When no current completed Atlas or existing current published snapshot exists, the root falls back to Admin as before.

Admin and Edit on the current map open without a password on actual localhost or in an authenticated session. On the old public HTTP port, these explicit actions redirect to the configured HTTPS hostname if secure administration is configured. Direct HTTP never accepts a password. Anonymous map viewing remains available on the old port, so opening the root cannot force an HTTPS login just to see the map. A bookmarked `/admin/` remains an explicit administration request; open the base server URL to see the Atlas. No additional UI, navigation, configuration or lifecycle changes.

### Current World Card — final Drop 152 landing behavior

The root URL now displays the existing World Card artwork, centered and scaled proportionally to fit the available viewport on desktop and mobile. The central thumbnail opens the selected world's Atlas, the top-left hexagon indicates Current, and the top-right hexagon offers Play on compatible mobile clients when the selected Bedrock server is running, otherwise Download when the last complete world ZIP is available and permitted. Desktop uses Download. The two bottom buttons copy Java and Bedrock connection addresses, with exact address/port and Minecraft connection instructions in the status bar; failed clipboard access shows manual copy instructions. Each enabled action has a subtle staggered idle highlight, disabled by reduced-motion preferences. The card's existing installer-specific footer lettering is covered by product branding; source artwork is unchanged. Status is sampled on page load. When no accessible current Atlas exists, the existing Admin fallback remains. Admin and Edit are accessed from the map, with the same local/remote authentication rules as before. The Portfolio link below the Current World Card opens `/portfolio`, a public page served by CraftMaster for the current canonical Java save, without any Story binding. It is available independently of the game servers and returns 404 only when no current Java save is selected. Each Minecraft ID owns a separate `CinterForge/portfolio/<user-key>/photos.json` and `images/` directory in that save; image copies and hash deduplication are owner-local. A missing ID shows only the total photograph count and a Settings prompt. The host app can open `/portfolio#minecraft_id=...` (URL-encode the ID); the browser has a Settings fallback. The ID selects a gallery, not an authenticated account; existing same-origin administrator authorization still gates writes. A public complete-world download also includes these photographs; publish only with appropriate consent. Old project snapshots are left intact; no automatic reassignment to a world or native camera extraction is attempted without verified ownership data. The administration gallery and its compact card artwork remain unchanged.

The public landing page exposes only the selected world's display name, map URL, thumbnail, game connection fields and permitted saved ZIP link. The current read-only map is accessible with both games stopped and without a separate published snapshot. Anonymous saved ZIP download still requires the existing explicit public-save opt-in and publication manifest. No new route permits private management inventory or another world's thumbnail. Direct HTTP Admin/Edit actions redirect to the configured HTTPS host when secure administration is configured. No new dependencies, lifecycle commands or source artwork.

Apply over Drop 151. Stop local games and management; use ordinary `./Cinter build mac && ./Cinter stage mac`, then `./Cinter start craftmaster`. For remote deployment stop both games and use `./Cinter publish interserver '<admin_pass>'` with the verified Drop 151 Linux Stage; the publisher includes the current Python controller and existing staged card artwork. No world conversion, purge or new Server/Terminal build. Test root on phone and desktop, current world stopped/running, Map, Java/Bedrock connection instructions, available/unavailable Download, mobile Play, Admin and Edit authentication. Live VPS, actual mobile launch, system clipboard and certificate acceptance remain to be verified.

## Drop 153 — Compact matching cards, mobile Atlas and world snapshots

Admin uses the same five proportional World Card slots as the current-world landing, without changing the authored PNG. Click the image for Atlas; select elsewhere on the card to inspect its world actions. Set Current remains an explicit action, independent of inspection. Existing server properties and execution controls still refer to the current world. Logout occupies its own header grid cell. Mobile Admin opens the workspace directly rather than duplicating the public join panel. The mobile Atlas opens with a full-width map, with People / Places, Search and Layers available as collapsible controls. Pinch zoom and one-finger pan share the existing PFF/ZFY renderer; desktop panels remain unchanged.

Save World works in local and hosted management. It stops both managed game servers, verifies a complete Java save including the world-local converted Bedrock files, and commits a new timestamped ZIP without deleting older saves. The existing last-save pointer is changed only after success. Download on the report/card and managed Atlas targets the last committed ZIP, not a new conversion. Local snapshots use the existing Java saves/CinterForge/Backups workspace; remote snapshots retain the existing deployment data root/Backups workspace. Older World.zip pointers remain readable. Public downloads still require explicit sharing and the existing published Atlas marker. Authenticated remote administrators can Save and Download but never use the local-only SSH transfer routes.

From local administration, select a Java world and use Pull to retrieve the remote last successful Save World ZIP (save remotely first to capture new changes), or Push to transfer the complete current local save to the configured hosting target. Stop local servers first. Push requires the remote target to be stopped. Confirm destination replacement; the previous complete destination is retained in Backups, and the existing safe extraction, verification, lock and atomic swap remain mandatory. Push preserves destination administration settings and player permissions as before. The Hosting tab also retains its explicit stopped-world retrieval and remote-only inventory. No Cloudflare transfer or implicit publication; the existing legacy Pull and Publish path remains distinct. Publication visibility and server-wide permissions are not changed by this drop.

Apply over Drop 152. Local: stop both games and management, `./Cinter build mac && ./Cinter stage mac`, then `./Cinter start craftmaster`. Hosted: stop both games, run `./Cinter setup linux && ./Cinter build linux && ./Cinter stage linux && ./Cinter publish interserver '<admin_pass>'`. Use updated staged assets; do not reuse the older Linux Stage because the report and Atlas UI changed. No Server or Terminal rebuild, world conversion, purge or Cloudflare publication is required. Verify using a disposable world before replacing an important save.


## Drop 154 — Independent Hosting world selection and withdrawal

In local Admin → Hosting, select the configured connection and use Connect & list worlds. The Local Java world selector lists all discovered local Java saves independently of Current; select any one and Push local world. The remote destination is always the exact local folder name; a missing remote world is created, an existing one requires explicit replacement confirmation and its previous complete save is backed up. The Remote world selector lists installed worlds over SSH independently of local inventory. Select any remote world (including one absent locally) and Pull last save to install its latest committed ZIP, or Pull stopped world to take a fresh stopped-server snapshot. The local destination is always the remote folder name; no local placeholder or Current selection is required. Existing local worlds are backed up before replacement. After a successful Pull the local inventory is refreshed.

Unpublish remote world is owner/local-only, uses the selected remote folder, requires explicit confirmation and both remote games stopped, and withdraws the installed Java folder (including its world-local Bedrock/Atlas) and all identified saved snapshot transfers plus last-save pointer. The management service is stopped under the existing deployment operation lock, and the withdrawn data is moved to a private server recovery directory outside the world inventory and snapshot routes; failures during the move roll back. Management resumes if previously active, and the remote list refreshes. The local save, unrelated hosted worlds/saves and Cloudflare objects are untouched. This is hosting withdrawal, not Cloudflare unpublication or secure erasure. No new lifecycle commands or credentials.

Apply over Drop 153; rebuild/stage the local Mac UI and restart CraftMaster. Rebuild/stage Linux and publish the current application to InterServer with the existing administrator password command if keeping its UI current. Verify using disposable local-only and remote-only worlds before real transfers; actual VPS acceptance remains pending.

## Drop 155 — Delete remembered Hosting profile

In local Admin → Hosting, select a remembered profile and click **Delete Profile** beside Remember settings. Confirm to remove only that entry from the existing local Hosting.json preferences. The connection state, remote-world list and password inputs are cleared. No SSH connection or server/world/archive operation is performed. Developer profiles imported from cfdev/config.json remain read-only; remove their deployment entry in the developer configuration if needed. Remote administration cannot delete profiles.


## CraftU content-only publication

Install the updated CraftMaster application once with normal Linux Setup, Build, Stage and named Publish. Subsequent content-only changes do not need a native build, application deployment, Minecraft stop, or world upload.

- Author the layout at `Builds/InteractiveFiction/Projects/STORY-CraftMaster-University/Data/layout.json`. The project controls the ordered `construction.steps`, terrain, physical overrides and optional project-owned `cinter:campus/...` functions. Independent Sponge v2/v3 schematics can be referenced by `source_path` anywhere under `Builds/Assets`; the existing Mosaicary model library remains supported. Hashes and dimensions are derived automatically. See [University authoring guide](CraftUAuthoringGuide.md) for the stage/script contract and manual overrides.
- `./Cinter build content` prepares the verified native structure cache with the existing Mosaicary converter, packages the referenced IF records and the four project-owned content folders, and validates the complete construction plan without changing a world. The four authored folders reside in `Builds/InteractiveFiction/Projects/STORY-CraftMaster-University/Data/` (or the configured `CINTER_CRAFTU_PROJECT`); the old repository copies must not be restored. Build/Stage preserve the runtime-relative directory names. The archive is `Builds/Assets/CraftUContent/Content.zip`, also included in ordinary Assets publication. It is a content bundle, not an application release.
- `./Cinter publish content local` prepares and activates that bundle for the current native Stage. `./Cinter publish content interserver` does the same for the configured VPS via the existing authenticated SSH upload and SHA-256 verification. No administrator web password is passed to the content command; the configured SSH authentication is still required. The receiver checks the transferred archive inventory and construction closure during explicit publication, then atomically activates an immutable content revision under `Builds/CinterForgeCraftMaster/Content`. A failed transfer cannot replace the previous active revision. Previous revisions are retained.
- In the **running Java console**, use `cinter:reload_content` to install/reload Java datapacks without changing campus terrain. To apply layout/asset changes, deliberately issue `cinter:construct_craftu 0 64 0` in that console, or `/function cinter:construct_craftu {x:0,y:64,z:0}` in the Java client as an operator. The controller resolves the current content revision once, verifies reload by executing its revision-specific function, and then runs the existing live construction. Do not initiate a new build while one is active. This is a complete campus reconstruction; back up the selected world, warn players and move them outside the construction site. No automatic terrain reset occurs on publish or startup. Java client resource-pack artwork/model changes require a normal Java restart so the new pack is advertised. Bedrock live content updates are not implemented here.
- The content-only command transfers the small complete verified bundle, not a full application or world. It reuses unchanged cached Mosaicary variants. Cloudflare distribution remains the existing Assets publisher; direct named publication does not depend on Cloudflare availability. Engine changes still require normal application deployment. Application packages do not require a campus construction directory. Java startup does not audit content, compare application hashes or block on missing construction content. Publish content independently when changing it.

Native Minecraft reload and live VPS acceptance are separate from the offline package/activation/console protocol tests.

### World Discord connection settings

In Admin, select the world card, then **Discord** under World actions. Enter the Discord server name, text channel name, voice channel name and optional public invite URL. Save or clear the fields while the games are running; no Minecraft command, restart, or content publication is needed. Settings are stored in the world's `CinterForge/Discord.json` and travel with the world save. Never enter private bot tokens or passwords.

`GET /api/craftmaster/world/discord` returns the current world's public connection settings as JSON with five string fields (`current_world`, `server`, `text_channel`, `voice_channel`, `invite_url`). `current_world` is the display name of the world whose settings are returned, resolved at request time rather than stored in Discord.json. Worlds without a saved Discord configuration default to server `CinterForge Internal`, text channel `minecraft-comms`, voice channel `minecraft-voice`, and an empty invite URL. Explicitly cleared fields remain empty strings. No Discord IDs are required or returned. The optional `?id=<world-id>` selects another world for authorized administrators only. The existing authenticated same-origin management endpoint `POST /api/craftmaster/manage/discord-update` accepts `{"world":"<world-id>","settings":{"server":"CinterForge","text_channel":"candlewood-chat","voice_channel":"Candlewood Voice","invite_url":"..."}}`. This is connection metadata only, not a Discord bot, OAuth, or automatic account integration.
