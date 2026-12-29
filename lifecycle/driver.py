"""Standalone CraftMaster CLI lifecycle.

Setup provisions/verifies inputs; Build compiles unpacked native executables;
Stage copies only accepted build outputs; Test checks staged payload;
Publish alone creates ZIPs, checks CDN connections, uploads and verifies.
"""
from __future__ import annotations

from lifecycle.application_paths import application_root, projects_root
try:
    from data.story_paths import authored_root, authored_member, project_member
except ImportError:
    from story_paths import authored_root, authored_member, project_member

import argparse
import codecs
from contextlib import contextmanager
import datetime as dt
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
import uuid
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from lifecycle import minecraft_data
from data import CinterForgeJava as java_runtime

REPO = Path(__file__).resolve().parents[1]
BUILDS = Path(os.environ.get('CINTER_BUILDS_ROOT', str(REPO.parent / 'Builds'))).resolve()
ROOT = BUILDS / 'Applications/CinterForgeCraftMaster'
LOGS = Path(os.environ.get('CINTER_CRAFTMASTER_LOG_ROOT',
                            str(application_root() / 'Logs/CinterForgeCraftMaster'))) / 'Lifecycle'
TARGETS = ('mac', 'linux', 'win')
# Installed desktop service sets its writable server root explicitly.
INSTALLED_SERVERS = None
INSTALLED_RESOURCES = None
VERSION = '0.2.0'
SCHEMA = 'cinterforge.craftmaster.distribution.v1'
DATA = ('Resources.json', 'Contours.json', 'MCTemplate.mcworld',
        'world-template.htm', 'zoomify-viewer.min.js', 'CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js', 'TownNames.json', 'preview.py', 'portfolio.py', 'portfolio.html', 'world_authoring.py', 'world_commands.py', 'BedrockUpdate.json',
        'BedrockReport/views/BedrockReport.html', 'BedrockReport/client/minecraft/CinterForgeBedrockReport.js',
        'BedrockReport/css/card-frames.css', 'BedrockReport/cards/WorldCard.png',
        'java_server.py', 'craftu_construct.py', 'JavaGenerate.mcfunction', 'CinterForgeJava.py', 'management.py',
        'CinterForgeBedrockAccess.py', 'CinterForgeBedrockProperties.py', 'CinterForgeLifecycleBedrock.py')
# Acceptance world is deliberately fixed: never substitute the newest save.
ACCEPTANCE_WORLD = 'Candlewood (Candlewood)'
JAVA_SMOKE_NAME = 'CinterForge TestGrounds'
JAVA_SMOKE_SIZE = 1024
PREFIX = 'CinterForgeCraftMaster/Distribution'
CHANNELS = {'internal': ('cdn-assets-dev', PREFIX),
            'beta': ('cinterforge', PREFIX + '/beta'),
            'release': ('cinterforge', PREFIX)}


def say(message: str) -> None:
    print('[CRAFTMASTER] ' + message, flush=True)


def sha(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b''):
            hasher.update(block)
    return hasher.hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.part')
    pending.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    os.replace(pending, path)


def exe_name() -> str:
    return 'CinterForgeCraftMaster.exe' if os.name == 'nt' else 'CinterForgeCraftMaster'


def target_exe(target: str) -> str:
    return 'CinterForgeCraftMaster.exe' if target == 'win' else 'CinterForgeCraftMaster'


def native_target() -> str:
    return {'Darwin': 'mac', 'Linux': 'linux', 'Windows': 'win'}[platform.system()]


def targets_for(selection: str) -> tuple[str, ...]:
    if selection == 'all':
        return TARGETS
    if selection in TARGETS:
        return (selection,)
    raise ValueError('Expected target mac|linux|win|all')


def asset_check(root: Path, *, authored=False) -> None:
    # Source validation reads the external project; installed/Stage validation
    # must read its own sealed runtime copy, never the authoring workspace.
    if authored:
        from data.craftu_construct import craftu_content_project, canonical_lobby, shared_java_data
        legacy = craftu_content_project(root.parent, BUILDS)
        project_data = minecraft_data.project_content_data(root) if legacy is not None else authored_root(canonical_lobby(root.parent, BUILDS))
        if legacy is not None:
            minecraft_data.project_pack_sources(project_data)
        else:
            minecraft_data.base_project_pack_sources(root, BUILDS)
    else:
        project_data = root
    from data.CinterForgeBedrockAccess import authored_essentials_roots, validate_essentials_dependencies
    pack_roots = authored_essentials_roots(root, BUILDS) if authored else None
    if authored:
        from data.CinterForgeBedrockAccess import authored_essentials_sources
        pack_sources = authored_essentials_sources(root, BUILDS)
    validate_essentials_dependencies(root, authored_roots=pack_roots)
    # A recursive inventory alone cannot detect omitted authored pack files:
    # an incremental source overlay may have replaced a directory instead of
    # merging it. Check the required gameplay entrypoints independently.
    sizes = ('1', '2', '3', '4', 'sm', 'med', 'lg', 'xl')
    objects = ('graphic_novel', 'card', 'binder', 'collection', 'magazine_rack')
    items = (*objects, *('terminal_' + size for size in sizes))
    required = {
        'bedrock_status_bridge': ('entities/cinterforge_visual.json', 'blocks/cinterforge_upper.json', 'scripts/storage.js', 'scripts/npc_ui.js', 'scripts/Scoreboard.js', 'scripts/terminal.js', 'scripts/Events.js', 'scripts/Status.js', 'scripts/PlayerPositions.js', 'scripts/Inventory.js', 'scripts/Forms.js', 'scripts/Observations.js', 'scripts/TerminalGeometry.js', 'scripts/StoragePolicy.js', 'scripts/SpatialPolicy.js', 'entities/collection_visual.json', 'entities/magazine_rack_visual.json', 'items/binder.json', 'items/cinter_spawn_egg.json', 'items/cinterforge.json', 'entities/cinter.json', 'trading/economy_trades/cinter.json'),
        'bedrock_terminal_resources': ('entity/cinterforge_visual.entity.json', 'textures/entity/cinter_arcade.png', 'textures/blocks/cinter_arcade_upper.png', 'models/entity/cinter_storage.geo.json', 'entity/collection_visual.entity.json', 'entity/magazine_rack_visual.entity.json', 'animations/cinter_storage.animation.json', 'render_controllers/cinter_storage.render_controllers.json', 'textures/entity/cinter_storage.png', 'models/entity/cinter_character.geo.json', 'entity/cinter.entity.json', 'animations/cinter.animation.json', 'animation_controllers/cinter.animation_controllers.json', 'render_controllers/cinter.render_controllers.json', 'textures/entity/cinterforge_cinter.png', 'textures/items/cinter_spawn_egg.png', 'textures/items/cinter_arcade.png', 'textures/textures_list.json', 'textures/items/cinter_binder.png', 'textures/items/cinter_binder_open_front.png', 'textures/items/cinter_binder_open_back.png'),
        'java_object_datapack': (
            'pack.mcmeta', 'data/minecraft/tags/function/load.json',
            'data/cinterforge/function/load.mcfunction',
            *(f'data/cinter/function/{name}.mcfunction' for name in ('help','give','construct')),
            'data/cinterforge/function/give/all.mcfunction',
            'data/cinterforge/function/testgrounds/prepare.mcfunction',
            'data/cinterforge/function/tick.mcfunction', 'data/minecraft/tags/function/tick.json',
            *(f'data/cinterforge/function/cinter/{name}.mcfunction' for name in ('spawn','init','sync','init_visual','cleanup')),
            'data/cinterforge/function/visual/attach.mcfunction', 'data/cinterforge/function/visual/ray.mcfunction',
            *(f'data/cinterforge/function/visual/{name}.mcfunction' for name in ('scan_row','scan_column','lift','remove_cinterforge','upgrade_cinterforge')),
            *(f'data/cinterforge/function/visual/{action}_{kind}.mcfunction' for action in ('placed','update') for kind in ('collection','magazine_rack','cinterforge')),
            *(f'data/cinterforge/function/visual/model_{kind}.mcfunction' for kind in ('collection','magazine_rack')),
            'data/cinterforge/function/give/cinter_spawn_egg.mcfunction',
            'data/cinterforge/function/give/cinterforge.mcfunction',
            *(f'data/cinterforge/function/visual/attach_{kind}.mcfunction' for kind in ('collection','magazine_rack','cinterforge')),
            *(f'data/cinterforge/advancement/place_{kind}.json' for kind in ('collection','magazine_rack','cinterforge')),
            'data/cinterforge/item_modifier/consume_one.json',
            *(f'data/cinterforge/function/give/{name}.mcfunction' for name in items),
            *(f'data/cinterforge/function/terminal/{action}/{size}.mcfunction'
              for action in ('mount', 'place', 'remove') for size in sizes)),
        'java_object_resources': (
            'pack.mcmeta', 'assets/minecraft/atlases/items.json',
            'assets/cinterforge/font/dialog_pixels.json',
            'assets/cinterforge/textures/font/dialog_pixels.png',
            *(f'assets/cinterforge/{folder}/{name}.json' for folder in ('items','models/object') for name in ('cinter','cinter_spawn_egg','cinterforge',*(f'magazine_rack_placed_{i}' for i in range(64)),*(f'collection_placed_{i}' for i in range(5)))),
            *(f'assets/cinterforge/textures/object/{name}.png' for name in ('cinter_skin','cinter_eyes','cinter_boot','cinter_robe','cinter_robe_trim','cinter_robe_belt','cinter_spawn_egg','arcade_screen','arcade_marquee')),
            *(f'assets/cinterforge/items/{name}.json' for name in items),
            *(f'assets/cinterforge/items/terminal_{size}_display.json' for size in sizes),
            *(f'assets/cinterforge/models/object/{name}.json' for name in items),
            *(f'assets/cinterforge/models/object/terminal_{size}_display.json' for size in sizes),
            *(f'assets/cinterforge/textures/object/terminal_{size}{suffix}.png'
              for size in sizes for suffix in ('', '_display'))),
    }
    missing = []
    for pack, names in required.items():
        for name in names:
            path = (pack_roots[pack] / name if pack_roots and pack in pack_roots else
                    (project_data if pack in minecraft_data.PROJECT_PACKS else root) / pack / name)
            if authored and pack in pack_roots:
                path = pack_sources.get(pack + '/' + name, path)
            if authored and pack in minecraft_data.BASE_JAVA_PACKS and not path.is_file():
                base = shared_java_data(root.parent, BUILDS)
                path = base/pack/name
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                missing.append(f'{pack}/{name}')
    if missing:
        location = (f'University project packs: {project_data}; application packs: {root}. '
                    'Restore files in their owning directories (do not copy project packs into CraftMaster). '
                    'Then run normal Setup. ' if authored else f'Runtime resource root: {root}. ')
        raise RuntimeError('Incomplete CraftMaster packs. ' + location + 'Missing/invalid: '
                           + ', '.join(missing))
    for name in DATA:
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError('Missing required CraftMaster resource: ' + str(path))
    # Exact existing CinterForge browser runtime, vendored only for the portable
    # CraftU site. No CDN access or independent engine pin during Build/Stage.
    viewer_vendor = project_data / 'craftu/vendor/babylon/9.26.1/babylon.js'
    if (project_data/'craftu').is_dir() and (not viewer_vendor.is_file() or sha(viewer_vendor) != '2aa5ca3f8c6710f0a9e6db0eabf0772a1c950a431241a1197c5e7f68f33bc6d6'):
        raise RuntimeError('CraftU Babylon.js 9.26.1 bundle integrity mismatch')
    preview = root / 'preview.py'
    # Validate with the actual lifecycle interpreter, including Python 3.11.
    compile(preview.read_bytes(), str(preview), 'exec')
    for name in ('java_server.py', 'craftu_construct.py', 'portfolio.py', 'world_authoring.py', 'world_commands.py', 'CinterForgeJava.py', 'CinterForgeBedrockAccess.py', 'CinterForgeBedrockProperties.py', 'CinterForgeLifecycleBedrock.py'):
        source = root / name
        compile(source.read_bytes(), str(source), 'exec')
    for name in DATA[:2]:
        payload = json.loads((root / name).read_text(encoding='utf-8'))
        if not isinstance(payload, (dict, list)):
            raise RuntimeError('Invalid CraftMaster JSON asset: ' + name)
    names = json.loads((root / 'TownNames.json').read_text(encoding='utf-8'))
    if not isinstance(names, dict) or any(
        not isinstance(names.get(key), list) or not names[key] or
        any(not isinstance(value, str) or not value.strip() for value in names[key])
        for key in ('prefixes', 'suffixes')):
        raise RuntimeError('TownNames.json requires nonempty prefixes and suffixes arrays of strings')
    with ZipFile(root / DATA[2]) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('Template contains corrupt ZIP entries')
        members = {name.rstrip('/') for name in archive.namelist()}
        if not any(name.endswith('/level.dat') or name == 'level.dat' for name in members):
            raise RuntimeError('Template does not include Bedrock level.dat')
        if not any(name.endswith('/db/CURRENT') or name == 'db/CURRENT' for name in members):
            raise RuntimeError('Template does not include Bedrock LevelDB')


LEVELDB_REMOTE = 'https://github.com/CinterForge/cinterforge-leveldb.git'


def leveldb_source(*, acquire: bool = False) -> Path:
    """Resolve the native source-library input; only online Setup may clone it."""
    configured = os.environ.get('CINTER_LEVELDB_SOURCE', '').strip()
    requested = Path(configured).expanduser() if configured else REPO.parent / 'cinterforge-leveldb'
    root = requested.resolve()

    def valid(path: Path) -> bool:
        return (path.is_dir() and (path / 'CMakeLists.txt').is_file() and
                (path / 'include/leveldb/db.h').is_file())

    if valid(root):
        return root
    if requested.exists() or requested.is_symlink() or configured:
        raise RuntimeError('Incomplete LevelDB source checkout: ' + str(root) +
                           '. Repair the existing checkout or correct CINTER_LEVELDB_SOURCE; it will not be replaced.')
    if not acquire or os.environ.get('CINTER_CRAFTMASTER_DATA_OFFLINE') == '1':
        raise RuntimeError('Missing cinterforge-leveldb source: ' + str(root) +
                           '. Run online CraftMaster Setup before Build or offline guest Setup.')
    if not shutil.which('git'):
        raise RuntimeError('Git is required in CraftMaster Setup to acquire the LevelDB fork')
    # Clone into a temporary sibling, not over an existing developer checkout.
    # The final rename is on the same filesystem; a failed clone leaves no partial checkout.
    with tempfile.TemporaryDirectory(prefix='CraftMaster-LevelDB-', dir=root.parent) as temporary:
        candidate = Path(temporary) / 'source'
        run_command(['git', 'clone', '--', LEVELDB_REMOTE, str(candidate)], stage='LevelDB source acquisition')
        if not valid(candidate):
            raise RuntimeError('The maintained LevelDB fork is missing required CMake/header inputs')
        if root.exists() or root.is_symlink():
            raise RuntimeError('LevelDB destination appeared during Setup; refusing to replace it: ' + str(root))
        candidate.rename(root)
    say('Installed maintained LevelDB source: ' + str(root))
    return root


def toolchain_path(target: str) -> Path | None:
    raw = os.environ.get(f'CINTER_CRAFTMASTER_{target.upper()}_CMAKE_TOOLCHAIN_FILE', '')
    return Path(raw).expanduser().resolve() if raw else None


def provision_mac_libarchive() -> dict[str, str]:
    """Setup-only: ensure the keg-only Homebrew libarchive SDK is usable.

    Apple Command Line Tools can expose the dylib but not archive.h.  Resolve
    both from the same installation so CMake does not mix SDK headers/libs.
    """
    brew = shutil.which('brew')
    if not brew:
        raise RuntimeError('Mac Setup needs Homebrew to provision the libarchive headers ' 
                           'required for MCTemplate.mcworld extraction and .mcworld packaging')

    def locate() -> dict[str, str] | None:
        query = subprocess.run([brew, '--prefix', 'libarchive'], capture_output=True,
                               text=True, timeout=30, check=False)
        if query.returncode != 0 or not query.stdout.strip():
            return None
        prefix = Path(query.stdout.strip()).resolve()
        include = prefix / 'include'
        if not (include / 'archive.h').is_file() or not (include / 'archive_entry.h').is_file():
            return None
        library = next((path for path in (prefix / 'lib/libarchive.dylib',
                                          prefix / 'lib/libarchive.a') if path.is_file()), None)
        if library is None:
            return None
        return {'include': str(include), 'library': str(library)}

    found = locate()
    if found is None:
        say('Setup START mac: provisioning libarchive headers/library with Homebrew')
        run_command([brew, 'install', 'libarchive'])
        found = locate()
    if found is None:
        raise RuntimeError('Mac Setup could not locate Homebrew libarchive archive.h ' 
                           'and the matching library after provisioning')
    say('Setup PASS mac: libarchive headers=' + found['include'] +
        ' library=' + found['library'])
    return found


def command_output(command: list[str]) -> str:
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, timeout=20, check=True)
    return completed.stdout.strip().splitlines()[0]


