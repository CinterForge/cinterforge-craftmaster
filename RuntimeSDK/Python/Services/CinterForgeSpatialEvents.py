"""Story spatial observations and native Java event-pack generation.

A trusted application supplies authored layout/catalog data and optional native
construction initialization. This service reads no live save, runs no commands,
and does not select a world. It generates the existing event FIFO and transition
functions; the Bedrock adapter and Java host still own their native delivery.
"""
import json
import math
import re

ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}\Z')

def observed_place(layout, origin, position, dimension, *, int_vector):
    """Resolve a native player observation, never a client-selected Place.

    Horizontal bounds are inclusive Minecraft block coordinates; a player at
    x=8.9 still occupies block 8. Optional vertical bounds use the same
    relative block convention. An explicitly authored unbounded Place (e.g.
    Flatland) is used only when no bounded Place matches. Overlaps are rejected
    rather than selecting a Place by JSON order. Unconstructed worlds can
    therefore expose the unbounded starting Place without inventing an origin.
    """
    if dimension not in ('overworld', 'minecraft:overworld'):
        return None
    if (not isinstance(position, (list, tuple)) or len(position) != 3 or
            any(type(v) not in (int, float) or not math.isfinite(v) for v in position)):
        raise ValueError('Invalid native player position')
    places = layout.get('places', {})
    if not isinstance(places, dict):
        raise ValueError('Invalid authored Place layout')
    fallback = [key for key, row in places.items() if row.get('unbounded') is True]
    if len(fallback) > 1:
        raise ValueError('Multiple unbounded Places')
    if origin is None:
        return fallback[0] if fallback else None
    origin = int_vector(origin, 3, 'Construction origin')
    x, y, z = (math.floor(value) - base for value, base in zip(position, origin))
    matches = []
    for key, row in places.items():
        if row.get('unbounded') is True or 'bounds_xz' not in row:
            continue
        x0, z0, x1, z1 = int_vector(row['bounds_xz'], 4, 'Place bounds')
        if x0 > x1 or z0 > z1:
            raise ValueError('Inverted Place bounds: ' + key)
        if 'bounds_y' in row:
            y0, y1 = int_vector(row['bounds_y'], 2, 'Place vertical bounds')
            if y0 > y1:
                raise ValueError('Inverted Place vertical bounds: ' + key)
            if not y0 <= y <= y1:
                continue
        if x0 <= x <= x1 and z0 <= z <= z1:
            matches.append(key)
    if len(matches) > 1:
        raise ValueError('Ambiguous observed Place: ' + ', '.join(matches))
    return matches[0] if matches else (fallback[0] if fallback else None)


def place_destination(layout, origin, place, *, int_vector):
    """Resolve an explicitly authored arrival anchor in the construction frame.

    An unbounded Place still requires an anchor. Never guess a center, search
    for a nearby block or use a coordinate outside the intended Place.
    Native adapters must separately validate the actual landing and movement.
    """
    if origin is None:
        raise ValueError('Story construction origin is missing')
    origin = int_vector(origin, 3, 'Construction origin')
    row = layout.get('places', {}).get(place)
    if not isinstance(row, dict) or 'anchor' not in row:
        raise ValueError('Place has no authored arrival anchor: ' + place)
    anchor = int_vector(row['anchor'], 3, 'Place arrival anchor')
    position = [origin[i] + anchor[i] + (0.5 if i != 1 else 0) for i in range(3)]
    if not -64 <= position[1] <= 318 or max(abs(position[0]), abs(position[2])) > 29999000:
        raise ValueError('Place arrival anchor is outside the playable world: ' + place)
    if observed_place(layout, origin, position, 'overworld', int_vector=int_vector) != place:
        raise ValueError('Place arrival anchor does not resolve to its own volume: ' + place)
    return position


EVENT_STORAGE = 'cinterforge:construction'
EVENT_CONFIG = 'cinterforge:event_config'
EVENT_ROOT = 'cinterforge:events/'


def event_emit(kind, **fields):
    record = json.dumps({'type':kind, **fields}, ensure_ascii=True, separators=(',',':'))
    return (f'data modify storage {EVENT_CONFIG} event_tmp set value {record}\n'
            f'function {EVENT_ROOT}enqueue\n')


