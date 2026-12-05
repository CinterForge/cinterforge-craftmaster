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
        assert all(f'data-workspace="{name}"'.encode() in html for name in ['worlds','java','bedrock'])
        assert b'id="property-update"' in html and b'id="property-load"' in html and b'id="server-actions"' in html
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
    env = state/'CinterForgeServer/Installed/linux/x64/RuntimeEnv'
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
                name.startswith(('java_object_datapack/', 'java_object_resources/',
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
    html = re.sub(r'<link rel="stylesheet"[^>]*>', '', html)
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
              const inventory={authorized:true,owner_access:true,selected:world.id,current_world:world.name,
                java_status:'stopped',bedrock_status:'stopped',java_worlds:[world],worlds:[],running:false};
              window.startRequests=[]; window.stopRequests=[]; window.fixtureInventory=inventory;
              window.fetch=async (url, opts={})=>{
                let result={};
                if(url==='/api/bedrock/report')result=inventory;
                else if(url.endsWith('/properties-load'))result={world:world.id,edition:JSON.parse(opts.body).edition,properties:[]};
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
            assert page.locator('#server-actions').evaluate('(b) => {const p=b.closest(".property-panel").getBoundingClientRect();const r=b.getBoundingClientRect();return r.top >= p.top && r.bottom <= p.bottom;}')
            panel.evaluate('(p) => p.scrollTop = 0')
            assert page.locator('#server-actions').evaluate('(b) => {const p=b.closest(".property-panel").getBoundingClientRect();const r=b.getBoundingClientRect();return r.top >= p.top && r.bottom <= p.bottom;}')
            # The existing mobile Manage workspace expands properties in the
            # document scroll region instead of nesting another scroller.
            page.set_viewport_size({'width':390,'height':600})
            page.locator('#admin-layout').evaluate('(p) => p.dataset.mobilePane="manage"')
            panel.evaluate('(p) => p.classList.add("mobile-properties-open")')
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
        assert get(route + 'index.html', {'X-Forwarded-For': '192.0.2.1'})[0].status == 403
        source.write_text('Changed source')
        assert get(route + 'index.html')[0].status == 404
        conn.close()


@pytest.mark.parametrize("edition", ["java", "bedrock"])
def test_live_npc_transactions_and_native_dialogs(tmp_path, monkeypatch, edition):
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
    source = project/'Source/Lets All Go to the Lobby.inform/Source/story.ni'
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
    shared=project/'Data'
    session.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
    assert physical['gold-coin']==1 and physical['popcorn']==1 and scores[-1]==5
    session.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
    assert physical['gold-coin']==1 and scores[-1]==5
    session.dispatch('cinter',{'kind':'buy','item':'graphic-novel'},shared_data=shared)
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
    old = StoryProduct.from_project(project)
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
    assert not other.pending.exists() and worker.request('state',{})['inventory_counts']['gold-coin']==2
    def uncertain(_): raise RuntimeError('Lost receipt')
    other.apply_inventory=uncertain
    with pytest.raises(RuntimeError,match='Lost receipt'): other.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
    assert other.pending.is_file()
    with pytest.raises(RuntimeError,match='Unresolved'): other.dispatch('cinter',{'kind':'buy','item':'popcorn'},shared_data=shared)
    worker.close()


    # The real Lobby's authored JavaScript, not a hardcoded Python policy,
    # selects each native transition. Node is a test runner only; installed
    # execution is the existing embedded V8 worker.
    import hashlib, shutil, subprocess
    from lifecycle.npc_ui import NativeNpcHost
    from lifecycle.story_sessions import SDK_BRIDGE, SDK_HANDLERS, sdk_sources, sdk_event
    node=shutil.which('node')
    if not node:return
    defaults='\n'.join('var '+name+' = {'+','.join(h+':function(Event){}' for h in handlers)+'};' for name,handlers in SDK_HANDLERS.items())
    scripts=defaults+'\n'+'\n'.join(sdk_sources(project).values())+'\n'+SDK_BRIDGE+'\n'
    expected={'place_enter':'EnterPlace','conversation_started':'PerformAction','player_talk':'Talk',
              'player_trade':'Purchase','custom':'PerformAction'}
    class ScriptFixture:
        def request(self, action, payload):
            if action=='dialog-definition':
                return json.loads((project/'Source/Dialogs'/(payload['name']+'.json')).read_text())
            event,routes=sdk_event({k:v for k,v in payload.items() if k!='_snapshot'})
            kind=expected[payload['type']] if action=='native-event' else None
            expression='__CinterForgeDispatch('+json.dumps(event)+','+json.dumps(routes)+','+json.dumps(payload.get('_snapshot'))+','+json.dumps(kind)+')'
            return json.loads(subprocess.check_output([node,'-e',scripts+'console.log('+expression+');'],text=True))
    physical.clear();scores.clear()
    worker=LiveStoryWorker.__new__(LiveStoryWorker)
    worker.session=StorySession(product,player_id='Carol',session_id='Carol',provisional=True)
    request=worker.request
    talk=Mock(return_value={'reply':'Fixture reply'})
    worker.request=lambda op,payload:talk(payload) if op=='talk' else request(op,payload)
    session=LiveNpcSession(project,worker,tmp_path/'Carol.json',apply,lambda state:scores.append(state['score']),edition=edition)
    host=NativeNpcHost.__new__(NativeNpcHost)
    host.project=project;host.edition=edition;host.data=project.parent.parent;host.adapter=Mock()
    host.adapter.near_person.return_value=True
    host.sessions={hashlib.sha256((edition+'\0carol').encode()).hexdigest():session}
    host.tickets={};host.active_places={};host.active_players=set();host.native_names={};host.dialog_views={};host.dialog_depth=0;host.character_depth=0
    host.adapter.character_operation.return_value=False
    host.sdk_worker=Mock(return_value=ScriptFixture())
    host.session=Mock(return_value=session);host.position=Mock(return_value=session)
    host.place_enter('Carol','lobby');assert scores[-1]==2
    host.custom('Carol',{'name':'ExamineArcade'});assert scores[-1]==3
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
        assert host.dialog_views['Carol']['name']=='talk'
        assert host.dialog_views['Carol']['reply']=='Fixture reply'
        token=next(k for k,v in host.dialog_views['Carol']['tokens'].items() if v['action']=='cinterforge:dialog/trade')
        host.sdk_dialog_response(token,{'message':''})
        assert host.dialog_views['Carol']['name']=='trade'
        command=host.adapter.server.send.call_args.args[0]
        assert 'Your balance: 2 Gold Coin' in command and 'cinterforge:story/popcorn' in command
    original_scripts=scripts
    # An authored omission must not run the old automatic purchase policy.
    scripts=original_scripts+'\nCinterForgeTrade.OnItemSelected = function(Event) {};\n'
    choose({'kind':'buy','item':'popcorn'})
    assert scores[-1]==4 and physical['gold-coin']==2
    scripts=original_scripts
    choose({'kind':'buy','item':'popcorn'})
    assert scores[-1]==5 and physical['gold-coin']==1
    choose({'kind':'buy','item':'popcorn'})
    assert scores[-1]==5 and physical['gold-coin']==1
    choose({'kind':'buy','item':'graphic-novel'})
    assert scores[-1]==6 and physical['gold-coin']==0
    assert len(worker.request('state',{})['earned_cards'])==7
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
        assert host.dialog_views['Carol']['name']=='talk'
        token=next(k for k,v in host.dialog_views['Carol']['tokens'].items() if v['action']=='cinterforge:dialog/trade')
        host.sdk_dialog_response(token,{'message':''})
        assert host.dialog_views['Carol']['name']=='trade'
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
    from data.craftu_construct import canonical_lobby
    from lifecycle import minecraft_data
    project = canonical_lobby(driver.REPO, driver.BUILDS)
    data = project/'Data'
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
        assert b'tag @s add cinterforge.npc_request.cinter' in pack.read('data/cinterforge/function/npc/cinter.mcfunction')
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
        assert 'assets/minecraft/atlases/items.json' in merged.namelist()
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


def test_java_npc_receipts_quiet_but_preserve_errors_and_console_queue():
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
    from lifecycle.story_sessions import StoryEventWorker, SDK_HANDLERS
    pytest.importorskip('py_mini_racer')
    data = tmp_path/'Source/JavaScript'; data.mkdir(parents=True)
    script = data/'CinterMinecraftAPI.js'
    (data/'Helper.js').write_text('var Helper = { Say: function() { CinterMinecraftAPI.RunCommand("say hello"); } };')
    script.write_text('CinterMinecraftAPI.PlayerJoin = function(Event) { Helper.Say(); };')
    worker = StoryEventWorker(tmp_path)
    try:
        event = {'type':'player_join','player':'Alice','edition':'java','story':'test'}
        assert len(SDK_HANDLERS)==18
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


def test_sdk_dispatch_and_script_scope(tmp_path):
    import shutil, subprocess
    from lifecycle.story_sessions import SDK_BRIDGE, SDK_HANDLERS, sdk_sources, sdk_event
    assert len(SDK_HANDLERS)==18 and len(SDK_HANDLERS['CinterMinecraftAPI'])==11
    assert SDK_HANDLERS['CinterForgeCamera']==['OnView','OnExit','OnScreenshot']
    assert SDK_HANDLERS['CinterForgePortfolio']==['OnOpen','OnClose','OnPhotoAdded','OnPhotoRemoved','OnPhotoViewed','OnNovelAdded','OnNovelRemoved','OnNovelViewed']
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
    event,routes=sdk_event({'type':'player_talk','direction':'PlayerToCharacter','player':'Alice','text':'hi'})
    assert event['Type']=='PlayerTalk' and event['Player']=='Alice'
    assert routes==[('CinterMinecraftAPI','PlayerTalk'),('CinterForgeConversation','OnPlayerSpoke')]
    node=shutil.which('node')
    if not node: pytest.skip('JavaScript test runner unavailable')
    defaults='\n'.join('var '+name+' = {'+','.join(h+':function(Event){}' for h in handlers)+'};' for name,handlers in SDK_HANDLERS.items())
    script=defaults+'\n'+SDK_BRIDGE+"""
    var Helper = { Talk: function(Event) { CinterMinecraftAPI.RunCommand('say '+Event.Text); } };
    CinterMinecraftAPI.PlayerTalk = function(Event) { Helper.Talk(Event); };
    CinterForgeConversation.OnPlayerSpoke = function(Event) { CinterMinecraftAPI.RunCommand('say score '+CinterForgePlayer.GetScore(Event.Player)); };
    """+ 'console.log(__CinterForgeDispatch('+json.dumps(event)+','+json.dumps(routes)+',{Score:4,Inventory:{}}));'
    assert json.loads(subprocess.check_output([node,'-e',script],text=True))==['say hi','say score 4']


def test_sdk_scoreboard_and_lobby_hud(monkeypatch):
    import shutil, subprocess
    from pathlib import Path
    from lifecycle.story_sessions import SDK_BRIDGE, SDK_HANDLERS, sdk_sources, sdk_event
    from lifecycle.npc_ui import NativeNpcHost, JavaNpcAdapter
    assert SDK_HANDLERS['CinterForgeDialog']==['OnOpen','OnClose','OnAction','OnSubmit','OnCancel']
    assert SDK_HANDLERS['CinterForgeScoreboard']==['OnRefresh']
    node=shutil.which('node')
    if not node: pytest.skip('JavaScript test runner unavailable')
    project=driver.REPO.parent/'STORY-Lets-All-Go-to-the-Lobby'
    defaults='\n'.join('var '+name+' = {'+','.join(h+':function(Event){}' for h in handlers)+'};' for name,handlers in SDK_HANDLERS.items())
    scripts=defaults+'\n'+'\n'.join(sdk_sources(project).values())+'\n'+SDK_BRIDGE+'\n'
    def invoke(payload, extra='', snapshot=None):
        event,routes=sdk_event(payload)
        expression='__CinterForgeDispatch('+json.dumps(event)+','+json.dumps(routes)+','+json.dumps(snapshot)+',null)'
        return json.loads(subprocess.check_output([node,'-e',scripts+extra+'\nconsole.log('+expression+');'],text=True))
    payload={'type':'scoreboard_refresh','edition':'java','story':project.name,'player':None,'reason':'Reload','players':[{'Player':'Alice','Score':4},{'Player':'Bob','Score':2}]}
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
    assert invoke({**payload,'edition':'bedrock'})==[]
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
    with pytest.raises(subprocess.CalledProcessError):
        invoke({**payload,'edition':'bedrock'},'CinterForgeScoreboard.OnRefresh=function(Event){CinterForgeScoreboard.Show();};')
    # Existing score projection never displaces an authored HUD.
    server=Mock();monkeypatch.setattr('lifecycle.npc_ui.java_npc_batch',Mock())
    adapter=JavaNpcAdapter(server,Path('.'))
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
    from lifecycle.npc_ui import (bind_dialog,checked_dialog_inputs,dialog_sources,java_dialog_event,render_dialog)
    from lifecycle.story_sessions import LiveStoryWorker, sdk_event
    project=driver.REPO.parent/'STORY-Lets-All-Go-to-the-Lobby'
    definitions=dialog_sources(project)
    assert set(definitions)=={'Source/Dialogs/talk.json','Source/Dialogs/trade.json'}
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
        payload,routes=sdk_event({'type':event,'player':'Alice','dialog':'talk'})
        assert routes==[('CinterForgeDialog',handler)] and payload['Dialog']=='talk'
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
    from lifecycle.story_sessions import SDK_HANDLERS, SDK_BRIDGE, sdk_event
    import shutil, subprocess
    project=driver.REPO.parent/'STORY-Lets-All-Go-to-the-Lobby'
    members=npc_ui.java_event_members(project)
    base='data/cinterforge/function/events/'
    assert b'NoAI:1b' in members[base+'characters.mcfunction']
    assert b'run tp @s' not in members[base+'lobby_vendor_guard.mcfunction']
    assert b'character_approach' in members[base+'character/cinter/approach.mcfunction']
    assert b'character_depart' in members[base+'character/cinter/depart.mcfunction']
    assert b'character_idle' in members[base+'character/cinter/pulse.mcfunction']
    assert b'character_tick' in members[base+'character/cinter/pulse.mcfunction']
    for event,method in [('spawn','OnSpawn'),('idle','OnIdle'),('approach','OnPlayerApproach'),('depart','OnPlayerDepart'),('interact','OnInteract'),('talk','OnTalk'),('trade','OnTrade'),('move_completed','OnMoveCompleted'),('tick','OnTick')]:
        data,routes=sdk_event({'type':'character_'+event,'person':'cinter','edition':'java','player':'Alice'})
        assert routes==[('CinterForgeCharacter',method)] and data['Person']=='cinter'
    adapter=npc_ui.JavaNpcAdapter.__new__(npc_ui.JavaNpcAdapter);adapter.server=Mock()
    adapter.character_operation({'CharacterOperation':'LookAtNearestPlayer','Character':'cinter','Arguments':{}})
    assert 'rotate @s facing entity @p' in adapter.server.send.call_args.args[0]
    node=shutil.which('node')
    if not node:pytest.skip('JavaScript test runner unavailable')
    defaults='\n'.join('var '+n+' = {'+','.join(h+':function(Event){}' for h in hs)+'};' for n,hs in SDK_HANDLERS.items())
    source=(project/'Source/JavaScript/CinterForgeCharacter.js').read_text()
    event,routes=sdk_event({'type':'character_idle','person':'cinter','edition':'java'})
    result=json.loads(subprocess.check_output([node,'-e',defaults+'\n'+source+'\n'+SDK_BRIDGE+'\nconsole.log(__CinterForgeDispatch('+json.dumps(event)+','+json.dumps(routes)+',null));'],text=True))
    assert result==[{'CharacterOperation':'LookAtNearestPlayer','Character':'cinter','Arguments':{}}]
    # Navigation and cancel remain available even if the character moves; no purchase or conversation bypass.
    host=npc_ui.NativeNpcHost.__new__(npc_ui.NativeNpcHost);host.adapter=Mock();host.adapter.near_person.return_value=False
    host.active_players={'Alice'};host.emit=Mock();host.close_sdk_dialog=Mock()
    def view(action,exit=False):
        host.dialog_views={'Alice':{'person':'cinter','name':'talk','expiry':__import__('time').monotonic()+100,'tokens':{'token':{'inputs':{},'action':action,'data':{},'exit':exit}}}}
    view('cinterforge:dialog/trade');host.sdk_dialog_response('token',{});host.close_sdk_dialog.assert_not_called()
    view('cinterforge:npc/buy');host.sdk_dialog_response('token',{});host.close_sdk_dialog.assert_called_once_with('Alice','OutOfRange',clear=True)
