"""Native properties and command dispatch through actual HTTP management routes."""
import http.client
import json
from unittest.mock import Mock
import pytest
from data.preview import TestPreview as Preview
from data import CinterForgeJava
from lifecycle import driver


def describe_sdk_event(project, payload):
    """Inspect the actual SDK's route table using the existing Node test runner."""
    import shutil, subprocess
    from lifecycle.story_sessions import sdk_bootstrap
    node=shutil.which('node')
    if not node: pytest.skip('JavaScript test runner unavailable')
    return json.loads(subprocess.check_output([node,'-e',sdk_bootstrap(project)+
        '\nconsole.log(JSON.stringify(__CinterForgeDescribeEvent('+json.dumps(payload)+')));'],text=True))


def owner(tmp_path, monkeypatch):
    monkeypatch.setattr(driver,'ROOT',tmp_path/'Builds/Applications/CinterForgeCraftMaster')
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


def test_bedrock_start_requests_explicit_consent(tmp_path, monkeypatch):
    control, manager, world = owner(tmp_path, monkeypatch)
    manager.accepted.return_value = False
    manager.accept.side_effect = lambda confirmed: setattr(manager.accepted, 'return_value', confirmed is True)
    control.start_bedrock = Mock()
    control.inventory = Mock(return_value={'selected': control.selected})
    monkeypatch.setattr(driver, 'published_world_inventory', lambda: {})
    request = {'world': control.selected, 'edition': 'bedrock'}
    result = control.action('start', request)
    assert result['bedrock_eula']['eula'].startswith('https://')
    assert result['bedrock_eula']['privacy'].startswith('https://')
    assert 'bedrock_eula' in control.action('start', {**request, 'accept_bedrock_eula': False})
    control.start_bedrock.assert_not_called()
    manager.accept.assert_not_called()
    control.action('start', {**request, 'accept_bedrock_eula': True})
    manager.accept.assert_called_once_with(True)
    control.start_bedrock.assert_called_once()
    control.action('start', request)
    manager.accept.assert_called_once_with(True)
    assert control.start_bedrock.call_count == 2


