"""Native server.properties access for the existing CraftMaster management owner.
No shell, new config store or world writes. Use the stopped-server lock in
CraftMasterManagement.action for both snapshots and updates.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
from data import CinterForgeJava as java
from data.CinterForgeBedrockProperties import BedrockProperties, _atomic_write


JAVA_MANAGED = {'level-name': 'Selected world; change it in Worlds.',
                'resource-pack': 'Published by the CraftMaster Essentials pack service.',
                'resource-pack-sha1': 'Generated from the actual Essentials pack.',
                'resource-pack-id': 'Generated from the actual Essentials pack.',
                'require-resource-pack': 'Required by CraftMaster Essentials.'}
BEDROCK_MANAGED = {'level-name': 'Selected world; change it in Worlds.',
                   'allow-cheats': 'CraftMaster always enables cheats.',
                   'content-log-console-output-enabled': 'Required for the CraftMaster server console.'}
DEPLOY_MANAGED = {'bedrock': {'server-port': 'Deployment listener and firewall (19132).',
                              'server-ip': 'Deployment network bind.',
                              'transport': 'Deployment NetherNet transport.'},
                  'java': {'server-port': 'Deployment listener and firewall (25565).',
                           'server-ip': 'Deployment network bind.'}}
KEY = re.compile(r'[A-Za-z][A-Za-z0-9_.-]*\Z')


def _safe(path):
    path=Path(path)
    if any(p.is_symlink() for p in (path,*path.parents)) or (path.exists() and not path.is_file()):
        raise RuntimeError('Unsafe server properties path')
    return path


def _secret(key):
    return bool(re.search(r'password|secret|token|private[-_.]?key',key,re.I))


def _revision(rows, identity):
    # Include raw saved values in the revision, not in a returned secret field.
    return hashlib.sha256(json.dumps([identity,rows],sort_keys=True,ensure_ascii=True).encode()).hexdigest()


def _unescape(value):
    def sub(m):
        v=m.group(1)
        return chr(int(v[1:],16)) if v.startswith('u') and len(v)==5 else {'t':'\t','r':'\r','n':'\n','f':'\f'}.get(v,v)
    return re.sub(r'\\(u[0-9a-fA-F]{4}|.)',sub,value)


def _escape(value):
    # java.util.Properties stores escaped values. Preserve leading whitespace,
    # colons, equals signs, backslashes and non-ASCII characters faithfully.
    result=[]
    for index,ch in enumerate(value):
        if ch in '\\:=#!' or (ch==' ' and index==0): result.append('\\'+ch)
        elif ord(ch)>126:
            raw=ch.encode('utf-16-be',errors='surrogatepass')
            result.extend('\\u'+raw[i:i+2].hex() for i in range(0,len(raw),2))
        else: result.append(ch)
    return ''.join(result)


def _java_lines(text):
    """Yield native logical assignments and their exact original lines."""
    lines=text.splitlines(keepends=True); i=0
    while i<len(lines):
        physical=[lines[i]]; line=lines[i].rstrip('\r\n'); i+=1
        if not line.lstrip().startswith(('#','!')):
            while (len(line)-len(line.rstrip('\\')))%2 and i<len(lines):
                physical.append(lines[i]); line=line[:-1]+lines[i].rstrip('\r\n').lstrip(' \t\f'); i+=1
        stripped=line.lstrip(' \t\f')
        m=re.fullmatch(r'((?:\\.|[^\\\s:=])+)(?:[ \t\f]*[:=]?[ \t\f]*)(.*)',stripped) if stripped and not stripped.startswith(('#','!')) else None
        if m:
            key=_unescape(m.group(1)); value=_unescape(m.group(2))
            yield key,value,''.join(physical)
        else: yield None,None,''.join(physical)


def _read_java(path):
    path=_safe(path)
    if not path.is_file(): return ''
    # Mojang uses Java Properties' ISO-8859-1 stream encoding (unicode escapes).
    return path.read_bytes().decode('latin-1')


def _java_merge(text, updates):
    lines=[]; seen=set()
    for key,value,raw in _java_lines(text):
        if key in updates:
            if key not in seen: lines.append(_escape(key)+'='+_escape(updates[key])+'\n'); seen.add(key)
        else: lines.append(raw)
    for key,value in updates.items():
        if key not in seen:
            if lines and not lines[-1].endswith(('\n','\r')): lines.append('\n')
            lines.append(_escape(key)+'='+_escape(value)+'\n')
    return ''.join(lines)


def _validate_java(key,value,old):
    if old.casefold() in ('true','false'):
        if value.casefold() not in ('true','false'): raise ValueError(key+' requires true or false')
        value=value.casefold()
    if key in ('server-port','query.port','rcon.port','management-server-port'):
        if not value.isdecimal() or not (0 if key=='management-server-port' else 1)<=int(value)<=65535:
            raise ValueError(key+' requires a valid port')
    if key in ('max-players','view-distance','simulation-distance') and (not value.isdecimal() or int(value)<1):
        raise ValueError(key+' requires a positive integer')
    if key in ('gamemode','difficulty'):
        allowed={'gamemode':('survival','creative','adventure','spectator'), 'difficulty':('peaceful','easy','normal','hard')}[key]
        if value not in allowed: raise ValueError(key+' requires '+', '.join(allowed))
    return value


class Editor:
    def __init__(self, edition, *, world, java_root, manager, deployed=False, players=None):
        if edition not in ('java','bedrock'): raise ValueError('Invalid server edition')
        self.edition=edition; self.world=world; self.manager=manager; self.players=players
        self.managed=dict(JAVA_MANAGED if edition=='java' else BEDROCK_MANAGED)
        if deployed: self.managed.update(DEPLOY_MANAGED[edition])
        if edition=='java':
            if world['edition']!='java': raise ValueError('Select a Java world to inspect Java properties')
            self.path=java.hosting_directory(java_root,Path(world['path']))/'server.properties'
        else:
            self.props=BedrockProperties(manager.run_root,manager.run_root,manager.package)
            for path in (self.props.path,self.props.run,self.props.package): _safe(path)

    def rows(self):
        if self.edition=='java':
            self.text=_read_java(self.path)
            values=java.hosting_properties_defaults()
            values.update({k:v for k,v,_ in _java_lines(self.text) if k is not None})
            values['level-name']=Path(self.world['path']).name
            if self.players: values['white-list']=str(self.players._policy(self.world,'java')['enabled']).lower()
            return [{'name':k,'value':v,'description':'','allowed':''} for k,v in sorted(values.items())]
        rows=[r for r in self.props.snapshot(selected=self.world['name']) if r['scope']=='server.properties']
        # Show runtime-enforced values, not misleading overridden defaults.
        forced={'allow-cheats':'true','content-log-console-output-enabled':'true'}
        if 'transport' in self.managed: forced.update({'transport':'nethernet','server-ip':'','server-port':'19132'})
        if self.players:
            policy=self.players._policy(self.world,'bedrock')
            forced.update({'allow-list':str(policy['enabled']).lower(),'default-player-permission-level':policy['default_role']})
        by_name={r['name']:r for r in rows}
        for key,value in forced.items():
            row=by_name.setdefault(key,{'name':key,'description':'','allowed':''});row['value']=value
        return sorted(by_name.values(),key=lambda r:r['name'])

    def snapshot(self):
        rows=self.rows(); rev=_revision(rows,self.world['id'])
        public=[]
        for row in rows:
            k=row['name']; secret=_secret(k); managed=self.managed.get(k) or ('' if KEY.fullmatch(k) else 'Native key syntax not editable here.')
            public.append({'name':k,'value':'' if secret else row['value'],'secret':secret,
                           'secret_set':secret and bool(row['value']), 'editable':not managed,
                           'description':managed or row.get('description',''),'allowed':row.get('allowed','')})
        return {'edition':self.edition,'world':self.world['id'],'revision':rev,'properties':public,
                'native_catalog':('max-players' in {k for k,_,_ in _java_lines(self.text)}) if self.edition=='java' else self.props.package.is_file()}

    def update(self, changes, revision):
        rows=self.rows()
        if revision!=_revision(rows,self.world['id']): raise RuntimeError('Saved properties changed; use Load before editing again')
        if not isinstance(changes,dict) or len(changes)>len(rows): raise ValueError('Invalid property changes')
        values={r['name']:r['value'] for r in rows}; checked={}
        for key,value in changes.items():
            if key not in values or key in self.managed or not KEY.fullmatch(key): raise ValueError('Property is not editable: '+str(key))
            if not isinstance(value,str) or len(value)>4096 or any(ord(c)<32 or ord(c)==127 for c in value): raise ValueError('Invalid single-line value for '+key)
            checked[key]=_validate_java(key,value,values[key]) if self.edition=='java' else value
        # Store access-related settings with this world, not the shared BDS root.
        access={}
        if self.players:
            from data.CinterForgeBedrockProperties import _validate_server
            for key in (('white-list',) if self.edition=='java' else ('allow-list','default-player-permission-level')):
                if key in checked:
                    value=checked.pop(key)
                    access[key]=_validate_server(key,value,'true or false' if key.endswith('list') else '')
        if checked:
            if self.edition=='java':
                # Before native first start retain CraftMaster's initial settings.
                initial=self.text or _java_merge('',java.hosting_properties_defaults())
                _atomic_write(_safe(self.path),_java_merge(initial,checked).encode('latin-1'))
            else: self.props.set_server_batch(checked)
        if access: self.players.set_access_properties(self.world,self.edition,access)
        return self.snapshot()
