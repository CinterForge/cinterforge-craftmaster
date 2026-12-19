"""Content-library synchronization over existing R2 and SSH transports.

Assets and Stories use the native application-data root on author machines.
Wire manifests, relative paths, Builds-owned receipts and hosted storage stay
unchanged. World saves retain their snapshot protocol.
"""
from __future__ import annotations

from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from zipfile import ZipFile

from lifecycle import minecraft_data as md, world_artifacts as wa

SCHEMAS = {'assets': 'cinterforge.assets-files.v1', 'stories': md.PROJECTS_SCHEMA}
ROOTS = {'assets': 'Assets', 'stories': 'Projects'}
# Lagomorph is synchronized by Terminal's metadata-preserving private snapshot.
CONTENT_FOLDERS = ('Templates', 'SharedCode', 'Research', 'RAG')
SCHEMAS['content'] = 'cinterforge.builds-content.v1'


def manifest_limit(kind):
    return 128 * 1024**2 if kind == 'content' else MAX_MANIFEST


def in_content_scope(name, *, directory=False):
    """Permit selected subtrees and only the directories needed to reach them."""
    return any(name.startswith(folder + '/') or
               (directory and (name == folder or folder.startswith(name + '/')))
               for folder in CONTENT_FOLDERS)


def content_member(name, *, directory=False):
    if not in_content_scope(name, directory=directory):
        raise ValueError('Outside Builds content scope: ' + name)


def require_content_folders(doc, location):
    missing = set(CONTENT_FOLDERS) - set(doc.get('directories', []))
    if missing:
        raise RuntimeError(location + ' missing Builds content folders: ' + ', '.join(sorted(missing)))
MAX_MANIFEST = 32 * 1024**2
DIR = {'directory': True}


def library_root(builds, kind):
    from lifecycle.application_paths import application_root, projects_root

    if kind == 'content':
        return Path(builds)
    if kind == 'stories':
        return projects_root()
    return application_root() / ROOTS[kind]


def ignored(kind, name):
    if kind == 'stories' and (md.is_story_site_scratch(name) or '.git' in name.split('/')):
        return True
    if kind == 'content':
        parts = name.split('/')
        # Terminal owns the resource-fork-aware Lagomorph source snapshot.
        # Plugins owns generated Templates; only canonical SVG and RAG inputs
        # are shared through this private library. Filter legacy receipts too.
        if parts[0] == 'Lagomorph':
            return True
        if parts[0] == 'Templates' and len(parts) > 1 and parts[1] not in ('SVG', 'RAG'):
            return True
        # Both the current warehouse and the historical Instacard warehouse
        # are outside private Content synchronization. Preserve other SharedCode.
        if (parts[0] == 'Registry' or
                parts[:4] == ['SharedCode', 'Deprecated', 'Instacard', 'Registry']):
            return True
        # Steam publishing tools and their generated depot/application trees
        # are local tooling, not portable shared source. Retain SDK headers,
        # libraries and other SharedCode; never follow the local CraftMaster
        # web-data mount into an author's personal Documents directory.
        if (parts[:2] == ['SharedCode', 'Steam'] and len(parts) >= 6
                and re.fullmatch(r'steamworks_sdk_[0-9]+', parts[2])
                and parts[3:6] == ['sdk', 'tools', 'ContentBuilder']):
            return True
        if parts[:5] == ['SharedCode', 'CraftMaster', 'ui', 'www', 'Data']:
            return True
        if parts[0] == 'RAG':
            leaf = parts[-1].casefold()
            if ('logs' in (part.casefold() for part in parts[1:])
                    or leaf.endswith('.log') or '.log.' in leaf):
                return True
    return wa.is_filesystem_metadata(name) or (kind == 'assets' and name in (
        'index.json', '.cinterforge_sync_hashes.json', 'cinterforge_sync_hashes.json'))


def safe_root(root):
    root = Path(root).absolute()
    if root.resolve() != root or (root.exists() and not root.is_dir()):
        raise RuntimeError('Unsafe library root: ' + str(root))
    return root


def target(root, name):
    path = root.joinpath(*wa.safe_member(name.rstrip('/')).parts)
    if path.resolve() != path.absolute():
        raise RuntimeError('Linked library path: ' + name)
    return path


def record(path, *, with_mode=False, with_time=False):
    before = path.stat()
    h = md.digest(path)
    after = path.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise RuntimeError('Library file changed while reading: ' + str(path))
    result = {'sha256': h, 'bytes': after.st_size}
    if with_time:
        result['mtime_ns'] = after.st_mtime_ns
    if with_mode:
        result['mode'] = stat.S_IMODE(after.st_mode) & 0o777
    return result


def verify_record(path, expected):
    # R2 objects store bytes, while the content manifest stores permissions.
    return record(path, with_mode='mode' in expected) == file_revision(expected)


