"""Native properties and command dispatch through actual HTTP management routes."""
import http.client
import json
from unittest.mock import Mock
import pytest
from data.preview import TestPreview as Preview
from data import CinterForgeJava
from lifecycle import driver


def owner(tmp_path, monkeypatch):
    monkeypatch.setattr(driver,'ROOT',tmp_path/'Builds/CinterForgeCraftMaster')
    monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST',raising=False)
    manager=Mock();manager._world_settings.return_value={};manager.status.return_value={'running':False}
    manager.run_root=tmp_path/'Run';manager.run_root.mkdir()
    manager.package=tmp_path/'Package';manager.package.mkdir()
    (manager.package/'server.properties').write_text('# native BDS property\nmax-players=10\ntransport=nethernet\nfuture-setting=one\n')
    (manager.run_root/'server.properties').write_text('max-players=12\nfuture-setting=two\n')
    control=driver.CraftMasterManagement('linux',tmp_path/'binary',tmp_path,manager)
    world=tmp_path/'Candlewood';world.mkdir();(world/'level.dat').touch()
    control.selected='a'*24;control.rows={control.selected:{'id':control.selected,'edition':'java','path':str(world),'name':'Candlewood'}}
    return control,manager,world


def test_atlas_cached_player_profile_readonly(tmp_path):
    import base64
    from lifecycle.admin_players import Players
    uuid='00000000-0000-0000-0000-000000000001'
    players=Players(Mock(),tmp_path)
    players.persisted=Mock(return_value={'java:'+uuid:{'name':'SavedPlayer'}})
    assert players.atlas_cached_profile(uuid)==('SavedPlayer',None)
    assert not (tmp_path/'PlayerProfiles').exists()
    folder=tmp_path/'PlayerProfiles/java';folder.mkdir(parents=True)
    record=folder/(uuid+'.json');record.write_text(json.dumps({'name':'CachedPlayer','skin':True}))
    png=folder/(uuid+'.png');png.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='))
    before={p.name:p.read_bytes() for p in folder.iterdir()}
    assert players.atlas_cached_profile(uuid)==('CachedPlayer',before[png.name])
    assert {p.name:p.read_bytes() for p in folder.iterdir()}==before
    with pytest.raises(ValueError,match='Invalid Atlas player UUID'):players.atlas_cached_profile('../bad')


def test_native_java_property_round_trip(tmp_path,monkeypatch):
    c,_,world=owner(tmp_path,monkeypatch)
    path=CinterForgeJava.hosting_directory(driver.ROOT/'Server/Java',world)/'server.properties';path.parent.mkdir(parents=True)
    original='#Minecraft server properties\nmax-players=20\nmotd=Hello\\: world\ncustom-property=a\\\n  b\nrcon.password=secret-original\nresource-pack=https\\://example.org/Essentials\n'
    path.write_text(original)
    result=c.action('properties-load',{'edition':'java'});rows={p['name']:p for p in result['properties']}
    assert result['native_catalog'] and rows['motd']['value']=='Hello: world'
    assert rows['custom-property']['value']=='ab'
    assert rows['rcon.password']['secret_set'] and rows['rcon.password']['value']==''
    assert 'secret-original' not in json.dumps(result)
    assert not rows['level-name']['editable'] and not rows['resource-pack']['editable']
    payload={'edition':'java','world':c.selected,'revision':result['revision'],'changes':{'max-players':'30','motd':'A: new = message','custom-property':'value'}}
    c.action('properties-update',payload)
    assert 'max-players=30\n' in path.read_text() and 'motd=A\\: new \\= message\n' in path.read_text()
    assert 'rcon.password=secret-original\n' in path.read_text()
    with pytest.raises(RuntimeError,match='Saved properties changed'): c.action('properties-update',payload)
    loaded=c.action('properties-load',{'edition':'java'});payload['revision']=loaded['revision'];payload['changes']={'max-players':'bad','motd':'never written'}
    before=path.read_bytes()
    with pytest.raises(ValueError,match='positive integer'):c.action('properties-update',payload)
    assert path.read_bytes()==before
    payload['changes']={'level-name':'other'}
    with pytest.raises(ValueError,match='not editable'):c.action('properties-update',payload)
    c.java=Mock();c.java.poll.return_value=None;c.java_ready=True;c.java_log=tmp_path/'java.log';c.java_log.touch()
    payload['changes']={'max-players':'44'}
    with pytest.raises(RuntimeError,match='Stop Java'):c.action('properties-update',payload)
    assert path.read_bytes()==before


def test_java_initial_properties_preserve_native_defaults(tmp_path,monkeypatch):
    c,_,world=owner(tmp_path,monkeypatch);path=CinterForgeJava.hosting_directory(driver.ROOT/'Server/Java',world)/'server.properties'
    result=c.action('properties-load',{'edition':'java'})
    assert not result['native_catalog'] and not path.exists()
    result=c.action('properties-update',{'edition':'java','world':c.selected,'revision':result['revision'],'changes':{'motd':'new world'}})
    assert not result['native_catalog']
    assert 'online-mode=true\n' in path.read_text() and 'server-port=25565\n' in path.read_text()
    assert 'motd=new world\n' in path.read_text()


def test_native_bedrock_batch_preserves_policy_and_world(tmp_path,monkeypatch):
    c,m,world=owner(tmp_path,monkeypatch)
    policy=m.run_root/'ServerProperties.json';native=m.run_root/'server.properties'
    policy.write_text(json.dumps({'schema':'cinterforge.bedrock.properties.v1','server':{},'world':{'showcoordinates':'true'}}))
    result=c.action('properties-load',{'edition':'bedrock'});rows={p['name']:p for p in result['properties']}
    assert rows['max-players']['value']=='12' and rows['future-setting']['value']=='two'
    assert rows['allow-cheats']['value']=='true' and not rows['allow-cheats']['editable']
    assert rows['showcoordinates']['value']=='inherit' and rows['showcoordinates']['effective_value']=='true' and rows['showcoordinates']['scope']=='level.dat' and result['native_catalog']
    assert rows['spawnradius']['value']=='0' and not rows['spawnradius']['editable']
    assert not rows['eduOffer']['editable']
    payload={'edition':'bedrock','world':c.selected,'revision':result['revision'],'changes':{'max-players':'24','future-setting':'three'}}
    result=c.action('properties-update',payload)
    assert 'max-players=24\n' in native.read_text() and 'future-setting=three\n' in native.read_text()
    assert json.loads(policy.read_text())['world']=={'showcoordinates':'true'}
    payload.update(revision=result['revision'],changes={'max-players':'25','tick-distance':'100'})
    before=(native.read_bytes(),policy.read_bytes())
    with pytest.raises(ValueError,match='tick-distance'):c.action('properties-update',payload)
    assert (native.read_bytes(),policy.read_bytes())==before
    m.status.return_value={'running':True}
    with pytest.raises(RuntimeError,match='Stop Bedrock'):c.action('properties-update',payload)
    assert (native.read_bytes(),policy.read_bytes())==before
    assert (world/'level.dat').read_bytes()==b''