def npc_click_members(people):
    """The native interaction trigger retains the actual authored villager ID."""
    members = {}
    for person in sorted(people):
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,127}', person):
            raise ValueError('Invalid Person resource key')
        resource = 'cinterforge:npc/' + person
        predicate = {'type': 'minecraft:entity_properties', 'entity': 'this',
                     'predicate': {'minecraft:entity_type': 'minecraft:villager',
                                   'minecraft:entity_tags': {'all_of': ['cinterforge.story_person.' + person]}}}
        advancement = {'criteria': {'interact': {'trigger': 'minecraft:player_interacted_with_entity',
            'conditions': {'entity': predicate}}}, 'rewards': {'function': resource}}
        members['data/cinterforge/advancement/npc/'+person+'.json'] = json.dumps(advancement).encode()
        members['data/cinterforge/function/npc/'+person+'.mcfunction'] = (
            'advancement revoke @s only '+resource+'\n'+event_emit('entity_interact',person=person)).encode()
    return members


def event_volumes(layout, origin):
    """Resolve exactly the same inclusive block bounds as observed_place."""
    places=layout.get('places',{})
    if not isinstance(places,dict): raise ValueError('Invalid Place layout')
    rows=[]; fallback=None
    for key,row in places.items():
        if not ID.fullmatch(key): raise ValueError('Invalid Place ID: '+key)
        if row.get('unbounded') is True:
            if fallback is not None: raise ValueError('Multiple unbounded Places')
            fallback=key
            continue
        if 'bounds_xz' not in row: continue
        x0,z0,x1,z1=row['bounds_xz']; y0,y1=row.get('bounds_y',[-30000000,30000000])
        if any(type(v) is not int for v in (x0,z0,x1,z1,y0,y1)) or x0>x1 or z0>z1 or y0>y1:
            raise ValueError('Invalid Place volume: '+key)
        rows.append((key,(x0,y0,z0,x1,y1,z1)))
    bounds=[]
    if origin is not None:
        for key, box in rows:
            bounds.append({'id':key,'min':[box[i]+origin[i] for i in range(3)],'max':[box[i+3]+origin[i] for i in range(3)]})
    return rows,fallback,bounds


