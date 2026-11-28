"""CraftMaster's Java server runtime. The server is Mojang's verified version-pinned JAR.
No download, EULA auto-acceptance, alternate terrain engine or shell execution.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import tempfile
import zipfile
import ipaddress
import signal
import os
import platform
from pathlib import Path
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import uuid

import minecraft_data
from world_artifacts import require_closed_java_save
try:
    from CinterForgeJava import hosting_directory, hosting_properties_defaults
except ModuleNotFoundError:
    from data.CinterForgeJava import hosting_directory, hosting_properties_defaults


def log(text):
    print('[CraftMaster Java] ' + text, flush=True)


def runtime(args):
    jar = (args.server_jar or (minecraft_data.java_root(None) /
           f'minecraft_server_{minecraft_data.JAVA_VERSION}.jar')).resolve(strict=True)
    if minecraft_data.digest(jar, 'sha1') != minecraft_data.SERVER_SHA1:
        raise RuntimeError(f'Java server JAR does not match the official {minecraft_data.JAVA_VERSION} pin')
    return minecraft_data.java_command(args.java), jar


def check_world(path):
    if path.is_symlink() or not path.name or not path.is_absolute():
        raise RuntimeError('Use an absolute, non-linked Java save path')
    if path.resolve() != path or any(p.is_symlink() for p in path.parents):
        raise RuntimeError('Linked Java save paths are not supported')


def java_properties(root, args, *, generating):
    path = root / 'server.properties'
    isolated = generating or args.check
    if path.is_symlink():
        raise RuntimeError('Linked Java server configuration')
    if path.exists() and not isolated:
        return  # Preserve the owner's existing server configuration.
    port = args.port
    if isolated:
        # Generation and smoke verification never expose a server to the LAN.
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
    values = hosting_properties_defaults(port)
    if isolated:
        values.update({'server-ip': '127.0.0.1', 'white-list': 'true'})
    if generating:
        values.update({'level-seed': args.seed, 'spawn-protection': '0'})
    # --world selects the save directory; the server's level-name supplies
    # the new world's internal LevelName shown by Minecraft Singleplayer.
    # Never rename an existing save when hosting it.
    if generating:
        values['level-name'] = args.world.name
        values['initial-enabled-packs'] = 'vanilla,file/CinterForgeEssentials.zip'
    # Java properties are line-based; no user-controlled newlines or backslashes.
    if any('\n' in str(v) or '\r' in str(v) or '\\' in str(v) for v in values.values()):
        raise ValueError('Invalid Java properties value')
    path.write_text(''.join(f'{k}={v}\n' for k, v in values.items()), encoding='utf-8')


# One authored resource/data pack, distributed by the actual Java controller.
PACK_NAME = 'CinterForgeEssentials.zip'
PACK_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, 'https://cinterforge.com/minecraft/java/essentials'))
PACK_ROUTE = '/CinterForgeEssentials/'


def addon_archive(data, name, subtree):
    root = data / name
    metadata = root / 'pack.mcmeta'
    assets = root / subtree
    if root.is_symlink() or metadata.is_symlink() or not metadata.is_file() or not assets.is_dir() or assets.is_symlink():
        raise RuntimeError('Missing staged CinterForge Java pack: ' + name)
    members = [metadata, *sorted(assets.rglob('*'))]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in members:
            if path.is_symlink():
                raise RuntimeError('Linked Java pack member: ' + str(path))
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(root).as_posix(), (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, path.read_bytes())
    return buffer.getvalue()


def install_addon_data(world, data):
    payload = addon_archive(data, 'java_object_datapack', 'data')
    directory = world / 'datapacks'
    target = directory / PACK_NAME
    if directory.is_symlink() or target.is_symlink():
        raise RuntimeError('Linked Java add-on installation path')
    directory.mkdir(exist_ok=True)
    if target.exists():
        if target.read_bytes() == payload:
            return
        try:
            with zipfile.ZipFile(target) as archive:
                description = json.loads(archive.read('pack.mcmeta'))['pack']['description']
            if description != 'CinterForge Essentials — Java objects':
                raise ValueError('Not the managed CinterForge data pack')
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            raise RuntimeError('Refusing to overwrite an unrelated Java data pack: ' + str(target)) from exc
    # Replace only our own pack. Keep every other world data pack unchanged.
    with tempfile.TemporaryDirectory(prefix='CinterForgePack-', dir=world / 'CinterForge' if (world / 'CinterForge').is_dir() and not (world / 'CinterForge').is_symlink() else directory) as temp:
        pending = Path(temp) / PACK_NAME
        pending.write_bytes(payload)
        os.replace(pending, target)
    log('Installed CinterForge Essentials data pack: ' + str(target))


def pack_properties(path, url, digest):
    # Preserve unrelated Java settings, including existing world/port/EULA policy.
    lines = path.read_text(encoding='utf-8').splitlines()
    keys = {'resource-pack', 'resource-pack-sha1', 'resource-pack-id', 'require-resource-pack'}
    current = {}
    for line in lines:
        match = re.match(r'^\s*([\w-]+)\s*[:=]\s*(.*)$', line)
        if match:
            current[match[1]] = match[2].replace(r'\:', ':').replace(r'\=', '=')
    if current.get('resource-pack') and not (current.get('resource-pack-id') == PACK_ID and PACK_ROUTE in current['resource-pack']):
        raise RuntimeError('An unrelated server resource pack is configured; merge it deliberately before enabling CinterForge Essentials.')
    values = {'resource-pack': url, 'resource-pack-sha1': digest, 'resource-pack-id': PACK_ID, 'require-resource-pack': 'true'}
    kept = [line for line in lines if not (re.match(r'^\s*([\w-]+)\s*[:=]', line) and re.match(r'^\s*([\w-]+)\s*[:=]', line)[1] in keys)]
    updated = '\n'.join(kept + [f'{key}={value}' for key, value in values.items()]) + '\n'
    with tempfile.TemporaryDirectory(prefix='PackProperties-', dir=path.parent) as temp:
        pending = Path(temp) / path.name
        pending.write_text(updated, encoding='utf-8')
        os.replace(pending, path)


def pack_address(path, isolated):
    if isolated:
        return '127.0.0.1', '127.0.0.1'
    # Java properties are line-based. A blank bind value must not consume
    # the following property (e.g. online-mode=true) as an IPv4 address.
    configured = ''
    for line in path.read_text(encoding='utf-8').splitlines():
        match = re.fullmatch(r'[ \t]*server-ip[ \t]*[:=][ \t]*(.*)', line)
        if match:
            configured = match[1].strip()
    if configured and configured not in ('0.0.0.0', '::'):
        # Use exactly the owner's IPv4 bind address when specified.
        address = str(ipaddress.IPv4Address(configured))
        return address, address
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(LAN_GROUP)
            address = sock.getsockname()[0]
    except OSError:
        address = '127.0.0.1'
        log('No LAN route; Java resource pack is reachable from this host only.')
    return '0.0.0.0', address


@contextmanager
def java_resource_pack(root, data, *, isolated=False):
    payload = addon_archive(data, 'java_object_resources', 'assets')
    digest = hashlib.sha1(payload).hexdigest()
    route = PACK_ROUTE + digest + '.zip'
    class Handler(BaseHTTPRequestHandler):
        def send_pack(self, head=False):
            if self.path != route:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/zip')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            if not head:
                self.wfile.write(payload)
        def do_GET(self):
            self.send_pack()
        def do_HEAD(self):
            self.send_pack(head=True)
        def log_message(self, fmt, *args):
            pass
    properties = root / 'server.properties'
    bind, address = pack_address(properties, isolated)
    port = 0
    if not isolated and os.environ.get('CINTER_DEPLOY_PUBLIC_HOST'):
        address = os.environ['CINTER_DEPLOY_PUBLIC_HOST']
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', address):
            raise RuntimeError('Invalid configured public Java resource pack host')
        bind = '0.0.0.0'
        port = int(os.environ.get('CINTER_DEPLOY_JAVA_PACK_PORT', '20331'))
        if not 1 <= port <= 65535: raise RuntimeError('Invalid Java resource pack port')
    # Serve only the immutable pack bytes, never the save, runtime or source directory.
    with ThreadingHTTPServer((bind, port), Handler) as server:
        url = f'http://{address}:{server.server_port}{route}'
        pack_properties(properties, url, digest)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            log('Required Java resource pack: ' + url + ' SHA-1=' + digest)
            yield url
        finally:
            server.shutdown()
            thread.join(timeout=5)


def prepare(args, *, generating):
    world = args.world.absolute()
    check_world(world)
    if generating and world.exists():
        raise RuntimeError('Generate requires a new save path; existing worlds are never replaced')
    if not generating:
        require_closed_java_save(world)
        if (world / 'level.dat').is_symlink():
            raise RuntimeError('Linked Java level.dat')
        with (world / 'level.dat').open('rb') as file:
            if file.read(2) != b'\x1f\x8b':
                raise RuntimeError('Not a Java save (level.dat is not gzip NBT)')
    # Server binaries' extracted libraries, logs and config are not world
    # artifacts and must never leak into the published Java save ZIP.
    server_root = args.server_root.absolute()
    if server_root.resolve() != server_root or any(p.is_symlink() for p in server_root.parents):
        raise RuntimeError('Linked server runtime path')
    if server_root == world or world in server_root.parents:
        raise RuntimeError('Java server runtime must be outside the world save')
    base = hosting_directory(server_root, world).parent
    root = base / ('Generation' if generating else 'HostingCheck' if args.check else 'Hosting')
    if any(p.is_symlink() for p in (server_root, base, root, root/'eula.txt')):
        raise RuntimeError('Linked server runtime path')
    minecraft_data.require_java_eula(server_root)
    java, jar = runtime(args)
    if generating:
        world.mkdir(parents=True, exist_ok=False)
    root.mkdir(parents=True, exist_ok=True)
    # Mojang requires its own eula.txt in each runtime directory. Only derive
    # it from the explicit installation receipt, never from a smoke flag.
    (root / 'eula.txt').write_text('eula=true\n', encoding='utf-8')
    java_properties(root, args, generating=generating)
    install_addon_data(world, args.data_dir)
    command = [java, '-Xmx' + str(args.memory_mib) + 'M', '-jar', str(jar),
               '--universe', str(world.parent), '--world', world.name, 'nogui']
    return world, root, command


class Console:
    """Drive the real server's stdin, and require positive command barriers."""
    def __init__(self, command, root):
        self.proc = subprocess.Popen(command, cwd=root, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding='utf-8', errors='replace', bufsize=1)
        self.lines = queue.Queue()
        def read():
            try:
                for line in self.proc.stdout:
                    print(line, end='', flush=True)
                    self.lines.put(line.rstrip())
            except Exception as error:
                # Report a failed reader to the waiting caller immediately.
                self.lines.put(error)
            finally:
                self.lines.put(None)
        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()

    def send(self, command):
        if self.proc.poll() is not None:
            raise RuntimeError(f'Java server exited: {self.proc.returncode}')
        self.proc.stdin.write(command + '\n')
        self.proc.stdin.flush()

    def wait(self, predicate, timeout, *, reject_errors=True):
        end = time.monotonic() + timeout
        result = []
        heartbeat = time.monotonic() + 15
        while time.monotonic() < end:
            try:
                line = self.lines.get(timeout=min(1, max(.01, end - time.monotonic())))
            except queue.Empty:
                if time.monotonic() >= heartbeat:
                    log('Waiting for server response...')
                    heartbeat = time.monotonic() + 15
                continue
            if isinstance(line, Exception):
                raise RuntimeError(f'Java server output reader failed: {line}') from line
            if line is None:
                raise RuntimeError('Java server exited before completing the requested operation')
            result.append(line)
            if reject_errors and any(s in line for s in ('Unknown or incomplete command', 'Incorrect argument for command', 'Incomplete (expected', '<--[HERE]', 'That position is not loaded', 'Too many blocks', 'No chunk was marked')):
                raise RuntimeError('Java command failed: ' + line)
            if predicate(line):
                return result
        raise RuntimeError('Timed out waiting for Java server response')

    @staticmethod
    def said(line, token):
        return bool(re.search(r'\[Server\] ' + re.escape(token) + r'\s*$', line))

    def batch(self, commands, timeout=120):
        token = 'CINTER_DONE_' + uuid.uuid4().hex
        for command in commands:
            self.send(command)
        self.send('say ' + token)
        return self.wait(lambda line: self.said(line, token), timeout)

    def loaded(self, chunks):
        # Check every target chunk, not just a corner or elapsed sleep.
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            token = 'CINTER_LOADED_' + uuid.uuid4().hex
            checks = ' '.join(f'if loaded {x*16} 64 {z*16}' for x,z in chunks)
            lines = self.batch([f'execute in minecraft:overworld {checks} run say {token}'])
            if any(self.said(line, token) for line in lines):
                return
            time.sleep(1)
        raise RuntimeError('Requested Java chunks did not become fully loaded')

    def stop(self):
        if self.proc.poll() is None:
            try:
                self.send('stop')
                self.proc.wait(timeout=180)
            except (OSError, subprocess.TimeoutExpired, RuntimeError):
                self.proc.kill()
                self.proc.wait(timeout=20)
                raise RuntimeError('Java server failed to stop cleanly')
        self.reader.join(timeout=5)
        if self.proc.returncode:
            raise RuntimeError(f'Java server stopped with exit {self.proc.returncode}')