def run_command(command: list[str], *, stage: str | None = None, cwd: Path | None = None,
                shutdown_timeout: float = 5, env: dict[str, str] | None = None,
                monitor=None, prioritize=None) -> None:
    """Mirror each child stdout/stderr byte stream into console + lifecycle log.

    Never use subprocess.run(capture_output=True) for long-running native work.
    A periodic progress heartbeat covers quiet compilers and world exporters.
    The child is terminated on interrupt, so a cancelled lifecycle cannot leave
    a conversion subprocess running in the background.
    """
    import queue
    import threading

    label = stage or Path(command[0]).name
    say('START ' + label + ': ' + ' '.join(map(str, command)))
    started = time.monotonic()
    proc = subprocess.Popen(command, cwd=cwd or REPO, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, bufsize=0, env=env)
    assert proc.stdout is not None
    chunks: queue.Queue[bytes | BaseException | None] = queue.Queue()

    def read_native_output() -> None:
        try:
            for block in iter(lambda: proc.stdout.read(16384), b''):
                chunks.put(block)
        except BaseException as error:
            chunks.put(error)
        finally:
            chunks.put(None)

    reader = threading.Thread(target=read_native_output, daemon=True)
    reader.start()
    decoder = codecs.getincrementaldecoder('utf-8')('replace')
    next_heartbeat = started + 15
    try:
        if prioritize is not None:
            prioritize(proc)
        while True:
            if monitor is not None:
                monitor(proc)
            timeout = max(0.05, next_heartbeat - time.monotonic())
            if monitor is not None:
                timeout = min(timeout, .5)
            try:
                item = chunks.get(timeout=timeout)
            except queue.Empty:
                item = b''
            if item is None:
                break
            if isinstance(item, BaseException):
                raise item
            if item:
                text = decoder.decode(item)
                if text:
                    # main() mirrors all Python text to both destinations and
                    # flushes them immediately; partial lines stay live too.
                    sys.stdout.write(text)
                    sys.stdout.flush()
            now = time.monotonic()
            if now >= next_heartbeat:
                say(f'WORKING {label}: elapsed={now-started:.0f}s pid={proc.pid}; '
                    'waiting for native process to finish')
                next_heartbeat = now + 15
        tail = decoder.decode(b'', final=True)
        if tail:
            sys.stdout.write(tail)
            sys.stdout.flush()
        return_code = proc.wait()
    except BaseException:
        if proc.poll() is None:
            # A paused converter must be resumed before graceful termination.
            if monitor is not None and os.name == 'posix':
                import signal
                try: proc.send_signal(signal.SIGCONT)
                except ProcessLookupError: pass
            proc.terminate()
            try:
                proc.wait(timeout=shutdown_timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        raise
    finally:
        proc.stdout.close()
        reader.join(timeout=2)
    elapsed = time.monotonic() - started
    if return_code:
        say(f'FAIL {label}: exit={return_code} elapsed={elapsed:.1f}s')
        raise subprocess.CalledProcessError(return_code, command)
    say(f'PASS {label}: exit=0 elapsed={elapsed:.1f}s')


def setup_minecraft_data(target: str, *, offline: bool):
    """Provision the native host runtime before datagen; compiler guests stay offline."""
    mac_jdk = None
    prepared_java = None
    native = target == native_target() and not os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT')
    root = ROOT / 'Server' / 'Java'
    if native:
        minecraft_data.require_java_eula(root, interactive=False if offline else None)
        if target == 'mac':
            mac_jdk = minecraft_data.setup_mac_jdk(BUILDS, say, offline=offline)
            prepared_java = mac_jdk['java']
        else:
            _, arch = java_runtime.native_target()
            if offline:
                prepared_java = java_runtime.verify_jdk(root, target, arch, minecraft_data, execute=True)
            else:
                prepared_java = java_runtime.provision_jdk(root, target, arch, minecraft_data, execute=True)
    previous_java = os.environ.get('CINTER_CRAFTMASTER_JAVA')
    if prepared_java:
        os.environ['CINTER_CRAFTMASTER_JAVA'] = str(prepared_java)
    try:
        reference_data = minecraft_data.setup_data(BUILDS, say, run_command, offline=offline)
        if native:
            cached = minecraft_data.java_root(BUILDS) / f'minecraft_server_{minecraft_data.JAVA_VERSION}.jar'
            java_runtime.server_jar(root, minecraft_data, acquire=not offline, cached=cached)
    finally:
        if previous_java is None:
            os.environ.pop('CINTER_CRAFTMASTER_JAVA', None)
        else:
            os.environ['CINTER_CRAFTMASTER_JAVA'] = previous_java
    return mac_jdk, reference_data


def setup_bedrock_host(target: str, *, offline: bool) -> dict | None:
    """Provision only the native standalone hosting installation, never compiler guests.

    Terminal's existing delegated converter lifecycle skips host world setup;
    it retains its own Bedrock EULA and provider acquisition flow.
    """
    if (target != native_target() or os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT') or
            os.environ.get('CINTER_CRAFTMASTER_SKIP_WORLD_SETUP') == '1'):
        return None
    from data.CinterForgeLifecycleBedrock import (require_bedrock_eula,
        prepare_official_bedrock_archive, official_bedrock_archive)
    BUILDS.mkdir(parents=True, exist_ok=True)
    app = 'CinterForgeCraftMaster'
    provider_target = 'win' if target == 'win' else 'linux'
    require_bedrock_eula(BUILDS, target, app=app, interactive=False if offline else None)
    if offline:
        archive = official_bedrock_archive(BUILDS, provider_target)
    else:
        archive = prepare_official_bedrock_archive(BUILDS, provider_target, system=target, app=app)
    return {'target': provider_target, 'archive': str(archive), 'sha256': sha(archive)}


# Server owns the environment ZIP and its scoped acceptance/publication schemas.
# Mac hosts runtime HTTP services natively; the Linux Bedrock provider inside
# the Mac guest has its own independent interpreter.
SERVER_RUNTIME_VERSION = '0.1.0'
SERVER_RUNTIME_PREFIX = 'CinterForgeServer/Distribution/beta'
SERVER_RUNTIME_CDN = 'https://cinterforge.ucreg.io/'


def _runtime_env_arch(target: str) -> str:
    system, arch = java_runtime.native_target()
    arch = 'arm64' if arch == 'aarch64' else arch
    if system != target or (target, arch) not in (('mac', 'arm64'), ('linux', 'x64'), ('win', 'x64')):
        raise RuntimeError('No published Server RuntimeEnv for this native host: ' + target + '/' + arch)
    return arch


def _runtime_env_paths(target: str, arch: str):
    server = BUILDS / 'Applications/CinterForgeServer'
    relative = Path('Environments') / target / arch
    archive = server / relative / 'RuntimeEnv.zip'
    staged = server / 'Staged' / SERVER_RUNTIME_VERSION / relative / archive.name
    publication = server / 'Distribution/beta' / relative / 'manifest.json'
    return archive, staged, publication


def _runtime_env_regular(path: Path) -> bool:
    return path.is_file() and not any(p.is_symlink() for p in (path, *path.parents))


def _runtime_env_test(receipt: dict, target: str, arch: str, digest: str, size: int):
    expected = {'schema': 'cinterforge.python-environment.test.v1',
                'version': SERVER_RUNTIME_VERSION, 'platform': target, 'arch': arch,
                'profile': 'RuntimeEnv', 'archive_sha256': digest, 'bytes': size,
                'scope': 'relocated environment execution', 'result': 'pass',
                'standalone_endstone_accepted': False}
    if (not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or
            type(size) is not int or not 0 < size <= 8 * 1024**3 or
            not isinstance(receipt, dict) or any(receipt.get(k) != v for k, v in expected.items()) or
            not isinstance(receipt.get('native_status'), dict) or
            not isinstance(receipt['native_status'].get('limitations'), list) or
            not isinstance(receipt.get('passed_probes'), list) or not receipt['passed_probes'] or
            not isinstance(receipt.get('test_producer_sha256'), str) or
            not re.fullmatch(r'[0-9a-f]{64}', receipt['test_producer_sha256'])):
        raise RuntimeError('Missing or incompatible Server RuntimeEnv Test receipt')


def _runtime_env_archive(path: Path, target: str, arch: str, digest: str, size: int):
    if not _runtime_env_regular(path) or path.stat().st_size != size or sha(path) != digest:
        raise RuntimeError('Server RuntimeEnv archive size/SHA-256 mismatch: ' + str(path))
    # The entire ZIP is bound to the owner's Test receipt. Confirm the owner
    # manifest identifies the correct profile, platform and interpreter.
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        if not isinstance(manifest, dict):
            raise RuntimeError('Invalid Server RuntimeEnv archive manifest')
        inputs = manifest.get('inputs', {})
        files = manifest.get('files', {})
        executable = 'python/python.exe' if target == 'win' else 'python/bin/cinter-python'
        if (manifest.get('schema') != 'cinterforge.python-environment.candidate.v1' or
                manifest.get('version') != SERVER_RUNTIME_VERSION or manifest.get('profile') != 'RuntimeEnv' or
                not isinstance(inputs, dict) or inputs.get('platform') != target or inputs.get('arch') != arch or
                not isinstance(files, dict) or executable not in files or executable not in archive.namelist()):
            raise RuntimeError('Wrong Server RuntimeEnv archive identity or entrypoint')


def _runtime_env_publication(doc: dict, target: str, arch: str) -> dict:
    fields = {'schema': 'cinterforge.python-environment.distribution.v1',
              'version': SERVER_RUNTIME_VERSION, 'channel': 'beta', 'platform': target, 'arch': arch,
              'scope': 'tested Python environments; not standalone Endstone'}
    if not isinstance(doc, dict) or any(doc.get(k) != v for k, v in fields.items()):
        raise RuntimeError('Incompatible Server beta RuntimeEnv distribution manifest')
    artifacts = doc.get('artifacts')
    entry = artifacts.get('RuntimeEnv') if isinstance(artifacts, dict) else None
    if not isinstance(entry, dict):
        raise RuntimeError('Server beta publication has no RuntimeEnv for ' + target + '/' + arch)
    digest, size = entry.get('sha256'), entry.get('bytes')
    _runtime_env_test(entry.get('test'), target, arch, digest, size)
    if entry.get('key') != f'{SERVER_RUNTIME_PREFIX}/Environments/{target}/{arch}/{digest}/RuntimeEnv.zip':
        raise RuntimeError('Invalid Server RuntimeEnv publication key')
    return entry


def _local_runtime_env(archive, staged, target, arch):
    """Read the owner's exact accepted Build/Stage/Test closure."""
    test_path = staged.with_suffix('.test.json')
    if not all(_runtime_env_regular(p) for p in (archive, staged, test_path)):
        raise RuntimeError(f'Local Server RuntimeEnv not accepted for {target}/{arch}')
    test = json.loads(test_path.read_text(encoding='utf-8'))
    if not isinstance(test, dict):
        raise RuntimeError('Invalid local Server RuntimeEnv Test receipt')
    digest, size = test.get('archive_sha256'), test.get('bytes')
    _runtime_env_test(test, target, arch, digest, size)
    _runtime_env_archive(archive, target, arch, digest, size)
    if staged.stat().st_size != size or sha(staged) != digest:
        raise RuntimeError('Local Server RuntimeEnv Build and Stage differ')
    return test


def _prepare_server_dependency(owner, operation, target, offline):
    # Use exact authored owner code, not a timestamp-valid stale .pyc.
    producer = owner / 'cf/build_cinterforge/runtime/developer_runtime_bundle.py'
    code = ('import runpy, sys; runpy.run_path(sys.argv[1])[sys.argv[2]]'
            '(sys.argv[3], offline=sys.argv[4] == "1")')
    subprocess.run([sys.executable, '-B', '-c', code, str(producer), operation, target, '1' if offline else '0'],
                   cwd=owner, env=dict(os.environ, CINTER_BUILDS_ROOT=str(BUILDS), PYTHONPATH=str(owner)), check=True)


def setup_runtime_env(target: str, *, offline: bool, foreign_test: bool = False) -> dict | None:
    """Acquire only the native hosting dependency, not the converter's toolchain.

    A complete local checkout consumes the accepted owner ZIP, reconciling
    incomplete or changed generated outputs through the owner during Setup.
    An absent checkout consumes the exact beta publication instead.
    """
    if foreign_test:
        if target != 'win' or native_target() != 'mac' or os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
            raise RuntimeError('Foreign RuntimeEnv acquisition is only for Mac-hosted Windows conversion acceptance')
        arch = 'x64'
    else:
        if (target != native_target() or os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT') or
                os.environ.get('CINTER_CRAFTMASTER_SKIP_WORLD_SETUP') == '1'):
            return None
        arch = _runtime_env_arch(target)
    archive, staged, publication = _runtime_env_paths(target, arch)
    owner = REPO.parent / 'CinterForgeServer'
    producer = owner / 'cf/build_cinterforge/runtime/developer_runtime_bundle.py'
    if owner.exists() or owner.is_symlink():
        if not all(_runtime_env_regular(p) for p in (owner / 'Cinter', owner / 'requirements.txt',
                                                     owner / 'cf/io/CinterIO.py', producer)):
            raise RuntimeError('Incomplete or linked local Server checkout: ' + str(owner))
        # Unsafe paths are not a stale dependency and must never be repaired.
        for path in (archive, staged, staged.with_suffix('.test.json')):
            if any(p.is_symlink() for p in (path, *path.parents)) or (path.exists() and not path.is_file()):
                raise RuntimeError('Unsafe generated Server RuntimeEnv output: ' + str(path))
        try:
            test = _local_runtime_env(archive, staged, target, arch)
        except (FileNotFoundError, RuntimeError, ValueError, KeyError, TypeError, BadZipFile) as exc:
            say(f'Server RuntimeEnv {target}/{arch} requires preparation: {exc}')
            _prepare_server_dependency(owner, 'prepare_runtimeenv', target, offline)
            test = _local_runtime_env(archive, staged, target, arch)
        origin = 'local-server-test'
    else:
        from lifecycle.world_artifacts import public_request, public_http_error
        if any(p.is_symlink() for p in (archive, *archive.parents, publication, *publication.parents)):
            raise RuntimeError('Linked Server RuntimeEnv cache path')
        if offline:
            if not _runtime_env_regular(publication):
                raise RuntimeError('Missing cached Server beta manifest; run online CraftMaster Setup')
            doc = json.loads(publication.read_text(encoding='utf-8'))
        else:
            url = f'{SERVER_RUNTIME_CDN}{SERVER_RUNTIME_PREFIX}/Environments/{target}/{arch}/manifest.json'
            say('Acquiring published Server RuntimeEnv manifest: ' + url)
            try:
                with urllib.request.urlopen(public_request(url), timeout=90) as response:
                    raw = response.read(1024*1024 + 1)
            except urllib.error.HTTPError as error:
                raise RuntimeError(public_http_error(error, url)) from error
            if len(raw) > 1024*1024:
                raise RuntimeError('Server beta manifest too large')
            doc = json.loads(raw)
        entry = _runtime_env_publication(doc, target, arch)
        digest, size, test = entry['sha256'], entry['bytes'], entry['test']
        def validate(path):
            _runtime_env_archive(path, target, arch, digest, size)
        if offline:
            validate(archive)
        else:
            url = SERVER_RUNTIME_CDN + entry['key']
            try:
                minecraft_data._download(url, archive, say, validator=validate,
                                         request=public_request(url))
            except urllib.error.HTTPError as error:
                raise RuntimeError(public_http_error(error, url)) from error
            write_json(publication, doc)
        origin = 'published-beta'
    say(f'Server RuntimeEnv verified: {target}/{arch} ({origin}) {archive}')
    return {'origin': origin, 'archive': str(archive), 'test': test}


def verified_runtime_env(target: str) -> Path:
    """Read-only Start gate; never acquire dependencies or run Server builds."""
    arch = _runtime_env_arch(target)
    archive, _, _ = _runtime_env_paths(target, arch)
    entry = read_setup_receipt(target).get('server_runtime_env')
    if not isinstance(entry, dict) or entry.get('archive') != str(archive):
        raise RuntimeError(f'Missing Server RuntimeEnv Setup receipt; run ./Cinter setup {target}')
    test = entry.get('test', {})
    if not isinstance(test, dict):
        raise RuntimeError('Invalid Server RuntimeEnv Setup receipt')
    digest, size = test.get('archive_sha256'), test.get('bytes')
    _runtime_env_test(test, target, arch, digest, size)
    _runtime_env_archive(archive, target, arch, digest, size)
    return archive



HOSTING_SCHEMA = 'cinterforge.bedrock-hosting.distribution.v1'
HOSTING_SCOPE = 'standalone Bedrock deployment candidate; native client acceptance pending'
HOSTING_NAME = 'BedrockHosting.zip'


def _hosting_fields(target, arch):
    return {'schema': HOSTING_SCHEMA, 'version': SERVER_RUNTIME_VERSION, 'platform': target,
            'arch': arch, 'scope': HOSTING_SCOPE, 'standalone_endstone_accepted': False}


def _hosting_publication(doc, target, arch):
    if not isinstance(doc, dict) or any(doc.get(k) != v for k,v in _hosting_fields(target, arch).items()):
        raise RuntimeError('Wrong Server Bedrock hosting beta manifest')
    entry = doc.get('artifact', {})
    if not isinstance(entry, dict):
        raise RuntimeError('Wrong Server Bedrock hosting artifact identity')
    digest, size = entry.get('sha256'), entry.get('bytes')
    if (not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or
            type(size) is not int or not 0 < size <= 8 * 1024**3 or
            entry.get('key') != f'{SERVER_RUNTIME_PREFIX}/Bedrock/{target}/{arch}/{digest}/{HOSTING_NAME}'):
        raise RuntimeError('Wrong Server Bedrock hosting artifact identity')
    return entry


def _hosting_archive(path, target, arch, entry):
    if not _runtime_env_regular(path) or path.stat().st_size != entry['bytes'] or sha(path) != entry['sha256']:
        raise RuntimeError('Server Bedrock hosting archive size/SHA mismatch: ' + str(path))
    with ZipFile(path) as archive:
        members = _deployment_members(archive, limit=8 * 1024**3)
        doc = json.loads(archive.read('manifest.json'))
        files = doc.get('files')
        if (any(doc.get(k) != v for k,v in _hosting_fields(target, arch).items()) or
                not isinstance(files, dict) or set(members) != set(files) | {'manifest.json'}):
            raise RuntimeError('Wrong Server Bedrock hosting bundle inventory')
        provider = 'win' if target == 'win' else 'linux'
        required = {'deployment.zip', 'launch.py', 'provider/receipt.json',
                    'provider/' + ('endstone_mediaplayer.dll' if provider == 'win' else 'endstone_mediaplayer.so'),
                    'provider/' + ('python/python.exe' if provider == 'win' else 'python/bin/python3')}
        if target == 'mac':
            required |= {'guest/' + n for n in ('run-mac-bds.sh', 'CinterBDSVM', 'CinterBDSNetRelay',
                'cinter-bds-kernel', 'cinter-bds-initrd.img', 'cinter-bds-cmdline',
                'GuestRuntime/glibc-x86_64/ld-linux-x86-64.so.2', 'GuestRuntime/cinter-nethernet-probe')}
        if not required <= set(files):
            raise RuntimeError('Server Bedrock hosting bundle incomplete')
        for name, record in files.items():
            info = members[name]; mode = info.external_attr >> 16
            base = PurePosixPath(name).name.lower()
            if (not isinstance(record, dict) or record.get('size') != info.file_size or
                    not stat.S_ISREG(mode) or record.get('mode') != mode & 0o777 or
                    not re.fullmatch(r'[0-9a-f]{64}', str(record.get('sha256',''))) or
                    base in ('bedrock_server', 'bedrock_server.exe') or base.startswith('bedrock-server-') or
                    not (name in ('deployment.zip', 'launch.py') or name.startswith('provider/') or
                         (target == 'mac' and name.startswith('guest/')))):
                raise RuntimeError('Invalid Server Bedrock hosting member: ' + name)
        # Old provider receipts included Finder sidecars as package members.
        # Verify their original archived bytes, but never install mutable Finder
        # metadata. Keep the original ZIP and provider receipt byte-for-byte.
        metadata = {name for name in files if PurePosixPath(name).name == '.DS_Store'}
        for name in metadata:
            with archive.open(members[name]) as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != files[name]['sha256']:
                    raise RuntimeError('Bedrock hosting archive metadata SHA mismatch: ' + name)
    return {name: record for name, record in files.items() if name not in metadata}


def _hosting_tree(root, files):
    if root.is_symlink() or not root.is_dir() or any(p.is_symlink() for p in root.parents):
        raise RuntimeError('Missing or linked Bedrock hosting cache: ' + str(root))
    actual = set()
    for path in root.rglob('*'):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise RuntimeError('Unsafe Bedrock hosting cache member: ' + str(path))
        if path.is_file():
            name = path.relative_to(root).as_posix(); expected = files.get(name)
            # Finder may create this regular sidecar even during extraction.
            # Never exempt a declared member, a link, or a different extra file.
            if expected is None and path.name == '.DS_Store':
                continue
            if (not expected or path.stat().st_size != expected['size'] or sha(path) != expected['sha256'] or
                    (os.name != 'nt' and path.stat().st_mode & 0o777 != expected['mode'])):
                raise RuntimeError('Bedrock hosting cache member differs: ' + name)
            actual.add(name)
    if actual != set(files):
        raise RuntimeError('Bedrock hosting cache inventory mismatch')


def _hosting_paths(target, arch, digest=None):
    local = BUILDS / 'Applications/CinterForgeServer/Distribution/beta/Bedrock' / target / arch
    if digest is None:
        return local / 'manifest.json'
    root = local / digest
    return root / HOSTING_NAME, root / 'extracted'


def setup_standalone_host(target, *, offline):
    """Acquire the entire beta hosting closure in Setup, never at Start."""
    owner = REPO.parent / 'CinterForgeServer'
    if owner.exists() or owner.is_symlink():
        # Setup prepares the local dependency through its actual owner. Do not
        # force a developer to rebuild unrelated Server environments manually.
        candidate, built, provider, launcher, origin = _standalone_sources(target, prepare=True, offline=offline)
        _verify_standalone_payload(candidate, provider, launcher, 'win' if target == 'win' else 'linux')
        return {'origin': 'local-server'}
    from lifecycle.world_artifacts import public_request, public_http_error
    arch = _runtime_env_arch(target)
    publication = _hosting_paths(target, arch)
    if any(p.is_symlink() for p in (publication, *publication.parents)):
        raise RuntimeError('Linked Bedrock hosting publication path')
    if offline:
        if not _runtime_env_regular(publication):
            raise RuntimeError('Missing cached Server Bedrock hosting manifest; run online Setup')
        doc = json.loads(publication.read_text('utf-8'))
    else:
        url = f'{SERVER_RUNTIME_CDN}{SERVER_RUNTIME_PREFIX}/Bedrock/{target}/{arch}/manifest.json'
        say('Acquiring published Server Bedrock hosting manifest: ' + url)
        try:
            with urllib.request.urlopen(public_request(url), timeout=90) as response:
                raw = response.read(1024*1024 + 1)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(public_http_error(exc, url)) from exc
        if len(raw) > 1024*1024:
            raise RuntimeError('Bedrock hosting manifest exceeds size limit')
        doc = json.loads(raw)
    entry = _hosting_publication(doc, target, arch)
    archive, cache = _hosting_paths(target, arch, entry['sha256'])
    if any(p.is_symlink() for p in (archive, cache, *archive.parents)):
        raise RuntimeError('Linked Bedrock hosting cache path')
    if not offline:
        url = SERVER_RUNTIME_CDN + entry['key']
        try:
            minecraft_data._download(url, archive, say, validator=lambda path: _hosting_archive(path, target, arch, entry),
                                     request=public_request(url))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(public_http_error(exc, url)) from exc
    files = _hosting_archive(archive, target, arch, entry)
    if cache.exists():
        try:
            _hosting_tree(cache, files)
        except (OSError, RuntimeError, ValueError) as exc:
            rejected = cache.with_name('extracted-rejected-' + uuid.uuid4().hex)
            cache.replace(rejected); say(f'Bedrock hosting cache rejected ({exc}); retained at {rejected}')
    if not cache.exists():
        pending = Path(tempfile.mkdtemp(prefix='extracted-pending-', dir=archive.parent))
        with ZipFile(archive) as package:
            for name, record in files.items():
                output = pending.joinpath(*PurePosixPath(name).parts); output.parent.mkdir(parents=True, exist_ok=True)
                with package.open(name) as src, output.open('xb') as dest:
                    shutil.copyfileobj(src, dest)
                if os.name != 'nt':
                    output.chmod(record['mode'])
        _hosting_tree(pending, files)
        pending.replace(cache)
    _verify_standalone_payload(cache / 'deployment.zip', cache / 'provider', cache / 'launch.py',
                               'win' if target == 'win' else 'linux')
    if target == 'mac':
        # Existing guest launch and watchdog contract uses the canonical
        # Terminal dependency directory. Install only if absent; never replace
        # an existing owner's guest or a running VM's files.
        guest = BUILDS / 'Applications/CinterForgeServer/Dependencies/LinuxKit/mac/arm64'
        guest_files = {name.removeprefix('guest/'): value for name,value in files.items() if name.startswith('guest/')}
        if any(p.is_symlink() for p in (guest, *guest.parents)):
            raise RuntimeError('Linked Mac Bedrock guest dependency path')
        if not guest.exists():
            guest.parent.mkdir(parents=True, exist_ok=True)
            pending = Path(tempfile.mkdtemp(prefix='arm64-pending-', dir=guest.parent))
            # Copy only manifest-owned guest files, not Finder sidecars that
            # appeared in the extracted tree after the archive was verified.
            for name in guest_files:
                rel = PurePosixPath(name)
                output = pending.joinpath(*rel.parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cache.joinpath('guest', *rel.parts), output)
            _hosting_tree(pending, guest_files)
            pending.rename(guest)
        _hosting_tree(guest, guest_files)
    write_json(publication, doc)
    say('Server Bedrock hosting candidate verified: ' + str(cache))
    return {'origin': 'published-beta', 'artifact': entry}


def _essentials_members(data: Path) -> dict:
    """The same authored pack inventory sealed by the Server producer."""
    from data.CinterForgeBedrockAccess import authored_essentials_sources
    return {name: sha(path) for name, path in authored_essentials_sources(data, BUILDS).items()}


def _verify_local_essentials(candidate: Path, data: Path) -> None:
    """An internally verified old deployment must not satisfy current source."""
    from data.CinterForgeBedrockAccess import authored_essentials_roots, validate_essentials_dependencies
    validate_essentials_dependencies(data, authored_roots=authored_essentials_roots(data, BUILDS))
    expected = _essentials_members(data)
    with ZipFile(candidate) as archive:
        files = json.loads(archive.read('manifest.json'))['files']
        actual = {name: digest for name, digest in files.items()
                  if name.split('/', 1)[0] in ('bedrock_status_bridge', 'bedrock_terminal_resources', 'bedrock_testgrounds')}
    differences = sorted(name for name in expected.keys() | actual.keys()
                         if expected.get(name) != actual.get(name))
    if differences:
        raise RuntimeError('Stale local Server Essentials deployment (' + str(len(differences)) +
                           ' differing members: ' + ', '.join(differences[:8]) +
                           '). Inspect the Server lifecycle failure; '
                           'rebuild and stage Server before CraftMaster Setup/Start. Candidate: ' + str(candidate))


def _standalone_sources(target, *, prepare=False, offline=False):
    """Resolve exact owner inputs; only Setup may prepare local dependencies."""
    server = BUILDS / 'Applications/CinterForgeServer'
    owner = REPO.parent / 'CinterForgeServer'
    provider_target = 'win' if target == 'win' else 'linux'
    if owner.exists() or owner.is_symlink():
        # The owner is the only freshness authority. In Setup it can refresh
        # its generated outputs; all other consumers remain read-only.
        if prepare:
            _prepare_server_dependency(owner, 'prepare_hosting', target, offline)
        else:
            command = [sys.executable, '-B', '-c',
                       'from cf.build_cinterforge.runtime.developer_runtime_bundle import verify_hosting_status; verify_hosting_status()']
            subprocess.run(command, cwd=owner,
                           env=dict(os.environ, CINTER_BUILDS_ROOT=str(BUILDS), PYTHONPATH=str(owner)), check=True)
        candidate = server / 'Staged/0.1.0/CinterForgeRuntime-0.1.0.zip'
        built = server / candidate.name
        _verify_local_essentials(candidate, REPO / 'data')
        return (candidate, built, BUILDS / 'Applications/CinterForgeServer/Dependencies/BedrockDisplay' / provider_target,
                server / 'ServerSDK/Stage/ServerSDK/Bedrock/Display/launch.py', 'local-server')
    setup = read_setup_receipt(target).get('server_bedrock_hosting')
    if not isinstance(setup, dict) or setup.get('origin') != 'published-beta':
        raise RuntimeError(f'Missing published Bedrock hosting Setup receipt; run ./Cinter setup {target}')
    arch = _runtime_env_arch(target)
    publication = _hosting_paths(target, arch)
    if not _runtime_env_regular(publication):
        raise RuntimeError('Missing or linked published Bedrock hosting manifest')
    doc = json.loads(publication.read_text('utf-8'))
    entry = _hosting_publication(doc, target, arch)
    if entry != setup.get('artifact'):
        raise RuntimeError('Bedrock hosting publication differs from Setup receipt')
    archive, cache = _hosting_paths(target, arch, entry['sha256'])
    files = _hosting_archive(archive, target, arch, entry)
    _hosting_tree(cache, files)
    if target == 'mac':
        _hosting_tree(BUILDS / 'Applications/CinterForgeServer/Dependencies/LinuxKit/mac/arm64',
                      {name.removeprefix('guest/'): value for name,value in files.items() if name.startswith('guest/')})
    return cache / 'deployment.zip', cache / 'deployment.zip', cache / 'provider', cache / 'launch.py', 'published-beta'

def setup_mosaicary_structures():
    # Optional local authored Mosaicary inputs: no download, and no requirement
    # for unrelated deployments to carry the authoring repositories.
    from data.craftu_construct import craftu_content_project, prepare_structures
    from lifecycle.application_paths import application_root
    assets = application_root()/'Assets'
    models = Path(os.environ.get('CINTER_CRAFTU_MODELS') or assets/'Mosaicary').resolve()
    if os.environ.get('CINTER_CRAFTU_MODELS') and not (models/'Models').is_dir():
        raise RuntimeError('Configured Mosaicary Models directory missing: '+str(models))
    project = craftu_content_project(REPO, BUILDS)
    if project is not None or (models/'Models').is_dir():
        if project is None:
            say('No world project configured; preparing base models only')
        else:
            say('Mosaicary CraftU placement plan: '+str(authored_member(authored_root(project), 'layout.json')))
        return prepare_structures(models, project, BUILDS, say, assets=assets,
                                  structures=BUILDS/'Applications/CinterForgeCraftMaster/Intermediates/Mosaicary/Structures')
    else:
        say('Mosaicary Models absent at '+str(models/'Models')+'; skipping optional structure authoring cache')
    return None


def setup(target: str) -> None:
    # An unsuccessful Setup must not leave a previously successful receipt.
    (ROOT / 'Setup' / (target + '.json')).unlink(missing_ok=True)
    structures = setup_mosaicary_structures()
    offline = os.environ.get('CINTER_CRAFTMASTER_DATA_OFFLINE') == '1'
    mac_jdk, reference_data = setup_minecraft_data(target, offline=offline)
    leveldb = leveldb_source(acquire=not offline)
    cmake = shutil.which('cmake')
    if not cmake:
        raise RuntimeError('CMake missing. Install/provision CMake during Setup before Build.')
    version = command_output([cmake, '--version'])
    native = target == native_target()
    tc = toolchain_path(target)
    if not native and not tc:
        raise RuntimeError(f'{target} cross-compiler is not provisioned. Setup needs '
                           f'CINTER_CRAFTMASTER_{target.upper()}_CMAKE_TOOLCHAIN_FILE '
                           f'(from the existing managed toolchain). Native builds also work on each OS.')
    if tc and (not tc.is_file() or tc.is_symlink()):
        raise RuntimeError('Configured cross-toolchain file missing: ' + str(tc))
    # CMake configuration is only performed in Build. Setup records verified inputs.
    if native:
        compiler = (shutil.which('cl') or shutil.which('clang++') or shutil.which('g++')
                    if target == 'win' else shutil.which('clang++') or shutil.which('g++'))
        if not compiler and target == 'win':
            # Visual Studio C++ compiler is normally activated by MSBuild,
            # not present on a fresh PowerShell PATH. Detect the installed
            # toolchain rather than requiring a Developer Command Prompt.
            vswhere = (Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) /
                       'Microsoft Visual Studio/Installer/vswhere.exe')
            if vswhere.is_file():
                found = subprocess.run([str(vswhere), '-latest', '-products', '*',
                                        '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                                        '-property', 'installationPath'],
                                       capture_output=True, text=True, timeout=20)
                if found.returncode == 0 and found.stdout.strip():
                    compiler = 'MSVC:' + found.stdout.strip()
        if not compiler:
            raise RuntimeError('Native C++ compiler missing in Setup for ' + target)
    else:
        compiler = str(tc)
    libarchive = provision_mac_libarchive() if target == 'mac' and native else None
    bedrock = setup_bedrock_host(target, offline=offline)
    runtime_env = setup_runtime_env(target, offline=offline)
    hosting = setup_standalone_host(target, offline=offline) if runtime_env is not None else None
    stamp = {'schema': 'cinterforge.craftmaster.setup.v1', 'target': target,
             'version': VERSION, 'cmake': cmake, 'cmake_version': version,
             'compiler': compiler, 'cross_toolchain': str(tc) if tc else None,
             'leveldb_source': str(leveldb), 'libarchive': libarchive,
             'reference_data': reference_data, 'mac_java_runtime': mac_jdk}
    if structures is not None:
        stamp['mosaicary_structures'] = structures
    if bedrock is not None:
        stamp['bedrock_archive'] = bedrock
    if runtime_env is not None:
        stamp['server_runtime_env'] = runtime_env
    if hosting is not None:
        stamp['server_bedrock_hosting'] = hosting
    write_json(ROOT / 'Setup' / (target + '.json'), stamp)
    say('Setup PASS ' + target + ' (native compiler, resource data, and real LevelDB source verified)')


def read_setup_receipt(target: str) -> dict:
    path = ROOT / 'Setup' / (target + '.json')
    if not path.is_file():
        raise RuntimeError('Setup was not run for ' + target + ': ./Cinter setup ' + target)
    doc = json.loads(path.read_text())
    if doc.get('target') != target or doc.get('version') != VERSION:
        raise RuntimeError('Setup receipt does not match target/version: ' + str(path))
    if doc.get('schema') != 'cinterforge.craftmaster.setup.v1':
        raise RuntimeError('Invalid Setup receipt: ' + str(path))
    release = minecraft_data.java_release_path()
    if release.is_file():
        java = doc.get('reference_data', {}).get('java', {})
        if (java.get('version') != minecraft_data.JAVA_VERSION or
                java.get('server_sha1') != minecraft_data.SERVER_SHA1):
            raise RuntimeError('Minecraft Java release changed; rerun Setup for ' + target)
    return doc


def validate_setup(target: str) -> dict:
    # Setup owns dependency acquisition and validation. Build uses its receipt;
    # CMake and the compiler report missing actual inputs directly.
    return read_setup_receipt(target)


def verify_magic(path: Path, target: str) -> None:
    if path.is_symlink() or not path.is_file() or path.stat().st_size < 1024:
        raise RuntimeError('Native binary missing/incomplete: ' + str(path))
    signature = path.open('rb').read(4)
    allowed = {'mac': {bytes.fromhex(x) for x in ('cffaedfe', 'feedfacf', 'cafebabe', 'bebafeca')},
               'linux': {b'\x7fELF'}, 'win': {b'MZ\x90\0', b'MZ\0\0'}}
    if target == 'win':
        if signature[:2] != b'MZ':
            raise RuntimeError('Expected Windows PE executable: ' + str(path))
    elif signature not in allowed[target]:
        raise RuntimeError('Incorrect native executable format for ' + target + ': ' + signature.hex())


def java_saves_root() -> Path:
    return minecraft_data.java_saves_root()


def acceptance_root(target: str) -> Path:
    root = java_saves_root() / 'CinterForge' / 'Acceptance' / target
    # This is an owned, non-playable test workspace, not an authored save.
    for path in (root.parent.parent, root.parent, root):
        if path.is_symlink():
            raise RuntimeError('Linked CraftMaster acceptance path: ' + str(path))
    if (root.parent.parent / 'level.dat').exists():
        raise RuntimeError('CraftMaster acceptance path conflicts with a Java world')
    return root


def verify_converted_world(maps_root: Path, worlds_root: Path, world_name: str,
                           export_name: str, expected_dimensions: list[str], *, data: Path | None = None, map_only=False) -> dict:
    """Accept the completed Zoomify pyramid and Bedrock archive, never a giant PNG.

    Maps are tiled working data. Only the small world-icon thumbnail is a PNG
    deliverable; conversion acceptance requires complete Worlds/<export_name> content.
    """
    from lifecycle.world_artifacts import validated_worlds
    dimension_dirs = {'overworld': 'Overworld', 'nether': 'Nether', 'end': 'End'}
    maps = {}
    world_output = worlds_root / export_name
    from lifecycle.world_artifacts import inspect_pff
    for dimension in expected_dimensions:
        if dimension not in dimension_dirs:
            raise RuntimeError('Unknown Java dimension: ' + dimension)
        dim_root = maps_root / world_name / dimension_dirs[dimension]
        tiles = dim_root / (world_name + ' Zoomify')
        if not (tiles / 'ImageProperties.xml').is_file():
            raise RuntimeError('Missing Zoomify tile properties: ' + str(tiles))
        if not any(tiles.glob('TileGroup*/*.png')):
            raise RuntimeError('Missing Zoomify terrain tiles: ' + str(tiles))
        if not (dim_root / (world_name + ' Zoomify.pff')).is_file():
            raise RuntimeError('Missing packed Zoomify pyramid: ' + str(dim_root))
        suffix = '' if dimension == 'overworld' else ' ' + dimension_dirs[dimension]
        inspect_pff(world_output / (export_name + suffix + '.pff'))
        with (world_output / (export_name + suffix + '.png')).open('rb') as thumbnail:
            if thumbnail.read(8) != b'\x89PNG\r\n\x1a\n':
                raise RuntimeError('Missing or invalid dimension thumbnail: ' + dimension)
        maps[dimension] = str(tiles)
    world_output = worlds_root / export_name
    if map_only:
        viewer = world_output/(export_name + '.htm')
        if not viewer.is_file(): raise RuntimeError('Missing completed Atlas viewer')
        return {'viewer':str(viewer), 'maps':maps, 'pff':str(world_output/(export_name+'.pff'))}
    deliverables = validated_worlds(worlds_root, only=export_name,
        template_path=data / 'world-template.htm' if data is not None else None)[export_name]
    archive = world_output / (export_name + '.mcworld')
    return {'mcworld': str(archive), 'pff': str(world_output / (export_name + '.pff')),
            'thumbnail': str(world_output / (export_name + '.png')),
            'viewer': str(world_output / (export_name + '.htm')),
            'map': deliverables['map'], 'maps': maps}


def test_candlewood(target: str, binary: Path, data: Path) -> dict:
    """Acceptance: inventories then real combined all-dimension conversion."""
    root = java_saves_root()
    candlewood = root / ACCEPTANCE_WORLD
    craft_data = candlewood / 'CinterForge'
    if not (candlewood / 'level.dat').is_file():
        raise RuntimeError('Required Java save missing: ' + str(candlewood))
    maps_root = craft_data / 'Maps'
    worlds_root = craft_data / 'Worlds'
    craft_data.mkdir(parents=True, exist_ok=True)
    say('Candlewood acceptance input (read-only): ' + str(candlewood))
    worlds_json = craft_data / 'Worlds.json'
    players_json = craft_data / 'Players.json'
    run_command([str(binary), 'worlds', '--json', '--root', str(root), '--output', str(worlds_json)])
    run_command([str(binary), 'players', '--json', '--root', str(root), '--output', str(players_json)])
    worlds = json.loads(worlds_json.read_text(encoding='utf-8'))
    players = json.loads(players_json.read_text(encoding='utf-8'))
    if not isinstance(players.get('players'), list):
        raise RuntimeError('CraftMaster did not generate a usable Players.json')
    if not (candlewood / 'level.dat').is_file() or not (
        (candlewood / 'region').is_dir() or
        (candlewood / 'dimensions/minecraft/overworld/region').is_dir()):
        raise RuntimeError('Required acceptance world is missing: ' + str(candlewood) +
                           '. Test will NOT choose a different Java world; inventories were saved.')
    selected = [w for w in worlds.get('worlds', []) if w.get('name') == ACCEPTANCE_WORLD]
    if len(selected) != 1 or Path(selected[0].get('path', '')).resolve() != candlewood.resolve():
        raise RuntimeError('Worlds.json does not contain exactly the specified Candlewood world')
    dimensions = list(selected[0].get('dimensions', {}).keys())
    if 'overworld' not in dimensions:
        raise RuntimeError('Candlewood Overworld missing from generated Worlds.json')
    say('Worlds.json PASS (' + str(len(worlds['worlds'])) + ' worlds); Players.json PASS (' +
        str(len(players['players'])) + ' players); Candlewood dimensions: ' + ', '.join(dimensions))
    # Check the actual C++ export naming function rather than guessing from
    # the Java folder name independently in the acceptance test.
    export_name = subprocess.check_output([str(binary), 'export-name', '--world-folder',
                                           ACCEPTANCE_WORLD], text=True, timeout=20).strip()
    if export_name != 'Candlewood':
        raise RuntimeError('Candlewood export basename is incorrect: ' + repr(export_name))
    fallback_name = subprocess.check_output([str(binary), 'export-name', '--world-folder',
                                             'FlatLand'], text=True, timeout=20).strip()
    if fallback_name != 'FlatLand':
        raise RuntimeError('Java world without parenthesized name must keep folder name')
    say('CraftMaster map output: ' + str(maps_root / ACCEPTANCE_WORLD))
    say('CraftMaster deliverables: ' + str(worlds_root / export_name) +
        ' (.mcworld, .pff, .png, .htm, minified viewer)')
    say('Converting Candlewood from Java to Bedrock; input is never modified')
    prior_archive = worlds_root / export_name / (export_name + '.mcworld')
    prior_thumbnail = worlds_root / export_name / (export_name + '.png')
    prior_export_hash = sha(prior_archive) if prior_archive.is_file() else None
    prior_thumbnail_hash = sha(prior_thumbnail) if prior_thumbnail.is_file() else None
    prior_export_mtime = prior_archive.stat().st_mtime_ns if prior_export_hash else None
    prior_thumbnail_mtime = prior_thumbnail.stat().st_mtime_ns if prior_thumbnail_hash else None
    run_command([str(binary), 'convert', '--world', str(candlewood),
                 '--output-root', str(craft_data), '--dimensions', 'all',
                 '--data-dir', str(data)], stage='Candlewood native conversion')
    result = verify_converted_world(maps_root, worlds_root, ACCEPTANCE_WORLD, export_name,
                                    dimensions, data=data)
    # Report whether the validated output was actually updated or reused.
    # On a clean run, unchanged hashes *and* mtimes are an incremental success.
    retained_archive = (prior_export_hash == sha(prior_archive) and
                        prior_export_mtime == prior_archive.stat().st_mtime_ns)
    retained_thumbnail = (prior_thumbnail_hash == sha(prior_thumbnail) and
                          prior_thumbnail_mtime == prior_thumbnail.stat().st_mtime_ns)
    say('Candlewood conversion PASS: Bedrock=' + ('reused' if retained_archive else 'updated') +
        ' thumbnail=' + ('reused' if retained_thumbnail else 'updated') +
        '; verified maps for ' + ', '.join(dimensions))
    return {'world': str(candlewood), 'inventories': {'Worlds.json': sha(worlds_json),
            'Players.json': sha(players_json)}, **result}


def build_runtime_data(target: str) -> Path:
    if target not in TARGETS:
        raise ValueError('Unknown CraftMaster target: ' + target)
    return minecraft_data.data_root() / 'Runtime' / target / 'data'


def valid_build(target: str) -> tuple[Path, dict]:
    """Read the completed Build output, not the live authoring checkout."""
    build_dir = ROOT / 'Build' / target
    receipt_path = build_dir / 'receipt.json'
    if not receipt_path.is_file():
        raise RuntimeError('No successful current Build for ' + target + '; run ./Cinter build ' + target)
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    binary = build_dir / target_exe(target)
    if (receipt.get('schema') != 'cinterforge.craftmaster.build.v2' or
            receipt.get('version') != VERSION or receipt.get('platform') != target or
            receipt.get('filename') != binary.name or receipt.get('converter_linked') is not True or
            not isinstance(receipt.get('resources'), dict)):
        raise RuntimeError('Invalid Build receipt for ' + target + '; run ./Cinter build ' + target)
    verify_magic(binary, target)
    if binary.stat().st_size != receipt.get('bytes') or sha(binary) != receipt.get('sha256'):
        raise RuntimeError('Build binary changed after receipt: ' + str(binary))
    return binary, receipt


def native_source_identity() -> str:
    """Content identity for the native CMake input tree, independent of ZIP timestamps."""
    from lifecycle.world_artifacts import is_filesystem_metadata
    digest = hashlib.sha256()
    for path in [REPO / 'CMakeLists.txt', *sorted((REPO / 'app/src').rglob('*'))]:
        relative = path.relative_to(REPO)
        if is_filesystem_metadata(relative):
            continue
        if path.is_symlink():
            raise RuntimeError('Linked native source: ' + str(path))
        if path.is_file():
            digest.update(relative.as_posix().encode('utf-8') + b'\0' + sha(path).encode('ascii') + b'\0')
    return digest.hexdigest()


def require_current_resources(target: str) -> None:
    """Build-time dependency check: exact authored resource closure, no Stage writes."""
    _, receipt = valid_build(target)
    if receipt.get('native_source_sha256') != native_source_identity():
        raise RuntimeError('CraftMaster native source Build is stale; run ./Cinter build ' + target)
    from lifecycle import runtime_sdk
    sdk = build_runtime_data(target)/'Projects/RuntimeSDK'
    runtime_sdk.require_current(BUILDS, root=sdk)
    sources = minecraft_data.authored_runtime_sources(REPO/'data', DATA, BUILDS, runtime_sdk=sdk)
    # Construction intermediates and reviewed reference data are separate
    # Build producers. This check covers SDKs, native packs, controllers and seed.
    def authored(name):
        return (not name.startswith('craftu_construction/') and name not in minecraft_data.REFERENCE_NAMES
                and name not in ('ResourcesNew.json', 'JavaChatAgent.jar'))
    expected = {name: sha(path) for name, path in sources.items() if authored(name)}
    recorded = {name: digest for name, digest in receipt['resources'].items() if authored(name)}
    if expected != recorded:
        changes = sorted(set(expected)^set(recorded) | {name for name in expected.keys() & recorded.keys() if expected[name]!=recorded[name]})
        raise RuntimeError('CraftMaster authored resource Build is stale: '+', '.join(changes[:12]))
    say('Current authored resource Build: '+target)


def compile_chat_agent(source: Path, destination: Path) -> None:
    """Compile the platform-independent Java 17 agent with the native Setup JDK."""
    if platform.system() == 'Darwin':
        agent_java = Path(minecraft_data.verify_mac_jdk(BUILDS)['java'])
    else:
        host_target, host_arch = java_runtime.native_target()
        agent_java = Path(java_runtime.verify_jdk(ROOT/'Server/Java', host_target, host_arch, minecraft_data, execute=True))
    javac = agent_java.with_name('javac.exe' if os.name == 'nt' else 'javac')
    if not javac.is_file():
        raise RuntimeError('Setup-managed JDK has no javac: '+str(javac))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='JavaChatAgent-', dir=destination.parent) as tmp:
        classes = Path(tmp)/'Classes'; classes.mkdir()
        run_command([str(javac),'--release','17','-d',str(classes),str(source)],stage='Java chat agent compile')
        pending = Path(tmp)/destination.name
        with ZipFile(pending,'w',compression=ZIP_DEFLATED) as archive:
            archive.writestr('META-INF/MANIFEST.MF','Manifest-Version: 1.0\r\nPremain-Class: cinterforge.nativechat.ChatAgent\r\n\r\n')
            for member in sorted(classes.rglob('*.class')):
                archive.write(member,member.relative_to(classes).as_posix())
        os.replace(pending, destination)


def host_chat_agent_paths():
    directory = ROOT/'Intermediates/JavaChatAgent'
    return directory/'JavaChatAgent.jar', directory/'receipt.json'


def build_host_chat_agent() -> None:
    """Host Build data prepares portable bytecode before an offline guest Build."""
    from lifecycle.runtime_api import server_sdk_members, server_sdk_root
    jar, receipt = host_chat_agent_paths()
    receipt.unlink(missing_ok=True)
    source = server_sdk_members(server_sdk_root(BUILDS))['Java/ChatAgent.java']
    source_hash = sha(source)
    compile_chat_agent(source, jar)
    if sha(source) != source_hash:
        raise RuntimeError('ServerSDK Java chat agent source changed during Build')
    write_json(receipt, {'source_sha256': source_hash, 'jar_sha256': sha(jar)})


def copy_host_chat_agent(source: Path, destination: Path) -> None:
    """Guests consume only host-produced bytecode bound to their staged source."""
    jar, receipt = host_chat_agent_paths()
    if any(p.is_symlink() or not p.is_file() for p in (jar, receipt)):
        raise RuntimeError('Missing host Java chat agent Build; run ./Cinter build data on the host')
    record = json.loads(receipt.read_text('utf-8'))
    if record != {'source_sha256': sha(source), 'jar_sha256': sha(jar)}:
        raise RuntimeError('Host Java chat agent Build does not match current ServerSDK source or JAR')
    shutil.copy2(jar, destination)
    if sha(destination) != record['jar_sha256']:
        raise RuntimeError('Copied Java chat agent JAR checksum mismatch')
    say('Verified host-compiled Java chat agent: '+str(destination))


def mac_native_cmake_configuration() -> tuple[dict[str, str], dict[str, str]]:
    """Use the active Xcode/Apple toolchain as one coherent native SDK.

    CMake's implicit SDK selection can pick Command Line Tools while clang
    resolves libc++ from Xcode. In particular, FindZLIB can then export the
    other SDK's usr/include ahead of libc++. Do not inherit Xcode build-phase
    search paths or compiler flags from the enclosing application target.
    """
    env = os.environ.copy()
    for name in ('SDKROOT', 'CPATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH',
                 'OBJC_INCLUDE_PATH', 'LIBRARY_PATH', 'COMPILER_PATH',
                 'GCC_EXEC_PREFIX', 'CC', 'CXX', 'CFLAGS', 'CXXFLAGS',
                 'CPPFLAGS', 'LDFLAGS', 'OBJCFLAGS', 'OBJCXXFLAGS'):
        env.pop(name, None)

    def locate(*args: str) -> Path:
        result = subprocess.check_output(['/usr/bin/xcrun', '--sdk', 'macosx', *args],
                                         env=env, text=True).strip()
        if not result:
            raise RuntimeError('xcrun returned no path for ' + ' '.join(args))
        # Preserve the clang++ driver name even if it is a link to clang.
        return Path(result)

    sdk = locate('--show-sdk-path').resolve()
    cc = locate('--find', 'clang')
    cxx = locate('--find', 'clang++')
    if not all(path.is_file() for path in (sdk / 'usr/include/stdio.h',
                                          sdk / 'usr/lib/libc++.tbd', cc, cxx)):
        raise RuntimeError('Incomplete native macOS toolchain: ' + str(sdk))
    env['SDKROOT'] = str(sdk)
    return env, {'CMAKE_OSX_SYSROOT': str(sdk), 'CMAKE_C_COMPILER': str(cc),
                 'CMAKE_CXX_COMPILER': str(cxx)}


def mac_cmake_cache_matches(fields: dict[str, str], configuration: dict[str, str]) -> bool:
    """Retire only an incompatible generated CMake cache and its objects."""
    for name, expected in configuration.items():
        actual = next((value for key, value in fields.items()
                       if key.split(':', 1)[0] == name), '')
        if not actual:
            return False
        if name == 'CMAKE_OSX_SYSROOT':
            if Path(actual).resolve() != Path(expected).resolve():
                return False
        elif actual != expected:
            return False
    sdk = Path(configuration['CMAKE_OSX_SYSROOT'])
    # Old FindZLIB or other find_package entries can survive reconfiguration.
    # Reject any reference to another Apple macOS SDK in this native cache.
    for key, value in fields.items():
        if key.startswith(('CMAKE_HOME_DIRECTORY:', 'CMAKE_CACHEFILE_DIR:')):
            continue
        for match in re.finditer(r'(/[^;\n]*?/SDKs/MacOSX[^/;\s]*\.sdk)(?=/|;|$)', value):
            path = Path(match.group(1))
            if path.resolve() != sdk.resolve():
                return False
    return True


def build(target: str) -> None:
    # An attempted but unsuccessful Build must never authorize Stage/Test to
    # reuse the preceding executable. Preserve old binary bytes for diagnosis.
    output = ROOT / 'Build' / target
    receipt_path = output / 'receipt.json'
    previous = {}
    if receipt_path.is_file():
        try:
            previous = json.loads(receipt_path.read_text('utf-8'))
        except (OSError, ValueError):
            pass
    receipt_path.unlink(missing_ok=True)
    setup_doc = validate_setup(target)
    native_identity = native_source_identity()
    # The SDK is an ordinary owner Build product, not a manual prerequisite.
    # Compile the native closure against these exact bytes, not an older Stage.
    from lifecycle import runtime_sdk
    runtime_sdk.build(BUILDS)
    sdk_build = runtime_sdk.artifact(BUILDS)
    # Produce the exact runtime resource closure in Build, not Stage.
    build_data = build_runtime_data(target)
    minecraft_data.build_data(BUILDS, REPO / 'data', say)
    resource_hashes = minecraft_data.stage_build_resources(
        BUILDS, REPO / 'data', build_data, DATA, runtime_sdk=sdk_build)
    # ServerSDK owns the hook source; CraftMaster Build compiles the portable
    # agent with the existing host JDK. Stage only copies the receipt member.
    agent_member = 'ServerSDK/Java/ChatAgent.java'
    agent_source = build_data/agent_member
    if (agent_member not in resource_hashes or not agent_source.is_file()
            or sha(agent_source) != resource_hashes[agent_member]):
        raise RuntimeError('Incomplete CraftMaster Build resource closure: '+str(agent_source))
    agent_jar = build_data / 'JavaChatAgent.jar'
    if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
        copy_host_chat_agent(agent_source, agent_jar)
    else:
        compile_chat_agent(agent_source, agent_jar)
    resource_hashes['JavaChatAgent.jar'] = sha(agent_jar)
    native_env, native_config = (mac_native_cmake_configuration()
                                 if target == 'mac' and native_target() == 'mac'
                                 and not setup_doc['cross_toolchain'] else (None, {}))
    source = ROOT / 'Intermediates' / target
    # A Terminal-managed source migration changes the native CMake source
    # directory. Never reuse a cache tied to the old sibling checkout.
    cache = source / 'CMakeCache.txt'
    if source.is_symlink() or cache.is_symlink():
        raise RuntimeError('Unsafe CMake intermediate: ' + str(source))
    if cache.is_file():
        fields = dict(line.split('=', 1) for line in cache.read_text(encoding='utf-8', errors='replace').splitlines()
                      if '=' in line and not line.startswith(('#', '//')))
        home = fields.get('CMAKE_HOME_DIRECTORY:INTERNAL')
        leveldb = next((value for key, value in fields.items() if key.startswith('CINTER_LEVELDB_SOURCE:')), None)
        if (home != str(REPO) or (leveldb is not None and leveldb != setup_doc['leveldb_source'])
                or previous.get('native_source_sha256') != native_identity
                or (native_config and not mac_cmake_cache_matches(fields, native_config))):
            say('Resetting obsolete CMake intermediates for changed native inputs, checkout or SDK: ' + str(source))
            shutil.rmtree(source)
    source.mkdir(parents=True, exist_ok=True)
    # Build explicitly configures CMake before every compile. On host-shared
    # build directories, Ninja's automatic CMake regeneration can otherwise
    # loop indefinitely on file timestamp differences across the VM mount.
    # Keep dependency discovery and reconfiguration in this explicit step.
    args = [setup_doc['cmake'], '-S', str(REPO), '-B', str(source),
            '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_SUPPRESS_REGENERATION=ON']
    args.extend('-D' + key + '=' + value for key, value in native_config.items())
    if native_config:
        say('Native macOS SDK: ' + native_config['CMAKE_OSX_SYSROOT'])
    args.append('-DCINTER_LEVELDB_SOURCE=' + setup_doc['leveldb_source'])
    args.append('-DCINTER_CRAFTMASTER_BUILD_DATA=' + str(build_data))
    if setup_doc.get('libarchive'):
        # Use the Setup-verified keg-only Homebrew SDK rather than guessing
        # at Apple SDK headers (macOS CMake often finds only the dylib).
        args.extend(('-DLibArchive_INCLUDE_DIR=' + setup_doc['libarchive']['include'],
                     '-DLibArchive_LIBRARY=' + setup_doc['libarchive']['library']))
    if setup_doc['cross_toolchain']:
        args.append('-DCMAKE_TOOLCHAIN_FILE=' + setup_doc['cross_toolchain'])
    say('Build START ' + target + ': configure')
    run_command(args, stage=f'{target} CMake configure', env=native_env)
    say('Build WORKING ' + target + ': compiling')
    run_command([setup_doc['cmake'], '--build', str(source), '--config', 'Release', '--parallel', '4'],
                stage=f'{target} native compile', env=native_env)
    candidates = [source / target_exe(target), source / 'Release' / target_exe(target)]
    binary = next((p for p in candidates if p.is_file()), None)
    if binary is None:
        raise RuntimeError('CMake succeeded but produced no target executable: ' + str(candidates))
    verify_magic(binary, target)
    output.mkdir(parents=True, exist_ok=True)
    destination = output / target_exe(target)
    shutil.copy2(binary, destination)
    if target != 'win':
        destination.chmod(destination.stat().st_mode | stat.S_IXUSR)
    write_json(output / 'receipt.json', {'schema': 'cinterforge.craftmaster.build.v2',
                 'version': VERSION, 'platform': target, 'filename': destination.name,
                 'resources': resource_hashes,
                 'native_source_sha256': native_identity,
                 'sha256': sha(destination), 'bytes': destination.stat().st_size,
                 'converter_linked': True,
                 'world_discovery': True})
    say('Build PASS ' + target + ' (' + str(destination.stat().st_size) +
        ' bytes; converter execution pending Test)')


def verify_stage_inventory(staging: Path, declared: dict, target: str) -> set[str]:
    """Verify the package closure; unlisted regular Finder sidecars are not payload."""
    from lifecycle.world_artifacts import is_filesystem_metadata
    members = {name for name in declared if not is_filesystem_metadata(name)} | {'manifest.json'}
    observed = set()
    if staging.is_symlink() or not staging.is_dir():
        raise RuntimeError('Missing or linked CraftMaster Stage: ' + str(staging))
    for path in staging.rglob('*'):
        if is_filesystem_metadata(path.relative_to(staging)):
            continue
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise RuntimeError('Unsafe CraftMaster Stage entry: ' + str(path))
        if path.is_file():
            name = path.relative_to(staging).as_posix()
            observed.add(name)
    if observed != members:
        raise RuntimeError('CraftMaster Stage inventory differs from its receipt for ' + target +
                           ': extra=' + repr(sorted(observed - members)) +
                           '; missing=' + repr(sorted(members - observed)) +
                           '; run ./Cinter stage ' + target + ' before Publish')
    return members


def accepted_stage_resources(accepted: dict, expected: dict) -> bool:
    """Old Test receipts may have captured incidental Finder metadata."""
    resources = accepted.get('resources')
    if not isinstance(resources, dict):
        return False
    from lifecycle.world_artifacts import is_filesystem_metadata
    return {name: digest for name, digest in resources.items() if not is_filesystem_metadata(name)} == {
        name: digest for name, digest in expected.items() if not is_filesystem_metadata(name)}