def inventory(root, kind, *, missing_ok=False, with_times=False):
    root = safe_root(root)
    files = {}; dirs = []; times = {}
    if not root.exists():
        if missing_ok: return manifest(kind, {})
        raise RuntimeError('Local library folder missing: ' + str(root))
    def fail(error): raise error
    for parent, names, leaves in os.walk(root, followlinks=False, onerror=fail):
        base = Path(parent)
        if kind == 'content':
            # Prune unrelated subtrees at every depth, outside the shared content roots.
            # Retain exact scope roots and ancestors even if they are invalid files,
            # so the existing validation reports a malformed source rather than
            # treating it as absent.
            names[:] = [n for n in names if in_content_scope(
                (base/n).relative_to(root).as_posix(), directory=True)]
            leaves = [n for n in leaves if in_content_scope(
                (base/n).relative_to(root).as_posix(), directory=True)]
        names[:] = [n for n in names if not ignored(kind, (base/n).relative_to(root).as_posix())]
        for n in sorted(names + leaves):
            path = base/n; rel = path.relative_to(root).as_posix()
            if ignored(kind, rel): continue
            wa.safe_member(rel)
            if path.is_symlink(): raise RuntimeError('Linked library member: ' + rel)
            if path.is_dir():
                if kind in ('assets', 'content'): dirs.append(rel)
            elif path.is_file():
                entry = record(path, with_mode=kind == 'content', with_time=with_times)
                if with_times:
                    times[rel] = entry.pop('mtime_ns')
                files[rel] = entry
            else: raise RuntimeError('Nonregular library member: ' + rel)
    doc = {'schema': SCHEMAS[kind], 'files': files}
    if kind in ('assets', 'content'):
        doc['directories'] = dirs
    if times:
        doc['modified_ns'] = times
    return validate(kind, doc)


def manifest(kind, entries):
    files = {k:file_revision(v) for k,v in sorted(entries.items()) if not k.endswith('/')}
    doc = {'schema': SCHEMAS[kind], 'files': files}
    # Optional top-level metadata keeps the existing per-file wire records
    # compatible with legacy Story and Asset consumers. Never invent a time
    # for a file from an old manifest or from its R2 transfer date.
    times = {k:v['mtime_ns'] for k,v in sorted(entries.items())
             if k in files and 'mtime_ns' in v}
    if times:
        doc['modified_ns'] = times
    if kind in ('assets', 'content'):
        dirs = {k.rstrip('/') for k in entries if k.endswith('/')}
        # Infer parents of all files, including legacy indexes without directories.
        for name in [*files, *dirs]:
            dirs.update(p.as_posix() for p in Path(name).parents if p.as_posix() != '.')
        doc.update(file_count=len(files), directories=sorted(dirs))
    return doc


def validate(kind, doc):
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMAS[kind] or not isinstance(doc.get('files'), dict):
        raise RuntimeError('Invalid ' + kind + ' manifest')
    entries = {}
    times = doc.get('modified_ns', {})
    if (not isinstance(times, dict) or not times.keys() <= doc['files'].keys() or
            any(type(t) is not int or t < 0 or t > 2**63-1 for t in times.values())):
        raise RuntimeError('Invalid library modification timestamps')
    for name, value in doc['files'].items():
        if not isinstance(name, str): raise ValueError('Invalid library member')
        if ignored(kind, name): continue
        wa.safe_member(name)
        if kind == 'content':
            content_member(name)
        fields = {'sha256', 'bytes', 'mode'} if kind == 'content' else {'sha256', 'bytes'}
        if (not isinstance(value, dict) or set(value) != fields or
                not re.fullmatch(r'[a-f0-9]{64}', str(value.get('sha256'))) or
                type(value.get('bytes')) is not int or not 0 <= value['bytes'] <= 100*1024**3):
            raise RuntimeError('Invalid library file receipt: ' + name)
        if kind == 'content' and (type(value['mode']) is not int or not 0 <= value['mode'] <= 0o777):
            raise RuntimeError('Invalid Builds content file mode: ' + name)
        entries[name] = dict(value, mtime_ns=times[name]) if name in times else value
    if kind in ('assets', 'content'):
        dirs = doc.get('directories', [])
        if not isinstance(dirs, list) or not all(isinstance(n,str) for n in dirs) or len(dirs) != len(set(dirs)):
            raise RuntimeError('Invalid Assets directory inventory')
        for name in dirs:
            if ignored(kind, name): continue
            wa.safe_member(name)
            if kind == 'content':
                content_member(name, directory=True)
            entries[name+'/'] = DIR
    normalized = manifest(kind, entries)
    files = normalized['files']; dirs = set(normalized.get('directories', []))
    wa.check_portable_paths([*files, *dirs])
    for name in [*files, *dirs]:
        if any(p.as_posix() in files for p in Path(name).parents) or name in files and name in dirs:
            raise ValueError('Library file/directory collision: ' + name)
    return normalized


def file_revision(value):
    return {k:v for k,v in value.items() if k != 'mtime_ns'} if value is not None else None


def entries(doc):
    times = doc.get('modified_ns', {})
    return {**{n:dict(v, mtime_ns=times[n]) if n in times else v
               for n,v in doc['files'].items()},
            **{n+'/': DIR for n in doc.get('directories', [])}}


def revisions(doc):
    return {n:file_revision(v) for n,v in entries(doc).items()}


