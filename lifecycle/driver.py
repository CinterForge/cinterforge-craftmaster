"""Standalone CraftMaster CLI lifecycle.

Setup provisions/verifies inputs; Build compiles unpacked native executables;
Stage copies only accepted build outputs; Test checks staged payload;
Publish alone creates ZIPs, checks CDN connections, uploads and verifies.
"""
from __future__ import annotations

import codecs
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from zipfile import ZIP_DEFLATED, ZipFile

REPO = Path(__file__).resolve().parents[1]
BUILDS = Path(os.environ.get('CINTER_BUILDS_ROOT', str(REPO.parent / 'Builds'))).resolve()
ROOT = BUILDS / 'CinterForgeCraftMaster'
LOGS = BUILDS / 'Logs/CinterForgeCraftMaster/Lifecycle'
TARGETS = ('mac', 'linux', 'win')
VERSION = '0.2.0'
SCHEMA = 'cinterforge.craftmaster.distribution.v1'
DATA = ('Resources.json', 'Contours.json', 'MCTemplate.mcworld',
        'world-template.htm', 'zoomify-viewer.min.js', 'preview.py')
# Acceptance world is deliberately fixed: never substitute the newest save.
ACCEPTANCE_WORLD = 'Candlewood (Candlewood)'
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


def build_source_sha256() -> str:
    """Fingerprint the native inputs, including headers copied into CMake's include tree.

    This lets Stage/Test refuse a successful but older executable after source
    edits or a failed rebuild. This is read-only and does not provision anything.
    """
    inputs = [REPO / 'CMakeLists.txt']
    inputs.extend(path for path in (REPO / 'app').rglob('*')
                  if path.suffix.lower() in ('.c', '.cc', '.cpp', '.h', '.hpp', '.mm'))
    inputs.extend(REPO / 'data' / name for name in DATA)
    digest = hashlib.sha256()
    for path in sorted(inputs, key=lambda item: item.relative_to(REPO).as_posix()):
        if not path.is_file() or path.is_symlink():
            raise RuntimeError('Missing or invalid native build input: ' + str(path))
        digest.update(path.relative_to(REPO).as_posix().encode('utf-8'))
        digest.update(b'\0')
        digest.update(bytes.fromhex(sha(path)))
    return digest.hexdigest()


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


def asset_check(root: Path) -> None:
    for name in DATA:
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError('Missing required CraftMaster resource: ' + str(path))
    for name in DATA[:2]:
        payload = json.loads((root / name).read_text(encoding='utf-8'))
        if not isinstance(payload, (dict, list)):
            raise RuntimeError('Invalid CraftMaster JSON asset: ' + name)
    with ZipFile(root / DATA[2]) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('Template contains corrupt ZIP entries')
        members = {name.rstrip('/') for name in archive.namelist()}
        if not any(name.endswith('/level.dat') or name == 'level.dat' for name in members):
            raise RuntimeError('Template does not include Bedrock level.dat')
        if not any(name.endswith('/db/CURRENT') or name == 'db/CURRENT' for name in members):
            raise RuntimeError('Template does not include Bedrock LevelDB')


def leveldb_source() -> Path:
    """Use the separately managed CinterForge LevelDB checkout, never a dummy DB."""
    configured = os.environ.get('CINTER_LEVELDB_SOURCE', '').strip()
    root = (Path(configured).expanduser() if configured else REPO.parent / 'cinterforge-leveldb').resolve()
    cmake = root / 'CMakeLists.txt'
    hdr = root / 'include/leveldb/db.h'
    if not cmake.is_file() or not hdr.is_file():
        raise RuntimeError('Real Bedrock exporter requires the cinterforge-leveldb source at ' +
                           str(root) + '. Provision it in Setup; do not build a stub converter. ' +
                           'For an external toolchain set CINTER_LEVELDB_SOURCE.')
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


