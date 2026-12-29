"""Managed Minecraft player inventory and native access files.

Java and Xbox identities are independent. World-local access policies are
materialized into each native server only for its selected session.
"""
from __future__ import annotations
import base64
import json
import math
import ipaddress
import threading
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.error import HTTPError, URLError
import socket
import ssl
from urllib.request import Request, build_opener, HTTPRedirectHandler
from data.CinterForgeBedrockProperties import _atomic_write, _merge_text, _assignments, BedrockProperties
from data import CinterForgeJava as java
from lifecycle.admin_properties import _java_lines, _read_java, _java_merge

MAX_JSON = 16 * 1024 * 1024
JAVA_NAME = re.compile(r'[A-Za-z0-9_]{1,16}\Z')
BEDROCK_NAME = re.compile(r'[^\x00-\x1f\x7f"\\@]{1,16}\Z')
TEXTURE = re.compile(r'[a-f0-9]{32,64}\Z')
BDS_EVENT = re.compile(r'^(?:\[[^\]\r\n]* INFO\]:?\s*)?Player (connected|disconnected|Spawned):\s*(.+?),\s*xuid:\s*(\d+)(?:,\s*pfid:\s*[^\r\n]*)?\s*$', re.I)
JAVA_UUID = re.compile(r'UUID of player ([A-Za-z0-9_]{1,16}) is ([a-fA-F0-9-]{36})')
JAVA_EVENT = re.compile(r'\b([A-Za-z0-9_]{1,16}) (joined|left) the game\b')
# Only native authenticator/server messages are evidence of a direct login.
# The public player inventory, saved usercache, chat and lookups are not.
JAVA_AUTHENTICATED = re.compile(r'\[\d{2}:\d{2}:\d{2}\] \[User Authenticator #\d+/INFO\](?: \[[^\r\n]+?\])?: UUID of player ([A-Za-z0-9_]{1,16}) is ([a-fA-F0-9-]{36})')
JAVA_LOGIN = re.compile(r'([A-Za-z0-9_]{1,16})\[/(\[[0-9a-fA-F:.]+\]|[0-9.]+):([0-9]{1,5})\] logged in with entity id -?[0-9]+ at \([^\r\n]+\)')



def _local_java_peer(peer):
    """Recognize this machine's actual interface, not an entire LAN subnet.

    A Minecraft client can use the same host's advertised LAN address instead
    of localhost. Ask the OS whether that exact address is locally bindable;
    do not send traffic, trust a hostname, or accept arbitrary private IPs.
    This is only a local display observation, never a sign-in credential.
    """
    try:
        address=ipaddress.ip_address(peer.strip('[]'))
        if address.version==6 and address.ipv4_mapped is not None:
            address=address.ipv4_mapped
        if address.is_loopback: return True
        if address.is_unspecified or address.is_multicast or address.is_link_local:
            return False
        family=socket.AF_INET if address.version==4 else socket.AF_INET6
        with socket.socket(family,socket.SOCK_DGRAM) as probe:
            probe.bind((str(address),0))
        return True
    except (OSError,ValueError):
        return False


def _bedrock_message(line):
    # Endstone uses [time INFO]:, while stock BDS may omit the colon.
    # Strip only terminal formatting; never strip player/chat prefixes.
    return re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]|§[0-9a-fk-orA-FK-OR]', '', line).rstrip('\r\n')


def safe(path):
    path = Path(path)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Linked player data path')
    return path


def read_json(path, default):
    path = safe(path)
    if not path.exists(): return default
    if not path.is_file() or path.stat().st_size > MAX_JSON:
        raise ValueError('Invalid player data file: ' + path.name)
    return json.loads(path.read_text('utf-8-sig'))


def read_list(path):
    data = read_json(path, [])
    if not isinstance(data, list) or not all(isinstance(p, dict) for p in data):
        raise ValueError('Invalid player list: ' + path.name)
    return data


def write_json(path, data):
    _atomic_write(safe(path), (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))


def identity(edition, value):
    if edition == 'java':
        try: return str(uuid.UUID(str(value)))
        except (ValueError, TypeError, AttributeError): return None
    if edition == 'bedrock' and re.fullmatch(r'[1-9][0-9]{0,19}', str(value)) and int(value) < 2**64:
        return str(value)
    return None


def valid_name(edition, name):
    return isinstance(name, str) and name == name.strip() and bool((JAVA_NAME if edition == 'java' else BEDROCK_NAME).fullmatch(name))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None


def get(url, limit=65536):
    with build_opener(NoRedirect()).open(Request(url, headers={'User-Agent':'CinterForgeCraftMaster'}), timeout=4) as response:
        raw = response.read(limit+1)
        if len(raw) > limit: raise ValueError('Oversized profile response')
        return raw


class LookupUnavailable(RuntimeError):
    """Provider failure is not proof that the account does not exist."""


def lookup(edition, name):
    if edition not in ('java','bedrock') or not valid_name(edition, name):
        raise ValueError('Enter one exact Minecraft player name')
    encoded = quote(name, safe='')
    providers = ([('Minecraft Services','https://api.minecraftservices.com/minecraft/profile/lookup/name/'),
                  ('Mojang','https://api.mojang.com/users/profiles/minecraft/')]
                 if edition=='java' else
                 [('Geyser','https://api.geysermc.org/v2/xbox/xuid/'),
                  ('PlayerDB','https://playerdb.co/api/player/xbox/')])
    errors=[]; missing=[]
    for provider,url in providers:
        try:
            raw=get(url+encoded)
            if not raw.strip():
                missing.append(provider);continue
            doc=json.loads(raw)
            if not isinstance(doc,dict): raise ValueError('Unexpected profile response')
            if provider=='PlayerDB':
                if doc.get('success') is not True: raise ValueError('Xbox lookup unavailable')
                doc=doc.get('data',{}).get('player',{})
                key=identity(edition,doc.get('id')); actual=doc.get('username')
            elif edition=='java':
                key=identity(edition,doc.get('id')); actual=doc.get('name')
            else:
                key=identity(edition,doc.get('xuid')); actual=name
            if not doc and provider!='PlayerDB':
                missing.append(provider);continue
            if not key or not valid_name(edition,actual) or actual.casefold()!=name.casefold():
                raise ValueError('Invalid or mismatched identity response')
            return key,actual
        except HTTPError as e:
            if e.code==404:
                missing.append(provider);continue
            reason='HTTP '+str(e.code)
            if e.code==503 and provider=='Geyser': reason+=' (Xbox lookup unavailable or uncached)'
            elif e.code==429: reason+=' (rate limited)'
            errors.append(provider+': '+reason)
        except (URLError,OSError) as e:
            reason=getattr(e,'reason',e)
            if isinstance(reason,socket.gaierror): detail='DNS lookup failed'
            elif isinstance(reason,ssl.SSLError): detail='TLS certificate/connection failed'
            elif isinstance(reason,TimeoutError): detail='request timed out'
            else: detail='network connection failed'
            errors.append(provider+': '+detail)
        except (ValueError,TypeError,AttributeError) as e:
            errors.append(provider+': '+('invalid JSON response' if isinstance(e,json.JSONDecodeError) else 'invalid or unavailable profile response'))
    if not errors: return None,name
    raise LookupUnavailable('; '.join(errors+([', '.join(missing)+': account not found'] if missing else [])))


