#!/usr/bin/env python3
"""Real Java->Bedrock acceptance on the supplied atest.zip.

Never treats a native CLI self-test, an existing map, or a copied template as a
successful conversion. Source worlds remain read-only. Uses a clean destination.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import struct
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath


def sha(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1<<20),b''):h.update(chunk)
    return h.hexdigest()


def check_png(path: Path) -> tuple[int,int]:
    with path.open('rb') as stream:header=stream.read(24)
    if len(header)<24 or header[:8]!=b'\x89PNG\r\n\x1a\n':
        raise RuntimeError(f'Invalid/missing PNG: {path}')
    width=int.from_bytes(header[16:20],'big');height=int.from_bytes(header[20:24],'big')
    if not (0<width<=32768 and 0<height<=32768):raise RuntimeError(f'Invalid PNG dimensions: {path}')
    return width,height


def extract_fixture(archive: Path,target:Path):
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            parts=PurePosixPath(item.filename).parts
            if not parts or parts[0]!='atest' or '..' in parts:continue
            if any(part.startswith('._') or part=='.DS_Store' for part in parts):continue
            p=target.joinpath(*parts)
            if item.is_dir():p.mkdir(parents=True,exist_ok=True);continue
            p.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as src,p.open('wb') as dst:shutil.copyfileobj(src,dst)
    world=target/'atest'
    if not (world/'level.dat').is_file():raise RuntimeError('atest.zip has no Java level.dat')
    return world


def run(*args):
    cmd=[str(x) for x in args]
    print('[ACCEPT]', ' '.join(cmd),flush=True)
    return subprocess.run(cmd,check=True)


def main() -> int:
    p=argparse.ArgumentParser()
    p.add_argument('--cli',required=True,type=Path)
    p.add_argument('--fixture',required=True,type=Path)
    p.add_argument('--acceptance-root',required=True,type=Path)
    p.add_argument('--data-dir',required=True,type=Path)
    a=p.parse_args()
    if not a.cli.is_file() or not a.fixture.is_file():raise RuntimeError('Missing CLI or fixture')
    root=a.acceptance_root
    root.mkdir(parents=True,exist_ok=True)
    # Run on a fresh dedicated fixture root to avoid touching the user's saves.
    temp=root/'TestInputs'
    if temp.exists():shutil.rmtree(temp)
    temp.mkdir(parents=True)
    world=extract_fixture(a.fixture,temp)
    before={str(path.relative_to(world)):sha(path) for path in world.rglob('*') if path.is_file()}
    local=world/'CinterForge'
    local.mkdir()
    run(a.cli,'worlds','--json','--root',temp,'--output',local/'Worlds.json')
    run(a.cli,'players','--json','--root',temp,'--output',local/'Players.json')
    worlds=json.loads((local/'Worlds.json').read_text())['worlds']
    if not (len(worlds)==1 and worlds[0]['folder_name']=='atest'):
        raise RuntimeError('Worlds.json must discover the atest Java world')
    dims=list(worlds[0]['dimensions'])
    if not dims:raise RuntimeError('No Java terrain found in atest')
    players=json.loads((local/'Players.json').read_text())['players']
    if not players:raise RuntimeError('Players.json ignored the legacy players/ folder')
    world_output=local/'Worlds'/'atest'
    output=world_output/'atest.mcworld'
    thumbnail=world_output/'atest.png'
    # Do not allow an old release or placeholder file to satisfy acceptance.
    if world_output.exists():shutil.rmtree(world_output)
    run(a.cli,'convert','--world',world,'--data-dir',a.data_dir,
        '--dimensions','all','--no-open')
    if not output.is_file() or output.stat().st_size<16384:
        raise RuntimeError('Converter returned success without a nontrivial atest.mcworld')
    with zipfile.ZipFile(output) as z:
        if z.testzip() is not None:raise RuntimeError('Corrupt Bedrock archive')
        names=set(z.namelist());required={'level.dat','levelname.txt','db/CURRENT'}
        missing=required-names
        if missing:raise RuntimeError('Converted Bedrock world missing '+', '.join(sorted(missing)))
        if not any(x.startswith('db/') and x.endswith(('.ldb','.sst','.log')) and z.getinfo(x).file_size>0 for x in names):
            raise RuntimeError('Converted world contains no nonempty LevelDB data')
        # Reject a byte-for-byte copy of the input template's LevelDB.
        with zipfile.ZipFile(a.data_dir/'MCTemplate.mcworld') as template:
            common={n for n in names&set(template.namelist()) if n.startswith('db/') and n.endswith(('.ldb','.sst','.log'))}
            if common and not any(z.read(n)!=template.read(n) for n in common):
                raise RuntimeError('Bedrock database was copied unchanged from template')
    check_png(thumbnail)
    # The output must be a complete publishable world folder, not just a ZIP.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lifecycle.world_artifacts import validated_worlds
    published=validated_worlds(local/'Worlds', only='atest')
    if 'atest' not in published:raise RuntimeError('Missing validated atest PFF and viewer')
    # Regression: ZFY tiles are named coarsest-to-finest (0, 1, ...), but
    # CraftMaster's established PFF packs finest-to-coarsest. A former viewer
    # assumed the opposite and drew correct PNGs in incorrect locations.
    pff = world_output/'atest.pff'
    with pff.open('rb') as packed:
        header = packed.read(1064)
        if len(header) != 1064 or struct.unpack_from('>I', header, 108)[0] != 512:
            raise RuntimeError('Unexpected 512px PFF header')
        width, height = struct.unpack_from('>II', header, 1052)
        levels = []
        while True:
            levels.append((width, height))
            if width <= 512 and height <= 512:break
            width, height = (width + 1)//2, (height + 1)//2
        levels.reverse()
        root_tiles = local/'Maps'/'atest'/'Overworld'/'atest Zoomify'
        expected = []
        for level in range(len(levels)-1, -1, -1):
            w, h = levels[level]
            for y in range((h + 511)//512):
                for x in range((w + 511)//512):
                    # Same standard global TileGroup numbering as loose ZFY.
                    global_id = sum(((a+511)//512)*((b+511)//512) for a,b in levels[:level])
                    global_id += y*((w+511)//512)+x
                    expected.append(root_tiles/f'TileGroup{global_id//256}'/f'{level}-{x}-{y}.png')
        count = struct.unpack_from('>I', header, 124)[0]
        if count != len(expected):raise RuntimeError('PFF tile count disagrees with cached ZFY')
        offsets = [struct.unpack('>Q', packed.read(8))[0] for _ in expected]
        for i, tile in enumerate(expected):
            blob = packed.read(offsets[i]-(offsets[i-1] if i else 1064+8*count))
            if blob != tile.read_bytes():
                raise RuntimeError(f'PFF tile index {i} is not {tile.name}')
    viewer = (world_output/'zoomify-viewer.min.js').read_text(encoding='utf-8')
    # Keep the PFF/ZFY order assertion independent of source formatting.
    compact_viewer = ''.join(viewer.split())
    if ('for(leti=levels.length-1;i>=0;i--)' not in compact_viewer or
        'levels[levelIndex].pffFirst+y*levels[levelIndex].cols+x' not in compact_viewer or
        'level.first+y*level.cols+x' not in compact_viewer):
        raise RuntimeError('Viewer PFF lookup does not match finest-to-coarsest packed tiles')
    artifacts={}
    for dim in dims:
        folder={'overworld':'Overworld','nether':'Nether','end':'End'}[dim]
        map_dir=local/'Maps'/'atest'/folder
        if (map_dir/'atest World Map.png').exists():
            raise RuntimeError('Legacy full-world map PNG must not be generated: Zoomify only')
        paths={kind:map_dir/f'atest {suffix}.png' for kind,suffix in
            [('zoomify_thumbnail','Thumbnail'),('depth','Depth'),('contour','Contour'),('color_contours','Color Contours')]}
        artifacts[dim]={kind:check_png(path) for kind,path in paths.items()}
    after={str(path.relative_to(world)):sha(path) for path in world.rglob('*')
           if path.is_file() and not path.is_relative_to(local)}
    if before!=after:raise RuntimeError('Java source world was modified by conversion')
    # Test the actual native outputs, not a mock world package. The receiving
    # save is disposable test data, never the user's Java saves directory.
    from lifecycle.world_artifacts import package_java_world, install_java_package, java_content_hashes
    import tempfile
    with tempfile.TemporaryDirectory(prefix='Publication-',dir=local) as scratch:
        package=Path(scratch)/'atest.zip'
        details=package_java_world(world,'atest',package)
        entry={**details,'folder':'atest','archive':details['sha256']+'.zip'}
        receiving=Path(scratch)/'receiving-saves'
        installed=install_java_package(package,receiving,'atest',entry,'internal')
        if java_content_hashes(installed)!=java_content_hashes(world):
            raise RuntimeError('Published Java save did not round trip')
        if sha(installed/'CinterForge/Worlds/atest/atest.mcworld')!=sha(output):
            raise RuntimeError('Published native Bedrock archive changed')
    result={'status':'PASS','world':'atest','dimensions':dims,'players':len(players),
            'mcworld_sha256':sha(output),'thumbnail':str(thumbnail),
            'pff':str(world_output/'atest.pff'),'viewer':str(world_output/'atest.htm'),
            'map_sizes':artifacts}
    (root/'TestResult.json').write_text(json.dumps(result,indent=2)+'\n')
    print('[ACCEPT] REAL CONVERSION PASS',flush=True)
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (RuntimeError,subprocess.CalledProcessError) as e:
        print('[ACCEPT] FAIL:',e,file=sys.stderr,flush=True)
        raise SystemExit(1)
