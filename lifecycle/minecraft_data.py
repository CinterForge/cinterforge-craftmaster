"""Minecraft reference-data acquisition, owned by CraftMaster.

Extracted from Plugins/RAG/craftmaster/build_minecraft_rag.py's Mojang
acquisition and net.minecraft.data.Main path. No RAG indexing is required.
Setup obtains pinned upstream inputs; Build validates and inventories them
without network access. On native hosts reference data lives under Java
saves/CinterForge/ReferenceData. Offline compiler guests receive only that
reference directory, independently of their native Java world discovery.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

JAVA_VERSION = '26.2'
# Pins from the supplied official Mojang version metadata and server JAR.
VERSION_URL = 'https://piston-meta.mojang.com/v1/packages/09165f570b16394790c4e37c93b0918729615d17/26.2.json'
VERSION_SHA1 = '09165f570b16394790c4e37c93b0918729615d17'
SERVER_SHA1 = '823e2250d24b3ddac457a60c92a6a941943fcd6a'
# Adopt the two unabridged reports from the supplied official datagen cache.
# Both existing Downloads/craftmaster and Downloads/minecraft copies matched.
REPORT_PINS = {
    'blocks.json': 'dec22eb9547b0bbea396cbf35569f7ec81b7be662775ce03dc2236227473af7b',
    'registries.json': '9f34d4deb0b494627f6a1a1590e7fb21c11a3949d84bacb59a304e6315287b24',
}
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


def java_root(builds: Path) -> Path:
    return data_root() / 'Java' / JAVA_VERSION


def reference_root(builds: Path) -> Path:
    return data_root() / 'Bedrock' / 'Recovered26.1'


def adopt_java_cache(builds: Path, log) -> None:
    """Read the old Downloads cache, without creating or modifying it."""
    dest = java_root(builds)
    for old in (builds / 'Intermediates/Downloads/craftmaster/java' / JAVA_VERSION,
                builds / 'Intermediates/Downloads/minecraft/java' / JAVA_VERSION):
        names = ['version.json', f'minecraft_server_{JAVA_VERSION}.jar',
                 'datagen/reports/blocks.json', 'datagen/reports/registries.json']
        if not all((old / name).is_file() for name in names):
            continue
        if digest(old / names[1], 'sha1') != SERVER_SHA1 or _report_hashes(old) != REPORT_PINS:
            continue
        for name in names:
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old / name, target)
        log('Adopted verified Java reference cache into ' + str(dest))
        return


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
    return {name: digest(root / 'datagen/reports' / name) for name in REPORT_PINS}


def verify_java(builds: Path) -> dict:
    root = java_root(builds)
    try:
        metadata = json_read(root / 'version.json')
        server = root / f'minecraft_server_{JAVA_VERSION}.jar'
        if metadata['id'] != JAVA_VERSION or metadata['downloads']['server']['sha1'] != SERVER_SHA1:
            raise RuntimeError('Wrong Java version or server pin')
        # The existing metadata may be refreshed by Mojang; the server identity
        # and pinned report hashes must still match the exact supplied version.
        if digest(server, 'sha1') != SERVER_SHA1:
            raise RuntimeError('Java server JAR checksum mismatch')
        hashes = _report_hashes(root)
        if hashes != REPORT_PINS:
            raise RuntimeError('Java datagen reports differ from the pinned 26.2 reports')
        blocks, registries = read_reports(root)
        return {'version': JAVA_VERSION, 'server_sha1': SERVER_SHA1, 'reports': hashes,
                'blocks': len(blocks), 'states': sum(len(b['states']) for b in blocks.values()),
                'entities': len(registries['minecraft:entity_type']['entries']),
                'block_entities': len(registries['minecraft:block_entity_type']['entries'])}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError('Minecraft data missing or invalid; run ./Cinter setup data: ' + str(exc)) from exc


def _download(url: str, path: Path, log, *, sha1=None, validator=None, force=False):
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
            request = urllib.request.Request(url, headers={'User-Agent': 'CinterForgeCraftMaster/0.2'})
            with urllib.request.urlopen(request, timeout=120) as response:
                total = 0
                next_report = time.monotonic() + 10
                for chunk in iter(lambda: response.read(1024 * 1024), b''):
                    stream.write(chunk)
                    total += len(chunk)
                    if time.monotonic() >= next_report:
                        log(f"Downloading {path.name}: {total // (1024 * 1024)} MiB")
                        next_report = time.monotonic() + 10
            stream.close()
            if not valid(pending):
                raise RuntimeError('Download integrity failure: ' + url)
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


# Official Eclipse Temurin release archive SHA-256 values (macOS only).
# https://github.com/adoptium/temurin25-binaries/releases/tag/jdk-25.0.5.1%2B2
MAC_JDK_VERSION = '25.0.5.1+2'
MAC_JDK_PINS = {
    'arm64': ('aarch64', '248353ea41be39d5d2c1c67c7ce0ae4d1668966aacd0c5308464bc1be42f677b'),
    'x86_64': ('x64', 'b4b96fb7b9babd1b4faab1238e1835d0d7dd77b0690d220643c749a9ac00db36'),
}


def java_command(explicit=None) -> str:
    java_home = os.environ.get('JAVA_HOME')
    java = explicit or os.environ.get('CINTER_CRAFTMASTER_JAVA')
    if not java:
        java = (str(Path(java_home) / 'bin' / ('java.exe' if os.name == 'nt' else 'java'))
                if java_home else shutil.which('java') or '')
    if not java:
        raise RuntimeError('Java 25 JDK required; run ./Cinter setup mac or select JAVA_HOME')
    output = subprocess.check_output([str(java), '-version'], stderr=subprocess.STDOUT, text=True, timeout=20)
    match = re.search(r'version\s+"(\d+)', output)
    if not match or int(match.group(1)) < 25:
        raise RuntimeError('Minecraft Java 26.2 requires Java 25+')
    return str(java)


def mac_jdk_paths(builds: Path):
    if platform.system() != 'Darwin' or platform.machine() not in MAC_JDK_PINS:
        raise RuntimeError('Standalone Java server provisioning requires a native macOS host')
    architecture, pin = MAC_JDK_PINS[platform.machine()]
    filename = f'OpenJDK25U-jdk_{architecture}_mac_hotspot_25.0.5.1_2.tar.gz'
    root = builds / 'Toolchains/Java/mac' / architecture / MAC_JDK_VERSION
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
    try:
        result = verify_java(builds)
        log(f"Java {JAVA_VERSION} data cache verified: {result['blocks']} blocks, {result['states']} states")
        return result
    except RuntimeError:
        if offline:
            raise
    adopt_java_cache(builds, log)
    try:
        return verify_java(builds)
    except RuntimeError:
        pass
    root = java_root(builds)
    metadata_path = root / 'version.json'
    _download(VERSION_URL, metadata_path, log, sha1=VERSION_SHA1)
    metadata = json_read(metadata_path)
    info = metadata['downloads']['server']
    if metadata['id'] != JAVA_VERSION or info['sha1'] != SERVER_SHA1:
        raise RuntimeError('Mojang metadata does not match the pinned server')
    server = root / f'minecraft_server_{JAVA_VERSION}.jar'
    _download(info['url'], server, log, sha1=SERVER_SHA1)
    # Reuse the original RAG generator invocation, but require the full reports.
    # A partial --reports or jar-extraction fallback is not an accepted cache.
    java = java_command()
    with tempfile.TemporaryDirectory(prefix='datagen-', dir=root) as temp:
        working = Path(temp)
        generated = working / 'datagen'
        run([java, '-DbundlerMainClass=net.minecraft.data.Main', '-jar', str(server),
             '--all', '--output', str(generated)], cwd=working, stage='Minecraft Java datagen')
        if _report_hashes(working) != REPORT_PINS:
            raise RuntimeError('Regenerated Java reports do not match the pinned datagen output; inspect before changing pins')
        read_reports(working)
        destination = root / 'datagen'
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(generated, destination)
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


def build_data(builds: Path, authored_data: Path, log) -> dict:
    """Build offline inventories and copy only actual runtime data, not raw JARs."""
    java = verify_java(builds)
    references = setup_references(builds, log, offline=True)
    blocks, registries = read_reports(java_root(builds))
    base = json_read(authored_data / 'Resources.json')
    existing = {b['minecraft_id'] for b in base['blocks'] if b.get('minecraft_id')}
    host_build = os.environ.get('CINTER_CRAFTMASTER_DATA_OFFLINE') != '1'
    overlay = compiled_overlay(authored_data, log, write=host_build)
    explicit = {b['minecraft_id'] for b in json_read(overlay)['blocks']}
    report = {'java': java, 'bedrock_references': references,
              'java_ids_missing_from_base': sorted(set(blocks) - existing),
              'java_ids_without_explicit_overlay': sorted(set(blocks) - explicit),
              'explicit_overlay_ids': len(explicit & set(blocks)),
              'note': 'Identity inventory only; does not establish state or entity conversion parity.'}
    if host_build:
        json_write(data_root() / 'ReferenceCoverage.json', report)
    elif json_read(data_root() / 'ReferenceCoverage.json') != report:
        raise RuntimeError('Host reference coverage missing or stale; run host Build data')
    log(f"Reference inventory: {java['blocks']} Java blocks, {java['states']} states; "
        f"{len(report['java_ids_missing_from_base'])} missing from Resources.json; "
        f"{report['explicit_overlay_ids']} explicit overlay IDs")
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


def authored_runtime_sources(authored: Path, names):
    """One canonical publication implementation, copied into the runtime data closure."""
    return {**{name: authored / name for name in names},
            'world_artifacts.py': authored.parent / 'lifecycle/world_artifacts.py',
            'minecraft_data.py': authored.parent / 'lifecycle/minecraft_data.py'}


def stage_build_resources(builds: Path, authored: Path, destination: Path, names):
    """Assemble a Build-owned closure. Stage only copies this exact closure."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    refs = reference_root(builds)
    with tempfile.TemporaryDirectory(prefix='Resources-', dir=destination.parent) as temp:
        pending = Path(temp) / 'data'
        pending.mkdir()
        for name, source in authored_runtime_sources(authored, names).items():
            shutil.copy2(source, pending / name)
        for name in REFERENCE_NAMES:
            shutil.copy2(refs / name, pending / name)
        overlay = reviewed_overlay(builds, authored)
        shutil.copy2(overlay, pending / 'ResourcesNew.json')
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(pending, destination)


def runtime_resource_hashes(builds: Path, authored: Path, names):
    result = {name: digest(path) for name, path in authored_runtime_sources(authored, names).items()}
    refs = setup_references(builds, lambda _: None, offline=True)
    result.update(refs['files'])
    overlay = reviewed_overlay(builds, authored)
    result['ResourcesNew.json'] = digest(overlay)
    return result