def test_deployment_managed_properties_explicit_and_secret_replacement(tmp_path,monkeypatch):
    c,m,world=owner(tmp_path,monkeypatch);monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
    for edition in ['java','bedrock']:
        result=c.action('properties-load',{'edition':edition}); rows={p['name']:p for p in result['properties']}
        assert not rows['server-port']['editable']
    result=c.action('properties-load',{'edition':'bedrock'}); rows={p['name']:p for p in result['properties']}
    assert rows['transport']['value']=='nethernet' and not rows['transport']['editable']
    path=CinterForgeJava.hosting_directory(driver.ROOT/'Server/Java',world)/'server.properties';path.parent.mkdir(parents=True);path.write_text('rcon.password=oldsecret\n')
    result=c.action('properties-load',{'edition':'java'});c.action('properties-update',{'edition':'java','world':c.selected,'revision':result['revision'],'changes':{'rcon.password':''}})
    assert 'rcon.password=\n' in path.read_text()


def test_admin_http_console_and_property_routes(tmp_path,monkeypatch):
    c,m,_=owner(tmp_path,monkeypatch)
    c.java=Mock();c.java.poll.return_value=None;c.java_ready=True;c.java_key=c.selected;c.java_log=tmp_path/'java.log';c.java_log.write_text('Java ready\n')
    monkeypatch.setattr(c,'bedrock_status',lambda:'running');c.bedrock_key=c.selected;m.status.return_value={'running':True}
    m._log_path.return_value=tmp_path/'bedrock.log';m._log_path.return_value.write_text('Bedrock ready\n')
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=c) as view:
        port=view.server.server_port;conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        def post(action,payload,origin=None):
            conn.request('POST','/api/craftmaster/manage/'+action,json.dumps(payload),{'Content-Type':'application/json','Origin':origin or f'http://127.0.0.1:{port}'})
            res=conn.getresponse();raw=res.read();return res.status,raw
        conn.request('GET','/');response=conn.getresponse();response.read()
        assert response.status==302 and response.getheader('Location')=='/admin/'
        conn.request('GET','/admin/');response=conn.getresponse();html=response.read()
        assert response.status==200 and b'id="current-world-thumb"' in html
        assert all(f'data-workspace="{name}"'.encode() in html for name in ['worlds','java','bedrock'])
        assert b'id="property-update"' in html and b'id="property-load"' in html and b'id="property-toggle"' in html
        assert post('properties-load',{'edition':'java'})[0]==200
        assert post('command',{'edition':'java','world':c.selected,'command':'/list'})[0]==200
        c.java.stdin.write.assert_called_once_with(b'list\n')
        assert post('command',{'edition':'bedrock','world':c.selected,'command':'say Hello'})[0]==200
        m.console_command.assert_called_once_with('say Hello')
        for command in ['stop','/minecraft:stop','list\nstop','\x00list']:
            assert post('command',{'edition':'java','world':c.selected,'command':command})[0]==409
        assert post('command',{'edition':'java','world':'different','command':'list'})[0]==409
        assert post('command',{'edition':'java','world':c.selected,'command':'list'},'http://elsewhere.example')[0]==403
        conn.close()


def test_world_player_access_isolation_and_native_materialization(tmp_path,monkeypatch):
    from lifecycle import admin_players as ap
    c,m,world=owner(tmp_path,monkeypatch)
    first=c.rows[c.selected];second_path=tmp_path/'TestGrounds';second_path.mkdir();(second_path/'level.dat').touch()
    second={'id':'b'*24,'edition':'java','path':str(second_path),'name':'TestGrounds','export':'TestGrounds'}
    first['export']='Candlewood';c.rows[second['id']]=second
    m._world_settings.return_value={'selected':{'path':str(world/'CinterForge/Bedrock/Candlewood')}}
    (m.run_root/'permissions.json').write_text('[{"xuid":"12345","permission":"operator"}]')
    (m.run_root/'allowlist.json').write_text('[{"xuid":"12345","name":"Example Player","ignoresPlayerLimit":false}]')
    (m.run_root/'server.properties').write_text('allow-list=true\ndefault-player-permission-level=member\n')
    p=c.players
    assert p._policy(first,'bedrock')['enabled']
    assert p._policy(first,'bedrock')['lists']['permissions.json'][0]['permission']=='operator'
    assert p._policy(second,'bedrock')['lists']['permissions.json']==[]
    p.apply(second,'bedrock');assert json.loads((m.run_root/'permissions.json').read_text())==[]
    p.apply(first,'bedrock');assert json.loads((m.run_root/'permissions.json').read_text())[0]['xuid']=='12345'
    monkeypatch.setattr(ap,'lookup',lambda edition,name:('56789',name))
    c.selected=second['id'];result=p.add('bedrock','New Player');assert not result['resolved']
    monkeypatch.setattr(ap,'texture_profile',lambda edition,key:(None,None))
    result=p.profile(result['key'],True);assert result['key']=='bedrock:56789'
    p.set_access_mode(second,'bedrock',True)
    p.change(result['key'],'OP');assert p._policy(second,'bedrock')['lists']['permissions.json']==[{'xuid':'56789','permission':'operator'}]
    p.change(result['key'],'Disallow');assert p._policy(second,'bedrock')['lists']['allowlist.json']==[]
    assert p._policy(first,'bedrock')['lists']['permissions.json'][0]['xuid']=='12345'
    p.apply(second,'bedrock');assert json.loads((m.run_root/'permissions.json').read_text())[0]['permission']=='member'
    assert (second_path/'CinterForge/PlayerAccess/bedrock.json').is_file()