def batches(size):
    # Centered, region-aligned square. Bound individual forceload transactions.
    half = size // 32
    for z in range(-half, half, 8):
        for x in range(-half, half, 8):
            yield [(a,b) for b in range(z,min(z+8,half)) for a in range(x,min(x+8,half))]


def chunk_present(region, x, z):
    path = region / f'r.{x//32}.{z//32}.mca'
    if not path.is_file():
        return False
    with path.open('rb') as f:
        f.seek(4*((z%32)*32+x%32))
        entry = f.read(4)
        if len(entry) != 4:
            return False
        offset, count = int.from_bytes(entry[:3], 'big'), entry[3]
        if offset < 2 or count == 0 or (offset+count)*4096 > path.stat().st_size:
            return False
        f.seek(offset*4096)
        length = int.from_bytes(f.read(4), 'big')
        return 1 < length <= count*4096-4


def region_dir(world):
    candidates = [world/'region', world/'dimensions/minecraft/overworld/region']
    found = [p for p in candidates if p.is_dir() and any(p.glob('*.mca'))]
    if len(found) != 1:
        raise RuntimeError('Expected exactly one populated Java Overworld region directory')
    return found[0]


def validate_generated(world, size):
    region = region_dir(world)
    half = size//32
    for x in range(-half,half):
        for z in range(-half,half):
            if not chunk_present(region,x,z):
                raise RuntimeError(f'Generated chunk missing from saved world: {x},{z}')
    # A newly generated world may have halo/protochunks outside the requested
    # region square. Remove only exterior regions from this fresh world; never
    # run this operation on an existing save. Keep its target chunks intact.
    low, high = -size//1024, size//1024
    for directory in (region, region.parent/'entities', region.parent/'poi'):
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            match = re.fullmatch(r'r\.(-?\d+)\.(-?\d+)\.mca', path.name)
            external = re.fullmatch(r'c\.(-?\d+)\.(-?\d+)\.mcc', path.name)
            if external:
                rx,rz = (int(n)//32 for n in external.groups())
            elif match:
                rx,rz = map(int,match.groups())
            else:
                continue
            if not (low<=rx<high and low<=rz<high):
                if path.is_symlink() or not path.is_file():
                    raise RuntimeError('Unexpected linked generation output')
                path.unlink()
    for directory in (world/'DIM-1/region', world/'DIM1/region',
                      world/'dimensions/minecraft/the_nether/region', world/'dimensions/minecraft/the_end/region'):
        if any(directory.glob('*.mca')):
            raise RuntimeError('Unexpected generated terrain outside the Overworld')
    if not (world/'level.dat').is_file():
        raise RuntimeError('Java server did not save level.dat')
    log(f'Verified {size} x {size} Overworld region extent and {(size//16)**2} saved target chunks')


def default_spawn_columns():
    """Expected blocks in the authored default clearing, independent of its commands."""
    for z in range(-32,33):
        for x in range(-32,33):
            if x*x+z*z>32*32:
                continue
            wall = x*x+z*z<=31*31 and any(
                (x+dx)**2+(z+dz)**2>31*31
                for dx in (-1,0,1) for dz in (-1,0,1) if dx or dz)
            torch = not wall and x*x+z*z<30*30 and (x-8)%16==0 and (z-8)%16==0
            yield x,z,('cobblestone' if wall else 'torch' if torch else 'air'),('cobblestone' if wall else 'air')



def spawn_height(server):
    """Read the original heightmap at X/Z=0 before editing any terrain."""
    tag = 'cinter_spawn_' + uuid.uuid4().hex
    selector = f'@e[type=minecraft:marker,tag={tag},limit=1]'
    prefix = 'execute in minecraft:overworld '
    server.batch([prefix+'positioned 0 0 0 positioned over motion_blocking_no_leaves '
                  'run summon minecraft:marker ~ ~ ~ {Tags:["'+tag+'"]}'])
    try:
        lines = server.batch([prefix+'run data get entity '+selector+' Pos[1]'])
        values = [int(m.group(1)) for line in lines if (m := re.search(
            r'has the following entity data: (-?\d+)(?:\.0+)?[dDfF]?\s*$', line))]
        if len(values) != 1 or not -60 <= values[0] <= 317:
            raise RuntimeError('Could not determine a valid natural spawn surface')
        y = values[0]
        # If the chosen seed has water at the exact center, put the grass
        # above (not in) the fluid. Keep the user's centered X/Z coordinates.
        token = 'CINTER_WATER_' + uuid.uuid4().hex
        lines = server.batch([prefix+f'if block 0 {y-1} 0 minecraft:water run say '+token])
        if any(server.said(line,token) for line in lines):
            y += 1
            log('Natural center is water; raising clearing above water and supporting it to the natural floor')
        if y > 317:
            raise RuntimeError('Natural spawn elevation leaves no room for the perimeter and headroom')
        log(f'Natural spawn platform: (0,{y},0)')
        return y
    finally:
        server.batch([prefix+'run kill '+selector])


def expand_spawn_commands(commands, y):
    """Only the bundled template uses these vertical placeholders."""
    values = {'SUPPORT_BOTTOM': y-4, 'SUPPORT_TOP': y-2, 'GROUND': y-1,
              'FEET': y, 'WALL_TOP': y+1}
    if not -60 <= y <= 317:
        raise RuntimeError('Spawn elevation outside supported world bounds')
    return [re.sub(r'@('+'|'.join(values)+r')@', lambda m: str(values[m.group(1)]), c)
            for c in commands]


def natural_support_commands(y):
    # Fill the gap between each natural solid surface and the grass support,
    # not a fixed-depth slab floating over a ravine or lake. The later air
    # clearing removes the temporary fill above the platform on high columns.
    for x,z,_,_ in default_spawn_columns():
        yield (f'execute positioned {x} 0 {z} positioned over ocean_floor '
               f'run fill ~ ~-1 ~ {x} {y-2} {z} minecraft:dirt')


def verify_saved_spawn(args, world, y):
    if not args.native_cli:
        raise RuntimeError('Native CLI required for persisted spawn verification')
    subprocess.run([args.native_cli, 'verify-java-spawn', str(world/'level.dat'),
                    world.name, str(y)], check=True)


def verify_default_spawn(server, y):
    """Check actual blocks, including torches, not just command completion."""
    lines = server.batch(['gamerule respawn_radius'])
    if not any(re.search(r'\brespawn_radius\b(?:\s+is currently set to\s+|\s*:\s*)0\s*$', line) for line in lines):
        raise RuntimeError('Spawn radius is not verified as zero')
    columns = list(default_spawn_columns())
    for offset in range(0, len(columns), 32):
        token = 'CINTER_SPAWN_' + uuid.uuid4().hex
        checks = ' '.join(
            f'if block {x} {y-1} {z} minecraft:{"dirt" if lower == "cobblestone" else "grass_block"} '
            f'if block {x} {y} {z} minecraft:{lower} if block {x} {y+1} {z} minecraft:{upper} '
            f'if block {x} {y+2} {z} minecraft:air if block {x} 319 {z} minecraft:air'
            for x,z,lower,upper in columns[offset:offset+32])
        result = server.batch(['execute in minecraft:overworld '+checks+' run say '+token])
        if not any(server.said(line, token) for line in result):
            raise RuntimeError(f'Spawn verification failed at column batch {offset}')

def generate(args):
    # Validate and read the operator's command file before creating anything.
    commands = args.commands.read_text(encoding='utf-8').splitlines()
    commands = [s.strip().removeprefix('/') for s in commands if s.strip() and not s.lstrip().startswith('#')]
    if not commands or any(len(s)>32000 for s in commands):
        raise RuntimeError('Invalid or empty generation command file')
    default = args.commands.resolve() == (args.data_dir/'JavaGenerate.mcfunction').resolve()
    world, root, command = prepare(args, generating=True)
    y = None
    server = Console(command, root)
    try:
        server.wait(lambda line: 'Done (' in line and 'For help' in line, 600)
        # Generate center first for spawn preparation; subsequent batches also
        # cover those chunks, with all generation tickets removed after each.
        all_batches = list(batches(args.size))
        all_batches.sort(key=lambda c: min(x*x+z*z for x,z in c))
        for i,chunks in enumerate(all_batches, 1):
            x0,z0 = chunks[0]; x1,z1 = chunks[-1]
            area = f'{x0*16} {z0*16} {x1*16} {z1*16}'
            server.batch(['execute in minecraft:overworld run forceload add '+area])
            server.loaded(chunks)
            server.batch(['execute in minecraft:overworld run forceload remove '+area])
            if i%16 == 0 or i == len(all_batches):
                server.batch(['save-all flush'], 300)
            log(f'Generated batch {i}/{len(all_batches)} ({len(chunks)} chunks)')
        spawn_chunks = [(x,z) for z in range(-2,3) for x in range(-2,3)]
        server.batch(['execute in minecraft:overworld run forceload add -32 -32 32 32'])
        server.loaded(spawn_chunks)
        if default:
            y = spawn_height(server)
            support = list(natural_support_commands(y))
            log(f'Preparing natural terrain support for {len(support)} clearing columns at Y={y-1}')
            for offset in range(0,len(support),64):
                server.batch(['execute in minecraft:overworld run '+c for c in support[offset:offset+64]], 180)
                if offset % 512 == 0 or offset+64 >= len(support):
                    log(f'Natural terrain support: {min(offset+64,len(support))}/{len(support)} columns')
            commands = expand_spawn_commands(commands, y)
        log(f'Building spawn clearing, perimeter and lighting ({len(commands)} commands)')
        for offset in range(0,len(commands),64):
            server.batch(['execute in minecraft:overworld run '+c for c in commands[offset:offset+64]], 180)
        if default:
            verify_default_spawn(server, y)
            log('Verified grass, 244 wall columns, 12 torches and headroom')
        server.batch(['execute in minecraft:overworld run forceload remove -32 -32 32 32', 'save-all flush'], 300)
    finally:
        server.stop()
    validate_generated(world,args.size)
    if default:
        verify_saved_spawn(args, world, y)
        (root/'spawn-height.txt').write_text(str(y)+'\n', encoding='ascii')
    log('Generated Java save: '+str(world))



LAN_GROUP = ('224.0.2.60', 4445)


def lan_payload(name, port):
    # Do not permit a world name to inject another protocol field.
    name = ''.join(c for c in name if c.isprintable()).replace('[', '(').replace(']', ')')
    return f'[MOTD]{name[:200]}[/MOTD][AD]{port}[/AD]'.encode('utf-8')


def announce_lan(name, address, port, stopped):
    """Advertise only a ready, non-loopback IPv4-accessible Java server."""
    if address in ('*', '0.0.0.0', '::', '[::]'):
        interface = None
    else:
        try:
            interface = ipaddress.ip_address(address.strip('[]'))
        except ValueError:
            log('LAN announcement skipped: unrecognized listening address ' + address)
            return
        if interface.version != 4 or interface.is_loopback:
            log('LAN announcement skipped: server is not listening on a LAN IPv4 address')
            return
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
            if interface is not None:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, interface.packed)
                sock.bind((str(interface), 0))
            sock.connect(LAN_GROUP)
            local = sock.getsockname()[0]
            if interface is None:
                log(f'Java Direct Connection: localhost:{port}')
            log(f'Java LAN connection: {local}:{port}')
            packet = lan_payload(name, port)
            while not stopped.is_set():
                sock.send(packet)
                if stopped.wait(1.5):
                    break
    except OSError as error:
        # Discovery failure must not shut down a working server.
        log(f'LAN announcement unavailable: {error}; use Direct Connection on TCP port {port}')