def internal_resolution(local, remote, previous, result):
    """Choose newer bytes, not whichever machine ran Setup most recently.

    Legacy manifests have no author timestamp. Only for an otherwise ambiguous
    conflict, prefer the committed remote revision, or the surviving file for
    edit/delete. A discarded ambiguous local edit is automatically retained.
    """
    resolved = {}
    directions = {name:key for key in ('upload','download','conflict') for name in result[key]}
    for name, old in sorted(directions.items()):
        l, r, b = local.get(name), remote.get(name), previous.get(name)
        if name.endswith('/'):
            continue  # directory existence is already unambiguous
        reason = None
        direction = old
        if l is not None and r is not None:
            # A file identical to the receipt retains the original timestamp,
            # including unknown time, despite local rebuilds or FS rounding.
            lt = (b or {}).get('mtime_ns') if b is not None and file_revision(l) == file_revision(b) else l.get('mtime_ns')
            rt = r.get('mtime_ns')
            if rt is None and b is not None and file_revision(r) == file_revision(b):
                rt = b.get('mtime_ns')
            if lt is not None and rt is not None:
                if lt != rt:
                    direction = 'upload' if lt > rt else 'download'
                    reason = 'newer source timestamp'
                elif old == 'conflict':
                    direction = 'download'
                    reason = 'equal timestamp; published revision wins'
                # A one-sided chmod can change mode without changing mtime.
            elif old == 'conflict':
                direction = 'download'
                reason = 'legacy timestamp unavailable; published revision wins'
        elif old == 'conflict':
            # No tombstone clock exists in legacy indexes. Never destroy an
            # edited file on the strength of an ambiguous absence.
            direction = 'upload' if l is not None else 'download'
            reason = 'edit/delete ambiguity; retain surviving revision'
        directions[name] = direction
        if reason and (old == 'conflict' or old != direction):
            resolved[name] = {'direction': direction, 'reason': reason}
    for k in ('upload', 'download', 'conflict'):
        result[k] = sorted(name for name, direction in directions.items() if direction == k)
    return resolved


def scope_entries(kind, names, selection):
    if selection is None: return set(names)
    if kind == 'stories':
        prefix = md.project_scope(names, selection)
        return {n for n in names if n.startswith(prefix)}
    value = wa.safe_member(selection.rstrip('/')).as_posix()
    matched = {n for n in names if n == value or n.startswith(value+'/')}
    if not matched:
        # An exact UCI path component, not a substring, may identify a model.
        roots = {'/'.join(n.rstrip('/').split('/')[:i+1]) for n in names
                 for i, part in enumerate(n.rstrip('/').split('/')) if part == value}
        if len(roots) != 1: raise ValueError('Asset selection not uniquely found: '+selection)
        prefix = next(iter(roots))
        matched = {n for n in names if n == prefix or n.startswith(prefix+'/')}
    return matched


def plan(kind, local, remote, baseline, selection=None, *, newest=False):
    l, r, b = map(entries, (local, remote, baseline))
    scope = scope_entries(kind, l.keys() | r.keys() | b.keys(), selection)
    result = md.compare_sync_files(*({k:file_revision(v) for k,v in d.items() if k in scope} for d in (l,r,b)))
    if newest:
        result['resolved'] = internal_resolution(l, r, b, result)
    # A directory is structural metadata, not a separately changed asset.
    result['counts'] = {key: sum(not n.endswith('/') for n in result[key])
                        for key in ('upload','download','conflict','current')}
    return result


def apply_changes(kind, destination, source, names):
    d = entries(destination); s = entries(source)
    for name in names:
        if name in s: d[name] = s[name]
        else: d.pop(name, None)
    return validate(kind, manifest(kind, d))


def revision(doc):
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(',',':')).encode()).hexdigest()


def read_manifest(kind, path):
    if path.resolve()!=path.absolute(): raise RuntimeError('Linked library receipt')
    if not path.is_file(): return manifest(kind,{})
    if path.stat().st_size > manifest_limit(kind): raise RuntimeError('Library manifest too large')
    return validate(kind, json.loads(path.read_text('utf-8')))


def receipt_path(builds, kind, identity):
    if kind == 'stories' and identity in ('internal','beta','release'):
        return md.project_sync_receipt(builds, identity)
    return Path(builds)/'Applications/CinterForgeCraftMaster/Sync'/(kind+'-'+hashlib.sha256(identity.encode()).hexdigest()+'.json')


def update_receipt(kind, baseline, final, current, names):
    # Advance only synchronized paths; do not acknowledge incoming or outgoing
    # changes which this operation did not transfer.
    return apply_changes(kind, baseline, final, list(current)+list(names))


def remove_library_scratch(scratch, report):
    """Remove owned scratch, including Finder metadata arriving during removal."""
    def remove_metadata(func, path, exc_info):
        error = exc_info[1]
        if func is not os.rmdir or error.errno != errno.ENOTEMPTY:
            raise error
        directory = Path(path)
        remaining = sorted(directory.iterdir(), key=lambda entry: entry.name)
        if not remaining or any(not wa.is_filesystem_metadata(entry.name)
                                for entry in remaining):
            names = ', '.join(entry.name for entry in remaining) or '(none visible)'
            raise OSError(error.errno, 'Library scratch cleanup: remaining entries: ' + names,
                          str(directory)) from error
        report(f'Removing late macOS metadata from {directory}: '
               + ', '.join(entry.name for entry in remaining))
        for entry in remaining:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, onerror=remove_metadata)
            else:
                entry.unlink()
        directory.rmdir()

    shutil.rmtree(scratch, onerror=remove_metadata)


@contextmanager
def library_scratch(parent, prefix, report):
    """Clean owned work without replacing the actual transfer failure."""
    scratch = Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    try:
        yield scratch
    except BaseException as transfer_error:
        try:
            remove_library_scratch(scratch, report)
        except Exception as cleanup_error:
            report(f'Library scratch cleanup failed: {scratch}: {cleanup_error}')
            report(f'Original library failure: {type(transfer_error).__name__}: {transfer_error}')
        raise
    else:
        remove_library_scratch(scratch, report)


