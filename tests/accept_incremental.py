#!/usr/bin/env python3
"""Real Java-region incremental acceptance using two regions from atest.zip.

Tests initial conversion, clean reuse, one changed Java region, and removal.
Never modifies the source fixture or a user's Minecraft save. Every conversion
uses the production native CLI and opens/updates a real Bedrock LevelDB.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import zlib
import subprocess
import sys
import zipfile
from pathlib import Path

REGIONS = ('r.-2.1.mca', 'r.-2.2.mca')


def digest(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    with path.open('rb') as src:
        for block in iter(lambda: src.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest(), path.stat().st_mtime_ns


def require(condition: bool, explanation: str) -> None:
    if not condition:
        raise RuntimeError(explanation)


def png_alpha(path: Path) -> tuple[int, int, bytes]:
    """Read the native writer's non-interlaced, unfiltered RGBA PNG."""
    png = path.read_bytes()
    require(png[:8] == b'\x89PNG\r\n\x1a\n', 'Not a PNG: ' + str(path))
    width, height, depth, color, compression, filt, interlace = struct.unpack_from('>IIBBBBB', png, 16)
    require((depth, color, compression, filt, interlace) == (8, 6, 0, 0, 0),
            'Expected RGBA map PNG: ' + str(path))
    offset, compressed = 8, bytearray()
    while offset < len(png):
        size, kind = struct.unpack_from('>I4s', png, offset)
        if kind == b'IDAT':
            compressed.extend(png[offset+8:offset+8+size])
        offset += size + 12
    raw = zlib.decompress(compressed)
    stride = width * 4 + 1
    require(len(raw) == height * stride and all(raw[y*stride] == 0 for y in range(height)),
            'Native PNG filter/size unexpectedly changed: ' + str(path))
    return width, height, b''.join(raw[y*stride+4:(y+1)*stride:4] for y in range(height))


def run_native(cli: Path, world: Path, output: Path, data: Path, stage: str,
               *, trace_export: bool = False, map_only: bool = False) -> str:
    command = [str(cli), 'convert', '--world', str(world), '--data-dir', str(data),
               '--output-root', str(output), '--dimensions', 'all', '--no-open']
    if map_only:
        command.append('--map-only')
    print('[INCREMENTAL] START ' + stage + ': ' + ' '.join(command), flush=True)
    log_file = output / 'Test' / ('incremental-' + stage + '.log')
    log_file.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    env = dict(os.environ, CINTER_CRAFTMASTER_TRACE_EXPORT="1" if trace_export else "0")
    with log_file.open('w', encoding='utf-8') as log:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, bufsize=1, env=env) as proc:
            assert proc.stdout is not None
            for line in proc.stdout:
                lines.append(line)
                log.write(line)
                print(line, end='', flush=True)
            code = proc.wait()
    require(code == 0, stage + ' native converter failed rc=' + str(code) +
            ' log=' + str(log_file))
    print('[INCREMENTAL] PASS ' + stage, flush=True)
    return ''.join(lines)


