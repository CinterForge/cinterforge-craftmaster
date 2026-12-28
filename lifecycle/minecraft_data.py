"""Minecraft reference-data acquisition, owned by CraftMaster.

Extracted from Plugins/RAG/craftmaster/build_minecraft_rag.py's Mojang
acquisition and net.minecraft.data.Main path. No RAG indexing is required.
Setup resolves verified stable patch releases; Build validates and inventories them
without network access. On native hosts reference data lives under Java
saves/CinterForge/ReferenceData. Offline compiler guests receive only that
reference directory, independently of their native Java world discovery.
"""
from __future__ import annotations

import csv
import errno
import hashlib
import json
import os
import platform
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

# This module is also loaded by filename from Terminal's interpreter, where
# the generic "data" package can belong to Terminal, not CraftMaster. Resolve
# the owner helper from the source or packaged layout without changing sys.path.
_here = Path(__file__).resolve().parent
# Both the source lifecycle and the sealed Stage place this owner helper
# beside minecraft_data.py. Never import another application's lifecycle.
_application_paths = runpy.run_path(str(_here / 'application_paths.py'))
application_root = _application_paths['application_root']
projects_root = _application_paths['projects_root']
_story_paths = (_here / 'story_paths.py', _here.parent / 'story_paths.py',
                _here.parent / 'data' / 'story_paths.py')
_story_paths_file = next((path for path in _story_paths if path.is_file()), None)
if _story_paths_file is None:
    raise RuntimeError('Missing CraftMaster story_paths.py beside the owning runtime: ' + str(_here))
_story_path_contract = runpy.run_path(str(_story_paths_file))
authored_root = _story_path_contract['authored_root']
authored_member = _story_path_contract['authored_member']
project_member = _story_path_contract['project_member']
semantic_directory = _story_path_contract['semantic_directory']

JAVA_VERSION = '26.4'
# Version-specific official Mojang metadata and server identity. Datagen reports
# are generated locally from this verified JAR, then sealed in the cache receipt.
VERSION_SHA1 = 'f28593f100192e4ff35c66734d29aad86fc7afd8'
VERSION_URL = f'https://piston-meta.mojang.com/v1/packages/{VERSION_SHA1}/{JAVA_VERSION}.json'
SERVER_SHA1 = '61082a6d523bb729ae1e775a0c3c74bdee576c27'
JAVA_RELEASE_MANIFEST = 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'
JAVA_RELEASE_RECEIPT = 'JavaRelease.json'
JAVA_RELEASE_TRAIN = '26.4'
# Compatibility fallback for Stage/controller archives produced before JavaRelease.json.
_JAVA_BASE_PIN = {'version': JAVA_VERSION, 'metadata_sha1': VERSION_SHA1,
                  'metadata_url': VERSION_URL, 'server_sha1': SERVER_SHA1}
REPORT_NAMES = ('blocks.json', 'registries.json')
REFERENCE_NAMES = ('AuxValueToBlockStateMap.md', 'IntrinsicBlockStatesList.md',
                   'BlockStateAndTraitListings.md')


def digest(path: Path, algorithm='sha256') -> str:
    h = hashlib.new(algorithm)
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()


def json_read(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def json_write(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=path.name + '-', delete=False) as stream:
        pending = Path(stream.name)
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write('\n')
    try:
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


JAVA_EULA_URL = 'https://www.minecraft.net/en-us/eula'
JAVA_PRIVACY_URL = 'https://www.minecraft.net/en-us/privacy'
JAVA_DOWNLOAD_URL = 'https://www.minecraft.net/en-us/download/server'
JAVA_ACCEPTANCE_SCHEMA = 'cinterforge.java.acceptance.v1'


def java_eula_accepted(server_root: Path) -> bool:
    """Installation-scoped consent, matching the Bedrock developer receipt pattern."""
    root = Path(server_root)
    receipt = root / 'eula-acceptance.json'
    if receipt.is_symlink() or root.is_symlink() or any(p.is_symlink() for p in root.parents):
        raise RuntimeError('Linked Java EULA receipt path')
    try:
        doc = json_read(receipt)
        return (isinstance(doc, dict) and doc.get('schema') == JAVA_ACCEPTANCE_SCHEMA
                and doc.get('accepted') is True and doc.get('eula') == JAVA_EULA_URL
                and doc.get('privacy') == JAVA_PRIVACY_URL
                and doc.get('application') == 'CinterForgeCraftMaster')
    except (OSError, ValueError, TypeError):
        return False


def require_java_eula(server_root: Path, *, input_fn=None, interactive=None) -> None:
    """Ask once in an interactive terminal; never manufacture acceptance in Test."""
    root = Path(server_root).absolute()
    if java_eula_accepted(root):
        return
    print('\n[CRAFTMASTER] Minecraft Java Dedicated Server license', flush=True)
    print(f'Official EULA:            {JAVA_EULA_URL}', flush=True)
    print(f'Official Privacy Policy:  {JAVA_PRIVACY_URL}', flush=True)
    print(f'Official server download: {JAVA_DOWNLOAD_URL}', flush=True)
    print('Review these terms before accepting. No server download or launch has started.', flush=True)
    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        raise RuntimeError('Java EULA acceptance is required. Run ./Cinter setup mac in an interactive terminal.')
    try:
        answer = (input_fn if input_fn is not None else input)(
            "Type 'accept' to agree to the Minecraft Java EULA and Privacy Policy (anything else declines): ")
    except (EOFError, KeyboardInterrupt) as exc:
        raise RuntimeError('Java EULA not accepted; installation cancelled') from exc
    if answer.strip().lower() != 'accept':
        raise RuntimeError('Java EULA not accepted; no server download or launch is permitted')
    json_write(root / 'eula-acceptance.json', {
        'schema': JAVA_ACCEPTANCE_SCHEMA, 'accepted': True, 'eula': JAVA_EULA_URL,
        'privacy': JAVA_PRIVACY_URL, 'timestamp_utc': time.time(),
        'application': 'CinterForgeCraftMaster',
    })
    print('[CRAFTMASTER] Java EULA acceptance recorded under the managed server root.', flush=True)


def _outside_builds(path: Path) -> Path:
    """Reject paths resolving into the software build tree, including aliases."""
    root = Path(os.environ.get('CINTER_BUILDS_ROOT') or
                Path(__file__).resolve().parents[2] / 'Builds').resolve()
    resolved = path.resolve()
    if resolved == root or root in resolved.parents:
        raise RuntimeError('CraftMaster data must not be inside Builds: ' + str(resolved))
    return resolved


def java_saves_root() -> Path:
    """Resolve the executing platform's saves, never the compiler reference mount.

    The explicit saves override is for native lifecycle callers or test
    fixtures. Cross-compilation must use the independent reference root.
    """
    override = os.environ.get('CINTER_CRAFTMASTER_SAVES_ROOT')
    home = Path.home()
    if override:
        root = Path(override).expanduser()
    elif platform.system() == 'Darwin':
        root = home / 'Library/Application Support/minecraft/saves'
    elif platform.system() == 'Windows':
        root = Path(os.environ.get('APPDATA') or str(home / 'AppData/Roaming')) / '.minecraft/saves'
    else:
        root = home / '.minecraft/saves'
    return _outside_builds(root)


def data_root() -> Path:
    native_reference = globals().get('_native_reference_root')
    if native_reference is not None:
        if (not native_reference.is_absolute() or native_reference.is_symlink()
                or native_reference.parent.is_symlink()
                or (native_reference.parent / 'level.dat').exists()):
            raise RuntimeError('Unsafe CraftMaster native reference workspace: ' + str(native_reference))
        return _outside_builds(native_reference)
    override = os.environ.get('CINTER_CRAFTMASTER_REFERENCE_ROOT')
    if override:
        if os.environ.get('CINTER_CRAFTMASTER_DATA_OFFLINE') != '1':
            raise RuntimeError('Compiler reference mount requires offline lifecycle mode')
        root = Path(override)
        if not root.is_absolute() or root.is_symlink() or not root.is_dir():
            raise RuntimeError('Invalid CraftMaster compiler reference mount: ' + str(root))
        return _outside_builds(root)
    root = java_saves_root() / 'CinterForge' / 'ReferenceData'
    if root.is_symlink() or root.parent.is_symlink() or (root.parent / 'level.dat').exists():
        raise RuntimeError('Unsafe CraftMaster reference workspace: ' + str(root))
    return _outside_builds(root)


def java_release_path() -> Path:
    return data_root() / 'Java' / JAVA_RELEASE_RECEIPT


def _java_pin() -> dict:
    return {'version': JAVA_VERSION, 'metadata_sha1': VERSION_SHA1,
            'metadata_url': VERSION_URL, 'server_sha1': SERVER_SHA1}


def _patch_version(version: str) -> tuple[int, ...]:
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]+(?:\.[0-9]+)?', version):
        raise RuntimeError(f'Not a stable Minecraft Java version: {version!r}')
    return tuple(int(part) for part in version.split('.'))


def _validate_java_pin(pin: dict) -> dict:
    if not isinstance(pin, dict) or set(pin) != set(_java_pin()):
        raise RuntimeError('Invalid Minecraft Java release receipt')
    version = pin['version']
    if _patch_version(version)[:2] != _patch_version(JAVA_RELEASE_TRAIN):
        raise RuntimeError(f'Minecraft Java {version} requires a compatibility review')
    for name in ('metadata_sha1', 'server_sha1'):
        if not isinstance(pin[name], str) or not re.fullmatch(r'[0-9a-f]{40}', pin[name]):
            raise RuntimeError(f'Invalid Minecraft Java release {name}')
    url = f"https://piston-meta.mojang.com/v1/packages/{pin['metadata_sha1']}/{version}.json"
    if pin['metadata_url'] != url:
        raise RuntimeError('Minecraft Java release metadata is not an official Mojang package URL')
    return pin


def _select_java_pin(pin: dict) -> None:
    global JAVA_VERSION, VERSION_SHA1, VERSION_URL, SERVER_SHA1
    pin = _validate_java_pin(pin)
    JAVA_VERSION = pin['version']
    VERSION_SHA1 = pin['metadata_sha1']
    VERSION_URL = pin['metadata_url']
    SERVER_SHA1 = pin['server_sha1']


def _read_java_pin(path: Path) -> dict:
    if path.is_symlink():
        raise RuntimeError(f'Linked Minecraft Java release receipt: {path}')
    return _validate_java_pin(json_read(path))


def packaged_java_pin(data: Path) -> dict:
    """Resolve a sealed application data pin, never the host's mutable cache."""
    receipt = data / JAVA_RELEASE_RECEIPT
    if receipt.exists() or receipt.is_symlink():
        return _read_java_pin(receipt)
    return dict(_JAVA_BASE_PIN)


def require_packaged_java_pin(data: Path) -> dict:
    selected = packaged_java_pin(data)
    if selected != _java_pin():
        raise RuntimeError(f'Minecraft Java Stage {selected["version"]} differs from selected '
                           f'{JAVA_VERSION}; rebuild and stage CraftMaster before publishing')
    return selected


def _load_java_pin() -> None:
    # A packaged controller uses its own sealed version, not a developer's
    # mutable reference cache. Both staged module layouts share the receipt.
    paths = [_here / JAVA_RELEASE_RECEIPT]
    if _here.name == 'lifecycle':
        paths.append(_here.parent / JAVA_RELEASE_RECEIPT)
        if (_here.parent / 'Cinter').is_file():
            paths = [java_release_path()]
    for path in paths:
        if path.exists() or path.is_symlink():
            _select_java_pin(_read_java_pin(path))
            break


_load_java_pin()


def discover_java_release(builds: Path, log) -> dict:
    """Resolve the latest official stable patch; no snapshots or implicit major upgrades."""
    request = urllib.request.Request(JAVA_RELEASE_MANIFEST,
                                     headers={'User-Agent': 'CinterForgeCraftMaster/0.2'})
    with urllib.request.urlopen(request, timeout=30) as response:
        manifest = json.load(response)
    latest = manifest['latest']['release']
    version = _patch_version(latest)
    entries = [entry for entry in manifest['versions'] if entry['id'] == latest]
    if len(entries) != 1 or entries[0].get('type') != 'release':
        raise RuntimeError('Mojang latest release does not identify one stable version')
    current = _java_pin()
    if version[:2] != _patch_version(JAVA_RELEASE_TRAIN):
        if version < _patch_version(current['version']):
            raise RuntimeError(f'Mojang release {latest} is older than selected {current["version"]}; refusing downgrade')
        raise RuntimeError(f'Minecraft Java {latest} is available; new release train requires compatibility review')
    if version < _patch_version(current['version']):
        raise RuntimeError(f'Mojang release {latest} is older than selected {current["version"]}; refusing downgrade')
    entry = entries[0]
    metadata_sha1 = entry['sha1']
    metadata_url = entry['url']
    if not isinstance(metadata_sha1, str) or not re.fullmatch(r'[0-9a-f]{40}', metadata_sha1):
        raise RuntimeError('Invalid official Minecraft version metadata checksum')
    if metadata_url != f'https://piston-meta.mojang.com/v1/packages/{metadata_sha1}/{latest}.json':
        raise RuntimeError('Unexpected official Minecraft version metadata URL')
    if latest == current['version'] and metadata_sha1 == current['metadata_sha1']:
        log(f'Minecraft Java latest stable release: {latest} (current)')
        return current
    if latest == current['version']:
        log(f'Minecraft Java {latest} metadata updated upstream; verifying official server identity')
    else:
        log(f'Minecraft Java stable update: {current["version"]} -> {latest}')
    metadata_path = data_root() / 'Java' / latest / 'version.json'

    def metadata_pin(path):
        try:
            metadata = json_read(path)
            if metadata['id'] != latest or metadata.get('type') != 'release':
                raise RuntimeError('Official Minecraft version metadata does not match the stable release')
            if metadata['javaVersion']['majorVersion'] != 25:
                raise RuntimeError(f'Minecraft Java {latest} requires a different JDK; compatibility review required')
            server = metadata['downloads']['server']
            pin = _validate_java_pin({'version': latest, 'metadata_sha1': metadata_sha1,
                                      'metadata_url': metadata_url, 'server_sha1': server['sha1']})
            if server['url'] != f"https://piston-data.mojang.com/v1/objects/{server['sha1']}/server.jar":
                raise RuntimeError('Unexpected official Minecraft server download URL')
            return pin
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(f'Invalid official Minecraft Java {latest} metadata: {exc}') from exc

    # Validate the replacement before the downloader promotes it over an
    # existing same-version metadata file. Never trust a changed hash alone.
    _download(metadata_url, metadata_path, log, sha1=metadata_sha1, validator=metadata_pin)
    return metadata_pin(metadata_path)


