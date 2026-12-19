"""CraftMaster's installed Linux host transport. No vendor API or compiler on VPS.

The configured SSH account is an administrator of an already provisioned host.
All application files are root-owned; Minecraft and the management listener run
as an unprivileged service account. Remote management uses verified HTTPS.
The transport never sends cfdev/config.json or a private key.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from zipfile import ZipFile, ZIP_DEFLATED

SERVICE = 'cinterforge-craftmaster.service'
SYSTEMD_UNIT = Path('/etc/systemd/system') / SERVICE
ACCOUNT = 'cinterforge'
HTTPS_SERVICE = 'cinterforge-craftmaster-https.service'
HTTPS_UNIT = Path('/etc/systemd/system') / HTTPS_SERVICE
CADDY_VERSION = '2.11.9'
# Official GitHub release asset, Linux x86-64 (2026-11-05).
CADDY_SHA256 = '5b8cb7faf8726a2028ad96a66e54e6e81e8f361bc6175e5d22bbd997cc5177fb'
CADDY_ASSET = f'caddy_{CADDY_VERSION}_linux_amd64.tar.gz'
CADDY_URL = f'https://github.com/caddyserver/caddy/releases/download/v{CADDY_VERSION}/{CADDY_ASSET}'
RESERVED = {'internal', 'beta', 'release', 'dryrun', 'all', 'mac', 'linux', 'win',
            'world', 'worlds', 'assets', 'stories', 'atlas', 'data', 'content', 'sdk', 'local', 'status', 'craftmaster', 'cinterforge-craftmaster'}
NAME = re.compile(r'[a-z][a-z0-9_-]{0,47}')
PATH = re.compile(r'/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*')
PORTS = {'craftmaster': 20330, 'java': 25565, 'bedrock': 19132, 'javaResourcePack': 20331}



# A new salt on every deployment also guarantees a distinct verifier.
ADMIN_ROUNDS = 600_000

def admin_verifier(password):
    if not isinstance(password,str) or not password or len(password.encode('utf-8')) > 1024 or any(ord(c)<32 for c in password):
        raise ValueError('Administrator password must be nonempty, at most 1024 UTF-8 bytes, and contain no control characters')
    salt=os.urandom(32)
    return {'salt':salt.hex(),'digest':hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),salt,ADMIN_ROUNDS).hex()}

def valid_admin_verifier(record):
    return isinstance(record,dict) and set(record)=={'salt','digest'} and all(isinstance(record[k],str) and re.fullmatch(r'[a-f0-9]{64}',record[k]) for k in record)

def verify_admin_password(record,password):
    import hmac
    if not valid_admin_verifier(record) or not isinstance(password,str) or len(password.encode('utf-8'))>1024: return False
    actual=hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),bytes.fromhex(record['salt']),ADMIN_ROUNDS).hex()
    return hmac.compare_digest(record['digest'],actual)

def configure_bedrock_network(run_root):
    """Use Mojang's default native VPS transport; do not impose UDP mappings."""
    from data.CinterForgeBedrockProperties import _atomic_write, _merge_text, _read_text
    path = Path(run_root)/'server.properties'
    if not path.is_file(): raise RuntimeError('Bedrock server.properties is missing')
    text = _read_text(path)
    updated = _merge_text(text, {'transport':'nethernet', 'server-port':str(PORTS['bedrock']),
                                'server-ip':''})
    if updated != text: _atomic_write(path, updated.encode('utf-8'))
    _say('Bedrock NetherNet: TCP 19132 signaling; UDP allocation follows server.properties (OS default if unset)')


def config_path():
    return Path(os.environ.get('CINTERFORGE_CLOUDFLARE_CONFIG') or
                os.environ.get('CINTER_CLOUDFLARE_CONFIG') or
                str(Path.home() / 'cfdev/config.json')).expanduser()


def developer_targets():
    path = config_path()
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text('utf-8'))
    entries = doc.get('deployments', {})
    if not isinstance(entries, dict):
        raise ValueError('config.json deployments must be an object')
    return entries


def hosting_path():
    from lifecycle import driver
    return driver.ROOT / 'Hosting.json'


def remembered_targets():
    path = hosting_path()
    if path.is_symlink(): raise RuntimeError('Linked hosting preferences')
    if not path.is_file(): return {}
    entries = json.loads(path.read_text('utf-8'))
    if not isinstance(entries, dict): raise ValueError('Invalid hosting preferences')
    return entries


def targets():
    return {**remembered_targets(), **developer_targets()}


def hosting_profiles():
    developer = developer_targets()
    result = []
    for name in sorted(targets()):
        if not NAME.fullmatch(name) or name in RESERVED: continue
        cfg = target(name)
        result.append({'name':name, 'developer':name in developer,
                       'password_configured':'sshPassword' in cfg,
                       **{key:cfg[key] for key in ('host','sshUser','sshPort','installRoot','dataRoot','publicHost')},
                       'sshKey':cfg.get('sshKey','')})
    return result


def remember_hosting(name, settings):
    if not isinstance(name,str): raise ValueError('Deployment name required')
    if name in developer_targets(): raise ValueError('Developer deployment settings are read-only in Hosting')
    allowed = {'host','sshUser','sshPort','installRoot','dataRoot','publicHost','sshKey'}
    if not isinstance(settings,dict) or set(settings)-allowed: raise ValueError('Invalid hosting settings')
    settings = {k:v for k,v in settings.items() if k not in ('publicHost','sshKey') or v}
    cfg = _validate_target(name, settings)
    entries = remembered_targets(); entries[name] = settings
    _write_hosting_targets(entries)
    return cfg


def delete_hosting(name):
    if not isinstance(name,str) or not NAME.fullmatch(name) or name in RESERVED:
        raise ValueError('Invalid or reserved deployment name')
    if name in developer_targets(): raise ValueError('Developer deployment settings are read-only in Hosting')
    entries = remembered_targets()
    if name not in entries: raise ValueError('Unknown remembered hosting profile: ' + name)
    del entries[name]
    _write_hosting_targets(entries)