def test_saved_java_spawn_and_native_bedrock_startup(tmp_path):
    import gzip,struct
    from data.CinterForgeBedrockProperties import read_java_spawn
    def name(n): return struct.pack('>H',len(n))+n
    xyz=(-123,65,456)
    data=b'\x0a\x00\x00\x0a'+name(b'Data')+b''.join(b'\x03'+name(k)+struct.pack('>i',v) for k,v in zip((b'SpawnX',b'SpawnY',b'SpawnZ'),xyz))+b'\x00\x00'
    path=tmp_path/'level.dat';path.write_bytes(gzip.compress(data))
    assert read_java_spawn(path)==xyz
    assert driver.bedrock_startup_commands(tmp_path)==('setworldspawn -123 65 456','gamerule spawnradius 0')
    modern=b'\x0a\x00\x00\x0a'+name(b'Data')+b'\x0a'+name(b'spawn')+b'\x0b'+name(b'pos')+struct.pack('>iiii',3,*xyz)+b'\x08'+name(b'dimension')+name(b'minecraft:overworld')+b'\x00\x00\x00'
    path.write_bytes(gzip.compress(modern));assert read_java_spawn(path)==xyz
    manager=Mock();manager.status.return_value={'running':True,'server_ready':True}
    driver.enforce_bedrock_startup(manager,driver.bedrock_startup_commands(tmp_path));assert [x.args[0] for x in manager.console_command.call_args_list]==['setworldspawn -123 65 456','gamerule spawnradius 0']
    assert driver.bedrock_startup_commands()==('gamerule spawnradius 0',)
    manager.status.return_value={'running':False}
    with pytest.raises(RuntimeError,match='exited'): driver.enforce_bedrock_startup(manager,('gamerule spawnradius 0',))


def test_unresolved_player_never_gets_fabricated_id_or_skin(tmp_path,monkeypatch):
    from lifecycle import admin_players as ap
    c,_,_=owner(tmp_path,monkeypatch)
    monkeypatch.setattr(ap,'lookup',lambda edition,name:(None,name))
    item=c.players.add('java','ExampleUser')
    assert not item['resolved']
    assert c.players.profile(item['key'])['skin'] is None
    with pytest.raises(ValueError,match='Resolve'): c.players.change(item['key'],'OP')


def test_identity_provider_fallbacks_and_failure_diagnostics(monkeypatch):
    from lifecycle import admin_players as ap
    from urllib.error import HTTPError, URLError
    import socket
    calls=[]
    def xbox(url):
        calls.append(url)
        if 'geysermc' in url: raise HTTPError(url,503,'Unavailable',None,None)
        return b'{"success":true,"data":{"player":{"id":"2535432196048835","username":"Example Player"}}}'
    monkeypatch.setattr(ap,'get',xbox)
    assert ap.lookup('bedrock','Example Player')==('2535432196048835','Example Player')
    assert calls==['https://api.geysermc.org/v2/xbox/xuid/Example%20Player','https://playerdb.co/api/player/xbox/Example%20Player']
    def java(url):
        if 'minecraftservices' in url: raise URLError(socket.gaierror(-2,'DNS'))
        return b'{"id":"069a79f444e94726a5befca90e38aaf5","name":"Notch"}'
    monkeypatch.setattr(ap,'get',java)
    assert ap.lookup('java','notch')==('069a79f4-44e9-4726-a5be-fca90e38aaf5','Notch')
    def failure(url):
        if 'geysermc' in url: raise HTTPError(url,503,'Unavailable',None,None)
        raise URLError(socket.gaierror(-2,'DNS'))
    monkeypatch.setattr(ap,'get',failure)
    with pytest.raises(ap.LookupUnavailable,match='Geyser: HTTP 503.*PlayerDB: DNS lookup failed'):
        ap.lookup('bedrock','Example Player')
    def missing(url):
        if 'geysermc' in url: return b'{}'
        raise HTTPError(url,404,'Not found',None,None)
    monkeypatch.setattr(ap,'get',missing)
    assert ap.lookup('bedrock','Example Player')==(None,'Example Player')
    def empty_primary(url):
        if 'geysermc' in url: return b'{}'
        return b'{"success":true,"data":{"player":{"id":"12345","username":"Example Player"}}}'
    monkeypatch.setattr(ap,'get',empty_primary)
    assert ap.lookup('bedrock','Example Player')==('12345','Example Player')
    def mismatch(url):
        if 'geysermc' in url: raise HTTPError(url,503,'Unavailable',None,None)
        return b'{"success":true,"data":{"player":{"id":"12345","username":"Other Player"}}}'
    monkeypatch.setattr(ap,'get',mismatch)
    with pytest.raises(ap.LookupUnavailable,match='PlayerDB: invalid'):
        ap.lookup('bedrock','Example Player')


def test_lookup_retry_replaces_pending_world_identity(tmp_path,monkeypatch):
    from lifecycle import admin_players as ap
    c,m,world=owner(tmp_path,monkeypatch);p=c.players;m._log_path.return_value=tmp_path/'bedrock.log'
    def unavailable(edition,name): raise ap.LookupUnavailable('Geyser: HTTP 503; PlayerDB: HTTP 429')
    monkeypatch.setattr(ap,'lookup',unavailable)
    pending=p.add('bedrock','Example Player')
    assert not pending['resolved'] and pending['lookup_error'] is None
    assert '503' in p.profile(pending['key'],True)['lookup_error']
    assert '429' in p.snapshot()['players'][0]['lookup_error']
    monkeypatch.setattr(ap,'lookup',lambda edition,name:('12345',name))
    monkeypatch.setattr(ap,'texture_profile',lambda edition,key:(None,None))
    resolved=p.profile(pending['key'],True)
    assert resolved['key']=='bedrock:12345'
    saved=json.loads((world/'CinterForge/PlayerAccess/Players.json').read_text())
    assert list(saved)==['bedrock:12345']
    assert [r['key'] for r in p.snapshot()['players']]==['bedrock:12345']
    monkeypatch.setattr(ap,'lookup',unavailable)
    assert p.add('bedrock','Example Player')['resolved']