def checked_copy(source, destination, expected):
    if not source.is_file() or source.is_symlink(): raise RuntimeError('Missing library file: '+str(source))
    destination.parent.mkdir(parents=True, exist_ok=True)
    if 'mode' in expected and not verify_record(source, expected):
        raise RuntimeError('Library source changed: ' + str(source))
    shutil.copyfile(source, destination)
    if 'mode' in expected:
        destination.chmod(expected['mode'])
    if not verify_record(destination, expected): raise RuntimeError('Library file checksum mismatch: '+str(source))
    if 'mtime_ns' in expected:
        os.utime(destination, ns=(expected['mtime_ns'], expected['mtime_ns']))


def apply_local(root, kind, expected, desired, names, payload, scratch, report=print):
    """Check every incoming byte and destination revision before replacing files.

    The caller owns a private scratch area on the same persistent volume. Back
    up touched files so an I/O error can roll back completed file replacements.
    """
    root = safe_root(root); root.mkdir(parents=True, exist_ok=True)
    if inventory(root, kind, with_times=bool(expected.get('modified_ns'))) != expected:
        raise RuntimeError('Destination library changed; retry synchronization')
    old, new = entries(expected), entries(desired)
    names = set(names)
    # Parent directories inferred by the wire manifest can also be required by
    # an individually selected file. Track those changes for rollback.
    names |= {n for n in old.keys() | new.keys() if n.endswith('/') and old.get(n)!=new.get(n)}
    if desired != apply_changes(kind, expected, desired, names):
        raise RuntimeError('Library delta changes unselected files')
    incoming = {n for n in names if not n.endswith('/') and n in new}
    if set(payload) != incoming: raise RuntimeError('Unexpected library payload members')
    for name in incoming:
        if not verify_record(payload[name], new[name]): raise RuntimeError('Library payload checksum mismatch: '+name)
    # Validate all paths before any mutation. Directory/file type changes are
    # intentionally rejected if other, unselected content would be overwritten.
    for name in names: target(root, name)
    saved = {}; installed = []; made_dirs = []; removed_dirs = []
    backup = scratch/'Original'; backup.mkdir()
    def move(source, destination):
        try: os.replace(source,destination)
        except OSError as exc:
            if exc.errno!=errno.EXDEV: raise
            checked_copy(source,destination,record(source, with_mode=kind == 'content', with_time=True)); source.unlink()
    def parents(path):
        missing=[]; current=path
        while not current.exists() and current!=root:
            missing.append(current); current=current.parent
        for directory in reversed(missing): directory.mkdir(); made_dirs.append(directory)
    try:
        for name in sorted(names):
            if name.endswith('/') or name not in old: continue
            path = target(root,name); out = backup/name; out.parent.mkdir(parents=True,exist_ok=True)
            move(path,out); saved[name] = out
        for name in sorted((n for n in names if n.endswith('/') and n not in new), key=lambda n:-n.count('/')):
            path = target(root,name)
            if path.is_dir():
                try: path.rmdir(); removed_dirs.append(path)
                except OSError:
                    # Ignore Finder metadata, never remove unrelated content.
                    if any(not ignored(kind,p.relative_to(root).as_posix()) for p in path.iterdir()): raise
                    # Metadata must not prevent deletion of an authored folder.
                    for p in path.iterdir():
                        if p.is_dir() and not p.is_symlink(): shutil.rmtree(p)
                        else: p.unlink()
                    path.rmdir(); removed_dirs.append(path)
        for name in sorted(n for n in names if n.endswith('/') and n in new):
            path=target(root,name)
            parents(path)
        for i,name in enumerate(sorted(incoming),1):
            path = target(root,name); parents(path.parent)
            if path.exists(): raise RuntimeError('Destination path unexpectedly exists: '+name)
            report(f'Installing {i}/{len(incoming)}: {name}')
            # Copy to destination volume then atomically replace. A selected
            # local folder may be on a different volume from Builds.
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='Library-',delete=False) as stream:
                pending=Path(stream.name)
            try: checked_copy(payload[name],pending,new[name]); os.replace(pending,path); installed.append(path)
            finally: pending.unlink(missing_ok=True)
        for name in sorted(n for n in names if not n.endswith('/') and n not in new): report('Removed: '+name)
        # Legacy entries have no original timestamp; filesystem time precision
        # also varies across hosts. Verify the complete content and modes.
        if revisions(inventory(root,kind)) != revisions(desired):
            raise RuntimeError('Library verification failed after installation')
    except BaseException:
        for path in reversed(installed): path.unlink(missing_ok=True)
        for path in reversed(made_dirs):
            try: path.rmdir()
            except OSError: pass
        for path in reversed(removed_dirs): path.mkdir(parents=True,exist_ok=True)
        for name,out in saved.items():
            path=target(root,name); path.parent.mkdir(parents=True,exist_ok=True); move(out,path)
        raise


def write_request(path, request):
    path.write_text(json.dumps(request, sort_keys=True), encoding='utf-8')
    if path.stat().st_size > 2*MAX_MANIFEST: raise RuntimeError('Library request too large')


def read_request(path):
    if path.stat().st_size > 2*MAX_MANIFEST: raise RuntimeError('Library request too large')
    return json.loads(path.read_text('utf-8'))


def payload_zip(archive, files, request, scratch, report):
    from lifecycle.deployment import zip_files
    info = scratch/'Request.json'; write_request(info,request)
    zip_files({'Request.json':info, **{'Files/'+n:p for n,p in files.items()}},archive,report)