def check_artifacts(output: Path) -> dict[str, tuple[str, int]]:
    world = output / 'Worlds' / 'atest'
    required = [world / ('atest' + ext) for ext in ('.mcworld', '.pff', '.png', '.htm')]
    required.extend(world / asset for asset in ('zoomify-viewer.min.js', 'CinterForgeAtlas.js', 'TownNames.json'))
    for path in required:
        require(path.is_file() and path.stat().st_size > 0, 'Missing final artifact: ' + str(path))
    with zipfile.ZipFile(world / 'atest.mcworld') as z:
        require(z.testzip() is None, 'Corrupt packaged Bedrock world')
        require({'level.dat', 'db/CURRENT'} <= set(z.namelist()), 'Missing Bedrock contents')
        require(any(n.startswith('db/') and n.endswith(('.ldb', '.sst', '.log')) and
                    z.getinfo(n).file_size > 0 for n in z.namelist()),
                'Missing nonempty exported Bedrock LevelDB')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lifecycle.world_artifacts import validated_worlds
    require('atest' in validated_worlds(output / 'Worlds'), 'World publisher rejected output')
    return {path.name: digest(path) for path in required}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cli', required=True, type=Path)
    ap.add_argument('--fixture', required=True, type=Path)
    ap.add_argument('--acceptance-root', required=True, type=Path)
    ap.add_argument('--data-dir', required=True, type=Path)
    args = ap.parse_args()
    require(args.cli.is_file() and args.fixture.is_file(), 'Missing native executable or real fixture')
    root = args.acceptance_root
    case = root / 'IncrementalAcceptance'
    # The test owns this entire output tree; no persistent user data lives here.
    if case.exists():
        shutil.rmtree(case)
    case.mkdir(parents=True)
    world = case / 'Inputs' / 'atest'
    output = world / 'CinterForge'
    region = world / 'region'
    region.mkdir(parents=True)
    with zipfile.ZipFile(args.fixture) as z:
        for entry in ('atest/level.dat',) + tuple('atest/dimensions/minecraft/overworld/region/' + r for r in REGIONS):
            require(entry in z.namelist(), 'Real fixture is missing ' + entry)
            with z.open(entry) as source, (world / ('level.dat' if entry.endswith('level.dat') else 'region/' + Path(entry).name)).open('wb') as dest:
                shutil.copyfileobj(source, dest)
    input_hashes = {p.name: digest(p)[0] for p in (world / 'level.dat', *(region / r for r in REGIONS))}
    # Editors leave zero-byte .mca placeholders, often at coordinates outside
    # the real world. They must not grow map bounds or become fake chunks.
    placeholder = region / 'r.50.50.mca'
    placeholder.touch()

    baseline = run_native(args.cli, world, output, args.data_dir, 'baseline')
    require('Bedrock export trace' not in baseline and
            'WriteChunkFromJavaChunk:' not in baseline,
            'Normal conversion emitted verbose palette or chunk diagnostics')
    require('STREAM regions=2' in baseline and 'Skipped 1 zero-byte Java region placeholders' in baseline,
            'Zero-byte placeholder incorrectly extended the source world or failed discovery')
    require('STREAM base tiles: dirty=2 clean=0' in baseline, 'Expected 2 real source regions')
    require('Bedrock replaced=2 Bedrock reused=0' in baseline, 'Initial Bedrock conversion incomplete')
    original_artifacts = check_artifacts(output)
    map_folder = output / 'Maps' / 'atest' / 'Overworld'
    zoomify_root = map_folder / 'atest Zoomify'
    require((map_folder / 'Live Map.htm').is_file() and
            all((map_folder / asset).is_file() for asset in ('zoomify-viewer.min.js', 'CinterForgeAtlas.js', 'TownNames.json')),
            'Live Zoomify page or shared viewer asset was not created in Maps')
    require((map_folder / 'LiveMap.status').read_text().strip() == 'complete',
            'Live Zoomify viewer did not receive final completion status')
    manifest = json.loads((map_folder.parent / 'LiveMap.json').read_text())
    require(manifest['phase'] == 'complete' and not manifest['active'] and
            manifest['dimensions'] == [{'name': 'Overworld', 'state': 'complete'}],
            'Live dimension inventory did not complete')
    active_pois = json.loads((map_folder / 'LiveMap POIs.json').read_text())
    require(active_pois['volumes'] == [], 'Active region POI survived conversion completion')
    require(not (map_folder / 'Progress.png').exists(),
            'Obsolete composite Progress.png should not be generated')
    # The two real regions in atest are a single contiguous Plains biome.
    # No biome image is required, and the clean-run artifact checks below
    # also guard the saved POI identity/bytes against unnecessary rewrites.
    pois=json.loads((map_folder / 'atest POIs.json').read_text())
    require(pois['biomeCoverage']=={'chunks':516,'incompleteChunks':0}, 'Real fixture biome coverage incomplete')
    require(pois['structureCoverage']=={'chunks':516,'incompleteChunks':0} and pois['generatedStructures']==[],
            'Real fixture has no generated structure starts; references or empty starts must not create places')
    require(len(pois['biomes'])==1 and pois['biomes'][0]['type']=='minecraft:plains' and pois['biomes'][0]['samples']>0,
            'Adjacent Plains regions did not merge into a named place')
    require('MAP ZFY tiles:' in baseline and 'MAP live viewer:' in baseline,
            'The native converter did not report its live unpacked ZFY tree and viewer')
    import xml.etree.ElementTree as ET
    properties = ET.parse(zoomify_root / 'ImageProperties.xml').getroot().attrib
    require(int(properties['TILESIZE']) == 512 and int(properties['NUMTILES']) == 3,
            'Live Zoomify properties do not describe full 512-pixel pyramid')
    expected_tiles = [zoomify_root / 'TileGroup0' / t for t in
                      ('0-0-0.png', '1-0-0.png', '1-0-1.png')]
    for tile in expected_tiles:
        require(tile.is_file() and tile.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n',
                'Full live Zoomify tree is missing tile ' + str(tile))
    zoomify = zoomify_root / 'TileGroup0'
    for i, region_name in enumerate(REGIONS):
        contour = zoomify_root / 'Layers' / 'ColorContours' / (Path(region_name).stem + '.png')
        require(contour.read_bytes() == (zoomify / ('1-0-' + str(i) + '.png')).read_bytes(),
                'Zoomify base tile must use the colored contour image')
    # Each real Anvil region is sparse. Check absent chunk coverage rather
    # than treating all black pixels as missing (black terrain is valid).
    for i, region_name in enumerate(REGIONS):
        width, height, alpha = png_alpha(zoomify / ('1-0-' + str(i) + '.png'))
        require((width, height) == (512, 512) and 255 in alpha, 'Missing rendered terrain')
        with (region / region_name).open('rb') as stream:
            locations = stream.read(4096)
        for chunk in range(1024):
            if any(locations[chunk*4:chunk*4+3]):
                continue
            x, y = (chunk % 32)*16, (chunk // 32)*16
            require(all(not any(alpha[row*512+x:row*512+x+16]) for row in range(y,y+16)),
                    'Missing Java chunk is opaque in map: ' + region_name)
    _, _, overview_alpha = png_alpha(zoomify / '0-0-0.png')
    require(0 in overview_alpha and any(overview_alpha), 'Pyramid lost terrain transparency')
    require((map_folder / 'atest Thumbnail.png').read_bytes() == (zoomify / '0-0-0.png').read_bytes(),
            'Thumbnail lost the transparent overview')
    original_tiles = {p.name: digest(p) for p in zoomify.glob('1-*.png')}
    require(len(original_tiles) == 2, 'Missing 2 region-aligned 512x512 base tiles')

    clean = run_native(args.cli, world, output, args.data_dir, 'clean', trace_export=True)
    require('STREAM base tiles: dirty=0 clean=2' in clean, 'Clean run re-rendered source regions')
    require('Bedrock replaced=0 Bedrock reused=2' in clean, 'Clean run rewrote Bedrock chunks')
    require('WriteChunkFromJavaChunk:' not in clean,
            'Clean run unexpectedly entered the native chunk converter')
    require('BEDROCK baseline=validated source_regions=2 update_regions=0 delete_regions=0 mode=incremental' in clean,
            'Clean run did not select the actual verified incremental database')
    require('BEDROCK unchanged: retained verified .mcworld without repackaging' in clean,
            'Clean run repackaged Bedrock archive')
    require(check_artifacts(output) == original_artifacts, 'Clean run rewrote final outputs')
    require({p.name: digest(p) for p in zoomify.glob('1-*.png')} == original_tiles,
            'Clean run rewrote cached base tiles')

    require('POI regions: decoded=0 reused=2' in clean,
            'Clean run decoded terrain again for POI metadata')
    if sys.platform != 'win32':
        require('SOURCE fingerprints: metadata_reused=2 content_hashed=0' in clean,
                'Clean run reread unchanged region content')
    # A missing version marker is a legacy map even when all tile receipts
    # are otherwise valid. Migration must not invalidate Bedrock or POIs.
    version_path = zoomify_root / 'MapFormatVersion.txt'
    current_version = version_path.read_text()
    version_path.unlink()
    migrated = run_native(args.cli, world, output, args.data_dir, 'map-format-missing')
    require('STREAM base tiles: dirty=2 clean=0' in migrated and
            'Bedrock replaced=0 Bedrock reused=2' in migrated and
            'POI regions: decoded=0 reused=2' in migrated,
            'Missing map format did not invalidate only the map')
    require(version_path.read_text() == current_version, 'Map format not recorded')
    require(check_artifacts(output)['atest.mcworld'] == original_artifacts['atest.mcworld'],
            'Map format migration changed the Bedrock archive')
    original_artifacts = check_artifacts(output)
    original_tiles = {p.name: digest(p) for p in zoomify.glob('1-*.png')}
    # Change the gzip timestamp without changing the decompressed Java NBT.
    level = world / 'level.dat'
    level_bytes = level.read_bytes()
    require(level_bytes[:2] == b'\x1f\x8b', 'Expected gzipped Java level.dat')
    try:
        level.write_bytes(level_bytes[:4] + bytes([level_bytes[4] ^ 1]) + level_bytes[5:])
        metadata_only = run_native(args.cli, world, output, args.data_dir, 'metadata-only')
        require('Bedrock replaced=0 Bedrock reused=2' in metadata_only and
                'POI regions: decoded=0 reused=2' in metadata_only,
                'Java metadata-only update invalidated terrain')
        require(check_artifacts(output) == original_artifacts,
                'Java metadata-only update rewrote completed products')
    finally:
        level.write_bytes(level_bytes)
    # A Java .mca's second 4-KiB header sector contains per-chunk timestamps.
    # Change one header byte: real file content changes but all NBT is still valid.
    changed = region / REGIONS[1]
    prior_stat = changed.stat()
    with changed.open('r+b') as stream:
        stream.seek(4096)
        before = stream.read(1)
        require(len(before) == 1, 'Source region missing timestamp table')
        stream.seek(4096)
        stream.write(bytes([before[0] ^ 1]))
    import os
    os.utime(changed, ns=(prior_stat.st_atime_ns, prior_stat.st_mtime_ns))
    dirty = run_native(args.cli, world, output, args.data_dir, 'changed-region')
    require('POI regions: decoded=1 reused=1' in dirty, 'POI update was not region-local')
    require('STREAM base tiles: dirty=1 clean=1' in dirty, 'Dirty update did not isolate one source region')
    require('Bedrock replaced=1 Bedrock reused=1' in dirty, 'Dirty Bedrock update was not selective')
    require(re.search(r'BEDROCK replaced region -2,2 removed_records=[1-9]\d*', dirty),
            'Old Bedrock records were not deleted before replacement')
    check_artifacts(output)
    require(digest(zoomify / '1-0-0.png') == original_tiles['1-0-0.png'],
            'Unchanged region tile was rewritten during incremental update')

    # Replacing a formerly valid region with a zero-byte placeholder must
    # remove its old Bedrock chunks just as deleting the region would.
    changed.write_bytes(b'')
    deleted = run_native(args.cli, world, output, args.data_dir, 'removed-region')
    require('Skipped 2 zero-byte Java region placeholders' in deleted,
            'Empty region was not skipped during incremental deletion')
    require(re.search(r'BEDROCK deleted source region 0:-2,2 records=[1-9]\d*', deleted),
            'Deleted Java region left stale LevelDB records')
    require('uniqueCoords=384' in deleted, 'Expected remaining 384 chunks in Bedrock')
    last_valid_artifacts = check_artifacts(output)
    # Bad terrain must fail rather than masquerade as a removed/unchanged
    # region. The last fully verified mcworld and viewer remain untouched.
    survivor = region / REGIONS[0]
    original_bytes = survivor.read_bytes()
    try:
        with survivor.open('r+b') as broken:
            broken.truncate(100)
        command = [str(args.cli), 'convert', '--world', str(world), '--data-dir',
                   str(args.data_dir), '--output-root', str(output),
                   '--dimensions', 'all', '--no-open']
        failed = subprocess.run(command, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, check=False)
        (output / 'Test' / 'incremental-corrupt-input.log').write_text(failed.stdout)
        require(failed.returncode != 0, 'Truncated Java source was silently accepted')
        require('Truncated nonempty Java region' in failed.stdout,
                'Corrupt source was not diagnosed as a truncated region')
        require(check_artifacts(output) == last_valid_artifacts,
                'Failed update overwrote previously validated world outputs')
        print('[INCREMENTAL] PASS corrupt-source rollback', flush=True)
    finally:
        survivor.write_bytes(original_bytes)
    # A chunk with no sections is a valid ungenerated Java chunk, not an
    # exporter failure. Exercise it through the real Anvil/NBT decoder and
    # LevelDB writer; malformed nonempty sections must still fail closed.
    empty_root = root / 'EmptySectionAcceptance'
    if empty_root.exists():
        shutil.rmtree(empty_root)
    empty_world = empty_root / 'Inputs' / 'EmptySections'
    empty_region = empty_world / 'region' / 'r.0.0.mca'
    empty_region.parent.mkdir(parents=True)
    shutil.copyfile(world / 'level.dat', empty_world / 'level.dat')
    def make_region(malformed: bool) -> bytes:
        def field(kind: int, name: str, value: bytes) -> bytes:
            encoded = name.encode('utf-8')
            return bytes([kind]) + struct.pack('>H', len(encoded)) + encoded + value
        status = b'minecraft:empty'
        nbt = (b'\x0a\x00\x00' +
               field(3, 'xPos', struct.pack('>i', 0)) +
               field(3, 'zPos', struct.pack('>i', 0)) +
               field(8, 'Status', struct.pack('>H', len(status)) + status) +
               field(9, 'sections', b'\x0a' + struct.pack('>i', 1 if malformed else 0) +
                     (b'\x00' if malformed else b'')) + b'\x00')
        compressed = zlib.compress(nbt)
        chunk = struct.pack('>I', len(compressed) + 1) + b'\x02' + compressed
        sectors = (len(chunk) + 4095) // 4096
        header = bytearray(8192)
        header[0:4] = bytes([0, 0, 2, sectors])
        return bytes(header) + chunk + bytes(4096 * sectors - len(chunk))
    empty_region.write_bytes(make_region(False))
    empty_output_root = empty_world / 'CinterForge'
    empty_log = run_native(args.cli, empty_world, empty_output_root, args.data_dir, 'empty-terrain', trace_export=True)
    require('empty Java terrain for chunk (0,0); writing air' in empty_log and
            'javaChunk=(0,0) -> bedrockChunk=(0,0) wrote 25 subchunks' in empty_log,
            'Empty Java chunk was not converted through the production Bedrock writer')
    empty_output = empty_output_root / 'Worlds' / 'EmptySections' / 'EmptySections.mcworld'
    require(empty_output.is_file(), 'Missing Bedrock world for empty terrain')
    with zipfile.ZipFile(empty_output) as packed:
        require(packed.testzip() is None and 'db/CURRENT' in packed.namelist(),
                'Empty Java terrain did not produce a valid Bedrock LevelDB archive')
    depth_path = empty_output_root / 'Maps' / empty_world.name / 'Overworld' / (empty_world.name + ' Zoomify') / 'Layers' / 'DepthY' / 'r.0.0.bin'
    require(depth_path.read_bytes() == struct.pack('<h', -32768) * (512*512),
            'Empty terrain should not manufacture a depth value')
    empty_snapshot = digest(empty_output)
    empty_region.write_bytes(make_region(True))
    command = [str(args.cli), 'convert', '--world', str(empty_world), '--data-dir',
               str(args.data_dir), '--output-root', str(empty_output_root),
               '--dimensions', 'all', '--no-open']
    invalid = subprocess.run(command, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, check=False)
    require(invalid.returncode != 0 and 'failed to decode nonempty sections' in invalid.stdout,
            'Malformed nonempty Java chunk sections were silently accepted')
    require(digest(empty_output) == empty_snapshot,
            'Malformed Java chunk replaced the last validated Bedrock world')
    print('[INCREMENTAL] PASS empty terrain and malformed-sections rollback', flush=True)
    empty_region.write_bytes(make_region(False))
    for folder in ('DIM-1', 'DIM1'):
        extra = empty_world / folder / 'region' / 'r.0.0.mca'
        extra.parent.mkdir(parents=True)
        extra.write_bytes(make_region(False))
    run_native(args.cli, empty_world, empty_output_root, args.data_dir, 'all-dimensions')
    live_root = empty_output_root / 'Maps' / empty_world.name
    live_run = json.loads((live_root / 'LiveMap.json').read_text())
    require(live_run['phase'] == 'complete' and live_run['dimensions'] ==
            [{'name': dim, 'state': 'complete'} for dim in ('Overworld', 'Nether', 'End')],
            'Live view did not advertise all converted dimensions')
    for dim in ('Overworld', 'Nether', 'End'):
        require(json.loads((live_root / dim / 'LiveMap POIs.json').read_text())['volumes'] == [],
                'Completed dimension retained its active region')
    from lifecycle.world_artifacts import validated_worlds
    files = validated_worlds(empty_output.parent.parent, only='EmptySections')['EmptySections']['files']
    for dim in ('Nether', 'End'):
        for suffix in ('.png', '.pff'):
            require('EmptySections ' + dim + suffix in files, 'Missing dimension output: ' + dim)
    # Simulate an older format in every dimension, including otherwise
    # valid empty-region tiles. No Bedrock data should be regenerated.
    format_paths = list(live_root.glob('*/*/MapFormatVersion.txt'))
    require(len(format_paths) == 3, 'Map format not recorded for every dimension')
    formats = {path: path.read_text() for path in format_paths}
    archive_before = digest(empty_output)
    for path, state in formats.items():
        path.write_text('0\n' + state.split('\n', 1)[1])
    migrated = run_native(args.cli, empty_world, empty_output_root, args.data_dir, 'map-format-all-dimensions')
    require(migrated.count('STREAM base tiles: dirty=1 clean=0') == 3 and
            migrated.count('Bedrock replaced=0 Bedrock reused=1') == 3,
            'Older map format was not independently invalidated in every dimension')
    require(all(path.read_text() == state for path, state in formats.items()), 'Map version migration incomplete')
    require(digest(empty_output) == archive_before, 'Dimension map migration changed Bedrock archive')
    (empty_world / 'DIM1' / 'region' / 'r.0.0.mca').write_bytes(b'')
    run_native(args.cli, empty_world, empty_output_root, args.data_dir, 'removed-dimension')
    files = validated_worlds(empty_output.parent.parent, only='EmptySections')['EmptySections']['files']
    require([d['name'] for d in json.loads((live_root / 'LiveMap.json').read_text())['dimensions']] == ['Overworld', 'Nether'],
            'Removed dimension remains in live inventory')
    require('EmptySections End.pff' not in files and 'EmptySections End.png' not in files and
            'EmptySections Nether.pff' in files, 'Deleted dimension still published')
    rejected_root = empty_root / 'RejectedOutput'
    rejected = subprocess.run([str(args.cli), 'convert', '--world', str(empty_world),
                               '--data-dir', str(args.data_dir), '--output-root', str(rejected_root),
                               '--no-open'], capture_output=True, text=True)
    require(rejected.returncode != 0 and not rejected_root.exists(),
            'Converter allowed output outside the Java save')
    # Java 1.13-1.17 puts Palette and BlockStates directly in each section.
    # Test both 1.13-1.15 contiguous words and 1.16-1.17 word-aligned data
    # through the production Anvil decoder, renderer and Bedrock writer.
    legacy_root = root / 'LegacyPaletteAcceptance'
    if legacy_root.exists():
        shutil.rmtree(legacy_root)
    palette_names = ('air', 'stone', 'dirt', 'grass_block', 'sand', 'oak_log',
                     'bedrock', 'deepslate', 'granite', 'diorite', 'andesite',
                     'clay', 'gravel', 'oak_planks', 'snow_block', 'cobblestone',
                     'moss_block')
    voxel_indices = [(i * 7) % len(palette_names) for i in range(4096)]

    def legacy_region(continuous: bool) -> bytes:
        def field(kind: int, name: str, value: bytes) -> bytes:
            b = name.encode('utf-8')
            return bytes([kind]) + struct.pack('>H', len(b)) + b + value
        palette = bytearray()
        for name in palette_names:
            encoded = ('minecraft:' + name).encode('utf-8')
            palette += field(8, 'Name', struct.pack('>H', len(encoded)) + encoded) + b'\x00'
        bits = 5
        entries_per_long = 64 // bits
        words = [0] * ((4096 * bits + 63) // 64 if continuous else
                       (4096 + entries_per_long - 1) // entries_per_long)
        for voxel, index in enumerate(voxel_indices):
            if continuous:
                bit = voxel * bits
                offset = bit % 64
                words[bit // 64] |= (index << offset) & ((1 << 64) - 1)
                if offset + bits > 64:
                    words[bit // 64 + 1] |= index >> (64 - offset)
            else:
                words[voxel // entries_per_long] |= index << ((voxel % entries_per_long) * bits)
        longs = struct.pack('>i', len(words)) + b''.join(struct.pack('>Q', w) for w in words)
        section = (field(1, 'Y', b'\x00') +
                   field(9, 'Palette', b'\x0a' + struct.pack('>i', len(palette_names)) + bytes(palette)) +
                   field(12, 'BlockStates', longs) + b'\x00')
        level = (field(3, 'xPos', struct.pack('>i', 0)) +
                 field(3, 'zPos', struct.pack('>i', 0)) +
                 field(9, 'Sections', b'\x0a' + struct.pack('>i', 1) + section) + b'\x00')
        nbt = b'\x0a\x00\x00' + field(10, 'Level', level) + b'\x00'
        compressed = zlib.compress(nbt)
        chunk = struct.pack('>I', len(compressed) + 1) + b'\x02' + compressed
        sectors = (len(chunk) + 4095) // 4096
        header = bytearray(8192)
        header[:4] = bytes([0, 0, 2, sectors])
        return bytes(header) + chunk + bytes(sectors * 4096 - len(chunk))

    legacy_pngs = []
    for mode, continuous in (('Contiguous', True), ('Aligned', False)):
        legacy_world = legacy_root / mode / 'Inputs' / ('Legacy' + mode)
        legacy_region_path = legacy_world / 'region' / 'r.0.0.mca'
        legacy_region_path.parent.mkdir(parents=True)
        shutil.copyfile(world / 'level.dat', legacy_world / 'level.dat')
        legacy_region_path.write_bytes(legacy_region(continuous))
        native_log = run_native(args.cli, legacy_world, legacy_world / 'CinterForge',
                                args.data_dir, 'legacy-' + mode.lower(), trace_export=True)
        require('javaChunk=(0,0) -> bedrockChunk=(0,0) wrote 25 subchunks' in native_log,
                'Java 1.13-1.17 direct Palette/BlockStates layout did not export')
        output_png = legacy_world / 'CinterForge' / 'Worlds' / ('Legacy' + mode) / ('Legacy' + mode + '.png')
        require(output_png.is_file() and output_png.stat().st_size > 0,
                'Legacy Java chunk map was not generated')
        legacy_pngs.append(digest(output_png)[0])
    require(legacy_pngs[0] == legacy_pngs[1],
            'Continuous and word-aligned legacy palette encodings rendered different terrain')
    print('[INCREMENTAL] PASS legacy Java palette layouts and bit packing', flush=True)
    # Real Candlewood sections contain three modern nested-palette representations:
    # a list of strings, compounds with unnamed block-name strings, and
    # compounds with id/properties. Test each through native Anvil -> Bedrock
    # and map rendering, not through a mock NBT parser.
    def modern_palette_region(style: str, section_y: int = 0,
                              block_name: str = 'minecraft:oak_log', properties=None) -> bytes:
        def field(kind: int, name: str, value: bytes) -> bytes:
            b = name.encode('utf-8')
            return bytes([kind]) + struct.pack('>H', len(b)) + b + value

        def nbt_string(value: str) -> bytes:
            b = value.encode('utf-8')
            return struct.pack('>H', len(b)) + b

        palette = bytearray()
        for name in (block_name, 'minecraft:air'):
            if style == 'Strings':
                palette += nbt_string(name)
            elif style == 'Unnamed':
                palette += field(8, '', nbt_string(name)) + b'\x00'
            else:
                compound = field(8, 'id', nbt_string(name))
                if name == block_name:
                    states = {'axis': 'y'} if properties is None else properties
                    compound += field(10, 'properties', b''.join(
                        field(8, key, nbt_string(value)) for key, value in states.items()) + b'\x00')
                palette += compound + b'\x00'
        palette_type = 8 if style == 'Strings' else 10
        words = [0] * 256  # 4096 four-bit indices; every voxel is oak_log.
        packed = struct.pack('>i', len(words)) + b''.join(struct.pack('>Q', w) for w in words)
        states = (field(9, 'palette', bytes([palette_type]) +
                        struct.pack('>i', 2) + bytes(palette)) +
                  field(12, 'data', packed) + b'\x00')
        section = (field(1, 'Y', struct.pack('b', section_y)) +
                   field(10, 'block_states', states) + b'\x00')
        nbt = (b'\x0a\x00\x00' +
               field(3, 'DataVersion', struct.pack('>i', 5023)) +
               field(3, 'xPos', struct.pack('>i', 0)) +
               field(3, 'zPos', struct.pack('>i', 0)) +
               field(9, 'sections', b'\x0a' + struct.pack('>i', 1) + section) +
               b'\x00')
        compressed = zlib.compress(nbt)
        chunk = struct.pack('>I', len(compressed) + 1) + b'\x02' + compressed
        sectors = (len(chunk) + 4095) // 4096
        header = bytearray(8192)
        header[:4] = bytes([0, 0, 2, sectors])
        return bytes(header) + chunk + bytes(sectors * 4096 - len(chunk))

    modern_pngs = []
    for style in ('Strings', 'Unnamed', 'ID'):
        modern_world = legacy_root / 'Modern' / style / 'Inputs' / ('Modern' + style)
        modern_region = modern_world / 'region' / 'r.0.0.mca'
        modern_region.parent.mkdir(parents=True)
        shutil.copyfile(world / 'level.dat', modern_world / 'level.dat')
        modern_region.write_bytes(modern_palette_region(style))
        native_log = run_native(args.cli, modern_world,
                                modern_world / 'CinterForge',
                                args.data_dir, 'modern-' + style.lower(), trace_export=True)
        require('javaChunk=(0,0) -> bedrockChunk=(0,0) wrote 25 subchunks' in native_log,
                'Modern Candlewood ' + style + ' palette did not export')
        generated = modern_world / 'CinterForge' / 'Worlds' / ('Modern' + style)
        png = generated / ('Modern' + style + '.png')
        archive = generated / ('Modern' + style + '.mcworld')
        require(png.is_file() and png.stat().st_size > 0 and archive.is_file(),
                'Modern ' + style + ' generated no map/Bedrock output')
        with zipfile.ZipFile(archive) as packed:
            require(packed.testzip() is None and 'db/CURRENT' in packed.namelist(),
                    'Modern ' + style + ' failed Bedrock ZIP verification')
        modern_pngs.append(digest(png)[0])
        depth = (modern_world / 'CinterForge' / 'Maps' / modern_world.name / 'Overworld' /
                 (modern_world.name + ' Zoomify') / 'Layers' / 'DepthY' / 'r.0.0.bin').read_bytes()
        require(len(depth) == 512*512*2 and struct.unpack_from('<h', depth, 0)[0] == 15 and
                struct.unpack_from('<h', depth, 2*16)[0] == -32768,
                'Signed depth must match actual terrain and mark missing columns')
    require(len(set(modern_pngs)) == 1,
            'Candlewood modern palette variants rendered different terrain')
    require(re.search(r'LoadBedrockReferenceFiles: aux blocks=[1-9]\d* intrinsic states=[1-9]\d* trait states=[1-9]\d*', native_log),
            'Native converter did not load the recovered Bedrock reference tables')
    require('Loaded Bedrock export overrides from' in native_log,
            'Native converter did not load the recovered mapping overlay')
    require(re.search(r'Bedrock export trace AFTER java=minecraft:oak_log[^\n]*pillar_axis=y', native_log),
            'Recovered oak_log state default was lost during native export')
    print('[INCREMENTAL] PASS modern string, unnamed, and id/properties palettes', flush=True)
    # Reuse the same real modern-ID fixture at the two elevations that the old
    # unsigned depth image could not represent. No added standalone test suite.
    for section_y in (-4, 19):
        modern_region.write_bytes(modern_palette_region('ID', section_y))
        run_native(args.cli, modern_world, modern_world / 'CinterForge', args.data_dir,
                   'depth-' + str(section_y))
        depth = (modern_world / 'CinterForge' / 'Maps' / modern_world.name / 'Overworld' /
                 (modern_world.name + ' Zoomify') / 'Layers' / 'DepthY' / 'r.0.0.bin').read_bytes()
        require(struct.unpack_from('<h', depth, 0)[0] == section_y*16+15,
                'Depth layer clipped the actual signed world Y')
    print('[INCREMENTAL] PASS signed terrain elevations', flush=True)
    # Exercise a recovered conditional block ID and non-default door properties
    # through the actual native palette conversion, not just JSON inspection.
    for block, props, expected, required_states in (
            ('minecraft:oak_door', {'facing': 'west', 'half': 'upper', 'hinge': 'right', 'open': 'true'},
             'minecraft:wooden_door', ('direction=2', 'upper_block_bit=true', 'door_hinge_bit=true', 'open_bit=true')),
            ('minecraft:nether_portal', {'axis': 'z'}, 'minecraft:portal', ())):
        modern_region.write_bytes(modern_palette_region('ID', 0, block, props))
        trace = run_native(args.cli, modern_world, modern_world / 'CinterForge', args.data_dir,
                           'recovered-' + block.split(':')[1], trace_export=True)
        after = next((line for line in trace.splitlines() if
                      'Bedrock export trace AFTER java=' + block + ' ' in line), '')
        require('bedrock=' + expected + ' states=' in after and all(state in after for state in required_states),
                'Recovered mapping failed native export: ' + block + ': ' + after)
    print('[INCREMENTAL] PASS recovered door properties and portal identity', flush=True)

    require(digest(world / 'level.dat')[0] == input_hashes['level.dat'] and
            digest(region / REGIONS[0])[0] == input_hashes[REGIONS[0]],
            'Converter modified original Java region inputs')
    result = {'status': 'PASS', 'fixture': 'atest', 'scenarios':
              ['two-region baseline', 'unchanged source reuse',
               'one changed region replace', 'zero-byte region deletion',
               'corrupt-source rollback', 'empty terrain', 'invalid sections rollback'],
              'remaining_bedrock_chunk_count': 384,
              'test_logs': str(output / 'Test')}
    receipt = root / 'IncrementalResult.json'
    receipt.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print('[INCREMENTAL] REAL LEVELDB INCREMENTAL ACCEPTANCE PASS', flush=True)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (RuntimeError, subprocess.CalledProcessError, OSError, zipfile.BadZipFile) as err:
        print('[INCREMENTAL] FAIL: ' + str(err), file=sys.stderr, flush=True)
        raise SystemExit(1)