def test_embedded_start_revision_dialog():
    """Exercise actual JavaScript choices without native browser confirm()."""
    import shutil, subprocess
    from pathlib import Path
    node = shutil.which('node')
    if not node: pytest.skip('JavaScript test runner unavailable')
    source = (Path(__file__).resolve().parents[1] / 'data/BedrockReport/client/minecraft/CinterForgeBedrockReport.js').read_text()
    dialog = source[source.index('  function requestPublicationChoice('):source.index('  function hostingStatus(')]
    change = source[source.index('    const change=(edition,stop)=>'):source.index('    setupWorkspace();',source.index('    const change=(edition,stop)=>'))]
    js = r"""
const assert=require('node:assert/strict');
let active, calls=[], decision='local', available=true, running=false, draft=false;
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.returnValue='';this.style={};}
  append(...items){this.children.push(...items);} setAttribute(){} focus(){} remove(){active=null;}
  get firstChild(){return this.children[0];}
  addEventListener(name,cb){this[name+'Handler']=cb;}
  close(value){this.returnValue=value;this.closeHandler();}
  showModal(){active=this; const buttons=this.children.at(-1).children; const button=buttons.find(b=>b.textContent===({'local':'Start local world','update':'Update and Start','cancel':'Cancel'}[decision])); assert(button); queueMicrotask(()=>button.onclick());}
}
const document={createElement:tag=>new Element(tag),body:{append(){}}};
const adminWorkspace=true,hasDraft=()=>draft,currentId=()=> 'world';
const requestHostingConfirmation=async()=>true;
const requestBedrockConsent=async()=>{throw Error('unexpected EULA');};
const inventory={get running(){return running;}};
const management=async(action,request)=>{calls.push({action,request});return calls.length===1?{publication:{status:available?'update':'unavailable',revision:'r1',message:'Different revision'}}:{};};
const operation=async(message,fn)=>fn();
const confirm=()=>{throw Error('native confirm called');};
""" + dialog + change + r"""
(async()=>{
 for(const choice of ['local','update','cancel']){decision=choice;calls=[];const result=await change('java',false);assert.equal(calls.length,choice==='cancel'?1:2);if(choice!=='cancel'){assert.equal(calls[1].request.publication_choice,choice);assert.equal(calls[1].request.revision,'r1');}else assert.equal(result,'Start cancelled.');assert.equal(active,null);}
 available=false;decision='local';calls=[];await change('java',false);assert.equal(calls[1].request.publication_choice,'local');
 available=true;running=true;decision='local';calls=[];await change('java',false);assert.equal(calls[1].request.publication_choice,'local');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
    subprocess.run([node, '-e', js], check=True, timeout=15)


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
    rows={p['name']:p for p in result['properties']}
    for key in ('broadcast-console-to-ops','broadcast-rcon-to-ops'):
        assert rows[key]['value']=='false' and rows[key]['editable']
    result=c.action('properties-update',{'edition':'java','world':c.selected,'revision':result['revision'],'changes':{'motd':'new world'}})
    assert not result['native_catalog']
    assert 'online-mode=true\n' in path.read_text() and 'server-port=25565\n' in path.read_text()
    assert 'motd=new world\n' in path.read_text()
    assert 'broadcast-console-to-ops=false\n' in path.read_text()
    assert 'broadcast-rcon-to-ops=false\n' in path.read_text()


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
    # Only a locally approved exact Python source may register Story REST routes.
    import hashlib
    extension_file = tmp_path/'Example.py'
    approval_file = tmp_path/'ApprovedExtensions.json'
    def write_extension(message):
        extension_file.write_text('def configure(extension):\n'
            '    @extension.get("/hello", summary="Approved greeting")\n'
            '    def hello(payload): return {"message": '+repr(message)+'}\n')
    def approve():
        approval_file.write_text(json.dumps({'schema':'cinterforge.rest-extensions.v1','extensions':[
            {'world':c.selected,'name':'example','path':str(extension_file),
             'sha256':hashlib.sha256(extension_file.read_bytes()).hexdigest()}]}))
    # The generic router must load from a verified release, not the author SDK.
    from lifecycle.runtime_api import server_sdk_root, server_sdk_members, load_server_sdk
    import shutil
    from pathlib import Path
    release = server_sdk_root()
    package = tmp_path/'ServerSDK'
    shutil.copytree(release, package)
    assert 'Common/Endpoints/Commands.py' in server_sdk_members(package)
    assert load_server_sdk(package).RestAPI(None,None).openapi()['paths']['/commands']['post']['responses'].get('202')
    endpoint = package/'Common/Endpoints/Commands.py'
    original = endpoint.read_bytes()
    endpoint.write_bytes(original+b'\n# unverified change\n')
    with pytest.raises(ValueError, match='manifest mismatch'):
        load_server_sdk(package)
    endpoint.write_bytes(original)
    write_extension('first');approve()
    monkeypatch.setenv('CINTERFORGE_REST_EXTENSIONS',str(approval_file))
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=c) as view:
        port=view.server.server_port;conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        def post(action,payload,origin=None):
            conn.request('POST','/api/craftmaster/manage/'+action,json.dumps(payload),{'Content-Type':'application/json','Origin':origin or f'http://127.0.0.1:{port}'})
            res=conn.getresponse();raw=res.read();return res.status,raw
        conn.request('GET','/');response=conn.getresponse();response.read()
        assert response.status==302 and response.getheader('Location')=='/admin/'
        conn.request('GET','/admin/');response=conn.getresponse();html=response.read()
        assert response.status==200 and b'id="current-world-thumb"' in html
        assert response.getheader('Cache-Control')=='no-store'
        assert all(f'data-workspace="{name}"'.encode() in html for name in ['worlds','java','bedrock','discord'])
        assert b'id="property-update"' in html and b'id="property-load"' in html
        # The uploaded UI constructs server-actions in its JavaScript, not static HTML.
        conn.request('GET','/client/minecraft/CinterForgeBedrockReport.js')
        response=conn.getresponse(); assert response.status==200 and b"serverActions.id='server-actions'" in response.read()
        assert post('properties-load',{'edition':'java'})[0]==200
        assert post('command',{'edition':'java','world':c.selected,'command':'/list'})[0]==200
        c.java.stdin.write.assert_called_once_with(b'list\n')
        assert post('command',{'edition':'bedrock','world':c.selected,'command':'say Hello'})[0]==200
        m.console_command.assert_called_once_with('say Hello')
        for command in ['stop','/minecraft:stop','list\nstop','\x00list']:
            assert post('command',{'edition':'java','world':c.selected,'command':command})[0]==409
        assert post('command',{'edition':'java','world':'different','command':'list'})[0]==409
        assert post('command',{'edition':'java','world':c.selected,'command':'list'},'http://elsewhere.example')[0]==403
        conn.request('GET','/api/v1/capabilities')
        response=conn.getresponse(); caps=json.loads(response.read())
        assert response.status==200 and caps['world']==c.selected and caps['editions']=={'java':'running','bedrock':'running'}
        def rest_post(payload,origin):
            conn.request('POST','/api/v1/commands',json.dumps(payload),{'Content-Type':'application/json','Origin':origin})
            response=conn.getresponse(); return response.status,json.loads(response.read())
        payload={'edition':'java','world':c.selected,'command':'list','language':'java'}
        assert rest_post(payload,'http://elsewhere.example')[0]==403
        assert rest_post(payload,f'http://127.0.0.1:{port}')[0]==202
        c.java.stdin.write.assert_called_with(b'list\n')
        assert rest_post({**payload,'edition':'bedrock'},f'http://127.0.0.1:{port}')[0]==202
        m.console_command.assert_called_with('list')
        assert rest_post({**payload,'world':'wrong'},f'http://127.0.0.1:{port}')[0]==409
        assert rest_post({**payload,'command':'list\nstop'},f'http://127.0.0.1:{port}')[0]==400
        extension=view.runtime_api.extension('lobby')
        @extension.get('/hello',summary='Example greeting')
        def hello(payload): return {'message':'Welcome to the Lobby!'}
        view.runtime_api.register(extension)
        conn.request('GET','/api/v1/extensions/lobby/hello')
        response=conn.getresponse();assert response.status==200 and json.loads(response.read())=={'message':'Welcome to the Lobby!'}
        conn.request('GET','/api/v1/openapi.json')
        response=conn.getresponse();assert response.status==200 and '/extensions/lobby/hello' in json.loads(response.read())['paths']
        def api_request(method,path,payload=None,origin=None):
            headers = {'Content-Type':'application/json','Origin':origin or f'http://127.0.0.1:{port}'}
            conn.request(method,'/api/v1'+path,None if payload is None else json.dumps(payload),headers)
            response=conn.getresponse();return response.status,json.loads(response.read())
        route='/extensions/example/hello'; reload='/extensions/reload'
        assert caps['approved_extension_reload'] is True
        assert api_request('GET',route)==(200,{'message':'first'})
        assert route in api_request('GET','/openapi.json')[1]['paths']
        write_extension('unapproved')
        assert api_request('POST',reload,{})[0]==400
        assert api_request('GET',route)==(200,{'message':'first'})
        approve()
        assert api_request('POST',reload,{},'http://elsewhere.example')[0]==403
        assert api_request('POST',reload,{'path':str(extension_file)})[0]==400
        assert api_request('POST',reload,{})==(200,{'loaded':1})
        assert api_request('GET',route)==(200,{'message':'unapproved'})
        extension_file.write_text('def configure(extension): raise RuntimeError("broken")')
        approve()
        assert api_request('POST',reload,{})[0]==409
        assert api_request('GET',route)==(200,{'message':'unapproved'})
        original=c.selected;c.selected='b'*24
        assert api_request('GET',route)[0]==404
        assert route not in api_request('GET','/openapi.json')[1]['paths']
        c.selected=original
        approval_file.write_text(json.dumps({'schema':'cinterforge.rest-extensions.v1','extensions':[]}))
        assert api_request('POST',reload,{})==(200,{'loaded':0})
        assert api_request('GET',route)[0]==404
        conn.request('GET','/api/v1/capabilities',headers={'Host':'example.org'})
        response=conn.getresponse();assert response.status==403;response.read()
        conn.close()


@pytest.mark.parametrize('scenario', ['unbound', 'bound', 'missing-story-runtime',
                                      'stale-project', 'missing-java', 'no-eula'])
def test_installed_java_start_http(tmp_path, monkeypatch, scenario):
    """Exercise the existing HTTP start route without developer receipts.

    Native process creation is mocked: this proves path resolution, request
    dispatch and diagnostics, not execution of a Mojang server or Story.
    """
    from lifecycle import minecraft_data
    state = tmp_path/'InstalledState'
    servers = tmp_path/'InstalledServers'
    monkeypatch.setattr(driver, 'BUILDS', state)
    monkeypatch.setattr(driver, 'INSTALLED_SERVERS', servers)
    monkeypatch.setattr(driver, 'LOGS', state/'Logs')
    monkeypatch.setattr(driver.java_runtime, 'native_target', lambda: ('linux', 'x64'))
    # Any developer Setup path, archive extraction, or hash gate is a failure.
    for name in ('read_setup_receipt', 'verified_runtime_env', 'cached_host_runtime'):
        monkeypatch.setattr(driver, name, Mock(side_effect=AssertionError(name)))
    c, manager, world = owner(tmp_path, monkeypatch)
    # Simulate the installed package's publication catalog, not a checkout.
    package = tmp_path/'InstalledCraftMaster'
    data = package/'data'; data.mkdir(parents=True)
    (data/'PublishedWorlds.json').write_text('{"worlds":[]}')
    monkeypatch.setattr(driver, 'REPO', package)
    c.data = data
    c.binary = package/'bin/CinterForgeCraftMaster'
    java_root = servers/'Java'
    assert c.java_root == java_root
    # A disposable consent fixture, never an actual user's EULA acceptance.
    if scenario != 'no-eula':
        minecraft_data.json_write(java_root/'eula-acceptance.json', {
            'schema': minecraft_data.JAVA_ACCEPTANCE_SCHEMA, 'accepted': True,
            'eula': minecraft_data.JAVA_EULA_URL, 'privacy': minecraft_data.JAVA_PRIVACY_URL,
            'application': 'CinterForgeCraftMaster'})
    runtime = CinterForgeJava._root(java_root, 'linux', 'x64')
    java = runtime/'Runtime/jdk/bin/java'
    java.parent.mkdir(parents=True); java.write_bytes(b'disposable executable fixture'); java.chmod(0o755)
    jar = java_root/f'minecraft_server_{minecraft_data.JAVA_VERSION}.jar'
    if scenario != 'missing-java': jar.write_bytes(b'disposable jar fixture')
    minecraft_data.json_write(runtime/'Runtime.json', {'java':'jdk/bin/java'})
    if scenario not in ('unbound','missing-java','no-eula'):
        (world/'CinterForge').mkdir()
        (world/'CinterForge/WorldDesign.json').write_text('{"story_id":"STORY-Lets-All-Go-to-the-Lobby"}')
    env = state/'Applications/Runtime/linux/x64/RuntimeEnv'
    launcher = env/'python/bin/cinter-python'
    if scenario in ('bound','stale-project'):
        launcher.parent.mkdir(parents=True); launcher.write_bytes(b'disposable interpreter fixture'); launcher.chmod(0o755)
        engine = env/'python/iftoolchain/CinterForgeServer/cf/ifserver/engine'
        engine.mkdir(parents=True)
        for name in ('story_session.py','conversation.py'): (engine/name).touch()
        (env/'python/iftoolchain/Tools').mkdir()
        (env/'manifest.json').write_text('{}')
        minecraft_data.json_write(env/'terminal-install.json', {
            'schema':'cinterforge.terminal.server-environment.v1',
            'artifact':{'platform':'linux','arch':'x64'}})
    if scenario == 'stale-project':
        manager._world_settings.return_value = {'management_story_projects': {
            c.selected: str(tmp_path/'moved/STORY-Lets-All-Go-to-the-Lobby')}}
    process = Mock(); process.poll.return_value = None
    launch = Mock(return_value=process)
    monkeypatch.setattr(driver.subprocess, 'Popen', launch)
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=c) as view:
        port = view.server.server_port
        conn = http.client.HTTPConnection('127.0.0.1',port,timeout=5)
        conn.request('POST','/api/craftmaster/manage/start',json.dumps({'edition':'java','world':c.selected}),
                     {'Content-Type':'application/json','Origin':f'http://127.0.0.1:{port}'})
        response = conn.getresponse(); result = json.loads(response.read()); conn.close()
        log = c.server_logs('java')['text']
        assert 'Start Java requested:' in log
        assert 'Setup was not run' not in log
        if scenario in ('missing-java','no-eula'):
            assert response.status == 409 and result['error'].startswith('Start Java failed: ') and 'java install' in result['error']
            assert 'START FAILED:' in log
            launch.assert_not_called()
        else:
            assert response.status == 200, result
            assert result['java_status'] == 'starting'
            command = launch.call_args.args[0]
            assert command[command.index('--java')+1] == str(java)
            assert command[command.index('--server-jar')+1] == str(jar)
            assert '--check' not in command
            if scenario in ('bound','stale-project'):
                assert command[command.index('--story-python')+1] == str(launcher)
            else:
                assert '--story-python' not in command
            if scenario == 'missing-story-runtime':
                assert 'Live Story runtime unavailable; Java remains launchable' in log
            if scenario == 'stale-project':
                assert '--projects-root' not in command
                assert 'Story project override unavailable; Java remains launchable' in log
            launch.assert_called_once()
    assert not (driver.ROOT/'Setup').exists()


def test_installed_java_controller_process(tmp_path, monkeypatch):
    """Run the packaged Python controller and real pipes, with a native-console fixture.

    No Mojang JAR is executed here. The fixture checks installed imports, HTTP
    dispatch, native process creation, readiness, console routing and shutdown.
    """
    import os
    import shutil
    import time
    if os.name == 'nt':
        pytest.skip('POSIX executable console fixture')
    from lifecycle import minecraft_data
    sources = minecraft_data.authored_runtime_sources(driver.REPO/'data', driver.DATA, driver.BUILDS)
    package = tmp_path/'InstalledCraftMaster'
    data = package/'data'
    for name, source in sources.items():
        if (name.endswith('.py') or name == 'PublishedWorlds.json' or
                name.startswith(('ServerSDK/', 'java_object_datapack/', 'java_object_resources/',
                                 'Projects/STORY-Lets-All-Go-to-the-Lobby/Data/'))):
            target = data/name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    state = tmp_path/'InstalledState'
    servers = tmp_path/'InstalledServers'
    monkeypatch.setattr(driver, 'BUILDS', state)
    monkeypatch.setattr(driver, 'INSTALLED_SERVERS', servers)
    monkeypatch.setattr(driver, 'LOGS', state/'Logs')
    monkeypatch.setattr(driver, 'REPO', package)
    monkeypatch.setattr(driver, 'published_world_inventory', lambda: {})
    monkeypatch.setattr(driver.java_runtime, 'native_target', lambda: ('linux', 'x64'))
    monkeypatch.setattr(driver, 'read_setup_receipt', Mock(side_effect=AssertionError('developer Setup')))
    monkeypatch.setenv('CINTER_BUILDS_ROOT', str(state))
    monkeypatch.delenv('PYTHONPATH', raising=False)
    monkeypatch.delenv('CINTER_WORLD_PROJECT', raising=False)
    monkeypatch.chdir(tmp_path)
    c, manager, world = owner(tmp_path, monkeypatch)
    c.data = data
    c.binary = package/'bin/CinterForgeCraftMaster'
    manager._log_path.return_value = tmp_path/'bedrock.log'
    java_root = servers/'Java'
    minecraft_data.json_write(java_root/'eula-acceptance.json', {
        'schema': minecraft_data.JAVA_ACCEPTANCE_SCHEMA, 'accepted': True,
        'eula': minecraft_data.JAVA_EULA_URL, 'privacy': minecraft_data.JAVA_PRIVACY_URL,
        'application': 'CinterForgeCraftMaster'})
    runtime = CinterForgeJava._root(java_root, 'linux', 'x64')
    java = runtime/'Runtime/jdk/bin/java'
    java.parent.mkdir(parents=True)
    java.write_text('#!/usr/bin/env python3\nimport sys\n'
                    'print("[FIXTURE] Done (0.1s)! For help, type help", flush=True)\n'
                    'for line in sys.stdin:\n'
                    '    if line.strip() == "stop": break\n'
                    '    print("[FIXTURE] command: " + line.strip(), flush=True)\n')
    java.chmod(0o755)
    (java_root/f'minecraft_server_{minecraft_data.JAVA_VERSION}.jar').write_bytes(b'console fixture, not a Mojang JAR')
    minecraft_data.json_write(runtime/'Runtime.json', {'java':'jdk/bin/java'})
    (world/'CinterForge').mkdir()
    (world/'CinterForge/WorldDesign.json').write_text('{"story_id":"STORY-Lets-All-Go-to-the-Lobby"}')
    # Real Python child and real packaged code, but no installed Story interpreter.
    # The bound world must remain launchable in that case.
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=c) as view:
        port = view.server.server_port
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        def post(action, payload):
            conn.request('POST', '/api/craftmaster/manage/'+action, json.dumps(payload),
                         {'Content-Type':'application/json','Origin':f'http://127.0.0.1:{port}'})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        try:
            status, result = post('start', {'edition':'java','world':c.selected})
            assert status == 200, result
            deadline = time.monotonic()+20
            while c.java_status() == 'starting' and time.monotonic() < deadline:
                time.sleep(.05)
            assert c.java_status() == 'running', c.server_logs('java')['text']
            assert '[FIXTURE] Done' in c.server_logs('java')['text']
            assert 'Setup was not run' not in c.server_logs('java')['text']
            assert post('command', {'edition':'java','world':c.selected,'command':'list'})[0] == 200
            deadline = time.monotonic()+5
            while '[FIXTURE] command: list' not in c.server_logs('java')['text'] and time.monotonic()<deadline:
                time.sleep(.05)
            assert '[FIXTURE] command: list' in c.server_logs('java')['text']
            assert post('stop', {'edition':'java','world':c.selected})[0] == 200
            assert c.java_status() == 'stopped'
        finally:
            if c.java is not None and c.java.poll() is None:
                c.stop_java()
            conn.close()
    assert not (driver.ROOT/'Setup').exists()


@pytest.mark.parametrize("missing_server_actions", [False, True])
def test_admin_console_start_routes_selected_edition(tmp_path, missing_server_actions):
    """Execute the existing Admin JavaScript in a browser, not a text search."""
    import re
    import shutil
    chromium = shutil.which('chromium') or shutil.which('chromium-browser')
    if not chromium:
        pytest.skip('Chromium unavailable')
    playwright = pytest.importorskip('playwright.sync_api')
    report = Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=Mock())
    html = report.hosted_report().decode('utf-8')
    css = report.hosted_report_asset('css/card-frames.css').decode('utf-8')
    html = re.sub(r'<link rel="stylesheet"[^>]*>', lambda _: '<style>'+css+'</style>', html)
    html = re.sub(r'<script src="[^"]*" defer></script>', '', html)
    js = report.hosted_report_asset('client/minecraft/CinterForgeBedrockReport.js').decode('utf-8')
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={'width':1280,'height':800})
            page.set_content(html, wait_until='domcontentloaded')
            if missing_server_actions:
                page.locator('#server-actions').evaluate('(row) => row.remove()')
            errors=[]
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.evaluate("""() => {
              const world={id:'a'.repeat(24),name:'Lobby',command_name:'Lobby',edition:'java',current:true};
              const second={...world,id:'b'.repeat(24),name:'University',command_name:'University',current:false};
              const inventory={authorized:true,owner_access:true,selected:world.id,current_world:world.name,
                java_status:'stopped',bedrock_status:'stopped',java_worlds:[world,second],worlds:[],running:false};
              window.selectRequests=[];window.startRequests=[]; window.stopRequests=[]; window.fixtureInventory=inventory;
              window.fetch=async (url, opts={})=>{
                let result={};
                if(url==='/api/bedrock/report')result=inventory;
                else if(url.endsWith('/properties-load'))result={world:inventory.selected,edition:JSON.parse(opts.body).edition,properties:[]};
                else if(url.endsWith('/select')){const payload=JSON.parse(opts.body);window.selectRequests.push(payload);inventory.selected=payload.id;for(const w of inventory.java_worlds)w.current=w.id===payload.id;inventory.current_world=inventory.java_worlds.find(w=>w.current).name;}
                else if(url.endsWith('/start')){
                  const payload=JSON.parse(opts.body);window.startRequests.push(payload);
                  result={error:'Start '+payload.edition+' fixture'};
                  return {ok:false,status:409,json:async()=>result};
                }
                else if(url.endsWith('/stop')){window.stopRequests.push(JSON.parse(opts.body));}
                else if(url.includes('/logs?'))result={available:false};
                return {ok:true,status:200,json:async()=>result};
              };
            }""")
            page.add_script_tag(content=js)
            page.wait_for_function("document.getElementById('java-server').disabled === false && document.getElementById('bedrock-server').disabled === false")
            page.locator('[data-workspace="java"]').click()
            assert page.locator('[data-properties="java"]').get_attribute('aria-selected') == 'true'
            assert page.locator('#server-actions > button').all_inner_texts() == ['Start Java', 'Start Bedrock']
            page.locator('#java-server').click()
            page.wait_for_function('window.startRequests.length === 1')
            assert page.evaluate('window.startRequests[0].edition') == 'java'
            page.wait_for_function("document.getElementById('java-server').disabled === false && document.getElementById('bedrock-server').disabled === false")
            page.locator('[data-workspace="bedrock"]').click()
            assert page.locator('#server-actions > button').all_inner_texts() == ['Start Java', 'Start Bedrock']
            page.locator('#bedrock-server').click()
            page.wait_for_function('window.startRequests.length === 2')
            assert page.evaluate('window.startRequests[1].edition') == 'bedrock'
            page.wait_for_function("!document.getElementById('java-server').disabled")
            page.evaluate("window.fixtureInventory.java_status='running'; window.fixtureInventory.bedrock_status='running'")
            page.wait_for_function("document.getElementById('java-server').textContent === 'Stop Java'", timeout=10000)
            assert page.locator('#bedrock-server').inner_text() == 'Stop Bedrock'
            page.locator('#java-server').click()
            page.wait_for_function('window.stopRequests.length === 1')
            assert page.evaluate('window.stopRequests[0].edition') == 'java'
            page.wait_for_function("!document.getElementById('bedrock-server').disabled")
            page.locator('#bedrock-server').click()
            page.wait_for_function('window.stopRequests.length === 2')
            assert page.evaluate('window.stopRequests[1].edition') == 'bedrock'
            page.wait_for_function("!document.getElementById('bedrock-server').disabled")
            page.evaluate("window.fixtureInventory.java_status='stopped'; window.fixtureInventory.bedrock_status='stopped'")
            page.wait_for_function("document.getElementById('java-server').textContent === 'Start Java'",timeout=10000)
            page.set_viewport_size({'width':390,'height':844})
            page.locator('[data-workspace="worlds"]').click()
            assert page.locator('#mobile-manage-tab').count()==0
            cards=page.locator('#worlds > article.cf-card.cf-card--world.world-slot-card')
            assert cards.count()==2
            for width in (1280, 390, 320):
                page.set_viewport_size({'width':width,'height':844})
                card=cards.first
                assert 'WorldCard.png' in card.evaluate('(node)=>getComputedStyle(node).backgroundImage')
                box=card.bounding_box();assert abs(box['width']/box['height']-219/340)<.02
                for slot in ['map','top','java','bedrock','brand','details']:
                    assert card.locator('.slot-'+slot).is_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.set_viewport_size({'width':390,'height':844})
            page.locator('.world-selection',has_text='University').click()
            page.wait_for_function("window.selectRequests.length===1 && document.getElementById('current-world').textContent==='University' && !document.getElementById('java-server').disabled")
            assert page.locator('.world-selection[aria-pressed="true"] strong').inner_text()=='University'
            for id in ['java-server','bedrock-server','world-update','save-world','world-download']:
                control=page.locator('#'+id);assert control.is_visible();assert control.bounding_box()['height']>=44
            page.locator('#java-server').click()
            page.wait_for_function('window.startRequests.length === 3')
            assert page.evaluate('window.startRequests[2].world') == 'b'*24
            page.wait_for_function("!document.getElementById('bedrock-server').disabled")
            page.locator('#bedrock-server').click()
            page.wait_for_function('window.startRequests.length === 4')
            assert page.evaluate('window.startRequests[3].world') == 'b'*24
            page.wait_for_function("!document.getElementById('bedrock-server').disabled")
            page.evaluate("window.fixtureInventory.java_status='running';window.fixtureInventory.bedrock_status='running';window.fixtureInventory.running=true")
            page.wait_for_function("document.getElementById('java-server').textContent==='Stop Java'",timeout=10000)
            assert page.locator('.world-selection',has_text='Lobby').is_disabled()
            page.locator('#java-server').click();page.wait_for_function('window.stopRequests.length===3')
            assert page.evaluate('window.stopRequests[2].world')=='b'*24
            page.wait_for_function("!document.getElementById('bedrock-server').disabled")
            page.locator('#bedrock-server').click();page.wait_for_function('window.stopRequests.length===4')
            assert page.evaluate('window.stopRequests[3].world')=='b'*24
            assert errors == []
        finally:
            browser.close()


def test_admin_property_panel_browser_scroll(tmp_path):
    """Render the real Admin CSS offline; HTTP dispatch is covered separately."""
    import re
    import shutil
    chromium = shutil.which('chromium') or shutil.which('chromium-browser')
    if not chromium:
        pytest.skip('Chromium unavailable for browser layout regression')
    playwright = pytest.importorskip('playwright.sync_api')
    report = Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=Mock())
    html = report.hosted_report().decode('utf-8')
    css = report.hosted_report_asset('css/card-frames.css').decode('utf-8')
    # No network or JS API calls: use the same markup, styles and row classes
    # with disposable properties. This tests clipping, not API connectivity.
    html = re.sub(r'<link rel="stylesheet"[^>]*>', lambda _: '<style>'+css+'</style>', html)
    html = re.sub(r'<script src="[^"]*" defer></script>', '', html)
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={'width':1100,'height':420})
            page.set_content(html, wait_until='domcontentloaded')
            page.locator('#server-actions').evaluate("row => {for(const label of ['Start Java','Start Bedrock']){const b=document.createElement('button');b.textContent=label;row.append(b);}}")
            page.locator('#property-list').evaluate("""list => {
                for(let n=0;n<40;n++) {
                    const row=document.createElement('div');row.className='property-row';
                    const label=document.createElement('label');label.textContent='Fixture '+n;
                    const field=document.createElement('input');field.value='value';row.append(label,field);list.append(row);
                }
            }""")
            last = page.locator('#property-list .property-row').last
            panel = page.locator('.property-panel')
            assert panel.evaluate('(p) => p.scrollHeight > p.clientHeight && getComputedStyle(p).overflowY === "auto"')
            panel.evaluate('(p) => p.scrollTop = p.scrollHeight')
            assert last.evaluate('(r) => {const p=r.closest(".property-panel").getBoundingClientRect(); const b=r.getBoundingClientRect(); return b.bottom <= p.bottom && b.top >= p.top;}')
            assert page.locator('#server-actions').evaluate('(b) => !!b.closest(".admin-panel")')
            panel.evaluate('(p) => p.scrollTop = 0')
            for width in (320,390,768):
                page.set_viewport_size({'width':width,'height':600})
                assert page.locator('#server-actions').is_visible()
                assert page.locator('#server-actions > button').first.bounding_box()['height']>=44
                assert page.locator('#workspace-tabs').is_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                last.scroll_into_view_if_needed()
                assert panel.evaluate('(p) => getComputedStyle(p).overflowY === "visible"')
                assert last.evaluate('(r) => {const b=r.getBoundingClientRect();return b.top >= 0 && b.bottom <= innerHeight;}')
        finally:
            browser.close()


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
    # SavedData from 26.1+ takes precedence over old embedded rules.
    from data.CinterForgeBedrockProperties import read_java_bedrock_rules
    legacy_rules=b'\x0a'+name(b'GameRules')+b'\x08'+name(b'doMobSpawning')+name(b'false')+b'\x00'
    path.write_bytes(gzip.compress(data[:-2]+legacy_rules+b'\x04'+name(b'DayTime')+struct.pack('>q',6000)+b'\x00\x00'))
    assert read_java_bedrock_rules(path)==({'domobspawning':'false'},6000)
    saved=tmp_path/'data/minecraft/game_rules.dat';saved.parent.mkdir(parents=True)
    rules=b''.join(b'\x01'+name(k)+bytes([v]) for k,v in [(b'minecraft:advance_time',0),(b'minecraft:spawn_mobs',0),(b'minecraft:spawn_phantoms',0),(b'minecraft:keep_inventory',1),(b'minecraft:spawn_patrols',0)])
    saved.write_bytes(gzip.compress(b'\x0a\x00\x00\x0a'+name(b'data')+rules+b'\x00\x00'))
    expected={'dodaylightcycle':'false','domobspawning':'false','doinsomnia':'false','keepinventory':'true'}
    assert read_java_bedrock_rules(path)==(expected,6000)
    commands=driver.bedrock_startup_commands(tmp_path)
    assert commands==('setworldspawn -123 65 456',*(f'gamerule {k} {v}' for k,v in expected.items()),'time set 6000','gamerule spawnradius 0')
    assert not any('patrol' in c for c in commands)
    saved.write_bytes(b'invalid gamerule metadata')
    assert driver.bedrock_startup_commands(tmp_path)==('setworldspawn -123 65 456','gamerule spawnradius 0')
    # Native score display is edition-specific; the accepted Java HUD is untouched.
    from lifecycle.npc_ui import BedrockNpcAdapter
    adapter=BedrockNpcAdapter(Mock(),tmp_path)
    assert [c.args[0] for c in adapter.manager.console_command.call_args_list]==[
        'scoreboard objectives remove cf_story','scoreboard objectives add cf_story dummy "Story Score"',
        'scoreboard objectives setdisplay sidebar cf_story descending']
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
    # Legacy alias keys for the same unresolved gamertag are not separate accounts.
    records=p.persisted();records['bedrock:legacy-example']={**records[pending['key']],'name':'EXAMPLE PLAYER'}
    ap.write_json(p.registry,records)
    assert [r['key'] for r in p.snapshot()['players']]==[pending['key']]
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
    with log.open('a') as f: f.write('\x1b[32m[2026-11-28 13:00:02 INFO]: Player connected: Example Player, xuid: 12345\x1b[0m\n')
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
    # Offline records stay removed across scans, but a real new connection restores them.
    with pytest.raises(RuntimeError,match='Disconnect'): p.remove_from_inventory('bedrock:12345')
    with log.open('a') as f: f.write('[13:00:03 INFO]: Player disconnected: Example Player, xuid: 12345\n')
    p.tick()
    before=p._policy(row,'bedrock')
    c.action('players-remove',{'key':'bedrock:12345','world':c.selected})
    assert not any(r['key']=='bedrock:12345' for r in p.snapshot()['players'])
    assert p._policy(row,'bedrock')==before
    with log.open('a') as f: f.write('[13:00:04 INFO]: Player connected: Example Player, xuid: 12345\n')
    p.tick()
    assert next(r for r in p.snapshot()['players'] if r['key']=='bedrock:12345')['online']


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
        assert post('hosting-profiles',{})[0]==403
        assert post('hosting-delete',{'target':'interserver','confirm':True})[0]==403
        delete.assert_called_once_with('interserver')
        assert post('hosting-unpublish',{'target':'interserver','folder':'Remote only','confirm':True})[0]==403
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


@pytest.mark.parametrize('connection', ['loopback','same_host_lan'])
def test_passive_java_profile_observation(tmp_path,monkeypatch,connection):
    import ipaddress, socket
    peer='127.0.0.1'
    if connection=='same_host_lan':
        # Discover a real OS-assigned non-loopback address using the same
        # multicast routing query as the Java LAN announcement; no packet sent.
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
                probe.connect(('224.0.2.60',4445))
                peer=probe.getsockname()[0]
        except OSError:
            pytest.skip('No IPv4 LAN interface available')
        if ipaddress.ip_address(peer).is_loopback:
            pytest.skip('No non-loopback IPv4 interface available')
    c,_,_=owner(tmp_path,monkeypatch)
    assert c.action('java-connection-observation',{})=={'session':None,'sequence':0,'player':None}
    c.java=Mock();c.java.poll.return_value=None;c.java_ready=True
    c.java_key=c.selected;c.java_log=tmp_path/'java.log'
    c.java_profile_online=True;c.java_profile_session='a'*32
    player='01234567-89ab-4cde-8fab-0123456789ab'
    other='01234567-89ab-4cde-8fab-0123456789ac'
    start='[20:00:00] [Server thread/INFO]: Done (1.0s)! For help, type "help"\n'
    def login(name,key,peer):
        return (f'[20:00:01] [User Authenticator #1/INFO]: UUID of player {name} is {key}\n'
            f'[20:00:02] [Server thread/INFO]: {name}[/{peer}:12345] logged in with entity id 12 at (0.0, 64.0, 0.0)\n'
            f'[20:00:03] [Server thread/INFO]: System chat: {name} joined the game\n')
    c.java_log.write_text(start+login('Guest',other,'192.0.2.1')+
        '[20:00:04] [Server thread/INFO]: System chat: <Guest> Fake joined the game\n')
    def observe(): return c.action('java-connection-observation',{})
    assert observe()=={'session':'a'*32,'sequence':0,'player':None}
    from lifecycle.admin_players import _local_java_peer
    guest=next((candidate for candidate in ('192.168.255.254','10.255.255.254','172.31.255.254')
                if not _local_java_peer(candidate)),None)
    assert guest is not None
    with c.java_log.open('a') as f:f.write(login('LanGuest',other,guest))
    assert observe()=={'session':'a'*32,'sequence':0,'player':None}
    with c.java_log.open('a') as f:f.write(login('LocalPlayer',player,peer))
    expected={'session':'a'*32,'sequence':1,'player':{'name':'LocalPlayer','uuid':player}}
    assert observe()==expected
    assert observe()==expected
    with c.java_log.open('a') as f:f.write(login('AnotherLocal',other,'[::1]'))
    assert observe()=={'session':'a'*32,'sequence':2,'player':None}
    c.java_profile_online=False
    assert observe()=={'session':None,'sequence':0,'player':None}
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
                'voice_channel': 'Candlewood Voice', 'invite_url': 'https://discord.gg/example',
                'server_id':'123456789012345678','text_channel_id':'123456789012345679','voice_channel_id':'123456789012345680'}
    empty = dict.fromkeys(settings, '')
    defaults = {'server': 'CinterForge Internal', 'text_channel': 'minecraft-comms',
                'voice_channel': 'minecraft-voice', 'invite_url': '', 'server_id':'',
                'text_channel_id':'','voice_channel_id':''}
    proxy = {'Host': 'example.org', 'X-Forwarded-Proto': 'https', 'Origin': 'https://example.org'}
    with view:
        def request(method, path, body=None, headers=None, local=False):
            conn = http.client.HTTPConnection('127.0.0.1', view.server.server_port, timeout=5)
            base={'Origin':f'http://127.0.0.1:{view.server.server_port}'} if local else proxy
            conn.request(method, path, body=body, headers={**base, **(headers or {})})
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
        assert request('POST', save_route, body, session)[0] == 403
        assert not (world / 'CinterForge/Discord.json').exists()
        # A hosted admin session is not a Publisher entitlement. Configure
        # locally with the Publisher grant and preserve public read access.
        monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST')
        view.publisher_authorizer=lambda handler: False
        local_headers={'Content-Type':'application/json'}
        assert request('POST',save_route,body,local_headers,local=True)[0]==403
        view.publisher_authorizer=lambda handler: True
        assert request('POST',save_route,body,local_headers,local=True)[0]==200
        invalid = json.dumps({'world': first_id, 'settings': {**settings, 'server': 123}})
        assert request('POST',save_route,invalid,local_headers,local=True)[0]==409
        assert json.loads((world / 'CinterForge/Discord.json').read_text()) == settings
        invalid = json.dumps({'world': first_id, 'settings': {**settings, 'server_id': '123'}})
        assert request('POST',save_route,invalid,local_headers,local=True)[0]==409
        monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Candlewood', **settings}
        assert json.loads(request('GET', route + '?id=' + other_id, headers=session)[1]) == {'current_world': 'Other', **defaults}
        control.selected = other_id
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Other', **defaults}
        assert request('GET', route + '?id=' + first_id)[0] == 403
        control.selected = first_id
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Candlewood', **settings}
        control.rows[first_id]['name'] = 'Renamed Candlewood'
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Renamed Candlewood', **settings}
        assert json.loads((world / 'CinterForge/Discord.json').read_text()) == settings
        control.rows[first_id]['name'] = 'Candlewood'
        monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST')
        assert request('POST', save_route, json.dumps({'world': first_id, 'settings': {}}), local_headers,local=True)[0] == 200
        monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
        assert json.loads(request('GET', route)[1]) == {'current_world': 'Candlewood', **empty}
        manager.console_command.assert_not_called()


def test_discord_tab_uses_current_world_record(tmp_path):
    import re, shutil
    playwright = pytest.importorskip('playwright.sync_api')
    chromium = shutil.which('chromium') or shutil.which('chromium-browser')
    if not chromium: pytest.skip('Chromium unavailable')
    report=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=Mock())
    html=re.sub(r'<script src="[^"]*" defer></script>','',report.hosted_report().decode())
    js=report.hosted_report_asset('client/minecraft/CinterForgeBedrockReport.js').decode()
    with playwright.sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=chromium,headless=True)
        try:
            page=browser.new_page(viewport={'width':1280,'height':800})
            page.set_content(html)
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.evaluate("""()=>{
              const world={id:'a'.repeat(24),name:'Candlewood',command_name:'Candlewood',edition:'java',current:true};
              const inventory={authorized:true,owner_access:true,publisher_access:false,selected:world.id,current_world:world.name,
                java_status:'stopped',bedrock_status:'stopped',java_worlds:[world],worlds:[],running:false};
              let settings={server:'CinterForge Internal',text_channel:'minecraft-comms',voice_channel:'minecraft-voice',invite_url:'',
                server_id:'123456789012345678',text_channel_id:'123456789012345679',voice_channel_id:'123456789012345680'};
              window.discordSaves=[];window.testInventory=inventory;
              window.fetch=async(url,opts={})=>{
                let result={};
                if(url==='/api/bedrock/report')result=inventory;
                else if(url.endsWith('/online-world-list'))result={worlds:[],available:[],catalog_available:true};
                else if(url.endsWith('/hosting-profiles'))result={profiles:[]};
                else if(url.startsWith('/api/craftmaster/world/discord?'))result={current_world:world.name,...settings};
                else if(url.endsWith('/discord-update')){const body=JSON.parse(opts.body);window.discordSaves.push(body);settings=body.settings;}
                else if(url.endsWith('/properties-load'))result={world:inventory.selected,edition:JSON.parse(opts.body).edition,properties:[]};
                return {ok:true,status:200,json:async()=>result};
              };
            }""")
            page.add_script_tag(content=js)
            page.wait_for_function("document.getElementById('current-world').textContent==='Candlewood'")
            assert page.locator('[data-workspace="hosting"]').is_hidden()
            assert page.locator('#world-discord').count()==0
            page.locator('[data-workspace="discord"]').click()
            assert page.locator('#discord-workspace').is_visible()
            assert page.locator('.property-panel').is_hidden()
            page.wait_for_function("document.getElementById('discord-voice-channel').value==='minecraft-voice'")
            assert page.locator('#discord-open-voice').get_attribute('href')=='https://discord.com/channels/123456789012345678/123456789012345680'
            assert page.locator('#discord-open-text').get_attribute('href')=='https://discord.com/channels/123456789012345678/123456789012345679'
            assert page.locator('#discord-form').is_hidden()
            assert page.locator('#discord-save').is_disabled()
            page.evaluate('window.testInventory.publisher_access=true')
            page.locator('[data-workspace="hosting"]').wait_for(state='visible',timeout=7000)
            page.locator('[data-workspace="hosting"]').click()
            page.wait_for_function("!document.getElementById('discord-save').disabled")
            page.locator('#discord-voice-channel').fill('renamed-voice')
            page.locator('#discord-save').click()
            page.wait_for_function('window.discordSaves.length===1')
            assert page.evaluate('window.discordSaves[0].world')=='a'*24
            assert page.evaluate('window.discordSaves[0].settings.voice_channel')=='renamed-voice'
            page.locator('[data-workspace="java"]').click()
            assert page.locator('.property-panel').is_visible()
            assert not errors,errors
        finally: browser.close()


def test_publisher_entitlement_boundary(tmp_path, monkeypatch):
    control, _, _ = owner(tmp_path, monkeypatch)
    control.action = Mock(return_value={'ok':True})
    control.inventory = Mock(return_value={'selected':control.selected})
    allowed = False
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=control) as view:
        view.publisher_authorizer = lambda handler: allowed
        port=view.server.server_port
        def post(action):
            conn=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
            conn.request('POST','/api/craftmaster/manage/'+action,'{}',{'Content-Type':'application/json','Origin':f'http://127.0.0.1:{port}'})
            response=conn.getresponse();status=response.status;response.read();conn.close();return status
        def inventory():
            conn=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
            conn.request('GET','/api/bedrock/report');response=conn.getresponse();assert response.status==200
            result=json.loads(response.read());conn.close();return result
        assert inventory()['publisher_access'] is False
        assert post('refresh')==200
        for action in ('hosting-profiles','hosting-push','hosting-pull','hosting-unpublish','pull-publish','library-publish','discord-update'):
            assert post(action)==403
        assert control.action.call_count==1
        allowed=True
        assert inventory()['publisher_access'] is True
        assert post('hosting-profiles')==200
        allowed=False
        assert post('hosting-profiles')==403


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
    import shutil
    canonical=project/'Source/Intermediates'
    shutil.copytree(project/'Story',canonical)
    (project/'Story/native_game.json').write_text('{}')
    native=canonical/'native_game.json'
    assert candidate(project)==model
    (canonical/'candidate.json').write_text(json.dumps(dict(receipt, compiler_world={'identity_resolved':False})))
    with pytest.raises(ValueError,match='Unsupported Story candidate'): candidate(project)
    (canonical/'candidate.json').write_text(json.dumps(receipt))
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


def test_story_currency_and_workstation_catalog(tmp_path, monkeypatch):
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
    # Website artwork need not be rasterized for the currency preview.
    config['currency']['icon']='Currency.svg'
    (data/'world.json').write_text(json.dumps(config))
    svg = data/'Currency.svg'
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><circle r="1"/></svg>')
    assert world_currency(tmp_path)['icon'] == 'Currency.svg'
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>')
    with pytest.raises(ValueError, match='static SVG'):
        world_currency(tmp_path)
    svg.write_text('<html/>')
    with pytest.raises(ValueError, match='static SVG'):
        world_currency(tmp_path)
    config['currency']['icon']='../Currency.png'
    (data/'world.json').write_text(json.dumps(config))
    with pytest.raises(ValueError, match='Unsafe'):
        world_currency(tmp_path)

    # Packaged Python SDK is a verified owner copy, not project-authored code.
    from lifecycle.story_sessions import load_python_sdk
    import os, shutil
    from pathlib import Path
    from lifecycle.runtime_sdk import distribution
    release = distribution(driver.BUILDS)
    if release.is_dir():
        sdk = tmp_path/'Packaged/Projects/RuntimeSDK'
        shutil.copytree(release, sdk)
        with monkeypatch.context() as env:
            env.delenv('CINTERFORGE_ASSETS_ROOT', raising=False)
            service = load_python_sdk('CinterForgeStoryData', tmp_path/'Packaged')
            assert service.merchandise_catalog(people,things,places,currency)[0]['price']==6
            member=sdk/'Python/Services/CinterForgeStoryData.py'
            member.write_text('raise RuntimeError("unverified code")')
            with pytest.raises(ValueError,match='manifest mismatch'):
                load_python_sdk('CinterForgeStoryData', tmp_path/'Packaged')

    # A shared Graphic Novel uses the existing book model and stable Card
    # identity; a PDF revision must not create a second Card. Validate using
    # controlled authored inputs, then the actual project is exercised separately.
    from data.craftu_construct import graphic_novel_components
    from lifecycle.story_sessions import character_script
    from lifecycle.npc_ui import project_purchase_binding
    from lifecycle import minecraft_data
    import hashlib
    config['currency']['icon']='Currency.png'
    (data/'world.json').write_text(json.dumps(config))
    project=tmp_path
    people['guide'].update(id='guide',merchandise_ids=['novel'],dialogue='Dialogue/Characters/guide.rive')
    things['station']['id']='station'; things.pop('redstone')
    things['credit']={'id':'credit','name':'Credit','minecraft_id':'cinter:credit'}
    things['novel']={'id':'novel','name':'Graphic Novel','title':'Sample Novel','minecraft_id':'cinter:graphic_novel',
        'content-class':'graphic-novel','seller_id':'guide','price':1,'currency_id':'credit','pdf':'Books/sample.pdf'}
    places['lobby']['id']='lobby'
    for name, rows in (('people',people),('places',places),('things',things)):
        (data/(name+'.json')).write_text(json.dumps(list(rows.values())))
    dialogue=data/'Dialogue/Characters/guide.rive'; dialogue.parent.mkdir(parents=True)
    dialogue.write_text('! version = 2.0\n+ hello\n- Hello!\n')
    assert character_script(project,people['guide'],'guide') == dialogue.read_text()
    with pytest.raises(ValueError,match='Unsafe'):
        character_script(project,{'dialogue':'Dialogue/../../outside.rive'},'guide')
    shared=tmp_path/'Shared'; give=shared/'java_object_datapack/data/cinterforge/function/give/graphic_novel.mcfunction'
    give.parent.mkdir(parents=True)
    give.write_text('give @s minecraft:written_book[minecraft:item_model="cinterforge:graphic_novel",minecraft:custom_data={cinterforge:{kind:"graphic_novel"}}] 1\n')
    pdf=data/'Books/sample.pdf'; pdf.parent.mkdir()
    # Deliberate signature-only test fixture, not a generated production PDF.
    pdf.write_bytes(b'%PDF-1.7\nfirst fixture')
    monkeypatch.setattr(minecraft_data,'story_item_pack_inputs',lambda p: ({},{'credit':{'java':{'give_item':'minecraft:gold_nugget'}}}))
    first=project_purchase_binding(project,'guide','novel',shared_data=shared)['product_binding']
    base, components, content=graphic_novel_components(project,things['novel'],shared)
    assert first['content']==content and content['pdf_sha256']==hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert first['java']['give_item']==base+'['+','.join(k+'='+v for k,v in components.items())+']'
    assert first['bedrock']['item'].startswith('cinter:novel_')
    pdf.write_bytes(b'%PDF-1.7\nsecond fixture')
    second=project_purchase_binding(project,'guide','novel',shared_data=shared)['product_binding']
    assert second['java']['match_item']==first['java']['match_item']
    assert second['bedrock']==first['bedrock']
    assert second['content']['pdf_sha256']!=first['content']['pdf_sha256']
    with pytest.raises(ValueError,match='Unsafe'):
        graphic_novel_components(project,{**things['novel'],'pdf':'../sample.pdf'},shared)
    pdf.write_bytes(b'not a PDF')
    with pytest.raises(ValueError,match='must be a PDF'):
        graphic_novel_components(project,things['novel'],shared)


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


def test_admin_world_binding_uses_canonical_owner(tmp_path, monkeypatch):
    from data.craftu_construct import canonical_lobby
    from data.CinterForgeBedrockAccess import world_story_pack
    c, manager, world = owner(tmp_path, monkeypatch)
    project = canonical_lobby(driver.REPO, driver.BUILDS)
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=c) as view:
        port = view.server.server_port
        conn = http.client.HTTPConnection('127.0.0.1',port,timeout=30)
        conn.request('GET','/admin/')
        response = conn.getresponse(); page = response.read()
        assert response.status == 200 and b'data-hosted data-management' in page and b'id="bind-story"' in page
        def attach(payload, origin=None):
            conn.request('POST','/api/craftmaster/manage/story-attach-world',json.dumps(payload),
                         {'Content-Type':'application/json','Origin':origin or f'http://127.0.0.1:{port}'})
            response=conn.getresponse(); return response.status,response.read()
        payload={'id':c.selected,'project':str(project)}
        assert attach(payload,'http://elsewhere.example')[0] == 403
        assert not (world/'CinterForge').exists()
        status, response = attach(payload)
        assert status == 200, response
        assert json.loads((world/'CinterForge/WorldDesign.json').read_text())['story_id']==project.name
        assert (world/'CinterForge/StoryPacks.zip').is_file()
        assert manager._save_world_settings.call_args.args[0]['management_story_projects'][c.selected] == str(project)
        conn.close()


def test_installed_admin_controller_in_build_closure():
    """Build must carry the exact existing controller and its Python imports."""
    sources = driver.minecraft_data.authored_runtime_sources(driver.REPO / 'data', driver.DATA, driver.BUILDS)
    assert sources['management.py'] == driver.REPO / 'data/management.py'
    assert sources['__init__.py'] == driver.REPO / 'data/__init__.py'
    for module in (driver.REPO / 'lifecycle').glob('*.py'):
        assert sources['lifecycle/' + module.name] == module


def test_bound_story_website_http(tmp_path, monkeypatch):
    """The canonical Admin serves only the selected Story's built website."""
    import hashlib
    control, manager, world = owner(tmp_path, monkeypatch)
    project = tmp_path / 'Projects/STORY-Website'
    site = project / 'Site'
    site.mkdir(parents=True)
    (project / 'Data').mkdir()
    source = project / 'Source/story.ni'
    source.parent.mkdir()
    source.write_text('"Website"\n\nA room is a room.\n')
    (project / 'Data/world.json').write_text(json.dumps({
        'story_id': project.name, 'source': 'Source/story.ni'}))
    (site / 'site-manifest.json').write_text(json.dumps({
        'schema': 'cinterforge.story.site.v1',
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest()}))
    (site / 'index.html').write_text('<html>Bound Story Website</html>')
    (site / 'style.css').write_text('body { color: black; }')
    game = project / 'Game'
    game.mkdir()
    (game / 'manifest.json').write_text(json.dumps({'schema':'cinterforge.if.packs.v4', 'kind':'playable-pack', 'story_id':project.name, 'entry':'index.html'}))
    (game / 'index.html').write_text('<html>Bound Story Game</html>')
    (world / 'CinterForge').mkdir()
    (world / 'CinterForge/WorldDesign.json').write_text(json.dumps({'story_id': project.name}))
    manager._world_settings.return_value = {'management_story_projects': {control.selected: str(project)}}
    with Preview(tmp_path, 'NoAtlas', 'NoAtlas', browser=False, hosted=True, management=control) as view:
        conn = http.client.HTTPConnection('127.0.0.1', view.server.server_port, timeout=5)
        route = '/story-site/' + control.selected + '/'
        def get(path, headers=None):
            conn.request('GET', path, headers=headers or {})
            response = conn.getresponse()
            return response, response.read()
        response, body = get('/admin/')
        assert response.status == 200 and b'id="join-website"' in body
        response, body = get(route + 'index.html')
        assert response.status == 200 and b'Bound Story Website' in body
        assert 'sandbox allow-scripts' in response.getheader('Content-Security-Policy')
        response, body = get(route + 'style.css')
        assert response.status == 200 and b'color: black' in body
        assert get(route + '../Data/world.json')[0].status == 404
        game_route = '/story-game/' + control.selected + '/'
        response, body = get(game_route + 'index.html')
        assert response.status == 200 and b'Bound Story Game' in body
        assert 'sandbox allow-scripts' in response.getheader('Content-Security-Policy')
        assert get(game_route + '../Data/world.json')[0].status == 404
        assert get(game_route + 'index.html', {'X-Forwarded-For': '192.0.2.1'})[0].status == 403
        assert get(route + 'index.html', {'X-Forwarded-For': '192.0.2.1'})[0].status == 403
        source.write_text('Changed source')
        assert get(route + 'index.html')[0].status == 404
        conn.close()