def unpack_payload(archive, scratch, report):
    from lifecycle.deployment import extract
    scratch.mkdir(); extract(archive,scratch,report)
    info = scratch/'Request.json'
    request=read_request(info)
    payload = {p.relative_to(scratch/'Files').as_posix():p for p in (scratch/'Files').rglob('*') if p.is_file()}
    if any(p != info and not p.is_relative_to(scratch/'Files') for p in scratch.rglob('*') if p.is_file()):
        raise RuntimeError('Unexpected library archive member')
    return request,payload


def remote_sync(cfg, action, kind, *args):
    """Executed as the CraftMaster service owner under the deployment lock."""
    from lifecycle import deployment as dep
    data = Path(cfg['dataRoot'])
    root = data / 'Projects' if kind == 'stories' else data / 'Builds' / ROOTS[kind]
    if action == 'report':
        print(json.dumps(inventory(root,kind,missing_ok=True),sort_keys=True),flush=True); return
    archive=Path(args[0]); token=args[1]
    if not re.fullmatch(r'[a-f0-9]{32}',token): raise ValueError('Invalid library transfer token')
    work=data/'Backups'; work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='LibraryWork-',dir=work) as tmp:
        scratch=Path(tmp); request,payload=unpack_payload(archive,scratch/'Payload',dep._say)
        if request.get('kind') != kind or request.get('action') not in ('publish','setup'): raise RuntimeError('Invalid library request')
        expected=validate(kind,request['expected']); actual=inventory(root,kind,missing_ok=True)
        if actual!=expected: raise RuntimeError('Server library changed; retry synchronization')
        names=request['names']
        if not isinstance(names,list) or len(names)!=len(set(names)): raise RuntimeError('Invalid library selection')
        for name in names:
            wa.safe_member(name.rstrip('/'))
            if ignored(kind,name.rstrip('/')): raise RuntimeError('Reserved library member in request')
        if request['action']=='publish':
            desired=validate(kind,request['desired'])
            apply_local(root,kind,expected,desired,names,payload,scratch,dep._say)
        else:
            if payload: raise RuntimeError('Unexpected download request payload')
            files={n:target(root,n) for n in names if n in actual['files']}
            transfer=work/('Library-'+token); transfer.mkdir(mode=0o700)
            try:
                payload_zip(transfer/'Delta.zip',files,{'kind':kind,'manifest':actual},scratch,dep._say)
                if inventory(root,kind)!=actual: raise RuntimeError('Server library changed during packaging')
            except BaseException:
                shutil.rmtree(transfer); raise


class ServerTransport:
    def __init__(self, ssh, controller, kind, scratch, report):
        self.ssh=ssh; self.controller=controller; self.kind=kind; self.scratch=scratch; self.report=report
    def get_manifest(self):
        raw=self.ssh.capture_operation(self.controller,'library-report',self.kind)
        if len(raw)>MAX_MANIFEST: raise RuntimeError('Server library manifest too large')
        return validate(self.kind,json.loads(raw))
    def push(self, expected, desired, names, files):
        import uuid
        archive=self.scratch/'Push.zip'
        payload_zip(archive,files,{'kind':self.kind,'action':'publish','expected':expected,
                                 'desired':desired,'names':sorted(names)},self.scratch,self.report)
        remote,checksum=self.ssh.upload(archive)
        self.ssh.operation(self.controller,'library-sync',self.kind,remote,checksum,uuid.uuid4().hex)
        if self.get_manifest()!=desired: raise RuntimeError('Server library verification failed')
    def pull(self, expected, names):
        import uuid
        token=uuid.uuid4().hex; archive=self.scratch/'PullRequest.zip'
        payload_zip(archive,{}, {'kind':self.kind,'action':'setup','expected':expected,
                                 'names':sorted(names)},self.scratch,self.report)
        remote,checksum=self.ssh.upload(archive)
        self.ssh.operation(self.controller,'library-sync',self.kind,remote,checksum,token)
        try:
            local=self.scratch/'Pull.zip'
            self.ssh.download(self.ssh.data+'/Backups/Library-'+token+'/Delta.zip',local)
            doc,files=unpack_payload(local,self.scratch/'Download',self.report)
            if doc.get('kind')!=self.kind or validate(self.kind,doc['manifest'])!=expected:
                raise RuntimeError('Server library snapshot changed')
            return files
        finally:
            self.ssh.operation(self.controller,'library-clean',token)


def asset_prefix(cfg, channel):
    # Preserve Terminal's existing provider-aware path and optional override.
    provider=str(cfg.get('object_prefix') or '').strip('/')
    explicit=os.environ.get('CINTERFORGE_ASSETS_CLOUDFLARE_PREFIX','').strip().strip('/')
    if explicit:
        base=(provider if provider.endswith('/assets') else provider+'/assets') if explicit=='assets' and provider and provider!='assets' else explicit
    elif not provider: base='assets'
    elif provider=='assets' or provider.endswith('/assets'): base=provider
    else: base=provider+'/assets'
    return base+('/beta' if channel=='beta' else '')


