"""Persistent, server-wide Bedrock allowlist and operator policy.

The policy belongs to the Bedrock *installation*, never to a world. Bedrock's
native allowlist.json and permissions.json are reconciled under its one Run
root. Xbox XUIDs are learned only from authenticated Bedrock server join logs;
name-only operators remain pending until their XUID is known.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import select
import socket
import struct
import subprocess
import time
from typing import Callable
from urllib.parse import urlparse
import urllib.request
import shlex
import shutil
import tempfile
import uuid
import zipfile

_SCHEMA = 'cinterforge.bedrock.server-access.v1'
_NAME = re.compile(r'[A-Za-z0-9_ .-]{1,32}\Z')
_JOIN = re.compile(r'Player (?:connected:|Spawned:)\s*(.+?)[, ]+xuid:\s*(\d+)', re.I)
_LOG_PREFIX = re.compile(r'^\[\d{4}-\d\d-\d\d [^]]+\s+(?:INFO|WARN|ERROR)\]\s*')
_SAY = re.compile(r'^(?:\[([^]\r\n]{1,32})\]|<([^>\r\n]{1,32})>)\s+(.{1,240})$')
_SCRIPT_EVENT = re.compile(r'CINTERFORGE_MC_STATUS:(\{[^\r\n]{1,2048}\})')


def _name(value: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value) or value != value.strip() or not value.strip():
        raise ValueError('Expected an Xbox gamertag (1–32 characters, letters, numbers, spaces, _ . -)')
    return value


def _legacy_allowlist(data) -> list[dict] | None:
    """Recognize old allowlist representations without discarding player data.

    The Bedrock Dedicated Server requires a JSON array of player objects.
    Convert only unambiguous representations and back up the original bytes.
    """
    if data is None or data == {}:
        return []
    if isinstance(data, dict):
        if 'name' in data and set(data).issubset({'name', 'xuid', 'ignoresPlayerLimit'}):
            data = [data]
        else:
            recognized = [key for key in ('players', 'allowlist', 'whitelist', 'entries') if key in data]
            if len(recognized) != 1:
                return None
            data = data[recognized[0]]
    if not isinstance(data, list):
        return None
    result = []
    for item in data:
        if isinstance(item, str):
            if not _NAME.fullmatch(item) or item != item.strip() or not item.strip():
                return None
            result.append({'ignoresPlayerLimit': False, 'name': item})
        elif isinstance(item, dict):
            if not isinstance(item.get('name'), str) or not _NAME.fullmatch(item['name']):
                return None
            result.append(dict(item))
        else:
            return None
    return result


def _read_list(path: Path) -> list[dict]:
    if path.is_symlink():
        raise RuntimeError('Refusing linked Bedrock access file: ' + str(path))
    if not path.is_file():
        return []
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f'Invalid JSON in Bedrock access file {path}: {exc}; original preserved') from exc
    if isinstance(data, list) and all(isinstance(item, dict) for item in data):
        for index, item in enumerate(data):
            if path.name == 'allowlist.json':
                name = item.get('name')
                if not isinstance(name, str) or not _NAME.fullmatch(name):
                    raise RuntimeError(f'Unrecognized Bedrock allowlist entry {index} in {path}; '
                                       'original preserved (no players discarded)')
            elif path.name == 'permissions.json' and not str(item.get('xuid', '')).isdigit():
                raise RuntimeError(f'Unrecognized Bedrock permissions entry {index} in {path}; '
                                   'original preserved (no permissions discarded)')
        return data
    if path.name != 'allowlist.json':
        raise RuntimeError(f'Invalid Bedrock access file {path}: expected JSON array of objects, '
                           f'got {type(data).__name__}; original preserved')
    migrated = _legacy_allowlist(data)
    if migrated is None:
        raise RuntimeError(f'Unrecognized Bedrock allowlist format in {path}: '
                           f'got {type(data).__name__}; original preserved. '
                           'Expected an array of player objects or a recognized legacy player list.')
    # A successful recognition must never silently replace a user's older
    # allowlist. Preserve the exact original bytes before making it BDS-native.
    backup = path.with_name(path.name + '.before-CinterForge-' + uuid.uuid4().hex[:12] + '.bak')
    with backup.open('xb') as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    _atomic_json(path, migrated)
    return migrated


def _atomic_json(path: Path, data) -> None:
    if path.is_symlink() or path.parent.is_symlink():
        raise RuntimeError('Refusing linked Bedrock access path: ' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '-' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('x', encoding='utf-8') as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


TERMINAL_RESOURCE_PACK_MEMBERS = (
    'manifest.json', 'textures/item_texture.json', 'ui/server_form.json',
    *(f'textures/items/cinter_terminal_{size}.png'
      for size in ('1', '2', '3', '4', 'sm', 'med', 'lg', 'xl')),
)


def install_world_status_bridge(server_root: Path, target: Path, authored: Path) -> None:
    """Install the same packaged communications assets into an isolated managed world."""
    # Validate the full authored resource pack before changing either world registry.
    resources = authored.parent / 'bedrock_terminal_resources'
    for member in TERMINAL_RESOURCE_PACK_MEMBERS:
        path = resources / member
        if not path.is_file() or path.is_symlink():
            raise RuntimeError('Packaged Terminal resource missing: ' + str(path) +
                               '; apply the complete showroom update and rebuild/stage Terminal (not Setup)')
    resource_manifest = json.loads((resources / 'manifest.json').read_text('utf-8'))['header']
    manifest_file = authored / 'manifest.json'
    assets = ('manifest.json', 'scripts/main.js', 'items/terminal.json', *(f'items/terminal_{key}.json' for key in ('1','2','3','4','sm','med','lg','xl')))
    if any(not (authored / name).is_file() or (authored / name).is_symlink() for name in assets):
        raise RuntimeError('Packaged CinterForge Minecraft status bridge is missing')
    manifest = json.loads(manifest_file.read_text('utf-8'))
    pack_id = manifest['header']['uuid']
    version = manifest['header']['version']
    destination = server_root / 'behavior_packs' / 'cinterforge-status-bridge'
    if destination.parent.is_symlink():
        raise RuntimeError('Refusing symlinked Bedrock behavior-packs root')
    for folder in (destination, destination / 'scripts', destination / 'items'):
        if folder.is_symlink():
            raise RuntimeError('Refusing symlinked Bedrock status bridge directory')
        folder.mkdir(parents=True, exist_ok=True)
    for name in assets:
        source, output = authored / name, destination / name
        if output.is_symlink():
            raise RuntimeError('Refusing symlinked Bedrock status bridge asset')
        if not output.is_file() or output.read_bytes() != source.read_bytes():
            output.write_bytes(source.read_bytes())

    registry_path = target / 'world_behavior_packs.json'
    if registry_path.is_symlink():
        raise RuntimeError('Refusing symlinked world behavior-pack registry')
    entries = json.loads(registry_path.read_text('utf-8')) if registry_path.is_file() else []
    if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
        raise RuntimeError('Invalid existing Bedrock world behavior-pack registry: ' + str(registry_path))
    entry = {'pack_id': pack_id, 'version': version}
    current = [item for item in entries if item.get('pack_id') != pack_id]
    current.append(entry)
    if entries != current:
        temporary = registry_path.with_name(registry_path.name + '-' + uuid.uuid4().hex + '.tmp')
        try:
            temporary.write_text(json.dumps(current, indent=2) + '\n', encoding='utf-8')
            os.replace(temporary, registry_path)
        finally:
            temporary.unlink(missing_ok=True)

    resource_destination = server_root / 'resource_packs' / 'cinterforge-terminal-resources'
    if resource_destination.parent.is_symlink() or resource_destination.is_symlink():
        raise RuntimeError('Refusing linked Terminal resource pack')
    for source in resources.rglob('*'):
        if source.is_symlink(): raise RuntimeError('Linked authored Terminal resource')
        if not source.is_file(): continue
        output = resource_destination / source.relative_to(resources)
        for parent in (output, *output.parents):
            if parent == resource_destination.parent: break
            if parent.is_symlink(): raise RuntimeError('Linked installed Terminal resource')
        output.parent.mkdir(parents=True, exist_ok=True)
        if not output.is_file() or output.read_bytes() != source.read_bytes(): output.write_bytes(source.read_bytes())
    registry_path = target / 'world_resource_packs.json'
    if registry_path.is_symlink(): raise RuntimeError('Linked world resource registry')
    entries = json.loads(registry_path.read_text('utf-8')) if registry_path.is_file() else []
    if not isinstance(entries,list) or any(not isinstance(item,dict) for item in entries): raise RuntimeError('Invalid resource registry')
    entry = {'pack_id':resource_manifest['uuid'],'version':resource_manifest['version']}
    # The built-in form and item atlas must take precedence over other packs.
    current = [entry] + [item for item in entries if item.get('pack_id') != entry['pack_id']]
    if current != entries:
        temporary = registry_path.with_name(registry_path.name + '-' + uuid.uuid4().hex + '.tmp')
        try:
            temporary.write_text(json.dumps(current,indent=2)+'\n',encoding='utf-8')
            os.replace(temporary,registry_path)
        finally: temporary.unlink(missing_ok=True)


def install_testgrounds_pack(server_root: Path, target: Path, authored: Path) -> None:
    """Enable the optional fixture pack on a stopped world; never generate blocks here."""
    manifest_path = authored / 'manifest.json'
    script_path = authored / 'scripts/main.js'
    essentials_path = authored.parent / 'bedrock_status_bridge/manifest.json'
    for path in (manifest_path, script_path, essentials_path):
        if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
            raise RuntimeError('Missing or linked built-in pack member: ' + str(path))
    manifest = json.loads(manifest_path.read_text('utf-8'))
    essentials = json.loads(essentials_path.read_text('utf-8'))['header']
    header = manifest['header']
    required = {'uuid': essentials['uuid'], 'version': essentials['version']}
    if header['name'] != 'CinterForge Test Grounds' or required not in manifest['dependencies']:
        raise RuntimeError('Test Grounds must depend on the installed Essentials version')
    registry = target / 'world_behavior_packs.json'
    if registry.is_symlink() or not registry.is_file():
        raise RuntimeError('Install CinterForge Essentials before Test Grounds')
    entries = json.loads(registry.read_text('utf-8'))
    if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
        raise RuntimeError('Invalid Bedrock behavior-pack registry')
    if {'pack_id': essentials['uuid'], 'version': essentials['version']} not in entries:
        raise RuntimeError('Install CinterForge Essentials before Test Grounds')
    dest = server_root / 'behavior_packs/cinterforge-testgrounds'
    for path in (dest.parent, dest, dest / 'scripts'):
        if path.is_symlink():
            raise RuntimeError('Linked installed Test Grounds directory')
        path.mkdir(parents=True, exist_ok=True)
    for source, output in ((manifest_path, dest / 'manifest.json'), (script_path, dest / 'scripts/main.js')):
        if output.is_symlink():
            raise RuntimeError('Linked installed Test Grounds member')
        if not output.is_file() or source.read_bytes() != output.read_bytes():
            shutil.copy2(source, output)
    current = [item for item in entries if item.get('pack_id') != header['uuid']]
    current.append({'pack_id': header['uuid'], 'version': header['version']})
    if current != entries:
        _atomic_json(registry, current)


def extract_bedrock_archive(archive: Path, target: Path, *, max_uncompressed_bytes: int) -> None:
    """Existing Bedrock ZIP extraction, shared with the standalone runtime."""
    with zipfile.ZipFile(archive) as source_archive:
        archive_entries = source_archive.infolist()
        if len(archive_entries) > 25000:
            raise ValueError('Bedrock archive has too many entries')

        total_uncompressed_bytes = sum(entry.file_size for entry in archive_entries)
        if total_uncompressed_bytes > max_uncompressed_bytes:
            raise ValueError('Bedrock archive uncompressed size exceeds limit')

        resolved_destination_root = target.resolve()
        for archive_entry in archive_entries:
            entry_name = archive_entry.filename.replace('\\', '/')
            relative_entry_path = Path(entry_name)
            is_zip_symlink = (
                (archive_entry.external_attr >> 16) & 0o170000
            ) == 0o120000
            if (
                relative_entry_path.is_absolute()
                or '..' in relative_entry_path.parts
                or not entry_name
                or is_zip_symlink
            ):
                raise ValueError('Bedrock archive contains a traversal or symlink entry')

            extracted_path = (target / relative_entry_path).resolve()
            if not extracted_path.is_relative_to(resolved_destination_root):
                raise ValueError('Bedrock archive escapes installation root')

        source_archive.extractall(target)



def _pack_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def install_selected_world_pack(server_root: Path, target: Path, record: dict | None,
                                source: Path | None = None, *, report=lambda message: None) -> None:
    """Install/remove a verified Add-On on a stopped, backed-up managed world.

    Retain the existing selection receipt and unrelated world-native packs.
    Both desktop and standalone preparation call this implementation.
    """
    if (server_root.is_symlink() or target.is_symlink() or not server_root.is_dir()
            or not target.is_dir() or target.parent != server_root / 'worlds'
            or target.parent.is_symlink()):
        raise RuntimeError('Expected a managed Bedrock world directly inside the server worlds directory')
    if record is not None and (not isinstance(record, dict)
            or not isinstance(record.get('name'), str) or not record['name'].strip()
            or not re.fullmatch(r'[0-9a-f]{64}', str(record.get('sha256', '')))
            or type(record.get('bytes')) is not int or record['bytes'] <= 0):
        raise RuntimeError('Invalid selected world pack record')
    previous_receipt = target / 'cinterforge-selected-pack.json'
    if previous_receipt.is_symlink():
        raise RuntimeError('Unsafe Bedrock pack receipt')
    previous = (json.loads(previous_receipt.read_text('utf-8'))
                if previous_receipt.is_file() else {})
    old = previous.get('entries', [])
    if not isinstance(old, list):
        raise RuntimeError('Invalid previously applied pack state')
    registries = {}
    for kind, filename in (('behavior', 'world_behavior_packs.json'), ('resource', 'world_resource_packs.json')):
        path = target / filename
        if path.is_symlink():
            raise RuntimeError('Unsafe Bedrock pack registry')
        entries = json.loads(path.read_text('utf-8')) if path.is_file() else []
        if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
            raise RuntimeError('Invalid Bedrock pack registry')
        registries[kind] = entries
    additions: list[tuple[str, dict]] = []
    if record:
        if (source is None or source.is_symlink() or not source.is_file() or
                source.stat().st_size != record['bytes'] or
                _pack_sha256(source) != record['sha256']):
            raise RuntimeError('Selected world pack is missing or failed SHA-256 verification')
        with tempfile.TemporaryDirectory(prefix='bedrock-pack-', dir=server_root) as scratch:
            temp = Path(scratch)
            with zipfile.ZipFile(source) as addon:
                nested = [row for row in addon.infolist() if row.filename.lower().endswith('.mcpack') and not row.is_dir()]
                if not nested or len(nested) > 32:
                    raise RuntimeError('Selected Add-On must contain 1–32 .mcpack archives')
                if sum(row.file_size for row in nested) > 4 * 1024**3:
                    raise RuntimeError('Selected pack exceeds unpacked size limit')
                for index, member in enumerate(nested):
                    embedded = temp / ('module-' + str(index) + '.mcpack')
                    with addon.open(member) as reader, embedded.open('wb') as output:
                        shutil.copyfileobj(reader, output, length=1024 * 1024)
                    extracted = temp / ('unpacked-' + str(index))
                    extracted.mkdir()
                    extract_bedrock_archive(embedded, extracted, max_uncompressed_bytes=4 * 1024**3)
                    roots = [extracted] if (extracted / 'manifest.json').is_file() else [
                        row for row in extracted.iterdir() if row.is_dir() and (row / 'manifest.json').is_file()]
                    if len(roots) != 1:
                        raise RuntimeError('Pack module must contain exactly one manifest.json')
                    manifest = json.loads((roots[0] / 'manifest.json').read_text('utf-8'))
                    header = manifest.get('header') or {}
                    pack_id, version = header.get('uuid'), header.get('version')
                    modules = manifest.get('modules') or []
                    if (not isinstance(pack_id, str) or not re.fullmatch(r'[0-9a-fA-F-]{36}', pack_id)
                            or not isinstance(version, list) or len(version) != 3 or
                            any(type(v) is not int or v < 0 for v in version)):
                        raise RuntimeError('Selected pack has an invalid UUID/version')
                    kinds = {m.get('type') for m in modules if isinstance(m, dict)}
                    kind = 'resource' if 'resources' in kinds else 'behavior' if kinds.intersection(('data', 'script')) else None
                    if kind is None:
                        raise RuntimeError('Pack module has no behavior/resource modules')
                    # The client downloads resource textures; behavior code
                    # remains on this server. Validate its declared entry
                    # before registering a seemingly successful Add-On.
                    if kind == 'behavior':
                        for module in modules:
                            if not isinstance(module, dict) or module.get('type') != 'script':
                                continue
                            entry = module.get('entry')
                            if (not isinstance(entry, str) or not entry.endswith(('.js', '.mjs'))
                                    or not re.fullmatch(r'[A-Za-z0-9_./-]+', entry)
                                    or any(part in ('', '.', '..') for part in entry.split('/'))
                                    or not (roots[0] / entry).is_file()):
                                raise RuntimeError('Selected behavior pack is missing declared script: ' + str(entry))
                    key = 'cinterforge-selected-' + record['sha256'][:12] + '-' + str(index)
                    root = server_root / (kind + '_packs')
                    if root.is_symlink():
                        raise RuntimeError('Unsafe managed pack root')
                    root.mkdir(parents=True, exist_ok=True)
                    destination = root / key
                    if destination.is_symlink():
                        raise RuntimeError('Unsafe managed selected-pack directory')
                    if not destination.exists():
                        shutil.copytree(roots[0], destination, symlinks=False)
                    additions.append((kind, {'pack_id': pack_id, 'version': version}))
    if record and not any(kind == 'behavior' for kind, _ in additions):
        raise RuntimeError('Selected Add-On has no server behavior pack; resource download alone cannot provide items or commands')
    if record:
        behavior = sum(kind == 'behavior' for kind, _ in additions)
        resources = sum(kind == 'resource' for kind, _ in additions)
        report(f'CINTER_ADDON_VALIDATED name={record["name"]} '
                         f'archive_bytes={record["bytes"]} behavior_packs={behavior} resource_packs={resources}')
    # Commit the manifest registrations after the modules themselves were
    # prepared. Unknown user/addon entries and the status bridge survive.
    for kind, filename in (('behavior', 'world_behavior_packs.json'),
                           ('resource', 'world_resource_packs.json')):
        path = target / filename
        entries = registries[kind]
        removed_ids = {row['pack_id'] for row in old if isinstance(row, dict) and
                       row.get('kind') == kind and isinstance(row.get('pack_id'), str)}
        updated = [row for row in entries if row.get('pack_id') not in removed_ids]
        for category, entry in additions:
            if category == kind:
                updated = [row for row in updated if row.get('pack_id') != entry['pack_id']]
                updated.append(entry)
        temporary = path.with_name(filename + '-' + uuid.uuid4().hex + '.tmp')
        try:
            temporary.write_text(json.dumps(updated, indent=2) + '\n', encoding='utf-8')
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    active = {'schema': 'cinterforge.terminal.applied-pack.v1',
              'name': record['name'] if record else None,
              'entries': [{'kind': kind, **entry} for kind, entry in additions]}
    temporary = previous_receipt.with_name(previous_receipt.name + '-' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(active, indent=2) + '\n', encoding='utf-8')
        os.replace(temporary, previous_receipt)
    finally:
        temporary.unlink(missing_ok=True)


class BedrockServerAccess:
    def __init__(self, installation_root: Path, run_root: Path, *, live, send, event, command):
        self.root = installation_root
        self.run_root = run_root
        self.path = installation_root / 'ServerAccess.json'
        self.live = live
        self.send = send
        self.event = event
        self.command = command
        self._partial = ''
        self._promoted = set()

    def _load(self) -> dict:
        if self.path.is_symlink():
            raise RuntimeError('Refusing linked server access policy')
        if not self.path.is_file():
            # Retain the user's existing native allowlist when this capability
            # is first introduced. Do not claim unknown XUIDs are named ops.
            existing = _read_list(self.run_root / 'allowlist.json')
            players = []
            for item in existing:
                name = item.get('name')
                if not isinstance(name, str) or not _NAME.fullmatch(name):
                    raise RuntimeError('Cannot import existing Bedrock allowlist entry without '
                                       'a supported gamertag; refusing to discard it')
                if name.casefold() not in {player.casefold() for player in players}:
                    players.append(name)
            known = {item['name'].casefold(): str(item['xuid']) for item in existing
                     if str(item.get('xuid', '')).isdigit()}
            return {'schema': _SCHEMA, 'operators': [], 'allowlist': players, 'xuids': known}
        state = json.loads(self.path.read_text('utf-8'))
        if not isinstance(state, dict) or state.get('schema') != _SCHEMA:
            raise RuntimeError('Invalid Bedrock ServerAccess.json; refusing to replace operator policy')
        for key in ('operators', 'allowlist'):
            if not isinstance(state.get(key), list) or not all(isinstance(x, str) and _NAME.fullmatch(x) for x in state[key]):
                raise RuntimeError('Invalid Bedrock ServerAccess.json ' + key)
        if not isinstance(state.get('xuids'), dict):
            raise RuntimeError('Invalid Bedrock ServerAccess.json xuids')
        return state

    def snapshot(self) -> dict:
        state = self._load()
        known = state['xuids']
        native = _read_list(self.run_root / 'permissions.json')
        other = [str(item.get('xuid')) for item in native
                 if item.get('permission') == 'operator' and str(item.get('xuid', '')).isdigit()
                 and str(item['xuid']) not in set(known.values())]
        return {'operators': [{'name': name, 'xuid': known.get(name.casefold()),
                 'status': 'known-xuid' if known.get(name.casefold()) else 'pending-join'}
                 for name in state['operators']],
                'allowlist': sorted(state['allowlist'], key=str.casefold),
                'other_operator_xuids': other, 'policy_path': str(self.path),
                'allowlist_enabled': self._allowlist_enabled()}

    def _allowlist_enabled(self) -> bool:
        path = self.run_root / 'server.properties'
        if not path.is_file() or path.is_symlink():
            return False
        return any(line.strip().lower() == 'allow-list=true' for line in path.read_text('utf-8').splitlines())

    def _apply_native(self, state: dict, *, running: bool) -> None:
        if not self.run_root.is_dir():
            # `bedrock op Kevin` can run before BDS was installed; synchronize
            # native files when the server is subsequently installed/started.
            return
        original_allow = _read_list(self.run_root / 'allowlist.json')
        prior = {str(item.get('name', '')).casefold(): item for item in original_allow}
        new_allow = []
        for name in state['allowlist']:
            existing = prior.get(name.casefold(), {})
            xuid = state['xuids'].get(name.casefold()) or existing.get('xuid')
            entry = {'ignoresPlayerLimit': bool(existing.get('ignoresPlayerLimit', False)), 'name': name}
            if str(xuid or '').isdigit(): entry['xuid'] = str(xuid)
            new_allow.append(entry)
        if new_allow != original_allow:
            _atomic_json(self.run_root / 'allowlist.json', new_allow)
        original_permissions = _read_list(self.run_root / 'permissions.json')
        native = {str(item.get('xuid')): dict(item) for item in original_permissions
                  if str(item.get('xuid', '')).isdigit()}
        ops = {name.casefold() for name in state['operators']}
        for name, xuid in state['xuids'].items():
            if name not in ops or not str(xuid).isdigit():
                continue  # Do not change permissions not owned by our op policy.
            native[str(xuid)] = {'permission': 'operator', 'xuid': str(xuid)}
        new_permissions = list(native.values())
        if new_permissions != original_permissions:
            _atomic_json(self.run_root / 'permissions.json', new_permissions)
        if running:
            # BDS does not watch edits to its JSON files automatically.
            self.send('allowlist reload')
            self.send('permission reload')

    def apply_before_launch(self) -> None:
        state = self._load()
        self._promoted.clear()
        self._partial = ''
        self._apply_native(state, running=False)

    def change(self, kind: str, action: str, raw_name: str) -> dict:
        if kind not in ('op', 'allowlist') or action not in ('add', 'remove'):
            raise ValueError('Expected bedrock op|allowlist [add|remove] <gamertag>')
        name = _name(raw_name)
        state = self._load()
        # Refuse partial policy changes if an existing native file cannot be
        # interpreted. Recognized legacy allowlists are backed up and migrated.
        if self.run_root.is_dir():
            _read_list(self.run_root / 'allowlist.json')
            _read_list(self.run_root / 'permissions.json')
        key = 'operators' if kind == 'op' else 'allowlist'
        normalized = name.casefold()
        if action == 'remove' and kind == 'allowlist' and any(x.casefold() == normalized for x in state['operators']):
            raise ValueError('This player is an operator; remove their operator role first')
        state[key] = [x for x in state[key] if x.casefold() != normalized]
        if action == 'add':
            state[key].append(name)
            if kind == 'op' and not any(x.casefold() == normalized for x in state['allowlist']):
                state['allowlist'].append(name)
        _atomic_json(self.path, state)
        running = bool(self.live())
        self._apply_native(state, running=running)
        if action == 'remove' and kind == 'op':
            # Removing a persistent operator must also revoke their native
            # XUID permission, not merely stop reapplying it next launch.
            xuid = state['xuids'].get(normalized)
            if str(xuid or '').isdigit() and self.run_root.is_dir():
                native_path = self.run_root / 'permissions.json'
                native = _read_list(native_path)
                updated = [({**item, 'permission': 'member'} if str(item.get('xuid')) == xuid else item)
                           for item in native]
                if updated != native:
                    _atomic_json(native_path, updated)
                    if running:
                        self.send('permission reload')
        if running and kind == 'op':
            # BDS can op only a connected player by name. The XUID-backed
            # operator role also persists and is reapplied on future starts.
            self.send(('op ' if action == 'add' else 'deop ') + _quote(name))
        return self.snapshot()

    def observe(self, data: bytes) -> None:
        # Called by the existing owning Bedrock PTY reader, not a parallel
        # Minecraft connection or an extra poller/process.
        self._partial += data.decode('utf-8', 'replace')
        if len(self._partial) > 16384:
            self._partial = self._partial[-8192:]
        lines = self._partial.split('\n')
        self._partial = lines.pop()
        for raw in lines:
            line = _LOG_PREFIX.sub('', raw.rstrip('\r'))
            joined = _JOIN.search(line)
            if joined:
                name, xuid = joined.group(1).strip(), joined.group(2)
                state = self._load()
                if any(n.casefold() == name.casefold() for n in state['allowlist']):
                    if state['xuids'].get(name.casefold()) != xuid:
                        state['xuids'][name.casefold()] = xuid
                        _atomic_json(self.path, state)
                        self._apply_native(state, running=True)
                    if any(n.casefold() == name.casefold() for n in state['operators']) and name.casefold() not in self._promoted:
                        if 'Spawned:' in line:
                            self._promoted.add(name.casefold())
                            self.send('op ' + _quote(name))
            # Decode the Script API event line already present in the Bedrock
            # console. Status/chat are display messages. Every cinter command
            # goes directly to the owning Bedrock tab's real host Bash PTY.
            script_event = _SCRIPT_EVENT.search(line)
            if script_event:
                try:
                    payload = json.loads(script_event.group(1))
                    if not isinstance(payload, dict):
                        continue
                    kind = payload.get('type')
                    sender = str(payload.get('sender', 'World'))[:32].strip()
                    if not sender or any(ord(c) < 32 for c in sender):
                        continue
                    if kind == 'command':
                        command = payload.get('command')
                        if (isinstance(command, str) and command.strip() and
                                len(command.encode('utf-8')) <= 2048 and
                                not any(c in command for c in '\r\n\x00')):
                            self.command(sender, command)
                    elif kind == 'native-command':
                        name, argument = payload.get('name'), payload.get('argument')
                        # Native commands are typed single game/world names, never
                        # arbitrary shell fragments or CraftMaster CLI switches.
                        if (name in ('play', 'craftmaster') and isinstance(argument, str)
                                and 0 < len(argument) <= 160 and argument == argument.strip()
                                and not argument.startswith('-') and argument.isprintable()
                                and all(ord(c) >= 32 and ord(c) != 127 for c in argument)
                                and (name != 'craftmaster' or argument.casefold() not in
                                     {'worlds', 'players', 'convert', 'export-name', 'self-test',
                                      'capabilities', 'help'})):
                            self.command(sender, name + ' ' + shlex.quote(argument))
                        else:
                            self.event(sender + ': Invalid CinterForge command argument', kind='minecraft-say')
                    elif kind in ('chat', 'status'):
                        message = str(payload.get('message', ''))[:240].strip()
                        if message and not any(ord(c) < 32 for c in message):
                            self.event(sender + ':' + message, kind='minecraft-say')
                except (ValueError, TypeError):
                    pass
                continue
            # Older server plugins may write conventional chat lines.
            speech = _SAY.fullmatch(line)
            if speech:
                sender = speech.group(1) or speech.group(2)
                message = speech.group(3)
                if sender.lower() not in ('info', 'error', 'warn'):
                    self.event(sender + ':' + message, kind='minecraft-say')


def _quote(name: str) -> str:
    return '"' + _name(name) + '"' if ' ' in name else _name(name)


# Official server compatibility, download transport and LAN discovery.
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024
DOWNLOAD_URL = "https://www.minecraft.net/en-us/download/server/bedrock"

# Endstone 0.11.16's supported BDS release. Pin the actual official archive
# as recorded in EndstoneMC/bedrock-server-data v2/release/1.26.65/metadata.json.
# The registry version is 1.26.65; the official ZIP and server report 1.26.65.1.
BDS_VERSION = '1.26.65'
BDS_ARCHIVE_VERSION = '1.26.65.1'
BDS_ARCHIVE_SHA256 = {
    'linux': '4443e58064f5fa96f3464ab46c20cd89b631f7117e4c94d327f48c4eb64f9969',
    'win': 'c98b9824783b000b8a8d602e6f58467725316c8f635739b1e31998871995621e',
}


def compatible_bds_entry(target):
    kind = 'win' if target == 'win' else 'linux'
    return {'version': BDS_VERSION, 'sha256': BDS_ARCHIVE_SHA256[target],
            'url': f'https://www.minecraft.net/bedrockdedicatedserver/bin-{kind}/bedrock-server-{BDS_ARCHIVE_VERSION}.zip'}


def verified_bds_receipt(receipt, target):
    """Recognize the exact supported official package, including legacy null versions.

    Never infer a version from a filename, a log, or an arbitrary checksum.
    The prior Setup/Test installer saved the verified archive digest but no
    version; only the exact pinned archive can be migrated without a download.
    """
    expected = compatible_bds_entry(target)
    if (not isinstance(receipt, dict) or receipt.get('schema') != 'cinterforge.bedrock.package.v1'
            or receipt.get('platform') != target):
        raise ValueError('invalid installed Bedrock package receipt')
    version = receipt.get('version')
    if (receipt.get('sha256') != expected['sha256'] or
            version not in (None, '', BDS_VERSION, BDS_ARCHIVE_VERSION)):
        raise ValueError(f'installed Bedrock version={version!r}, archive SHA-256={receipt.get("sha256")!r}; '
                         f'Endstone 0.11.16 requires the official {BDS_ARCHIVE_VERSION} {target} archive '
                         f'({expected["sha256"]})')
    return {**receipt, 'version': expected['version'], 'source': expected['url']}


def _checked_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Bedrock downloads require an HTTPS official source URL')
    hostname = parsed.hostname.lower()
    if not (hostname == 'minecraft.net' or hostname.endswith('.minecraft.net')
            or hostname == 'minecraft.azureedge.net'):
        raise ValueError('Bedrock package URL must point to the official Minecraft distribution')
    return url


def _curl_download(url: str, archive: Path, report: Callable[[str], None]) -> None:
    """Fallback when Python's connection to Mojang stalls or is rejected.

    curl writes only into the selected installation staging directory. The caller
    still compares the complete archive against independently obtained SHA-256
    metadata before extracting anything.
    """
    binary = shutil.which('curl')
    if not binary:
        raise RuntimeError('curl is unavailable; official download cannot use fallback transport')
    _checked_url(url)
    diagnostic = archive.with_suffix('.curl.log')
    initial_size = archive.stat().st_size if archive.exists() else 0
    report(f'Python download stalled; trying curl from {initial_size / 1048576:.2f} MiB...')
    # Partial responses are handled by curl's -C -, and --fail ensures HTTP
    # errors (including a 403) are treated as failures, not ZIP content.
    command = [binary, '--fail', '--location', '--proto', '=https',
               '--proto-redir', '=https', '--max-redirs', '4',
               '--connect-timeout', '15', '--max-time', '300',
               '--speed-limit', '1024', '--speed-time', '25',
               '--retry', '2', '--retry-delay', '2', '--retry-all-errors',
               '--user-agent', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15',
               '--referer', DOWNLOAD_URL,
               '--silent', '--show-error', '--continue-at', '-',
               '--output', str(archive), '--write-out', '\nHTTP %{http_code} final=%{url_effective} bytes=%{size_download}\n',
               url]
    with diagnostic.open('wb') as errors:
        process = subprocess.Popen(command, stdout=errors, stderr=subprocess.STDOUT)
        previous = -1
        deadline = time.monotonic() + 320
        try:
            while process.poll() is None:
                count = archive.stat().st_size if archive.exists() else 0
                if count > MAX_DOWNLOAD_BYTES:
                    process.kill()
                    raise RuntimeError('Bedrock download exceeds size limit')
                if count != previous:
                    report(f'curl download: {count / 1048576:.2f} MiB received')
                    previous = count
                if time.monotonic() > deadline:
                    process.kill()
                    raise RuntimeError('curl exceeded its bounded download time')
                time.sleep(1)
            result = process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    tail = diagnostic.read_text('utf-8', errors='replace')[-2048:].strip()
    if result:
        raise RuntimeError(f'curl failed with exit {result}: {tail or "no HTTP response"}')
    if not archive.is_file() or archive.stat().st_size == 0:
        raise RuntimeError(f'curl returned no archive bytes: {tail}')
    report(f'curl completed ({archive.stat().st_size / 1048576:.2f} MiB): {tail}')


_RAKNET_MAGIC = bytes.fromhex('00ffff00fefefefefdfdfdfd12345678')


def _parse_raknet_pong(packet: bytes, address: str, port: int) -> dict | None:
    """Read a RakNet unconnected-pong MOTD without trusting arbitrary UDP data."""
    if len(packet) < 35 or packet[0] != 0x1C or packet[17:33] != _RAKNET_MAGIC:
        return None

    motd_length_bytes = int.from_bytes(packet[33:35], 'big')
    if motd_length_bytes > 2048 or 35 + motd_length_bytes > len(packet):
        return None

    motd = packet[35:35 + motd_length_bytes].decode('utf-8', errors='replace')
    motd_fields = motd.split(';')
    return {
        'address': address,
        'port': port,
        'name': (motd_fields[1] if len(motd_fields) > 1 else motd)[:160],
        'protocol': 'RakNet unconnected pong',
    }


def discover_lan_bedrock(*, timeout: float = 1.5, ports=(19132, 19133)) -> list[dict]:
    """Discover nearby Bedrock servers with a bounded host-side UDP scan.

    This proves only host-side UDP reception. The separate guest-relay marker
    is required to establish whether a packet crossed LinuxKit's boundary.
    """
    timeout = max(0.1, min(float(timeout), 3.0))
    discovery_sockets = []
    discovered_servers = {}

    try:
        for bedrock_port in dict.fromkeys(ports):
            udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            udp_socket.bind(('0.0.0.0', 0))
            discovery_sockets.append((udp_socket, bedrock_port))

            # RakNet Unconnected Ping: packet ID + timestamp + magic + GUID.
            ping = (
                b'\x01'
                + struct.pack('>Q', int(time.time() * 1000))
                + _RAKNET_MAGIC
                + b'CINTERFG'
            )
            try:
                udp_socket.sendto(ping, ('255.255.255.255', bedrock_port))
            except OSError:
                pass  # Restricted hosts may still receive other LAN traffic.

        deadline = time.monotonic() + timeout
        while discovery_sockets and time.monotonic() < deadline:
            remaining_seconds = max(0, deadline - time.monotonic())
            ready_sockets, _, _ = select.select(
                [udp_socket for udp_socket, _ in discovery_sockets],
                [], [], remaining_seconds,
            )
            for udp_socket in ready_sockets:
                try:
                    packet, (address, port) = udp_socket.recvfrom(4096)
                except OSError:
                    continue

                discovered_server = _parse_raknet_pong(packet, address, port)
                if discovered_server:
                    discovered_servers[(address, port)] = discovered_server
    finally:
        for udp_socket, _ in discovery_sockets:
            udp_socket.close()

    return sorted(
        discovered_servers.values(),
        key=lambda server: (
            server['name'].casefold(), server['address'], server['port']
        ),
    )






def _zip_header(path: Path) -> bytes:
    with path.open('rb') as stream:
        return stream.read(4)


def download_official_bedrock(url: str, archive: Path, attempts: int = 3):
 _checked_url(url)
 headers={'User-Agent':'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/140 Safari/537.36','Accept':'application/zip,application/octet-stream;q=0.9,*/*;q=0.8','Accept-Encoding':'identity','Referer':DOWNLOAD_URL,'Connection':'close'}
 part=archive.with_suffix(archive.suffix+'.part')
 last=None
 for attempt in range(1,attempts+1):
  part.unlink(missing_ok=True)
  try:
   req=urllib.request.Request(url,headers=headers)
   with urllib.request.urlopen(req,timeout=90) as r, part.open('wb') as out:
    _checked_url(r.geturl())
    status=getattr(r,'status',200); ctype=(r.headers.get('Content-Type') or '').lower(); expected=r.headers.get('Content-Length')
    if status!=200: raise RuntimeError(f'HTTP {status}')
    total=0
    while True:
     chunk=r.read(1024*1024)
     if not chunk: break
     total+=len(chunk)
     if total>MAX_DOWNLOAD_BYTES: raise RuntimeError('BDS download exceeds size limit')
     out.write(chunk)
    out.flush(); os.fsync(out.fileno())
   if expected is not None and total!=int(expected): raise RuntimeError(f'truncated response bytes={total} expected={expected}')
   if total<4 or _zip_header(part)!=b'PK\x03\x04': raise RuntimeError(f'response is not a ZIP bytes={total} content-type={ctype or "unknown"}')
   with zipfile.ZipFile(part) as z:
    bad=z.testzip()
    if bad is not None: raise RuntimeError(f'BDS ZIP CRC failure at {bad}')
   os.replace(part,archive); return
  except Exception as exc:
   last=exc; part.unlink(missing_ok=True)
   if attempt<attempts:
    print(f'[craftmaster-server] download attempt {attempt}/{attempts} failed: {exc}; retrying...',flush=True); time.sleep(attempt*2)
 raise RuntimeError(f'official BDS download failed after {attempts} attempts: {url}: {last}') from last