def _write_hosting_targets(entries):
    path = hosting_path(); path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents): raise RuntimeError('Linked hosting preferences')
    fd,tmp = tempfile.mkstemp(prefix='Hosting-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out: json.dump(entries,out,sort_keys=True)
        os.replace(tmp,path)
    finally: Path(tmp).unlink(missing_ok=True)


def _root(value):
    if not isinstance(value, str) or not PATH.fullmatch(value):
        raise ValueError('Deployment roots must be simple absolute Linux paths')
    p = PurePosixPath(value)
    # Only dedicated subdirectories, never system roots or user homes.
    if len(p.parts) < 3 or p.parts[1] not in ('opt', 'srv', 'var', 'mnt') or value in ('/var/lib', '/var/log', '/var/cache', '/var/tmp', '/var/run'):
        raise ValueError('Use dedicated deployment directories below /opt, /srv, /var or /mnt')
    return value


def target(name):
    entries = targets()
    if not NAME.fullmatch(name) or name in RESERVED or name not in entries:
        raise ValueError('Unknown or reserved deployment target: ' + name)
    return _validate_target(name, entries[name])


def _validate_target(name, raw):
    if not isinstance(name,str) or not NAME.fullmatch(name) or name in RESERVED:
        raise ValueError('Invalid or reserved deployment name')
    if not isinstance(raw, dict):
        raise ValueError('Deployment target must be an object: ' + name)
    allowed = {'provider','transport','host','sshUser','sshPort','sshKey','sshPassword','platform','architecture',
               'installRoot','dataRoot','sourceChannel','buildSource','ports','worlds','acceptJavaEula','acceptBedrockEula','javaMemoryMiB','publicHost','adminHttpsProxy'}
    if set(raw) - allowed:
        raise ValueError('Unknown deployment configuration fields: ' + ', '.join(sorted(set(raw)-allowed)))
    cfg = {'provider':'ssh','transport':'ssh','sshUser':'root','sshPort':22,'platform':'linux',
           'architecture':'x86_64','installRoot':'/opt/cinterforge','dataRoot':'/srv/cinterforge',
           'sourceChannel':'beta','buildSource':'stage','ports':PORTS.copy(),'worlds':[], 'acceptJavaEula':False,
           'acceptBedrockEula':False,'javaMemoryMiB':2048,'adminHttpsProxy':False, **raw}
    host = cfg.get('host')
    if not isinstance(host,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', host):
        raise ValueError('Deployment host must be an IP address or DNS name')
    cfg.setdefault('publicHost', host)
    if not isinstance(cfg['publicHost'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}',cfg['publicHost']):
        raise ValueError('publicHost must be an IPv4 address or DNS name')
    if not isinstance(cfg['provider'],str) or not NAME.fullmatch(cfg['provider']):
        raise ValueError('provider must be a simple informational name')
    if not isinstance(cfg['sshUser'],str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',cfg['sshUser']):
        raise ValueError('Invalid SSH username')
    if type(cfg['sshPort']) is not int or not 1 <= cfg['sshPort'] <= 65535:
        raise ValueError('Invalid SSH port')
    if cfg['transport'] != 'ssh' or cfg['platform'] != 'linux' or cfg['architecture'] not in ('x86_64','amd64','x64'):
        raise ValueError('Initial hosting supports Linux x86-64 over SSH')
    a,b = (_root(cfg[k]) for k in ('installRoot','dataRoot'))
    if a == b or PurePosixPath(a) in PurePosixPath(b).parents or PurePosixPath(b) in PurePosixPath(a).parents:
        raise ValueError('Install and persistent data roots must be separate')
    if not isinstance(cfg['ports'],dict): raise ValueError('ports must be an object')
    cfg['ports']={**PORTS,**cfg['ports']}
    if cfg['sourceChannel'] not in ('beta','release') or cfg['ports'] != PORTS:
        raise ValueError('Hosting sourceChannel must be beta/release; service ports are currently fixed')
    if cfg['buildSource'] not in ('stage','cloudflare'):
        raise ValueError('buildSource must be stage or cloudflare')
    if not isinstance(cfg['worlds'],list) or any(not isinstance(x,str) or not x or '/' in x or '\\' in x for x in cfg['worlds']):
        raise ValueError('worlds must list exact published world names')
    if len(set(cfg['worlds'])) != len(cfg['worlds']):
        raise ValueError('Duplicate configured world names')
    if any(type(cfg[k]) is not bool for k in ('acceptJavaEula','acceptBedrockEula','adminHttpsProxy')):
        raise ValueError('Minecraft EULA and HTTPS proxy choices must be boolean')
    if type(cfg['javaMemoryMiB']) is not int or not 1024 <= cfg['javaMemoryMiB'] <= 65536:
        raise ValueError('javaMemoryMiB must be an integer between 1024 and 65536')
    if 'sshPassword' in cfg:
        password=cfg['sshPassword']
        if not isinstance(password,str) or not password or any(c in password for c in ('\0','\r','\n')):
            raise ValueError('sshPassword must be a nonempty single-line string')
        if 'sshKey' in cfg:
            raise ValueError('Configure either sshPassword or sshKey, not both')
    if 'sshKey' in cfg:
        if not isinstance(cfg['sshKey'],str) or not Path(cfg['sshKey']).expanduser().is_file():
            raise ValueError('Configured SSH key file is unavailable')
    return cfg


@contextlib.contextmanager
def heartbeat(label, report):
    started = time.monotonic(); stop = threading.Event()
    def pulse():
        while not stop.wait(15):
            report(f'WORKING {label}: elapsed={time.monotonic()-started:.0f}s')
    thread = threading.Thread(target=pulse, daemon=True); thread.start()
    try: yield
    finally: stop.set(); thread.join()


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _progress(label, done, total):
    return f'{label}: {done:,}/{total:,} bytes ({100*done/max(total,1):.1f}%)'


def zip_files(files, archive, report):
    """Package verified regular files, with byte progress even for a single PFF."""
    files = dict(files)
    total = sum(path.stat().st_size for path in files.values())
    done = 0; last = 0
    report(f'Packaging {archive.name}: {len(files):,} files, {total:,} source bytes')
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=6, allowZip64=True) as out:
        for index,(name,path) in enumerate(sorted(files.items()),1):
            if not path.is_file() or path.is_symlink(): raise RuntimeError('Nonregular deployment input: '+str(path))
            info = __import__('zipfile').ZipInfo(name); info.create_system=3
            info.external_attr = (stat.S_IFREG | (0o755 if path.stat().st_mode & 0o111 else 0o644)) << 16
            info.compress_type = ZIP_DEFLATED
            with path.open('rb') as src, out.open(info,'w',force_zip64=True) as dst:
                for chunk in iter(lambda: src.read(1024*1024),b''):
                    dst.write(chunk); done += len(chunk)
                    if time.monotonic()-last >= 5:
                        report(_progress(f'Packaging {index}/{len(files)} files',done,total)); last=time.monotonic()
    report(_progress('Packaging complete',done,total)+f'; ZIP {archive.stat().st_size:,} bytes')


def extract(archive, dest, report, *, limit=64*1024**3):
    from lifecycle.world_artifacts import extract_regular_zip
    return extract_regular_zip(archive, dest, report, limit=limit)


# Bootstrap has no dependency on the remote installation. It accepts only a
# checksum-pinned regular-file ZIP created by the local administrator.
BOOTSTRAP = r'''
import hashlib, pathlib, stat, sys, tempfile, zipfile, os, shutil, fcntl
archive, digest, destination = sys.argv[1:]; archive=pathlib.Path(archive); destination=pathlib.Path(destination)
with archive.open('rb') as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!=digest: raise RuntimeError('bootstrap SHA mismatch')
# The named command controller is separate from the running service's code.
# Never replace code while a remote deployment operation holds the lock.
with (destination.parent.parent/'Deployment.lock').open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if destination.is_symlink(): raise RuntimeError('Unsafe controller destination')
    if destination.exists():
        if not destination.is_dir() or any(p.is_symlink() or p.stat().st_uid!=0 or p.stat().st_mode&0o022 for p in (destination,*destination.rglob('*'))): raise RuntimeError('Unsafe controller destination')
        with zipfile.ZipFile(archive) as z:
            if ({p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file()} == set(z.namelist()) and all((destination/i.filename).is_file() and (destination/i.filename).read_bytes()==z.read(i) for i in z.infolist())):
                print('Controller verified; reuse',flush=True); sys.exit(0)
    with tempfile.TemporaryDirectory(prefix='Controller-',dir=destination.parent) as temp:
        pending=pathlib.Path(temp)/'New';pending.mkdir()
        previous=pathlib.Path(temp)/'Previous'
        with zipfile.ZipFile(archive) as z:
            seen=set()
            for i in z.infolist():
                n=i.filename; rel=pathlib.PurePosixPath(n)
                if not n or n!=rel.as_posix() or rel.is_absolute() or '..' in rel.parts or '\\' in n or ':' in n or i.is_dir() or stat.S_IFMT(i.external_attr>>16) not in (0,stat.S_IFREG) or n.casefold() in seen: raise RuntimeError('Unsafe controller member')
                seen.add(n.casefold()); p=pending.joinpath(*rel.parts); p.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as a,p.open('xb') as b: shutil.copyfileobj(a,b)
                p.chmod(0o755 if i.external_attr>>16 & 0o111 else 0o644)
        pending.chmod(0o755)
        if destination.exists(): destination.rename(previous)
        try: pending.rename(destination)
        except BaseException:
            if previous.exists(): previous.rename(destination)
            raise
print('Installed verified controller '+str(destination),flush=True)
'''


# OpenSSH invokes this only for a password challenge. It reads the existing
# local configuration, not an additional stored credential or an environment
# variable containing the password. Confirmation/host-key prompts are rejected.
ASKPASS = r'''
import json, os, sys
try:
    path, name, host, user, port, prompt = sys.argv[1:]
    if os.environ.get('SSH_ASKPASS_PROMPT') or not prompt.rstrip().endswith("'s password:"):
        sys.exit(1)
    with open(path, encoding='utf-8') as f:
        entry = json.load(f)['deployments'][name]
    if (entry.get('host') != host or entry.get('sshUser', 'root') != user
            or str(entry.get('sshPort', 22)) != port or 'sshKey' in entry):
        sys.exit(1)
    password = entry['sshPassword']
    if not isinstance(password, str) or not password or any(c in password for c in ('\0', '\r', '\n')):
        sys.exit(1)
    sys.stdout.buffer.write(password.encode('utf-8') + b'\n')
except Exception:
    sys.exit(1)
'''


class SSH:
    def __init__(self, cfg, driver, *, name=None):
        self.cfg=cfg; self.d=driver; self.name=name; self.env=None
        password_auth='sshPassword' in cfg
        self.args=['ssh','-T','-o','BatchMode=no' if password_auth else 'BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=15',
                   '-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-p',str(cfg['sshPort'])]
        if password_auth:
            self.args+=['-o','PreferredAuthentications=password','-o','PasswordAuthentication=yes',
                        '-o','PubkeyAuthentication=no','-o','KbdInteractiveAuthentication=no',
                        '-o','NumberOfPasswordPrompts=1','-o','ControlPath=none']
        elif cfg.get('sshKey'): self.args+=['-i',str(Path(cfg['sshKey']).expanduser()),'-o','IdentitiesOnly=yes']
        self.args += [cfg['sshUser']+'@'+cfg['host']]
        self.install=cfg['installRoot']; self.data=cfg['dataRoot']; self.incoming=self.data+'/Incoming'

    @contextlib.contextmanager
    def authentication(self, scratch):
        if 'sshPassword' not in self.cfg:
            yield
            return
        if os.name != 'posix':
            raise RuntimeError('Unattended SSH password authentication requires a macOS or Linux OpenSSH 8.4+ publisher')
        # Older clients may ignore SSH_ASKPASS_REQUIRE and prompt on the TTY.
        version=subprocess.run(['ssh','-V'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT,text=True,check=True).stdout
        match=re.search(r'OpenSSH_(\d+)\.(\d+)',version)
        if not match or tuple(map(int,match.groups())) < (8,4):
            raise RuntimeError('Unattended SSH password authentication requires OpenSSH 8.4 or newer')
        if not self.name:
            raise RuntimeError('Password authentication requires a named deployment')
        # The generated helper is owner-only, in the existing operation scratch.
        # Only the config path and target identity are embedded, never the secret.
        helper=scratch/'SSHAskPass'
        command=[sys.executable,'-I','-c',ASKPASS,str(config_path().resolve()),self.name,
                 self.cfg['host'],self.cfg['sshUser'],str(self.cfg['sshPort'])]
        fd=os.open(helper,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o700)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as out:
                out.write('#!/bin/sh\nexec '+shlex.join(command)+' "$@"\n')
            self.env={**os.environ,'SSH_ASKPASS':str(helper.resolve()),'SSH_ASKPASS_REQUIRE':'force'}
            self.env.pop('SSH_ASKPASS_PROMPT',None)
            # For OpenSSH versions that additionally consult DISPLAY. No display is opened.
            self.env.setdefault('DISPLAY',':0')
            yield
        finally:
            self.env=None
            helper.unlink(missing_ok=True)

    def process_options(self):
        if 'sshPassword' in self.cfg and self.env is None:
            raise RuntimeError('SSH password authentication is not initialized')
        return {'env':self.env} if self.env is not None else {}

    def command(self, script):
        return self.args+[('' if self.cfg['sshUser']=='root' else 'sudo -n -- ')+ 'sh -c '+shlex.quote('set -eu\n'+script)]
    def run(self,script,label):
        self.d.run_command(self.command(script),stage=label,**self.process_options())
    def upload(self,path):
        total=path.stat().st_size
        with heartbeat('hash '+path.name,self.d.say): expected=digest(path)
        remote=self.incoming+'/'+uuid.uuid4().hex+'.zip'
        q=shlex.quote
        script=f'umask 027; cat > {q(remote+".part")}; test "$(sha256sum {q(remote+".part")} | cut -d" " -f1)" = {expected}; chgrp {ACCOUNT} {q(remote+".part")}; mv {q(remote+".part")} {q(remote)}; echo "Upload SHA-256 PASS {expected}"'
        self.d.say(f'Uploading {path.name}: {total:,} bytes')
        proc=subprocess.Popen(self.command(script),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,**self.process_options())
        def reader():
            for line in iter(proc.stdout.readline,b''):
                print(line.decode('utf-8','replace'),end='',flush=True)
        thread=threading.Thread(target=reader,daemon=True); thread.start()
        done=0; last=0
        try:
            with heartbeat('upload '+path.name,self.d.say),path.open('rb') as stream:
                for chunk in iter(lambda:stream.read(1024*1024),b''):
                    proc.stdin.write(chunk); done+=len(chunk)
                    if time.monotonic()-last>=5:
                        self.d.say(_progress('Uploading '+path.name,done,total));last=time.monotonic()
                proc.stdin.close()
                if proc.wait()!=0: raise RuntimeError('SSH upload or remote checksum verification failed')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=15)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            thread.join(timeout=5)
            proc.stdout.close()
        self.d.say(_progress('Upload verified '+path.name,done,total))
        return remote,expected
    def download(self, remote, path):
        q=shlex.quote(remote)
        prefix=f'test -f {q}; test ! -L {q}; test "$(realpath {q})" = {q}; '
        with heartbeat('remote archive checksum',self.d.say):
            meta=subprocess.check_output(self.command(prefix+f'stat -c %s {q}; sha256sum {q} | cut -d" " -f1'),text=True,**self.process_options()).splitlines()
        if len(meta)!=2 or not meta[0].isdigit() or not re.fullmatch(r'[a-f0-9]{64}',meta[1]):
            raise RuntimeError('Invalid remote download metadata')
        total,expected=int(meta[0]),meta[1]
        if not 0<total<=65*1024**3: raise RuntimeError('Invalid remote snapshot size')
        part=path.with_suffix('.part'); done=0; last=0; h=hashlib.sha256()
        proc=subprocess.Popen(self.command(prefix+f'exec cat -- {q}'),stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,**self.process_options())
        try:
            with heartbeat('download '+path.name,self.d.say),part.open('xb') as output:
                for chunk in iter(lambda:proc.stdout.read(1024*1024),b''):
                    done+=len(chunk)
                    if done>total: raise RuntimeError('Remote download exceeds advertised size')
                    output.write(chunk); h.update(chunk)
                    if time.monotonic()-last>=5:
                        self.d.say(_progress('Downloading '+path.name,done,total));last=time.monotonic()
            if proc.wait()!=0 or done!=total or h.hexdigest()!=expected:
                raise RuntimeError('SSH download or checksum verification failed')
            part.rename(path)
            self.d.say(_progress('Download SHA-256 verified '+path.name,done,total))
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=15)
                except subprocess.TimeoutExpired: proc.kill();proc.wait()
            proc.stdout.close();part.unlink(missing_ok=True)

    def provision(self):
        # Refuse incompatible machines before any install. The root-owned
        # identity stamp prevents two configurations taking over one service.
        q=shlex.quote
        preflight=f'''test "$(uname -m)" = x86_64
. /etc/os-release
case "$ID" in ubuntu|debian) ;; *) echo 'Ubuntu/Debian systemd host required'; exit 1;; esac
command -v systemctl >/dev/null
test -d /run/systemd/system
for root in {q(self.install)} {q(self.data)}; do
  test "$(realpath -m "$root")" = "$root"
  if [ -e "$root" ]; then
    test -d "$root"; test "$(stat -c %u "$root")" = 0
    test -z "$(find "$root" -maxdepth 1 -type l -print -quit)"
    test -z "$(find "$root" -maxdepth 0 -perm /022 -print -quit)"
  fi
done
for dir in {shlex.join([self.install+'/Controllers',self.install+'/Releases',self.incoming])}; do
  if [ -e "$dir" ]; then
    test -d "$dir"; test ! -L "$dir"; test "$(stat -c %u "$dir")" = 0
    test -z "$(find "$dir" -maxdepth 0 -perm /022 -print -quit)"
  fi
done
if [ -f {q(self.install+'/Deployment.json')} ]; then
  test ! -L {q(self.install+'/Deployment.json')}
  test \"$(cat {q(self.install+'/Deployment.json')})\" = {q(json.dumps({'installRoot':self.install,'dataRoot':self.data},sort_keys=True))}
fi
if [ -e /etc/systemd/system/{SERVICE} ] && [ ! -f {q(self.install+'/Deployment.json')} ]; then
  echo 'Existing CraftMaster service belongs to another deployment'; exit 1
fi
if [ -d {q(self.install)} ] && [ ! -f {q(self.install+'/Deployment.json')} ] && [ -n "$(ls -A {q(self.install)})" ]; then
  echo 'Existing unowned application root; choose a dedicated empty directory'; exit 1
fi
if [ -d {q(self.data)} ] && [ ! -f {q(self.install+'/Deployment.json')} ] && [ -n "$(ls -A {q(self.data)})" ]; then
  echo 'Existing unowned data root; choose a dedicated empty directory'; exit 1
fi
'''
        self.run(preflight+'''export DEBIAN_FRONTEND=noninteractive
apt-get update
archive=libarchive13; curl=libcurl4; ssl=libssl3
for base in libarchive13 libcurl4 libssl3; do
  if apt-cache show "${base}t64" 2>/dev/null | grep -q '^Package:'; then
    case "$base" in libarchive13) archive=libarchive13t64;; libcurl4) curl=libcurl4t64;; libssl3) ssl=libssl3t64;; esac
  fi
done
apt-get install -y --no-install-recommends python3 ca-certificates curl libstdc++6 libgcc-s1 zlib1g libatomic1 "$archive" "$curl" "$ssl"
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11 or newer required"'
'''+f'''if ! id {ACCOUNT} >/dev/null 2>&1; then useradd --system --user-group --home-dir {q(self.data+'/Home')} --shell /usr/sbin/nologin {ACCOUNT}; fi
install -d -m 0755 {q(self.install)} {q(self.install+'/Controllers')} {q(self.install+'/Releases')} {q(self.data)}
install -d -m 0750 -o {ACCOUNT} -g {ACCOUNT} {q(self.data+'/Builds')} {q(self.data+'/Worlds')} {q(self.data+'/Backups')} {q(self.data+'/Home')} {q(self.data+'/BedrockSaves')} {q(self.data+'/Logs')}
# Native license state belongs to this remote service account, not the developer.
test ! -L {q(self.data+'/Settings/Licenses')}
install -d -m 0750 -o {ACCOUNT} -g {ACCOUNT} {q(self.data+'/Settings')} {q(self.data+'/Settings/Licenses')}
# Verify writable persistent directories before downloading or replacing a release.
runuser -u {ACCOUNT} -- test -w {q(self.data+'/Logs')}
runuser -u {ACCOUNT} -- test -x {q(self.data+'/Logs')}
runuser -u {ACCOUNT} -- test -w {q(self.data+'/Settings/Licenses')}
runuser -u {ACCOUNT} -- test -x {q(self.data+'/Settings/Licenses')}
install -d -m 0750 -g {ACCOUNT} {q(self.incoming)}
if [ ! -e {q(self.install+'/Deployment.json')} ]; then
  printf '%s\\n' {q(json.dumps({'installRoot':self.install,'dataRoot':self.data},sort_keys=True))} > {q(self.install+'/Deployment.json')}
fi
''','Provision Linux host')
    def controller(self, scratch, archive=None):
        # Check the remote identity and root ownership before transmitting any code.
        q=shlex.quote
        roots=(self.install,self.data,self.install+'/Controllers',self.install+'/Releases',self.incoming)
        stamp=self.install+'/Deployment.json'
        self.run(f"""for root in {shlex.join(roots)}; do
  test -d "$root"; test "$(realpath "$root")" = "$root"
  test "$(stat -c %u "$root")" = 0
  test -z "$(find "$root" -maxdepth 0 -perm /022 -print -quit)"
done
 test -f {q(stamp)}; test ! -L {q(stamp)}
 test "$(cat {q(stamp)})" = {q(json.dumps({'installRoot':self.install,'dataRoot':self.data},sort_keys=True))}
""",'Verify configured deployment host')
        destination=self.install+'/Controllers/Deployment'
        if archive is None:
            archive = scratch/'Controller.zip'
            package_controller(self.d, archive)
        else:
            # The release controller and authoring controller can differ; do
            # not alternate replacements of the same directory.
            destination=self.install+'/Controllers/PublishedDeployment'
        remote,sha=self.upload(archive)
        q=shlex.quote
        self.run('python3 -c '+q(BOOTSTRAP)+' '+shlex.join([remote,sha,destination])+'; rm -- '+q(remote),'Install controller')
        return destination
    def operation_script(self,controller,action,*args):
        settings={k:self.cfg[k] for k in ('installRoot','dataRoot','sourceChannel','worlds','acceptJavaEula','acceptBedrockEula','javaMemoryMiB','publicHost','host','adminHttpsProxy')}
        return 'cd '+shlex.quote(controller)+'; exec python3 -B -m lifecycle.deployment '+shlex.join([action,json.dumps(settings,separators=(',',':')),*args])
    def operation(self,controller,action,*args):
        try:
            self.run(self.operation_script(controller,action,*args),'Remote '+action)
        except subprocess.CalledProcessError:
            if action == 'publish':
                # Report startup errors even when the published controller has
                # already restored the previous release. Preserve the failure.
                try:
                    self.run(f'journalctl -u {SERVICE} -n 100 --no-pager',
                             'Management service journal after failed deployment')
                except (OSError, subprocess.CalledProcessError) as error:
                    self.d.say('Could not read management service journal: '+str(error))
            raise
    def capture_operation(self,controller,action,*args):
        with heartbeat('Remote '+action,self.d.say):
            return subprocess.check_output(self.command(self.operation_script(controller,action,*args)),**self.process_options())
    def report_fetch(self, _host, path, limit):
        # Registry publication reads private inventory only via authenticated SSH.
        if not path.startswith('/') or path.startswith('//') or '\\' in path: raise ValueError('Invalid report path')
        script="import sys,urllib.request; r=urllib.request.urlopen('http://127.0.0.1:20330'+sys.argv[1],timeout=30); sys.stdout.buffer.write(r.read(int(sys.argv[2])+1))"
        data=subprocess.check_output(self.command('python3 -c '+shlex.quote(script)+' '+shlex.join([path,str(limit)])),timeout=60,**self.process_options())
        if len(data)>limit: raise RuntimeError('Oversized hosted report or thumbnail')
        return data

    def detect_https(self):
        """Resolve existing deployment state, not the bootstrap config default."""
        script = (f'if systemctl is-active --quiet {HTTPS_SERVICE}; then printf https; '
                  'else printf http; fi')
        scheme = subprocess.check_output(self.command(script), text=True,
                                         **self.process_options()).strip()
        if scheme not in ('http', 'https'):
            raise RuntimeError('Invalid management transport state')
        self.cfg['adminHttpsProxy'] = scheme == 'https'

    def report_url(self, *, launch=False, hostname=None):
        url=('https://'+self.cfg['publicHost']+'/' if self.cfg.get('adminHttpsProxy') else 'http://'+(hostname or self.cfg['publicHost'])+':20330/')
        self.d.say('CraftMaster management: '+url)
        if launch:
            import webbrowser
            try:
                if not webbrowser.open(url): self.d.say('Open the management URL in your browser')
            except (OSError, webbrowser.Error):
                self.d.say('Open the management URL in your browser')

    def open_service_ports(self, *, https=False):
        # Preserve the existing firewall policy. UFW rules do not enable UFW.
        extra = 'ufw allow 80/tcp; ufw allow 443/tcp; ' if https else ''
        self.run("if command -v ufw >/dev/null 2>&1; then set -e; ufw allow 20300:20399/tcp; ufw allow 25565/tcp; ufw allow 19132/tcp; ufw allow 19132/udp; "+extra+"else echo 'UFW not installed; check provider/host firewall for TCP 20300-20399, TCP 25565, TCP/UDP 19132 and HTTPS TCP 80/443'; fi", 'Allow CinterForge service ports')


def package_controller(driver, archive):
    """The same controller closure for direct and published deployment."""
    data = driver.REPO/'data'
    # Installed management.py binds REPO to the native package and BUILDS to
    # the writable CinterForge root. Build ships the owner controller and ServerSDK
    # under data/; only the developer lifecycle consumes the owner Stage.
    from lifecycle.runtime_api import server_sdk_members, server_sdk_root
    if driver.INSTALLED_RESOURCES is not None:
        lifecycle = data/'lifecycle'
        sdk_root = data/'ServerSDK'
    else:
        lifecycle = driver.REPO/'lifecycle'
        sdk_root = server_sdk_root(driver.BUILDS)
    for required in ('__init__.py', 'deployment.py', 'driver.py'):
        path = lifecycle/required
        if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents)):
            raise RuntimeError('Missing or linked deployment controller member: '+str(path))
    # Preserve the remote controller's import layout in both modes.
    files={'lifecycle/'+p.name:p for p in lifecycle.glob('*.py')}
    files.update({'data/'+p.name:p for p in data.glob('*.py')})
    files['data/PublishedWorlds.json']=data/'PublishedWorlds.json'
    # A remote controller has no authoring saves/reference cache. Carry the
    # exact verified Java release selection next to lifecycle/minecraft_data.py
    # so Setup, runtime verification and the long-lived service resolve it.
    cm = driver.minecraft_data
    release = (data / cm.JAVA_RELEASE_RECEIPT if driver.INSTALLED_RESOURCES is not None
               else cm.java_release_path())
    if release.exists() or release.is_symlink():
        if cm._read_java_pin(release) != cm._java_pin():
            raise RuntimeError('Minecraft Java release changed while packaging controller; retry publication')
        files['lifecycle/' + cm.JAVA_RELEASE_RECEIPT] = release
    elif cm._java_pin() != cm._JAVA_BASE_PIN:
        raise RuntimeError('Missing selected Minecraft Java release receipt: ' + str(release))
    sdk = server_sdk_members(sdk_root)
    member = 'Bedrock/CinterForgeBedrockAccess.py'
    if member not in sdk:
        raise RuntimeError('Missing required ServerSDK deployment member: '+member)
    files['data/CinterForgeBedrockAccess.py'] = sdk[member]
    zip_files(files, archive, driver.say)
    return {'filename': archive.name, 'bytes': archive.stat().st_size,
            'sha256': digest(archive), 'version': driver.VERSION}


