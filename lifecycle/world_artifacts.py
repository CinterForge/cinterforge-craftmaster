"""Validated, self-contained CraftMaster world deliverables for publication.

Maps/ holds intermediate ZFY tiles and working LevelDB; Worlds/ is output-only.
The explicit Java-world publisher includes the complete save and generated Maps/ tree.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
import time
import urllib.request
from html import escape
from pathlib import Path, PurePosixPath
from urllib.parse import quote
import re
import struct
from zipfile import ZipFile, ZipInfo

REQUIRED_SUFFIXES = ('.mcworld', '.pff', '.png', '.htm')
VIEWER = 'zoomify-viewer.min.js'
ATLAS_ASSETS = ('CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js', 'TownNames.json')
PFF_HEADER = 1064
TILE_SIZE = 512


def is_filesystem_metadata(relative_path) -> bool:
    """Finder and AppleDouble sidecars are never part of authored content.

    Match at every depth. Callers must still reject unsafe paths and links;
    this is a payload exclusion, not an exception to filesystem security.
    """
    # Finder's custom folder icon has a literal carriage return in its
    # filename. Exclude it before checking portable payload filenames.
    return any(part in ('.DS_Store', '__MACOSX', 'Icon\r') or part.startswith('._')
               for part in PurePosixPath(relative_path).parts)



def java_source_inventory(world: Path) -> dict:
    """Inventory actual Java save files, never generated output or Finder debris."""
    files = {}
    def fail(error):
        raise error
    for base, directories, names in os.walk(world, followlinks=False, onerror=fail):
        parent = Path(base)
        for name in list(directories):
            path = parent / name
            relative = path.relative_to(world)
            if is_filesystem_metadata(relative) or relative.parts[0] == 'CinterForge':
                directories.remove(name)
            elif path.is_symlink():
                raise RuntimeError('Linked Java save directory: ' + str(path))
        for name in names:
            path = parent / name
            relative = path.relative_to(world)
            if is_filesystem_metadata(relative) or relative.as_posix() == 'session.lock':
                continue
            if path.is_symlink() or not path.is_file():
                raise RuntimeError('Non-regular Java save member: ' + str(path))
            info = path.stat()
            files[relative.as_posix()] = {'size': info.st_size, 'mtime_ns': info.st_mtime_ns}
    return files


def java_region_inventory(world: Path) -> dict:
    """Fast dirty check: stat region files only, never read or copy their bytes."""
    files = {}
    dimension_roots = (world, world/'DIM-1', world/'DIM1',
                       world/'dimensions/minecraft/overworld',
                       world/'dimensions/minecraft/the_nether',
                       world/'dimensions/minecraft/the_end')
    for dimension in dimension_roots:
        for folder in (dimension/'region', dimension/'entities'):
            if not folder.is_dir():
                continue
            if any(part.is_symlink() for part in (folder, *folder.parents)):
                raise RuntimeError('Linked Java region directory: ' + str(folder))
            with os.scandir(folder) as entries:
                for entry in entries:
                    if is_filesystem_metadata(entry.name) or not re.fullmatch(r'(?:r\.-?\d+\.-?\d+\.mca|c\.-?\d+\.-?\d+\.mcc)', entry.name):
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        raise RuntimeError('Non-regular Java region: ' + entry.path)
                    info = entry.stat(follow_symlinks=False)
                    name = (folder/entry.name).relative_to(world).as_posix()
                    files[name] = {'size': info.st_size, 'mtime_ns': info.st_mtime_ns}
    return files


def java_regions_changed(world: Path, export: str, *, map_only=False) -> bool:
    """Map and Bedrock have independent progress receipts."""
    root = world/'CinterForge'
    receipt_path = root/('JavaMapSourceFiles.json' if map_only else 'JavaSourceFiles.json')
    output = root/'Worlds'/export/(export + ('.pff' if map_only else '.mcworld'))
    try:
        receipt = json.loads(receipt_path.read_text('utf-8'))
        if receipt.get('source') != str(world.resolve()) or not output.is_file():
            return True
        if not map_only and receipt.get('archive') != export + '.mcworld':
            return True
        previous = receipt['files']
        if not isinstance(previous, dict):
            return True
    except (OSError, ValueError, TypeError, KeyError):
        return True
    current = java_region_inventory(world)
    previous_regions = {name: record for name, record in previous.items()
                        if Path(name).parent.name in ('region', 'entities') and
                        Path(name).suffix in ('.mca', '.mcc') and not is_filesystem_metadata(name)}
    return previous_regions != current


def viewer_html(name: str, dimensions=("Overworld",), folder=None, *, template_path: Path | None = None) -> str:
    # Native converter uses this exact packaged template to generate its HTML.
    template = (template_path if template_path is not None else
                Path(__file__).resolve().parents[1] / 'data/world-template.htm').read_text(encoding='utf-8')
    url = escape(quote(name, safe=''), quote=True)
    base = '../../Maps/' + escape(quote(folder or name, safe=''), quote=True)
    nav = ''.join(f'<a href="?dimension={dim.lower()}" data-dimension="{dim.lower()}" '
                  f'data-pff="{url}{"" if dim == "Overworld" else "%20" + dim}.pff" data-map-base="{base}/{dim}/">{dim}</a>'
                  for dim in ('Overworld', 'Nether', 'End') if dim in dimensions)
    return (template.replace('@WORLD_URL@', url)
                    .replace('@WORLD@', escape(name, quote=True))
                    .replace('@DIMENSIONS@', nav))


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


def validated_worlds(worlds_root: Path, *, only: str | None = None,
                     template_path: Path | None = None) -> dict[str, dict]:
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
        if is_filesystem_metadata(folder.name):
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
        expected = {name + suffix for suffix in REQUIRED_SUFFIXES} | {VIEWER, *ATLAS_ASSETS}
        dimensions = ['Overworld']
        for dim in ('Nether', 'End'):
            pair = {name + ' ' + dim + suffix for suffix in ('.pff', '.png')}
            if any((folder / p).exists() for p in pair):
                expected |= pair
                dimensions.append(dim)
        contents = [p for p in folder.iterdir()
                    if not (not p.is_symlink() and is_filesystem_metadata(p.name))]
        if {p.name for p in contents} != expected or any(not p.is_file() or p.is_symlink() for p in contents):
            raise RuntimeError(f'World deliverables incomplete or contain unexpected entries: {folder}; expected {sorted(expected)}')
        if any(p.stat().st_size == 0 for p in contents):
            raise RuntimeError(f'Empty world artifact in {folder}')
        with (folder / (name + '.png')).open('rb') as png:
            if png.read(8) != b'\x89PNG\r\n\x1a\n':
                raise RuntimeError(f'Invalid PNG thumbnail: {folder}')
        pff = inspect_pff(folder / (name + '.pff'))
        for dim in dimensions[1:]:
            inspect_pff(folder / (name + ' ' + dim + '.pff'))
            with (folder / (name + ' ' + dim + '.png')).open('rb') as png:
                if png.read(8) != b'\x89PNG\r\n\x1a\n':
                    raise RuntimeError(f'Invalid {dim} PNG thumbnail: {folder}')
        with ZipFile(folder / (name + '.mcworld')) as archive:
            members = {p.rstrip('/') for p in archive.namelist()}
            if not any(p.endswith('level.dat') for p in members) or not any(p.endswith('db/CURRENT') for p in members):
                raise RuntimeError(f'Invalid Bedrock archive contents: {folder}')
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f'Corrupt Bedrock archive entry {bad} in {folder}')
        html = (folder / (name + '.htm')).read_text(encoding='utf-8')
        if html != viewer_html(name, dimensions, worlds_root.parent.parent.name if worlds_root.parent.name == "CinterForge" else name,
                               template_path=template_path):
            raise RuntimeError(f'World HTML is stale or has incorrect download/map links: {folder}')
        files = {p.name: {'bytes': p.stat().st_size, 'sha256': sha256(p)} for p in contents}
        worlds[name] = {'files': files, 'map': pff, 'viewer': name + '.htm'}
    if not worlds:
        raise RuntimeError(f'No completed worlds to publish in {worlds_root}')
    return worlds


def prepare_web_output(source: Path, name: str, scratch: Path, *, public_name: str | None = None, atlas_only: bool = False) -> Path | None:
    """Export the existing packed map and its read-only viewer, never ZFY tiles."""
    public_name = public_name or name
    local = source / 'CinterForge'
    result = local / 'Worlds' / name
    maps = local / 'Maps' / source.name
    if not result.exists():
        return None  # Preserve publication of a Java save that has no map yet.
    if not result.is_dir() or not maps.is_dir():
        raise RuntimeError('Completed map unavailable; update the world before publishing')
    staged = scratch / 'WebOutput'
    staged.mkdir()
    def copy(path: Path, relative: Path | str):
        if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
            raise RuntimeError('Missing or linked web map asset: ' + str(path))
        target = staged / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    def write_json(path: Path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True), encoding='utf-8')
    dimensions = ['Overworld']
    for dim in ('Nether', 'End'):
        if any((result / (name + ' ' + dim + suffix)).exists() for suffix in ('.pff', '.png')):
            dimensions.append(dim)
    for dim in dimensions:
        stem = name if dim == 'Overworld' else name + ' ' + dim
        packed = result / (stem + '.pff')
        inspect_pff(packed)
        for suffix in ('.pff', '.png'):
            copy(result / (stem + suffix), public_name + ('' if dim == 'Overworld' else ' ' + dim) + suffix)
        base = Path('Maps') / source.name / dim
        # The final geometry and POIs are required for coordinates, searches and PiPs.
        for asset in ('LiveMap POIs.json', source.name + ' POIs.json'):
            copy(maps / dim / asset, base / asset)
        depth = maps / dim / (source.name + ' Zoomify') / 'Layers' / 'DepthY'
        if depth.is_dir():
            for path in sorted(depth.iterdir()):
                if re.fullmatch(r'r\.-?\d+\.-?\d+\.bin', path.name):
                    copy(path, base / 'DepthY' / path.name)
    # Keep the separate Bedrock export available for existing consumers.
    # The public Atlas download resolves the verified Java catalog entry instead.
    assets = Path(__file__).resolve().parents[1] / 'data'
    for asset in (VIEWER, *ATLAS_ASSETS):
        copy(assets / asset, asset)
    if not atlas_only:
        copy(result / (name + '.mcworld'), public_name + '.mcworld')
    # Optional soundtrack belongs to the save, not to the converter or map cache.
    # Always publish an explicit inventory: old CDN objects must not enable
    # a track that the author removed from a later publication.
    tracks = []
    for filename in ('Atlas.mp3', 'Updating.mp3'):
        track = local / 'Sounds' / filename
        if track.is_file() and track.stat().st_size:
            copy(track, Path('Sounds') / filename)
            tracks.append(filename)
    write_json(staged / 'Sounds/Tracks.json', {'tracks': tracks, 'updating': False})
    html = viewer_html(public_name, dimensions, source.name)
    # A CDN purge cannot invalidate a browser's cached script URL. Change the
    # public HTML reference whenever the actual viewer bytes change, without
    # adding another copy of the script to the world or R2.
    for script in (VIEWER, 'CinterForgeAtlas.js', 'CinterForgeAtlasEditor.js'):
        original = f'src="{script}"'
        if html.count(original) != 1:
            raise RuntimeError('Unexpected public Atlas script reference: ' + script)
        html = html.replace(original, f'src="{script}?v={sha256(staged / script)}"')
    html = html.replace('data-map-base="../../Maps/', 'data-map-base="Maps/').replace(
        '<canvas id="map"', '<canvas id="map" data-read-only="true"')
    # Resolve the current channel catalog at click time. The Atlas may be
    # uploaded before the verified Java package/catalog, so do not advertise
    # an unverified future ZIP. The native/local viewer remains unchanged.
    old_link = f'<a href="{escape(quote(public_name, safe=""), quote=True)}.mcworld" download>Download Minecraft world</a>'
    if html.count(old_link) != 1:
        raise RuntimeError('Unexpected public Atlas download control')
    html = html.replace(old_link, '<a href="../../catalog.json" data-java-world="' +
                        escape(public_name, quote=True) + '">Download complete Java save</a>')
    (staged / (public_name + '.htm')).write_text(html, encoding='utf-8')
    base = Path('Maps') / source.name
    # Snapshot existing data without calling the mutable local player/profile APIs.
    players_file = maps / 'MapPlayers.json'
    copy(players_file, base / 'MapPlayers.json')
    players = json.loads(players_file.read_text('utf-8'))['players']
    annotations = maps / 'MapAnnotations.json'
    if annotations.exists():
        copy(annotations, base / 'MapAnnotations.json')
    else:
        write_json(staged / base / 'MapAnnotations.json', {})
    write_json(staged / base / 'MapCapabilities.json', {'editable': False})
    for player in players:
        uuid = player['uuid']
        if not isinstance(uuid, str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', uuid):
            raise ValueError('Invalid player UUID in map inventory')
        profile = maps / 'Profiles' / (uuid + '.json')
        skin = maps / 'Profiles' / (uuid + '.png')
        record = {}
        if profile.is_file():
            if any(p.is_symlink() for p in (profile, *profile.parents)):
                raise RuntimeError('Linked map profile')
            record = json.loads(profile.read_text('utf-8'))
        skin_url = None
        if record.get('skin') and skin.is_file():
            copy(skin, base / 'Profiles' / skin.name)
            skin_url = 'Profiles/' + skin.name
        write_json(staged / base / 'Profiles' / profile.name,
                   {'name': record.get('name'), 'skin': skin_url})
    files = {p.relative_to(staged).as_posix(): {'bytes': p.stat().st_size, 'sha256': sha256(p)}
             for p in sorted(staged.rglob('*')) if p.is_file()}
    check_portable_paths(files)
    write_json(staged / 'AtlasManifest.json', {'schema': 'cinterforge.craftmaster.atlas.v1', 'files': files})
    if atlas_only:
        return staged  # Do not replace the previous full publication snapshot.
    output = local / 'Output'
    if output.is_symlink() or (output.exists() and not output.is_dir()):
        raise RuntimeError('Unsafe web Output directory')
    previous = scratch / 'PreviousOutput'
    if output.exists():
        output.rename(previous)
    try:
        staged.rename(output)
    except OSError:
        if previous.exists(): previous.rename(output)
        raise
    return output


def set_atlas_share_metadata(output: Path, name: str, base_url: str) -> dict[str, str]:
    """Describe the actual generated map for crawlers without running the viewer.

    The same output may be published to several channels; regenerate only the
    metadata for the selected channel and reseal its HTML in the Atlas manifest.
    The existing bounded Overworld thumbnail is the social image, not a second
    full-world render. All URLs are absolute, with a content-versioned image.
    """
    page_name = name + '.htm'
    image_name = name + '.png'
    page = output / page_name
    thumbnail = output / image_name
    with thumbnail.open('rb') as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR':
        raise RuntimeError('Invalid Atlas share thumbnail: ' + str(thumbnail))
    width, height = struct.unpack('>II', header[16:24])
    if not width or not height:
        raise RuntimeError('Empty Atlas share thumbnail: ' + str(thumbnail))
    page_url = base_url.rstrip('/') + '/' + quote(page_name, safe='')
    image_url = base_url.rstrip('/') + '/' + quote(image_name, safe='') + '?v=' + sha256(thumbnail)
    title = name + ' | CinterForge Atlas'
    description = 'Explore ' + name + ' in the interactive CinterForge Atlas.'
    alt = 'Overworld map of ' + name
    def meta(attribute: str, key: str, value: str) -> str:
        return f'<meta {attribute}="{key}" content="{escape(value, quote=True)}">'
    begin, end = '<!-- Atlas share metadata -->', '<!-- /Atlas share metadata -->'
    block = '\n'.join([begin,
        meta('name', 'description', description),
        meta('name', 'theme-color', '#b59a6c'),
        f'<link rel="canonical" href="{escape(page_url, quote=True)}">',
        *[meta('property', key, value) for key, value in (
            ('og:type', 'website'), ('og:site_name', 'CinterForge Atlas'),
            ('og:title', title), ('og:description', description), ('og:url', page_url),
            ('og:image', image_url), ('og:image:type', 'image/png'),
            ('og:image:width', str(width)), ('og:image:height', str(height)),
            ('og:image:alt', alt))],
        *[meta('name', key, value) for key, value in (
            ('twitter:card', 'summary_large_image'), ('twitter:title', title),
            ('twitter:description', description), ('twitter:image', image_url),
            ('twitter:image:alt', alt))], end])
    html = page.read_text('utf-8')
    if begin in html:
        if html.count(begin) != 1 or html.count(end) != 1:
            raise RuntimeError('Invalid existing Atlas share metadata')
        html = re.sub(re.escape(begin) + r'.*?' + re.escape(end) + r'\n?', '', html, flags=re.S)
    if html.count('</head>') != 1:
        raise RuntimeError('Unexpected Atlas HTML head')
    html = html.replace('</head>', block + '\n</head>')
    page.write_text(html, encoding='utf-8')
    manifest = output / 'AtlasManifest.json'
    document = json.loads(manifest.read_text('utf-8'))
    document['files'][page_name] = {'bytes': page.stat().st_size, 'sha256': sha256(page)}
    manifest.write_text(json.dumps(document, ensure_ascii=False, sort_keys=True), encoding='utf-8')
    return {page_name: page_url, image_name: image_url}


def upload_web_output(cfg: dict, prefix: str, output: Path, *, atlas_only: bool = False) -> None:
    """Publish this separate static site using the existing R2 transport."""
    from lifecycle import r2_transport as r2
    manifest = output / 'AtlasManifest.json'
    document = json.loads(manifest.read_text('utf-8'))
    remote = r2._list_remote(cfg, prefix)
    previous = {}
    if 'AtlasManifest.json' in remote:
        _, _, raw = r2._request(cfg, 'GET', key=prefix + '/AtlasManifest.json')
        old = json.loads(raw)
        if old.get('schema') == document['schema'] and isinstance(old.get('files'), dict):
            previous = old['files']
    if atlas_only:
        # Keep the existing compatibility download in place; never transfer it here.
        for rel, entry in previous.items():
            if (rel.endswith('.mcworld') and '/' not in rel and isinstance(entry, dict)
                    and remote.get(rel, {}).get('size') == entry.get('bytes')):
                document['files'][rel] = entry
        manifest.write_text(json.dumps(document, ensure_ascii=False, sort_keys=True), encoding='utf-8')
    for rel, entry in sorted(document['files'].items(), key=lambda pair: pair[0].endswith('.htm')):
        path = output / rel
        if previous.get(rel) == entry and remote.get(rel, {}).get('size') == entry['bytes']:
            continue
        r2._put_file(cfg, prefix + '/' + rel, path)
    r2._put_file(cfg, prefix + '/AtlasManifest.json', manifest)
    _, _, raw = r2._request(cfg, 'GET', key=prefix + '/AtlasManifest.json')
    if hashlib.sha256(raw).hexdigest() != sha256(manifest):
        raise RuntimeError('Atlas publication manifest verification failed')
    remote = r2._list_remote(cfg, prefix)
    if any(remote.get(rel, {}).get('size') != entry['bytes'] for rel, entry in document['files'].items()):
        raise RuntimeError('Atlas publication missing or incomplete web assets')


def package_java_world(source: Path, export: str, archive: Path, *, conversion_name: str | None = None, complete: bool = False) -> dict:
    """Snapshot the selected Java save, including all portable CraftMaster outputs.

    The internal manifest preserves exact file times and content hashes across OSes.
    Local session locks, host-path diagnostics and the Terminal serving cache are
    not portable world content. Never package the package itself.
    """
    from zipfile import ZIP_DEFLATED
    conversion_name = conversion_name or export
    if source.is_symlink():
        raise RuntimeError('Linked Java save')
    source = source.resolve(strict=True)
    local = source / 'CinterForge'
    if local.is_symlink() or not (source / 'level.dat').is_file() or (source / 'db').is_dir():
        raise RuntimeError('Not a safe Java save: ' + str(source))
    require_closed_java_save(source)
    manifest_name = 'CinterForge/PublishedPackage.json'
    def inventory():
        entries = {}
        for parent, dirs, names in os.walk(source, followlinks=False):
            folder = Path(parent)
            for name in dirs + names:
                if (folder / name).is_symlink():
                    raise RuntimeError('Linked world member: ' + str(folder / name))
            if folder == local:
                excluded = ('Diagnostics',) if complete else ('Bedrock', 'Diagnostics', 'Packs', 'Output', 'HostedAtlas')
                dirs[:] = [n for n in dirs if not n.startswith(('Publication-', 'HostedAtlas-')) and n not in excluded]
            for name in names:
                path = folder / name
                rel = path.relative_to(source).as_posix()
                if (rel in ('session.lock', manifest_name, 'CinterForge/JavaSourceFiles.json',
                            'CinterForge/InstalledPublication.json', 'CinterForge/Worlds.json',
                            'CinterForge/Players.json', 'CinterForge/DeploymentSync.json') or is_filesystem_metadata(rel) or
                        (rel.startswith('CinterForge/') and
                        name.endswith(' Map State.txt'))):
                    continue
                st = path.stat()
                if not stat.S_ISREG(st.st_mode):
                    raise RuntimeError('Nonregular world member: ' + rel)
                entries[rel] = (st.st_size, st.st_mtime_ns)
        return entries
    files = inventory()
    check_portable_paths(files)
    if sum(v[0] for v in files.values()) > 64 * 1024**3:
        raise RuntimeError('Java world exceeds 64 GiB package limit')
    if not any(n.endswith('.mca') and not n.startswith('CinterForge/') for n in files):
        raise RuntimeError('Java world has no region data')
    records = {}
    total_bytes = sum(v[0] for v in files.values()); done_bytes = 0; last_report = 0.0
    print(f'[CraftMaster] Packaging {len(files):,} files, {total_bytes:,} source bytes', flush=True)
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED, compresslevel=1, allowZip64=True) as bundle:
        for i, (rel, (size, mtime)) in enumerate(sorted(files.items())):
            path = source / rel
            safe_member(rel)
            # Hash the exact bytes written to the archive, not a second read.
            digest = hashlib.sha256()
            import io
            if complete and rel.startswith('CinterForge/Bedrock/') and rel.endswith('/cinter-craftmaster-world.json'):
                doc=json.loads(path.read_text('utf-8'))
                if doc.get('schema')!='cinterforge.terminal.craftmaster-world.v1' or doc.get('source')!=str(source):
                    raise RuntimeError('Unowned playable Bedrock save: '+rel)
                doc['source']='.'
                payload=json.dumps(doc,sort_keys=True).encode('utf-8'); size=len(payload)
                stream=io.BytesIO(payload)
            else: stream=path.open('rb')
            with stream as inp, bundle.open(rel, 'w', force_zip64=True) as out:
                for chunk in iter(lambda: inp.read(1024 * 1024), b''):
                    digest.update(chunk)
                    out.write(chunk)
                    done_bytes += len(chunk)
                    if time.monotonic() - last_report >= 5:
                        print(f'[CraftMaster] Packaging {i+1}/{len(files)} files: {done_bytes:,}/{total_bytes:,} bytes ({100*done_bytes/max(total_bytes,1):.1f}%)', flush=True)
                        last_report = time.monotonic()
            records[rel] = {'bytes': size, 'mtime_ns': mtime, 'sha256': digest.hexdigest()}
            if i % 1000 == 0:
                print(f'[CraftMaster] Packaging {i+1}/{len(files)} files', flush=True)
        if files != inventory():
            raise RuntimeError('Java save or CraftMaster output changed during publication; quit Minecraft and retry')
        manifest_info = ZipInfo(manifest_name)
        manifest_info.compress_type = ZIP_DEFLATED
        manifest = {'schema': 'cinterforge.craftmaster.java-package.v1',
                    'folder': source.name, 'world': export, 'files': records}
        if complete: manifest['complete']=True
        # Transport the real conversion snapshot, not the current Java inventory.
        # Omit the publisher's absolute path and never manufacture freshness.
        receipt = local / 'JavaSourceFiles.json'
        if receipt.is_file() and ('CinterForge/Worlds/' + conversion_name + '/' + conversion_name + '.mcworld') in records:
            try:
                stored = json.loads(receipt.read_text('utf-8'))
                if (stored.get('schema') == 'cinterforge.craftmaster.java-source-files.v1' and
                        stored.get('source') == str(source) and stored.get('archive') == conversion_name + '.mcworld'):
                    snapshot = {k:v for k,v in stored['files'].items() if k != 'session.lock'}
                    manifest['conversion_files'] = checked_conversion_files(snapshot)
                    if conversion_name != export:
                        manifest['conversion_export'] = conversion_name
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                # A missing/invalid receipt does not prevent publishing the save.
                pass
        bundle.writestr(manifest_info, json.dumps(manifest, sort_keys=True))
    print(f'[CraftMaster] Packaging complete: {done_bytes:,}/{total_bytes:,} source bytes; ZIP {archive.stat().st_size:,} bytes', flush=True)
    if archive.stat().st_size > 32 * 1024**3:
        raise RuntimeError('Java world exceeds 32 GiB compressed package limit')
    return {'sha256': sha256(archive), 'bytes': archive.stat().st_size, **({'complete':True} if complete else {})}


PACKAGE_MANIFEST = 'CinterForge/PublishedPackage.json'
INSTALL_RECEIPT = 'CinterForge/InstalledPublication.json'


def safe_member(name: str) -> PurePosixPath:
    """Portable relative file path, including Windows filesystem restrictions."""
    if not isinstance(name, str) or not name or '\\' in name:
        raise ValueError('Unsafe package path: ' + repr(name))
    parts = name.split('/')
    for part in parts:
        if (not part or part in ('.', '..') or part[-1] in ' .' or
                re.search(r'[\\/:*?"<>|\x00-\x1f]', part) or
                part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',
                    *(f'COM{i}' for i in range(1,10)), *(f'LPT{i}' for i in range(1,10))}):
            raise ValueError('Unsafe package path: ' + repr(name))
    return PurePosixPath(name)


def check_portable_paths(names) -> None:
    seen = {}
    for name in names:
        parts = safe_member(name).parts
        for end in range(1, len(parts)+1):
            path = '/'.join(parts[:end])
            key = path.casefold()
            if key in seen and seen[key] != path:
                raise ValueError('Case-colliding world members: ' + path)
            seen[key] = path


def checked_conversion_files(snapshot: dict) -> dict:
    if not isinstance(snapshot, dict) or 'level.dat' not in snapshot:
        raise ValueError('Invalid conversion source inventory')
    for rel, record in snapshot.items():
        safe_member(rel)
        if (rel == 'session.lock' or rel.startswith('CinterForge/') or
                not isinstance(record, dict) or set(record) != {'size', 'mtime_ns'} or
                any(type(record[k]) is not int or record[k] < 0 for k in ('size', 'mtime_ns'))):
            raise ValueError('Invalid conversion source record: ' + rel)
    return snapshot


def catalog_entries(document: dict) -> dict:
    if (not isinstance(document, dict) or
            document.get('schema') != 'cinterforge.craftmaster.java-catalog.v1' or
            not isinstance(document.get('worlds'), dict)):
        raise ValueError('Invalid Java world catalog')
    entries = document['worlds']
    folders = set()
    names = set()
    for name, entry in entries.items():
        if not isinstance(entry, dict):
            raise ValueError('Invalid Java world catalog entry')
        folder = entry.get('folder')
        if len(safe_member(name).parts) != 1 or len(safe_member(folder).parts) != 1:
            raise ValueError('Expected simple world names')
        digest = entry.get('sha256')
        size = entry.get('bytes')
        if (not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or
                entry.get('archive') != digest + '.zip' or type(size) is not int or
                not 0 < size <= 32 * 1024**3 or folder.casefold() in folders or name.casefold() in names):
            raise ValueError('Invalid or duplicate Java world catalog entry: ' + name)
        folders.add(folder.casefold())
        names.add(name.casefold())
    return entries


PUBLIC_WORLD_ORIGIN = 'https://cinterforge.ucreg.io/'


def public_request(url: str) -> urllib.request.Request:
    # Identify the application explicitly, consistently for Setup and Publish.
    return urllib.request.Request(url, headers={'User-Agent': 'CinterForgeCraftMaster/0.2',
                                               'Cache-Control': 'no-cache', 'Accept': '*/*'})


def public_http_error(error: urllib.error.HTTPError, url: str) -> str:
    headers = error.headers or {}
    return (f'Public CDN GET failed HTTP {error.code}: {url}; '
            f'CF-Ray={headers.get("CF-Ray", "unavailable")}, '
            f'CF-Mitigated={headers.get("CF-Mitigated", "unavailable")}')


def public_world_prefix(channel: str) -> str:
    if channel not in ('beta', 'release'):
        raise ValueError('Public world channel must be beta or release')
    return 'CinterForgeCraftMaster/Worlds' + ('/beta' if channel == 'beta' else '')


def fetch_public_catalog(channel: str, *, timeout=90) -> dict:
    """The same public catalog is used by Setup and installed Terminal."""
    key = public_world_prefix(channel) + '/catalog.json'
    request = public_request(PUBLIC_WORLD_ORIGIN + key)
    with urllib.request.urlopen(request, timeout=timeout) as stream:
        raw = stream.read(4*1024**2+1)
    if len(raw) > 4*1024**2:
        raise RuntimeError('Oversized Java world catalog')
    return catalog_entries(json.loads(raw))


def publication_status(source: Path, approved: dict, *, default_channel='beta') -> dict:
    """Compare the current public catalog with the installed revision, not file dates."""
    receipt=source/INSTALL_RECEIPT
    if receipt.is_symlink() or receipt.parent.is_symlink(): raise RuntimeError('Unsafe publication receipt')
    prior=json.loads(receipt.read_text('utf-8')) if receipt.is_file() else {}
    channel=prior.get('channel') if prior.get('channel') in ('beta','release') else default_channel
    if channel not in approved['channels']: channel=next((c for c in ('beta','release') if c in approved['channels']),None)
    if not channel: return {'status':'unavailable','message':'No public channel for this world.'}
    entries=fetch_public_catalog(channel,timeout=15)
    entry=entries.get(approved['name'])
    if not entry or entry['folder']!=source.name: return {'status':'unavailable','message':'No matching published world in '+channel+'.'}
    if prior.get('sha256')==entry['sha256']: return {'status':'current'}
    # Existing installer refuses untracked saves or changed Java content; do not offer destructive replacement.
    try: installed_world_current(source,entry)
    except RuntimeError as error: return {'status':'conflict','message':str(error),'channel':channel,'revision':entry['sha256']}
    return {'status':'update','channel':channel,'revision':entry['sha256'],'entry':entry,'name':approved['name']}


def install_public_worlds(saves: Path, channel: str, *, name: str | None = None,
                          expected_sha256: str | None = None, list_only: bool = False,
                          optional: bool = False, report=print) -> None:
    """Owner public catalog selection shared by source and published consumers."""
    from urllib.error import HTTPError
    if expected_sha256 is not None and (name is None or not re.fullmatch(r'[0-9a-f]{64}', expected_sha256)):
        raise ValueError('A pinned world requires an exact name and lowercase SHA-256')
    if name is not None:
        optional = False
    try:
        entries = fetch_public_catalog(channel)
    except HTTPError as error:
        if optional and error.code in (403, 404):
            report(f'Published Java world catalog unavailable (HTTP {error.code}) in {channel}; use explicit setup worlds to retry')
            return
        raise
    return install_catalog_selection(saves, entries, channel, name=name, expected_sha256=expected_sha256,
                                     list_only=list_only, optional=optional, report=report)


def install_catalog_selection(saves: Path, entries: dict, channel: str, *, name: str | None = None,
                              expected_sha256: str | None = None, list_only: bool = False,
                              optional: bool = False, report=print, download=None) -> None:
    """Shared owner selection/preservation rules for public and private catalogs."""
    if expected_sha256 is not None and (name is None or not re.fullmatch(r'[0-9a-f]{64}', expected_sha256)):
        raise ValueError('A pinned world requires an exact name and lowercase SHA-256')
    if name is not None:
        optional = False
        if name not in entries:
            raise RuntimeError('World not in ' + channel + ' catalog: ' + name)
        entry = entries[name]
        if expected_sha256 is not None and entry['sha256'] != expected_sha256:
            raise RuntimeError('Published world revision differs from requested SHA-256: ' + name)
        entries = {name: entry}
    conflicts = []
    for world_name, entry in sorted(entries.items()):
        report(f'{channel}: {world_name} — {entry["folder"]} ({entry["bytes"]:,} bytes)')
        if list_only:
            continue
        def fetch(archive):
            download(world_name, entry, archive)
        try:
            install_catalog_world(saves, world_name, entry, channel, report=report,
                                  download=fetch if download is not None else None)
        except RuntimeError as error:
            if name is not None or not str(error).startswith('Preserving '):
                raise
            report(str(error))
            conflicts.append(world_name)
    if conflicts and not optional:
        raise RuntimeError('Local saves preserved; not updated: ' + ', '.join(conflicts))


def download_public_package(channel: str, name: str, entry: dict, archive: Path, report) -> None:
    catalog_entries({'schema':'cinterforge.craftmaster.java-catalog.v1', 'worlds':{name:entry}})
    key = public_world_prefix(channel) + '/' + name + '/' + entry['archive']
    url = PUBLIC_WORLD_ORIGIN + quote(key, safe='/')
    total = 0
    last_report = time.monotonic()
    report(f'Downloading {channel} Java world {name}: {entry["bytes"]:,} bytes')
    with urllib.request.urlopen(public_request(url), timeout=90) as stream, archive.open('xb') as out:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            total += len(chunk)
            if total > entry['bytes']:
                raise RuntimeError('Oversized published Java world: ' + name)
            out.write(chunk)
            if time.monotonic() - last_report >= 5:
                report(f'Downloading {name}: {total:,}/{entry["bytes"]:,} bytes ({100*total/entry["bytes"]:.1f}%)')
                last_report = time.monotonic()
    if total != entry['bytes']:
        raise RuntimeError('Incomplete published Java world: ' + name)
    report(f'Downloaded {name}: {total:,} bytes; verifying package')


def install_catalog_world(saves: Path, name: str, entry: dict, channel: str, *, report, download=None) -> Path:
    """Shared installer; runtime never imports the private publisher or lifecycle driver."""
    catalog_entries({'schema':'cinterforge.craftmaster.java-catalog.v1', 'worlds':{name:entry}})
    if saves.is_symlink() or any(p.name.casefold() == 'builds' for p in (saves.resolve(), *saves.resolve().parents)):
        raise RuntimeError('Unsafe Java saves root: ' + str(saves))
    destination = saves / entry['folder']
    adopt_exact_local = channel == 'beta'
    if installed_world_current(destination, entry, allow_exact_local=adopt_exact_local):
        report('Reusing installed ' + channel + ' Java world: ' + name)
        return destination
    if destination.exists():
        require_closed_java_save(destination)
    saves.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='CinterForge-Download-', dir=saves) as tmp:
        archive = Path(tmp) / entry['archive']
        if download is None:
            download_public_package(channel, name, entry, archive, report)
        else:
            download(archive)
        result = install_java_package(archive, saves, name, entry, channel, report=report)
    report('Installed ' + channel + ' Java world: ' + str(result))
    return result


def java_content_hashes(source: Path) -> dict:
    """Compare authored Java data, not disposable generated data or session locks."""
    files = {}
    for parent, dirs, names in os.walk(source, followlinks=False):
        root = Path(parent)
        if root == source:
            dirs[:] = [n for n in dirs if n != 'CinterForge']
        for name in dirs + names:
            if (root / name).is_symlink():
                raise RuntimeError('Linked Java world member: ' + str(root / name))
        for name in names:
            path = root / name
            rel = path.relative_to(source).as_posix()
            if rel == 'session.lock' or is_filesystem_metadata(rel):
                continue
            if not path.is_file():
                raise RuntimeError('Nonregular Java world member: ' + rel)
            files[rel] = sha256(path)
    return files


def installed_world_current(destination: Path, entry: dict, *, allow_exact_local: bool = False) -> bool:
    receipt = destination / INSTALL_RECEIPT
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise RuntimeError('Unsafe Java saves destination: ' + str(destination))
    if not destination.exists():
        return False
    if (destination / 'CinterForge').is_symlink() or receipt.is_symlink():
        raise RuntimeError('Linked Java publication receipt: ' + str(destination))
    if not receipt.is_file():
        if allow_exact_local and not receipt.exists():
            # The caller may now verify the complete downloaded publication
            # against this save. This is NOT permission to replace it.
            return False
        raise RuntimeError('Preserving existing local Java save (not installed by publication): ' + str(destination))
    prior = json.loads(receipt.read_text('utf-8'))
    if (prior.get('schema') != 'cinterforge.craftmaster.java-install.v1' or
            prior.get('folder') != destination.name or not isinstance(prior.get('java_files'), dict)):
        raise RuntimeError('Unverified Java publication receipt: ' + str(destination))
    if prior.get('sha256') == entry['sha256']:
        return True  # Never reset a locally played copy merely because Setup is repeated.
    if java_content_hashes(destination) != prior['java_files']:
        raise RuntimeError('Preserving locally modified Java save: ' + str(destination))
    return False


def install_java_package(archive: Path, saves: Path, name: str, entry: dict, channel: str, *, report=None) -> Path:
    """Verify an exact package, then atomically install without losing authored saves."""
    catalog_entries({'schema':'cinterforge.craftmaster.java-catalog.v1', 'worlds':{name:entry}})
    destination = saves / entry['folder']
    complete = entry.get('complete') is True
    if saves.is_dir() and any(p.name.casefold() == destination.name.casefold() and p.name != destination.name for p in saves.iterdir()):
        raise RuntimeError('Preserving case-conflicting Java save: ' + str(destination))
    adopt_exact_local = channel == 'beta'
    if installed_world_current(destination, entry, allow_exact_local=adopt_exact_local):
        return destination
    if archive.stat().st_size != entry['bytes'] or sha256(archive) != entry['sha256']:
        raise RuntimeError('Java package checksum or length mismatch: ' + name)
    saves.mkdir(parents=True, exist_ok=True)
    if saves.is_symlink():
        raise RuntimeError('Linked Java saves root')
    with tempfile.TemporaryDirectory(prefix='CinterForge-Install-', dir=saves) as temp:
        pending = Path(temp) / 'save'
        pending.mkdir()
        with ZipFile(archive) as bundle:
            infos = bundle.infolist()
            members = {}
            folded = set()
            total = 0
            for info in infos:
                rel = info.filename
                safe_member(rel)
                if rel.startswith(('CinterForge/Diagnostics/', 'CinterForge/Publication-')) or (not complete and rel.startswith(('CinterForge/Packs/', 'CinterForge/Bedrock/'))):
                    raise RuntimeError('Nonportable local CinterForge member: ' + rel)
                kind = stat.S_IFMT(info.external_attr >> 16)
                if info.is_dir() or kind not in (0, stat.S_IFREG) or rel.casefold() in folded:
                    raise RuntimeError('Unsafe or duplicate Java package member: ' + rel)
                folded.add(rel.casefold())
                members[rel] = info
                total += info.file_size
                if total > 64 * 1024**3:
                    raise RuntimeError('Java package exceeds extraction limit')
            check_portable_paths(members)
            if PACKAGE_MANIFEST not in members or members[PACKAGE_MANIFEST].file_size > 128 * 1024**2:
                raise RuntimeError('Missing or oversized Java package manifest')
            manifest = json.loads(bundle.read(PACKAGE_MANIFEST))
            records = manifest.get('files')
            if (manifest.get('schema') != 'cinterforge.craftmaster.java-package.v1' or
                    manifest.get('folder') != destination.name or manifest.get('world') != name or
                    (manifest.get('complete') is True) != complete or
                    not isinstance(records, dict) or set(records) != set(members) - {PACKAGE_MANIFEST} or
                    'level.dat' not in records or 'session.lock' in records or INSTALL_RECEIPT in records):
                raise RuntimeError('Java package manifest mismatch')
            done_bytes = 0; last_progress = 0.0
            def install_progress(message):
                if report is None: print('[CraftMaster] ' + message, flush=True)
                else: report(message)
            install_progress(f'Installing {name}: {len(records):,} files, {sum(members[r].file_size for r in records):,} bytes')
            source_bytes = sum(members[r].file_size for r in records)
            for index, (rel, record) in enumerate(records.items()):
                info = members[rel]
                if (not isinstance(record, dict) or record.get('bytes') != info.file_size or
                        not isinstance(record.get('sha256'), str) or
                        not re.fullmatch(r'[0-9a-f]{64}', record['sha256']) or
                        type(record.get('mtime_ns')) is not int or record['mtime_ns'] < 0):
                    raise RuntimeError('Invalid Java package manifest record: ' + rel)
                target = pending.joinpath(*safe_member(rel).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with bundle.open(info) as inp, target.open('xb') as out:
                    for chunk in iter(lambda: inp.read(1024*1024), b''):
                        digest.update(chunk)
                        out.write(chunk)
                        done_bytes += len(chunk)
                        if time.monotonic() - last_progress >= 5:
                            install_progress(f'Installing {name}: {index+1}/{len(records)} files, {done_bytes:,}/{source_bytes:,} bytes ({100*done_bytes/max(source_bytes,1):.1f}%)')
                            last_progress = time.monotonic()
                if digest.hexdigest() != record['sha256'] or target.stat().st_size != record['bytes']:
                    raise RuntimeError('Java member verification failed: ' + rel)
                os.utime(target, ns=(record['mtime_ns'], record['mtime_ns']))
                if index % 1000 == 0:
                    message = f'Installing {name}: {index+1}/{len(records)} files'
                    if report is None:
                        print('[CraftMaster] ' + message, flush=True)
                    else:
                        report(message)
            install_progress(f'Extraction complete: {done_bytes:,}/{source_bytes:,} bytes; world files verified')
        if (pending / 'db').exists() or not any(p.endswith('.mca') and not p.startswith('CinterForge/') for p in records):
            raise RuntimeError('Package does not contain a Java world')
        # A published save may contain no conversion, or an older conversion.
        # Rebase only the actual conversion snapshot, adjusting filesystem time
        # precision for files whose published metadata still matches that snapshot.
        (pending / 'CinterForge').mkdir(exist_ok=True)
        snapshot = manifest.get('conversion_files')
        conversion_name = manifest.get('conversion_export', name)
        if (not isinstance(conversion_name, str) or len(safe_member(conversion_name).parts) != 1 or
                conversion_name not in (name, destination.name)):
            raise RuntimeError('Invalid packaged conversion export name')
        archive_name = conversion_name + '.mcworld'
        if snapshot is not None:
            files = checked_conversion_files(snapshot)
            if ('CinterForge/Worlds/' + conversion_name + '/' + archive_name) not in records:
                raise RuntimeError('Conversion receipt has no corresponding Bedrock archive')
            for rel, old in files.items():
                record = records.get(rel)
                if record and old == {'size': record['bytes'], 'mtime_ns': record['mtime_ns']}:
                    st = (pending / rel).stat()
                    files[rel] = {'size': st.st_size, 'mtime_ns': st.st_mtime_ns}
            (pending / 'CinterForge/JavaSourceFiles.json').write_text(json.dumps({
                'schema':'cinterforge.craftmaster.java-source-files.v1',
                'source':str(destination.resolve()), 'archive':archive_name, 'files':files
            }, sort_keys=True), encoding='utf-8')
        if complete:
            for marker in (pending/'CinterForge/Bedrock').glob('*/cinter-craftmaster-world.json'):
                doc=json.loads(marker.read_text('utf-8'))
                if doc.get('schema')!='cinterforge.terminal.craftmaster-world.v1' or doc.get('source')!='.':
                    raise RuntimeError('Invalid portable Bedrock ownership receipt')
                doc['source']=str(destination.resolve()); marker.write_text(json.dumps(doc,sort_keys=True),'utf-8')
        (pending / PACKAGE_MANIFEST).write_text(json.dumps(manifest, sort_keys=True), encoding='utf-8')
        (pending / INSTALL_RECEIPT).write_text(json.dumps({'schema':'cinterforge.craftmaster.java-install.v1',
            'folder':destination.name, 'world':name, 'channel':channel, 'sha256':entry['sha256'],
            'java_files':{p:r['sha256'] for p,r in records.items() if not p.startswith('CinterForge/')}}, sort_keys=True), encoding='utf-8')
        # Recheck immediately before swapping: a save may have changed during download/extraction.
        if installed_world_current(destination, entry, allow_exact_local=adopt_exact_local):
            return destination
        if adopt_exact_local and destination.exists() and not (destination / INSTALL_RECEIPT).exists():
            # On the publisher's machine this may be the exact numbered save
            # that supplied the beta package. Adopt only identical published
            # bytes. Preserve all local data, including existing Bedrock play.
            require_closed_java_save(destination)
            published_java = {p:r['sha256'] for p,r in records.items() if not p.startswith('CinterForge/')}
            if java_content_hashes(destination) != published_java:
                raise RuntimeError('Preserving local Java save: Java save differs from beta publication: ' + str(destination))
            for rel, record in records.items():
                if not rel.startswith('CinterForge/'):
                    continue
                existing = destination.joinpath(*safe_member(rel).parts)
                if (any(p.is_symlink() for p in (existing, *existing.parents)) or
                        not existing.is_file() or existing.stat().st_size != record['bytes'] or
                        sha256(existing) != record['sha256']):
                    raise RuntimeError('Preserving local Java save: published artifact differs or is missing: ' + str(existing))
            # Manifest first, install receipt last. Both are copied from the
            # canonical verifier above, not synthesized from a partial cache.
            require_closed_java_save(destination)
            local_manifest = destination / PACKAGE_MANIFEST
            if local_manifest.is_symlink() or (local_manifest.exists() and
                    (not local_manifest.is_file() or json.loads(local_manifest.read_text('utf-8')) != manifest)):
                raise RuntimeError('Preserving existing local Java package manifest: ' + str(local_manifest))
            local_receipt = destination / INSTALL_RECEIPT
            if local_receipt.exists() or local_receipt.is_symlink():
                if installed_world_current(destination, entry):
                    return destination
                raise RuntimeError('Java install receipt changed during verification')
            os.replace(pending / PACKAGE_MANIFEST, local_manifest)
            os.replace(pending / INSTALL_RECEIPT, local_receipt)
            message = 'Verified existing local beta Java world; retained save in place: ' + str(destination)
            (report or print)(message)
            return destination
        # Terminal's local pack selection/downloads, diagnostics and serving cache
        # are not publisher-owned data. Preserve them during an offline update.
        for name in (('Diagnostics',) if complete else ('Packs', 'Diagnostics', 'Bedrock')):
            existing = destination / 'CinterForge' / name
            if existing.is_symlink():
                raise RuntimeError('Linked local CinterForge data: ' + str(existing))
            if existing.is_dir():
                if any(p.is_symlink() for p in existing.rglob('*')):
                    raise RuntimeError('Linked local CinterForge member: ' + str(existing))
                shutil.copytree(existing, pending / 'CinterForge' / name)
        if destination.exists() and not complete:
            rel = 'CinterForge/Maps/' + destination.name + '/MapAnnotations.json'
            annotations = destination / rel
            if any(p.is_symlink() for p in (annotations, annotations.parent, annotations.parent.parent)):
                raise RuntimeError('Linked local map annotations')
            if annotations.is_file():
                previous = destination / PACKAGE_MANIFEST
                old_hash = None
                if previous.is_file() and not previous.is_symlink():
                    old_hash = json.loads(previous.read_text('utf-8')).get('files', {}).get(rel, {}).get('sha256')
                if old_hash != sha256(annotations):
                    target = pending / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(annotations, target)
        import uuid
        backup_root = saves / ('CinterForge-Previous-' + uuid.uuid4().hex)
        backup = backup_root / destination.name
        if destination.exists():
            require_closed_java_save(destination)
            if installed_world_current(destination, entry):
                return destination
            backup_root.mkdir()
            destination.rename(backup)
        try:
            pending.rename(destination)
        except BaseException:
            if backup.exists():
                backup.rename(destination)
                backup_root.rmdir()
            raise
        if backup.exists():
            if complete:
                (report or print)('Previous complete world retained at '+str(backup))
            else: shutil.rmtree(backup_root)
    return destination


def require_closed_java_save(source: Path) -> None:
    """Check Java's OS session lock without changing the save."""
    lock = source / 'session.lock'
    if lock.is_symlink():
        raise RuntimeError('Linked Minecraft session lock')
    if not lock.exists():
        return
    with lock.open('r+b') as handle:
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError('Quit Minecraft before updating ' + source.name) from error