@contextmanager
def craftu_site_lock():
    """Serialize all local Stage and content-publish website replacements."""
    lock = ROOT / 'Intermediates' / 'CraftUSite.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.is_symlink() or not lock.parent.is_dir():
        raise RuntimeError('Unsafe CraftU site lock: ' + str(lock))
    with lock.open('a+b') as handle:
        handle.seek(0)
        if not handle.read(1):
            handle.write(b'\0'); handle.flush()
        deadline = time.monotonic() + 30
        while True:
            handle.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise RuntimeError('Timed out waiting for CraftU site lock: ' + str(lock)) from exc
                time.sleep(0.1)
        # Closing the handle releases the OS lock, including after an exception.
        yield


def cleanup_craftu_site_scratch(scratch: Path, *, label='CraftU site') -> None:
    """Retired output is not a publication input; Finder may still touch it."""
    retryable = (errno.ENOTEMPTY, errno.EEXIST, errno.EBUSY, errno.ENOENT)
    for attempt in range(6):
        try:
            shutil.rmtree(scratch)
            return
        except OSError as exc:
            if isinstance(exc, FileNotFoundError) and not scratch.exists():
                return
            if attempt < 5 and (exc.errno in retryable or
                                (os.name == 'nt' and exc.errno == errno.EACCES)):
                time.sleep(0.05 * (2 ** attempt))
                continue
            # Never turn a successful install into a failed content publish
            # because an obsolete tree could not be removed. Report the path.
            say(f'WARNING: {label} scratch cleanup deferred: {scratch}: {exc}')
            return


def stage_craftu_site(data: Path, destination: Path) -> None:
    """Export the verified Stage site and object packs as one portable folder."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with craftu_site_lock():
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
            raise RuntimeError('Unsafe CraftU site destination: ' + str(destination))
        # Explicit cleanup rather than TemporaryDirectory: its implicit cleanup
        # can fail after the new site has already been successfully installed.
        scratch = Path(tempfile.mkdtemp(prefix='CraftU-', dir=destination.parent))
        previous = scratch / 'Previous'
        preserve_previous = False
        phase = 'prepare'
        try:
            from lifecycle.world_artifacts import is_filesystem_metadata
            from data.portfolio import LIBRARY_PATH
            mutable_library = data / Path(LIBRARY_PATH).relative_to('Data')
            def ignore_metadata(folder, names):
                return [name for name in names if is_filesystem_metadata(name)
                        or Path(folder) / name == mutable_library]
            pending = scratch / 'craftu'
            shutil.copytree(data / 'craftu', pending, ignore=ignore_metadata)
            (pending/'offline-assets.js').write_text(minecraft_data.craftu_offline_assets(data), encoding='utf-8')
            for pack in ('java_object_resources', 'java_object_datapack', 'bedrock_craftu_resources'):
                shutil.copytree(data / pack, pending / pack, ignore=ignore_metadata)
            # The authored site has sibling packs. The exported site contains those
            # packs instead, so only the external pack path loses one parent step.
            for page in pending.rglob('*.html'):
                prefix = '../' * (len(page.relative_to(pending).parts) - 1)
                source = page.read_text(encoding='utf-8')
                updated = source.replace(prefix + '../java_object_resources/', prefix + 'java_object_resources/')
                if updated != source:
                    page.write_text(updated, encoding='utf-8')
            script = pending / 'site.js'
            source = script.read_text(encoding='utf-8')
            for old, new in (("'../java_object_resources/'", "'./java_object_resources/'"),
                             ("img.src='../'+catalog", "img.src='./'+catalog")):
                if source.count(old) != 1:
                    raise RuntimeError('CraftU viewer pack path changed: ' + old)
                source = source.replace(old, new)
            script.write_text(source, encoding='utf-8')
            phase = 'retire previous site'
            if destination.exists():
                os.replace(destination, previous)
            phase = 'install replacement'
            try:
                os.replace(pending, destination)
            except BaseException:
                if previous.exists():
                    try:
                        os.replace(previous, destination)
                    except BaseException as rollback:
                        # Never delete the only previous copy if restoration fails.
                        preserve_previous = True
                        raise RuntimeError(f'CraftU site rollback failed: {destination}; '
                                           f'previous site retained at {previous}: {rollback}') from rollback
                raise
        except OSError as exc:
            raise RuntimeError(f'CraftU site {phase} failed: {destination}: {exc}') from exc
        finally:
            if not preserve_previous:
                cleanup_craftu_site_scratch(scratch)
    say('CraftU portable site: ' + str(destination / 'index.html'))


def stage(target: str) -> None:
    binary, receipt = valid_build(target)
    if receipt.get('native_source_sha256') != native_source_identity():
        raise RuntimeError('CraftMaster native source changed since Build; run ./Cinter build ' + target)
    # Stage only copies, and never configures/builds/repairs a dependency.
    staging = ROOT / 'Stage' / target
    staging.parent.mkdir(parents=True, exist_ok=True)
    if staging.is_symlink() or (staging.exists() and not staging.is_dir()):
        raise RuntimeError('Unsafe Stage destination: ' + str(staging))
    scratch = Path(tempfile.mkdtemp(prefix=target + '-', dir=staging.parent))
    previous = scratch / 'Previous'
    preserve_previous = False
    try:
        staged = scratch / 'CraftMaster'
        (staged / 'bin').mkdir(parents=True)
        (staged / 'data').mkdir(parents=True)
        shutil.copy2(binary, staged / 'bin' / binary.name)
        contents = {'bin/' + binary.name: receipt['sha256']}
        for name, expected in receipt.get('runtime_dlls', {}).items():
            if target != 'win' or not re.fullmatch(r'[A-Za-z0-9_.+-]+\.dll', name, re.I):
                raise RuntimeError('Unsafe Build Windows DLL member: ' + name)
            source = binary.parent / name
            if source.is_symlink(): raise RuntimeError('Linked Build DLL: ' + name)
            shutil.copy2(source, staged / 'bin' / name)
            contents['bin/' + name] = expected
        from lifecycle.world_artifacts import safe_member
        for name, expected in receipt['resources'].items():
            relative = safe_member(name)
            source = build_runtime_data(target).joinpath(*relative.parts)
            if source.is_symlink(): raise RuntimeError('Linked Build resource: ' + name)
            output = staged / 'data' / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, output)
            contents['data/' + name] = expected
        asset_check(staged / 'data')
        write_json(staged / 'manifest.json', {'schema': 'cinterforge.craftmaster.stage.v1',
                    'platform': target, 'version': VERSION, 'files': contents,
                    'build_sha256': receipt['sha256'],
                    'capabilities': {'java_to_bedrock': bool(receipt.get('converter_linked')),
                                     'maps': bool(receipt.get('converter_linked'))}})
        # Retire the old directory by rename instead of deleting it in place.
        # Finder or another reader may leave metadata in a retired tree.
        if staging.exists():
            os.replace(staging, previous)
        try:
            os.replace(staged, staging)
        except BaseException:
            if previous.exists():
                try:
                    os.replace(previous, staging)
                except BaseException as rollback:
                    preserve_previous = True
                    raise RuntimeError(f'Stage rollback failed: {staging}; previous product retained at {previous}: {rollback}') from rollback
            raise
    finally:
        if not preserve_previous:
            cleanup_craftu_site_scratch(scratch, label='CraftMaster Stage')
    # Publish the SDK from the verified native Build closure, not mutable
    # source or a potentially newer standalone SDK Build.
    from lifecycle import runtime_sdk
    runtime_sdk.stage(BUILDS, source=staging/'data/Projects/RuntimeSDK')
    if (staging/'data/craftu').is_dir():
        stage_craftu_site(staging / 'data', ROOT / 'RuntimeSDK/Distribution/craftu')
    # Restaging the exact accepted binary/resources does not invalidate Test.
    accepted_path = acceptance_root(target) / 'acceptance.json'
    if accepted_path.is_file():
        accepted = json.loads(accepted_path.read_text(encoding='utf-8'))
        if (accepted.get('schema') != 'cinterforge.craftmaster.acceptance.v1' or
                accepted.get('target') != target or accepted.get('version') != VERSION or
                accepted.get('binary_sha256') != receipt['sha256'] or
                not accepted_stage_resources(accepted, receipt['resources']) or
                accepted.get('runtime_dlls', {}) != receipt.get('runtime_dlls', {})):
            accepted_path.unlink()
        else:
            say('Stage retained acceptance for unchanged binary and resources')
    say('Stage PASS ' + target + ': ' + str(staging))


def read_stage_manifest(target: str) -> dict:
    """Read the staged product manifest; no recursive disk or source inspection."""
    staging = ROOT / 'Stage' / target
    manifest_path = staging / 'manifest.json'
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise RuntimeError('No staged application for ' + target + '; run ./Cinter stage ' + target)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if (manifest.get('schema') != 'cinterforge.craftmaster.stage.v1' or
            manifest.get('platform') != target or manifest.get('version') != VERSION or
            not isinstance(manifest.get('files'), dict)):
        raise RuntimeError('Invalid Stage manifest for ' + target)
    return manifest


def validate_staged(target: str) -> tuple[Path, Path]:
    """Locate the staged executable and resources; functional Test uses these only."""
    manifest = read_stage_manifest(target)
    staging = ROOT / 'Stage' / target
    binary = staging / 'bin' / target_exe(target)
    if 'bin/' + binary.name not in manifest['files'] or not (staging / 'data').is_dir():
        raise RuntimeError('Incomplete Stage for ' + target + '; run ./Cinter stage ' + target)
    verify_magic(binary, target)
    return binary, staging / 'data'


def staged_paths(target: str) -> tuple[Path, Path]:
    """Runtime paths only: Stage and Test own validation."""
    staging = ROOT / 'Stage' / target
    return staging / 'bin' / target_exe(target), staging / 'data'


def java_smoke_name(name: str) -> bool:
    """The fixed smoke identity and its non-overwriting numbered saves."""
    return name == JAVA_SMOKE_NAME or re.fullmatch(
        re.escape(JAVA_SMOKE_NAME) + r' (?:[2-9]|[1-9][0-9]+)', name) is not None


def next_java_smoke_world(binary: Path) -> Path:
    """Use exactly the canonical TestGrounds save; never create numbered copies."""
    saves = java_saves_root()
    saves.mkdir(parents=True, exist_ok=True)
    world = saves / JAVA_SMOKE_NAME
    if world.is_symlink() or (world.exists() and (not world.is_dir() or
            not (world / 'level.dat').is_file() or (world / 'level.dat').is_symlink())):
        raise RuntimeError('Canonical TestGrounds is incomplete or linked; refusing to replace: ' + str(world))
    if any(p.name.casefold() == JAVA_SMOKE_NAME.casefold() and p.name != JAVA_SMOKE_NAME
           for p in saves.iterdir()):
        raise RuntimeError('Canonical TestGrounds name differs in case; refusing another save')
    return world


def test_java_server(target: str, binary: Path, data: Path) -> dict:
    """Explicit native smoke: generate only if absent; otherwise host and convert the canonical save."""
    from lifecycle.world_artifacts import inspect_pff, java_content_hashes, require_closed_java_save, is_filesystem_metadata
    if target != 'mac' or native_target() != 'mac':
        raise RuntimeError('Java smoke requires native macOS')
    minecraft_data.require_java_eula(ROOT / 'Server' / 'Java', interactive=False)
    run_id = uuid.uuid4().hex
    test_root = acceptance_root(target) / 'JavaSmoke' / run_id
    world = next_java_smoke_world(binary)
    fresh = not world.exists()
    if not fresh:
        require_closed_java_save(world)
    say('Java smoke save: ' + str(world) + (' (new)' if fresh else ' (reusing existing canonical save)'))
    server_root = ROOT / 'Server' / 'Java'
    common = ['--world', str(world), '--data-dir', str(data), '--server-root', str(server_root),
              '--java', minecraft_data.verify_mac_jdk(BUILDS)['java']]
    previous = os.environ.get('CINTER_CRAFTMASTER_PYTHON')
    os.environ['CINTER_CRAFTMASTER_PYTHON'] = sys.executable
    try:
        if fresh:
            run_command([str(binary), 'generate', *common, '--size', str(JAVA_SMOKE_SIZE), '--seed', '12345'],
                        stage=f'Java {JAVA_SMOKE_SIZE} x {JAVA_SMOKE_SIZE} Overworld generation')
        run_command([str(binary), 'serve', *common, '--edition', 'java', '--check',
                     *(['--verify-generated-spawn'] if fresh else [])],
                    stage='Java world hosting')
        selected, dimensions, export_name = select_java_world(binary, JAVA_SMOKE_NAME)
        if selected != world or export_name != JAVA_SMOKE_NAME:
            raise RuntimeError('Java smoke selection differs from canonical TestGrounds')
        result = convert_selected_world(binary, data, world, dimensions, export_name)
        pff = inspect_pff(Path(result['pff']))
        output = Path(result['pff']).parent
        if fresh:
            if any((output / (world.name + ' ' + dim + '.pff')).exists() for dim in ('Nether','End')):
                raise RuntimeError('Java smoke unexpectedly produced non-Overworld maps')
            if (pff['width'], pff['height']) != (JAVA_SMOKE_SIZE, JAVA_SMOKE_SIZE):
                raise RuntimeError(f'Generated smoke PFF must be {JAVA_SMOKE_SIZE} x {JAVA_SMOKE_SIZE}: ' + str(pff))
        receipt = {'status': 'PASS', 'world': str(world), 'map': pff, 'generated': fresh,
                   'mcworld': result['mcworld'], 'mcworld_sha256': sha(Path(result['mcworld'])),
                   'pff': result['pff'], 'pff_sha256': sha(Path(result['pff'])), 'viewer': result['viewer'],
                   'binary_sha256': sha(binary), 'java_version': minecraft_data.JAVA_VERSION,
                   'java_files': java_content_hashes(world),
                   'output_files': {p.name: sha(p) for p in output.iterdir() if p.is_file() and not is_filesystem_metadata(p.name)},
                   'resources': {p.relative_to(data).as_posix(): sha(p) for p in data.rglob('*')
                                 if p.is_file() and not is_filesystem_metadata(p.relative_to(data))}}
        write_json(test_root / 'JavaSmoke.json', receipt)
        write_json(acceptance_root(target) / 'JavaSmoke.json', receipt)
        return receipt
    finally:
        if previous is None:
            os.environ.pop('CINTER_CRAFTMASTER_PYTHON', None)
        else:
            os.environ['CINTER_CRAFTMASTER_PYTHON'] = previous


def isolated_guest_acceptance() -> bool:
    expected = Path(r'Z:\craftmaster-saves' if os.name == 'nt' else '/craftmaster-saves')
    return (os.environ.get('CINTER_CRAFTMASTER_DATA_OFFLINE') == '1' and
            bool(os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT')) and
            Path(os.environ.get('CINTER_CRAFTMASTER_SAVES_ROOT', '') or '.') == expected)


def test(target: str, world_name: str | None = None) -> None:
    binary, data = validate_staged(target)
    if target != native_target():
        say('Test SKIPPED ' + target + ' (native conversion not run)')
        return
    (acceptance_root(target) / 'acceptance.json').unlink(missing_ok=True)
    manifest = read_stage_manifest(target)
    if target == 'mac' and native_target() == 'mac':
        (acceptance_root(target) / 'JavaSmoke.json').unlink(missing_ok=True)
        (acceptance_root(target) / 'PublishedSmoke.json').unlink(missing_ok=True)
    # Test only the staged product on a small real Java save. Full converter
    # regression scripts remain available directly to developers, not All/Publish.
    root = acceptance_root(target)
    for name in ('TestResult.json', 'IncrementalResult.json'):
        (root / name).unlink(missing_ok=True)
    fixture = REPO / 'tests/fixtures/atest.zip'
    if not fixture.is_file():
        raise RuntimeError('Native conversion fixture missing: ' + str(fixture))
    run_command([sys.executable, str(REPO / 'tests/accept_atest.py'),
                 '--cli', str(binary), '--fixture', str(fixture), '--smoke',
                 '--data-dir', str(data), '--acceptance-root', str(root)],
                stage='Real conversion and incremental update')
    result = json.loads((root / 'TestResult.json').read_text(encoding='utf-8'))
    incremental = json.loads((root / 'IncrementalResult.json').read_text(encoding='utf-8'))
    if (result.get('status') != 'PASS' or incremental.get('status') != 'PASS' or
            result.get('incremental') != incremental):
        raise RuntimeError('Real conversion and incremental acceptance failed')
    # Preserve the explicit TestGrounds generation and hosting path. Ordinary
    # software publication does not generate a new world or start game servers.
    generate_testgrounds = world_name == JAVA_SMOKE_NAME
    if generate_testgrounds:
        if target != 'mac':
            raise RuntimeError('TestGrounds generation requires native macOS')
        result['java_server'] = test_java_server(target, binary, data)
        world_name = None  # The canonical save was already converted and checked.
    else:
        say('Skipping fresh TestGrounds generation (explicit world test only)')
    # Large user worlds are optional, selected explicitly by their owner.
    # All native hosts must pass the small real conversion first.
    def finish():
        scope = ('wine-x64' if target == 'win' else 'linux-x64-guest') if isolated_guest_acceptance() else 'native'
        write_json(acceptance_root(target) / 'acceptance.json',
                   {'schema': 'cinterforge.craftmaster.acceptance.v1', 'target': target,
                    'version': VERSION, 'binary_sha256': sha(binary),
                    'execution_scope': scope,
                    'runtime_dlls': {name.removeprefix('bin/'): digest for name, digest in manifest['files'].items()
                                     if name.startswith('bin/') and name != 'bin/' + binary.name},
                    'resources': {name.removeprefix('data/'): digest for name, digest in manifest['files'].items()
                                  if name.startswith('data/')}, 'result': result})
        say('Test PASS ' + target + ' (real Java -> Bedrock conversion; execution=' + scope + ')')
    if world_name is not None:
        world, dimensions, export_name = select_java_world(binary, world_name)
        root = world / 'CinterForge'
        if root.is_symlink():
            raise RuntimeError('Refusing linked world output: ' + str(root))
        if os.environ.get('CINTER_CRAFTMASTER_TEST_PREVIEW') == '0':
            result['selected_world'] = convert_selected_world(binary, data, world, dimensions, export_name)
            finish()
        else:
            from data.preview import TestPreview
            with TestPreview(root, world.name, export_name) as preview:
                result['selected_world'] = convert_selected_world(binary, data, world, dimensions, export_name)
                finish()
                preview.complete()
                # Keep the final PFF available to the browser, but never leave
                # a detached listener. The acceptance receipt is already final.
                if sys.stdin.isatty():
                    say('Final map is available. Press Enter or Ctrl-C to close the preview and exit Test.')
                    try:
                        input()
                    except (EOFError, KeyboardInterrupt):
                        pass
                else:
                    # Noninteractive lifecycle invocations must not hang.
                    say('Noninteractive Test: closing the owned preview server.')
    else:
        finish()


def discover_java_worlds(binary: Path) -> list[dict]:
    """Use CraftMaster's own inventory rather than choosing the newest save."""
    saves = java_saves_root()
    if not saves.is_dir():
        return []
    payload = json.loads(subprocess.check_output(
        [str(binary), 'worlds', '--json', '--root', str(saves)], text=True, timeout=90))
    found = payload.get('worlds')
    if not isinstance(found, list):
        raise RuntimeError('CraftMaster Java world inventory is malformed')
    verified = []
    for entry in found:
        if not isinstance(entry, dict) or not isinstance(entry.get('name'), str):
            raise RuntimeError('Malformed Java save record')
        path = Path(str(entry.get('path', '')))
        if (not path.is_dir() or path.is_symlink() or not path.is_relative_to(saves) or
                not (path / 'level.dat').is_file()):
            raise RuntimeError('Unsafe or missing discovered Java save: ' + str(path))
        verified.append(entry)
    return sorted(verified, key=lambda item: item['name'].casefold())


def select_java_world(binary: Path, selection: str) -> tuple[Path, list[str], str]:
    if not selection or '/' in selection or '\\' in selection or selection in ('.', '..'):
        raise ValueError('Specify a Java save name from the world scan')
    worlds = discover_java_worlds(binary)
    choices = []
    for item in worlds:
        export_name = subprocess.check_output([str(binary), 'export-name', '--world-folder', item['name']],
                                              text=True, timeout=20).strip()
        if selection.casefold() in (item['name'].casefold(), export_name.casefold()):
            choices.append((item, export_name))
    if len(choices) != 1:
        raise ValueError(('Ambiguous' if choices else 'Unknown') + ' Java world: ' + repr(selection) +
                         '; run ./Cinter worlds local to see available names')
    item, export_name = choices[0]
    dimensions = list(item.get('dimensions', {}).keys())
    if 'overworld' not in dimensions:
        raise RuntimeError('Java world is missing Overworld: ' + item['name'])
    return Path(item['path']), dimensions, export_name


def install_converted_bedrock_world(archive: Path, name: str, *,
                                    destination_root: Path | None = None, fresh=False) -> Path:
    """Register a verified conversion as a normal Bedrock save for Terminal.

    Terminal owns its world's discovery and server; this CraftMaster producer
    writes only a complete Bedrock source folder under that existing contract.
    Default destination is the Java save CinterForge/Bedrock cache.
    """
    if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _().-]{0,120}', name) or
            name.endswith((' ', '.'))):
        raise ValueError('Unsafe converted Bedrock world name: ' + repr(name))
    java_source = None
    if destination_root is None:
        if (archive.parent.parent.name != 'Worlds' or archive.parent.parent.parent.name != 'CinterForge' or
                archive.parent.name != name or archive.name != name + '.mcworld'):
            raise ValueError('Expected a world-local CraftMaster archive or explicit destination')
        destination_root = archive.parent.parent.parent / 'Bedrock'
        java_source = archive.parent.parent.parent.parent.resolve(strict=True)
    if not archive.is_file() or archive.is_symlink():
        raise RuntimeError('Converted Bedrock .mcworld is unavailable: ' + str(archive))
    digest = sha(archive)
    if destination_root.is_symlink():
        raise RuntimeError('Refusing linked Bedrock world store: ' + str(destination_root))
    destination_root.mkdir(parents=True, exist_ok=True)
    target = destination_root / name
    receipt_name = 'cinter-craftmaster-world.json'
    if target.is_symlink():
        raise RuntimeError('Refusing linked Bedrock world: ' + str(target))
    if target.exists():
        owned = target / receipt_name
        if (not target.is_dir() or owned.is_symlink() or not owned.is_file() or
                any(path.is_symlink() for path in target.rglob('*'))):
            raise RuntimeError('Cannot overwrite an unowned Bedrock world: ' + str(target))
        receipt = json.loads(owned.read_text('utf-8'))
        # Terminal already wrote the authoritative source-bound receipt for
        # world-local conversions. Reuse it without rewriting the save or marker.
        if (isinstance(receipt, dict) and receipt.get('schema') == 'cinterforge.terminal.craftmaster-world.v1' and
                java_source is not None and receipt.get('source') == str(java_source) and receipt.get('world') == name):
            if (receipt.get('archive_sha256') != digest or not (target / 'level.dat').is_file() or
                    not (target / 'db/CURRENT').is_file() or not any((target / 'db').glob('MANIFEST-*'))):
                raise RuntimeError('Existing Terminal conversion differs from verified archive or is incomplete; preserve world and explicitly update in Terminal: ' + str(target))
            if not fresh:
                say('Reusing verified Terminal Bedrock conversion: ' + str(target))
                return target
        elif not isinstance(receipt, dict) or receipt.get('schema') != 'cinterforge.craftmaster.local-bedrock.v1' or receipt.get('world') != name:
            raise RuntimeError('Bedrock world has a different owner: ' + str(target))
        if (not fresh and receipt.get('sha256') == digest and (target / 'level.dat').is_file() and
                (target / 'db/CURRENT').is_file() and
                any((target / 'db').glob('MANIFEST-*'))):
            say('Converted Bedrock world CURRENT: ' + str(target))
            return target
    pending = destination_root / ('world-import-' + uuid.uuid4().hex)
    backup = destination_root / ('world-backup-' + uuid.uuid4().hex)
    pending.mkdir()
    had_backup = False
    try:
        with ZipFile(archive) as package:
            members = package.infolist()
            seen: set[str] = set()
            total = 0
            for member in members:
                raw = member.filename
                rel = PurePosixPath(raw)
                parts = rel.parts
                if (not raw or '\\' in raw or raw.startswith('/') or ':' in raw or
                        not parts or raw.rstrip('/') != rel.as_posix() or
                        any(part in ('.', '..') for part in parts) or
                        any(ord(char) < 32 for char in raw)):
                    raise RuntimeError('Unsafe Bedrock archive member: ' + repr(raw))
                key = raw.rstrip('/').casefold()
                if key in seen:
                    raise RuntimeError('Duplicate Bedrock archive member: ' + raw)
                seen.add(key)
                mode = (member.external_attr >> 16) & 0o170000
                if mode not in (0, 0o100000, 0o040000):
                    raise RuntimeError('Non-regular Bedrock archive member: ' + raw)
                total += member.file_size
                if total > 64 * 1024**3 or len(seen) > 250000:
                    raise RuntimeError('Bedrock archive expands beyond safe limit')
                dest = pending.joinpath(*parts)
                if member.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with package.open(member) as source, dest.open('xb') as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
        if (not (pending / 'level.dat').is_file() or
                not (pending / 'db/CURRENT').is_file() or
                not any((pending / 'db').glob('MANIFEST-*'))):
            raise RuntimeError('Converted .mcworld lacks required Bedrock LevelDB files')
        (pending / 'levelname.txt').write_text(name + '\n', encoding='utf-8')
        if java_source is not None:
            write_json(pending / receipt_name, {'schema': 'cinterforge.terminal.craftmaster-world.v1',
                       'source': str(java_source), 'world': name, 'archive_sha256': digest})
        else:
            write_json(pending / receipt_name, {'schema': 'cinterforge.craftmaster.local-bedrock.v1',
                       'world': name, 'sha256': digest, 'bytes': archive.stat().st_size})
        if target.exists():
            target.rename(backup)
            had_backup = True
        try:
            pending.rename(target)
        except BaseException:
            if had_backup:
                backup.rename(target)
                had_backup = False
            raise
        if had_backup:
            shutil.rmtree(backup)
            had_backup = False
        say('Converted Bedrock world installed: ' + str(target))
        return target
    finally:
        if pending.exists():
            shutil.rmtree(pending)
        # A failed update must preserve the original world.
        if had_backup and backup.exists() and not target.exists():
            backup.rename(target)


def convert_selected_world(binary: Path, data: Path, world: Path,
                           dimensions: list[str], export_name: str, *, source_locked=False,
                           map_only=False) -> dict:
    from lifecycle.world_artifacts import require_closed_java_save, java_source_inventory, java_region_inventory
    root = world/'CinterForge'
    if root.is_symlink():
        raise RuntimeError('Refusing linked world output: ' + str(root))
    if not source_locked:
        require_closed_java_save(world)
    inventory = java_region_inventory if map_only else java_source_inventory
    before = inventory(world)
    command = [str(binary), 'convert', '--world', str(world), '--output-root', str(root),
               '--dimensions', 'all', '--data-dir', str(data), '--no-open']
    if map_only: command.append('--map-only')
    run_command(command, stage=('Atlas scan: ' if map_only else 'Java world conversion: ') + world.name)
    result = verify_converted_world(root/'Maps',root/'Worlds',world.name,export_name,dimensions,data=data,map_only=map_only)
    if before != inventory(world):
        raise RuntimeError('Java save changed during scan')
    receipt = {'schema':'cinterforge.craftmaster.java-source-files.v1',
               'source':str(world.resolve()), 'files':before}
    if not map_only:
        receipt['archive'] = export_name+'.mcworld'
        write_json(root/'JavaSourceFiles.json', receipt)
    write_json(root/'JavaMapSourceFiles.json', receipt)
    say(('Atlas scan PASS ' if map_only else 'World conversion PASS ') + world.name)
    return result


def local_worlds() -> None:
    """List the same local Java inventory used by conversion and hosting."""
    binary, _ = validate_staged(native_target())
    worlds = discover_java_worlds(binary)
    if not worlds:
        say('No local Java saves found in ' + str(java_saves_root()))
    for item in worlds:
        say('  ' + item['name'])


def convert_world(name: str) -> None:
    binary, data = validate_staged(native_target())
    world, dimensions, export_name = select_java_world(binary, name)
    result = convert_selected_world(binary, data, world, dimensions, export_name)
    say('Bedrock archive: ' + result['mcworld'])
    say('Map: ' + result['viewer'])


def _deployment_members(archive: ZipFile, *, limit: int = 64 * 1024**2,
                        case_sensitive: bool = False) -> dict:
    """Validate archive paths and regular files; retain exact Linux names when requested."""
    members = {}
    seen = set()
    total = 0
    for member in archive.infolist():
        name = member.filename
        rel = PurePosixPath(name)
        mode = (member.external_attr >> 16) & 0o170000
        key = name if case_sensitive else name.casefold()
        if (not name or name != rel.as_posix() or rel.is_absolute() or '..' in rel.parts or
                '\\' in name or ':' in name or any(ord(c) < 32 for c in name) or
                member.is_dir() or mode not in (0, stat.S_IFREG) or key in seen):
            raise RuntimeError('Unsafe standalone deployment member: ' + repr(name))
        total += member.file_size
        if total > limit or len(members) >= 25000:
            raise RuntimeError('Standalone deployment archive exceeds limits')
        members[name] = member
        seen.add(key)
    return members



def _host_runtime_members(package: ZipFile, target: str) -> dict:
    """Validate owner inventory, excluding verified legacy Finder sidecars."""
    # Linux terminfo contains distinct case-sensitive names (e.g. 2621A
    # and 2621a). Never fold the Linux owner archive inventory. Extraction
    # still uses exclusive creation, so a case-insensitive destination fails
    # closed rather than silently overwriting either file.
    members = _deployment_members(package, limit=8 * 1024**3,
                                  case_sensitive=(target == 'linux'))
    manifest = json.loads(package.read('manifest.json'))
    files = manifest['files']
    if set(members) != set(files) | {'manifest.json'}:
        raise RuntimeError('RuntimeEnv member inventory differs from manifest')
    runtime = {}
    for name, expected in files.items():
        rel = PurePosixPath(name)
        info = members[name]
        mode = info.external_attr >> 16
        if (rel.parts[:1] != ('python',) or not stat.S_ISREG(mode) or
                not isinstance(expected, dict) or expected.get('size') != info.file_size or
                expected.get('mode') != mode & 0o777 or
                not re.fullmatch(r'[0-9a-f]{64}', str(expected.get('sha256', '')))):
            raise RuntimeError('Invalid RuntimeEnv member metadata: ' + name)
        if rel.name == '.DS_Store':
            # The existing owner archive may declare Finder sidecars. Verify
            # the archived bytes, not Finder's mutable on-disk replacement.
            with package.open(info) as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected['sha256']:
                    raise RuntimeError('RuntimeEnv archive metadata SHA mismatch: ' + name)
            continue
        runtime[name] = expected
    return runtime


def extract_host_runtime(archive: Path, target: str, scratch: Path, *, arch: str | None = None) -> Path:
    """Extract accepted owner runtime files, excluding verified Finder sidecars."""
    test = read_setup_receipt(target)['server_runtime_env']['test']
    digest, size = test['archive_sha256'], test['bytes']
    arch = arch or _runtime_env_arch(target)
    _runtime_env_test(test, target, arch, digest, size)
    _runtime_env_archive(archive, target, arch, digest, size)
    with ZipFile(archive) as package:
        for name, expected in _host_runtime_members(package, target).items():
            rel = PurePosixPath(name)
            output = scratch.joinpath(*rel.parts)
            output.parent.mkdir(parents=True, exist_ok=True)
            digest_file = hashlib.sha256()
            with package.open(name) as stream, output.open('xb') as dest:
                for block in iter(lambda: stream.read(1024*1024), b''):
                    dest.write(block); digest_file.update(block)
            if digest_file.hexdigest() != expected['sha256']:
                raise RuntimeError('RuntimeEnv extracted member SHA mismatch: ' + name)
            if os.name != 'nt':
                output.chmod(expected['mode'])
    if sha(archive) != digest:
        raise RuntimeError('RuntimeEnv changed during extraction; finish Server lifecycle and rerun Setup')
    python = scratch / ('python/python.exe' if target == 'win' else 'python/bin/cinter-python')
    if not python.is_file():
        raise RuntimeError('Missing extracted RuntimeEnv entrypoint')
    return python


def cached_host_runtime(archive: Path, target: str, *, arch: str | None = None) -> Path:
    """Keep the accepted owner environment under Builds across hosting sessions."""
    test = read_setup_receipt(target)['server_runtime_env']['test']
    digest, size = test['archive_sha256'], test['bytes']
    supplied_arch = arch
    arch = arch or _runtime_env_arch(target)
    _runtime_env_test(test, target, arch, digest, size)
    _runtime_env_archive(archive, target, arch, digest, size)
    parent = ROOT / 'Intermediates' / 'HostedRuntime' / target / arch
    parent.mkdir(parents=True, exist_ok=True)
    cache = parent / digest
    with ZipFile(archive) as package:
        files = _host_runtime_members(package, target)
    def verify(root):
        if root.is_symlink() or not root.is_dir():
            raise RuntimeError('Missing or linked cached RuntimeEnv')
        members = set()
        for path in root.rglob('*'):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise RuntimeError('Unsafe cached RuntimeEnv member: ' + str(path))
            if not path.is_file():
                continue
            name = path.relative_to(root).as_posix()
            # Finder sidecars and the Mac launcher's derived Fontconfig cache
            # are local metadata. Declared Finder bytes were verified in the
            # owner ZIP above; all other declared files remain strict.
            if name not in files and (path.name == '.DS_Store' or
                                      name.startswith('python/native/cache/fontconfig/')):
                continue
            entry = files.get(name)
            if (not entry or path.stat().st_size != entry['size'] or sha(path) != entry['sha256'] or
                    (os.name != 'nt' and path.stat().st_mode & 0o777 != entry['mode'])):
                raise RuntimeError('Cached RuntimeEnv member differs from owner archive: ' + name)
            members.add(name)
        if members != set(files):
            raise RuntimeError('Cached RuntimeEnv inventory differs from owner archive')
    if cache.exists() or cache.is_symlink():
        try:
            verify(cache)
        except (OSError, RuntimeError, KeyError, ValueError) as exc:
            rejected = parent / (digest + '-rejected-' + uuid.uuid4().hex)
            cache.replace(rejected)
            say(f'RuntimeEnv cache rejected ({exc}); retained at {rejected}')
        else:
            say('Reusing verified extracted RuntimeEnv: ' + str(cache))
            return cache / ('python/python.exe' if target == 'win' else 'python/bin/cinter-python')
    pending = Path(tempfile.mkdtemp(prefix=digest + '-pending-', dir=parent))
    extract_host_runtime(archive, target, pending, **({'arch': arch} if supplied_arch else {}))
    verify(pending)
    pending.replace(cache)
    say('Retained verified extracted RuntimeEnv: ' + str(cache))
    return cache / ('python/python.exe' if target == 'win' else 'python/bin/cinter-python')


def installed_story_runtime(target):
    """Resolve Terminal's existing Stage-installed Server RuntimeEnv in user state.

    Terminal's RuntimeEnv Stage/install owns archive and inventory verification.
    Hosting only resolves that installed closure; no developer Setup receipt,
    extraction, download or content checksum gate belongs in this path.
    """
    arch = _runtime_env_arch(target)
    root = BUILDS / 'Applications/Runtime' / target / arch / 'RuntimeEnv'
    receipt_path = root / 'terminal-install.json'
    launcher = root / ('python/python.exe' if target == 'win' else 'python/bin/cinter-python')
    bundle = root / 'python/iftoolchain'
    engine = bundle / 'CinterForgeServer/cf/ifserver/engine'
    try:
        if not all(_runtime_env_regular(p) for p in (receipt_path, root/'manifest.json', launcher,
                                                    engine/'story_session.py', engine/'conversation.py')):
            raise ValueError('missing installed interpreter, receipt or Story engine')
        receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
        if (receipt.get('schema') != 'cinterforge.terminal.server-environment.v1' or
                receipt['artifact'].get('platform') != target or receipt['artifact'].get('arch') != arch or
                not (bundle/'Tools').is_dir() or (bundle/'Tools').is_symlink() or
                (target != 'win' and not os.access(launcher, os.X_OK))):
            raise ValueError('incomplete or incompatible installed RuntimeEnv')
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise RuntimeError('Installed Story RuntimeEnv unavailable; run code install or code update in Terminal: ' + str(error)) from error
    return launcher


def story_runtime(target):
    """Resolve the Server-owned dialogue runtime for the current hosting mode."""
    if INSTALLED_SERVERS is not None:
        return installed_story_runtime(target)
    archive = verified_runtime_env(target)
    receipt = read_setup_receipt(target)['server_runtime_env']['test']
    if 'RiveScript Standard Brain offline conversation and player isolation' not in receipt['passed_probes']:
        raise RuntimeError('Server RuntimeEnv lacks accepted Standard Brain dialogue; finish Server Test/Publish and run CraftMaster Setup')
    return cached_host_runtime(archive, target)


def hosted_atlas_source(source: dict, scratch: Path) -> tuple[Path, str, str]:
    """Associate only a converted world's actual Java parent, never a name guess."""
    path = Path(source['path'])
    root = path.parent.parent
    saves = java_saves_root()
    if (path.parent.name == 'Bedrock' and root.name == 'CinterForge' and
            root.parent.parent == saves and (root.parent / 'level.dat').is_file() and
            not any(p.is_symlink() for p in (path, *path.parents))):
        return root, root.parent.name, path.name
    empty = scratch / 'NoAtlas'; empty.mkdir()
    # Native Bedrock saves currently have no owner-produced Java map. Do not
    # accidentally display a different world with the same title.
    return empty, path.name, path.name


