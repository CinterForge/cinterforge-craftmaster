"""CraftMaster's Java server runtime. The server is Mojang's verified version-pinned JAR.
No download, EULA auto-acceptance, alternate terrain engine or shell execution.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from contextlib import contextmanager, ExitStack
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

# The installed entrypoint is data/java_server.py. Its sibling lifecycle
# package and the parent package's data namespace must both be importable
# in a standalone process (not just in the management process or tests).
if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import minecraft_data
from world_artifacts import (is_filesystem_metadata, require_closed_java_save,
                             java_region_inventory)
try:
    from CinterForgeJava import hosting_directory, hosting_properties_defaults
except ModuleNotFoundError:
    from data.CinterForgeJava import hosting_directory, hosting_properties_defaults


def log(text):
    print('[CraftMaster Java] ' + text, flush=True)


def runtime(args):
    jar = (args.server_jar or (minecraft_data.java_root(None) /
           f'minecraft_server_{minecraft_data.JAVA_VERSION}.jar'))
    if args.command == 'generate' or args.check:
        if minecraft_data.digest(jar, 'sha1') != minecraft_data.SERVER_SHA1:
            raise RuntimeError(f'Java server JAR does not match the official {minecraft_data.JAVA_VERSION} pin')
        return minecraft_data.java_command(args.java), jar
    return minecraft_data.java_command(args.java, verify=False), jar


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


def addon_archive(data, name, subtree, *, revision=None, extra_members=None):
    root = data / name
    metadata = root / 'pack.mcmeta'
    assets = root / subtree
    if root.is_symlink() or metadata.is_symlink() or not metadata.is_file() or not assets.is_dir() or assets.is_symlink():
        raise RuntimeError('Missing staged CinterForge Java pack: ' + name)
    members = [metadata, *sorted(assets.rglob('*'))]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in members:
            relative = path.relative_to(root)
            if is_filesystem_metadata(relative):
                continue
            if path.is_symlink():
                raise RuntimeError('Linked Java pack member: ' + str(path))
            if path.is_file():
                info = zipfile.ZipInfo(relative.as_posix(), (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, path.read_bytes())
        for member, payload in sorted((extra_members or {}).items()):
            if member in archive.namelist():
                raise RuntimeError('Conflicting generated NPC pack member: '+member)
            info = zipfile.ZipInfo(member, (1980,1,1,0,0,0)); info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, payload)
        if revision is not None:
            if name != 'java_object_datapack' or not re.fullmatch(r'[a-f0-9]{64}',revision):
                raise ValueError('Invalid content revision marker')
            marker='data/cinterforge/function/content_revision.mcfunction'
            if marker in archive.namelist(): raise RuntimeError('Reserved content revision function')
            info=zipfile.ZipInfo(marker,(1980,1,1,0,0,0)); info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,'data modify storage cinterforge:craftu revision set value "'+revision+'"\n')
    return buffer.getvalue()


def install_addon_data(world, data, *, revision=None, project=None):
    extra = {}
    if project is not None:
        from lifecycle.npc_ui import java_event_members
        extra = java_event_members(project)
    payload = addon_archive(data, 'java_object_datapack', 'data', revision=revision, extra_members=extra)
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



def merge_story_resources(payload, world):
    from CinterForgeBedrockAccess import world_story_pack
    resolved = world_story_pack(world)
    if not resolved:
        return payload
    bundle, receipt = resolved
    with zipfile.ZipFile(bundle) as outer:
        story_bytes = outer.read('JavaResources.zip')
    with zipfile.ZipFile(io.BytesIO(payload)) as base, zipfile.ZipFile(io.BytesIO(story_bytes)) as story:
        members = {name:base.read(name) for name in base.namelist()}
        atlas = 'assets/minecraft/atlases/items.json'
        if len(story.namelist()) != len(set(story.namelist())):
            raise ValueError('Duplicate Story resource members')
        for name in story.namelist():
            if not minecraft_data.java_story_resource_member(name) or name == 'pack.mcmeta':
                continue
            raw = story.read(name)
            if name == atlas and name in members:
                merged = json.loads(members[name]); extra = json.loads(raw)
                for source in extra['sources']:
                    if source not in merged['sources']: merged['sources'].append(source)
                members[name] = (json.dumps(merged,indent=2)+'\n').encode()
            elif name in members and members[name] != raw:
                raise ValueError('Story resource conflicts with Essentials: '+name)
            else:
                members[name] = raw
    output = io.BytesIO()
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(members.items()):
            info = zipfile.ZipInfo(name,(1980,1,1,0,0,0)); info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info,raw)
    log('Merged Story resources: '+receipt['story'])
    return output.getvalue()


@contextmanager
def java_resource_pack(root, data, *, isolated=False, world=None):
    payload = addon_archive(data, 'java_object_resources', 'assets')
    if world is not None:
        try:
            payload = merge_story_resources(payload,world)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, zipfile.BadZipFile) as error:
            log('Story resources unavailable; serving Essentials anyway: '+str(error))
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
        if args.check:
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
    try:
        project = None
        if not generating and getattr(args, 'story_python', None):
            try:
                project = bound_construction_project(world, root, args.data_dir, getattr(args, 'projects_root', None))
            except (OSError, ValueError, KeyError) as error:
                log('NPC project unavailable; starting Java anyway: '+str(error))
        install_addon_data(world, getattr(args, "content_data", args.data_dir), project=project)
    except (OSError, ValueError, RuntimeError, KeyError, ImportError, zipfile.BadZipFile) as error:
        if generating or args.check:
            raise
        log('Datapack preparation failed; starting Java anyway: ' + str(error))
    command = [java, '-Xmx' + str(args.memory_mib) + 'M', '-jar', str(jar),
               '--universe', str(world.parent), '--world', world.name, 'nogui']
    return world, root, command


def dialog_logging(root):
    import xml.etree.ElementTree as ET
    config = ET.Element('Configuration',status='WARN')
    appenders = ET.SubElement(config,'Appenders')
    console = ET.SubElement(appenders,'Console',name='Console',target='SYSTEM_OUT')
    ET.SubElement(console,'PatternLayout',pattern='[%d{HH:mm:ss}] [%t/%level]: %msg%n')
    ET.SubElement(console,'ThresholdFilter',level='INFO',onMatch='ACCEPT',onMismatch='DENY')
    file = ET.SubElement(appenders,'RollingFile',name='File',fileName='logs/latest.log',filePattern='logs/%d{yyyy-MM-dd}-%i.log.gz')
    ET.SubElement(file,'PatternLayout',pattern='[%d{HH:mm:ss}] [%t/%level]: %msg%n')
    ET.SubElement(file,'ThresholdFilter',level='INFO',onMatch='ACCEPT',onMismatch='DENY')
    policies = ET.SubElement(file,'Policies')
    ET.SubElement(policies,'OnStartupTriggeringPolicy')
    ET.SubElement(policies,'SizeBasedTriggeringPolicy',size='10 MB')
    evidence = ET.SubElement(appenders,'Console',name='Dialog',target='SYSTEM_OUT')
    ET.SubElement(evidence,'PatternLayout',pattern='[CINTER_DIALOG] "%enc{%msg}{JSON}"%n')
    ET.SubElement(evidence,'RegexFilter',regex=r'(?s)Received custom click action cinterforge:(?:npc|dialog)/[a-f0-9]{32} with payload .*',onMatch='ACCEPT',onMismatch='DENY',useRawMsg='false')
    loggers = ET.SubElement(config,'Loggers')
    logger = ET.SubElement(loggers,'Logger',name='net.minecraft.server.MinecraftServer',level='debug',additivity='true')
    ET.SubElement(logger,'AppenderRef',ref='Dialog')
    logger = ET.SubElement(loggers,'Root',level='info')
    ET.SubElement(logger,'AppenderRef',ref='Console')
    ET.SubElement(logger,'AppenderRef',ref='File')
    path = Path(root)/'CinterForge-log4j2.xml'
    if path.is_symlink(): raise ValueError('Linked Java logging configuration')
    path.write_bytes(ET.tostring(config,encoding='utf-8',xml_declaration=True))
    return path.resolve().as_uri()


# Only the real console's storage query response is accepted, never player chat.
CONSTRUCTION_STORAGE = 'cinterforge:construction'
CONSTRUCTION_RESPONSE = re.compile(
    r'^\[\d{2}:\d{2}:\d{2}\] \[Server thread/INFO\]: (?:System chat: )?(?:Storage )?'
    + re.escape(CONSTRUCTION_STORAGE) + r' has the following contents: (.*)$')
CONSTRUCTION_ENTRY = re.compile(r'\[I;\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\s*\]')


def construction_requests(line):
    """Decode a vanilla data-get response containing the FIFO of integer arrays."""
    match = CONSTRUCTION_RESPONSE.fullmatch(line)
    if match is None:
        return None
    value = match.group(1).strip()
    if value == '[]':
        return []
    if not re.fullmatch(r'\[\s*' + CONSTRUCTION_ENTRY.pattern +
                        r'(?:\s*,\s*' + CONSTRUCTION_ENTRY.pattern + r')*\s*\]', value):
        raise RuntimeError('Invalid Java construction request storage')
    return [tuple(map(int, entry)) for entry in CONSTRUCTION_ENTRY.findall(value)]


# Only internal NPC command receipts are quieted. They are still delivered
# to the controller's response queue for inventory/transaction verification.
NPC_RECEIPT = re.compile(r'^\[\d{2}:\d{2}:\d{2}\] \[Server thread/INFO\]: (?:System chat: )?Storage cinterforge:npc_(?:done|check)_[a-f0-9]{32} has the following contents: .*')
NPC_OBSERVATION = re.compile(r'^\[\d{2}:\d{2}:\d{2}\] \[Server thread/INFO\]: (?:System chat: )?[A-Za-z0-9_]{1,16} has the following entity data: \[.*\]$')
JAVA_PRESENCE = re.compile(r'^\[\d{2}:\d{2}:\d{2}\] \[Server thread/INFO\]: (?:System chat: )?([A-Za-z0-9_]{1,16}) (joined|left) the game$')


def quiet_console_line(line, *, observing=False):
    match = CONSTRUCTION_RESPONSE.fullmatch(line)
    return bool((match and (match.group(1).strip() == '[]' or match.group(1).lstrip().startswith('{'))) or NPC_RECEIPT.fullmatch(line)
                or (observing and NPC_OBSERVATION.fullmatch(line)))


class Console:
    """Drive the real server's stdin, and require positive command barriers."""
    def __init__(self, command, root):
        self.proc = subprocess.Popen(command, cwd=root, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding='utf-8', errors='replace', bufsize=1)
        self.lines = queue.Queue()
        self.request_handler = None
        self.story_events = queue.Queue()
        self.story_event_enabled = False
        self.npc_observing = False
        self.online_players = set()
        self.request_pending = False
        self.request_polled_at = 0.0
        def read():
            try:
                for line in self.proc.stdout:
                    message = line.rstrip()
                    if message.startswith('[CINTER_DIALOG] '):
                        from lifecycle.npc_ui import java_dialog_event
                        try:
                            event = java_dialog_event(message)
                            if event is not None: self.story_events.put(event)
                        except (ValueError,TypeError,KeyError):
                            log('Rejected malformed native dialog response')
                        continue  # Never expose dialog bearer IDs or private text in logs.
                    # Track native presence events (not player chat). The host
                    # uses these to avoid frequent empty-world observations.
                    presence = JAVA_PRESENCE.fullmatch(message)
                    if presence:
                        if presence[2] == 'joined':
                            self.online_players.add(presence[1])
                        else:
                            self.online_players.discard(presence[1])
                        self.story_events.put({'type':'player_join' if presence[2]=='joined' else 'player_leave','player':presence[1]})
                    if not quiet_console_line(message, observing=self.npc_observing):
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

    def poll_construction(self):
        if (getattr(self, 'request_handler', None) is not None and not self.request_pending
                and time.monotonic() - self.request_polled_at >= .5):
            self.request_pending = True
            self.request_polled_at = time.monotonic()
            suffix='' if getattr(self,'story_event_enabled',False) else ' requests'
            self.send(f'data get storage {CONSTRUCTION_STORAGE}'+suffix)

    def consume_construction(self, line):
        if getattr(self, 'request_handler', None) is None or not self.request_pending:
            return False
        match=CONSTRUCTION_RESPONSE.fullmatch(line)
        if match is None:return False
        value=match[1].strip()
        if getattr(self,'story_event_enabled',False) and value.startswith('{'):
            from lifecycle.npc_ui import decode_event_storage
            try:
                mailbox=decode_event_storage(value)
                requests=mailbox.get('requests',[])
                events=mailbox.get('events',[])
                if not isinstance(requests,list) or any(not isinstance(row,list) or len(row)!=4 or any(type(i) is not int for i in row) for row in requests):
                    raise ValueError('Invalid native construction FIFO')
                if not isinstance(events,list) or len(events)>1024 or any(not isinstance(event,dict) for event in events):
                    raise ValueError('Invalid native Story event FIFO')
                self.request_pending=False
                if mailbox.get('event_overflow'):
                    log('Story event mailbox overflow: excess native events were dropped')
                    self.send(f'data remove storage {CONSTRUCTION_STORAGE} event_overflow')
                for event in events:
                    self.send(f'data remove storage {CONSTRUCTION_STORAGE} events[0]')
                    self.story_events.put(event)
            except (ValueError,TypeError,KeyError) as error:
                self.request_pending=False
                log('Invalid native Story mailbox: '+str(error))
                return True
        else:
            requests = construction_requests(line)
            if requests is None:return False
        self.request_pending = False
        # The functions only append. Removing exactly the entries in this snapshot
        # preserves requests submitted after the query, even during a live build.
        for _ in requests:
            self.send(f'data remove storage {CONSTRUCTION_STORAGE} requests[0]')
        for action, x, y, z in requests:
            if action == 3:
                self.request_handler('cinter:cancel')
            elif action in (1, 2, 4):
                command = {1: 'cinter:construct_craftu', 2: 'cinter:construct_testgrounds',
                           4: 'cinter:construct'}[action]
                self.request_handler(f'{command} {x} {y} {z}')
            else:
                log('Rejected unknown Java construction request')
        return True

    def wait(self, predicate, timeout, *, reject_errors=True):
        end = time.monotonic() + timeout
        result = []
        heartbeat = time.monotonic() + 15
        while time.monotonic() < end:
            self.poll_construction()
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
            if self.consume_construction(line):
                continue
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
    if not any(re.search(r'\brespawn_radius\b(?:\s+is currently set to:?\s+|\s*:\s*)0\s*$', line) for line in lines):
        raise RuntimeError('Spawn radius is not verified as zero')
    columns = list(default_spawn_columns())
    for offset in range(0, len(columns), 32):
        token = 'CINTER_SPAWN_' + uuid.uuid4().hex
        checks = ' '.join(
            f'if block {x} {y-1} {z} minecraft:{"dirt" if lower == "cobblestone" else "grass_block"} '
            f'if block {x} {y} {z} minecraft:{lower} if block {x} {y+1} {z} minecraft:{upper} '
            f'if block {x} {y+2} {z} minecraft:air if block {x} {y+10} {z} minecraft:air'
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


def lan_listener(startup, properties):
    """Use the ready server's actual listener, not a required log wording."""
    for line in startup:
        match = re.search(r'Starting Minecraft server on (.+):(\d+)\s*$', line)
        if match and 1 <= int(match[2]) <= 65535:
            return match[1], int(match[2])
    # Reuse the Java property reader; escaped IPv6 binds and comments must
    # retain their native meaning. Never change the server's configured bind.
    from lifecycle.admin_properties import _read_java, _java_lines
    values = {key:value for key,value,_ in _java_lines(_read_java(properties)) if key is not None}
    port = int(values.get('server-port', '25565'))
    if not 1 <= port <= 65535:
        raise ValueError('Invalid configured Java LAN port')
    return values.get('server-ip', '').strip() or '*', port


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
            packet = lan_payload(name, port)
            if stopped.is_set():
                return
            sock.send(packet)
            log(f'Java LAN announcement active: {local}:{port} (UDP {LAN_GROUP[0]}:{LAN_GROUP[1]})')
            while not stopped.wait(1.5):
                sock.send(packet)
                if stopped.is_set():
                    break
    except OSError as error:
        # Discovery failure must not shut down a working server.
        log(f'LAN announcement unavailable: {error}; use Direct Connection on TCP port {port}')


def reset_testgrounds_commands(y, data_dir):
    if not -60 <= y <= 309:
        raise ValueError("Fixture feet Y must be between -60 and 309")
    # The exact original radius-32 disk, including the ground/support layer.
    # Clear before rebuilding; do not touch terrain outside the disk or below
    # its original four-block support. Each row is within the fill limit.
    columns = list(default_spawn_columns())
    spans = [(z, min(x for x,zz,_,_ in columns if zz == z),
                 max(x for x,zz,_,_ in columns if zz == z)) for z in range(-32,33)]
    clear = [f'fill {lo} {y-4} {z} {hi} {y+10} {z} minecraft:air' for z,lo,hi in spans]
    # Remove entities in the same bounded rows, including old displays, mobs,
    # loose items and any drops from clearing containers. Never kill players.
    clear += [f'kill @e[type=!minecraft:player,x={lo},y={y-4},z={z},dx={hi-lo},dy=14,dz=0]' for z,lo,hi in spans]
    template = (data_dir / 'JavaGenerate.mcfunction').read_text(encoding='utf-8').splitlines()
    rebuild = expand_spawn_commands([line.strip() for line in template if line.strip() and
                                     not line.lstrip().startswith('#') and
                                     not line.startswith(('defaultgamemode ', 'setworldspawn ', 'gamerule '))], y)
    rebuild = [re.sub(r'(?<= )319(?= -?\d+ minecraft:air$)', str(y+10), line) for line in rebuild]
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


def reject_fixture_campus_overlap(world, origin):
    """Use the existing persisted construction plan, including older campus plans.

    The surface-clearing pass records the actual campus footprint even if the
    previous build was cancelled. Never guess an origin from the world name.
    """
    plan = world/'CinterForge'/'CraftU.mcfunction'
    if plan.is_symlink() or plan.parent.is_symlink():
        raise RuntimeError('Linked CraftU plan; refusing fixture construction')
    if not plan.exists():
        return
    bounds = []
    clearing = False
    with plan.open(encoding='utf-8') as source:
        for line in source:
            if line.startswith('# window '):
                clearing = line.split()[2:4] == ['4', '0']
            elif clearing:
                match = re.fullmatch(r'fill (-?\d+) -?\d+ (-?\d+) (-?\d+) -?\d+ (-?\d+) minecraft:air', line.strip())
                if match:
                    bounds.append(tuple(map(int, match.groups())))
    if not bounds:
        raise RuntimeError('Cannot verify existing CraftU footprint; refusing fixture construction')
    x0,z0,x1,z1 = (min(b[0] for b in bounds), min(b[1] for b in bounds),
                   max(b[2] for b in bounds), max(b[3] for b in bounds))
    if (x1-x0+1,z1-z0+1) != (424,424):
        raise RuntimeError('Unexpected existing CraftU footprint; refusing fixture construction')
    x,_,z = origin
    # The fixture disk is contained in this rectangle. Protect the campus at
    # every elevation, including its foundations, not just the obelisk.
    if x-32 <= x1 and x+32 >= x0 and z-32 <= z1 and z+32 >= z0:
        raise RuntimeError('TestGrounds overlaps CraftU; choose coordinates outside the campus')


def prepare_testgrounds(server, world, data_dir, origin, cancelled):
    x,y,z = origin
    reject_fixture_campus_overlap(world, origin)
    clear,rebuild = reset_testgrounds_commands(y,data_dir)
    if abs(x)+32 >= 29999984 or abs(z)+32 >= 29999984:
        raise ValueError('Fixture exceeds world border')
    # Every absolute X/Z coordinate in the original authored disk is offset.
    def translated(command):
        fields=command.split()
        if fields[0] in ('fill','setblock'):
            for i in ([1,4] if fields[0]=='fill' else [1]):
                fields[i]=str(x+int(fields[i])); fields[i+2]=str(z+int(fields[i+2]))
            return ' '.join(fields)
        return re.sub(r'(?<=\b)x=(-?\d+)',lambda m:'x='+str(x+int(m[1])),re.sub(r'(?<=\b)z=(-?\d+)',lambda m:'z='+str(z+int(m[1])),command))
    chunks=[(cx,cz) for cz in range((z-32)//16,(z+32)//16+1) for cx in range((x-32)//16,(x+32)//16+1)]
    acquired=[]
    try:
        for cx,cz in chunks:
            if cancelled.is_set(): raise RuntimeError('Fixture construction cancelled')
            token='CINTER_TICKET_'+uuid.uuid4().hex
            lines=server.batch([f'execute in minecraft:overworld store success score #cf_ticket cf_place run forceload query {cx*16} {cz*16}',f'execute if score #cf_ticket cf_place matches 1 run say {token}'])
            if not any(server.said(line,token) for line in lines):
                server.batch([f'execute in minecraft:overworld run forceload add {cx*16} {cz*16}']); acquired.append((cx,cz))
        server.loaded(chunks)
        log(f'Explicit fixture construction at {origin}; clears the selected disk only')
        for commands in (clear,rebuild):
            for offset in range(0,len(commands),32):
                if cancelled.is_set(): raise RuntimeError('Fixture construction cancelled')
                server.batch(['execute in minecraft:overworld run '+translated(cmd) for cmd in commands[offset:offset+32]],180)
        lines=server.batch(['data modify storage cinterforge:testgrounds armed set value 1b',
                            f'execute in minecraft:overworld positioned {x} {y} {z} run function cinterforge:testgrounds/prepare'],180)
        verify_testgrounds_fixtures(lines,server.said)
    finally:
        if server.proc.poll() is None:
            if acquired: server.batch([f'execute in minecraft:overworld run forceload remove {cx*16} {cz*16}' for cx,cz in acquired])
            server.batch(['data remove storage cinterforge:testgrounds armed', 'save-all flush'],300)


def craftu_batch(server, commands, timeout=180):
    """A command barrier visible in the console, not spammed to player chat."""
    token='CINTER_CRAFTU_'+uuid.uuid4().hex
    for command in commands:
        server.send(command)
    server.send(f'data modify storage cinterforge:craftu barrier set value "{token}"')
    server.send('data get storage cinterforge:craftu barrier')
    return server.wait(lambda line: token in line and 'has the following' in line, timeout)



def command_feedback(server):
    """Read the actual Java 26.x gamerule from the console, not player chat."""
    lines = craftu_batch(server, ['gamerule send_command_feedback'], timeout=20)
    for line in reversed(lines):
        match = re.fullmatch(r'(?:\[\d{2}:\d{2}:\d{2}\] \[Server thread/INFO\]: )?'
                             r'(?:System chat: )?(?:Game rule )?send_command_feedback'
                             r'(?:\s+is currently set to:?\s+|\s*:\s*)(true|false)\s*', line)
        if match:
            return match[1]
    raise RuntimeError('Could not read Java send_command_feedback')


@contextmanager
def construction_feedback(server):
    """Silence operator chat feedback only for the duration of a construction job."""
    try:
        original = command_feedback(server)
    except (RuntimeError, OSError) as error:
        # Java's default is true. Only use it if the live query is unavailable.
        original = 'true'
        log('WARNING: '+str(error)+'; will restore default send_command_feedback=true')
    if original == 'false':
        yield
        return
    body_failed = False
    try:
        craftu_batch(server, ['gamerule send_command_feedback false'], timeout=20)
        yield
    except BaseException:
        body_failed = True
        raise
    finally:
        # The write may have succeeded even when its barrier failed. Always
        # attempt restoration while the server is alive, including cancellation.
        if server.proc.poll() is None:
            try:
                craftu_batch(server, ['gamerule send_command_feedback '+original], timeout=20)
                if command_feedback(server) != original:
                    raise RuntimeError('Could not verify restored send_command_feedback')
                craftu_batch(server, ['save-all flush'], timeout=300)
            except Exception as error:
                log('WARNING: could not restore construction command feedback: '+str(error))
                if not body_failed:
                    raise
        else:
            log('WARNING: Java exited before command feedback could be restored')


def craftu_fill_limit(server):
    lines=craftu_batch(server,['gamerule max_block_modifications'])
    for line in reversed(lines):
        match=re.search(r'\bmax_block_modifications\b(?:\s+is currently set to:?\s+|\s*:\s*)(\d+)\s*$',line)
        if match: return int(match[1])
    raise RuntimeError('Could not read Java max_block_modifications; no construction started')


def craftu_groups(commands):
    group=[]; volume=0
    for command in commands:
        parts=command.split()
        work=32768 if ' run function cinter:campus/' in command else 1
        if parts[0]=='fill':
            coords=list(map(int,parts[1:7]))
            work=(abs(coords[3]-coords[0])+1)*(abs(coords[4]-coords[1])+1)*(abs(coords[5]-coords[2])+1)
        if group and (len(group)>=64 or volume+work>32768):
            yield group; group=[]; volume=0
        group.append(command); volume+=work
        if work>=32768:
            yield group; group=[]; volume=0
    if group: yield group


MOSAICARY_PACK = 'MosaicaryStructures.zip'


def mosaicary_cache(root, data_dir=None, *, verify=True):
    try:
        from craftu_construct import mosaicary_roots, load_structure_index, verify_structure_pack
    except ModuleNotFoundError:
        from data.craftu_construct import mosaicary_roots, load_structure_index, verify_structure_pack
    staged = Path(data_dir)/'craftu_construction'/'Mosaicary' if data_dir is not None else None
    candidates = (staged,) if staged is not None and staged.parent.exists() else mosaicary_roots(root)
    for models in candidates:
        directory=models/'Structures'
        if (models/'Models').is_dir() or (directory/'Index.json').is_file() or (not verify and (models/MOSAICARY_PACK).is_file()):
            index=load_structure_index(directory) if verify else {}
            pack=directory.parent/MOSAICARY_PACK
            if verify and (not pack.is_file() or minecraft_data.digest(pack,'sha256')!=index['pack_sha256']):
                raise RuntimeError('Mosaicary datapack missing or changed; rerun CraftMaster Setup')
            if verify: verify_structure_pack(pack,index)
            return pack,index
    raise RuntimeError('No Mosaicary structure cache; staged data='+str(data_dir)+'; run CraftMaster Setup with Builds/Assets/Mosaicary/Models or deploy the complete CraftU payload')


def install_mosaicary_pack(world, root, data_dir=None, *, verify=True):
    """Install a Setup-produced pack before starting Java, without building terrain."""
    try:
        pack,index=mosaicary_cache(root,data_dir,verify=verify)
    except (RuntimeError,ValueError,OSError) as e:
        log('Optional Mosaicary pack not installed: '+str(e)); return
    directory=world/'datapacks'; target=directory/MOSAICARY_PACK
    if directory.is_symlink() or target.is_symlink():
        raise RuntimeError('Linked Mosaicary datapack installation path')
    directory.mkdir(exist_ok=True)
    if target.exists():
        if (minecraft_data.digest(target,'sha256')==index['pack_sha256'] if verify
                else target.read_bytes()==pack.read_bytes()):
            log('Verified existing Mosaicary structure pack: '+str(target)+' (source: '+str(pack)+')'); return
        try:
            with zipfile.ZipFile(target) as z:
                if json.loads(z.read('pack.mcmeta'))['pack']['description']!='CinterForge Mosaicary structures':
                    raise ValueError('Unrelated pack')
        except (OSError,ValueError,KeyError,zipfile.BadZipFile) as e:
            raise RuntimeError('Refusing to overwrite unrelated datapack: '+str(target)) from e
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
        pending=Path(f.name); f.write(pack.read_bytes())
    try: os.replace(pending,target)
    finally: pending.unlink(missing_ok=True)
    log('Installed prepared Mosaicary structure pack: '+str(target)+' (source: '+str(pack)+')')


def craftu_construction_inputs(root, data_dir=None):
    staged = Path(data_dir)/'craftu_construction' if data_dir is not None else None
    if staged is not None and staged.exists():
        return staged/'Project', staged/'Mosaicary'
    try:
        from craftu_construct import inputs
    except ModuleNotFoundError:
        from data.craftu_construct import inputs
    return inputs(root)


def selected_content(root, fallback):
    builds=(os.environ.get('CINTER_TERMINAL_STATE_ROOT') if os.environ.get('CINTER_TERMINAL_RUNTIME_MODE')=='installed' else None) or os.environ.get('CINTER_BUILDS_ROOT')
    if not builds:
        builds=next((p for p in Path(root).resolve().parents if p.name=='Builds'),None)
    if builds is None: return fallback
    try:
        return minecraft_data.active_content(Path(builds).resolve(), fallback)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        log('Cannot resolve selected content; starting with bundled data: ' + str(error))
        return fallback


def reload_content(server, root, world, data, startup_data, *, project=None):
    """Switch only managed datapacks at a console boundary; verify Java reload.

    Resource pack delivery is fixed for a Java hosting session. Refuse to apply
    changed visuals until a normal server restart rather than use stale models.
    """
    if addon_archive(data,'java_object_resources','assets') != addon_archive(startup_data,'java_object_resources','assets'):
        raise RuntimeError('Content resource pack changed; restart Java once before applying this revision')
    revision=data.parent.name
    if not re.fullmatch(r'[a-f0-9]{64}',revision):
        return  # bundled fallback, normal startup already installed its packs
    packs=world/'datapacks'
    targets=(packs/PACK_NAME,packs/MOSAICARY_PACK)
    if packs.is_symlink() or any(p.is_symlink() for p in targets): raise RuntimeError('Linked content datapack path')
    previous={p:p.read_bytes() if p.is_file() else None for p in targets}
    try:
        install_addon_data(world,data,revision=revision,project=project)
        install_mosaicary_pack(world,root,data)
        pack,index=mosaicary_cache(root,data)
        if not targets[1].is_file() or minecraft_data.digest(targets[1])!=index['pack_sha256']:
            raise RuntimeError('Published Mosaicary pack was not installed')
        unchanged=all(p.is_file() and p.read_bytes()==previous[p] for p in targets)
        if unchanged:
            lines=craftu_batch(server,['data remove storage cinterforge:craftu revision',
                'function cinterforge:content_revision','data get storage cinterforge:craftu revision'])
            if any(revision in line and 'has the following' in line for line in lines):
                enabled=craftu_batch(server,['datapack list enabled'])
                if all('file/'+p.name in ' '.join(enabled) for p in targets): return
        # Minecraft reload is asynchronous. A normal console barrier alone is
        # insufficient: require execution of the new revision-specific function.
        server.send('reload')
        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            lines=craftu_batch(server,['data remove storage cinterforge:craftu revision',
                'function cinterforge:content_revision','data get storage cinterforge:craftu revision'],timeout=30)
            if any(any(f'Failed to {action} function {namespace}:' in line for action in ('load','parse') for namespace in ('cinter','cinterforge','mosaicary')) or 'Reload failed' in line for line in lines):
                raise RuntimeError('Java reported an invalid published function or failed reload')
            if any(revision in line and 'has the following' in line for line in lines):
                enabled=craftu_batch(server,['datapack list enabled'])
                if not all('file/'+p.name in ' '.join(enabled) for p in targets):
                    raise RuntimeError('Content datapacks not enabled')
                log('Live CraftU content verified: '+revision)
                return
            time.sleep(.5)
        raise RuntimeError('Java did not acknowledge the new content revision')
    except BaseException:
        for path,payload in previous.items():
            if payload is None: path.unlink(missing_ok=True)
            else:
                with tempfile.NamedTemporaryFile(dir=packs,delete=False) as tmp:
                    pending=Path(tmp.name); tmp.write(payload)
                try: os.replace(pending,path)
                finally: pending.unlink(missing_ok=True)
        server.send('reload')
        log('Restored previous datapack files; inspect Java reload log before retrying')
        raise


def craftu_command_warnings(result, checks, ordered_v2, log):
    """Return failed command count; only v2 permits individual command failures."""
    if not checks: return 0
    snapshots=[line for line in result if 'has the following' in line and re.search(r't\d+:\s*-?\d+b?',line)]
    successes={int(i):int(v) for i,v in re.findall(r't(\d+):\s*(-?\d+)b?',snapshots[-1])} if snapshots else {}
    failed=[command for i,command in checks.items() if successes.get(i)!=1]
    if failed:
        if not ordered_v2: raise RuntimeError('CraftU template, faculty trade count or project script verification failed: '+failed[0])
        for command in failed: log('WARNING: Java command not successful (may already match): '+command[:300])
    return len(failed)


def construct_craftu(server, root, world, origin, cancelled, data_dir=None, *, project=None, before_build=None):
    try:
        from craftu_construct import create, LIMIT
    except ModuleNotFoundError:
        from data.craftu_construct import create, LIMIT
    if len(origin)!=3 or any(type(v) is not int for v in origin) or not -64<=origin[1]<=319 or max(abs(origin[0]),abs(origin[2]))>29_999_000:
        raise ValueError('Construction origin outside the Java world')
    compact = project is not None and (project/'Data/item-artwork.json').is_file()
    label=world.name if compact else 'CraftU'
    if compact:
        models=None; structures=None; authoring=False
        plan=world/'CinterForge'/'Construct.mcfunction'
        # Built-in pack is the shared physical implementation. The save-owned
        # Story pack supplies custom items, independently of the University.
        try:
            from CinterForgeBedrockAccess import world_story_pack
        except ModuleNotFoundError:
            from data.CinterForgeBedrockAccess import world_story_pack
        if not world_story_pack(world):
            raise RuntimeError('Attach the selected Story resources to the stopped world before starting Java')
        lines=craftu_batch(server,['datapack list enabled'])
        if not any('file/'+PACK_NAME in line for line in lines):
            raise RuntimeError('CinterForge Essentials datapack is not enabled')
    else:
        legacy_project, models = craftu_construction_inputs(root,data_dir)
        if project is not None:
            world_id=json.loads((project/'Data/world.json').read_text(encoding='utf-8'))['story_id']
            legacy_id=json.loads((legacy_project/'Data/world.json').read_text(encoding='utf-8'))['story_id']
            if world_id != legacy_id:
                raise RuntimeError('Bound Story has no prepared construction closure: '+world_id)
        project=legacy_project
        pack,index=mosaicary_cache(root,data_dir)
        installed=world/'datapacks'/MOSAICARY_PACK
        if not installed.is_file() or minecraft_data.digest(installed,'sha256')!=index['pack_sha256']:
            raise RuntimeError('Current Setup structure pack is not installed; restart Java')
        lines=craftu_batch(server,['datapack list enabled'])
        if not any('file/'+MOSAICARY_PACK in line for line in lines):
            raise RuntimeError('Mosaicary structure datapack is not enabled')
        plan=world/'CinterForge'/'CraftU.mcfunction'
        authoring=data_dir is None or not (Path(data_dir)/'craftu_construction').is_dir()
        structures=pack.parent/'Structures'
    if plan.parent.is_symlink() or plan.is_symlink(): raise RuntimeError('Linked construction plan path')
    plan.parent.mkdir(exist_ok=True)
    from data.world_authoring import design_binding
    previous_origin = design_binding(world, project.name) if compact else None
    total=create(project, models, origin, plan, log, structures=structures, data=data_dir, authoring=authoring, previous_origin=previous_origin)
    if before_build is not None: before_build()
    with plan.open(encoding="utf-8") as stream: ordered_v2=stream.readline().strip()=="# semantics ordered-v2"
    phases={0:'Clear existing campus entities',1:'Foundation',4:'Ground and moat walls',5:'Fill moat',6:'Buildings',7:'Outdoor lanterns and departmental furnishings',8:'Workstations',9:'Faculty and merchandise',10:'Clear hostile mobs and dropped items',11:'Campus and building signs'}
    ox,gy,oz=origin
    audience=f'@a[x={ox-260},y=-64,z={oz-260},dx=520,dy=383,dz=520]'
    def experience(message, sound=None):
        commands=[f'execute in minecraft:overworld run title {audience} actionbar '+json.dumps({'text':message,'color':'gold'})]
        if sound:
            commands.append(f'execute in minecraft:overworld as {audience} at @s run playsound minecraft:block.{sound} block @s ~ ~ ~ 0.45 0.85')
        return commands
    def check():
        if cancelled.is_set(): raise RuntimeError('CraftU construction cancelled; partial campus remains in the selected world')
    ticket_snapshots={}
    def load_window(bounds):
        if bounds in ticket_snapshots: return ticket_snapshots[bounds]
        x,z,x1,z1=bounds
        chunks=[(xx,zz) for zz in range(z,z1+1,16) for xx in range(x,x1+1,16)]
        # Snapshot individual existing tickets before adding any, then release
        # only tickets we own. Never clear unrelated force-loaded chunks.
        requests=['data modify storage cinterforge:craftu tickets set value {}']
        requests += [f'execute in minecraft:overworld store success storage cinterforge:craftu tickets.t{i} byte 1 run forceload query {xx} {zz}' for i,(xx,zz) in enumerate(chunks)]
        requests+=['data get storage cinterforge:craftu tickets']
        lines=craftu_batch(server,requests)
        snapshots=[line for line in lines if 'has the following' in line and re.search(r't0:\s*[01]b',line)]
        if not snapshots: raise RuntimeError('Could not verify existing Java chunk tickets')
        snapshot={int(i):int(v) for i,v in re.findall(r't(\d+):\s*([01])b',snapshots[-1])}
        if len(snapshot)!=len(chunks): raise RuntimeError('Incomplete Java chunk ticket snapshot')
        owned=[chunk for i,chunk in enumerate(chunks) if not snapshot[i]]
        ticket_snapshots[bounds]=(chunks,owned)
        return chunks,owned
    def window(bounds, commands, phase):
        nonlocal done,last_sound,failed_commands
        check()
        chunks,owned=load_window(bounds)
        x,z,x1,z1=bounds
        try:
            if owned:
                craftu_batch(server,[f'execute in minecraft:overworld run forceload add {x} {z} {x1} {z1}'])
            deadline=time.monotonic()+600
            while True:
                check()
                token='CINTER_LOADED_'+uuid.uuid4().hex
                checks=' '.join(f'if loaded {xx} 64 {zz}' for xx,zz in chunks)
                lines=craftu_batch(server,[f'execute in minecraft:overworld {checks} run data modify storage cinterforge:craftu loaded set value "{token}"','data get storage cinterforge:craftu loaded'])
                if any(token in line and 'has the following' in line for line in lines): break
                if time.monotonic()>deadline: raise RuntimeError('CraftU chunk window did not load')
                time.sleep(.25)
            # Bound the work queued at once, not just the command count.
            # Large fills get their own barrier; small strips/templates can batch.
            for group in craftu_groups(commands):
                check()
                # Native template commands have explicit success evidence.
                # v2 reports individual failures and keeps the authored sequence running.
                hooks={i for i,c in enumerate(group) if phase>=100 and ' run function cinter:campus/' in c}
                checks={i:c for i,c in enumerate(group) if i in hooks or c.startswith('place template ') or (ordered_v2 and c.startswith(("setblock ","fill ","summon "))) or (compact and (c.startswith("scoreboard ") or (c.startswith("execute positioned ") and (" run scoreboard " in c or " run tag " in c)))) or (' if data entity ' in c and ' Offers.Recipes[' in c and ' unless data entity ' in c)}
                batch=['data modify storage cinterforge:craftu placed set value {}'] if checks else []
                batch += [('execute in minecraft:overworld store '+('result' if i in hooks else 'success')+' storage cinterforge:craftu placed.t'+str(i)+(' int 1 run ' if i in hooks else ' byte 1 run ') if i in checks else 'execute in minecraft:overworld run ')+c for i,c in enumerate(group)]
                if checks: batch.append('data get storage cinterforge:craftu placed')
                now=time.monotonic()
                if now-last_sound>=1.25:
                    sound='water.ambient' if phase==5 else 'piston.extend' if phase in (1,4) else 'stone.place' if phase in (6,7) else 'wood.place'
                    batch+=experience(f'{label}: {phases.get(phase,"Project construction step")} — {done:,}/{total:,}',sound)
                    last_sound=now
                result=craftu_batch(server,batch)
                failed_commands+=craftu_command_warnings(result,checks,ordered_v2,log)
                done+=len(group)
        finally:
            if owned and server.proc.poll() is None:
                removal=([f'forceload remove {x} {z} {x1} {z1}'] if len(owned)==len(chunks) else [f'forceload remove {xx} {zz}' for xx,zz in owned])
                craftu_batch(server,['execute in minecraft:overworld run '+c for c in removal])
    done=0; failed_commands=0; last_sound=0; previous=None; bounds=None; commands=[]; phase=None
    log(f'{label} construction started at {origin}; {total:,} commands')
    original_limit = None
    try:
        # Only change the actual Java 26.x rule after reading its current value.
        original_limit = craftu_fill_limit(server)
        if original_limit < LIMIT:
            craftu_batch(server,[f'gamerule max_block_modifications {LIMIT}'])
            if craftu_fill_limit(server) != LIMIT:
                raise RuntimeError('Could not verify the temporary CraftU fill limit')
        # Initialize before the first conditional data get.
        craftu_batch(server,['data modify storage cinterforge:craftu loaded set value "pending"'])
        with plan.open(encoding='utf-8') as source:
            for line in source:
                if line.startswith('# stage '):
                    _,_,number,stage_label=line.strip().split(' ',3)
                    phases[int(number)]=stage_label
                elif line.startswith('# window '):
                    if bounds is not None: window(bounds,commands,phase)
                    phase,order,x,z,x1,z1=map(int,line.split()[2:])
                    bounds=(x,z,x1,z1); commands=[]
                    if phase!=previous:
                        log(f'{label}: {phases.get(phase,"Project construction step")} ({done:,}/{total:,})')
                        craftu_batch(server,experience(label+': '+phases.get(phase,'Project construction step')))
                        previous=phase
                elif line.strip() and not line.startswith('#'):
                    commands.append(line.strip())
            if bounds is not None: window(bounds,commands,phase)
        if compact:
            spawn_commands = story_spawn_commands(project, origin)
            if spawn_commands:
                craftu_batch(server, spawn_commands)
        craftu_batch(server,['save-all flush']+experience(label+' construction commands complete','anvil.use'),300)
        try:
            from world_authoring import bind_design
        except ModuleNotFoundError:
            from data.world_authoring import bind_design
        authored_world = json.loads((project / 'Data/world.json').read_text(encoding='utf-8'))
        bind_design(world, authored_world['story_id'], list(origin), project=project)
        publish_construction_binding(server, world)
        log(f'{label} command stream completed: {done:,}/{total:,} attempted; {failed_commands:,} command warnings; native gameplay and merchandise acceptance still required')
    except BaseException:
        if server.proc.poll() is None:
            try: craftu_batch(server,['save-all flush'],300)
            except Exception as error: log('Could not flush partial construction: '+str(error))
        raise
    finally:
        if original_limit is not None and original_limit < LIMIT and server.proc.poll() is None:
            craftu_batch(server,[f'gamerule max_block_modifications {original_limit}'])
            if craftu_fill_limit(server) != original_limit:
                raise RuntimeError('Could not restore the original Java fill limit')
            craftu_batch(server,['save-all flush'],300)


def apply_atlas_edit(server, text):
    """Run an authenticated controller request against the live Java world.

    The HTTP service waits for this receipt, not merely a flushed stdin pipe.
    Java's execute-store success result verifies the guarded mutation.
    """
    import base64
    try:
        from world_authoring import live_edit_command
    except ModuleNotFoundError:
        from data.world_authoring import live_edit_command
    fields = text.split()
    if len(fields) != 3 or not re.fullmatch(r'[a-f0-9]{32}', fields[1]):
        log('Invalid Atlas edit request')
        return
    request = fields[1]
    receipt = 'CINTER_ATLAS_EDIT ' + request + ' '
    try:
        if len(fields[2]) > 350000:
            raise ValueError('Atlas request too large')
        edit = json.loads(base64.urlsafe_b64decode(fields[2]))
        command = live_edit_command(edit)
        path = 'result_' + request
        storage = 'cinterforge:atlas'
        commands = [f'data modify storage {storage} {path} set value 0b',
                    f'execute store success storage {storage} {path} byte 1 run {command}',
                    f'data get storage {storage} {path}']
        lines = craftu_batch(server, commands, timeout=20)
        success = any(re.search(r'has the following.*:\s*1b\s*$', line) for line in lines)
        craftu_batch(server, [f'data remove storage {storage} {path}', 'save-all flush'], timeout=20)
        if not success:
            raise RuntimeError('Target is unloaded, changed, unsupported, or already has this value. No change was confirmed.')
        log(receipt + 'OK')
    except Exception as error:
        log(receipt + 'ERROR ' + str(error).replace('\n', ' ')[:1000])


# Public host commands are not vanilla Brigadier commands: they are consumed
# by the managed server controller before forwarding ordinary Minecraft input.
PUBLIC_CONSOLE_COMMANDS = {
    'cinter:help': 'List the public Java Essentials commands',
    'cinter:give item [variant]': 'Give an item to the nearest player',
    'cinter:construct x y z': 'Construct the bound Story',
    'cinter:construct_craftu x y z': 'Construct the bound Story (legacy University command if unbound)',
    'cinter:construct_testgrounds x y z': 'Construct the fixture area',
    'cinter:cancel': 'Cancel active construction',
}



def scan_live_world(server, world, request, scan):
    """Keep the Java save stable only while a native read pass owns it.

    The Java controller owns restoration, including on cancellation. No source
    files are copied and no native scanner is suspended with saving disabled.
    """
    marker = 'CINTER_JAVA_SCAN ' + request + ' '
    error = None
    def confirmed(command, *messages):
        server.send(command)
        server.wait(lambda line: any(re.fullmatch(
            r'\[\d{2}:\d{2}:\d{2}\] \[Server thread/INFO\]: (?:System chat: )?' + re.escape(message), line)
            for message in messages), 300)
    try:
        confirmed('save-all flush', 'Saved the game')
        confirmed('save-off', 'Automatic saving is now disabled', 'Saving is already turned off')
        # Flush again after disabling saves to close the gap between commands.
        confirmed('save-all flush', 'Saved the game')
        scan()
    except BaseException as exc:
        error = str(exc) or type(exc).__name__
        if not isinstance(exc, Exception):
            raise
    finally:
        try:
            confirmed('save-on', 'Automatic saving is now enabled', 'Saving is already turned on')
            confirmed('save-all flush', 'Saved the game')
        except Exception as exc:
            error = (error + '; ' if error else '') + 'WARNING: autosave restoration/final flush not confirmed: ' + str(exc)
        log(marker + ('ERROR ' + error if error else 'OK'))


def native_world_scan(binary, data, world, map_only, cancelled):
    """Read the original save, retaining only existing derived map/Bedrock data."""
    if cancelled():
        raise RuntimeError('Scan yielded to server load or cancellation')
    before = java_region_inventory(world)
    level = (world/'level.dat').stat()
    command = [str(binary), 'convert', '--world', str(world), '--data-dir', str(data),
               '--dimensions', 'all', '--no-open']
    if map_only:
        command.append('--map-only')
    process = subprocess.Popen(command)
    try:
        if hasattr(os, 'setpriority'):
            try:
                policy=json.loads((data/'BedrockUpdate.json').read_text('utf-8'))
                os.setpriority(os.PRIO_PROCESS, process.pid, int(policy['converter_nice']))
            except OSError: pass
        while process.poll() is None:
            if cancelled():
                raise RuntimeError('Scan yielded to server load or cancellation')
            time.sleep(.2)
        if process.returncode:
            raise RuntimeError('Native scan failed: exit ' + str(process.returncode))
        if before != java_region_inventory(world):
            raise RuntimeError('Java regions changed during scan; retry')
        # The controller writes the actual source generation before save-on,
        # not the newer generation that may exist after the final flush.
        output = world/'CinterForge'
        receipt = output/('JavaMapSourceFiles.json' if map_only else 'JavaSourceFiles.json')
        if not map_only:
            before['level.dat'] = {'size':level.st_size, 'mtime_ns':level.st_mtime_ns}
        record = {'schema':'cinterforge.craftmaster.java-source-files.v1',
                  'source':str(world.resolve()), 'files':before}
        if not map_only:
            # The native export filename is authoritative (world names may be sanitized).
            export = subprocess.check_output([str(binary), 'export-name', '--world-folder', world.name], text=True, timeout=20).strip()
            record['archive'] = export + '.mcworld'
        pending = receipt.with_name(receipt.name + '.part')
        pending.write_text(json.dumps(record,sort_keys=True), encoding='utf-8')
        os.replace(pending, receipt)
        if not map_only:
            map_receipt = output/'JavaMapSourceFiles.json'
            pending = map_receipt.with_name(map_receipt.name + '.part')
            pending.write_text(json.dumps(record,sort_keys=True), encoding='utf-8')
            os.replace(pending, map_receipt)
    finally:
        if process.poll() is None:
            process.terminate()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()


def essentials_help():
    log('Public Java Essentials commands (CraftMaster Java server console):')
    for usage, description in PUBLIC_CONSOLE_COMMANDS.items():
        log(f'  {usage} — {description}')
    log('cinter:reload_content — Reload published Java datapacks (console only)')
    log('Terminal sizes: 1, 2, 3, 4, sm, med, lg, xl. Example: cinter:give terminal sm')
    log('In Minecraft chat (operator): /function cinter:give {item:"terminal sm"}; /function cinter:help')
    log('In Minecraft chat (operator): /function cinter:construct {story:"lobby",x:0,y:64,z:0}; '
        '/function cinter:construct_testgrounds {x:0,y:64,z:0}; /function cinter:cancel')
    log('Relative: /function cinter:construct {story:"lobby",x:"~",y:"~",z:"~-10"}')
    log('cinterforge: functions are internal implementation; vanilla autocomplete still lists them.')


def public_give_command(text, data):
    name = ' '.join(text.split()[1:]).removeprefix('cinter:').lower()
    catalog = data/'craftu/item-artwork.json'
    if catalog.is_file():
        registry = json.loads(catalog.read_text(encoding='utf-8'))['public_give']
    else:
        load = data/'java_object_datapack/data/cinterforge/function/load.mcfunction'
        registry = set(re.findall(r'^data modify storage cinterforge:public_give items\."([^"]+)" set value ',
                                  load.read_text(encoding='utf-8'), re.MULTILINE))
    if name not in registry:
        raise ValueError('Unknown item: '+name+'; use cinter:help.')
    return 'execute as @p run function cinter:give '+json.dumps({'item': name},separators=(',', ':'))


def bound_construction_project(world, root, data_dir, projects_root=None):
    try:
        from world_authoring import binding_path
        from craftu_construct import story_project
    except ModuleNotFoundError:
        from data.world_authoring import binding_path
        from data.craftu_construct import story_project
    path=binding_path(world)
    if not path.exists(): return None
    binding=json.loads(path.read_text(encoding='utf-8'))
    return story_project(binding['story_id'], root, data_dir, projects_root)


def construction_aliases(story_id):
    """Short names are convenience aliases for the single bound Story ID."""
    if not isinstance(story_id, str) or not re.fullmatch(r'STORY-[A-Za-z0-9_-]{1,121}', story_id):
        raise ValueError('Invalid bound Story ID')
    aliases = [story_id, story_id.removeprefix('STORY-').lower()]
    short = {'STORY-Lets-All-Go-to-the-Lobby': 'lobby',
             'STORY-CraftMaster-University': 'craftu'}.get(story_id)
    if short:
        aliases.append(short)
    return list(dict.fromkeys(aliases))


def publish_construction_binding(server, world):
    """Expose only the attached Story's IDs to the native function macro.

    The request FIFO still contains integer coordinates and an operation code.
    No player-supplied string enters the host's command dispatcher.
    """
    try:
        from world_authoring import binding_path
    except ModuleNotFoundError:
        from data.world_authoring import binding_path
    aliases = []
    path = binding_path(world)
    if path.is_file():
        aliases = construction_aliases(json.loads(path.read_text(encoding='utf-8'))['story_id'])
    server.send(f'data modify storage {CONSTRUCTION_STORAGE} aliases set value ' + json.dumps(aliases))


def story_spawn_commands(project, origin):
    """Translate the authored starting Place into native spawn commands."""
    world = json.loads((project / 'Data/world.json').read_text(encoding='utf-8'))
    layout = json.loads((project / 'Data/layout.json').read_text(encoding='utf-8'))
    place = layout.get('places', {}).get(world.get('start_location_id'))
    if not isinstance(place, dict) or not isinstance(place.get('anchor'), list):
        return []
    anchor = place['anchor']
    if len(anchor) != 3 or any(type(v) is not int for v in anchor):
        raise ValueError('Invalid authored spawn anchor')
    x, y, z = (a + b for a, b in zip(origin, anchor))
    facing = place.get('facing', 'south')
    yaw = {'south': 0, 'west': 90, 'north': 180, 'east': -90}.get(facing)
    if yaw is None:
        raise ValueError('Invalid authored spawn facing')
    return [f'execute in minecraft:overworld run setworldspawn {x} {y} {z} {yaw} 0',
            'gamerule respawn_radius 0']


def host_foreground(command,root,name,*,managed_console=False,data_dir=None,world=None,startup_data=None,native_cli=None,projects_root=None,story_python=None):
    """One consumer of Console responses; the player can watch a live build."""
    startup_data=startup_data or data_dir
    applied_data=startup_data
    try:
        install_mosaicary_pack(world,root,startup_data,verify=False)
    except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile) as error:
        log('Mosaicary pack preparation failed; starting Java anyway: ' + str(error))
    if story_python is not None:
        try:
            command = [command[0], '-Dlog4j.configurationFile='+dialog_logging(root), *command[1:]]
        except (OSError,ValueError) as error:
            log('Dialog logging unavailable; Java remains launchable: '+str(error))
    server=Console(command,root)
    stopped=threading.Event(); cancelled=threading.Event(); closing=threading.Event()
    jobs=queue.Queue(); announcer=None
    constructing=threading.Event(); submission_lock=threading.Lock()
    active_scan=None; scan_cancelled=threading.Event()
    npc = None
    try:
        startup=server.wait(lambda line: 'Done (' in line and 'For help' in line,600)
        if any(any(f'Failed to {action} function {namespace}:' in line for action in ('load','parse') for namespace in ('cinterforge','cinter')) for line in startup):
            log('CinterForge Essentials function loading failed; Java remains running')
        try:
            address, port = lan_listener(startup, root/'server.properties')
            announcer = threading.Thread(target=announce_lan,args=(name,address,port,stopped),daemon=True)
            announcer.start()
        except (OSError, ValueError, RuntimeError) as error:
            log('LAN announcement unavailable: '+str(error))
        # Discard requests saved by an earlier host session. No construction is
        # replayed on startup. Only operator functions can append new requests.
        server.send(f'data modify storage {CONSTRUCTION_STORAGE} requests set value []')
        try:
            publish_construction_binding(server, world)
        except (OSError, ValueError, KeyError) as error:
            server.send(f'data modify storage {CONSTRUCTION_STORAGE} aliases set value []')
            log('Story binding unavailable; Java remains running: ' + str(error))
        def submit(text):
            nonlocal active_scan
            with submission_lock:
                fields = text.split()
                if text.startswith('cinter:scan_cancel '):
                    if len(fields) == 2 and fields[1] == active_scan:
                        scan_cancelled.set()
                    return
                if text.startswith('cinter:scan '):
                    if not managed_console or len(fields) != 3 or not re.fullmatch(r'[a-f0-9]{32}', fields[1]) or fields[2] not in ('map','bedrock'):
                        return
                    if constructing.is_set() or active_scan is not None:
                        log('CINTER_JAVA_SCAN ' + fields[1] + ' ERROR Java controller busy; retry')
                        return
                    active_scan=fields[1]; scan_cancelled.clear()
                    jobs.put(text); return
                if text == 'cinter:cancel':
                    cancelled.set()
                    return
                if not text or closing.is_set(): return
                if constructing.is_set():
                    if re.fullmatch(r'cinter:reload_api [a-f0-9]{32}',text):
                        log('CINTER_JAVA_API_RELOAD '+text.split()[1]+' ERROR Construction active; retry')
                        return
                    if text.startswith('cinter:atlas_edit '):
                        fields = text.split()
                        if len(fields) == 3 and re.fullmatch(r'[a-f0-9]{32}', fields[1]):
                            log('CINTER_ATLAS_EDIT ' + fields[1] + ' ERROR Construction active; retry after completion')
                        return
                    log('Construction active; use cinter:cancel or Stop before submitting another console command.')
                    return
                command_name=text.split()[0]
                if command_name in ('cinter:construct','cinter:construct_craftu','cinter:construct_testgrounds'):
                    fields=text.split()[1:]
                    if len(fields)!=3 or any(not re.fullmatch(r'-?\d+',v) for v in fields):
                        log('Usage: '+command_name+' x y z (absolute integer coordinates)'); return
                    cancelled.clear()
                    constructing.set()
                jobs.put(text)
        server.request_handler=submit
        if story_python is not None:
            try:
                from lifecycle.npc_ui import NativeNpcHost, JavaNpcAdapter, configure_java_volumes, java_npc_batch
                project = bound_construction_project(world, root, data_dir, projects_root)
                if project is not None:
                    npc = NativeNpcHost(world, project, data_dir, story_python, 'java', JavaNpcAdapter(server, data_dir))
                    configure_java_volumes(server,project,world)
                    java_npc_batch(server,['function cinterforge:events/init'])
                    server.story_event_enabled=True
                    npc.emit('server_started')
                    npc.refresh_scoreboard('Started')
            except (OSError, ValueError, RuntimeError, KeyError, ImportError) as error:
                log('Live NPCs unavailable; Java remains running: '+str(error))
        essentials_help()
        def relay():
            try:
                for line in sys.stdin:
                    text=line.strip().removeprefix('/')
                    if text.lower()=='stop': break
                    submit(text)
            finally:
                closing.set(); cancelled.set()
        threading.Thread(target=relay,daemon=True).start()
        while server.proc.poll() is None and not closing.is_set():
            server.poll_construction()
            # Drain ordinary gameplay logs only while no construction owns the queue.
            try:
                while True:
                    line=server.lines.get_nowait()
                    if line is None: break
                    if isinstance(line,Exception): raise RuntimeError(str(line))
                    server.consume_construction(line)
            except queue.Empty: pass
            if npc is not None and not constructing.is_set() and active_scan is None:
                from lifecycle.npc_ui import java_dispatch_event
                # Drain bounded native events rather than query every player or
                # every character. Leave command transactions on the same owner.
                for _ in range(32):
                    try:event=server.story_events.get_nowait()
                    except queue.Empty:break
                    try:java_dispatch_event(server,npc,event)
                    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as error:
                        log('Story event failed: '+str(error))
            try: text=jobs.get(timeout=.15)
            except queue.Empty: continue
            if text == 'cinter:help':
                essentials_help()
                continue
            if re.fullmatch(r'cinter:reload_api [a-f0-9]{32}',text):
                request=text.split()[1]
                try:
                    if npc is None:raise RuntimeError('No live bound Story SDK')
                    result=npc.reload_api()
                    log('CINTER_JAVA_API_RELOAD '+request+' OK '+result['revision'])
                except (OSError,ValueError,RuntimeError,KeyError,ImportError) as error:
                    log('CINTER_JAVA_API_RELOAD '+request+' ERROR '+str(error).replace('\n',' ')[:800])
                continue
            if text == 'cinter:reload_content':
                try:
                    content=selected_content(root,data_dir)
                    reload_content(server,root,world,content,startup_data,project=npc.project if npc is not None else None)
                    applied_data=content
                except Exception as error: log('Content reload stopped: '+str(error))
                continue
            if text.split()[0] in ('cinter:construct','cinter:construct_craftu','cinter:construct_testgrounds'):
                fields=text.split()[1:]
                if closing.is_set(): cancelled.set()
                try:
                    if cancelled.is_set(): raise RuntimeError('Construction cancelled before starting')
                    origin=tuple(map(int,fields))
                    with construction_feedback(server):
                        if text.split()[0] in ('cinter:construct','cinter:construct_craftu'):
                            project=bound_construction_project(world,root,data_dir,projects_root)
                            if project is None and text.split()[0]=='cinter:construct':
                                raise ValueError('Bind this world to a Story before construction')
                            if project is not None and (project/'Data/item-artwork.json').is_file():
                                from lifecycle.npc_ui import LOBBY_STORY, reset_lobby_sessions
                                if project.name == LOBBY_STORY:
                                    if story_python is None:
                                        raise RuntimeError('Lobby reset requires the installed Story runtime')
                                    def reset_before_build():
                                        nonlocal npc
                                        if npc is not None:
                                            for player in sorted(npc.active_players):
                                                server.send('dialog clear '+player)
                                            npc.close(); npc=None
                                        reset_lobby_sessions(world,project)
                                        # Suspend the persistent vendor guard while the replacement is built.
                                        # It resumes against the new design origin after construction.
                                        craftu_batch(server,['data remove storage cinterforge:event_config lobby_vendor',
                                                             'scoreboard players reset * cf_story', 'scoreboard players reset * cf_hud'])
                                        log('Lobby session reset: starting a fresh game')
                                    construct_craftu(server,root,world,origin,cancelled,startup_data,project=project,before_build=reset_before_build)
                                    from lifecycle.npc_ui import NativeNpcHost, JavaNpcAdapter, configure_java_volumes, java_npc_batch
                                    npc=NativeNpcHost(world,project,data_dir,story_python,'java',JavaNpcAdapter(server,data_dir))
                                    configure_java_volumes(server,project,world)
                                    java_npc_batch(server,['function cinterforge:events/init'])
                                    server.story_event_enabled=True
                                    # Discard events emitted against the previous construction.
                                    while True:
                                        try: server.story_events.get_nowait()
                                        except queue.Empty: break
                                    npc.emit('server_started')
                                    for player in sorted(server.online_players):
                                        try: npc.join(player)
                                        except (OSError,ValueError,RuntimeError,KeyError,ImportError) as error:
                                            log('Lobby player initialization failed: '+str(error))
                                    npc.refresh_scoreboard('Constructed')
                                else:
                                    construct_craftu(server,root,world,origin,cancelled,startup_data,project=project)
                            else:
                                content=selected_content(root,data_dir)
                                reload_content(server,root,world,content,startup_data,project=npc.project if npc is not None else None)
                                applied_data=content
                                construct_craftu(server,root,world,origin,cancelled,content,project=project)
                        else: prepare_testgrounds(server,world,data_dir,origin,cancelled)
                        if npc is not None:
                            from lifecycle.npc_ui import configure_java_volumes
                            configure_java_volumes(server,npc.project,world)
                except Exception as error: log('Construction stopped: '+str(error))
                finally:
                    with submission_lock: constructing.clear()
            elif text.split()[0] == 'cinter:give':
                try: server.send(public_give_command(text, applied_data))
                except ValueError as error: log(str(error))
            elif text.startswith('cinter:atlas_edit '):
                apply_atlas_edit(server, text)
            elif text.startswith('cinter:scan '):
                _, request, mode = text.split()
                try:
                    scan_live_world(server, world, request,
                        lambda: native_world_scan(native_cli, data_dir, world, mode=='map',
                                                  lambda: scan_cancelled.is_set() or closing.is_set()))
                finally:
                    with submission_lock: active_scan=None
            elif text.startswith('cinter:'):
                log('Unknown public Java Essentials command. Enter cinter:help for the list.')
            else:
                server.send(text)
        return server.proc.poll() or 0
    finally:
        if npc is not None:
            if server.proc.poll() is None:npc.emit('server_stopping')
            npc.close()
        stopped.set()
        if announcer is not None: announcer.join(timeout=3)
        server.stop()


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
    parser.add_argument('--projects-root', type=Path, help='Explicit configured Story projects folder')
    parser.add_argument('--story-python', type=Path, help=argparse.SUPPRESS)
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
            args.content_data = args.data_dir if args.check else selected_content(args.server_root,args.data_dir)
            # Bound Stories use the current Build-owned base resources, not a stale
            # independently published University overlay.
            binding = args.world / 'CinterForge' / 'WorldDesign.json'
            if binding.is_file():
                try:
                    if json.loads(binding.read_text(encoding='utf-8')).get('story_id') != 'STORY-CraftMaster-University':
                        args.content_data = args.data_dir
                except (OSError, ValueError):
                    log('Unreadable Story binding; starting Java with existing content')
            world,root,command=prepare(args,generating=False)
            with ExitStack() as stack:
                try:
                    stack.enter_context(java_resource_pack(root, args.content_data, isolated=args.check, world=world))
                except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile) as error:
                    if args.check:
                        raise
                    log('Resource pack preparation failed; starting Java anyway: ' + str(error))
                if args.verify_generated_spawn:
                    y = int((root.parent/'Generation'/'spawn-height.txt').read_text(encoding='ascii'))
                    if not -60 <= y <= 317:
                        raise RuntimeError('Invalid persisted generation elevation')
                if args.check:
                    server = Console(command, root)
                    try:
                        startup = server.wait(lambda line: 'Done (' in line and 'For help' in line, 600)
                        if any(any(f'Failed to {action} function {namespace}:' in line for action in ('load','parse') for namespace in ('cinterforge','cinter')) for line in startup):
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
                                           data_dir=args.data_dir, world=world,startup_data=args.content_data,
                                           native_cli=args.native_cli,projects_root=args.projects_root,story_python=args.story_python)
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
