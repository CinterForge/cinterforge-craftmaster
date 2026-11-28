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
    assert 'showcoordinates' not in rows and result['native_catalog']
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
        conn.request('GET','/');response=conn.getresponse();html=response.read()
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