def hosted_world_catalog(binary: Path, manager, source: dict | None, root: Path) -> dict:
    """Snapshot real local inventories, without converting or changing any save."""
    current_path = root.parent if root.name == 'CinterForge' else Path(source['path']) if source else None
    current_edition = 'java' if root.name == 'CinterForge' else 'bedrock'
    rows = []
    errors = {}
    for edition, discover in (('java', lambda: discover_java_worlds(binary)),
                              ('bedrock', lambda: manager.list_worlds()['worlds'])):
        try:
            entries = discover()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            say(f'Hosted {edition} world inventory unavailable: {exc}')
            errors[edition] = f'{edition.title()} world inventory unavailable'
            continue
        for entry in entries:
            path = Path(entry['path'])
            if (not path.is_absolute() or not path.is_dir() or
                    any(p.is_symlink() for p in (path, *path.parents)) or
                    not _runtime_env_regular(path / 'level.dat')):
                continue
            if edition == 'java' and (path / 'db').is_dir():
                continue
            name = entry['name']
            export = None
            if edition == 'java':
                # The same native export-name command used by conversion.
                try:
                    export = subprocess.check_output([str(binary), 'export-name', '--world-folder', path.name],
                                                     text=True, timeout=20).strip()
                    if (not export or export in ('.', '..') or export.startswith('.') or
                            re.search(r'[\\/:*?"<>|\x00-\x1f]', export)):
                        raise ValueError('Unsafe export name')
                    name = export
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    say(f'Hosted Atlas export name unavailable for {name}: {exc}')
                    export = None
            current = edition == current_edition and path == current_path
            rows.append({'id': hashlib.sha256((edition + ':' + str(path)).encode('utf-8')).hexdigest()[:24],
                         'edition': edition, 'name': name, 'path': str(path),
                         'export': export, 'current': current, 'dimensions': list(entry.get('dimensions', {}))})
    # Private path-bearing catalog is passed only to the owned child, not HTTP.
    return {'worlds': rows, 'errors': errors}


@contextmanager
def hosted_runtime(archive: Path, target: str, data: Path, source: dict, binary: Path, manager):
    """Own the verified runtime process and its HTTP listener for the BDS lifetime."""
    import urllib.request
    sessions = ROOT / 'Intermediates/HostedSessions'; sessions.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix='hosted-runtime-', dir=sessions))
    python = cached_host_runtime(archive, target)
    root, world, export = hosted_atlas_source(source, scratch)
    catalog = scratch / 'world-catalog.json'
    inventory = hosted_world_catalog(binary, manager, source, root)
    write_json(catalog, inventory)
    say('Hosted report discovered: ' + ', '.join(
        f'{sum(row["edition"] == edition for row in inventory["worlds"])} {edition} saves'
        for edition in ('java', 'bedrock')))
    preview = data / 'preview.py'
    if not _runtime_env_regular(preview):
        raise RuntimeError('Missing verified staged Atlas service')
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'DYLD_', 'LD_')) and k != 'VIRTUAL_ENV'}
    # Use the owner's launcher for its native library configuration. Do
    # not activate a global venv or mutate the accepted ZIP.
    temp = scratch / 'tmp'; temp.mkdir()
    cache = ROOT / 'Intermediates/Cache'; cache.mkdir(parents=True, exist_ok=True)
    env.update(TMPDIR=str(temp), TMP=str(temp), TEMP=str(temp), XDG_CACHE_HOME=str(cache))
    command = [str(python), '-B', '-I', str(preview), '--hosted-atlas', str(root),
               '--hosted-world', world, '--hosted-export', export, '--hosted-name=' + source['name'],
               '--hosted-edition', 'java' if root.name == 'CinterForge' else 'bedrock',
               '--hosted-catalog', str(catalog)]
    log = LOGS.parent / 'Runtime/Hosted/atlas.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('wb') as output:
        process = subprocess.Popen(command, cwd=scratch, env=env, stdin=subprocess.PIPE,
                                   stdout=output, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError('Hosted Atlas exited: ' + log.read_text('utf-8', errors='replace')[-4000:])
                if 'CINTERFORGE_HOSTED_ATLAS_READY' in log.read_text('utf-8', errors='replace'):
                    # Confirm actual HTTP response after the child bound its port.
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open('http://127.0.0.1:20330/', timeout=5) as response:
                        if response.status != 200 or b'CraftMaster \xc2\xb7 Bedrock Worlds' not in response.read(65536):
                            raise RuntimeError('Hosted Atlas returned an unexpected readiness response')
                    break
                time.sleep(.1)
            else:
                raise RuntimeError('Hosted Atlas startup timed out: ' + log.read_text('utf-8', errors='replace')[-4000:])
            say('RuntimeEnv Bedrock report: http://127.0.0.1:20330/ (read-only, all discovered local worlds; listening on all IPv4 interfaces)')
            # Same route-based address discovery used for Java LAN hosting.
            # UDP connect selects an interface without transmitting a packet.
            import socket
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.connect(('224.0.2.60', 4445))
                    address = sock.getsockname()[0]
                if not address.startswith('127.') and address != '0.0.0.0':
                    say(f'RuntimeEnv Bedrock report LAN: http://{address}:20330/')
            except OSError:
                pass
            yield process
        finally:
            # EOF also shuts down the child if the parent dies abruptly.
            if process.stdin:
                process.stdin.close()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait()


def _verify_standalone_payload(candidate, provider, launcher, target, deploy=None):
    """Verify exact Server and provider pins before either Setup or Start succeeds."""
    from data.CinterForgeBedrockAccess import compatible_bds_entry, _display_provider_members, validate_pack_dependency
    with ZipFile(candidate) as archive:
        members = _deployment_members(archive)
        manifest = json.loads(archive.read('manifest.json'))
        files = manifest.get('files')
        wheel = 'endstone_cinterforge_runtime-0.1.0-py3-none-any.whl'
        required = {wheel, 'prepare.py', 'terminal_mount.py', 'CinterForgeBedrockAccess.py',
                    'bedrock_status_bridge/manifest.json', 'bedrock_terminal_resources/manifest.json',
                    'bedrock_testgrounds/manifest.json'}
        if (manifest.get('schema') != 'cinterforge.runtime.deployment.v1' or
                manifest.get('version') != '0.1.0' or manifest.get('endstone') != '0.11.17.dev128' or
                manifest.get('mediaplayer') != '2.3.1' or manifest.get('endweave') != '0.7.0' or manifest.get('sdk') != '0.1.0' or
                manifest.get('bds') != '1.26.65.1' or not isinstance(files, dict) or
                not required <= files.keys() or set(members) != set(files) | {'manifest.json'}):
            raise RuntimeError('Incompatible Server deployment manifest')
        for name, expected in files.items():
            content = archive.read(name)
            if hashlib.sha256(content).hexdigest() != expected:
                raise RuntimeError('Server deployment member SHA mismatch: ' + name)
            if deploy is not None:
                output = deploy / name
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(content)
        behavior = 'bedrock_status_bridge/manifest.json'
        resource = 'bedrock_terminal_resources/manifest.json'
        fixture = 'bedrock_testgrounds/manifest.json'
        bp, rp, tp = (json.loads(archive.read(name)) for name in (behavior, resource, fixture))
        validate_pack_dependency(bp, rp['header'], candidate / behavior, candidate / resource)
        validate_pack_dependency(tp, bp['header'], candidate / fixture, candidate / behavior)
    pins = manifest['provider_pins']
    expected_bds = compatible_bds_entry(target)['sha256']
    if pins['bds_archive_sha256'][target] != expected_bds:
        raise RuntimeError('Server and CraftMaster official Bedrock pins differ')
    receipt = provider / 'receipt.json'
    if receipt.is_symlink() or not receipt.is_file() or provider.is_symlink():
        raise RuntimeError('Missing verified Bedrock display provider: ' + str(provider))
    meta = json.loads(receipt.read_text('utf-8'))
    pin = pins['endstone_and_mediaplayer'][target]
    expected = {'schema': 'cinterforge.terminal.bedrock-display.v1', 'target': target,
                'endstone': manifest['endstone'], 'mediaplayer': manifest['mediaplayer'],
                'endweave': manifest['endweave'], 'endweave_wheel_sha256': pins['endweave'][target][1],
                'endstone_artifact_sha256': pin[1], 'provider_sha256': pin[3], 'sdk_sha256': pins['sdk_archive'][1]}
    if any(meta.get(k) != v for k, v in expected.items()):
        raise RuntimeError('Bedrock provider does not match the staged Server pins')
    _display_provider_members(provider, meta, target)
    if not _runtime_env_regular(launcher):
        raise RuntimeError('Missing verified Endstone launcher: ' + str(launcher))
    return sha(receipt)


def prepare_standalone_inputs(manager, scratch: Path) -> tuple[Path, Path, Path, dict]:
    """Use the actual local or Setup-acquired Server deployment without downloads."""
    if INSTALLED_SERVERS is not None:
        if INSTALLED_RESOURCES is None:
            raise RuntimeError('Installed CraftMaster application resources unavailable')
        server = INSTALLED_RESOURCES / 'CinterForgeServer'
        candidate = server / 'Staged/0.1.0/CinterForgeRuntime-0.1.0.zip'
        launcher = server / 'ServerSDK/Stage/ServerSDK/Bedrock/Display/launch.py'
        provider = server / 'Dependencies/BedrockDisplay' / manager.target
        built = candidate
        origin = 'installed-application'
        if not _runtime_env_regular(candidate) or not _runtime_env_regular(launcher):
            raise RuntimeError('Installed application is missing its Server Bedrock hosting payload; update the application: ' + str(candidate))
    else:
        candidate, built, provider, launcher, origin = _standalone_sources(manager.platform)
    digest = sha(candidate)
    deploy = scratch / 'deployment'; deploy.mkdir()
    provider_digest = _verify_standalone_payload(candidate, provider, launcher, manager.target, deploy)
    if sha(candidate) != digest or sha(built) != digest:
        raise RuntimeError('Server deployment changed during preparation; retry after lifecycle completes')
    snapshot = scratch / 'launch.py'; shutil.copy2(launcher, snapshot)
    evidence = {'deployment_sha256': digest, 'provider_receipt_sha256': provider_digest,
                'launcher_sha256': sha(snapshot), 'scope': 'standalone display candidate', 'origin': origin}
    say(f'Verified {origin} standalone deployment and provider ' + digest)
    return deploy, provider, snapshot, evidence


def direct_bedrock_host():
    return os.environ.get('CINTER_DEPLOY_DIRECT_BEDROCK') == '1' and native_target() == 'linux'


def direct_converted_world(archive: Path, name: str, *, compare_archive=True) -> Path:
    """Resolve the canonical world-local playable save on any hosting platform.

    Direct Linux hosting uses this directory in place; Mac and Windows pass it
    to their existing managed-copy routine. Atlas and publication artifacts are
    independent of playback. A preview-only reconversion can leave a different
    archive SHA; starting must retain the playable world until explicit deployment.
    """
    if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _().-]{0,120}', name) or name.endswith((' ', '.'))
            or archive.parent.name != name or archive.name != name + '.mcworld'
            or archive.parent.parent.name != 'Worlds' or archive.parent.parent.parent.name != 'CinterForge'):
        raise ValueError('Expected the world-local named Bedrock conversion')
    cache = archive.parent.parent.parent / 'Bedrock' / name
    if cache.exists() or cache.is_symlink():
        marker = cache/'cinter-craftmaster-world.json'
        if (not _runtime_env_regular(marker) or not _runtime_env_regular(cache/'level.dat')
                or not _runtime_env_regular(cache/'db/CURRENT') or not any((cache/'db').glob('MANIFEST-*'))
                or any(p.is_symlink() for p in cache.rglob('*'))):
            raise RuntimeError('Incomplete or unowned playable Bedrock save: '+str(cache))
        receipt=json.loads(marker.read_text('utf-8'))
        if (receipt.get('schema') != 'cinterforge.terminal.craftmaster-world.v1' or
                receipt.get('source') != str(archive.parent.parent.parent.parent.resolve()) or receipt.get('world') != name):
            raise RuntimeError('Playable Bedrock save belongs to a different Java source')
        if compare_archive and archive.is_file() and receipt.get('archive_sha256') != sha(archive):
            say('Existing playable Bedrock save retained; deploy a new conversion explicitly to replace it.')
        say('Using existing playable Bedrock save: ' + str(cache))
        return cache
    if not _runtime_env_regular(archive):
        raise RuntimeError('No regular converted Bedrock save archive; run Update for Bedrock first: ' + str(archive))
    say('Preparing world-local playable Bedrock save from existing archive: ' + str(archive))
    return install_converted_bedrock_world(archive,name)


def install_standalone_adapter(manager, world: Path, deploy: Path, provider: Path,
                               launcher: Path, evidence: dict, *, direct_source: Path | None = None) -> None:
    """Prepare only the isolated CraftMaster managed world and provider tree."""
    from data.CinterForgeBedrockAccess import (prepare_display_provider, install_display_native_plugin,
        install_world_status_bridge, install_cinter_utility_pack)
    from data.CinterForgeBedrockProperties import BedrockProperties, _atomic_write, _merge_text
    root = manager.run_root
    if manager.status()['running']:
        raise RuntimeError('Standalone preparation requires a stopped managed world')
    from data.CinterForgeBedrockAccess import managed_world_target
    alias = world
    world = managed_world_target(root, alias, direct_source=direct_source)
    # The provider inventory is validated again by the shared installer. The
    # enabled marker is committed last, so a failed preparation cannot launch BDS.
    if sha(provider / 'receipt.json') != evidence['provider_receipt_sha256']:
        raise RuntimeError('Bedrock provider changed during preparation')
    display = prepare_display_provider(provider, root, manager.target)
    site = display / 'site'
    if (any((site / name).exists() for name in ('endstone_cinterforge_display-1.0.dist-info',
                                               'cinterforge_display-1.0.dist-info')) or
            any((root / 'plugins').glob('endstone_cinterforge_display-*.whl'))):
        raise RuntimeError('Desktop Terminal display plugin cannot coexist with standalone Runtime')
    wheel = deploy / 'endstone_cinterforge_runtime-0.1.0-py3-none-any.whl'
    info = 'endstone_cinterforge_runtime-0.1.0.dist-info/'
    required = {'cinterforge_runtime.py', 'cinterforge_display.py', 'terminal_mount.py',
                info + 'METADATA', info + 'entry_points.txt', info + 'WHEEL', info + 'RECORD'}
    with ZipFile(wheel) as package:
        members = _deployment_members(package, limit=8 * 1024**2)
        if (not required <= members.keys() or any(name not in required and not name.startswith(info) for name in members) or
                b'cinterforge-runtime = cinterforge_runtime:CinterForgeRuntime' not in package.read(info + 'entry_points.txt') or
                b'Root-Is-Purelib: true' not in package.read(info + 'WHEEL')):
            raise RuntimeError('Unexpected standalone Runtime wheel contents')
        for name in members:
            dest = site / name
            if dest.is_symlink() or any(p.is_symlink() for p in dest.parents if p.is_relative_to(site)):
                raise RuntimeError('Linked standalone plugin destination: ' + name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(dest, package.read(name))
    _atomic_write(display / 'launch.py', launcher.read_bytes())
    install_display_native_plugin(display, root, manager.target)
    install_world_status_bridge(root, world, deploy / 'bedrock_status_bridge')
    install_cinter_utility_pack(root, alias, report=say, direct_source=direct_source)
    props = BedrockProperties(manager.run_root, manager.run_root, manager.package)
    props.apply_world(world / 'level.dat')
    props.apply_server(level_name=alias.name)
    # Existing Bedrock contract: cheats always enabled; preserve other native settings.
    config = root / 'server.properties'
    _atomic_write(config, _merge_text(config.read_text('utf-8'), {'allow-cheats': 'true',
                          'content-log-console-output-enabled': 'true'}).encode('utf-8'))
    # Use the exact existing structure encoder, not a substitute. The launch
    # adapter also seeds before BDS starts, as it does in the working Terminal.
    import runpy
    runpy.run_path(str(deploy / 'terminal_mount.py'))['seed_slots'](root)
    io = root / '.cinter/display-io'
    if io.is_symlink():
        raise RuntimeError('Linked standalone display IO directory')
    io.mkdir(parents=True, exist_ok=True)
    for pattern in ('*.request.json', '*.response.json', '*.tmp'):
        for item in io.glob(pattern):
            if item.is_file() and not item.is_symlink(): item.unlink()
    # Host code is installed only from the same verified deployment as the plugin.
    # Older hosting candidates keep their local help-only behavior until Setup
    # acquires the updated Server publication. Never leave a stale host marker.
    (io / 'host-runtime.json').unlink(missing_ok=True)
    host = display / 'host-runtime'
    if host.is_symlink(): raise RuntimeError('Linked host display payload')
    if host.exists(): shutil.rmtree(host)
    incoming = deploy / 'host-runtime'
    if incoming.is_dir():
        required = {'display_host.py', 'if_runtime.py', 'CinterForgeBedrockMap.py',
                    'if_titles.json', 'zmachine.js', 'ZMachine-LICENSE'}
        if {p.name for p in incoming.iterdir()} != required:
            raise RuntimeError('Incomplete Server host display payload')
        host.mkdir()
        for name in sorted(required):
            _atomic_write(host / name, (incoming / name).read_bytes())
    write_json(display / 'standalone.json', evidence)
    _atomic_write(display / 'enabled', b'Endstone 0.11.17.dev128 / MediaPlayer 2.3.1 / standalone Runtime 0.1.0\n')


def select_bedrock_source(manager, name: str, binary: Path, data: Path) -> dict:
    """Existing Bedrock save first, otherwise world-local verified Java conversion."""
    matches = [world for world in manager.list_worlds()['worlds']
               if name.casefold() in (world['name'].casefold(), world['folder'].casefold())]
    if len(matches) > 1:
        raise ValueError('Ambiguous Bedrock world: ' + name)
    if matches:
        return matches[0]
    world, dimensions, export = select_java_world(binary, name)
    root = world / 'CinterForge'
    archive = root / 'Worlds' / export / (export + '.mcworld')
    cache = root / 'Bedrock' / export
    if (not direct_bedrock_host() and not cache.exists() and not cache.is_symlink()
            and not archive.exists() and not archive.is_symlink()):
        # Preserve the standalone CLI's initial-conversion behavior only when
        # neither a playable save nor an archive exists.
        convert_selected_world(binary, data, world, dimensions, export)
    source = direct_converted_world(archive, export, compare_archive=False)
    return {'name': export, 'folder': source.name, 'path': str(source), 'root': str(source.parent), 'java_source':str(world)}


@contextmanager
def bedrock_host_lock(edition="Bedrock"):
    """Serialize the selected direct hosting path and persistent supervisor."""
    ROOT.mkdir(parents=True, exist_ok=True)
    lock = ROOT / 'Server' / edition / 'hosting.lock'
    if lock.is_symlink() or any(p.is_symlink() for p in lock.parents):
        raise RuntimeError('Linked standalone Bedrock hosting lock')
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open('a+b') as handle:
        handle.seek(0)
        if not handle.read(1):
            handle.write(b'\0'); handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('A CraftMaster ' + edition + ' hosting command is already active') from exc
        yield


def start_bedrock_world(name: str) -> None:
    with bedrock_host_lock():
        _serve_standalone_bedrock(name)


def standalone_manager(target):
    from data.CinterForgeLifecycleBedrock import CinterForgeLifecycleBedrock
    from data.CinterForgeBedrockAccess import mac_bedrock_run_command

    class Standalone(CinterForgeLifecycleBedrock):
        def world_roots(self):
            override = os.environ.get('CINTER_CRAFTMASTER_BEDROCK_SAVES_ROOT')
            if override:
                raw = Path(override).expanduser().absolute()
                if any(p.is_symlink() for p in (raw, *raw.parents)):
                    raise RuntimeError('Linked Bedrock saves root')
                root = minecraft_data._outside_builds(raw)
                if not root.is_dir(): raise RuntimeError('Configured Bedrock saves root unavailable')
                return [root]
            return super().world_roots()

        def _run_command(self):
            display = self.run_root / '.cinter/display-runtime'
            if not (display / 'enabled').is_file() or not (display / 'standalone.json').is_file():
                raise RuntimeError('Standalone Endstone preparation incomplete; refusing bare BDS')
            if self.platform == 'mac':
                # The shared ServerSDK launcher takes Builds, whereas installed
                # provider lookup takes the directory containing Server owners.
                # Dev management deliberately binds that directory to Applications.
                guest_builds = self.resources
                if (INSTALLED_RESOURCES is not None and guest_builds.name == 'Applications'
                        and guest_builds.parent.name == 'Builds'):
                    guest_builds = guest_builds.parent
                return mac_bedrock_run_command(guest_builds, self.run_root)
            if direct_bedrock_host():
                from lifecycle.deployment import configure_bedrock_network
                configure_bedrock_network(self.run_root)
            python = display / 'python' / ('python.exe' if self.target == 'win' else 'bin/python3')
            return [str(python), '-B', '-s', str(display / 'launch.py')], {}

    return Standalone(BUILDS, target, app='CinterForgeCraftMaster', installed_servers=INSTALLED_SERVERS, resources=INSTALLED_RESOURCES)


def converted_terminal_seeds(world: Path) -> list[dict]:
    """Read only the converted archive's exact placement intents, not Java's live save."""
    records = {}
    sizes = {'1': (1,1), '2': (2,2), '3': (3,3), '4': (4,4), 'sm': (2,1), 'med': (3,2), 'lg': (4,3), 'xl': (5,4)}
    for index, dimension in enumerate(('minecraft:overworld','minecraft:nether','minecraft:the_end')):
        path = world / f'cinterforge-terminal-import-{index}.json'
        if path.is_symlink(): raise RuntimeError('Linked converted Terminal manifest')
        if not path.exists(): continue
        if not path.is_file() or path.stat().st_size > 16 * 1024**2:
            raise RuntimeError('Invalid converted Terminal manifest: ' + str(path))
        payload = json.loads(path.read_text('utf-8'))
        if not isinstance(payload,list) or len(payload)>100000: raise RuntimeError('Invalid converted Terminal list')
        for row in payload:
            if (not isinstance(row,dict) or set(row)!={'size','x','y','z','dx','dz'} or
                not isinstance(row['size'],str) or row['size'] not in sizes or
                any(type(row[k]) is not int for k in ('x','y','z','dx','dz')) or
                abs(row['dx'])+abs(row['dz'])!=1 or abs(row['x'])>30000000 or abs(row['z'])>30000000 or
                not -64<=row['y']<=319):
                raise RuntimeError('Invalid converted Terminal placement in ' + str(path))
            data = {**row, 'dimension': dimension}
            key = hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:32]
            records[key] = {**data,'key':key}
    return list(records.values())


def register_converted_terminals(manager, records):
    for record in records:
        manager.console_command('scriptevent cinter:terminal_import ' + json.dumps(record,separators=(',',':')))
    if records: say(f'Submitted {len(records)} converted Terminal anchors; click a backing wall as operator to mount. Check CINTERFORGE_TERMINAL_IMPORT_READY in the Bedrock log.')


def verify_installed_essentials(server: Path, world: Path, deployment: Path) -> None:
    """Verify the actual Run bytes and registration after selected Add-Ons.

    Do not delete or change other packs. Conflicting active definitions must
    be reported, not silently allowed to shadow the canonical Cinter.
    """
    for kind, pack, folder, subdir, key, definition in (
        ('behavior', 'bedrock_status_bridge', 'cinterforge-status-bridge', 'entities',
         'minecraft:entity', 'entities/cinter.json'),
        ('resource', 'bedrock_terminal_resources', 'cinterforge-terminal-resources', 'entity',
         'minecraft:client_entity', 'entity/cinter.entity.json')):
        authored = deployment / pack
        installed = server / (kind + '_packs') / folder
        header = json.loads((authored / 'manifest.json').read_text('utf-8'))['header']
        active = json.loads((world / ('world_' + kind + '_packs.json')).read_text('utf-8'))
        canonical = {'pack_id': header['uuid'], 'version': header['version']}
        entries = [row for row in active if row.get('pack_id', '').lower() == header['uuid'].lower()]
        if entries != [canonical]:
            raise RuntimeError('Active Essentials ' + kind + ' registration differs from deployment: ' + str(entries))
        for source in authored.rglob('*'):
            if not source.is_file() or any(part.startswith('.') or part == '__pycache__' for part in source.relative_to(authored).parts): continue
            member = installed / source.relative_to(authored)
            if not _runtime_env_regular(member) or sha(member) != sha(source):
                raise RuntimeError('Installed Essentials member differs from deployment: ' + str(member))
        # Older deployments predate Cinter. Do not invent a character for them.
        if not (authored / definition).is_file(): continue
        def is_active(other_header):
            return any(str(row.get('pack_id', '')).lower() == str(other_header.get('uuid', '')).lower()
                       and row.get('version') == other_header.get('version') for row in active)
        for root in (server / (kind + '_packs'), server / ('development_' + kind + '_packs'),
                     world / (kind + '_packs')):
            if not root.is_dir(): continue
            for other in root.iterdir():
                manifest = other / 'manifest.json'
                if not manifest.is_file(): continue
                try:
                    other_header = json.loads(manifest.read_text('utf-8'))['header']
                    identifier = other_header['uuid'].lower()
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    continue  # Not a resolvable active pack.
                if not is_active(other_header): continue
                if identifier == header['uuid'].lower() and other != installed:
                    raise RuntimeError('Duplicate active Essentials pack UUID: ' + str(other))
                # Check other registered packs and stale extra definitions in
                # the canonical directory. Ignore unrelated inactive packs.
                for path in (other / subdir).rglob('*.json'):
                    if path == installed / definition: continue
                    try:
                        entity = json.loads(path.read_text('utf-8')).get(key, {})
                        entity_id = entity.get('description', {}).get('identifier')
                    except (OSError, ValueError, AttributeError):
                        continue
                    if entity_id == 'cinter:cinter':
                        raise RuntimeError('Conflicting active cinter:cinter definition: ' + str(path) +
                                           '; remove the conflicting selected Add-On or world pack registration, not the world')
        message = 'CINTER_PACK_VERIFIED ' + kind + ' version=' + '.'.join(map(str, header['version']))
        if kind == 'behavior':
            components = json.loads((installed / definition).read_text('utf-8'))[key]['components']
            message += ' movement=' + str(components.get('minecraft:movement', {}).get('value'))
            message += ' scale=' + str(components.get('minecraft:scale', {}).get('value', 1.0))
            message += ' collision=' + json.dumps(components.get('minecraft:collision_box', {}), separators=(',', ':'))
        else:
            model = installed / 'models/entity/cinter_character.geo.json'
            geometry = json.loads(model.read_text('utf-8'))['minecraft:geometry'][0]
            binding = json.loads((installed / definition).read_text('utf-8'))[key]['description']['geometry']['default']
            if geometry['description']['identifier'] != binding:
                raise RuntimeError('Installed Cinter client geometry binding differs from model: ' + str(binding))
            message += ' geometry_id=' + binding
            cubes = [cube for bone in geometry['bones'] for cube in bone.get('cubes', [])]
            if cubes:
                height = max(c['origin'][1] + c['size'][1] for c in cubes) - min(c['origin'][1] for c in cubes)
                message += ' geometry_height_units=' + str(height) + ' geometry_sha256=' + sha(model)
        say(message + ' path=' + str(installed))


def prepare_bedrock_world(manager, binary, data, select_source, *, pack_world=None, report=say):
    target = native_target()
    if manager.status()['running']:
        raise RuntimeError('Stop the existing CraftMaster Bedrock session before launching another')
    if not manager.accepted():
        raise PermissionError('Bedrock EULA acceptance required before startup')
    ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='standalone-bedrock-', dir=ROOT) as temp:
        report('Verifying Server hosting deployment and display provider')
        deploy, provider, launcher, evidence = prepare_standalone_inputs(manager, Path(temp))
        report('Verifying and installing official Bedrock runtime')
        if INSTALLED_SERVERS is not None:
            manager.install_for_hosting()
        else:
            manager.install_from_setup()
        report('Resolving selected playable world')
        source = select_source()
        direct = direct_bedrock_host()
        source_path = Path(source['path']) if direct else None
        if direct:
            roots = (java_saves_root(), Path(os.environ['CINTER_CRAFTMASTER_BEDROCK_SAVES_ROOT']))
            if not any(source_path.is_relative_to(root) for root in roots):
                raise RuntimeError('Direct Bedrock world is outside the configured save roots')
        report('Preparing ' + ('direct Linux world reference' if direct else 'managed Bedrock world'))
        state = manager.run_world(source['folder'], launch=False, source_world=source, **({'direct':True} if direct else {}))
        executable = 'bedrock_server.exe' if manager.target == 'win' else 'bedrock_server'
        if sha(manager.run_root / executable) != sha(manager.package / executable):
            raise RuntimeError('Managed Bedrock executable differs from the verified official package')
        alias = Path(state['active_world'])
        active = source_path if direct else alias
        say('CINTER_WORLD_SELECTED source=' + str(state['source_world']) + ' active=' + str(active))
        seeds = converted_terminal_seeds(active)
        if seeds:
            pack_version = json.loads((deploy/'bedrock_status_bridge/manifest.json').read_text('utf-8'))['header']['version']
            if tuple(pack_version)<(1,0,22):
                raise RuntimeError('Converted Terminals require CinterForge Essentials 1.0.22 or newer; rebuild/stage the Server hosting candidate and run CraftMaster Setup.')
        report('Installing Endstone, Essentials and display adapter')
        install_standalone_adapter(manager, alias, deploy, provider, launcher, evidence, **({'direct_source':source_path} if direct else {}))
        source = {**source,'converted_terminals':seeds}
        # No runtime depends on the temporary preparation directory after launch.
        from data.CinterForgeBedrockAccess import install_selected_world_pack, install_cinter_utility_pack, install_world_story_pack
        if pack_world is None:
            path = Path(source['path'])
            if path.parent.name == 'Bedrock' and path.parent.parent.name == 'CinterForge' and path.parent.parent.parent.parent == java_saves_root():
                pack_world = {'path': str(path.parent.parent.parent)}
        from lifecycle.admin_properties import apply_saved_world_properties
        report('Applying saved world settings and selected content pack')
        apply_saved_world_properties(pack_world or source,active/'level.dat')
        record, addon = selected_world_pack(pack_world or source)
        kwargs = {'direct_source':source_path} if direct else {}
        install_selected_world_pack(manager.run_root, alias, record, addon, report=say, **kwargs)
        install_world_story_pack(manager.run_root, alias, Path((pack_world or source)['path']), report=say, **kwargs)
        retire_legacy_fixture_registration(active, deploy)
        install_cinter_utility_pack(manager.run_root, alias, report=say, **kwargs)
        report('Verifying installed Essentials and pack registrations')
        verify_installed_essentials(manager.run_root, active, deploy)
    return source


class HostedDisplay:
    """One RuntimeEnv-owned display queue per existing Bedrock session."""
    def __init__(self, manager, target, archive, inventory, current, data):
        self.process = None
        self.marker = manager.run_root / '.cinter/display-io/host-runtime.json'
        self.log = None
        host = manager.run_root / '.cinter/display-runtime/host-runtime'
        if not host.is_dir():
            say('Existing Server candidate has local Terminal help only; refresh Server hosting via Setup for Atlas and IF')
            return
        # Installed management already resolved the installed RuntimeEnv launcher.
        # Standalone developer hosting retains its accepted archive contract.
        python = archive if INSTALLED_SERVERS is not None else cached_host_runtime(archive, target)
        sessions = ROOT / 'Intermediates/HostedSessions'; sessions.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix='display-', dir=sessions))
        catalog = scratch / 'world-catalog.json'; write_json(catalog, inventory)
        temp = scratch / 'tmp'; temp.mkdir()
        cache = ROOT / 'Intermediates/Cache'; cache.mkdir(parents=True, exist_ok=True)
        env = {k:v for k,v in os.environ.items() if not k.startswith(('PYTHON','DYLD_','LD_')) and k != 'VIRTUAL_ENV'}
        env.update(TMPDIR=str(temp), TMP=str(temp), TEMP=str(temp), XDG_CACHE_HOME=str(cache))
        # Standalone acquired story bytes belong to Builds, not a desktop install.
        stories = BUILDS / 'InteractiveFiction/Titles'
        self.log = LOGS.parent / 'Runtime/Hosted' / manager.app / 'display.log'
        self.log.parent.mkdir(parents=True, exist_ok=True)
        command = [str(python), '-B', '-I', str(host/'display_host.py'), '--io', str(self.marker.parent),
                   '--catalog', str(catalog), '--current', current or '', '--stories', str(stories),
                   '--town-names', str(data/'TownNames.json')]
        try:
            with self.log.open('wb') as output:
                self.process = subprocess.Popen(command, cwd=scratch, env=env, stdin=subprocess.PIPE,
                                               stdout=output, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError('Host display worker exited: ' + self.log.read_text('utf-8', errors='replace')[-4000:])
                if 'CINTERFORGE_HOST_DISPLAY_READY' in self.log.read_text('utf-8', errors='replace'):
                    write_json(self.marker, {'pid': self.process.pid})
                    say('Server RuntimeEnv Atlas and IF display worker ready: ' + str(self.log))
                    break
                time.sleep(.1)
            else: raise RuntimeError('Host display worker startup timed out: ' + str(self.log))
        except BaseException:
            self.close(); raise

    def close(self):
        self.marker.unlink(missing_ok=True)
        process, self.process = self.process, None
        if process is not None:
            if process.stdin: process.stdin.close()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired: process.kill(); process.wait()


def bedrock_startup_commands(java_world=None):
    """Apply the saved Java spawn and supported world rules through native commands."""
    commands=[]
    if java_world is not None:
        from data.CinterForgeBedrockProperties import read_java_spawn, read_java_bedrock_rules
        level=Path(java_world)/'level.dat'
        x,y,z=read_java_spawn(level)
        commands.append(f'setworldspawn {x} {y} {z}')
        try:
            rules,day=read_java_bedrock_rules(level)
        except (OSError,ValueError) as exc:
            # An optional settings import cannot prevent an otherwise playable
            # save from launching. Make the failure explicit in the host log.
            say('WARNING: Java gamerules could not be imported: '+str(exc))
        else:
            commands.extend(f'gamerule {key} {value}' for key,value in rules.items())
            if rules.get('dodaylightcycle')=='false' and day is not None:
                commands.append(f'time set {day}')
    return (*commands,'gamerule spawnradius 0')


def enforce_bedrock_startup(manager, commands, timeout=180):
    """Wait for the native console, not the report or a player login."""
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        status=manager.status()
        if not status['running']: raise RuntimeError(status.get('startup_error') or 'Bedrock exited before startup commands')
        if status.get('server_ready'):
            for command in commands:
                manager.console_command(command)
                say('Bedrock startup command submitted: '+command)
            return
        time.sleep(.2)
    raise RuntimeError('Bedrock startup console readiness timed out')


def _serve_standalone_bedrock(name: str) -> None:
    """Run the existing Endstone display adapter without a desktop Terminal."""
    import queue
    import threading
    target = native_target()
    binary, data = validate_staged(target)
    runtime_env = verified_runtime_env(target)
    say('Verified Server RuntimeEnv dependency: ' + str(runtime_env))
    manager = standalone_manager(target)
    from data.CinterForgeLifecycleBedrock import require_bedrock_eula
    require_bedrock_eula(BUILDS, target, app=manager.app, installed_servers=INSTALLED_SERVERS)
    source = prepare_bedrock_world(manager, binary, data, lambda: select_bedrock_source(manager, name, binary, data))
    startup_commands=bedrock_startup_commands(source.get('java_source'))
    log = manager._log_path()
    offset = log.stat().st_size if log.is_file() else 0
    say('Starting standalone Bedrock world ' + source['name'] + '; type stop to save and shut down')
    commands = queue.Queue()
    def read_console():
        try:
            for line in sys.stdin:
                commands.put(line.strip())
        finally:
            commands.put('stop')
    markers = {'Server started.', 'CINTERFORGE_DISPLAY_PROVIDER_READY',
               'CINTERFORGE_TERMINAL_MOUNT_READY', 'CINTERFORGE_RUNTIME_STANDALONE_READY'}
    seen = set(); tail = ''; ready = False
    decoder = codecs.getincrementaldecoder('utf-8')('replace')
    # Same Java-source association as the existing hosted Atlas.
    path = Path(source['path']); root = path.parent.parent
    if not (path.parent.name == 'Bedrock' and root.name == 'CinterForge' and root.parent.parent == java_saves_root()):
        root = manager.run_root
    inventory = hosted_world_catalog(binary, manager, source, root)
    current = next((r['id'] for r in inventory['worlds'] if r['current'] and r['edition']=='java'), '')
    display = HostedDisplay(manager, target, runtime_env, inventory, current, data)
    try:
        with hosted_runtime(runtime_env, target, data, source, binary, manager) as runtime_service:
            try:
                deadline = time.monotonic() + 180
                manager.start()
                enforce_bedrock_startup(manager,startup_commands)
                threading.Thread(target=read_console, daemon=True).start()
                while True:
                    if display.process is not None and display.process.poll() is not None:
                        raise RuntimeError('Hosted display worker exited; inspect ' + str(display.log))
                    if runtime_service.poll() is not None:
                        raise RuntimeError('Hosted RuntimeEnv Atlas exited unexpectedly')
                    if log.is_file():
                        with log.open('rb') as stream:
                            stream.seek(offset); raw = stream.read(65536); offset = stream.tell()
                        if raw:
                            output = decoder.decode(raw); print(output, end='', flush=True)
                            combined = tail + output
                            seen.update(marker for marker in markers if marker in combined)
                            tail = combined[-256:]
                    status = manager.status()
                    if not status['running']:
                        raise RuntimeError(status.get('startup_error') or 'Standalone Bedrock exited unexpectedly')
                    if not ready and seen == markers:
                        register_converted_terminals(manager,source.get('converted_terminals',[]))
                        ready = True
                        say('Standalone display startup probes passed; join from Minecraft to test real Terminal placement and input')
                    if not ready and time.monotonic() > deadline:
                        raise RuntimeError('Standalone startup readiness timed out; missing ' + ', '.join(sorted(markers - seen)))
                    try:
                        command = commands.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    if command.lower() in ('stop', '/stop', 'quit'):
                        break
                    if command:
                        manager.console_command(command)
            finally:
                manager.stop()

    finally:
        display.close()


def pack_directory(world):
    root = Path(world['path']) / 'CinterForge' / 'Packs'
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise RuntimeError('Unsafe world pack directory')
    return root


def retire_legacy_fixture_registration(world, deployment):
    # Retire only the old Bedrock fixture registration. Existing blocks and
    # gameplay remain intact, and unrelated behavior packs are untouched.
    from data.CinterForgeBedrockAccess import _atomic_json
    registry = world / 'world_behavior_packs.json'
    if not _runtime_env_regular(registry): raise RuntimeError('Missing world behavior-pack registry')
    entries = json.loads(registry.read_text('utf-8'))
    if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
        raise RuntimeError('Invalid world behavior-pack registry')
    uuid_ = json.loads((deployment / 'bedrock_testgrounds/manifest.json').read_text('utf-8'))['header']['uuid']
    remaining = [e for e in entries if e.get('pack_id') != uuid_]
    if remaining != entries: _atomic_json(registry, remaining)


def selected_world_pack(world):
    root = pack_directory(world)
    current = root / 'current.json'
    if not current.exists() and not current.is_symlink():
        return None, None
    if not _runtime_env_regular(current):
        raise RuntimeError('Unsafe current pack record')
    record = json.loads(current.read_text('utf-8'))
    if not isinstance(record, dict): raise RuntimeError('Invalid current pack record')
    name = record.get('name')
    if (record.get('schema') != 'cinterforge.terminal.current-pack.v1' or not safe_pack_name(name)
            or type(record.get('bytes')) is not int or not 0 < record['bytes'] <= 2 * 1024**3
            or not re.fullmatch(r'[0-9a-f]{64}', str(record.get('sha256')))):
        raise RuntimeError('Invalid current pack record')
    addon = root / 'Downloaded' / name / (name + '.mcaddon')
    if not _runtime_env_regular(addon) or addon.stat().st_size != record['bytes']:
        raise RuntimeError('Selected pack download unavailable')
    return record, addon


def safe_pack_name(name):
    return (isinstance(name, str) and 0 < len(name) <= 160 and name.strip() == name
            and not name.startswith('.') and not name.endswith('.')
            and not re.search(r'[\\/:*?"<>|\x00-\x1f]', name))


PACK_BETA = 'https://cinterforge.ucreg.io/cinterforge/assets/beta/'


def pack_remote(relative):
    from lifecycle.world_artifacts import public_request
    from urllib.parse import quote, urlsplit
    url = PACK_BETA + '/'.join(quote(p, safe='') for p in relative.split('/'))
    response = urllib.request.urlopen(public_request(url), timeout=90)
    actual = urlsplit(response.geturl()); expected = urlsplit(PACK_BETA)
    if actual.scheme != 'https' or actual.netloc != expected.netloc or not actual.path.startswith(expected.path):
        response.close(); raise RuntimeError('Pack redirected outside published beta Assets')
    return response


def pack_index():
    with pack_remote('index.json') as stream:
        raw = stream.read(32 * 1024**2 + 1)
    if len(raw) > 32 * 1024**2:
        raise RuntimeError('Published Assets index too large')
    doc = json.loads(raw)
    if doc.get('schema') != 'cinterforge.assets-files.v1' or not isinstance(doc.get('files'), dict):
        raise RuntimeError('Invalid published Assets index')
    return doc['files']


def available_packs(*, remote=False):
    root = BUILDS / 'Assets/MCAddons'
    rows = {}
    if root.is_dir() and not any(p.is_symlink() for p in (root, *root.parents)):
        for folder in root.iterdir():
            addon = folder / (folder.name + '.mcaddon')
            if safe_pack_name(folder.name) and not folder.is_symlink() and _runtime_env_regular(addon):
                rows[folder.name] = {'name': folder.name, 'source': 'local'}
    if remote or not rows:
        for relative in pack_index():
            parts = relative.split('/')
            if len(parts) == 3 and parts[0] == 'MCAddons' and safe_pack_name(parts[1]) and parts[2] == parts[1] + '.mcaddon':
                rows.setdefault(parts[1], {'name': parts[1], 'source': 'beta'})
    return sorted(rows.values(), key=lambda r: r['name'].casefold())


def set_world_pack(world, name):
    from data.CinterForgeBedrockAccess import install_selected_world_pack
    root = pack_directory(world)
    current = root / 'current.json'
    if current.is_symlink(): raise RuntimeError('Unsafe current pack record')
    if name is None:
        current.unlink(missing_ok=True); return
    if not safe_pack_name(name):
        raise ValueError('Invalid pack name')
    local = BUILDS / 'Assets/MCAddons' / name / (name + '.mcaddon')
    relative = 'MCAddons/' + name + '/' + name + '.mcaddon'
    expected = None
    if _runtime_env_regular(local) and not any(p.is_symlink() for p in local.parents):
        stream = local.open('rb'); origin = 'local'
    else:
        expected = pack_index().get(relative)
        if (not isinstance(expected, dict) or type(expected.get('bytes')) is not int
                or not 0 < expected['bytes'] <= 2 * 1024**3
                or not re.fullmatch(r'[0-9a-f]{64}', str(expected.get('sha256')))):
            raise RuntimeError('Pack missing from verified beta index')
        stream = pack_remote(relative); origin = 'beta'
    directory = root / 'Downloaded' / name
    try:
        if any(p.is_symlink() for p in (directory, *directory.parents)):
            raise RuntimeError('Unsafe pack destination')
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, prefix='pack-', delete=False) as output:
            pending = Path(output.name)
            size = 0; digest = hashlib.sha256()
            try:
                for chunk in iter(lambda: stream.read(1024**2), b''):
                    size += len(chunk)
                    if size > 2 * 1024**3: raise RuntimeError('Pack exceeds 2 GiB')
                    digest.update(chunk); output.write(chunk)
                output.flush(); os.fsync(output.fileno())
            except BaseException:
                output.close(); pending.unlink(missing_ok=True); raise
        try:
            record = {'schema': 'cinterforge.terminal.current-pack.v1', 'name': name, 'source': origin,
                      'bytes': size, 'sha256': digest.hexdigest()}
            if not size or expected and (size != expected['bytes'] or record['sha256'] != expected['sha256']):
                raise RuntimeError('Pack failed beta index verification')
            # Exercise the actual existing installer against disposable directories:
            # verifies ZIP paths, modules, declared scripts and behavior closure.
            with tempfile.TemporaryDirectory(prefix='pack-check-', dir=ROOT) as temp:
                check = Path(temp); world_check = check / 'worlds' / 'world'; world_check.mkdir(parents=True)
                install_selected_world_pack(check, world_check, record, pending, report=say)
            destination = directory / (name + '.mcaddon')
            if destination.is_symlink(): raise RuntimeError('Unsafe pack destination')
            # Commit selected archive, then atomically write the existing selection receipt.
            os.replace(pending, destination)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root, prefix='current-', delete=False) as receipt:
                receipt_path = Path(receipt.name)
                json.dump(record, receipt, indent=2); receipt.flush(); os.fsync(receipt.fileno())
            try: os.replace(receipt_path, current)
            finally: receipt_path.unlink(missing_ok=True)
        finally:
            pending.unlink(missing_ok=True)
    finally:
        stream.close()