def run_command(command: list[str], *, stage: str | None = None) -> None:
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
    proc = subprocess.Popen(command, cwd=REPO, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, bufsize=0)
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
        while True:
            try:
                item = chunks.get(timeout=max(0.05, next_heartbeat - time.monotonic()))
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
            proc.terminate()
            try:
                proc.wait(timeout=5)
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


def setup(target: str) -> None:
    asset_check(REPO / 'data')
    leveldb = leveldb_source()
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
    stamp = {'schema': 'cinterforge.craftmaster.setup.v1', 'target': target,
             'version': VERSION, 'cmake': cmake, 'cmake_version': version,
             'compiler': compiler, 'cross_toolchain': str(tc) if tc else None,
             'leveldb_source': str(leveldb), 'libarchive': libarchive,
             'assets': {name: sha(REPO / 'data' / name) for name in DATA}}
    write_json(ROOT / 'Setup' / (target + '.json'), stamp)
    say('Setup PASS ' + target + ' (native compiler, resource data, and real LevelDB source verified)')


def validate_setup(target: str) -> dict:
    path = ROOT / 'Setup' / (target + '.json')
    if not path.is_file():
        raise RuntimeError('Setup was not run for ' + target + ': ./Cinter setup ' + target)
    doc = json.loads(path.read_text())
    if doc.get('target') != target or doc.get('version') != VERSION:
        raise RuntimeError('Setup receipt does not match target/version: ' + str(path))
    asset_check(REPO / 'data')
    if doc.get('leveldb_source') != str(leveldb_source()):
        raise RuntimeError('LevelDB source changed since Setup: rerun Setup')
    if doc.get('assets') != {name: sha(REPO / 'data' / name) for name in DATA}:
        raise RuntimeError('CraftMaster data changed since Setup: rerun Setup')
    if target == 'mac' and native_target() == 'mac':
        libarchive = doc.get('libarchive')
        if (not isinstance(libarchive, dict) or
            not Path(libarchive.get('include', '')).joinpath('archive.h').is_file() or
            not Path(libarchive.get('include', '')).joinpath('archive_entry.h').is_file() or
            not Path(libarchive.get('library', '')).is_file()):
            raise RuntimeError('Mac libarchive SDK missing or changed: rerun ./Cinter setup mac')
    tc = toolchain_path(target)
    if doc.get('cross_toolchain') != (str(tc) if tc else None):
        raise RuntimeError('Toolchain changed since Setup: rerun Setup')
    return doc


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


def run_native(executable: Path, data: Path) -> dict:
    """Fast CLI smoke only. The expensive real-world conversion runs in Test."""
    run_command([str(executable), 'self-test', '--data-dir', str(data)])
    out = subprocess.check_output([str(executable), 'capabilities', '--json'], timeout=20, text=True)
    capabilities = json.loads(out)
    if capabilities.get('world_discovery') is not True:
        raise RuntimeError('Native CLI does not advertise Java-world discovery')
    with tempfile.TemporaryDirectory(prefix='craftmaster-world-scan-') as temp:
        root = Path(temp)
        world = root / 'SampleWorld'
        (world / 'region').mkdir(parents=True)
        (world / 'DIM-1' / 'region').mkdir(parents=True)
        (world / 'playerdata').mkdir(parents=True)
        (world / 'level.dat').write_bytes(b'fake-world-test-only')
        (world / 'region' / 'r.0.0.mca').write_bytes(b'fake-region')
        (world / 'DIM-1' / 'region' / 'r.0.0.mca').write_bytes(b'fake-region')
        (world / 'playerdata' / '12345678-1234-1234-1234-123456789abc.dat').write_bytes(b'fake-player')
        worlds_path = root / 'Worlds.json'
        players_path = root / 'Players.json'
        run_command([str(executable), 'worlds', '--json', '--root', str(root), '--output', str(worlds_path)])
        run_command([str(executable), 'players', '--json', '--root', str(root), '--output', str(players_path)])
        found = json.loads(worlds_path.read_text(encoding='utf-8'))
        players = json.loads(players_path.read_text(encoding='utf-8'))
        if len(found.get('worlds', [])) != 1 or found['worlds'][0].get('name') != 'SampleWorld':
            raise RuntimeError('Java world inventory smoke failed')
        if set(found['worlds'][0].get('dimensions', {})) != {'overworld', 'nether'}:
            raise RuntimeError('Java dimension inventory smoke failed')
        if len(players.get('players', [])) != 1 or 'SampleWorld' not in players['players'][0].get('worlds', []):
            raise RuntimeError('Java player inventory smoke failed')
    say('Native Java world/player inventories smoke PASS')
    return capabilities