def test_bedrock_name_only_access_and_automatic_first_login(tmp_path,monkeypatch):
    from lifecycle import admin_players as ap
    c,m,world=owner(tmp_path,monkeypatch);p=c.players;row=c.world()
    log=tmp_path/'bedrock.log';m._log_path.return_value=log
    log.write_text('[2026-11-28 13:00:00 INFO] Player connected: Old Name, xuid: 99999\n')
    def no_lookup(*args): raise AssertionError('Adding a gamertag must never call external lookup')
    monkeypatch.setattr(ap,'lookup',no_lookup)
    p.set_access_mode(row,'bedrock',True)
    result=c.action('players-add',{'edition':'bedrock','name':'Example Player','world':c.selected})
    key=result['key'];assert key=='bedrock:name:example player' and not result['resolved']
    assert p._policy(row,'bedrock')['lists']['allowlist.json']==[{'name':'Example Player','ignoresPlayerLimit':False}]
    c.action('players-change',{'key':key,'permission':'OP','world':c.selected})
    assert p._policy(row,'bedrock')['pending']['example player']['permission']=='OP'
    assert p._policy(row,'bedrock')['lists']['permissions.json']==[]
    pending=next(r for r in p.snapshot()['players'] if r['key']==key)
    assert pending['permission']=='OP' and pending['pending_permission']=='OP'
    assert p.profile(key)['skin'] is None
    p.apply(row,'bedrock')
    assert json.loads((m.run_root/'allowlist.json').read_text())==[{'name':'Example Player','ignoresPlayerLimit':False}]
    assert json.loads((m.run_root/'permissions.json').read_text())==[]
    c.bedrock_key=row['id'];c.bedrock_offset=log.stat().st_size
    monkeypatch.setattr(c,'bedrock_status',lambda:'running')
    # Spoofed chat or old connection logs cannot authorize a pending account.
    with log.open('a') as f: f.write('[2026-11-28 13:00:01 INFO] Chat: Player connected: Example Player, xuid: 77777\n')
    p.tick();assert p._policy(row,'bedrock')['pending']['example player']['permission']=='OP'
    with log.open('a') as f: f.write('[2026-11-28 13:00:02 INFO] Player connected: Example Player, xuid: 12345\n')
    p.tick()
    assert p._policy(row,'bedrock')['pending']=={}
    assert json.loads((m.run_root/'permissions.json').read_text())==[{'xuid':'12345','permission':'operator'}]
    assert json.loads((m.run_root/'allowlist.json').read_text())==[{'name':'Example Player','ignoresPlayerLimit':False,'xuid':'12345'}]
    assert [a.args[0] for a in m.console_command.call_args_list]==['permission reload','allowlist reload']
    p.tick();assert m.console_command.call_count==2
    players=p.snapshot()['players'];assert not any(r['key']==key for r in players)
    assert next(r for r in players if r['key']=='bedrock:12345')['online']
    assert p.persisted()['bedrock:12345']['confirmation']=='native connection'
    other_path=tmp_path/'Other';other_path.mkdir();(other_path/'level.dat').touch()
    other={'id':'b'*24,'edition':'java','name':'Other','path':str(other_path)};c.rows[other['id']]=other
    assert p._policy(other,'bedrock')['lists']['permissions.json']==[]


def test_bedrock_pending_disallow_and_manual_xuid(tmp_path,monkeypatch):
    c,m,world=owner(tmp_path,monkeypatch);p=c.players;row=c.world();m._log_path.return_value=tmp_path/'bedrock.log'
    key=p.add('bedrock','Offline Friend')['key']
    with pytest.raises(RuntimeError,match='allowlist'): p.change(key,'Disallow')
    p.set_access_mode(row,'bedrock',True);p.change(key,'Disallow')
    assert p._policy(row,'bedrock')['lists']['allowlist.json']==[]
    assert p._policy(row,'bedrock')['pending']['offline friend']['permission']=='Disallow'
    p.change(key,'OP')
    with pytest.raises(ValueError,match='valid Xbox XUID'): p.manual_xuid(key,'not-an-id')
    result=c.action('players-xuid',{'world':c.selected,'key':key,'xuid':'2535432196048835'})
    assert result['key']=='bedrock:2535432196048835'
    assert p._policy(row,'bedrock')['pending']=={}
    p.apply(row,'bedrock')
    assert json.loads((m.run_root/'permissions.json').read_text())==[{'xuid':'2535432196048835','permission':'operator'}]
    assert p.persisted()[result['key']]['confirmation']=='administrator'
    assert not m.console_command.called


def test_bedrock_offline_mode_never_promotes_pending_op(tmp_path,monkeypatch):
    c,m,world=owner(tmp_path,monkeypatch);p=c.players;row=c.world();log=tmp_path/'bedrock.log';m._log_path.return_value=log
    key=p.add('bedrock','Example Player')['key'];p.change(key,'OP');p.apply(row,'bedrock')
    (m.run_root/'server.properties').write_text('online-mode=false\nallow-list=false\n')
    c.bedrock_key=row['id'];monkeypatch.setattr(c,'bedrock_status',lambda:'running')
    log.write_text('Player connected: Example Player, xuid: 12345\n')
    p.tick();assert not m.console_command.called
    assert p._policy(row,'bedrock')['pending']['example player']['permission']=='OP'
    assert json.loads((m.run_root/'permissions.json').read_text())==[]
    assert not p.persisted()['bedrock:12345'].get('confirmed_name')