@pytest.mark.parametrize('edition', ['java', 'bedrock'])
def test_initial_discovery_awards_after_committed_place_observation(tmp_path, monkeypatch, edition):
    from types import SimpleNamespace
    from lifecycle import story_sessions
    from lifecycle.npc_ui import LiveNpcSession, NativeNpcHost
    monkeypatch.syspath_prepend(str(driver.REPO.parent/'CinterForgeServer'))
    from cf.ifserver.engine.native_game import compile_native_profile
    from cf.ifserver.engine.story_session import StorySession
    profile = compile_native_profile('"Discovery" by CinterForge\nUse scoring.\nThe maximum score is 1.\n'
        'A room has a text called location-key.\nA thing has a text called thing-key.\n'
        'The Hall is a room.\nThe location-key of the Hall is "hall".\nThe player is in the Hall.\n'
        'The token is a thing carried by the player.\nThe thing-key of the token is "token".\n')
    assert not profile['diagnostics'], profile['diagnostics']
    product = SimpleNamespace(profile=profile, story_id='STORY-Discovery', identity='fixture', project=None,
                              receipt={'compiler_world':{'identity_resolved':True}})
    worker = story_sessions.LiveStoryWorker.__new__(story_sessions.LiveStoryWorker)
    worker.session = StorySession(product, player_id='Alice', session_id='live', provisional=True)
    path = tmp_path/'Alice.json'
    inventory = Mock()
    session = LiveNpcSession(tmp_path, worker, path, inventory, Mock(), edition=edition)
    host = NativeNpcHost.__new__(NativeNpcHost)
    host.project = tmp_path
    host.active_places = {}
    host.join = Mock()
    host.session = Mock(return_value=session)
    host.present_room = Mock()
    monkeypatch.setattr(story_sessions, 'catalog_rows', lambda *_: {'hall':{}})
    events = []
    def emit(kind, player, **fields):
        if kind == 'card_awarded':
            assert fields['card'] in json.loads(path.read_text())['earned_cards']
        events.append((kind, player, fields))
    host.emit = emit
    host.place_enter('Alice', 'hall')
    assert worker.request('state', {})['score'] == 0
    assert {(fields['card']['category'], fields['card']['entity_id'])
            for kind, _, fields in events if kind == 'card_awarded'} == {('places','hall'),('things','token')}
    assert not any(kind == 'score_changed' for kind, _, _ in events)
    assert host.present_room.call_args.args[1]['first_visit'] is True
    # Repeated observation and a resumed session do not duplicate awards.
    host.place_enter('Alice', 'hall')
    worker.close()
    worker = story_sessions.LiveStoryWorker.__new__(story_sessions.LiveStoryWorker)
    worker.session = StorySession(product, player_id='Alice', session_id='live', provisional=True)
    host.session.return_value = LiveNpcSession(tmp_path, worker, path, inventory, Mock(), edition=edition)
    host.active_places.clear()
    host.place_enter('Alice', 'hall')
    assert len([kind for kind, _, _ in events if kind == 'card_awarded']) == 2
    assert inventory.call_count == 1
    assert host.present_room.call_args.args[1]['first_visit'] is False
    worker.close()