def java_saves_root() -> Path:
    system = platform.system()
    if system == 'Darwin':
        return Path.home() / 'Library/Application Support/minecraft/saves'
    if system == 'Windows':
        return Path(os.environ.get('APPDATA') or str(Path.home() / 'AppData/Roaming')) / '.minecraft/saves'
    return Path.home() / '.minecraft/saves'


def verify_converted_world(maps_root: Path, worlds_root: Path, world_name: str,
                           export_name: str, expected_dimensions: list[str]) -> dict:
    """Verify the converter's completed deliverables, including clean reuse.

    The native converter validates its source fingerprints and Bedrock receipt
    before reusing a previous archive. Acceptance must not reject that correct
    outcome merely because the .mcworld/.png timestamps remained unchanged.
    The dedicated incremental test verifies dirty-region replacement, deletion,
    and that unchanged artifacts retain their bytes and modification times.
    """
    world_maps = maps_root / world_name
    dimension_dirs = {'overworld': 'Overworld', 'nether': 'Nether', 'end': 'End'}
    artifacts = {}
    for dimension in expected_dimensions:
        label = dimension_dirs.get(dimension)
        if label is None:
            raise RuntimeError('Unknown Java dimension in Worlds.json: ' + dimension)
        dim_dir = world_maps / label
        if not dim_dir.is_dir():
            raise RuntimeError('Candlewood conversion missing ' + dimension + ' maps: ' + str(dim_dir))
        for suffix, result_name in (
            (' World Map.png', 'map'), (' Depth.png', 'depth'),
            (' Color Contours.png', 'color_contours'), (' Contour.png', 'contour')
        ):
            png = dim_dir / (world_name + suffix)
            if not png.is_file() or png.stat().st_size < 24:
                raise RuntimeError('Candlewood conversion missing ' + dimension + ' ' + result_name + ': ' + str(png))
            with png.open('rb') as stream:
                if stream.read(8) != b'\x89PNG\r\n\x1a\n':
                    raise RuntimeError('Candlewood map is not a PNG: ' + str(png))
            artifacts[dimension + '_' + result_name] = str(png)

    staged_export_name = world_name + ' Bedrock Export Overworld'
    export_dir = world_maps / 'Overworld' / staged_export_name
    world_output = worlds_root / export_name
    export_file = world_output / (export_name + '.mcworld')
    thumbnail_file = world_output / (export_name + '.png')
    for item in (export_dir / 'level.dat', export_dir / 'levelname.txt', export_dir / 'db/CURRENT'):
        if not item.is_file() or item.stat().st_size == 0:
            raise RuntimeError('Candlewood conversion missing required Bedrock output: ' + str(item))
    if not list((export_dir / 'db').glob('MANIFEST-*')):
        raise RuntimeError('Candlewood conversion missing Bedrock LevelDB manifest: ' + str(export_dir / 'db'))
    if not export_file.is_file() or export_file.stat().st_size == 0:
        raise RuntimeError('Candlewood conversion missing .mcworld archive: ' + str(export_file))
    if not thumbnail_file.is_file() or thumbnail_file.stat().st_size < 24:
        raise RuntimeError('Candlewood conversion missing thumbnail beside .mcworld: ' + str(thumbnail_file))
    with thumbnail_file.open('rb') as stream:
        if stream.read(8) != b'\x89PNG\r\n\x1a\n':
            raise RuntimeError('Candlewood Bedrock thumbnail is not a PNG: ' + str(thumbnail_file))
    source_thumbnail = world_maps / 'Overworld' / (world_name + ' Thumbnail.png')
    if not source_thumbnail.is_file() or sha(source_thumbnail) != sha(thumbnail_file):
        raise RuntimeError('Candlewood .png does not match the generated Overworld thumbnail')
    with ZipFile(export_file) as z:
        if z.testzip() is not None:
            raise RuntimeError('Candlewood .mcworld archive is corrupt')
        names = set(z.namelist())
        if not any(n.endswith('level.dat') for n in names) or not any(n.endswith('db/CURRENT') for n in names):
            raise RuntimeError('Candlewood .mcworld archive is missing database or level.dat')
    from lifecycle.world_artifacts import validated_worlds
    world_files = validated_worlds(worlds_root, only=export_name)
    if export_name not in world_files:
        raise RuntimeError('Completed world folder missing: ' + export_name)
    return {'bedrock_world': str(export_dir), 'mcworld': str(export_file),
            'thumbnail': str(thumbnail_file), 'pff': str(world_output / (export_name + '.pff')),
            'viewer': str(world_output / (export_name + '.htm')), 'maps': artifacts}