def validate_java_archive_pair(application, controller, cm):
    """Reject stale/mismatched published pairs before contacting the VPS."""
    def pin(archive, member):
        with ZipFile(archive) as payload:
            matches = [info for info in payload.infolist() if info.filename == member]
            if not matches:
                return dict(cm._JAVA_BASE_PIN)
            if len(matches) != 1 or matches[0].file_size > 4096:
                raise RuntimeError('Invalid Java release receipt in ' + str(archive))
            return cm._validate_java_pin(json.loads(payload.read(matches[0])))
    stage = pin(application, 'CinterForgeCraftMaster/data/' + cm.JAVA_RELEASE_RECEIPT)
    control = pin(controller, 'lifecycle/' + cm.JAVA_RELEASE_RECEIPT)
    if stage != control:
        raise RuntimeError(f'Minecraft Java application {stage["version"]} differs from deployment controller '
                           f'{control["version"]}; republish both from the current Stage')
    if cm._patch_version(stage['version']) < cm._patch_version(cm.JAVA_VERSION):
        raise RuntimeError(f'Refusing Minecraft Java publication downgrade {cm.JAVA_VERSION} -> {stage["version"]}')
    return stage


def local(driver, action, name, world=None, *, saved=False, host_locked=False, admin_password=None, content_archive=None, application_archive=None, controller_archive=None):
    verifier=admin_verifier(admin_password) if action=='publish' else None
    if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS')=='1': raise RuntimeError('Deployment disabled on this machine')
    cfg=target(name)
    # Package locally before contacting the deployment host.
    discord = None
    if action == 'publish':
        from lifecycle.discord_lobby import publisher_config
        discord = publisher_config(driver.REPO, driver.BUILDS, config_path())
        driver.say('Discord lobby authorization: existing lobby receipt found' if discord else
                   'Discord lobby authorization: no locally provisioned lobby; retaining any existing private deployment configuration')
        if application_archive is None:
            with heartbeat('package Linux Stage', driver.say):
                artifact = driver.package('linux', deployment=True)
                application_archive = driver.ROOT/'Distribution'/artifact['filename']
        if controller_archive is not None:
            validate_java_archive_pair(application_archive, controller_archive, driver.minecraft_data)
    from lifecycle import deployment_registry as registry
    registration=registry.settings(config_path(),driver) if config_path().is_file() and action in ('domain','unpublish') else None
    if action in ('domain','unpublish'):
        if registration is None: raise RuntimeError('Configure deploymentDns before managing domain mappings')
        if action=='unpublish': return registry.unpublish(driver,cfg,name,world,registration)
    ssh=SSH(cfg,driver,name=name)
    work=driver.ROOT/'Intermediates/Deployment'; work.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=name+'-',dir=work) as tmp, ssh.authentication(Path(tmp)):
        scratch=Path(tmp)
        if action=='domain':
            return registry.publish(driver,cfg,name,[world],registration,fetcher=ssh.report_fetch)
        if action=='setup':
            if not cfg['acceptJavaEula'] or not cfg['acceptBedrockEula']:
                raise RuntimeError('Review Minecraft EULA and Privacy Policy, then explicitly set acceptJavaEula and acceptBedrockEula true for this deployment')
            ssh.provision()
        controller=None if action=='retrieve' and saved else (ssh.controller(scratch, archive=controller_archive) if controller_archive is not None else ssh.controller(scratch))
        if action=='setup': ssh.operation(controller,'setup')
        elif action=='publish':
            _https_hostname(cfg['publicHost'])
            ssh.open_service_ports(https=True)
            # Send the verifier as a private checked file, not a logged SSH command argument.
            auth=scratch/'Administrator.json'
            fd=os.open(auth,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as stream: json.dump({'adminVerifier':verifier,'discordLobby':discord} if discord else verifier,stream)
            remote,sha=ssh.upload(application_archive)
            auth_remote,auth_sha=ssh.upload(auth)
            ssh.operation(controller,'publish',remote,sha,auth_remote,auth_sha)
            # Check from the publishing machine as well as the server. A local
            # certificate alone does not prove a reachable provider firewall.
            with heartbeat('Verify public HTTPS administration',driver.say):
                try: _verify_https_console(cfg['publicHost'])
                except RuntimeError as exc:
                    raise RuntimeError('Application deployed and on-host TLS verified, but public HTTPS verification failed; '+str(exc)) from exc
            cfg['adminHttpsProxy']=True
            driver.say('Public HTTPS administration verified: https://'+cfg['publicHost']+'/')
        elif action=='server-sdk':
            if content_archive is None:
                raise ValueError('ServerSDK archive required')
            remote,sha=ssh.upload(content_archive)
            ssh.operation(controller,'server-sdk',remote,sha)
        elif action=='content':
            artifact=content_archive if content_archive is not None else driver.build_content()
            remote,sha=ssh.upload(artifact)
            ssh.operation(controller,'content',remote,sha)
        elif action=='retrieve':
            inventory=driver.published_world_inventory()
            matches=[e for e in inventory.values() if world.casefold() in (e['name'].casefold(),e['folder'].casefold())]
            folder=matches[0]['folder'] if len(matches)==1 else world
            _local_pull(ssh,driver,controller,folder,scratch, saved=saved, host_locked=host_locked)
        elif action in ('world','atlas'):
            from lifecycle.world_artifacts import require_closed_java_save
            inventory=driver.published_world_inventory()
            matches=[e for e in inventory.values() if world.casefold() in (e['name'].casefold(),e['folder'].casefold())]
            if len(matches)==1:
                entry=matches[0]; export=entry['name']; source=driver.java_saves_root()/entry['folder']; local_export=export
            else:
                binary,_=driver.validate_staged(driver.native_target())
                source,_,export=driver.select_java_world(binary,world);local_export=export
            if source.is_symlink() or not source.is_dir(): raise RuntimeError('Unsafe or unavailable world')
            require_closed_java_save(source)
            if action=='world':
                _local_push(ssh,driver,controller,source,scratch)
                ssh.detect_https();ssh.report_url();return
            # World artifact scratch follows the existing save-local publication contract.
            owned=source/'CinterForge'
            if owned.is_symlink() or not owned.is_dir(): raise RuntimeError('World needs completed CraftMaster data')
            with tempfile.TemporaryDirectory(prefix='Publication-',dir=owned) as world_temp:
                _publish_local_world(ssh,driver,controller,action,source,export,local_export,Path(world_temp))
        elif action=='test':
            fixture=scratch/'Acceptance.zip'
            files={name:driver.REPO/'tests'/name for name in ('accept_atest.py','accept_incremental.py')}
            files['atest.zip']=driver.REPO/'tests/fixtures/atest.zip'
            zip_files(files,fixture,driver.say)
            remote,sha=ssh.upload(fixture)
            ssh.operation(controller,'test',remote,sha)
        else: raise ValueError('Invalid deployment operation')
        if action != 'publish':
            ssh.detect_https()
    ssh.report_url(launch=action=='publish')


def hosting_worlds(driver, name, action='list', *, folder=None, source=None, host_locked=False, replace_existing=False):
    """Owner-only direct SSH world transfer, independent of publication catalogs."""
    if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'): raise RuntimeError('Use local CraftMaster for Hosting')
    if os.environ.get('CINTERFORGE_SETUP_DISABLE_UPLOADS')=='1': raise RuntimeError('Deployment disabled on this machine')
    cfg=target(name); ssh=SSH(cfg,driver,name=name)
    work=driver.ROOT/'Intermediates/Deployment'; work.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=name+'-',dir=work) as tmp, ssh.authentication(Path(tmp)):
        scratch=Path(tmp)
        if action=='list':
            # Read only, do not install or update a controller during discovery.
            root=Path(cfg['dataRoot'])/'Worlds'; stamp=Path(cfg['installRoot'])/'Deployment.json'
            script = """import json,pathlib,sys
r=pathlib.Path(sys.argv[1]); p=pathlib.Path(sys.argv[2])
if not (r.is_dir() and r.resolve()==r and p.is_file() and p.resolve()==p and p.stat().st_uid==0 and not p.stat().st_mode&0o022 and json.loads(p.read_text())==json.loads(sys.argv[3])):
    sys.exit('Invalid remote deployment identity')
print(json.dumps(sorted(x.name for x in r.iterdir() if x.is_dir() and not x.is_symlink() and (x/'level.dat').is_file() and not (x/'level.dat').is_symlink())))"""
            args=[str(root),str(stamp),json.dumps({'installRoot':cfg['installRoot'],'dataRoot':cfg['dataRoot']})]
            with heartbeat('Read remote world inventory',driver.say):
                raw=subprocess.check_output(ssh.command('python3 -c '+shlex.quote(script)+' '+shlex.join(args)),timeout=60,**ssh.process_options())
            names=json.loads(raw)
            if not isinstance(names,list) or len(names)>10000: raise RuntimeError('Invalid remote world inventory')
            worlds=[]
            for n in names:
                try: worlds.append(_sync_name(n))
                except (ValueError,TypeError): continue
            return worlds
        if action=='pull-saved':
            return _local_pull(ssh,driver,None,_sync_name(folder),scratch,saved=True,host_locked=host_locked,replace_existing=replace_existing)
        if action not in ('push','pull','unpublish'): raise ValueError('Unknown Hosting operation')
        controller=ssh.controller(scratch)
        if action=='unpublish':
            return ssh.operation(controller,'sync-unpublish',_sync_name(folder))
        if action=='pull':
            return _local_pull(ssh,driver,controller,_sync_name(folder),scratch,host_locked=host_locked,replace_existing=replace_existing)
        if source is None: raise ValueError('Select a local Java world')
        source=Path(source)
        from lifecycle.world_artifacts import require_closed_java_save
        require_closed_java_save(source)
        return _local_push(ssh,driver,controller,source,scratch,host_locked=host_locked,replace_existing=replace_existing)