@pytest.mark.parametrize("edition,enhanced", [("java",False),("java",True),("bedrock",False),("bedrock",True)])
def test_live_npc_transactions_and_native_dialogs(tmp_path, monkeypatch, edition, enhanced):
    """Exercise the actual authored Lobby rules through the shared session.

    Physical I/O is a controlled adapter fixture, not a claim of Minecraft
    acceptance or a replacement for the real Inform compiler product.
    """
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    from lifecycle.npc_ui import (LiveNpcSession, NativeInventoryRejected, java_live_dialog,
                                  java_dialog_event, npc_click_members, bedrock_script_event)
    from lifecycle.story_sessions import LiveStoryWorker
    monkeypatch.syspath_prepend(str(driver.REPO.parent/'CinterForgeServer'))
    from cf.ifserver.engine.native_game import compile_native_profile
    from cf.ifserver.engine.story_session import StorySession
    from data.craftu_construct import canonical_lobby
    project = canonical_lobby(driver.REPO,driver.BUILDS)
    from data.story_paths import authored_member, authored_root
    source = project / json.loads(authored_member(authored_root(project), 'world.json').read_text('utf-8'))['source']
    profile = compile_native_profile(source.read_text('utf-8'))
    assert not profile['diagnostics']
    product = SimpleNamespace(profile=profile, story_id=project.name, identity='fixture',project=project,
                              receipt={'compiler_world':{'identity_resolved':True}})
    physical={}; scores=[]
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(product,player_id='Alice',session_id='Alice',provisional=True)
    def apply(changes):
        for row in changes:
            assert physical.get(row['entity_id'],0)==row['before']
        for row in changes: physical[row['entity_id']]=row['after']
    path=tmp_path/'Alice.json'
    session=LiveNpcSession(project,worker,path,apply,lambda s:scores.append(s['score']),edition=edition)
    assert physical=={'gold-coin':2} and scores[-1]==1
    session.enter('lobby'); assert scores[-1]==2
    session.transition('prepare-action',{'action':'examining','args':{'noun':'workstation'}})
    menu=session.open('cinter'); assert scores[-1]==4
    assert [item['id'] for item in menu['items']]==['popcorn','graphic-novel']
    assert all(item['currency']=='Gold Coin' and item['price']==1 for item in menu['items'])
    from lifecycle.npc_ui import dialog_service, actions, BedrockNpcAdapter
    view=dialog_service().bedrock_view(menu, reply='Welcome!')
    assert view['schema']=='cinterforge.npc-view.v1' and view['body'].endswith('Welcome!')
    assert [button['action'] for button in view['buttons'][:-1]]==[{k:v for k,v in row.items() if k!='label'} for row in actions(menu)]
    assert next(button for button in view['buttons'] if button['action'] and button['action']['kind']=='talk')['input']['maxLength']==160
    preview=dialog_service().bedrock_view(menu, preview=True)
    assert all('input' not in button for button in preview['buttons']) and 'UI preview' in preview['body']
    manager=Mock(); adapter=BedrockNpcAdapter(manager,None)
    adapter.show('Alice',menu,'a'*32,'x'*800)
    command=manager.console_command.call_args.args[0]
    assert len(command.encode())<=2048
    assert json.loads(command.split(' ',2)[2])['menu']['buttons']==view['buttons']
    ticket='a'*32; dialog=java_live_dialog(menu,ticket,'Welcome!')
    assert dialog['inputs'][0]['key']=='message'
    assert any(button['action'].get('id')=='cinterforge:npc/'+ticket and button['action'].get('additions',{}).get('kind')=='talk' for button in dialog['actions'])
    message = 'Received custom click action cinterforge:npc/'+ticket+' with payload {kind:"talk",message:"Hello there"}'
    assert java_dialog_event('[CINTER_DIALOG] '+json.dumps(message))=={'type':'dialog_response','ticket':ticket,'action':{'kind':'talk','message':'Hello there'}}
    assert java_dialog_event('[12:00:00] [Server thread/INFO]: <Alice> '+message) is None
    assert 'data/cinterforge/advancement/npc/cinter.json' in npc_click_members({'cinter':{}})
    nonce='b'*48; record={'nonce':nonce,'kind':'open','player':'Alice','person':'cinter'}
    line='[Scripting] CINTERFORGE_NPC_REQUEST:'+json.dumps(record)
    assert bedrock_script_event(line,'CINTERFORGE_NPC_REQUEST',nonce)==record
    assert bedrock_script_event('<Alice> '+line,'CINTERFORGE_NPC_REQUEST',nonce) is None
    assert bedrock_script_event(line,'CINTERFORGE_NPC_REQUEST','wrong') is None
    from data.craftu_construct import shared_java_data
    shared=shared_java_data(driver.REPO,driver.BUILDS)
    session.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
    assert physical['gold-coin']==1 and physical['popcorn']==1 and scores[-1]==5
    session.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
    assert physical['gold-coin']==1 and scores[-1]==5
    session.dispatch('cinter',{'kind':'buy','item':'graphic-novel'},shared_data=shared if edition=='java' else tmp_path/'NoJavaResources')
    assert physical['gold-coin']==0 and physical['graphic-novel']==1 and scores[-1]==6
    assert len(worker.request('state',{})['earned_cards'])==7
    worker.close()
    # Reconnect restores the exact Story state without reissuing starting coins.
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(product,player_id='Alice',session_id='Alice',provisional=True)
    restored=LiveNpcSession(project,worker,path,lambda _:pytest.fail('Duplicate inventory grant'),lambda s:scores.append(s['score']),edition=edition)
    assert restored.worker.request('state',{})['score']==6
    worker.close()
    # Rebuilding the reference/site product must not invalidate the native
    # session. Test the persisted receipt, inventory and complete Card ledger.
    saved = json.loads(path.read_text())
    rebuilt = SimpleNamespace(**{**vars(product), 'identity': 'rebuilt'})
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(rebuilt,player_id='Alice',session_id='Alice',provisional=True)
    restored=LiveNpcSession(project,worker,path,lambda _:pytest.fail('Duplicate inventory grant'),lambda s:scores.append(s['score']),edition=edition)
    assert scores[-1]==6
    assert json.loads(path.read_text()) == {**saved, 'candidate':'rebuilt'}
    assert len(worker.request('state',{})['earned_cards'])==7
    worker.close()
    # Reconnect after a compiler evidence-only change using the actual pinned
    # compiler product. The historical closure must be verified by Server.
    from cf.ifserver.engine.story_session import StoryProduct
    from copy import deepcopy
    import shutil
    from lifecycle.application_paths import projects_root
    compiled_project = projects_root()/project.name
    old = StoryProduct.from_project(compiled_project)
    assert (compiled_project/old.receipt['source_entry']).read_bytes() == (project/old.receipt['source_entry']).read_bytes()
    pinned = tmp_path/'sdk-previous'/'Product'
    pinned.mkdir(parents=True)
    for name in ('candidate.json', *old.receipt['files']):
        shutil.copyfile(old.folder/name,pinned/name)
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(old,player_id='Pinned',session_id='Pinned',provisional=True)
    history=tmp_path/'Pinned.json'
    previous=LiveNpcSession(project,worker,history,lambda _:None,lambda _:None,edition=edition)
    previous.enter('lobby');previous.open('cinter')
    saved=json.loads(history.read_text())
    worker.close()
    profile2=deepcopy(old.profile);profile2['compiler_world']['test_provenance']='rebuild'
    current=SimpleNamespace(**{**vars(product),'profile':profile2,'identity':'next-receipt'})
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(current,player_id='Pinned',session_id='Pinned',provisional=True)
    resumed=LiveNpcSession(project,worker,history,lambda _:pytest.fail('Duplicate inventory grant'),lambda s:scores.append(s['score']),edition=edition)
    assert scores[-1]==saved['score']
    assert json.loads(history.read_text())['native']['state']==saved['native']['state']
    assert json.loads(history.read_text())['candidate']=='next-receipt'
    worker.close()
    # If that exact history is missing, never silently reset or overwrite it.
    previous=deepcopy(saved);history.write_text(json.dumps(previous))
    shutil.rmtree(pinned)
    before=history.read_bytes()
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(current,player_id='Pinned',session_id='Pinned',provisional=True)
    with pytest.raises(ValueError,match='native model mismatch'):
        LiveNpcSession(project,worker,history,lambda _:pytest.fail('Inventory modified'),lambda _:pytest.fail('State projected'),edition=edition)
    assert history.read_bytes()==before
    worker.close()
    # A confirmed no-write native rejection must not commit logical credit.
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(product,player_id='Bob',session_id='Bob',provisional=True)
    other=LiveNpcSession(project,worker,tmp_path/'Bob.json',lambda _:None,lambda _:None,edition=edition)
    other.enter('lobby');other.open('cinter')
    def reject(_): raise NativeInventoryRejected('Not enough physical coins')
    other.apply_inventory=reject
    with pytest.raises(NativeInventoryRejected): other.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
    assert worker.request('state',{})['inventory_counts']['gold-coin']==2
    saved=other.path.read_bytes()
    def uncertain(_): raise RuntimeError('Lost receipt')
    other.apply_inventory=uncertain
    for _ in range(2):
        with pytest.raises(RuntimeError,match='Lost receipt'):
            other.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
        assert other.path.read_bytes()==saved
        assert worker.request('state',{})['inventory_counts']['gold-coin']==2
    # An unrelated logical transition can still execute after the failed operation.
    other.transition('prepare-action',{'action':'examining','args':{'noun':'workstation'}})
    assert not other.path.with_suffix('.pending.json').exists()
    worker.close()


    # Drive the same Inform rules with and without authored experience scripts.
    # Node is a test runner only; native I/O is mocked.
    import hashlib, shutil, subprocess
    from lifecycle.npc_ui import NativeNpcHost
    from lifecycle.story_sessions import sdk_bootstrap, sdk_sources
    node=shutil.which('node')
    if not node:return
    scripts=sdk_bootstrap(project)+'\n'+('\n'.join(sdk_sources(project).values()) if enhanced else '')+'\n'
    expected={'place_enter':'EnterPlace','conversation_started':'PerformAction','player_talk':'Talk',
              'player_trade':'Purchase','custom':'PerformAction','arcade_interact':'PerformAction'}
    events=[]
    class ScriptFixture:
        def request(self, action, payload):
            assert action!='native-event', 'Baseline gameplay must never request an authored action'
            if action=='event':events.append(payload)
            if action=='dialog-definition':
                return json.loads((authored_member(authored_root(project), 'Dialogs')/(payload['name']+'.json')).read_text())
            kind=expected[payload['type']] if action=='native-event' else None
            expression='__CinterForgeDispatch('+json.dumps({k:v for k,v in payload.items() if k!='_snapshot'})+','+json.dumps(payload.get('_snapshot'))+','+json.dumps(kind)+')'
            return json.loads(subprocess.check_output([node,'-e',scripts+'console.log('+expression+');'],text=True))
    physical.clear();scores.clear()
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(product,player_id='Carol',session_id='Carol',provisional=True)
    request=worker.request
    talk=Mock(return_value={'reply':'Fixture reply'})
    from lifecycle.story_sessions import arcade_bitmap
    def arcade_fixture(op,payload):
        if op=='arcade-frame':return arcade_bitmap(payload['output'],page=payload['page'],resolution=1024,fps=payload.get('fps'),sample=payload.get('sample'),display_pixels=payload.get('display_pixels'))
        result={'output':'Games' if op=='arcade-open' else 'Game response','mode':'if','finished':False}
        if payload.get('bitmap'):result['bitmap']=arcade_bitmap(result['output'],resolution=1024,display_pixels=payload.get('display_pixels'))
        return result
    arcade=Mock(side_effect=arcade_fixture)
    worker.request=lambda op,payload:talk(payload) if op=='talk' else arcade(op,payload) if op.startswith('arcade-') else request(op,payload)
    session=LiveNpcSession(project,worker,tmp_path/'Carol.json',apply,lambda state:scores.append(state['score']),edition=edition)
    host=NativeNpcHost.__new__(NativeNpcHost)
    host.project=project;host.edition=edition;host.data=shared;host.adapter=Mock()
    host.adapter.near_person.return_value=True
    host.sessions={hashlib.sha256((edition+'\0carol').encode()).hexdigest():session}
    host.tickets={};host.active_places={};host.active_players=set();host.native_names={};host.dialog_views={};host.arcade_chat={};host.dialog_depth=0;host.character_depth=0
    host.room_status={};host.next_room_status=0.0
    host.adapter.character_operation.return_value=False
    host.sdk_worker=Mock(return_value=ScriptFixture())
    host.session=Mock(return_value=session);host.position=Mock(return_value=session)
    # First native observation, text round trip, repeated native event and
    # rejected teleport all share the same persisted Story worker.
    from data.world_authoring import bind_design
    host.world=tmp_path/'StoryWorld'
    bind_design(host.world,project.name,[100,64,200])
    host.place_enter('Carol','outside');assert scores[-1]==1
    assert {(c['category'],c['entity_id']) for c in worker.request('state',{})['earned_cards']} == {
        ('places','outside'),('things','gold-coin')}
    assert {(e['card']['category'],e['card']['entity_id']) for e in events if e['type']=='card_awarded'} == {
        ('places','outside'),('things','gold-coin')}
    assert worker.request('room-presentation',{})['first_visit'] is False
    assert host.room_status['Carol']=='Flatland'
    if edition=='java':
        assert host.dialog_views['Carol']['story_mode']=='room'
        token=next(k for k,v in host.dialog_views['Carol']['tokens'].items() if v['action']=='cinterforge:story/open')
        host.sdk_dialog_response(token,{})
        assert host.dialog_views['Carol']['story_mode']=='terminal'
    else:
        ticket=host.tickets['Carol'][0]
        host.bedrock_story_action('Carol',ticket,'open')
        assert host.tickets['Carol'][1]=='story-terminal'
    if edition=='bedrock':
        # First physical entry must earn the Place Card and point, before
        # any text movement or other achievement can conceal a missing award.
        from lifecycle.npc_ui import bedrock_poll_npcs
        host.adapter.nonce='b'*48
        log=tmp_path/'FirstEntry.log'
        observation={'kind':'event','type':'place_enter','player':'Carol','place':'lobby',
                     'position':[100.5,64,200.5],'dimension':'minecraft:overworld',
                     'nonce':host.adapter.nonce}
        log.write_text('[Scripting] CINTERFORGE_NPC_REQUEST:'+json.dumps(observation)+'\n')
        assert bedrock_poll_npcs(host,log,0)==log.stat().st_size
        state=worker.request('state',{})
        assert state['score']==2 and scores[-1]==2
        assert {(c['category'],c['entity_id']) for c in state['earned_cards']}=={('things','gold-coin'),('places','outside'),('places','lobby')}
        assert json.loads(session.path.read_text())['score']==2
        assert host.room_status['Carol']=='Lobby'
        assert any(e['type']=='score_changed' and e['score']==2 and e['delta']==1 for e in events)
        if enhanced:
            host.adapter.scoreboard_operation.assert_any_call({'ScoreboardOperation':'SetPlayerScore','Arguments':{'Player':'Carol','Score':2}})
        # Walk out using the shared logical session, then test text re-entry.
        host.story_command('Carol','outside')
        assert scores[-1]==2
    host.story_command('Carol','enter lobby')
    host.adapter.teleport_story_player.assert_called_with('Carol',[100.5,64,200.5],'lobby')
    assert worker.request('state',{})['room']=='lobby' and scores[-1]==2
    host.place_exit('Carol','outside');host.place_enter('Carol','lobby')
    assert scores[-1]==2 and host.active_places['Carol']=='lobby'
    snapshot=worker.request('snapshot',{})
    host.adapter.teleport_story_player.side_effect=RuntimeError('Native teleport refused')
    with pytest.raises(RuntimeError,match='Native teleport refused'):
        host.story_command('Carol','outside')
    assert worker.request('snapshot',{})==snapshot and json.loads(session.path.read_text())==snapshot
    host.adapter.teleport_story_player.side_effect=None
    host.story_command('Carol','outside')
    host.adapter.teleport_story_player.assert_called_with('Carol',[100.5,64,209.5],'outside')
    assert worker.request('state',{})['room']=='outside' and scores[-1]==2
    host.story_command('Carol','enter lobby');assert scores[-1]==2
    assert worker.request('snapshot',{})['native']['state']['visited_rooms']==['outside','lobby']
    if edition=='bedrock':
        # Feed normal walking observations through the actual content-log
        # transport and the actual authored Story engine, without a click or
        # text command. Native entry is one atomic destination event.
        from lifecycle.npc_ui import bedrock_poll_npcs
        host.adapter.nonce='b'*48
        log=tmp_path/'Walk.log'
        rows=[{'kind':'event','type':'place_enter','player':'Carol','place':place,
               'position':position,'dimension':'minecraft:overworld','nonce':host.adapter.nonce}
              for place,position in [('outside',[100.5,64,209.5]),('lobby',[100.5,64,200.5])]]
        log.write_text(''.join('[Scripting] CINTERFORGE_NPC_REQUEST:'+json.dumps(row)+'\n' for row in rows[:1]))
        offset=bedrock_poll_npcs(host,log,0)
        assert host.active_places['Carol']=='outside' and worker.request('state',{})['room']=='outside'
        assert host.room_status['Carol']=='Flatland' and scores[-1]==2
        with log.open('a') as stream:stream.write('[Scripting] CINTERFORGE_NPC_REQUEST:'+json.dumps(rows[1])+'\n')
        assert bedrock_poll_npcs(host,log,offset)==log.stat().st_size
        assert host.active_places['Carol']=='lobby' and worker.request('state',{})['room']=='lobby'
        assert host.room_status['Carol']=='Lobby' and scores[-1]==2
        # A failed engine transition leaves committed room membership intact.
        original_enter=session.enter
        session.enter=Mock(side_effect=RuntimeError('Fixture rejected movement'))
        with pytest.raises(RuntimeError,match='Fixture rejected movement'):host.place_enter('Carol','outside')
        assert host.active_places['Carol']=='lobby' and host.room_status['Carol']=='Lobby'
        session.enter=original_enter
    if edition=='java':
        host.close_sdk_dialog('Carol','Test',clear=True)
    else:
        host.bedrock_story_action('Carol',host.tickets['Carol'][0],'close')
    if edition=='java':
        host.adapter.near_arcade.return_value=True
        host.adapter.server.chat_ready=True
        host.adapter.server.send.reset_mock()
        start=(100.5,64,200.5)
        host.open_arcade('Carol','workstation',start);assert scores[-1]==3
        host.adapter.arcade_position.assert_not_called()
        host.adapter.arcade_chat_focus.assert_called_once_with('Carol',True,'workstation')
        assert 'Carol' not in host.dialog_views
        assert not any(call.args[0].startswith('dialog show ') for call in host.adapter.server.send.call_args_list)
        frame=host.adapter.arcade_screen.call_args.args[-1]
        assert (frame['width'],frame['height'])==(1024,1024)
        from lifecycle.npc_ui import java_dispatch_event
        host.adapter.server.send.reset_mock()
        java_dispatch_event(host.adapter.server,host,{'type':'arcade_chat','player':'Carol','command':'play zork1'})
        assert arcade.call_count==2 and scores[-1]==3
        assert arcade.call_args.args==('arcade-command',{'command':'play zork1','bitmap':True})
        assert host.arcade_chat['Carol']['result']['output']=='Game response'
        assert not any(call.args[0].startswith('dialog ') for call in host.adapter.server.send.call_args_list)
        assert host.adapter.arcade_screen.call_count==2
        assert host.adapter.arcade_screen.call_args.args[-1]['pixels']!=frame['pixels']
        host.arcade_chat_input('Carol',':fps')
        assert host.adapter.arcade_screen.call_count==9
        assert [call.args[0] for call in arcade.call_args_list].count('arcade-command')==1
        assert scores[-1]==3
        host.adapter.arcade_position.assert_not_called()
        host.arcade_chat_input('Carol',':exit')
        assert 'Carol' not in host.arcade_chat
        host.adapter.arcade_chat_focus.assert_called_with('Carol',False,'workstation')
        host.adapter.arcade_restore.assert_not_called()
        assert host.adapter.arcade_screen.call_count==9
    else:
        host.adapter.near_arcade.return_value=True
        screen='cinter_'+'1'*32
        host.open_arcade('Carol','workstation',None,screen);assert scores[-1]==3
        host.arcade_chat_input('Carol','play zork1')
        assert arcade.call_count==2 and scores[-1]==3
        assert arcade.call_args.args==('arcade-command',{'command':'play zork1','bitmap':True,'display_pixels':128})
        assert host.adapter.arcade_frame.call_count==2
        frame=host.adapter.arcade_frame.call_args.args[-1]
        assert (frame['width'],frame['height'])==(1024,1024)
        host.arcade_chat_input('Carol',':fps')
        assert host.adapter.arcade_frame.call_count==9
        host.arcade_chat_input('Carol',':exit')
        host.adapter.arcade_release.assert_called_once_with('Carol','workstation',screen)
        assert 'Carol' not in host.arcade_chat
        host.adapter.show_arcade.assert_not_called()
    host.open('Carol','cinter',None,'overworld');assert scores[-1]==4
    def choose(action):
        if edition=='bedrock':
            host.dispatch('Carol',host.tickets['Carol'][0],action,None,'overworld');return
        view=host.dialog_views['Carol']
        identifier='cinterforge:npc/'+action['kind']
        token=next(k for k,v in view['tokens'].items() if v['action']==identifier and (action['kind']!='buy' or v['data']['item']==action['item']))
        host.sdk_dialog_response(token,{'message':action['message']} if action['kind']=='talk' else {})
        # Replaying an old capability must never invoke the transaction again.
        host.sdk_dialog_response(token,{'message':action['message']} if action['kind']=='talk' else {})
    choose({'kind':'talk','message':'Hello Cinter'})
    talk.assert_called_once_with({'character':'cinter','message':'Hello Cinter'})
    if edition=='java':
        assert host.dialog_views['Carol']['name']==('talk' if enhanced else 'default/talk')
        assert host.dialog_views['Carol']['reply']=='Fixture reply'
        token=next(k for k,v in host.dialog_views['Carol']['tokens'].items() if v['action']=='cinterforge:dialog/trade')
        host.sdk_dialog_response(token,{'message':''} if enhanced else {})
        assert host.dialog_views['Carol']['name']==('trade' if enhanced else 'default/trade')
        command=host.adapter.server.send.call_args.args[0]
        if enhanced:assert 'Your balance: 2 Gold Coin' in command and 'cinterforge:story/popcorn' in command
        else:assert 'Buy Popcorn' in command and 'Gold Coin' in command
    original_scripts=scripts
    # Legacy opt-in and an empty callback cannot suppress the default purchase.
    scripts=original_scripts+'\nCinterForgeStory.AuthorControlsActions=true; CinterForgeTrade.OnItemSelected=function(Event) {};\n'
    choose({'kind':'buy','item':'popcorn'})
    assert scores[-1]==5 and physical['gold-coin']==1
    scripts=original_scripts
    choose({'kind':'buy','item':'popcorn'})
    assert scores[-1]==5 and physical['gold-coin']==1
    choose({'kind':'buy','item':'graphic-novel'})
    assert scores[-1]==6 and physical['gold-coin']==0
    assert len(worker.request('state',{})['earned_cards'])==8
    awards=[event['card'] for event in events if event['type']=='card_awarded']
    assert len(awards)==len({(c['category'],c['entity_id']) for c in awards})==8
    changes=[event for event in events if event['type']=='score_changed']
    assert [e['score'] for e in changes]==[2,3,4,5,6]
    assert all(e['delta']==1 and e['maximum_score']==6 and e['_snapshot']['Score']==e['score'] for e in changes)
    assert len([e for e in events if e['type']=='story_completed'])==1
    if edition=='java':
        # A destructive Lobby reconstruction is a different operation from
        # reloading the SDK: retire the incompatible session and rejoin fresh.
        from lifecycle.npc_ui import reset_lobby_sessions, JavaNpcAdapter
        from lifecycle import story_sessions
        world=tmp_path/'ResetWorld'; state=world/'CinterForge/StorySessions'/project.name/'java'
        state.mkdir(parents=True)
        key=hashlib.sha256(b'java\0carol').hexdigest()
        stale=json.loads(session.path.read_bytes())
        stale['candidate']='old-compiler-candidate'
        stale['native']['model']='old-incompatible-model'
        (state/(key+'.json')).write_text(json.dumps(stale))
        (state/(key+'.pending.json')).write_text('{}')
        other=state.parent/'bedrock'/'keep.json';other.parent.mkdir();other.write_text('keep')
        worker.close()
        reset_lobby_sessions(world,project)
        assert other.read_text()=='keep' and (state/'reset.json').is_file()
        assert not (state/(key+'.json')).exists() and not (state/(key+'.pending.json')).exists()
        assert len(list((world/'CinterForge/StorySessionResets'/project.name/'java').glob('*/*.json')))==2
        archived=list((world/'CinterForge/StorySessionResets'/project.name/'java').glob('*/'+key+'.json'))
        assert len(archived)==1 and json.loads(archived[0].read_text())==stale
        # Exercise the real adapter's exact item predicates, never bare carriers.
        adapter=JavaNpcAdapter.__new__(JavaNpcAdapter);adapter.server=Mock();adapter.data=host.data
        adapter.count_is=Mock(return_value=True)
        batch=Mock();monkeypatch.setattr('lifecycle.npc_ui.java_npc_batch',batch)
        adapter.reset_lobby_inventory('Carol',project)
        clears=batch.call_args.args[1]
        assert len(clears)==3 and all(c.startswith('clear Carol ') and 'minecraft:custom_data' in c for c in clears)
        assert all(project.name in c for c in clears)
        worker=LiveStoryWorker.__new__(LiveStoryWorker)
        worker.session=StorySession(product,player_id=key,session_id=key,provisional=True)
        worker.receive=lambda:None
        monkeypatch.setattr(story_sessions,'Child',lambda *a,**kw:worker)
        host.world=world;host.python=Path(sys.executable);host.product=tmp_path;host.pinned_product=None;host.identity='fixture'
        host.sessions.clear();host.active_players.clear();host.active_places.clear();host.dialog_views.clear();host.tickets.clear()
        host.session=NativeNpcHost.session.__get__(host)
        host.position=lambda player,*args:host.session(player)
        host.adapter.reset_lobby_inventory.side_effect=lambda *args:physical.clear()
        host.adapter.inventory.side_effect=lambda player,project,changes:apply(changes)
        host.adapter.project_state.side_effect=lambda player,state:scores.append(state['score'])
        host.join('Carol')
        assert physical=={'gold-coin':2} and scores[-1]==1
        host.place_enter('Carol','lobby')
        host.open('Carol','cinter',None,'overworld')
        assert host.dialog_views['Carol']['name']==('talk' if enhanced else 'default/talk')
        token=next(k for k,v in host.dialog_views['Carol']['tokens'].items() if v['action']=='cinterforge:dialog/trade')
        host.sdk_dialog_response(token,{'message':''} if enhanced else {})
        assert host.dialog_views['Carol']['name']==('trade' if enhanced else 'default/trade')
        token=next(k for k,v in host.dialog_views['Carol']['tokens'].items() if v['action']=='cinterforge:npc/buy' and v['data']['item']=='popcorn')
        host.sdk_dialog_response(token,{})
        assert physical=={'gold-coin':1,'popcorn':1}
        assert host.adapter.reset_lobby_inventory.call_count==1
        host.join('Carol')
        assert host.adapter.reset_lobby_inventory.call_count==1
    worker.close()