def test_world_education_settings_are_per_world_and_apply_before_launch(tmp_path,monkeypatch):
    from zipfile import ZipFile
    from lifecycle.admin_properties import world_policy, apply_saved_world_properties
    from data.CinterForgeBedrockProperties import read_world_settings
    c,m,world=owner(tmp_path,monkeypatch)
    other=tmp_path/'Other';other.mkdir();(other/'level.dat').touch()
    row=c.rows[c.selected]; row['export']='Candlewood'
    bedrock=world/'CinterForge/Bedrock/Candlewood';bedrock.mkdir(parents=True)
    with ZipFile(driver.REPO/'data/MCTemplate.mcworld') as z:
        (bedrock/'level.dat').write_bytes(z.read('level.dat'))
    original=(bedrock/'level.dat').read_bytes(); original_edu=read_world_settings(bedrock/'level.dat').get('eduOffer')
    props=c.action('properties-load',{'edition':'bedrock'})
    payload={'edition':'bedrock','world':c.selected,'revision':props['revision'],'changes':{'educationFeaturesEnabled':'true','keepinventory':'true'}}
    c.action('properties-update',payload)
    assert world_policy(row)=={'educationFeaturesEnabled':'true','keepinventory':'true'}
    assert world_policy({'path':str(other)})=={}
    assert (bedrock/'level.dat').read_bytes()==original
    apply_saved_world_properties(row,bedrock/'level.dat')
    actual=read_world_settings(bedrock/'level.dat')
    assert actual['educationFeaturesEnabled']=='true' and actual['keepinventory']=='true'
    assert actual.get('eduOffer')==original_edu
    with pytest.raises(ValueError,match='not editable'):
        loaded=c.action('properties-load',{'edition':'bedrock'})
        c.action('properties-update',{**payload,'revision':loaded['revision'],'changes':{'spawnradius':'5'}})
    loaded=c.action('properties-load',{'edition':'bedrock'})
    c.action('properties-update',{**payload,'revision':loaded['revision'],'changes':{'educationFeaturesEnabled':'inherit'}})
    assert world_policy(row)=={'keepinventory':'true'}


def test_hosting_routes_are_local_only(tmp_path,monkeypatch):
    from lifecycle import deployment
    c,m,world=owner(tmp_path,monkeypatch)
    monkeypatch.setattr(deployment,'targets',lambda:{'interserver':{'host':'example.org'}})
    monkeypatch.setattr(deployment,'hosting_profiles',lambda:[{'name':'interserver'}])
    transfer=Mock(return_value=['Remote only']);monkeypatch.setattr(deployment,'hosting_worlds',transfer)
    delete=Mock();monkeypatch.setattr(deployment,'delete_hosting',delete)
    monkeypatch.setattr(c,'refresh',lambda:None)
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=c) as view:
        port=view.server.server_port;conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        def post(action,payload,headers=None):
            conn.request('POST','/api/craftmaster/manage/'+action,json.dumps(payload),{'Content-Type':'application/json','Origin':f'http://127.0.0.1:{port}',**(headers or {})})
            res=conn.getresponse();return res.status,res.read()
        assert post('hosting-profiles',{})[0]==200
        assert post('hosting-profiles',{}, {'X-Forwarded-For':'192.0.2.9'})[0]==403
        assert post('hosting-delete',{'target':'interserver'})[0]==409
        assert post('hosting-delete',{'target':'interserver','confirm':True},{'X-Forwarded-For':'192.0.2.9'})[0]==403
        delete.assert_not_called()
        assert post('hosting-delete',{'target':'interserver','confirm':True})[0]==200
        delete.assert_called_once_with('interserver')
        assert post('hosting-list',{'target':'interserver'})[0]==200
        assert post('hosting-pull',{'target':'interserver','folder':'Remote only'})[0]==200
        assert transfer.call_args.args[2]=='pull' and transfer.call_args.kwargs['folder']=='Remote only'
        assert post('hosting-push',{'target':'interserver','world':'wrong'})[0]==409
        assert post('hosting-push',{'target':'interserver','world':c.selected})[0]==200
        assert transfer.call_args.args[2]=='push' and transfer.call_args.kwargs['source']==world
        other=tmp_path/'Non-current local';other.mkdir();(other/'level.dat').touch()
        key='b'*24;c.rows[key]={'id':key,'edition':'java','path':str(other),'name':other.name}
        assert post('hosting-push',{'target':'interserver','world':key,'replace':True})[0]==200
        assert transfer.call_args.kwargs['source']==other and c.selected=='a'*24
        assert post('hosting-pull-saved',{'target':'interserver','folder':'Remote only','replace':True})[0]==200
        assert transfer.call_args.args[2]=='pull-saved' and transfer.call_args.kwargs['folder']=='Remote only'
        assert post('hosting-unpublish',{'target':'interserver','folder':'Remote only'})[0]==409
        assert post('hosting-unpublish',{'target':'interserver','folder':'Remote only','confirm':True})[0]==200
        assert transfer.call_args.args[2]=='unpublish' and transfer.call_args.kwargs['folder']=='Remote only'
        monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
        assert post('hosting-profiles',{})[0]==409
        assert post('hosting-delete',{'target':'interserver','confirm':True})[0]==409
        delete.assert_called_once_with('interserver')
        assert post('hosting-unpublish',{'target':'interserver','folder':'Remote only','confirm':True})[0]==409
        conn.close()