def java_root(builds: Path) -> Path:
    return data_root() / 'Java' / JAVA_VERSION


def reference_root(builds: Path) -> Path:
    return data_root() / 'Bedrock' / 'Recovered26.1'


def read_reports(root: Path):
    """Validate real Java states and registries, not abbreviated RAG records."""
    reports = root / 'datagen/reports'
    blocks = json_read(reports / 'blocks.json')
    registries = json_read(reports / 'registries.json')
    if not isinstance(blocks, dict) or not isinstance(registries, dict):
        raise RuntimeError('Invalid Mojang datagen reports')
    block_ids = registries['minecraft:block']['entries']
    if set(blocks) != set(block_ids):
        raise RuntimeError('Mojang block and registry reports disagree')
    ids = set()
    for name, block in blocks.items():
        states = block['states']
        properties = block.get('properties', {})
        if not states or sum(s.get('default') is True for s in states) != 1:
            raise RuntimeError('Missing states/default in ' + name)
        for state in states:
            values = state.get('properties', {})
            if set(values) != set(properties) or any(v not in properties[k] for k,v in values.items()):
                raise RuntimeError('Invalid state properties in ' + name)
            if type(state['id']) is not int or state['id'] in ids:
                raise RuntimeError('Duplicate or invalid Java state ID')
            ids.add(state['id'])
    if not registries['minecraft:entity_type']['entries'] or not registries['minecraft:block_entity_type']['entries']:
        raise RuntimeError('Missing entity registry')
    return blocks, registries


def _report_hashes(root: Path):
    return {name: digest(root / 'datagen/reports' / name) for name in REPORT_NAMES}


def verify_java(builds: Path) -> dict:
    root = java_root(builds)
    try:
        metadata_path = root / 'version.json'
        if digest(metadata_path, 'sha1') != VERSION_SHA1:
            raise RuntimeError('Wrong Java metadata checksum; run ./Cinter setup data')
        metadata = json_read(metadata_path)
        if metadata['id'] != JAVA_VERSION or metadata['downloads']['server']['sha1'] != SERVER_SHA1:
            raise RuntimeError('Wrong Java version or server pin')
        return _verify_java_reports(root, _java_pin())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError('Minecraft data missing or invalid; run ./Cinter setup data: ' + str(exc)) from exc


def _verify_java_reports(root: Path, pin: dict) -> dict:
    # Datagen depends on the server JAR. Validate its exact bytes and the
    # previous receipt before reusing reports after metadata-only revisions.
    version = pin['version']
    server = root / f'minecraft_server_{version}.jar'
    if digest(server, 'sha1') != pin['server_sha1']:
        raise RuntimeError('Java server JAR checksum mismatch')
    hashes = _report_hashes(root)
    receipt = json_read(root / 'Datagen.json')
    if receipt != {'version': version, 'server_sha1': pin['server_sha1'],
                   'metadata_sha1': pin['metadata_sha1'], 'reports': hashes}:
        raise RuntimeError('Java datagen receipt mismatch; run ./Cinter setup data')
    blocks, registries = read_reports(root)
    return {'version': version, 'server_sha1': pin['server_sha1'], 'reports': hashes,
            'blocks': len(blocks), 'states': sum(len(b['states']) for b in blocks.values()),
            'entities': len(registries['minecraft:entity_type']['entries']),
            'block_entities': len(registries['minecraft:block_entity_type']['entries'])}


def _download(url: str, path: Path, log, *, sha1=None, validator=None, force=False, request=None):
    """Setup-only HTTP acquisition, with atomic installation and integrity checks."""
    def valid(p):
        if not p.is_file() or p.is_symlink() or not p.stat().st_size:
            return False
        if sha1 and digest(p, 'sha1') != sha1:
            return False
        if validator:
            validator(p)
        return True
    try:
        if not force and valid(path):
            return
    except (OSError, ValueError, RuntimeError):
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    log('Download ' + url)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '-', delete=False) as stream:
        pending = Path(stream.name)
        try:
            if request is None:
                request = urllib.request.Request(url, headers={'User-Agent': 'CinterForgeCraftMaster/0.2'})
            elif request.full_url != url:
                raise RuntimeError('Download request URL differs from verified acquisition URL')
            with urllib.request.urlopen(request, timeout=120) as response:
                total = 0
                expected_header = response.headers.get('Content-Length') if hasattr(response, 'headers') else None
                expected_bytes = int(expected_header) if expected_header and expected_header.isdecimal() else 0
                next_report = time.monotonic() + 5
                for chunk in iter(lambda: response.read(1024 * 1024), b''):
                    stream.write(chunk)
                    total += len(chunk)
                    if time.monotonic() >= next_report:
                        log(f"Downloading {path.name}: {total:,}/{expected_bytes:,} bytes ({100*total/expected_bytes:.1f}%)" if expected_bytes else f"Downloading {path.name}: {total:,} bytes")
                        next_report = time.monotonic() + 5
                log(f"Downloaded {path.name}: {total:,} bytes; verifying")
            stream.close()
            if not valid(pending):
                raise RuntimeError('Download integrity failure: ' + url)
            os.replace(pending, path)
        except BaseException:
            stream.close()
            pending.unlink(missing_ok=True)
            raise


# Official Eclipse Temurin release archive SHA-256 values (macOS only).
# https://github.com/adoptium/temurin25-binaries/releases/tag/jdk-25.0.5.1%2B2
MAC_JDK_VERSION = '25.0.5.1+2'
MAC_JDK_PINS = {
    'arm64': ('aarch64', '248353ea41be39d5d2c1c67c7ce0ae4d1668966aacd0c5308464bc1be42f677b'),
    'x86_64': ('x64', 'b4b96fb7b9babd1b4faab1238e1835d0d7dd77b0690d220643c749a9ac00db36'),
}


def java_command(explicit=None, *, verify=True) -> str:
    java_home = os.environ.get('JAVA_HOME')
    java = explicit or os.environ.get('CINTER_CRAFTMASTER_JAVA')
    if not java:
        java = (str(Path(java_home) / 'bin' / ('java.exe' if os.name == 'nt' else 'java'))
                if java_home else shutil.which('java') or '')
    if not java:
        raise RuntimeError('Java 25 JDK required; run ./Cinter setup mac or select JAVA_HOME')
    if not verify:
        return str(java)
    output = subprocess.check_output([str(java), '-version'], stderr=subprocess.STDOUT, text=True, timeout=20)
    match = re.search(r'version\s+"(\d+)', output)
    if not match or int(match.group(1)) < 25:
        raise RuntimeError(f'Minecraft Java {JAVA_VERSION} requires Java 25+')
    return str(java)


def mac_jdk_paths(builds: Path):
    if platform.system() != 'Darwin' or platform.machine() not in MAC_JDK_PINS:
        raise RuntimeError('Standalone Java server provisioning requires a native macOS host')
    architecture, pin = MAC_JDK_PINS[platform.machine()]
    filename = f'OpenJDK25U-jdk_{architecture}_mac_hotspot_25.0.5.1_2.tar.gz'
    root = application_root() / 'Toolchains/Java/mac' / architecture / MAC_JDK_VERSION
    return root, filename, pin


def verify_mac_jdk(builds: Path) -> dict:
    root, filename, pin = mac_jdk_paths(builds)
    receipt = json_read(root / 'Runtime.json')
    archive = root / filename
    if archive.is_symlink() or digest(archive) != pin:
        raise RuntimeError('Pinned macOS JDK archive checksum mismatch; rerun Setup')
    java = (root / 'Runtime' / receipt['java']).resolve(strict=True)
    if not java.is_relative_to((root / 'Runtime').resolve()) or digest(java) != receipt['java_sha256']:
        raise RuntimeError('Managed macOS JDK executable changed; rerun Setup')
    version = subprocess.check_output([str(java), '-version'], stderr=subprocess.STDOUT, text=True, timeout=20)
    if f'"{MAC_JDK_VERSION.split("+")[0]}"' not in version or MAC_JDK_VERSION not in version:
        raise RuntimeError('Unexpected managed macOS Java version: ' + version.strip())
    return {'java': str(java), 'java_sha256': digest(java), 'archive_sha256': pin,
            'version': MAC_JDK_VERSION}


def setup_mac_jdk(builds: Path, log, *, offline=False) -> dict:
    root, filename, pin = mac_jdk_paths(builds)
    try:
        return verify_mac_jdk(builds)
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError):
        if offline:
            raise
    def validate(path):
        if digest(path) != pin:
            raise RuntimeError('Temurin archive checksum mismatch')
    url = ('https://github.com/adoptium/temurin25-binaries/releases/download/'
           'jdk-25.0.5.1%2B2/' + filename)
    _download(url, root / filename, log, validator=validate)
    with tempfile.TemporaryDirectory(prefix='Java-', dir=root) as temp:
        pending = Path(temp) / 'Runtime'
        pending.mkdir()
        # The archive has already passed its pinned SHA-256 check. Use macOS's
        # built-in bsdtar (default path/link protections, no -P) rather than a
        # tarfile filter unavailable in early Python 3.11 patch releases.
        # Extract in a fresh private directory; never preserve archive ownership
        # or special permissions. Publish the runtime only after validation.
        log('Extracting verified macOS JDK archive')
        try:
            subprocess.run(['/usr/bin/tar', '-xzf', str(root / filename),
                            '-C', str(pending), '--no-same-owner',
                            '--no-same-permissions'], check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('Verified macOS JDK archive extraction failed') from exc
        candidates = list(pending.glob('*/Contents/Home/bin/java'))
        if len(candidates) != 1:
            raise RuntimeError('Unexpected Temurin macOS archive layout')
        java = candidates[0]
        java_command(java)
        relative = java.relative_to(pending).as_posix()
        receipt = {'java': relative, 'java_sha256': digest(java)}
        destination = root / 'Runtime'
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(pending, destination)
        json_write(root / 'Runtime.json', receipt)
    return verify_mac_jdk(builds)


def setup_java(builds: Path, log, run, *, offline=False) -> dict:
    if offline:
        return _setup_selected_java(builds, log, run, offline=True)
    previous = _java_pin()
    selected = discover_java_release(builds, log)
    _select_java_pin(selected)
    try:
        result = _setup_selected_java(builds, log, run, previous=previous)
        # Do not advertise a new release until its JAR and generated reports
        # are verified. Other versioned directories remain intact.
        if selected != previous:
            json_write(java_release_path(), selected)
            log(f'Minecraft Java {selected["version"]} verified and selected')
        return result
    except BaseException:
        _select_java_pin(previous)
        raise


def _setup_selected_java(builds: Path, log, run, *, offline=False, previous=None) -> dict:
    try:
        result = verify_java(builds)
        log(f"Java {JAVA_VERSION} data cache verified: {result['blocks']} blocks, {result['states']} states")
        return result
    except RuntimeError:
        if offline:
            raise
    root = java_root(builds)
    metadata_path = root / 'version.json'
    _download(VERSION_URL, metadata_path, log, sha1=VERSION_SHA1)
    metadata = json_read(metadata_path)
    info = metadata['downloads']['server']
    if metadata['id'] != JAVA_VERSION or info['sha1'] != SERVER_SHA1:
        raise RuntimeError('Mojang metadata does not match the pinned server')
    server = root / f'minecraft_server_{JAVA_VERSION}.jar'
    if (previous and previous['version'] == JAVA_VERSION
            and previous['server_sha1'] == SERVER_SHA1
            and previous['metadata_sha1'] != VERSION_SHA1):
        try:
            result = _verify_java_reports(root, previous)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError):
            log(f'Java {JAVA_VERSION} cached reports need regeneration')
        else:
            json_write(root / 'Datagen.json', {'version': JAVA_VERSION,
                       'server_sha1': SERVER_SHA1, 'metadata_sha1': VERSION_SHA1,
                       'reports': result['reports']})
            log(f'Java {JAVA_VERSION} metadata refreshed; verified server and datagen reports reused')
            return result
    _download(info['url'], server, log, sha1=SERVER_SHA1)
    # Reuse the original RAG generator invocation, but require the full reports.
    # A partial --reports or jar-extraction fallback is not an accepted cache.
    java = java_command()
    with tempfile.TemporaryDirectory(prefix='datagen-', dir=root) as temp:
        working = Path(temp)
        generated = working / 'datagen'
        run([java, '-DbundlerMainClass=net.minecraft.data.Main', '-jar', str(server),
             '--all', '--output', str(generated)], cwd=working, stage='Minecraft Java datagen')
        read_reports(working)
        hashes = _report_hashes(working)
        if digest(server, 'sha1') != SERVER_SHA1:
            raise RuntimeError('Java server changed during datagen')
        destination = root / 'datagen'
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(generated, destination)
        json_write(root / 'Datagen.json', {'version': JAVA_VERSION,
                   'server_sha1': SERVER_SHA1, 'metadata_sha1': VERSION_SHA1,
                   'reports': hashes})
    return verify_java(builds)