def test_native_emerald_purchase_binding(tmp_path):
    from lifecycle.npc_ui import project_purchase_binding
    project = tmp_path/'STORY-Emerald'; data = project/'Data'; data.mkdir(parents=True)
    (data/'people.json').write_text(json.dumps([{'id':'guide','name':'Guide','workstation_id':'station'}]))
    (data/'places.json').write_text(json.dumps([{'id':'lobby','name':'Lobby'}]))
    (data/'things.json').write_text(json.dumps([
        {'id':'emerald','name':'Emerald','minecraft_id':'minecraft:emerald'},
        {'id':'station','name':'Station','assigned_worker_id':'guide','initial_location_id':'lobby'},
        {'id':'redstone','name':'Redstone Dust','seller_id':'guide','emerald-price':3,'minecraft_id':'minecraft:redstone'}]))
    result = project_purchase_binding(project,'guide','redstone')
    assert result['price']==3 and result['currency']=='emerald'
    assert result['currency_binding']['bedrock']['item']=='minecraft:emerald'
    assert result['product_binding']['java']['give_item']=='minecraft:redstone'


def test_bound_java_pack_replaces_obsolete_advancement_and_reads_legacy_artwork(tmp_path):
    """Exercise the actual Lobby exporter and installed pack replacement/merge.

    The predicate shape follows Java 26.3; this test does not run a Mojang JVM.
    """
    import hashlib
    import io
    import zipfile
    from data import java_server
    from data.craftu_construct import canonical_lobby, shared_java_data
    from lifecycle import minecraft_data
    project = canonical_lobby(driver.REPO, driver.BUILDS)
    data = shared_java_data(driver.REPO, driver.BUILDS)
    world = tmp_path/'Lobby'
    world.mkdir()
    (world/'CinterForge').mkdir()
    (world/'CinterForge/WorldDesign.json').write_text(json.dumps({'story_id':project.name}))
    (world/'datapacks').mkdir()
    target = world/'datapacks'/java_server.PACK_NAME
    member = 'data/cinterforge/advancement/npc/cinter.json'
    stale = java_server.addon_archive(data,'java_object_datapack','data',extra_members={
        member: json.dumps({'criteria':{'interact':{'trigger':'minecraft:player_interacted_with_entity',
            'conditions':{'entity':{'type':'minecraft:villager','nbt':'{Tags:["cinterforge.story_person.cinter"]}'}}}}}).encode()})
    target.write_bytes(stale)
    unrelated = world/'datapacks/Other.zip'; unrelated.write_bytes(b'unchanged')
    java_server.install_addon_data(world, data, project=project)
    with zipfile.ZipFile(target) as pack:
        advance = json.loads(pack.read(member))
        assert advance['criteria']['interact'] == {'trigger':'minecraft:player_interacted_with_entity',
            'conditions':{'entity':{'type':'minecraft:entity_properties','entity':'this',
                'predicate':{'minecraft:entity_type':'minecraft:villager',
                             'minecraft:entity_tags':{'all_of':['cinterforge.story_person.cinter']}}}}}
        assert advance['rewards']['function'] == 'cinterforge:npc/cinter'
        handler = pack.read('data/cinterforge/function/npc/cinter.mcfunction')
        assert b'{"type":"entity_interact","person":"cinter"}' in handler
        assert b'function cinterforge:events/enqueue' in handler
    assert target.read_bytes() != stale and unrelated.read_bytes() == b'unchanged'
    receipt_path = minecraft_data.build_story_item_packs(project, output=tmp_path/'Export')
    receipt = json.loads(receipt_path.read_text())
    files = {name:(receipt_path.parent/name).read_bytes() for name in receipt['archives']}
    with zipfile.ZipFile(io.BytesIO(files['JavaResources.zip'])) as archive:
        assert all(n == 'pack.mcmeta' or n.startswith('assets/') for n in archive.namelist())
        # Reproduce the old exporter, including the real offending logo and README.
        legacy = io.BytesIO()
        with zipfile.ZipFile(legacy, 'w') as old:
            for n in archive.namelist(): old.writestr(n, archive.read(n))
            for n in ('Artwork/CinterForge_Logo.png','README.md'):
                old.writestr(n,(data/'java_object_resources'/n).read_bytes())
    base = java_server.addon_archive(data,'java_object_resources','assets')
    bundle = world/'CinterForge/StoryPacks.zip'
    def write_bundle(java_bytes):
        files['JavaResources.zip'] = java_bytes
        receipt['archives'] = {name:hashlib.sha256(raw).hexdigest() for name,raw in files.items()}
        with zipfile.ZipFile(bundle,'w') as archive:
            archive.writestr('ItemBindings.json',json.dumps(receipt))
            for name,raw in files.items(): archive.writestr(name,raw)
    write_bundle(files['JavaResources.zip'])
    modern = java_server.merge_story_resources(base, world)
    write_bundle(legacy.getvalue())
    original = bundle.read_bytes()
    assert java_server.merge_story_resources(base, world) == modern
    assert bundle.read_bytes() == original
    with zipfile.ZipFile(io.BytesIO(modern)) as merged:
        assert all(n == 'pack.mcmeta' or n.startswith('assets/') for n in merged.namelist())
        atlas = json.loads(merged.read('assets/minecraft/atlases/items.json'))['sources']
        assert len(atlas) == 40  # 38 shared + two Story item registrations
        screen = 'assets/cinterforge/textures/object/arcade_screen.png'
        assert merged.read(screen) == (data/'java_object_resources'/screen).read_bytes()
        for slug in ('gold_coin','popcorn'):
            name = 'assets/cinterforge/textures/item/story/'+slug+'.png'
            from lifecycle.story_sessions import catalog_rows
            from data.story_paths import authored_root
            key = slug.replace('_','-')
            thing = catalog_rows(project,'things')[key]
            relative = thing.get('item_artwork',{}).get('texture','java_object_resources/'+name)
            assert merged.read(name) == (authored_root(project)/relative).read_bytes()
    for unsafe in ('Artwork/../bad.png','../bad.png','unexpected/file.png'):
        with pytest.raises(ValueError): minecraft_data.java_story_resource_member(unsafe)


def test_java_dialog_routes_only_active_ticket_holder():
    from lifecycle import npc_ui
    from types import SimpleNamespace
    ticket = 'a'*32
    host = Mock()
    host.tickets = {'Alice':(ticket,'cinter',999,[]),'Bob':('b'*32,'cinter',999,[])}
    host.active_players = {'Alice','Bob'}
    message = 'Received custom click action cinterforge:npc/'+ticket+' with payload {kind:"talk",message:"hello",player:"Bob"}'
    event = npc_ui.java_dialog_event('[CINTER_DIALOG] '+json.dumps(message))
    npc_ui.java_dispatch_event(SimpleNamespace(),host,event)
    host.dispatch.assert_called_once_with('Alice',ticket,{'kind':'talk','message':'hello'},None,'overworld')
    host.dispatch.reset_mock()
    host.active_players.remove('Alice')
    npc_ui.java_dispatch_event(SimpleNamespace(),host,event)
    host.dispatch.assert_not_called()
    assert npc_ui.java_dialog_event('[12:00:00] [Server thread/INFO]: <Bob> '+message) is None
    import base64
    token='f'*32
    events=npc_ui.native_module('Java/Events.py')
    line='CINTER_NATIVE_CHAT '+token+' INPUT Alice '+base64.b64encode('open mailbox'.encode()).decode()
    assert events.native_chat_event(line,token)=={'type':'arcade_chat','player':'Alice','command':'open mailbox'}
    assert events.native_chat_event(line,'0'*32) is None
    assert events.native_chat_event('[12:00:00] [Server thread/INFO]: <Bob> '+line,token) is None
    assert events.native_chat_event('CINTER_NATIVE_CHAT '+token+' READY',token)=={'type':'chat_ready'}
    with pytest.raises(ValueError):events.native_chat_event(line+'!',token)
    # Exercise the actual controller reader path: READY can arrive on login.
    from data import java_server
    from unittest.mock import patch
    with patch.object(java_server.JavaConsole, '__init__', return_value=None) as launch:
        console = java_server.Console([], None, chat_token=token, chat_epoch=1)
        assert not console.handle_line('', 'CINTER_NATIVE_CHAT '+token+' READY')
        assert console.chat_ready
        assert not console.handle_line('', line)
        assert console.story_events.get_nowait() == {'type':'arcade_chat','player':'Alice','command':'open mailbox'}
        with patch.object(java_server, '_native_events', SimpleNamespace(__file__='/installed/ServerSDK/Java/Events.py')):
            with pytest.raises(RuntimeError, match='lacks native_chat_event'):
                java_server.Console([], None, chat_token=token, chat_epoch=1)
        launch.assert_called_once()


def test_java_npc_receipts_quiet_but_preserve_errors_and_console_queue(tmp_path):
    from data import java_server
    prefix = '[08:14:00] [Server thread/INFO]: System chat: '
    receipt = prefix+'Storage cinterforge:npc_done_'+('a'*32)+' has the following contents: {}'
    check = prefix+'Storage cinterforge:npc_check_'+('b'*32)+' has the following contents: {}'
    position = prefix+'Alice has the following entity data: [1.0d, 64.0d, -2.0d]'
    assert java_server.quiet_console_line(receipt)
    assert java_server.quiet_console_line(check)
    assert java_server.quiet_console_line(position, observing=True)
    assert not java_server.quiet_console_line(position)
    assert not java_server.quiet_console_line(prefix+'Storage cinterforge:other has the following contents: {}')
    assert not java_server.quiet_console_line(prefix+'Alice issued server command: /msg @s CINTER_NPC x talk hello', observing=True)
    assert not java_server.quiet_console_line('[08:14:00] [Server thread/ERROR]: '+receipt, observing=True)
    assert java_server.JAVA_PRESENCE.fullmatch('[08:14:00] [Server thread/INFO]: Alice joined the game')
    assert not java_server.JAVA_PRESENCE.fullmatch('[08:14:00] [Server thread/INFO]: <Bob> Alice joined the game')
    # Exercise the relocated implementations through the owner-staged SDK.
    from lifecycle.runtime_api import native_module
    events = native_module('Java/Events.py')
    transport = native_module('Bedrock/Transport.py')
    mailbox, requests, queued = events.decode_mailbox('{requests:[[I;1,2,3,4]],events:[{type:"custom"}]}')
    assert requests == [[1,2,3,4]] and queued == [{'type':'custom'}]
    for malformed in ('[]','{requests:[[I;1,2]],events:[]}', '{events:[1]}', '{events:[],events:[]}', '{events:[{x:1e999}]}'):
        with pytest.raises(ValueError): events.decode_mailbox(malformed)
    assert events.construction_requests(prefix+'Storage cinterforge:construction has the following contents: [[I;1,2,3,4]]') == [(1,2,3,4)]
    assert events.construction_requests(prefix+'<Alice> Storage cinterforge:construction has the following contents: []') is None
    names = {}; server = Mock(); batch = Mock(return_value=[position])
    event = {'player_uuid':[0,0,0,1]}
    assert events.observe_player(server,names,event,batch=batch,position_needed=True) == ('Alice',(1.,64.,-2.))
    assert events.observe_player(server,names,event,batch=batch) == ('Alice',None)
    assert batch.call_count == 1 and server.npc_observing is False
    with pytest.raises(ValueError): events.observe_player(server,names,{'player_uuid':[True,0,0,0]},batch=batch)
    # Bedrock partial UTF-8 line, spoofed chat, stale nonce and receipt correlation.
    marker='CINTERFORGE_NPC_RECEIPT'; nonce='private'; record={'nonce':nonce,'token':'current','status':'ok'}
    line=('[Scripting] '+marker+':'+json.dumps(record)+'\n').encode()
    log=tmp_path/'content.log'
    log.write_bytes(b'<Alice> '+line + line.replace(b'private',b'expired') + line[:-1])
    records, offset = transport.read_events(log,0,marker,nonce)
    assert records == [] and offset == log.stat().st_size-len(line)+1
    with log.open('ab') as stream: stream.write(b'\n')
    assert transport.read_events(log,offset,marker,nonce) == ([record],log.stat().st_size)
    assert transport.wait_receipt(log,offset,marker,nonce,'current',timeout=.1) == record
    # Actual native stdout and latest.log prefixes from the installed server.
    payload='[Scripting] '+marker+':'+json.dumps(record)
    for envelope in ('[15:01:48 WARNING]: ', '[15:01:48] [Server/WARNING]: ', '[15:01:48] [Main/WARNING]: '):
        assert transport.decode_event(envelope+payload,marker,nonce)==record
        assert transport.decode_event(envelope+'<Alice> '+payload,marker,nonce) is None
    # Drive the actual host adapter with a native console receipt producer.
    from lifecycle.npc_ui import BedrockNpcAdapter
    manager=Mock(); manager._log_path.return_value=log
    adapter=BedrockNpcAdapter(manager,None)
    sent=[]
    def native_reply(command):
        _,channel,body=command.split(' ',2); request=json.loads(body)
        sent.append(channel)
        response={'nonce':request['nonce'],'token':request['_receipt'],'action':channel,'status':'ok'}
        if channel.endswith('_people'): response.update(status='failed',error='invalid catalog')
        with log.open('a') as stream:
            stream.write('[15:01:48 WARNING]: [Scripting] CINTERFORGE_NPC_COMMAND_RECEIPT:'+json.dumps(response)+'\n')
    manager.console_command.side_effect=native_reply
    adapter.send('config',{'story':'STORY-Test','people':[]})
    adapter.send('ready',{'volume_count':0})
    adapter.scoreboard_operation({'ScoreboardOperation':'Show','Arguments':{}})
    assert sent==['cinter:npc_ui_config','cinter:npc_ui_ready','cinter:npc_ui_scoreboard']
    with pytest.raises(RuntimeError,match='people rejected: invalid catalog'):
        adapter.send('people',{'people':['cinter']})
    # Native Place evidence must resolve against authored coordinates, not merely
    # the claimed ID. Feed the actual log reader and actual SDK bounds resolver.
    from lifecycle.npc_ui import bedrock_poll_npcs
    from data.world_authoring import bind_design
    from data.craftu_construct import canonical_lobby
    host=Mock();host.adapter.nonce=nonce;host.world=tmp_path/'SpatialWorld'
    host.project=canonical_lobby(driver.REPO,driver.BUILDS)
    bind_design(host.world,host.project.name,[100,64,200])
    event={'kind':'event','type':'place_enter','player':'Alice','place':'lobby','position':[100.5,64,200.5],'dimension':'minecraft:overworld','nonce':nonce}
    offset=log.stat().st_size
    with log.open('a') as stream:
        for row in (event,{**event,'position':[100.5,64,209.5]}):
            stream.write('[Scripting] CINTERFORGE_NPC_REQUEST:'+json.dumps(row)+'\n')
    assert bedrock_poll_npcs(host,log,offset)==log.stat().st_size
    host.place_enter.assert_called_once_with('Alice','lobby')
    host.adapter.error.assert_not_called()
    # Missing receipts fail closed for Story operations; the host must not
    # treat a successful console write as a successful native action.
    from unittest.mock import patch
    manager.console_command.side_effect=None
    with patch.object(transport,'wait_receipt',side_effect=RuntimeError('receipt timed out')):
        with pytest.raises(RuntimeError,match='config was not acknowledged'):
            adapter.send('config',{'story':'STORY-Test','people':[]})
    assert transport.encode_event('cinter:npc_ui_show',{'text':'x\ny','nonce':'forged'},nonce).endswith('{"text":"x\\ny","nonce":"private"}')
    with pytest.raises(ValueError): transport.encode_event('cinter:npc_ui_show',{'text':'a'*2048},nonce)
    # An obsolete pending file must not gate initialization or cause replay
    # of its contents. Normal initial inventory validation is still required.
    from lifecycle.npc_ui import LiveNpcSession
    snapshot={'candidate':'fixture','native':{'model':'initial'},'inventory':['gold-coin'],'inventory_counts':{'gold-coin':2}}
    worker=Mock();worker.request.side_effect=lambda op,payload:snapshot
    state_path=tmp_path/'Initial.json'
    pending=state_path.with_suffix('.pending.json')
    pending.write_text('obsolete journal is not executable state')
    apply=Mock(side_effect=RuntimeError('Native item is not registered: cinter:gold_coin'))
    with pytest.raises(RuntimeError,match='Native item is not registered: cinter:gold_coin'):
        LiveNpcSession(None,worker,state_path,apply,Mock(),edition='bedrock')
    assert not state_path.exists()
    apply.assert_called_once_with([{'entity_id':'gold-coin','before':0,'after':2}])
    assert pending.read_text()=='obsolete journal is not executable state'
    # A separate explicit initialization, after the native defect is fixed.
    apply.reset_mock(side_effect=True)
    LiveNpcSession(None,worker,state_path,apply,Mock(),edition='bedrock')
    apply.assert_called_once_with([{'entity_id':'gold-coin','before':0,'after':2}])
    assert json.loads(state_path.read_text())==snapshot