@pytest.mark.parametrize("native_prefix", ["", "System chat: "])
def test_atlas_live_positions_from_managed_console(tmp_path,monkeypatch,native_prefix):
    c,m,_=owner(tmp_path,monkeypatch)
    c.java=Mock();c.java.poll.return_value=None;c.java_key=c.selected;c.java_ready=True
    c.java_log=tmp_path/'java.log';c.java_log.write_text('previous session\n')
    c.bedrock_key=c.selected; c.bedrock_started=1
    m._log_path.return_value=tmp_path/'bedrock.log';m._log_path.return_value.write_text('previous session\n')
    monkeypatch.setattr(c,'bedrock_status',lambda:'running')
    mode={'missing':False,'empty':False,'stale':False}
    def java_write(data):
        commands=data.decode().splitlines()
        token=commands[0].split()[-1].removeprefix('cinterforge:atlas_').removesuffix('_start')
        assert len(token)==32
        marker=lambda phase:'data get storage cinterforge:atlas_'+token+'_'+phase
        assert commands==[marker('start'),'execute as @a at @s if dimension minecraft:overworld run data get entity @s Pos',marker('overworld'),
            'execute as @a at @s if dimension minecraft:the_nether run data get entity @s Pos',marker('nether'),
            'execute as @a at @s if dimension minecraft:the_end run data get entity @s Pos',marker('end'),
            'execute as @a run data get entity @s Rotation',marker('rotation'),'list',marker('done')]
        responses={
            commands[1]:['Steve has the following entity data: [10.5d, 65.0d, -20.0d]',
                '<Steve> Steve has the following entity data: [999d,999d,999d]'],
            commands[3]:['NetherPlayer has the following entity data: [8.0d, 70.0d, 9.0d]'],
            commands[5]:['EndPlayer has the following entity data: [1.0d, 62.0d, -3.0d]',
                         'Gone has the following entity data: [1.0d, 2.0d, 3.0d]'],
            commands[7]:['Steve has the following entity data: [-45.0f, 2.0f]',
                         'NetherPlayer has the following entity data: [90.0f, 0.0f]',
                         'EndPlayer has the following entity data: [180.0f, 0.0f]'],
            'list':['There are 3 of a max of 20 players online: Steve, NetherPlayer, EndPlayer']}
        if mode['missing']:
            responses[commands[1]]=[]
            responses['list']=['There are 4 of a max of 20 players online: Steve, NetherPlayer, EndPlayer, NewPlayer']
        if mode['empty']:
            responses={command:[] for command in responses}
            responses['list']=['There are 0 of a max of 20 players online: ']
        with c.java_log.open('a') as log:
            def native(message):log.write('[19:00:00] [Server thread/INFO]: '+native_prefix+message+'\n')
            # An unrelated earlier list must not terminate the current batch.
            native('There are 0 of a max of 20 players online: ')
            for command in commands:
                if command.startswith('data get storage '):
                    key=command.split()[-1]
                    if mode['stale'] and key.endswith('_done'): key=key.replace(token,'0'*32)
                    native('Storage '+key+' has the following contents: {}')
                else:
                    for message in responses[command]:native(message)
    c.java.stdin.write.side_effect=java_write
    def bedrock_write(command):
        assert command.startswith('scriptevent cinter:atlas_positions ')
        token=command.split()[-1]
        player={'token':token,'name':'Alex','dimension':'minecraft:nether','x':-100.5,'y':42,'z':99,'yaw':90}
        with m._log_path.return_value.open('a') as log:
            log.write('[Scripting] CINTERFORGE_ATLAS_PLAYER:'+json.dumps({**player,'token':'wrong','name':'Old'})+'\n')
            log.write('[Scripting] CINTERFORGE_ATLAS_PLAYER:'+json.dumps(player)+'\n')
            log.write('[Scripting] CINTERFORGE_ATLAS_PLAYER:'+json.dumps({**player,'name':'Invalid','x':None})+'\n')
            log.write('[Scripting] CINTERFORGE_ATLAS_END:'+token+'\n')
    m.console_command.side_effect=bedrock_write
    result=c.players.live_positions(c.selected)
    java=[{'name':'Steve','edition':'java','dimension':'overworld','x':10.5,'y':65.0,'z':-20.0,'yaw':-45.0},
          {'name':'NetherPlayer','edition':'java','dimension':'nether','x':8.0,'y':70.0,'z':9.0,'yaw':90.0},
          {'name':'EndPlayer','edition':'java','dimension':'end','x':1.0,'y':62.0,'z':-3.0,'yaw':180.0}]
    bedrock={'name':'Alex','edition':'bedrock','dimension':'nether','x':-100.5,'y':42,'z':99,'yaw':90}
    assert result=={'players':java+[bedrock]}
    assert c.players.live_positions(c.selected)==result
    c.java.stdin.write.assert_called_once();m.console_command.assert_called_once()
    assert c.players.live_positions('b'*24)=={'players':[]}
    # A missing coordinate reply cannot turn a connected Java player offline.
    c.players.position_cache.clear();mode['missing']=True
    assert c.players.live_positions(c.selected)=={'players':java[1:]+[bedrock],
        'connected':[{'name':'Steve','edition':'java'},{'name':'NewPlayer','edition':'java'}]}
    c.players.position_cache.clear();mode['missing']=False;mode['stale']=True
    assert c.players.live_positions(c.selected)=={'players':[bedrock],'unavailable':['java'],'position_unavailable':['java']}
    c.players.position_cache.clear();mode['stale']=False;mode['empty']=True
    assert c.players.live_positions(c.selected)=={'players':[bedrock]}
    c.players.position_cache.clear();mode['empty']=False
    m._log_path.return_value=tmp_path/'missing-bedrock.log'
    partial=c.players.live_positions(c.selected)
    assert partial=={'players':java,'unavailable':['bedrock'],'position_unavailable':['bedrock']}
    assert c.players.live_positions(c.selected)==partial
    c.bedrock_key=None;c.java_key=None
    assert c.players.live_positions(c.selected)=={'players':[]}
    assert not c.players.registry.exists()


@pytest.mark.parametrize('edition', ['java','bedrock'])
def test_atlas_presence_independent_of_gps_replies(tmp_path,monkeypatch,edition):
    c,m,_=owner(tmp_path,monkeypatch)
    log=tmp_path/(edition+'.log')
    if edition=='java':
        c.java=Mock();c.java.poll.return_value=None;c.java_ready=True
        c.java_key=c.selected;c.java_log=log
        start='[20:00:00] [Server thread/INFO]: Done (1.0s)! For help, type "help"\n'
        join='[20:00:01] [Server thread/INFO]: System chat: Steve joined the game\n'
        leave='[20:00:02] [Server thread/INFO]: System chat: Steve left the game\n'
        spoof='[20:00:01] [Server thread/INFO]: System chat: <Steve> FakePlayer joined the game\n'
        name='Steve'
    else:
        c.bedrock_key=c.selected;c.bedrock_started=1
        monkeypatch.setattr(c,'bedrock_status',lambda:'running')
        m._log_path.return_value=log
        start='[2026-11-28 20:00:00:000 INFO] Server started.\n'
        join='[2026-11-28 20:00:01:000 INFO] Player connected: Alex Player, xuid: 12345\n'
        leave='[2026-11-28 20:00:02:000 INFO] Player disconnected: Alex Player, xuid: 12345\n'
        spoof='[2026-11-28 20:00:01:000 INFO] <Alex Player> Player connected: Fake, xuid: 1234\n'
        name='Alex Player'
    historical='[old session]\n'+join+leave
    if edition=='bedrock': c.bedrock_offset=len(historical.encode());log.write_text(historical+start+join+spoof)
    else: log.write_text(start+join+spoof)
    monkeypatch.setattr(c.players,'_query_positions',lambda *args:None)
    def poll():
        c.players.position_cache.clear();return c.players.live_positions(c.selected)
    assert poll()=={'players':[],'connected':[{'edition':edition,'name':name}],'position_unavailable':[edition]}
    with log.open('a') as f:f.write(leave)
    assert poll()=={'players':[],'position_unavailable':[edition]}
    with log.open('a') as f:f.write(join)
    assert poll()['connected']==[{'edition':edition,'name':name}]
    # A log from a different world cannot appear in this one.
    assert c.players.live_positions('b'*24)=={'players':[]}
    # Truncated log without startup or events cannot prove everybody offline.
    log.write_text('log truncated\n')
    assert poll()=={'players':[],'unavailable':[edition],'position_unavailable':[edition]}
    assert not c.players.registry.exists()