class R2Transport:
    def __init__(self, cfg, channel, kind, scratch, report):
        from lifecycle import r2_transport as r2
        self.r2=r2; self.cfg=cfg; self.kind=kind; self.scratch=scratch; self.report=report
        if kind == 'content':
            if channel != 'internal':
                raise ValueError('Builds content synchronization is internal only')
            provider = str(cfg.get('object_prefix') or '').strip('/')
            base = '/'.join(filter(None, (provider, 'BuildsContent')))
            self.prefix = base + '/Files'
            self.index = base + '/index.json'
        elif kind=='assets':
            self.prefix=asset_prefix(cfg,channel); self.index=self.prefix+'/index.json'
        else:
            prefix=md.projects_prefix(channel); self.prefix=prefix+'/Projects'; self.index=prefix+'/Projects.json'
    def _read_index(self, key):
        from urllib.error import HTTPError

        try:
            _, _, raw = self.r2._request(self.cfg, 'GET', key=key)
        except (RuntimeError, HTTPError) as exc:
            cause = exc if isinstance(exc, HTTPError) else exc.__cause__
            if isinstance(cause, HTTPError) and cause.code == 404:
                return None
            raise
        if len(raw) > manifest_limit(self.kind):
            raise RuntimeError('R2 library manifest too large: ' + key)
        return validate(self.kind, json.loads(raw))

    def get_manifest(self):
        doc = self._read_index(self.index)
        first_read = not hasattr(self, 'manifest_exists')
        self.manifest_exists = doc is not None
        if first_read:
            bucket = self.cfg.get('bucket', '')
            if doc is None:
                self.report(f'R2 {self.kind} manifest MISSING (404): bucket={bucket} key={self.index}')
                # A configured object prefix is not the bucket name. Do not
                # silently bootstrap a second Content library if the existing
                # index lives at the bucket root instead.
                if self.kind == 'content' and self.index != 'BuildsContent/index.json':
                    alternate = 'BuildsContent/index.json'
                    other = self._read_index(alternate)
                    if other is not None:
                        raise RuntimeError(f'Content manifest exists at bucket={bucket} key={alternate} '
                                           f'({len(other["files"])} files), not configured key={self.index}; '
                                           'correct the Content destination before publishing')
                    self.report(f'R2 Content alternate manifest also missing: bucket={bucket} key={alternate}')
            else:
                self.report(f'R2 {self.kind} manifest FOUND: bucket={bucket} key={self.index} files={len(doc["files"])}')
        return doc if doc is not None else manifest(self.kind, {})

    def content_uploads(self, expected, desired, files):
        """Reuse existing objects by verified SHA-256, including interrupted publishes.

        The live index remains the committed library. A local durable receipt binds
        verified bytes to the R2 object ETag, not a temporary staging timestamp.
        An orphan with different bytes has no trustworthy author revision; fail
        before overwriting it. Never infer authority from the R2 upload date.
        """
        import sqlite3
        from contextlib import closing

        remote = self.r2._list_remote(self.cfg, self.prefix)
        self.report(f'Content remote objects: {len(remote)} at {self.prefix}/')
        cache_path = self.verification_cache
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        if cache_path.is_symlink():
            raise RuntimeError('Linked content verification receipt: ' + str(cache_path))
        namespace = json.dumps([self.cfg.get('endpoint_url', ''),
                                self.cfg.get('bucket', ''), self.prefix])
        with closing(sqlite3.connect(cache_path)) as cache:
            cache.execute('CREATE TABLE IF NOT EXISTS verified ('
                          'namespace TEXT, name TEXT, etag TEXT, size INTEGER, sha256 TEXT, '
                          'PRIMARY KEY(namespace, name))')
            cache.commit()

            def remember(name, etag, size, sha256):
                if etag:
                    with cache:
                        cache.execute('INSERT OR REPLACE INTO verified VALUES (?, ?, ?, ?, ?)',
                                      (namespace, name, etag, size, sha256))

            def remote_hash(name, object_info):
                etag = object_info.get('etag', '')
                size = object_info['size']
                row = cache.execute('SELECT sha256 FROM verified WHERE namespace=? '
                                    'AND name=? AND etag=? AND size=?',
                                    (namespace, name, etag, size)).fetchone() if etag else None
                if row:
                    return row[0]
                with tempfile.TemporaryDirectory(prefix='Verify-', dir=self.scratch) as tmp:
                    check = Path(tmp) / 'object'
                    actual_etag = self.r2._get_file(self.cfg, self.prefix+'/'+name, check,
                                                   expected_size=size)
                    if actual_etag and etag and actual_etag != etag:
                        raise RuntimeError('R2 content object changed during verification: ' + name)
                    actual = record(check)
                    if actual['bytes'] != size:
                        raise RuntimeError('R2 content object size changed: ' + name)
                    remember(name, actual_etag, size, actual['sha256'])
                    return actual['sha256']

            pending = []
            reused = 0
            self.report(f'Checking {len(files)} candidate Content files against R2 before uploading')
            for position, (name, path) in enumerate(sorted(files.items()), 1):
                if position == 1 or position % 100 == 0 or position == len(files):
                    self.report(f'Content verification {position}/{len(files)}')
                entry = desired['files'][name]
                old = expected['files'].get(name)
                info = remote.get(name)
                if info is None:
                    if old is not None:
                        raise RuntimeError('Committed content object missing: ' + self.prefix+'/'+name)
                    pending.append((name, path))
                    continue
                # A previous interrupted publication may already contain the new
                # bytes. Verify an existing object once; subsequent runs use its
                # durable ETag-bound SHA-256 receipt.
                actual_hash = remote_hash(name, info)
                if (actual_hash, info['size']) == (entry['sha256'], entry['bytes']):
                    reused += 1
                    continue
                if old is None or (actual_hash, info['size']) != (old['sha256'], old['bytes']):
                    raise RuntimeError('Unindexed or changed R2 content object differs from local and '
                                       'committed revisions; original modification time unknown: '
                                       + self.prefix+'/'+name)
                pending.append((name, path))
            self.report(f'Content transfer plan: {len(pending)} uploads, {reused} verified objects reused')
            for i, (name, path) in enumerate(pending, 1):
                entry = desired['files'][name]
                key = self.prefix+'/'+name
                self.report(f'Uploading {i}/{len(pending)}: {name}')
                self.r2._put_file(self.cfg, key, path)
                with tempfile.TemporaryDirectory(prefix='Verify-', dir=self.scratch) as tmp:
                    check = Path(tmp)/'object'
                    etag = self.r2._get_file(self.cfg, key, check, expected_size=entry['bytes'])
                    actual = record(check)
                    if (actual['sha256'], actual['bytes']) != (entry['sha256'], entry['bytes']):
                        raise RuntimeError('R2 library upload verification failed: ' + name)
                    remember(name, etag, entry['bytes'], entry['sha256'])
            return len(pending), reused

    def push(self, expected, desired, names, files):
        manifest_was_present = getattr(self, 'manifest_exists', None)
        if (self.get_manifest() != expected or
                (manifest_was_present is not None and self.manifest_exists != manifest_was_present)):
            raise RuntimeError('Remote library changed; retry synchronization')
        self.r2._cache_purge_settings(self.cfg)
        if self.kind == 'content':
            uploaded, reused = self.content_uploads(expected, desired, files)
            self.report(f'Content payloads: {uploaded} uploaded, {reused} reused; committing manifest')
        else:
            ordered_files = sorted(files.items())
            for i,(name,path) in enumerate(ordered_files,1):
                entry=desired['files'][name]
                self.report(f'Uploading {i}/{len(files)}: {name}')
                key = self.prefix + '/' + name
                try:
                    self.r2._put_file(self.cfg, key, path)
                    with library_scratch(self.scratch, 'Verify-', self.report) as tmp:
                        check = tmp / path.name
                        self.r2._get_file(self.cfg, key, check, expected_size=entry['bytes'])
                        if 'mode' in entry:
                            check.chmod(entry['mode'])
                        if not verify_record(check, entry):
                            raise RuntimeError('R2 library upload verification failed: ' + name)
                except Exception as error:
                    self.report(f'R2 library upload failed for {key}: {type(error).__name__}: {error}')
                    raise
        if (self.get_manifest() != expected or
                (manifest_was_present is not None and self.manifest_exists != manifest_was_present)):
            raise RuntimeError('Concurrent R2 library publication; retry after review')
        index=self.scratch/'Index.json'; index.write_text(json.dumps(desired,sort_keys=True),encoding='utf-8')
        self.r2._put_file(self.cfg,self.index,index)
        if self.get_manifest()!=desired: raise RuntimeError('R2 library index verification failed')
        # Only explicitly deleted, previously synchronized objects are removed.
        for name in sorted(n for n in names if n in expected['files'] and n not in desired['files']):
            self.r2._request(self.cfg,'DELETE',key=self.prefix+'/'+name); self.report('Removed: '+name)
        self.r2.purge_bucket_cache(self.cfg)
    def pull(self, expected, names):
        result={}
        for i,name in enumerate(sorted(n for n in names if n in expected['files']),1):
            entry=expected['files'][name]; path=self.scratch/'Download'/name
            self.report(f'Downloading {i}: {name}')
            self.r2._get_file(self.cfg,self.prefix+'/'+name,path,expected_size=entry['bytes'])
            if 'mode' in entry:
                path.chmod(entry['mode'])
            if not verify_record(path, entry): raise RuntimeError('R2 library download verification failed: '+name)
            result[name]=path
        if self.get_manifest()!=expected: raise RuntimeError('Remote library changed during download')
        return result