def test_candlewood(target: str, binary: Path, data: Path) -> dict:
    """Acceptance: inventories then real combined all-dimension conversion."""
    root = java_saves_root()
    candlewood = root / ACCEPTANCE_WORLD
    craft_data = BUILDS / 'CraftMaster'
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
                                    dimensions)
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


def valid_build(target: str) -> tuple[Path, dict]:
    """Require a successful Build of the *current* source before Stage or Test."""
    build_dir = ROOT / 'Build' / target
    receipt_path = build_dir / 'receipt.json'
    if not receipt_path.is_file():
        raise RuntimeError('No successful current Build for ' + target +
                           '; run ./Cinter build ' + target + ' before Stage/Test')
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    binary = build_dir / target_exe(target)
    if (receipt.get('schema') != 'cinterforge.craftmaster.build.v2' or
            receipt.get('version') != VERSION or receipt.get('platform') != target or
            receipt.get('filename') != binary.name or
            receipt.get('converter_linked') is not True):
        raise RuntimeError('Stale or invalid Build receipt for ' + target +
                           '; run ./Cinter build ' + target)
    if receipt.get('source_sha256') != build_source_sha256():
        raise RuntimeError('Native source/assets changed since last Build for ' + target +
                           '; run ./Cinter build ' + target)
    if not binary.is_file() or binary.is_symlink():
        raise RuntimeError('Missing native Build binary: ' + str(binary))
    verify_magic(binary, target)
    if receipt.get('sha256') != sha(binary) or receipt.get('bytes') != binary.stat().st_size:
        raise RuntimeError('Build binary changed after receipt: ' + str(binary))
    return binary, receipt