def is_testgrounds_save(name):
    return re.fullmatch(r'CinterForge TestGrounds(?: (?:[2-9]|[1-9][0-9]+))?', name) is not None


def testgrounds_enabled(world):
    # A stale flag on a valuable world can never authorize a destructive reset.
    if not is_testgrounds_save(world.name):
        return False
    # The old Bedrock selection is intentionally not migrated to Java.
    path = world / 'CinterForge/Packs/testgrounds.json'
    if not path.exists() and not path.is_symlink(): return False
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise RuntimeError('Unsafe Java Test Grounds selection')
    value = json.loads(path.read_text('utf-8'))
    if not isinstance(value, dict) or type(value.get('enabled')) is not bool:
        raise RuntimeError('Invalid Java Test Grounds selection')
    return value.get('edition') == 'java' and value['enabled']


@contextmanager
def java_testgrounds_mode(root, enabled):
    # Override only the selected fixture's hosting properties for this session.
    # Existing player data must not keep a returning tester in Survival.
    if not enabled:
        yield
        return
    path = root / 'server.properties'
    values = {'gamemode': 'creative', 'force-gamemode': 'true', 'spawn-protection': '0'}
    def key(line):
        match = re.match(r'^[ \t]*([\w-]+)[ \t]*[:=]', line)
        return match[1] if match else None
    def replace(lines, selected):
        updated = '\n'.join([line for line in lines if key(line) not in values] + selected) + '\n'
        with tempfile.TemporaryDirectory(prefix='TestGroundsProperties-', dir=root) as temp:
            pending = Path(temp) / path.name
            pending.write_text(updated, encoding='utf-8')
            os.replace(pending, path)
    original = path.read_text(encoding='utf-8').splitlines()
    saved = [line for line in original if key(line) in values]
    replace(original, [f'{k}={v}' for k,v in values.items()])
    try:
        log('Java Test Grounds enabled: Creative mode, force game mode, no spawn protection')
        yield
    finally:
        # Preserve unrelated settings written by Mojang during startup/shutdown.
        replace(path.read_text(encoding='utf-8').splitlines(), saved)