def synchronize(root, builds, kind, identity, transport, action, scratch, *, selection=None, replace=False, require_equal=False, expected_local=None, report=print):
    root=safe_root(root)
    newest = identity == 'internal' and isinstance(transport, R2Transport)
    local=inventory(root,kind,missing_ok=action!='publish',with_times=newest); remote=transport.get_manifest()
    if kind == 'content':
        if action == 'publish':
            require_content_folders(local, 'Local Builds')
        elif action == 'setup':
            require_content_folders(remote, 'Published library')
    if expected_local is not None and revisions(local)!=revisions(expected_local):
        raise RuntimeError('Local library changed between publication destinations; retry')
    receipt=receipt_path(builds,kind,identity); baseline=read_manifest(kind,receipt)
    if kind == 'content' and isinstance(transport, R2Transport):
        report(f'Content local receipt: {receipt} files={len(baseline["files"])}')
        if not transport.manifest_exists and entries(baseline):
            raise RuntimeError('Previously synchronized Content manifest is missing at '
                               + transport.index + '; verify the configured bucket and key. '
                               'Refusing to treat a committed library as empty.')
        transport.verification_cache = receipt.with_suffix('.verified.sqlite3')
    status=plan(kind,local,remote,baseline,selection,newest=newest and not replace)
    for name, decision in status.get('resolved', {}).items():
        report(f'Automatically resolved {name}: {decision["direction"]} ({decision["reason"]})')
    if kind == 'content':
        report(f'Content manifest comparison: local={len(local["files"])} remote={len(remote["files"])} '
               f'current={status["counts"]["current"]} upload={status["counts"]["upload"]} '
               f'download={status["counts"]["download"]} conflicts={status["counts"]["conflict"]}')
    if action=='report':
        if kind == 'content' and isinstance(transport, R2Transport):
            count = len(transport.r2._list_remote(transport.cfg, transport.prefix))
            report(f'Content remote objects: {count} at {transport.prefix}/')
        return status
    if action not in ('publish','setup'): raise ValueError('Unknown library operation')
    if replace and action=='setup' and not entries(remote) and entries(local):
        raise RuntimeError('Refusing to replace a populated local library from an empty source')
    direction='upload' if action=='publish' else 'download'
    opposite='download' if action=='publish' else 'upload'
    if replace:
        # Explicit one-way mirror within the selected resource only. Never
        # infer authority from timestamps or silently resolve a conflict.
        names=sorted(set(status[direction]+status[opposite]+status['conflict']))
    else:
        if status['conflict']:
            raise RuntimeError('Library synchronization conflicts; both versions preserved: '+', '.join(status['conflict']))
        if require_equal and status[opposite]:
            raise RuntimeError('Library has incoming changes; synchronize first or explicitly use --replace: '+', '.join(status[opposite][:10]))
        names=status[direction]
    if not names:
        final=local if action=='setup' else remote
    elif action=='publish':
        files={}
        local_entries = entries(local)
        if newest:
            # If a committed revision must be restored to the other side,
            # publish its original source time, not a local copy/touch time.
            previous = entries(baseline)
            for name in names:
                entry, prior = local_entries.get(name), previous.get(name)
                if entry is not None and prior is not None and file_revision(entry) == file_revision(prior):
                    local_entries[name] = prior
        final=apply_changes(kind,remote,manifest(kind,local_entries),names)
        for name in names:
            if name not in local['files']: continue
            captured=scratch/'Upload'/name
            checked_copy(target(root,name),captured,local_entries[name]); files[name]=captured
        if inventory(root,kind,with_times=newest)!=local: raise RuntimeError('Local library changed during capture')
        transport.push(remote,final,names,files)
    else:
        final=apply_changes(kind,local,remote,names)
        payload=transport.pull(remote,names)
        # Preserve ambiguous legacy/equal-time edits without asking an artist
        # to choose a revision. Known older files need no special backup.
        local_entries = entries(local)
        for name in names:
            decision = status.get('resolved', {}).get(name, {})
            if (name in local['files'] and name in remote['files'] and
                    decision.get('reason', '').startswith(('legacy timestamp', 'equal timestamp'))):
                entry = local_entries[name]
                recovered = receipt.parent / 'Recovered' / kind / entry['sha256'] / name
                if not recovered.is_file() or not verify_record(recovered, entry):
                    checked_copy(target(root,name),target(receipt.parent, recovered.relative_to(receipt.parent).as_posix()),entry)
                report(f'Ambiguous local revision retained at {recovered}')
        apply_local(root,kind,local,final,names,payload,scratch,report)
    if action=='publish' and inventory(root,kind,with_times=newest)!=local:
        raise RuntimeError('Local library changed during publication; retry')
    # Identical bytes inherit the published time, not the local copy time.
    synchronized_source = entries(final)
    if newest:
        remote_entries = entries(remote)
        for name in status['current']:
            if name in remote_entries:
                synchronized_source[name] = remote_entries[name]
            else:
                synchronized_source.pop(name, None)
    synchronized = update_receipt(kind,baseline,manifest(kind,synchronized_source),status['current'],names)
    md.json_write(receipt,synchronized)
    report(f'{kind.title()} {action}: {sum(not n.endswith("/") for n in names)} file changes; '
           f'{0 if replace else status["counts"][opposite]} changes pending opposite direction')
    return status