def validate_reference(path: Path) -> None:
    # Detect HTML error pages, empty downloads and non-table documentation.
    text = path.read_text(encoding='utf-8-sig')
    if sum(line.strip().startswith('|') for line in text.splitlines()) < 3:
        raise RuntimeError('Bedrock reference is not a populated markdown table: ' + str(path))


def mapping_source() -> Path:
    return Path(__file__).resolve().parents[1] / 'data/mappings'


def recovered_inputs(authored: Path) -> dict:
    root = authored / 'mappings'
    receipt = json_read(root / 'Recovery.json')
    # Record current editable inputs separately from immutable original provenance.
    result = {}
    for name, origin in receipt['files'].items():
        path = root / name
        if not path.is_file() or path.is_symlink():
            raise RuntimeError('Missing recovered mapping input: ' + str(path))
        result[name] = digest(path)
    return result


def setup_references(builds: Path, log, *, offline=False) -> dict:
    root = reference_root(builds)
    source = mapping_source()
    expected = {name: digest(source / name) for name in REFERENCE_NAMES}
    for name in REFERENCE_NAMES:
        validate_reference(source / name)
    result = {'source': 'recovered Versions/26.1', 'files': expected}
    receipt = root / 'receipt.json'
    try:
        if json_read(receipt) == result and all(digest(root / n) == h for n,h in expected.items()):
            return result
    except (OSError, ValueError):
        pass
    if offline:
        raise RuntimeError('Bedrock references not provisioned; run ./Cinter setup data on the host')
    root.mkdir(parents=True, exist_ok=True)
    for name in REFERENCE_NAMES:
        shutil.copy2(source / name, root / name)
    json_write(receipt, result)
    log('Recovered Bedrock reference tables verified: ' + str(root))
    return result


def recovered_overlay(authored: Path, recovered: Path) -> tuple[dict, dict]:
    """Project original export rules onto current block identities, not visuals.

    Original exporter was last-entry-wins; record duplicate IDs explicitly.
    Bedrock-only/legacy entries remain name-addressable without assigning a
    fake index. Existing Java visual indices are always the authoritative ones.
    """
    base = json_read(authored / 'Resources.json')['blocks']
    indices = {b['minecraft_id']: str(b['blockindex']) for b in base}
    if len(indices) != len(base) or len(set(indices.values())) != len(indices):
        raise RuntimeError('Ambiguous current Java block identities or indices')
    entries = json_read(recovered)['blocks']
    by_id, duplicates = {}, []
    for b in entries:
        key = b['minecraft_id']
        if not key or not b.get('bedrock_id') or not isinstance(b.get('export'), dict):
            raise RuntimeError('Invalid recovered export mapping: ' + str(key))
        if key in by_id:
            duplicates.append(key)
        item = {k: b[k] for k in ('minecraft_id','bedrock_id','bedrock_states','bedrock_aliases',
                                    'java_aliases','export','bedrock_light_emission',
                                    'bedrock_light_requires_lit_state') if k in b}
        if key in indices:
            item['blockindex'] = indices[key]
        by_id[key] = item
    missing = sorted(set(indices) - set(by_id))
    if missing:
        raise RuntimeError('Recovered mapping missing current Java IDs: ' + ', '.join(missing))
    return {'blocks': list(by_id.values())}, {'recovered_rows': len(entries),
        'unique_mapping_ids': len(by_id), 'duplicate_ids_last_wins': sorted(set(duplicates)),
        'base_ids': len(indices), 'name_only_ids': len(set(by_id)-set(indices)),
        'ids_with_state_rules': sum(bool(b['export'].get('state_rules')) for b in by_id.values())}


def compiled_overlay(authored: Path, log, *, write=False) -> Path:
    root = data_root() / 'RuntimeMappings'
    source = authored / 'mappings/RecoveredResources.json'
    # Explicit reviewed override is supported; normal Build uses recovered original.
    if (authored / 'ResourcesNew.json').is_file():
        source = authored / 'ResourcesNew.json'
    overlay, report = recovered_overlay(authored, source)
    output = root / 'ResourcesNew.json'
    expected = json.dumps(overlay, indent=2, sort_keys=True) + '\n'
    if write:
        json_write(output, overlay)
        json_write(root / 'MappingCoverage.json', report)
        log(f"Recovered mappings: {report['unique_mapping_ids']} IDs, {report['ids_with_state_rules']} with rules; preserved {report['base_ids']} current indices")
    elif not output.is_file() or output.read_text(encoding='utf-8') != expected:
        raise RuntimeError('Recovered mapping closure missing or stale; run ./Cinter build data')
    return output


def setup_data(builds: Path, log, run, *, offline=False) -> dict:
    recovered_overlay(mapping_source().parent, mapping_source() / 'RecoveredResources.json')
    return {'java': setup_java(builds, log, run, offline=offline),
            'bedrock_references': setup_references(builds, log, offline=offline),
            'mapping_inputs': recovered_inputs(mapping_source().parent)}


def reference_state_coverage(blocks: dict, overlay: dict, bedrock_ids: set[str]) -> dict:
    """Inventory all registry property values against the authored native rule dialect.

    A covered value has a syntactically applicable rule, not a proven equivalent
    Bedrock state. The recovered Bedrock Wiki inventory is older than the Java
    registry; absence from it is a review signal, not evidence of invalidity.
    Do not execute a second converter here or infer coverage from default values.
    """
    mapping = {b['minecraft_id']: b for b in overlay['blocks']}
    result = {}
    totals = dict(java_blocks=len(blocks), java_states=0, properties=0,
                  property_values=0, rule_accounted_values=0,
                  native_special_values=0, unaccounted_values=0,
                  missing_mapping_ids=0, targets_not_in_recovered_inventory=0)
    for name, block in sorted(blocks.items()):
        row = mapping.get(name)
        export = row['export'] if row else {}
        rules = export.get('state_rules', [])
        allowed = {a['name'] for a in export.get('allowed_bedrock_states', [])}
        domains = {}
        for entry in export.get('allowed_bedrock_states', []):
            raw = entry.get('valid_values', '').strip()
            if not raw:
                continue
            # The recovered table uses newline-delimited enumerations and
            # occasionally an inclusive integer range. Ambiguous prose is
            # left unvalidated, never assumed to be an exhaustive domain.
            match = re.fullmatch(r'(-?\d+)\s*-\s*(-?\d+)', raw)
            if match and 0 <= int(match[2]) - int(match[1]) <= 4096:
                domain = {str(i) for i in range(int(match[1]), int(match[2]) + 1)}
            elif all(re.fullmatch(r'[\w:-]+', part) for part in raw.splitlines()):
                domain = set(raw.splitlines())
            else:
                continue
            domains.setdefault(entry['name'], set()).update(domain)
        stripped = set(export.get('strip_java_states', []))
        targets = {row['bedrock_id']} if row else set()
        properties = block.get('properties', {})
        ignored_rules = []
        domain_mismatches = []
        covered = {prop: set() for prop in properties}
        for index, rule in enumerate(rules):
            when = rule.get('when')
            if when is not None:
                prop, value = when.get('java_state'), when.get('equals')
                changes = rule.get('set_bedrock_states', {})
                removes = rule.get('remove_bedrock_states', [])
                target = rule.get('bedrock_id')
                # The C++ rule reader only supports an exact condition and a
                # literal replacement ID; templates and wildcards are not rules.
                surviving = {key: v for key, v in changes.items()
                             if key not in stripped and (not allowed or key in allowed)}
                if prop not in properties or value not in properties[prop] or not (
                    target or surviving or removes
                ) or 'bedrock_id_template' in rule:
                    ignored_rules.append(index)
                    continue
                if target:
                    targets.add(target)
                invalid = {key: v for key, v in surviving.items()
                           if key in domains and str(v) not in domains[key]}
                if invalid:
                    domain_mismatches.append({'rule': index, 'java_value': value,
                                              'invalid_target_values': invalid})
                    continue
                covered[prop].add(value)
            else:
                prop, key = rule.get('java_state'), rule.get('bedrock_state')
                if prop not in properties or not key or key in stripped or (allowed and key not in allowed):
                    ignored_rules.append(index)
                    continue
                value_map = rule.get('value_map', {})
                for value in properties[prop]:
                    if value_map and value not in value_map:
                        continue
                    mapped = str(value_map.get(value, value))
                    if key in domains and mapped not in domains[key]:
                        domain_mismatches.append({'rule': index, 'java_value': value,
                                                  'invalid_target_values': {key: mapped}})
                        continue
                    covered[prop].add(value)
        property_report = {}
        for prop, values in sorted(properties.items()):
            native = set()
            # Existing native C++ postprocessing, separate from generic state rules.
            if row and name == 'minecraft:chiseled_bookshelf' and re.fullmatch(r'slot_[0-5]_occupied', prop):
                native.update(values)
            if row and (name == 'minecraft:shulker_box' or name.endswith('_shulker_box')) and prop == 'facing':
                native.update(values)
            if row and prop == 'waterlogged':
                native.update(v for v in values if v in ('false', 'true'))
            rule_values = covered[prop] - native
            missing = set(values) - rule_values - native
            property_report[prop] = {'legal_values': sorted(values),
                                     'rule_accounted': sorted(rule_values),
                                     'native_special': sorted(native),
                                     'unaccounted': sorted(missing)}
            totals['properties'] += 1
            totals['property_values'] += len(values)
            totals['rule_accounted_values'] += len(rule_values)
            totals['native_special_values'] += len(native)
            totals['unaccounted_values'] += len(missing)
        absent = sorted(targets - bedrock_ids)
        state_count = len(block['states'])
        totals['java_states'] += state_count
        totals['missing_mapping_ids'] += row is None
        totals['targets_not_in_recovered_inventory'] += bool(absent)
        result[name] = {'mapping_present': row is not None, 'java_state_count': state_count,
                        'bedrock_targets': sorted(targets), 'targets_not_in_recovered_inventory': absent,
                        'ignored_rule_indices': ignored_rules, 'rule_domain_mismatches': domain_mismatches,
                        'properties': property_report}
    return {'schema': 'cinterforge.block-state-coverage.v1', 'totals': totals, 'blocks': result,
            'note': 'Rule applicability inventory, not semantic or native conversion acceptance. '
                    'Unaccounted values include derived/edition-only properties. '
                    'Target IDs checked against recovered 26.1 Wiki inventory, not a live Bedrock registry.'}


def build_data(builds: Path, authored_data: Path, log) -> dict:
    """Build offline inventories and copy only actual runtime data, not raw JARs."""
    java = verify_java(builds)
    references = setup_references(builds, log, offline=True)
    blocks, registries = read_reports(java_root(builds))
    base = json_read(authored_data / 'Resources.json')
    existing = {b['minecraft_id'] for b in base['blocks'] if b.get('minecraft_id')}
    host_build = os.environ.get('CINTER_CRAFTMASTER_DATA_OFFLINE') != '1'
    overlay = compiled_overlay(authored_data, log, write=host_build)
    mapping = json_read(overlay)
    explicit = {b['minecraft_id'] for b in mapping['blocks']}
    ids_path = authored_data / 'mappings/minecraft_wiki_block_ids_flat.csv'
    with ids_path.open(encoding='utf-8-sig', newline='') as stream:
        bedrock_ids = {r['FullIdentifier'] for r in csv.DictReader(stream)
                       if r['Edition'] == 'bedrock' and r['IsLikelyBlockID'] == 'True'}
    state_coverage = reference_state_coverage(blocks, mapping, bedrock_ids)
    state_coverage['recovered_id_inventory_sha256'] = digest(ids_path)
    report = {'java': java, 'bedrock_references': references,
              'java_ids_missing_from_base': sorted(set(blocks) - existing),
              'java_ids_without_explicit_overlay': sorted(set(blocks) - explicit),
              'explicit_overlay_ids': len(explicit & set(blocks)),
              'block_state_coverage': state_coverage,
              'note': 'Identity and rule-applicability inventory only; does not establish native conversion parity.'}
    if host_build:
        json_write(data_root() / 'ReferenceCoverage.json', report)
    elif json_read(data_root() / 'ReferenceCoverage.json') != report:
        raise RuntimeError('Host reference coverage missing or stale; run host Build data')
    log(f"Reference inventory: {java['blocks']} Java blocks, {java['states']} states; "
        f"{len(report['java_ids_missing_from_base'])} missing from Resources.json; "
        f"{report['explicit_overlay_ids']} explicit overlay IDs")
    counts = state_coverage['totals']
    log(f"Block-state coverage: {counts['property_values']} legal property values, "
        f"{counts['rule_accounted_values']} rule-accounted, {counts['native_special_values']} native-special, "
        f"{counts['unaccounted_values']} unaccounted (not a native acceptance result)")
    return report


def _mapping_paths(builds: Path, authored_data: Path):
    mapping_root = authored_data / 'mappings'
    return {'authored': mapping_root / 'block_mappings.csv',
            'workbook': mapping_root / 'minecraft_wiki_resolved_block_mappings.xlsx',
            'states': mapping_root / 'minecraft_wiki_block_states_flat.csv',
            'base': authored_data / 'Resources.json'}


def _mapping_input_hashes(builds: Path, authored_data: Path):
    paths = _mapping_paths(builds, authored_data)
    if not all(p.is_file() for p in paths.values()):
        return None
    return {name: digest(path) for name, path in paths.items()}


def reviewed_overlay(builds: Path, authored_data: Path) -> Path:
    return compiled_overlay(authored_data, lambda _: None)