def _publish_local_world(ssh,driver,controller,action,source,export,local_export,scratch):
    from lifecycle.world_artifacts import prepare_web_output
    if action!='atlas': raise ValueError('Expected Atlas-only publication')
    archive=scratch/'World.zip'
    with heartbeat('prepare Atlas '+export,driver.say):
        output=prepare_web_output(source,local_export,scratch,public_name=export,atlas_only=True)
        if output is None: raise RuntimeError('No completed Atlas to publish')
        html=output/(export+'.htm'); text=html.read_text('utf-8')
        text=re.sub(r'<a href="../../catalog\.json" data-java-world="[^"]*">Download complete Java save</a>','',text)
        html.write_text(text,'utf-8')
        manifest=output/'AtlasManifest.json'; doc=json.loads(manifest.read_text('utf-8'))
        doc['files'][html.name]={'bytes':html.stat().st_size,'sha256':digest(html)}
        manifest.write_text(json.dumps(doc,sort_keys=True),'utf-8')
        zip_files({p.relative_to(output).as_posix():p for p in output.rglob('*') if p.is_file()},archive,driver.say)
    remote,sha=ssh.upload(archive)
    ssh.operation(controller,'atlas',remote,sha,export,json.dumps({'folder':source.name},separators=(',',':')))


# SSH round trips are deliberately separate from public catalog packages. A
# world snapshot includes the single world-local playable Bedrock directory,
# authored Java data and generated outputs. No second gameplay copy.
SYNC_SCHEMA = 'cinterforge.craftmaster.ssh-world.v1'
SYNC_RECEIPT = 'CinterForge/DeploymentSync.json'
SYNC_OMIT = {SYNC_RECEIPT, 'session.lock', 'CinterForge/PublishedPackage.json',
             'CinterForge/InstalledPublication.json'}


def _sync_name(name):
    from lifecycle.world_artifacts import safe_member
    if len(safe_member(name).parts) != 1:
        raise ValueError('Use the exact world folder')
    return name


def _sync_files(root):
    from lifecycle.world_artifacts import check_portable_paths, is_filesystem_metadata
    if not root.is_dir() or root.is_symlink() or any(p.is_symlink() for p in root.parents):
        raise RuntimeError('Unsafe world root: '+str(root))
    files = {}
    for parent, dirs, names in os.walk(root, followlinks=False):
        base = Path(parent)
        dirs[:] = [name for name in dirs if not is_filesystem_metadata((base/name).relative_to(root))]
        names = [name for name in names if not is_filesystem_metadata((base/name).relative_to(root))]
        for name in dirs + names:
            p = base/name
            if p.is_symlink(): raise RuntimeError('Linked world member: '+str(p))
        if base == root/'CinterForge':
            if any(n.startswith(('Publication-', 'HostedAtlas-')) for n in dirs):
                raise RuntimeError('World publication still in progress; retry after completion')
        for name in names:
            path = base/name; rel = path.relative_to(root).as_posix()
            if rel in SYNC_OMIT: continue
            if not stat.S_ISREG(path.stat().st_mode): raise RuntimeError('Nonregular world member: '+rel)
            files[rel] = path
    check_portable_paths(files)
    if 'level.dat' not in files: raise RuntimeError('Missing world level.dat')
    if (root/'db').exists() or not any(n.endswith('.mca') and not n.startswith('CinterForge/') for n in files):
        raise RuntimeError('Expected a complete Java world')
    for converted in (root/'CinterForge/Bedrock').glob('*'):
        if converted.is_dir() and ((converted/'level.dat').exists() or (converted/'db').exists()):
            if not (converted/'level.dat').is_file() or not (converted/'db/CURRENT').is_file() or not any((converted/'db').glob('MANIFEST-*')):
                raise RuntimeError('Incomplete playable Bedrock save: '+str(converted))
    return files


def _sync_records(files):
    return {name: {'sha256': digest(path), 'bytes': path.stat().st_size, 'mtime_ns': path.stat().st_mtime_ns}
            for name,path in sorted(files.items())}


def _admin_member(name):
    # Destination administration is authoritative on a world upload.
    name=name.casefold()
    return (name == 'cinterforge/worldproperties.json' or
            name.startswith(('cinterforge/playeraccess/', 'cinterforge/packs/')))