def testgrounds_reset_height(server, root):
    # Use the original generation receipt or the saved reset anchor. Never
    # move the test disk up as a result of a previous fixture or player build.
    receipt = root.parent / 'Generation' / 'spawn-height.txt'
    if receipt.is_file() and not receipt.is_symlink():
        y = int(receipt.read_text(encoding='ascii').strip())
    else:
        lines = server.batch(['data get storage cinterforge:testgrounds reset_y'])
        values = [int(m.group(1)) for line in lines if (m := re.search(
            r'has the following (?:entity )?(?:data|contents): (-?\d+)\s*$', line))]
        if len(values) == 1:
            y = values[0]
        else:
            # Adopt an older published test save only at its verified original ring.
            y = spawn_height(server)
            token = 'CINTER_RESET_ANCHOR_' + uuid.uuid4().hex
            lines = server.batch([f'execute in minecraft:overworld positioned 0 {y} 0 '
                'if block ~ ~-1 ~ minecraft:grass_block if block ~31 ~ ~ minecraft:cobblestone '
                'if block ~-31 ~ ~ minecraft:cobblestone if block ~ ~ ~31 minecraft:cobblestone '
                'if block ~ ~ ~-31 minecraft:cobblestone run say '+token])
            if not any(server.said(line, token) for line in lines):
                raise RuntimeError('No verified Test Grounds elevation; refusing to clear unknown terrain')
    if not -60 <= y <= 314:
        raise RuntimeError('Test Grounds elevation leaves insufficient room for fixture walls')
    server.batch([f'data modify storage cinterforge:testgrounds reset_y set value {y}'])
    return y