def extract_regular_zip(archive, dest, report, *, limit=64*1024**3, ignore_metadata=False):
    def progress(label, done, total):
        return f"{label}: {done:,}/{total:,} bytes ({100*done/max(total,1):.1f}%)"
    with ZipFile(archive) as package:
        infos = package.infolist()
        if ignore_metadata:
            payload = []
            for info in infos:
                name = info.filename.rstrip('/') if info.is_dir() else info.filename
                safe_member(name)
                kind = stat.S_IFMT(info.external_attr >> 16)
                if is_filesystem_metadata(name):
                    if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                        raise RuntimeError('Unsafe deployment ZIP member')
                    continue
                payload.append(info)
            infos = payload
        names = [info.filename for info in infos]
        check_portable_paths(names)
        if len({n.casefold() for n in names}) != len(names): raise RuntimeError('Duplicate deployment members')
        total=sum(i.file_size for i in infos)
        if total>limit: raise RuntimeError('Deployment extraction exceeds limit')
        for info in infos:
            safe_member(info.filename)
            if info.is_dir() or stat.S_IFMT(info.external_attr>>16) not in (0,stat.S_IFREG):
                raise RuntimeError('Unsafe deployment ZIP member')
        done=0; last=0
        for index,info in enumerate(infos,1):
            path=dest.joinpath(*safe_member(info.filename).parts); path.parent.mkdir(parents=True,exist_ok=True)
            with package.open(info) as src,path.open('xb') as dst:
                for chunk in iter(lambda:src.read(1024*1024),b''):
                    dst.write(chunk); done+=len(chunk)
                    if time.monotonic()-last>=5:
                        report(progress(f'Extracting {index}/{len(infos)} files',done,total)); last=time.monotonic()
            path.chmod(0o755 if info.external_attr>>16 & 0o111 else 0o644)
        report(progress('Extraction complete',done,total))

