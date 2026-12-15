"""RuntimeSDK producer and staging location. No Story or native server changes."""
from pathlib import Path
import ast
import hashlib
import json
import os
import shutil

REPO = Path(__file__).resolve().parents[1]


def artifact(builds):
    return Path(builds) / 'CinterForgeCraftMaster/RuntimeSDK/Build'


def distribution(builds):
    return Path(builds) / 'CinterForgeCraftMaster/RuntimeSDK/Stage/RuntimeSDK'


def _debris(path):
    return any(p in ('.DS_Store', '__MACOSX', '__pycache__', '.git') or p.startswith('._') or p.endswith('.pyc') for p in path.parts)


def source_members():
    """Return canonical owner source bytes, excluding generated metadata."""
    source = REPO / 'RuntimeSDK'
    members = {}
    for path in sorted(source.rglob('*')):
        relative = path.relative_to(source)
        if _debris(relative) or relative.parts[0] in ('Java','STORY-Lets-All-Go-to-the-Lobby') or relative.as_posix() == 'Examples/StoryStarterMembers.json':
            continue
        if path.is_symlink():
            raise ValueError('Linked SDK member: ' + str(path))
        if path.is_file():
            members[relative.as_posix()] = path.read_bytes()
    if 'Manifest.json' in members:
        raise ValueError('SDK manifest is a generated Build artifact')
    return members