def reset_testgrounds_commands(y, data_dir):
    # The exact original radius-32 disk, including the ground/support layer.
    # Clear before rebuilding; do not touch terrain outside the disk or below
    # its original four-block support. Each row is within the fill limit.
    columns = list(default_spawn_columns())
    spans = [(z, min(x for x,zz,_,_ in columns if zz == z),
                 max(x for x,zz,_,_ in columns if zz == z)) for z in range(-32,33)]
    clear = [f'fill {lo} {y-4} {z} {hi} 319 {z} minecraft:air' for z,lo,hi in spans]
    # Remove entities in the same bounded rows, including old displays, mobs,
    # loose items and any drops from clearing containers. Never kill players.
    clear += [f'kill @e[type=!minecraft:player,x={lo},y={y-4},z={z},dx={hi-lo},dy={319-(y-4)},dz=0]' for z,lo,hi in spans]
    template = (data_dir / 'JavaGenerate.mcfunction').read_text(encoding='utf-8').splitlines()
    rebuild = expand_spawn_commands([line.strip() for line in template if line.strip() and
                                     not line.lstrip().startswith('#') and
                                     not line.startswith('defaultgamemode ')], y)
    return clear, rebuild


def verify_testgrounds_fixtures(lines, said):
    failures = []
    for line in lines:
        match = re.search(r'\[Server\] CINTERFORGE_JAVA_TESTGROUNDS_BLOCKED_([A-Z0-9_]+)\s*$', line)
        if match:
            failures.append(match.group(1))
    if failures:
        raise RuntimeError('Java Test Grounds fixture checks failed: ' + ', '.join(failures))
    if not any(said(line, 'CINTERFORGE_JAVA_TESTGROUNDS_READY') for line in lines):
        raise RuntimeError('Java Test Grounds fixture construction failed without completion marker; see command log')