class CraftMasterManagement:
    """One foreground owner for the real staged report and two game processes."""
    def __init__(self, target, binary, data, manager):
        import threading
        self.target, self.binary, self.data, self.manager = target, binary, data, manager
        self.java_root = INSTALLED_SERVERS / 'Java' if INSTALLED_SERVERS is not None else ROOT / 'Server/Java'
        self.lock = threading.RLock()
        self.discord_lock = threading.RLock()
        self.discord_sync_stop = None
        self.java = None; self.java_log = None; self.java_key = None
        self.java_profile_session = None; self.java_profile_online = False
        self.service_log = None
        self.bedrock_key = None; self.bedrock_offset = 0; self.bedrock_started = 0
        self.bedrock_npc = None; self.bedrock_npc_offset = 0
        self.bedrock_attempt_offset = None; self.bedrock_start_stage = None
        self.bedrock_launch_error = None
        self.display = None
        self.bedrock_markers = set(); self.java_ready = False
        self.comms_last = None
        self.rows = {}; self.selected = manager._world_settings().get('management_selected')
        self.preview = None; self.closing = False
        self.background_update = None
        from lifecycle.host_resources import HostResources
        self.resources = HostResources(java_saves_root, self.resource_pids)
        from lifecycle.admin_players import Players
        self.players = Players(self, ROOT)
        from lifecycle.story_sessions import Sessions
        from data.craftu_construct import authored_projects_root
        self.story_sessions = Sessions(authored_projects_root(REPO, BUILDS),
                                       ROOT / "Intermediates/StorySessions",
                                       lambda: story_runtime(self.target))

    def server_logs(self, source):
        from lifecycle.server_logs import tail
        # Only managed, internally selected paths. Never accept a filename from
        # the browser or acquire locks held by a long-running server operation.
        display = self.display
        paths = {'management': self.service_log, 'java': self.java_log,
                 'bedrock': self.manager._log_path(), 'bedrock-install': self.manager.install_log,
                 'display': display.log if display else None}
        if source not in paths: raise ValueError('Unknown log source')
        if source == 'bedrock':
            return {'source': source, **tail(paths[source], since=self.bedrock_attempt_offset),
                    'startup_stage': self.bedrock_start_stage, 'startup_error': self.bedrock_launch_error}
        return {'source': source, **tail(paths[source])}

    def resource_pids(self):
        # Do not take the management operation lock: conversion can run for minutes.
        java = self.java
        java_pid = java.pid if java is not None and java.poll() is None else 0
        # Bedrock can hold its own lock during preparation/shutdown. Don't make
        # host CPU/RAM sampling wait for it. Observe the existing owned PID only.
        bedrock_pid = None
        if self.manager._lock.acquire(blocking=False):
            try:
                pid, _, _ = self.manager._live_session_locked()
                # macOS hosts a guest; launcher RSS is not guest RAM.
                bedrock_pid = (None if self.target == 'mac' else pid) if pid else 0
            finally:
                self.manager._lock.release()
        return {'java':java_pid,'bedrock':bedrock_pid}

    def gallery(self, relative):
        # Serve only authored gallery resources, never host paths or executable
        # add-ons. Gallery documents run in a sandbox without same-origin privileges.
        parts = relative.split('/')
        if any(not safe_pack_name(part) for part in parts):
            raise ValueError('Invalid gallery path')
        suffix = Path(relative).suffix.lower()
        types = {'.html': 'text/html', '.htm': 'text/html', '.js': 'text/javascript',
                 '.css': 'text/css', '.json': 'application/json', '.png': 'image/png',
                 '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
                 '.glb': 'model/gltf-binary', '.gltf': 'model/gltf+json', '.bin': 'application/octet-stream'}
        if suffix not in types: raise ValueError('Unsupported gallery resource')
        path = BUILDS / 'Assets/MCAddons' / relative
        maximum = 64 * 1024**2
        if _runtime_env_regular(path) and not any(p.is_symlink() for p in path.parents):
            if path.stat().st_size > maximum: raise ValueError('Oversized gallery resource')
            body = path.read_bytes()
        else:
            name = 'MCAddons/' + relative
            expected = pack_index().get(name)
            if not isinstance(expected, dict) or type(expected.get('bytes')) is not int or not 0 <= expected['bytes'] <= maximum:
                raise ValueError('Gallery resource not in beta manifest')
            with pack_remote(name) as stream: body = stream.read(expected['bytes'] + 1)
            if len(body) != expected['bytes'] or hashlib.sha256(body).hexdigest() != expected.get('sha256'):
                raise RuntimeError('Gallery resource failed verification')
            # Keep missing verified gallery resources in the existing library;
            # do not overwrite authored local content.
            if not any(p.is_symlink() for p in (path, *path.parents)):
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=path.parent, prefix='gallery-', delete=False) as pending:
                    pending.write(body); cached = Path(pending.name)
                try:
                    if not path.exists(): os.link(cached, path)
                except FileExistsError: pass
                finally: cached.unlink(missing_ok=True)
        return body, types[suffix]

    def refresh(self):
        catalog = hosted_world_catalog(self.binary, self.manager, None, self.preview.root)
        self.rows = {r['id']: r for r in catalog['worlds']}
        if self.selected not in self.rows:
            self.selected = None
        self.preview.replace_management_catalog(catalog)

    def java_status(self):
        if self.java is None: return 'stopped'
        code = self.java.poll()
        if code is not None: return 'stopped' if code == 0 else 'failed'
        try:
            with self.java_log.open('rb') as f:
                f.seek(max(0, f.seek(0, 2) - 512 * 1024)); tail = f.read()
            if b'Done (' in tail and b'For help' in tail: self.java_ready = True
        except OSError: pass
        return 'running' if self.java_ready else 'starting'

    def bedrock_status(self):
        if self.bedrock_start_stage is not None:
            return 'starting'
        state = self.manager.status()
        if not state['running']: return 'failed' if self.bedrock_key else 'stopped'
        if state.get('externally_managed') and not self.bedrock_key: return 'external'
        try:
            with self.manager._log_path().open('rb') as f:
                f.seek(max(self.bedrock_offset, f.seek(0, 2) - 512 * 1024)); raw = f.read()
            self.bedrock_markers.update(m for m in ('Server started.', 'CINTERFORGE_DISPLAY_PROVIDER_READY',
                'CINTERFORGE_TERMINAL_MOUNT_READY', 'CINTERFORGE_RUNTIME_STANDALONE_READY',
                'CINTERFORGE_MC_STATUS_BRIDGE_READY', 'CINTERFORGE_NATIVE_COMMANDS_REGISTERED') if m.encode() in raw)
            for match in re.finditer(rb'CINTERFORGE_MC_STATUS:(\{[^\r\n]{1,2048}\})', raw):
                try: event = json.loads(match.group(1))
                except (ValueError, UnicodeError): continue
                if isinstance(event, dict) and event.get('type') == 'status' and all(isinstance(event.get(k), str) for k in ('sender','message')):
                    self.comms_last = {'sender':event['sender'][:32], 'message':event['message'][:240]}
        except OSError: pass
        required = {'Server started.', 'CINTERFORGE_DISPLAY_PROVIDER_READY',
                    'CINTERFORGE_TERMINAL_MOUNT_READY', 'CINTERFORGE_RUNTIME_STANDALONE_READY'}
        if required <= self.bedrock_markers:
            pending = getattr(self,'converted_terminals_pending',[])
            if pending:
                register_converted_terminals(self.manager,pending)
                self.converted_terminals_pending=[]
            return 'running'
        return 'starting' 

    def wait_bedrock_log(self, offset, marker, *, failure=None, timeout=45):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.manager.status()['running']: raise RuntimeError('Bedrock stopped during request')
            with self.manager._log_path().open('rb') as f:
                f.seek(offset); raw = f.read(2 * 1024**2).decode('utf-8', 'replace')
            if failure and failure in raw:
                raise RuntimeError(raw.split(failure,1)[1].splitlines()[0])
            if marker in raw:
                return raw.split(marker,1)[1]
            time.sleep(.2)
        raise RuntimeError('Bedrock did not confirm ' + marker + '; inspect server log')

    def test_comms(self):
        if self.bedrock_status() != 'running' or not self.bedrock_key:
            raise RuntimeError('Start Bedrock before testing communications')
        offset = self.manager._log_path().stat().st_size
        self.manager.console_command('scriptevent cinter:status CraftMaster communications test')
        self.wait_bedrock_log(offset, 'CINTERFORGE_MC_STATUS:{"type":"status","sender":"World","message":"CraftMaster communications test"}', timeout=15)
        self.comms_last = {'sender':'World', 'message':'CraftMaster communications test'}

    def inventory(self):
        row = self.rows.get(self.selected)
        pack = None; pack_error = None
        if row:
            try: pack = (selected_world_pack(row)[0] or {}).get('name')
            except (OSError, ValueError, RuntimeError): pack_error = 'Current pack record or download invalid'
        java = self.java_status(); bedrock = self.bedrock_status()
        active = bedrock == 'running' and self.bedrock_key == self.selected
        ports={'java':25565,'bedrock':19132}
        if not os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'):
            try:
                from lifecycle.admin_properties import _read_java, _java_lines
                if row and row['edition']=='java':
                    java_props=dict((k,v) for k,v,_ in _java_lines(_read_java(self.players._java_root(row)/'server.properties')) if k)
                    ports['java']=int(java_props.get('server-port',25565))
                native=self.manager.status().get('server_configuration',{})
                ports['bedrock']=int(native.get('server-port',19132))
            except (OSError,ValueError,TypeError,AttributeError): pass
        deployed=bool(os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'))
        sync_targets=[]; publication_channels=[]
        if row and row['edition']=='java' and not deployed:
            try:
                from lifecycle.deployment import targets
                approved=next((e for e in published_world_inventory().values() if e['folder']==Path(row['path']).name),None)
                sync_targets=sorted(targets())
                if approved:
                    publication_channels=approved['channels']
            except (OSError,ValueError,TypeError): pass
        return {'selected': self.selected, 'current_world': row['name'] if row else None,
                'hosted_deployment':deployed,'sync_targets':sync_targets,'publication_channels':publication_channels,
                'current_pack': pack, 'pack_error': pack_error, 'java_status': java, 'bedrock_status': bedrock,
                'direct_bedrock': direct_bedrock_host(),
                'world_push_guard': True, 'java_world_id': self.java_key, 'bedrock_world_id': self.bedrock_key,
                'bedrock_update': self.background_update.state() if self.background_update else None,
                'server_ports': ports,
                'server_addresses': {'java': os.environ['CINTER_DEPLOY_PUBLIC_HOST']+':25565',
                                     'bedrock': os.environ['CINTER_DEPLOY_PUBLIC_HOST']+':19132'}
                                     if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') else {},
                'comms_ready': active and 'CINTERFORGE_MC_STATUS_BRIDGE_READY' in self.bedrock_markers,
                'native_commands_ready': active and 'CINTERFORGE_NATIVE_COMMANDS_REGISTERED' in self.bedrock_markers,
                'comms_last': self.comms_last if active else None,
                'running': java in ('running','starting') or bedrock in ('running','starting','external')}

    def require_stopped(self):
        if self.inventory()['running'] or self.java_status() == 'failed' or self.bedrock_status() == 'failed':
            raise RuntimeError('Stop both Minecraft servers before changing worlds, packs or converting')

    def world(self, key=None):
        row = self.rows.get(key if key is not None else self.selected)
        if not row or not _runtime_env_regular(Path(row['path']) / 'level.dat') or any(p.is_symlink() for p in (Path(row['path']), *Path(row['path']).parents)):
            raise ValueError('Select an available world first')
        return row

    def world_discord(self, key=None, settings=None):
        """Read or update public Discord connection metadata, not credentials.

        Stored with the canonical world so world save/push/pull preserves it.
        This operation does not modify Minecraft data or stop either server.
        """
        row = self.world(key)
        folder = Path(row['path']) / 'CinterForge'
        path = folder / 'Discord.json'
        fields = ('server', 'text_channel', 'voice_channel', 'invite_url', 'server_id', 'text_channel_id', 'voice_channel_id')
        empty = dict.fromkeys(fields, '')
        defaults = {'server': 'CinterForge Internal', 'text_channel': 'minecraft-comms',
                    'voice_channel': 'minecraft-voice', 'invite_url': '', 'server_id': '',
                    'text_channel_id': '', 'voice_channel_id': ''}

        def normalize(values):
            if not isinstance(values, dict) or set(values) - set(fields):
                raise ValueError('Specify Discord server, text channel, voice channel and invite URL')
            result = dict(empty)
            for field in fields:
                value = values.get(field, '')
                if not isinstance(value, str):
                    raise ValueError('Discord values must be strings')
                if field.endswith('_id') and value and (not re.fullmatch(r'[1-9][0-9]{16,19}', value) or int(value) >= 2**64):
                    raise ValueError('Discord IDs must be valid numeric snowflakes')
                result[field] = value
            if (result['text_channel_id'] or result['voice_channel_id']) and not result['server_id']:
                raise ValueError('Discord server ID is required with channel IDs')
            return result

        with self.discord_lock:
            if folder.is_symlink() or path.is_symlink():
                raise ValueError('Unsafe Discord settings path')
            if settings is not None:
                values = normalize(settings)
                write_json(path, values)
            elif path.is_file():
                values = normalize(json.loads(path.read_text('utf-8')))
            else:
                values = defaults
        if settings is None:
            return {'current_world': row['name'], **values}
        return values

    def start_java(self, row):
        if row['edition'] != 'java': raise ValueError('Java requires a Java world')
        if self.java_status() in ('running','starting'): return
        # Open the real Java console log before preflight, so a failed request
        # never leaves the user with an empty console and an unexplained error.
        from lifecycle.server_logs import append
        LOGS.mkdir(parents=True, exist_ok=True)
        self.java_log = LOGS.parent / 'Runtime/java.log'
        self.java_log.parent.mkdir(parents=True, exist_ok=True)
        self.java_log.write_text('', encoding='utf-8')
        append(self.java_log, 'Start Java requested: ' + row['name'])
        try:
            self._launch_java(row)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
            append(self.java_log, 'START FAILED: ' + str(error))
            say('Managed Java startup failed: ' + str(error))
            raise

    def _launch_java(self, row):
        from lifecycle.server_logs import append
        world = Path(row['path'])
        from lifecycle.world_artifacts import require_closed_java_save
        require_closed_java_save(world)
        root = self.java_root; _, arch = java_runtime.native_target()
        installed = INSTALLED_SERVERS is not None
        if installed and not minecraft_data.java_eula_accepted(root):
            raise RuntimeError(f'Java EULA receipt missing or invalid: {root / "eula-acceptance.json"}. Run java install in Terminal to review the EULA and install it.')
        try:
            prepared = java_runtime.launch_runtime(root, minecraft_data, target=self.target, arch=arch,
                setup_mac_builds=BUILDS if self.target == 'mac' and not installed else None)
            if installed and not all(path.is_file() for path in prepared):
                raise FileNotFoundError('Missing installed Java executable or server JAR')
        except (FileNotFoundError, KeyError, ValueError, TypeError) as error:
            if installed:
                raise RuntimeError('Installed Java runtime is incomplete; run java install in Terminal.') from error
            raise
        extra = ['--memory-mib', os.environ.get('CINTER_DEPLOY_JAVA_MEMORY_MIB','2048'), '--managed-console']
        binding_path = world/'CinterForge/WorldDesign.json'
        if binding_path.is_file():
            try: extra.extend(('--story-python', str(story_runtime(self.target))))
            except (OSError, ValueError, RuntimeError, KeyError) as error:
                message = 'Live Story runtime unavailable; Java remains launchable: ' + str(error)
                append(self.java_log, message)
                say(message)
        selected_project = self.manager._world_settings().get('management_story_projects', {}).get(row['id'])
        if selected_project:
            # A moved/stale authoring folder is not a Java hosting dependency.
            # Omit the override; the controller can use the bundled bound Story.
            try:
                from data.craftu_construct import story_project
                project = Path(selected_project)
                binding = json.loads(binding_path.read_text('utf-8'))
                if project.name != binding.get('story_id') or story_project(project.name, REPO, self.data, project.parent) != project:
                    raise ValueError('Authoring project differs from the world binding; attach again')
                extra.extend(('--projects-root', str(project.parent)))
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError) as error:
                message = 'Story project override unavailable; Java remains launchable: ' + str(error)
                append(self.java_log, message)
                say(message)
        command = java_runtime.controller_command(self.binary, self.data, root, world, 'serve',
            prepared=prepared, extra=tuple(extra))
        self.players.apply(row,'java')
        # Record the effective online-mode policy at the actual owned launch.
        # Do not infer identity from the mutable properties of a running game.
        from lifecycle.admin_properties import _java_lines, _read_java
        props=dict((k,v) for k,v,_ in _java_lines(_read_java(self.players._java_root(row)/'server.properties')) if k)
        self.java_profile_online=props.get('online-mode','').strip().lower()=='true'
        self.java_profile_session=uuid.uuid4().hex
        with self.java_log.open('ab') as log:
            self.java = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=(os.name != 'nt'))
        self.java_key = row['id']; self.java_ready = False
        say('Managed Java log: ' + str(self.java_log))

    def stop_java(self):
        if self.java is not None:
            if self.java.poll() is None:
                self.java.stdin.write(b'stop\n'); self.java.stdin.flush()
                try: self.java.wait(timeout=180)
                except subprocess.TimeoutExpired as exc: raise RuntimeError('Java did not finish saving; conversion blocked') from exc
            if self.java.returncode != 0: raise RuntimeError('Java did not exit cleanly; inspect the server log')
            self.players.observe()
            self.players.capture(self.rows.get(self.java_key),'java')
            self.java.stdin.close(); self.java = None; self.java_key = None

    def _bedrock_progress(self, message):
        from lifecycle.server_logs import append
        self.bedrock_start_stage = message
        say('Bedrock startup: ' + message)
        return append(self.manager._log_path(), message)

    def _bedrock_conversion_progress(self, message):
        """Mirror manual conversion milestones in the live Bedrock console."""
        from lifecycle.server_logs import append
        say(message)
        try: append(self.manager._log_path(), message)
        except (OSError, TypeError) as exc: say('Bedrock conversion diagnostic unavailable: ' + str(exc))

    def start_bedrock(self, row):
        if self.manager.status()['running']:
            if self.bedrock_key == row['id']: return
            raise RuntimeError('Bedrock is already running outside this selection')
        # Record the attempt before any dependency/world preparation. BDS does
        # not open its console until much later; showing the previous run here
        # hides every early failure. No change to the playable save contract.
        self.bedrock_launch_error = None
        self.bedrock_attempt_offset = None
        self.bedrock_start_stage = None
        try:
            self.bedrock_attempt_offset = self._bedrock_progress('Start requested: ' + row['name'])
            self._bedrock_progress('Verifying Server RuntimeEnv')
            archive = (installed_story_runtime(self.target) if INSTALLED_SERVERS is not None
                       else verified_runtime_env(self.target))
            self._bedrock_progress('Reading world spawn and saved player access policy')
            startup_commands=bedrock_startup_commands(row['path'] if row['edition']=='java' else None)
            self.players.before_bedrock_prepare(row)
            self._launch_bedrock(row, archive, startup_commands)
        except BaseException as exc:
            stage = self.bedrock_start_stage or 'initialization'
            self.bedrock_launch_error = f'{stage}: {type(exc).__name__}: {exc}'
            try: self._bedrock_progress('START FAILED: ' + self.bedrock_launch_error)
            except OSError as log_exc: say('Bedrock diagnostic write failed: ' + str(log_exc))
            raise
        finally:
            self.bedrock_start_stage = None

    def _launch_bedrock(self, row, archive, startup_commands):
        def source():
            path = Path(row['path'])
            if row['edition'] == 'bedrock':
                return {'path': str(path), 'name': row['name'], 'folder': path.name, 'root': str(path.parent)}
            export = row['export']; root = path / 'CinterForge'
            if not export: raise RuntimeError('Java export name unavailable')
            # All platforms resolve the playable save independently of Atlas.
            # Preserve existing gameplay; prepare_bedrock_world selects direct
            # Linux hosting or the existing managed-copy path for this platform.
            path = direct_converted_world(root/'Worlds'/export/(export+'.mcworld'), export, compare_archive=False)
            return {'path': str(path), 'name': export, 'folder': path.name, 'root': str(path.parent)}
        prepared = prepare_bedrock_world(self.manager, self.binary, self.data, source, pack_world=row, report=self._bedrock_progress)
        self._bedrock_progress('Applying saved Bedrock player access policy')
        self.players.apply(row,'bedrock')
        self.converted_terminals_pending = prepared.get('converted_terminals',[])
        self._bedrock_progress('Starting host display worker')
        self.display = HostedDisplay(self.manager, self.target, archive,
                                     {'worlds':list(self.rows.values())},
                                     row['id'] if row['edition']=='java' else '', self.data)
        self.bedrock_key = row['id']
        self.bedrock_markers = set(); self.bedrock_started = time.monotonic()
        self.comms_last = None
        try:
            self._bedrock_progress('Launching native Bedrock server')
            log = self.manager._log_path(); self.bedrock_offset = log.stat().st_size if log.is_file() else 0
            self.manager.start()
            self._bedrock_progress('Waiting for native Bedrock console readiness')
            enforce_bedrock_startup(self.manager,startup_commands)
            self._bedrock_progress('Native console ready; startup commands submitted')
            if row['edition']=='java':
                try:
                    from lifecycle.npc_ui import NativeNpcHost, BedrockNpcAdapter, event_volumes, arcade_bindings
                    from lifecycle.story_sessions import catalog_rows
                    from data.craftu_construct import story_project
                    world = Path(row['path'])
                    binding = json.loads((world/'CinterForge/WorldDesign.json').read_text('utf-8'))
                    selected = self.manager._world_settings().get('management_story_projects', {}).get(row['id'])
                    project = story_project(binding['story_id'],REPO,self.data,Path(selected).parent if selected else None)
                    adapter = BedrockNpcAdapter(self.manager,self.data)
                    self.bedrock_npc = NativeNpcHost(world,project,self.data,story_runtime(self.target),'bedrock',adapter)
                    self.bedrock_npc_offset = self.manager._log_path().stat().st_size
                    from data.world_authoring import design_binding
                    origin=design_binding(world,project.name)
                    declared,fallback,volumes=event_volumes(project,origin)
                    if declared and origin is None:
                        self._bedrock_progress('Story volume configuration has no construction origin for '+project.name+'; bounded Places are unavailable until the Java world is constructed and bound')
                    self._bedrock_progress(f'Story spatial configuration: story={project.name} origin={origin!r} declared={len(declared)} configured={len(volumes)} fallback={fallback!r}')
                    arcades=arcade_bindings(project,origin)
                    adapter.send('config',{'story':project.name,'people':[],'fallback':fallback})
                    for action,field,items in [('people','people',list(catalog_rows(project,'people'))),('volumes','volumes',volumes),('arcades','arcades',arcades)]:
                        batch=[]
                        for item in items:
                            if batch and len(json.dumps({field:batch+[item]},ensure_ascii=True))>1500:
                                adapter.send(action,{field:batch});batch=[]
                            batch.append(item)
                        if batch:adapter.send(action,{field:batch})
                    adapter.send('ready',{'volume_count':len(volumes)})
                    self.bedrock_npc.emit('server_started')
                    self.bedrock_npc.refresh_scoreboard('Started')
                    self._bedrock_progress('Native Story configuration acknowledged: '+project.name)
                except (OSError,ValueError,RuntimeError,KeyError,ImportError) as error:
                    if self.bedrock_npc is not None: self.bedrock_npc.close(); self.bedrock_npc=None
                    self._bedrock_progress('Live Story NPCs unavailable; Bedrock remains running: '+str(error))
        except BaseException:
            # Keep the original exception even if cleanup also fails. Never
            # discard the owner of a still-running world or force-stop it.
            try:
                if self.manager.status()['running']: self.manager.stop(graceful_only=True)
                if not self.manager.status()['running']:
                    self.display.close(); self.display = None; self.bedrock_key = None
            except Exception as cleanup:
                say('Bedrock launch cleanup failed: ' + str(cleanup))
            raise

    def tick_bedrock_npcs(self):
        if self.bedrock_npc is not None:
            from lifecycle.npc_ui import bedrock_poll_npcs
            self.bedrock_npc_offset = bedrock_poll_npcs(self.bedrock_npc,self.manager._log_path(),self.bedrock_npc_offset)

    def stop_bedrock(self):
        if self.bedrock_npc is not None:
            if self.manager.status()['running']:self.bedrock_npc.emit('server_stopping')
            self.bedrock_npc.close(); self.bedrock_npc=None
        if self.manager.status()['running']:
            if not self.bedrock_key: raise RuntimeError('External Bedrock session must be stopped by its owner')
            if self.manager.stop(graceful_only=True)['running']: raise RuntimeError('Bedrock has not stopped')
            self.players.observe()
            self.players.capture(self.rows.get(self.bedrock_key),'bedrock')
        elif self.bedrock_key:
            if self.display: self.display.close(); self.display = None
            raise RuntimeError('Bedrock exited unexpectedly; inspect its log before restarting management')
        if self.display: self.display.close(); self.display = None
        self.bedrock_key = None
        self.converted_terminals_pending = []

    def scan_running_java(self, row, *, map_only=False, update=None):
        """The managed Java owner flushes, disables saving, scans, then restores saving.

        Background load spikes cancel the native pass rather than suspending it
        while autosaving is disabled. The controller confirms restoration before
        management releases its world-transfer lock.
        """
        if self.java_status() != 'running' or self.java_key != row['id']:
            raise RuntimeError('Java must finish starting before scanning')
        request = uuid.uuid4().hex
        mode = 'map' if map_only else 'bedrock'
        offset = self.java_log.stat().st_size
        self.java.stdin.write(f'cinter:scan {request} {mode}\n'.encode('ascii'))
        self.java.stdin.flush()
        marker = '[CraftMaster Java] CINTER_JAVA_SCAN ' + request + ' '
        cancel_sent = False
        next_sample = 0.0
        while self.java.poll() is None:
            with self.java_log.open('rb') as stream:
                stream.seek(offset)
                # Read only complete lines; do not re-read an enormous log every poll.
                while True:
                    line = stream.readline()
                    if not line or not line.endswith(b'\n'):
                        break
                    offset = stream.tell()
                    text = line.decode('utf-8', errors='replace').rstrip('\r\n')
                    if text.startswith(marker):
                        result = text[len(marker):]
                        if result == 'OK': return
                        raise RuntimeError(result.removeprefix('ERROR '))
            if update is not None and not cancel_sent:
                now = time.monotonic()
                cancelled = update.cancel.is_set()
                if not update.force.is_set() and now >= next_sample:
                    next_sample = now + update.policy['sample_interval_seconds']
                    reason = update.capacity_reason(starting=False)
                    if reason:
                        cancelled = True
                        update.set_phase('waiting', 'Yielding and restoring Java autosaving: ' + reason)
                if cancelled:
                    self.java.stdin.write(f'cinter:scan_cancel {request}\n'.encode('ascii'))
                    self.java.stdin.flush()
                    cancel_sent = True
            time.sleep(.25)
        raise RuntimeError('Java exited before confirming scan and autosave restoration')

    def convert_archive(self, row, *, map_only=False, update=None):
        if row['edition'] != 'java' or not row['export']:
            raise ValueError('Select a Java world to convert')
        world = Path(row['path'])
        if self.java_key is not None and self.java_key == row.get('id'):
            self.scan_running_java(row, map_only=map_only, update=update)
            return verify_converted_world(world/'CinterForge/Maps',world/'CinterForge/Worlds',
                world.name,row['export'],row['dimensions'],data=self.data,map_only=map_only)
        # A different Java world may be running; leave that server untouched.
        from data.preview import locked_java_save
        with locked_java_save(world):
            return convert_selected_world(self.binary,self.data,world,row['dimensions'],row['export'],
                                          source_locked=True,map_only=map_only)

    def convert(self, row, *, replace_gameplay=False):
        """Closed-world/direct callers retain the existing deployment contract."""
        result = self.convert_archive(row)
        return self.deploy_conversion(row, result, replace_gameplay=replace_gameplay)

    def deploy_conversion(self, row, result, *, replace_gameplay=False):
        # Native saves and logical Story sessions have different storage roots.
        # An explicit replacement must reset both, only for the bound Story
        # and Bedrock edition. Do not touch Java, other Stories or collections.
        state = None
        if replace_gameplay:
            from data.world_authoring import binding_path
            world = Path(row['path'])
            binding = binding_path(world)
            if binding.exists():
                story = json.loads(binding.read_text('utf-8'))['story_id']
                if not isinstance(story, str) or not re.fullmatch(r'STORY-[A-Za-z0-9_-]{1,121}', story):
                    raise ValueError('Invalid bound Story ID for Bedrock gameplay reset')
                state = world/'CinterForge/StorySessions'/story/'bedrock'
                if any(p.is_symlink() for p in (state, *state.parents)) or (state.exists() and not state.is_dir()):
                    raise ValueError('Unsafe Bedrock Story session reset path: '+str(state))
        message = self._deploy_conversion(row, result, replace_gameplay=replace_gameplay)
        if state is not None:
            if state.exists():
                shutil.rmtree(state)
            say('Bedrock Story sessions reset: '+story+' (all players)')
            message += ' Bedrock Story sessions reset for all players.'
        return message

    def _deploy_conversion(self, row, result, *, replace_gameplay=False):
        world = Path(row['path']); export = row['export']
        cache = world / 'CinterForge/Bedrock' / export
        if direct_bedrock_host():
            archive = Path(result['mcworld'])
            if cache.exists() or cache.is_symlink():
                direct_converted_world(archive,export)  # ownership/closure check, no writes
                from data.CinterForgeBedrockAccess import direct_world_references, managed_world_target
                for alias in direct_world_references(self.manager.run_root, cache):
                    if alias.is_symlink():
                        managed_world_target(self.manager.run_root, alias, direct_source=cache)
                    elif alias.exists():
                        raise RuntimeError('Independent Bedrock save exists; preserve and reconcile it first: '+str(alias))
                if not replace_gameplay:
                    return 'Java conversion updated; playable Bedrock save unchanged. Explicitly deploy to replace gameplay.'
                backups=java_saves_root()/'CinterForge'/'Backups'
                if any(p.is_symlink() for p in (backups,*backups.parents)):
                    raise RuntimeError('Unsafe Bedrock backup location')
                backups.mkdir(parents=True,exist_ok=True)
                previous=backups/(world.name+'-Bedrock-'+uuid.uuid4().hex)
                cache.rename(previous)
                try: install_converted_bedrock_world(archive,export)
                except BaseException:
                    if not cache.exists(): previous.rename(cache)
                    raise
                return 'New Java conversion deployed directly to Bedrock; previous playable save retained at '+str(previous)
            install_converted_bedrock_world(archive,export)
            return 'Java conversion deployed directly to Bedrock.'
        backup = None
        if cache.exists():
            marker = cache / 'cinter-craftmaster-world.json'
            if not _runtime_env_regular(marker) or any(p.is_symlink() for p in (cache, *cache.parents)):
                raise RuntimeError('Unowned converted Bedrock cache; preserve it')
            receipt = json.loads(marker.read_text('utf-8'))
            if (receipt.get('schema') != 'cinterforge.terminal.craftmaster-world.v1' or
                    receipt.get('source') != str(world.resolve()) or receipt.get('world') != export):
                raise RuntimeError('Converted cache belongs to another source')
            if receipt.get('archive_sha256') != sha(Path(result['mcworld'])):
                backup = cache.with_name('world-backup-' + uuid.uuid4().hex); cache.rename(backup)
        # A gameplay reset must extract the archive, not trust the mutable
        # unpacked world just because its original archive receipt matches.
        try: converted = install_converted_bedrock_world(Path(result['mcworld']), export, fresh=replace_gameplay)
        except BaseException:
            if backup and not cache.exists(): backup.rename(cache)
            raise
        if backup:
            shutil.rmtree(backup)
        if replace_gameplay:
            # Use the existing manager's source identity and copy routine. The
            # operator explicitly requested replacement; retain the old save
            # only until the atomic copy succeeds.
            key = hashlib.sha256(str(converted).encode('utf-8')).hexdigest()[:12]
            destination = self.manager.run_root / 'worlds' / ('CinterForge-' + key)
            if destination.exists() or destination.is_symlink():
                if (any(p.is_symlink() for p in (destination, *destination.parents)) or
                        not (destination / 'level.dat').is_file() or not (destination / 'db').is_dir()):
                    raise RuntimeError('Managed Bedrock world is not a safe complete save')
                saved = destination.with_name('world-backup-' + uuid.uuid4().hex)
                destination.rename(saved)
                try: self.manager._safe_world_copy(converted, destination)
                except BaseException:
                    if not destination.exists(): saved.rename(destination)
                    raise
                shutil.rmtree(saved)
                return 'Conversion updated and Bedrock gameplay replaced from Java; previous Bedrock save removed.'
        return ('Conversion updated; fresh Bedrock gameplay ready.' if replace_gameplay else
                'Conversion updated; existing Bedrock gameplay save preserved (not merged or replaced).')

    def convert_and_resume(self, row, *, replace_gameplay=False, automatic=False, reuse_archive=False, map_only=False):
        """Convert without disconnecting Java; stop only a Bedrock save being replaced."""
        if row['edition'] != 'java' or not row['export']:
            raise ValueError('Select a Java world to convert')
        update = self.background_update if automatic else None
        live = None
        stopped_bedrock = False
        failure = None
        message = ''
        try:
            if not reuse_archive:
                live = self.preview.begin_live_conversion(row)
                result = self.convert_archive(row, map_only=map_only, update=update)
            else:
                world = Path(row['path'])
                result = verify_converted_world(world/'CinterForge/Maps', world/'CinterForge/Worlds',
                                                world.name, row['export'], row['dimensions'], data=self.data)
            # Automatic conversion never alters a playable Bedrock save.
            # Even a manual preview update must not touch a running save.
            if map_only:
                message = 'Atlas updated; Bedrock archive and gameplay untouched.'
            elif automatic:
                message = 'Bedrock archive and Atlas updated; playable Bedrock gameplay preserved.'
            else:
                bedrock = self.bedrock_status()
                if replace_gameplay and bedrock in ('failed', 'external'):
                    raise RuntimeError('Resolve failed or externally managed Bedrock before deploying gameplay')
                if replace_gameplay and bedrock in ('running', 'starting') and self.bedrock_key == row['id']:
                    say('Deploying updated Bedrock gameplay: stopping only the affected Bedrock server')
                    self.stop_bedrock()
                    stopped_bedrock = True
                    bedrock = 'stopped'
                if bedrock == 'stopped':
                    message = self.deploy_conversion(row, result, replace_gameplay=replace_gameplay)
                elif replace_gameplay:
                    raise RuntimeError('Stop the other Bedrock world before deploying this conversion')
                else:
                    message = 'Bedrock archive and Atlas updated; running Bedrock gameplay preserved.'
            self.refresh()
            if live is not None:
                if not live.completed_atlas():
                    raise RuntimeError('Completed Atlas unavailable')
                live.phase = 'complete'
        except Exception as exc:
            if live is not None:
                live.failure_message = ((update.message + '; ') if update is not None and update.phase == 'waiting' else '') + str(exc)
                live.phase = 'failed'
            failure = exc
        # Fail the operation and leave Bedrock stopped if deployment or the
        # associated Story reset failed. Never launch a partially reset game.
        if failure is not None:
            raise RuntimeError(str(failure)) from failure
        if stopped_bedrock:
            try:
                restored = self.world(row['id'])
                if restored['path'] != row['path'] or restored['edition'] != row['edition']:
                    raise RuntimeError('World identity changed; refusing to restart another save')
                self.start_bedrock(restored)
                message += ' Bedrock restart requested.'
            except Exception as exc:
                raise RuntimeError(message + ' Bedrock restart failed: ' + str(exc)) from exc
        return message

    def setup_background_update(self):
        from lifecycle.bedrock_update import BedrockUpdate
        self.background_update = BedrockUpdate(self.data/'BedrockUpdate.json', self.resources,
            self.manager._world_settings().get('auto_bedrock_update'), say,
            map_enabled=self.manager._world_settings().get('auto_map_update'))

    def maybe_background_update(self):
        """Schedule one dirty Java world, using the existing native converter."""
        import threading
        from lifecycle.world_artifacts import java_regions_changed
        update = self.background_update
        if update is None or not update.supported or not (update.enabled or update.map_enabled) or self.closing:
            return
        if update.worker is not None and update.worker.is_alive():
            return
        now = time.monotonic()
        if now < update.next_check:
            return
        update.next_check = now + update.policy['check_interval_seconds']
        if not self.lock.acquire(blocking=False):
            return
        try:
            if self.java_status() != 'running' or not self.java_key:
                update.set_phase('idle', 'Waiting for a managed Java world')
                return
            row = self.world(self.java_key)
            if not row.get('export'):
                return
            if row['id'] in update.paused_worlds:
                update.pause(row['id'], update.paused_worlds[row['id']])
                return
            map_dirty = update.map_enabled and java_regions_changed(Path(row['path']), row['export'], map_only=True)
            bedrock_dirty = update.enabled and java_regions_changed(Path(row['path']), row['export'])
            if not map_dirty and not bedrock_dirty:
                update.set_phase('idle', 'No saved region changes')
                return
            if not update.capacity(starting=True):
                update.set_phase('waiting', 'Saved changes pending; waiting for spare capacity')
                return
            # Prefer the map, but do not starve Bedrock during continuous edits.
            map_only = map_dirty and (not bedrock_dirty or not update.map_only)
            update.begin(row['id'], map_only=map_only)
            def work():
                try:
                    with self.lock, bedrock_host_lock('WorldTransfer'):
                        if self.closing or update.cancel.is_set() or self.java_key != row['id']:
                            raise RuntimeError('Background scan cancelled before starting')
                        self.convert_and_resume(row, automatic=True, map_only=map_only)
                    update.set_phase('complete', 'Atlas updated; Bedrock unchanged' if map_only else 'Bedrock archive and Atlas updated to the scanned save')
                except Exception as exc:
                    # An aborted pass is not a successful update. Do not loop over
                    # the same large save, repeatedly disabling Java autosaving.
                    reason = str(exc)
                    if update.phase == 'waiting':
                        reason = update.message + '; ' + reason
                    update.pause(row['id'], reason)
                finally:
                    update.next_check = time.monotonic() + update.policy['check_interval_seconds']
            update.worker = threading.Thread(target=work, name='CraftMaster Bedrock update', daemon=True)
            update.worker.start()
        except (OSError, RuntimeError, ValueError) as exc:
            update.set_phase('failed', str(exc))
        finally:
            self.lock.release()

    def property_editor(self, edition):
        from lifecycle.admin_properties import Editor
        return Editor(edition, world=self.world(), java_root=self.java_root,
                      manager=self.manager, deployed=bool(os.environ.get('CINTER_DEPLOY_PUBLIC_HOST')), players=self.players)

    def server_command(self, edition, command, language="native"):
        from lifecycle.runtime_api import native_module
        command = native_module('Common/CommandInput.py', self.data).normalize_command(command)
        if language == 'java':
            command = native_module('Bedrock/Commands.py', self.data).translate_java(command, edition)
        elif language != 'native':
            raise ValueError('Unknown command language')
        if edition=='java':
            if self.java_status()!='running' or self.java_key!=self.selected:
                raise RuntimeError('Start the selected Java world first')
            self.java.stdin.write((command+'\n').encode('utf-8')); self.java.stdin.flush()
        elif edition=='bedrock':
            if self.bedrock_status()!='running' or self.bedrock_key!=self.selected:
                raise RuntimeError('Start the selected Bedrock world first')
            self.manager.console_command(command)
        else: raise ValueError('Invalid server edition')
        return {'message':'Command submitted to '+edition.title()+'; check the live log for its response.'}

    def reload_story_api(self, payload):
        """Use the existing Java owner; never start, stop or switch a world."""
        world_id = payload.get('world')
        if self.java_key != world_id or self.java_status() != 'running':
            return {'updated':False,'message':'Bound Java world is not running'}
        row = self.world(world_id)
        binding = json.loads((Path(row['path'])/'CinterForge/WorldDesign.json').read_text('utf-8'))
        raw = payload.get('project')
        selected = self.manager._world_settings().get('management_story_projects',{}).get(world_id)
        if not isinstance(raw,str) or not selected or Path(raw).resolve()!=Path(selected).resolve() or Path(raw).name!=binding.get('story_id'):
            raise ValueError('Running Java world is not bound to this exact editable Story')
        request = uuid.uuid4().hex
        offset = self.java_log.stat().st_size
        self.java.stdin.write(('cinter:reload_api '+request+'\n').encode('ascii'))
        self.java.stdin.flush()
        marker = '[CraftMaster Java] CINTER_JAVA_API_RELOAD '+request+' '
        deadline = time.monotonic()+60
        while self.java.poll() is None and time.monotonic()<deadline:
            with self.java_log.open('rb') as stream:
                stream.seek(offset)
                while True:
                    line=stream.readline()
                    if not line.endswith(b'\n'):break
                    offset=stream.tell()
                    text=line.decode('utf-8','replace').rstrip('\r\n')
                    if text.startswith(marker):
                        result=text[len(marker):]
                        if re.fullmatch(r'OK [a-f0-9]{64}',result):
                            return {'updated':True,'revision':result[3:],'message':'CinterForge API Updated'}
                        raise RuntimeError(result.removeprefix('ERROR '))
            time.sleep(.05)
        raise RuntimeError('Java API reload acknowledgement not received; inspect Java log')

    def online_worlds(self, operation, payload):
        """Discover/bookmark servers by IP, using existing publication receipts.

        The public catalog is discovery metadata, not the server's inventory
        or an administrative grant. Keep existing saved receipts compatible;
        the selected server IP, not the publication's world ID, is the unit
        of adding/removing a connection. Private inventory remains behind
        the actual hosted Admin session.
        """
        from lifecycle import deployment_registry as registry
        if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'):
            raise ValueError('Online server bookmarks belong to the local client')
        key=payload.get('id')
        if operation not in ('list','add','remove') or set(payload) != (set() if operation=='list' else {'id'}):
            raise ValueError('Invalid online server operation')
        if operation!='list' and (not isinstance(key,str) or not re.fullmatch(r'[a-f0-9]{24}',key)):
            raise ValueError('Select a published server')
        catalog=None
        if operation!='remove':
            try:
                catalog=registry.public_worlds()
            except (OSError,ValueError,RuntimeError):
                if operation=='add': raise RuntimeError('Published server catalog unavailable; no server added') from None
        if operation=='add' and (key not in catalog or not catalog[key].get('server_ip')):
            raise ValueError('Server is not listed in the public deployment catalog')
        configured=set()
        if catalog is not None:
            from lifecycle import deployment
            try:
                profiles=deployment.targets()
            except (OSError,ValueError,RuntimeError,TypeError):
                profiles={}
            for identity,row in catalog.items():
                target=row.pop('registry_target',None); ip=row.pop('registry_ip',None)
                profile=profiles.get(target) if isinstance(target,str) else None
                if (isinstance(profile,dict) and isinstance(ip,str) and profile.get('host')==ip and
                        registry.identity(target,row['name'])==identity):
                    configured.add(ip)
        with self.lock:
            settings=self.manager._world_settings()
            saved=settings.get('online_worlds',{})
            if not isinstance(saved,dict): raise ValueError('Invalid saved online worlds')
            saved=dict(saved)
            if operation=='add':
                entry=catalog[key]
                ip=entry['server_ip']
                if not any(row.get('server_ip')==ip for row in saved.values()):
                    if len({row.get('server_ip') or identity for identity,row in saved.items()})>=32:
                        raise ValueError('Remove an online server before adding another')
                    saved[key]=entry
            elif operation=='remove':
                entry=saved.get(key)
                if entry:
                    ip=entry.get('server_ip')
                    saved={identity:row for identity,row in saved.items() if identity!=key and (not ip or row.get('server_ip')!=ip)}
            if operation!='list':
                settings['online_worlds']=saved
                self.manager._save_world_settings(settings)
        if operation=='remove': return {'removed':key}
        bookmarks={}
        for identity,row in saved.items():
            if row.get('server_ip'): bookmarks.setdefault(row['server_ip'],identity)
        rows=[]
        known_ips=configured|set(bookmarks)
        listed=(catalog or {})
        # Once a server has been added, use all of its published metadata,
        # independent of which particular World Card discovered the server.
        identities=dict.fromkeys([*saved,*(identity for identity,row in listed.items() if row.get('server_ip') in known_ips)])
        for identity in identities:
            entry=saved.get(identity,{})
            row=listed.get(identity)
            if row is None:
                ip=entry.get('server_ip')
                rows.append({**entry,'published':None if catalog is None else False,
                             'configured_hosting':ip in configured,'bookmarked':identity in saved,
                             'server_bookmark_id':bookmarks.get(ip,identity if identity in saved else None),
                             'status':'unknown','java':False,'bedrock':False})
            else:
                ip=row.get('server_ip')
                rows.append({**row,'configured_hosting':ip in configured,'bookmarked':ip in bookmarks,
                             'server_bookmark_id':bookmarks.get(ip)})
        from concurrent.futures import ThreadPoolExecutor
        known=[row for row in rows if row.get('published') is True]
        for row in known: row.update({'status':'unknown','java':False,'bedrock':False})
        known=known[:64]
        if known:
            with ThreadPoolExecutor(max_workers=8) as executor:
                for row,details in zip(known,executor.map(registry.public_view,known)):
                    row.update(details)
        return {'worlds':rows,'available':list(listed.values()),'catalog_available':catalog is not None}

    def public_world_status(self):
        """Only the current world and its verified managed game processes."""
        with self.lock:
            key=self.selected
            row=self.rows.get(key)
            if row is None: return None
            return {'schema':'cinterforge.world-status.v1','world':row['name'],
                    'java':self.java_key==key and self.java_status()=='running',
                    'bedrock':self.bedrock_key==key and self.bedrock_status()=='running'}

    def action(self, action, payload):
        if not isinstance(payload, dict):
            raise ValueError('Invalid management request')
        if action.startswith('online-world-'):
            return self.online_worlds(action.removeprefix('online-world-'),payload)
        if action == 'java-connection-observation':
            # Read-only local observation must never cancel a map conversion,
            # start a server, or wait behind an expensive administration task.
            if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST') or payload:
                raise ValueError('Local Java observation requires the local owner')
            if not self.lock.acquire(blocking=False): return {'busy':True}
            try: return self.players.java_connection_observation()
            finally: self.lock.release()
        if action == 'story-reload-api':
            with self.lock:
                if self.closing: raise RuntimeError('Management service is shutting down')
                return self.reload_story_api(payload)
        if action.startswith('story-') and action != 'story-attach-world':
            with self.lock:
                if self.closing: raise RuntimeError('Management service is shutting down')
                return self.story_sessions.action(action.removeprefix('story-'), payload)
        if action.startswith('library-'):
            # Same native authoring library transport as the existing CLI.
            # No credentials, arbitrary filesystem roots or secret settings in responses.
            if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'):
                raise RuntimeError('Library synchronization is local-only')
            from lifecycle import deployment, library_sync
            with self.lock:
                if self.closing: raise RuntimeError('Management service is shutting down')
                op = action.removeprefix('library-')
                if op == 'sources':
                    return {'channels': list(CHANNELS), 'servers': sorted(deployment.targets()),
                            'libraries': list(library_sync.ROOTS)}
                if op not in ('report', 'setup', 'publish'):
                    raise ValueError('Unknown library operation')
                kind, destination = payload.get('kind'), payload.get('destination')
                if not isinstance(kind, str) or kind not in library_sync.ROOTS:
                    raise ValueError('Select Assets or Stories')
                if not isinstance(destination, str) or destination not in (set(CHANNELS)|set(deployment.targets())):
                    raise ValueError('Select a configured library source or destination')
                selection = payload.get('selection')
                if selection is not None and not isinstance(selection, str):
                    raise ValueError('Invalid library selection')
                replace = payload.get('replace', False)
                if type(replace) is not bool or (replace and (op == 'report' or payload.get('confirm') is not True)):
                    raise ValueError('Explicit replacement confirmation required')
                return library_sync.operation(sys.modules[__name__], kind, op, destination, selection, replace=replace)
        if action == 'discord-update':
            if not isinstance(payload.get('world'), str) or not isinstance(payload.get('settings'), dict):
                raise ValueError('Specify the world and Discord settings')
            return self.world_discord(payload['world'], payload['settings'])
        update = self.background_update
        reuse_archive = False
        if update and update.worker and update.worker.is_alive():
            if action == 'convert' and payload.get('id') == update.world_id:
                update.force.set()
                reuse_archive = not update.map_only
            elif action in ('players-list', 'players-profile', 'properties-load', 'packs', 'refresh', 'hosting-list', 'hosting-profiles'):
                raise RuntimeError('Background conversion active; retry shortly or press Update for Bedrock')
            else:
                # Administration and explicit updates must not wait indefinitely
                # behind a background scan. Cancel only automatic work.
                update.cancel.set()
        with self.lock, bedrock_host_lock('WorldTransfer'):
            if self.closing: raise RuntimeError('Management service is shutting down')
            if not isinstance(payload, dict): raise ValueError('Invalid management request')
            result = {}
            if action.startswith('hosting-'):
                if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'): raise RuntimeError('Hosting is local-only')
                from lifecycle import deployment
                if action=='hosting-profiles': return {'profiles':deployment.hosting_profiles()}
                if action=='hosting-save':
                    deployment.remember_hosting(payload.get('target'),payload.get('settings'))
                    return {'profiles':deployment.hosting_profiles()}
                if action=='hosting-delete':
                    if payload.get('confirm') is not True: raise ValueError('Confirm deletion of the remembered hosting profile')
                    deployment.delete_hosting(payload.get('target'))
                    return {'profiles':deployment.hosting_profiles()}
                target=payload.get('target')
                if not isinstance(target,str) or target not in deployment.targets(): raise ValueError('Select a configured deployment')
                if action=='hosting-list':
                    return {'worlds':deployment.hosting_worlds(sys.modules[__name__],target)}
                if action=='hosting-deploy':
                    password=payload.get('password')
                    if not isinstance(password,str) or not password or password!=payload.get('confirmation'):
                        raise ValueError('Enter and confirm the new administrator password')
                    self.require_stopped()
                    deployment.local(sys.modules[__name__],'publish',target,admin_password=password)
                    return {'message':'CraftMaster deployed directly to '+target+'. Administrator sessions reset.'}
                if action=='hosting-unpublish':
                    if payload.get('confirm') is not True or not isinstance(payload.get('folder'),str): raise ValueError('Confirm the remote world to unpublish')
                    deployment.hosting_worlds(sys.modules[__name__],target,'unpublish',folder=payload['folder'])
                    return {'message':'Remote world and saves unpublished from '+target+'. Private recovery retained.'}
                if action not in ('hosting-push','hosting-pull','hosting-pull-saved'): raise ValueError('Unknown Hosting operation')
                self.require_stopped()
                if action=='hosting-push':
                    row=self.world(payload.get('world',''))
                    if row['edition']!='java' or payload.get('world')!=row['id']: raise RuntimeError('Select the Java world to publish to the server')
                    deployment.hosting_worlds(sys.modules[__name__],target,'push',source=Path(row['path']),host_locked=True,replace_existing=payload.get('replace') is True)
                    result['message']='Complete world published directly to '+target+'.'
                else:
                    folder=payload.get('folder')
                    if not isinstance(folder,str): raise ValueError('Select the remote Java world')
                    deployment.hosting_worlds(sys.modules[__name__],target,'pull-saved' if action=='hosting-pull-saved' else 'pull',folder=folder,host_locked=True,replace_existing=payload.get('replace') is True)
                    self.refresh()
                    result['message']='Complete world retrieved directly from '+target+'.'
                return result
            if action.startswith('players-'):
                if payload.get('world')!=self.selected: raise RuntimeError('Selected world changed; refresh Players')
                if action=='players-list': return self.players.snapshot()
                if action=='players-add': return self.players.add(payload.get('edition'),payload.get('name'))
                if action=='players-profile': return self.players.profile(payload.get('key'),payload.get('refresh') is True)
                if action=='players-change': return self.players.change(payload.get('key'),payload.get('permission'))
                if action=='players-remove': return self.players.remove_from_inventory(payload.get('key'))
                if action=='players-xuid': return self.players.manual_xuid(payload.get('key'),payload.get('xuid'))
                if action=='players-access':
                    self.players.set_access_mode(self.world(),payload.get('edition'),payload.get('enabled'))
                    return self.players.snapshot()
                raise ValueError('Unknown player action')
            if action in ('properties-load','properties-update'):
                edition=payload.get('edition')
                editor=self.property_editor(edition)
                if action=='properties-load': return editor.snapshot()
                if payload.get('world')!=self.selected: raise RuntimeError('Selected world changed; Load its properties first')
                if edition=='java':
                    if self.java_status() in ('running','starting'):
                        raise RuntimeError('Stop Java before updating its server properties')
                    from lifecycle.world_artifacts import require_closed_java_save
                    require_closed_java_save(Path(editor.world['path']))
                if edition=='bedrock' and self.manager.status()['running']:
                    raise RuntimeError('Stop Bedrock before updating its server properties')
                return editor.update(payload.get('changes'),payload.get('revision'))
            if action=='command':
                if payload.get('world')!=self.selected: raise RuntimeError('Selected world changed; refresh the console first')
                return self.server_command(payload.get('edition'), payload.get('command'), payload.get('language', 'native'))
            if action in ('auto-bedrock-update','auto-map-update'):
                if update is None or type(payload.get('enabled')) is not bool:
                    raise ValueError('Specify whether automatic Bedrock updates are enabled')
                if payload['enabled'] and not update.supported:
                    raise RuntimeError('Load-aware automatic conversion is not supported on this host')
                if action == 'auto-map-update':
                    update.map_enabled = payload['enabled']
                else:
                    update.enabled = payload['enabled']
                self.manager._save_world_settings({**self.manager._world_settings(), 'auto_bedrock_update':update.enabled,
                                                   'auto_map_update':update.map_enabled})
                if payload['enabled']:
                    update.resume()
                update.set_phase('idle', 'Automatic updates: Atlas '+('on' if update.map_enabled else 'off')+
                                 ', Bedrock '+('on' if update.enabled else 'off'))
            elif action == 'story-attach-world':
                # Keep the authoring path on this host, not in the portable save.
                self.require_stopped()
                row = self.world(payload.get('id'))
                if row['edition'] != 'java' or payload.get('id') != row['id']:
                    raise ValueError('Select an existing Java save')
                from data.craftu_construct import story_project
                raw = payload.get('project')
                if not isinstance(raw, str) or not Path(raw).is_absolute():
                    raise ValueError('Select the authored Story project')
                project = Path(raw)
                resolved = story_project(project.name, REPO, self.data, project.parent)
                if resolved != project:
                    raise ValueError('Story project selection is not canonical')
                minecraft_data.attach_story_item_packs(resolved, Path(row['path']))
                self.selected = row['id']
                settings = self.manager._world_settings()
                projects = dict(settings.get('management_story_projects', {}))
                projects[self.selected] = str(resolved)
                self.manager._save_world_settings({**settings, 'management_selected': self.selected,
                                                  'management_story_projects': projects})
                return {'message': 'Attached '+project.name+' to '+row['name'], 'world': row['id']}
            elif action == 'refresh': self.refresh()
            elif action == 'select':
                if not isinstance(payload.get('id'), str): raise ValueError('World ID required')
                self.require_stopped(); row = self.world(payload['id']); self.selected = row['id']
                self.manager._save_world_settings({**self.manager._world_settings(), 'management_selected': self.selected})
            elif action == 'save-world':
                row=self.world(payload.get('world',''))
                if payload.get('world')!=row['id'] or row['edition']!='java': raise RuntimeError('Select the Java world to save')
                try: self.stop_java()
                finally: self.stop_bedrock()
                self.require_stopped()
                from lifecycle.deployment import save_hosted_world
                record=save_hosted_world(Path(row['path']),say,public=payload.get('public',False))
                result['message']='World saved: '+format(record['bytes'],',')+' bytes. Ready for Download.'
            elif action == 'pull-publish':
                if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'): raise RuntimeError('Publish from local CraftMaster only')
                self.require_stopped(); row=self.world()
                if payload.get('world')!=row['id'] or row['edition']!='java': raise RuntimeError('Select the Java world to retrieve')
                approved=next((e for e in published_world_inventory().values() if e['folder']==Path(row['path']).name),None)
                channel=payload.get('channel'); target=payload.get('target')
                if not approved or channel not in approved['channels']:
                    raise RuntimeError('World or publication channel not approved for Pull and Publish')
                from lifecycle import deployment
                if not isinstance(target,str) or target not in deployment.targets(): raise RuntimeError('Select a configured deployment')
                # Check local credential availability before modifying the local world.
                cfg=cloudflare_config(CHANNELS[channel][0])
                from lifecycle import r2_transport
                r2_transport._cache_purge_settings(cfg)
                deployment.local(sys.modules[__name__],'retrieve',target,approved['name'],saved=True,host_locked=True)
                # If publication fails, the local verified save remains installed and the remote saved snapshot remains available.
                self.refresh()
                publish_world(approved['name'],channel,complete=True)
                result['message']='Saved world retrieved and published to Cloudflare '+channel+'.'
            elif action == 'start':
                row = self.world(); edition = payload.get('edition')
                if payload.get('world', row['id']) != row['id']: raise RuntimeError('Selected world changed; refresh the console first')
                if edition not in ('java','bedrock','both'): raise ValueError('Invalid server edition')
                if edition == 'both' and row['edition'] != 'java': edition = 'bedrock'
                if edition in ('bedrock', 'both') and not self.manager.accepted():
                    from data.CinterForgeLifecycleBedrock import EULA_URL, PRIVACY_URL
                    if payload.get('accept_bedrock_eula') is not True or payload.get('world') != row['id']:
                        return {'bedrock_eula': {'eula': EULA_URL, 'privacy': PRIVACY_URL}}
                    self.manager.accept(True)
                if row['edition']=='java' and not os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'):
                    approved=next((e for e in published_world_inventory().values() if e['folder']==Path(row['path']).name),None)
                    if approved:
                        from lifecycle.world_artifacts import publication_status, install_catalog_world
                        try: publication=publication_status(Path(row['path']),approved)
                        except (OSError,ValueError,RuntimeError) as error: publication={'status':'unavailable','message':str(error)}
                        if publication['status']!='current':
                            choice=payload.get('publication_choice')
                            if choice not in ('local','update') or payload.get('world')!=row['id'] or payload.get('revision')!=publication.get('revision'):
                                return {'publication':{k:v for k,v in publication.items() if k!='entry'}}
                            if choice=='update':
                                if publication['status']!='update': raise RuntimeError('World cannot be updated safely; preserve local edits first')
                                self.require_stopped()
                                from lifecycle.deployment import _assert_no_legacy_played
                                _assert_no_legacy_played(Path(row['path']),sys.modules[__name__])
                                install_catalog_world(java_saves_root(),publication['name'],publication['entry'],publication['channel'],report=say)
                                self.refresh();row=self.world()
                if edition in ('bedrock','both'): self.start_bedrock(row)
                if edition in ('java','both'): self.start_java(row)
            elif action == 'stop':
                if payload.get('world', self.selected) != self.selected: raise RuntimeError('Selected world changed; refresh the console first')
                edition = payload.get('edition')
                if edition not in ('java','bedrock','both'): raise ValueError('Invalid server edition')
                if edition == 'both':
                    try: self.stop_java()
                    finally: self.stop_bedrock()
                elif edition == 'java': self.stop_java()
                else: self.stop_bedrock()
            elif action in ('convert','scan-map'):
                if not isinstance(payload.get('id'), str): raise ValueError('World ID required')
                row = self.world(payload['id'])
                if action == 'convert':
                    self._bedrock_conversion_progress('UPDATE REQUESTED: ' + row['name'])
                try:
                    result['message'] = self.convert_and_resume(row, replace_gameplay=action=='convert',
                        reuse_archive=bool(reuse_archive and update.phase == 'complete' and update.world_id == row['id']),
                        map_only=action=='scan-map')
                except Exception as exc:
                    if action == 'convert':
                        self._bedrock_conversion_progress('UPDATE FAILED: ' + type(exc).__name__ + ': ' + str(exc))
                    raise
                if action == 'convert':
                    archive = Path(row['path'])/'CinterForge/Worlds'/row['export']/(row['export']+'.mcworld')
                    if not _runtime_env_regular(archive):
                        message = 'Conversion returned without the required Bedrock archive: ' + str(archive)
                        self._bedrock_conversion_progress('UPDATE FAILED: ' + message)
                        raise RuntimeError(message)
                    self._bedrock_conversion_progress('UPDATE COMPLETE: ' + str(archive) + ' — ' + result['message'])
            elif action == 'comms':
                self.test_comms()
                result['message'] = 'Essentials communications round trip verified.'
            elif action == 'java-op':
                if self.java_status() != 'running' or self.java_key != self.selected:
                    raise RuntimeError('Start the selected Java world first')
                player = payload.get('player')
                if not isinstance(player, str) or not re.fullmatch(r'[A-Za-z0-9_]{1,16}', player):
                    raise ValueError('Enter one exact Java player name, not a selector')
                self.java.stdin.write(('op ' + player + '\n').encode('ascii'))
                self.java.stdin.flush()
                result['message'] = 'Java operator command submitted for ' + player + '; verify in Minecraft (or check the Java log).'
            elif action == 'op':
                # Use BDS's own persistent operator permission handling, not
                # a CinterForge role or a direct edit of a live permissions file.
                if self.bedrock_status() != 'running' or self.bedrock_key != self.selected:
                    raise RuntimeError('Start the selected Bedrock world first')
                player = payload.get('player')
                if (not isinstance(player, str) or not player.strip() or len(player.encode('utf-8')) > 128
                        or any(not c.isprintable() or c in '\\"@' for c in player)):
                    raise ValueError('Enter one exact Bedrock gamertag, not a selector')
                player = player.strip()
                self.manager.console_command('op "' + player + '"')
                result['message'] = 'Operator command submitted for ' + player + '; verify in Minecraft (or check the Bedrock log).'
            elif action == 'packs': result['packs'] = available_packs(remote=payload.get('remote') is True)
            elif action == 'pack':
                self.require_stopped()
                if 'name' not in payload: raise ValueError('Pack name required')
                set_world_pack(self.world(), payload['name'])
            else: raise ValueError('Unknown management action')
            return {**result, **self.inventory()}

    def atlas_edit(self, key, kind, edit):
        from data.preview import map_annotations
        if self.background_update and self.background_update.worker and self.background_update.worker.is_alive():
            self.background_update.cancel.set()
        with self.lock, bedrock_host_lock('WorldTransfer'):
            if self.closing: raise RuntimeError('Management service is shutting down')
            row = self.world(key); world = Path(row['path'])
            maps = world / 'CinterForge/Maps' / world.name
            if row['edition'] != 'java': raise ValueError('Java Atlas required')
            if kind == 'MapAnnotations.json':
                return map_annotations(maps, edit)
            if kind == 'WorldDesign.json':
                from data.craftu_construct import craftu_project
                from data.world_authoring import edit_design
                return edit_design(craftu_project(REPO, BUILDS), world, BUILDS, edit)
            if kind == 'WorldObject.json':
                return self.edit_live_object(key, edit)
            if kind == 'MapPlayers.json':
                raise ValueError('Direct player-save editing is disabled. Use live Minecraft commands.')
            raise ValueError('Unknown Atlas edit operation')

    def edit_live_object(self, key, edit):
        """Send one typed request and wait for the managed Java controller's receipt."""
        import base64
        from data.world_authoring import live_edit_command
        live_edit_command(edit)  # Validate before forwarding; controller validates again.
        if self.java_status() != 'running' or self.java_key != key:
            raise RuntimeError('Start this Java world before editing live objects')
        request = uuid.uuid4().hex
        payload = base64.urlsafe_b64encode(json.dumps(edit, ensure_ascii=True).encode()).decode()
        offset = self.java_log.stat().st_size
        self.java.stdin.write(('cinter:atlas_edit ' + request + ' ' + payload + '\n').encode('ascii'))
        self.java.stdin.flush()
        marker = 'CINTER_ATLAS_EDIT ' + request + ' '
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if self.java.poll() is not None:
                raise RuntimeError('Java stopped before confirming the edit')
            with self.java_log.open('rb') as stream:
                stream.seek(offset)
                lines = stream.read().decode('utf-8', errors='replace').splitlines()
            for line in lines:
                if marker in line:
                    result = line.split(marker, 1)[1]
                    if result == 'OK':
                        return {'message': 'Java confirmed and saved the live edit. Refresh the Atlas index to see it.'}
                    raise RuntimeError(result.removeprefix('ERROR '))
            time.sleep(.15)
        raise RuntimeError('Java did not confirm the edit. Check the Java log before retrying.')

    def close(self):
        self.closing = True
        if self.discord_sync_stop is not None:
            self.discord_sync_stop.set()
        if self.background_update:
            self.background_update.cancel.set()
        with self.lock:
            try: self.story_sessions.close()
            finally:
                try: self.stop_java()
                finally: self.stop_bedrock()


