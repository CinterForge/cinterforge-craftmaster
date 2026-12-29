"""Local publisher for DNS-only world aliases and the public R2 discovery catalog.

Never ship DNS or R2 credentials to the VPS. Registry writes are conditional;
DNS records are managed only when their ownership comment matches this world.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from lifecycle import r2_transport as r2, report_share

PREFIX = 'CinterForgeCraftMaster/Deployments'
REGISTRY = PREFIX + '/deployed_worlds.json'
INDEX = PREFIX + '/index.html'
SCHEMA = 'cinterforge.deployed-worlds.v1'
PUBLIC = 'https://cinterforge.ucreg.io/' + PREFIX + '/'
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


def settings(path, driver):
    raw = json.loads(path.read_text('utf-8')).get('deploymentDns')
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {'zone', 'zoneId', 'apiToken'}:
        raise ValueError('deploymentDns accepts zone, zoneId, apiToken')
    zone = raw.get('zone', 'ucreg.io')
    if not isinstance(zone, str) or not all(LABEL.fullmatch(x) for x in zone.split('.')) or '.' not in zone:
        raise ValueError('Invalid deployment DNS zone')
    storage = driver.cloudflare_config('cinterforge')
    zone_id = raw.get('zoneId') or storage.get('cache_zone_id')
    token = raw.get('apiToken') or storage.get('cache_api_token')
    if not isinstance(zone_id, str) or not re.fullmatch(r'[a-fA-F0-9]{32}', zone_id) or not isinstance(token, str) or not token.strip():
        raise ValueError('deploymentDns requires Cloudflare zoneId and DNS Edit API token')
    return zone, zone_id, token, storage


def slug(name):
    text = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')[:40].rstrip('-') or 'world'


def identity(target, world):
    return hashlib.sha256((target + '\0' + world.casefold()).encode()).hexdigest()[:24]


def dns(settings, method, suffix='', data=None, query=None):
    _, zone_id, token, _ = settings
    url = 'https://api.cloudflare.com/client/v4/zones/' + zone_id + '/dns_records' + suffix
    if query: url += '?' + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, method=method, data=None if data is None else json.dumps(data).encode(),
                                 headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=30) as stream:
            result = json.loads(stream.read(2*1024*1024))
    except urllib.error.HTTPError as exc:
        raise RuntimeError('Cloudflare DNS '+method+' failed: HTTP '+str(exc.code)+'; check DNS permissions') from None
    if not result.get('success'): raise RuntimeError('Cloudflare DNS '+method+' failed')
    if result.get('result_info', {}).get('total_pages', 1) > 1:
        raise RuntimeError('Too many DNS records for exact alias')
    return result['result']


def records(settings, hostname):
    return dns(settings, 'GET', query={'name.exact': hostname, 'per_page': 100})


def owned(record, marker, ip):
    return record.get('type') == 'A' and record.get('comment') == marker and record.get('content') == ip and record.get('proxied') is False


def ensure_alias(settings, target, world, ip, existing=None, preferred=None):
    zone = settings[0]; key = identity(target, world); marker = 'CinterForge deployment '+key
    base = slug(world)
    names = [existing['hostname']] if existing else ([preferred] if preferred else [base+'.'+zone, base+'-'+key[:8]+'.'+zone])
    for hostname in names:
        if not hostname.endswith('.'+zone) or not LABEL.fullmatch(hostname.removesuffix('.'+zone)):
            raise ValueError('Deployment alias must be a single URL-friendly label in '+zone)
        found = records(settings, hostname)
        if found:
            if len(found)==1 and owned(found[0], marker, ip):
                return hostname, found[0]['id']
            continue
        record = dns(settings, 'POST', data={'type':'A','name':hostname,'content':ip,'proxied':False,'ttl':60,'comment':marker})
        if not owned(record, marker, ip) or record.get('name') != hostname:
            raise RuntimeError('DNS creation did not return the requested record')
        return hostname, record['id']
    raise RuntimeError('Deployment DNS name collision; existing records were not modified')


def load(settings):
    cfg = settings[3]
    try:
        _, headers, data = r2._request(cfg, 'GET', key=REGISTRY)
    except RuntimeError as exc:
        if 'failed: HTTP 404:' in str(exc): return {'schema':SCHEMA,'worlds':[]}, None
        raise
    doc = json.loads(data)
    if doc.get('schema') != SCHEMA or not isinstance(doc.get('worlds'),list):
        raise RuntimeError('Invalid deployed worlds registry; refusing to overwrite')
    ids = [row.get('id') for row in doc['worlds']]
    if len(ids)!=len(set(ids)) or any(not isinstance(x,str) or not re.fullmatch(r'[a-f0-9]{24}',x) for x in ids):
        raise RuntimeError('Invalid deployed worlds identities')
    etag = next((v for k,v in headers.items() if k.lower()=='etag'),None)
    if not etag: raise RuntimeError('Registry has no ETag; cannot safely update')
    return doc, etag


def put(settings,key,body,ctype,condition=None):
    headers={'Content-Type':ctype,'Cache-Control':'no-cache, max-age=0'}
    if condition: headers.update(condition)
    r2._request(settings[3],'PUT',key=key,body=body,headers=headers)


def save(settings,doc,etag):
    doc['worlds'].sort(key=lambda row:(row['name'].casefold(),row['id']))
    put(settings,REGISTRY,(json.dumps(doc,indent=2,ensure_ascii=False)+'\n').encode(),'application/json',
        {'If-Match':etag} if etag else {'If-None-Match':'*'})


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc or urllib.parse.urlsplit(newurl).scheme != 'http':
            raise RuntimeError('Unexpected remote thumbnail redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch(host,path,limit):
    if not path.startswith('/') or path.startswith('//') or '\\' in path: raise ValueError('Invalid report route')
    opener=urllib.request.build_opener(SameHostRedirect())
    with opener.open('http://'+host+':20330'+path,timeout=30) as stream:
        data=stream.read(limit+1)
    if len(data)>limit: raise RuntimeError('Oversized hosted report or thumbnail')
    return data


def publish(driver,cfg,target,worlds,config,*,fetcher=None):
    if not worlds: return
    ip=str(ipaddress.IPv4Address(cfg['host']))
    read=fetcher or fetch
    report=json.loads(read(ip,'/api/bedrock/report',4*1024**2))
    available=report['java_worlds']
    first=None
    # Capture the current (or first available) card once, regardless of how many aliases share
    # this report. Do not convert a world or put Cloudflare credentials on VPS.
    preview=None; capture_attempted=False
    aliases=[]
    for world in worlds:
        matches=[x for x in available if world.casefold() in (x['name'].casefold(),x['command_name'].casefold())]
        if len(matches)!=1: raise RuntimeError('World not uniquely available in deployed report: '+world)
        row=matches[0]; name=row['name']; key=identity(target,name)
        first=row; preview=None; capture_attempted=False
        doc,etag=load(config); previous=next((x for x in doc['worlds'] if x['id']==key),None)
        if previous and previous.get('ip')!=ip: raise RuntimeError('Existing deployment uses a different IP; unpublish it first')
        preferred=cfg['publicHost'] if (cfg['publicHost'].endswith('.'+config[0]) and (cfg['publicHost']==slug(name)+'.'+config[0] or (len(cfg['worlds'])==1 and cfg['worlds'][0].casefold()==world.casefold()))) else None
        if preferred and previous and previous['hostname']!=preferred: raise RuntimeError('Unpublish the old alias before changing publicHost')
        hostname,record_id=ensure_alias(config,target,name,ip,previous,preferred)
        base='http://'+hostname+':20330'
        if first and not capture_attempted:
            capture_attempted=True
            try:
                icon=read(ip,'/api/bedrock/world/icon?id='+urllib.parse.quote(first['id'],safe=''),8*1024**2) if first.get('thumbnail') else b''
                preview=report_share.capture(driver,{'java_worlds':[row],'worlds':[],'selected':row['id']},icon)
                versioned='report-cards/'+hashlib.sha256(preview).hexdigest()+'.png'
                driver.say('Uploading server preview card: '+str(len(preview))+' bytes')
                put(config,PREFIX+'/'+versioned,preview,'image/png')
                put(config,PREFIX+'/'+report_share.card_key(ip),preview,'image/png')
            except (OSError, RuntimeError, ValueError) as exc:
                driver.say('Report card preview not refreshed: '+str(exc))
                preview=None
        atlas=row.get('public_atlas_url')
        if not isinstance(atlas,str) or not atlas.startswith('/published/') or atlas.startswith('//') or '\\' in atlas: atlas=None
        thumb=None
        if row.get('thumbnail'):
            data=None
            # Prefer the actual generated Atlas preview to the small save icon.
            if row.get('atlas_url') and re.fullmatch(r'[a-f0-9]{24}',row['id']):
                part=urllib.parse.quote(name,safe='')
                try: data=read(ip,'/atlas/'+row['id']+'/Worlds/'+part+'/'+part+'.png',8*1024**2)
                except urllib.error.HTTPError as exc:
                    if exc.code!=404: raise
            if data is None: data=read(ip,'/api/bedrock/world/icon?id='+urllib.parse.quote(row['id'],safe=''),8*1024**2)
            ext,ctype=('.png','image/png') if data.startswith(b'\x89PNG\r\n\x1a\n') else ('.jpg','image/jpeg') if data.startswith(b'\xff\xd8\xff') else (None,None)
            if not ext: raise RuntimeError('Invalid hosted thumbnail format')
            thumb='thumbs/'+key+'-'+hashlib.sha256(data).hexdigest()[:16]+ext
            put(config,PREFIX+'/'+thumb,data,ctype)
        entry={'id':key,'name':name,'target':target,'ip':ip,'hostname':hostname,'dnsRecordId':record_id,
               'reportUrl':base+'/','atlasUrl':base+atlas if atlas else None,'thumbnail':thumb,
               'javaAddress':hostname+':25565','bedrockAddress':hostname+':19132'}
        if preview is not None:
            share='shares/'+hostname+'.html'
            share_url=PUBLIC+share+'?v='+hashlib.sha256(preview).hexdigest()[:16]
            put(config,PREFIX+'/'+share,report_share.share_page(first,base+'/',share_url,PUBLIC+versioned),'text/html; charset=utf-8')
            entry['shareUrl']=share_url
            driver.say('Discord share: '+share_url)
        elif previous and previous.get('shareUrl'):
            entry['shareUrl']=previous['shareUrl']
        doc['worlds']=[x for x in doc['worlds'] if x['id']!=key]+[entry]
        save(config,doc,etag)
        aliases.append(hostname)
        driver.say('Deployed world listed: '+base+'/')
    publish_index(config)
    driver.say('Deployed worlds: '+PUBLIC)
    return aliases


def unpublish(driver,cfg,target,world,config):
    doc,etag=load(config)
    rows=[row for row in doc['worlds'] if row['target']==target and (world is None or row['name'].casefold()==world.casefold())]
    if not rows: driver.say('No matching registered world'); return
    for row in rows:
        if row['ip']!=str(ipaddress.IPv4Address(cfg['host'])): raise RuntimeError('Deployment IP differs from registered world')
        marker='CinterForge deployment '+identity(target,row['name'])
        found=records(config,row['hostname'])
        if found:
            if len(found)!=1 or found[0].get('id')!=row['dnsRecordId'] or not owned(found[0],marker,row['ip']):
                raise RuntimeError('DNS record ownership changed; refusing to delete')
            dns(config,'DELETE','/'+row['dnsRecordId'])
        if isinstance(row.get('shareUrl'),str) and row['shareUrl'].split('?',1)[0] == PUBLIC+'shares/'+row['hostname']+'.html':
            r2._request(config[3],'DELETE',key=PREFIX+'/shares/'+row['hostname']+'.html')
        driver.say('Removed DNS alias '+row['hostname']+'; VPS/world unchanged')
    ids={row['id'] for row in rows};doc['worlds']=[row for row in doc['worlds'] if row['id'] not in ids]
    save(config,doc,etag);publish_index(config)


def public_server_ip(value):
    """Only literal, globally routable IPv4 addresses from the public registry."""
    try:
        address=ipaddress.IPv4Address(value) if isinstance(value,str) else None
        return str(address) if address and address.is_global and not address.is_multicast and not address.is_reserved else None
    except ValueError:
        return None


def public_worlds():
    """Read the same public deployment registry used by the published index.

    Return only visitor-facing fields. Registry presence is publication, not
    game availability, account ownership, or an administrative grant.
    """
    import http.client
    url=urllib.parse.urlsplit(PUBLIC+'deployed_worlds.json')
    connection=http.client.HTTPSConnection(url.hostname,timeout=8)
    try:
        connection.request('GET',url.path,headers={'Accept':'application/json','Cache-Control':'no-cache',
                                                  'User-Agent':'CinterForgeCraftMaster/0.2'})
        response=connection.getresponse()
        if response.status!=200: raise RuntimeError('Deployment catalog HTTP '+str(response.status))
        raw=response.read(4*1024**2+1)
    except http.client.HTTPException:
        raise RuntimeError('Deployment catalog response unavailable') from None
    finally:
        connection.close()
    if len(raw)>4*1024**2: raise RuntimeError('Oversized deployment catalog')
    doc=json.loads(raw)
    if not isinstance(doc,dict) or doc.get('schema')!=SCHEMA or not isinstance(doc.get('worlds'),list):
        raise ValueError('Invalid deployed worlds registry')
    result={}
    for row in doc['worlds']:
        if not isinstance(row,dict): raise ValueError('Invalid deployed world')
        key, name, host = (row.get(k) for k in ('id','name','hostname'))
        if (not isinstance(key,str) or not re.fullmatch(r'[a-f0-9]{24}',key) or key in result or
                not isinstance(name,str) or not name.strip() or len(name)>255 or
                not isinstance(host,str) or not host.endswith('.ucreg.io') or
                not LABEL.fullmatch(host.removesuffix('.ucreg.io'))):
            # This client currently only accepts the operator's published UCReg aliases.
            # A different DNS zone is not an arbitrary user-supplied network target.
            if isinstance(host,str) and not host.endswith('.ucreg.io'): continue
            raise ValueError('Invalid deployed world identity')
        ip=public_server_ip(row.get('ip'))
        public_base='http://'+host+':20330'
        atlas=row.get('atlasUrl')
        if (not isinstance(atlas,str) or not atlas.startswith(public_base+'/published/') or
                '\\' in atlas or any(ord(ch)<32 for ch in atlas)):
            atlas=None
        atlas='http://'+ip+':20330'+urllib.parse.urlsplit(atlas).path if ip and atlas else None
        thumbnail=row.get('thumbnail')
        if not isinstance(thumbnail,str) or not re.fullmatch(r'thumbs/[a-f0-9]{24}-[a-f0-9]{16}\.(?:png|jpg)',thumbnail):
            thumbnail=None
        result[key]={'id':key,'name':name,'hostname':host,'published':True,
                     'registry_target':row.get('target'),'registry_ip':ip,'server_ip':ip,
                     'map_url':atlas,'thumbnail_url':PUBLIC+thumbnail if thumbnail else None,
                     'java_address':ip+':25565' if ip else None,'bedrock_address':ip+':19132' if ip else None}
    return result


def public_view(row):
    """Resolve the current public Atlas from the existing hosted World Card.

    Older deployment records may have no exported snapshot URL even when the
    current public Atlas is available. Do not use a private inventory or guess
    a save path; check the hosted card's world name and its scoped map route.
    """
    import http.client
    from html.parser import HTMLParser

    ip=public_server_ip(row.get('server_ip'))
    unknown={'status':'unknown','java':False,'bedrock':False}
    if not ip:
        return {'site_url':None,'map_url':None,**unknown}
    base='http://'+ip+':20330'

    class WorldCard(HTMLParser):
        def __init__(self):
            super().__init__(); self.cards=[]
        def handle_starttag(self, tag, attrs):
            attrs=dict(attrs)
            if tag=='article' and attrs.get('id')=='world-card' and 'data-world' in attrs:
                self.cards.append(attrs['data-world'])

    def scoped_map(value):
        if not isinstance(value,str) or not value.startswith('/') or value.startswith('//'):
            return False
        try:
            parts=urllib.parse.urlsplit(value)
            path=urllib.parse.unquote(parts.path)
            if (parts.scheme or parts.netloc or parts.query or parts.fragment or '\\' in path or
                    any(ord(ch)<32 for ch in path) or any(x in ('.','..') for x in path.split('/'))):
                return False
            return bool(re.fullmatch(r'/atlas/[a-f0-9]{24}/(?:live/|Worlds/[^/]+/[^/]+\.htm)',path) or
                        re.fullmatch(r'/published/[^/]+/Output/[^/]+\.htm',path))
        except ValueError:
            return False

    # This is the same public World Card the hosting service already serves.
    # Never follow redirects or use domain resolution, credentials, or the
    # private administration API for direct visitor connections.
    fallback=row.get('map_url')
    if not isinstance(fallback,str) or not fallback.startswith(base+'/') or not scoped_map(fallback[len(base):]):
        fallback=None
    result={'site_url':base+'/','map_url':fallback,**unknown}
    connection=http.client.HTTPConnection(ip,port=20330,timeout=3)
    try:
        connection.request('GET','/',headers={'Accept':'text/html','Cache-Control':'no-cache'})
        response=connection.getresponse()
        if response.status!=200: return result
        raw=response.read(262145)
        if len(raw)>262144: return result
        card=WorldCard(); card.feed(raw.decode('utf-8'))
        if len(card.cards)!=1: return result
        data=json.loads(card.cards[0])
        if not isinstance(data,dict) or not isinstance(data.get('name'),str): return result
        if data['name']!=row['name']:
            return {**result,'status':'inactive'}
        if scoped_map(data.get('map')):
            result['map_url']=base+data['map']
        if all(isinstance(data.get(edition),dict) and type(data[edition].get('online')) is bool
               for edition in ('java','bedrock')):
            result.update({edition:data[edition]['online'] for edition in ('java','bedrock')})
            result['status']='live' if result['java'] or result['bedrock'] else 'stopped'
        return result
    except (OSError,ValueError,http.client.HTTPException):
        return result
    finally:
        connection.close()


def publish_index(config):
    from pathlib import Path
    html=Path(__file__).resolve().parents[1]/'data/DeployedWorlds.htm'
    put(config,INDEX,html.read_bytes(),'text/html; charset=utf-8')