def test_java_lan_listener_fallback_and_send(tmp_path, monkeypatch, capsys):
    from data import java_server
    from threading import Event
    props = tmp_path/'server.properties'
    props.write_text('server-ip=\nserver-port=25576\nonline-mode=true\n')
    ready = ['[08:14:00] [Server thread/INFO]: Done (1s)! For help, type "help"']
    assert java_server.lan_listener(ready, props) == ('*',25576)
    assert java_server.lan_listener(['Starting Minecraft server on 192.0.2.1:25565',*ready], props) == ('192.0.2.1',25565)
    props.write_text('server-ip=127.0.0.1\nserver-port=25576\n')
    assert java_server.lan_listener(ready, props) == ('127.0.0.1',25576)
    sock = Mock(); sock.__enter__ = Mock(return_value=sock); sock.__exit__ = Mock(return_value=False)
    factory = Mock(return_value=sock); monkeypatch.setattr(java_server.socket,'socket',factory)
    java_server.announce_lan('Lobby','127.0.0.1',25576,Event())
    factory.assert_not_called()
    stopped = Event(); sock.getsockname.return_value = ('192.0.2.1',12345)
    sock.send.side_effect = lambda packet: stopped.set()
    java_server.announce_lan('Lobby','*',25576,stopped)
    sock.connect.assert_called_once_with(java_server.LAN_GROUP)
    sock.send.assert_called_once_with(b'[MOTD]Lobby[/MOTD][AD]25576[/AD]')
    assert 'Java LAN announcement active: 192.0.2.1:25576' in capsys.readouterr().out


def test_sdk_shared_context_and_failed_reload(tmp_path):
    from lifecycle.story_sessions import StoryEventWorker
    pytest.importorskip('py_mini_racer')
    data = tmp_path/'Source/JavaScript'; data.mkdir(parents=True)
    script = data/'CinterMinecraftAPI.js'
    (data/'Helper.js').write_text('var Helper = { Say: function() { CinterMinecraftAPI.RunCommand("say hello"); } };')
    script.write_text('CinterMinecraftAPI.PlayerJoin = function(Event) { Helper.Say(); };')
    worker = StoryEventWorker(tmp_path)
    try:
        event = {'type':'player_join','player':'Alice','edition':'java','story':'test'}
        assert len(worker.view()['event_handlers'])==11
        assert worker.request('event',event)==['say hello']
        old = worker.revision
        script.write_text('var = invalid')
        with pytest.raises(RuntimeError): worker.request('reload',{})
        assert worker.revision==old
        assert worker.request('event',event)==['say hello']
        script.write_text('CinterMinecraftAPI.PlayerJoin = function(Event) { CinterMinecraftAPI.RunCommand("say updated"); };')
        assert worker.request('reload',{})['changed']
        assert worker.request('event',event)==['say updated']
    finally:
        worker.close()


def test_sdk_dispatch_and_script_scope(tmp_path, monkeypatch):
    import shutil, subprocess
    from lifecycle.story_sessions import sdk_bootstrap, sdk_sources
    # A standalone test Story must have the same collection SDK as an installed one.
    from lifecycle.runtime_sdk import distribution
    shutil.copytree(distribution(driver.BUILDS), tmp_path/'RuntimeSDK')
    tmp_path = tmp_path/'STORY-Dispatch'
    (tmp_path/'Source/JavaScript/Sub').mkdir(parents=True)
    (tmp_path/'Data/Website').mkdir(parents=True)
    for name in ['Source/JavaScript/A.js','Source/JavaScript/Sub/B.js','Data/Website/NotGameplay.js','Source/JavaScript/._ignore.js','Source/Other.js']:
        (tmp_path/name).write_text('// fixture')
    assert list(sdk_sources(tmp_path))==['Source/JavaScript/A.js','Source/JavaScript/Sub/B.js']
    legacy = tmp_path/'Data/A.js'
    legacy.write_text('// legacy script')
    with pytest.raises(ValueError,match='Source/JavaScript'):
        sdk_sources(tmp_path)
    legacy.unlink()
    event={'type':'player_talk','direction':'PlayerToCharacter','player':'Alice','text':'hi'}
    routed=describe_sdk_event(tmp_path,event)
    assert routed['Event']['Type']=='PlayerTalk' and routed['Event']['Player']=='Alice'
    assert routed['Routes']==[['CinterMinecraftAPI','PlayerTalk'],['CinterForgeConversation','OnPlayerSpoke']]
    assert describe_sdk_event(tmp_path,{**event,'direction':'CharacterToPlayer'})['Routes'][-1]==['CinterForgeConversation','OnCharacterSpoke']
    for phase,handler in [('Started','OnStarted'),('Selected','OnItemSelected'),('Completed','OnCompleted'),('Cancelled','OnCancelled')]:
        assert describe_sdk_event(tmp_path,{'type':'player_trade','phase':phase})['Routes']==[['CinterMinecraftAPI','PlayerTrade'],['CinterForgeTrade',handler]]
    node=shutil.which('node')
    if not node: pytest.skip('JavaScript test runner unavailable')
    script=sdk_bootstrap(tmp_path)+"""
    var Helper = { Talk: function(Event) { CinterMinecraftAPI.RunCommand('say '+Event.Text); } };
    CinterMinecraftAPI.PlayerTalk = function(Event) { Helper.Talk(Event); };
    CinterForgeConversation.OnPlayerSpoke = function(Event) { CinterMinecraftAPI.RunCommand('say score '+CinterForgePlayer.GetScore(Event.Player)); };
    """+ 'console.log(__CinterForgeDispatch('+json.dumps(event)+',{Score:4,Inventory:{}}));'
    assert json.loads(subprocess.check_output([node,'-e',script],text=True))==['say hi','say score 4']
    # Every native event admitted by the host has an SDK route, and every
    # required callback is validated before a context is installed.
    from lifecycle.story_sessions import STORY_EVENTS
    probe=(sdk_bootstrap(tmp_path)+'\nconsole.log(JSON.stringify('+json.dumps(sorted(STORY_EVENTS))+
        '.map(function(kind){return __CinterForgeDescribeEvent({type:kind}).Routes.length;})));')
    assert all(json.loads(subprocess.check_output([node,'-e',probe],text=True)))
    assert len(json.loads(subprocess.check_output([node,'-e',sdk_bootstrap(tmp_path)+
        '\nconsole.log(__CinterForgeValidateSDK());'],text=True)))==11
    for invalid in ['unknown','constructor','__proto__']:
        with pytest.raises(subprocess.CalledProcessError):describe_sdk_event(tmp_path,{'type':invalid})
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.check_output([node,'-e',sdk_bootstrap(tmp_path)+
            '\nCinterForgeCamera.OnView=null; __CinterForgeValidateSDK();'],text=True)

    # Test the real portable worker's host protocol separately from V8 itself.
    # The real JavaScript routing is exercised above in Node; this mock checks
    # admission, context ownership and reload failures even without MiniRacer.
    import sys
    from types import SimpleNamespace
    from lifecycle.story_sessions import StoryEventWorker
    engines=[]
    def create_engine():
        engine=Mock(); context=Mock()
        engine.__enter__=Mock(return_value=context)
        engine.__exit__=Mock(return_value=False)
        def evaluate(expression, *, timeout_sec):
            assert timeout_sec==2
            if expression.startswith('typeof CinterMinecraftAPI.'):
                return True
            if expression=='__CinterForgeValidateSDK()':
                return '["PlayerJoin"]'
            if expression.startswith('__CinterForgeDispatch('):
                return '["say hello"]'
            if 'INVALID FIXTURE' in expression:
                raise ValueError('invalid source fixture')
        context.eval.side_effect=evaluate
        engines.append((engine, context))
        return engine
    monkeypatch.setitem(sys.modules,'py_mini_racer',SimpleNamespace(mini_racer=create_engine))
    worker=StoryEventWorker(tmp_path)
    try:
        before=worker.revision
        assert worker.request('reload',{})=={'revision':before,'changed':False}
        assert len(engines)==1
        join={'type':'player_join','player':'Alice','edition':'java'}
        assert worker.request('event',join)==['say hello']
        calls=engines[0][1].eval.call_count
        for invalid in ({'type':'constructor'}, {**join,'text':'x'*65537}):
            with pytest.raises(ValueError): worker.request('event',invalid)
        with pytest.raises(ValueError): worker.request('native-event',join)
        assert engines[0][1].eval.call_count==calls
        source=tmp_path/'Source/JavaScript/A.js'
        source.write_text('// INVALID FIXTURE')
        with pytest.raises(RuntimeError,match='invalid source fixture'): worker.request('reload',{})
        assert worker.revision==before
        engines[1][0].__exit__.assert_called_once()
        engines[0][0].__exit__.assert_not_called()
        assert worker.request('event',join)==['say hello']
        source.write_text('// valid replacement fixture')
        assert worker.request('reload',{})['changed']
        assert worker.revision!=before
        engines[0][0].__exit__.assert_called_once()
    finally:
        worker.close()
    engines[-1][0].__exit__.assert_called_once()


def test_sdk_scoreboard_and_lobby_hud(monkeypatch, tmp_path):
    import shutil, subprocess
    from pathlib import Path
    from lifecycle.story_sessions import sdk_bootstrap, sdk_sources, shared_sdk_root
    from lifecycle.npc_ui import NativeNpcHost, JavaNpcAdapter
    node=shutil.which('node')
    if not node: pytest.skip('JavaScript test runner unavailable')
    from data.craftu_construct import canonical_lobby
    project=canonical_lobby(driver.REPO, driver.BUILDS)
    shadow=tmp_path/'RuntimeSDK'; shadow.mkdir(); (shadow/'Manifest.json').write_text('{}')
    assert shared_sdk_root(tmp_path/'STORY-Test') == shared_sdk_root(project)
    assert sdk_bootstrap(tmp_path/'STORY-Test') == sdk_bootstrap(project)
    scripts=sdk_bootstrap(project)+'\n'+'\n'.join(sdk_sources(project).values())+'\n'
    def invoke(payload, extra='', snapshot=None):
        expression='__CinterForgeDispatch('+json.dumps(payload)+','+json.dumps(snapshot)+',null)'
        return json.loads(subprocess.check_output([node,'-e',scripts+extra+'\nconsole.log('+expression+');'],text=True))
    payload={'type':'scoreboard_refresh','edition':'java','story':project.name,'player':None,'reason':'Reload','players':[{'Player':'Alice','Score':4},{'Player':'Bob','Score':2}]}
    baseline=json.loads(subprocess.check_output([node,'-e',sdk_bootstrap(project)+'\nconsole.log(__CinterForgeDispatch('+json.dumps(payload)+',null));'],text=True))
    assert baseline==[]
    commands=invoke(payload)
    assert commands[0]=='scoreboard players reset * cf_hud'
    assert 'scoreboard objectives modify cf_hud displayname {"text":"THE LOBBY","color":"gold","bold":true}' in commands
    assert 'scoreboard players set cf.hud.01 cf_hud 1000015' in commands
    assert 'scoreboard players display numberformat cf.hud.02 cf_hud blank' in commands
    assert 'scoreboard players display numberformat cf.hud.05 cf_hud fixed {"text":"1 Coin","color":"gold"}' in commands
    assert 'scoreboard players set Alice cf_hud 4' in commands
    assert 'scoreboard players set Bob cf_hud 2' in commands
    assert commands[-1]=='scoreboard objectives setdisplay sidebar cf_hud'
    assert not any('cf_story' in cmd for cmd in commands)
    bedrock=invoke({**payload,'edition':'bedrock'})
    assert bedrock[0]=={'ScoreboardOperation':'Clear','Arguments':{}}
    assert bedrock[1]['Arguments']['Text']=='§r§6§lTHE LOBBY'
    assert bedrock[6]['Arguments']['Value']=='§r§61 Coin'
    assert bedrock[-3:]==[
        {'ScoreboardOperation':'SetPlayerScore','Arguments':{'Player':'Alice','Score':4}},
        {'ScoreboardOperation':'SetPlayerScore','Arguments':{'Player':'Bob','Score':2}},
        {'ScoreboardOperation':'Show','Arguments':{}}]
    assert invoke({'type':'player_join','player':'Alice Xbox','edition':'bedrock'},snapshot={'Score':3,'Inventory':{}})==[{'ScoreboardOperation':'SetPlayerScore','Arguments':{'Player':'Alice Xbox','Score':3}}]
    assert invoke({'type':'score_changed','player':'Alice Xbox','edition':'bedrock','score':5})==[{'ScoreboardOperation':'SetPlayerScore','Arguments':{'Player':'Alice Xbox','Score':5}}]
    assert invoke({'type':'player_leave','player':'Alice Xbox','edition':'bedrock'})==[{'ScoreboardOperation':'RemovePlayerScore','Arguments':{'Player':'Alice Xbox'}}]
    from lifecycle.npc_ui import BedrockNpcAdapter
    bedrock_adapter=BedrockNpcAdapter(Mock(),Path('.'))
    bedrock_adapter.send=Mock()
    host=NativeNpcHost.__new__(NativeNpcHost);host.edition='bedrock';host.adapter=bedrock_adapter
    host.send_commands(host.translated_commands(bedrock))
    assert bedrock_adapter.send.call_count==len(bedrock)
    bedrock_adapter.send.assert_called_with('scoreboard',bedrock[-1])
    bedrock_adapter.reset_scoreboard();bedrock_adapter.send.assert_called_with('scoreboard_reset',{})
    with pytest.raises(ValueError):host.translated_commands([{'ScoreboardOperation':'SetPlayerScore','Arguments':{'Player':'@a','Score':1}}])
    assert invoke({'type':'player_join','player':'Alice','edition':'java'},snapshot={'Score':3,'Inventory':{}})==['scoreboard players set Alice cf_hud 3']
    assert invoke({'type':'score_changed','player':'Alice','edition':'java','score':5})==['scoreboard players set Alice cf_hud 5']
    assert invoke({'type':'player_leave','player':'Bob','edition':'java'})==['scoreboard players reset Bob cf_hud']
    all_rows=invoke(payload, 'CinterForgeScoreboard.OnRefresh=function(Event){for(var Row=1;Row<=15;Row++) CinterForgeScoreboard.SetLine(Row,{text:"Row",color:"#55ff55"},Row); CinterForgeScoreboard.RemoveLine(3); CinterForgeScoreboard.Hide();};')
    assert len(all_rows)==47 and all_rows[-2:]==['scoreboard players reset cf.hud.03 cf_hud','scoreboard objectives setdisplay sidebar']
    for extra in [
        'CinterForgeScoreboard.OnRefresh=function(Event){CinterForgeScoreboard.SetLine(16,"Invalid");};',
        'CinterForgeScoreboard.OnRefresh=function(Event){for(var i=0;i<33;i++) CinterMinecraftAPI.RunCommand("say x");};',
        'CinterForgeScoreboard.OnRefresh=function(Event){CinterForgeScoreboard.SetPlayerScore("@a",5);};',
    ]:
        with pytest.raises(subprocess.CalledProcessError):invoke(payload,extra)
    assert invoke({**payload,'edition':'bedrock'},'CinterForgeScoreboard.OnRefresh=function(Event){CinterForgeScoreboard.Show();};')==[{'ScoreboardOperation':'Show','Arguments':{}}]
    # Execute the actual native renderer against the Script API's scoreboard contract.
    native=driver.REPO.parent/'CinterForgeServer/ServerSDK/Bedrock/Packs/bedrock_status_bridge/scripts/Scoreboard.js'
    fixture = """
const objectives=new Map(), jobs=[]; let displayed;
const board={getObjective:id=>objectives.get(id),getObjectiveAtDisplaySlot:()=>displayed?{objective:displayed}:undefined,
addObjective:(id,displayName)=>{const scores=new Map();const obj={id,displayName,scores,setScore:(name,rank)=>scores.set(name,rank),removeParticipant:name=>scores.delete(name)};objectives.set(id,obj);return obj;},
removeObjective:id=>objectives.delete(id),setObjectiveAtDisplaySlot:(slot,options)=>{displayed=options.objective;},clearObjectiveAtDisplaySlot:()=>{displayed=undefined;}};
const story=board.addObjective('cf_story','Story Score');story.setScore('Alice Xbox',3);displayed=story;
const renderer=createScoreboardRenderer(()=>board,{run:fn=>jobs.push(fn)},'Sidebar','Descending');
const flush=()=>{while(jobs.length)jobs.shift()();};
const assert=(ok)=>{if(!ok)throw Error('native scoreboard fixture failed');};
renderer.reset();flush();assert(displayed===story);
for(const op of OPERATIONS)renderer.apply(op.ScoreboardOperation,op.Arguments);flush();
const hud=()=>board.getObjective('cf_hud');
assert(displayed===hud() && hud().displayName.includes('THE LOBBY'));
assert(hud().scores.size===10 && [...hud().scores.keys()].some(k=>k.includes('Popcorn')&&k.includes('1 Coin')));
assert([...hud().scores.keys()].some(k=>k.includes('Alice')&&k.includes('4')));
renderer.apply('SetPlayerScore',{Player:'Alice',Score:5});flush();
assert([...hud().scores.keys()].some(k=>k.includes('Alice')&&k.includes('5')) && ![...hud().scores.keys()].some(k=>k.includes('Alice')&&k.includes('4')));
renderer.apply('RemovePlayerScore',{Player:'Bob'});flush();assert(hud().scores.size===9);
renderer.apply('SetLine',{Row:5,Text:'Popcorn',Value:'2 Coins'});flush();assert([...hud().scores.keys()].some(k=>k.includes('2 Coins')) && ![...hud().scores.keys()].some(k=>k.includes('1 Coin')&&k.includes('Popcorn')));
renderer.reset();flush();assert(displayed===story && !hud() && story.scores.get('Alice Xbox')===3);
let receipt;renderer.apply('Show',{},error=>{receipt=error===null?'ok':'failed';});assert(receipt===undefined);flush();assert(receipt==='ok');
"""
    subprocess.check_call([node,'-e',native.read_text().replace('export function','function')+'\nconst OPERATIONS='+json.dumps(bedrock)+';\n'+fixture])
    # Existing score projection never displaces an authored HUD.
    server=Mock();monkeypatch.setattr('lifecycle.npc_ui.java_npc_batch',Mock())
    adapter=JavaNpcAdapter(server,Path('.'))
    assert not any('setdisplay' in cmd for call in __import__('lifecycle.npc_ui',fromlist=['java_npc_batch']).java_npc_batch.call_args_list for cmd in call.args[1])
    adapter.project_state('Alice',{'score':5})
    server.send.assert_called_once_with('scoreboard players set Alice cf_story 5')
    # Host reload renders active committed public scores, not private inventory.
    host=NativeNpcHost.__new__(NativeNpcHost);host.active_players={'Bob','Alice'}
    host.event_payload=lambda kind,player,fields:{'_snapshot':{'Score':4 if player=='Alice' else 2,'Inventory':{'secret':1}}}
    host.emit=Mock();host.refresh_scoreboard('Reload')
    host.emit.assert_called_once_with('scoreboard_refresh',reason='Reload',players=[{'Player':'Alice','Score':4},{'Player':'Bob','Score':2}])
    host.edition='java';host.adapter=Mock();host.sdk_worker=Mock();host.sdk_worker.return_value.request.return_value={'changed':True,'revision':'a'*64}
    host.dialog_views={};host.refresh_scoreboard=Mock();host.reload_api();host.refresh_scoreboard.assert_called_once_with('Reload')
    host.adapter.server.send.assert_called_once_with('tellraw @a {"text":"CinterForge API Updated","color":"green"}')


def test_sdk_live_reload_preserves_native_owner(tmp_path, monkeypatch):
    control,manager,world=owner(tmp_path,monkeypatch)
    project=tmp_path/'STORY-Test';project.mkdir()
    (world/'CinterForge').mkdir()
    (world/'CinterForge/WorldDesign.json').write_text(json.dumps({'story_id':project.name}))
    manager._world_settings.return_value={'management_story_projects':{control.selected:str(project)}}
    control.java_key=control.selected
    control.java_status=Mock(return_value='running')
    control.java=Mock();control.java.poll.return_value=None
    control.java_log=tmp_path/'Java.log';control.java_log.touch()
    def ack(command):
        request=command.decode().split()[1]
        with control.java_log.open('a') as log: log.write('[CraftMaster Java] CINTER_JAVA_API_RELOAD '+request+' OK '+'a'*64+'\n')
    control.java.stdin.write.side_effect=ack
    result=control.reload_story_api({'world':control.selected,'project':str(project)})
    assert result['updated'] and result['message']=='CinterForge API Updated'
    control.java.terminate.assert_not_called()
    control.java.stdin.write.reset_mock()
    assert not control.reload_story_api({'world':'other','project':str(project)})['updated']
    control.java.stdin.write.assert_not_called()