def start_craftmaster(*, installed=None, bind_address=None, open_browser=False, stop_event=None, publisher_authorizer=None):
    from lifecycle.server_logs import capture
    from lifecycle import runtime_api
    previous_data = runtime_api.installed_data
    # The launch tuple is the authoritative packaged resource location, even
    # when the executing Python controller is installed separately on a VPS.
    runtime_api.installed_data = Path(installed[1]).absolute() if installed is not None else None
    try:
        with capture(LOGS.parent / 'Runtime') as service_log:
            return _start_craftmaster(installed=installed, bind_address=bind_address, service_log=service_log, open_browser=open_browser, stop_event=stop_event, publisher_authorizer=publisher_authorizer)
    finally:
        runtime_api.installed_data = previous_data


def _start_craftmaster(*, installed=None, bind_address=None, service_log=None, open_browser=False, stop_event=None, publisher_authorizer=None):
    import importlib.util
    import signal
    import threading
    target = native_target(); binary, data = installed if installed is not None else staged_paths(target)
    manager = standalone_manager(target)
    with bedrock_host_lock(), bedrock_host_lock('Java'):
        if manager.status()['running']: raise RuntimeError('Stop existing Bedrock hosting before starting CraftMaster')
        # Use the actual staged viewer, with the same native inventory and map paths.
        # The verified deployment controller carries current Python HTTP handlers.
        # Keep all assets rooted in the immutable verified application release.
        preview_source = REPO/'data/preview.py' if installed is not None else data/'preview.py'
        spec = importlib.util.spec_from_file_location('craftmaster_staged_preview', preview_source)
        preview_module = importlib.util.module_from_spec(spec); spec.loader.exec_module(preview_module)
        preview_module.__file__ = str(data/'preview.py')
        scratch = ROOT / 'Intermediates/HostedSessions'; scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='management-', dir=scratch) as temp:
            control = CraftMasterManagement(target, binary, data, manager)
            control.service_log = service_log
            from lifecycle.host_resources import add_panel
            from lifecycle.report_share import report_metadata
            public_host = os.environ.get('CINTER_DEPLOY_PUBLIC_HOST')
            class ManagementPreview(preview_module.TestPreview):
                def hosted_report(self):
                    html = add_panel(super().hosted_report())
                    if public_host:
                        html = report_metadata(html, self.hosted_inventory(), public_host,
                                               os.environ.get('CINTER_DEPLOY_SHARE_HOST'))
                    return html
            preview_class = ManagementPreview
            preview = preview_class(Path(temp), 'NoAtlas', 'NoAtlas', browser=False,
                hosted=True, port=20330, management=control)
            if bind_address is not None: preview.bind_address = bind_address
            preview.admin_verifier=globals().get('ADMIN_VERIFIER')
            preview.publisher_authorizer=publisher_authorizer
            control.preview = preview; control.refresh(); control.setup_background_update()
            stop = stop_event if stop_event is not None else threading.Event()
            def terminate(signum, frame): stop.set()
            previous = signal.signal(signal.SIGTERM, terminate)
            try:
                with preview:
                    if open_browser:
                        import webbrowser
                        webbrowser.open('http://127.0.0.1:20330/admin/')
                    say('CraftMaster management: http://127.0.0.1:20330/ (' + ('private loopback' if bind_address == '127.0.0.1' else 'management available on all IPv4 interfaces') + ')')
                    try:
                        discord_config = globals().get('DISCORD_LOBBY_CONFIG')
                        if discord_config is not None:
                            from lifecycle.discord_lobby import start as start_discord_sync
                            try: control.discord_sync_stop = start_discord_sync(discord_config, say)
                            except (ValueError, RuntimeError): say('Discord lobby synchronization disabled: invalid private configuration')
                        next_players=0
                        while not stop.wait(.5):
                            control.maybe_background_update()
                            if control.bedrock_npc is not None and control.lock.acquire(blocking=False):
                                try: control.tick_bedrock_npcs()
                                except (OSError,RuntimeError,ValueError) as error: say('Bedrock NPC polling deferred: '+str(error))
                                finally: control.lock.release()
                            if time.monotonic()>=next_players and control.bedrock_key:
                                next_players=time.monotonic()+2
                                if control.lock.acquire(blocking=False):
                                    try:
                                        with bedrock_host_lock('WorldTransfer'): control.players.tick()
                                    except (OSError, RuntimeError, ValueError) as exc:
                                        say('Bedrock player reconciliation deferred: '+str(exc))
                                    finally: control.lock.release()
                            if control.display and control.display.process is not None and control.display.process.poll() is not None:
                                if not control.lock.acquire(blocking=False):
                                    continue
                                try:
                                    if control.display and control.display.process is not None and control.display.process.poll() is not None:
                                        say('Host display worker exited; inspect ' + str(control.display.log))
                                        control.display.close(); control.display = None
                                finally: control.lock.release()
                            if control.bedrock_key and control.bedrock_status() == 'starting' and time.monotonic() - control.bedrock_started > 180:
                                if not control.lock.acquire(blocking=False):
                                    continue
                                try:
                                    if control.bedrock_key and control.bedrock_status() == 'starting':
                                        required = {'Server started.', 'CINTERFORGE_DISPLAY_PROVIDER_READY',
                                                    'CINTERFORGE_TERMINAL_MOUNT_READY', 'CINTERFORGE_RUNTIME_STANDALONE_READY'}
                                        missing = ', '.join(sorted(required - control.bedrock_markers))
                                        control.bedrock_launch_error = 'Bedrock readiness timed out; missing: ' + missing
                                        from lifecycle.server_logs import append
                                        try: append(control.manager._log_path(), 'START FAILED: ' + control.bedrock_launch_error)
                                        except OSError as exc: say('Bedrock diagnostic write failed: ' + str(exc))
                                        say(control.bedrock_launch_error + '; stopping owned instance')
                                        try: control.stop_bedrock()
                                        except (OSError, RuntimeError) as exc:
                                            say('Bedrock stop failed; management remains active: ' + str(exc))
                                            control.bedrock_started = time.monotonic()
                                finally: control.lock.release()
                    finally: control.close()
            finally: signal.signal(signal.SIGTERM, previous)