def build(target: str) -> None:
    # An attempted but unsuccessful Build must never authorize Stage/Test to
    # reuse the preceding executable. Preserve old binary bytes for diagnosis.
    output = ROOT / 'Build' / target
    (output / 'receipt.json').unlink(missing_ok=True)
    setup_doc = validate_setup(target)
    source_hash = build_source_sha256()
    source = ROOT / 'Intermediates' / target
    source.mkdir(parents=True, exist_ok=True)
    args = [setup_doc['cmake'], '-S', str(REPO), '-B', str(source),
            '-DCMAKE_BUILD_TYPE=Release']
    args.append('-DCINTER_LEVELDB_SOURCE=' + setup_doc['leveldb_source'])
    if setup_doc.get('libarchive'):
        # Use the Setup-verified keg-only Homebrew SDK rather than guessing
        # at Apple SDK headers (macOS CMake often finds only the dylib).
        args.extend(('-DLibArchive_INCLUDE_DIR=' + setup_doc['libarchive']['include'],
                     '-DLibArchive_LIBRARY=' + setup_doc['libarchive']['library']))
    if setup_doc['cross_toolchain']:
        args.append('-DCMAKE_TOOLCHAIN_FILE=' + setup_doc['cross_toolchain'])
    say('Build START ' + target + ': configure')
    run_command(args, stage=f'{target} CMake configure')
    say('Build WORKING ' + target + ': compiling')
    run_command([setup_doc['cmake'], '--build', str(source), '--config', 'Release', '--parallel', '4'],
                stage=f'{target} native compile')
    candidates = [source / target_exe(target), source / 'Release' / target_exe(target)]
    binary = next((p for p in candidates if p.is_file()), None)
    if binary is None:
        raise RuntimeError('CMake succeeded but produced no target executable: ' + str(candidates))
    verify_magic(binary, target)
    if build_source_sha256() != source_hash:
        raise RuntimeError('Native source/assets changed during Build; refusing receipt')
    output.mkdir(parents=True, exist_ok=True)
    destination = output / target_exe(target)
    shutil.copy2(binary, destination)
    if target != 'win':
        destination.chmod(destination.stat().st_mode | stat.S_IXUSR)
    capabilities = run_native(destination, REPO / 'data') if target == native_target() else {}
    write_json(output / 'receipt.json', {'schema': 'cinterforge.craftmaster.build.v2',
                 'version': VERSION, 'platform': target, 'filename': destination.name,
                 'source_sha256': source_hash,
                 'sha256': sha(destination), 'bytes': destination.stat().st_size,
                 'converter_linked': bool(capabilities.get('java_to_bedrock')) if capabilities else True,
                 'world_discovery': True})
    say('Build PASS ' + target + ' (' + str(destination.stat().st_size) +
        ' bytes; converter=' + str(capabilities.get('java_to_bedrock', 'cross-target untested')) + ')')


def stage(target: str) -> None:
    binary, receipt = valid_build(target)
    # Stage only copies, and never configures/builds/repairs a dependency.
    staging = ROOT / 'Stage' / target
    staging.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=target + '-', dir=(staging.parent if staging.parent.exists() else ROOT)) as temp:
        staged = Path(temp) / 'CraftMaster'
        (staged / 'bin').mkdir(parents=True)
        (staged / 'data').mkdir(parents=True)
        shutil.copy2(binary, staged / 'bin' / binary.name)
        for name in DATA:
            shutil.copy2(REPO / 'data' / name, staged / 'data' / name)
        asset_check(staged / 'data')
        contents = {file.relative_to(staged).as_posix(): sha(file) for file in staged.rglob('*') if file.is_file()}
        write_json(staged / 'manifest.json', {'schema': 'cinterforge.craftmaster.stage.v1',
                    'platform': target, 'version': VERSION, 'files': contents,
                    'build_sha256': receipt['sha256'],
                    'source_sha256': receipt['source_sha256'],
                    'capabilities': {'java_to_bedrock': bool(receipt.get('converter_linked')),
                                     'maps': bool(receipt.get('converter_linked'))}})
        if staging.exists():
            shutil.rmtree(staging)
        os.replace(staged, staging)
    validate_staged(target)
    (ROOT / 'Test' / target / 'acceptance.json').unlink(missing_ok=True)
    say('Stage PASS ' + target + ': ' + str(staging))