def build_reviewed_mappings(builds: Path, repo: Path, log, run):
    """Run the recovered final rule engine to produce a review candidate.

    The original engine expects the workbook and state CSV beside the edited
    mapping CSV; copy those inputs into a disposable saves reference workspace. This
    command never edits the authored CSV or installs a generated draft.
    """
    import sys
    verify_java(builds)
    setup_references(builds, log, offline=True)
    inputs = _mapping_paths(builds, repo / 'data')
    missing = [str(p) for p in inputs.values() if not p.is_file()]
    if missing:
        raise RuntimeError('Reviewed mapping inputs missing:\n  ' + '\n  '.join(missing))
    before = _mapping_input_hashes(builds, repo / 'data')
    root = data_root() / 'ReviewedMappings'
    root.mkdir(parents=True, exist_ok=True)
    (root / 'receipt.json').unlink(missing_ok=True)
    script = repo / 'lifecycle/mappings/craftmaster_scrape_wiki_rules.py'
    with tempfile.TemporaryDirectory(prefix='Inputs-', dir=root) as temp:
        work = Path(temp)
        for key in ('authored', 'workbook', 'states'):
            shutil.copy2(inputs[key], work / inputs[key].name)
        run([sys.executable, '-B', str(script), '--build-rules-from',
             str(work / inputs['authored'].name), '--resources', str(inputs['base']), '--output-dir', str(root)],
            cwd=repo, stage='CraftMaster original final mapping rules')
    output = root / 'ResourcesNew.json'
    entries = json_read(output)['blocks']
    if not entries or not any(b.get('bedrock_id') for b in entries):
        raise RuntimeError('Mapping generator did not produce a usable overlay')
    if before != _mapping_input_hashes(builds, repo / 'data'):
        raise RuntimeError('Mapping inputs changed during generation')
    json_write(root / 'receipt.json', {'inputs': before, 'generator': digest(script), 'output': digest(output)})
    log('Mapping candidate generated for review; normal Build retains recovered baseline until explicitly promoted to data/ResourcesNew.json.')


def build_draft_mappings(builds: Path, repo: Path, log, run):
    """Recover the original extract/build/merge workflow as an explicit draft.

    A saved Minecraft Wiki Block states HTML input is required; the old
    extraction code used this input, and an index/landing page is not a substitute.
    Draft output is never selected as the runtime overlay by Build.
    """
    import sys
    verify_java(builds)
    setup_references(builds, log, offline=True)
    root = data_root() / 'DraftMappings'
    assets = root / 'Inputs'
    html = repo / 'data/mappings/Block states – Minecraft Wiki.html'
    if not html.is_file():
        raise RuntimeError('Original Wiki state-table HTML is missing: ' + str(html))
    assets.mkdir(parents=True, exist_ok=True)
    for name in REFERENCE_NAMES:
        shutil.copy2(reference_root(builds) / name, assets / name)
    shutil.copy2(html, assets / html.name)
    shutil.copy2(repo / 'data/Resources.json', assets / 'Resources.json')
    shutil.copy2(java_root(builds) / 'datagen/reports/blocks.json', assets / 'JavaBlocks.json')
    scripts = repo / 'lifecycle/mappings'
    intermediate = root / 'BedrockIntermediates'
    run([sys.executable, '-B', str(scripts / 'craftmaster_bedrock_extract.py'),
         '--assets-dir', str(assets), '--out-dir', str(intermediate)], stage='CraftMaster Bedrock extraction')
    override = repo / 'data/mappings/BedrockManualOverrides.csv'
    if override.is_file():
        shutil.copy2(override, intermediate / override.name)
    generated = root / 'Resources.bedrock.generated.json'
    run([sys.executable, '-B', str(scripts / 'craftmaster_bedrock_build.py'),
         '--assets-dir', str(assets), '--intermediate-dir', str(intermediate), '--out', str(generated)],
        stage='CraftMaster Bedrock draft generation')
    run([sys.executable, '-B', str(scripts / 'craftmaster_bedrock_merge.py'),
         '--resources', str(assets / 'Resources.json'), '--generated', str(generated),
         '--output', str(root / 'Resources.testing.json'), '--sync-bedrock-states'], stage='CraftMaster draft merge')
    log('Draft mapping output: ' + str(root) + ' (not installed in the native converter)')


def craftu_offline_assets(data: Path) -> str:
    """Portable static-site export of canonical model JSON and PNGs for file://.

    The game pack remains authoritative. The site export is checked for exact
    equivalence and is not used as input to Minecraft pack construction.
    """
    import base64
    pack = data / 'java_object_resources'
    payload = {'catalog': json_read(data / 'craftu/item-artwork.json'), 'models': {}, 'textures': {}}
    for asset in sorted((pack / 'assets').rglob('*')):
        if not asset.is_file() or content_artifacts().is_filesystem_metadata(asset.relative_to(pack)):
            continue
        name = asset.relative_to(pack).as_posix()
        parts = name.split('/')
        if asset.suffix == '.json' and parts[2] in ('models', 'items'):
            payload['models'][name] = json_read(asset)
        elif asset.suffix == '.png' and parts[2] == 'textures':
            payload['textures'][name] = 'data:image/png;base64,' + base64.b64encode(asset.read_bytes()).decode('ascii')
    return '/* Portable CraftU site data; source: java_object_resources and item-artwork.json. */\n' + 'globalThis.CraftUOffline=' + json.dumps(payload, ensure_ascii=True, separators=(',', ':'), sort_keys=True) + ';\n'


PROJECT_PACKS = ('java_object_datapack', 'java_object_resources', 'bedrock_craftu_resources', 'craftu')
BASE_JAVA_PACKS = PROJECT_PACKS[:2]
LOBBY_PROJECT = 'STORY-Lets-All-Go-to-the-Lobby'



# Source-backed story items use the existing item-artwork registry and Java
# model format. Unlike the fixed CraftU Essentials composition, these packs
# are exported per Story and never replace global Essentials.
STORY_ITEM_PACKS = ('java_object_resources', 'bedrock_object_datapack', 'bedrock_object_resources')


def java_story_resource_member(name: str) -> bool:
    """Select native members; leave editable artwork and documentation authored.

    Older attached StoryPacks also contain these authoring-only files. Use the
    same policy when exporting and merging them; reject other unexpected paths.
    """
    try:
        from lifecycle.world_artifacts import is_filesystem_metadata, safe_member
    except ModuleNotFoundError:
        from world_artifacts import is_filesystem_metadata, safe_member
    if is_filesystem_metadata(name):
        return False
    parts = safe_member(name).parts
    if name == 'README.md' or parts[0] == 'Artwork':
        return False
    if name == 'pack.mcmeta':
        return True
    if not name.startswith('assets/') or not re.fullmatch(r'[a-z0-9_./-]+', name):
        raise ValueError('Invalid Story resource member: ' + name)
    return True


def story_item_artwork(project, things):
    """Read the existing registry or explicit entity-owned artwork, never both for an ID."""
    try:
        from lifecycle.story_sessions import regular
    except ModuleNotFoundError:
        from story_sessions import regular
    data = authored_root(project)
    registry_path = authored_member(data, 'item-artwork.json')
    records = {}
    if registry_path.exists():
        registry = json_read(regular(project, registry_path.relative_to(project).as_posix()))
        if registry.get('schema') != 'cinterforge.craftu.item-artwork.v1' or not isinstance(registry.get('records'), dict):
            raise ValueError('Invalid authored item-artwork registry')
        records.update(registry['records'])
    portable = {}
    for key, row in things.items():
        if 'item_artwork' not in row:
            continue
        if key in records:
            raise ValueError('Duplicate Story item artwork: '+key)
        art = row['item_artwork']
        if not isinstance(art, dict) or not str(art.get('texture','')).startswith(authored_member(data, f'Things/{key}/Java/assets').relative_to(data).as_posix() + '/'):
            raise ValueError('Invalid portable Story item artwork: '+key)
        portable[key] = authored_member(data, f'Things/{key}')
        records[key] = art
    if not records:
        if registry_path.exists():
            raise ValueError('Empty authored item-artwork registry')
        return {}, {}
    return records, portable


def story_pack_project(project):
    """Both native item layouts retain explicit Story-level pack ownership."""
    data = authored_root(project)
    return any(authored_member(data, name).exists() for name in ('item-artwork.json', 'bedrock_object_datapack', 'bedrock_object_resources'))


def story_item_pack_inputs(project: Path):
    """Resolve actual pack members and canonical native item bindings.

    No world is opened or modified. Bedrock icons are derived byte-for-byte
    from the Java texture, and identity is never inferred from display names.
    """
    try:
        from lifecycle.story_sessions import ID, catalog_rows, regular
        from lifecycle.world_artifacts import is_filesystem_metadata, safe_member
    except ModuleNotFoundError:
        # The Build resource closure installs these same owner modules flat.
        from story_sessions import ID, catalog_rows, regular
        from world_artifacts import is_filesystem_metadata, safe_member
    project = Path(project).absolute()
    if not ID.fullmatch(project.name) or not project.name.startswith('STORY-'):
        raise ValueError('Expected a stable Story project ID')
    data = authored_root(project)
    things = catalog_rows(project, 'things')
    records, portable = story_item_artwork(project, things)
    if not records:
        if story_pack_project(project):
            raise ValueError('Story pack has no authored item artwork')
        return {}, {}
    packs = {}
    for name in STORY_ITEM_PACKS:
        folder = authored_member(data, name)
        if not folder.is_dir() or any(p.is_symlink() for p in (folder,*folder.parents)):
            raise ValueError('Missing or linked Story pack: '+name)
        members = {}
        for path in sorted(folder.rglob('*')):
            rel = path.relative_to(folder)
            if is_filesystem_metadata(rel) or '__pycache__' in rel.parts:
                continue
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError('Unsafe Story pack member: '+str(rel))
            if path.is_file():
                safe_member(rel.as_posix())
                if name == 'java_object_resources' and not java_story_resource_member(rel.as_posix()):
                    continue
                members[rel.as_posix()] = path.read_bytes()
        packs[name] = members
    # Entity folders own only their native fragments. Pack headers remain
    # Story-scoped; atlas entries are merged using the existing native format.
    for key, folder in sorted(portable.items()):
        for name, relative in zip(STORY_ITEM_PACKS, ('Java','Bedrock/Behavior','Bedrock/Resources')):
            fragment = folder/relative
            if not fragment.is_dir() or any(p.is_symlink() for p in (fragment,*fragment.parents)):
                raise ValueError('Missing or linked native entity fragment: '+str(fragment))
            members = packs[name]
            for path in sorted(fragment.rglob('*')):
                rel = path.relative_to(fragment)
                if is_filesystem_metadata(rel) or '__pycache__' in rel.parts:
                    continue
                if path.is_symlink() or not (path.is_file() or path.is_dir()):
                    raise ValueError('Unsafe native entity member: '+str(path))
                if not path.is_file():
                    continue
                member = rel.as_posix()
                safe_member(member)
                if name == 'java_object_resources' and (not member.startswith('assets/') or not java_story_resource_member(member)):
                    raise ValueError('Entity Java fragment must contain native assets only: '+member)
                if name != 'java_object_resources' and member == 'manifest.json':
                    raise ValueError('Entity fragment cannot own a Story pack manifest: '+key)
                raw = path.read_bytes()
                if name == 'java_object_resources' and member == 'assets/minecraft/atlases/items.json':
                    base = json.loads(members[member]); extra = json.loads(raw)
                    if set(extra) != {'sources'} or not isinstance(extra['sources'],list):
                        raise ValueError('Invalid entity Java atlas: '+key)
                    for entry in extra['sources']:
                        if entry in base['sources']:
                            raise ValueError('Duplicate Java atlas entry: '+key)
                        base['sources'].append(entry)
                    members[member] = json.dumps(base,indent=2).encode()
                elif name == 'bedrock_object_resources' and member == 'textures/item_texture.json':
                    base = json.loads(members[member]); extra = json.loads(raw)
                    if set(extra) != {'texture_data'} or not isinstance(extra['texture_data'],dict):
                        raise ValueError('Invalid entity Bedrock atlas: '+key)
                    if set(base['texture_data']) & set(extra['texture_data']):
                        raise ValueError('Duplicate Bedrock atlas entry: '+key)
                    base['texture_data'].update(extra['texture_data'])
                    members[member] = json.dumps(base,indent=2).encode()
                else:
                    if member in members:
                        raise ValueError('Conflicting native entity pack member: '+key+'/'+member)
                    members[member] = raw
    java, behavior, resource = (packs[name] for name in STORY_ITEM_PACKS)
    # Validate native pack metadata before generating anything.
    if not isinstance(json.loads(java['pack.mcmeta']).get('pack'), dict):
        raise ValueError('Invalid Java resource pack metadata')
    manifests = [json.loads(p['manifest.json']) for p in (behavior, resource)]
    for manifest, kind in zip(manifests, ('data','resources')):
        if (manifest.get('format_version') != 2 or len(manifest.get('modules', [])) != 1
                or manifest['modules'][0].get('type') != kind):
            raise ValueError('Invalid Bedrock Story pack manifest')
    atlas = json.loads(resource['textures/item_texture.json'])['texture_data']
    definitions = {}
    for name, raw in behavior.items():
        if name.startswith('items/') and name.endswith('.json'):
            item = json.loads(raw)['minecraft:item']
            identity = item['description']['identifier']
            if identity in definitions:
                raise ValueError('Duplicate Bedrock item: '+identity)
            definitions[identity] = item
    java_atlas = json.loads(java['assets/minecraft/atlases/items.json'])['sources']
    bindings, seen, seen_models, seen_icons = {}, set(), set(), set()
    for key, row in sorted(records.items()):
        if key not in things or not ID.fullmatch(key):
            raise ValueError('Artwork has no authored Thing: '+key)
        carrier, model = row['java_item'], row['java_model']
        native, icon = row['bedrock_item'], row['bedrock_icon']
        if (not re.fullmatch(r'minecraft:[a-z0-9_]+', carrier)
                or not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_/-]+', model)
                or '..' in model or '//' in model
                or not re.fullmatch(r'[a-z0-9_]+:[a-z0-9_]+', native)
                or native.startswith('minecraft:')
                or not re.fullmatch(r'[a-z0-9_]+', icon)
                or native != things[key].get('minecraft_id')
                or native in seen or model in seen_models or icon in seen_icons):
            raise ValueError('Invalid or conflicting native item binding: '+key)
        seen.add(native); seen_models.add(model); seen_icons.add(icon)
        namespace, slug = model.split(':',1)
        item_model = json.loads(java[f'assets/{namespace}/items/{slug}.json'])['model']
        expected_model = f'{namespace}:item/{slug}'
        if item_model != {'type':'minecraft:model','model':expected_model}:
            raise ValueError('Unexpected Java item model: '+key)
        geometry = json.loads(java[f'assets/{namespace}/models/item/{slug}.json'])
        texture = geometry['textures']['layer0']
        if not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_/-]+', texture) or '..' in texture:
            raise ValueError('Unsafe texture ID: '+key)
        tn, ts = texture.split(':',1)
        texture_path = f'assets/{tn}/textures/{ts}.png'
        prefix = (portable[key] / 'Java').relative_to(data).as_posix() + '/' if key in portable else authored_member(data, 'java_object_resources').relative_to(data).as_posix() + '/'
        if row['texture'] != prefix+texture_path:
            raise ValueError('Java model and registry texture differ: '+key)
        png = java[texture_path]
        if not png.startswith(b'\x89PNG\r\n\x1a\n') or {'type':'minecraft:single','resource':texture} not in java_atlas:
            raise ValueError('Missing Java atlas texture: '+key)
        definition = definitions[native]['components']
        if definition['minecraft:icon']['textures']['default'] != icon:
            raise ValueError('Bedrock definition and registry icon differ: '+key)
        dest = atlas[icon]['textures']
        if not re.fullmatch(r'textures/items/[a-z0-9_/-]+',dest) or '..' in dest or '//' in dest:
            raise ValueError('Unsafe Bedrock texture path: '+key)
        dest += '.png'
        if dest in resource and resource[dest] != png:
            raise ValueError('Conflicting Bedrock artwork: '+key)
        resource[dest] = png
        # Match exact authored identity, not the carrier or display name.
        encode = lambda value: json.dumps(value, ensure_ascii=True, separators=(',',':'))
        custom = encode({'cinterforge':{'kind':'story_item','story':project.name,'thing':key}})
        name = encode({'text':things[key]['name'],'italic':False})
        bindings[key] = {'java':{'give_item':carrier+'[minecraft:item_model='+encode(model)+',minecraft:custom_name='+name+',minecraft:custom_data='+custom+']',
                                 'match_item':carrier+'[minecraft:custom_data='+custom+']'},
                         'bedrock':{'item':native}, 'texture':row['texture']}
    if set(definitions) != seen or set(atlas) != seen_icons or not bindings:
        raise ValueError('Unbound Bedrock item definition or texture')
    return packs, bindings