def test_world_discord_settings_http(tmp_path, monkeypatch):
    from urllib.parse import urlencode
    from lifecycle.deployment import admin_verifier

    control, manager, world = owner(tmp_path, monkeypatch)
    first_id = control.selected
    other_id = 'b' * 24
    other = tmp_path / 'Other'
    other.mkdir()
    (other / 'level.dat').touch()
    control.rows[other_id] = {'id': other_id, 'name': 'Other', 'edition': 'java', 'path': str(other)}
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST', 'example.org')
    monkeypatch.setenv('CINTER_DEPLOY_ADMIN_HTTPS_PROXY', '1')
    view = Preview(tmp_path, 'NoAtlas', 'NoAtlas', browser=False, hosted=True, management=control)
    view.admin_verifier = admin_verifier('fixture-password')
    route = '/api/craftmaster/world/discord'
    save_route = '/api/craftmaster/manage/discord-update'
    settings = {'server': 'CinterForge', 'text_channel': 'candlewood-chat',
                'voice_channel': 'Candlewood Voice', 'invite_url': 'https://discord.gg/example'}
    empty = dict.fromkeys(settings, '')
    defaults = {'server': 'CinterForge Internal', 'text_channel': 'minecraft-comms',
                'voice_channel': 'minecraft-voice', 'invite_url': ''}
    proxy = {'Host': 'example.org', 'X-Forwarded-Proto': 'https', 'Origin': 'https://example.org'}
    with view:
        def request(method, path, body=None, headers=None):
            conn = http.client.HTTPConnection('127.0.0.1', view.server.server_port, timeout=5)
            conn.request(method, path, body=body, headers={**proxy, **(headers or {})})
            response = conn.getresponse()
            result = (response.status, response.read(), response.getheader('Set-Cookie'))
            conn.close()
            return result

        assert json.loads(request('GET', route)[1]) == {'current_world': 'Candlewood', **defaults}
        code, response, _ = request('GET', route + '?utm_source=chatgpt.com')
        assert code == 200 and json.loads(response) == {'current_world': 'Candlewood', **defaults}
        assert not (world / 'CinterForge/Discord.json').exists()
        assert request('GET', route + '?id=' + other_id)[0] == 403
        assert request('GET', route + '?id=' + other_id + '&utm_source=chatgpt.com')[0] == 403
        assert request('GET', route + '?id=&utm_source=chatgpt.com')[0] == 400
        assert request('GET', route + '?id=' + first_id + '&id=' + other_id)[0] == 400
        body = json.dumps({'world': first_id, 'settings': settings})
        assert request('POST', save_route, body, {'Content-Type': 'application/json'})[0] == 403
        code, _, cookie = request('POST', '/admin/login', urlencode({'password': 'fixture-password'}),
                                 {'Content-Type': 'application/x-www-form-urlencoded'})
        assert code == 303
        session = {'Cookie': cookie.split(';')[0], 'Content-Type': 'application/json'}
        assert request('POST', save_route, body, {**session, 'Origin': 'https://wrong.org'})[0] == 403
        assert request('POST', save_route, body, session)[0] == 200
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Candlewood', **settings}
        assert json.loads((world / 'CinterForge/Discord.json').read_text()) == settings
        assert json.loads(request('GET', route + '?id=' + other_id, headers=session)[1]) == {'current_world': 'Other', **defaults}
        invalid = json.dumps({'world': first_id, 'settings': {**settings, 'server': 123}})
        assert request('POST', save_route, invalid, session)[0] == 409
        assert json.loads((world / 'CinterForge/Discord.json').read_text()) == settings
        invalid = json.dumps({'world': first_id, 'settings': {**settings, 'server_id': '123'}})
        assert request('POST', save_route, invalid, session)[0] == 409
        control.selected = other_id
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Other', **defaults}
        assert request('GET', route + '?id=' + first_id)[0] == 403
        control.selected = first_id
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Candlewood', **settings}
        control.rows[first_id]['name'] = 'Renamed Candlewood'
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Renamed Candlewood', **settings}
        assert json.loads((world / 'CinterForge/Discord.json').read_text()) == settings
        control.rows[first_id]['name'] = 'Candlewood'
        assert request('POST', save_route, json.dumps({'world': first_id, 'settings': {}}), session)[0] == 200
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Candlewood', **empty}
        manager.console_command.assert_not_called()


def test_story_session_management_routes(tmp_path, monkeypatch):
    c, _, _ = owner(tmp_path, monkeypatch)
    c.story_sessions = Mock()
    c.story_sessions.action.return_value = {'schema':'cinterforge.craftmaster.story-session.v1','provisional':True}
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=c) as view:
        port = view.server.server_port
        conn = http.client.HTTPConnection('127.0.0.1',port,timeout=5)
        def post(action, payload, origin=None, headers=None):
            conn.request('POST','/api/craftmaster/manage/'+action,json.dumps(payload),
                         {'Content-Type':'application/json','Origin':origin or f'http://127.0.0.1:{port}',**(headers or {})})
            response=conn.getresponse(); return response.status,response.read()
        assert post('story-list',{})[0] == 200
        c.story_sessions.action.assert_called_once_with('list',{})
        assert post('story-open',{'story':'STORY-Visitor-Centre'},'http://elsewhere.example')[0] == 403
        assert post('story-list',{},headers={'X-Forwarded-For':'192.0.2.10'})[0] == 403
        assert c.story_sessions.action.call_count == 1
        assert post('library-sources',{},headers={'X-Forwarded-For':'192.0.2.10'})[0] == 403
        conn.close()