def _sync_revision(records, *, content_only=False):
    # The two existing conversion receipts contain host paths and filesystem
    # timestamps. They travel and are rebased, but are not authored changes.
    content = {n:r['sha256'] for n,r in records.items() if n != 'CinterForge/JavaSourceFiles.json'
               and not (n.startswith('CinterForge/Bedrock/') and n.endswith('/cinter-craftmaster-world.json'))
               and not (content_only and _admin_member(n))}
    return hashlib.sha256(json.dumps(content,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _world_revision(path, *, content_only=False):
    if path.is_symlink(): raise RuntimeError('Linked world revision path')
    return _sync_revision(_sync_records(_sync_files(path)),content_only=content_only) if path.exists() else None


def _snapshot(source, archive, scratch, report):
    from data.preview import locked_java_save
    if not source.is_dir() or any(p.is_symlink() for p in (source,*source.parents)):
        raise RuntimeError('Unsafe snapshot source')
    with locked_java_save(source), heartbeat('inventory '+source.name,report):
        files = _sync_files(source); records = _sync_records(files)
        manifest = {'schema':SYNC_SCHEMA,'folder':source.name,'source':str(source.resolve()),
                    'revision':_sync_revision(records),'java':records}
        meta = scratch/'WorldSnapshot.json'; meta.write_text(json.dumps(manifest,sort_keys=True),'utf-8')
        payload = {'WorldSnapshot.json':meta, **{'Java/'+n:p for n,p in files.items()}}
        if sum(p.stat().st_size for p in payload.values()) > 64*1024**3:
            raise RuntimeError('World snapshot exceeds 64 GiB extraction limit')
        zip_files(payload,archive,report)
        if records != _sync_records(_sync_files(source)):
            raise RuntimeError('World changed during snapshot; no transfer committed')
    return manifest


def _unpack_snapshot(archive, pending, report):
    extract(archive,pending,report)
    manifest = json.loads((pending/'WorldSnapshot.json').read_text('utf-8'))
    if (not isinstance(manifest,dict) or set(manifest) != {'schema','folder','source','revision','java'}
            or manifest['schema'] != SYNC_SCHEMA or not isinstance(manifest['source'],str)):
        raise RuntimeError('Invalid world snapshot schema')
    _sync_name(manifest['folder'])
    expected = {'WorldSnapshot.json'}
    records = manifest['java']; root = pending/'Java'
    if not isinstance(records,dict): raise RuntimeError('Invalid snapshot inventory')
    actual = _sync_files(root)
    if set(actual) != set(records): raise RuntimeError('Snapshot inventory mismatch')
    for name,path in actual.items():
        record=records[name]; expected.add('Java/'+name)
        if (not isinstance(record,dict) or set(record) != {'sha256','bytes','mtime_ns'}
                or type(record['mtime_ns']) is not int or record['mtime_ns']<0
                or path.stat().st_size != record['bytes'] or digest(path)!=record['sha256']):
            raise RuntimeError('Snapshot member verification failed: '+name)
        os.utime(path,ns=(record['mtime_ns'],record['mtime_ns']))
    if set(p.relative_to(pending).as_posix() for p in pending.rglob('*') if p.is_file()) != expected:
        raise RuntimeError('Unexpected snapshot members')
    if not records or manifest['revision'] != _sync_revision(records):
        raise RuntimeError('Snapshot revision mismatch')
    return manifest


def _rebase_conversion(pending, destination, manifest):
    # Reuse the existing source receipt format and only adjust mtimes for
    # source records that actually matched the transferred conversion inputs.
    owned=pending/'CinterForge'; receipt=owned/'JavaSourceFiles.json'
    if receipt.is_file():
        doc=json.loads(receipt.read_text('utf-8'))
        if doc.get('schema')=='cinterforge.craftmaster.java-source-files.v1' and doc.get('source')==manifest['source']:
            from lifecycle.world_artifacts import checked_conversion_files
            for name,old in checked_conversion_files(doc['files']).items():
                r=manifest['java'].get(name)
                if r and old=={'size':r['bytes'],'mtime_ns':r['mtime_ns']}:
                    st=(pending/name).stat(); doc['files'][name]={'size':st.st_size,'mtime_ns':st.st_mtime_ns}
            doc['source']=str(destination.resolve()); _write_atomic(receipt,json.dumps(doc,sort_keys=True))
    for receipt in (owned/'Bedrock').glob('*/cinter-craftmaster-world.json'):
        doc=json.loads(receipt.read_text('utf-8'))
        if doc.get('schema')=='cinterforge.terminal.craftmaster-world.v1' and doc.get('source')==manifest['source']:
            doc['source']=str(destination.resolve());_write_atomic(receipt,json.dumps(doc,sort_keys=True))


def _sync_swap(pending, destination, backups, expected, report, *, preserve_admin=False):
    from data.preview import locked_java_save
    if destination.is_symlink() or any(p.is_symlink() for p in (destination.parent,*destination.parent.parents,backups,*backups.parents)):
        raise RuntimeError('Unsafe world swap path')
    if any(p.name.casefold()==destination.name.casefold() and p.name!=destination.name for p in destination.parent.iterdir()):
        raise RuntimeError('Case-conflicting world folder')
    lock=locked_java_save(destination) if destination.exists() else contextlib.nullcontext()
    with lock, heartbeat('verify world before commit',report):
        if _world_revision(destination)!=expected:
            raise RuntimeError('World changed since last transfer; preserving both copies. Resolve edits before retrying.')
        backup=None
        if destination.exists() and preserve_admin:
            # Copy only verified regular files while the target guard and Java
            # lock are held. Never union stale source operator/allowlist entries.
            incoming=_sync_files(pending); existing=_sync_files(destination)
            for name,path in incoming.items():
                if _admin_member(name): path.unlink()
            for name,path in existing.items():
                if _admin_member(name):
                    target=pending/name; target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(path,target)
            _sync_files(pending)
            report('Retained destination world administration (permissions, settings, packs)')
        if destination.exists():
            backups.mkdir(parents=True,exist_ok=True)
            backup=backups/(destination.name+'-'+uuid.uuid4().hex)
            destination.rename(backup)
            report('Retained complete previous world: '+str(backup))
        try: pending.rename(destination)
        except BaseException:
            if backup is not None: backup.rename(destination)
            raise


def _sync_identity(cfg):
    return hashlib.sha256(json.dumps({k:cfg[k] for k in ('host','sshPort','installRoot','dataRoot')},sort_keys=True).encode()).hexdigest()


def _sync_receipt(source):
    path=source/SYNC_RECEIPT
    if path.is_symlink() or path.parent.is_symlink() or source.is_symlink(): raise RuntimeError('Linked deployment sync receipt')
    return json.loads(path.read_text('utf-8')) if path.is_file() else {}


def _sync_stamp(source,cfg,revision,content_revision=None):
    # Bind BOTH sides to the transferred snapshot, not later local edits.
    doc=_sync_receipt(source); entry={'remote':revision,'local':revision}
    if content_revision is not None: entry['remote_content']=content_revision
    doc[_sync_identity(cfg)]=entry
    (source/'CinterForge').mkdir(exist_ok=True);_write_atomic(source/SYNC_RECEIPT,json.dumps(doc,sort_keys=True))


def _assert_no_legacy_played(source, driver, *, other_bedrock_running=False, push_policy='reject'):
    # Java is canonical. An explicit Push may retire independent stopped
    # runtime copies, but never merge them into the canonical conversion or
    # discard them. Other operations retain their original fail-closed guard.
    if push_policy not in ('reject', 'check', 'archive'):
        raise ValueError('Invalid Bedrock transfer policy')
    if not source.exists(): return
    if any(p.is_symlink() for p in (source, *source.parents)):
        raise RuntimeError('Linked Java world source')
    manager=driver.standalone_manager(driver.native_target())
    if not other_bedrock_running and manager.status()['running']:
        raise RuntimeError('Stop Bedrock before transferring worlds')
    independent=set()
    from data.CinterForgeBedrockAccess import direct_world_references, managed_world_target
    for converted in (source/'CinterForge/Bedrock').glob('*'):
        if not converted.is_dir() or not (converted/'level.dat').is_file(): continue
        if any(p.is_symlink() for p in (converted, *converted.parents)):
            raise RuntimeError('Linked canonical Bedrock save')
        for path in direct_world_references(manager.run_root, converted):
            if path.is_symlink():
                managed_world_target(manager.run_root, path, direct_source=converted)
            elif path.exists():
                if push_policy=='reject':
                    raise RuntimeError('Independent Bedrock gameplay copy exists: '+str(path)+'; preserve and reconcile before transfer')
                managed_world_target(manager.run_root, path)
                independent.add(path)
    if not independent: return
    # The caller holds the hosting/transfer guard. Do not move any runtime
    # directory while a Bedrock session is active, even for another world.
    if other_bedrock_running or manager.status()['running']:
        raise RuntimeError('Stop Bedrock before archiving independent gameplay copies for Push')
    backups=manager.run_root/'WorldBackups'
    if any(p.is_symlink() for p in (backups,*backups.parents)) or (backups.exists() and not backups.is_dir()):
        raise RuntimeError('Unsafe Bedrock runtime backup location')
    if push_policy=='check': return
    backups.mkdir(mode=0o700,parents=True,exist_ok=True)
    # Same-filesystem rename preserves the entire directory, including any
    # gameplay-only data, without copying or touching the canonical save.
    for path in sorted(independent):
        managed_world_target(manager.run_root, path)
        recovery=backups/(path.name+'-'+uuid.uuid4().hex)
        if recovery.exists() or recovery.is_symlink():
            raise RuntimeError('Bedrock runtime backup already exists')
        path.rename(recovery)
        driver.say('Archived independent Bedrock gameplay copy: '+str(recovery)+' (Java remains canonical)')


def _sync_workspace(saves):
    root=saves/'CinterForge'; pending=root/'Incoming'; backups=root/'Backups'
    if any(p.is_symlink() for p in (pending,backups,root,saves,*saves.parents)) or (root/'level.dat').exists():
        raise RuntimeError('Unsafe world transfer workspace')
    pending.mkdir(parents=True,exist_ok=True); backups.mkdir(exist_ok=True)
    return pending,backups


def _push_destination(cfg, folder):
    destination=Path(cfg['dataRoot'])/'Worlds'/_sync_name(folder)
    if any(p.is_symlink() for p in (destination,*destination.parents)):
        raise RuntimeError('Unsafe world transfer destination')
    if not destination.parent.is_dir(): raise RuntimeError('Worlds directory unavailable')
    if any(p.name.casefold()==destination.name.casefold() and p.name!=destination.name for p in destination.parent.iterdir()):
        raise RuntimeError('Case-conflicting world folder')
    if destination.exists() and not destination.is_dir(): raise RuntimeError('Invalid existing world destination')
    return destination


def _check_push_target(destination, report):
    # A new folder cannot be selected, started or converted until its verified
    # snapshot is committed by rename. Existing folders need the live owner's
    # cross-process operation guard; an older owner cannot promise that safety.
    if not destination.exists() or report is None: return
    key=hashlib.sha256(('java:'+str(destination)).encode('utf-8')).hexdigest()[:24]
    for edition in ('java','bedrock'):
        status=report.get(edition+'_status')
        if status=='stopped': continue
        active=report.get(edition+'_world_id') if report.get('world_push_guard') is True else report.get('selected')
        if status not in ('running','starting') or not active or active==key:
            raise RuntimeError('Stop '+edition.title()+' hosting the target world before replacing it (or resolve unknown session)')
    if report.get('world_push_guard') is not True:
        raise RuntimeError('Existing world replacement requires the updated CraftMaster management controller; new worlds can be uploaded now')


@contextlib.contextmanager
def _push_guard(destination, driver):
    if not _unit_active():
        with driver.bedrock_host_lock(), driver.bedrock_host_lock('Java'):
            yield False
        return
    # The running management process owns both lifetime locks. Do not stop it.
    # For existing worlds, serialize the commit with its own start/convert/edit
    # actions, then identify the actual active sessions again under that guard.
    if not destination.exists():
        yield False
        return
    _check_push_target(destination,_report())
    with driver.bedrock_host_lock('WorldTransfer'):
        report=_report();_check_push_target(destination,report)
        yield report.get('bedrock_status') in ('running','starting')


def _remote_push_check(cfg,folder):
    from lifecycle import driver
    destination=_push_destination(cfg,folder)
    with _push_guard(destination,driver) as other_bedrock_running:
        _assert_no_legacy_played(destination,driver,other_bedrock_running=other_bedrock_running,push_policy='check')
    _say('World upload preflight PASS: '+folder)


def _remote_push(cfg,archive,folder,expected):
    from lifecycle import driver
    destination=_push_destination(cfg,folder)
    _remote_push_check(cfg,folder)
    workspace,backups=_sync_workspace(destination.parent)
    # Extract and verify privately while unrelated gameplay continues. Acquire
    # the target guard only for the revision check and atomic install.
    with tempfile.TemporaryDirectory(prefix='WorldSync-',dir=workspace) as tmp:
        pending=Path(tmp); manifest=_unpack_snapshot(archive,pending,_say)
        if manifest['folder']!=folder: raise RuntimeError('Invalid Java push snapshot')
        with _push_guard(destination,driver) as other_bedrock_running:
            _assert_no_legacy_played(destination,driver,other_bedrock_running=other_bedrock_running,push_policy='check')
            # Hash the target once for both revisions; these worlds can be many GiB.
            records=_sync_records(_sync_files(destination)) if destination.exists() else None
            current=_sync_revision(records) if records is not None else None
            current_content=_sync_revision(records,content_only=True) if records is not None else None
            incoming_content=_sync_revision(manifest['java'],content_only=True)
            if current_content==incoming_content:
                _assert_no_legacy_played(destination,driver,other_bedrock_running=other_bedrock_running,push_policy='archive')
                _say('World already at requested gameplay revision; preserving destination administration');return
            matches=(current_content==expected[8:] if expected and expected.startswith('content:') else current==expected)
            if not matches and expected!='replace': raise RuntimeError('Remote world has changed or is untracked; retrieve it before publishing. No files replaced.')
            _rebase_conversion(pending/'Java',destination,manifest)
            _assert_no_legacy_played(destination,driver,other_bedrock_running=other_bedrock_running,push_policy='archive')
            _sync_swap(pending/'Java',destination,backups,current,_say,preserve_admin=True)
    _say('Complete world deployed; convert on VPS before replacing playable Bedrock from Java.')



def _remote_unpublish(cfg, folder):
    """Withdraw the exact installed world and its saved archives from hosting.

    Called with the management service stopped under Deployment.lock. Keep
    a private recovery directory outside Worlds and the public ZIP pointers.
    """
    from lifecycle import driver
    destination=_push_destination(cfg,folder)
    backups=Path(cfg['dataRoot'])/'Backups'
    if not backups.is_dir() or any(p.is_symlink() for p in (backups,*backups.parents)):
        raise RuntimeError('Unsafe or missing deployment backup directory')
    with driver.bedrock_host_lock(), driver.bedrock_host_lock('Java'):
        if not destination.is_dir() or not (destination/'level.dat').is_file() or (destination/'level.dat').is_symlink():
            raise RuntimeError('Remote Java save not found')
        _assert_no_legacy_played(destination,driver)
        from lifecycle.world_artifacts import require_closed_java_save
        require_closed_java_save(destination)
        pointer=_saved_pointer(backups,folder)
        if pointer.is_symlink(): raise RuntimeError('Unsafe saved snapshot pointer')
        entries=[]
        for transfer in sorted(backups.glob('Transfer-*')):
            if not re.fullmatch(r'Transfer-[a-f0-9]{32}',transfer.name): continue
            if transfer.is_symlink() or not transfer.is_dir(): raise RuntimeError('Unsafe saved transfer directory')
            meta=transfer/'WorldSnapshot.json'
            if meta.is_symlink(): raise RuntimeError('Unsafe snapshot metadata')
            if not meta.is_file(): continue
            doc=json.loads(meta.read_text('utf-8'))
            if not isinstance(doc,dict) or doc.get('schema')!=SYNC_SCHEMA: raise RuntimeError('Invalid snapshot metadata')
            if doc.get('folder')==folder: entries.append(transfer)
        if pointer.exists():
            record=json.loads(pointer.read_text('utf-8'))
            if (not isinstance(record,dict) or record.get('folder')!=folder or
                not re.fullmatch(r'[a-f0-9]{32}',str(record.get('token',''))) or
                backups/('Transfer-'+record['token']) not in entries):
                raise RuntimeError('Last save cannot be identified safely; no files removed')
            entries.append(pointer)
        recovery=backups/('Unpublished-'+uuid.uuid4().hex)
        recovery.mkdir(mode=0o700)
        moved=[]
        try:
            for path in [*entries,destination]:
                target=recovery/('Java' if path==destination else path.name)
                path.rename(target);moved.append((path,target))
            _write_atomic(recovery/'Unpublished.json',json.dumps({'folder':folder,'saved_at':int(time.time()),'members':[p.name for p in entries]},sort_keys=True))
        except BaseException:
            for path,target in reversed(moved): target.rename(path)
            (recovery/'Unpublished.json').unlink(missing_ok=True)
            recovery.rmdir();raise
        _say('Unpublished '+folder+' and '+str(sum(p.is_dir() for _,p in moved)-1)+' saved transfers; private recovery: '+str(recovery))

def _saved_pointer(backups, folder):
    return backups / ('SavedWorld-'+hashlib.sha256(_sync_name(folder).encode()).hexdigest()+'.json')


def _save_archive_name(record):
    name=record.get('archive','World.zip')
    if not isinstance(name,str) or not re.fullmatch(r'World(?:-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{32})?\.zip',name):
        raise RuntimeError('Invalid saved archive name')
    return name


def _save_backups(source, *, create=False):
    if os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'):
        return source.parent.parent/'Backups'
    if create:
        return _sync_workspace(source.parent)[1]
    return source.parent/'CinterForge'/'Backups'


def save_hosted_world(source, report, *, public=False):
    """Management already holds both host lifetime locks and the transfer guard."""
    from lifecycle import driver
    source=Path(source)
    if source.parent != driver.java_saves_root(): raise RuntimeError('Expected a managed Java world')
    _assert_no_legacy_played(source,driver)
    if type(public) is not bool: raise ValueError('Invalid public download choice')
    if public:
        from data.preview import TestPreview
        if not TestPreview.safe_file(source/'CinterForge/HostedAtlas/AtlasManifest.json'):
            raise RuntimeError('Publish the read-only Atlas before enabling its world download')
    backups=_save_backups(source,create=True)
    if any(p.is_symlink() for p in (backups,*backups.parents)) or not backups.is_dir():
        raise RuntimeError('Unsafe or missing deployment backup directory')
    token=uuid.uuid4().hex
    transfer=backups/('Transfer-'+token)
    transfer.mkdir(mode=0o700)
    try:
        saved_at=int(time.time())
        archive=transfer/('World-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime(saved_at))+'-'+token+'.zip')
        manifest=_snapshot(source,archive,transfer,report)
        pointer=_saved_pointer(backups,source.name)
        if pointer.is_symlink(): raise RuntimeError('Unsafe saved snapshot pointer')
        record={'folder':source.name,'token':token,'revision':manifest['revision'],
                'sha256':digest(archive),'bytes':archive.stat().st_size,
                'saved_at':saved_at,'archive':archive.name,'public':public}
        _write_atomic(pointer,json.dumps(record,sort_keys=True))
    except BaseException:
        shutil.rmtree(transfer);raise
    report('Saved complete world snapshot '+source.name+'; ready for download')
    return record


def saved_hosted_world(source, *, public=False):
    """Resolve only the last atomically committed, immutable snapshot."""
    source=Path(source); folder=_sync_name(source.name)
    backups=_save_backups(source); pointer=_saved_pointer(backups,folder)
    from data.preview import TestPreview
    if not TestPreview.safe_file(pointer) or pointer.stat().st_size>16384:
        return None
    record=json.loads(pointer.read_text('utf-8'))
    if (not isinstance(record,dict) or record.get('folder')!=folder
            or not re.fullmatch(r'[a-f0-9]{32}',str(record.get('token','')))
            or not re.fullmatch(r'[a-f0-9]{64}',str(record.get('sha256','')))
            or type(record.get('bytes')) is not int or not 0<record['bytes']<=65*1024**3):
        raise RuntimeError('Invalid saved world pointer')
    if public and (record.get('public') is not True or not TestPreview.safe_file(source/'CinterForge/HostedAtlas/AtlasManifest.json')):
        return None
    archive=backups/('Transfer-'+record['token'])/_save_archive_name(record)
    if not TestPreview.safe_file(archive) or archive.stat().st_size!=record['bytes']:
        raise RuntimeError('Saved world ZIP unavailable or changed')
    return archive,record


def _download_saved(ssh, folder, archive):
    """Read the committed pointer over authenticated SSH, never via public HTTP."""
    pointer=str(_saved_pointer(Path(ssh.data)/'Backups',folder));q=shlex.quote(pointer)
    raw=subprocess.check_output(ssh.command(f'test -f {q}; test ! -L {q}; cat -- {q}'),**ssh.process_options())
    if len(raw)>16384: raise RuntimeError('Invalid saved snapshot pointer')
    record=json.loads(raw)
    if (record.get('folder')!=folder or not re.fullmatch(r'[a-f0-9]{32}',record.get('token',''))
            or not re.fullmatch(r'[a-f0-9]{64}',record.get('sha256',''))
            or not re.fullmatch(r'[a-f0-9]{64}',record.get('revision',''))
            or type(record.get('bytes')) is not int or not 0<record['bytes']<=65*1024**3):
        raise RuntimeError('Invalid saved snapshot pointer')
    ssh.download(ssh.data+'/Backups/Transfer-'+record['token']+'/'+_save_archive_name(record),archive)
    if archive.stat().st_size!=record['bytes'] or digest(archive)!=record['sha256']:
        raise RuntimeError('Saved snapshot changed or failed checksum verification')
    return record


def _remote_retrieve(cfg,folder,token):
    from lifecycle import driver
    folder=_sync_name(folder)
    if not re.fullmatch(r'[a-f0-9]{32}',token): raise ValueError('Invalid retrieval token')
    source=Path(cfg['dataRoot'])/'Worlds'/folder
    transfer=Path(cfg['dataRoot'])/'Backups'/('Transfer-'+token)
    with driver.bedrock_host_lock(),driver.bedrock_host_lock('Java'):
        _assert_no_legacy_played(source,driver)
        if not source.is_dir() or source.is_symlink(): raise RuntimeError('Remote Java save not found')
        transfer.mkdir(mode=0o700)
        _snapshot(source,transfer/'World.zip',transfer,_say)
    _say('Stopped world snapshot ready: '+folder)


def _local_push(ssh,driver,controller,source,scratch, *, host_locked=False, replace_existing=False):
    _sync_name(source.name)
    with contextlib.ExitStack() as locks:
        if not host_locked:
            locks.enter_context(driver.bedrock_host_lock()); locks.enter_context(driver.bedrock_host_lock('Java'))
        _assert_no_legacy_played(source,driver,push_policy='check')
        receipt=_sync_receipt(source).get(_sync_identity(ssh.cfg),{})
        ssh.operation(controller,'sync-push-check',source.name)
        archive=scratch/'World.zip'
        manifest=_snapshot(source,archive,scratch,driver.say)
        remote,sha=ssh.upload(archive)
        content=_sync_revision(manifest['java'],content_only=True)
        prior=receipt.get('remote_content')
        # Upgrade a legacy receipt only if the local save still matches its
        # full baseline; otherwise the old full revision remains fail-closed.
        if not prior and receipt.get('remote')==receipt.get('local')==manifest['revision']: prior=content
        expected='content:'+prior if prior else receipt.get('remote') or '-'
        ssh.operation(controller,'sync-push',remote,sha,source.name,'replace' if replace_existing else expected)
        _assert_no_legacy_played(source,driver,push_policy='archive')
        _sync_stamp(source,ssh.cfg,manifest['revision'],content)


def _local_pull(ssh,driver,controller,folder,scratch, *, saved=False, host_locked=False, replace_existing=False):
    folder=_sync_name(folder); saves=driver.java_saves_root(); destination=saves/folder
    with contextlib.ExitStack() as locks:
        if not host_locked:
            locks.enter_context(driver.bedrock_host_lock()); locks.enter_context(driver.bedrock_host_lock('Java'))
        _assert_no_legacy_played(destination,driver)
        workspace,backups=_sync_workspace(saves)
        expected=_world_revision(destination)
        receipt=_sync_receipt(destination).get(_sync_identity(ssh.cfg),{}) if destination.exists() else {}
        archive=scratch/'World.zip'
        record=None
        if saved:
            record=_download_saved(ssh,folder,archive); token=record['token']
        else:
            token=uuid.uuid4().hex
            ssh.operation(controller,'sync-pull',folder,token)
        transfer=ssh.data+'/Backups/Transfer-'+token
        if not saved: ssh.download(transfer+'/World.zip',archive)
        with tempfile.TemporaryDirectory(prefix='WorldSync-',dir=workspace) as tmp:
            pending=Path(tmp); manifest=_unpack_snapshot(archive,pending,driver.say)
            if manifest['folder']!=folder: raise RuntimeError('Unexpected remote world folder')
            revision=manifest['revision']
            if record and revision!=record['revision']: raise RuntimeError('Unexpected saved revision')
            if expected!=revision:
                if expected is not None and expected!=receipt.get('local') and not replace_existing:
                    # No silent last-writer-wins. The snapshot remains on VPS.
                    raise RuntimeError('Local world has untracked or changed data; preserve it outside saves and retry retrieval. Remote snapshot retained at '+transfer)
                _rebase_conversion(pending/'Java',destination,manifest)
                _sync_swap(pending/'Java',destination,backups,expected,driver.say)
            elif _world_revision(destination)!=expected:
                raise RuntimeError('Local world changed during retrieval')
            _sync_stamp(destination,ssh.cfg,revision,_sync_revision(manifest['java'],content_only=True))
        # Delete only the named successful temporary transfer, not any world/backup.
        if not saved: ssh.operation(controller,'sync-clean',token)
        driver.say('Complete world retrieved: '+str(destination))
    return destination


def _say(message):
    print('[DEPLOY] '+str(message),flush=True)


def _env(cfg):
    data=Path(cfg['dataRoot']); builds=data/'Builds'
    temp=builds/'Applications/CinterForgeCraftMaster/Intermediates/Temp'; temp.mkdir(parents=True,exist_ok=True)
    os.environ.update(HOME=str(data/'Home'), CINTER_BUILDS_ROOT=str(builds),
                      CINTERFORGE_ROOT=str(data), CINTERFORGE_PROJECTS_ROOT=str(data/'Projects'),
                      CINTER_CRAFTMASTER_SAVES_ROOT=str(data/'Worlds'),
                      CINTER_CRAFTMASTER_BEDROCK_SAVES_ROOT=str(data/'BedrockSaves'),
                      CINTER_DEPLOY_JAVA_MEMORY_MIB=str(cfg['javaMemoryMiB']),
                      CINTER_DEPLOY_PUBLIC_HOST=cfg['publicHost'], CINTER_DEPLOY_ADMIN_HTTPS_PROXY='1' if cfg.get('adminHttpsProxy') is True else '0', CINTER_DEPLOY_JAVA_PACK_PORT='20331',
                      CINTER_DEPLOY_SHARE_HOST=cfg.get('host',cfg['publicHost']),
                      CINTER_DEPLOY_DIRECT_BEDROCK='1',
                      TMPDIR=str(temp), TEMP=str(temp), TMP=str(temp), PYTHONDONTWRITEBYTECODE='1')
    tempfile.tempdir=str(temp)


def _run(*args):
    subprocess.run(list(map(str,args)),check=True)


def _unit_active():
    return subprocess.run(['systemctl','is-active','--quiet',SERVICE]).returncode==0


def _report():
    with urllib.request.urlopen('http://127.0.0.1:20330/api/bedrock/report',timeout=20) as response:
        doc=json.load(response)
    if not isinstance(doc.get('java_worlds'),list) or not isinstance(doc.get('worlds'),list) or 'java_status' not in doc:
        raise RuntimeError('Invalid management report')
    return doc


def _refresh_world_inventory():
    # Existing management action, same-origin loopback; never restart the unit.
    if not _unit_active(): return
    url='http://127.0.0.1:20330'
    request=urllib.request.Request(url+'/api/craftmaster/manage/refresh',data=b'{}',
        headers={'Content-Type':'application/json','Origin':url},method='POST')
    try:
        with urllib.request.urlopen(request,timeout=30) as response:
            if response.status!=200: raise RuntimeError('Inventory refresh failed')
        _say('Management world inventory refreshed')
    except (OSError,ValueError,RuntimeError) as exc:
        _say('World installed; click Refresh in CraftMaster to rescan worlds: '+str(exc))


def _require_idle():
    if _unit_active():
        report=_report()
        if report.get('java_status')!='stopped' or report.get('bedrock_status')!='stopped':
            raise RuntimeError('Stop both Minecraft servers in CraftMaster before deploying')


def _ready():
    deadline=time.monotonic()+90
    while time.monotonic()<deadline:
        try:
            if _unit_active():
                report=_report(); _say(f'Management ready: {len(report["java_worlds"])} Java worlds, {len(report["worlds"])} Bedrock worlds'); return report
        except (OSError,ValueError,RuntimeError): pass
        time.sleep(2)
    raise RuntimeError('Management service did not become ready; inspect journalctl -u '+SERVICE)


def _write_atomic(path,data, *, service_private=False):
    pending=path.with_name(path.name+'-'+uuid.uuid4().hex+'.part')
    if service_private:
        fd=os.open(pending,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as stream: stream.write(data)
            shutil.chown(pending,user='root',group=ACCOUNT); pending.chmod(0o640)
            os.replace(pending,path)
        finally: pending.unlink(missing_ok=True)
    else:
        pending.write_text(data,encoding='utf-8'); os.replace(pending,path)


def _identity(cfg, *, create=False):
    install=Path(cfg['installRoot']); data=Path(cfg['dataRoot'])
    for path in (install,data,install/'Controllers',install/'Releases',data/'Incoming'):
        if not path.is_dir() or path.resolve()!=path or path.stat().st_uid!=0 or path.stat().st_mode&0o022:
            raise RuntimeError('Deployment root must be a real root-owned non-writable directory: '+str(path))
    stamp=install/'Deployment.json'; identity={'installRoot':str(install),'dataRoot':str(data)}
    unit=Path('/etc/systemd/system')/SERVICE
    if stamp.is_file() and not stamp.is_symlink():
        if json.loads(stamp.read_text('utf-8'))!=identity: raise RuntimeError('Existing deployment uses different roots')
    elif not create or stamp.exists() or stamp.is_symlink() or unit.exists():
        raise RuntimeError('Unconfigured or conflicting host; run deployment Setup first')
    else: _write_atomic(stamp,json.dumps(identity,sort_keys=True))


def _incoming(cfg, filename, expected):
    path=Path(filename); root=Path(cfg['dataRoot'])/'Incoming'
    if path.parent!=root or not re.fullmatch(r'[a-f0-9]{32}\.zip',path.name) or not re.fullmatch(r'[a-f0-9]{64}',expected):
        raise ValueError('Invalid incoming archive identity')
    if path.is_symlink() or not path.is_file() or digest(path)!=expected: raise RuntimeError('Incoming archive SHA-256 mismatch')
    return path


def _as_service(cfg,action,*args):
    # Root owns the code/config, the service owns only its persistent state.
    _run('runuser','-u',ACCOUNT,'--','/usr/bin/python3','-B','-m','lifecycle.deployment',
         action,json.dumps(cfg,separators=(',',':')),*args)


def _stage(release):
    return validate_deployment_stage(release/'CinterForgeCraftMaster', executable=True)


def validate_deployment_stage(stage, *, executable=False):
    from lifecycle import driver
    from lifecycle.world_artifacts import safe_member
    manifest=json.loads((stage/'manifest.json').read_text('utf-8'))
    if manifest.get('schema')!='cinterforge.craftmaster.stage.v1' or manifest.get('platform')!='linux' or manifest.get('version')!=driver.VERSION:
        raise RuntimeError('Invalid deployed Linux Stage manifest')
    files=manifest.get('files')
    if not isinstance(files,dict): raise RuntimeError('Invalid deployed Stage inventory')
    driver.verify_stage_inventory(stage,files,'linux')
    for name,expected in files.items():
        path=stage.joinpath(*safe_member(name).parts)
        if digest(path)!=expected: raise RuntimeError('Deployed Stage checksum mismatch: '+name)
    binary=stage/'bin/CinterForgeCraftMaster'; data=stage/'data'
    driver.verify_magic(binary,'linux')
    if digest(binary)!=manifest.get('build_sha256') or (executable and not os.access(binary,os.X_OK)): raise RuntimeError('Invalid deployed executable')
    driver.asset_check(data)
    return binary,data


def _release(cfg):
    path=Path(cfg['installRoot'])/'Active.json'
    doc=json.loads(path.read_text('utf-8'))
    release=Path(doc['release']); root=Path(cfg['installRoot'])/'Releases'
    if release.parent!=root or (release.name!='linux' and not re.fullmatch(r'[a-f0-9]{64}',release.name)) or release.resolve()!=release:
        raise RuntimeError('Unsafe active release')
    return release


def _published_build(cfg):
    """Acquire the already-published Linux distribution directly on the VPS."""
    from lifecycle import driver
    from lifecycle.world_artifacts import public_request
    channel=cfg['sourceChannel']
    if channel not in ('beta','release'): raise ValueError('Invalid published build channel')
    prefix='https://cinterforge.ucreg.io/'+driver.CHANNELS[channel][1]+'/'
    with urllib.request.urlopen(public_request(prefix+'manifest.json'),timeout=90) as stream:
        manifest=json.loads(stream.read(1024*1024+1))
    entry=manifest.get('artifacts',{}).get('linux',{})
    if (manifest.get('schema')!=driver.SCHEMA or manifest.get('channel')!=channel or
            manifest.get('version')!=driver.VERSION or entry.get('version')!=driver.VERSION or
            entry.get('platform')!='linux' or entry.get('filename')!='CinterForgeCraftMaster-linux.zip' or
            entry.get('converter_linked') is not True or entry.get('execution_scope') not in ('native','linux-x64-guest') or
            not re.fullmatch(r'[a-f0-9]{64}',str(entry.get('sha256'))) or
            type(entry.get('bytes')) is not int or not 0<entry['bytes']<=2*1024**3):
        raise RuntimeError('Invalid or incompatible published Linux build manifest')
    archive=Path(cfg['dataRoot'])/'Incoming'/(uuid.uuid4().hex+'.zip')
    total=entry['bytes']; done=0; h=hashlib.sha256(); last=0
    _say('Downloading published '+channel+' Linux build: '+str(total)+' bytes')
    with urllib.request.urlopen(public_request(prefix+entry['filename']),timeout=90) as stream, archive.open('xb') as out:
        for block in iter(lambda:stream.read(1024*1024),b''):
            done+=len(block)
            if done>total: raise RuntimeError('Published Linux build exceeds declared size')
            out.write(block);h.update(block)
            if time.monotonic()-last>=5:
                _say(_progress('Downloading Linux build',done,total));last=time.monotonic()
    if done!=total or h.hexdigest()!=entry['sha256']: raise RuntimeError('Published Linux build checksum/size mismatch')
    _say(_progress('Published Linux build verified',done,total))
    return archive,entry['sha256']


def _https_hostname(host):
    import ipaddress
    if not isinstance(host,str): raise ValueError('HTTPS requires a public IPv4 address or DNS name')
    host=host.lower()
    try: ip=ipaddress.ip_address(host)
    except ValueError:
        labels=host.split('.')
        if len(host)>253 or len(labels)<2 or labels[-1].isdigit() or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',part) for part in labels) or labels[-1] in ('local','localhost','internal','test','invalid','example'):
            raise ValueError('HTTPS requires a public IPv4 address or DNS name')
        return host,False
    if ip.version!=4 or not ip.is_global or ip.is_multicast:
        raise ValueError('HTTPS requires a publicly routable IPv4 address')
    return host,True


def _caddyfile(host):
    host,ip=_https_hostname(host)
    profile='            profile shortlived\n' if ip else ''
    # Fixed upstream Host and forwarding headers: internet clients must never
    # look like a password-free owner loopback connection. No Caddy admin API.
    return f'''{{
    admin off
    skip_install_trust
    default_sni {host}
    servers {{
        protocols h1 h2
    }}
}}
https://{host} {{
    tls {{
        issuer acme {{
            dir https://acme-v02.api.letsencrypt.org/directory
{profile}        }}
    }}
    header Strict-Transport-Security "max-age=86400"
    reverse_proxy 127.0.0.1:20330 {{
        header_up Host {host}
        header_up X-Forwarded-Host {host}
        header_up X-Forwarded-Proto https
        header_up -Forwarded
        header_up -X-Real-IP
        header_up -X-Forwarded-For
    }}
}}
'''


def _https_request(host,path, *, loopback=False, headers=None):
    import socket
    import ssl
    host,_=_https_hostname(host)
    conn=http.client.HTTPSConnection(host,timeout=8,context=ssl.create_default_context())
    if loopback:
        # Preserve the verified TLS name/IP while connecting to this server's proxy.
        conn._create_connection=lambda address,timeout,source_address=None: socket.create_connection(('127.0.0.1',443),timeout,source_address)
    try:
        conn.request('GET',path,headers=headers or {})
        response=conn.getresponse()
        return response.status,response.read(65536)
    finally: conn.close()


def _verify_https_console(host, *, loopback=False):
    # No credentials sent. Prove the actual TLS endpoint presents the password
    # form and anonymous requests cannot read the private API, even spoofing headers.
    try:
        status,body=_https_request(host,'/admin/',loopback=loopback)
        denied,_=_https_request(host,'/api/bedrock/report',loopback=loopback,
                               headers={'Forwarded':'for=127.0.0.1;proto=http','X-Forwarded-For':'127.0.0.1','X-Forwarded-Host':'localhost:20330','X-Forwarded-Proto':'http'})
    except (OSError,ValueError,http.client.HTTPException) as exc:
        raise RuntimeError('HTTPS verification failed for '+host+'; check public DNS and provider TCP 80/443') from exc
    if status!=200 or b'type="password"' not in body or denied!=403:
        raise RuntimeError('HTTPS endpoint did not enforce the CraftMaster password boundary')


def _owned_https_path(path, *, directory=False):
    if path.is_symlink() or (path.exists() and (path.stat().st_uid!=0 or path.stat().st_mode&0o022 or (not path.is_dir() if directory else not path.is_file()))):
        raise RuntimeError('Unsafe HTTPS provisioning path: '+str(path))


def _caddy_binary(root):
    import tarfile
    archive=root/CADDY_ASSET; binary=root/('caddy-'+CADDY_VERSION)
    for path in (archive,binary): _owned_https_path(path)
    if not archive.is_file() or digest(archive)!=CADDY_SHA256:
        with tempfile.TemporaryDirectory(prefix='Download-',dir=root) as tmp:
            pending=Path(tmp)/CADDY_ASSET
            _say('Acquiring pinned Caddy '+CADDY_VERSION)
            with heartbeat('Download Caddy',_say):
                _run('curl','--fail','--location','--proto','=https','--proto-redir','=https','--connect-timeout','15','--max-time','180','--max-filesize',str(64*1024**2),'--output',pending,CADDY_URL)
            if digest(pending)!=CADDY_SHA256: raise RuntimeError('Caddy release checksum mismatch')
            pending.chmod(0o644);os.replace(pending,archive)
    # Only extract the known regular executable; keep the verified upstream
    # archive (including license) for reuse, never unpack arbitrary tar paths.
    with tarfile.open(archive,'r:gz') as package:
        matches=[m for m in package.getmembers() if m.name=='caddy']
        if len(matches)!=1 or not matches[0].isfile() or not 0<matches[0].size<=128*1024**2:
            raise RuntimeError('Invalid pinned Caddy archive')
        with tempfile.TemporaryDirectory(prefix='Extract-',dir=root) as tmp:
            pending=Path(tmp)/'caddy'
            with package.extractfile(matches[0]) as src,pending.open('xb') as dest: shutil.copyfileobj(src,dest)
            if not binary.is_file() or digest(binary)!=digest(pending) or binary.stat().st_mode&0o777!=0o755:
                pending.chmod(0o755);os.replace(pending,binary)
    return binary


@contextlib.contextmanager
def _provision_https(cfg):
    host,_=_https_hostname(cfg['publicHost'])
    root=Path(cfg['installRoot'])/'HTTPS'; _owned_https_path(root,directory=True)
    root.mkdir(mode=0o755,exist_ok=True)
    config=root/'Caddyfile'; unit=HTTPS_UNIT
    for path in (config,unit): _owned_https_path(path)
    old_config=config.read_text('utf-8') if config.exists() else None
    old_unit=unit.read_text('utf-8') if unit.exists() else None
    marker='# CraftMaster HTTPS owner: '+str(root)+'\n'
    if old_unit is not None and not old_unit.startswith(marker):
        raise RuntimeError('Existing HTTPS service belongs to another installation')
    binary=_caddy_binary(root)
    body=marker+f'''[Unit]
Description=CinterForge CraftMaster HTTPS
After=network-online.target
Wants=network-online.target
[Service]
Type=notify
DynamicUser=yes
StateDirectory=cinterforge-craftmaster-https
Environment=XDG_DATA_HOME=/var/lib/cinterforge-craftmaster-https/data
Environment=XDG_CONFIG_HOME=/var/lib/cinterforge-craftmaster-https/config
ExecStart={binary} run --config {config} --adapter caddyfile
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
UMask=0077
Restart=on-failure
RestartSec=5
[Install]
WantedBy=multi-user.target
'''
    running=subprocess.run(['systemctl','is-active','--quiet',HTTPS_SERVICE]).returncode==0
    enabled=subprocess.run(['systemctl','is-enabled','--quiet',HTTPS_SERVICE]).returncode==0
    if old_unit is None and (running or enabled): raise RuntimeError('Unowned HTTPS service already exists')
    try:
        candidate=_caddyfile(host)
        # Validate without provisioning a second ACME account as root.
        if old_config!=candidate: _write_atomic(config,candidate)
        _run(binary,'adapt','--config',config,'--adapter','caddyfile')
        if old_unit!=body: _write_atomic(unit,body);_run('systemctl','daemon-reload')
        _run('systemctl','enable',HTTPS_SERVICE)
        if not running: _run('systemctl','start',HTTPS_SERVICE)
        elif old_config!=candidate or old_unit!=body: _run('systemctl','restart',HTTPS_SERVICE)
        _say('Waiting for trusted HTTPS certificate for '+host)
        deadline=time.monotonic()+150
        with heartbeat('ACME certificate issuance',_say):
            while True:
                try:
                    _https_request(host,'/',loopback=True)
                    break
                except (OSError,http.client.HTTPException) as exc:
                    if time.monotonic()>=deadline:
                        raise RuntimeError('Trusted HTTPS unavailable; inspect journalctl -u '+HTTPS_SERVICE+' and provider TCP 80/443 or public DNS') from exc
                    time.sleep(3)
        _say('Trusted HTTPS certificate verified; automatic renewal enabled')
        yield
    except BaseException:
        # Do not take over another web server or leave a new failed service enabled.
        subprocess.run(['systemctl','stop',HTTPS_SERVICE],check=False)
        if not enabled: subprocess.run(['systemctl','disable',HTTPS_SERVICE],check=False)
        for path,old in ((config,old_config),(unit,old_unit)):
            if old is None: path.unlink(missing_ok=True)
            else: _write_atomic(path,old)
        _run('systemctl','daemon-reload')
        if running: _run('systemctl','start',HTTPS_SERVICE)
        raise


def _publish(cfg, archive, expected, verifier, discord=None):
    if not valid_admin_verifier(verifier): raise ValueError('Administrator password verifier required')
    install=Path(cfg['installRoot']); controller=Path(__file__).resolve().parents[1]
    release=install/'Releases/linux'
    service_controller=install/'Controllers/CinterForgeCraftMaster'
    service_config=install/'Service.json'
    unit=SYSTEMD_UNIT; active=install/'Active.json'
    _require_idle()
    if digest(archive)!=expected: raise RuntimeError('Application archive SHA-256 mismatch')
    # No persistent digest-named application directories. Prepare and validate
    # the replacement first, keeping the previous named install for rollback.
    for path in (release,service_controller):
        if path.is_symlink() or (path.exists() and (not path.is_dir() or
                any(p.is_symlink() or p.stat().st_uid!=0 or p.stat().st_mode&0o022 for p in (path,*path.rglob('*'))))):
            raise RuntimeError('Unsafe existing application directory: '+str(path))
    for path in (service_config,active,unit):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise RuntimeError('Unsafe application configuration: '+str(path))
    old_unit=unit.read_text('utf-8') if unit.is_file() else None
    old_active=active.read_text('utf-8') if active.is_file() else None
    old_config=service_config.read_text('utf-8') if service_config.is_file() else None
    if discord is None and old_config:
        discord=json.loads(old_config).get('discordLobby')
    if discord is not None:
        from lifecycle.discord_lobby import validate_config
        discord=validate_config(discord)
    with tempfile.TemporaryDirectory(prefix='Application-',dir=install) as tmp:
        scratch=Path(tmp)
        pending=scratch/'Release';pending.mkdir()
        extract(archive,pending,_say,limit=2*1024**3)
        _, pending_data = _stage(pending)
        from lifecycle import minecraft_data
        selected = minecraft_data.require_packaged_java_pin(pending_data)
        # A previously deployed patch is never silently replaced by an older
        # Java selection. This runs before swapping any live application files.
        if active.is_file():
            _, previous_data = _stage(_release(cfg))
            previous = minecraft_data.packaged_java_pin(previous_data)
            if minecraft_data._patch_version(selected['version']) < minecraft_data._patch_version(previous['version']):
                raise RuntimeError(f'Refusing Minecraft Java downgrade {previous["version"]} -> {selected["version"]}')
        pending.chmod(0o755)
        pending_controller=scratch/'Controller'
        shutil.copytree(controller,pending_controller)
        pending_controller.chmod(0o755)
        _as_service(cfg,'_verify-runtime')
        was_running=_unit_active()
        if was_running: _run('systemctl','stop',SERVICE)
        moved=[]; installed=[]
        try:
            for dest,source,previous in ((release,pending,scratch/'PreviousRelease'),
                                         (service_controller,pending_controller,scratch/'PreviousController')):
                if dest.exists(): dest.rename(previous);moved.append((dest,previous))
                source.rename(dest);installed.append(dest)
            binary,data=_stage(release)
            _run('runuser','-u',ACCOUNT,'--',binary,'export-name','--world-folder','CinterForge TestGrounds')
            _write_atomic(service_config,json.dumps({**cfg,'release':str(release),'adminVerifier':verifier, **({'discordLobby':discord} if discord else {})},sort_keys=True),service_private=True)
            body=f'''[Unit]
Description=CinterForge CraftMaster management
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
User={ACCOUNT}
Group={ACCOUNT}
WorkingDirectory={service_controller}
Environment=CINTER_DEPLOY_CONFIG={service_config}
ExecStart=/usr/bin/python3 -B -m lifecycle.deployment _serve
Restart=on-failure
RestartSec=5
TimeoutStopSec=240
KillMode=mixed
NoNewPrivileges=yes
UMask=0027
[Install]
WantedBy=multi-user.target
'''
            _write_atomic(unit,body); _run('systemctl','daemon-reload'); _run('systemctl','enable','--now',SERVICE)
            _ready(); _verify_https_console(cfg['publicHost'],loopback=True); _write_atomic(active,json.dumps({'release':str(release),'controller':str(service_controller),
                                                      'sha256':expected},sort_keys=True))
        except BaseException:
            subprocess.run(['systemctl','stop',SERVICE],check=False)
            for dest in reversed(installed): shutil.rmtree(dest)
            for dest,previous in reversed(moved): previous.rename(dest)
            for path,old in ((unit,old_unit),(active,old_active),(service_config,old_config)):
                if old is not None: _write_atomic(path,old,service_private=path==service_config)
                else: path.unlink(missing_ok=True)
            if old_unit is None: subprocess.run(['systemctl','disable',SERVICE],check=False)
            _run('systemctl','daemon-reload')
            if was_running: _run('systemctl','start',SERVICE)
            raise
    archive.unlink(); _say('Application deployment PASS; persistent worlds retained')


def _backup(cfg, destination):
    if any(p.is_symlink() for p in (destination,*destination.rglob('*'))): raise RuntimeError('Linked world; refusing backup')
    path=Path(cfg['dataRoot'])/'Backups'/(destination.name+'-'+uuid.uuid4().hex)
    count=0; last=0
    def copy(src,dst):
        nonlocal count,last
        result=shutil.copy2(src,dst);count+=1
        if time.monotonic()-last>=5: _say(f'Backing up {destination.name}: {count:,} files');last=time.monotonic()
        return result
    with heartbeat('world backup',_say): shutil.copytree(destination,path,copy_function=copy)
    _say('Backup retained: '+str(path));return path


def _world(cfg, archive, name, entry):
    from lifecycle.world_artifacts import catalog_entries, installed_world_current, install_java_package, require_closed_java_save
    catalog_entries({'schema':'cinterforge.craftmaster.java-catalog.v1','worlds':{name:entry}})
    saves=Path(cfg['dataRoot'])/'Worlds'; destination=saves/entry['folder']
    if installed_world_current(destination,entry): _say('World revision already installed; preserving live save');return
    backup=None
    if destination.exists():
        require_closed_java_save(destination);backup=_backup(cfg,destination)
    install_java_package(archive,saves,name,entry,cfg['sourceChannel'],report=_say)
    if backup is not None and (backup/'CinterForge/HostedAtlas').is_dir():
        output=destination/'CinterForge/HostedAtlas'
        if not output.exists(): shutil.copytree(backup/'CinterForge/HostedAtlas',output)
    _say('World deployment PASS: '+name)


def _atlas(cfg, archive, name, entry):
    from lifecycle.world_artifacts import safe_member
    folder=entry['folder']
    if len(safe_member(folder).parts)!=1 or len(safe_member(name).parts)!=1: raise ValueError('Invalid world name')
    world=Path(cfg['dataRoot'])/'Worlds'/folder
    if not (world/'level.dat').is_file() or any(p.is_symlink() for p in (world,*world.parents,world/'CinterForge')):
        raise RuntimeError('Publish the complete world before its Atlas')
    owned=world/'CinterForge';owned.mkdir(exist_ok=True)
    output=owned/'HostedAtlas'
    if output.is_symlink() or (output.exists() and not output.is_dir()): raise RuntimeError('Unsafe HostedAtlas path')
    with tempfile.TemporaryDirectory(prefix='HostedAtlas-',dir=owned) as tmp:
        pending=Path(tmp)/'Output';pending.mkdir();extract(archive,pending,_say)
        manifest=json.loads((pending/'AtlasManifest.json').read_text('utf-8'))
        files=manifest.get('files')
        if manifest.get('schema')!='cinterforge.craftmaster.atlas.v1' or not isinstance(files,dict) or name+'.htm' not in files:
            raise RuntimeError('Invalid Atlas manifest')
        if set(files)|{'AtlasManifest.json'}!={p.relative_to(pending).as_posix() for p in pending.rglob('*') if p.is_file()}:
            raise RuntimeError('Atlas inventory differs from manifest')
        for rel,record in files.items():
            file=pending.joinpath(*safe_member(rel).parts)
            if rel.lower().endswith(('.zip','.mcworld')) or file.stat().st_size!=record['bytes'] or digest(file)!=record['sha256']:
                raise RuntimeError('Invalid Atlas member '+rel)
        retired=Path(tmp)/'Previous'
        if output.exists(): output.rename(retired)
        try: pending.rename(output)
        except BaseException:
            if retired.exists(): retired.rename(output)
            raise
    from urllib.parse import quote
    _say('Atlas deployment PASS: http://'+cfg.get('publicHost','127.0.0.1')+':20330/published/'+quote(folder,safe='')+'/Output/'+quote(name+'.htm',safe=''))


def _setup_runtime(cfg):
    from lifecycle import driver
    from lifecycle import minecraft_data
    from data import CinterForgeJava as java
    from data.CinterForgeLifecycleBedrock import require_bedrock_eula
    if not cfg['acceptJavaEula'] or not cfg['acceptBedrockEula']: raise RuntimeError('Explicit EULA acceptance required')
    root=driver.ROOT/'Server/Java'
    minecraft_data.require_java_eula(root,interactive=True,input_fn=lambda _: 'accept')
    require_bedrock_eula(driver.BUILDS,'linux',interactive=True,input_fn=lambda _: 'accept',app='CinterForgeCraftMaster')
    java.ensure_runtime(root,minecraft_data,target='linux',arch='x64',execute=True)
    bds=driver.setup_bedrock_host('linux',offline=False)
    runtime=driver.setup_runtime_env('linux',offline=False)
    hosting=driver.setup_standalone_host('linux',offline=False)
    if not all((bds,runtime,hosting)): raise RuntimeError('Incomplete native hosting Setup')
    driver.write_json(driver.ROOT/'Setup/linux.json',{'schema':'cinterforge.craftmaster.setup.v1','target':'linux','version':driver.VERSION,
        'bedrock_archive':bds,'server_runtime_env':runtime,'server_bedrock_hosting':hosting})
    # Setup downloads only explicitly configured catalog entries; never replace a live save.
    if cfg['worlds']:
        from lifecycle.world_artifacts import fetch_public_catalog, install_catalog_world, installed_world_current
        entries=fetch_public_catalog(cfg['sourceChannel']);saves=driver.java_saves_root()
        for name in cfg['worlds']:
            if name not in entries: raise RuntimeError('World not in source catalog: '+name)
            entry=entries[name];destination=saves/entry['folder']
            if destination.exists():
                if installed_world_current(destination,entry): _say('Keeping existing world '+name);continue
                raise RuntimeError('Setup never replaces an installed world; publish world explicitly: '+name)
            install_catalog_world(saves,name,entry,cfg['sourceChannel'],report=_say)


def _verify_runtime():
    from lifecycle import driver, minecraft_data
    from data import CinterForgeJava as java
    from data.CinterForgeLifecycleBedrock import official_bedrock_archive
    java.ensure_runtime(driver.ROOT/'Server/Java',minecraft_data,target='linux',arch='x64',execute=True,offline=True)
    official_bedrock_archive(driver.BUILDS,'linux');driver.verified_runtime_env('linux')
    candidate,_,provider,launcher,_=driver._standalone_sources('linux')
    driver._verify_standalone_payload(candidate,provider,launcher,'linux')
    _say('Java, Bedrock, RuntimeEnv and Endstone provider verified')


def _test(cfg, fixture):
    # Real native conversion, Java hosting check on a disposable fixture,
    # and installed HTTP report. Never start a production world in Test.
    from lifecycle import driver, minecraft_data
    from data import CinterForgeJava as java
    binary,data=_stage(_release(cfg));_verify_runtime()
    status=_report()
    if status.get('java_status')!='stopped' or status.get('bedrock_status')!='stopped':
        raise RuntimeError('Stop both game servers before remote acceptance to protect host memory')
    root=driver.acceptance_root('linux')/'Deployment';root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='Run-',dir=root) as tmp:
        temp=Path(tmp);extract(fixture,temp,_say,limit=64*1024**2)
        driver.run_command([sys.executable,str(temp/'accept_atest.py'),'--cli',str(binary),'--fixture',str(temp/'atest.zip'),
            '--smoke','--data-dir',str(data),'--acceptance-root',str(temp/'Acceptance')],stage='Remote real conversion and incremental update')
        world=temp/'Acceptance/TestInputs/atest'
        root_java=driver.ROOT/'Server/Java'
        prepared=java.ensure_runtime(root_java,minecraft_data,target='linux',arch='x64',execute=True,offline=True)
        command=java.controller_command(binary,data,root_java,world,'serve',prepared=prepared,extra=('--check','--memory-mib',str(cfg['javaMemoryMiB'])))
        driver.run_command(command,stage='Remote Java hosting acceptance (disposable fixture)')
    _say('Remote native conversion and Java hosting acceptance PASS')
    report=_report()
    for row in report['java_worlds']:
        if row.get('atlas_ready') and row.get('atlas_url'):
            with urllib.request.urlopen('http://127.0.0.1:20330'+row['atlas_url'],timeout=30) as response:
                if response.status!=200 or b'<html' not in response.read(8192).lower(): raise RuntimeError('Installed Atlas HTTP response invalid')
            _say('Installed Atlas HTTP PASS: '+row['name'])
    _say('Remote Test PASS: actual converter, isolated Java hosting and management HTTP; Bedrock live client acceptance remains separate')


def activate_content(builds, engine, archive, revision):
    from lifecycle import minecraft_data
    return minecraft_data.install_content(builds, engine, archive, revision, _say)


def _install_content(cfg, archive, revision):
    _, engine = _stage(_release(cfg))
    from lifecycle import minecraft_data
    builds=Path(cfg['dataRoot'])/'Builds'
    activate_content(builds,engine,archive,revision)
    minecraft_data.store_content_distribution(minecraft_data.content_root(builds)/'Distribution',archive,revision)


def _install_server_sdk(cfg, archive, revision):
    """Install the verified owner SDK Stage, never overwrite a live release."""
    from lifecycle import runtime_api, world_artifacts
    if digest(archive) != revision:
        raise RuntimeError('ServerSDK archive checksum mismatch')
    builds = Path(cfg['dataRoot'])/'Builds'
    target = builds/'Applications/CinterForgeServer/ServerSDK/Stage/ServerSDK'
    if any(p.is_symlink() for p in (target, *target.parents)):
        raise RuntimeError('Linked ServerSDK Stage')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ServerSDK-', dir=target.parent) as tmp:
        scratch = Path(tmp)
        pending = scratch/'Extracted'; pending.mkdir()
        world_artifacts.extract_regular_zip(archive, pending, _say)
        source = pending/'ServerSDK'
        if set(p.name for p in pending.iterdir()) != {'ServerSDK'}:
            raise RuntimeError('Unexpected ServerSDK archive members')
        runtime_api.server_sdk_members(source)
        previous = scratch/'Previous'
        if target.exists():
            os.replace(target, previous)
        try:
            os.replace(source, target)
        except BaseException:
            if previous.exists():
                os.replace(previous, target)
            raise
    _say('ServerSDK Stage installed: '+str(target)+'; live application unchanged')


def remote(action,cfg,args):
    if action.startswith('_'):
        _env(cfg)
        if action in ('_library-report','_library-sync'):
            from lifecycle.library_sync import remote_sync
            return remote_sync(cfg,action.removeprefix('_library-'),*args)
        if action=='_content': return _install_content(cfg,Path(args[0]),args[1])
        if action=='_server-sdk': return _install_server_sdk(cfg,Path(args[0]),args[1])
        if action=='_setup': return _setup_runtime(cfg)
        if action=='_verify-runtime': return _verify_runtime()
        if action=='_world': return _world(cfg,Path(args[0]),args[1],json.loads(args[2]))
        if action=='_sync-push-check': return _remote_push_check(cfg,*args)
        if action=='_sync-push': return _remote_push(cfg,Path(args[0]),args[1],None if args[2]=='-' else args[2])
        if action=='_sync-pull': return _remote_retrieve(cfg,*args)
        if action=='_sync-unpublish': return _remote_unpublish(cfg,*args)
        if action=='_atlas': return _atlas(cfg,Path(args[0]),args[1],json.loads(args[2]))
        if action=='_test': return _test(cfg,Path(args[0]))
        if action=='_serve':
            from lifecycle import driver
            # Read the root-owned service configuration at launch; never pass it to child games.
            driver.ADMIN_VERIFIER=cfg.get('adminVerifier')
            driver.DISCORD_LOBBY_CONFIG=cfg.get('discordLobby')
            # Publication validates the deployed Stage. Runtime only resolves paths.
            stage=Path(cfg['release'])/'CinterForgeCraftMaster'
            binary,data=stage/'bin'/driver.target_exe('linux'),stage/'data'
            return driver.start_craftmaster(installed=(binary,data),bind_address='0.0.0.0')
        raise ValueError('Unknown internal deployment operation')
    if os.geteuid()!=0: raise RuntimeError('Remote deployment operations require administrator SSH or passwordless sudo')
    import fcntl
    _identity(cfg,create=action=='setup')
    lock=Path(cfg['installRoot'])/'Deployment.lock'
    with lock.open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if action=='setup':
            _require_idle(); running=_unit_active()
            if running: _run('systemctl','stop',SERVICE)
            try: _as_service(cfg,'_setup')
            finally:
                if running: _run('systemctl','start',SERVICE)
            _say('Remote Setup PASS');return
        if action=='publish':
            if len(args)!=4: raise ValueError('Administrator password verifier required')
            auth=_incoming(cfg,*args[2:])
            try:
                archive=_incoming(cfg,*args[:2])
                if auth.stat().st_size>8192: raise ValueError('Invalid private deployment authorization file')
                record=json.loads(auth.read_text('utf-8'))
                discord=None
                if isinstance(record,dict) and set(record)=={'adminVerifier','discordLobby'}:
                    from lifecycle.discord_lobby import validate_config
                    discord=validate_config(record['discordLobby'])
                    verifier=record['adminVerifier']
                else:
                    verifier=record
                if not valid_admin_verifier(verifier): raise ValueError('Invalid administrator verifier')
                _require_idle()
                with _provision_https(cfg):
                    return _publish({**cfg,'adminHttpsProxy':True},archive,args[1],verifier,discord=discord)
            finally: auth.unlink(missing_ok=True)
        if action=='library-report':
            if len(args)!=1 or args[0] not in ('assets','stories'): raise ValueError('Unknown library')
            return _as_service(cfg,'_library-report',*args)
        if action=='library-sync':
            if len(args)!=4 or args[0] not in ('assets','stories'): raise ValueError('Invalid library transfer')
            kind,filename,checksum,token=args
            archive=_incoming(cfg,filename,checksum)
            try: return _as_service(cfg,'_library-sync',kind,str(archive),token)
            finally: archive.unlink(missing_ok=True)
        if action=='library-clean':
            if len(args)!=1 or not re.fullmatch(r'[a-f0-9]{32}',args[0]): raise ValueError('Invalid library transfer token')
            transfer=Path(cfg['dataRoot'])/'Backups'/('Library-'+args[0])
            if transfer.resolve()!=transfer or not transfer.is_dir(): raise RuntimeError('Unsafe library transfer path')
            (transfer/'Delta.zip').unlink(missing_ok=True); transfer.rmdir(); return
        if action=='server-sdk':
            archive=_incoming(cfg,*args)
            _as_service(cfg,'_server-sdk',str(archive),args[1])
            archive.unlink(); return
        if action=='content':
            archive=_incoming(cfg,*args)
            _as_service(cfg,'_content',str(archive),args[1])
            archive.unlink(); return
        if action=='publish-cloudflare':
            raise ValueError('Application deployment requires direct Linux Stage and administrator password')
        if action=='sync-push-check':
            _release(cfg); _as_service(cfg,'_sync-push-check',*args);return
        if action=='sync-push':
            _release(cfg); expected=args[3]
            if expected not in ('-','replace') and not re.fullmatch(r'(?:content:)?[a-f0-9]{64}',expected): raise ValueError('Invalid prior revision')
            archive=_incoming(cfg,*args[:2])
            _as_service(cfg,'_sync-push',str(archive),args[2],expected)
            archive.unlink(); _refresh_world_inventory();return
        if action in ('sync-pull','sync-unpublish'):
            _release(cfg); _require_idle()
            running=_unit_active()
            if running: _run('systemctl','stop',SERVICE)
            try: _as_service(cfg,'_'+action,*args)
            finally:
                if running: _run('systemctl','start',SERVICE)
            if running: _ready()
            return
        if action=='sync-clean':
            token=args[0]
            if not re.fullmatch(r'[a-f0-9]{32}',token): raise ValueError('Invalid retrieval token')
            transfer=Path(cfg['dataRoot'])/'Backups'/('Transfer-'+token)
            if transfer.is_symlink() or transfer.resolve()!=transfer: raise RuntimeError('Unsafe retrieval path')
            for name in ('World.zip','WorldSnapshot.json'): (transfer/name).unlink(missing_ok=True)
            transfer.rmdir();return
        if action in ('world','atlas','test'):
            archive=_incoming(cfg,*args[:2]);_release(cfg)
            if action=='world':
                _require_idle();running=_unit_active()
                if running: _run('systemctl','stop',SERVICE)
                try: _as_service(cfg,'_world',str(archive),*args[2:])
                finally:
                    if running: _run('systemctl','start',SERVICE)
                if running: _ready()
            elif action=='atlas': _as_service(cfg,'_atlas',str(archive),*args[2:])
            else: _as_service(cfg,'_test',str(archive))
            archive.unlink();return
        raise ValueError('Unknown deployment action')


if __name__=='__main__':
    try:
        if sys.argv[1:]==['_serve']:
            cfg=json.loads(Path(os.environ['CINTER_DEPLOY_CONFIG']).read_text('utf-8'));remote('_serve',cfg,[])
        else: remote(sys.argv[1],json.loads(sys.argv[2]),sys.argv[3:])
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as exc:
        _say('FAIL: '+str(exc));sys.exit(1)