def graphic_novel_bedrock_binding(project, record):
    """A unique native item ID for one authored PDF, reusing the shared icon.

    Bedrock lacks Java's arbitrary item custom_data. Identity therefore lives
    in the generated item definition, not a generic book or a second artwork.
    """
    try:
        from lifecycle.story_sessions import ID, regular
    except ModuleNotFoundError:
        from story_sessions import ID, regular
    key = record.get('id')
    if (not isinstance(key,str) or not ID.fullmatch(key) or
            record.get('content-class') != 'graphic-novel' or record.get('minecraft_id') != 'cinter:graphic_novel'):
        raise ValueError('Invalid authored Graphic Novel identity')
    title = record.get('title') or record.get('name')
    relative = record.get('pdf')
    if not isinstance(title,str) or not title or len(title)>80 or not isinstance(relative,str) or not relative.lower().endswith('.pdf'):
        raise ValueError('Invalid Graphic Novel metadata')
    pdf = regular(project,authored_root(project).name+'/'+relative)
    with pdf.open('rb') as stream:
        if stream.read(5)!=b'%PDF-': raise ValueError('Graphic Novel content must be a PDF')
    stable = hashlib.sha256((project.name+'\0'+key).encode()).hexdigest()[:32]
    identity = 'cinter:novel_'+stable
    return {'item':identity, 'title':title, 'story':project.name,'thing':key,'pdf':relative,'pdf_sha256':digest(pdf)}


def build_story_item_packs(project: Path, *, output=None):
    """Build standalone native packs under the Story's visible Intermediates.

    Pack UUIDs are deterministic per project. The authored template remains
    untouched; each exported behavior pack depends on its own resource pack.
    This is an explicit authoring export, not automatic world installation.
    """
    import uuid
    import zipfile
    packs, bindings = story_item_pack_inputs(project)
    if not packs:
        raise ValueError('Story has no authored native item packs')
    project = Path(project).absolute()
    uid = lambda key: str(uuid.uuid5(uuid.NAMESPACE_URL, 'https://cinterforge.com/story/'+project.name+'/'+key))
    for kind, name in (('behavior','bedrock_object_datapack'),('resource','bedrock_object_resources')):
        members = packs[name]
        manifest = json.loads(members['manifest.json'])
        manifest['header']['uuid'] = uid(kind)
        manifest['header']['name'] = project.name+' '+kind
        manifest['modules'][0]['uuid'] = uid(kind+'-module')
        if kind == 'behavior':
            # Export the same native version as the legacy-install migration.
            version = manifest['header']['version']
            manifest['header']['version'] = [version[0],version[1],version[2]+1]
            manifest['modules'][0]['version'] = manifest['header']['version']
            resource = json.loads(packs['bedrock_object_resources']['manifest.json'])
            manifest['dependencies'] = [{'uuid':uid('resource'),'version':resource['header']['version']}]
        members['manifest.json'] = (json.dumps(manifest,indent=2)+'\n').encode()
    try:
        from lifecycle.story_sessions import catalog_rows
    except ModuleNotFoundError:
        from story_sessions import catalog_rows
    novels = {}
    for key, record in catalog_rows(project,'things').items():
        if record.get('content-class') != 'graphic-novel': continue
        binding = graphic_novel_bedrock_binding(project,record)
        # One native definition per PDF identity, no duplicated texture/model.
        filename = 'items/'+binding['item'].split(':',1)[1]+'.json'
        behavior = packs['bedrock_object_datapack']
        if filename in behavior: raise ValueError('Conflicting generated Graphic Novel item')
        definition = {'format_version':'1.21.100','minecraft:item':{
            'description':{'identifier':binding['item']},'components':{
            'minecraft:display_name':{'value':binding['title']},
            'minecraft:icon':{'textures':{'default':'cinter_graphic_novel'}},
            'minecraft:max_stack_size':16,'minecraft:tags':{'tags':['minecraft:bookshelf_books']}}}}
        behavior[filename]=(json.dumps(definition,indent=2)+'\n').encode()
        novels[key]=binding
    # ServerSDK owns the native command-visibility compatibility policy.
    try:
        from data.CinterForgeBedrockAccess import command_story_item
    except ModuleNotFoundError:
        from CinterForgeBedrockAccess import command_story_item
    for name, raw in list(packs['bedrock_object_datapack'].items()):
        if name.startswith('items/') and name.endswith('.json'):
            packs['bedrock_object_datapack'][name] = command_story_item(raw)
    out = Path(output).absolute() if output is not None else semantic_directory(project)/'Minecraft'
    if any(p.is_symlink() for p in (out,*out.parents)):
        raise ValueError('Linked Story pack output path')
    out.mkdir(parents=True,exist_ok=True)
    receipt = out/'ItemBindings.json'
    receipt.unlink(missing_ok=True)
    archives = {}
    for name, filename in zip(STORY_ITEM_PACKS,('JavaResources.zip','BedrockBehavior.mcpack','BedrockResources.mcpack')):
        target = out/filename
        pending = out/(filename+'.part')
        try:
            with zipfile.ZipFile(pending,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for rel, content in sorted(packs[name].items()):
                    info = zipfile.ZipInfo(rel,(1980,1,1,0,0,0)); info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info,content)
            os.replace(pending,target)
        finally:
            pending.unlink(missing_ok=True)
        archives[filename] = digest(target)
    result = {'schema':'cinterforge.story.item-bindings.v1','story':project.name,'items':bindings,'graphic_novels':novels,'archives':archives}
    json_write(receipt,result)
    return receipt



def attach_story_item_packs(project: Path, world: Path, origin=None):
    """Explicit stopped-world authoring operation; never writes terrain or NBT."""
    import zipfile
    try:
        from lifecycle.world_artifacts import require_closed_java_save
        from data.world_authoring import bind_design, binding_path
    except ModuleNotFoundError:
        from world_artifacts import require_closed_java_save
        from world_authoring import bind_design, binding_path
    project, world = Path(project).absolute(), Path(world).absolute()
    if (not world.is_dir() or not (world/'level.dat').is_file() or
            any(p.is_symlink() for p in (world/'level.dat', world, *world.parents))):
        raise ValueError('Expected a closed, existing Java save')
    require_closed_java_save(world)
    binding = binding_path(world)
    if binding.exists():
        current = json_read(binding)
        if current.get('story_id') != project.name:
            raise ValueError('World is already associated with another Story')
        if origin is not None and current.get('origin') is not None and current['origin'] != list(origin):
            raise ValueError('Origin differs from existing world design binding')
    target = world/'CinterForge/StoryPacks.zip'
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError('Linked world Story pack destination')
    target.parent.mkdir(exist_ok=True)
    pending = target.with_suffix('.zip.part')
    if pending.is_symlink():
        raise ValueError('Linked pending Story pack')
    # Attachment reads authored inputs, including the read-only bundled Lobby.
    # Export scratch belongs to the save, not a source checkout or app bundle.
    try:
        with tempfile.TemporaryDirectory(prefix='StoryPack-',dir=target.parent) as temp:
            receipt = build_story_item_packs(project,output=Path(temp))
            result = json_read(receipt)
            with zipfile.ZipFile(pending,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for name in ('ItemBindings.json', *sorted(result['archives'])):
                    info = zipfile.ZipInfo(name,(1980,1,1,0,0,0)); info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info,(receipt.parent/name).read_bytes())
        if not binding.exists():
            bind_design(world, project.name, list(origin) if origin is not None else None, project=project)
        os.replace(pending,target)
    finally:
        pending.unlink(missing_ok=True)
    return target


def project_content_data(authored: Path):
    from data.craftu_construct import project_content_data as resolve
    return resolve(authored.parent, Path(os.environ.get('CINTER_BUILDS_ROOT') or authored.parent.parent/'Builds'))


def base_project_pack_sources(authored: Path, builds=None):
    """Resolve shared Java definitions and artwork independently of Stories."""
    from data.craftu_construct import shared_java_data
    sources = {}
    root = shared_java_data(authored.parent, builds)
    for pack in BASE_JAVA_PACKS:
        folder = root / pack
        if folder.is_symlink() or not (folder/'pack.mcmeta').is_file():
            raise RuntimeError('Missing shared Java pack: ' + str(folder))
        for path in sorted(folder.rglob('*')):
            relative = path.relative_to(root)
            if content_artifacts().is_filesystem_metadata(relative) or '__pycache__' in relative.parts:
                continue
            if path.is_symlink():
                raise RuntimeError('Linked shared Java pack member: ' + str(path))
            if path.is_file():
                sources[relative.as_posix()] = path
    return sources


def project_pack_sources(root: Path):
    """Exact project-owned files, using unchanged runtime-relative names."""
    from data.portfolio import LIBRARY_PATH
    mutable_library = Path(LIBRARY_PATH).relative_to('Data')
    sources = {}
    for pack in PROJECT_PACKS:
        folder = authored_member(root, pack)
        if folder.is_symlink() or not folder.is_dir():
            raise RuntimeError('Missing or linked CraftU project content: '+str(folder))
        for path in sorted(folder.rglob('*')):
            relative = Path(pack) / path.relative_to(folder)
            # Mutable photographs belong to the project, not the installed game packs.
            if relative.is_relative_to(mutable_library):
                continue
            if content_artifacts().is_filesystem_metadata(relative):
                continue
            if path.is_symlink():
                raise RuntimeError('Linked CraftU content member: '+str(path))
            if (path.is_file()
                    and not any(part.startswith('.') or part == '__pycache__' for part in relative.parts)):
                sources[relative.as_posix()] = path
    # Stage the independent Bedrock atlas from the canonical Java artwork.
    atlas_name = 'bedrock_craftu_resources/textures/item_texture.json'
    if atlas_name not in sources:
        raise RuntimeError('Missing CraftU Bedrock atlas: '+str(root/atlas_name))
    atlas = json.loads(sources[atlas_name].read_text(encoding='utf-8'))['texture_data']
    for key, entry in atlas.items():
        if not key.startswith('craftu_') or not re.fullmatch(r'[a-z0-9_]+', key):
            raise RuntimeError('Invalid CraftU icon key: ' + key)
        item = key[len('craftu_'):]
        if entry != {'textures': 'textures/items/' + item}:
            raise RuntimeError('Invalid CraftU atlas entry: ' + key)
        origin = 'java_object_resources/assets/cinterforge/textures/item/craftu/' + item + '.png'
        if origin not in sources:
            raise RuntimeError('Missing canonical CraftU artwork: ' + origin)
        sources['bedrock_craftu_resources/textures/items/' + item + '.png'] = sources[origin]
    return sources