def java_event_members(layout, people, *, extra_init=None):
    """Generate native spatial transitions, advancements and a shared FIFO.

    Only online players are evaluated; their block position stays in Minecraft.
    No per-player or per-NPC console state observation is needed.
    """
    rows,fallback,_=event_volumes(layout,None)
    result=npc_click_members(people)
    arcade_departures=[]
    for key,row in sorted(layout.get('things',{}).items()):
        if row.get('object') not in ('cinter:arcade','cinterforge:arcade'):continue
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,127}',key):raise ValueError('Invalid Arcade identity')
        resource='cinterforge:arcade/'+key
        predicate={'type':'minecraft:entity_properties','entity':'this','predicate':{
            'minecraft:entity_type':'minecraft:interaction',
            'minecraft:entity_tags':{'all_of':['cinterforge.story_arcade.'+key]}}}
        advancement={'criteria':{'interact':{'trigger':'minecraft:player_interacted_with_entity',
            'conditions':{'entity':predicate}}},'rewards':{'function':resource}}
        result['data/cinterforge/advancement/arcade/'+key+'.json']=json.dumps(advancement).encode()
        result['data/cinterforge/function/arcade/'+key+'.mcfunction']=(
            'advancement revoke @s only '+resource+'\n'+event_emit('arcade_interact',object=key)).encode()
        tag='cinterforge.arcade_focus.'+key
        near=f'@e[type=minecraft:interaction,tag=cinterforge.story_arcade.{key},distance=..6]'
        depart=f'{EVENT_ROOT}arcade_depart/{key}'
        arcade_departures.append(f'execute if entity @s[tag={tag}] unless score @s cf_arcade_chat matches 1.. run tag @s remove {tag}\n'
                                 f'execute if entity @s[tag={tag}] unless entity {near} run function {depart}\n')
        result[f'data/cinterforge/function/events/arcade_depart/{key}.mcfunction']=(
            f'tag @s remove {tag}\nscoreboard players reset @s cf_arcade_chat\n'+event_emit('arcade_depart',object=key)).encode()
    place_ids=[key for key,_ in rows]+([fallback] if fallback else [])
    indices={key:i+1 for i,key in enumerate(place_ids)}
    def fn(name, content, namespace='cinterforge'):
        path=f'data/{namespace}/function/{name}.mcfunction'
        result[path]=content.encode()
    fn('events/enqueue',
       f'execute if entity @s[type=minecraft:player] run data modify storage {EVENT_CONFIG} event_tmp.player_uuid set from entity @s UUID\n'
       f'execute store result score #queue cf_evt run data get storage {EVENT_STORAGE} events\n'
       f'execute if score #queue cf_evt matches 0..1023 run data modify storage {EVENT_STORAGE} events append from storage {EVENT_CONFIG} event_tmp\n'
       f'execute if score #queue cf_evt matches 1024.. run data modify storage {EVENT_STORAGE} event_overflow set value 1b\n')
    fn('event',f'$data modify storage {EVENT_CONFIG} event_tmp set value {{type:"custom",custom:$(event)}}\nfunction {EVENT_ROOT}enqueue\n',namespace='cinter')
    fn('events/dialog',f'$data modify storage {EVENT_CONFIG} event_tmp set value {{type:"npc_action",action:$(event)}}\nfunction {EVENT_ROOT}enqueue\n')
    # An advancement reward knows the acting player, not arbitrary target
    # details. NPC-specific rewards above carry the stable authored identity.
    for kind,trigger in [('block_interact','any_block_use'),('inventory_change','inventory_changed'),('dimension_change','changed_dimension')]:
        resource=EVENT_ROOT+kind
        result[f'data/cinterforge/advancement/events/{kind}.json']=json.dumps({'criteria':{'event':{'trigger':'minecraft:'+trigger}},'rewards':{'function':resource}}).encode()
        fn('events/'+kind,'advancement revoke @s only '+resource+'\n'+event_emit(kind))
    # General entity events do not have a portable target payload. For NPCs
    # the separate reward above supplies the authored identity; avoid doubles
    # by using the generic signal only for Stories without an NPC catalog.
    if not people:
        kind='entity_interact';resource=EVENT_ROOT+kind
        result[f'data/cinterforge/advancement/events/{kind}.json']=json.dumps({'criteria':{'event':{'trigger':'minecraft:player_interacted_with_entity'}},'rewards':{'function':resource}}).encode()
        fn('events/'+kind,'advancement revoke @s only '+resource+'\n'+event_emit(kind))
    init=''.join(f'scoreboard objectives add {key} dummy\n' for key in ('cf_evt','cf_evt_place','cf_evt_ack','cf_evt_next','cf_evt_hits','cf_evt_x','cf_evt_y','cf_evt_z','cf_arcade_chat'))
    init+='scoreboard players reset * cf_evt_place\nscoreboard players reset * cf_evt_ack\nscoreboard players reset * cf_arcade_chat\n'
    init+=f'data remove storage {EVENT_STORAGE} event_overflow\n'
    init+=f'data modify storage {EVENT_STORAGE} events set value []\nschedule function {EVENT_ROOT}scan 1t replace\nschedule function {EVENT_ROOT}retry 40t replace\n'
    if extra_init is not None:
        init += extra_init(fn)
    # Native lifecycle detection stays in Minecraft; only transitions and a
    # bounded 20-tick heartbeat near players cross the existing event FIFO.
    if people:
        init+=f'schedule function {EVENT_ROOT}characters 1t replace\n'
        guard=''; pulse=''; presence=''
        for person in sorted(people):
            selector=f'@e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=0..]'
            base=f'execute in minecraft:overworld as {selector} at @s '
            guard+=base+'unless entity @s[tag=cinterforge.character] run tag @s add cinterforge.character\n'
            guard+=base+'unless data entity @s {NoAI:1b} run data merge entity @s {NoAI:1b}\n'
            pulse+=base+f'unless entity @s[tag=cinterforge.character_spawned] run function {EVENT_ROOT}character/{person}/spawn\n'
            pulse+=base+f'if entity @p[distance=..16] run function {EVENT_ROOT}character/{person}/pulse\n'
            near=f'@e[type=minecraft:villager,tag=cinterforge.story_person.{person},distance=..6]'
            tag='cinterforge.near.'+person
            presence+=f'execute as @a at @s if entity {near} unless entity @s[tag={tag}] run function {EVENT_ROOT}character/{person}/approach\n'
            presence+=f'execute as @a[tag={tag}] at @s unless entity {near} run function {EVENT_ROOT}character/{person}/depart\n'
            fn(f'events/character/{person}/spawn', 'tag @s add cinterforge.character_spawned\n'+event_emit('character_spawn',person=person))
            fn(f'events/character/{person}/pulse',event_emit('character_tick',person=person,ticks=20)+event_emit('character_idle',person=person,ticks=20))
            fn(f'events/character/{person}/approach',f'tag @s add {tag}\n'+event_emit('character_approach',person=person))
            fn(f'events/character/{person}/depart',f'tag @s remove {tag}\n'+event_emit('character_depart',person=person))
        fn('events/characters', guard+f'schedule function {EVENT_ROOT}characters 1t replace\n')
        init+=f'schedule function {EVENT_ROOT}character_pulse 20t replace\n'
        fn('events/character_pulse',pulse+presence+f'schedule function {EVENT_ROOT}character_pulse 20t replace\n')
    fn('events/init',init)
    fn('events/scan',f'execute as @a at @s run function {EVENT_ROOT}player\nschedule function {EVENT_ROOT}scan 10t replace\n')
    fn('events/first',event_emit('player_join')+'scoreboard players set @s cf_evt_place 0\nscoreboard players set @s cf_evt_ack 0\n')
    player=f'execute unless score @s cf_evt_place matches 0.. run function {EVENT_ROOT}first\nscoreboard players set @s cf_evt_next 0\nscoreboard players set @s cf_evt_hits 0\n'
    if fallback: player+=f'execute if dimension minecraft:overworld run scoreboard players set @s cf_evt_next {indices[fallback]}\n'
    if rows: player+=f'execute if dimension minecraft:overworld if data storage {EVENT_CONFIG} event_bounds run function {EVENT_ROOT}volumes with storage {EVENT_CONFIG} event_bounds\n'
    player+='execute if score @s cf_evt_hits matches 2.. run scoreboard players set @s cf_evt_next 0\n'
    player+=f'execute unless score @s cf_evt_place = @s cf_evt_next run function {EVENT_ROOT}transition\n'
    player+=''.join(arcade_departures)
    fn('events/player',player)
    volumes=''.join(f'execute store result score @s cf_evt_{axis} run data get entity @s Pos[{i}] 1\n' for i,axis in enumerate('xyz'))
    transition='scoreboard players set @s cf_evt_ack 0\n'
    for i,(key,_) in enumerate(rows):
        n=indices[key]
        volumes+='$execute '+' '.join(f'if score @s cf_evt_{axis} matches $(p{i}{axis})' for axis in 'xyz')+f' run function {EVENT_ROOT}match_{n}\n'
        fn(f'events/match_{n}',f'scoreboard players set @s cf_evt_next {n}\nscoreboard players add @s cf_evt_hits 1\n')
    if rows: fn('events/volumes',volumes)
    for key,n in indices.items():
        fn(f'events/exit_{n}',event_emit('place_exit',place=key))
        fn(f'events/enter_{n}',event_emit('place_enter',place=key,index=n))
        transition+=f'execute if score @s cf_evt_place matches {n} run function {EVENT_ROOT}exit_{n}\n'
    for key,n in indices.items():
        transition+=f'execute if score @s cf_evt_next matches {n} run function {EVENT_ROOT}enter_{n}\n'
    transition+='scoreboard players operation @s cf_evt_place = @s cf_evt_next\n'
    fn('events/transition',transition)
    # The host acknowledges an observed entry only after the authored action
    # commits. A lost startup/overflow packet must not permanently suppress it.
    retry=''.join(f'execute if score @s cf_evt_place matches {n} run function {EVENT_ROOT}enter_{n}\n' for n in indices.values())
    fn('events/retry_player',retry)
    fn('events/retry',f'execute as @a at @s if score @s cf_evt_place matches 1.. unless score @s cf_evt_ack = @s cf_evt_place run function {EVENT_ROOT}retry_player\nschedule function {EVENT_ROOT}retry 40t replace\n')
    return result
