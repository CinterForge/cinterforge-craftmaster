"""Validated, self-contained CraftMaster world deliverables for publication.

Maps/ holds intermediate ZFY tiles and working LevelDB; Worlds/ is output-only.
Publishing never traverses or uploads Maps/ or incomplete working directories.
"""
from __future__ import annotations

import hashlib
from html import escape
from pathlib import Path
from urllib.parse import quote
import re
import struct
from zipfile import ZipFile

REQUIRED_SUFFIXES = ('.mcworld', '.pff', '.png', '.htm')
VIEWER = 'zoomify-viewer.min.js'
PFF_HEADER = 1064
TILE_SIZE = 512


def viewer_html(name: str) -> str:
    # Native converter uses this exact packaged template to generate its HTML.
    template = (Path(__file__).resolve().parents[1] / 'data/world-template.htm').read_text(encoding='utf-8')
    return (template.replace('@WORLD_URL@', escape(quote(name, safe=''), quote=True))
                    .replace('@WORLD@', escape(name, quote=True)))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(data)
    return digest.hexdigest()


def inspect_pff(path: Path) -> dict:
    with path.open('rb') as stream:
        header = stream.read(PFF_HEADER)
        if len(header) != PFF_HEADER:
            raise ValueError(f'PFF header truncated: {path}')
        version, tile_size, count, width, height = (struct.unpack_from('>I', header, i)[0]
            for i in (4, 108, 124, 1052, 1056))
        if (version, tile_size) != (106, TILE_SIZE) or not width or not height:
            raise ValueError(f'Unrecognized PFF: {path}')
        level_width, level_height, expected_count = width, height, 0
        while True:
            expected_count += ((level_width + 511) // 512) * ((level_height + 511) // 512)
            if level_width <= 512 and level_height <= 512:
                break
            level_width = (level_width + 1) // 2
            level_height = (level_height + 1) // 2
        if (count != expected_count or count <= 0 or
            PFF_HEADER + count * 8 >= path.stat().st_size):
            raise ValueError(f'PFF tile count inconsistent: {path}')
        start = PFF_HEADER + count * 8
        previous = start
        for _ in range(count):
            raw = stream.read(8)
            if len(raw) != 8:
                raise ValueError(f'Truncated PFF tile index: {path}')
            end = struct.unpack('>Q', raw)[0]
            if end <= previous:
                raise ValueError(f'Invalid PFF tile offsets: {path}')
            previous = end
        if previous != path.stat().st_size:
            raise ValueError(f'PFF final offset does not match file length: {path}')
    return {'width': width, 'height': height, 'tiles': count}


def validated_worlds(worlds_root: Path, *, only: str | None = None) -> dict[str, dict]:
    if not worlds_root.is_dir():
        raise RuntimeError(f'Worlds output folder missing: {worlds_root}')
    worlds: dict[str, dict] = {}
    for folder in sorted(worlds_root.iterdir()):
        # Acceptance validates its own world only. Publish (only=None) must
        # continue rejecting every incomplete or unexpected world folder.
        if only is not None and folder.name != only:
            continue
        if folder.is_symlink():
            raise RuntimeError(f'Symlink not allowed under Worlds: {folder}')
        # Finder metadata is not a CraftMaster deliverable. Ignore, never upload.
        if folder.is_file() and (folder.name == '.DS_Store' or folder.name.startswith('._')):
            continue
        if folder.is_file() and folder.suffix.lower() in ('.mcworld', '.png', '.pff'):
            # Historical flat outputs are not publishable; do not break migration
            # of a newer completed Worlds/<name>/ folder because they exist.
            continue
        if not folder.is_dir():
            raise RuntimeError(f'Unexpected file directly under Worlds: {folder}')
        name = folder.name
        if (name in ('.', '..') or not name or
            re.search(r'[\\/:*?"<>|\x00-\x1f]', name) or name[-1] in '. '):
            raise RuntimeError(f'Unsafe world folder name: {name!r}')
        expected = {name + suffix for suffix in REQUIRED_SUFFIXES} | {VIEWER}
        contents = [p for p in folder.iterdir()
                    if not (p.is_file() and not p.is_symlink() and
                            (p.name == '.DS_Store' or p.name.startswith('._')))]
        if {p.name for p in contents} != expected or any(not p.is_file() or p.is_symlink() for p in contents):
            raise RuntimeError(f'World deliverables incomplete or contain unexpected entries: {folder}; expected {sorted(expected)}')
        if any(p.stat().st_size == 0 for p in contents):
            raise RuntimeError(f'Empty world artifact in {folder}')
        with (folder / (name + '.png')).open('rb') as png:
            if png.read(8) != b'\x89PNG\r\n\x1a\n':
                raise RuntimeError(f'Invalid PNG thumbnail: {folder}')
        pff = inspect_pff(folder / (name + '.pff'))
        with ZipFile(folder / (name + '.mcworld')) as archive:
            members = {p.rstrip('/') for p in archive.namelist()}
            if not any(p.endswith('level.dat') for p in members) or not any(p.endswith('db/CURRENT') for p in members):
                raise RuntimeError(f'Invalid Bedrock archive contents: {folder}')
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f'Corrupt Bedrock archive entry {bad} in {folder}')
        html = (folder / (name + '.htm')).read_text(encoding='utf-8')
        if html != viewer_html(name):
            raise RuntimeError(f'World HTML is stale or has incorrect download/map links: {folder}')
        files = {p.name: {'bytes': p.stat().st_size, 'sha256': sha256(p)} for p in contents}
        worlds[name] = {'files': files, 'map': pff, 'viewer': name + '.htm'}
    if not worlds:
        raise RuntimeError(f'No completed worlds to publish in {worlds_root}')
    return worlds