def combined_project_pack_sources(authored: Path, project_data: Path, builds=None):
    """Compose the same shared Java and CraftU project packs for Build and Content."""
    base = base_project_pack_sources(authored, builds)
    sources = dict(base)
    # Keep the University-specific compatibility objects and expanded item
    # registry. Character control is platform-owned, not a Story override:
    # the old overlay re-enabled villager AI and undid the shared SDK policy.
    overlay = project_pack_sources(project_data)
    # The legacy catalog still has a superset atlas and extra models. It
    # must not replace shared object artwork (notably the Arcade screen).
    atlas = 'java_object_resources/assets/minecraft/atlases/items.json'
    if atlas in overlay:
        shared_sprites = json_read(base[atlas])['sources']
        legacy_sprites = json_read(overlay[atlas])['sources']
        if any(sprite not in legacy_sprites for sprite in shared_sprites):
            raise ValueError('Legacy Java atlas omits shared object sprites')
    for name in base:
        if name.startswith('java_object_resources/') and name != atlas:
            overlay.pop(name, None)
    sources.update(overlay)
    for operation in ('init', 'spawn', 'sync'):
        name = 'java_object_datapack/data/cinterforge/function/cinter/'+operation+'.mcfunction'
        if name in base:
            sources[name] = base[name]
    return sources


def authored_runtime_sources(authored: Path, names, builds=None, *, runtime_sdk=None):
    """Compose application and project sources; only Build materializes runtime copies."""
    # data/ is the runtime resource root. Exclude mapping authoring and any
    # obsolete repo Projects directory; Build reads the canonical Lobby below.
    sources = {}
    metadata = content_artifacts().is_filesystem_metadata
    def excluded(relative):
        return (relative.parts[0] in ('mappings', 'Projects', 'bedrock_terminal_resources') or metadata(relative)
                or any(part.startswith('.') or part == '__pycache__' for part in relative.parts))
    for directory, folders, filenames in os.walk(authored):
        folder = Path(directory)
        folders[:] = sorted(name for name in folders if not excluded((folder / name).relative_to(authored)))
        for name in folders:
            if (folder / name).is_symlink():
                raise RuntimeError('Linked application resource: ' + str(folder / name))
        for filename in sorted(filenames):
            path = folder / filename
            relative = path.relative_to(authored)
            if excluded(relative):
                continue
            if path.is_symlink() or not path.is_file():
                raise RuntimeError('Unsafe application resource: ' + str(path))
            sources[relative.as_posix()] = path
    # Both producers consume one shared inventory (including native ServerSDK JS).
    from data.CinterForgeBedrockAccess import authored_essentials_sources
    sources.update(authored_essentials_sources(authored, builds, runtime_sdk=runtime_sdk))
    # The existing list is now only a minimum entrypoint contract, not an
    # exhaustive file inventory. Build generates the actual package inventory.
    for name in names:
        if name not in sources:
            raise RuntimeError('Missing application entrypoint: ' + name)
    sources.update({'world_artifacts.py': authored.parent / 'lifecycle/world_artifacts.py',
                    'minecraft_data.py': authored.parent / 'lifecycle/minecraft_data.py',
                    'application_paths.py': authored.parent / 'lifecycle/application_paths.py',
                    'story_sessions.py': authored.parent / 'lifecycle/story_sessions.py'})
    # CraftMaster owns one shared SDK. Build seals a runtime copy
    # alongside the built-in Lobby; Stage only copies the resulting closure.
    sdk = Path(runtime_sdk) if runtime_sdk is not None else (
        Path(builds or authored.parent.parent/'Builds')/'CinterForgeCraftMaster/RuntimeSDK/Stage/RuntimeSDK')
    manifest = json_read(sdk / 'Manifest.json')
    if manifest.get('schema') != 'cinterforge.runtime-sdk.v1':
        raise ValueError('Invalid shared RuntimeSDK manifest')
    for name, expected in manifest['files'].items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or '..' in relative.parts or '\\' in name or ':' in name:
            raise ValueError('Unsafe RuntimeSDK member: '+name)
        path = sdk.joinpath(*relative.parts)
        if not path.is_file() or any(p.is_symlink() for p in (path,*path.parents)) or digest(path) != expected:
            raise ValueError('Invalid RuntimeSDK release member: '+name)
        sources['Projects/RuntimeSDK/'+name] = path
    sources['Projects/RuntimeSDK/Manifest.json'] = sdk/'Manifest.json'
    from lifecycle.runtime_api import server_sdk_members, server_sdk_root
    for name, path in server_sdk_members(server_sdk_root(builds)).items():
        sources['ServerSDK/'+name] = path
    sources['CinterForgeBedrockAccess.py'] = server_sdk_root(builds)/'Bedrock/CinterForgeBedrockAccess.py'
    release = java_release_path()
    if release.exists() or release.is_symlink():
        if _read_java_pin(release) != _java_pin():
            raise RuntimeError('Minecraft Java release changed during Build; run Build again')
        sources[JAVA_RELEASE_RECEIPT] = release
    # Ship the existing management controller, not a second desktop report.
    # The same lifecycle modules also serve the standalone/deployed console.
    for path in sorted((authored.parent / 'lifecycle').glob('*.py')):
        if path.is_symlink() or not path.is_file():
            raise RuntimeError('Unsafe management controller member: ' + str(path))
        sources['lifecycle/' + path.name] = path
    # Build consumes the configured editable Lobby. Stage copies the sealed output.
    from data.craftu_construct import craftu_content_project, canonical_lobby
    lobby = canonical_lobby(authored.parent, builds)
    for group in sorted({authored_root(lobby).name, 'Source'}):
        folder = lobby / group
        if folder.is_symlink() or not folder.is_dir():
            raise RuntimeError('Missing or unsafe Lobby input: ' + str(folder))
    generated = {'Game', 'Site', 'Play', 'Story', 'Validation', 'Intermediates', 'Build', 'Index'}
    for path in sorted(lobby.rglob('*')):
        relative = path.relative_to(lobby)
        if metadata(relative) or any(part.startswith('.') or part == '__pycache__' for part in relative.parts):
            continue
        if relative.parts[0] not in ('Data','Source') or relative.parts[0] in generated:
            continue
        if relative.parts[0] == 'Source' and any(part in ('Intermediates', 'Build', 'Index') for part in relative.parts[1:]):
            continue
        if relative.parts[0] == 'Source' and relative.name in ('Metadata.iFiction', 'Release.blurb', 'manifest.plist'):
            continue
        if path.is_symlink():
            raise RuntimeError('Linked Lobby input: ' + str(path))
        if path.is_file():
            sources['Projects/' + LOBBY_PROJECT + '/' + relative.as_posix()] = path
    # The compiled runtime product is separate from the editable Lobby seed.
    # A missing/stale compiler product does not block construction or startup;
    # live Story execution must refuse it rather than run stale gameplay.
    from lifecycle.story_sessions import compiled_story_sources
    try:
        # Verify compiler output directly against this same editable Story.
        compiled = compiled_story_sources(lobby)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        print('Lobby live Story product unavailable; run Server Build and Stage: ' + str(error), file=sys.stderr)
    else:
        sources.update({'StoryProducts/' + LOBBY_PROJECT + '/' + name: path
                        for name, path in compiled.items()})
    # Always require the canonical base packs, even during the legacy CraftU
    # overlay transition. The overlay must not conceal missing Lobby inputs.
    legacy = craftu_content_project(authored.parent, builds)
    if legacy is None:
        sources.update(base_project_pack_sources(authored, builds))
    else:
        sources.update(combined_project_pack_sources(authored, authored_root(legacy), builds))
    return sources



def craftu_runtime_sources(builds: Path, authored: Path):
    """Verified construction inputs from Setup; no authoring checkout on the host."""
    from data.craftu_construct import craftu_content_project, resolve_campus
    project = craftu_content_project(authored, builds)
    assets = application_root()/'Assets'
    models = Path(os.environ.get('CINTER_CRAFTU_MODELS') or assets/'Mosaicary').resolve()
    if project is None:
        # Unrelated converter-only builds remain supported. A deployment with
        # current authoring inputs must carry the complete construction closure.
        return {}
    resolved = resolve_campus(project, models, assets)
    return _craftu_construction_sources(project, models, builds/'Applications/CinterForgeCraftMaster/Intermediates/Mosaicary/Structures',
                                       resolved=resolved, generated=builds/'Applications/CinterForgeCraftMaster/Intermediates/CraftUResolved',
                                       assets=assets)


def _craftu_construction_sources(project: Path, models: Path, structures: Path, *, resolved=None, generated=None, assets=None):
    try:
        from data.craftu_construct import (load_structure_index, variant_key, validate_project_records,
                                           light_post_asset, light_post_model, resolved_light_post, verify_structure_pack)
    except ModuleNotFoundError:
        from craftu_construct import (load_structure_index, variant_key, validate_project_records,
                                      light_post_asset, light_post_model, resolved_light_post, verify_structure_pack)
    index = load_structure_index(structures)
    pack = structures.parent/'MosaicaryStructures.zip'
    if not pack.is_file() or digest(pack) != index['pack_sha256']:
        raise RuntimeError('Missing/current Mosaicary structure pack; run Setup')
    verify_structure_pack(pack,index)
    sources = {}
    def add(group, root, relative):
        relative = Path(relative)
        if relative.is_absolute() or '..' in relative.parts:
            raise RuntimeError('Unsafe CraftU construction path: '+str(relative))
        path = root/relative
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise RuntimeError('Missing or unsafe CraftU construction input: '+str(path))
        sources['craftu_construction/'+group+'/'+relative.as_posix()] = path
    def generated_json(value):
        from data.craftu_construct import atomic_bytes
        payload=(json.dumps(value,indent=2,sort_keys=True)+'\n').encode('utf-8')
        path=generated/(hashlib.sha256(payload).hexdigest()+'.json')
        if not path.is_file() or path.read_bytes()!=payload:
            atomic_bytes(path,payload)
        return path
    world = json_read(authored_member(authored_root(project), 'world.json'))
    for name in ('layout', 'world', 'people', 'places', 'things', 'walkthrough', 'map'):
        add('Project', project, project_member(project, name + '.json'))
    add('Project', project, world['source'])
    website = authored_member(authored_root(project), 'website.json')
    if website.is_file():
        add('Project', project, project_member(project, 'website.json'))
    audio = json_read(website).get('audio','Sounds/Atlas.mp3') if website.is_file() else 'Sounds/Atlas.mp3'
    if audio:
        relative = Path(audio)
        if relative.is_absolute() or '..' in relative.parts or relative.suffix.lower() != '.mp3' or '\\' in audio or ':' in audio:
            raise ValueError('Unsafe authored world audio path')
        if (authored_root(project)/relative).is_file():
            add('Project', project, Path(authored_root(project).name)/relative)
    if resolved is None:
        campus = json_read(project/'ResolvedLayout.json')
        paths, metadata = {}, {}
        add('Project', project, 'ResolvedLayout.json')
    else:
        campus, paths, metadata = resolved
        sources['craftu_construction/Project/ResolvedLayout.json'] = generated_json(campus)
    validate_project_records(project, world, campus)
    for placement in campus['placements']:
        relative = Path('Models')/placement['source_name']/'Asset.schem'
        if resolved is not None:
            path=paths[placement['source_name']]
            meta=metadata[placement['source_name']]
            sources['craftu_construction/Mosaicary/'+relative.as_posix()]=path
            sidecar=path.parent/'Metadata.json'
            meta_path=sidecar if not placement['source_name'].startswith('_external/') and sidecar.is_file() and json_read(sidecar)==meta else generated_json(meta)
            sources['craftu_construction/Mosaicary/'+(relative.parent/'Metadata.json').as_posix()]=meta_path
        else:
            add('Mosaicary',models,relative)
            add('Mosaicary',models,relative.parent/'Metadata.json')
            path=models/relative; meta=json_read(models/relative.parent/'Metadata.json')
        key = variant_key(relative.relative_to('Models').as_posix(),tuple(placement['scale_xyz']))
        entry = index['variants'].get(key)
        if (digest(path) != placement['source_sha256'] or
                meta['id'] != placement['source_id'] or
                not entry or entry['source_sha256'] != placement['source_sha256']):
            raise RuntimeError('Stale CraftU structure variant: '+key+'; run Setup')
    info=resolved_light_post(campus,index) if campus.get("schema")!="cinterforge.world.layout.v2" else None
    if 'resolved_light_post' in campus:
        relative='LightPost.schem'
        if resolved is not None:
            path=light_post_asset(assets if assets is not None else models.parent,campus['construction'])
            sources['craftu_construction/Mosaicary/'+relative]=path
        else:
            add('Mosaicary',models,relative)
            path=models/relative
        actual,_,_=light_post_model(path,info['spacing'])
        if {**actual,'path':info['path']}!=info:
            raise RuntimeError('Stale CraftU light post schematic; run Setup')
    add('Mosaicary',structures.parent,'Structures/Index.json')
    add('Mosaicary',structures.parent,'MosaicaryStructures.zip')
    return sources


def verify_craftu_deployment_sources(data: Path, declared: dict):
    """Explicit content installation verifies a closed, self-contained campus."""
    root = data/'craftu_construction'
    try:
        if not root.is_dir() or root.is_symlink():
            raise RuntimeError('Missing craftu_construction directory')
        sources = _craftu_construction_sources(root/'Project', root/'Mosaicary', root/'Mosaicary/Structures')
        expected = {'data/'+name: digest(path) for name, path in sources.items()}
        observed = {name: value for name,value in declared.items() if name.startswith('data/craftu_construction/')}
        if expected != observed:
            raise RuntimeError('Construction manifest mismatch: missing='+repr(sorted(set(expected)-set(observed)))+
                               '; extra='+repr(sorted(set(observed)-set(expected)))+
                               '; changed='+repr(sorted(n for n in expected.keys() & observed.keys() if expected[n]!=observed[n])))
        return expected
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        raise RuntimeError('Incomplete CraftU content payload at '+str(root)+': '+str(exc)+
                           '; run ./Cinter publish sdk on the authoring machine') from exc


