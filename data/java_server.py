"""CraftMaster's Java server runtime. The server is Mojang's verified version-pinned JAR.
No download, EULA auto-acceptance, alternate terrain engine or shell execution.
"""
from __future__ import annotations

import argparse
import hashlib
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
    values = {'server-port': port, 'server-ip': '127.0.0.1' if isolated else '',
              'online-mode': 'true', 'white-list': 'true' if isolated else 'false', 'enable-rcon': 'false', 'enable-query': 'false',
              'motd': 'CinterForge', 'level-type': 'minecraft:normal',
              'level-seed': args.seed if generating else '', 'generate-structures': 'true',
              'gamemode': 'survival', 'difficulty': 'normal', 'pause-when-empty-seconds': -1,
              'region-file-compression': 'deflate', 'spawn-protection': 0 if generating else 16}
    # --world selects the save directory; the server's level-name supplies
    # the new world's internal LevelName shown by Minecraft Singleplayer.
    # Never rename an existing save when hosting it.
    if generating:
        values['level-name'] = args.world.name
    # Java properties are line-based; no user-controlled newlines or backslashes.
    if any('\n' in str(v) or '\r' in str(v) or '\\' in str(v) for v in values.values()):
        raise ValueError('Invalid Java properties value')
    path.write_text(''.join(f'{k}={v}\n' for k, v in values.items()), encoding='utf-8')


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
    identity = hashlib.sha256(os.fsencode(os.path.normcase(str(world)))).hexdigest()
    base = server_root / identity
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
    if not any(re.search(r'\brespawn_radius\b.*:\s*0\s*$', line) for line in lines):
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


def host_foreground(command, root, name, *, managed_console=False):
    # Keep the real foreground stdin (including Terminal's PTY), and observe
    # stdout only to detect readiness and the actual configured listen port.
    stopped = threading.Event()
    announcer = None
    endpoint = None
    proc = subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE,
                            stdin=subprocess.PIPE if managed_console else None,
                            stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                            errors='replace', bufsize=1)
    if managed_console:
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
    try:
        for line in proc.stdout:
            print(line, end='', flush=True)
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
            if args.verify_generated_spawn:
                y = int((root.parent/'Generation'/'spawn-height.txt').read_text(encoding='ascii'))
                if not -60 <= y <= 317:
                    raise RuntimeError('Invalid persisted generation elevation')
            if args.check:
                server = Console(command, root)
                try:
                    server.wait(lambda line: 'Done (' in line and 'For help' in line, 600)
                    server.batch(['list'])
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
                return host_foreground(command, root, world.name, managed_console=args.managed_console)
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