def texture_profile(edition, key):
    name = None; texture = None
    if edition=='java':
        doc=json.loads(get('https://sessionserver.mojang.com/session/minecraft/profile/'+key.replace('-','')))
        if identity(edition, doc.get('id'))!=key or not valid_name(edition,doc.get('name')):
            raise ValueError('Mojang profile identity mismatch')
        name=doc['name']
        for prop in doc.get('properties',[]):
            if prop.get('name')!='textures': continue
            payload=json.loads(base64.b64decode(prop['value'],validate=True))
            if identity(edition,payload.get('profileId'))!=key: continue
            match=re.fullmatch(r'https?://textures\.minecraft\.net/texture/([0-9a-f]{32,64})',payload.get('textures',{}).get('SKIN',{}).get('url',''))
            if match: texture=match.group(1);break
    else:
        try:
            doc=json.loads(get('https://api.geysermc.org/v2/xbox/gamertag/'+key))
            if valid_name(edition,doc.get('gamertag')): name=doc['gamertag']
        except (OSError, ValueError, TypeError, AttributeError): pass
        try:
            doc=json.loads(get('https://api.geysermc.org/v2/skin/'+key))
            if TEXTURE.fullmatch(str(doc.get('texture_id',''))): texture=doc['texture_id']
        except (OSError, ValueError, TypeError, AttributeError): pass
    return name, texture


