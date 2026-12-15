"""Offline CraftU construction plan from the current Story and Mosaicary sources.

The Java controller streams this single mcfunction in bounded, loaded windows.
Coordinates in the function are absolute; comments delimit loading windows.
No save files are opened or modified by this generator.
"""
from __future__ import annotations
try:
    from data.story_paths import authored_root, authored_member, project_member
except ImportError:
    from story_paths import authored_root, authored_member, project_member

import argparse
from collections import defaultdict, deque
import gzip
import hashlib
import io
import json
import math
import zipfile
import tempfile
import os
from pathlib import Path
import re
import struct

AIR = {'minecraft:air', 'minecraft:cave_air', 'minecraft:void_air', 'minecraft:structure_void'}
TILE = 128  # 8x8 Java chunks, below the 256-ticket server limit
LIMIT = 1_048_576  # temporarily raised in the live controller; restore afterwards
# Bump when the native template/index contract changes incompatibly, not for
# unrelated changes to construction planning, logging or source discovery.
STRUCTURE_FORMAT_VERSION = 1


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def builds_root(runtime_root, builds=None):
    """Resolve one configured shared Builds root, without probing the disk."""
    configured = builds or os.environ.get('CINTER_BUILDS_ROOT')
    if configured:
        return Path(configured).resolve()
    root = Path(runtime_root).resolve()
    # A staged runtime is inside Builds; a repository is its sibling.
    if root.name == 'Builds':
        return root
    for parent in root.parents:
        if parent.name == 'Builds':
            return parent
    return Path(__file__).resolve().parents[2] / 'Builds'


def mosaicary_roots(runtime_root):
    """The fixed asset library root (one result for existing callers)."""
    yield builds_root(runtime_root) / 'Assets' / 'Mosaicary'


def craftu_project(runtime_root, builds=None):
    """Select an explicitly configured project, or the sole authored project."""
    override = os.environ.get('CINTER_WORLD_PROJECT') or os.environ.get('CINTER_CRAFTU_PROJECT')
    if override:
        project = Path(override).resolve()
        if not (authored_member(authored_root(project), 'layout.json')).is_file():
            raise ValueError('Configured CraftU project missing authored layout.json: ' + str(project))
        return project
    projects = authored_projects_root(runtime_root, builds)
    candidates = sorted(project for project in projects.glob('*') if (authored_member(authored_root(project), 'layout.json')).is_file())
    if len(candidates) > 1:
        raise ValueError('Multiple world projects: set CINTER_WORLD_PROJECT to the selected project')
    return candidates[0] if candidates else None


def craftu_content_project(runtime_root, builds=None):
    """Resolve the existing CraftU content owner, not the active Story/world.

    The legacy runtime closure contains CraftU-specific packs and layout data.
    Other authored Stories must not make that shared application input ambiguous.
    Keep the dedicated legacy override and standalone authoring workflows.
    An active world override must not replace the canonical shared pack owner.
    """
    override = os.environ.get('CINTER_CRAFTU_PROJECT')
    if override:
        owner = Path(override).resolve()
        if not (authored_member(authored_root(owner), 'layout.json')).is_file():
            raise ValueError('Configured CraftU project missing authored layout.json: ' + str(owner))
        return owner
    owner = authored_projects_root(runtime_root, builds)/'STORY-CraftMaster-University'
    if (authored_member(authored_root(owner), 'layout.json')).is_file():
        return owner
    return None


LOBBY_PROJECT = 'STORY-Lets-All-Go-to-the-Lobby'


def bundled_lobby(data_root):
    """Resolve the built product’s packaged Lobby, never the authoring tree."""
    project = Path(data_root) / 'Projects' / LOBBY_PROJECT
    if not (authored_member(authored_root(project), 'world.json')).is_file() or not (authored_member(authored_root(project), 'layout.json')).is_file():
        raise RuntimeError('Missing built-in Lobby project: ' + str(project))
    return project


def craftmaster_assets(runtime_root, builds=None):
    """Repository-owned SDK resources; external Assets are unrelated."""
    return Path(__file__).resolve().parent.parent/'RuntimeSDK'


def shared_java_data(runtime_root, builds=None):
    """Source of shared native Java definitions; independent of any Story."""
    owner = Path(__file__).resolve().parent
    data = owner if (owner/'java_object_datapack/pack.mcmeta').is_file() else craftmaster_assets(runtime_root, builds)/'Java'
    for pack in ('java_object_datapack', 'java_object_resources'):
        meta = data/pack/'pack.mcmeta'
        if not meta.is_file() or any(p.is_symlink() for p in (meta, *meta.parents)):
            raise RuntimeError('Missing or linked shared Java pack: ' + str(meta))
    return data


def authored_projects_root(runtime_root, builds=None):
    """One explicit developer Projects collection, otherwise the standard location."""
    configured = os.environ.get('CINTERFORGE_PROJECTS_ROOT')
    root = Path(configured).expanduser() if configured else builds_root(runtime_root, builds)/'InteractiveFiction/Projects'
    if not root.is_absolute() or any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError('Unsafe Projects root: '+str(root))
    return root


def canonical_lobby(runtime_root, builds=None):
    """Build input: the editable Lobby, never a repository or installed seed copy."""
    project = authored_projects_root(runtime_root, builds)/LOBBY_PROJECT
    if (any(p.is_symlink() for p in (project, *project.parents))
            or not (authored_member(authored_root(project), 'world.json')).is_file()
            or not (authored_member(authored_root(project), 'layout.json')).is_file()):
        raise RuntimeError('Missing canonical Lobby project: ' + str(project))
    if json.loads((authored_member(authored_root(project), 'world.json')).read_text('utf-8')).get('story_id') != LOBBY_PROJECT:
        raise ValueError('Canonical Lobby identity mismatch: ' + str(project))
    return project


def story_project(story_id, runtime_root, data_root, projects_root=None):
    """Resolve one exact bound identity. Explicit project selections win.

    A deployed server may operate from its built-in Lobby without an authoring
    folder. Other Stories must have a configured or installed project.
    """
    if not isinstance(story_id, str) or not re.fullmatch(r'STORY-[A-Za-z0-9_-]{1,121}', story_id):
        raise ValueError('Invalid bound Story ID')
    override = os.environ.get('CINTER_WORLD_PROJECT')
    if override:
        project = Path(override).absolute()
        if project.name != story_id:
            raise ValueError('Configured project differs from bound Story: '+story_id)
    elif projects_root is not None:
        project = Path(projects_root).absolute()/story_id
    elif os.environ.get('CINTERFORGE_PROJECTS_ROOT'):
        project = authored_projects_root(runtime_root)/story_id
    elif story_id == LOBBY_PROJECT:
        # The standalone CraftMaster runtime consumes its Build-owned snapshot.
        # Explicit authoring selections remain available through projects_root.
        project = bundled_lobby(data_root)
    else:
        project = builds_root(runtime_root)/'InteractiveFiction/Projects'/story_id
    if (not project.is_dir() or any(p.is_symlink() for p in (project,*project.parents))
            or not (authored_member(authored_root(project), 'world.json')).is_file() or not (authored_member(authored_root(project), 'layout.json')).is_file()):
        raise ValueError('Bound Story project unavailable: '+str(project))
    if json.loads((authored_member(authored_root(project), 'world.json')).read_text(encoding='utf-8')).get('story_id') != story_id:
        raise ValueError('Bound Story identity mismatch: '+str(project))
    return project


def project_content_data(runtime_root, builds=None):
    project = craftu_content_project(runtime_root, builds)
    if project is None:
        raise RuntimeError('Configure the shared CraftU content project under Builds/InteractiveFiction/Projects or set CINTER_CRAFTU_PROJECT')
    return authored_root(project)


def inputs(runtime_root):
    story = craftu_project(runtime_root)
    models = Path(os.environ.get('CINTER_CRAFTU_MODELS') or builds_root(runtime_root) / 'Assets/Mosaicary').resolve()
    if story is None:
        raise ValueError('A world project is required')
    return story, models


class NBT:
    """Read the original Sponge v3 palette and data, retaining NBT number types."""
    def __init__(self, path):
        with gzip.open(path, 'rb') as file:
            raw = file.read(64*1024*1024+1)
        if len(raw) > 64*1024*1024:
            raise ValueError('Oversized schematic: '+str(path))
        self.stream = io.BytesIO(raw)
        self.size = len(raw)
        self.raw_data = {}

    def read(self, n):
        if not 0 <= n <= self.size-self.stream.tell():
            raise ValueError('Truncated schematic NBT')
        return self.stream.read(n)

    def number(self, fmt):
        return struct.unpack('>'+fmt, self.read(struct.calcsize(fmt)))[0]

    def string(self):
        return self.read(self.number('H')).decode('utf-8')

    def value(self, tag, depth=0, capture=False):
        if depth > 64:
            raise ValueError('Schematic NBT nesting too deep')
        if 1 <= tag <= 6:
            return self.number('bhiqfd'[tag-1])
        if tag == 7:
            return self.read(self.number('i'))
        if tag == 8:
            return self.string()
        if tag == 9:
            kind, count = self.number('B'), self.number('i')
            if not 0 <= count <= self.size or (count and not kind):
                raise ValueError('Invalid NBT list')
            result=[]
            for _ in range(count):
                start=self.stream.tell()
                item=self.value(kind,depth+1)
                if capture and kind==10:
                    self.raw_data[id(item)]=raw_fields(self.stream,start)
                result.append(item)
            return result
        if tag == 10:
            result = {}
            while (kind := self.number('B')):
                key = self.string()
                if key in result:
                    raise ValueError('Duplicate NBT key')
                start = self.stream.tell()
                result[key] = self.value(kind,depth+1,capture=kind==9 and key in ('BlockEntities','Entities'))
                if key == "Data" and kind == 10:
                    self.raw_data[id(result[key])] = raw_fields(self.stream, start)
            return result
        if tag in (11,12):
            count = self.number('i')
            fmt = 'i' if tag == 11 else 'q'
            return list(struct.unpack('>'+str(count)+fmt, self.read(count*struct.calcsize(fmt))))
        raise ValueError('Unsupported NBT type '+str(tag))

    def root(self):
        if self.number('B') != 10:
            raise ValueError('Expected compound NBT')
        self.string()
        result = self.value(10)
        if self.stream.tell() != self.size:
            raise ValueError('Trailing schematic NBT')
        return result


def schematic(path):
    reader = NBT(path)
    root = reader.root()
    root = root.get('Schematic', root)
    version=root.get('Version')
    if version==2:
        # Sponge v2 stores the palette and entity payloads at the top level.
        # Preserve typed NBT when adapting to the existing v3 conversion path.
        def adapt(entry):
            fields=reader.raw_data[id(entry)]
            data={k:v for k,v in entry.items() if k not in ('Id','Pos')}
            reader.raw_data[id(data)]={k:v for k,v in fields.items() if k not in ('Id','Pos')}
            return {'Id':entry['Id'],'Pos':entry['Pos'],'Data':data}
        root['Blocks']={'Palette':root['Palette'],'Data':root['BlockData'],
                        'BlockEntities':[adapt(e) for e in root.get('BlockEntities',[])]}
        root['Entities']=[adapt(e) for e in root.get('Entities',[])]
    elif version!=3:
        raise ValueError('Unsupported schematic format (export as Sponge v2 or v3): '+str(path))
    root.setdefault('Offset',[0,0,0])
    w,h,d = (root[k] for k in ('Width','Height','Length'))
    if min(w,h,d) <= 0 or w*h*d > 8_000_000:
        raise ValueError('Invalid schematic size')
    palette = {v:k.removesuffix('{}') for k,v in root['Blocks']['Palette'].items()}
    if len(palette) != len(root['Blocks']['Palette']) or any(not re.fullmatch(r'minecraft:[a-z0-9_]+(?:\[[a-z0-9_=,]+\])?', s) for s in palette.values()):
        raise ValueError('Unexpected schematic block palette')
    values=[]; number=shift=0
    for b in root['Blocks']['Data']:
        number |= (b&127)<<shift
        if b&128:
            shift+=7
            if shift>28: raise ValueError('Invalid schematic palette VarInt')
        else:
            values.append(palette[number]); number=shift=0
    if shift or len(values)!=w*h*d:
        raise ValueError('Schematic block count does not match dimensions')
    root['_raw_data'] = reader.raw_data
    return root, (w,h,d), values


# Java structure template encoding. Retain original typed NBT payload bytes;
# the native Java DataFixer migrates the original schematic DataVersion.
def raw_fields(stream, start):
    end=stream.tell(); stream.seek(start); raw=stream.read(end-start); stream.seek(end)
    # Capture named field boundaries, not a lossy JSON/SNBT conversion.
    reader=object.__new__(NBT); reader.stream=io.BytesIO(raw); reader.size=len(raw); reader.raw_data={}
    fields={}
    while True:
        at=reader.stream.tell(); tag=reader.number('B')
        if not tag: break
        name=reader.string(); reader.value(tag)
        fields[name]=raw[at:reader.stream.tell()]
    return fields


def nstr(text):
    value=text.encode('utf-8'); return struct.pack('>H',len(value))+value


def named(tag,name,payload):
    return bytes([tag])+nstr(name)+payload


def integer(value): return struct.pack('>i',value)


def nlist(tag,values):
    return bytes([tag])+integer(len(values))+b''.join(values)


def compound(*fields): return b''.join(fields)+b'\0'


def intlist(values): return nlist(3,[integer(v) for v in values])


def typed_payload(root, entry, *, entity=False, position=None):
    fields=dict(root['_raw_data'][id(entry['Data'])])
    # World coordinates and entity UUIDs must not leak into reusable templates.
    for k in ('id','x','y','z','UUID','UUIDMost','UUIDLeast','Pos'):
        fields.pop(k,None)
    if entity and position is not None:
        for k,v in zip(('TileX','TileY','TileZ'),position):
            if k in fields: fields[k]=named(3,k,integer(v))
    return compound(named(8,'id',nstr(entry['Id'])),*fields.values())


def fluid(state):
    return state.split('[',1)[0] in ('minecraft:water','minecraft:lava') or 'waterlogged=true' in state


def template_bytes(version,size,cells,entities):
    states=sorted({state for _,state,_ in cells}); palette={state:i for i,state in enumerate(states)}
    def blockstate(state):
        name,_,props=state.partition('[')
        fields=[named(8,'Name',nstr(name))]
        if props:
            fields.append(named(10,'Properties',compound(*(named(8,k,nstr(v)) for k,v in (p.split('=',1) for p in props[:-1].split(','))))))
        return compound(*fields)
    blocks=[compound(named(9,'pos',intlist(pos)),named(3,'state',integer(palette[state])),
                     *([named(10,'nbt',payload)] if payload is not None else [])) for pos,state,payload in cells]
    entity_tags=[compound(named(9,'pos',nlist(6,[struct.pack('>d',v) for v in pos])),
                          named(9,'blockPos',intlist(blockpos)),named(10,'nbt',payload))
                 for pos,blockpos,payload in entities]
    return gzip.compress(named(10,'',compound(named(3,'DataVersion',integer(version)),named(9,'size',intlist(size)),
                        named(9,'palette',nlist(10,[blockstate(s) for s in states])),named(9,'blocks',nlist(10,blocks)),
                        named(9,'entities',nlist(10,entity_tags)))),mtime=0)


def structure_root(models, builds=None):
    if builds is not None:
        return Path(builds)/'Assets'/'Mosaicary'/'Structures'
    if os.environ.get('CINTER_BUILDS_ROOT'):
        return Path(os.environ['CINTER_BUILDS_ROOT']).resolve()/'Assets'/'Mosaicary'/'Structures'
    if models.parent.name == 'Assets':
        return models/'Structures'
    roots = list(mosaicary_roots(Path(__file__)))
    return next((p/'Structures' for p in roots if (p/'Structures'/'Index.json').is_file()),
                Path(__file__).resolve().parents[2]/'Builds'/'Assets'/'Mosaicary'/'Structures')


def read_layout(project, *, resolved=True):
    """Read authoring data or the separately generated runtime geometry manifest."""
    generated = project / 'ResolvedLayout.json'
    if resolved and generated.is_file():
        return json.loads(generated.read_text(encoding='utf-8'))
    layout = json.loads((authored_member(authored_root(project), 'layout.json')).read_text(encoding='utf-8'))
    return normalize_layout(layout)


def is_layout_v2(layout):
    return layout.get('schema') == 'cinterforge.world.layout.v2'


def grid_rows(name, value):
    """Named grids accept ordered rows; retain the original single-row form."""
    if isinstance(value, list):
        for i, row in enumerate(value):
            yield f'{name}/{i}', row
    else:
        yield name, value


def layout_fills(config):
    # Legacy v2 content can still be installed without republishing it.
    return config.get('fills', config.get('regions', {}))


def normalize_layout(layout):
    """Translate authored records to internal construction fields, never write aliases back."""
    if is_layout_v2(layout):
        layout['positions']={group: layout.get(group,{}) for group in ('places','people','things')}
        layout['record_order']={group:list(layout[group]) for group in ('places','people','things')}
        layout['placements']=[]
        for group in ('places','things','grids'):
            records=layout.get(group,{}) if group!='grids' else layout.get('construction',{}).get('grids',{})
            entries = ((key,row) for name,value in records.items() for key,row in grid_rows(name,value)) if group=='grids' else records.items()
            for key,row in entries:
                if 'path' not in row: continue
                anchor=row.get('anchor') if group!='grids' else row['from']
                layout['placements'].append({**row,'id':group+'/'+key,'anchor':anchor,'layout_group':group,'layout_key':key})
    for placement in layout['placements']:
        relative = Path(placement['path'])
        if not relative.parts or relative.parts[0] != 'Assets' or relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Schematic path must be relative to Builds/Assets')
        placement['source_path'] = Path(*relative.parts[1:]).as_posix()
        x, y, z = int_vector(placement['anchor'], 3, 'Structure anchor')
        placement['center_xz'] = [x, z]
        placement['elevation'] = y
    config = layout.get('construction', {})
    fills = layout_fills(config) if is_layout_v2(layout) else config.get('regions', {})
    for rows in fills.values():
        for region in rows:
            for field in ('from', 'to'):
                if field in region:
                    region[field + '_xyz'] = region.pop(field)
            if ':' not in region['block']:
                region['block'] = 'minecraft:' + region['block']
    return layout


def light_post_config(config):
    """An optional authored Sponge schematic, relative to the shared Builds/Assets."""
    if 'light_post' not in config:
        return None
    post=config['light_post']
    if not isinstance(post,dict) or not {'path'}<=set(post)<={'path','spacing'}:
        raise ValueError('construction.light_post requires path and optional spacing')
    name=post['path']; spacing=post.get('spacing',10)
    if not isinstance(name,str) or '\\' in name or ':' in name:
        raise ValueError('Invalid light_post schematic path')
    path=Path(name)
    if (path.is_absolute() or not path.parts or path.parts[0]!='Assets' or '..' in path.parts
            or path.suffix.lower()!='.schem' or name!=path.as_posix()):
        raise ValueError('light_post schematic path must be relative to Builds/Assets')
    if type(spacing) is not int or not 1<=spacing<=512:
        raise ValueError('light_post spacing must be an integer from 1 to 512')
    return Path(*path.parts[1:]),spacing


