#!/usr/bin/env python3
"""Real Java->Bedrock acceptance on the supplied atest.zip.

Never treats a native CLI self-test, an existing map, or a copied template as a
successful conversion. Source worlds remain read-only. Uses a clean destination.
"""
from __future__ import annotations
import argparse
import hashlib
import json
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
    p.add_argument('--builds-root',required=True,type=Path)
    p.add_argument('--data-dir',required=True,type=Path)
    a=p.parse_args()
    if not a.cli.is_file() or not a.fixture.is_file():raise RuntimeError('Missing CLI or fixture')
    root=a.builds_root/'CraftMaster'
    root.mkdir(parents=True,exist_ok=True)
    # Run on a fresh dedicated fixture root to avoid touching the user's saves.
    temp=root/'TestInputs'
    if temp.exists():shutil.rmtree(temp)
    temp.mkdir(parents=True)
    world=extract_fixture(a.fixture,temp)
    before={str(path.relative_to(world)):sha(path) for path in world.rglob('*') if path.is_file()}
    run(a.cli,'worlds','--json','--root',temp,'--output',root/'Worlds.json')
    run(a.cli,'players','--json','--root',temp,'--output',root/'Players.json')
    worlds=json.loads((root/'Worlds.json').read_text())['worlds']
    if not (len(worlds)==1 and worlds[0]['folder_name']=='atest'):
        raise RuntimeError('Worlds.json must discover the atest Java world')
    dims=list(worlds[0]['dimensions'])
    if not dims:raise RuntimeError('No Java terrain found in atest')
    players=json.loads((root/'Players.json').read_text())['players']
    if not players:raise RuntimeError('Players.json ignored the legacy players/ folder')
    output=root/'Worlds'/'atest.mcworld'
    thumbnail=root/'Worlds'/'atest.png'
    # Do not allow an old release or placeholder file to satisfy acceptance.
    output.unlink(missing_ok=True)
    thumbnail.unlink(missing_ok=True)
    run(a.cli,'convert','--world',world,'--data-dir',a.data_dir,
        '--output-root',root,'--dimensions','all')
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
    artifacts={}
    for dim in dims:
        folder={'overworld':'Overworld','nether':'Nether','end':'End'}[dim]
        paths={kind:root/'Maps'/'atest'/folder/f'atest {suffix}.png' for kind,suffix in
            [('world_map','World Map'),('depth','Depth'),('contour','Contour'),('color_contours','Color Contours')]}
        artifacts[dim]={kind:check_png(path) for kind,path in paths.items()}
    after={str(path.relative_to(world)):sha(path) for path in world.rglob('*') if path.is_file()}
    if before!=after:raise RuntimeError('Java source world was modified by conversion')
    result={'status':'PASS','world':'atest','dimensions':dims,'players':len(players),
            'mcworld_sha256':sha(output),'thumbnail':str(thumbnail),'map_sizes':artifacts}
    (root/'TestResult.json').write_text(json.dumps(result,indent=2)+'\n')
    print('[ACCEPT] REAL CONVERSION PASS',flush=True)
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (RuntimeError,subprocess.CalledProcessError) as e:
        print('[ACCEPT] FAIL:',e,file=sys.stderr,flush=True)
        raise SystemExit(1)