CONTENT_SCHEMA = 'cinterforge.craftmaster.content.v1'


def content_members(data: Path):
    """All four project packs, including derived Bedrock icons; no application code."""
    sources = project_pack_sources(data)
    for pack in ('java_object_datapack','java_object_resources'):
        if pack+'/pack.mcmeta' not in sources:
            raise RuntimeError('Missing pack metadata: '+pack)
    if 'craftu/item-artwork.json' not in sources:
        raise RuntimeError('Missing CraftU item catalog')
    return {'data/'+name:path for name,path in sources.items()}


def verify_content(directory: Path, engine: Path):
    """Validate content during explicit build or installation, never at launch."""
    if directory.is_symlink() or (directory/'Content.json').is_symlink():
        raise RuntimeError('Linked content manifest')
    manifest = json_read(directory/'Content.json')
    if manifest.get('schema') != CONTENT_SCHEMA:
        raise RuntimeError('Invalid content manifest schema')
    data = directory/'data'
    files = manifest['files']
    if not isinstance(files, dict):
        raise RuntimeError('Invalid content manifest')
    artifacts = content_artifacts()
    # Old manifests may include Finder metadata. It is not content, even if
    # Finder creates, modifies or removes it after the revision is activated.
    for name in files:
        artifacts.safe_member(name)
    files = {name: checksum for name, checksum in files.items()
             if not artifacts.is_filesystem_metadata(name)}
    actual = {}
    for path in directory.rglob('*'):
        relative = path.relative_to(directory)
        if artifacts.is_filesystem_metadata(relative):
            continue
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise RuntimeError('Unsafe or linked content member: ' + str(path))
        if path.is_file() and relative.as_posix() != 'Content.json':
            actual[relative.as_posix()] = digest(path)
    if files != actual:
        missing = sorted(files.keys() - actual.keys())
        extra = sorted(actual.keys() - files.keys())
        modified = sorted(name for name in files.keys() & actual.keys()
                          if files[name] != actual[name])
        raise RuntimeError('Content inventory or checksum mismatch: missing=' + repr(missing)
                           + '; extra=' + repr(extra) + '; modified=' + repr(modified))
    closure = verify_craftu_deployment_sources(data, files)
    expected = set(closure) | set(content_members(data))
    sdk = data/'Projects/RuntimeSDK'
    if sdk.exists():
        from lifecycle import runtime_sdk
        members = runtime_sdk.release_members(directory, root=sdk)
        expected.update('data/Projects/RuntimeSDK/'+name for name in members)
    if expected != set(files): raise RuntimeError('Unexpected content file inventory')
    for name in ('help','give','construct','construct_testgrounds','cancel'):
        path = data/'java_object_datapack/data/cinter/function'/ (name+'.mcfunction')
        if not path.is_file() or not path.stat().st_size: raise RuntimeError('Missing public function: '+name)
    return data


def content_root(builds: Path):
    return builds/'Applications/CinterForgeCraftMaster/Content'


def active_content(builds: Path, fallback: Path):
    root = content_root(builds)
    pointer = root/'Active.json'
    if pointer.is_symlink(): raise RuntimeError('Linked active content pointer')
    if not pointer.exists(): return fallback
    revision = json_read(pointer)['sha256']
    if not isinstance(revision,str) or not re.fullmatch(r'[a-f0-9]{64}',revision):
        raise RuntimeError('Invalid active CraftU content revision')
    directory = root/revision
    if directory.is_symlink() or directory.resolve() != directory:
        raise RuntimeError('Unsafe content revision path')
    # Selection is path resolution, not an integrity check. Content may be
    # edited by its owner after installation; Setup/Publish validate packages.
    return directory/'data'


def cleanup_build_resource_scratch(scratch: Path) -> None:
    """Finder or the VM's shared filesystem can race obsolete-tree cleanup."""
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
            # The retired tree is not part of the installed closure. Never
            # mask the original error or invalidate an otherwise good Build.
            print(f'WARNING: CraftMaster resource scratch cleanup deferred: {scratch}: {exc}',
                  file=sys.stderr, flush=True)
            return