def server_reference(builds):
    """Verify the dependency, including local owner source when available."""
    from lifecycle.runtime_api import load_server_sdk, server_sdk_root, server_sdk_members
    root = server_sdk_root(builds)
    staged = server_sdk_members(root)
    source = REPO.parent / 'CinterForgeServer/ServerSDK'
    for member in ('Java/ChatAgent.java', 'Java/Events.py'):
        if source.is_dir() and not (source/member).is_file():
            raise ValueError('Incomplete ServerSDK source: '+str(source/member))
        if member not in staged:
            raise ValueError('Incomplete ServerSDK Stage: '+str(root/member)+
                             '; run CinterForgeServer Build and Stage with current source')
    events = staged['Java/Events.py']
    tree = ast.parse(events.read_bytes(), filename=str(events))
    if not any(isinstance(node, ast.FunctionDef) and node.name == 'native_chat_event' for node in tree.body):
        raise ValueError('Incompatible ServerSDK Stage: '+str(events)+' lacks native_chat_event; run CinterForgeServer Build and Stage with current source')
    if source.is_dir():
        actual = {}
        for path in sorted(source.rglob('*')):
            rel = path.relative_to(source)
            if _debris(rel) or any(part.startswith('.') for part in rel.parts):
                continue
            if path.is_symlink():
                raise ValueError('Linked ServerSDK source: ' + str(path))
            if path.is_file():
                actual[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        expected = json.loads(staged['Manifest.json'].read_text('utf-8'))['files']
        if actual != expected:
            raise ValueError('ServerSDK Stage is stale; run CinterForgeServer Build and Stage')
    return load_server_sdk(root).RestAPI(None, None).openapi()


def build_members(builds):
    members = source_members()
    from data.craftu_construct import canonical_lobby
    source = REPO/'RuntimeSDK'
    lobby = canonical_lobby(REPO, builds)
    for name, origin in json.loads((source/'Examples/StoryStarterMembers.json').read_text('utf-8')).items():
        path = lobby/'Source'/origin
        if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError('Missing or linked starter input: '+origin)
        target = 'Examples/StoryStarter/Source/'+name
        if target in members: raise ValueError('Duplicate starter input: '+name)
        members[target] = path.read_bytes()
    reference = server_reference(builds)
    members['Documentation/openapi.json'] = (json.dumps(reference, indent=2, sort_keys=True)+'\n').encode()
    return members


def require_current(builds, *, root=None):
    """Build-only freshness check. Never gate a running Minecraft world."""
    expected = build_members(builds)
    staged = release_members(builds, root=root) if root is not None else release_members(builds)
    actual = {name: path.read_bytes() for name, path in staged.items() if name != 'Manifest.json'}
    if actual != expected:
        raise ValueError('RuntimeSDK Stage is stale or native Build is stale; run CraftMaster Build and Stage')
    return staged


def build(builds):
    target = artifact(builds)
    members = build_members(builds)
    order = sorted(n for n in members if n.startswith('JavaScript/') and n.endswith('.js'))
    api = 'JavaScript/Core/CinterMinecraftAPI.js'
    order.remove(api)
    order.insert(0, api)
    manifest = {'schema': 'cinterforge.runtime-sdk.v1', 'load_order': order,
                'files': {n: hashlib.sha256(b).hexdigest() for n, b in members.items()}}
    manifest['revision'] = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    members['Manifest.json'] = (json.dumps(manifest, indent=2, sort_keys=True)+'\n').encode()
    # Generated artifact only. Never clear the authoring or staging directory.
    if any(p.is_symlink() for p in (target, *target.parents)):
        raise ValueError('Linked SDK build output')
    if target.exists():
        shutil.rmtree(target)
    for name, content in members.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return manifest


def stage(builds, *, source=None):
    """Promote the verified Build (or its sealed native copy), never rebuild."""
    import tempfile
    from lifecycle.driver import cleanup_craftu_site_scratch
    source = Path(source) if source is not None else artifact(builds)
    members = release_members(builds, root=source)
    target = distribution(builds).absolute()
    if any(p.is_symlink() for p in (target, *target.parents)):
        raise ValueError('Linked RuntimeSDK stage output')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if not target.is_dir() or any(p.is_symlink() for p in target.rglob('*')):
            raise ValueError('Unsafe existing SDK stage')
        if all((target/name).is_file() and (target/name).read_bytes() == path.read_bytes() for name,path in members.items()):
            return {'changed': False, 'path': str(target)}
    scratch = Path(tempfile.mkdtemp(prefix='RuntimeSDK-Stage-', dir=target.parent))
    previous = scratch/'Previous'
    preserve_previous = False
    try:
        pending = scratch/'RuntimeSDK'
        pending.mkdir()
        if target.exists():
            # Preserve unowned material, but do not retain superseded managed code.
            old_manifest = target/'Manifest.json'
            old = json.loads(old_manifest.read_text('utf-8')).get('files', {}) if old_manifest.is_file() else {}
            for path in target.rglob('*'):
                rel = path.relative_to(target)
                if path.is_file() and not _debris(rel) and rel.as_posix() not in old and rel.as_posix() != 'Manifest.json':
                    out = pending/rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path,out)
        for name,path in members.items():
            out = pending/name
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path,out)
        if target.exists():
            os.replace(target, previous)
        try:
            os.replace(pending, target)
        except BaseException:
            if previous.exists():
                try:
                    os.replace(previous, target)
                except BaseException as rollback:
                    preserve_previous = True
                    raise RuntimeError(f'RuntimeSDK Stage rollback failed: {target}; previous SDK retained at {previous}: {rollback}') from rollback
            raise
    finally:
        if not preserve_previous:
            cleanup_craftu_site_scratch(scratch, label='RuntimeSDK Stage')
    return {'changed': True, 'path': str(target)}


def release_members(builds, *, root=None):
    """Return only manifest-owned files from a verified staged distribution."""
    from pathlib import PurePosixPath
    root = Path(root) if root is not None else distribution(builds)
    manifest = root/'Manifest.json'
    if not manifest.is_file() or any(p.is_symlink() for p in (manifest, *manifest.parents)):
        raise ValueError('RuntimeSDK not staged; run CraftMaster ./Cinter all all')
    doc = json.loads(manifest.read_text('utf-8'))
    if doc.get('schema') != 'cinterforge.runtime-sdk.v1':
        raise ValueError('Unsupported RuntimeSDK manifest')
    result = {'Manifest.json': manifest}
    for name, digest in doc['files'].items():
        rel = PurePosixPath(name)
        if (not rel.parts or rel.is_absolute() or '..' in rel.parts or '\\' in name or ':' in name
                or _debris(rel) or name == 'Manifest.json'):
            raise ValueError('Unsafe RuntimeSDK member: '+name)
        path = root.joinpath(*rel.parts)
        if (not path.is_file() or any(p.is_symlink() for p in (path,*path.parents))
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
            raise ValueError('Invalid staged RuntimeSDK member: '+name)
        result[name] = path
    return result