def start_world(arguments: list[str]) -> None:
    """Host an existing save with the staged, owner-controlled server launcher.

    No compiler, remote download, new world generation or Terminal import.
    The Java server owns its saved datapack configuration and foreground console.
    Bedrock uses the existing local standalone Endstone candidate and never
    silently launches bare BDS.
    """
    parser = argparse.ArgumentParser(prog='./Cinter start', exit_on_error=False)
    if arguments == ['craftmaster']:
        return start_craftmaster()
    parser.add_argument('edition', choices=('java', 'bedrock'))
    parser.add_argument('world')
    parser.add_argument('--memory-mib', type=int, default=2048,
                        help='Java maximum heap (default 2048 MiB)')
    parser.add_argument('--check', action='store_true',
                        help='Isolated Java readiness check followed by clean shutdown')
    parser.add_argument('--pack', help='Explicit pack selection (not implemented yet)')
    try:
        args = parser.parse_args(arguments)
    except argparse.ArgumentError as exc:
        raise ValueError(str(exc)) from exc
    if args.edition == 'bedrock':
        if args.pack is not None or args.check:
            raise RuntimeError('Standalone Bedrock hosting: explicit pack selection and isolated --check are not implemented; use a disposable world for real client acceptance')
        return start_bedrock_world(args.world)
    if args.pack is not None:
        raise RuntimeError('Explicit Java datapack selection is not implemented; existing world datapack settings are preserved')
    if args.memory_mib < 1024:
        raise ValueError('Java memory must be at least 1024 MiB')
    target = native_target()
    binary, data = validate_staged(target) if args.check else staged_paths(target)
    world, _, _ = select_java_world(binary, args.world)
    from lifecycle.world_artifacts import require_closed_java_save
    require_closed_java_save(world)
    root = ROOT / 'Server' / 'Java'
    # The native runtime must already be provisioned. No PATH Java fallback,
    # network access or EULA acceptance during start.
    _, arch = java_runtime.native_target()
    if args.check:
        prepared = java_runtime.ensure_runtime(root, minecraft_data, target=target, arch=arch,
            offline=True, execute=True, setup_mac_builds=BUILDS if target == 'mac' else None)
    else:
        prepared = java_runtime.launch_runtime(root, minecraft_data, target=target, arch=arch,
            setup_mac_builds=BUILDS if target == 'mac' else None)
    extra = ['--memory-mib', str(args.memory_mib)]
    if not args.check and (world/'CinterForge/WorldDesign.json').is_file():
        try: extra.extend(('--story-python', str(story_runtime(target))))
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            say('Live Story runtime unavailable; Java remains launchable: '+str(error))
    command = java_runtime.controller_command(binary, data, root, world, 'serve',
        prepared=prepared, extra=tuple(extra))
    if args.check:
        command.append('--check')
    else:
        say('Starting Java world ' + world.name + '; type stop in the server console to save and shut down')
    with bedrock_host_lock('Java'):
        run_command(command, stage='Java hosting: ' + world.name, shutdown_timeout=180)


def cloudflare_config(bucket: str) -> dict:
    from lifecycle import r2_transport as r2
    path = Path(os.environ.get('CINTERFORGE_CLOUDFLARE_CONFIG') or
                os.environ.get('CINTER_CLOUDFLARE_CONFIG') or
                str(Path.home() / 'cfdev/config.json')).expanduser()
    return r2._load_config(path, 'auto', required_bucket=bucket)


def published_world_inventory() -> dict[str, dict]:
    """Explicit publication authority; local discovery never grants permission."""
    path = REPO / 'data/PublishedWorlds.json'
    entries = json.loads(path.read_text(encoding='utf-8')).get('worlds')
    if not isinstance(entries, list):
        raise ValueError('PublishedWorlds.json must contain a worlds array')
    inventory = {}
    folders = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'name', 'folder', 'channels'}:
            raise ValueError('Invalid published world inventory entry')
        name, folder, channels = (entry[k] for k in ('name', 'folder', 'channels'))
        for value in (name, folder):
            if (not isinstance(value, str) or not value or value in ('.', '..') or
                    value.endswith((' ', '.')) or re.search(r'[\\/:*?"<>|\x00-\x1f]', value)):
                raise ValueError('Unsafe published world name or folder: ' + repr(value))
        if (not isinstance(channels, list) or not channels or
                any(not isinstance(c, str) or c not in CHANNELS for c in channels) or
                len(set(channels)) != len(channels)):
            raise ValueError('Invalid publication channels for ' + name)
        if name.casefold() in inventory or folder.casefold() in folders:
            raise ValueError('Duplicate published world name or folder: ' + name)
        inventory[name.casefold()] = entry
        folders.add(folder.casefold())
    return inventory


def verified_java_smoke_world() -> tuple[Path, dict]:
    """Only the exact successful native Mac Test output may be published as smoke."""
    from lifecycle.world_artifacts import java_content_hashes, require_closed_java_save
    if native_target() != 'mac':
        raise RuntimeError('Publish the Java smoke result from its macOS test host')
    root = acceptance_root('mac')
    receipt_path = root / 'JavaSmoke.json'
    if not receipt_path.is_file():
        raise RuntimeError('No current successful Java smoke receipt; run ./Cinter test mac "CinterForge TestGrounds": ' + str(receipt_path))
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    accepted_path = root / 'acceptance.json'
    recovered = not accepted_path.exists()
    if not recovered:
        accepted = json.loads(accepted_path.read_text(encoding='utf-8'))
        if accepted.get('result', {}).get('java_server') != receipt:
            raise RuntimeError('Java smoke acceptance is stale; rerun Test mac')
    else:
        # Older Stage removed the aggregate even for an identical restage.
        # The existing native smoke writes an immutable per-run copy only
        # after generation, hosting, conversion and map verification pass.
        # Recover ONLY that exact current receipt, not the newest save or an
        # arbitrary historical run, and require the earlier native test gates.
        matches = [path for path in (root / 'JavaSmoke').glob('*/JavaSmoke.json')
                   if path.is_file() and not path.is_symlink() and not path.parent.is_symlink()
                   and json.loads(path.read_text(encoding='utf-8')) == receipt]
        if not matches or any(not (root / name).is_file() or
                json.loads((root / name).read_text(encoding='utf-8')).get('status') != 'PASS'
                for name in ('TestResult.json', 'IncrementalResult.json')):
            raise RuntimeError('Missing aggregate acceptance and no matching complete native smoke evidence; rerun Test mac')
    binary, data = validate_staged('mac')
    if (receipt.get('status') != 'PASS' or
            receipt.get('binary_sha256') != sha(binary) or
            not accepted_stage_resources(receipt, {p.relative_to(data).as_posix(): sha(p) for p in data.rglob('*')
                                                   if p.is_file() and not minecraft_data.content_artifacts().is_filesystem_metadata(p.relative_to(data))})):
        raise RuntimeError('Java smoke acceptance is stale; rerun Test mac')
    source = Path(receipt['world'])
    if source != java_saves_root() / JAVA_SMOKE_NAME:
        raise RuntimeError('Smoke receipt is not for canonical TestGrounds; rerun Test mac for CinterForge TestGrounds')
    if source.resolve(strict=True) != source:
        raise RuntimeError('Invalid smoke world path')
    if receipt.get('generated', True) and (receipt.get('map', {}).get('width'), receipt.get('map', {}).get('height')) != (JAVA_SMOKE_SIZE, JAVA_SMOKE_SIZE):
        raise RuntimeError('Java smoke dimensions are stale; rerun Test mac')
    require_closed_java_save(source)
    if java_content_hashes(source) != receipt['java_files']:
        raise RuntimeError('Java smoke save changed after Test; rerun Test mac')
    output = source / 'CinterForge/Worlds' / source.name
    if receipt.get('output_files') != {p.name: sha(p) for p in output.iterdir() if p.is_file()}:
        raise RuntimeError('Java smoke deliverables changed after Test')
    for name, extension in (('mcworld', '.mcworld'), ('pff', '.pff')):
        artifact = output / (source.name + extension)
        if Path(receipt[name]) != artifact or artifact.is_symlink() or sha(artifact) != receipt[name+'_sha256']:
            raise RuntimeError('Java smoke output changed after Test: ' + name)
    if recovered:
        say('Recovered world publication eligibility from exact native JavaSmoke and regression receipts; aggregate application acceptance remains absent')
    return source, receipt


def publish_world(name: str | None, channel: str | None, *, atlas_only: bool = False, complete: bool = False) -> None:
    """Publish an approved save, or only its current Atlas/media, without conversion."""
    inventory = published_world_inventory()
    if name is None:
        say('Approved published Java worlds (data/PublishedWorlds.json):')
        for item in inventory.values():
            say('  ' + item['name'] + ' [' + ', '.join(item['channels']) + '] — ' + item['folder'])
        say('Select with: ./Cinter publish world "<worldname>" <internal|beta|release|all>')
        return
    if channel not in (*CHANNELS, 'all'):
        raise ValueError('Specify a publication channel: internal|beta|release|all')
    matches = [entry for entry in inventory.values()
               if name.casefold() in (entry['name'].casefold(), entry['folder'].casefold())]
    if len(matches) != 1:
        raise ValueError('World not uniquely approved for publication: ' + repr(name))
    entry = matches[0]
    selected_channels = tuple(c for c in CHANNELS if c in entry['channels']) if channel == 'all' else (channel,)
    if any(c not in entry['channels'] for c in selected_channels):
        raise ValueError('World not approved for channel ' + str(channel) + ': ' + entry['name'])
    if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS') == '1':
        raise RuntimeError('Cloudflare uploads explicitly disabled')
    saves = java_saves_root()
    export_name = entry['name']
    local_export = export_name
    source = saves / entry['folder']
    if (saves.is_symlink() or source.is_symlink() or not source.is_dir() or
            not (source / 'level.dat').is_file()):
        raise RuntimeError('Approved Java save is unavailable: ' + str(source))
    from lifecycle.world_artifacts import java_content_hashes, require_closed_java_save
    require_closed_java_save(source)
    java_before = None if atlas_only else java_content_hashes(source)
    from lifecycle.world_artifacts import (package_java_world, catalog_entries, prepare_web_output,
                                            upload_web_output, public_request, public_http_error, set_atlas_share_metadata)
    from lifecycle import r2_transport as r2
    # Publication scratch is owned by this world, never by Builds. The package
    # contains the complete Java save and CraftMaster output, not this scratch.
    local = source / 'CinterForge'
    if local.is_symlink() or (local.exists() and not local.is_dir()):
        raise RuntimeError('Unsafe CraftMaster data folder: ' + str(local))
    # A never-converted world has no CinterForge folder. Do not create one just
    # to publish it; use temporary sibling scratch in the Java saves root.
    with tempfile.TemporaryDirectory(prefix='Publication-', dir=local if local.is_dir() else saves) as scratch:
        scratch = Path(scratch)
        archive = scratch / (export_name + '.zip')
        details = None if atlas_only else package_java_world(source, export_name, archive, conversion_name=local_export, **({'complete':True} if complete else {}))
        output = prepare_web_output(source, local_export, scratch, public_name=export_name, atlas_only=atlas_only)
        if output is None:
            if atlas_only:
                raise RuntimeError('Publication requires the completed PFF-backed Atlas')
            say('No completed map to publish; publishing the Java package only.')
        if not atlas_only and java_before != java_content_hashes(source):
            raise RuntimeError('Java save changed during publication; quit Minecraft and retry')
        for selected in selected_channels:
            bucket, dist_prefix = CHANNELS[selected]
            world_prefix = dist_prefix.replace('/Distribution', '/Worlds', 1)
            if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS') == '1':
                raise RuntimeError('Cloudflare uploads explicitly disabled')
            cfg = cloudflare_config(bucket)
            r2._cache_purge_settings(cfg)
            catalog_key = world_prefix + '/catalog.json'
            remote = r2._list_remote(cfg, world_prefix)
            if 'catalog.json' in remote:
                _, _, raw = r2._request(cfg, 'GET', key=catalog_key)
                catalog = json.loads(raw)
                if (catalog.get('schema') != 'cinterforge.craftmaster.java-catalog.v1' or
                        not isinstance(catalog.get('worlds'), dict)):
                    raise RuntimeError('Unexpected existing world catalog')
            else:
                catalog = {'schema': 'cinterforge.craftmaster.java-catalog.v1', 'worlds': {}}
            if atlas_only:
                existing = catalog_entries(catalog).get(export_name)
                if not existing or existing.get('folder') != source.name:
                    raise RuntimeError('Publish the complete canonical world once before publishing its Atlas alone: ' + export_name)
                if remote.get(export_name + '/' + existing['archive'], {}).get('size') != existing['bytes']:
                    raise RuntimeError('Published Java package missing or incomplete; publish world first')
            # Publish the standalone Atlas before attempting the downloadable ZIP.
            if output is not None:
                web_prefix = world_prefix + '/' + export_name + '/Output'
                from urllib.parse import quote
                host = 'https://cdn-dev.ucreg.io/' if selected == 'internal' else 'https://cinterforge.ucreg.io/'
                share_urls = set_atlas_share_metadata(output, export_name, host + quote(web_prefix, safe='/'))
                upload_web_output(cfg, web_prefix, output, atlas_only=atlas_only)
                r2.purge_bucket_cache(cfg)
                say('Atlas website: ' + share_urls[export_name + '.htm'])
                say('Atlas share image: ' + share_urls[export_name + '.png'])
                # Verify the crawler-facing HTML and exact social image URL on
                # every channel, plus the existing acceptance/media checks.
                verify_files = list(share_urls)
                if (output / (export_name + '.pff')).is_file() and not atlas_only:
                    verify_files.append(export_name + '.pff')
                if atlas_only:
                    verify_files.extend(('CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js', 'Sounds/Tracks.json'))
                if atlas_only:
                    verify_files.extend('Sounds/' + n for n in ('Atlas.mp3', 'Updating.mp3') if (output / 'Sounds' / n).is_file())
                for relative in verify_files:
                    asset = output / relative
                    url = share_urls.get(relative, host + quote(web_prefix + '/' + relative, safe='/'))
                    if relative in ('CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js'):
                        url += '?v=' + sha(asset)
                    h = hashlib.sha256()
                    say('Verifying public Atlas asset: ' + url)
                    try:
                        with urllib.request.urlopen(public_request(url), timeout=90) as stream:
                            for block in iter(lambda: stream.read(1024*1024), b''):
                                h.update(block)
                    except urllib.error.HTTPError as error:
                        raise RuntimeError(public_http_error(error, url) + '; authenticated Output upload verified; catalog not updated.') from error
                    if h.hexdigest() != sha(asset):
                        raise RuntimeError('Public Atlas verification failed: ' + url)
            if atlas_only:
                say('Atlas publish PASS ' + source.name + ' (Java archive and catalog unchanged)')
                continue
            # Content-addressed package keeps old catalogs valid if publishing fails.
            key = world_prefix + '/' + export_name + '/' + details['sha256'] + '.zip'
            existing = remote.get(export_name + '/' + details['sha256'] + '.zip') if isinstance(remote, dict) else None
            if existing and existing.get('size') == details['bytes']:
                say('Reusing existing content-addressed R2 package: ' + key)
            else:
                r2._put_file(cfg, key, archive)
            check = scratch / 'verify.zip'
            r2._get_file(cfg, key, check, expected_size=details['bytes'])
            if sha(check) != details['sha256']:
                raise RuntimeError('Cloudflare Java package verification failed')
            check.unlink()
            say('Authenticated R2 SHA-256 verification PASS: ' + key)
            if selected != 'internal':
                r2.purge_bucket_cache(cfg)
                from urllib.parse import quote
                digest = hashlib.sha256()
                size = 0
                url = 'https://cinterforge.ucreg.io/' + quote(key, safe='/')
                say('Verifying public CDN package: ' + url)
                try:
                    with urllib.request.urlopen(public_request(url), timeout=90) as response:
                        for chunk in iter(lambda: response.read(1024*1024), b''):
                            size += len(chunk)
                            digest.update(chunk)
                            if size > details['bytes']:
                                raise RuntimeError('Unexpected public package length')
                except urllib.error.HTTPError as error:
                    raise RuntimeError(public_http_error(error, url) + '; authenticated R2 verification passed. Catalog not updated. Check the cinterforge bucket custom domain and access rules. Retry reuses the same verified object if the save is unchanged.') from error
                if size != details['bytes'] or digest.hexdigest() != details['sha256']:
                    raise RuntimeError('Public Java package verification failed')
            catalog_entries(catalog)
            # The approved inventory is authoritative for catalog visibility.
            approved = {item['name'] for item in inventory.values() if selected in item['channels']}
            # One approved public entry, even as new numbered local saves are generated.
            catalog['worlds'] = {n:e for n,e in catalog['worlds'].items() if n in approved}
            catalog['worlds'][export_name] = {**details, 'folder': source.name,
                                             'archive': details['sha256'] + '.zip'}
            catalog_entries(catalog)
            receipt = scratch / 'catalog.json'
            write_json(receipt, catalog)
            r2._put_file(cfg, catalog_key, receipt)
            _, _, returned = r2._request(cfg, 'GET', key=catalog_key)
            if hashlib.sha256(returned).hexdigest() != sha(receipt):
                raise RuntimeError('Cloudflare world catalog verification failed')
            r2.purge_bucket_cache(cfg)
            if selected != 'internal':
                request = public_request('https://cinterforge.ucreg.io/' + catalog_key)
                say('Verifying public world catalog: ' + request.full_url)
                try:
                    with urllib.request.urlopen(request, timeout=90) as response:
                        public_catalog = response.read(4*1024**2+1)
                except urllib.error.HTTPError as error:
                    raise RuntimeError(public_http_error(error, request.full_url) + '; authenticated catalog upload verified; public verification failed.') from error
                if hashlib.sha256(public_catalog).hexdigest() != sha(receipt):
                    raise RuntimeError('Public Java catalog not yet verifiable')
                say('World catalog: https://cinterforge.ucreg.io/' + catalog_key)
            if complete:
                from lifecycle.world_artifacts import PACKAGE_MANIFEST, INSTALL_RECEIPT
                with ZipFile(archive) as bundle: manifest=json.loads(bundle.read(PACKAGE_MANIFEST))
                write_json(source/PACKAGE_MANIFEST,manifest)
                write_json(source/INSTALL_RECEIPT,{'schema':'cinterforge.craftmaster.java-install.v1',
                    'folder':source.name,'world':export_name,'channel':selected,'sha256':details['sha256'],
                    'java_files':{n:r['sha256'] for n,r in manifest['files'].items() if not n.startswith('CinterForge/')}})
            say('World publish PASS ' + source.name + ' -> ' + bucket + '/' + key)


def setup_worlds(channel: str = 'release', *, list_only: bool = False, optional: bool = False,
                 world_name: str | None = None, expected_sha256: str | None = None) -> None:
    """Install all channel saves, or exactly one named, optionally revision-pinned save.

    Hosting uses an isolated persistent saves root through the existing
    CINTER_CRAFTMASTER_SAVES_ROOT contract. No running save is overwritten.
    """
    if expected_sha256 is not None and (world_name is None or
            not re.fullmatch(r'[0-9a-f]{64}', expected_sha256)):
        raise ValueError('A pinned world requires an exact name and lowercase SHA-256')
    if world_name is not None:
        optional = False  # An explicit deployment must never silently skip its world.
    from lifecycle.world_artifacts import catalog_entries, install_catalog_selection, install_public_worlds
    from lifecycle import r2_transport as r2
    if channel not in CHANNELS:
        raise ValueError('World channel must be internal|beta|release')
    if channel != 'internal':
        return install_public_worlds(java_saves_root(), channel, name=world_name,
                                     expected_sha256=expected_sha256, list_only=list_only,
                                     optional=optional, report=say)
    bucket, prefix = CHANNELS[channel]
    prefix = prefix.replace('/Distribution', '/Worlds', 1)
    key = prefix + '/catalog.json'
    cfg = cloudflare_config(bucket)
    if 'catalog.json' not in r2._list_remote(cfg, prefix):
        if optional:
            say('No published Java world catalog in ' + channel + '; publish first')
            return
        raise RuntimeError('No published Java world catalog in ' + channel)
    _, _, raw = r2._request(cfg, 'GET', key=key)
    if len(raw) > 4*1024**2:
        raise RuntimeError('Oversized Java world catalog')
    entries = catalog_entries(json.loads(raw))
    def private_download(name, entry, archive):
        r2._get_file(cfg, prefix + '/' + name + '/' + entry['archive'], archive, expected_size=entry['bytes'])
    return install_catalog_selection(java_saves_root(), entries, channel, name=world_name,
                                     expected_sha256=expected_sha256, list_only=list_only,
                                     optional=optional, report=say, download=private_download)


def offer_private_diagnostic_upload(world: Path, failure: str) -> None:
    """Never upload a user-owned Java save without interactive, informed consent."""
    if not sys.stdin.isatty():
        say('Diagnostic source upload NOT performed (non-interactive); original world stays local')
        return
    say('This world may contain private player information, chat and coordinates.')
    try:
        answer = input('Upload the ORIGINAL Java save to PRIVATE diagnostics for debugging? [y/N] ').strip()
    except (EOFError, KeyboardInterrupt):
        answer = ''
    if answer.casefold() not in ('y', 'yes'):
        say('Diagnostic upload declined; Java source remains local')
        return
    case_id = uuid.uuid4().hex
    prefix = 'CinterForgeCraftMaster/Diagnostics/Worlds/' + case_id
    directory = world / 'CinterForge' / 'Diagnostics' / case_id
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / 'java-source.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zipout:
        for path in sorted(world.rglob('*')):
            if path.is_relative_to(world / 'CinterForge') or path.name == 'session.lock':
                continue
            if path.is_symlink():
                raise RuntimeError('Refusing to upload Java save with symlink: ' + str(path))
            if path.is_file():
                zipout.write(path, arcname=world.name + '/' + path.relative_to(world).as_posix())
    if not archive.is_file() or archive.stat().st_size == 0:
        raise RuntimeError('Diagnostic ZIP is missing')
    record = {'schema': 'cinterforge.craftmaster.diagnostic.v1', 'case_id': case_id,
              'world': world.name, 'failure': failure,
              'archive': {'bytes': archive.stat().st_size, 'sha256': sha(archive)}}
    receipt = directory / 'case.json'
    write_json(receipt, record)
    from lifecycle import r2_transport as r2
    cfg = cloudflare_config('cdn-assets-dev')
    r2._cache_purge_settings(cfg)
    r2._put_file(cfg, prefix + '/java-source.zip', archive)
    r2._put_file(cfg, prefix + '/case.json', receipt)
    _, _, remote = r2._request(cfg, 'GET', key=prefix + '/case.json')
    if hashlib.sha256(remote).hexdigest() != sha(receipt):
        raise RuntimeError('Private diagnostic receipt verification failed')
    r2.purge_bucket_cache(cfg)
    say('PRIVATE diagnostic uploaded. Case ID: ' + case_id)
    say('Retrieve with: ./Cinter diagnostics get ' + case_id)


def diagnostics(args: list[str]) -> None:
    """List/download user-consented broken worlds from PRIVATE R2 only."""
    if not args or args[0] not in ('list', 'get'):
        raise ValueError('Usage: ./Cinter diagnostics list | diagnostics get <case-id>')
    from lifecycle import r2_transport as r2
    cfg = cloudflare_config('cdn-assets-dev')
    prefix = 'CinterForgeCraftMaster/Diagnostics/Worlds'
    if args == ['list']:
        objects = r2._list_remote(cfg, prefix)
        ids = sorted({key.split('/')[0] for key in objects if key.endswith('/case.json')})
        for case_id in ids:
            say('Private diagnostic case: ' + case_id)
        if not ids:
            say('No private diagnostic cases')
        return
    if len(args) != 2 or not __import__('re').fullmatch(r'[0-9a-f]{32}', args[1]):
        raise ValueError('Usage: ./Cinter diagnostics get <32-character-case-id>')
    case_id = args[1]
    base = prefix + '/' + case_id
    _, _, data = r2._request(cfg, 'GET', key=base + '/case.json')
    doc = json.loads(data)
    if doc.get('schema') != 'cinterforge.craftmaster.diagnostic.v1' or doc.get('case_id') != case_id:
        raise RuntimeError('Invalid private diagnostic case receipt')
    details = doc['archive']
    dest = java_saves_root() / 'CinterForge-Diagnostics' / case_id
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest / 'java-source.zip'
    r2._get_file(cfg, base + '/java-source.zip', archive, expected_size=details['bytes'])
    if sha(archive) != details['sha256']:
        archive.unlink(missing_ok=True)
        raise RuntimeError('Downloaded diagnostic world failed checksum')
    write_json(dest / 'case.json', doc)
    say('Private diagnostic downloaded: ' + str(archive))



def staged_sdk_content():
    """Read only the sealed native Stage; never open editable Story or Assets trees."""
    from lifecycle import runtime_sdk
    target = native_target()
    stage = ROOT/'Stage'/target
    data = stage/'data'
    manifest = read_stage_manifest(target)['files']
    verify_stage_inventory(stage, manifest, target)
    closure = minecraft_data.verify_craftu_deployment_sources(data, manifest)
    names = set(closure) | set(minecraft_data.content_members(data))
    sdk = runtime_sdk.release_members(BUILDS, root=data/'Projects/RuntimeSDK')
    names.update('data/Projects/RuntimeSDK/'+name for name in sdk)
    files = {}
    expected = {}
    for name in sorted(names):
        path = stage/name
        if (not path.is_file() or any(p.is_symlink() for p in (path, *path.parents))
                or sha(path) != manifest.get(name)):
            raise RuntimeError('Invalid SDK Stage member: '+str(path)+'; run CraftMaster Build and Stage')
        files[name] = path
        expected[name] = manifest[name]
    return files, expected


def build_content() -> Path:
    """Package the verified SDK and CraftU Stage closure, without provisioning."""
    from lifecycle import deployment
    from data.craftu_construct import create
    files, expected = staged_sdk_content()
    authored = REPO/'data'
    destination = ROOT/'RuntimeSDK/Distribution'
    destination.mkdir(parents=True,exist_ok=True)
    scratch_root = ROOT/'Intermediates'; scratch_root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='CraftUContent-',dir=scratch_root) as temp:
        scratch = Path(temp)
        manifest = {'schema':minecraft_data.CONTENT_SCHEMA, 'files':expected}
        receipt = scratch/'Content.json'; write_json(receipt,manifest)
        archive = scratch/'Content.zip'
        deployment.zip_files({**files,'Content.json':receipt},archive,say)
        extracted = scratch/'Verified'; extracted.mkdir()
        deployment.extract(archive,extracted,say,limit=256*1024**2)
        data = minecraft_data.verify_content(extracted,authored)
        base = data/'craftu_construction'
        count = create(base/'Project',base/'Mosaicary',(0,64,0),scratch/'Plan.mcfunction',say,
                       structures=base/'Mosaicary/Structures',data=data)
        say(f'Content plan verified: {count} commands (no terrain modified)')
        # Same archive is available to the existing Assets publisher and direct SSH.
        result = destination/'Content.zip'
        stage_craftu_site(data, destination/'craftu')
        os.replace(archive,result)
        minecraft_data.json_write(destination/'catalog.json',minecraft_data.content_receipt(result))
        say('CraftU content ready: '+str(result)+' SHA-256='+sha(result))
        return result


def story_reader(channel, cfg=None):
    """Open existing distribution URLs; private channel stays authenticated."""
    from lifecycle import r2_transport as r2
    from lifecycle import world_artifacts as artifacts
    from urllib.parse import unquote, urlsplit
    if channel != 'internal':
        return lambda url: urllib.request.urlopen(artifacts.public_request(url), timeout=90)
    cfg = cfg or cloudflare_config(CHANNELS[channel][0])
    from contextlib import contextmanager
    @contextmanager
    def open_private(url):
        root = ROOT/'Intermediates'; root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='StoryRead-', dir=root) as tmp:
            path = Path(tmp)/'Object'
            r2._get_file(cfg, unquote(urlsplit(url).path.lstrip('/')), path)
            with path.open('rb') as stream:
                yield stream
    return open_private


def publish_projects(channel, cfg, scratch, *, selection=None, protect_edits=False):
    """Publish an exact project inventory; a scoped push leaves other stories alone."""
    from lifecycle import r2_transport as r2
    from lifecycle import world_artifacts as artifacts
    m = minecraft_data
    prefix = m.projects_prefix(channel)
    root = projects_root()
    files = m.project_files(root, allow_empty=True)
    remote = r2._list_remote(cfg, prefix + '/Projects')
    base = artifacts.PUBLIC_WORLD_ORIGIN + prefix
    previous = m.project_sync_baseline(BUILDS, channel)
    old = {}
    if remote:
        with story_reader(channel, cfg)(base+'/Projects.json') as response:
            old = m.validate_project_manifest(json.load(response))
    scope = m.project_scope(files.keys() | old.keys() | previous.keys(), selection)
    if scope:
        files = {k: v for k,v in files.items() if k.startswith(scope)}
    if not files and not old and not previous:
        raise RuntimeError('No project files or previously published project to synchronize')
    manifest = {'schema': m.PROJECTS_SCHEMA, 'files': dict(old)}
    receipt = dict(previous)
    changed = 0
    conflicts = []
    manifest_path = scratch / 'Projects.json'
    with tempfile.TemporaryDirectory(prefix='ProjectFile-', dir=scratch) as temp:
        for index, (name, path) in enumerate(files.items(), 1):
            captured = Path(temp) / path.name
            try:
                entry = None
                for attempt in range(3):
                    try:
                        if path.is_symlink() or path.resolve() != path.absolute():
                            raise RuntimeError('Linked project file: ' + name)
                        with path.open('rb') as source, captured.open('wb') as output:
                            before = os.fstat(source.fileno())
                            shutil.copyfileobj(source, output, length=1024 * 1024)
                            after = os.fstat(source.fileno())
                        current = path.stat()
                    except FileNotFoundError:
                        break
                    def identity(info):
                        return (info.st_dev, info.st_ino, info.st_size,
                                info.st_mtime_ns, info.st_ctime_ns)
                    if identity(before) == identity(after) == identity(current):
                        entry = {'sha256': sha(captured), 'bytes': captured.stat().st_size}
                        break
                if entry is None:
                    raise RuntimeError('Project changed while reading; retry publication: ' + name)
                if protect_edits and entry != old.get(name) and old.get(name) != previous.get(name):
                    if entry != previous.get(name):
                        conflicts.append(name); say('Story conflict, remote preserved: '+name)
                    else:
                        say('Incoming Story change, remote preserved: '+name)
                    continue
                existing = remote.get(name, {})
                if (existing.get('size') != entry['bytes']
                        or existing.get('etag', '').lower() != r2.upload_etag(captured)):
                    say(f'Publishing Projects {index}/{len(files)}: {name}')
                    r2._put_file(cfg, prefix + '/Projects/' + name, captured)
                    changed += 1
                manifest['files'][name] = entry
                receipt[name] = entry
            finally:
                captured.unlink(missing_ok=True)
    removed = []
    for name, entry in old.items():
        if name in files or (scope and not name.startswith(scope)):
            continue
        if protect_edits and entry != previous.get(name):
            if name in previous:
                conflicts.append(name); say('Story deletion conflict, remote preserved: '+name)
            else:
                say('Incoming Story file, remote preserved: '+name)
            continue
        manifest['files'].pop(name, None); receipt.pop(name, None); removed.append(name)
    for name in list(receipt):
        if (not scope or name.startswith(scope)) and name not in files and name not in old:
            receipt.pop(name)
    # Commit the inventory before deleting obsolete objects. An old manifest
    # must never refer to a file that this publication has already deleted.
    m.json_write(manifest_path, manifest)
    r2._put_file(cfg, prefix + '/Projects.json', manifest_path)
    r2.purge_bucket_cache(cfg)
    with story_reader(channel, cfg)(base+'/Projects.json') as response:
        if json.load(response) != manifest:
            raise RuntimeError('Projects manifest verification failed')
    for name in removed:
        r2._request(cfg, 'DELETE', key=prefix+'/Projects/'+name)
        say('Removed unpublished Story file: '+name)
    if removed:
        r2.purge_bucket_cache(cfg)
    m.save_project_sync(BUILDS, channel, receipt)
    say(f'Published InteractiveFiction Projects: {changed} uploaded; {len(removed)} removed')
    if conflicts:
        raise RuntimeError('Story synchronization conflicts; remote files preserved: '+', '.join(conflicts))
    say('Projects: ' + base + '/Projects/')


def story_operation(action, channel, selection=None):
    from lifecycle import r2_transport as r2
    m = minecraft_data
    if channel not in CHANNELS:
        raise ValueError('Story channel must be internal|beta|release')
    origin = m.content_artifacts().PUBLIC_WORLD_ORIGIN
    if action == 'report':
        result = m.story_sync_status(BUILDS, channel, story_reader(channel), origin, selection=selection)
        print(json.dumps(result, sort_keys=True), flush=True)
        return result
    if action == 'setup':
        return m.restore_projects(BUILDS, channel, story_reader(channel), origin, say,
                                  selection=selection, protect_edits=True)
    if action == 'publish':
        if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS') == '1':
            raise RuntimeError('Publishing disabled on this machine')
        cfg = cloudflare_config(CHANNELS[channel][0]); r2._cache_purge_settings(cfg)
        root = ROOT/'Intermediates'; root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='StoryPublish-',dir=root) as tmp:
            return publish_projects(channel, cfg, Path(tmp), selection=selection, protect_edits=True)
    raise ValueError('Unknown Story operation')


def publish_content_channel(channel, *, archive=None, projects=False):
    from lifecycle import r2_transport as r2
    m=minecraft_data
    prefix=m.content_prefix(channel)
    cfg=cloudflare_config(CHANNELS[channel][0])
    r2._cache_purge_settings(cfg)
    # Check the source tree before changing the public content channel.
    if projects: m.project_files(projects_root())
    archive=archive or build_content(); record=m.content_receipt(archive)
    key=prefix+'/'+record['sha256']+'.zip'
    (ROOT/'Intermediates').mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ContentPublish-',dir=ROOT/'Intermediates') as tmp:
        scratch=Path(tmp); check=scratch/'verify.zip'
        if record['sha256']+'.zip' not in r2._list_remote(cfg,prefix): r2._put_file(cfg,key,archive)
        r2._get_file(cfg,key,check,expected_size=record['bytes'])
        if m.content_receipt(check)!=record: raise RuntimeError('R2 content verification failed')
        check.unlink(); r2.purge_bucket_cache(cfg)
        a=m.content_artifacts(); base=a.PUBLIC_WORLD_ORIGIN+prefix
        open_url=story_reader(channel,cfg)
        m.download_content_archive(open_url,base,record,check,say)
        catalog=scratch/'catalog.json'; write_json(catalog,record)
        r2._put_file(cfg,prefix+'/catalog.json',catalog)
        r2.purge_bucket_cache(cfg)
        if m.download_content_catalog(open_url,base)!=record: raise RuntimeError('Public content catalog verification failed')
        if projects: publish_projects(channel, cfg, scratch, protect_edits=True)
    say('Published CraftU content '+channel+': '+record['sha256'])


def package(target: str, *, allow_wine: bool = False, deployment: bool = False) -> dict:
    staging = ROOT / 'Stage' / target
    if deployment and target != 'linux':
        raise ValueError('Named deployment requires Linux Stage')
    binary, data = validate_staged(target)
    # A valid but older Stage must not be republished after Java Setup selects
    # a newer patch. The separate deployment controller carries the same pin.
    minecraft_data.require_packaged_java_pin(data)
    manifest_bytes = (staging / 'manifest.json').read_bytes()
    stage_manifest = json.loads(manifest_bytes)
    members = set(stage_manifest['files']) | {'manifest.json'}
    resources = {name.removeprefix('data/'): digest for name, digest in stage_manifest['files'].items()
                 if name.startswith('data/')}
    if deployment:
        # Same resource contract as remote installation, before any network I/O.
        # Normal runtime launch does not call this path.
        verify_stage_inventory(staging, stage_manifest['files'], target)
        asset_check(data)
        scope = 'deployment-unverified'  # No fabricated Test receipt. Never used for R2 release.
    else:
        acceptance_file = acceptance_root(target) / 'acceptance.json'
        if not acceptance_file.is_file():
            raise RuntimeError('Cannot publish ' + target + ': real native conversion acceptance has not passed')
        accepted = json.loads(acceptance_file.read_text(encoding='utf-8'))
        if (accepted.get('schema') != 'cinterforge.craftmaster.acceptance.v1'
                or accepted.get('target') != target or accepted.get('result', {}).get('status') != 'PASS'
                or accepted.get('result', {}).get('incremental', {}).get('status') != 'PASS'
                or accepted.get('binary_sha256') != sha(binary) or accepted.get('version') != VERSION or
                not accepted_stage_resources(accepted, resources)):
            raise RuntimeError('Cannot publish ' + target + ': conversion acceptance is stale')
        scope = accepted.get('execution_scope', 'native')
        if scope not in ('native', 'linux-x64-guest', 'wine-x64') or (scope == 'wine-x64' and (target != 'win' or not allow_wine)) or (scope == 'linux-x64-guest' and target != 'linux'):
            raise RuntimeError('Cannot publish ' + target + ': acceptance execution scope does not qualify for this channel')
        dlls = {name.removeprefix('bin/'): digest for name, digest in stage_manifest['files'].items()
                if name.startswith('bin/') and name != 'bin/' + binary.name}
        if accepted.get('runtime_dlls', {}) != dlls:
            raise RuntimeError('Cannot publish ' + target + ': tested DLL closure is stale')
    distribution = ROOT / 'Distribution'
    distribution.mkdir(parents=True, exist_ok=True)
    archive = distribution / ('CinterForgeCraftMaster-' + target + '.zip')
    pending = archive.with_name(archive.name + '.part')
    try:
        with ZipFile(pending, 'w', ZIP_DEFLATED, compresslevel=6) as out:
            for index, member in enumerate(sorted(members), 1):
                if index == 1 or index % 100 == 0 or index == len(members):
                    say(f'Packaging {target}: {index}/{len(members)} files')
                from lifecycle.world_artifacts import safe_member
                relative = safe_member(member)
                file = staging.joinpath(*relative.parts)
                if file.is_symlink() or not file.is_file() or file.resolve() != staging.resolve().joinpath(*relative.parts):
                    raise RuntimeError('Missing or unsafe staged package member: ' + member)
                rel = Path('CinterForgeCraftMaster') / relative
                # Preserve executable permissions in mac/linux ZIPs.
                item = __import__('zipfile').ZipInfo(rel.as_posix())
                item.create_system = 3
                item.external_attr = ((stat.S_IFREG | (0o755 if file.parent.name == 'bin' and target != 'win' else 0o644)) << 16)
                item.compress_type = ZIP_DEFLATED
                with file.open('rb') as src, out.open(item, 'w') as dst:
                    shutil.copyfileobj(src, dst)
        with ZipFile(pending) as check:
            expected = {**stage_manifest['files'], 'manifest.json': hashlib.sha256(manifest_bytes).hexdigest()}
            for member, digest in expected.items():
                actual = hashlib.sha256()
                with check.open('CinterForgeCraftMaster/' + member) as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        actual.update(block)
                if actual.hexdigest() != digest:
                    raise RuntimeError('Stage changed during packaging: ' + member)
        os.replace(pending, archive)
    finally:
        pending.unlink(missing_ok=True)
    say('Publish package PASS ' + target + ': ' + str(archive))
    return {'filename': archive.name, 'bytes': archive.stat().st_size, 'sha256': sha(archive),
            'platform': target, 'version': VERSION, 'converter_linked': True, 'execution_scope': scope}