def validate_staged(target: str) -> tuple[Path, Path]:
    built, receipt = valid_build(target)
    staging = ROOT / 'Stage' / target
    manifest = json.loads((staging / 'manifest.json').read_text())
    if (manifest.get('source_sha256') != receipt['source_sha256'] or
            manifest.get('build_sha256') != receipt['sha256']):
        raise RuntimeError('Staged executable is from an older Build for ' + target +
                           '; run ./Cinter stage ' + target)
    if manifest.get('platform') != target or manifest.get('version') != VERSION:
        raise RuntimeError('Staged receipt wrong platform/version')
    for name, expected in manifest['files'].items():
        p = staging / name
        if p.is_symlink() or not p.is_file() or sha(p) != expected:
            raise RuntimeError('Staged file integrity failure: ' + name)
    binary = staging / 'bin' / target_exe(target)
    verify_magic(binary, target)
    if sha(binary) != receipt['sha256']:
        raise RuntimeError('Staged binary differs from current Build for ' + target)
    asset_check(staging / 'data')
    return binary, staging / 'data'


def test(target: str) -> None:
    binary, data = validate_staged(target)
    (ROOT / 'Test' / target / 'acceptance.json').unlink(missing_ok=True)
    if target != native_target():
        say('Test SKIPPED ' + target + ' (cross-target integrity only; native conversion not run)')
        return
    run_native(binary, data)
    # Every native platform proves the same genuine converter and incremental
    # path with atest FIRST. In particular mac must not jump straight to the
    # 172,601-chunk Candlewood world without validating reuse/replacement.
    fixture = REPO / 'tests/fixtures/atest.zip'
    if not fixture.is_file():
        raise RuntimeError('Native conversion fixture missing: ' + str(fixture))
    run_command([sys.executable, str(REPO / 'tests/accept_atest.py'),
                 '--cli', str(binary), '--fixture', str(fixture),
                 '--data-dir', str(data), '--builds-root', str(BUILDS)],
                stage='atest real native conversion')
    result = json.loads((BUILDS / 'CraftMaster/TestResult.json').read_text())
    if result.get('status') != 'PASS':
        raise RuntimeError('Real atest conversion acceptance failed')
    # A separate two-region fixture must prove clean runs do zero native
    # chunk writes, dirty updates replace only one LevelDB region, deletion
    # removes old records, and corrupt input preserves the published output.
    run_command([sys.executable, str(REPO / 'tests/accept_incremental.py'),
                 '--cli', str(binary), '--fixture', str(fixture),
                 '--data-dir', str(data), '--builds-root', str(BUILDS)],
                stage='atest incremental Bedrock/Zoomify regression')
    incremental = json.loads((BUILDS / 'CraftMaster/IncrementalResult.json').read_text())
    if incremental.get('status') != 'PASS':
        raise RuntimeError('Incremental Bedrock/Zoomify acceptance failed')
    result['incremental'] = incremental
    if target == 'mac':
        # Candlewood is the final, real-world acceptance on the Mac host.
        # Never substitute a different user save or treat a clean cached run
        # as an invalid conversion because the outputs were reused.
        result['candlewood'] = test_candlewood(target, binary, data)
    write_json(ROOT / 'Test' / target / 'acceptance.json',
               {'schema': 'cinterforge.craftmaster.acceptance.v1', 'target': target,
                'version': VERSION, 'binary_sha256': sha(binary), 'result': result})
    say('Test PASS ' + target + ' (real native Java -> Bedrock conversion)')