def prepare_testgrounds(server, root, data_dir, name):
    if not is_testgrounds_save(name):
        raise RuntimeError('Refusing destructive Test Grounds reset on a non-test save')
    chunks = [(x,z) for z in range(-2,3) for x in range(-2,3)]
    acquired = []
    try:
        for x,z in chunks:
            token = 'CINTER_TICKET_' + uuid.uuid4().hex
            lines = server.batch([f'execute in minecraft:overworld store success score #cf_ticket cf_place run forceload query {x*16} {z*16}',
                                  f'execute if score #cf_ticket cf_place matches 1 run say {token}'])
            if not any(server.said(line, token) for line in lines):
                server.batch([f'execute in minecraft:overworld run forceload add {x*16} {z*16}'])
                acquired.append((x,z))
        server.loaded(chunks)
        y = testgrounds_reset_height(server, root)
        clear, rebuild = reset_testgrounds_commands(y, data_dir)
        log(f'Resetting disposable Java Test Grounds disk at Y={y}; ordinary saves are excluded')
        server.batch(['data remove storage cinterforge:testgrounds prepared'])
        for commands in (clear, rebuild):
            for offset in range(0, len(commands), 32):
                server.batch(['execute in minecraft:overworld run '+c for c in commands[offset:offset+32]], 180)
        verify_default_spawn(server, y)
        lines = server.batch([f'execute in minecraft:overworld positioned 0 {y} 0 run function cinterforge:testgrounds/prepare'], timeout=180)
        verify_testgrounds_fixtures(lines, server.said)
    finally:
        if acquired:
            server.batch([f'execute in minecraft:overworld run forceload remove {x*16} {z*16}' for x,z in acquired])
        server.batch(['save-all flush'], 300)


