"""CraftMaster-owned Bedrock lifecycle controller (moved from Terminal).

The existing developer installation, console and watchdog contracts are preserved
for downstream callers. This controller's bare BDS smoke path is not the final
standalone Endstone hosting path; do not use it as a release acceptance substitute.
"""
from __future__ import annotations

import hashlib
from collections import deque
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from typing import Callable
from urllib.parse import urlparse
from urllib.request import urlopen
import zipfile

EULA_URL = 'https://www.minecraft.net/en-us/eula'
PRIVACY_URL = 'https://www.minecraft.net/en-us/privacy'
METADATA_ROOT = 'https://raw.githubusercontent.com/EndstoneMC/bedrock-server-data/v2/'
VERSION_PATTERN = re.compile(r'^\d+\.\d+\.\d+(?:\.\d+)?$')
APP_PATTERN = re.compile(r'^[a-zA-Z][a-zA-Z0-9_-]{0,55}$')


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

# Direct execution is used by the existing VM watchdog; package imports are
# used by the lifecycle consumer and the staged runtime data closure.
if __package__:
    from .CinterForgeBedrockAccess import (MAX_DOWNLOAD_BYTES, DOWNLOAD_URL,
        _checked_url, discover_lan_bedrock, extract_bedrock_archive, copy_managed_world, sync_package_run_tree, managed_world_target, direct_world_references,
        compatible_bds_entry, verified_bds_receipt, download_official_bedrock, mac_bedrock_run_command)
else:
    from CinterForgeBedrockAccess import (MAX_DOWNLOAD_BYTES, DOWNLOAD_URL,
        _checked_url, discover_lan_bedrock, extract_bedrock_archive, copy_managed_world, sync_package_run_tree, managed_world_target, direct_world_references,
        compatible_bds_entry, verified_bds_receipt, download_official_bedrock, mac_bedrock_run_command)


def _safe_extract(archive: Path, target: Path) -> None:
    extract_bedrock_archive(archive, target, max_uncompressed_bytes=4 * MAX_DOWNLOAD_BYTES)