def operation(driver, kind, action, destination, selection=None, *, root=None, replace=False, require_equal=False, expected_local=None):
    from lifecycle import deployment as dep
    if kind != 'content' and kind not in ROOTS: raise ValueError('Unknown library')
    if kind == 'content' and destination != 'internal':
        raise ValueError('Builds content synchronization is internal only')
    if action=='publish' and os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS')=='1':
        raise RuntimeError('Publishing disabled on this machine')
    root=Path(root) if root is not None else library_root(driver.BUILDS,kind)
    if kind == 'content':
        from lifecycle.application_paths import application_root
        work = application_root() / 'Intermediates' / 'CinterForgeCraftMaster'
    else:
        work = driver.ROOT / 'Intermediates'
    work.mkdir(parents=True, exist_ok=True)
    with library_scratch(work, 'Library-', driver.say) as scratch:
        if destination in driver.CHANNELS:
            cfg=driver.cloudflare_config(driver.CHANNELS[destination][0])
            transport=R2Transport(cfg,destination,kind,scratch,driver.say)
            return synchronize(root,driver.BUILDS,kind,destination,transport,action,scratch,selection=selection,replace=replace,require_equal=require_equal,expected_local=expected_local,report=driver.say)
        cfg=dep.target(destination); ssh=dep.SSH(cfg,driver,name=destination)
        identity='ssh:'+cfg['sshUser']+'@'+cfg['host']+':'+str(cfg['sshPort'])+':'+cfg['dataRoot']
        with ssh.authentication(scratch):
            controller=ssh.controller(scratch)
            transport=ServerTransport(ssh,controller,kind,scratch,driver.say)
            return synchronize(root,driver.BUILDS,kind,identity,transport,action,scratch,selection=selection,replace=replace,require_equal=require_equal,expected_local=expected_local,report=driver.say)