def skin_bytes(texture):
    if not TEXTURE.fullmatch(texture): raise ValueError('Invalid Minecraft texture ID')
    raw=get('https://textures.minecraft.net/texture/'+texture,512*1024)
    if len(raw)<33 or raw[:8]!=b'\x89PNG\r\n\x1a\n' or raw[12:16]!=b'IHDR': raise ValueError('Invalid skin PNG')
    w,h=int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big')
    if w not in (64,128,256) or h not in (w,w//2): raise ValueError('Unsupported skin dimensions')
    return raw


def _records(root, edition):
    names=('ops.json','whitelist.json','banned-players.json','usercache.json') if edition=='java' else ('permissions.json','allowlist.json')
    return {name:read_list(root/name) for name in names}


def _key(edition, row): return identity(edition,row.get('uuid' if edition=='java' else 'xuid'))


def _matches(edition, row, key, name):
    rid=_key(edition,row)
    return rid==key if rid else bool(name and str(row.get('name','')).casefold()==name.casefold())


def _set_record(rows, edition, key, name, value):
    old=next((r for r in rows if _matches(edition,r,key,name)),{})
    result=[r for r in rows if not _matches(edition,r,key,name)]
    if value is not None: result.append({**old,**value})
    return result


class Players:
    def __init__(self, control, root):
        self.control=control;self.root=Path(root);self.registry=self.root/'Players.json';self.online={};self.sessions={}
        self.position_lock=threading.Lock();self.position_cache={}
        self.presence_logs={};self.position_failures={};self.position_query_notes={}

    @staticmethod
    def _java_messages(raw):
        # Native server log only. Strip terminal styling, not chat prefixes.
        for line in raw.splitlines():
            line=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]|§[0-9a-fk-orA-FK-OR]', '', line)
            match=re.fullmatch(r'\[[^\r\n]+?\] \[Server thread/INFO\](?: \[[^\r\n]+?\])?: (.*)',line)
            if match:
                message=match.group(1)
                # Java 26.3 logs native command feedback and join/leave as
                # System chat. Only strip the exact prefix after the trusted
                # native server-thread log envelope, never player chat markup.
                yield message.removeprefix('System chat: ')

    @staticmethod
    def _java_marker(token, phase):
        return 'cinterforge:atlas_'+token+'_'+phase

    def _java_sample(self, raw, token):
        # Query each dimension in execution context, not the player's serialized
        # Dimension tag. Read-only unique storage queries delimit the batch; no
        # storage is created or changed. An old list response cannot finish it.
        phases=('start','overworld','nether','end','rotation','done')
        stage=0; rows={}; present=None
        for message in self._java_messages(raw):
            if stage<len(phases) and message.startswith('Storage '+self._java_marker(token,phases[stage])+' has the following contents:'):
                stage+=1
                if stage==len(phases): break
                continue
            if stage==0 or stage==len(phases): continue
            if stage==5:
                match=re.fullmatch(r'There are (\d+) (?:of a max of|out of maximum) \d+ players online: ?(.*)',message)
                if match:
                    names=[name.strip() for name in match[2].split(',') if name.strip()]
                    if len(names)==int(match[1]) and all(JAVA_NAME.fullmatch(name) for name in names):
                        present=names
                continue
            match=re.fullmatch(r'([A-Za-z0-9_]{1,16}) has the following entity data: (\[[0-9eE+., dDfF-]+\])',message)
            if not match: continue
            name,value=match.groups()
            try: values=[float(v.strip().rstrip('dDfF')) for v in value[1:-1].split(',')]
            except ValueError: continue
            row=rows.setdefault(name,{'name':name,'edition':'java'})
            if stage in (1,2,3) and len(values)==3:
                row.update(zip(('x','y','z'),values));row['dimension']=phases[stage]
            elif stage==4 and len(values)==2: row['yaw']=values[0]
        if stage!=len(phases) or present is None: return None
        return [rows[name] for name in present if name in rows], present

    def _position_rows(self, edition, raw, token=None):
        """Parse only bounded native console replies; never expose raw log text."""
        rows = {}
        dimensions = {'minecraft:overworld':'overworld', 'minecraft:the_nether':'nether',
                      'minecraft:nether':'nether', 'minecraft:the_end':'end', 'minecraft:end':'end',
                      'overworld':'overworld','nether':'nether','the_nether':'nether','end':'end','the_end':'end'}
        if edition == 'java':
            sample=self._java_sample(raw,token)
            if sample is None: return None
            positions,present=sample
            rows={row['name']:row for row in positions}
        else:
            if not token or f'CINTERFORGE_ATLAS_END:{token}' not in raw: return []
            for line in raw.splitlines():
                match = re.search(r'CINTERFORGE_ATLAS_PLAYER:(\{[^\r\n]{1,1024}\})',line)
                if not match: continue
                try: record=json.loads(match.group(1))
                except ValueError: continue
                if not isinstance(record,dict) or record.get('token')!=token: continue
                name=record.get('name')
                if not isinstance(name,str) or not valid_name(edition,name) or not isinstance(record.get('dimension'),str): continue
                rows[name]={'name':name,'edition':edition,'dimension':dimensions.get(record.get('dimension')),
                            **{k:record.get(k) for k in ('x','y','z','yaw')}}
        result=[]
        for row in rows.values():
            if row.get('dimension') not in ('overworld','nether','end'): continue
            if not all(type(row.get(k)) in (int,float) and math.isfinite(row[k]) and abs(row[k])<=30_000_000 for k in ('x','y','z')): continue
            if type(row.get('yaw')) not in (int,float) or not math.isfinite(row['yaw']): row.pop('yaw',None)
            result.append(row)
        if edition=='java':
            return result[:200], present[:200]
        return result[:200]

    def _query_positions(self, edition, path, send):
        self.position_query_notes[edition]='native position log unavailable'
        path=safe(path)
        if not path.is_file(): return None
        offset=path.stat().st_size
        token=uuid.uuid4().hex
        if edition=='java':
            marker=lambda phase:'data get storage '+self._java_marker(token,phase)
            commands=[marker('start')]
            for phase,dimension in (('overworld','overworld'),('nether','the_nether'),('end','the_end')):
                commands.extend((f'execute as @a at @s if dimension minecraft:{dimension} run data get entity @s Pos',marker(phase)))
            commands.extend(('execute as @a run data get entity @s Rotation',marker('rotation'),'list',marker('done')))
            send('\n'.join(commands))
            end=re.compile('Storage '+self._java_marker(token,'done')+' has the following contents:')
        else:
            send('scriptevent cinter:atlas_positions '+token)
            end=re.compile('CINTERFORGE_ATLAS_END:'+token)
        deadline=time.monotonic()+(2.0 if edition=='java' else 0.85)
        raw=''
        while time.monotonic()<deadline:
            with path.open('rb') as stream:
                stream.seek(offset); raw=stream.read(256*1024).decode('utf-8','replace')
            # Only complete lines. Do not reuse positions from earlier requests.
            raw=raw[:raw.rfind('\n')+1]
            if end.search(raw):
                rows=self._position_rows(edition,raw,token)
                self.position_query_notes[edition]='native reply could not be parsed' if rows is None else ''
                return rows
            time.sleep(.05)
        self.position_query_notes[edition]=('native reply missing completion marker' if token in raw else
                                            'no response containing current request marker')
        return None

    def _native_presence(self, edition, path, session, start):
        """Read only current owned-session join/leave events, not saved identities.

        A complete startup-to-current roster proves absences. With incomplete
        logs, only observed current connections are evidence, never absences.
        Do not persist this ephemeral public Atlas state or run access lookups.
        """
        if path is None: return set(),False
        path=safe(path)
        if not path.is_file(): return set(),False
        stat=path.stat(); key=(session,str(path),stat.st_dev,stat.st_ino)
        state=self.presence_logs.get(edition)
        if state is None or state['key']!=key or stat.st_size<state['offset']:
            # Java has a new log for each launch. BDS appends to its shared log.
            # A rotated/truncated BDS log cannot use the old offset.
            offset=start if state is None or state['key'][0]!=session else 0
            if offset>stat.st_size: offset=0
            same_session = state is not None and state['key'][0] == session
            state={'key':key,'offset':offset,'names':set(),'started':False,
                   'auth':{},'local_pending':{},'local_online':set(),
                   'local_sequence':0,'local_player':None,'local_unsafe':same_session}
            self.presence_logs[edition]=state
        with path.open('rb') as stream:
            stream.seek(state['offset']);raw=stream.read(1024*1024)
            end=stream.tell()
        last=raw.rfind(b'\n')
        if last>=0:
            state['offset']+=last+1
            for line in raw[:last+1].decode('utf-8','replace').splitlines():
                if edition=='java':
                    auth=JAVA_AUTHENTICATED.fullmatch(line)
                    if auth:
                        name,key=auth.groups();key=identity('java',key)
                        if key and state['started']:
                            state['auth'][name]=key
                            state['local_pending'].pop(name,None)
                        continue
                    message=next(self._java_messages(line),None)
                    if message is None: continue
                    if message.startswith('Done (') and 'For help' in message:
                        state['started']=True
                    login=JAVA_LOGIN.fullmatch(message)
                    if login and 'System chat: ' not in line:
                        name,peer,port=login.groups()
                        key=state['auth'].pop(name,None)
                        state['local_pending'].pop(name,None)
                        if key and 1<=int(port)<=65535 and _local_java_peer(peer):
                            state['local_pending'][name]=key
                    match=JAVA_EVENT.fullmatch(message)
                    if match:
                        name,kind=match.groups()
                        if kind=='joined':
                            state['names'].add(name)
                            key=state['local_pending'].pop(name,None)
                            if key:
                                state['local_sequence']+=1
                                state['local_online'].add(name)
                                state['local_player']=({'name':name,'uuid':key}
                                    if len(state['local_online'])==1 else None)
                        else:
                            state['names'].discard(name)
                            state['local_online'].discard(name)
                            state['auth'].pop(name,None)
                            state['local_pending'].pop(name,None)
                else:
                    line=_bedrock_message(line)
                    if re.fullmatch(r'(?:\[[^\]\r\n]* INFO\]:?\s*)?Server started\.',line):
                        state['started']=True
                    match=BDS_EVENT.fullmatch(line)
                    if match:
                        kind,name,_=match.groups();name=name.strip()
                        if not valid_name(edition,name): continue
                        if kind.lower()=='disconnected': state['names'].discard(name)
                        else: state['names'].add(name)
        # Never return stale partial history while catching up on a large log.
        caught_up=end>=stat.st_size and (not raw or last==len(raw)-1)
        state['caught_up']=caught_up
        return (set(state['names']),state['started']) if caught_up else (set(),False)

    def java_connection_observation(self):
        """Private local-owner observation; never establish sign-in or ownership."""
        c=self.control
        if c.closing or not c.java or not c.java_key or c.java_status()!='running':
            return {'session':None,'sequence':0,'player':None}
        generation=getattr(c,'java_profile_session',None)
        if not generation or not getattr(c,'java_profile_online',False):
            return {'session':None,'sequence':0,'player':None}
        # Reuse the same incremental native presence reader as Atlas. Do not
        # query coordinates, start servers, inspect historical saves or acquire
        # the WorldTransfer lock for this optional read.
        _,known=self._native_presence('java',c.java_log,(c.java_key,generation),0)
        state=self.presence_logs.get('java')
        if not state or not known or not state.get('caught_up') or state['local_unsafe']:
            return {'busy':True}
        return {'session':generation,'sequence':state['local_sequence'],
                'player':state['local_player']}

    def _sample_diagnostic(self, edition, failure, roster_known):
        # Once per state transition, not one line per browser poll. Do not log
        # player names, tokens, raw console messages or credentials here.
        status=(failure,roster_known)
        if self.position_failures.get(edition)==status: return
        self.position_failures[edition]=status
        if failure:
            print('[CRAFTMASTER] Atlas '+edition+' GPS sample unavailable ('+failure+'); native presence '+
                  ('available' if roster_known else 'incomplete')+'.',flush=True)
        else:
            print('[CRAFTMASTER] Atlas '+edition+' GPS sample responding.',flush=True)

    def live_positions(self, world_id):
        """Demand-driven and coalesced; never start a game or wait on conversion."""
        c=self.control
        if not self.position_lock.acquire(blocking=False): return {'players':[], 'busy':True}
        try:
            if not c.lock.acquire(blocking=False): return {'players':[], 'busy':True}
            try:
                if world_id not in c.rows or c.closing: return {'players':[]}
                java_active=c.java_key==world_id and c.java is not None and c.java_status()=='running'
                bedrock_active=c.bedrock_key==world_id and c.bedrock_status()=='running'
                if not java_active and not bedrock_active: return {'players':[]}
                session=(world_id,c.java_key if java_active else None,id(c.java) if java_active else None,
                         c.bedrock_key if bedrock_active else None,c.bedrock_started if bedrock_active else None)
                cached=self.position_cache.get(session)
                now=time.monotonic()
                if cached and now-cached[0]<1.0: return cached[1]
                result=[]; unavailable=[]; connected=[]; position_unavailable=[]
                def collect(edition, path, edition_session, offset, send):
                    failure=None
                    try:
                        rows=self._query_positions(edition,path,send) if path is not None else None
                        if rows is None: failure=self.position_query_notes.get(edition) or 'no complete native position reply'
                    except (OSError,ValueError,RuntimeError) as exc:
                        rows=None;failure=type(exc).__name__
                    try: native_names,roster_known=self._native_presence(edition,path,edition_session,offset)
                    except (OSError,ValueError): native_names,roster_known=set(),False
                    if rows is None:
                        # An absent GPS reply does NOT mean nobody is connected.
                        positions=[];names=native_names
                        if not roster_known: unavailable.append(edition)
                        position_unavailable.append(edition)
                    elif edition=='java':
                        positions,names=rows
                    else:
                        positions=rows;names={row['name'] for row in positions}|native_names
                    sampled={row['name'].casefold() for row in positions}
                    if failure is None and any(name.casefold() not in sampled for name in names):
                        failure='some connected players have no usable coordinates'
                    result.extend(positions)
                    connected.extend({'name':name,'edition':edition} for name in (names if isinstance(names,list) else sorted(names,key=str.casefold))
                                     if name.casefold() not in sampled)
                    self._sample_diagnostic(edition,failure,roster_known)
                if java_active:
                    def java_send(command):
                        c.java.stdin.write((command+'\n').encode('utf-8'));c.java.stdin.flush()
                    collect('java',c.java_log,(world_id,getattr(c,'java_profile_session',None) or id(c.java)),0,java_send)
                if bedrock_active:
                    collect('bedrock',c.manager._log_path(),(world_id,c.bedrock_started),c.bedrock_offset,c.manager.console_command)
                self.position_cache={key:value for key,value in self.position_cache.items() if time.monotonic()-value[0]<3}
                payload={'players':result}
                if connected: payload['connected']=connected
                if unavailable: payload['unavailable']=unavailable
                if position_unavailable: payload['position_unavailable']=position_unavailable
                self.position_cache[session]=(time.monotonic(),payload)
                return payload
            finally: c.lock.release()
        finally: self.position_lock.release()

    def persisted(self):
        raw=read_json(self.registry,{})
        if not isinstance(raw,dict): raise ValueError('Invalid saved player registry')
        # Older registry versions could persist multiple keys for the same
        # unresolved gamertag. Canonicalize those only; never merge distinct XUIDs.
        normalized={}
        for token,entry in raw.items():
            if entry.get('edition')=='bedrock' and not identity('bedrock',entry.get('id')) and valid_name('bedrock',entry.get('name')):
                token='bedrock:name:'+entry['name'].casefold()
                entry={**entry,'id':None}
            old=normalized.get(token)
            if old is not None:
                entry={**old,**entry,'worlds':list(dict.fromkeys(old.get('worlds',[])+entry.get('worlds',[]))),
                       'last_seen':max(old.get('last_seen',0),entry.get('last_seen',0))}
                if old.get('hidden_from_inventory'): entry['hidden_from_inventory']=True
            normalized[token]=entry
        return normalized

    def _remember(self, records, edition, key, name=None, world=None, seen=None):
        if not key and not valid_name(edition,name): return None
        key=identity(edition,key)
        if not key and not valid_name(edition,name): return None
        if not key and edition=='bedrock':
            known=[(t,r) for t,r in records.items() if r.get('edition')==edition and r.get('id') and (r.get('name') or '').casefold()==name.casefold()]
            if len(known)==1: key=known[0][1]['id']
        token=edition+':'+(key or 'name:'+name.casefold())
        entry=records.setdefault(token,{'edition':edition,'id':key,'name':None,'worlds':[]})
        if valid_name(edition,name): entry['name']=name
        if world and world not in entry['worlds']: entry['worlds'].append(world)
        if seen: entry['last_seen']=max(seen,entry.get('last_seen',0))
        # An unresolved spelling is not identity evidence, but once resolved
        # it can be removed as an unresolved duplicate, never merge two IDs.
        if key: entry.pop('lookup_error',None)
        if key and entry.get('name'):
            unresolved=records.pop(edition+':name:'+entry['name'].casefold(),None)
            if unresolved:
                entry['worlds']=list(dict.fromkeys(entry['worlds']+unresolved.get('worlds',[])))
                entry['last_seen']=max(entry.get('last_seen',0),unresolved.get('last_seen',0))
        return token

    def _java_root(self,row): return java.hosting_directory(self.control.java_root,Path(row['path']))

    def _scan_java(self, records, row):
        path=Path(row['path']); world=row['name']; hosting=self._java_root(row)
        for root in (hosting,path,path.parent.parent):
            for name in (('usercache.json','ops.json','whitelist.json','banned-players.json') if root==hosting else ('usercache.json',)):
                for record in read_list(root/name):
                    if name=='usercache.json' and root!=hosting:
                        # Launcher caches identify saved UUIDs, not world visits.
                        if not _key('java',record): continue
                        token='java:'+_key('java',record)
                        if token in records and valid_name('java',record.get('name')): records[token]['name']=record['name']
                    else: self._remember(records,'java',_key('java',record),record.get('name'))
        for dirname in ('playerdata','players','players/data','stats','advancements','players/stats','players/advancements'):
            folder=safe(path/dirname)
            if not folder.is_dir(): continue
            for p in folder.iterdir():
                if p.is_symlink() or not p.is_file() or p.suffix not in ('.dat','.json'): continue
                key=identity('java',p.stem)
                if key: self._remember(records,'java',key,world=world,seen=int(p.stat().st_mtime))
        if row.get('export'):
            doc=read_json(path/'CinterForge/Maps'/row['export']/'MapPlayers.json',{})
            if isinstance(doc,dict):
                for p in doc.get('players',[]):
                    if isinstance(p,dict) and identity('java',p.get('uuid')):
                        self._remember(records,'java',p['uuid'],p.get('playerName'),world)
        # Now resolve names for newly discovered save UUIDs from launcher cache.
        for root in (path,path.parent.parent):
            for p in read_list(root/'usercache.json'):
                key=_key('java',p)
                if key and 'java:'+key in records and valid_name('java',p.get('name')):
                    records['java:'+key]['name']=p['name']

    def observe(self, records=None):
        """Consume only owned log files. Persist Bedrock identities across worlds.
        Session boundary is known for owned launches; historical logs are
        identity evidence, not proof of online status or world membership.
        """
        own=records is None
        if own: records=self.persisted()
        before=json.dumps(records,sort_keys=True) if own else None
        c=self.control
        for edition,path,world_id,start in (
            ('java',c.java_log,c.java_key,0),('bedrock',c.manager._log_path(),c.bedrock_key,c.bedrock_offset)):
            if path is None: continue
            path=safe(path)
            if not path.is_file(): continue
            size=path.stat().st_size
            session=(str(path),world_id,start)
            old=self.sessions.get(edition)
            offset=old[1] if old and old[0]==session and old[1]<=size else max(0,size-4*1024*1024)
            if old is None or old[0]!=session or old[1]>size:
                self.online[edition]=set()
            with path.open('rb') as f:
                f.seek(offset);raw=f.read(4*1024*1024)
            last=raw.rfind(b'\n')
            if last<0: continue
            self.sessions[edition]=(session,offset+last+1)
            pos=offset
            for line in raw[:last+1].splitlines(keepends=True):
                here=pos;pos+=len(line)
                line=line.decode('utf-8','replace')
                active=bool(world_id and here>=start)
                world=c.rows.get(world_id,{}).get('name') if active else None
                if edition=='bedrock':
                    match=BDS_EVENT.fullmatch(_bedrock_message(line))
                    if not match: continue
                    kind,name,key=match.groups();name=name.strip();key=identity(edition,key)
                    if not key or not valid_name(edition,name): continue
                    token=self._remember(records,edition,key,name,world,int(path.stat().st_mtime))
                    # Only an owned, current, authenticated native connection can
                    # automatically authorize an outstanding name-based request.
                    if active and kind.lower() in ('connected','spawned') and self._authenticated_bedrock():
                        records[token]['confirmed_name']=name
                        records[token]['confirmation']='native connection'
                else:
                    resolved=JAVA_UUID.search(line)
                    if resolved:
                        name,key=resolved.groups(); self._remember(records,edition,key,name); continue
                    match=JAVA_EVENT.search(line)
                    if not match: continue
                    name,kind=match.groups();matches=[k for k,r in records.items() if r['edition']==edition and (r.get('name') or '').casefold()==name.casefold()]
                    token=matches[0] if len(matches)==1 else None
                    if token is None:
                        token=self._remember(records,edition,None,name,world,int(path.stat().st_mtime))
                    else:
                        r=records[token];self._remember(records,edition,r.get('id'),name,world,int(path.stat().st_mtime))
                if active and token:
                    if kind.lower() in ('connected','spawned','joined'):
                        records[token].pop('hidden_from_inventory',None)
                    if kind.lower() in ('left','disconnected'): self.online[edition].discard(token)
                    else: self.online[edition].add(token)
        if own and json.dumps(records,sort_keys=True)!=before: write_json(self.registry,records)
        # Persist known visits with the world so a deployment transfer retains identity evidence.
        for row in c.rows.values():
            if row['id'] not in (c.java_key,c.bedrock_key): continue
            visits={k:r for k,r in records.items() if row['name'] in r.get('worlds',[])}
            if visits:
                path=self._directory(row)/'Players.json'
                existing=read_json(path,{})
                merged={**existing,**visits}
                for entry in visits.values():
                    if entry.get('id') and entry.get('name'):
                        merged.pop(entry['edition']+':name:'+entry['name'].casefold(),None)
                if merged!=existing: write_json(path,merged)

    def _directory(self,row): return safe(Path(row['path'])/'CinterForge'/'PlayerAccess')

    def _policy_path(self,row,edition): return self._directory(row)/(edition+'.json')

    def _native_settings(self,row,edition):
        if edition=='java':
            root=self._java_root(row)
            values=java.hosting_properties_defaults()
            values.update({k:v for k,v,_ in _java_lines(_read_java(root/'server.properties')) if k})
        else:
            root=self.control.manager.run_root
            props=BedrockProperties(root,root,self.control.manager.package)
            values={p['name']:p['value'] for p in props.snapshot() if p['scope']=='server.properties'}
            native=_assignments((root/'server.properties').read_text('utf-8')) if safe(root/'server.properties').is_file() else {}
            # These two settings are world-owned once materialized; do not use
            # the old host-wide ServerProperties override for the live state.
            for k in ('allow-list','default-player-permission-level'):
                if k in native: values[k]=native[k]
        return root,values,_records(root,edition)

    def _bedrock_owner(self):
        c=self.control
        if c.bedrock_key: return c.rows.get(c.bedrock_key)
        source=(c.manager._world_settings().get('selected') or {}).get('path')
        if not isinstance(source,str): return None
        for row in c.rows.values():
            path=Path(row['path'])
            expected=path if row['edition']=='bedrock' else path/'CinterForge/Bedrock'/str(row.get('export'))
            if Path(source)==expected: return row
        return None

    def _make_policy(self,edition,props,lists):
        flag='white-list' if edition=='java' else 'allow-list'
        result={'schema':1,'enabled':props.get(flag,'false').lower()=='true','lists':lists}
        if edition=='bedrock':
            result['default_role']=props.get('default-player-permission-level','member')
            result['pending']={}
        return result

    def _policy(self,row,edition):
        path=self._policy_path(row,edition); policy=read_json(path,None)
        if policy is None:
            if edition=='java' or (self._bedrock_owner() or {}).get('id')==row['id']:
                _,props,lists=self._native_settings(row,edition)
            else:
                # New worlds do not inherit another world's operators or whitelist.
                props={'allow-list':'false','default-player-permission-level':'member'}
                lists={'permissions.json':[],'allowlist.json':[]}
            policy=self._make_policy(edition,props,lists)
            write_json(path,policy)
        expected={'ops.json','whitelist.json','banned-players.json','usercache.json'} if edition=='java' else {'permissions.json','allowlist.json'}
        if (not isinstance(policy,dict) or policy.get('schema')!=1 or type(policy.get('enabled')) is not bool or
                not isinstance(policy.get('lists'),dict) or set(policy['lists'])!=expected or
                any(not isinstance(v,list) or not all(isinstance(r,dict) for r in v) for v in policy['lists'].values()) or
                (edition=='bedrock' and policy.get('default_role') not in ('visitor','member','operator'))):
            raise ValueError('Invalid world player access policy: '+str(path))
        if edition=='bedrock':
            pending=policy.setdefault('pending',{})
            if not isinstance(pending,dict) or any(not isinstance(v,dict) or not valid_name('bedrock',v.get('name')) or k!=v['name'].casefold() or v.get('permission') not in ('OP','Allow','Disallow') for k,v in pending.items()):
                raise ValueError('Invalid pending Bedrock player access policy')
        return policy

    def _save(self,row,edition,policy): write_json(self._policy_path(row,edition),policy)

    def capture(self,row,edition):
        # Only the owned live or just-stopped session can overwrite world policy.
        if row is None: return
        _,props,lists=self._native_settings(row,edition)
        policy=self._make_policy(edition,props,lists)
        if edition=='bedrock':
            policy['pending']=self._policy(row,edition)['pending']
            if not policy['enabled']: policy['pending']={k:v for k,v in policy['pending'].items() if v['permission']!='Disallow'}
        self._save(row,edition,policy)

    def _settings(self,row,edition):
        policy=self._policy(row,edition)
        c=self.control
        root=self._java_root(row) if edition=='java' else c.manager.run_root
        if getattr(c,edition+'_key')==row['id'] and getattr(c,edition+'_status')()=='running':
            # Native console edits are part of this world's current policy.
            self.capture(row,edition); policy=self._policy(row,edition)
        props={'white-list' if edition=='java' else 'allow-list':str(policy['enabled']).lower()}
        if edition=='java':
            props['online-mode']=dict((k,v) for k,v,_ in _java_lines(_read_java(root/'server.properties')) if k).get('online-mode','true')
        else: props['default-player-permission-level']=policy['default_role']
        return root,props,policy['lists']

    def before_bedrock_prepare(self,row):
        # Save the previous native owner before run_world changes its identity.
        old=self._bedrock_owner()
        if old:
            if not self._policy_path(old,'bedrock').exists(): self._policy(old,'bedrock')
        elif any(_records(self.control.manager.run_root,'bedrock').values()):
            # Preserve legacy files with unknown ownership, never grant them to a new world.
            backup=self.root/'UnassignedBedrockAccess.json'
            if not backup.exists(): write_json(backup,_records(self.control.manager.run_root,'bedrock'))
        self._policy(row,'bedrock')

    def apply(self,row,edition):
        if edition=='bedrock': self.reconcile_pending(row,live=False)
        policy=self._policy(row,edition)
        root=self._java_root(row) if edition=='java' else self.control.manager.run_root
        # Native lists are derived from the world-owned file, not previous BDS state.
        changes=dict(policy['lists'])
        path=safe(root/'server.properties')
        if edition=='java':
            original=_read_java(path) or _java_merge('',java.hosting_properties_defaults())
            text=_java_merge(original,{'white-list':str(policy['enabled']).lower()}).encode('latin-1')
        else:
            original=path.read_text('utf-8') if path.exists() else ''
            text=_merge_text(original,{'allow-list':str(policy['enabled']).lower(),'default-player-permission-level':policy['default_role']}).encode('utf-8')
        self._write_native(root,changes,extra={path:text})

    def _write_native(self,root,changes,extra=None):
        outputs={safe(root/file):(json.dumps(rows,indent=2,ensure_ascii=False)+'\n').encode('utf-8') for file,rows in changes.items()}
        outputs.update(extra or {})
        originals={path:path.read_bytes() if path.exists() else None for path in outputs}
        written=[]
        try:
            for path,data in outputs.items(): _atomic_write(path,data);written.append(path)
        except BaseException:
            for path in reversed(written):
                if originals[path] is None: path.unlink(missing_ok=True)
                else: _atomic_write(path,originals[path])
            raise

    def set_access_properties(self,row,edition,changes):
        if edition not in ('java','bedrock'): raise ValueError('Invalid edition')
        if getattr(self.control,edition+'_status')()!='stopped': raise RuntimeError('Stop '+edition.title()+' before changing its access mode')
        if edition=='java' and row['edition']!='java': raise ValueError('Select a Java world')
        policy=self._policy(row,edition)
        flag='white-list' if edition=='java' else 'allow-list'
        if flag in changes:
            if changes[flag] not in ('true','false'): raise ValueError('Invalid access mode')
            policy['enabled']=changes[flag]=='true'
            if edition=='bedrock' and not policy['enabled']: policy['pending']={k:v for k,v in policy['pending'].items() if v['permission']!='Disallow'}
        if 'default-player-permission-level' in changes:
            if edition!='bedrock' or changes['default-player-permission-level'] not in ('visitor','member','operator'): raise ValueError('Invalid default role')
            policy['default_role']=changes['default-player-permission-level']
        self._save(row,edition,policy)
        return policy

    def set_access_mode(self,row,edition,enabled):
        if edition not in ('java','bedrock') or type(enabled) is not bool: raise ValueError('Invalid access mode')
        return self.set_access_properties(row,edition,{'white-list' if edition=='java' else 'allow-list':str(enabled).lower()})

    def _permission(self, player, settings):
        if settings is None: return 'Unknown'
        if not player.get('id') and player['edition']!='bedrock': return 'Unknown'
        _,props,lists=settings;edition=player['edition'];key=player['id'];name=player.get('name')
        has=lambda f: any(_matches(edition,r,key,name) for r in lists[f])
        if edition=='java':
            if props.get('online-mode','true').lower()!='true': return 'Unknown'
            if has('banned-players.json'): return 'Disallow'
            if has('ops.json'): return 'OP'
            return 'Allow' if props.get('white-list','false').lower()!='true' or has('whitelist.json') else 'Disallow'
        if props.get('allow-list','false').lower()=='true' and not has('allowlist.json'): return 'Disallow'
        role=next((r.get('permission') for r in lists['permissions.json'] if key and _matches(edition,r,key,name)),props.get('default-player-permission-level','member'))
        return 'OP' if role=='operator' else 'Allow'

    def snapshot(self):
        records=self.persisted();before=json.dumps(read_json(self.registry,{}),sort_keys=True)
        for row in self.control.rows.values():
            if row['edition']=='java': self._scan_java(records,row)
            saved=read_json(self._directory(row)/'Players.json',{})
            for p in saved.values():
                self._remember(records,p['edition'],p.get('id'),p.get('name'),row['name'] if row['name'] in p.get('worlds',[]) else None,p.get('last_seen'))
            for edition in ('java','bedrock'):
                if edition=='java' and row['edition']!='java': continue
                policy=self._policy(row,edition)
                for pending in policy.get('pending',{}).values(): self._remember(records,edition,None,pending['name'])
                for entries in policy['lists'].values():
                    for p in entries: self._remember(records,edition,_key(edition,p),p.get('name'))
        self.observe(records)
        if json.dumps(records,sort_keys=True)!=before: write_json(self.registry,records)
        c=self.control;row=c.rows.get(c.selected);settings={}
        for edition in ('java','bedrock'):
            settings[edition]=self._settings(row,edition) if row and (edition=='bedrock' or row['edition']=='java') else None
        states={'java':c.java_status(),'bedrock':c.bedrock_status()}
        pending_bedrock=self._policy(row,'bedrock')['pending'] if row else {}
        out=[]
        for token,p in records.items():
            if p.get('hidden_from_inventory'): continue
            edition=p['edition'];state=states[edition]
            if p.get('id') and token!=edition+':'+identity(edition,p['id']): continue
            online=token in self.online.get(edition,set()) if state=='running' and getattr(c,edition+'_key')==c.selected else False
            pending=(pending_bedrock.get((p.get('name') or '').casefold()) if edition=='bedrock' else None)
            if pending and p.get('id') and sum(1 for other in records.values() if other.get('edition')=='bedrock' and other.get('id') and (other.get('name') or '').casefold()==pending['name'].casefold())>1: pending=None
            out.append({**p,'key':token,'permission':pending['permission'] if pending else self._permission(p,settings[edition]),'pending_permission':pending['permission'] if pending else None,'online':online})
        return {'world':c.selected,'players':sorted(out,key=lambda p:((p.get('name') or p.get('id') or '').casefold(),p['edition'])),
                'bedrock_allowlist':bool(settings['bedrock'] and settings['bedrock'][1].get('allow-list','false').lower()=='true'),
                'java_allowlist':bool(settings['java'] and settings['java'][1].get('white-list','false').lower()=='true'),
                'states':states}

    def _resolve(self, records, edition, name):
        # Existing hosted identities can be selected without an external service.
        # Never infer a new ID from a name or merge multiple distinct IDs.
        known=[r for r in records.values() if r.get('edition')==edition and
               identity(edition,r.get('id')) and (r.get('name') or '').casefold()==name.casefold()]
        if len(known)==1: return known[0]['id'],known[0]['name'],None
        try: key,actual=lookup(edition,name)
        except LookupUnavailable as e: return None,name,str(e)
        return key,actual,None if key else 'Account not found; check the exact '+('Java username' if edition=='java' else 'Xbox gamertag')+'.'

    def _save_resolution(self, records, edition, name, key, actual, error):
        token=self._remember(records,edition,key,actual)
        if error: records[token]['lookup_error']=error
        write_json(self.registry,records)
        pending=edition+':name:'+name.casefold()
        # Do not resurrect the unresolved duplicate from a world-local copy.
        for row in self.control.rows.values():
            path=self._directory(row)/'Players.json'; saved=read_json(path,{})
            if row['id']!=self.control.selected and pending not in saved: continue
            if key: saved.pop(pending,None)
            saved[token]=records[token];write_json(path,saved)
        return token

    def add(self, edition, name):
        if edition not in ('java','bedrock') or not valid_name(edition,name): raise ValueError('Enter a valid Minecraft player name')
        records=self.persisted()
        if edition=='bedrock':
            known=[r for r in records.values() if r.get('edition')==edition and identity(edition,r.get('id')) and (r.get('name') or '').casefold()==name.casefold()]
            if len(known)>1: raise ValueError('Multiple known XUIDs for this gamertag; select the exact existing player')
            key,actual,error=(known[0]['id'],known[0]['name'],None) if known else (None,name,None)
        else: key,actual,error=self._resolve(records,edition,name)
        token=self._save_resolution(records,edition,name,key,actual,error)
        if records[token].pop('hidden_from_inventory',None): write_json(self.registry,records)
        if edition=='bedrock':
            row=self.control.rows.get(self.control.selected)
            if row:
                policy=self._policy(row,edition)
                # Add is registration, not an implicit permission escalation or
                # override of an existing explicit policy. New names get Allow.
                existing=actual.casefold() in policy['pending'] or any(_matches(edition,r,key,actual) for r in policy['lists']['allowlist.json']+policy['lists']['permissions.json'])
                if not existing: self._change_bedrock(row,records[token],'Allow')
            return {'key':token,'resolved':bool(key),'lookup_error':records[token].get('lookup_error'),'message':'Player saved. '+('XUID known.' if key else 'Gamertag usable now; XUID will be learned on authenticated connection.')}
        return {'key':token,'resolved':bool(key),'lookup_error':error,
                'message':('Resolved '+actual+'.' if key else 'Player saved unresolved: '+error)}

    def remove_from_inventory(self, token):
        """Hide an offline entry across scans. Never erase native saves or access policy.

        The marker lives in the existing registry, not a growing backup directory.
        An actual subsequent connection or explicit Add Player restores visibility.
        """
        if not isinstance(token,str): raise ValueError('Player key required')
        records=self.persisted()
        if any(getattr(self.control,e+'_status')()=='running' for e in ('java','bedrock')): self.observe(records)
        p=records.get(token)
        if not p: raise ValueError('Unknown player; refresh Players')
        edition=p['edition']; c=self.control
        if getattr(c,edition+'_status')()=='running':
            online=self.online.get(edition,set())
            if token in online or (not p.get('id') and any(
                    (records.get(t,{}).get('name') or '').casefold()==(p.get('name') or '').casefold()
                    for t in online)):
                raise RuntimeError('Disconnect this player before removing the record')
        p['hidden_from_inventory']=True
        write_json(self.registry,records)
        return {'message':'Removed from Players list. Existing access permissions and saved gameplay are unchanged.'}

    def manual_xuid(self,token,value):
        row=self.control.world()
        if not isinstance(token,str): raise ValueError('Player key required')
        records=self.persisted(); p=records.get(token)
        key=identity('bedrock',value)
        if not p or p['edition']!='bedrock' or (p.get('id') and p['id']!=key) or not key or not valid_name('bedrock',p.get('name')):
            raise ValueError('Enter a valid Xbox XUID for an unresolved Bedrock player')
        name=p['name'];existing=records.get('bedrock:'+key)
        if existing and existing.get('name') and existing['name'].casefold()!=name.casefold():
            raise ValueError('XUID belongs to a different known gamertag')
        token=self._save_resolution(records,'bedrock',name,key,name,None)
        records[token]['confirmed_name']=name
        records[token]['confirmation']='administrator'
        write_json(self.registry,records)
        self.reconcile_pending(row,live=self._live_bedrock(row))
        return {'key':token,'resolved':True,'message':'XUID saved for '+name+'.'}

    def _authenticated_bedrock(self):
        path=safe(self.control.manager.run_root/'server.properties')
        # Do not automatically grant OP on offline-mode or unknown settings.
        return path.is_file() and _assignments(path.read_text('utf-8')).get('online-mode','true').lower()=='true'

    def _live_bedrock(self,row):
        c=self.control
        return c.bedrock_key==row['id'] and c.bedrock_status()=='running'

    def _change_bedrock(self,row,p,permission):
        c=self.control; key=p.get('id'); name=p['name']; edition='bedrock'
        if key and identity(edition,key)!=key: raise ValueError('Invalid player ID')
        state=c.bedrock_status(); live=self._live_bedrock(row)
        if state not in ('running','stopped') or state=='running' and not c.bedrock_key:
            raise RuntimeError('Stop the external or transitioning Bedrock server first')
        if live: self.capture(row,edition)
        policy=self._policy(row,edition)
        if permission=='Disallow' and not policy['enabled']:
            raise RuntimeError('Enable this world’s Bedrock allowlist first. Only listed players will be able to join.')
        previous=json.loads(json.dumps(policy)); lists=policy['lists']
        if not key:
            # A name-only entry must never overwrite an independently known XUID.
            if any(_key(edition,r) and str(r.get('name','')).casefold()==name.casefold() for r in lists['allowlist.json']):
                raise ValueError('This gamertag already has a known XUID; refresh Players')
            policy['pending'][name.casefold()]={'name':name,'permission':permission}
        else: policy['pending'].pop(name.casefold(),None)
        native={'name':name,**({'xuid':key} if key else {})}
        prior=next((x for x in lists['allowlist.json'] if _matches(edition,x,key,name)),{})
        allow=_set_record(lists['allowlist.json'],edition,key,name,{**native,'ignoresPlayerLimit':bool(prior.get('ignoresPlayerLimit',False))} if permission!='Disallow' else None)
        changes={'allowlist.json':allow}
        if key: changes['permissions.json']=_set_record(lists['permissions.json'],edition,key,name,{'xuid':key,'permission':'operator' if permission=='OP' else 'member'})
        policy['lists']={**lists,**changes};self._save(row,edition,policy)
        if live:
            try:
                self._write_native(c.manager.run_root,changes)
                if key: c.manager.console_command('permission reload')
                c.manager.console_command('allowlist reload')
            except BaseException:
                self._save(row,edition,previous)
                self._write_native(c.manager.run_root,{k:previous['lists'][k] for k in changes})
                raise
            if permission=='Disallow' and key and edition+':'+key in self.online.get(edition,set()): c.manager.console_command('kick "'+name+'"')
        return {'message':'Saved Bedrock '+permission+' for '+name+(' (OP pending authenticated XUID).' if not key and permission=='OP' else '.')} 

    def reconcile_pending(self,row,*,live):
        policy=self._policy(row,'bedrock')
        if not policy['pending']: return
        records=self.persisted()
        for pending in list(policy['pending'].values()):
            name=pending['name']
            known=[p for p in records.values() if p.get('edition')=='bedrock' and identity('bedrock',p.get('id')) and (p.get('name') or '').casefold()==name.casefold()]
            if len(known)!=1 or (known[0].get('confirmed_name') or '').casefold()!=name.casefold(): continue
            if pending['permission']=='Disallow' and not policy['enabled']: continue
            # On launch the old server is stopped. On observation verify the
            # active world before changing its native access files.
            if live and not self._live_bedrock(row): return
            self._change_bedrock(row,known[0],pending['permission'])

    def tick(self):
        c=self.control
        if not c.bedrock_key or c.bedrock_status()!='running': return
        self.observe()
        row=c.rows.get(c.bedrock_key)
        if row: self.reconcile_pending(row,live=True)

    def atlas_cached_profile(self, uuid):
        """Read already verified Java profile information, without fetching or writing.

        The Atlas HTTP caller separately verifies that the UUID belongs to its world.
        """
        if identity('java',uuid)!=uuid: raise ValueError('Invalid Atlas player UUID')
        saved=self.persisted().get('java:'+uuid,{})
        folder=self.root/'PlayerProfiles'/'java'
        record=read_json(folder/(uuid+'.json'),{})
        if not isinstance(record,dict): raise ValueError('Invalid cached profile')
        name=record.get('name') or saved.get('name')
        png=safe(folder/(uuid+'.png'))
        skin=None
        if record.get('skin') and png.is_file() and 33<=png.stat().st_size<=512*1024:
            raw=png.read_bytes()
            if raw[:8]==b'\x89PNG\r\n\x1a\n' and raw[12:16]==b'IHDR': skin=raw
        return (name if valid_name('java',name) else None),skin

    def profile(self, token, refresh=False):
        if not isinstance(token,str): raise ValueError('Player key required')
        records=self.persisted();p=records.get(token)
        if p is None: raise ValueError('Unknown player; refresh the inventory')
        edition,key=p['edition'],p.get('id')
        if not key:
            if not refresh: return {'key':token,'skin':None,'name':p.get('name'),'lookup_error':p.get('lookup_error')}
            key,name,error=self._resolve(records,edition,p['name'])
            token=self._save_resolution(records,edition,p['name'],key,name,error)
            if not key: return {'key':token,'skin':None,'name':name,'lookup_error':error,'resolved':False}
            p=records[token]
        if identity(edition,key)!=key: raise ValueError('Invalid saved player ID')
        folder=self.root/'PlayerProfiles'/edition;cache=folder/(key+'.json');png=folder/(key+'.png')
        doc=read_json(cache,{})
        if not refresh and cache.is_file() and time.time()-cache.stat().st_mtime < (86400 if doc.get('skin') else 900):
            pass
        else:
            try:
                name,texture=texture_profile(edition,key)
                if name:
                    self._remember(records,edition,key,name);write_json(self.registry,records)
                if texture: _atomic_write(safe(png),skin_bytes(texture))
                doc={'name':name or p.get('name'),'skin':bool(texture),'source':'Mojang' if edition=='java' else 'Geyser cached skin'}
                write_json(cache,doc)
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                # Keep last verified cached image if the service is unavailable.
                if not doc: doc={'name':p.get('name'),'skin':False}
                write_json(cache,doc)
        skin=None
        if doc.get('skin') and safe(png).is_file() and png.stat().st_size<=512*1024:
            skin='data:image/png;base64,'+base64.b64encode(png.read_bytes()).decode('ascii')
        return {'key':token,'name':doc.get('name') or p.get('name'),'skin':skin,'source':doc.get('source')}

    def change(self, token, permission):
        if permission not in ('OP','Allow','Disallow'): raise ValueError('Invalid permission')
        if not isinstance(token,str): raise ValueError('Player key required')
        c=self.control;row=c.world();p=self.persisted().get(token)
        if not p or not valid_name(p['edition'],p.get('name')): raise ValueError('Resolve the player identity and name first')
        if p['edition']=='bedrock':
            # Catch up native identities before granting access. A name-only
            # request may have been resolved since this row was rendered.
            if self._live_bedrock(row): self.observe()
            records=self.persisted(); current=records.get(token)
            if current is None and not p.get('id'):
                known=[r for r in records.values() if r.get('edition')=='bedrock' and identity('bedrock',r.get('id')) and
                       (r.get('name') or '').casefold()==p['name'].casefold() and
                       (r.get('confirmed_name') or '').casefold()==p['name'].casefold()]
                if len(known)==1: current=known[0]
            if current is None: raise ValueError('Player identity changed; refresh Players')
            return self._change_bedrock(row,current,permission)
        if not p.get('id'): raise ValueError('Resolve the player identity and name first')
        edition,key,name=p['edition'],p['id'],p['name']
        if identity(edition,key)!=key: raise ValueError('Invalid player ID')
        if edition=='java' and row['edition']!='java': raise ValueError('Select a Java world first')
        state=getattr(c,edition+'_status')()
        if state not in ('running','stopped') or state=='running' and getattr(c,edition+'_key')!=row['id']:
            raise RuntimeError('Stop the external or transitioning server first')
        root,props,lists=self._settings(row,edition); policy=self._policy(row,edition)
        if edition=='java':
            if props.get('online-mode','true').lower()!='true': raise RuntimeError('Offline-mode Java identity is not verified; use native console')
            if state=='running':
                # Java owns its in-memory lists. Resolve the current name to the
                # exact authenticated UUID and use native commands, never edit
                # live ops/bans JSON behind the server's back.
                actual_id,actual_name=lookup(edition,name)
                if actual_id!=key: raise RuntimeError('Cannot verify current Java name; stop Java to edit by UUID')
                commands={'OP':['pardon','whitelist add','op'],'Allow':['pardon','deop','whitelist add'],
                          'Disallow':['deop','whitelist remove','ban']}[permission]
                for command in commands: c.server_command(edition,command+' '+actual_name)
                deadline=time.monotonic()+8
                while time.monotonic()<deadline:
                    current=self._native_settings(row,edition)
                    if self._permission(p,current)==permission:
                        self.capture(row,edition);return {'message':'Java '+permission+' saved for '+name+'.'}
                    time.sleep(.2)
                raise RuntimeError('Java did not confirm all permissions; inspect the live log')
            from lifecycle.world_artifacts import require_closed_java_save
            require_closed_java_save(Path(row['path']))
            native={'uuid':key,'name':name}
            prior_op=next((x for x in lists['ops.json'] if _matches(edition,x,key,name)),{})
            changes={'ops.json':_set_record(lists['ops.json'],edition,key,name,{**native,'level':prior_op.get('level',4),'bypassesPlayerLimit':prior_op.get('bypassesPlayerLimit',False)} if permission=='OP' else None),
                     'whitelist.json':_set_record(lists['whitelist.json'],edition,key,name,native if permission!='Disallow' else None),
                     'banned-players.json':_set_record(lists['banned-players.json'],edition,key,name,{**native,'created':datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S %z'),'source':'CraftMaster','expires':'forever','reason':'Disallowed by administrator'} if permission=='Disallow' else None)}
        previous=policy.copy(); policy['lists']={**policy['lists'],**changes}; self._save(row,edition,policy)
        try: self._write_native(root,changes)
        except BaseException: self._save(row,edition,previous);raise
        return {'message':'Saved '+edition.title()+' '+permission+' for '+name+'.'}