def publish(channel: str, targets: tuple[str, ...] | None = None, *, prepared=None, controller=None) -> None:
    """Publish validated native builds; world packages use explicit publish world.

    CraftMaster owns all three native platform artifacts. Consumers do not
    publish them. Each target needs its own real native acceptance receipt.
    """
    if channel not in ('dryrun', *CHANNELS):
        raise ValueError('Publish channel must be dryrun|internal|beta|release')
    targets = targets if targets is not None else TARGETS
    artifacts = prepared if prepared is not None else {target: package(target, allow_wine=channel != 'release') for target in targets}
    root = ROOT / 'Distribution'
    if 'linux' in artifacts and controller is None:
        from lifecycle import deployment
        controller = deployment.package_controller(sys.modules[__name__], root/'CinterForgeCraftMaster-Controller.zip')
    worlds = {}  # World publication is explicit: ./Cinter publish world.
    root = ROOT / 'Distribution'
    bucket_prefix = CHANNELS.get(channel, CHANNELS['release'])[1]
    # World assets are siblings of Distribution, separated by channel just like
    # the executables. In particular none of Maps/ is recursively published.
    world_prefix = bucket_prefix.replace('/Distribution', '/Worlds', 1)
    manifest = {'schema': SCHEMA, 'version': VERSION, 'channel': channel,
                'capabilities': {'java_to_bedrock': True, 'maps': True, 'pff': True},
                'artifacts': artifacts, 'worlds': worlds, 'worlds_prefix': world_prefix}
    if controller is not None: manifest['deployment_controller'] = controller
    write_json(root / 'manifest.json', manifest)
    from lifecycle import r2_transport as r2
    from lifecycle.world_artifacts import public_request, public_http_error
    from urllib.parse import quote

    def config(bucket: str) -> dict:
        path = Path(os.environ.get('CINTERFORGE_CLOUDFLARE_CONFIG') or
                    os.environ.get('CINTER_CLOUDFLARE_CONFIG') or
                    str(Path.home() / 'cfdev/config.json')).expanduser()
        return r2._load_config(path, 'auto', required_bucket=bucket)

    jobs: list[tuple[Path, str, dict]] = []
    for target, details in artifacts.items():
        jobs.append((root / details['filename'], bucket_prefix + '/' + details['filename'], details))
    if controller is not None:
        jobs.append((root/controller['filename'], bucket_prefix+'/'+controller['filename'], controller))
    say('Publish validated ' + str(len(artifacts)) + ' native build(s) and ' +
        str(len(worlds)) + ' world(s); ' + str(len(jobs)) + ' files total')
    if channel == 'dryrun':
        for route in ('internal', 'release'):
            bucket, prefix = CHANNELS[route]
            cfg = config(bucket)
            r2._list_remote(cfg, prefix)
            say('Publish dryrun read-only connection PASS ' + route + ' (' + bucket + ')')
        say('Publish DRYRUN PASS: validated build and world files, zero uploads')
        return
    if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS') == '1':
        raise RuntimeError('Publishing explicitly disabled on this setup/test machine')
    bucket, prefix = CHANNELS[channel]
    cfg = config(bucket)
    r2._cache_purge_settings(cfg)
    previous = r2._list_remote(cfg, prefix)
    with tempfile.TemporaryDirectory(prefix='craftmaster-publish-', dir=root) as temp:
        for index, (source, key, details) in enumerate(jobs):
            # Guard against source mutation during a long publish. Every file
            # was validated before packaging; inspect its fingerprint again.
            if source.stat().st_size != details['bytes'] or sha(source) != details['sha256']:
                raise RuntimeError('World/build artifact changed during publication: ' + str(source))
            r2._put_file(cfg, key, source)
            received = Path(temp) / ('verify-' + str(index))
            r2._get_file(cfg, key, received, expected_size=details['bytes'])
            if sha(received) != details['sha256']:
                raise RuntimeError('R2 checksum mismatch: ' + key)
            received.unlink()
            say('Publish R2 roundtrip PASS ' + key)
        if channel in ('beta', 'release'):
            r2.purge_bucket_cache(cfg)
            for source, key, details in jobs:
                url = 'https://cinterforge.ucreg.io/' + quote(key, safe='/')
                say('Public verification ' + url)
                digest = hashlib.sha256()
                size = 0
                try:
                    with urllib.request.urlopen(public_request(url), timeout=90) as stream:
                        for block in iter(lambda: stream.read(1024 * 1024), b''):
                            digest.update(block)
                            size += len(block)
                            if size > details['bytes']:
                                raise RuntimeError('Unexpected public build length: ' + url)
                except urllib.error.HTTPError as error:
                    raise RuntimeError(public_http_error(error, url) +
                                       '; authenticated R2 verification passed; manifest not updated. '
                                       'Check custom-domain access rules; retry Publish.') from error
                if size != details['bytes'] or digest.hexdigest() != details['sha256']:
                    raise RuntimeError('Public CDN file not yet verifiable: ' + url)
            say('Public builds and Worlds HTTP verification PASS')
        # Commit the version manifest only once every binary/world file is live.
        manifest_path = root / 'manifest.json'
        r2._put_file(cfg, prefix + '/manifest.json', manifest_path)
        _, _, remote_manifest = r2._request(cfg, 'GET', key=prefix + '/manifest.json')
        if hashlib.sha256(remote_manifest).hexdigest() != sha(manifest_path):
            raise RuntimeError('R2 manifest roundtrip mismatch')
    r2.purge_bucket_cache(cfg)
    if channel in ('beta', 'release'):
        url = 'https://cinterforge.ucreg.io/' + quote(prefix + '/manifest.json', safe='/')
        say('Public verification ' + url)
        expected_manifest = (root / 'manifest.json').read_bytes()
        try:
            with urllib.request.urlopen(public_request(url), timeout=90) as stream:
                published_manifest = stream.read(len(expected_manifest) + 1)
        except urllib.error.HTTPError as error:
            raise RuntimeError(public_http_error(error, url) +
                               '; authenticated manifest upload verified; public verification failed. '
                               'Check custom-domain access rules; retry Publish.') from error
        if published_manifest != expected_manifest:
            raise RuntimeError('Public CDN manifest not yet verifiable: ' + url)
    for name in worlds:
        if channel in ('beta', 'release'):
            say('World viewer: https://cinterforge.ucreg.io/' + world_prefix + '/' +
                quote(name, safe='') + '/' + quote(name, safe='') + '.htm')
        else:
            say('World output: ' + bucket + '/' + world_prefix + '/' + name)
    say(f'Publish PASS {channel} -> {bucket}/{prefix} + {world_prefix}; previous remote entries: {len(previous)}')


def deployment_password(name):
    import getpass, warnings
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try: password = getpass.getpass('Administrator password for '+name+': ')
        except (getpass.GetPassWarning, EOFError) as exc:
            raise ValueError('Supply the administrator password using an interactive terminal') from exc
    if not password or len(password.encode('utf-8'))>1024 or any(ord(c)<32 for c in password):
        raise ValueError('Invalid administrator password')
    return password


def publish_destinations(destinations, *, platforms=None, build_first=False):
    """Package once, publish to Cloudflare, then deploy exactly those files."""
    from lifecycle import deployment
    destinations = tuple(dict.fromkeys(destinations))
    channels = tuple(d for d in destinations if d in CHANNELS)
    servers = tuple(d for d in destinations if d not in CHANNELS)
    if not channels or any(d not in deployment.targets() for d in servers):
        raise ValueError('Expected one or more publication channels and configured deployment names')
    if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS')=='1':
        raise RuntimeError('Publishing disabled on this machine')
    platforms = platforms or (('linux',) if servers else TARGETS)
    if servers and 'linux' not in platforms:
        raise ValueError('Live deployment requires a Linux build')
    passwords = {name:deployment_password(name) for name in servers}
    for name in servers: deployment.target(name)
    if build_first:
        for platform in platforms: run_platform_lifecycle(platform, ('setup','build','stage','test'))
    artifacts = {platform:package(platform,allow_wine='release' not in channels) for platform in platforms}
    root=ROOT/'Distribution'
    controller = deployment.package_controller(sys.modules[__name__], root/'CinterForgeCraftMaster-Controller.zip') if 'linux' in artifacts else None
    for channel in channels:
        publish(channel, platforms, prepared=artifacts, controller=controller)
    for name in servers:
        if build_first:
            deployment.local(sys.modules[__name__], 'setup', name)
        for entry in (artifacts['linux'], controller):
            if sha(root/entry['filename']) != entry['sha256']:
                raise RuntimeError('Prepared deployment changed after publication: '+entry['filename'])
        deployment.local(sys.modules[__name__], 'publish', name, admin_password=passwords[name],
                         application_archive=root/artifacts['linux']['filename'],
                         controller_archive=root/controller['filename'])


def deploy_published(channel, name):
    """Download a released application and matching controller; no local Stage."""
    from lifecycle import deployment
    if channel not in CHANNELS: raise ValueError('Deploy channel must be internal|beta|release')
    if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS')=='1': raise RuntimeError('Deployment disabled on this machine')
    deployment.target(name)
    reader = story_reader(channel)
    base = minecraft_data.content_artifacts().PUBLIC_WORLD_ORIGIN + CHANNELS[channel][1] + '/'
    with reader(base+'manifest.json') as response:
        doc = json.load(response)
    if doc.get('schema') != SCHEMA or doc.get('channel') != channel:
        raise RuntimeError('Invalid published CraftMaster manifest')
    linux = doc.get('artifacts',{}).get('linux',{})
    controller = doc.get('deployment_controller',{})
    if (linux.get('platform')!='linux' or linux.get('converter_linked') is not True or
            linux.get('execution_scope') not in ('native','linux-x64-guest')):
        raise RuntimeError('Published Linux artifact is not accepted for deployment')
    entries = ((linux,'CinterForgeCraftMaster-linux.zip',2*1024**3),
               (controller,'CinterForgeCraftMaster-Controller.zip',64*1024**2))
    for entry, filename, limit in entries:
        if (entry.get('filename')!=filename or entry.get('version')!=doc.get('version') or
                not isinstance(entry.get('version'),str) or not entry['version'] or
                not re.fullmatch(r'[0-9a-f]{64}',str(entry.get('sha256'))) or
                type(entry.get('bytes')) is not int or not 0<entry['bytes']<=limit):
            raise RuntimeError('Invalid or missing published deployment artifact: '+filename)
    password = deployment_password(name)
    root = ROOT/'Intermediates'; root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='Deploy-',dir=root) as temp:
        paths=[]
        for entry, filename, _ in entries:
            path=Path(temp)/filename; h=hashlib.sha256(); count=0
            say('Downloading published '+channel+' '+filename)
            with reader(base+filename) as source, path.open('xb') as output:
                for chunk in iter(lambda:source.read(1024*1024),b''):
                    count+=len(chunk)
                    if count>entry['bytes']: raise RuntimeError('Oversized deployment artifact: '+filename)
                    h.update(chunk); output.write(chunk)
            if count!=entry['bytes'] or h.hexdigest()!=entry['sha256']:
                raise RuntimeError('Published deployment checksum mismatch: '+filename)
            say('Verified published '+filename); paths.append(path)
        deployment.local(sys.modules[__name__], 'publish', name, admin_password=password,
                         application_archive=paths[0],controller_archive=paths[1])


def run_platform_lifecycle(target: str, actions: tuple[str, ...], world_name: str | None = None) -> None:
    if (native_target() != 'mac' or target not in ('linux', 'win') or
            os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT') or toolchain_path(target)):
        for action in actions:
            if action == 'test':
                test(target, world_name)
            else:
                globals()[action](target)
        return
    if world_name is not None:
        raise RuntimeError('Selected-world acceptance requires its native Minecraft host')
    if actions == ('stage',):
        return stage(target)
    terminal = REPO.parent / 'CinterForgeTerminal'
    if not (terminal / 'host/lifecycle/craftmaster_dependency.py').is_file():
        raise RuntimeError('Foreign developer builds require the existing CinterForgeTerminal toolchain producer checkout')
    saves = java_saves_root()
    previous = os.environ.get('CINTER_CRAFTMASTER_SAVES_ROOT')
    os.environ['CINTER_CRAFTMASTER_SAVES_ROOT'] = str(saves)
    sys.path.insert(0, str(terminal))
    try:
        from host.lifecycle.unpacked_release import setup_restore_if_needed
        from host.lifecycle.amd64_backend import managed_amd64_backend
        from host.lifecycle.craftmaster_dependency import _guest_lifecycle
        from host.windows.windows_environment import WindowsCrossEnvironment
        from host.windows.windows_runtime_dlls import stage_cross
        if 'setup' in actions:
            (ROOT / 'Setup' / (target + '.json')).unlink(missing_ok=True)
            leveldb_source(acquire=True)
            setup_restore_if_needed(BUILDS)
            runtime = setup_runtime_env('win', offline=False, foreign_test=True) if target == 'win' else None
        with managed_amd64_backend(BUILDS, setup='setup' in actions):
            cross = WindowsCrossEnvironment(BUILDS).ensure_portable_image()
            for action in actions:
                if action == 'setup':
                    if target == 'win':
                        cross.prepare_wine_runtime()
                    _guest_lifecycle(BUILDS, action, target, cross=cross)
                    if runtime is not None:
                        receipt = read_setup_receipt(target)
                        receipt['server_runtime_env'] = runtime
                        write_json(ROOT / 'Setup' / (target + '.json'), receipt)
                elif action == 'build':
                    (ROOT / 'Build' / target / 'receipt.json').unlink(missing_ok=True)
                    _guest_lifecycle(BUILDS, action, target, cross=cross)
                    if target == 'win':
                        binary, receipt = valid_build(target)
                        receipt_path = binary.parent / 'receipt.json'
                        receipt_path.unlink()
                        # Resolve the actual recursive PE imports using the pinned SDK;
                        # an old DLL must never substitute for an SDK-owned file.
                        with tempfile.TemporaryDirectory(prefix='craftmaster-dlls-', dir=binary.parent) as scratch:
                            folder = Path(scratch)
                            dlls = stage_cross(BUILDS, cross, folder, (binary,))
                            for name in dlls:
                                shutil.copy2(folder / name, binary.parent / name)
                        receipt['runtime_dlls'] = dlls
                        write_json(receipt_path, receipt)
                elif action == 'stage':
                    stage(target)
                elif action == 'test':
                    root = acceptance_root(target)
                    root.mkdir(parents=True, exist_ok=True)
                    (root / 'acceptance.json').unlink(missing_ok=True)
                    python = None
                    if target == 'win':
                        runtime = read_setup_receipt(target).get('server_runtime_env')
                        if not isinstance(runtime, dict):
                            raise RuntimeError('Missing verified Windows RuntimeEnv; run ./Cinter setup win')
                        archive, _, _ = _runtime_env_paths('win', 'x64')
                        if runtime.get('archive') != str(archive):
                            raise RuntimeError('Windows RuntimeEnv Setup receipt archive mismatch')
                        python = cached_host_runtime(archive, 'win', arch='x64')
                    _guest_lifecycle(BUILDS, action, target, cross=cross, acceptance=root, test_python=python)
                    accepted_path = root / 'acceptance.json'
                    if not accepted_path.is_file():
                        raise RuntimeError('Guest conversion Test did not issue a receipt')
                    accepted = json.loads(accepted_path.read_text(encoding='utf-8'))
                    expected_scope = 'wine-x64' if target == 'win' else 'linux-x64-guest'
                    if (accepted.get('execution_scope') != expected_scope or
                            accepted.get('result', {}).get('status') != 'PASS' or
                            accepted.get('result', {}).get('incremental', {}).get('status') != 'PASS'):
                        accepted_path.unlink()
                        raise RuntimeError('Guest conversion Test receipt failed acceptance')
                else:
                    raise ValueError('Unexpected platform lifecycle action: ' + action)
    finally:
        sys.path.remove(str(terminal))
        if previous is None:
            os.environ.pop('CINTER_CRAFTMASTER_SAVES_ROOT', None)
        else:
            os.environ['CINTER_CRAFTMASTER_SAVES_ROOT'] = previous


def dispatch(args: list[str]) -> None:
    if not args or args == ['report']:
        if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
            raise RuntimeError('World report requires a native Minecraft host')
        # Reuse an already running owner instead of starting a competing host.
        from http.client import HTTPConnection
        connection = HTTPConnection('127.0.0.1', 20330, timeout=3)
        try:
            connection.request('GET', '/admin/')
            response = connection.getresponse()
            if response.status != 200 or b'data-hosted data-management' not in response.read(1024 * 1024):
                raise RuntimeError('Port 20330 is occupied by a different service')
        except ConnectionRefusedError:
            return start_craftmaster(open_browser=True)
        finally:
            connection.close()
        import webbrowser
        webbrowser.open('http://127.0.0.1:20330/admin/')
        return
    if args[0] in ('--help', '-h', 'help'):
        print('Usage: ./Cinter [report]  (CraftMaster Admin Console)\n'
              '       ./Cinter setup|build|stage|test|all [mac|linux|win|all] [world name]\n'
              '       ./Cinter publish world ["<worldname>" <internal|beta|release|all>]\n'
              '       ./Cinter publish atlas "<worldname>" <internal|beta|release|all>\n'
              '       ./Cinter setup data | setup java | setup status mac|linux|win | build data | build mappings | build draft-mappings\n'
              '       ./Cinter status resources mac|linux|win (Build-time resource freshness)\n'
              '       ./Cinter setup worlds [internal|beta|release ["<worldname>" [<sha256>]]]\n'
              '       ./Cinter worlds [internal|beta|release|local]\n'
              '       ./Cinter convert "<worldname>"\n'
              '       ./Cinter test story (offline native Story and conversation smoke)\n'
              '       ./Cinter npc preview <java|bedrock> <STORY-id> <person-id> <player> [page]\n'
              '       ./Cinter start craftmaster (persistent management report on port 20330)\n'
              '       ./Cinter start java "<worldname>" [--memory-mib MIB] [--check]\n'
              '       ./Cinter start bedrock "<worldname>" (local standalone Endstone display candidate)\n'
              '       ./Cinter diagnostics list | diagnostics get <case-id>\n'
              '       ./Cinter publish [craftmaster] [dryrun|internal|beta|release]\n'
              '       ./Cinter publish <channel> [channel ...] [configured deployment ...]\n'
              '       ./Cinter all linux publish <channel> [configured deployment ...]\n'
              '       ./Cinter deploy <channel> <configured deployment>\n'
              '       ./Cinter setup|test <configured deployment>\n'
              '       ./Cinter report|setup|publish assets|stories <channel|configured deployment> [--select resource] [--replace]\n'
              '       ./Cinter publish assets|stories <destination> [destination ...] [--select resource] [--replace]\n'
              '       ./Cinter report|setup|publish content internal (private Builds content)\n'
              '       ./Cinter build sdk | stage sdk | setup sdk internal|beta|release|local|<configured deployment>\n'
              '       ./Cinter publish sdk <internal|beta|release|local|configured deployment> [...]\n'
              '       ./Cinter publish <configured deployment> <admin_pass>\n'
              '       ./Cinter setup worlds <configured deployment> "<worldname>"\n'
              '       ./Cinter publish world|atlas \"<worldname>\" <configured deployment>\n'
              '       ./Cinter publish domain "<worldname>" <configured deployment>\n'
              '       ./Cinter unpublish [world "<worldname>"] <configured deployment>\n'
              '       ./Cinter all linux publish <configured deployment> <admin_pass>')
        return
    action = args[0]
    if args[:2] == ['status', 'resources'] and len(args) == 3 and args[2] in TARGETS:
        return require_current_resources(args[2])
    if args[:2] == ['npc', 'preview']:
        from lifecycle.npc_ui import ID, preview_command
        if len(args) not in (6, 7) or not ID.fullmatch(args[3]) or not args[3].startswith('STORY-'):
            raise ValueError('Usage: ./Cinter npc preview <java|bedrock> <STORY-id> <person-id> <player> [page]')
        from data.craftu_construct import authored_projects_root
        project = authored_projects_root(REPO, BUILDS) / args[3]
        page = int(args[6]) if len(args) == 7 else 1
        print(preview_command(project, args[4], args[2], args[5], page))
        return
    if args == ['test','story']:
        if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
            raise RuntimeError('Story acceptance requires the native authoring host')
        from lifecycle.story_sessions import Sessions, smoke
        target = native_target()
        from data.craftu_construct import authored_projects_root
        sessions = Sessions(authored_projects_root(REPO, BUILDS), ROOT/'Intermediates/StorySessions',
                            lambda: story_runtime(target))
        try: return smoke(sessions)
        finally: sessions.close()
    if args[:2] == ['story','attach']:
        from lifecycle.story_sessions import ID
        if len(args) not in (4,7) or not ID.fullmatch(args[2]) or not args[2].startswith('STORY-'):
            raise ValueError('Usage: ./Cinter story attach <STORY-id> <Java-save-folder> [x y z]')
        name = args[3]
        if name in ('','.','..') or '/' in name or '\\' in name or ':' in name:
            raise ValueError('Specify the actual Java save folder name')
        origin = list(map(int,args[4:])) if len(args)==7 else None
        from data.craftu_construct import authored_projects_root, story_project
        project = story_project(args[2], REPO, build_runtime_data(native_target()), authored_projects_root(REPO, BUILDS))
        target = minecraft_data.attach_story_item_packs(project,java_saves_root()/name,origin)
        say('World Story resources: '+str(target))
        return
    if args[:2] == ['build','story-packs']:
        from lifecycle.story_sessions import ID
        if len(args) != 3 or not ID.fullmatch(args[2]) or not args[2].startswith('STORY-'):
            raise ValueError('Usage: ./Cinter build story-packs <STORY-id>')
        from data.craftu_construct import authored_projects_root
        receipt = minecraft_data.build_story_item_packs(authored_projects_root(REPO, BUILDS)/args[2])
        say('Story item packs: '+str(receipt.parent))
        return
    if len(args) >= 3 and action in ('report', 'setup', 'publish') and args[1:3] == ['content', 'internal']:
        if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
            raise RuntimeError('Library synchronization requires the native authoring host')
        import argparse
        from lifecycle import library_sync
        parser = argparse.ArgumentParser(prog=f'./Cinter {action} content internal')
        if action != 'report':
            parser.add_argument('--replace', action='store_true')
        options = parser.parse_args(args[3:])
        result = library_sync.operation(sys.modules[__name__], 'content', action, 'internal',
                                        replace=getattr(options, 'replace', False))
        if action == 'report':
            print(json.dumps(result, sort_keys=True), flush=True)
        return
    if len(args)==3 and args[:2]==['setup','sdk']:
        if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
            raise RuntimeError('Content installation requires a native host')
        from lifecycle import deployment
        destination=args[2]; url=None
        if destination not in ('local','internal','beta','release'):
            url=os.environ.get('CINTER_CRAFTMASTER_INTERSERVER_URL') or 'https://'+deployment.target(destination)['publicHost']
        # A repository checkout can install content without a staged application.
        if destination=='internal':
            return minecraft_data.setup_content(BUILDS,REPO/'data',destination,private_reader=story_reader(destination), sdk=True)
        return minecraft_data.setup_content(BUILDS,REPO/'data',destination,interserver_url=url, sdk=True,
                                            local_directory=ROOT/'RuntimeSDK/Distribution')
    if len(args)>=3 and action in ('report','setup','publish') and args[1] in ('assets','stories'):
        if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
            raise RuntimeError('Library synchronization requires the native authoring host')
        from lifecycle import deployment, library_sync
        values=list(args[2:]); selection=None; replace=False
        if '--replace' in values:
            if action=='report': raise ValueError('--replace requires setup or publish')
            values.remove('--replace'); replace=True
        if '--select' in values:
            at=values.index('--select')
            if at!=len(values)-2: raise ValueError('Use --select followed by one resource')
            selection=values.pop(); values.pop()
        known=set(CHANNELS)|set(deployment.targets())
        # Retain the old single-channel positional resource selection.
        if len(values)==2 and values[0] in known and values[1] not in known and selection is None:
            selection=values.pop()
        if not values or any(v not in known for v in values) or (action!='publish' and len(values)!=1):
            raise ValueError('Expected a configured source or one or more publication destinations')
        # Pin the same source inventory for a multi-destination publication.
        expected_local=library_sync.inventory(library_sync.library_root(BUILDS,args[1]),args[1]) if action=='publish' and len(values)>1 else None
        for dest in dict.fromkeys(values):
            options={'replace':replace,'expected_local':expected_local,'require_equal':expected_local is not None} if replace or expected_local is not None else {}
            result=library_sync.operation(sys.modules[__name__],args[1],action,dest,selection,**options)
            if action=='report': print(json.dumps(result,sort_keys=True),flush=True)
        return
    if len(args)>=3 and args[:2]==['publish','sdk']:
        if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT') or os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS')=='1':
            raise RuntimeError('SDK publication requires the native authoring host')
        from lifecycle import deployment
        destinations = list(dict.fromkeys(args[2:]))
        if not destinations or any(d not in (*CHANNELS,'local') and d not in deployment.targets() for d in destinations):
            raise ValueError('Unknown SDK destination')
        archive = build_content()
        archive_hash = sha(archive)
        for d in destinations:
            say(f'SDK publication destination: {d}; SHA-256={archive_hash}')
            if sha(archive) != archive_hash:
                raise RuntimeError('SDK archive changed during publication')
            if d in CHANNELS:
                publish_content_channel(d, archive=archive, projects=False)
            elif d == 'local':
                minecraft_data.setup_content(BUILDS,REPO/'data','local',sdk=True,
                                             local_directory=ROOT/'RuntimeSDK/Distribution')
            else:
                deployment.local(sys.modules[__name__], 'content', d, content_archive=archive)
            say(f'SDK publication PASS: {d}; SHA-256={archive_hash}')
        return
    if len(args)==2 and args[1]=='content':
        raise ValueError('Use setup or publish content internal for the shared Builds folders')
    if len(args)>=2 and args[1]=='content':
        raise ValueError('Builds content synchronization is internal only')
    if len(args)==3 and args[0]=='deploy-serversdk':
        from lifecycle import deployment
        return deployment.local(sys.modules[__name__], 'server-sdk', args[1], content_archive=Path(args[2]).resolve())
    # A compiler guest is an offline software producer, not a Minecraft
    # installation. Do not run world commands (or selected-world acceptance)
    # using its reference mount or its disposable local home.
    if os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
        fixture_test = isolated_guest_acceptance() and args == ['test', native_target()]
        if not fixture_test and (action not in ('setup', 'build', 'stage') or (
                action == 'setup' and len(args) > 1 and args[1] == 'worlds')):
            raise RuntimeError('World and Test/Publish commands require a native Minecraft host')
    if action=='deploy' and len(args)==3:
        return deploy_published(args[1],args[2])
    if action=='publish' and len(args)>2 and args[1] in CHANNELS:
        return publish_destinations(args[1:])
    if action=='all' and len(args)>=4 and args[1] in (*TARGETS,'all') and args[2]=='publish' and args[3] in CHANNELS:
        if args[1]!='all' or len(args)>4:
            return publish_destinations(args[3:], platforms=targets_for(args[1]), build_first=True)
    # Named remote targets extend only the existing lifecycle, not native platform selectors.
    if not os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
        from lifecycle import deployment
        candidate = None
        admin_password = None
        operation = action
        world = None
        if action in ('setup', 'test') and len(args) == 2:
            candidate = args[1]
        elif action == 'setup' and len(args) == 4 and args[1] == 'worlds':
            candidate, operation, world = args[2], 'retrieve', args[3]
        elif action == 'publish' and len(args) in (2,3):
            candidate = args[1]
            if len(args)==3: admin_password=args[2]
        elif action == 'publish' and len(args) == 4 and args[1] in ('world', 'atlas', 'domain'):
            candidate, operation, world = args[3], args[1], args[2]
        elif action == 'unpublish' and len(args) == 2:
            candidate, operation = args[1], 'unpublish'
        elif action == 'unpublish' and len(args) == 4 and args[1] == 'world':
            candidate, operation, world = args[3], 'unpublish', args[2]
        elif action == 'all' and len(args) in (4,5) and args[1:3] == ['linux', 'publish']:
            candidate, operation = args[3], 'all'
            if len(args)==5: admin_password=args[4]
        if candidate and candidate not in deployment.RESERVED and candidate in deployment.targets():
            if operation in ('all','publish'):
                if not admin_password or len(admin_password.encode('utf-8'))>1024 or any(ord(c)<32 for c in admin_password): raise ValueError('Supply a valid administrator password on every deployment')
                if operation == 'all':
                    run_platform_lifecycle('linux', ('setup', 'build', 'stage', 'test'))
                    deployment.local(sys.modules[__name__], 'setup', candidate)
                return deployment.local(sys.modules[__name__], 'publish', candidate, admin_password=admin_password)
            return deployment.local(sys.modules[__name__], operation, candidate, world)
    if args in (['setup', 'data'], ['setup', 'java']):
        if args[1] == 'data':
            setup_mosaicary_structures()
        return setup_minecraft_data(native_target(), offline=os.environ.get('CINTER_CRAFTMASTER_DATA_OFFLINE') == '1')
    if args[:2] == ['setup', 'status']:
        # Host-side status reads completed Setup receipts; no resource scan.
        selected = tuple(args[2:])
        if not selected or any(target not in TARGETS for target in selected):
            raise ValueError('Usage: ./Cinter setup status mac|linux|win [more targets]')
        for target in selected:
            receipt = read_setup_receipt(target)
            entry = receipt.get('server_runtime_env')
            # Only scopes with a native RuntimeEnv binding need this check;
            # foreign compiler-only Setup receipts remain valid for their scope.
            if entry is not None:
                if not isinstance(entry, dict):
                    raise RuntimeError('Invalid Server RuntimeEnv Setup receipt')
                test = entry.get('test', {})
                arch = test.get('arch')
                if arch not in ('arm64', 'x64'):
                    raise RuntimeError('Invalid Server RuntimeEnv Setup architecture')
                archive, staged, _ = _runtime_env_paths(target, arch)
                digest, size = test.get('archive_sha256'), test.get('bytes')
                _runtime_env_test(test, target, arch, digest, size)
                _runtime_env_archive(archive, target, arch, digest, size)
                if entry.get('origin') == 'local-server-test':
                    if (not _runtime_env_regular(staged) or staged.stat().st_size != size or sha(staged) != digest
                            or not _runtime_env_regular(staged.with_suffix('.test.json'))
                            or json.loads(staged.with_suffix('.test.json').read_text('utf-8')) != test):
                        raise RuntimeError('CraftMaster Setup references obsolete Server RuntimeEnv; rerun Setup for ' + target)
                hosting = receipt.get('server_bedrock_hosting')
                if isinstance(hosting, dict) and hosting.get('origin') == 'local-server':
                    _standalone_sources(target)
                say('Setup CURRENT ' + target + ': Server RuntimeEnv ' + digest)
            else:
                say('Setup CURRENT ' + target + ': converter-only; no standalone RuntimeEnv binding')
        return
    if args in (['build', 'sdk'], ['stage', 'sdk']):
        from lifecycle import runtime_sdk
        say(json.dumps(getattr(runtime_sdk,args[0])(BUILDS), indent=2))
        return
    if args == ['build', 'data']:
        result = minecraft_data.build_data(BUILDS, REPO / 'data', say)
        if not os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT'):
            build_host_chat_agent()
        return result
    if args == ['build', 'mappings']:
        return minecraft_data.build_reviewed_mappings(BUILDS, REPO, say, run_command)
    if args == ['build', 'draft-mappings']:
        return minecraft_data.build_draft_mappings(BUILDS, REPO, say, run_command)
    if action == 'setup' and len(args) >= 2 and args[1] == 'worlds':
        if len(args) > 5:
            raise ValueError('Usage: ./Cinter setup worlds [internal|beta|release ["<worldname>" [<sha256>]]]')
        return setup_worlds(args[2] if len(args) >= 3 else 'release',
                            optional=os.environ.get('CINTER_CRAFTMASTER_OPTIONAL_WORLD_SETUP') == '1',
                            world_name=args[3] if len(args) >= 4 else None,
                            expected_sha256=args[4] if len(args) == 5 else None)
    if args == ['worlds', 'local']:
        return local_worlds()
    if action == 'convert':
        if len(args) != 2:
            raise ValueError('Usage: ./Cinter convert "<worldname>"')
        return convert_world(args[1])
    if action == 'start':
        if args == ['start', 'craftmaster']:
            return start_world(args[1:])
        if len(args) < 3:
            raise ValueError('Usage: ./Cinter start java "<worldname>" [--memory-mib MIB] [--check]')
        return start_world(args[1:])
    if action == 'worlds' and len(args) in (1, 2):
        return setup_worlds(args[1] if len(args) == 2 else 'release', list_only=True)
    if action == 'preview':
        if len(args) != 2:
            raise ValueError('Usage: ./Cinter preview <world-name>')
        from lifecycle.preview import serve
        binary, _ = validate_staged(native_target())
        world, _, export = select_java_world(binary, args[1])
        return serve(world / 'CinterForge' / 'Worlds' / export)
    if action == 'diagnostics':
        return diagnostics(args[1:])
    if action == 'publish' and len(args) > 1 and args[1] == 'atlas':
        if len(args) != 4:
            raise ValueError('Usage: ./Cinter publish atlas "<worldname>" <internal|beta|release|all>')
        return publish_world(args[2], args[3], atlas_only=True)
    if action == 'publish' and len(args) > 1 and args[1] == 'world':
        if len(args) == 2:
            return publish_world(None, None)
        if len(args) != 4:
            raise ValueError('Usage: ./Cinter publish world "<worldname>" <internal|beta|release|all>')
        return publish_world(args[2], args[3])
    if action == 'publish':
        values = list(args[1:])
        if values and values[0] in ('craftmaster', 'cinterforge-craftmaster'):
            values.pop(0)
        if len(values) > 1:
            raise ValueError('Usage: ./Cinter publish [craftmaster] [dryrun|internal|beta|release]')
        return publish(values[0] if values else 'dryrun')
    if action == 'all' and len(args) in (3, 4) and args[1] == 'all' and args[2] == 'publish':
        for selected in TARGETS:
            run_platform_lifecycle(selected, ('setup', 'build', 'stage', 'test'))
        return publish(args[3] if len(args) == 4 else 'dryrun', TARGETS)
    if action not in ('setup', 'build', 'stage', 'test', 'all') or len(args) > 3:
        raise ValueError('Unknown command: ' + ' '.join(args))
    target = args[1] if len(args) >= 2 else native_target()
    world = args[2] if len(args) == 3 else None
    if world is not None and action not in ('test', 'all'):
        raise ValueError('Only test/all accept an optional Java world name')
    if (action in ('setup', 'all') and
            not os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT') and
            os.environ.get('CINTER_CRAFTMASTER_SKIP_WORLD_SETUP') != '1'):
        if native_target() in targets_for(target):
            setup_worlds(os.environ.get('CINTER_CRAFTMASTER_WORLD_CHANNEL', 'release'), optional=True)
    actions = ('setup', 'build', 'stage', 'test') if action == 'all' else (action,)
    for selected in targets_for(target):
        run_platform_lifecycle(selected, actions, world)


def main(argv: list[str]) -> int:
    started = time.monotonic()
    LOGS.mkdir(parents=True, exist_ok=True)
    temporary = ROOT / 'Intermediates/Temp'
    cache = ROOT / 'Intermediates/Cache'
    for directory in (temporary, cache):
        directory.mkdir(parents=True, exist_ok=True)
    os.environ.update(TMPDIR=str(temporary), TMP=str(temporary), TEMP=str(temporary),
                      XDG_CACHE_HOME=str(cache), PIP_CACHE_DIR=str(cache / 'pip'),
                      PYTHONDONTWRITEBYTECODE='1')
    tempfile.tempdir = str(temporary)
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()
    logged_argv=list(argv)
    # Redact before creating filenames, receipts, or emitting logs; also redact invalid attempts.
    if len(argv)==3 and argv[0]=='publish' and argv[1] not in ('world','atlas','domain','craftmaster','content','sdk','assets','stories'):
        logged_argv[2]='[REDACTED]'
    if len(argv)==5 and argv[:3]==['all','linux','publish']:
        logged_argv[4]='[REDACTED]'
    label = re.sub(r'[^A-Za-z0-9_.-]+', '_', '-'.join(logged_argv or ['help']))[:100].strip('.') or 'command'
    basename = label
    log = LOGS / (basename + '.log')
    result = LOGS / (basename + '.json')
    # Stream stderr/stdout live while teeing persistent output, including CMake.
    # Native children are captured by run_command and mirrored to this tee.
    code = 1
    with log.open('w', encoding='utf-8') as handle:
        class Tee:
            def __init__(self, original): self.original = original
            def write(self, data):
                self.original.write(data)
                self.original.flush()
                handle.write(data)
                handle.flush()
            def flush(self): self.original.flush(); handle.flush()
        original_out, original_err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = Tee(original_out), Tee(original_err)
        try:
            say('START ' + ' '.join(logged_argv))
            if argv and (argv[0] in ('publish', 'deploy') or (argv[0] == 'all' and argv[2:3] == ['publish'])):
                subprocess.run([sys.executable, '-B', '-m', 'cf.hosted.federation_publish',
                                'craftmaster', *logged_argv], cwd=REPO.parent / 'CinterForgeServer', check=True)
            dispatch(argv)
            code = 0
        except KeyboardInterrupt:
            code = 130
            say('Cancelled')
        except SystemExit as exc:
            code = int(exc.code or 0) if isinstance(exc.code, (int, type(None))) else 1
        except (OSError, ValueError, RuntimeError, SyntaxError, ImportError,
                subprocess.CalledProcessError, __import__('zipfile').BadZipFile) as exc:
            code = 1
            message=str(exc)
            for raw,logged in zip(argv,logged_argv):
                if logged=='[REDACTED]' and raw: message=message.replace(raw,'[REDACTED]')
            say('FAIL: ' + message)
        finally:
            say(('PASS' if code == 0 else 'FAIL') + ' ' + ' '.join(logged_argv) +
                f' ({time.monotonic() - started:.1f}s)')
            sys.stdout, sys.stderr = original_out, original_err
    write_json(result, {'command': logged_argv, 'exit_code': code, 'log': str(log),
                        'started_utc': started_utc,
                        'finished_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
                        'seconds': round(time.monotonic() - started, 3)})
    print('[CRAFTMASTER] Log: ' + str(log), flush=True)
    return code