def package(target: str) -> dict:
    binary, _ = validate_staged(target)
    acceptance_file = ROOT / 'Test' / target / 'acceptance.json'
    if not acceptance_file.is_file():
        raise RuntimeError('Cannot publish ' + target + ': real native conversion acceptance has not passed')
    accepted = json.loads(acceptance_file.read_text(encoding='utf-8'))
    if accepted.get('binary_sha256') != sha(binary) or accepted.get('version') != VERSION:
        raise RuntimeError('Cannot publish ' + target + ': conversion acceptance is stale')
    staging = ROOT / 'Stage' / target
    distribution = ROOT / 'Distribution'
    distribution.mkdir(parents=True, exist_ok=True)
    archive = distribution / ('CinterForgeCraftMaster-' + target + '.zip')
    pending = archive.with_name(archive.name + '.part')
    try:
        with ZipFile(pending, 'w', ZIP_DEFLATED, compresslevel=6) as out:
            for file in sorted(staging.rglob('*')):
                if not file.is_file():
                    continue
                rel = Path('CinterForgeCraftMaster') / file.relative_to(staging)
                # Preserve executable permissions in mac/linux ZIPs.
                item = __import__('zipfile').ZipInfo(rel.as_posix())
                item.create_system = 3
                item.external_attr = ((stat.S_IFREG | (0o755 if file.parent.name == 'bin' and target != 'win' else 0o644)) << 16)
                item.compress_type = ZIP_DEFLATED
                with file.open('rb') as src, out.open(item, 'w') as dst:
                    shutil.copyfileobj(src, dst)
        with ZipFile(pending) as check:
            if check.testzip() is not None:
                raise RuntimeError('Publish ZIP failed CRC verification: ' + target)
        os.replace(pending, archive)
    finally:
        pending.unlink(missing_ok=True)
    say('Publish package PASS ' + target + ': ' + str(archive))
    return {'filename': archive.name, 'bytes': archive.stat().st_size, 'sha256': sha(archive),
            'platform': target, 'version': VERSION, 'converter_linked': True}


def publish(channel: str, targets: tuple[str, ...] | None = None) -> None:
    """Publish validated native builds AND complete Worlds trees, never Maps.

    The standalone CraftMaster lifecycle publishes only its native platform
    (Mac on the development machine). Terminal owns three-platform builds.
    """
    if channel not in ('dryrun', *CHANNELS):
        raise ValueError('Publish channel must be dryrun|internal|beta|release')
    from lifecycle.world_artifacts import validated_worlds

    targets = targets if targets is not None else (native_target(),)
    artifacts = {target: package(target) for target in targets}
    worlds_root = BUILDS / 'CraftMaster' / 'Worlds'
    worlds = validated_worlds(worlds_root)
    root = ROOT / 'Distribution'
    bucket_prefix = CHANNELS.get(channel, CHANNELS['release'])[1]
    # World assets are siblings of Distribution, separated by channel just like
    # the executables. In particular none of Maps/ is recursively published.
    world_prefix = bucket_prefix.replace('/Distribution', '/Worlds', 1)
    manifest = {'schema': SCHEMA, 'version': VERSION, 'channel': channel,
                'capabilities': {'java_to_bedrock': True, 'maps': True, 'pff': True},
                'artifacts': artifacts, 'worlds': worlds, 'worlds_prefix': world_prefix}
    write_json(root / 'manifest.json', manifest)
    from lifecycle import r2_transport as r2

    def config(bucket: str) -> dict:
        path = Path(os.environ.get('CINTERFORGE_CLOUDFLARE_CONFIG') or
                    os.environ.get('CINTER_CLOUDFLARE_CONFIG') or
                    str(Path.home() / 'cfdev/config.json')).expanduser()
        return r2._load_config(path, 'auto', required_bucket=bucket)

    jobs: list[tuple[Path, str, dict]] = []
    for target, details in artifacts.items():
        jobs.append((root / details['filename'], bucket_prefix + '/' + details['filename'], details))
    for name, entry in worlds.items():
        for filename, details in sorted(entry['files'].items()):
            jobs.append((worlds_root / name / filename, world_prefix + '/' + name + '/' + filename, details))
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
            for source, key, details in jobs:
                url = 'https://cinterforge.ucreg.io/' + key
                say('Public verification ' + url)
                digest = hashlib.sha256()
                size = 0
                with urllib.request.urlopen(url, timeout=90) as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(block)
                        size += len(block)
                if size != details['bytes'] or digest.hexdigest() != details['sha256']:
                    raise RuntimeError('Public CDN file not yet verifiable: ' + url)
            say('Public builds and Worlds HTTP verification PASS')
        # Commit the version manifest only once every binary/world file is live.
        manifest_path = root / 'manifest.json'
        r2._put_file(cfg, prefix + '/manifest.json', manifest_path)
        _, _, remote_manifest = r2._request(cfg, 'GET', key=prefix + '/manifest.json')
        if hashlib.sha256(remote_manifest).hexdigest() != sha(manifest_path):
            raise RuntimeError('R2 manifest roundtrip mismatch')
    if channel in ('beta', 'release'):
        url = 'https://cinterforge.ucreg.io/' + prefix + '/manifest.json'
        with urllib.request.urlopen(url, timeout=90) as stream:
            published_manifest = stream.read(1024 * 1024)
        if hashlib.sha256(published_manifest).hexdigest() != sha(root / 'manifest.json'):
            raise RuntimeError('Public CDN manifest not yet verifiable: ' + url)
    from urllib.parse import quote
    for name in worlds:
        if channel in ('beta', 'release'):
            say('World viewer: https://cinterforge.ucreg.io/' + world_prefix + '/' +
                quote(name, safe='') + '/' + quote(name, safe='') + '.htm')
        else:
            say('World output: ' + bucket + '/' + world_prefix + '/' + name)
    say(f'Publish PASS {channel} -> {bucket}/{prefix} + {world_prefix}; previous remote entries: {len(previous)}')