def test_generic_dialog_binding_and_dialogue_runtime_path(tmp_path,monkeypatch):
    from pathlib import Path
    from lifecycle.npc_ui import bind_dialog, java_dialog_event, dialog_service
    from lifecycle.story_sessions import LiveStoryWorker, regular
    # Source-level bitmap projection test. Simulate the authored font's native
    # advance/ink contract to reconstruct every pixel; this is not client UI acceptance.
    import base64
    from PIL import Image
    from lifecycle.story_sessions import arcade_bitmap
    from lifecycle.runtime_api import native_module
    renderer=native_module('Java/Dialogs.py')
    pack=driver.REPO/'RuntimeSDK/Java/java_object_resources/assets/cinterforge'
    font=json.loads((pack/'font/dialog_pixels.json').read_text())
    atlas=Image.open(pack/'textures/font/dialog_pixels.png').convert('RGBA')
    glyphs={char:(x,y*9) for y,row in enumerate(font['providers'][0]['chars']) for x,char in enumerate(row) if char!='\0'}
    advances=font['providers'][1]['advances']
    catalog='\n'.join('Title '+str(i) for i in range(20))
    first=arcade_bitmap(catalog,mode='menu')
    frame=arcade_bitmap(catalog,page=2)
    assert first['page']==1 and frame['page']==2 and first['pages']==frame['pages']==2
    assert first['pixels']!=frame['pixels']
    for frame in (first,frame,arcade_bitmap('\n'.join(['The quick brown fox jumps over the dog.']*12))):
        body=renderer.bitmap_message(frame)
        assert len(json.dumps(body,ensure_ascii=False,separators=(',',':')).encode())<65536
        width,height=frame['width'],frame['height']
        actual=bytearray([255])*(width*height); x=top=0
        # FocusableTextWidget subtracts 4px of padding from both sides.
        # Minecraft checks every intermediate glyph advance while wrapping.
        # The prior width+2 allowed only width-6 and split bitmap color layers.
        available=body['width']-8
        assert available>=width+1
        previous_would_wrap=False
        for part in body['contents']['extra']:
            if part['text']=='\n':
                assert x==width;x=0;top+=9;continue
            color=frame['palette'].index(part['color'])
            for char in part['text']:
                if char in advances:
                    x+=advances[char]
                    assert 0<=x<=available
                    previous_would_wrap |= x>width-6
                    continue
                gx,gy=glyphs[char]
                assert 0<=x<width
                for y in range(9):
                    if atlas.getpixel((gx,gy+y))[3]:actual[(top+y)*width+x]=color
                x+=2
                assert x<=available
                previous_would_wrap |= x>width-6
        assert previous_would_wrap
        assert x==width and top+9==height
        assert bytes(actual)==base64.b64decode(frame['pixels'])
    with pytest.raises(ValueError):renderer.bitmap_message({**frame,'pixels':'AAAA'})
    # The physical screen has no plain-message width ceiling. Each 9-pixel
    # band is projected independently to avoid text-display 10px line spacing.
    large=arcade_bitmap(catalog,mode='menu',resolution=1024)
    assert (large['width'],large['height'])==(1024,1024)
    source=base64.b64decode(large['pixels'])
    assert len(source)==1024*1024
    strips=list(renderer.bitmap_screen_strips(large))
    assert len(strips)==114
    actual=bytearray([255])*(1024*1026)
    for i,strip in enumerate(strips):
        x=0
        assert strip['font']=='cinterforge:dialog_pixels'
        for part in strip['extra']:
            color=large['palette'].index(part['color'])
            for char in part['text']:
                if char in advances:x+=advances[char];assert 0<=x<=1025;continue
                gx,gy=glyphs[char]
                assert 0<=x<1024
                for y in range(9):
                    if atlas.getpixel((gx,gy+y))[3]:actual[(i*9+y)*1024+x]=color
                x+=2
            assert x==1024
    assert bytes(actual[:len(source)])==source
    assert actual[len(source):]==source[-1024:]*2
    from lifecycle.npc_ui import JavaNpcAdapter
    adapter=JavaNpcAdapter.__new__(JavaNpcAdapter)
    adapter.data=driver.REPO/'data';adapter.server=Mock()
    # Capture the real commands from the adapter (not native entity acceptance).
    from lifecycle import npc_ui
    with monkeypatch.context() as m:
        batch=Mock();m.setattr(npc_ui,'java_npc_batch',batch)
        adapter.arcade_screen('workstation',{'anchor':[-6,0,5],'facing':'south'},[100,64,200],large)
        commands=batch.call_args.args[1]
        assert len(commands)==228
        assert len(set(commands[::2]))==114
        assert all('minecraft:text_display' in c for c in commands)
        assert all('line_width:1030' in c for c in commands[1::2])
        assert max(len(c.encode('utf-8')) for c in commands)<65536
        assert not any('kill ' in c or ' tp ' in c for c in commands)
        adapter.verified=Mock(return_value=True)
        adapter.server.chat_ready=True;adapter.server.chat_epoch=42
        adapter.arcade_chat_focus('Carol',True,'workstation')
        assert batch.call_args.args[1]==['tag Carol add cinterforge.arcade_focus.workstation','scoreboard players set Carol cf_arcade_chat 42']
        adapter.arcade_chat_focus('Carol',False,'workstation')
        assert batch.call_args.args[1]==['scoreboard players reset Carol cf_arcade_chat','tag Carol remove cinterforge.arcade_focus.workstation']

    dialogs = dialog_service()
    checked_dialog_inputs = dialogs.checked_dialog_inputs
    from data.craftu_construct import canonical_lobby
    project=canonical_lobby(driver.REPO, driver.BUILDS)
    from data.story_paths import authored_member
    definitions=dialogs.dialog_sources(project, regular=regular, folder=authored_member(project / "Source", "Dialogs"))
    assert set(definitions)=={'Source/Dialogs/talk.json','Source/Dialogs/trade.json'}
    for invalid in ('../talk', '/talk', 'talk.json', 'a/../talk'):
        with pytest.raises(ValueError): dialogs.dialog_path(invalid)
    bad=tmp_path/'Source/Dialogs'; bad.mkdir(parents=True)
    (bad/'invalid.json').write_text('{"title":"Invalid","type":"unknown"}')
    with pytest.raises(ValueError): dialogs.dialog_sources(tmp_path, regular=regular)
    source=json.loads(definitions['Source/Dialogs/talk.json'])
    dialog,tokens=bind_dialog(source,{'Name':'Cinter','Description':'Hello','Reply':'Player \"text\" ${Name}'})
    assert dialog['body'][1]['contents']['text']=='Player \"text\" ${Name}'
    assert source['actions'][0]['action']['id']=='cinterforge:npc/talk'
    assert len(tokens)==3 and len(set(tokens))==3
    token=next(k for k,v in tokens.items() if v['action']=='cinterforge:npc/talk')
    line='[CINTER_DIALOG] '+json.dumps('Received custom click action cinterforge:dialog/'+token+' with payload {message:"hello"}')
    # Exercise the production Log4j configuration before the parser: a
    # valid SDK click must survive the same evidence filter as a legacy NPC.
    import re
    import xml.etree.ElementTree as ET
    from data.java_server import dialog_logging
    dialog_logging(tmp_path)
    config=ET.parse(tmp_path/'CinterForge-log4j2.xml')
    evidence=config.find("./Appenders/Console[@name='Dialog']/RegexFilter")
    assert evidence is not None and evidence.get('onMatch')=='ACCEPT' and evidence.get('onMismatch')=='DENY'
    pattern=re.compile(evidence.get('regex'))
    for definition in definitions.values():
        _,clicks=bind_dialog(json.loads(definition),{'Name':'Cinter','Description':'Hello','Reply':'Hello','Balance':2,'PopcornPrice':1,'NovelPrice':1})
        for click in clicks:
            assert pattern.fullmatch('Received custom click action cinterforge:dialog/'+click+' with payload null')
    assert pattern.fullmatch('Received custom click action cinterforge:npc/'+'a'*32+' with payload {}')
    assert not pattern.fullmatch('Received custom click action other:dialog/'+'a'*32+' with payload {}')
    assert not pattern.fullmatch('Received custom click action cinterforge:dialog/invalid with payload {}')
    assert pattern.fullmatch(json.loads(line.removeprefix('[CINTER_DIALOG] ')))
    result=java_dialog_event(line)
    assert result=={'type':'sdk_dialog_response','ticket':token,'inputs':{'message':'hello'}}
    assert checked_dialog_inputs(tokens[token]['inputs'],result['inputs'])=={'message':'hello'}
    with pytest.raises(ValueError):checked_dialog_inputs(tokens[token]['inputs'],{'message':'hello','item':'other'})
    with pytest.raises(ValueError):checked_dialog_inputs(tokens[token]['inputs'],{'message':'a'*161})
    exit_token=next(k for k,v in tokens.items() if v['exit'])
    assert java_dialog_event('[CINTER_DIALOG] '+json.dumps('Received custom click action cinterforge:dialog/'+exit_token+' with payload null'))['inputs']=={}
    for event,handler in [('dialog_open','OnOpen'),('dialog_close','OnClose'),('dialog_action','OnAction'),('dialog_submit','OnSubmit'),('dialog_cancel','OnCancel')]:
        routed=describe_sdk_event(project,{'type':event,'player':'Alice','dialog':'talk'})
        assert routed['Routes']==[['CinterForgeDialog',handler]] and routed['Event']['Dialog']=='talk'
    # All five controls: text, multiline, boolean, selection, range (including
    # typed payload validation). Validate native static data is never substituted.
    generic={'type':'minecraft:multi_action','title':'Control gallery','inputs':[
        {'type':'minecraft:text','key':'text','label':'Text'},
        {'type':'minecraft:text','key':'lines','label':'Lines','multiline':{'max_lines':4}},
        {'type':'minecraft:boolean','key':'flag','label':'Flag'},
        {'type':'minecraft:single_option','key':'choice','label':'Choice','options':['a','b']},
        {'type':'minecraft:number_range','key':'number','label':'Number','start':0,'end':10,'step':2}],
        'actions':[{'label':'${Caption}','action':{'type':'minecraft:dynamic/custom','id':'example:save','additions':{'fixed':'${Caption}'}}}]}
    rendered,bindings=bind_dialog(generic,{'Caption':'Send'})
    entry=next(iter(bindings.values()));assert rendered['actions'][0]['label']=='Send' and entry['data']=={'fixed':'${Caption}'}
    assert checked_dialog_inputs(entry['inputs'],{'text':'Hi','lines':'A\nB','flag':1,'choice':'b','number':4.0})['flag'] is True
    with pytest.raises(ValueError):checked_dialog_inputs(entry['inputs'],{'text':'Hi','lines':'A','flag':1,'choice':'c','number':3.0})
    monkeypatch.syspath_prepend(str(driver.REPO.parent/'CinterForgeServer'))
    import cf.ifserver.engine.story_session as story
    product=Mock(); session=Mock()
    monkeypatch.setattr(story,'StoryProduct',product);monkeypatch.setattr(story,'StorySession',session)
    LiveStoryWorker(project,tmp_path/'Tools',tmp_path/'Product','identity','player','session')
    assert session.call_args.kwargs['dialogue_runtime']==tmp_path/'Tools/Dialogue'


def test_character_sdk_and_dialog_navigation(tmp_path):
    from lifecycle import npc_ui
    from lifecycle.story_sessions import sdk_bootstrap
    import shutil, subprocess
    from data.craftu_construct import canonical_lobby
    project=canonical_lobby(driver.REPO, driver.BUILDS)
    members=npc_ui.java_event_members(project)
    base='data/cinterforge/function/events/'
    assert b'NoAI:1b' in members[base+'characters.mcfunction']
    assert b'run tp @s' not in members[base+'lobby_vendor_guard.mcfunction']
    assert b'character_approach' in members[base+'character/cinter/approach.mcfunction']
    assert b'character_depart' in members[base+'character/cinter/depart.mcfunction']
    assert b'character_idle' in members[base+'character/cinter/pulse.mcfunction']
    assert b'character_tick' in members[base+'character/cinter/pulse.mcfunction']
    for event,method in [('spawn','OnSpawn'),('idle','OnIdle'),('approach','OnPlayerApproach'),('depart','OnPlayerDepart'),('interact','OnInteract'),('talk','OnTalk'),('trade','OnTrade'),('move_completed','OnMoveCompleted'),('tick','OnTick')]:
        routed=describe_sdk_event(project,{'type':'character_'+event,'person':'cinter','edition':'java','player':'Alice'})
        assert routed['Routes']==[['CinterForgeCharacter',method]] and routed['Event']['Person']=='cinter'
    adapter=npc_ui.JavaNpcAdapter.__new__(npc_ui.JavaNpcAdapter);adapter.server=Mock()
    adapter.character_operation({'CharacterOperation':'LookAtNearestPlayer','Character':'cinter','Arguments':{}})
    assert 'rotate @s facing entity @p' in adapter.server.send.call_args.args[0]
    node=shutil.which('node')
    if not node:pytest.skip('JavaScript test runner unavailable')
    from data.story_paths import authored_member
    source=authored_member(project / 'Source', 'JavaScript/Lobby.js').read_text()
    event={'type':'character_idle','person':'cinter','edition':'java'}
    result=json.loads(subprocess.check_output([node,'-e',sdk_bootstrap(project)+'\n'+source+'\nconsole.log(__CinterForgeDispatch('+json.dumps(event)+',null));'],text=True))
    assert result==[{'CharacterOperation':'LookAtNearestPlayer','Character':'cinter','Arguments':{}}]
    # Navigation and cancel remain available even if the character moves; no purchase or conversation bypass.
    host=npc_ui.NativeNpcHost.__new__(npc_ui.NativeNpcHost);host.adapter=Mock();host.adapter.near_person.return_value=False
    host.active_players={'Alice'};host.emit=Mock();host.close_sdk_dialog=Mock()
    def view(action,exit=False):
        host.dialog_views={'Alice':{'person':'cinter','name':'talk','reply':'','expiry':__import__('time').monotonic()+100,'tokens':{'token':{'inputs':{},'action':action,'data':{},'exit':exit}}}}
    view('cinterforge:dialog/trade');host.present_npc=Mock();host.sdk_dialog_response('token',{});host.close_sdk_dialog.assert_not_called();host.present_npc.assert_called_once_with('Alice','cinter','trade','')
    view('cinterforge:npc/buy');host.sdk_dialog_response('token',{});host.close_sdk_dialog.assert_called_once_with('Alice','OutOfRange',clear=True)


def test_portable_entity_native_catalog_and_scripts(tmp_path, monkeypatch):
    from pathlib import Path
    import hashlib
    import shutil
    from lifecycle import runtime_api, story_sessions
    owner = Path(__file__).resolve().parents[2]/'CinterForgeServer/ServerSDK/Common/InteractiveFiction/StoryEntities.py'
    if not owner.is_file():
        owner = runtime_api.server_sdk_root()/'Common/InteractiveFiction/StoryEntities.py'
    staged = tmp_path/'ServerSDK'
    member = staged/'Common/InteractiveFiction/StoryEntities.py'
    member.parent.mkdir(parents=True)
    shutil.copy2(owner, member)
    monkeypatch.setenv('CINTERFORGE_SERVER_SDK_ROOT', str(staged))
    sdk = tmp_path/'RuntimeSDK'
    service = sdk/'Python/Services/CinterForgeStoryData.py'
    service.parent.mkdir(parents=True)
    shutil.copy2(Path(__file__).resolve().parents[1]/'RuntimeSDK/Python/Services/CinterForgeStoryData.py',service)
    (sdk/'Manifest.json').write_text(json.dumps({'schema':'cinterforge.runtime-sdk.v1','files':{'Python/Services/CinterForgeStoryData.py':hashlib.sha256(service.read_bytes()).hexdigest()}}))
    monkeypatch.setattr(story_sessions,'shared_sdk_root',lambda *args,**kwargs:sdk)
    project = tmp_path/'STORY-Portable'
    data = project/'Source'
    entity = data/'People/guide'
    entity.mkdir(parents=True)
    (data/'world.json').write_text('{}')
    (entity/'Guide.rive').write_text('! version = 2.0\n+ hello\n- Hello.\n')
    (entity/'Guide.js').write_text('// author behavior')
    (entity/'NotGameplay.js').write_text('// other resource')
    metadata = entity/'entity.json'
    metadata.write_text(json.dumps({'id':'guide','name':'Guide','dialogue':'Guide.rive','javascript':'Guide.js'}))
    rows = [{'id':'guide','entity':'People/guide/entity.json','initial_location_id':'hall'}]
    (data/'people.json').write_text(json.dumps(rows))
    person = story_sessions.catalog_rows(project,'people')['guide']
    assert person['initial_location_id'] == 'hall' and person['name'] == 'Guide'
    assert story_sessions.character_script(project,person,'guide') == (entity/'Guide.rive').read_text()
    assert story_sessions.sdk_sources(project) == {'Source/People/guide/Guide.js':'// author behavior'}
    (entity/'Guide.js').unlink()
    with pytest.raises(ValueError,match='Missing or linked entity resource'): story_sessions.sdk_sources(project)
    (data/'people.json').write_text(json.dumps([{'id':'guide','name':'Guide'}]))
    assert story_sessions.catalog_rows(project,'people') == {'guide':{'id':'guide','name':'Guide'}}
    assert story_sessions.sdk_sources(project) == {}
    # Native fragments are entity-local; the existing pack compiler remains the owner.
    from lifecycle import minecraft_data
    def write(relative, value):
        path = data/relative; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
        return path
    item = 'cinter:coin'; icon = 'coin'; model = 'cinterforge:story/coin'
    texture = 'assets/cinterforge/textures/item/story/coin.png'
    art = {'name':'Coin','kind':'story item','minecraft_id':item,'texture':'Java/'+texture,
           'java_model':model,'java_item':'minecraft:gold_nugget','bedrock_item':item,'bedrock_icon':icon}
    write('things.json',[{'id':'coin','entity':'Things/coin/entity.json'}])
    write('Things/coin/entity.json',{'id':'coin','name':'Coin','minecraft_id':item,'item_artwork':art})
    write('java_object_resources/pack.mcmeta',{'pack':{'description':'Story','pack_format':1}})
    write('java_object_resources/assets/minecraft/atlases/items.json',{'sources':[]})
    for folder,kind in [('bedrock_object_datapack','data'),('bedrock_object_resources','resources')]:
        write(folder+'/manifest.json',{'format_version':2,'modules':[{'type':kind}]})
    write('bedrock_object_resources/textures/item_texture.json',{'texture_data':{}})
    prefix = 'Things/coin/'
    write(prefix+'Java/assets/minecraft/atlases/items.json',{'sources':[{'type':'minecraft:single','resource':'cinterforge:item/story/coin'}]})
    write(prefix+'Java/assets/cinterforge/items/story/coin.json',{'model':{'type':'minecraft:model','model':'cinterforge:item/story/coin'}})
    write(prefix+'Java/assets/cinterforge/models/item/story/coin.json',{'textures':{'layer0':'cinterforge:item/story/coin'}})
    png = data/(prefix+'Java/'+texture); png.parent.mkdir(parents=True,exist_ok=True); png.write_bytes(b'\x89PNG\r\n\x1a\nfixture')
    write(prefix+'Bedrock/Behavior/items/coin.json',{'minecraft:item':{'description':{'identifier':item},'components':{'minecraft:icon':{'textures':{'default':icon}}}}})
    write(prefix+'Bedrock/Resources/textures/item_texture.json',{'texture_data':{icon:{'textures':'textures/items/coin'}}})
    packs, bindings = minecraft_data.story_item_pack_inputs(project)
    assert bindings['coin']['bedrock']['item'] == item
    assert bindings['coin']['texture'] == prefix+'Java/'+texture
    assert packs['bedrock_object_resources']['textures/items/coin.png'] == png.read_bytes()
    write('java_object_resources/assets/cinterforge/items/story/coin.json',{})
    with pytest.raises(ValueError,match='Conflicting native entity pack member'):
        minecraft_data.story_item_pack_inputs(project)