def host_foreground(command, root, name, *, managed_console=False, testgrounds=False, data_dir=None):
    # Keep the real foreground stdin (including Terminal's PTY), and observe
    # stdout only to detect readiness and the actual configured listen port.
    stopped = threading.Event()
    announcer = None
    endpoint = None
    server = None
    startup = []
    if testgrounds:
        server = Console(command, root)
        try:
            startup = server.wait(lambda line: 'Done (' in line and 'For help' in line, 600)
            if any('Failed to load function cinterforge:' in line or 'Failed to parse function cinterforge:' in line for line in startup):
                raise RuntimeError('CinterForge Essentials function loading failed')
            prepare_testgrounds(server, root, data_dir, name)
            log('Java Test Grounds startup complete')
        except BaseException:
            server.stop()
            raise
        proc = server.proc
    else:
        proc = subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE,
                                stdin=subprocess.PIPE if managed_console else None,
                                stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                errors='replace', bufsize=1)
    if managed_console or testgrounds:
        def relay():
            try:
                for line in sys.stdin:
                    proc.stdin.write(line); proc.stdin.flush()
                    if line.strip().lower() == 'stop': return
            except (OSError, ValueError): return
            finally:
                if proc.poll() is None:
                    try: proc.stdin.write('stop\n'); proc.stdin.flush()
                    except (OSError, ValueError): pass
        threading.Thread(target=relay, daemon=True).start()
    def output():
        if server is None:
            yield from proc.stdout
        else:
            yield from startup
            while True:
                line = server.lines.get()
                if line is None: break
                if isinstance(line, Exception): raise RuntimeError(str(line))
                yield line
    try:
        for line in output():
            if server is None: print(line, end='', flush=True)
            match = re.search(r'Starting Minecraft server on (.+):(\d+)\s*$', line)
            if match and 1 <= int(match.group(2)) <= 65535:
                endpoint = (match.group(1), int(match.group(2)))
            if 'Done (' in line and 'For help' in line and announcer is None:
                if endpoint is None:
                    log('LAN announcement skipped: actual server listen port not reported')
                else:
                    announcer = threading.Thread(target=announce_lan,
                        args=(name, *endpoint, stopped), daemon=True)
                    announcer.start()
            if 'Stopping server' in line or 'Stopping the server' in line:
                stopped.set()
        return proc.wait()
    finally:
        stopped.set()
        if announcer is not None:
            announcer.join(timeout=3)
        if proc.poll() is None:
            # JVM termination runs the normal shutdown hook. The parent
            # lifecycle gives this controller time to wait for saves.
            proc.terminate()
            try:
                proc.wait(timeout=150)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        proc.stdout.close()