def test_story_candidate_hash_and_explicit_provisional(tmp_path):
    import hashlib
    from lifecycle.story_sessions import candidate, Sessions
    project=tmp_path/'STORY-Visitor-Centre'
    (project/'Source').mkdir(parents=True); (project/'Story').mkdir()
    source=project/'Source/story.ni'; source.write_text('Lobby is a room.\n')
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    native=project/'Story/native_game.json'
    model={'schema':'cinterforge.native-game.profile.v1','source_sha256':sha(source),'diagnostics':[]}
    native.write_text(json.dumps(model))
    receipt={'schema':'cinterforge.inform7.build-candidate.v1','story_id':project.name,
             'source_entry':'Source/story.ni','source_sha256':sha(source),'native_profile_supported':True,
             'native_diagnostics':[],'files':{'native_game.json':sha(native)}}
    (project/'Story/candidate.json').write_text(json.dumps(receipt))
    assert candidate(project)==model
    runtime=Mock(); sessions=Sessions(tmp_path,tmp_path/'scratch',runtime)
    assert sessions.action('list',{})['stories']==[{'id':project.name,'available':True}]
    with pytest.raises(ValueError,match='Explicit provisional'): sessions.action('open',{'story':project.name})
    with pytest.raises(ValueError,match='Invalid Story ID'): sessions.action('open',{'story':'../escape','provisional':True})
    runtime.assert_not_called()
    native.write_text('{}')
    with pytest.raises(ValueError,match='hash mismatch'): candidate(project)
    source.write_text('Changed.')
    with pytest.raises(ValueError,match='source changed'): candidate(project)


def test_library_management_reuses_sync_and_rejects_unconfirmed_replacement(tmp_path, monkeypatch):
    from lifecycle import deployment, library_sync
    c, _, _ = owner(tmp_path, monkeypatch)
    monkeypatch.setattr(deployment, 'targets', lambda: {'server-a': {'sshPassword': 'private'}})
    operation = Mock(return_value={'counts': {'upload': 1}})
    monkeypatch.setattr(library_sync, 'operation', operation)
    sources = c.action('library-sources', {})
    assert sources['servers'] == ['server-a'] and 'private' not in json.dumps(sources)
    payload = {'kind': 'stories', 'destination': 'server-a', 'selection': 'STORY-Dracula'}
    assert c.action('library-report', payload) == {'counts': {'upload': 1}}
    operation.assert_called_once_with(driver, 'stories', 'report', 'server-a', 'STORY-Dracula', replace=False)
    with pytest.raises(ValueError, match='confirmation'):
        c.action('library-publish', {**payload, 'replace': True})
    with pytest.raises(ValueError, match='configured'):
        c.action('library-setup', {**payload, 'destination': 'https://elsewhere'})
    assert operation.call_count == 1
    c.action('library-publish', {**payload, 'replace': True, 'confirm': True})
    operation.assert_called_with(driver, 'stories', 'publish', 'server-a', 'STORY-Dracula', replace=True)


def test_story_currency_and_workstation_catalog(tmp_path):
    from lifecycle.story_sessions import world_currency, merchandise_catalog
    data = tmp_path/'Data'; data.mkdir()
    currency = world_currency(tmp_path)
    assert currency == {'name':'Emerald','icon':None,'exchange_rate':1,'native_item':'minecraft:emerald'}
    people = {'guide': {'name':'Guide','workstation_id':'station'}}
    things = {'station':{'name':'Station','assigned_worker_id':'guide','initial_location_id':'lobby'},
              'redstone':{'name':'Redstone Dust','seller_id':'guide','emerald-price':3,'minecraft_id':'minecraft:redstone'}}
    places = {'lobby': {'name':'Lobby'}}
    row, = merchandise_catalog(people, things, places, currency)
    assert (row['workstation'],row['location'],row['price']) == ('Station','Lobby',3)
    config = {'currency':{'name':'Credit','icon':'Currency.png','exchange_rate':2}}
    (data/'world.json').write_text(json.dumps(config))
    # Real transparent one-pixel PNG, not a generated production currency asset.
    import base64
    (data/'Currency.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='))
    currency = world_currency(tmp_path)
    assert currency['name']=='Credit' and currency['native_item'] is None
    assert merchandise_catalog(people,things,places,currency)[0]['price'] is None
    things['redstone']['price']=6
    assert merchandise_catalog(people,things,places,currency)[0]['price']==6
    config['currency']['icon']='../Currency.png'
    (data/'world.json').write_text(json.dumps(config))
    with pytest.raises(ValueError, match='Unsafe'):
        world_currency(tmp_path)


def test_story_context_macros_real_javascript(tmp_path):
    import shutil, subprocess
    from lifecycle.story_sessions import CONTEXT_JS
    node = shutil.which('node')
    if not node:
        pytest.skip('Existing Node unavailable; packaged dialogue is covered by Cinter test story')
    # This checks the actual macro JavaScript, not RiveScript trigger dispatch.
    script = '''const assert = require('node:assert/strict');
    const macros = {}; const bot = {setSubroutine(name, fn) { macros[name] = fn; }};
    ''' + CONTEXT_JS + '''
    cinterContext = {character:'guide',entities:[{id:'guide',name:'Guide',category:'person',location:'Lobby'},{id:'seller',name:'Seller',category:'person',location:'Gallery',biography:'Chemist'}],merchandise:[{id:'redstone',name:'Redstone Dust',minecraft_id:'minecraft:redstone',seller_id:'seller',workstation:'Seller workstation',location:'Gallery',price:3,currency:'Emerald'}]};
    assert.match(macros.cinter_find_merchandise(bot,['redstone','dust']), /Seller workstation in Gallery/);
    assert.match(macros.cinter_find_merchandise(bot,['redstone']), /3 Emeralds/);
    assert.match(macros.cinter_my_merchandise(), /no listed merchandise/);
    assert.match(macros.cinter_who(bot,['seller']), /Chemist/);
    assert.match(macros.cinter_where(bot,['seller']), /Gallery/);
    cinterContext.entities[1].location='Lobby';
    assert.match(macros.cinter_where(bot,['seller']), /Lobby/);
    assert.match(macros.cinter_find_merchandise(bot,['unobtainium']), /do not know/);
    '''
    result=subprocess.run([node,'-e',script],cwd=tmp_path,capture_output=True,text=True,timeout=20)
    assert result.returncode==0, result.stderr
