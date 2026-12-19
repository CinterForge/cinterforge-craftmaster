"""CraftMaster-owned native Java provisioning and foreground controller adapter.

CraftMaster owns the server controller, generation and conversion. The exact
Stage data closure supplies that controller and its Mojang version pins.
No VM on a user's native Java host, no new server implementation, no install
or consent at application startup. Developer Setup can prepare foreign JDK
archives without executing them; Test and the runtime reuse verified bytes.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen
import zipfile

TARGETS = {'Darwin': 'mac', 'Linux': 'linux', 'Windows': 'win'}
VERSION = '25.0.5.1+2'
TAG = 'jdk-' + VERSION
RELEASE = 'https://api.github.com/repos/adoptium/temurin25-binaries/releases/tags/' + quote(TAG, safe='')
BASE = 'https://github.com/adoptium/temurin25-binaries/releases/download/' + quote(TAG, safe='') + '/'
VERIFY_ERRORS = (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError)


def hosting_directory(server_root: Path, world: Path) -> Path:
    """Same per-save server runtime used by java_server.prepare."""
    import hashlib
    identity = hashlib.sha256(os.fsencode(os.path.normcase(str(world.absolute())))).hexdigest()
    return server_root.absolute() / identity / 'Hosting'


def hosting_properties_defaults(port=25565):
    # CraftMaster's first-launch configuration; the native JAR adds its full
    # property catalog when it starts. Do not guess version-specific defaults.
    return {'server-port': str(port), 'server-ip': '', 'online-mode': 'true',
            'white-list': 'false', 'enable-rcon': 'false', 'enable-query': 'false',
            'broadcast-console-to-ops': 'false', 'broadcast-rcon-to-ops': 'false',
            'motd': 'CinterForge', 'level-type': 'minecraft:normal', 'level-seed': '',
            'generate-structures': 'true', 'gamemode': 'survival', 'difficulty': 'normal',
            'pause-when-empty-seconds': '-1', 'region-file-compression': 'deflate',
            'spawn-protection': '16'}


def log(message):
    print('[Java] ' + str(message), flush=True)


def provider(data: Path, *, staged=True, reference_root: Path | None = None):
    """Load the owning implementation; do not copy or modify its pins."""
    if staged:
        manifest = json.loads((data.parent / 'manifest.json').read_text('utf-8'))
        if manifest.get('schema') != 'cinterforge.craftmaster.stage.v1':
            raise RuntimeError('Invalid CraftMaster Stage receipt')
        import hashlib
        names = ('minecraft_data.py', 'application_paths.py', 'story_paths.py',
                 'world_artifacts.py', 'java_server.py', 'JavaGenerate.mcfunction', 'CinterForgeJava.py')
        if (data / 'JavaRelease.json').exists() or 'data/JavaRelease.json' in manifest.get('files', {}):
            names += ('JavaRelease.json',)
        for name in names:
            path = data / name
            if path.is_symlink() or not path.is_file():
                raise RuntimeError('Missing packaged Java controller resource: ' + name)
            with path.open('rb') as f:
                actual = hashlib.file_digest(f, 'sha256').hexdigest()
            if actual != manifest.get('files', {}).get('data/' + name):
                raise RuntimeError('CraftMaster Java resource checksum mismatch: ' + name)
    if staged and reference_root is not None:
        raise ValueError('Packaged Java provider cannot use mutable reference data')
    spec = importlib.util.spec_from_file_location('_cinter_java_data', data / 'minecraft_data.py')
    module = importlib.util.module_from_spec(spec)
    if reference_root is not None:
        # Terminal's managed build HOME may differ from its login user's saves.
        # Bind the same explicit owner reference root used by its Setup subprocess.
        module._native_reference_root = Path(reference_root)
    spec.loader.exec_module(module)
    if staged and module.MAC_JDK_VERSION != VERSION:
        raise RuntimeError('CraftMaster Java version pins differ; rebuild the owner')
    return module


def native_target():
    target = TARGETS.get(platform.system())
    machine = platform.machine().casefold()
    arch = 'aarch64' if machine in ('arm64', 'aarch64') else 'x64' if machine in ('amd64', 'x86_64') else None
    if not target or not arch or (target in ('linux', 'win') and arch != 'x64'):
        raise RuntimeError('Unsupported native Java platform/architecture')
    return target, arch


def archive_name(target, arch):
    if target not in ('mac','linux','win') or arch not in ('x64','aarch64') or (target != 'mac' and arch != 'x64'):
        raise ValueError('Unsupported Java archive target')
    os_name = 'windows' if target == 'win' else target
    suffix = 'zip' if target == 'win' else 'tar.gz'
    return f'OpenJDK25U-jdk_{arch}_{os_name}_hotspot_25.0.5.1_2.{suffix}'


def _asset(target, arch, cm):
    name = archive_name(target, arch)
    if target == 'mac':
        _, digest = cm.MAC_JDK_PINS['arm64' if arch == 'aarch64' else 'x86_64']
        return {'filename': name, 'url': BASE + name, 'sha256': digest}
    # Exact upstream release and asset, not a guessed hash or a floating latest.
    # The GitHub release's official SHA-256 is mandatory and persisted locally.
    with urlopen(Request(RELEASE, headers={'User-Agent':'CinterForgeCraftMaster/Java','Accept':'application/vnd.github+json'}),timeout=90) as response:
        if urlsplit(response.geturl()).scheme != 'https':
            raise RuntimeError('Untrusted Java release metadata redirect')
        release = json.loads(response.read(8*1024*1024))
    if release.get('tag_name') != TAG or release.get('draft') or release.get('prerelease'):
        raise RuntimeError('Unexpected Temurin release metadata')
    matches = [item for item in release.get('assets',[]) if item.get('name') == name and item.get('state') == 'uploaded']
    if len(matches) != 1:
        raise RuntimeError('Pinned Temurin platform archive unavailable: ' + name)
    entry = matches[0]
    digest = str(entry.get('digest') or '')
    url = str(entry.get('browser_download_url') or '')
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',digest) or urlsplit(url).hostname != 'github.com' or urlsplit(url).scheme != 'https' or unquote(urlsplit(url).path) != '/adoptium/temurin25-binaries/releases/download/'+TAG+'/'+name:
        raise RuntimeError('Missing verified Temurin release SHA-256 or unexpected URL')
    return {'filename':name,'url':url,'sha256':digest[7:]}


def _root(root, target, arch):
    path = Path(root).absolute() / 'JDK' / target / arch / VERSION
    if any(p.is_symlink() for p in (path,*path.parents)):
        raise RuntimeError('Linked Java runtime path')
    return path


def _java_relative(directory, target):
    pattern = '*/Contents/Home/bin/java' if target == 'mac' else '*/bin/java.exe' if target == 'win' else '*/bin/java'
    paths = list(directory.glob(pattern))
    if len(paths) != 1 or not paths[0].is_file() or not paths[0].resolve().is_relative_to(directory.resolve()):
        raise RuntimeError('Unexpected native JDK archive layout')
    return paths[0].relative_to(directory).as_posix()


def _extract(archive, directory, target):
    if target == 'win':
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                name = member.filename
                path = Path(name)
                if ('\\' in name or ':' in name or path.is_absolute() or '..' in path.parts or
                        stat.S_ISLNK(member.external_attr >> 16) or not (directory/path).resolve().is_relative_to(directory.resolve())):
                    raise RuntimeError('Unsafe Windows JDK ZIP member: ' + name)
            z.extractall(directory)
    else:
        # Same verified-archive extraction strategy as CraftMaster Mac Setup;
        # no unsupported tarfile filter keyword on Python 3.11.
        tar = shutil.which('tar')
        if not tar:
            raise RuntimeError('Native tar required to extract verified JDK')
        subprocess.run([tar,'-xzf',str(archive),'-C',str(directory),'--no-same-owner','--no-same-permissions'],check=True)


def verify_jdk(root, target, arch, cm, *, execute=False):
    path = _root(root,target,arch)
    receipt_path = path/'Runtime.json'
    if receipt_path.is_symlink() or (path/'Runtime').is_symlink():
        raise RuntimeError('Linked native Java receipt or runtime')
    receipt = cm.json_read(receipt_path)
    filename = archive_name(target,arch)
    digest = receipt['archive_sha256']
    if receipt['version'] != VERSION or not re.fullmatch(r'[0-9a-f]{64}',digest):
        raise RuntimeError('Invalid native Java receipt')
    if target == 'mac' and digest != cm.MAC_JDK_PINS['arm64' if arch == 'aarch64' else 'x86_64'][1]:
        raise RuntimeError('Mac Java archive receipt does not match CraftMaster pin')
    archive = path/filename
    java = (path/'Runtime'/receipt['java']).resolve(strict=True)
    if archive.is_symlink() or cm.digest(archive) != digest or not java.is_relative_to((path/'Runtime').resolve()) or cm.digest(java) != receipt['java_sha256']:
        raise RuntimeError('Native Java runtime failed verification')
    if execute:
        cm.java_command(java)
        output = subprocess.check_output([str(java),'-version'],stderr=subprocess.STDOUT,text=True,timeout=30)
        if VERSION not in output:
            raise RuntimeError('Unexpected Java runtime version')
    return java


def provision_jdk(root, target, arch, cm, *, execute=False, cached_archive=None):
    """Install the pinned runtime, optionally from an offline Mac Setup archive."""
    try:
        return verify_jdk(root,target,arch,cm,execute=execute)
    except VERIFY_ERRORS:
        pass
    path = _root(root,target,arch)
    path.mkdir(parents=True,exist_ok=True)
    if cached_archive is not None:
        if target != 'mac':
            raise ValueError('Offline Setup archive adoption requires macOS')
        # The owner already pins the exact Mac archive; no metadata lookup or
        # network fallback is permitted when adopting the developer runtime.
        _, pin = cm.MAC_JDK_PINS['arm64' if arch == 'aarch64' else 'x86_64']
        entry = {'filename': archive_name(target, arch), 'sha256': pin}
    else:
        entry = _asset(target,arch,cm)
    archive = path/entry['filename']
    if archive.is_symlink():
        raise RuntimeError('Linked Java archive destination')
    def validate(p):
        if cm.digest(p) != entry['sha256']:
            raise RuntimeError('Temurin archive SHA-256 mismatch')
    if cached_archive is not None:
        cached_archive = Path(cached_archive).absolute()
        if (any(p.is_symlink() for p in (cached_archive, *cached_archive.parents)) or
                not cached_archive.is_file()):
            raise RuntimeError('Verified local Mac Setup JDK archive unavailable: ' + str(cached_archive))
        validate(cached_archive)
        if not archive.is_file() or cm.digest(archive) != entry['sha256']:
            with tempfile.TemporaryDirectory(prefix='JavaArchive-', dir=path) as tmp:
                pending_archive = Path(tmp)/entry['filename']
                shutil.copy2(cached_archive, pending_archive)
                validate(pending_archive)
                os.replace(pending_archive, archive)
        log('Using verified local Mac Setup JDK archive: ' + str(cached_archive))
    else:
        cm._download(entry['url'],archive,log,validator=validate)
    with tempfile.TemporaryDirectory(prefix='Java-',dir=path) as tmp:
        pending = Path(tmp)/'Runtime';pending.mkdir()
        log('Extracting verified '+entry['filename'])
        _extract(archive,pending,target)
        relative = _java_relative(pending,target)
        java = pending/relative
        if execute:
            cm.java_command(java)
            output = subprocess.check_output([str(java), '-version'], stderr=subprocess.STDOUT, text=True, timeout=30)
            if VERSION not in output:
                raise RuntimeError('Unexpected downloaded Java runtime version')
        receipt = {'version':VERSION,'archive_sha256':entry['sha256'],'java':relative,'java_sha256':cm.digest(java)}
        destination = path/'Runtime'
        receipt_path = path/'Runtime.json'
        if destination.is_symlink() or receipt_path.is_symlink():
            raise RuntimeError('Linked Java runtime destination or receipt')
        # Do not destroy the previous runtime if publishing its replacement fails.
        retired = Path(tmp)/'PreviousRuntime'
        if destination.exists():
            os.replace(destination, retired)
        try:
            os.replace(pending,destination)
            cm.json_write(receipt_path,receipt)
        except BaseException:
            if destination.exists():
                shutil.rmtree(destination)
            if retired.exists():
                os.replace(retired,destination)
            raise
    return verify_jdk(root,target,arch,cm,execute=execute)


def server_jar(root, cm, *, acquire=False, cached=None, cache_only=False):
    root = Path(root).absolute()
    if any(p.is_symlink() for p in (root,*root.parents)):
        raise RuntimeError('Linked Java server runtime path')
    target = root/f'minecraft_server_{cm.JAVA_VERSION}.jar'
    if target.is_symlink():
        raise RuntimeError('Linked server JAR')
    if target.is_file() and cm.digest(target,'sha1') == cm.SERVER_SHA1:
        return target
    if not acquire:
        raise RuntimeError(f'Official Minecraft Java {cm.JAVA_VERSION} server JAR missing or checksum mismatch')
    if cached and cached.is_file() and not cached.is_symlink() and cm.digest(cached,'sha1') == cm.SERVER_SHA1:
        root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='ServerJar-', dir=root) as tmp:
            pending = Path(tmp)/target.name
            shutil.copy2(cached,pending)
            if cm.digest(pending,'sha1') != cm.SERVER_SHA1:
                raise RuntimeError('Cached Java server JAR changed during copy')
            os.replace(pending,target)
    else:
        if cache_only:
            raise RuntimeError(f'Verified local Minecraft Java {cm.JAVA_VERSION} JAR unavailable; run CraftMaster Setup')
        metadata = root/'version.json'
        cm._download(cm.VERSION_URL,metadata,log,sha1=cm.VERSION_SHA1)
        info = cm.json_read(metadata)
        entry = info['downloads']['server']
        if info['id'] != cm.JAVA_VERSION or entry['sha1'] != cm.SERVER_SHA1:
            raise RuntimeError('Mojang metadata does not match CraftMaster server pin')
        cm._download(entry['url'],target,log,sha1=cm.SERVER_SHA1)
    if cm.digest(target,'sha1') != cm.SERVER_SHA1:
        raise RuntimeError('Official Java server JAR checksum mismatch')
    return target


def java_status(root,data):
    cm = provider(data)
    target,arch = native_target()
    accepted = cm.java_eula_accepted(root)
    installed = False
    if accepted:
        try:
            verify_jdk(root,target,arch,cm)
            server_jar(root,cm)
            installed = True
        except VERIFY_ERRORS:
            pass
    return {'accepted':accepted,'installed':installed,'version':cm.JAVA_VERSION}


def ensure_runtime(root, cm, *, target, arch, execute=False, offline=False,
                   cached=None, setup_mac_builds=None):
    """One compatibility gate for retail launch, Setup and offline acceptance.

    Developer Mac Setup keeps its existing shared CraftMaster JDK location;
    installed Terminal uses the installation-scoped JDK directory instead.
    A different Minecraft or Java release is never substituted for the pins.
    """
    cm.require_java_eula(root, interactive=False if offline else None)
    log(f'Checking Minecraft Java {cm.JAVA_VERSION}, JDK {VERSION} ({target}/{arch})')
    if setup_mac_builds is not None:
        if target != 'mac' or not offline:
            raise ValueError('Shared Mac Setup JDK is only for offline validation')
        java = Path(cm.verify_mac_jdk(setup_mac_builds)['java'])
    else:
        try:
            java = verify_jdk(root,target,arch,cm,execute=execute)
        except VERIFY_ERRORS as exc:
            if offline:
                raise RuntimeError(f'Java {target}/{arch} runtime missing or incompatible; rerun Setup: {exc}') from exc
            log(f'Installing or repairing required JDK {VERSION}: {exc}')
            java = provision_jdk(root,target,arch,cm,execute=execute)
    log(f'JDK {VERSION} verified')
    try:
        jar = server_jar(root,cm)
    except VERIFY_ERRORS as exc:
        if offline:
            raise RuntimeError(f'Java server dependency missing or incompatible; rerun Setup: {exc}') from exc
        log(f'Installing or updating Minecraft Java server to {cm.JAVA_VERSION}: {exc}')
        jar = server_jar(root,cm,acquire=True,cached=cached)
    log(f'Minecraft Java {cm.JAVA_VERSION} server verified; ready')
    return java,jar


def install(root,data,*,staged=True,cached=None):
    cm = provider(data,staged=staged)
    target,arch = native_target()
    return ensure_runtime(root,cm,target=target,arch=arch,execute=True,cached=cached)


def launch_runtime(root, cm, *, target, arch, setup_mac_builds=None):
    """Resolve installed executable paths; do not hash or probe at launch."""
    if setup_mac_builds is not None:
        directory, _, _ = cm.mac_jdk_paths(setup_mac_builds)
    else:
        directory = _root(root, target, arch)
    receipt = cm.json_read(directory/'Runtime.json')
    java = directory/'Runtime'/receipt['java']
    jar = Path(root)/f'minecraft_server_{cm.JAVA_VERSION}.jar'
    return java, jar


def controller_command(binary,data,root,world,action,*,prepared,extra=()):
    # Runtime paths are supplied by Setup or resolved for launch.
    java,jar=prepared
    return [sys.executable,'-B',str(data/'java_server.py'),action,'--world',str(world),'--data-dir',str(data),'--server-root',str(root),'--java',str(java),'--server-jar',str(jar),'--native-cli',str(binary),*extra]


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('install','serve','generate'))
    parser.add_argument('--binary',required=True,type=Path)
    parser.add_argument('--data',required=True,type=Path)
    parser.add_argument('--root',required=True,type=Path)
    parser.add_argument('--world',type=Path)
    parser.add_argument('--size',type=int,default=1024)
    parser.add_argument('--seed',default='')
    parser.add_argument('--cached-jar',type=Path)
    parser.add_argument('--projects-root',type=Path)
    args=parser.parse_args(argv)
    try:
        if args.action!='install' and args.world is None: raise ValueError('World path required')
        if args.action == 'install':
            install(args.root, args.data, cached=args.cached_jar)
            return 0
        cm = provider(args.data, staged=False)
        target, arch = native_target()
        prepared = launch_runtime(args.root, cm, target=target, arch=arch)
        extra=('--size',str(args.size),'--seed',args.seed) if args.action=='generate' else ()
        if args.projects_root is not None: extra+=('--projects-root',str(args.projects_root))
        command=controller_command(args.binary,args.data,args.root,args.world,args.action,prepared=prepared,extra=extra)
        if os.name != 'nt':
            os.execv(sys.executable,command)
        return subprocess.call(command)
    except VERIFY_ERRORS as exc:
        log('FAIL: '+str(exc));return 1


if __name__=='__main__':
    raise SystemExit(main())