def main(argv=None):
    # The host reads redirected server output as UTF-8. Windows Python pipes
    # otherwise default to the ANSI code page (e.g. CP1252), which can kill
    # the console reader on ordinary Unicode Minecraft log messages.
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8' if not sys.stdout.isatty() else None,
                               errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('generate','serve'))
    parser.add_argument('--world', required=True, type=Path)
    parser.add_argument('--data-dir', required=True, type=Path)
    parser.add_argument('--server-root', required=True, type=Path, help='Managed runtime directory under Builds or Steam installation')
    parser.add_argument('--java', type=Path, help='Managed native Java executable from Setup/install')
    parser.add_argument('--server-jar', type=Path, help='Override location, not the official JAR checksum')
    parser.add_argument('--managed-console', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--check', action='store_true', help='Serve: verify readiness and stop cleanly')
    parser.add_argument('--verify-generated-spawn', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--native-cli', help=argparse.SUPPRESS)
    parser.add_argument('--edition', choices=('java',), default='java')
    parser.add_argument('--port', type=int, default=25565)
    parser.add_argument('--memory-mib', type=int, default=4096)
    parser.add_argument('--size', type=int, default=1024)
    parser.add_argument('--seed', default='')
    parser.add_argument('--commands', type=Path)
    args = parser.parse_args(argv)
    # Standalone lifecycle acceptance remains Mac-only. Terminal supplies
    # a verified native runtime and explicit paths for its other platforms.
    if platform.system() not in ('Darwin', 'Linux', 'Windows'):
        parser.error('Unsupported Java server host platform')
    if platform.system() != 'Darwin' and not (args.java and args.server_jar):
        parser.error('Terminal must supply the verified native Java executable and server JAR')
    if not 1<=args.port<=65535 or args.memory_mib<1024:
        parser.error('Invalid port or memory')
    if args.command=='generate' and (args.size<1024 or args.size>16384 or args.size%1024):
        parser.error('Size must be a multiple of 1024 blocks, between 1024 and 16384')
    if args.verify_generated_spawn and (args.command != 'serve' or not args.check):
        parser.error('--verify-generated-spawn requires serve --check')
    if args.check and args.command != 'serve':
        parser.error('--check is only for serve')
    if any(c in args.seed for c in ('\n','\r','\\')):
        parser.error('Invalid seed: newline and backslash are not permitted')
    if args.commands is None:
        args.commands = args.data_dir/'JavaGenerate.mcfunction'
    try:
        if args.command=='generate':
            generate(args)
        else:
            world,root,command=prepare(args,generating=False)
            fixture = not args.check and testgrounds_enabled(world)
            with java_testgrounds_mode(root, fixture), java_resource_pack(root, args.data_dir, isolated=args.check):
                if args.verify_generated_spawn:
                    y = int((root.parent/'Generation'/'spawn-height.txt').read_text(encoding='ascii'))
                    if not -60 <= y <= 317:
                        raise RuntimeError('Invalid persisted generation elevation')
                if args.check:
                    server = Console(command, root)
                    try:
                        startup = server.wait(lambda line: 'Done (' in line and 'For help' in line, 600)
                        if any('Failed to load function cinterforge:' in line or 'Failed to parse function cinterforge:' in line for line in startup):
                            raise RuntimeError('CinterForge Essentials function loading failed')
                        lines = server.batch(['list', 'datapack list enabled', 'scoreboard objectives list'])
                        if not any('file/' + PACK_NAME in line for line in lines):
                            raise RuntimeError('CinterForge Essentials data pack is not enabled')
                        if not any('cf_place' in line for line in lines):
                            raise RuntimeError('CinterForge Essentials load function did not initialize')
                        if args.verify_generated_spawn:
                            server.batch(['execute in minecraft:overworld run forceload add -32 -32 32 32'])
                            try:
                                server.loaded([(x,z) for z in range(-2,3) for x in range(-2,3)])
                                verify_default_spawn(server, y)
                            finally:
                                server.batch(['execute in minecraft:overworld run forceload remove -32 -32 32 32', 'save-all flush'], 300)
                            log('Default grass, wall and torches verified again after restart')
                    finally:
                        server.stop()
                    if args.verify_generated_spawn:
                        verify_saved_spawn(args, world, y)
                    log('Java hosting readiness and clean shutdown verified')
                else:
                    # Use the actual foreground console, including commands and
                    # live server output, rather than a second control service.
                    return host_foreground(command, root, world.name, managed_console=args.managed_console,
                                           testgrounds=fixture, data_dir=args.data_dir)
    except KeyboardInterrupt:
        log('Cancelled')
        return 130
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        log('FAIL: '+str(error))
        return 1
    return 0


if __name__=='__main__':
    def terminated(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminated)
    raise SystemExit(main())