def dispatch(args: list[str]) -> None:
    if not args or args[0] in ('--help', '-h', 'help'):
        print('Usage: ./Cinter setup|build|stage|test|all [mac|linux|win|all] | publish [craftmaster] [dryrun|internal|beta|release] | all all publish [channel]')
        return
    action = args[0]
    if action == 'preview':
        if len(args) != 2:
            raise ValueError('Usage: ./Cinter preview <world-name>')
        from lifecycle.preview import serve
        return serve(BUILDS / 'CraftMaster' / 'Worlds' / args[1])
    if action == 'publish':
        values = list(args[1:])
        if values and values[0] in ('craftmaster', 'cinterforge-craftmaster'):
            values.pop(0)
        if len(values) > 1:
            raise ValueError('Usage: ./Cinter publish [craftmaster] [dryrun|internal|beta|release]')
        return publish(values[0] if values else 'dryrun')
    if action == 'all' and len(args) in (3, 4) and args[1] == 'all' and args[2] == 'publish':
        for selected in TARGETS:
            setup(selected)
            build(selected)
            stage(selected)
        return publish(args[3] if len(args) == 4 else 'dryrun')
    if action not in ('setup', 'build', 'stage', 'test', 'all') or len(args) > 2:
        raise ValueError('Unknown command: ' + ' '.join(args))
    target = args[1] if len(args) == 2 else native_target()
    for selected in targets_for(target):
        if action in ('setup', 'all'):
            setup(selected)
        if action in ('build', 'all'):
            build(selected)
        if action in ('stage', 'all'):
            stage(selected)
        if action == 'test':
            test(selected)


def main(argv: list[str]) -> int:
    started = time.monotonic()
    LOGS.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    basename = f'{stamp}-{os.getpid()}-' + '-'.join(argv or ['help'])
    log = LOGS / (basename + '.log')
    result = LOGS / (basename + '.json')
    # Stream stderr/stdout live while teeing persistent output, including CMake.
    # Native children are captured by run_command and mirrored to this tee.
    code = 0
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
            say('START ' + ' '.join(argv))
            dispatch(argv)
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, __import__('zipfile').BadZipFile) as exc:
            code = 1
            say('FAIL: ' + str(exc))
        finally:
            say(('PASS' if code == 0 else 'FAIL') + ' ' + ' '.join(argv) +
                f' ({time.monotonic() - started:.1f}s)')
            sys.stdout, sys.stderr = original_out, original_err
    write_json(result, {'command': argv, 'exit_code': code, 'log': str(log),
                        'seconds': round(time.monotonic() - started, 3)})
    print('[CRAFTMASTER] Log: ' + str(log), flush=True)
    return code