@pytest.mark.parametrize('installed', [True, False])
def test_management_startup_preserves_publisher_authorizer(tmp_path, monkeypatch, installed):
    """Exercise the real public launcher, controller, preview and HTTP boundary.

    Empty game inventories and an ephemeral test listener avoid touching real
    saves or competing with a running native app. No controller is stubbed.
    """
    import http.server
    import threading
    from lifecycle import runtime_api

    monkeypatch.setattr(driver, 'ROOT', tmp_path / 'Builds/Applications/CinterForgeCraftMaster')
    monkeypatch.setattr(driver, 'LOGS', tmp_path / 'Logs/CinterForgeCraftMaster/Lifecycle')
    monkeypatch.setattr(driver, 'INSTALLED_SERVERS', tmp_path / 'Servers')
    monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST', raising=False)
    monkeypatch.delattr(driver, 'DISCORD_LOBBY_CONFIG', raising=False)
    manager = Mock()
    manager.status.return_value = {'running': False}
    manager._world_settings.return_value = {}
    manager.list_worlds.return_value = {'worlds': []}
    monkeypatch.setattr(driver, 'standalone_manager', lambda target: manager)
    monkeypatch.setattr(driver, 'discover_java_worlds', lambda binary: [])
    paths = (driver.REPO / 'bin' / driver.target_exe(driver.native_target()), driver.REPO / 'data')
    monkeypatch.setattr(driver, 'staged_paths', lambda target: paths)
    previous_data = runtime_api.installed_data
    servers = []
    server_class = http.server.ThreadingHTTPServer

    def test_listener(address, handler):
        assert address == ('127.0.0.1', 20330)
        server = server_class((address[0], 0), handler)
        servers.append(server)
        return server

    monkeypatch.setattr(http.server, 'ThreadingHTTPServer', test_listener)
    stop = threading.Event()
    allowed = False
    observed = []

    def authorizer(handler):
        observed.append(handler.path)
        return allowed

    def inspect_running_service(timeout):
        nonlocal allowed
        port = servers[0].server_port
        def get(path):
            connection = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            try:
                connection.request('GET', path)
                response = connection.getresponse()
                assert response.status == 200
                return response.read()
            finally:
                connection.close()
        assert b'data-management' in get('/admin/')
        report = json.loads(get('/api/bedrock/report'))
        assert report['authorized'] is True
        assert report['publisher_access'] is (not installed)
        allowed = True
        assert json.loads(get('/api/bedrock/report'))['publisher_access'] is True
        allowed = False
        assert json.loads(get('/api/bedrock/report'))['publisher_access'] is (not installed)
        return True

    monkeypatch.setattr(stop, 'wait', inspect_running_service)
    driver.start_craftmaster(installed=paths if installed else None,
                             bind_address='127.0.0.1', stop_event=stop,
                             publisher_authorizer=authorizer if installed else None)
    assert observed == (['/api/bedrock/report'] * 3 if installed else [])
    assert runtime_api.installed_data == previous_data


@pytest.mark.parametrize('mode', ['developer', 'installed'])
def test_management_controller_accepts_exact_stage_or_sealed_resources(tmp_path, mode):
    """Run the actual staged entrypoint in isolated Python, not a mocked resolver."""
    import os, shutil, subprocess, sys, platform
    target = {'Darwin': 'mac', 'Linux': 'linux', 'Windows': 'win'}[platform.system()]
    builds = tmp_path / 'Builds'
    resources = builds / 'Applications' if mode == 'developer' else builds
    package = (resources / 'CinterForgeCraftMaster/Stage' / target if mode == 'developer'
               else resources / 'CinterForgeCraftMaster' / target)
    data = package / 'data'
    lifecycle = data / 'lifecycle'
    lifecycle.mkdir(parents=True)
    shutil.copy2(driver.REPO / 'data/management.py', data / 'management.py')
    (lifecycle / '__init__.py').touch()
    # The boundary fixture records the real launch arguments; no Minecraft
    # runtime, native executable, or server listener is required for this test.
    (lifecycle / 'driver.py').write_text("""import json, os
from pathlib import Path
def native_target(): return %r
def target_exe(target): return 'CinterForgeCraftMaster.exe' if target == 'win' else 'CinterForgeCraftMaster'
def start_craftmaster(*, installed, bind_address, stop_event, publisher_authorizer):
    assert callable(publisher_authorizer)
    assert publisher_authorizer(None) is False
    print(json.dumps({'resources': str(INSTALLED_RESOURCES), 'repo': str(REPO),
        'binary': str(installed[0]), 'data': str(installed[1]), 'bind': bind_address,
        'state': os.environ['CINTER_BUILDS_ROOT'], 'servers': str(INSTALLED_SERVERS)}))
""" % target)
    state = tmp_path / 'writable'
    servers = state / 'Servers'
    env = dict(os.environ, CINTER_TERMINAL_RUNTIME_MODE=mode, CINTER_BUILDS_ROOT=str(builds))
    argv = [sys.executable, '-I', '-B', str(data/'management.py'), '--state', str(state),
            '--servers', str(servers), '--java-saves', str(tmp_path/'saves')]
    result = subprocess.run(argv, cwd=package, env=env, input='', text=True, capture_output=True, check=True)
    record = json.loads(result.stdout.splitlines()[-1])
    assert record['resources'] == str(resources)
    assert record['repo'] == str(package) and record['data'] == str(data)
    assert record['binary'] == str(package/'bin'/('CinterForgeCraftMaster.exe' if target == 'win' else 'CinterForgeCraftMaster'))
    assert record['state'] == str(state) and record['servers'] == str(servers)
    assert record['bind'] == '127.0.0.1'
    env['CINTER_TERMINAL_RUNTIME_MODE'] = 'installed' if mode == 'developer' else 'developer'
    result = subprocess.run(argv, cwd=package, env=env, input='', text=True, capture_output=True)
    assert result.returncode != 0 and 'Invalid ' in result.stderr and 'resource layout' in result.stderr
    if mode == 'developer':
        env['CINTER_TERMINAL_RUNTIME_MODE'] = mode
        env['CINTER_BUILDS_ROOT'] = str(tmp_path/'other/Builds')
        result = subprocess.run(argv, cwd=package, env=env, input='', text=True, capture_output=True)
        assert result.returncode != 0 and 'Invalid developer CraftMaster resource layout' in result.stderr


def test_developer_management_mac_guest_uses_builds_not_applications(tmp_path, monkeypatch):
    from data import CinterForgeBedrockAccess as access
    builds = tmp_path/'Builds'
    resources = builds/'Applications'
    resources.mkdir(parents=True)
    state = tmp_path/'state'; state.mkdir()
    monkeypatch.setenv('CINTERFORGE_ROOT', str(state))
    monkeypatch.setattr(driver, 'BUILDS', state)
    monkeypatch.setattr(driver, 'INSTALLED_SERVERS', state/'Servers')
    monkeypatch.setattr(driver, 'INSTALLED_RESOURCES', resources)
    launcher = Mock(return_value=(['launcher'], {}))
    monkeypatch.setattr(access, 'mac_bedrock_run_command', launcher)
    manager = driver.standalone_manager('mac')
    display = manager.run_root/'.cinter/display-runtime'; display.mkdir(parents=True)
    for name in ('enabled', 'standalone.json'): (display/name).touch()
    assert manager.resources == resources
    assert manager._run_command() == (['launcher'], {})
    launcher.assert_called_once_with(builds, manager.run_root)


def test_online_world_bookmarks_and_shared_status(tmp_path, monkeypatch):
    from lifecycle import deployment, deployment_registry as registry
    control, manager, _ = owner(tmp_path, monkeypatch)
    control.inventory=Mock(return_value={'selected':control.selected})
    state={}
    manager._world_settings.side_effect=lambda: dict(state)
    manager._save_world_settings.side_effect=lambda value: state.update(value)
    key=registry.identity('interserver','Candlewood')
    other=registry.identity('friend','Candlewood')
    second=registry.identity('friend','Lobby')
    def entry(identity,target,host,ip):
        return {'id':identity,'name':'Candlewood','hostname':host,'published':True,
                'registry_target':target,'registry_ip':ip,'server_ip':ip,'map_url':None,'thumbnail_url':None,
                'java_address':host+':25565','bedrock_address':host+':19132'}
    entries={key:entry(key,'interserver','candlewood.ucreg.io','192.0.2.1'),
             other:entry(other,'friend','friend.ucreg.io','192.0.2.2'),
             second:{**entry(second,'friend','lobby.ucreg.io','192.0.2.2'),'name':'Lobby'}}
    import copy
    catalog=Mock(side_effect=lambda:copy.deepcopy(entries))
    monkeypatch.setattr(registry,'public_worlds',catalog)
    monkeypatch.setattr(deployment,'targets',lambda:{'interserver':{'host':'192.0.2.1','sshPassword':'private'}})
    probe=Mock(return_value={'status':'live','java':True,'bedrock':False})
    monkeypatch.setattr(registry,'public_view',lambda row:{**probe(row),'site_url':'http://'+row['server_ip']+':20330/', 'map_url':'http://'+row['server_ip']+':20330/atlas/'+'a'*24+'/Worlds/Candlewood/Candlewood.htm'})
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=control) as view:
        view.publisher_authorizer=lambda handler:False
        port=view.server.server_port
        def post(action,body):
            conn=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
            conn.request('POST','/api/craftmaster/manage/online-world-'+action,json.dumps(body),
                         {'Content-Type':'application/json','Origin':f'http://127.0.0.1:{port}'})
            response=conn.getresponse();status=response.status;raw=response.read();conn.close()
            return status,json.loads(raw) if raw.startswith(b'{') else raw
        status,result=post('list',{})
        assert status==200 and [row['id'] for row in result['worlds']]==[key]
        assert result['worlds'][0]['configured_hosting'] is True and result['worlds'][0]['status']=='live'
        assert result['worlds'][0]['map_url']=='http://192.0.2.1:20330/atlas/'+'a'*24+'/Worlds/Candlewood/Candlewood.htm'
        assert 'private' not in json.dumps(result) and 'registry_ip' not in json.dumps(result)
        status,result=post('add',{'id':other})
        assert status==200 and {row['id'] for row in result['worlds']}=={key,other,second}
        assert state['online_worlds'][other]['hostname']=='friend.ucreg.io'
        assert next(row for row in result['worlds'] if row['id']==second)['server_bookmark_id']==other
        assert post('add',{'id':second})[0]==200 and set(state['online_worlds'])=={other}
        assert control.selected=='a'*24 and not control.java
        assert post('add',{'id':'f'*24})[0]==409
        assert post('add',{'id':'https://127.0.0.1'})[0]==409
        assert post('add',{'id':other,'url':'https://127.0.0.1'})[0]==409
        assert post('list',{})[1]['worlds'][0]['status']=='live'
        probe.return_value={'status':'stopped','java':False,'bedrock':False}
        assert all(row['status']=='stopped' for row in post('list',{})[1]['worlds'])
        catalog.side_effect=OSError('offline')
        status,result=post('list',{})
        assert status==200 and not result['catalog_available'] and result['worlds'][0]['published'] is None
        assert result['worlds'][0]['status']=='unknown'
        assert post('add',{'id':other})[0]==409
        assert post('remove',{'id':other})[0]==200 and state['online_worlds']=={}


def test_public_world_status_does_not_expose_inventory(tmp_path, monkeypatch):
    control, _, _=owner(tmp_path,monkeypatch)
    control.java_key=control.selected
    control.java_status=Mock(return_value='running')
    control.bedrock_key='b'*24
    control.bedrock_status=Mock(return_value='running')
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','candlewood.ucreg.io')
    monkeypatch.setenv('CINTER_DEPLOY_ADMIN_HTTPS_PROXY','1')
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=control) as view:
        def get(path,headers):
            conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=5)
            conn.request('GET',path,headers=headers);response=conn.getresponse()
            status=response.status;body=response.read();conn.close();return status,body
        proxy={'Host':'candlewood.ucreg.io','X-Forwarded-Proto':'https'}
        route='/api/craftmaster/world/status'
        code,body=get(route,proxy)
        assert code==200 and json.loads(body)=={'schema':'cinterforge.world-status.v1','world':'Candlewood','java':True,'bedrock':False}
        assert get('/api/bedrock/report',proxy)[0]==403
        assert get(route,{'Host':'wrong.ucreg.io','X-Forwarded-Proto':'https'})[0]==403
        assert get(route,{'Host':'candlewood.ucreg.io'})[0]==403
        control.java_status.return_value='stopped'
        assert json.loads(get(route,proxy)[1])['java'] is False


def test_online_world_cards_add_and_remove(tmp_path):
    import re, shutil
    playwright=pytest.importorskip('playwright.sync_api')
    chromium=shutil.which('chromium') or shutil.which('chromium-browser')
    if not chromium: pytest.skip('Chromium unavailable')
    report=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=Mock())
    html=re.sub(r'<script src="[^"]*" defer></script>','',report.hosted_report().decode())
    js=report.hosted_report_asset('client/minecraft/CinterForgeBedrockReport.js').decode()
    with playwright.sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=chromium,headless=True)
        try:
            page=browser.new_page(viewport={'width':1280,'height':800})
            page.set_content(html)
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.evaluate("""()=>{
              const local={id:'a'.repeat(24),name:'Candlewood',command_name:'Candlewood',edition:'java',current:true};
              const inventory={authorized:true,owner_access:true,publisher_access:false,selected:local.id,current_world:local.name,
                java_status:'running',bedrock_status:'stopped',java_worlds:[local],worlds:[],running:true};
              const owner={id:'b'.repeat(24),name:'Candlewood',hostname:'candlewood.ucreg.io',server_ip:'93.184.216.34',published:true,configured_hosting:true,bookmarked:false,status:'live',java:true,bedrock:false,site_url:'http://93.184.216.34:20330/',map_url:'http://93.184.216.34:20330/atlas/'+'d'.repeat(24)+'/Worlds/Candlewood/Candlewood.htm'};
              const friend={id:'c'.repeat(24),name:'Friends World',hostname:'friend.ucreg.io',published:true,configured_hosting:false,bookmarked:true,status:'stopped',java:false,bedrock:false};
              window.onlineCalls=[];let added=false;
              window.fetch=async(url,opts={})=>{
                let result={};
                if(url==='/api/bedrock/report')result=inventory;
                else if(url.includes('/online-world-')){
                  const action=url.split('/').pop();window.onlineCalls.push({action,body:JSON.parse(opts.body||'{}')});
                  if(action==='online-world-add')added=true;
                  if(action==='online-world-remove')added=false;
                  result={worlds:added?[owner,friend]:[owner],available:[owner,friend],catalog_available:true};
                }else if(url.endsWith('/properties-load'))result={world:inventory.selected,edition:JSON.parse(opts.body).edition,properties:[]};
                return {ok:true,status:200,json:async()=>result};
              };
            }""")
            page.add_script_tag(content=js)
            root=page.locator('#online-worlds')
            root.get_by_text('Candlewood (online)',exact=True).wait_for()
            assert root.get_by_text('● Live',exact=True).is_visible()
            assert root.get_by_text('Published · Configured hosting · candlewood.ucreg.io',exact=True).is_visible()
            assert page.locator('#worlds').get_by_text('Candlewood',exact=True).is_visible()
            assert page.evaluate("Boolean(document.querySelector('#online-world-section').compareDocumentPosition(document.querySelector('#worlds')) & Node.DOCUMENT_POSITION_FOLLOWING)")
            assert page.locator('#online-world-add').is_enabled()
            root.get_by_role('button',name='Select Candlewood (online)',exact=True).click()
            assert page.locator('#current-world').inner_text()=='Candlewood (online)'
            assert page.locator('#server-controls').is_hidden()
            assert page.locator('[data-workspace="java"]').is_hidden()
            assert page.locator('[data-publish-mode=map]').is_enabled()
            assert page.locator('[data-publish-mode=site]').is_disabled()
            assert page.locator('[data-publish-mode=game]').is_disabled()
            assert page.evaluate("window.onlineCalls.every(c=>c.action!=='select')")
            page.locator('#worlds').get_by_role('button',name='Select Candlewood',exact=True).click()
            assert page.locator('#current-world').inner_text()=='Candlewood'
            assert page.locator('#server-controls').is_visible()
            assert page.locator('[data-workspace="hosting"]').is_hidden()
            page.locator('#online-world-available').select_option('c'*24)
            page.locator('#online-world-add').click()
            root.get_by_text('Friends World (online)',exact=True).wait_for()
            assert root.get_by_text('Not live',exact=True).is_visible()
            assert page.locator('#current-world').inner_text()=='Candlewood'
            friend_card=root.locator('[data-world-id="'+'c'*24+'"]')
            friend_card.get_by_role('button',name='Map',exact=True).click()
            assert 'No public Atlas link found' in page.locator('#online-world-selection').inner_text()
            assert page.locator('[data-publish-mode=map]').is_disabled()
            root.get_by_role('button',name='Remove',exact=True).click()
            root.get_by_text('Friends World (online)',exact=True).wait_for(state='detached')
            assert page.evaluate("window.onlineCalls.filter(c=>c.action==='online-world-add')")==[{'action':'online-world-add','body':{'id':'c'*24}}]
            page.route('http://93.184.216.34:20330/**', lambda route: route.fulfill(status=200, body='Public map fixture', content_type='text/plain'))
            root.get_by_role('button',name='Map',exact=True).click()
            assert page.locator('#publish-content').get_attribute('src')=='http://93.184.216.34:20330/atlas/'+'d'*24+'/Worlds/Candlewood/Candlewood.htm'
            assert page.locator('#publish-content').get_attribute('sandbox')=='allow-scripts allow-same-origin'
            assert not errors,errors
        finally: browser.close()



def test_authenticated_hosted_server_inventory_replaces_publication_subset(tmp_path):
    """Actual existing Worlds UI consumes the four authorized server rows, not the R2 subset."""
    import re, shutil
    playwright=pytest.importorskip('playwright.sync_api')
    chromium=shutil.which('chromium') or shutil.which('chromium-browser')
    if not chromium: pytest.skip('Chromium unavailable')
    report=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=Mock())
    html=re.sub(r'<script src="[^"]*" defer></script>','',report.hosted_report().decode())
    js=report.hosted_report_asset('client/minecraft/CinterForgeBedrockReport.js').decode()
    with playwright.sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=chromium,headless=True,args=['--no-sandbox'])
        try:
            page=browser.new_page(viewport={'width':1280,'height':800})
            # This runner prohibits loopback navigation even for intercepted
            # requests. Supply only the document URL context and native reply
            # at the boundary; run the authored UI unchanged in the child.
            import html as html_module
            page.set_content('<iframe style="width:1200px;height:760px" srcdoc="'+html_module.escape(html,quote=True)+'"></iframe>')
            child=page.frames[1]
            child.evaluate("""()=>{
              const ActualParams=URLSearchParams;
              window.URLSearchParams=class extends ActualParams{constructor(value){super(value===location.search?'publish_embed=1&navigation_parent=http%3A%2F%2F127.0.0.1%3A20300':value);}};
              window.deliverHostedInventory=servers=>dispatchEvent(new MessageEvent('message',{source:parent,origin:'http://127.0.0.1:20300',data:{type:'cinterforge-admin-hosted-inventory',servers}}));
              const local={id:'a'.repeat(24),name:'Local World',command_name:'Local World',edition:'java',current:true};
              const inventory={authorized:true,owner_access:true,publisher_access:false,selected:local.id,current_world:local.name,
                java_status:'stopped',bedrock_status:'stopped',java_worlds:[local],worlds:[],running:true};
              const published={id:'b'.repeat(24),name:'Candlewood',hostname:'candlewood.ucreg.io',server_ip:'93.184.216.34',published:true,configured_hosting:true,bookmarked:false,status:'live',java:true,bedrock:false,site_url:'http://93.184.216.34:20330/',map_url:'http://93.184.216.34:20330/atlas/'+'d'.repeat(24)+'/Worlds/Candlewood/Candlewood.htm'};
              window.fetch=async(url,opts={})=>({ok:true,status:200,json:async()=>url==='/api/bedrock/report'?inventory:url.includes('/online-world-')?{worlds:[published],available:[published],catalog_available:true}:{}});
            }""")
            child.add_script_tag(content=js)
            root=child.locator('#online-worlds')
            root.get_by_text('Candlewood (online)',exact=True).wait_for()
            assert root.locator('article').count()==1
            child.evaluate("""()=>{
              const rows=['Candlewood','CinterForge Lobby','CinterForge TestGrounds','Fourth World'].map((name,i)=>({id:String(i+1).repeat(24),name,edition:'java',current:i===0,java:i===0,bedrock:false}));
              deliverHostedInventory([{host:'93.184.216.34',worlds:rows}]);
            }""")
            root.get_by_text('Fourth World (online)',exact=True).wait_for()
            assert root.locator('article').count()==4
            assert root.get_by_text('● Live',exact=True).count()==1
            assert root.get_by_text('Not active',exact=True).count()==3
            assert root.get_by_text('Published',exact=True).count()==1
            assert child.locator('#worlds').get_by_text('Local World',exact=True).is_visible()
            root.get_by_role('button',name='Select Fourth World (online)',exact=True).click()
            assert child.locator('#current-world').inner_text()=='Fourth World (online)'
            # Revoked/closed remote session clears private rows immediately.
            child.evaluate('deliverHostedInventory([])')
            root.get_by_text('Fourth World (online)',exact=True).wait_for(state='detached')
            assert root.locator('article').count()==1
        finally: browser.close()