def stage_build_resources(builds: Path, authored: Path, destination: Path, names, *, runtime_sdk=None):
    """Assemble a Build-owned closure. Stage only copies this exact closure."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise RuntimeError('Unsafe CraftMaster resource destination: ' + str(destination))
    refs = reference_root(builds)
    scratch = Path(tempfile.mkdtemp(prefix='Resources-', dir=destination.parent))
    previous = scratch / 'Previous'
    preserve_previous = False
    try:
        pending = scratch / 'data'
        pending.mkdir()
        sources = {**(authored_runtime_sources(authored, names, builds, runtime_sdk=runtime_sdk)
                       if runtime_sdk is not None else authored_runtime_sources(authored, names, builds)),
                   **craftu_runtime_sources(builds, authored),
                   **{name: refs / name for name in REFERENCE_NAMES},
                   'ResourcesNew.json': reviewed_overlay(builds, authored)}
        hashes = {}
        for name, source in sources.items():
            output = pending / name
            output.parent.mkdir(parents=True, exist_ok=True)
            hasher = hashlib.sha256()
            with source.open('rb') as src, output.open('wb') as dst:
                for block in iter(lambda: src.read(1024 * 1024), b''):
                    dst.write(block)
                    hasher.update(block)
            hashes[name] = hasher.hexdigest()
        if destination.exists():
            os.replace(destination, previous)
        try:
            os.replace(pending, destination)
        except BaseException:
            if previous.exists():
                try:
                    os.replace(previous, destination)
                except BaseException as rollback:
                    preserve_previous = True
                    raise RuntimeError(f'CraftMaster resource rollback failed: {destination}; '
                                       f'previous resources retained at {previous}: {rollback}') from rollback
            raise
        return hashes
    finally:
        if not preserve_previous:
            cleanup_build_resource_scratch(scratch)


# Content distribution is runtime-owned: it does not import the authoring driver.
CONTENT_CATALOG_SCHEMA = 'cinterforge.craftmaster.content-catalog.v1'
CONTENT_LIMIT = 256*1024**2


def content_artifacts():
    try:
        from lifecycle import world_artifacts
    except ModuleNotFoundError:
        import world_artifacts
    return world_artifacts


def content_catalog(record):
    if (not isinstance(record, dict) or set(record) != {'schema','sha256','bytes'} or
            record['schema'] != CONTENT_CATALOG_SCHEMA or not isinstance(record['sha256'],str) or
            not re.fullmatch(r'[a-f0-9]{64}',record['sha256']) or
            type(record['bytes']) is not int or not 0 < record['bytes'] <= CONTENT_LIMIT):
        raise RuntimeError('Invalid content distribution catalog')
    return record


def content_receipt(archive):
    return content_catalog({'schema':CONTENT_CATALOG_SCHEMA,'sha256':digest(archive),'bytes':archive.stat().st_size})


def store_content_distribution(directory, archive, revision):
    record=content_receipt(archive)
    if record['sha256']!=revision: raise RuntimeError('Content archive checksum mismatch')
    directory.mkdir(parents=True,exist_ok=True)
    if directory.resolve()!=directory: raise RuntimeError('Unsafe content distribution directory')
    destination=directory/(revision+'.zip')
    if destination.is_symlink(): raise RuntimeError('Linked content archive')
    if not destination.exists():
        with tempfile.TemporaryDirectory(prefix='Publish-',dir=directory) as temp:
            pending=Path(temp)/'Content.zip'; shutil.copyfile(archive,pending)
            if content_receipt(pending)!=record: raise RuntimeError('Content changed during publication')
            os.replace(pending,destination)
    elif content_receipt(destination)!=record: raise RuntimeError('Stored content checksum mismatch')
    json_write(directory/'catalog.json',record)
    return record


def install_content(builds, engine, archive, revision, report=print, *, require_sdk=False):
    """Verify a portable content package, then atomically select it. No world edits."""
    if not isinstance(revision,str) or not re.fullmatch(r'[a-f0-9]{64}',revision): raise ValueError('Invalid content revision')
    root=content_root(builds)
    root.mkdir(parents=True,exist_ok=True)
    if root.resolve()!=root: raise RuntimeError('Unsafe content root')
    if content_receipt(archive)['sha256']!=revision: raise RuntimeError('Content archive checksum mismatch')
    with tempfile.TemporaryDirectory(prefix='Content-',dir=root) as temp:
        pending=Path(temp)/'Revision'; pending.mkdir()
        content_artifacts().extract_regular_zip(archive, pending, report, limit=CONTENT_LIMIT, ignore_metadata=True)
        verify_content(pending,engine)
        if require_sdk and not (pending/'data/Projects/RuntimeSDK/Manifest.json').is_file():
            raise RuntimeError('Published SDK archive is missing RuntimeSDK; publish sdk first')
        if digest(archive)!=revision: raise RuntimeError('Content archive changed during verification')
        destination=root/revision
        if destination.is_symlink(): raise RuntimeError('Linked content revision')
        if not destination.exists():
            try: os.replace(pending,destination)
            except OSError:
                if not destination.is_dir(): raise
        verify_content(destination,engine)
        sdk = destination/'data/Projects/RuntimeSDK'
        if sdk.is_dir():
            from lifecycle import runtime_sdk
            runtime_sdk.stage(builds, source=sdk)
        if (root/'Active.json').is_symlink(): raise RuntimeError('Linked content pointer')
        json_write(root/'Active.json',{'sha256':revision})
    report('CraftU content activated: '+revision+'; use cinter:construct_craftu or cinter:reload_content in the Java console')
    return destination/'data'


def content_prefix(channel):
    if channel not in ('internal','beta','release'): raise ValueError('SDK channel must be internal, beta or release')
    return 'CinterForgeCraftMaster/Content'+('/beta' if channel=='beta' else '')



# The editable project tree is a separate distribution from generated runtime
# content. Publish individual objects so browser pages retain relative URLs.
PROJECTS_SCHEMA = 'cinterforge.interactivefiction.projects.v1'


def projects_prefix(channel):
    if channel not in ('internal', 'beta', 'release'):
        raise ValueError('Projects channel must be internal, beta or release')
    return 'InteractiveFiction' + ('/beta' if channel == 'beta' else '')


def is_story_site_scratch(name):
    """Exclude disposable Site generation in either supported Story layout."""
    parts = PurePosixPath(name).parts
    return (parts[1:3] == ('Intermediates', 'SiteBuild') or
            parts[1:4] == ('Source', 'Intermediates', 'SiteBuild'))


def project_files(root, *, allow_empty=False):
    artifacts = content_artifacts()
    if not root.is_dir() or root.is_symlink():
        raise RuntimeError('Missing InteractiveFiction Projects directory: ' + str(root))
    files = {}

    def ignored(relative):
        return (artifacts.is_filesystem_metadata(relative) or
                is_story_site_scratch(relative))

    def fail(error):
        raise error

    # Prune disposable trees before descending: the Site producer may be
    # replacing or removing files in them while a publication is running.
    for parent, directories, leaves in os.walk(root, followlinks=False, onerror=fail):
        base = Path(parent)
        directories[:] = [name for name in directories
                          if not ignored((base / name).relative_to(root))]
        for name in sorted(directories + leaves):
            path = base / name
            relative = path.relative_to(root)
            if ignored(relative):
                continue
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise RuntimeError('Unsafe project member: ' + str(path))
            if path.is_file():
                files[relative.as_posix()] = path
    files = dict(sorted(files.items()))
    artifacts.check_portable_paths(files)
    if not files and not allow_empty:
        raise RuntimeError('No project files to publish: ' + str(root))
    return files


def project_manifest(files):
    return {'schema': PROJECTS_SCHEMA, 'files': {
        name: {'sha256': digest(path), 'bytes': path.stat().st_size}
        for name, path in files.items()}}


def validate_project_manifest(manifest):
    artifacts = content_artifacts()
    if not isinstance(manifest, dict) or manifest.get('schema') != PROJECTS_SCHEMA:
        raise RuntimeError('Invalid InteractiveFiction Projects manifest')
    files = manifest.get('files')
    if not isinstance(files, dict):
        raise RuntimeError('Missing InteractiveFiction Projects inventory')
    files = {name: entry for name, entry in files.items()
             if not artifacts.is_filesystem_metadata(name) and not is_story_site_scratch(name)}
    artifacts.check_portable_paths(files)
    for name, entry in files.items():
        if (not isinstance(entry, dict) or set(entry) != {'sha256', 'bytes'}
                or not isinstance(entry['sha256'], str)
                or not re.fullmatch(r'[a-f0-9]{64}', entry['sha256'])
                or type(entry['bytes']) is not int or entry['bytes'] < 0):
            raise RuntimeError('Invalid project file receipt: ' + name)
    return files


def project_scope(names, selection):
    """Resolve one project folder, never a substring or arbitrary path."""
    if selection is None:
        return None
    folders = {name.split('/', 1)[0] for name in names}
    matches = [name for name in folders if selection.casefold() in
               (name.casefold(), name.removeprefix('STORY-').casefold())]
    if len(matches) != 1:
        raise ValueError('Story not uniquely found: ' + repr(selection))
    return matches[0] + '/'


def project_sync_receipt(builds, channel):
    projects_prefix(channel)  # validate channel before forming the filename
    return builds / 'Applications/CinterForgeCraftMaster' / 'Sync' / ('Stories-' + channel + '.json')


def project_sync_baseline(builds, channel):
    path = project_sync_receipt(builds, channel)
    return validate_project_manifest(json_read(path)) if path.is_file() else {}


def save_project_sync(builds, channel, files):
    json_write(project_sync_receipt(builds, channel), {'schema': PROJECTS_SCHEMA, 'files': files})


def compare_sync_files(local, remote, previous):
    """Three-way dirty-state comparison; absence is a meaningful revision.

    Counts are files, including deletes. Without a common baseline, different
    existing files are conflicts, not an inferred direction based on clocks.
    """
    result = {key: [] for key in ('upload', 'download', 'conflict', 'current')}
    for name in sorted(local.keys() | remote.keys() | previous.keys()):
        l, r, b = local.get(name), remote.get(name), previous.get(name)
        if l == r:
            state = 'current'
        elif l == b:
            state = 'download'
        elif r == b:
            state = 'upload'
        else:
            state = 'conflict'
        result[state].append(name)
    return {**result, 'counts': {key: len(value) for key, value in result.items()}}


def story_sync_status(builds, channel, open_url, origin, *, selection=None):
    with open_url(origin.rstrip('/') + '/' + projects_prefix(channel) + '/Projects.json') as response:
        remote = validate_project_manifest(json.load(response))
    root = projects_root()
    local = project_manifest(project_files(root, allow_empty=True))['files'] if root.exists() else {}
    previous = project_sync_baseline(builds, channel)
    scope = project_scope(local.keys() | remote.keys() | previous.keys(), selection)
    if scope:
        local, remote, previous = ({k: v for k, v in d.items() if k.startswith(scope)}
                                   for d in (local, remote, previous))
    return compare_sync_files(local, remote, previous)


def restore_projects(builds, channel, open_url, origin, report=print, *, selection=None, protect_edits=False):
    """Restore published files, preserving unrelated local-only project files.

    Explicit Setup may replace a changed published file. It never deletes a
    local-only project or touches the live Minecraft save.
    """
    from urllib.parse import quote
    base = origin.rstrip('/') + '/' + projects_prefix(channel)
    with open_url(base + '/Projects.json') as response:
        files = validate_project_manifest(json.load(response))
    root = projects_root()
    root.mkdir(parents=True, exist_ok=True)
    if root.resolve() != root.absolute():
        raise RuntimeError('Linked Projects directory')
    previous = project_sync_baseline(builds, channel)
    receipt = dict(previous)
    local_files = project_files(root, allow_empty=True)
    scope = project_scope(files.keys() | previous.keys() | local_files.keys(), selection)
    if scope:
        files = {k: v for k, v in files.items() if k.startswith(scope)}
    from data.portfolio import LIBRARY_PATH, gallery
    # A published project is a snapshot. Never replace a populated local user
    # library with an older snapshot; a new or empty project can be restored.
    library_parts = Path(LIBRARY_PATH).parts
    preserve_libraries = set()
    for project in root.iterdir():
        if content_artifacts().is_filesystem_metadata(project.name) or not project.is_dir() or project.is_symlink():
            continue
        manifest = gallery(project)
        if manifest.get('photos') or manifest.get('users'):
            preserve_libraries.add(project.name)
    downloaded = 0
    conflicts = []
    def preserved(relative):
        return relative.parts[0] in preserve_libraries and relative.parts[1:1+len(library_parts)] == library_parts
    for index, (name, entry) in enumerate(sorted(files.items()), 1):
        relative = content_artifacts().safe_member(name)
        if preserved(relative):
            continue
        target = root.joinpath(*relative.parts)
        if target.resolve() != target.absolute():
            raise RuntimeError('Linked project file: ' + name)
        if (target.is_file() and target.stat().st_size == entry['bytes']
                and digest(target) == entry['sha256']):
            receipt[name] = entry
            continue
        if protect_edits:
            local = {'sha256': digest(target), 'bytes': target.stat().st_size} if target.is_file() else None
            if local != previous.get(name) and local != entry:
                if entry != previous.get(name):
                    conflicts.append(name)
                    report('Preserving conflicting local Story file: ' + name)
                else:
                    report('Pending local Story change, preserved: ' + name)
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        report(f'Restoring Projects {index}/{len(files)}: {name}')
        pending = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix='Project-', delete=False) as output:
                pending = Path(output.name)
                with open_url(base + '/Projects/' + quote(name, safe='/')) as response:
                    received = 0
                    checksum = hashlib.sha256()
                    for chunk in iter(lambda: response.read(1024 * 1024), b''):
                        received += len(chunk)
                        if received > entry['bytes']:
                            raise RuntimeError('Project file exceeds published size: ' + name)
                        checksum.update(chunk)
                        output.write(chunk)
                if received != entry['bytes'] or checksum.hexdigest() != entry['sha256']:
                    raise RuntimeError('Project file checksum mismatch: ' + name)
            os.replace(pending, target)
            downloaded += 1
            receipt[name] = entry
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
    # Remove only files previously synchronized with this channel, and only
    # when the local bytes are still that revision. Unknown files are not ours.
    removed = 0
    for name, old in sorted(previous.items()):
        if (scope and not name.startswith(scope)) or name in files:
            continue
        relative = content_artifacts().safe_member(name)
        if preserved(relative):
            continue
        target = root.joinpath(*relative.parts)
        if target.resolve() != target.absolute():
            raise RuntimeError('Linked project file: ' + name)
        if target.exists():
            if not target.is_file() or target.stat().st_size != old['bytes'] or digest(target) != old['sha256']:
                conflicts.append(name)
                report('Preserving locally modified deleted Story file: ' + name)
                continue
            target.unlink(); removed += 1
            report('Removed unpublished Story file: ' + name)
        receipt.pop(name, None)
    save_project_sync(builds, channel, receipt)
    for name in sorted(preserve_libraries):
        report(f'Preserved local user photo library: {name}')
    report(f'InteractiveFiction Projects restored: {downloaded}/{len(files)} files downloaded, {removed} removed')
    if conflicts:
        raise RuntimeError('Story synchronization conflicts; local files preserved: ' + ', '.join(conflicts))
    return root

def download_content_catalog(open_url, base):
    with open_url(base+'/catalog.json') as response:
        raw=response.read(8193)
    if len(raw)>8192: raise RuntimeError('Oversized content catalog')
    return content_catalog(json.loads(raw))


def download_content_archive(open_url, base, record, archive, report):
    record=content_catalog(record)
    total=0; last=0; h=hashlib.sha256()
    report(f'Downloading content: {record["bytes"]:,} bytes')
    with open_url(base+'/'+record['sha256']+'.zip') as response, archive.open('xb') as output:
        for chunk in iter(lambda:response.read(1024*1024),b''):
            total+=len(chunk)
            if total>record['bytes']: raise RuntimeError('Oversized content download')
            output.write(chunk); h.update(chunk)
            if time.monotonic()-last>=5:
                report(f'Downloading content: {total:,}/{record["bytes"]:,} bytes'); last=time.monotonic()
    if total!=record['bytes'] or h.hexdigest()!=record['sha256']:
        raise RuntimeError('Content download checksum mismatch')
    report(f'Download verified: {total:,} bytes')


def setup_content(builds, engine, target, *, local_directory=None, interserver_url=None, report=print, private_reader=None, sdk=False):
    """Consumer path for local distributions, public CDN, or authenticated InterServer."""
    if target=='local':
        directory=local_directory or builds/'Applications/CinterForgeCraftMaster/RuntimeSDK/Distribution'
        if any(p.is_symlink() for p in (directory, directory/'catalog.json', directory/'Content.zip')):
            raise RuntimeError('Linked local content distribution')
        record=content_catalog(json_read(directory/'catalog.json'))
        archive=directory/'Content.zip'
        if archive.is_symlink() or content_receipt(archive)!=record: raise RuntimeError('Local distribution checksum mismatch')
        return install_content(builds,engine,archive,record['sha256'],report, **({'require_sdk': True} if sdk else {}))
    logout=None
    if target in ('internal','beta','release'):
        artifacts=content_artifacts()
        base=artifacts.PUBLIC_WORLD_ORIGIN+content_prefix(target)
        if target=='internal':
            if private_reader is None: raise RuntimeError('Internal content requires authenticated R2 access')
            open_url=private_reader
        else:
            def open_url(url): return urllib.request.urlopen(artifacts.public_request(url),timeout=90)
    else:
        import getpass
        import warnings
        from urllib.parse import urlsplit, urlencode
        # Do not forward credentials or session cookies through redirects.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs): return None
        origin=(interserver_url or '').rstrip('/')
        parsed=urlsplit(origin)
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise RuntimeError('Configure an InterServer HTTPS origin (CINTER_CRAFTMASTER_INTERSERVER_URL)')
        opener=urllib.request.build_opener(NoRedirect())
        from urllib.error import HTTPError
        from http.cookies import SimpleCookie
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            try: password=getpass.getpass('InterServer administrator password: ')
            except getpass.GetPassWarning as exc: raise RuntimeError('An interactive, non-echoing terminal is required for InterServer login') from exc
        request=urllib.request.Request(origin+'/admin/login',data=urlencode({'password':password}).encode(),headers={'Origin':origin})
        del password
        try:
            with opener.open(request,timeout=30): raise RuntimeError('Unexpected InterServer login response')
        except HTTPError as response:
            with response:
                if response.code!=303: raise RuntimeError('InterServer login failed: HTTP '+str(response.code)) from None
                cookies=SimpleCookie(); cookies.load(response.headers.get('Set-Cookie',''))
        token=cookies['craftmaster_admin'].value if 'craftmaster_admin' in cookies else ''
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token): raise RuntimeError('Invalid InterServer session')
        base=origin+'/api/craftmaster/content'
        def open_url(url): return opener.open(urllib.request.Request(url,headers={'Cookie':'craftmaster_admin='+token}),timeout=90)
        def logout():
            request=urllib.request.Request(origin+'/admin/logout',data=b'',headers={'Origin':origin,'Cookie':'craftmaster_admin='+token})
            try:
                with opener.open(request,timeout=15): pass
            except HTTPError as response:
                with response:
                    if response.code!=303: raise RuntimeError('InterServer logout failed: HTTP '+str(response.code)) from None
    try:
        root=content_root(builds); root.mkdir(parents=True,exist_ok=True)
        if root.resolve()!=root: raise RuntimeError('Unsafe content root')
        with tempfile.TemporaryDirectory(prefix='Download-',dir=root) as temp:
            archive=Path(temp)/'Content.zip'
            record=download_content_catalog(open_url,base)
            download_content_archive(open_url,base,record,archive,report)
            installed = install_content(builds,engine,archive,record['sha256'],report, **({'require_sdk': True} if sdk else {}))
            if not sdk and target in ('internal', 'beta', 'release'):
                restore_projects(builds, target, open_url, artifacts.PUBLIC_WORLD_ORIGIN, report, protect_edits=True)
            return installed
    finally:
        if logout is not None:
            try: logout()
            except (OSError,RuntimeError): report('InterServer session logout could not be confirmed; session expires automatically')


def installed_content_setup(engine, state, target, local_directory=None, interserver_url=None, *, sdk=False):
    """Validate the packaged runtime before any content installation."""
    manifest_path=engine.parent/'manifest.json'
    if manifest_path.is_symlink(): raise RuntimeError('Linked CraftMaster Stage manifest')
    manifest=json_read(manifest_path)
    if manifest.get('schema')!='cinterforge.craftmaster.stage.v1': raise RuntimeError('Invalid CraftMaster Stage')
    for name in ('minecraft_data.py','world_artifacts.py','craftu_construct.py','java_server.py'):
        path=engine/name
        if path.is_symlink() or digest(path)!=manifest['files'].get('data/'+name):
            raise RuntimeError('CraftMaster runtime checksum mismatch: '+name)
    return setup_content(state,engine,target,local_directory=local_directory,interserver_url=interserver_url,sdk=sdk)


def installed_story_attach(engine: Path, project: Path, world: Path):
    """Packaged CLI for the same stopped-world `story attach` operation.

    An explicit editable project selected by Terminal is the authoring input;
    the standalone developer command retains its bundled Lobby default.
    """
    manifest_path = engine.parent / 'manifest.json'
    if manifest_path.is_symlink():
        raise RuntimeError('Linked CraftMaster Stage manifest')
    manifest = json_read(manifest_path)
    if manifest.get('schema') != 'cinterforge.craftmaster.stage.v1':
        raise RuntimeError('Invalid CraftMaster Stage')
    for name in ('minecraft_data.py', 'story_sessions.py', 'world_artifacts.py',
                 'world_authoring.py', 'world_commands.py', 'craftu_construct.py'):
        path = engine / name
        if path.is_symlink() or not path.is_file() or digest(path) != manifest['files'].get('data/' + name):
            raise RuntimeError('CraftMaster attach runtime checksum mismatch: ' + name)
    try:
        from data.craftu_construct import story_project
    except ModuleNotFoundError:
        from craftu_construct import story_project
    project = Path(project).absolute()
    selected = story_project(project.name, engine.parent, engine, project.parent)
    if selected != project:
        raise ValueError('Selected Story differs from attachment source')
    return attach_story_item_packs(selected, world)


if __name__ == '__main__':
    # Installed application commands delegate to the same owner implementation.
    try:
        engine = Path(__file__).resolve().parent
        if len(sys.argv) == 6 and sys.argv[1] in ('setup-content', 'setup-sdk'):
            installed_content_setup(engine, Path(sys.argv[2]).resolve(), sys.argv[3],
                                    Path(sys.argv[4]) if sys.argv[4] else None, sys.argv[5] or None,
                                    sdk=sys.argv[1]=='setup-sdk')
        elif len(sys.argv) == 5 and sys.argv[1:3] == ['story', 'attach']:
            target = installed_story_attach(engine, Path(sys.argv[3]), Path(sys.argv[4]))
            print('World Story resources: ' + str(target), flush=True)
        else:
            raise ValueError('Expected setup-sdk or story attach <project> <Java-save>')
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        raise SystemExit('CraftMaster command failed: ' + str(exc)) from None