class CinterForgeLifecycleBedrock:
    def __init__(self, builds: Path, system: str, *, app: str | None = None, installed_servers: Path | None = None, resources: Path | None = None):
        """Bind the developer or explicitly installed server state, never the app payload."""
        self.builds = builds.resolve(strict=True)
        self.resources = resources.resolve(strict=True) if resources is not None else self.builds
        self.platform = system
        self.target = 'linux' if system == 'mac' else system
        self.app = app or os.environ.get('CPH_APP_ID', 'CinterForgeTerminal')
        if not APP_PATTERN.fullmatch(self.app):
            raise ValueError('Invalid application instance identifier')
        self.installed_servers = installed_servers
        self.root = (installed_servers if installed_servers is not None else self.builds / 'Servers') / 'Bedrock'
        self.package_dir = self.root / 'Packages' / self.target
        self.package = self.package_dir / 'current'
        self.run_root = (self.root / 'Run' / self.app if installed_servers is not None
                         else self.builds / 'Servers' / 'Run' / 'Bedrock' / self.app)
        self.receipt = self.run_root / 'eula-acceptance.json'
        import runpy
        resolver = Path(__file__).resolve().parent / 'lifecycle/application_paths.py'
        if not resolver.is_file():
            resolver = Path(__file__).resolve().parents[1] / 'lifecycle/application_paths.py'
        native = runpy.run_path(str(resolver))['application_root']()
        self.log_root = native / 'Logs' / ('CinterForgeCraftMaster' if self.app == 'CinterForgeCraftMaster' else 'CinterForgeTerminal') / 'Bedrock'
        self.install_log = self.log_root / 'bedrock-install.log'
        self._install_thread: threading.Thread | None = None
        self._install_progress = ''
        self._install_error = ''
        self._events = deque(maxlen=2048)
        self._event_id = 0
        self._log_error = ''
        self._process: subprocess.Popen | None = None
        self._terminal_session = None  # Direct, visible Session PTY owns the Bedrock process.
        self._watchdog: subprocess.Popen | None = None
        self._ready = False
        self._last_console_write = 0.0
        self._launch_offset = 0
        self._startup_error = ''
        self._log_stream = None
        # The VM can outlive its HTTP host. Its identity and console endpoint
        # must not depend on a BedrockManager/Popen instance remaining in memory.
        self._session_file = self.run_root / '.cinter/console-session.json'
        self._console_fifo = self.run_root / '.cinter/console-input.fifo'
        self._lock = threading.RLock()

    def _watch_vm(self, pid: int) -> None:
        """Guard VM lifetime if the HTTP/Terminal owner is force-quit.

        The watchdog's stdin is an exclusive pipe owned by this Python service.
        EOF is reliable even on SIGKILL; parent-PID checks also cover a native
        Terminal crash that leaves its Python service alive. A watchdog may
        stop only the *exact* verified VM PID created by this service.
        """
        if self.platform != 'mac':
            return
        native_owner = os.getppid()
        self._watchdog = subprocess.Popen(
            [sys.executable, '-B', str(Path(__file__).resolve()),
             '--vm-watchdog', str(self.builds), self.platform,
             str(pid), str(native_owner)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=self._log_stream, close_fds=True, start_new_session=True,
            env=dict(os.environ, CPH_APP_ID=self.app,
                     CINTER_CRAFTMASTER_INSTALLED_RESOURCES=str(self.resources)))

    def _close_watchdog(self) -> None:
        watcher = self._watchdog
        self._watchdog = None
        if watcher is None:
            return
        if watcher.stdin is not None:
            watcher.stdin.close()
        try:
            watcher.wait(timeout=3)
        except subprocess.TimeoutExpired:
            # The watchdog has its own bounded VM shutdown; do not kill it
            # while it is stopping an actually running guest.
            pass

    def accepted(self) -> bool:
        try:
            receipt = json.loads(self.receipt.read_text('utf-8'))
            return receipt.get('eula') == EULA_URL and receipt.get('accepted') is True
        except (OSError, ValueError, TypeError):
            return False

    def accept(self, confirmed: bool) -> dict:
        if confirmed is not True:
            raise ValueError('Explicit EULA acceptance is required')
        self.run_root.mkdir(parents=True, exist_ok=True)
        receipt = {'schema': 'cinterforge.bedrock.acceptance.v1', 'accepted': True,
                   'eula': EULA_URL, 'privacy': PRIVACY_URL, 'timestamp_utc': time.time(),
                   'application': self.app}
        self.receipt.write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
        return {'eula_accepted': True}

    @staticmethod
    def _registry_json(path: str) -> dict:
        """Fetch bounded, HTTPS metadata, not unverified executable content."""
        url = METADATA_ROOT + path
        with urlopen(url, timeout=25) as response:
            if response.geturl() != url:
                raise RuntimeError('Unexpected Bedrock metadata redirect')
            contents = response.read(256 * 1024 + 1)
        if len(contents) > 256 * 1024:
            raise RuntimeError('Bedrock metadata is unreasonably large')
        data = json.loads(contents)
        if not isinstance(data, dict):
            raise ValueError('Invalid Bedrock metadata document')
        return data

    def _manifest(self) -> dict:
        """Resolve the current official binary plus its independently recorded SHA-256.

        Nothing is fetched here until the consent-gated installation worker runs.
        This is *not* a user-supplied or generated package.json dependency.
        """
        try:
            versions = self._registry_json('versions.json')['release']
            version = versions['latest']
            if (not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version)
                    or version not in versions['versions']):
                raise ValueError('Bedrock stable release registry is invalid')
            metadata = self._registry_json('release/' + version + '/metadata.json')
            if metadata.get('version') != version:
                raise ValueError('Bedrock version metadata does not match the registry')
            binary = metadata['binary']['windows' if self.target == 'win' else 'linux']
            entry = {'url': binary['url'], 'sha256': binary['sha256'], 'version': version}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError('Unable to resolve the official Bedrock server and SHA-256. '
                               f'Official download information: {DOWNLOAD_URL}. Detail: {exc}') from exc
        checksum = entry.get('sha256', '')
        if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', checksum):
            raise ValueError('Bedrock release metadata requires a SHA-256 checksum')
        source = entry.get('url', '')
        if not isinstance(source, str):
            raise ValueError('Invalid Bedrock download URL')
        _checked_url(source)
        kind = 'bin-win' if self.target == 'win' else 'bin-linux'
        prefix = f'https://www.minecraft.net/bedrockdedicatedserver/{kind}/bedrock-server-'
        if not source.startswith(prefix) or not re.fullmatch(r'[0-9.]+\.zip', source[len(prefix):]):
            raise ValueError('Resolved Bedrock URL does not match the official platform package')
        return entry

    def begin_install(self) -> dict:
        """Start one download only after user consent, without blocking the UI.

        The single background worker reports progress via authenticated status
        requests *only while installation is in progress*, not on startup.
        """
        with self._lock:
            if not self.accepted():
                raise PermissionError('Bedrock EULA acceptance is required before downloading')
            if self.installed():
                return self.status()
            if self._install_thread and self._install_thread.is_alive():
                return self.status()
            # Fail before creating a download thread if the target host location
            # cannot persist diagnostics. Do not silently run an unlogged installer.
            self._verify_log_write()
            self._install_error = ''
            self._install_progress = 'Preparing official Bedrock server download…'
            self._append_log(self._install_progress)
            self._install_thread = threading.Thread(target=self._install_worker,
                                                     name='cinter-bedrock-install', daemon=True)
            self._install_thread.start()
            return self.status()

    def _install_worker(self) -> None:
        try:
            self.install(progress=self._set_install_progress)
        except Exception as exc:
            with self._lock:
                self._install_error = str(exc)
                self._install_progress = 'Bedrock installation failed: ' + str(exc)
                try:
                    self._append_log(self._install_progress)
                except OSError as log_exc:
                    self._log_error = f'{self.install_log}: {log_exc}'
                    print('[bedrock] logging failed: ' + self._log_error, file=sys.stderr, flush=True)

    def _verify_log_write(self) -> None:
        try:
            if self.installed_servers is None and self.builds.name != 'Builds':
                raise OSError(f'Invalid lifecycle Builds root: {self.builds}')
            if self.root.is_symlink() or self.install_log.is_symlink():
                raise OSError('Refusing linked Bedrock installation/log directory')
            self.install_log.parent.mkdir(parents=True, exist_ok=True)
            # Open and fsync the actual log file rather than checking access bits,
            # which do not prove a mounted host filesystem can be written.
            with self.install_log.open('a', encoding='utf-8') as stream:
                stream.write('')
                stream.flush()
                os.fsync(stream.fileno())
            self._log_error = ''
        except OSError as exc:
            self._log_error = f'{self.install_log}: {exc}'
            print('[bedrock] log write verification failed: ' + self._log_error, file=sys.stderr, flush=True)
            raise RuntimeError('Cannot write Bedrock diagnostics to host installation: ' + self._log_error) from exc

    def events_since(self, cursor: int = 0) -> dict:
        with self._lock:
            cursor = max(0, int(cursor))
            return {'cursor': self._event_id, 'events': [dict(item) for item in self._events
                    if item['id'] > cursor], 'path': str(self.install_log),
                    'log_error': self._log_error}

    def _append_log(self, message: str) -> None:
        # Memory events are independent of disk IO and cannot be overwritten by
        # a newer progress update before an authenticated client polls.
        with self._lock:
            self._event_id += 1
            self._events.append({'id': self._event_id, 'message': str(message)[:2048]})
            try:
                self.install_log.parent.mkdir(parents=True, exist_ok=True)
                with self.install_log.open('a', encoding='utf-8') as stream:
                    stream.write(time.strftime('%Y-%m-%d %H:%M:%S ') + message.replace('\n', ' ') + '\n')
                    stream.flush()
                self._log_error = ''
            except OSError as exc:
                self._log_error = f'{self.install_log}: {exc}'
                print('[bedrock] log write failed: ' + self._log_error, file=sys.stderr, flush=True)
                raise

    def _set_install_progress(self, message: str) -> None:
        with self._lock:
            if message != self._install_progress:
                self._install_progress = message
                self._append_log(message)

    def log_tail(self, limit: int = 60) -> dict:
        # Read only the managed log, bounded to keep the authenticated API
        # and terminal command responsive even after lengthy installations.
        if not self.install_log.is_file():
            return {'path': str(self.install_log), 'lines': []}
        with self.install_log.open('rb') as stream:
            stream.seek(0, 2)
            size = stream.tell()
            stream.seek(max(0, size - 65536))
            data = stream.read(65536)
        lines = data.decode('utf-8', 'replace').splitlines()
        return {'path': str(self.install_log), 'lines': lines[-max(1, min(limit, 100)): ]}

    # Discovery behavior adapted from Converter/CraftMaster/FormatSupport/minecraft/MCWorlds.cpp.
    # This is a local Python implementation, not an import from a sibling checkout.
    def _world_settings_path(self) -> Path:
        return self.run_root / 'world-source.json'

    def _world_settings(self) -> dict:
        path = self._world_settings_path()
        if not path.is_file() or path.is_symlink():
            return {}
        try:
            data = json.loads(path.read_text('utf-8'))
            return data if isinstance(data, dict) and data.get('schema') == 'cinterforge.bedrock.worlds.v1' else {}
        except (OSError, ValueError):
            return {}

    def _save_world_settings(self, data: dict) -> None:
        self.run_root.mkdir(parents=True, exist_ok=True)
        target = self._world_settings_path()
        if target.is_symlink():
            raise RuntimeError('Refusing symlinked world settings')
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.run_root,
                                         prefix='world-settings-', delete=False) as output:
            temp = Path(output.name)
            json.dump({'schema': 'cinterforge.bedrock.worlds.v1', **data}, output, indent=2)
            output.write('\n')
            output.flush(); os.fsync(output.fileno())
        try:
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)

    @staticmethod
    def _login_home() -> Path:
        if os.name == 'nt':
            return Path(os.environ.get('USERPROFILE') or Path.home())
        try:
            import pwd
            return Path(pwd.getpwuid(os.getuid()).pw_dir)
        except (ImportError, KeyError, OSError):
            return Path.home()

    def _default_world_roots(self) -> list[Path]:
        home = self._login_home()
        roots: list[Path] = []
        if self.platform == 'win':
            roaming = Path(os.environ.get('APPDATA', str(home / 'AppData/Roaming')))
            local = Path(os.environ.get('LOCALAPPDATA', str(home / 'AppData/Local')))
            base = roaming / 'Minecraft Bedrock'
            users = base / 'Users'
            if users.is_dir():
                roots.extend(u / 'games/com.mojang/minecraftWorlds' for u in users.iterdir() if u.is_dir())
            roots.extend([base / 'Shared/games/com.mojang/minecraftWorlds',
                          roaming / 'Minecraft Education Edition/games/com.mojang/minecraftWorlds'])
            packages = local / 'Packages'
            if packages.is_dir():
                roots.extend(folder / 'LocalState/games/com.mojang/minecraftWorlds'
                             for folder in packages.iterdir() if folder.is_dir() and
                             (folder.name.startswith('Microsoft.MinecraftUWP_') or
                              folder.name.startswith('Microsoft.MinecraftEducationEdition')))
        elif self.platform == 'mac':
            base = home / 'Library/Application Support/minecraftpe'
            users = base / 'Users'
            if users.is_dir():
                roots.extend(u / 'games/com.mojang/minecraftWorlds' for u in users.iterdir() if u.is_dir())
            roots.extend([base / 'Shared/games/com.mojang/minecraftWorlds',
                          base / 'games/com.mojang/minecraftWorlds',
                          home / 'Library/Application Support/com.mojang/minecraftWorlds'])
        else:
            # Linux has no universal official Bedrock Edition save directory.
            # These are discovery candidates only; `bedrock path` is authoritative.
            roots.extend([home / '.local/share/minecraftpe/games/com.mojang/minecraftWorlds',
                          home / '.var/app/io.mrarm.mcpelauncher/data/mcpelauncher/games/com.mojang/minecraftWorlds',
                          home / 'minecraftWorlds'])
        return [r.resolve() for r in roots if r.is_dir() and not r.is_symlink()]

    def world_roots(self) -> list[Path]:
        settings = self._world_settings()
        custom = settings.get('root')
        if custom:
            root = Path(custom)
            return [root.resolve()] if root.is_dir() and not root.is_symlink() else []
        return list(dict.fromkeys(self._default_world_roots()))

    def set_world_path(self, raw: str) -> dict:
        with self._lock:
            if self._live_session_locked()[0] is not None:
                raise RuntimeError('Stop the Bedrock server before changing the world search path')
            if not isinstance(raw, str) or not raw.strip():
                raise ValueError('Expected a path to an existing minecraftWorlds directory')
            path = Path(raw).expanduser()
            if not path.is_dir() or path.is_symlink():
                raise ValueError('World search path must be an existing non-symlink directory: ' + str(path))
            path = path.resolve(strict=True)
            self._save_world_settings({'root': str(path)})
            return self.list_worlds()

    def list_worlds(self) -> dict:
        entries: list[dict] = []
        for root in self.world_roots():
            try:
                folders = sorted(root.iterdir(), key=lambda v: v.name.casefold())
            except OSError:
                continue
            for folder in folders:
                if folder.is_symlink() or not folder.is_dir() or not (folder / 'level.dat').is_file() or not (folder / 'db').is_dir():
                    continue
                name_file = folder / 'levelname.txt'
                try:
                    name = name_file.read_text('utf-8-sig', errors='replace')[:2048].strip() if name_file.is_file() else folder.name
                except OSError:
                    name = folder.name
                entries.append({'name': name or folder.name, 'folder': folder.name,
                                'path': str(folder.resolve()), 'root': str(root)})
        settings = self._world_settings()
        return {'roots': [str(r) for r in self.world_roots()], 'configured_root': settings.get('root'),
                'selected': settings.get('selected'), 'worlds': entries}

    _safe_world_copy = staticmethod(copy_managed_world)

    def run_world(self, name: str, *, launch: bool = True, source_world: dict | None = None, direct: bool = False) -> dict:
        with self._lock:
            # `bedrock run ""` explicitly reuses the previously chosen save;
            # never guess a world when no selection has been made.
            if not name.strip():
                selected = self._world_settings().get('selected') or {}
                name = str(selected.get('folder') or '')
                if not name:
                    raise ValueError('No Bedrock save selected; type bedrock start to list saves')
            inventory = [source_world] if source_world is not None else self.list_worlds()['worlds']
            matches = [world for world in inventory
                       if world['name'].casefold() == name.strip().casefold() or world['folder'].casefold() == name.strip().casefold()]
            if not matches:
                raise ValueError('No Bedrock save named ' + repr(name) + '; type bedrock start for the list')
            if len(matches) != 1:
                raise ValueError('Ambiguous Bedrock save name; use its unique folder name or set bedrock path')
            world = matches[0]
            source = Path(world['path'])
            if not (source / 'level.dat').is_file() or not (source / 'db').is_dir():
                raise RuntimeError('World disappeared before launch: ' + str(source))
            key = hashlib.sha256(str(source).encode('utf-8')).hexdigest()[:12]
            managed_name = 'CinterForge-' + key
            target = self.run_root / 'worlds' / managed_name
            if direct:
                target, legacy = direct_world_references(self.run_root, source)
                managed_name = target.name
            if not self.accepted() or not self.installed():
                raise RuntimeError('Install the official Bedrock server and accept its EULA before running a saved world')
            existing_pid, _, _ = self._live_session_locked()
            if existing_pid is not None:
                current = self._server_configuration().get('level-name', '')
                if current == managed_name:
                    if direct:
                        managed_world_target(self.run_root, target, direct_source=source)
                    return {**self.status(), 'source_world': str(source),
                            'active_world': str(self.run_root / 'worlds' / managed_name),
                            'world_name': world['name']}
                raise RuntimeError('A Bedrock VM is already running. Stop it explicitly before changing worlds.')
            self.run_root.mkdir(parents=True, exist_ok=True)
            # Install normally before the world copy, so default server.properties exists.
            self._prepare_run_tree()
            if direct:
                if (self.platform != 'linux' or not source.is_absolute()
                        or any(p.is_symlink() for p in (source, *source.parents, target.parent, *target.parent.parents))
                        or any(p.is_symlink() for p in source.rglob('*'))):
                    raise RuntimeError('Direct Bedrock hosting requires a real Linux world directory')
                # Migrate only a legacy link to this exact save. Never remove a
                # real gameplay directory or redirect another world's link.
                for reference in dict.fromkeys((target, legacy)):
                    if reference.is_symlink():
                        managed_world_target(self.run_root, reference, direct_source=source)
                    elif reference.exists():
                        raise RuntimeError('Existing independent Bedrock gameplay copy; preserve and reconcile it before direct hosting: ' + str(reference))
                if not target.is_symlink():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.symlink_to(source, target_is_directory=True)
                managed_world_target(self.run_root, target, direct_source=source)
                if legacy != target and legacy.is_symlink():
                    legacy.unlink()
                self._append_log('Direct Bedrock world: ' + str(target) + ' -> ' + str(source))
            else:
                if target.is_symlink():
                    raise RuntimeError('Refusing symlinked managed Bedrock world: ' + str(target))
                if not target.exists():
                    self._safe_world_copy(source, target)
                elif not (target / 'level.dat').is_file() or not (target / 'db').is_dir():
                    raise RuntimeError('Managed Bedrock world is incomplete: ' + str(target))
            config = self.run_root / 'server.properties'
            original = config.read_text('utf-8') if config.is_file() else ''
            lines = [line for line in original.splitlines() if not line.strip().startswith('level-name=')]
            lines.append('level-name=' + managed_name)
            temp = config.with_name('server.properties.tmp-' + uuid.uuid4().hex)
            try:
                temp.write_text('\n'.join(lines) + '\n', 'utf-8')
                os.replace(temp, config)
            finally:
                temp.unlink(missing_ok=True)
            self._save_world_settings({'root': self._world_settings().get('root'),
                                       'selected': world, 'management_selected': self._world_settings().get('management_selected')})
            # The desktop API prepares the managed copy first, then starts the
            # EXACT Setup-tested launcher in its own visible PTY Session.
            # Keep launch=True for existing non-UI callers of run_world().
            result = self.start() if launch else self.status()
            return {**result, 'source_world': str(source), 'active_world': str(target),
                    'world_name': world['name']}

    def _prepare_run_tree(self) -> None:
        self.run_root.mkdir(parents=True, exist_ok=True)
        sync_package_run_tree(self.package, self.run_root, self.target,
                              live=lambda: self._live_session_locked()[0] is not None,
                              report=self._append_log)

    def installed(self) -> bool:
        executable = 'bedrock_server.exe' if self.target == 'win' else 'bedrock_server'
        return (self.package / 'receipt.json').is_file() and (self.package / executable).is_file()

    def _server_configuration(self) -> dict:
        """Report the user's actual world/port, never imply network reachability."""
        settings = {}
        properties = self.run_root / 'server.properties'
        if properties.is_file() and not properties.is_symlink():
            try:
                for line in properties.read_text(encoding='utf-8', errors='replace').splitlines():
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        if key.strip() in ('server-name', 'level-name', 'server-port',
                                           'server-portv6', 'enable-lan-visibility'):
                            settings[key.strip()] = value.strip()
            except OSError:
                pass
        return settings

    def lan_discovery(self, *, timeout: float = 1.5) -> dict:
        # The host's LAN scan does not prove reachability of the bridged guest.
        # Old NAT relay markers in persistent logs are historical and must not
        # be shown as evidence about a current native-bridged server.
        return {'servers': discover_lan_bedrock(timeout=timeout),
                'relay_events': [], 'scope': 'host UDP scan, not a guest readiness test'}

    def _log_path(self) -> Path:
        base = self.log_root
        return base / f'{self.app}.log'

    def _session_record(self) -> dict:
        try:
            if self._session_file.is_symlink():
                return {}
            value = json.loads(self._session_file.read_text('utf-8'))
            if isinstance(value, dict) and value.get('schema') == 'cinterforge.bedrock.console.v1':
                return value
        except (OSError, ValueError, TypeError):
            pass
        return {}

    def _launcher_pid_matches(self, pid: int) -> bool:
        """Verify both process identity and the exact world directory.

        Some /bin/sh implementations exec the last command in the launcher,
        so the original script name may disappear from process arguments.
        In that case confirm the CinterBDSVM executable AND its inherited cwd.
        """
        if self.platform != 'mac' or not isinstance(pid, int) or pid <= 1:
            return False
        try:
            result = subprocess.run(['ps', '-ww', '-p', str(pid), '-o', 'command='],
                                    capture_output=True, text=True, timeout=2, check=False)
            command = result.stdout.strip() if result.returncode == 0 else ''
            if 'run-mac-bds.sh' in command and str(self.run_root) in command:
                return True
            launcher = str(self.resources / 'CinterForgeServer/Dependencies/LinuxKit/mac/arm64/CinterBDSVM')
            if launcher not in command:
                return False
            # lsof is built into macOS. Verify process cwd rather than assuming
            # an unrelated VM with the same executable serves this world.
            cwd = subprocess.run(['lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'],
                                 capture_output=True, text=True, timeout=2, check=False)
            return cwd.returncode == 0 and str(self.run_root) in [
                line[1:] for line in cwd.stdout.splitlines() if line.startswith('n')]
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _external_vm_pid(self) -> int | None:
        """Find the existing VM without launching, stopping, or probing the LAN."""
        if self.platform != 'mac':
            return None
        record = self._session_record()
        try:
            pid = int(record.get('pid', 0))
        except (TypeError, ValueError):
            pid = 0
        if self._launcher_pid_matches(pid):
            return pid
        # The previous release had no session record. Discover its VM by its
        # launcher args or, when /bin/sh exec'd Swift, by the VM cwd.
        try:
            result = subprocess.run(['ps', '-ww', '-axo', 'pid=,command='],
                                    capture_output=True, text=True, timeout=3, check=False)
            if result.returncode:
                return None
            for line in result.stdout.splitlines():
                bits = line.strip().split(None, 1)
                if len(bits) != 2:
                    continue
                command = bits[1]
                if ('run-mac-bds.sh' not in command and 'CinterBDSVM' not in command):
                    continue
                candidate = int(bits[0])
                if self._launcher_pid_matches(candidate):
                    return candidate
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        return None

    def _live_session_locked(self) -> tuple[int | None, bool, bool]:
        """(pid, owned by this manager, reconnectable console)."""
        process = self._process
        if process is not None and process.poll() is None:
            if (self._terminal_session is not None and
                    self._terminal_session.process is process and
                    not self._terminal_session.closed):
                return process.pid, True, True
            if self.platform != 'mac':
                return process.pid, True, process.stdin is not None
            return process.pid, True, self._fifo_is_live() or getattr(process, 'stdin', None) is not None
        pid = self._external_vm_pid()
        record = self._session_record()
        return pid, False, bool(pid and record.get('pid') == pid and self._fifo_is_live())

    def _fifo_is_live(self) -> bool:
        try:
            return not self._console_fifo.is_symlink() and stat.S_ISFIFO(self._console_fifo.stat().st_mode)
        except OSError:
            return False

    def _send_console_locked(self, command: str, *, pid: int, own: bool, attachable: bool) -> None:
        # Direct PTY: the visible Bedrock tab is the console. There is no
        # detached FIFO or hidden Minecraft command channel for this launch.
        terminal = self._terminal_session
        if terminal is not None and own and terminal.process.pid == pid and not terminal.closed:
            terminal.write(command + '\n')
            return
        if attachable and self.platform == 'mac' and self._fifo_is_live():
            # O_NONBLOCK prevents a dead reader or orphaned FIFO from hanging
            # the HTTP request. Each Minecraft command fits in one atomic write.
            fd = os.open(self._console_fifo, os.O_WRONLY | os.O_NONBLOCK)
            try:
                payload = (command + '\n').encode('utf-8')
                if os.write(fd, payload) != len(payload):
                    raise OSError('Partial Bedrock console command write')
            finally:
                os.close(fd)
            return
        if own and self._process is not None and self._process.stdin is not None:
            self._process.stdin.write((command + '\n').encode('utf-8'))
            self._process.stdin.flush()
            return
        raise RuntimeError('Bedrock VM is running, but this older launch has no reconnectable '
                           'console endpoint. Keep playing; the VM will not be restarted. '
                           'Console control requires one later, deliberate restart.')

    def _record_launch(self, pid: int) -> None:
        self._session_file.parent.mkdir(parents=True, exist_ok=True)
        data = {'schema': 'cinterforge.bedrock.console.v1', 'pid': pid,
                'log_offset': self._launch_offset, 'created': time.time(),
                'world_root': str(self.run_root)}
        temp = self._session_file.with_name('console-session-' + uuid.uuid4().hex + '.tmp')
        try:
            temp.write_text(json.dumps(data) + '\n', encoding='utf-8')
            temp.chmod(0o600)
            os.replace(temp, self._session_file)
        finally:
            temp.unlink(missing_ok=True)

    def _refresh_readiness_locked(self, pid: int | None = None, owned: bool | None = None) -> None:
        """Observe output only; absence of a marker never means a live VM stopped."""
        if owned is None:
            pid, owned, _ = self._live_session_locked()
        if pid is None or self._ready:
            return
        record = self._session_record()
        # Recover the same launch's log offset after the HTTP service restarts.
        offset = self._launch_offset if owned else int(record.get('log_offset', 0) or 0)
        path = self._log_path()
        try:
            with path.open('rb') as stream:
                stream.seek(0, 2)
                end = stream.tell()
                stream.seek(max(0, min(offset, end), end - 262144))
                output = stream.read()
        except OSError:
            output = b''
        if b'Server started.' in output:
            self._ready = True
        elif owned and self._process is not None and self._process.poll() is not None:
            errors = [line for line in output.decode('utf-8', errors='replace').splitlines()
                      if ('CINTER_VM_ERROR' in line or 'CINTER_BDS_ERROR' in line)]
            self._startup_error = ' | '.join(errors[-4:]) or f'VM exited; see {path}'

    def status(self) -> dict:
        with self._lock:
            pid, owned, attachable = self._live_session_locked()
            self._refresh_readiness_locked(pid=pid, owned=owned)
            if pid is None and self._process is not None and self._process.poll() is not None and not self._startup_error:
                self._startup_error = f'Bedrock VM launcher exited (code {self._process.returncode}); see {self._log_path()}'
            live = pid is not None
            return {'platform': self.target, 'host': self.platform, 'application': self.app,
                    'server_configuration': self._server_configuration(),
                    'world_selection': self._world_settings(), 'world_search_roots': [str(p) for p in self.world_roots()],
                    'run_root': str(self.run_root),
                    'network_verified': False,  # Guest LAN connections are verified by players, not the VM PID.
                    'guest_nat': False,
                    'eula_accepted': self.accepted(), 'installed': self.installed(),
                    'running': live, 'starting': live and not self._ready,
                    'server_ready': self._ready and live,
                    'console_available': live and attachable,
                    'externally_managed': live and not owned,
                    'startup_error': self._startup_error,
                    'pid': pid,
                    'installing': bool(self._install_thread and self._install_thread.is_alive()),
                    'install_progress': self._install_progress, 'install_error': self._install_error,
                    'log_path': str(self.install_log), 'log_error': self._log_error,
                    'event_cursor': self._event_id,
                    'install_root': str(self.root), 'steamapps': None}

    def install(self, progress: Callable[[str], None] | None = None) -> dict:
        def report(message: str) -> None:
            if progress is not None:
                progress(message)

        if not self.accepted():
            raise PermissionError('Review and accept the Bedrock EULA in the WebView before downloading')
        if self.installed():
            return self.status()
        report('Resolving latest stable Bedrock server and verified SHA-256...')
        entry = self._manifest()
        self.package_dir.mkdir(parents=True, exist_ok=True)
        self.run_root.mkdir(parents=True, exist_ok=True)
        # Temporary download/extraction is removed on success or failure.
        with tempfile.TemporaryDirectory(prefix='bedrock-stage-', dir=self.package_dir) as temp:
            root = Path(temp)
            archive = root / 'server.zip'
            source_url = _checked_url(entry['url'])
            report('Downloading official Minecraft Bedrock server: ' + source_url)
            download_official_bedrock(source_url, archive, progress=report)
            report(f'Archive ready ({archive.stat().st_size / 1048576:.1f} MiB); verifying SHA-256...')
            self._install_archive_payload(archive, root, entry, report)
        # The immutable receipt inside the installed tree pins these bytes;
        # there is no separate package manifest for users to create or maintain.
        report('Bedrock installed at ' + str(self.package))
        return self.status()

    def _install_archive_payload(self, archive: Path, root: Path, entry: dict, report) -> None:
        """Install verified official bytes through the existing transactional owner."""
        if (archive.is_symlink() or self.package.is_symlink() or self.package_dir.is_symlink() or
                any(parent.is_symlink() for parent in self.package_dir.parents)):
            raise RuntimeError('Refusing linked official Bedrock installation')
        checksum = _sha256(archive)
        if checksum != entry['sha256'].lower():
            raise RuntimeError('Bedrock archive checksum mismatch; installation aborted')
        report('SHA-256 verified; extracting official package...')
        payload = root / 'payload'
        payload.mkdir()
        _safe_extract(archive, payload)
        executable = payload / ('bedrock_server.exe' if self.target == 'win' else 'bedrock_server')
        if not executable.is_file():
            raise RuntimeError('Official Bedrock binary missing from verified archive')
        if self.target == 'linux':
            executable.chmod(executable.stat().st_mode | 0o111)
        if self.platform == 'mac':
            # LinuxKit runs Bedrock under Rosetta using the same guest
            # runtime closure already staged by `./Cinter stage mac`.
            # Do not copy LinuxKit source or invent another guest installer.
            guest = self.resources / 'CinterForgeServer/Dependencies/LinuxKit/mac/arm64'
            tools = guest / 'GuestRuntime'
            for required in ('CinterBDSVM', 'cinter-bds-kernel',
                             'cinter-bds-initrd.img', 'cinter-bds-cmdline'):
                if not (guest / required).is_file():
                    raise RuntimeError('LinuxKit/Rosetta guest not staged: ' + str(guest / required))
            for required in ('glibc-x86_64/ld-linux-x86-64.so.2',
                             'cinter-nethernet-probe'):
                if not (tools / required).is_file():
                    raise RuntimeError('LinuxKit guest dependency missing: ' + str(tools / required))
            shutil.copytree(tools, payload / '.cinter')
        (payload / 'receipt.json').write_text(json.dumps({
            'schema': 'cinterforge.bedrock.package.v1', 'sha256': checksum,
            'source': entry['url'], 'platform': self.target,
            'version': entry.get('version')}, indent=2) + '\n')
        # A damaged prior application download can be replaced only after
        # the new official ZIP is fully verified. Preserve rollback until
        # the new payload has been promoted; no user worlds live here.
        previous = self.package_dir / 'previous-incomplete'
        if self.package.exists():
            if previous.exists():
                raise RuntimeError('Prior incomplete Bedrock package needs inspection: ' + str(previous))
            self.package.rename(previous)
        try:
            payload.rename(self.package)
        except Exception:
            if previous.exists(): previous.rename(self.package)
            raise
        if previous.exists(): shutil.rmtree(previous)

    def install_for_hosting(self) -> None:
        """Installed desktop: reuse the pinned official package or acquire it after consent.

        No developer Setup archive, receipt, or source checkout is required.
        The shared official package is reused by both desktop launch paths.
        """
        if not self.accepted():
            raise PermissionError('Bedrock EULA acceptance required before installation')
        with self._lock:
            if self._live_session_locked()[0] is not None:
                raise RuntimeError('Stop Bedrock before preparing hosting')
            if any(p.is_symlink() for p in (self.package, self.package_dir, *self.package_dir.parents)):
                raise RuntimeError('Refusing linked official Bedrock package')
            entry = compatible_bds_entry(self.target)
            if self.installed():
                try:
                    receipt = self.package / 'receipt.json'
                    executable = self.package / ('bedrock_server.exe' if self.target == 'win' else 'bedrock_server')
                    if receipt.is_symlink() or executable.is_symlink():
                        raise ValueError('Linked official package member')
                    verified_bds_receipt(json.loads(receipt.read_text('utf-8')), self.target)
                    if self.platform != 'mac' or all((self.package / '.cinter' / name).is_file()
                            for name in ('glibc-x86_64/ld-linux-x86-64.so.2', 'cinter-nethernet-probe')):
                        return
                except (OSError, ValueError, TypeError) as exc:
                    self._append_log('Bedrock package update required: ' + str(exc))
            self.package_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='bedrock-stage-', dir=self.package_dir) as temp:
                root = Path(temp)
                archive = root / 'server.zip'
                self._append_log('Installing display-compatible official Bedrock ' + entry['version'])
                download_official_bedrock(_checked_url(entry['url']), archive, progress=self._append_log)
                self._install_archive_payload(archive, root, entry, self._append_log)

    def install_from_setup(self) -> None:
        """Offline pinned installation for standalone CraftMaster; no network fallback."""
        if not self.accepted():
            raise PermissionError('Bedrock EULA acceptance required before installation')
        with self._lock:
            if self._live_session_locked()[0] is not None:
                raise RuntimeError('Stop Bedrock before preparing standalone hosting')
            if self.package.is_symlink() or self.package_dir.is_symlink():
                raise RuntimeError('Refusing linked official Bedrock package')
            archive = official_bedrock_archive(self.builds, self.target)
            entry = compatible_bds_entry(self.target)
            if self.installed():
                try:
                    receipt = self.package / 'receipt.json'
                    if receipt.is_symlink():
                        raise ValueError('Linked official package receipt')
                    verified_bds_receipt(json.loads(receipt.read_text('utf-8')), self.target)
                    executable = 'bedrock_server.exe' if self.target == 'win' else 'bedrock_server'
                    installed = self.package / executable
                    with zipfile.ZipFile(archive) as original, original.open(executable) as stream:
                        expected = hashlib.file_digest(stream, 'sha256').hexdigest()
                    if (not installed.is_symlink() and _sha256(installed) == expected and
                            (self.platform != 'mac' or all((self.package / '.cinter' / name).is_file()
                                for name in ('glibc-x86_64/ld-linux-x86-64.so.2', 'cinter-nethernet-probe')))):
                        return
                except (OSError, ValueError, TypeError):
                    pass
            self.package_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='bedrock-stage-', dir=self.package_dir) as temp:
                self._install_archive_payload(archive, Path(temp), entry, self._append_log)

    def _run_command(self) -> tuple[list[str], dict[str,str]]:
        if self.platform == 'mac':
            return mac_bedrock_run_command(self.resources, self.run_root)
        executable = self.run_root / ('bedrock_server.exe' if self.platform == 'win' else 'bedrock_server')
        return [str(executable)], {}

    def start(self) -> dict:
        with self._lock:
            if not self.accepted():
                raise PermissionError('Bedrock EULA acceptance required')
            if not self.installed():
                raise RuntimeError('Bedrock package not installed')
            # Never launch a second VM just because the Python API restarted.
            if self._live_session_locked()[0] is not None:
                return self.status()
            self._prepare_run_tree()
            command, extra = self._run_command()
            log_path = self._log_path()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            self._launch_offset = log_path.stat().st_size if log_path.exists() else 0
            self._ready = False
            self._startup_error = ''
            self._log_stream = log_path.open('ab')
            input_fd = None
            input_arg = subprocess.PIPE
            try:
                if self.platform == 'mac':
                    # The VM owns this FIFO's read descriptor. The *next* API
                    # process can reopen the write side while the VM keeps running.
                    self._console_fifo.parent.mkdir(parents=True, exist_ok=True)
                    if self._console_fifo.is_symlink():
                        raise RuntimeError('Refusing symlinked Bedrock console path')
                    if self._console_fifo.exists():
                        if not self._fifo_is_live():
                            raise RuntimeError('Bedrock console path exists and is not a FIFO')
                        self._console_fifo.unlink()  # no live VM owns it (checked above)
                    os.mkfifo(self._console_fifo, 0o600)
                    input_fd = os.open(self._console_fifo, os.O_RDWR)
                    input_arg = input_fd
                self._process = subprocess.Popen(command, cwd=self.run_root,
                    stdin=input_arg, stdout=self._log_stream, stderr=subprocess.STDOUT,
                    env=dict(os.environ, **extra), start_new_session=(os.name != 'nt'))
                if self.platform == 'mac':
                    self._record_launch(self._process.pid)
                    self._watch_vm(self._process.pid)
            except Exception:
                # If console setup or the watchdog fails after Popen, do not
                # abandon a live VM without an owner. Only this Popen child and
                # its new process group are eligible for emergency cleanup.
                launched = self._process
                if launched is not None and launched.poll() is None:
                    if os.name != 'nt':
                        os.killpg(launched.pid, signal.SIGTERM)
                    else:
                        launched.terminate()
                    try:
                        launched.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        if os.name != 'nt':
                            os.killpg(launched.pid, signal.SIGKILL)
                        else:
                            launched.kill()
                        launched.wait(timeout=4)
                self._close_watchdog()
                self._process = None
                self._log_stream.close(); self._log_stream = None
                raise
            finally:
                if input_fd is not None:
                    os.close(input_fd)
            # Detect failed launcher/VM setup before returning a successful
            # launch acknowledgement. Do not wait for Bedrock readiness here.
            if self._process is not None:
                try:
                    self._process.wait(timeout=0.8)
                except subprocess.TimeoutExpired:
                    pass
                else:
                    code = self._process.returncode
                    try:
                        with log_path.open('rb') as stream:
                            stream.seek(max(self._launch_offset, log_path.stat().st_size - 8192))
                            tail = stream.read().decode('utf-8', errors='replace').strip()
                    except OSError:
                        tail = ''
                    self._startup_error = f'VM launcher exited immediately (code {code}). ' + tail[-1600:]
                    self._close_watchdog()
                    raise RuntimeError(self._startup_error)
            return self.status()

    def console_output(self, offset: int = -1) -> dict:
        """Follow VM logs even after the HTTP service was replaced."""
        with self._lock:
            state = self.status()
            path = self._log_path()
            try:
                with path.open('rb') as stream:
                    stream.seek(0, 2)
                    end = stream.tell()
                    start = end if offset < 0 else max(0, min(int(offset), end))
                    start = max(start, end - 32768)
                    stream.seek(start)
                    raw = stream.read(32768)
                return {'running': state['running'], 'starting': state['starting'],
                        'console_available': state['console_available'],
                        'output': raw.decode('utf-8', errors='replace'), 'offset': start + len(raw)}
            except FileNotFoundError:
                return {'running': state['running'], 'starting': state['starting'],
                        'console_available': state['console_available'], 'output': '', 'offset': 0}

    def console_command(self, command: str) -> dict:
        """Send one command to the active BDS console through its stdin/VM serial path.

        This operates on the already-running managed server. It must not
        inadvertently launch a second instance or write into a shell.
        """
        if not isinstance(command, str):
            raise ValueError('Minecraft console command must be text')
        command = command.strip()
        if command.startswith('/'):
            command = command[1:].lstrip()
        if not command or len(command.encode('utf-8')) > 2048 or any(c in command for c in '\r\n\x00'):
            raise ValueError('Provide one Minecraft console command (maximum 2048 bytes, no newlines)')
        if command.split(None, 1)[0].lower() in ('stop', 'quit'):
            raise ValueError('Use bedrock stop for a controlled server shutdown')
        with self._lock:
            pid, owned, attachable = self._live_session_locked()
            if pid is None:
                raise RuntimeError('Bedrock server is not running; use bedrock run <save name>')
            try:
                # BDS receives console input through a bounded serial/PTY path
                # on macOS. Pace host-generated commands across server ticks;
                # receipt-bearing script events also wait for native execution.
                if self.platform == 'mac':
                    remaining = 0.12 - (time.monotonic() - self._last_console_write)
                    if remaining > 0:
                        time.sleep(remaining)
                self._send_console_locked(command, pid=pid, own=owned, attachable=attachable)
                self._last_console_write = time.monotonic()
            except (BrokenPipeError, OSError, ValueError) as exc:
                raise RuntimeError('Bedrock console input is no longer connected: ' + str(exc)) from exc
            return {'sent': True, 'command': command, 'pid': pid,
                    'note': 'Submitted to server console; execution is not confirmed until BDS responds.'}

    def _wait_for_mac_vm_exit_locked(self, pid: int, seconds: float) -> bool:
        """Check the *actual* managed VM, not just a possibly dead shell parent."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not self._launcher_pid_matches(pid):
                return self._external_vm_pid() is None
            time.sleep(0.2)
        return not self._launcher_pid_matches(pid) and self._external_vm_pid() is None

    def _stop_mac_vm_without_console_locked(self, pid: int) -> None:
        """Explicit operator stop/restart of an orphaned old LinuxKit VM.

        The Swift VM already watches .cinter/vm-stop-request. That is a VM
        power-off, NOT a graceful BDS 'stop'; reserve it for an explicit operator
        action, never for status, run_world, or minecraft. If the older VM does
        not honor the request, signal only an identity-verified managed process.
        """
        if not self._launcher_pid_matches(pid):
            if self._external_vm_pid() is None:
                return  # It exited independently during the request.
            raise RuntimeError('Bedrock VM identity changed; refusing to stop an unverified process')
        directory = self.run_root / '.cinter'
        request = directory / 'vm-stop-request'
        if directory.is_symlink() or request.is_symlink():
            raise RuntimeError('Refusing symlinked Bedrock VM stop-request path')
        directory.mkdir(parents=True, exist_ok=True)
        temp = request.with_name('vm-stop-request-' + uuid.uuid4().hex + '.tmp')
        try:
            temp.write_text('0\n', encoding='ascii')
            os.replace(temp, request)
        finally:
            temp.unlink(missing_ok=True)
        if self._wait_for_mac_vm_exit_locked(pid, 12):
            return
        # The older launcher may predate the host-side VM stop watcher. The
        # operator explicitly requested shutdown: terminate only the verified
        # VM's isolated process session, not unrelated macOS or Minecraft jobs.
        if not self._launcher_pid_matches(pid):
            raise RuntimeError('Managed VM identity changed while stopping; not signaling a new PID')
        try:
            group = os.getpgid(pid)
        except ProcessLookupError:
            if self._external_vm_pid() is None:
                return
            raise RuntimeError('Bedrock VM PID disappeared but another managed VM is still running')
        if group != pid and not self._launcher_pid_matches(group):
            raise RuntimeError('Managed VM process group is not owned by its verified launcher; refusing forced shutdown')
        os.killpg(group, signal.SIGTERM)
        if self._wait_for_mac_vm_exit_locked(pid, 5):
            return
        if not self._launcher_pid_matches(pid) or os.getpgid(pid) != group:
            raise RuntimeError('VM identity changed after termination request; refusing further signals')
        os.killpg(group, signal.SIGKILL)
        if not self._wait_for_mac_vm_exit_locked(pid, 4):
            raise RuntimeError('Bedrock VM still running after explicit stop; refusing to start another VM')

    def stop(self, *, graceful_only=False) -> dict:
        with self._lock:
            pid, owned, attachable = self._live_session_locked()
            if pid is not None:
                if self.platform == 'mac':
                    if attachable:
                        # Prefer the Bedrock 'stop' command, allowing the world
                        # to be saved before the guest shuts down its own VM.
                        try:
                            self._send_console_locked('stop', pid=pid, own=owned, attachable=True)
                        except OSError:
                            if graceful_only: raise
                            pass  # Explicit stop can fall back to VM shutdown.
                        if not self._wait_for_mac_vm_exit_locked(pid, 180 if graceful_only else 12):
                            if graceful_only: raise RuntimeError('Bedrock did not finish saving; conversion blocked')
                            current = self._external_vm_pid()
                            if current is None and self._launcher_pid_matches(pid):
                                current = pid
                            if current is not None:
                                self._stop_mac_vm_without_console_locked(current)
                    else:
                        if graceful_only: raise RuntimeError('Bedrock console unavailable; cannot confirm clean shutdown')
                        # The old launch cannot receive stdin; the operator's
                        # explicit 'bedrock stop' is authority to shut it down.
                        self._stop_mac_vm_without_console_locked(pid)
                    if self._external_vm_pid() is not None:
                        raise RuntimeError('Managed VM remains alive; not claiming it stopped')
                else:
                    self._send_console_locked('stop', pid=pid, own=owned, attachable=attachable)
                    if owned and self._process:
                        try:
                            self._process.wait(timeout=180 if graceful_only else 12)
                            if graceful_only and self._process.returncode != 0:
                                raise RuntimeError('Bedrock did not exit cleanly; conversion blocked')
                        except subprocess.TimeoutExpired:
                            if graceful_only: raise RuntimeError('Bedrock did not finish saving; conversion blocked')
                            self._process.terminate()
                            try: self._process.wait(timeout=4)
                            except subprocess.TimeoutExpired:
                                self._process.kill()
                                self._process.wait(timeout=4)
            self._close_watchdog()
            self._process = None
            self._terminal_session = None
            self._ready = False
            self._startup_error = ''
            if self._log_stream is not None:
                self._log_stream.close()
                self._log_stream = None
            return self.status()

    def restart(self) -> dict:
        """Operator-requested recovery of the same managed world and console."""
        with self._lock:
            if not self.accepted() or not self.installed():
                raise RuntimeError('Bedrock must be installed and EULA accepted before restart')
            # Never overwrite a live world. Stop precisely this managed VM and
            # wait for it to disappear before allowing start() to reuse Run/.
            self.stop()
            if self._live_session_locked()[0] is not None:
                raise RuntimeError('Previous Bedrock VM is still alive; restart aborted')
            state = self.start()
            if not state.get('running') or not state.get('console_available'):
                raise RuntimeError('Bedrock replacement did not establish a live console input')
            return state

def _vm_watchdog_main(argv: list[str]) -> int:
    """Short-lived Bedrock VM watchdog, never an independent server daemon."""
    if len(argv) != 4:
        raise ValueError('Invalid lifecycle Bedrock VM watchdog arguments')
    builds, system, pid_text, owner_text = argv
    pid, native_owner = int(pid_text), int(owner_text)
    if pid <= 1 or native_owner <= 1 or system != 'mac':
        raise ValueError('Invalid Bedrock watchdog identity')
    installed = os.environ.get('CINTER_CRAFTMASTER_INSTALLED_SERVERS')
    resources = os.environ.get('CINTER_CRAFTMASTER_INSTALLED_RESOURCES')
    manager = CinterForgeLifecycleBedrock(Path(builds), system, installed_servers=Path(installed) if installed else None,
                                         resources=Path(resources) if resources else None)
    while True:
        if not manager._launcher_pid_matches(pid):
            return 0
        readable, _, _ = select.select([sys.stdin.buffer], [], [], 1.0)
        if readable and not os.read(sys.stdin.fileno(), 1):
            break
        try:
            os.kill(native_owner, 0)
        except ProcessLookupError:
            break
    # A new Terminal process/session must not be stopped accidentally.
    if manager._launcher_pid_matches(pid):
        try:
            manager.stop()
        except Exception as error:
            print('[BEDROCK WATCHDOG] VM cleanup failed: ' + str(error),
                  file=sys.stderr, flush=True)
            return 1
    return 0

def require_bedrock_eula(builds: Path, platform_name: str = 'mac', *,
                          input_fn: Callable[[str], str] | None = None,
                          interactive: bool | None = None,
                          app: str | None = None, installed_servers: Path | None = None) -> None:
    """Require recorded consent before the existing Bedrock installer runs.

    The prompt is intended for developers using ./Cinter setup all in a real
    terminal. A noninteractive runner must use an existing explicit acceptance
    receipt (for example, one collected in the trusted app WebView).
    """
    builds = Path(builds).resolve()
    manager = CinterForgeLifecycleBedrock(builds, platform_name, app=app, installed_servers=installed_servers)
    if manager.accepted():
        return

    print(f'\n[{manager.app}] Minecraft Bedrock Dedicated Server license', flush=True)
    print(f'Official EULA:          {EULA_URL}', flush=True)
    print(f'Official Privacy Policy: {PRIVACY_URL}', flush=True)
    print(f'Official server download: {DOWNLOAD_URL}', flush=True)
    print('Review these terms before accepting. No server download has started.', flush=True)

    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        raise RuntimeError('Bedrock EULA acceptance is required. Run Setup '
                           'in an interactive terminal to review the official links '
                           'and accept, or use the trusted application WebView.')

    response = input_fn if input_fn is not None else input
    try:
        answer = response("Type 'accept' to agree to the Minecraft Bedrock EULA "
                          "and Privacy Policy (anything else declines): ")
    except (EOFError, KeyboardInterrupt) as exc:
        raise RuntimeError('Bedrock EULA not accepted; installation cancelled') from exc
    if answer.strip().lower() != 'accept':
        raise RuntimeError('Bedrock EULA not accepted; no server download is permitted')
    manager.accept(True)  # Same acceptance receipt as the trusted WebView.
    print(f'[{manager.app}] Bedrock EULA acceptance recorded: {manager.receipt}', flush=True)


def bedrock_archive_path(builds: Path, target: str) -> Path:
    if target not in ('linux', 'win'):
        raise ValueError('Unsupported Bedrock archive target: ' + target)
    return builds / 'Applications/CinterForgeCraftMaster/Server/Bedrock/Downloads' / f'bedrock-server-{target}.zip'


def official_bedrock_archive(builds: Path, target: str) -> Path:
    """Read-only lookup. Build/Test never download or silently accept a new version."""
    archive = bedrock_archive_path(builds, target)
    if archive.is_symlink() or not archive.is_file() or _sha256(archive) != compatible_bds_entry(target)['sha256']:
        raise RuntimeError(f'Missing or incompatible Setup Bedrock archive: {archive}; run Setup')
    return archive


def prepare_official_bedrock_archive(builds: Path, target: str, *, system: str,
                                     app: str | None = None) -> Path:
    """Setup-only acquisition, after explicit installation-scoped consent."""
    archive = bedrock_archive_path(builds, target)
    manager = CinterForgeLifecycleBedrock(builds, system, app=app)
    if not manager.accepted():
        raise PermissionError('Bedrock EULA acceptance required before acquiring official archive')
    entry = compatible_bds_entry(target)
    if archive.is_symlink() or any(p.is_symlink() for p in archive.parents):
        raise RuntimeError('Unsafe linked Setup Bedrock archive: ' + str(archive))
    archive.parent.mkdir(parents=True, exist_ok=True)
    # Reuse already verified bytes from the old Terminal cache once. No copy
    # of an unverified archive and no migration during Build or Test.
    legacy = builds / 'Intermediates/CinterForgeTerminal/LinuxKit/Downloads' / archive.name
    if not archive.exists() and legacy.is_file() and not legacy.is_symlink() and _sha256(legacy) == entry['sha256']:
        os.replace(legacy, archive)
    if archive.is_file() and _sha256(archive) == entry['sha256']:
        print(f'[BEDROCK SETUP] Verified {target} official archive {entry["version"]}', flush=True)
        return archive
    # The final cache is never promoted before the official pin and ZIP pass.
    # Retain failed transfers and curl diagnostics under Builds. Only the
    # final verified ZIP is promoted; no automatic removal of failed scratch.
    pending = Path(tempfile.mkdtemp(prefix='bedrock-download-', dir=archive.parent)) / archive.name
    print(f'[BEDROCK SETUP] Acquiring {target} official BDS {entry["version"]} from {entry["url"]}', flush=True)
    download_official_bedrock(entry['url'], pending)
    if _sha256(pending) != entry['sha256']:
        raise RuntimeError(f'Official {target} Bedrock archive SHA-256 mismatch; retained {pending}')
    executable = 'bedrock_server.exe' if target == 'win' else 'bedrock_server'
    with zipfile.ZipFile(pending) as package:
        if package.testzip() is not None or executable not in package.namelist():
            raise RuntimeError(f'Official {target} Bedrock archive is missing its server executable; retained {pending}')
    os.replace(pending, archive)
    return archive


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--vm-watchdog':
        raise SystemExit(_vm_watchdog_main(sys.argv[2:]))
    raise SystemExit('Lifecycle Bedrock module is not an application entry point')