def light_post_asset(assets, config):
    relative,_=light_post_config(config)
    assets=Path(assets).resolve(); path=(assets/relative).resolve()
    if not path.is_relative_to(assets) or not path.is_file():
        raise ValueError('Missing or unsafe light_post schematic: '+str(relative))
    return path


def light_post_model(path, spacing):
    """Crop unused air margins and preserve typed block NBT and DataVersion.

    Lamp templates are dry, stationary decorations, not repeated entities.
    Keep each batch within the existing 48-block placement-window allowance.
    """
    digest=sha(path); root,(w,h,d),values=schematic(path)
    if sha(path)!=digest: raise ValueError('Light post schematic changed while reading: '+str(path))
    if root.get('Entities'):
        raise ValueError('Light post schematic must not contain entities: '+str(path))
    payloads={tuple(e['Pos']):typed_payload(root,e) for e in root['Blocks'].get('BlockEntities',[])}
    cells=[]
    for i,state in enumerate(values):
        if state in AIR: continue
        if fluid(state): raise ValueError('Light post schematic must be dry (no fluids or waterlogging): '+str(path))
        y,rem=divmod(i,w*d); z,x=divmod(rem,w)
        cells.append(((x,y,z),state,payloads.get((x,y,z))))
    if not cells: raise ValueError('Empty light post schematic: '+str(path))
    low=tuple(min(pos[j] for pos,_,_ in cells) for j in range(3))
    high=tuple(max(pos[j] for pos,_,_ in cells) for j in range(3))
    size=[b-a+1 for a,b in zip(low,high)]
    if max(size)>48: raise ValueError('Light post occupied dimensions must not exceed 48 blocks: '+str(path))
    if spacing<max(size[0],size[2]):
        raise ValueError('Light post spacing must be at least its occupied width and depth: '+str(path))
    cells=[(tuple(v-a for v,a in zip(pos,low)),state,payload) for pos,state,payload in cells]
    return {'source_sha256':digest,'size':size,'spacing':spacing,
            'batch_size':min(5,1+(48-size[2])//spacing)},cells,root['DataVersion']


def resolved_light_post(campus, index):
    """Reject stale settings or a stale utility index before planning commands."""
    setting=light_post_config(campus.get('construction',{}))
    info=campus.get('resolved_light_post')
    if setting is None:
        if info is not None or any('light_post' in section for key,section in index['utilities'].items() if key.startswith('path_')):
            raise ValueError('Stale light post templates; run CraftMaster Setup')
        return {'size':[2,3,1],'spacing':10,'batch_size':5}
    if (not isinstance(info,dict) or info.get('spacing')!=setting[1] or info.get('path')!=setting[0].as_posix()):
        raise ValueError('Unresolved light post schematic; run CraftMaster Setup')
    size=info.get('size'); spacing=info['spacing']; batch_size=info.get('batch_size')
    if (not isinstance(size,list) or len(size)!=3 or any(type(v) is not int or not 1<=v<=48 for v in size)
            or spacing<max(size[0],size[2]) or type(batch_size) is not int
            or batch_size!=min(5,1+(48-size[2])//spacing)
            or not isinstance(info.get('source_sha256'),str) or not re.fullmatch(r'[a-f0-9]{64}',info['source_sha256'])):
        raise ValueError('Invalid resolved light post geometry; run CraftMaster Setup')
    w,h,d=size
    for count in range(1,batch_size+1):
        section=index['utilities'].get(f'path_{count}',{})
        if section.get('light_post')!=info or section.get('size')!=[w,h,d+(count-1)*info['spacing']]:
            raise ValueError('Stale light post templates; run CraftMaster Setup')
    return info


def resolve_campus(project, models, assets):
    """Resolve designer inputs without rewriting authored files or requiring hashes.

    Return the runtime manifest, exact source paths and their generated metadata.
    External model aliases are stable across content edits and independent of host paths.
    """
    campus=read_layout(project, resolved=False)
    assets=Path(assets).resolve(); model_dir=(models/'Models').resolve()
    paths={}; metadata={}; geometry={}; placements=[]
    for authored in campus['placements']:
        p=dict(authored); label=p['id']
        relative=Path(p['source_path'])
        if relative.is_absolute() or '..' in relative.parts or '\\' in str(relative):
            raise ValueError('Unsafe asset-relative schematic path: '+str(relative))
        path=(assets/relative).resolve()
        if not path.is_relative_to(assets):
            raise ValueError('Unsafe schematic asset: '+str(relative))
        if not path.is_file() and is_layout_v2(campus):
            campus.setdefault('placement_warnings',[]).append('Missing schematic asset: '+str(relative)); continue
        if not path.is_file(): raise ValueError('Missing schematic asset: '+str(relative))
        # An exact reference to an existing Mosaicary model shares its variant.
        if not p.get('include_air',False) and path.is_relative_to(model_dir) and path.name=='Asset.schem' and (path.parent/'Metadata.json').is_file():
            source=path.parent.relative_to(model_dir).as_posix()
        else:
            stem=re.sub(r'[^a-z0-9_-]+','_',path.stem.lower()).strip('_') or 'model'
            source='_external/'+stem+'-'+hashlib.sha256(relative.as_posix().encode()).hexdigest()[:16]+('-air' if p.get('include_air',False) else '')
        if source in paths and paths[source]!=path:
            raise ValueError('Conflicting schematic identity: '+source)
        if source not in geometry:
            digest=sha(path)
            try: root,(w,h,d),values=schematic(path)
            except (ValueError,OSError,KeyError,IndexError,struct.error) as error:
                if not is_layout_v2(campus): raise
                campus.setdefault('placement_warnings',[]).append(f'Unreadable schematic {relative}: {error}'); continue
            if sha(path)!=digest: raise ValueError('Schematic changed while reading: '+str(path))
            external=source.startswith('_external/')
            if not external and root['Offset']!=[0,0,0]:
                raise ValueError('Nonzero Mosaicary schematic offset: '+source)
            low=[w,h,d]; high=[-1,-1,-1]
            for i,state in enumerate(values):
                if state in AIR: continue
                y,rem=divmod(i,w*d); z,x=divmod(rem,w)
                low[0]=min(low[0],x); low[1]=min(low[1],y); low[2]=min(low[2],z)
                high[0]=max(high[0],x); high[1]=max(high[1],y); high[2]=max(high[2],z)
            if high[1]<0 and not p.get('include_air',False):
                if not is_layout_v2(campus): raise ValueError('Empty schematic: '+str(path))
                campus.setdefault('placement_warnings',[]).append('Empty schematic: '+str(path)); continue
            min_y=low[1] if high[1]>=0 else 0; dimensions=[b-a+1 for a,b in zip(low,high)] if high[1]>=0 else [w,h,d]
            sidecar=path.parent/'Metadata.json'
            meta=json.loads(sidecar.read_text(encoding='utf-8')) if not external and sidecar.is_file() else {'id':source}
            geometry[source]=(digest,(w,h,d),min_y,dimensions)
            paths[source]=path; metadata[source]=meta
        digest,(w,h,d),min_y,dimensions=geometry[source]
        scale=p.get('scale_xyz',[1,1,1])
        if not isinstance(scale,list) or len(scale)!=3 or any(type(v) is not int or v<=0 for v in scale) or scale[1]!=1 or w*h*d*math.prod(scale)>16_000_000:
            if not is_layout_v2(campus): raise ValueError('Unsupported schematic scale: '+label)
            campus.setdefault('placement_warnings',[]).append('Unsupported schematic scale: '+label); continue
        center=p.get('center_xz')
        if center is None and 'bounds_xz' in p:
            a,b,c,e=p['bounds_xz']; center=[a+(c-a+1)//2,b+(e-b+1)//2]
        if not isinstance(center,list) or len(center)!=2 or any(type(v) is not int for v in center):
            raise ValueError('center_xz must be two integer coordinates: '+label)
        width,length=w*scale[0],d*scale[2]
        try: rotation=rotation_for(p); elevation_for(p)
        except ValueError as error:
            if not is_layout_v2(campus): raise
            campus.setdefault('placement_warnings',[]).append(str(error)); continue
        if rotation in (90,270): width,length=length,width
        x,z=center[0]-width//2,center[1]-length//2
        # Preserve the established source-local anchor convention for existing models.
        # This is not a search for a floor in the Minecraft world.
        grade=p.get('source_grade_y',0 if p.get('include_air',False) else min_y)
        if type(grade) is not int or not 0<=grade<h:
            if not is_layout_v2(campus): raise ValueError('source_grade_y must be within the schematic: '+label)
            campus.setdefault('placement_warnings',[]).append('source_grade_y outside schematic: '+label); continue
        p.update(source_name=source,source_id=metadata[source]['id'],source_sha256=digest,
                 center_xz=center,anchor_xyz=[center[0],0,center[1]],scale_xyz=scale,
                 source_grade_y=grade,occupied_xyz=dimensions,bounds_xz=[x,z,x+width-1,z+length-1])
        if is_layout_v2(campus): p['source_min_y']=min_y
        placements.append(p)
    campus['placements']=placements
    config=campus.get('construction',{})
    setting=light_post_config(config)
    if setting is not None:
        info,_,_=light_post_model(light_post_asset(assets,config),setting[1])
        campus['resolved_light_post']={**info,'path':setting[0].as_posix()}
    return campus,paths,metadata


# Built-in phases retain their original numeric IDs for existing plans and logs.
CAMPUS_PHASES = {'cleanup':0,
                 'buildings':6, 'furnishings':7, 'labels':11, 'workstations':8, 'faculty':9,
                 'final_cleanup':10}
DIRECTIONS = {'north':(0,-1),'east':(1,0),'south':(0,1),'west':(-1,0)}


def int_vector(value, length, label):
    if not isinstance(value,list) or len(value)!=length or any(type(v) is not int for v in value):
        raise ValueError(label+' must contain '+str(length)+' integers')
    return value


def campus_bounds(campus):
    outer=int_vector(campus['overall_xz'],4,'overall_xz')
    land=int_vector(campus['land_xz'],4,'land_xz')
    a,b,c,d=outer; x,z,x1,z1=land
    if not (a<=x<x1<=c and b<=z<z1<=d and x1-x>=12 and z1-z>=12):
        raise ValueError('Campus land must fit within the perimeter')
    if (c-a+1)*(d-b+1)>2_000_000 or not (a<=0<=c and b<=0<=d and x<=0<=x1 and z<=0<=z1):
        raise ValueError('Campus bounds too large or do not contain the origin')
    width=campus.get('moat_width')
    if width is not None and (type(width) is not int or width<2 or (x-a,z-b,c-x1,d-z1)!=(width,)*4):
        raise ValueError('moat_width disagrees with overall_xz and land_xz')
    return outer,land


def rotation_for(p):
    rotation=p.get('rotation',0)
    if type(rotation) is not int or rotation not in (0,90,180,270):
        raise ValueError('rotation must be 0, 90, 180 or 270: '+p['id'])
    return rotation


def rotated_xz(x,z,w,d,rotation):
    if rotation==0: return x,z
    if rotation==90: return d-1-z,x
    if rotation==180: return w-1-x,d-1-z
    return z,w-1-x


def elevation_for(p):
    value=p.get('elevation',0)
    if type(value) is not int: raise ValueError('elevation must be an integer: '+p['id'])
    return value


def variant_key(relative,scale): return relative+'@'+'x'.join(map(str,scale))


def atomic_bytes(path,content):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        pending=Path(f.name); f.write(content)
    try: os.replace(pending,path)
    finally: pending.unlink(missing_ok=True)


def load_structure_index(directory):
    try:
        index=json.loads((directory/'Index.json').read_text(encoding='utf-8'))
        if index['schema']!=1:
            raise ValueError('Unsupported structure index schema: '+repr(index['schema']))
        # Existing schema-1 content predates the explicit format version but
        # uses the same native structure contract. The source hash is provenance,
        # not a runtime ABI. The consumer validates the actual pack and entries.
        version=index.get('structure_format',1)
        if type(version) is not int or version!=STRUCTURE_FORMAT_VERSION:
            raise ValueError(f'Unsupported native structure format {version!r}; runtime supports {STRUCTURE_FORMAT_VERSION}; update CraftMaster or republish compatible content')
        if not isinstance(index['variants'],dict) or not isinstance(index['utilities'],dict):
            raise ValueError('Invalid native structure index inventory')
        if not isinstance(index['pack_sha256'],str) or not re.fullmatch(r'[a-f0-9]{64}',index['pack_sha256']):
            raise ValueError('Invalid native structure pack checksum')
        return index
    except (OSError,KeyError,ValueError) as e:
        raise ValueError('CraftMaster Setup structure cache unavailable/stale: '+str(e)) from e


def native_section_id(identifier, ordinal, native_sha256, *, external=False):
    # Minecraft can retain structure templates under an already-used resource ID.
    # External assets are edited in place; identify their actual native bytes,
    # not just the author's filename. Ordinary Mosaicary IDs remain compatible.
    suffix=f'/rev_{native_sha256}' if external else ''
    return f'mosaicary:{identifier}{suffix}/{ordinal:04d}'


def verify_structure_pack(pack, index):
    """Verify the exact native resource IDs and bytes, not only the outer ZIP hash.

    Installed content carries the index and ZIP, not the loose cache files.
    Every template and helper function used by the index must exist in that ZIP.
    """
    expected={}
    def add(kind, resource, extension, checksum):
        if not re.fullmatch(r'mosaicary:[a-z0-9_./-]+',resource):
            raise ValueError('Invalid native structure resource ID: '+resource)
        name='data/mosaicary/'+kind+'/'+resource.split(':',1)[1]+extension
        if name in expected:
            raise ValueError('Duplicate native structure resource: '+name)
        expected[name]=checksum
    for entry in index['variants'].values():
        for section in entry['sections']:
            add('structure',section['id'],'.nbt',entry['files'][section['file']])
        add('function',entry['function_id'],'.mcfunction',entry['files'][entry['function']])
    for section in index['utilities'].values():
        add('structure',section['id'],'.nbt',section['sha256'])
    try:
        with zipfile.ZipFile(pack) as archive:
            names=archive.namelist()
            # Finder/AppleDouble entries never participate in the inventory.
            names=[n for n in names if not filesystem_metadata(Path(n))]
            if len(names)!=len(set(names)) or set(names)!=set(expected)|{'pack.mcmeta'}:
                missing=sorted(set(expected)-set(names)); extra=sorted(set(names)-set(expected)-{'pack.mcmeta'})
                raise ValueError(f'Native structure pack inventory mismatch: missing={missing[:5]}, extra={extra[:5]}')
            for name,checksum in expected.items():
                if hashlib.sha256(archive.read(name)).hexdigest()!=checksum:
                    raise ValueError('Native structure pack checksum mismatch: '+name)
    except (OSError,zipfile.BadZipFile,KeyError) as error:
        raise ValueError('Invalid native structure pack '+str(pack)+': '+str(error)) from error


def filesystem_metadata(relative):
    return any(part in ('.DS_Store','__MACOSX','Icon\r') or part.startswith('._') for part in relative.parts)


def placement_command(section,position,relative=False,rotation=0):
    coordinates=' '.join(('~'+str(v) if v else '~') if relative else str(v) for v in position)
    # Strict placement protects partial doors, fences, etc. from premature
    # neighbour updates while the building is rising. Fluids use normal updates.
    turn={0:'none',90:'clockwise_90',180:'clockwise_180',270:'counterclockwise_90'}[rotation]
    suffix=f' {turn} none 1 0 strict' if section['pass']=='solid' else (f' {turn}' if rotation else '')
    return f"place template {section['id']} {coordinates}{suffix}"


def convert_variant(path,relative,scale,directory,identifier):
    root,(w,h,d),values=schematic(path)
    if root['Offset']!=[0,0,0] and not relative.startswith('_external/'): raise ValueError('Nonzero schematic offset: '+relative)
    sx,sy,sz=scale
    if any(type(v) is not int or v<=0 for v in scale) or w*h*d*sx*sy*sz>16_000_000:
        raise ValueError('Unsupported schematic scale: '+str(scale))
    # Wet models use one-block layers so each layer's dry pass precedes liquid.
    height=1 if any(fluid(s) for s in values) else 8
    groups=defaultdict(list); entity_groups=defaultdict(list)
    block_data={tuple(e['Pos']):typed_payload(root,e) for e in root['Blocks'].get('BlockEntities',[])}
    for i,state in enumerate(values):
        if state in AIR:
            if not relative.startswith('_external/') or not relative.split('/')[1].endswith('-air') or state=='minecraft:structure_void': continue
            state='minecraft:air'  # explicit negative space; structure_void remains a mask
        y,rem=divmod(i,w*d); z,x=divmod(rem,w)
        for dy in range(sy):
            for dz in range(sz):
                for dx in range(sx):
                    xx,yy,zz=x*sx+dx,y*sy+dy,z*sz+dz
                    anchor=(xx//48*48,yy//height*height,zz//48*48)
                    pos=tuple(v-a for v,a in zip((xx,yy,zz),anchor))
                    # Scale geometry, not inventory: copy original contents once.
                    payload=block_data.get((x,y,z)) if dx==dy==dz==0 else None
                    if 'waterlogged=true' in state:
                        groups[anchor,'solid'].append((pos,state.replace('waterlogged=true','waterlogged=false'),payload))
                    groups[anchor,'liquid' if fluid(state) else 'solid'].append((pos,state,payload))
    for e in root.get('Entities',[]):
        pos=tuple(float(v)*s for v,s in zip(e['Pos'],scale)); blockpos=tuple(math.floor(v) for v in pos)
        anchor=(blockpos[0]//48*48,blockpos[1]//height*height,blockpos[2]//48*48)
        local=tuple(v-a for v,a in zip(pos,anchor)); local_block=tuple(v-a for v,a in zip(blockpos,anchor))
        entity_groups[anchor,'entity'].append((local,local_block,typed_payload(root,e,entity=True,position=local_block)))
    entries=[]; files={}; base=Path(relative).with_suffix('')/('x'.join(map(str,scale)))
    ordered=sorted(set(groups)|set(entity_groups),key=lambda k:(k[1]=='entity',k[0][1],k[1]=='liquid',k[0][2],k[0][0]))
    for i,(anchor,kind) in enumerate(ordered):
        cells=groups.get((anchor,kind),[]); ents=entity_groups.get((anchor,kind),[])
        # Trim blank margins; the template position is its actual lowest cell,
        # not the padded source schematic's entire 120-block vertical volume.
        allpos=[pos for pos,_,_ in cells]+[pos for _,pos,_ in ents]
        low=tuple(min(pos[j] for pos in allpos) for j in range(3)); high=tuple(max(pos[j] for pos in allpos) for j in range(3))
        size=tuple(b-a+1 for a,b in zip(low,high)); offset=tuple(a+b for a,b in zip(anchor,low))
        def shift(pos): return tuple(v-a for v,a in zip(pos,low))
        cells=[(shift(pos),state,payload) for pos,state,payload in cells]
        ents=[(shift(pos),shift(blockpos),payload) for pos,blockpos,payload in ents]
        file=(base/f'{i:04d}.nbt').as_posix(); data=template_bytes(root['DataVersion'],size,cells,ents)
        atomic_bytes(directory/file,data); files[file]=sha(directory/file)
        entries.append({'id':native_section_id(identifier,i,files[file],external=relative.startswith('_external/')),'file':file,'offset':offset,'size':size,'pass':kind,'blocks':len(cells),'entities':len(ents)})
    function=(base/'construct.mcfunction').as_posix()
    atomic_bytes(directory/function,('\n'.join(placement_command(s,s['offset'],True) for s in entries)+'\n').encode())
    files[function]=sha(directory/function)
    return {'source_sha256':sha(path),'scale':scale,'dimensions':(w*sx,h*sy,d*sz),'sections':entries,'function':function,'function_id':'mosaicary:'+identifier,'files':files}


def dorm_floor_layout(dimensions, values):
    """Four beds in separate rooms of the original Soviet high-rise.

    Source Y=34 is grade. Eight residential stories have four-block spacing;
    the roof and mechanical penthouse are deliberately not sleeping floors.
    Validate both halves and the adjacent standing aisle on every story.
    """
    w,h,d=dimensions
    floors=list(range(35,64,4))
    if (w,h,d)!=(31,100,28):
        raise ValueError('Dormitory schematic dimensions changed; review floor template')
    # (x, foot z, head z, facing, adjacent standing aisle x)
    rooms=((10,4,3,'north',11),(2,12,11,'north',3),
           (10,23,24,'south',11),(27,10,9,'north',26))
    cells=[]
    for x,foot,head,facing,aisle in rooms:
        for z,part in ((foot,'foot'),(head,'head')):
            cells.append(((x,0,z),f'minecraft:blue_bed[facing={facing},occupied=false,part={part}]',
                          compound(named(8,'id',nstr('minecraft:bed')))))
            for y in floors:
                for xx in (x,aisle):
                    def state(yy): return values[yy*w*d+z*w+xx]
                    if state(y-1)!='minecraft:oak_planks' or state(y) not in AIR or state(y+1) not in AIR:
                        raise ValueError(f'Dormitory bed or aisle obstructed at {(xx,y,z)}; review source')
    return floors,cells


def interior_lighting(dimensions, values, scale, grade):
    """Cover roofed walkable floors without replacing original blocks.

    Floor-plan coverage is conservative, not a simulation of the Java light
    engine. Prefer hanging lanterns, then wall torches for low ceilings, then
    collision-free light blocks where no supported visible fixture fits.
    """
    w,h,d=dimensions; sx,sy,sz=scale
    if sy!=1: raise ValueError('CraftU lighting requires unscaled vertical geometry')
    width,depth=w*sx,d*sz
    cells={}
    for i,state in enumerate(values):
        if state in AIR: continue
        y,rem=divmod(i,w*d); z,x=divmod(rem,w)
        for dz in range(sz):
            for dx in range(sx): cells[x*sx+dx,y,z*sz+dz]=state
    def support(state):
        name=state.split('[',1)[0].removeprefix('minecraft:')
        return name in {'stone','cobblestone','granite','andesite','diorite','tuff',
                        'smooth_stone','packed_mud','blackstone','bricks','terracotta',
                        'dried_kelp_block','polished_granite','polished_andesite',
                        'polished_diorite','stone_bricks','deepslate_tiles',
                        'chiseled_stone_bricks','smooth_quartz','quartz_block'} or name.endswith(('_planks','_log','_wood','_concrete','_terracotta','_wool','_bricks'))
    def walkable(state):
        name=state.split('[',1)[0]
        return name=='minecraft:grass_block' or (not fluid(state) and not any(k in name for k in ('door','fence','wall','torch','lantern','ladder','rail','flower','leaves','banner','sign','button','lever','pane','chain','scaffolding','bed','chest','pot','grass','candle')))
    roofs=defaultdict(list)
    for x,y,z in cells: roofs[x,z].append(y)
    for column in roofs.values(): column.sort()
    levels=defaultdict(dict)
    for (x,y,z),state in cells.items():
        feet=y+1
        if y<grade or not walkable(state) or (x,feet,z) in cells or (x,feet+1,z) in cells: continue
        if not (0<x<width-1 and 0<z<depth-1): continue
        roof=next((yy for yy in roofs[x,z] if yy>feet+1),None)
        if roof is not None: levels[feet][x,z]=roof
    directions=((1,0,'east'),(-1,0,'west'),(0,1,'south'),(0,-1,'north'))
    lights={}; covered=0
    for y,rooms in sorted(levels.items()):
        def nearby(start,radius=7):
            seen={start:0}; queue=deque([start])
            while queue:
                x,z=queue.popleft(); distance=seen[x,z]
                if distance==radius: continue
                for dx,dz,_ in directions:
                    other=x+dx,z+dz
                    if other in rooms and other not in seen:
                        seen[other]=distance+1; queue.append(other)
            return set(seen)
        candidates={}
        for (x,z),roof in rooms.items():
            if 3<=roof-y<=5 and support(cells[x,roof,z]):
                candidates[x,z]=((x,roof-1,z),'minecraft:lantern[hanging=true,waterlogged=false]',0)
            else:
                for dx,dz,facing in directions:
                    if support(cells.get((x-dx,y+1,z-dz),'')):
                        candidates[x,z]=((x,y+1,z),f'minecraft:wall_torch[facing={facing}]',1); break
        remaining=set(rooms)
        while remaining:
            seed=min(remaining); options=[]
            for pos in nearby(seed):
                candidate=candidates.get(pos)
                if candidate is None or candidate[0] in lights: continue
                reach=nearby(pos) & remaining
                options.append((-len(reach),candidate[2],pos,candidate,reach))
            if options:
                _,_,pos,(point,state,_),reach=min(options,key=lambda option:option[:3])
            else:
                x,z=seed; point=(x,y+1,z)
                state='minecraft:light[level=15,waterlogged=false]'; reach=nearby(seed) & remaining
            if point in cells or point in lights: raise ValueError('Interior light overlaps an existing block')
            lights[point]=state
            remaining.difference_update(reach); covered+=len(reach)
    return lights, {'floor_cells':sum(map(len,levels.values())), 'covered_cells':covered}


def roof_lighting(dimensions, values, scale, grade, *, monument=False):
    """Sparse lighting on exposed roofs and monument surfaces, not a light simulation."""
    w,h,d=dimensions; sx,sy,sz=scale
    if sy!=1: raise ValueError('CraftU roof lighting requires unscaled vertical geometry')
    cells={}; tops={}
    for i,state in enumerate(values):
        if state in AIR: continue
        y,rem=divmod(i,w*d); z,x=divmod(rem,w)
        for dz in range(sz):
            for dx in range(sx):
                xx,zz=x*sx+dx,z*sz+dz
                cells[xx,y,zz]=state; tops[xx,zz]=(y,state)
    def solid(state):
        name=state.split('[',1)[0].removeprefix('minecraft:')
        return name in {'stone','cobblestone','andesite','diorite','granite','smooth_stone',
                        'stone_bricks','deepslate_tiles','terracotta','bricks','quartz_block',
                        'smooth_quartz','grass_block'} or name.endswith(('_planks','_terracotta','_concrete','_wool','_bricks')) or ('_slab[' in state and ('type=top' in state or 'type=double' in state))
    roof={(x,y+1,z):state for (x,z),(y,state) in tops.items()
          if y >= (grade if monument else grade+2) and (solid(state) or '_slab[' in state or '_stairs[' in state)}
    remaining=set(roof); lights={}
    # Bound vertical and horizontal separation. Prefer supported, visible lamps.
    def nearby(point):
        x,y,z=point; reach=set()
        for xx in range(x-6,x+7):
            for zz in range(z-6,z+7):
                top=tops.get((xx,zz))
                if top is None: continue
                yy=top[0]+1
                if abs(xx-x)+abs(zz-z)+abs(yy-y)<=6 and (xx,yy,zz) in remaining:
                    reach.add((xx,yy,zz))
        return reach
    while remaining:
        seed=min(remaining)
        candidates=[p for p in nearby(seed) if solid(roof[p])]
        if candidates:
            point=min(candidates,key=lambda p:(-len(nearby(p)),p))
            state='minecraft:lantern[hanging=false,waterlogged=false]'
        else:
            point=seed; state='minecraft:light[level=15,waterlogged=false]'
        lights[point]=state; remaining.difference_update(nearby(point))
    if monument:
        # Illuminate all four sides of the shaft at regular heights.
        cx,cz=(w*sx-1)/2,(d*sz-1)/2
        for y in range(grade+5,max((p[1] for p in cells),default=grade),5):
            for dx,dz,facing in ((1,0,'east'),(-1,0,'west'),(0,1,'south'),(0,-1,'north')):
                candidates=[(x+dx,y,z+dz) for (x,yy,z),state in cells.items()
                            if yy==y and solid(state) and (x+dx,y,z+dz) not in cells
                            and (x+dx,y,z+dz) not in lights and (x+dx,y+1,z+dz) not in cells
                            and (x-cx)*dx+(z-cz)*dz>=0]
                if candidates:
                    point=min(candidates,key=lambda p:(abs(p[0]-cx)+abs(p[2]-cz),p))
                    lights[point]=f'minecraft:wall_torch[facing={facing}]'
    if any(p in cells for p in lights): raise ValueError('Roof light overlaps original geometry')
    return lights


def utility_templates(directory, models, placements=(), *, paths=None, light_post=None):
    """Sparse native templates: no air cells, no replacement of surrounding blocks."""
    result={}
    def add(key,cells,size,version=3955,revision_id=False):
        relative=f'_craftu/{key}.nbt'
        path=directory/relative
        data=template_bytes(version,size,cells,[])
        if not path.is_file() or path.read_bytes()!=data: atomic_bytes(path,data)
        digest=sha(path)
        identifier=key+'_'+digest[:24] if revision_id else key
        result[key]={'id':'mosaicary:_craftu/'+identifier,'file':relative,'size':size,'pass':'solid','sha256':digest}
    if light_post is not None:
        info,post_cells,version=light_post
        w,h,d=info['size']; spacing=info['spacing']
        for count in range(1,info['batch_size']+1):
            cells=[((x,y,z+i*spacing),state,payload) for i in range(count)
                   for (x,y,z),state,payload in post_cells]
            key=f'path_{count}'
            add(key,cells,(w,h,d+spacing*(count-1)),version,revision_id=True)
            result[key]['light_post']=info
    else:
        for count in range(1,6):
            cells=[]
            for i in range(count):
                z=i*10
                cells.extend([((0,0,z),'minecraft:stone_brick_wall[up=true,north=none,east=none,south=none,west=none,waterlogged=false]',None),
                              ((0,1,z),'minecraft:stone_brick_wall[up=true,north=none,east=none,south=none,west=none,waterlogged=false]',None),
                              ((0,2,z),'minecraft:stone_bricks',None),((1,2,z),'minecraft:stone_bricks',None),
                              ((1,1,z),'minecraft:lantern[hanging=true,waterlogged=false]',None)])
            add(f'path_{count}',cells,(2,3,10*(count-1)+1))
    dorm_sources = {p['source_name'] for p in placements if p.get('dorm_beds', False)}
    if len(dorm_sources) > 1:
        raise ValueError('Dorm floor templates currently require one shared source')
    if dorm_sources:
        source = next(iter(dorm_sources))
        dorm = (paths or {}).get(source, models / 'Models' / source / 'Asset.schem')
        root,dimensions,values=schematic(dorm)
        floors,cells=dorm_floor_layout(dimensions,values)
        add('dorm_floor',cells,(dimensions[0],1,dimensions[2]))
        result['dorm_floor'].update({'source_sha256':sha(dorm),'floor_y':floors,'beds':4})
    # Sparse overlays for the authored campus only; keep base models unchanged.
    for source,scale,grade in sorted({(p['source_name'],tuple(p['scale_xyz']),p['source_grade_y']) for p in placements}):
        source_path=(paths or {}).get(source,models/'Models'/source/'Asset.schem')
        root,dimensions,values=schematic(source_path)
        lights,coverage=interior_lighting(dimensions,values,scale,grade)
        stem=re.sub(r'[^a-z0-9_]+','_',source.lower()).strip('_')+'_'+'x'.join(map(str,scale))+'_'+str(grade)
        roof=roof_lighting(dimensions,values,scale,grade,monument=any(p.get('roof_lighting') == 'monument' and p['source_name'] == source for p in placements))
        if lights.keys() & roof.keys(): raise ValueError('Interior and roof lights overlap: '+source)
        for category,fixtures in (('interior',lights),('roof',roof)):
            groups=defaultdict(list)
            for pos,state in sorted(fixtures.items()):
                anchor=tuple(v//48*48 for v in pos)
                groups[anchor].append((tuple(v-a for v,a in zip(pos,anchor)),state,None))
            for i,(anchor,cells) in enumerate(sorted(groups.items())):
                key=f'{category}_{stem}_{i:03d}'
                size=tuple(max(p[j] for p,_,_ in cells)+1 for j in range(3))
                add(key,cells,size)
                result[key].update({'variant':variant_key(source+'/Asset.schem',scale),'grade':grade,
                                    'offset':anchor,'source_sha256':sha(source_path),'lights':len(cells)})
        if coverage['floor_cells']!=coverage['covered_cells']:
            raise ValueError('Incomplete interior light coverage: '+source)
    return result


def prepare_structures(models,project,builds,log=print,*,pack_meta=None):
    directory=structure_root(models,builds); models_dir=models/'Models'
    sources={p.relative_to(models_dir).as_posix():p for p in sorted(models_dir.rglob('*.schem'))
             if p.is_file() and not filesystem_metadata(p.relative_to(models_dir))}
    scales={relative:{(1,1,1)} for relative in sources}
    campus_placements=[]
    if project is not None and (authored_member(authored_root(project), 'layout.json')).is_file():
        campus,paths,_=resolve_campus(project,models,Path(builds)/'Assets')
        campus_placements=campus['placements']
        for p in campus_placements:
            relative=p['source_name']+'/Asset.schem'
            path=paths[p['source_name']]
            if p['source_name'].startswith('_external/') and not p.get('include_air',False) and path.is_relative_to(models_dir.resolve()):
                # A loose schematic explicitly referenced inside the old Models
                # tree is an outside asset, not a second legacy base model.
                legacy=path.relative_to(models_dir.resolve()).as_posix()
                sources.pop(legacy,None); scales.pop(legacy,None)
            sources[relative]=path
            scales.setdefault(relative,set()).add(tuple(p['scale_xyz']))
    else:
        paths={}
        if not sources: raise ValueError('Mosaicary Models has no schematics: '+str(models_dir))
    try:
        old=json.loads((directory/'Index.json').read_text(encoding='utf-8'))
        if old.get('schema')!=1 or not isinstance(old.get('variants'),dict):
            raise ValueError('Invalid structure index')
    except (OSError,ValueError): old={'variants':{}}
    # The preceding delivered converter differs only in source/cache discovery.
    # Keep its verified template bytes eligible for reuse at the canonical location.
    reusable=old.get('converter_sha256') in (sha(Path(__file__)),
        '06e9e0de711e43168226fc450eb6828944cb8ca7033830004f00dab8aec7d243',
        '9ec1e07da7b1b4f8fcb8006a0b74aa908b3a3f9d1bbc38cc26ebfc1f4f1c4227',
        'a255190250ca6b5fd6adf3ef424579d19b43cbc3b5d8ca34887728e77c9d22ed',
        'a2123d6134a5ba1f18e5652a5e620ec046a7630e6ab460cc44717e787f2f1df0',
        'd43b0ca9942e3438148baebc8a4695a31cb6c6b385072541636ee830c6192f47',
        '4980656c4efa279ff6e9704b45aba079254dd87d5d0afb00cfdaf6bc397373af',
        'cb20fbe8d76282c2b9b824c48321d6cd492436c49b4cca94db827ce4e4cc4bfa',
        'aa883dcc164cc8a484cf39f07c5d9a08ea558b016671ab88b5f9b861fd34aa24',
        'b4c386ffcfd318fbf61d28d6731e9141b48057fb36a7aa575c1c02af2efef531',
        '3b10c1b40ffc253d0d00d39217a30f7e32fc780fe610c34e16b8c6b33d71fad0',
        '58c853b16a6e41cfa15fe4a3a2ce752f1c5c8f24d5673e76c637e49b16ce7fd6',
        '62021d36aa79ea827a4271cd0cb02ac2adea6640f9aace1e44b289b346f4e6d8',
        '6a21f3ab4e1978951feb418f5222647f0c9e7f4ce8c6aa6a64c51f41ca098d85',
        '5069a788e0a58975deeab617a53bcb80f8782d9974e110de4954ce22180e7bd3',
        '8ab69a1e5a8695efc87ac8b152acfc6d017bff68ec8da6bc2d0902d482fb3c7c')
    reusable=reusable or old.get('converter_sha256') in ('58bab0c0a4e64c0e7fa644b1fecfcc3ff613bc805ef2c1f87008982cb715cb26','f9f1435e8c809e256787d317c0e979583dccff7ba275b5525f83e6924731ffd9','f553fe711eed74cd7adafcbfc58882d1026873bdb46b2dd4449be5b643c6d19b')
    # Producer-side reuse still checks source and per-file hashes below. New
    # receipts use the explicit version; legacy receipts keep the known-safe
    # source hash migration rules above. Never reuse an incompatible format.
    if 'structure_format' in old:
        reusable=type(old['structure_format']) is int and old['structure_format']==STRUCTURE_FORMAT_VERSION
    elif STRUCTURE_FORMAT_VERSION!=1:
        reusable=False
    variants={}; reused=converted=0; ids=set()
    for relative,path in sources.items():
        digest=sha(path)
        for scale in sorted(scales[relative]):
            key=variant_key(relative,scale)
            # Stable namespaced paths; human-readable directory mirror retains original spelling.
            stem=str(Path(relative).with_suffix('')).replace('\\','/').lower()
            if stem.endswith('/asset'): stem=stem[:-6]
            identifier=re.sub(r'[^a-z0-9_./-]+','_',stem).strip('/')+'/'+('x'.join(map(str,scale)))
            if identifier in ids: raise ValueError('Colliding Mosaicary template ID: '+identifier)
            ids.add(identifier); entry=old['variants'].get(key)
            external=relative.startswith('_external/')
            current_ids=not external or (entry and all(s['id']==native_section_id(identifier,i,entry['files'][s['file']],external=True)
                         for i,s in enumerate(entry['sections'])))
            if reusable and entry and current_ids and entry['source_sha256']==digest and all((directory/f).is_file() and sha(directory/f)==h for f,h in entry['files'].items()):
                reused+=1
            else:
                entry=convert_variant(path,relative,scale,directory,identifier); converted+=1
            if entry['source_sha256']!=digest or sha(path)!=digest:
                raise ValueError('Mosaicary source changed during Setup: '+relative)
            variants[key]=entry
            if external:
                log(f'Standalone schematic {path}: {len(entry["sections"])} native .nbt templates at {directory/Path(relative).with_suffix("")/("x".join(map(str,scale)))}')
    light_placements=[p for p in campus_placements if p.get('lighting',True)]
    if project is not None and (authored_member(authored_root(project), 'layout.json')).is_file():
        config=campus.get('construction',{})
        if not config.get('building_lighting',True) or 'furnishings' not in config.get('steps',list(CAMPUS_PHASES)):
            light_placements=[]
    post=None
    if project is not None and (authored_member(authored_root(project), 'layout.json')).is_file() and 'resolved_light_post' in campus:
        info=campus['resolved_light_post']
        actual,cells,version=light_post_model(light_post_asset(Path(builds)/'Assets',config),info['spacing'])
        if {**actual,'path':info['path']}!=info:
            raise ValueError('Light post schematic changed during Setup')
        post=(info,cells,version)
    utilities={} if project is not None and (authored_member(authored_root(project), 'layout.json')).is_file() and is_layout_v2(campus) else utility_templates(directory,models,light_placements,paths=paths,light_post=post)
    for p in campus_placements:
        if sha(paths[p['source_name']])!=p['source_sha256']:
            raise ValueError('CraftU schematic changed during Setup: '+p['id'])
    # JSON receipts store lists, not tuples. Compare identical canonical data
    # so unchanged content does not repackage the entire structure ZIP.
    variants=json.loads(json.dumps(variants)); utilities=json.loads(json.dumps(utilities))
    # Pack contains only currently indexed variants, never stale removed sections.
    pack=directory.parent/'MosaicaryStructures.zip'
    # An explicit project pack remains supported for the legacy University overlay.
    local_meta = authored_member(authored_root(project), 'java_object_datapack/pack.mcmeta') if project is not None else None
    meta_path = (Path(pack_meta) if pack_meta is not None else local_meta
                 if local_meta is not None and local_meta.is_file() else
                 shared_java_data(Path(__file__).parent, builds)/'java_object_datapack/pack.mcmeta')
    meta=json.loads(meta_path.read_text())
    meta['pack']['description']='CinterForge Mosaicary structures'
    meta_bytes=json.dumps(meta).encode()
    meta_matches=False
    if pack.is_file() and sha(pack)==old.get('pack_sha256'):
        with zipfile.ZipFile(pack) as z:
            meta_matches=z.read('pack.mcmeta')==meta_bytes
        if meta_matches and old.get('variants')==variants and old.get('utilities')==utilities:
            try: verify_structure_pack(pack,{'variants':variants,'utilities':utilities})
            except ValueError: meta_matches=False
    if converted or old.get('variants')!=variants or old.get('utilities')!=utilities or not meta_matches:
        directory.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory.parent,delete=False) as f: pending=Path(f.name)
        try:
            with zipfile.ZipFile(pending,'w',compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr('pack.mcmeta',meta_bytes)
                for entry in variants.values():
                    for section in entry['sections']:
                        z.write(directory/section['file'],'data/mosaicary/structure/'+section['id'].split(':')[1]+'.nbt')
                    z.write(directory/entry['function'],'data/mosaicary/function/'+entry['function_id'].split(':')[1]+'.mcfunction')
                for section in utilities.values():
                    z.write(directory/section['file'],'data/mosaicary/structure/'+section['id'].split(':')[1]+'.nbt')
            os.replace(pending,pack)
        finally: pending.unlink(missing_ok=True)
    # Reconcile obsolete managed files even after source deletion or shrink.
    live={f for entry in variants.values() for f in entry['files']}
    for entry in old['variants'].values():
        for f in entry['files'].keys()-live:
            stale=directory/f
            if not stale.resolve().is_relative_to(directory.resolve()):
                raise ValueError('Unsafe obsolete structure cache path: '+f)
            stale.unlink(missing_ok=True)
            for parent in stale.parents:
                if parent==directory: break
                try: parent.rmdir()
                except OSError: break
    for key, section in old.get('utilities',{}).items():
        if key not in utilities:
            stale=directory/section['file']
            if not stale.resolve().is_relative_to(directory.resolve()):
                raise ValueError('Unsafe obsolete utility cache path: '+section['file'])
            stale.unlink(missing_ok=True)
    index={'schema':1,'structure_format':STRUCTURE_FORMAT_VERSION,'converter_sha256':sha(Path(__file__)),'pack_sha256':sha(pack),'variants':variants,'utilities':utilities}
    verify_structure_pack(pack,index)
    atomic_bytes(directory/'Index.json',(json.dumps(index,indent=2)+'\n').encode())
    log(f'Mosaicary Setup: {len(sources)} models, {len(variants)} variants, {converted} converted, {reused} reused; {sum(len(v["sections"]) for v in variants.values())} native structure templates')
    return {'models':len(sources),'variants':len(variants),'converted':converted,'reused':reused,'pack_sha256':index['pack_sha256']}

def tiles(x0,z0,x1,z1):
    for z in range(z0//TILE,z1//TILE+1):
        for x in range(x0//TILE,x1//TILE+1):
            yield (x,z), (max(x0,x*TILE),max(z0,z*TILE),min(x1,(x+1)*TILE-1),min(z1,(z+1)*TILE-1))


class Plan:
    def __init__(self, steps=None):
        self.groups = defaultdict(list)
        self.steps = list(CAMPUS_PHASES.values()) if steps is None else steps
        self.scripts = {}
        self.region_min_y = None
        self.names = {}

    def enabled(self, phase):
        return phase in self.steps

    def script(self, phase, bounds, command):
        self.scripts[phase]=(bounds,command)

    def fill(self, phase, order, x0,y0,z0,x1,y1,z1,state):
        if not self.enabled(phase): return
        if not (-64<=y0<=y1<=319) or x1<x0 or z1<z0:
            raise ValueError('Out-of-world or inverted construction fill')
        for tile,(a,b,c,d) in tiles(x0,z0,x1,z1):
            # Maximize cuboids within the temporary live command limit. A single
            # window is <=16384 horizontal blocks, so each strip is bounded.
            step=max(1,LIMIT//((c-a+1)*(d-b+1)))
            for y in range(y0,y1+1,step):
                self.groups[phase,order,tile].append(f'fill {a} {y} {b} {c} {min(y1,y+step-1)} {d} {state}')

    def command(self, phase, order, x,z, command):
        if self.enabled(phase): self.groups[phase,order,(x//TILE,z//TILE)].append(command)

    def write(self,path):
        path.parent.mkdir(parents=True,exist_ok=True)
        pending=path.with_suffix('.pending')
        total=0
        try:
            with pending.open('w',encoding='utf-8',newline='\n') as out:
                out.write('# CraftU construction; generated from verified local sources\n')
                for phase,name in self.names.items():
                    out.write(f'# stage {phase} {name}\n')
                # Scripts are distinct, explicitly bounded windows. The authored
                # sequence is authoritative, not numeric phase ordering.
                def windows():
                    for phase in self.steps:
                        if phase in self.scripts:
                            bounds,command=self.scripts[phase]
                            yield f'# window {phase} 0 '+ ' '.join(map(str,bounds)), [command]
                        else:
                            for (p,order,(x,z)),commands in sorted(self.groups.items()):
                                if p!=phase: continue
                                extra=48 if any(c.startswith('place template ') for c in commands) else 0
                                yield f'# window {phase} {order} {x*TILE} {z*TILE} {x*TILE+TILE-1+extra} {z*TILE+TILE-1+extra}', commands
                for header,commands in windows():
                    out.write(header+'\n')
                    out.write('\n'.join(commands)+'\n'); total+=len(commands)
            os.replace(pending,path)
        finally:
            pending.unlink(missing_ok=True)
        return total


def construction_plan(campus, data, origin):
    """Project-owned ordered entry point. Hooks are trusted datapack functions,
    not host scripts; the caller must declare every chunk the function touches.
    """
    ox,gy,oz=origin; outer,_=campus_bounds(campus)
    config=campus.get('construction',{})
    if not isinstance(config,dict): raise ValueError('construction must be an object')
    unknown=set(config)-{'steps','regions','terrain','faculty','fixtures','outdoor_lighting','light_post','building_lighting','dorm_beds','bell_xyz','camera_xyz','sign_xyz','department_furnishings','map_labels','room_placements','open_floor_places','standins','demonstrations','welcome_sign'}
    if unknown: raise ValueError('Unknown construction options: '+', '.join(sorted(unknown)))
    light_post_config(config)
    for key in ('outdoor_lighting','building_lighting','dorm_beds','map_labels'):
        if key in config and type(config[key]) is not bool: raise ValueError(key+' must be boolean')
    for key in ('terrain','faculty','fixtures','department_furnishings','room_placements','welcome_sign'):
        if key in config and not isinstance(config[key],dict): raise ValueError(key+' must be an object')
    for key in ('faculty','fixtures'):
        for name,override in config.get(key,{}).items():
            if not isinstance(override,dict) or not {'position_xyz','facing'}<=set(override)<= {'position_xyz','facing','placement_id'}:
                raise ValueError('Invalid '+key+' override: '+name)
            int_vector(override['position_xyz'],3,key+' position '+name)
            if override['facing'] not in DIRECTIONS: raise ValueError('Invalid '+key+' facing: '+name)
            if 'placement_id' in override and not isinstance(override['placement_id'],str): raise ValueError('Invalid placement ID: '+name)
    for key in ('bell_xyz','camera_xyz','sign_xyz'):
        if key in config:
            x,y,z=int_vector(config[key],3,key)
            if not (outer[0]<=x<=outer[2] and outer[1]<=z<=outer[3] and -64<=gy+y<=319):
                raise ValueError(key+' outside campus/world')
    regions=config.get('regions',{})
    if not isinstance(regions,dict): raise ValueError('construction.regions must be an object')
    steps=config.get('steps')
    if not isinstance(steps,list) or not steps: raise ValueError('construction.steps must be a nonempty list')
    plan=Plan([])
    for i,step in enumerate(steps):
        if isinstance(step,str):
            if step not in CAMPUS_PHASES or CAMPUS_PHASES[step] in plan.steps:
                raise ValueError('Unknown or duplicate construction stage: '+step)
            plan.steps.append(CAMPUS_PHASES[step]); continue
        if isinstance(step,dict) and set(step)=={'region'}:
            name=step['region']
            if not isinstance(name,str) or not re.fullmatch(r'[a-zA-Z0-9_-]+',name) or name not in regions:
                raise ValueError('Unknown construction region: '+str(name))
            rows=regions[name]
            if not isinstance(rows,list) or not rows:
                raise ValueError('Construction region must contain block cuboids: '+name)
            phase=100+i; plan.steps.append(phase); plan.names[phase]=name
            for order,row in enumerate(rows):
                if not isinstance(row,dict) or set(row)!={'from_xyz','to_xyz','block'}:
                    raise ValueError('Region cuboid requires from_xyz, to_xyz and block: '+name)
                def corner(value):
                    if not isinstance(value,list) or len(value)!=3 or type(value[0]) is not int or type(value[2]) is not int:
                        raise ValueError('Invalid region coordinates: '+name)
                    x,y,z=value
                    if y=='world_top': y=319
                    elif y=='world_bottom': y=-64
                    elif type(y) is int: y+=gy
                    else: raise ValueError('Invalid region height: '+name)
                    return x,y,z
                a,y,b=corner(row['from_xyz']); c,y1,d=corner(row['to_xyz'])
                block=row['block']
                if not (outer[0]<=a<=c<=outer[2] and outer[1]<=b<=d<=outer[3] and -64<=y<=y1<=319):
                    raise ValueError('Region cuboid outside campus/world or inverted: '+name)
                if not isinstance(block,str) or not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_./-]+(?:\[[a-z0-9_=,.-]+\])?',block):
                    raise ValueError('Invalid region block: '+name)
                plan.fill(phase,order,ox+a,y,oz+b,ox+c,y1,oz+d,block)
                plan.region_min_y=y if plan.region_min_y is None else min(y,plan.region_min_y)
            continue
        if not isinstance(step,dict) or set(step)!={'function','at_xyz','bounds_xz'}:
            raise ValueError('Construction step requires region or function, at_xyz and bounds_xz')
        function=step['function']
        if not isinstance(function,str) or not re.fullmatch(r'cinter:campus/[a-z0-9_-]+(?:/[a-z0-9_-]+)*',function):
            raise ValueError('Campus script must be under cinter:campus/')
        base=Path(data)/'java_object_datapack/data/cinter/function/campus'
        path=base/(function.split('campus/',1)[1]+'.mcfunction')
        if not path.is_file() or not path.stat().st_size or path.is_symlink() or not path.resolve().is_relative_to(base.resolve()):
            raise ValueError('Missing or unsafe campus script: '+function)
        x,y,z=int_vector(step['at_xyz'],3,'Script at_xyz')
        a,b,c,d=int_vector(step['bounds_xz'],4,'Script bounds_xz')
        if not (outer[0]<=a<=x<=c<=outer[2] and outer[1]<=b<=z<=d<=outer[3] and -64<=gy+y<=319):
            raise ValueError('Campus script position or bounds outside campus/world: '+function)
        # Align to whole chunks so dispatcher snapshots every ticket, including
        # when a script begins at a non-chunk-aligned coordinate.
        a,b,c,d=(ox+a)//16*16,(oz+b)//16*16,(ox+c)//16*16+15,(oz+d)//16*16+15
        if ((c-a+1)//16)*((d-b+1)//16)>256:
            raise ValueError('Campus script window exceeds 256 chunks: '+function)
        phase=100+i; plan.steps.append(phase); plan.names[phase]=function
        plan.script(phase,(a,b,c,d),f'execute positioned {ox+x} {gy+y} {oz+z} run function {function}')
    if plan.enabled(9) and (not plan.enabled(8) or plan.steps.index(8)>plan.steps.index(9)):
        raise ValueError('Faculty construction requires workstations first')
    return plan,config


def campus_entity_cleanup(plan, x0, z0, x1, z1, low_y):
    """Reset the destructive rebuild volume, then sweep hostiles and debris.

    Chunk windows are loaded by the same controller as block placement. Never
    target a player or use a dimension-wide entity selector. Keep authored
    faculty, displays and other newly placed non-hostile entities at the end.
    """
    if not -64 <= low_y <= 319:
        raise ValueError('Invalid CraftU entity cleanup height')
    for _, (a,b,c,d) in tiles(x0,z0,x1,z1):
        box=f'x={a},y={low_y},z={b},dx={c-a},dy={319-low_y},dz={d-b}'
        plan.command(0,0,a,b,f'kill @e[type=!minecraft:player,{box}]')
        for kind in ('#cinterforge:craftu_hostile','minecraft:item','minecraft:experience_orb'):
            plan.command(10,0,a,b,f'kill @e[type={kind},{box}]')


ENTITY_FILES = {'Locations': 'places', 'Characters': 'people', 'Items': 'things'}


def entities(project, kind, layout=None, records=None):
    """Load flat authored records; derive legacy coordinate aliases in memory only.

    Coordinates in layout are Minecraft X/Y/Z. The existing room placement
    algorithm still consumes Inform-style east/north/up hints.
    """
    group = ENTITY_FILES[kind]
    path = authored_member(authored_root(project), group + '.json')
    if path.is_symlink() or not path.is_file():
        raise ValueError('Missing or unsafe entity file: ' + str(path))
    records = json.loads(path.read_text(encoding='utf-8')) if records is None else records[group]
    if isinstance(records, list) and any(isinstance(row,dict) and 'entity' in row for row in records):
        try:
            from lifecycle.story_sessions import resolve_portable_catalog
        except ModuleNotFoundError:
            from story_sessions import resolve_portable_catalog
        records = resolve_portable_catalog(project, project_member(project, group + '.json'), records)
    if not isinstance(records, list):
        raise ValueError('Expected a list of records: ' + str(path))
    if layout is None:
        layout = read_layout(project)
    positions = layout.get('positions', {}).get(group, {})
    result = {}
    for record in records:
        key = record['id']
        if not isinstance(key, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', key) or key in result:
            raise ValueError('Invalid or duplicate entity ID: ' + str(key))
        row = dict(record)
        position = positions.get(key)
        if position:
            x, y, z = int_vector(position['anchor'], 3, key + ' anchor')
            names = {'people': ('placement-x', 'placement-y', 'placement-z'),
                     'places': ('x-position', 'y-position', 'z-position'),
                     'things': ('fixture-x', 'fixture-y', 'fixture-z')}[group]
            row.update(zip(names, (x, -z, y)))
            if 'facing' in position:
                row['fixture-facing'] = position['facing']
        result[key] = row
    if not is_layout_v2(layout) and set(positions) - set(result):
        raise ValueError('Unknown layout identities in ' + group)
    return result


def validate_project_records(project, world, campus, records=None):
    """Validate existing references without duplicating an entity inventory."""
    source = Path(world['source'])
    if (source.is_absolute() or '..' in source.parts or not source.parts or source.parts[0] != 'Source'
            or not (project/source).is_file() or (project/source).is_symlink()
            or not (project/source).resolve().is_relative_to(project.resolve())):
        raise ValueError('Missing or unsafe Inform source: ' + str(source))
    groups = {kind: entities(project, kind, campus, records) for kind in ENTITY_FILES}
    def ref(owner,field,key,kind):
        if not isinstance(key,str) or key not in groups[kind]:
            raise ValueError(f'{owner}: {field} references missing {kind} record {key!r}')
    ref('world.json','start_location_id',world['start_location_id'],'Locations')
    for kind,records in groups.items():
        for key,row in records.items():
            for field,target in (('initial_location_id','Locations'),('assigned_worker_id','Characters'),('seller_id','Characters'),('list_owner_id','Characters'),('workstation_id','Items'),('merchandise_list_id','Items')):
                if field in row: ref(key,field,row[field],target)
            holder=row.get('initial_holder')
            if holder:
                target=holder.get('category')
                if target not in groups: raise ValueError(key+': invalid initial_holder category')
                ref(key,'initial_holder',holder.get('id'),target)
            for field in ('merchandise_ids','contents_ids'):
                for item in row.get(field,[]): ref(key,field,item,'Items')
            for direction,dest in row.get('connections',{}).items(): ref(key,'connection '+direction,dest,'Locations')
    for placement in campus['placements']:
        if not is_layout_v2(campus) and placement.get('location_id') is not None:
            ref(placement['id'],'location_id',placement['location_id'],'Locations')
    return tuple(groups.values())


def quote(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))


def give_components(path):
    """Read our existing single-item give definitions, preserving their SNBT."""
    match=re.fullmatch(r'give @s (minecraft:[a-z0-9_]+)\[(.*)\] 1',path.read_text().strip())
    if not match: raise ValueError('Unexpected Essentials give function: '+str(path))
    base,body=match.groups()
    components={}
    for part in re.split(r',(?=minecraft:[a-z0-9_]+=)',body):
        key,value=part.split('=',1); components[key]=value
    return base,components


def graphic_novel_components(project, record, data):
    """Bind one authored Story/PDF identity to the existing Graphic Novel item.

    The same component set is used for stocked rack displays and purchased
    items. This only describes the stack; authorization, portable PDF storage
    and the player's Books/Collection are owned by the live controller.
    """
    key = record.get('id')
    title = record.get('title') or record.get('name')
    relative = record.get('pdf')
    if (record.get('content-class') != 'graphic-novel' or record.get('minecraft_id') != 'cinter:graphic_novel'
            or not isinstance(key, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', key)
            or not isinstance(title, str) or not 1 <= len(title) <= 32
            or any(ord(ch) < 32 for ch in title)
            or not isinstance(relative, str) or '\\' in relative or ':' in relative):
        raise ValueError('Invalid authored Graphic Novel binding')
    rel = Path(relative)
    root = authored_root(Path(project))
    if rel.is_absolute() or '..' in rel.parts or rel.suffix.lower() != '.pdf':
        raise ValueError('Unsafe Graphic Novel PDF path')
    pdf = root / rel
    if (not pdf.is_file() or not pdf.resolve().is_relative_to(root.resolve())
            or any(path.is_symlink() for path in (pdf, *pdf.parents))):
        raise ValueError('Missing or linked Graphic Novel PDF')
    with pdf.open('rb') as stream:
        if stream.read(5) != b'%PDF-':
            raise ValueError('Graphic Novel content must be a PDF')
    base, components = give_components(Path(data)/'java_object_datapack/data/cinterforge/function/give/graphic_novel.mcfunction')
    if (base != 'minecraft:written_book' or components.get('minecraft:item_model') != '"cinterforge:graphic_novel"'
            or components.get('minecraft:custom_data') != '{cinterforge:{kind:"graphic_novel"}}'):
        raise ValueError('Incompatible shared Graphic Novel item definition')
    content = {'story': Path(project).name, 'thing': key, 'pdf': rel.as_posix(), 'pdf_sha256': sha(pdf)}
    components['minecraft:custom_data'] = quote({'cinterforge': {'kind': 'graphic_novel', **content}})
    components['minecraft:custom_name'] = quote({'text': title, 'italic': False})
    components['minecraft:written_book_content'] = quote({'title': title, 'author': 'CinterForge',
        'pages': [{'raw': {'text': 'Graphic Novel: '+title+'\nRead the PDF in your Books on Atlas once the Card is in your collection.'}}]})
    return base, components, content


def sale_stack(record,art,data):
    """Native stack or existing Essentials identity, never an invented item ID."""
    mid=record['minecraft_id']; key=record['id']; props=record
    if art['minecraft_id']!=mid: raise ValueError('Stale CraftU artwork mapping: '+key)
    funcs=data/'java_object_datapack/data/cinterforge/function'
    suffix=mid.split(':',1)[1]; components={}; base=mid
    if mid.startswith('cinter:'):
        function = art.get('java_give_function')
        path = funcs / function if function else None
        if path is not None and not path.resolve().is_relative_to(funcs.resolve()):
            raise ValueError('Unsafe Java give function: ' + key)
        if path is not None:
            base,components=give_components(path)
        else:
            # An inventory-only Education or as-yet-unimplemented CinterForge
            # item: retain the authored identity and icon as a paper proxy.
            base='minecraft:paper'
            components={'minecraft:item_model':quote(art['java_model']),
                        'minecraft:custom_data':'{cinterforge:{kind:"craftu_item",id:'+quote(suffix)+'}}'}
        if art.get('override_java_model'):
            components['minecraft:item_model']=quote(art['java_model'])
        components['minecraft:custom_name']=quote({'text':record['name'],'italic':False})
        model=json.loads(components['minecraft:item_model'])
        namespace,relative=model.split(':',1)
        if not (data/'java_object_resources/assets'/namespace/'items'/f'{relative}.json').is_file():
            raise ValueError('Missing sale item model: '+model)
    elif not mid.startswith('minecraft:'):
        raise ValueError('Unmapped merchandise: '+key)
    # Preserve the product/record distinction even when several biographies or
    # ordinary supplies share one base item. This does not fabricate a UCI.
    identity={'craftu_id':key,'product_key':props['product-key'],'minecraft_id':mid}
    if record.get('minecraft_variant'): identity['variant']=record['minecraft_variant']
    if record.get('reference_url'): identity['reference_url']=record['reference_url']
    metadata=quote(identity)[1:-1]
    if 'minecraft:custom_data' in components:
        if 'cinterforge:{' not in components['minecraft:custom_data']:
            raise ValueError('Unexpected Essentials item identity: '+key)
        components['minecraft:custom_data']=components['minecraft:custom_data'].replace('cinterforge:{','cinterforge:{'+metadata+',',1)
    else: components['minecraft:custom_data']='{cinterforge:{'+metadata+'}}'
    quantity = record.get('quantity', 1)
    if type(quantity) is not int or not 1 <= quantity <= 64:
        raise ValueError('Invalid sale quantity: ' + key)
    return item_stack(base,components,count=quantity)


def item_stack(base,components=None,count=1):
    return '{id:'+quote(base)+',count:'+str(count)+((',components:{'+','.join(quote(k)+':'+v for k,v in components.items())+'}') if components else '')+'}'


def faculty_offers(people,items,art,data):
    """Compile exactly the authored seller lists. Whiteboard is deferred."""
    expected={k for k,v in items.items() if v['kind'] in ('sale item','sale container')}
    seen=set(); offers={}; deferred=[]
    for key,person in people.items():
        listing=items[person['merchandise_list_id']]
        if listing['list_owner_id']!=key or set(listing['merchandise_ids'])!=set(person['merchandise_ids']):
            raise ValueError('Faculty merchandise list mismatch: '+key)
        recipes=[]
        for item_id in person['merchandise_ids']:
            if item_id in seen or item_id not in expected: raise ValueError('Duplicate/unknown merchandise: '+item_id)
            seen.add(item_id); record=items[item_id]; props=record
            if record['seller_id']!=key:
                raise ValueError('Merchandise seller mismatch: '+item_id)
            price=props['emerald-price']
            if type(price) is not int or not 1<=price<=64: raise ValueError('Invalid emerald price: '+item_id)
            if record.get('deferred', False):
                deferred.append(item_id); continue
            stack=sale_stack(record,art[item_id],data)
            recipes.append('{buy:'+item_stack('minecraft:emerald',count=price)+',sell:'+stack+',maxUses:2147483647,uses:0,xp:0,rewardExp:0b,priceMultiplier:0f,demand:0,specialPrice:0}')
        if not recipes: raise ValueError('Empty faculty trade list: '+key)
        offers[key]=recipes
    if seen!=expected: raise ValueError('Unassigned merchandise: '+str(sorted(expected-seen)))
    return offers,deferred


def sheltered_floor(local, x, y, z, bounds, allow_open=False):
    """Roof plus surrounding room walls, not just the schematic rectangle.

    The market stalls are deliberately open-sided, but still require a roof.
    Closed doors and windows count as room boundaries.
    """
    lx,lz,hx,hz=bounds
    if not (lx<x<hx and lz<z<hz): return False
    def solid(state):
        return bool(state) and state not in AIR and not fluid(state) and not any(
            k in state for k in ('torch','lantern','flower','carpet','banner','sign','button','lever','rail','ladder','chain'))
    if not any(solid(local.get((x,yy,z),'')) for yy in range(y+2,min(y+13,320))): return False
    if allow_open: return True
    if not solid(local.get((x,y-1,z),'')) or 'grass_block' in local.get((x,y-1,z),''): return False
    walls=0
    for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
        xx,zz=x+dx,z+dz
        while lx<=xx<=hx and lz<=zz<=hz:
            if solid(local.get((xx,y,zz),'')) and solid(local.get((xx,y+1,zz),'')):
                walls+=1; break
            xx+=dx; zz+=dz
    return walls>=3


def outdoor_lamp_runs(ox, oz, footprints, land=(-204,-204,203,203), reserved=None,
                      *, size=(2,3,1), spacing=10, batch_size=5, paths=None):
    """Sparse rows on open grounds. Avoid full model footprints, not just anchors."""
    a,b,c,d=ox+land[0],oz+land[1],ox+land[2],oz+land[3]
    w,_,depth=size
    if reserved is None: reserved=((ox+4,oz+31),(ox+4,oz+34))
    if paths is None:
        paths=[(ox-4,b,ox+4,d),(a,oz-4,c,oz+4)]
    def overlap(x,z,box,pad=0):
        lx,lz,hx,hz=box
        return x<=hx+pad and x+w-1>=lx-pad and z<=hz+pad and z+depth-1>=lz-pad
    def clear(x,z):
        return (a+5<=x and x+w-1<=c-4 and b+5<=z and z+depth-1<=d-4
                and not any(overlap(x,z,box,2) for box in footprints)
                and not any(overlap(x,z,box) for box in paths)
                and not any(x<=xx<x+w and z<=zz<z+depth for xx,zz in reserved))
    columns=set(range(a+5,c-4,spacing))
    if (w,depth,spacing)==(2,1,10):
        columns.update((c-5,ox-6,ox+6)) # Preserve legacy lamp grid.
    for x in sorted(columns):
        run=[]
        for z in range(b+9,d-4,spacing):
            if not clear(x,z):
                if run: yield x,run[0],len(run); run=[]
                continue
            run.append(z)
            if len(run)==batch_size: yield x,run[0],len(run); run=[]
        if run: yield x,run[0],len(run)


def outdoor_post_plan(plan, campus, index, config, origin, footprints, land, reserved):
    """Use the exact verified model dimensions when laying out the native batches."""
    info=resolved_light_post(campus,index)
    if not config.get('outdoor_lighting',True) or not plan.enabled(7): return 0,0
    ox,gy,oz=origin
    w,h,d=info['size']
    if not -64<=gy+1<=gy+h<=319: raise ValueError('Light post exceeds Java world height')
    paths=[]
    for step in config.get('steps',[]):
        if not isinstance(step,dict) or step.get('region') not in ('paths','water','moat','walls'): continue
        for row in config['regions'][step['region']]:
            a,_,b=row['from_xyz']; c,_,e=row['to_xyz']
            paths.append((ox+a-1,oz+b-1,ox+c+1,oz+e+1))
    runs=outdoor_lamp_runs(ox,oz,footprints,land,reserved,size=(w,h,d),spacing=info['spacing'],
                          batch_size=info['batch_size'],paths=paths or None)
    count=templates=0
    for x,z,n in runs:
        section=index['utilities'][f'path_{n}']
        plan.command(7,0,x,z,placement_command(section,(x,gy+1,z)))
        count+=n; templates+=1
    return count,templates


def authored_furnishings(plan,project,physical,locations,items,art,data,origin,occupied,free,floor,log,*,placements=None,config=None):
    """Furnish rooms, not a catalog showroom. Keep all building cells intact."""
    ox,gy,oz=origin
    if placements is None:
        placements=read_layout(project)['placements']
    bounds={p['id']:p['bounds_xz'] for p in placements}
    building_elevations={p['id']:elevation_for(p) for p in placements}
    config=config or {}; overrides=config.get('fixtures',{}); used=set()
    fixtures={}; shifted=[]; contents=set(); shelter_cache={}
    funcs=data/'java_object_datapack/data/cinterforge/function'
    def room(loc):
        if loc in physical: return loc
        match=[p['id'] for p in placements if p.get('location_id')==loc]
        if len(match)==1: return match[0]
        # IF upper-floor IDs are associated with their physical base building.
        if loc in config.get('room_placements', {}): return config['room_placements'][loc]
        parent=re.sub(r'-floor-\d+$','',loc)
        if parent in physical: return parent
        raise ValueError('No physical building for authored room: '+loc)
    def spot(key,loc,props=None,wall=False):
        props=props or {}; lp=locations[loc]
        override=overrides.get(key)
        parent=override['placement_id'] if override and 'placement_id' in override else room(loc)
        local=physical[parent]
        ax=ox+props.get('fixture-x',lp['x-position']); az=oz-props.get('fixture-y',lp['y-position']); ay=gy+props.get('fixture-z',lp['z-position'])+1+building_elevations[parent]
        lx,lz,hx,hz=bounds[parent]; lx+=ox;lz+=oz;hx+=ox;hz+=oz
        candidates=[]
        def sheltered(x,y,z):
            cache_key=(parent,x,y,z)
            if cache_key not in shelter_cache:
                shelter_cache[cache_key]=sheltered_floor(local,x,y,z,(lx,lz,hx,hz),parent in config.get('open_floor_places', []))
            return shelter_cache[cache_key]
        if override is not None:
            x,y,z=int_vector(override['position_xyz'],3,'Fixture position '+key)
            x+=ox;y+=gy;z+=oz;facing=override['facing']; dx,dz=DIRECTIONS[facing]
            if not (lx<x<hx and lz<z<hz and lx<x+dx<hx and lz<z+dz<hz and -64<=y<319 and
                    free(local,x,y,z) and floor(local,x,y,z) and free(local,x+dx,y,z+dz) and floor(local,x+dx,y,z+dz)):
                raise ValueError('Manual fixture position obstructed or outside building: '+key)
            if wall and not local.get((x-dx,y,z-dz)): raise ValueError('Manual wall fixture requires backing: '+key)
            occupied.update(((x,y,z),(x+dx,y,z+dz)));fixtures[key]=(loc,(x,y,z));used.add(key)
            return x,y,z,facing
        # Search actual schematic floors; prioritize authored level, not a
        # fixed four-block floor assumption. Require an accessible front cell.
        for y in range(max(gy-1,ay-12),min(319,ay+13)):
            for z in range(lz+1,hz):
                for x in range(lx+1,hx):
                    if not (free(local,x,y,z) and floor(local,x,y,z) and sheltered(x,y,z)):continue
                    for dx,dz,facing in ((0,-1,'north'),(1,0,'east'),(0,1,'south'),(-1,0,'west')):
                        xx,zz=x+dx,z+dz
                        if not (lx<xx<hx and lz<zz<hz and free(local,xx,y,zz) and floor(local,xx,y,zz) and sheltered(xx,y,zz)):continue
                        behind=local.get((x-dx,y,z-dz),'')
                        solid=bool(behind) and not any(k in behind for k in ('door','fence','glass','stairs','slab','ladder','water'))
                        if wall and not solid:continue
                        # Prefer wall-adjacent fixtures and avoid doorways.
                        if any('door' in local.get((x+u,y,z+v),'') for u,v in ((1,0),(-1,0),(0,1),(0,-1))):continue
                        cost=(abs(y-ay),not solid,abs(x-ax)+abs(z-az),x,y,z,facing)
                        candidates.append(cost)
        if not candidates:raise ValueError('No accessible furnishing cell: '+key+' in '+loc)
        _,_,_,x,y,z,facing=min(candidates)
        occupied.add((x,y,z))
        dx,dz={'north':(0,-1),'east':(1,0),'south':(0,1),'west':(-1,0)}[facing]
        occupied.add((x+dx,y,z+dz))  # reserve interaction space
        fixtures[key]=(loc,(x,y,z))
        if y!=ay: shifted.append((key,ay,y));log(f'{key}: authored grade Y={ay}, available schematic floor Y={y}')
        return x,y,z,facing
    def place(key,loc,state,nbt='',props=None):
        x,y,z,facing=spot(key,loc,props)
        plan.command(7,200,x,z,f'setblock {x} {y} {z} '+state.format(facing=facing)+nbt)
        return x,y,z,facing
    def demo_stack(record,kind):
        if kind=='book':
            return item_stack('minecraft:book',{'minecraft:custom_name':quote({'text':record['name'],'italic':False}), 'minecraft:custom_data':quote({'cinterforge':{'kind':'craftu_supply','craftu_id':record['id']}})})
        function={'card':'card','graphic_novel':'graphic_novel','binder':'binder'}[kind]
        base,components=give_components(funcs/'give'/f'{function}.mcfunction')
        components['minecraft:custom_name']=quote({'text':record['name'],'italic':False})
        components['minecraft:custom_data']=components['minecraft:custom_data'].replace('cinterforge:{','cinterforge:{craftu_id:'+quote(record['id'])+',',1)
        return item_stack(base,components)
    def slotted(stack,i):return '{Slot:'+str(i)+'b,'+stack[1:]
    # Actual equipment chests and their authored contents, including all three
    # 27-stack Dean reserve chests. A supply book/card without payload remains
    # a named local sample, not a fabricated linked PDF or UCI.
    for key,record in items.items():
        if record['kind']!='equipment chest':continue
        loc=record['initial_location_id']; props=record; inventory=[]
        reserve=props.get('emerald-reserve',0)
        if reserve:
            if not 0<reserve<=27*64: raise ValueError('Invalid emerald reserve: '+key)
            for i,start in enumerate(range(0,reserve,64)): inventory.append(slotted(item_stack('minecraft:emerald',count=min(64,reserve-start)),i))
        for i,child in enumerate(record.get('contents_ids',[]),len(inventory)):
            entry=items[child]
            if entry['initial_holder']['id']!=key or child in contents: raise ValueError('Equipment holder mismatch: '+child)
            contents.add(child); inventory.append(slotted(demo_stack(entry,'card' if 'card' in entry['name'].lower() else 'book'),i))
        if len(inventory)>27:raise ValueError('Chest overflow: '+key)
        nbt='{CustomName:'+quote({'text':record['name']})+',Items:['+','.join(inventory)+']}'
        place(key,loc,'minecraft:chest[facing={facing},type=single]',nbt,props)
    # Selected room equipment, not every variant in the sale list. These four
    # chemistry benches are specifically requested and use the existing proxies.
    def standin(key,loc,variant,position=None):
        if position is None:x,y,z,facing=spot(key,loc)
        else:x,y,z,facing=position;fixtures[key]=(loc,(x,y,z));occupied.add((x,y,z))
        mount=funcs/'standin/mount'/f'{variant}.mcfunction'
        text=mount.read_text(); payload=next(line.split('run summon minecraft:item_display ~ ~ ~ ',1)[1] for line in text.splitlines() if 'run summon minecraft:item_display ~ ~ ~ ' in line)
        yaw={'north':180,'east':270,'south':0,'west':90}[facing]
        payload=payload.replace('$(yaw)',str(yaw))
        plan.command(7,201,x,z,f'execute positioned {x+.5} {y+.5} {z+.5} unless entity @e[type=minecraft:item_display,tag=craftu.standin.{variant},distance=..0.2] run summon minecraft:item_display ~ ~ ~ '+payload)
        if 'craftu.standin.solid' in payload:plan.command(7,200,x,z,f'setblock {x} {y} {z} minecraft:barrier')
    for fixture in config.get('standins', []):
        record = items[fixture['item_id']]
        variant = record['minecraft_id'].split(':', 1)[1]
        if not art[record['id']].get('java_standin'):
            raise ValueError('Missing stand-in mapping: ' + record['id'])
        standin(fixture['id'], record['initial_location_id'], variant)
    selected = config.get('department_furnishings', {})
    for loc,blocks in selected.items():
        if loc not in locations or not isinstance(blocks,list) or len(set(blocks))!=len(blocks): raise ValueError('Invalid department furnishing list: '+loc)
        for block in blocks:
            if not isinstance(block,str) or not re.fullmatch(r'[a-z0-9_]+',block): raise ValueError('Invalid department furnishing block')
            place('fixture-'+loc+'-'+block,loc,'minecraft:'+block)
    # The explicitly authored demonstration objects use existing object
    # identities and display functions. A Binder is portable, stored in a chest.
    binder=items[config['demonstrations']['binder']]; sample=items[config['demonstrations']['sample_card']]
    if binder['contents_ids']!=[sample['id']]:raise ValueError('Unexpected demonstration Binder contents')
    base,components=give_components(funcs/'give/binder.mcfunction')
    components['minecraft:custom_name']=quote({'text':binder['name'],'italic':False})
    components['minecraft:bundle_contents']='['+demo_stack(sample,'card')+']'
    place(binder['id'],binder['initial_location_id'],'minecraft:chest[facing={facing},type=single]', '{CustomName:'+quote({'text':binder['name']})+',Items:['+slotted(item_stack(base,components),0)+']}')
    contents.add(sample['id'])
    collection=items[config['demonstrations']['collection']]
    x,y,z,_=place(collection['id'],collection['initial_location_id'],'minecraft:shulker_box[facing=up]', '{components:{"minecraft:custom_data":{cinterforge:{kind:"collection"}}},CustomName:'+quote({'text':collection['name']})+'}')
    plan.command(7,201,x,z,f'execute positioned {x+.5} {y+.5} {z+.5} run function cinterforge:visual/attach_collection')
    rack=items[config['demonstrations']['rack']]; novel=items[config['demonstrations']['sample_novel']]
    if rack['contents_ids']!=[novel['id']]:raise ValueError('Unexpected demonstration rack contents')
    x,y,z,_=place(rack['id'],rack['initial_location_id'],'minecraft:chiseled_bookshelf[facing={facing},slot_0_occupied=true]', '{components:{"minecraft:custom_data":{cinterforge:{kind:"magazine_rack"}}},Items:['+slotted(demo_stack(novel,'graphic_novel'),0)+']}')
    plan.command(7,201,x,z,f'execute positioned {x+.5} {y+.5} {z+.5} run function cinterforge:visual/attach_magazine_rack')
    contents.add(novel['id'])
    terminal=items[config['demonstrations']['terminal']]
    x,y,z,facing=spot(terminal['id'],terminal['initial_location_id'],wall=True)
    dx,dz={'north':(0,-1),'east':(1,0),'south':(0,1),'west':(-1,0)}[facing]
    # Native Terminal mount faces the viewer with its backing behind it.
    yaw={'north':0,'east':90,'south':180,'west':-90}[facing]
    payload=next(line.split('run summon minecraft:item_display ~ ~ ~ ',1)[1] for line in (funcs/'terminal/mount/1.mcfunction').read_text().splitlines() if 'run summon minecraft:item_display ~ ~ ~ ' in line).replace('$(yaw)',str(yaw))
    tx,tz=x+.5-dx*.5,z+.5-dz*.5
    plan.command(7,201,x,z,f'execute positioned {tx} {y+.5} {tz} unless entity @e[type=minecraft:item_display,tag=cinterforge.terminal,distance=..0.2] run summon minecraft:item_display ~ ~ ~ '+payload)
    # Central quad has a monument at its center; choose an adjacent open path.
    camera=items[config['demonstrations']['camera']]; cx,cy,cz=relative_position(config['camera_xyz'],origin,'camera_xyz')
    if any(x0<=cx-ox<=x1 and z0<=cz-oz<=z1 for x0,z0,x1,z1 in bounds.values()):raise ValueError('Camera overlaps campus building')
    standin(camera['id'],camera['initial_location_id'],'education_camera',(cx,cy,cz,'north'))
    sign=items[config['demonstrations']['sign']]; sx,sy,sz=relative_position(config['sign_xyz'],origin,'sign_xyz')
    fixtures[sign['id']]=(sign['initial_location_id'],(sx,sy,sz))
    if not plan.enabled(11) or not config.get('map_labels',True):
        outer,_=campus_bounds(read_layout(project))
        world_bounds=[ox+outer[0],oz+outer[1],ox+outer[2],oz+outer[3]]
        back=map_sign_back('[Campus]',config['welcome_sign']['name'],world_bounds) if config.get('map_labels',True) else None
        plan.command(7,200,sx,sz,map_sign_command((sx,sy,sz),config['welcome_sign']['lines'],back,8))
    if set(overrides)!=used: raise ValueError('Unknown or unused fixture overrides: '+str(sorted(set(overrides)-used)))
    expected={key for key,record in items.items() if record['kind'] not in ('sale item','sale container','workstation','merchandise list')}
    if expected!=(set(fixtures)|contents)&expected:raise ValueError('Unaccounted authored furnishings: '+str(sorted(expected-set(fixtures)-contents)))
    log(f'CraftU equipment: {len(expected)} authored records accounted for; {len(fixtures)} fixture placements, {len(contents)} contained records, {len(shifted)} adjusted floor heights')
    return fixtures,contents,shifted

def relative_position(value,origin,label):
    pos=tuple(a+b for a,b in zip(int_vector(value,3,label),origin))
    if not -64<=pos[1]<=319: raise ValueError(label+' outside world height')
    return pos


def map_sign_back(marker,name,bounds):
    a,b,c,d=bounds
    return [marker,name,f'{a} {b}',f'{c} {d}']


def map_sign_command(position,front,back,rotation):
    x,y,z=position
    def messages(lines):
        return '['+','.join('{text:'+json.dumps(text,ensure_ascii=False)+'}' for text in lines)+']'
    body='front_text:{messages:'+messages(front)+'}'
    if back is not None: body+=',back_text:{messages:'+messages(back)+'}'
    return f'setblock {x} {y} {z} minecraft:oak_sign[rotation={rotation}]{{{body}}}'


def campus_map_signs(campus,locations,origin,reserved):
    """Physical signs label real building footprints, even when nobody lives there.
    Optional authored atlas_name/atlas_sign_xyz override the inferred defaults.
    """
    import textwrap
    ox,gy,oz=origin; _,land=campus_bounds(campus)
    bounds=[(ox+p['bounds_xz'][0],oz+p['bounds_xz'][1],ox+p['bounds_xz'][2],oz+p['bounds_xz'][3]) for p in campus['placements']]
    used=set(reserved); result=[]
    for p,(a,b,c,d) in zip(campus['placements'],bounds):
        name=p.get('atlas_name',locations.get(p.get('location_id'),{}).get('name') or p['id'].replace('-',' ').title())
        if name is False: continue
        if not isinstance(name,str) or not name.strip() or len(name.encode('utf-8'))>256 or any(ord(ch)<32 for ch in name):
            raise ValueError('Invalid atlas_name: '+p['id'])
        name=name.strip(); cx=(a+c)//2; cz=(b+d)//2
        def clear(x,z):
            return (ox+land[0]<x<ox+land[2] and oz+land[1]<z<oz+land[3]
                    and a-2<=x<=c+2 and b-2<=z<=d+2 and (x,z) not in used
                    and not any(x0<=x<=x1 and z0<=z<=z1 for x0,z0,x1,z1 in bounds))
        if 'atlas_sign_xyz' in p:
            pos=relative_position(p['atlas_sign_xyz'],origin,'Atlas sign '+p['id']); x,y,z=pos
            if not clear(x,z): raise ValueError('Atlas sign must be on open land next to building: '+p['id'])
            rotation=8
        else:
            # Prefer the central paths, then other faces and edges. Avoid all
            # footprints, existing fixtures and signs. Keep 1 block of clearance.
            candidates=[(cx,d+1,0),(a-1,cz,12),(c+1,cz,4),(cx,b-1,8)]
            candidates.sort(key=lambda q:abs(q[0]-ox)+abs(q[1]-oz))
            candidates += [(x,z,r) for offset in (1,2) for x,z,r in
                ([(i,b-offset,8) for i in range(a,c+1)]+[(i,d+offset,0) for i in range(a,c+1)]+[(a-offset,i,12) for i in range(b,d+1)]+[(c+offset,i,4) for i in range(b,d+1)])]
            found=next((q for q in candidates if clear(q[0],q[1])),None)
            if found is None: raise ValueError('No space for Atlas sign; set atlas_sign_xyz or atlas_name:false: '+p['id'])
            x,z,rotation=found; y=gy+1
        used.add((x,z)); front=textwrap.wrap(name,width=15,break_long_words=True,break_on_hyphens=False)[:4]
        front+=['']*(4-len(front))
        result.append(((x,y,z),map_sign_command((x,y,z),front,map_sign_back('[Place]',name,(a,b,c,d)),rotation)))
    return result


def section_position(p, dimensions, section, origin):
    ox,gy,oz=origin; w,_,d=dimensions; sx,_,sz=p['scale_xyz']; a,b,_,_=p['bounds_xz']
    dx,dy,dz=section['offset']; rotation=rotation_for(p)
    rx,rz=rotated_xz(dx,dz,w*sx,d*sz,rotation)
    x,y,z=ox+a+rx,gy+elevation_for(p)-p['source_grade_y']+dy,oz+b+rz
    sw,_,sd=section['size']
    # Native rotation is around the section origin. Load from the lowest
    # occupied corner so negative rotated extents remain in the ticket window.
    lx=x-(sd-1 if rotation==90 else sw-1 if rotation==180 else 0)
    lz=z-(sd-1 if rotation==180 else sw-1 if rotation==270 else 0)
    return (x,y,z), (lx,lz)


class OrderedPlan(Plan):
    """Retain exact command order, coalescing only consecutive chunk windows."""
    def __init__(self):
        super().__init__([])
        self.sequence = defaultdict(int)
        self.last_tile = {}

    def command(self, phase, order, x, z, command):
        if not self.enabled(phase): return
        tile=(x//TILE,z//TILE)
        if self.last_tile.get(phase)!=tile:
            self.sequence[phase]+=1
            self.last_tile[phase]=tile
        self.groups[phase,self.sequence[phase],tile].append(command)


def layout_xyz(anchor, origin):
    return tuple(a+b for a,b in zip(int_vector(anchor,3,'Placement anchor'),origin))


def grid_anchors(row):
    a=int_vector(row['from'],3,'Grid from'); b=int_vector(row['to'],3,'Grid to')
    steps=[row.get(k,1) for k in ('xStep','yStep','zStep')]
    if any(type(v) is not int or v<=0 for v in steps): raise ValueError('Grid steps must be positive integers')
    if any(x>y for x,y in zip(a,b)): raise ValueError('Grid bounds are inverted')
    # Deterministic order: Y, then Z, then X. Endpoints are inclusive if reached.
    for y in range(a[1],b[1]+1,steps[1]):
        for z in range(a[2],b[2]+1,steps[2]):
            for x in range(a[0],b[0]+1,steps[0]):
                yield [x,y,z]


def create_layout_v2(campus,origin,output,structures,data,people,items,art,offers,log=print,*,project=None,story_mode=False,previous_origin=None):
    """Execute the author's operations, without inferring or rejecting geometry."""
    index=load_structure_index(structures) if campus['placements'] else {'variants': {}}
    plan=OrderedPlan(); config=campus['construction']; ox,gy,oz=origin
    resolved={(p['layout_group'],p['layout_key']):p for p in campus['placements']}
    funcs=Path(data)/'java_object_datapack/data/cinterforge/function'
    warnings=0
    def warn(message):
        nonlocal warnings
        warnings+=1; log('WARNING: '+message)
    for message in campus.get('placement_warnings',[]): warn(message)
    footprints=[]
    for p in campus['placements']:
        if p['layout_group']=='grids': continue
        a,b,c,d=p['bounds_xz']
        for key,(x,z,x1,z1) in footprints:
            if a<=x1 and x<=c and b<=z1 and z<=d:
                warn(f'Schematic footprints overlap: {key} and {p["id"]}; authored order retained')
        footprints.append((p['id'],(a,b,c,d)))
    def emit(phase,pos,command):
        x,y,z=pos
        # Native world height is not a creative constraint: tell the author that
        # Java will reject the command, then still send it.
        if not -64<=y<=319: warn(f'Outside native world height at {pos}: {command[:180]}')
        plan.command(phase,0,x,z,command)
    def setblock(phase,pos,state,nbt='',*,strict=True):
        if not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_./-]+(?:\[[a-z0-9_=,.-]+\])?',state):
            raise ValueError('Invalid native block state: '+str(state))
        emit(phase,pos,'setblock '+' '.join(map(str,pos))+' '+state+nbt+(' strict' if strict else ''))
    def sample_stack(record,kind):
        if kind=='graphic_novel' and record.get('pdf'):
            if project is None: raise ValueError('Graphic Novel requires its authored Story project')
            base, components, _ = graphic_novel_components(project,record,data)
            return item_stack(base,components)
        if kind=='book':
            return item_stack('minecraft:book',{'minecraft:custom_name':quote({'text':record['name'],'italic':False}), 'minecraft:custom_data':quote({'cinterforge':{'kind':'craftu_supply','craftu_id':record['id']}})})
        base,components=give_components(funcs/'give'/f'{kind}.mcfunction')
        components['minecraft:custom_name']=quote({'text':record['name'],'italic':False})
        components['minecraft:custom_data']=components['minecraft:custom_data'].replace('cinterforge:{','cinterforge:{craftu_id:'+quote(record['id'])+',',1)
        return item_stack(base,components)
    def slotted(stack,i): return '{Slot:'+str(i)+'b,'+stack[1:]
    def chest_nbt(record):
        if not record: return ''
        contents=[]; reserve=record.get('emerald-reserve',0)
        for start in range(0,reserve,64): contents.append(item_stack('minecraft:emerald',count=min(64,reserve-start)))
        for child in record.get('contents_ids',[]):
            entry=items[child]; contents.append(sample_stack(entry,'card' if 'card' in entry['name'].lower() else 'book'))
        if len(contents)>27: warn('Chest contains more than 27 authored stacks: '+record['id'])
        return '{CustomName:'+quote({'text':record['name']})+',Items:['+','.join(slotted(v,i) for i,v in enumerate(contents))+']}'
    def visual(phase,pos,payload,*,offset=(.5,.5,.5),story_key=None):
        coords=' '.join(str(v+d) for v,d in zip(pos,offset))
        if story_mode and story_key is not None:
            tag='cinterforge.story_object.'+story_key
            if not re.fullmatch(r'[a-z0-9_.-]+',tag): raise ValueError('Invalid Story object identity')
            target=f'@e[type=minecraft:item_display,tag={tag},distance=..0.25]'
            emit(phase,pos,f'execute positioned {coords} if entity {target} run kill {target}')
            payload=payload.replace('Tags:[','Tags:['+quote(tag)+',',1)
        emit(phase,pos,f'summon minecraft:item_display {coords} '+payload)
    def mount_payload(path,yaw):
        return next(line.split('run summon minecraft:item_display ~ ~ ~ ',1)[1] for line in path.read_text().splitlines() if 'run summon minecraft:item_display ~ ~ ~ ' in line).replace('$(yaw)',str(yaw))
    def object_at(phase,key,row,pos):
        obj=row['object']; facing=row.get('facing','north'); record=items.get(key,{})
        if facing not in DIRECTIONS: raise ValueError('Unknown facing: '+str(facing))
        x,y,z=pos; yaw={'north':180,'east':270,'south':0,'west':90}[facing]
        if obj.startswith('minecraft:'):
            nbt=''
            if obj.split('[')[0]=='minecraft:chest' and record.get('kind')=='equipment chest':
                if '[' not in obj: obj+=f'[facing={facing},type=single]'
                nbt=chest_nbt(record)
            elif row.get('lines') is not None and obj.startswith('minecraft:oak_sign'):
                back=row.get('back_lines')
                if 'map_marker' in row:
                    marker=row['map_marker']; a,b,c,d=marker['bounds_xz']; back=map_sign_back(marker['type'],marker['name'],(ox+a,oz+b,ox+c,oz+d))
                emit(phase,pos,map_sign_command(pos,row['lines'],back,row.get('sign_rotation',8))+(' strict' if row.get('strict',True) else '')); return
            elif 'facing' in row and '[' not in obj:
                obj+=f'[facing={facing}]'
            setblock(phase,pos,obj,nbt,strict=row.get('strict',True)); return
        if not re.fullmatch(r'(?:cinter|cinterforge):[a-z0-9_]+',obj): raise ValueError('Unknown object ID: '+obj)
        name=obj.split(':',1)[1]
        if name=='workstation':
            key=record.get('assigned_worker_id'); model=art.get(record.get('id'),{}).get('workstation_model')
            if not key or not model: raise ValueError('Workstation requires an authored workstation record')
            setblock(phase,pos,f'minecraft:lectern[facing={facing}]','{components:{"minecraft:custom_data":{cinterforge:{kind:"craftu_workstation",faculty:'+quote(key)+'}},"minecraft:item_model":'+quote(model)+'}}')
            skin={'Tags':['craftu.lectern','craftu.lectern.'+key],'billboard':'fixed','item_display':'none','Rotation':[float(yaw),0.0],'item':{'id':'minecraft:paper','count':1,'components':{'minecraft:item_model':model,'minecraft:custom_data':{'faculty':key}}},'transformation':{'translation':[0.0,0.006,0.0],'left_rotation':[0.0,0.0,0.0,1.0],'right_rotation':[0.0,0.0,0.0,1.0],'scale':[1.012,1.012,1.012]},'view_range':3.0}
            visual(phase,pos,re.sub(r'(?<![\w"])(-?\d+\.\d+)(?=[,}\]])',r'\1f',quote(skin))); return
        if name=='arcade':
            setblock(phase,pos,f'minecraft:lectern[facing={facing}]','{components:{"minecraft:custom_data":{cinterforge:{kind:"cinterforge"}},"minecraft:item_model":"cinterforge:cinterforge"}}')
            payload=mount_payload(funcs/'visual/attach_cinterforge.mcfunction',yaw)
            payload=payload.replace('billboard:"fixed",','billboard:"fixed",Rotation:['+str(yaw)+'f,0f],',1)
            visual(phase,pos,payload,offset=(.5,1.5,.5),story_key=key)
            # A display entity cannot receive right clicks. The invisible native
            # interaction volume owns the cabinet's two-block hit surface.
            if story_mode:
                tag='cinterforge.story_arcade.'+key
                if not re.fullmatch(r'[a-z0-9_.-]+',tag): raise ValueError('Invalid Arcade identity')
                coords=f'{x+.5} {y} {z+.5}'
                target=f'@e[type=minecraft:interaction,tag={tag},distance=..0.25]'
                emit(phase,pos,f'execute positioned {coords} if entity {target} run kill {target}')
                emit(phase,pos,f'summon minecraft:interaction {coords} {{Tags:["{tag}"],width:1.02f,height:2.0f,response:1b}}')
            return
        if name=='map':
            width,height=row.get('width'),row.get('height')
            if any(type(v) is not int or not 1<=v<=16 for v in (width,height)) or row.get('scope','world')!='world':
                raise ValueError('Invalid world Map dimensions or scope')
            # A distinct native display, not a Terminal or a CraftU inventory icon.
            # Static grass-green placeholder until the Atlas renderer supplies the texture.
            # Block displays are corner-anchored. A wall Map has a native
            # rectangular static surface AND one independently tagged display
            # for later Atlas imagery. The backing makes the default grass-green
            # screen visible even before a client renders the display entity.
            dx,dz=DIRECTIONS[facing]
            px=x+.5-width/2 if dz else x+.5-.03125
            pz=z+.5-width/2 if dx else z+.5-.03125
            if row.get('wall_mounted', False):
                # Use whole backing blocks, not a half-block overlap with the
                # wall. Leave a full 1/16 block air gap in front of the backing.
                left=x-width//2 if dz else x
                front=z-width//2 if dx else z
                right=left+(width-1 if dz else 0)
                back=front+(width-1 if dx else 0)
                emit(phase,pos,f'fill {left} {y} {front} {right} {y+height-1} {back} minecraft:green_concrete')
                px=left if dz else x+(1.0625 if dx>0 else -.125)
                pz=front if dx else z+(1.0625 if dz>0 else -.125)
            scale=[width,height,.0625] if dz else [.0625,height,width]
            payload={'Tags':['cinterforge.map','cinterforge.story_map.'+key], 'block_state':{'Name':'minecraft:green_concrete'}, 'billboard':'fixed', 'width':float(width*2), 'height':float(height), 'transformation':{'translation':[0.0,0.0,0.0],'left_rotation':[0.0,0.0,0.0,1.0],'right_rotation':[0.0,0.0,0.0,1.0],'scale':scale},'view_range':4.0}
            # Exact SNBT floating-point scale (including integer-valued dimensions).
            payload['transformation']['scale']=[float(v) for v in scale]
            snbt=re.sub(r'(?<![\w"])(-?\d+\.\d+)(?=[,}\]])',r'\1f',quote(payload))
            target=f'@e[type=minecraft:block_display,tag=cinterforge.story_map.{key},distance=..0.25]'
            emit(phase,pos,f'execute positioned {px} {y} {pz} if entity {target} run kill {target}')
            emit(phase,pos,f'summon minecraft:block_display {px} {y} {pz} '+snbt); return
        if name=='terminal':
            size=str(row.get('size','1'))
            if size not in ('1','2','3','4','sm','med','lg','xl'): raise ValueError('Invalid terminal size: '+size)
            dx,dz=DIRECTIONS[facing]; terminal_yaw={'north':0,'east':90,'south':180,'west':-90}[facing]
            visual(phase,pos,mount_payload(funcs/'terminal/mount'/f'{size}.mcfunction',terminal_yaw),offset=(.5-dx*.5,.5,.5-dz*.5),story_key=key); return
        if name=='collection':
            setblock(phase,pos,'minecraft:shulker_box[facing=up]','{components:{"minecraft:custom_data":{cinterforge:{kind:"collection"}}}}')
            payload=mount_payload(funcs/'visual/attach_collection.mcfunction',yaw)
            visual(phase,pos,payload,story_key=key); return
        if name=='magazine_rack':
            children=record.get('contents_ids',[]); inv=[slotted(sample_stack(items[c],'graphic_novel'),i) for i,c in enumerate(children)]
            state=f'minecraft:chiseled_bookshelf[facing={facing}'+''.join(f',slot_{i}_occupied=true' for i in range(len(inv)))+']'
            setblock(phase,pos,state,'{components:{"minecraft:custom_data":{cinterforge:{kind:"magazine_rack"}}},Items:['+','.join(inv)+']}')
            visual(phase,pos,mount_payload(funcs/'visual/attach_magazine_rack.mcfunction',yaw),offset=(.5,1.5,.5),story_key=key); return
        if name=='binder':
            base,components=give_components(funcs/'give/binder.mcfunction')
            components['minecraft:bundle_contents']='['+','.join(sample_stack(items[c],'card') for c in record.get('contents_ids',[]))+']'
            setblock(phase,pos,f'minecraft:chest[facing={facing},type=single]','{Items:['+slotted(item_stack(base,components),0)+']}'); return
        if name=='camera': name='education_camera'
        mount=funcs/'standin/mount'/f'{name}.mcfunction'
        if mount.is_file():
            payload=mount_payload(mount,yaw)
            if 'craftu.standin.solid' in payload: setblock(phase,pos,'minecraft:barrier')
            visual(phase,pos,payload); return
        raise ValueError('No registered physical representation for '+obj)
    def place(phase,group,key,row,anchor):
        if 'path' in row and 'object' in row: raise ValueError('Specify path or object, not both')
        if 'path' in row:
            p=resolved.get((group,key))
            if p is None: raise ValueError('Unresolved schematic: '+str(row['path']))
            variant=variant_key(p['source_name']+'/Asset.schem',tuple(p['scale_xyz']))
            entry=index['variants'].get(variant)
            if not entry or entry['source_sha256']!=p['source_sha256']:
                # Integrity errors are not artist-level conflicts.
                raise RuntimeError('Missing/current native structure variant: '+variant)
            # Resolved model bounds are centered on the authored anchor. Shift
            # by the exact grid delta without recomputing geometry or snapping.
            dx,dy,dz=(v-a for v,a in zip(anchor,p['anchor']))
            offset_origin=(ox+dx,gy+dy,oz+dz)
            dims=tuple(v//scale for v,scale in zip(entry['dimensions'],p['scale_xyz']))
            for section in entry['sections']:
                pos,(lx,lz)=section_position(p,dims,section,offset_origin)
                if not -64<=pos[1]<=pos[1]+section['size'][1]-1<=319:
                    warn(f'{group}/{key}: schematic section outside Java height at {pos}')
                plan.command(phase,0,lx,lz,placement_command(section,pos,rotation=rotation_for(p)))
        elif 'object' in row: object_at(phase,key,row,layout_xyz(anchor,origin))
    def person_at(phase,key,row):
        pos=layout_xyz(row['anchor'],origin); x,y,z=pos; person=people.get(key)
        if person is None:
            raise ValueError('No character definition: '+key)
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*',key): raise ValueError('Invalid character ID')
        facing=row.get('facing','north'); yaw={'north':180,'east':270,'south':0,'west':90}[facing]
        if story_mode:
            # Reuse the existing Cinter visual, but do not install the default
            # emerald shop or allow vanilla trades outside Story transactions.
            tag='cinterforge.story_person.'+key
            target=f'@e[type=minecraft:villager,tag={tag},distance=..2,sort=nearest,limit=1]'
            prefix=f'execute positioned {x+.5} {y} {z+.5} '
            name=quote(person['name'])
            # Authored Story characters are controlled by the Character SDK.
            # Generic non-Story villagers still use vanilla AI.
            stationary = project is not None and project.name == LOBBY_PROJECT and key == 'cinter'
            tags = quote(tag) + ',"cinterforge.character"' + (',"cinterforge.stationary_vendor"' if stationary else '')
            no_ai = '1b'
            # Preserve the native job-site binding and Story-owned purchases.
            station_id = person.get('workstation_id')
            station = campus.get('things', {}).get(station_id)
            station_record = items.get(station_id, {})
            brain = ''
            profession = 'minecraft:nitwit'
            experience = ''
            level = 1
            if station and station.get('object') in ('cinter:arcade', 'cinterforge:arcade', 'cinter:workstation', 'cinterforge:workstation'):
                if station_record.get('assigned_worker_id') != key:
                    raise ValueError('Story workstation assignment mismatch: ' + key)
                nx, ny, nz = layout_xyz(station['anchor'], origin)
                profession = 'minecraft:librarian'
                level = 5
                experience = ',Xp:250'
                brain = f',Brain:{{memories:{{"minecraft:job_site":{{value:{{dimension:"minecraft:overworld",pos:[I;{nx},{ny},{nz}]}}}}}}}}'
            emit(phase,pos,prefix+f'if entity {target} run kill {target}')
            emit(phase,pos,f'summon minecraft:villager {x+.5} {y} {z+.5} {{Tags:[{tags}],CustomName:{{text:{name}}},CustomNameVisible:1b,PersistenceRequired:1b,NoAI:{no_ai},Rotation:[{yaw}f,0f],VillagerData:{{type:"minecraft:plains",profession:"{profession}",level:{level}}}{experience}{brain},Offers:{{Recipes:[]}}}}')
            if person.get('character-asset')=='CINTERASST20261127175052#CINTERen':
                emit(phase,pos,'scoreboard players add #next cf_id 1')
                emit(phase,pos,prefix+f'run scoreboard players operation {target} cf_id = #next cf_id')
                emit(phase,pos,prefix+f'run tag {target} add cinterforge.cinter_initialized')
                emit(phase,pos,prefix+f'run tag {target} add cinterforge.cinter')
                if stationary:
                    # Persist the single current vendor identity across chunk unloads.
                    emit(phase,pos,'scoreboard players operation #lobby_vendor cf_id = #next cf_id')
            return
        tag='craftu.'+key; recipes=offers.get(key,[]); groups=[]; batch=[]; length=0
        for recipe in recipes:
            if batch and length+len(recipe)>18000: groups.append(batch); batch=[]; length=0
            batch.append(recipe); length+=len(recipe)+1
        if batch: groups.append(batch)
        first='['+','.join(groups[0] if groups else [])+']'
        station=campus.get('things',{}).get(person.get('workstation_id'))
        brain=''
        if station:
            nx,ny,nz=layout_xyz(station['anchor'],origin)
            brain=f',Brain:{{memories:{{"minecraft:job_site":{{value:{{dimension:"minecraft:overworld",pos:[I;{nx},{ny},{nz}]}}}}}}}}'
        name=quote(person['name']); prefix=f'execute positioned {x+.5} {y} {z+.5} '
        target=f'@e[type=minecraft:villager,tag={tag},distance=..8,sort=nearest,limit=1]'
        emit(phase,pos,f'summon minecraft:villager {x+.5} {y} {z+.5} {{Tags:["craftu.faculty","{tag}"],CustomName:{{text:{name}}},CustomNameVisible:1b,PersistenceRequired:1b,Rotation:[{yaw}f,0f],VillagerData:{{type:"minecraft:plains",profession:"minecraft:librarian",level:5}},Xp:250{brain},Offers:{{Recipes:{first}}}}}')
        for batch in groups[1:]:
            emit(phase,pos,'data modify storage cinterforge:craftu trade_batch set value ['+','.join(batch)+']')
            emit(phase,pos,prefix+f'run data modify entity {target} Offers.Recipes append from storage cinterforge:craftu trade_batch[]')
        if recipes: emit(phase,pos,prefix+f'if data entity {target} Offers.Recipes[{len(recipes)-1}] unless data entity {target} Offers.Recipes[{len(recipes)}]')
    def one(phase,group,key,row,anchor=None):
        try:
            if group=='people': person_at(phase,key,row)
            else: place(phase,group,key,row,anchor if anchor is not None else row['anchor'])
        except (ValueError,KeyError,TypeError,OSError,StopIteration) as error:
            warn(f'{group}/{key}: {error}; continuing')
    def corner(v):
        x,y,z=v
        return (ox+x,319 if y=='world_top' else -64 if y=='world_bottom' else gy+y,oz+z)
    cleanup_min=min([gy]+[gy+p['anchor'][1]-p['source_grade_y']+p.get('source_min_y',0) for p in campus['placements']])
    fills=layout_fills(config)
    for rows in fills.values():
        for row in rows:
            try: cleanup_min=min(cleanup_min,corner(row['from_xyz'])[1])
            except (KeyError,TypeError,ValueError): pass  # logged when executing the fill
    # Lobby construction is a destructive reset of its bounded authored build,
    # not a live SDK reload. Remove the old display entities AND their barriers
    # before any replacement can run the native visual maintenance tick.
    if story_mode and project is not None and project.name == 'STORY-Lets-All-Go-to-the-Lobby':
        phase=90; plan.steps.append(phase); plan.names[phase]='Clear previous Lobby'
        # A villager can have wandered far beyond either construction footprint.
        # Native selectors without spatial limits cover all loaded matching entities.
        plan.command(phase,0,ox,oz,'kill @e[type=minecraft:villager,tag=cinterforge.story_person.cinter]')
        a,b,c,d=campus['overall_xz']
        top=max([0]+[row.get('bounds_y',[0,0])[1] for row in campus['places'].values() if not row.get('unbounded')])
        origins=[tuple(origin)]
        if previous_origin is not None and tuple(previous_origin)!=tuple(origin): origins.insert(0,tuple(previous_origin))
        for px,py,pz in origins:
            low=max(-64,py); high=min(319,py+top)
            for _,(x,z,x1,z1) in tiles(px+a,pz+b,px+c,pz+d):
                box=f'x={x},y={low},z={z},dx={x1-x},dy={high-low},dz={z1-z}'
                plan.command(phase,0,x,z,f'kill @e[type=!minecraft:player,{box}]')
                plan.command(phase,0,x,z,f'fill {x} {low} {z} {x1} {high} {z1} minecraft:air')
            # Clear only the authored slab, not the grass beneath the entrance.
            for row in fills.get('floor',[]):
                x,y,z=row['from_xyz']; x1,y1,z1=row['to_xyz']
                if type(y) is int and type(y1) is int and -64<=py+y<=py+y1<=319:
                    for _,(u,v,u1,v1) in tiles(px+x,pz+z,px+x1,pz+z1):
                        plan.command(phase,0,u,v,f'fill {u} {py+y} {v} {u1} {py+y1} {v1} minecraft:air')
    for i,step in enumerate(config['steps']):
        phase=100+i; plan.steps.append(phase)
        plan.names[phase]=' '.join(str(step if isinstance(step,str) else step.get('fill',step.get('region',step.get('grid',step))) if isinstance(step,dict) else step).splitlines())
        if isinstance(step,str) and step in ('places','things','people'):
            for key in campus['record_order'][step]: one(phase,step,key,campus[step][key])
        elif isinstance(step,str) and step in ('cleanup','final_cleanup'):
            a,b,c,d=campus['overall_xz']; low=max(-64,min(319,cleanup_min))
            for _,(x,z,x1,z1) in tiles(ox+a,oz+b,ox+c,oz+d):
                box=f'x={x},y={low},z={z},dx={x1-x},dy={319-low},dz={z1-z}'
                kinds=('!minecraft:player',) if step=='cleanup' else ('#cinterforge:craftu_hostile','minecraft:item','minecraft:experience_orb')
                for kind in kinds: plan.command(phase,0,x,z,f'kill @e[type={kind},{box}]')
        elif isinstance(step,dict) and ('fill' in step or 'region' in step):
            key=step.get('fill',step.get('region'))
            if key not in fills: warn(f'Unknown fill: {key}'); continue
            for row in fills[key]:
                try:
                    x,y,z=corner(row['from_xyz']); x1,y1,z1=corner(row['to_xyz']); block=row['block']
                    if not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_./-]+(?:\[[a-z0-9_=,.-]+\])?',block): raise ValueError('Invalid fill block')
                    # Clip nothing; out-of-world fills are issued and warned by Java.
                    if x1<x or y1<y or z1<z: raise ValueError('Inverted fill bounds')
                    for tile,(a,b,c,d) in tiles(x,z,x1,z1):
                        dy=max(1,LIMIT//((c-a+1)*(d-b+1)))
                        for yy in range(y,y1+1,dy):
                            plan.command(phase,0,a,b,f'fill {a} {yy} {b} {c} {min(y1,yy+dy-1)} {d} {block}'+(' strict' if row.get('strict',False) else ''))
                except (ValueError,KeyError,TypeError) as error: warn(f'Fill {key}: {error}; continuing')
        elif isinstance(step,dict) and 'grid' in step:
            key=step['grid']
            if key not in config.get('grids',{}): warn(f'Unknown grid: {key}'); continue
            for row_key,row in grid_rows(key,config['grids'][key]):
                try:
                    for anchor in grid_anchors(row): one(phase,'grids',row_key,row,anchor)
                except (ValueError,KeyError,TypeError) as error: warn(f'Grid {row_key}: {error}; continuing')
        elif isinstance(step,dict) and len(step)==1 and next(iter(step)) in ('place','thing','person'):
            kind,key=next(iter(step.items())); group={'place':'places','thing':'things','person':'people'}[kind]
            if key not in campus[group]: warn(f'Unknown {kind}: {key}'); continue
            one(phase,group,key,campus[group][key])
        elif isinstance(step,dict) and 'function' in step:
            # Retain existing sandboxed project datapack script contract.
            legacy={**campus,'construction':{'steps':[step]}}
            try:
                hook,_=construction_plan(legacy,data,origin)
                plan.scripts[phase]=hook.scripts[100]
            except (ValueError,KeyError,TypeError) as error: warn(f'Project script: {error}; continuing')
        else: warn('Unknown construction step: '+repr(step))
    total=plan.write(output)
    # Explicit marker for live nonfatal command verification.
    atomic_bytes(output,b'# semantics ordered-v2\n'+output.read_bytes())
    log(f'Story ordered layout: {total} commands, {warnings} planning warnings')
    return total


def create(project,models,origin,output,log=print,*,structures=None,data=None,authoring=False,previous_origin=None):
    ox,gy,oz=origin
    if authoring:
        assets=Path(os.environ['CINTER_BUILDS_ROOT'])/'Assets' if os.environ.get('CINTER_BUILDS_ROOT') else models.parent
        campus,paths,metadata=resolve_campus(project,models,assets)
    else:
        campus=read_layout(project)
        paths={}; metadata={}
    world=json.loads((authored_member(authored_root(project), 'world.json')).read_text(encoding='utf-8'))
    outer,land=(int_vector(campus['overall_xz'],4,'overall_xz'),int_vector(campus['land_xz'],4,'land_xz')) if is_layout_v2(campus) else campus_bounds(campus)
    x0,z0,x1,z1=ox+outer[0],oz+outer[1],ox+outer[2],oz+outer[3]
    if not is_layout_v2(campus) and max(abs(x0),abs(x1),abs(z0),abs(z1))>29_999_000:
        raise ValueError('Campus outside Java coordinate limit')
    locations,people,items=validate_project_records(project,world,campus)
    if world.get('source_sha256') and world['source_sha256']!=sha(project/world['source']):
        log('CraftU Inform source differs from historical world.json provenance; verify story/Data consistency separately')
    if data is None:
        runtime = Path(__file__).resolve().parent
        data = runtime if project.resolve() == (runtime/'craftu_construction/Project').resolve() else authored_root(project)
    data=Path(data)
    try:
        from lifecycle.minecraft_data import story_pack_project, story_item_artwork
    except ModuleNotFoundError:
        from minecraft_data import story_pack_project, story_item_artwork
    if story_pack_project(project):
        if not is_layout_v2(campus):
            raise ValueError('Story construction requires layout v2')
        if campus['placements']:
            raise ValueError('Story schematic placement needs the existing prepared structure closure')
        art,_=story_item_artwork(project,items)
        # Authoring uses the shared native definitions. Deployed construction
        # receives its packaged runtime data root explicitly and never reads Assets.
        if data.resolve() == (authored_root(project)).resolve() and not authored_member(data, 'java_object_datapack/pack.mcmeta').is_file():
            data = shared_java_data(Path(__file__).parent)
        return create_layout_v2(campus,origin,output,None,data,people,items,art,{},log,project=project,story_mode=True,previous_origin=previous_origin)
    art=json.loads((data/'craftu/item-artwork.json').read_text(encoding='utf-8'))['records']
    if set(art)!=set(items):
        raise ValueError('CraftU artwork inventory mismatch: missing='+str(sorted(set(items)-set(art)))+'; extra='+str(sorted(set(art)-set(items))))
    def asset_file(relative,owner):
        path=data/relative
        if not path.is_file() or not path.resolve().is_relative_to(data.resolve()):
            raise ValueError('Missing or unsafe artwork for '+owner+': '+str(relative))
    for key,row in art.items():
        asset_file(row['texture'],key)
        for field in ('java_model','workstation_model'):
            model=row.get(field)
            if model:
                if not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_/-]+',model): raise ValueError('Invalid artwork model: '+key)
                namespace,name=model.split(':',1)
                asset_file(Path('java_object_resources/assets')/namespace/'items'/(name+'.json'),key)
    for key,person in people.items():
        if not art[person['workstation_id']].get('workstation_model'):
            raise ValueError('Missing workstation artwork model: '+key)
    offers,deferred=faculty_offers(people,items,art,data)
    if is_layout_v2(campus):
        return create_layout_v2(campus,origin,output,structures if structures is not None else structure_root(models),data,people,items,art,offers,log,project=project)
    # Surface campus only. Keep the authored model foundations, but do not
    # excavate or construct the former shared underground floors.
    plan,config=construction_plan(campus,data,origin); F=plan.fill
    terrain=config.get('terrain',{})
    if set(terrain)-{'moat_depth','foundation_block','surface_block','wall_block','path_block','water_block','paths_xz','clear_top_y'}:
        raise ValueError('Unknown terrain option')
    def material(key,default):
        value=terrain.get(key,default)
        if not isinstance(value,str) or not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_./-]+(?:\[[a-z0-9_=,.-]+\])?',value): raise ValueError('Invalid terrain block: '+key)
        return value
    surface_block=material('surface_block','minecraft:grass_block')
    moat_bottom=min(gy,plan.region_min_y) if plan.region_min_y is not None else gy
    if plan.region_min_y is not None: moat_bottom=min(moat_bottom,plan.region_min_y)
    index=load_structure_index(structures if structures is not None else structure_root(models))
    utilities=index['utilities']
    # Build all source solids by global layer, then the corresponding liquids.
    # Non-air cells are anchored using the exact authored bounds, not the inferred glTF grid.
    cache={}; physical={}; blocks={}; omitted=defaultdict(int)
    if len({p['id'] for p in campus['placements']})!=len(campus['placements']):
        raise ValueError('Duplicate authored campus placement ID')
    for placement in campus['placements']:
        source=placement['source_name']; path=paths.get(source,models/'Models'/source/'Asset.schem')
        meta=metadata[source] if source in metadata else json.loads((path.parent/'Metadata.json').read_text(encoding='utf-8'))
        if meta['id']!=placement['source_id'] or sha(path)!=placement['source_sha256']:
            raise ValueError('Mosaicary source identity/hash mismatch: '+source)
        if source not in cache: cache[source]=schematic(path)
        root,(w,h,l),values=cache[source]
        if root['Offset']!=[0,0,0] and not source.startswith('_external/'): raise ValueError('Nonzero source offset needs explicit review: '+source)
        sx,sy,sz=placement['scale_xyz']; lo_x,lo_z,hi_x,hi_z=placement['bounds_xz']
        rotation=rotation_for(placement); elevation=elevation_for(placement)
        dims=(l*sz,w*sx) if rotation in (90,270) else (w*sx,l*sz)
        if (hi_x-lo_x+1,hi_z-lo_z+1)!=dims or sy!=1:
            raise ValueError('Source dimensions disagree with authored bounds: '+source)
        if not (land[0]<=lo_x<=hi_x<=land[2] and land[1]<=lo_z<=hi_z<=land[3]):
            raise ValueError('Authored structure outside campus land: '+placement['id'])
        center=[lo_x+(hi_x-lo_x+1)//2,lo_z+(hi_z-lo_z+1)//2]
        if placement.get('center_xz',center)!=center or placement.get('anchor_xyz',[center[0],0,center[1]])!=[center[0],0,center[1]]:
            raise ValueError('Campus center/anchor disagrees with bounds_xz: '+placement['id'])
        px,pz=ox+lo_x,oz+lo_z; grade=placement['source_grade_y']
        local={}
        for idx,state in enumerate(values):
            if state in AIR: continue
            iy,rem=divmod(idx,w*l); iz,ix=divmod(rem,w)
            y=gy+elevation+iy-grade
            if not -64<=y<=319: raise ValueError('Schematic exceeds Java height: '+source)
            # Roof color is authored, but no material replacement is inferred.
            for dz in range(sz):
                for dx in range(sx):
                    rx,rz=rotated_xz(ix*sx+dx,iz*sz+dz,w*sx,l*sz,rotation)
                    pos=(px+rx,y,pz+rz)
                    if pos in blocks and blocks[pos]!=state: raise ValueError('Overlapping authored schematic cells')
                    blocks[pos]=local[pos]=state
        physical[placement['id']]=local
    # Use Setup's exact source/scale templates, not per-block commands.
    for placement in campus['placements']:
        source=placement['source_name']; scale=tuple(placement['scale_xyz'])
        key=variant_key(f'{source}/Asset.schem',scale)
        entry=index['variants'].get(key)
        if not entry or entry['source_sha256']!=placement['source_sha256']:
            raise ValueError('Missing/current structure variant: '+key+'; run CraftMaster Setup')
        lo_x,lo_z,_,_=placement['bounds_xz']; grade=placement['source_grade_y']
        px,pz=ox+lo_x,oz+lo_z
        for section in entry['sections']:
            (x,y,z),(lx,lz)=section_position(placement,cache[source][1],section,origin)
            if not -64<=y<=y+section['size'][1]-1<=319:
                raise ValueError('Structure section exceeds Java world height: '+key)
            order=10000 if section['pass']=='entity' else (y+64)*2+int(section['pass']=='liquid')
            plan.command(6,order,lx,lz,placement_command(section,(x,y,z),rotation=rotation_for(placement)))
    # Paths and lamps avoid original building footprints. No guessed room placement.
    footprints=[(ox+p['bounds_xz'][0],oz+p['bounds_xz'][1],ox+p['bounds_xz'][2],oz+p['bounds_xz'][3]) for p in campus['placements']]
    def inside(x,z): return any(a<=x<=c and b<=z<=d for a,b,c,d in footprints)
    bell_pos=relative_position(config['bell_xyz'],origin,'bell_xyz')
    camera_pos=relative_position(config['camera_xyz'],origin,'camera_xyz')
    if plan.enabled(7):
        for name,pos in [('bell',bell_pos),('camera',camera_pos),('sign',relative_position(config['sign_xyz'],origin,'sign_xyz'))]:
            if not (x0<=pos[0]<=x1 and z0<=pos[2]<=z1): raise ValueError(name+' outside campus; set construction.'+name+'_xyz')
    entrance_sign=relative_position(config['sign_xyz'],origin,'sign_xyz')
    reserved=[(p[0],p[2]) for p in (bell_pos,camera_pos,entrance_sign)]
    label_phase=11 if plan.enabled(11) else 7
    labels=campus_map_signs(campus,locations,origin,reserved) if config.get('map_labels',True) and plan.enabled(label_phase) else []
    reserved.extend((p[0],p[2]) for p,_ in labels)
    for (x,y,z),command in labels: plan.command(label_phase,204,x,z,command)
    if plan.enabled(11) and config.get('map_labels',True):
        x,y,z=entrance_sign
        if not (x0<=x<=x1 and z0<=z<=z1) or inside(x,z): raise ValueError('Campus welcome sign overlaps building or lies outside campus')
        plan.command(11,200,x,z,map_sign_command(entrance_sign,config['welcome_sign']['lines'],map_sign_back('[Campus]',config['welcome_sign']['name'],(x0,z0,x1,z1)),8))
    lamp_count,lamp_templates=outdoor_post_plan(plan,campus,index,config,origin,footprints,land,reserved)
    log(f'CraftU outdoor lighting: {lamp_count} light posts in {lamp_templates} sparse template placements')
    # Furnish the dormitories after their original structure templates are placed.
    # The template is sparse: only eight bed halves, no air or wall replacement.
    dorms=[p for p in campus['placements'] if p.get('dorm_beds', False) and config.get('dorm_beds',True) and plan.enabled(7)]
    if any(p['source_name']!=dorms[0]['source_name'] or p['scale_xyz']!=[1,1,1] for p in dorms):
        raise ValueError('Unexpected authored dormitory placements; review floor template')
    floor_y=[]
    if dorms:
        dorm_section=utilities.get('dorm_floor')
        _,dimensions,values=cache[dorms[0]['source_name']]
        floor_y,bed_cells=dorm_floor_layout(dimensions,values)
        if (not dorm_section or dorm_section['floor_y']!=floor_y or dorm_section['beds']!=4
                or any(p['source_sha256']!=dorm_section['source_sha256'] for p in dorms)):
            raise ValueError('Dormitory floor template missing or stale; run CraftMaster Setup')
        for placement in dorms:
            lo_x,lo_z,_,_=placement['bounds_xz']; grade=placement['source_grade_y']
            px,pz=ox+lo_x,oz+lo_z
            for source_y in floor_y:
                y=gy+elevation_for(placement)-grade+source_y
                for (dx,dy,dz),state,_ in bed_cells:
                    rx,rz=rotated_xz(dx,dz,dimensions[0],dimensions[2],rotation_for(placement))
                    pos=px+rx,y+dy,pz+rz
                    if pos in physical[placement['id']]:
                        raise ValueError('Dormitory furniture overlaps original schematic')
                    physical[placement['id']][pos]=state
                if rotation_for(placement):
                    section=dict(dorm_section,offset=(0,source_y,0))
                    pos,lower=section_position(placement,dimensions,section,origin)
                    plan.command(7,1+y+64,*lower,placement_command(section,pos,rotation=rotation_for(placement)))
                else:
                    plan.command(7,1+y+64,px,pz,placement_command(dorm_section,(px,y,pz)))
    # Accessible gathering bell beside the main path, south of the monument.
    bell_x,bell_y,bell_z=bell_pos
    if plan.enabled(7) and inside(bell_x,bell_z):
        raise ValueError('Campus bell overlaps an authored structure')
    plan.command(7,0,bell_x,bell_z,
                 f'setblock {bell_x} {bell_y} {bell_z} minecraft:bell[attachment=floor,facing=north,powered=false]')
    # Resolve exact authored faculty positions to viable adjacent workstation/feet
    # cells within the same building, rather than spawning in walls. Report shifts.
    occupied=set(); placements=[]; faculty_shelter={}
    def free(local,x,y,z):
        return (x,y,z) not in local and (x,y+1,z) not in local and (x,y,z) not in occupied
    def floor(local,x,y,z):
        state=local.get((x,y-1,z),surface_block if y-1==gy else '')
        return bool(state) and not any(k in state for k in ('stairs','slab','fence','wall','trapdoor','water','lava','leaves','carpet','sign','torch','rail','flower','candle','scaffolding','ladder'))
    faculty_overrides=config.get('faculty',{})
    if set(faculty_overrides)-set(people): raise ValueError('Unknown faculty override ID')
    for key,person in (people.items() if plan.enabled(8) or plan.enabled(9) else ()):
        logical=person['initial_location_id']; override=faculty_overrides.get(key)
        linked=[p['id'] for p in campus['placements'] if p.get('location_id')==logical]
        loc=override.get('placement_id',logical) if override else logical
        if loc not in physical and loc==logical and len(linked)==1:loc=linked[0]
        if loc not in physical: raise ValueError('No physical building for faculty '+key+': '+loc+'; set layout.json faculty placement_id')
        local=physical[loc]
        station=items[person['workstation_id']]
        if station['assigned_worker_id']!=key or station['initial_location_id']!=logical:
            raise ValueError('Faculty/workstation binding mismatch: '+key)
        p=person; ax,ay,az=ox+p['placement-x'],gy+p['placement-z']+1,oz-p['placement-y']
        building=next(p for p in campus['placements'] if p['id']==loc)
        footprint=building['bounds_xz']; ay+=elevation_for(building)
        lx,lz,hx,hz=ox+footprint[0],oz+footprint[1],ox+footprint[2],oz+footprint[3]
        candidates=[]
        def sheltered(x,y,z):
            cache_key=(loc,x,y,z)
            if cache_key not in faculty_shelter:
                faculty_shelter[cache_key]=sheltered_floor(local,x,y,z,(lx,lz,hx,hz),loc in config.get('open_floor_places', []))
            return faculty_shelter[cache_key]
        if override is not None:
            x,y,z=relative_position(override['position_xyz'],origin,'Faculty position '+key)
            facing=override['facing']; dx,dz=DIRECTIONS[facing];nx,nz=x-dx,z-dz
            if not (lx<x<hx and lz<z<hz and lx<nx<hx and lz<nz<hz and y<319 and free(local,x,y,z) and floor(local,x,y,z) and free(local,nx,y,nz) and floor(local,nx,y,nz)):
                raise ValueError('Manual faculty/workstation position obstructed or outside building: '+key)
            occupied.update(((x,y,z),(nx,y,nz)));placements.append((key,person,x,y,z,nx,nz,facing));continue
        for yy in range(max(gy-1,ay-2),ay+5):
            for zz in range(lz+1,hz):
                for xx in range(lx+1,hx):
                    if free(local,xx,yy,zz) and floor(local,xx,yy,zz) and sheltered(xx,yy,zz):
                        for dx,dz,facing in ((0,1,'north'),(1,0,'west'),(0,-1,'south'),(-1,0,'east')):
                            nx,nz=xx+dx,zz+dz
                            if lx<nx<hx and lz<nz<hz and free(local,nx,yy,nz) and floor(local,nx,yy,nz) and sheltered(nx,yy,nz):
                                candidates.append((abs(xx-ax)+abs(zz-az)+4*abs(yy-ay),xx,yy,zz,nx,nz,facing))
        if not candidates:
            raise ValueError('No viable faculty/workstation cells: '+key)
        _,x,y,z,nx,nz,facing=min(candidates)
        occupied.update(((x,y,z),(nx,y,nz)))
        if (x,y,z)!=(ax,ay,az): log(f'{key}: authored feet {(ax,ay,az)} -> {(x,y,z)} (clear floor pair)')
        placements.append((key,person,x,y,z,nx,nz,facing))
    if plan.enabled(7):
        authored_furnishings(plan,project,physical,locations,items,art,data,origin,occupied,free,floor,log,placements=campus['placements'],config=config)
    # Place sparse lights after buildings and room furnishings.
    light_count=light_templates=roof_count=roof_templates=0
    for placement in campus['placements']:
        if not config.get('building_lighting',True) or not placement.get('lighting',True) or not plan.enabled(7): continue
        key=variant_key(placement['source_name']+'/Asset.schem',placement['scale_xyz'])
        grade=placement['source_grade_y']; lo_x,lo_z,_,_=placement['bounds_xz']
        for utility_key,section in utilities.items():
            if section.get('variant')!=key or section.get('grade')!=grade: continue
            if section['source_sha256']!=placement['source_sha256']:
                raise ValueError('Stale building lighting; run CraftMaster Setup: '+key)
            (x,y,z),(lx,lz)=section_position(placement,cache[placement['source_name']][1],section,origin)
            if not -64<=y<=y+section['size'][1]-1<=319:
                raise ValueError('Building lighting outside world height: '+key)
            if utility_key.startswith('roof_'):
                plan.command(7,203,lx,lz,placement_command(section,(x,y,z),rotation=rotation_for(placement)))
                roof_count+=section['lights']; roof_templates+=1
            else:
                plan.command(7,202,lx,lz,placement_command(section,(x,y,z),rotation=rotation_for(placement)))
                light_count+=section['lights']; light_templates+=1
    log(f'CraftU interior lighting: {light_count} fixtures in {light_templates} sparse template placements')
    log(f'CraftU roof and monument lighting: {roof_count} fixtures in {roof_templates} sparse template placements')
    # A professor has a real, one-block lectern job site, not an arcade cabinet.
    # A separate, slightly expanded item-display skin retains native block collision
    # and orientation without globally replacing vanilla lectern textures.
    for key,person,x,y,z,nx,nz,facing in placements:
        model=art[person['workstation_id']]['workstation_model']
        tag='craftu.lectern.'+key
        yaw={'north':180,'east':270,'south':0,'west':90}[facing]
        plan.command(8,0,nx,nz,f'setblock {nx} {y} {nz} minecraft:lectern[facing={facing}]{{components:{{"minecraft:custom_data":{{cinterforge:{{kind:"craftu_workstation",faculty:"{key}"}}}},"minecraft:item_model":"{model}"}}}}')
        skin={'Tags':['craftu.lectern',tag],'billboard':'fixed','item_display':'none','Rotation':[float(yaw),0.0],'item':{'id':'minecraft:paper','count':1,'components':{'minecraft:item_model':model,'minecraft:custom_data':{'faculty':key}}},'transformation':{'translation':[0.0,0.006,0.0],'left_rotation':[0.0,0.0,0.0,1.0],'right_rotation':[0.0,0.0,0.0,1.0],'scale':[1.012,1.012,1.012]},'view_range':3.0}
        # SNBT floats must be float tags (JSON floating-point numbers are doubles).
        nbt=json.dumps(skin,separators=(',',':'))
        nbt=re.sub(r'(?<![\w"])(-?\d+\.\d+)(?=[,}\]])',r'\1f',nbt)
        plan.command(8,0,nx,nz,f'execute positioned {nx+.5} {y+.5} {nz+.5} unless entity @e[type=minecraft:item_display,tag={tag},distance=..0.2] run summon minecraft:item_display ~ ~ ~ {nbt}')
    for key,person,x,y,z,nx,nz,facing in placements:
        tag='craftu.'+key; name=json.dumps(person['name'],ensure_ascii=False)
        # Keep the full list in Offers at summon. Large catalogs are split into
        # bounded lists using native storage append, not hundreds of commands.
        target=f'@e[type=minecraft:villager,tag={tag},distance=..8,sort=nearest,limit=1]'
        prefix=f'execute positioned {x+.5} {y} {z+.5} '
        recipes=offers[key]; groups=[]; group=[]; length=0
        for recipe in recipes:
            if group and length+len(recipe)>18000:groups.append(group);group=[];length=0
            group.append(recipe);length+=len(recipe)+1
        if group:groups.append(group)
        first='['+','.join(groups[0])+']'
        plan.command(9,0,x,z,prefix+f'unless entity {target} run summon minecraft:villager {x+.5} {y} {z+.5} {{Tags:["craftu.faculty","{tag}"],CustomName:{{text:{name}}},CustomNameVisible:1b,PersistenceRequired:1b,VillagerData:{{type:"minecraft:plains",profession:"minecraft:librarian",level:5}},Xp:250,Brain:{{memories:{{"minecraft:job_site":{{value:{{dimension:"minecraft:overworld",pos:[I;{nx},{y},{nz}]}}}}}}}},Offers:{{Recipes:{first}}}}}')
        # Reset then append later batches, even if a matching professor was
        # already present, so trade population cannot duplicate offers.
        plan.command(9,0,x,z,prefix+f'run data modify entity {target} Offers.Recipes set value {first}')
        for group in groups[1:]:
            plan.command(9,0,x,z,'data modify storage cinterforge:craftu trade_batch set value ['+','.join(group)+']')
            plan.command(9,0,x,z,prefix+f'run data modify entity {target} Offers.Recipes append from storage cinterforge:craftu trade_batch[]')
        # Native conditional success can be checked by the live dispatcher
        # without logging the full (potentially very large) trade NBT.
        plan.command(9,0,x,z,prefix+f'if data entity {target} Offers.Recipes[{len(recipes)-1}] unless data entity {target} Offers.Recipes[{len(recipes)}]')
    # Include original buried schematic foundations, not unrelated deeper caves.
    cleanup_y=min(moat_bottom, min((y for _,y,_ in blocks),default=moat_bottom))
    campus_entity_cleanup(plan,x0,z0,x1,z1,cleanup_y)
    # Preserve the existing world spawn; operators may set it explicitly.
    total=plan.write(output)
    if not total: raise ValueError('Construction steps produced no commands')
    log(f'CraftU plan: {total} commands, {len(physical)} structures, {len(placements)}/{len(people)} faculty and workstation pairs planned')
    log(f'CraftU furnishings: {len(dorms)*len(floor_y)} dormitory floors, {len(dorms)*len(floor_y)*4} beds, {int(plan.enabled(7))} central bell')
    log(f'CraftU trades: {sum(map(len,offers.values()))} offers across {len(offers)} professors; {len(deferred)} Whiteboards deferred; one item per trade, authored emerald prices')
    log('CraftU pending acceptance: native gameplay, actual trade GUI/placement, source block entities, ambiguous native mappings, portable Card/PDF payload and Bedrock conversion')
    return total


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path); parser.add_argument('models',type=Path)
    parser.add_argument('output',type=Path); parser.add_argument('origin',type=int,nargs=3)
    args=parser.parse_args(); create(args.project,args.models,args.origin,args.output,authoring=True)


if __name__=='__main__': main()
