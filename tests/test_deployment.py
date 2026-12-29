"""Transport, safety and installed HTTP boundary tests; no public VPS credentials."""
import http.client
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import Mock, patch
from zipfile import ZipFile
import pytest

from lifecycle import deployment as dep, driver
from lifecycle.world_artifacts import package_java_world
from data.preview import TestPreview as Preview


def test_config_and_reserved_targets(tmp_path, monkeypatch):
    config=tmp_path/'config.json'
    config.write_text(json.dumps({'cloudflare':{'unchanged':True},'deployments':{'interserver':{'host':'192.0.2.9'},'beta':{'host':'example.org'}}}))
    monkeypatch.setattr(dep,'config_path',lambda:config)
    cfg=dep.target('interserver')
    assert cfg['host']==cfg['publicHost']=='192.0.2.9'
    assert cfg['ports']==dep.PORTS and not cfg['acceptJavaEula'] and not cfg['acceptBedrockEula']
    with pytest.raises(ValueError,match='reserved'): dep.target('beta')
    assert json.loads(config.read_text())['cloudflare']['unchanged']
    cmd=dep.SSH(cfg,driver).command('echo hello')
    assert 'StrictHostKeyChecking=yes' in cmd and 'BatchMode=yes' in cmd


@pytest.mark.parametrize('raw',[{'host':'-oProxyCommand=bad'}, {'host':'example.org','installRoot':'/var'}, {'host':'example.org','dataRoot':'/opt/cinterforge/worlds'}, {'host':'example.org','ports':{'craftmaster':80}}, {'host':'example.org','acceptJavaEula':'yes'}, {'host':'example.org','transport':'http'}, {'host':'example.org','sshPort':True}, {'host':'example.org','sshKey':'/nonexistent'}])
def test_reject_bad_target(raw,monkeypatch):
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':raw})
    with pytest.raises(ValueError): dep.target('testhost')


def test_provision_native_logs_and_licenses_for_service_account(monkeypatch):
    monkeypatch.setattr(dep, 'targets', lambda: {'testhost': {'host': 'example.org'}})
    ssh = dep.SSH(dep.target('testhost'), driver)
    commands = []
    monkeypatch.setattr(ssh, 'run', lambda script, label: commands.append((script, label)))
    ssh.provision()
    script, label = commands[0]
    assert label == 'Provision Linux host'
    log_root = ssh.data + '/Logs'
    owned = next(line for line in script.splitlines()
                 if line.startswith('install -d -m 0750 -o '))
    assert f'-o {dep.ACCOUNT} -g {dep.ACCOUNT}' in owned
    assert log_root in owned.split()
    assert f'runuser -u {dep.ACCOUNT} -- test -w {log_root}' in script
    assert f'runuser -u {dep.ACCOUNT} -- test -x {log_root}' in script
    assert 'install -d -m 0755 ' + ssh.install in script
    assert 'chown -R' not in script
    licenses = ssh.data + '/Settings/Licenses'
    assert f'test ! -L {licenses}' in script
    assert f'install -d -m 0750 -o {dep.ACCOUNT} -g {dep.ACCOUNT} {ssh.data}/Settings {licenses}' in script
    assert f'runuser -u {dep.ACCOUNT} -- test -w {licenses}' in script
    assert f'runuser -u {dep.ACCOUNT} -- test -x {licenses}' in script


@pytest.mark.parametrize('journal_fails', [False, True])
def test_failed_deployment_prints_journal_without_retry(monkeypatch, journal_fails):
    monkeypatch.setattr(dep, 'targets', lambda: {'testhost': {'host': 'example.org'}})
    ssh = dep.SSH(dep.target('testhost'), Mock())
    calls = []
    failure = subprocess.CalledProcessError(1, ['publish'])

    def run(script, label):
        calls.append((script, label))
        if label == 'Remote publish':
            raise failure
        if journal_fails:
            raise subprocess.CalledProcessError(1, ['journalctl'])

    monkeypatch.setattr(ssh, 'run', run)
    with pytest.raises(subprocess.CalledProcessError) as caught:
        ssh.operation('/opt/controller', 'publish', 'fixture')
    assert caught.value is failure
    assert [label for _, label in calls] == [
        'Remote publish', 'Management service journal after failed deployment']
    assert calls[1][0] == f'journalctl -u {dep.SERVICE} -n 100 --no-pager'


def test_pack_extract_and_progress(tmp_path):
    source=tmp_path/'source';source.write_bytes(b'x'*2097152)
    archive=tmp_path/'archive.zip';messages=[]
    dep.zip_files({'a/file.bin':source},archive,messages.append)
    dest=tmp_path/'dest';dest.mkdir();dep.extract(archive,dest,messages.append)
    assert (dest/'a/file.bin').read_bytes()==source.read_bytes()
    assert any('Packaging' in x and '100.0%' in x for x in messages)
    assert any('Extraction complete' in x and '100.0%' in x for x in messages)
    with ZipFile(archive,'w') as z:z.writestr('../outside',b'bad')
    with pytest.raises((ValueError,RuntimeError)): dep.extract(archive,dest,messages.append)
    assert not (tmp_path/'outside').exists()


def test_actual_streaming_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'example.org'}})
    cfg=dep.target('testhost'); messages=[]; fake=Mock();fake.say=messages.append
    ssh=dep.SSH(cfg,fake); ssh.incoming=str(tmp_path/'incoming');Path(ssh.incoming).mkdir()
    # Same stdin streaming/checksum shell, on a disposable local receiver.
    monkeypatch.setattr(ssh,'command',lambda script:['sh','-c','set -eu\n'+script.replace('chgrp cinterforge ','test -f ')])
    payload=tmp_path/'payload.zip';payload.write_bytes(b'abc'*1000000)
    remote,sha=ssh.upload(payload)
    assert dep.digest(remote)==sha==dep.digest(payload)
    assert Path(remote).read_bytes()==payload.read_bytes()
    assert any('Upload verified' in x and '100.0%' in x for x in messages)


def test_world_install_preserves_played_save_and_atlas(tmp_path):
    from accept_atest import extract_fixture
    source=extract_fixture(driver.REPO/'tests/fixtures/atest.zip',tmp_path/'source')
    (source/'CinterForge').mkdir(exist_ok=True)
    data=tmp_path/'remote';(data/'Worlds').mkdir(parents=True);(data/'Backups').mkdir()
    cfg={'dataRoot':str(data),'sourceChannel':'beta'}
    archive=tmp_path/'world.zip'
    first=package_java_world(source,'atest',archive)
    entry={'folder':'atest','archive':first['sha256']+'.zip',**first}
    dep._world(cfg,archive,'atest',entry)
    destination=data/'Worlds/atest'; marker=destination/'play.txt';marker.write_text('remote play')
    dep._world(cfg,archive,'atest',entry);assert marker.read_text()=='remote play'
    (source/'local.txt').write_text('new revision'); second=package_java_world(source,'atest',archive)
    entry2={'folder':'atest','archive':second['sha256']+'.zip',**second}
    with pytest.raises(RuntimeError,match='Preserving locally modified'): dep._world(cfg,archive,'atest',entry2)
    assert marker.read_text()=='remote play'
    html=tmp_path/'map.htm';html.write_text('<html>Atlas</html>')
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps({'schema':'cinterforge.craftmaster.atlas.v1','files':{'atest.htm':{'bytes':html.stat().st_size,'sha256':dep.digest(html)}}}))
    atlas=tmp_path/'atlas.zip';dep.zip_files({'atest.htm':html,'AtlasManifest.json':manifest},atlas,lambda _:None)
    dep._atlas(cfg,atlas,'atest',{'folder':'atest'})
    assert (destination/'CinterForge/HostedAtlas/atest.htm').read_bytes()==html.read_bytes()
    assert marker.read_text()=='remote play'
    # An unlisted file, including a world archive, cannot enter HostedAtlas.
    with ZipFile(atlas,'a') as z:z.writestr('world.zip',b'not an atlas')
    with pytest.raises(RuntimeError,match='inventory'): dep._atlas(cfg,atlas,'atest',{'folder':'atest'})
    assert (destination/'CinterForge/HostedAtlas/atest.htm').read_bytes()==html.read_bytes()
    management=Mock();management.rows={'a':{'edition':'java','path':str(destination)}}
    preview=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=management)
    preview.bind_address='127.0.0.1'
    with preview:
        conn=http.client.HTTPConnection('127.0.0.1',preview.server.server_port,timeout=5)
        conn.request('GET','/published/atest/Output/atest.htm');res=conn.getresponse();assert res.status==200;assert res.read()==html.read_bytes()
        conn.request('GET','/published/atest/Output/atest.htm',headers={'Host':'malicious.example'});res=conn.getresponse();assert res.status==403;res.read()
        conn.request('GET','/published/atest/Output/world.zip');res=conn.getresponse();assert res.status==404;res.read();conn.close()


def test_actual_streaming_download(tmp_path,monkeypatch):
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'example.org'}})
    cfg=dep.target('testhost'); messages=[]; fake=Mock();fake.say=messages.append
    ssh=dep.SSH(cfg,fake)
    monkeypatch.setattr(ssh,'command',lambda script:['sh','-c','set -eu\n'+script])
    remote=tmp_path/'remote.zip'; remote.write_bytes(b'actual bytes'*200000)
    result=tmp_path/'received.zip';ssh.download(str(remote),result)
    assert result.read_bytes()==remote.read_bytes()
    assert any('Download SHA-256 verified' in x and '100.0%' in x for x in messages)
    with pytest.raises((RuntimeError,subprocess.CalledProcessError)):
        link=tmp_path/'alias.zip';link.symlink_to(remote);ssh.download(str(link),tmp_path/'unsafe.zip')


def test_direct_bedrock_no_copy_and_reject_legacy(tmp_path,monkeypatch):
    from data.CinterForgeLifecycleBedrock import CinterForgeLifecycleBedrock
    from data.CinterForgeBedrockAccess import managed_world_target
    builds=tmp_path/'Builds';builds.mkdir()
    source=tmp_path/'Java/CinterForge/Bedrock/Export';source.mkdir(parents=True)
    with ZipFile(driver.REPO/'data/MCTemplate.mcworld') as z:
        for name in z.namelist():
            if not name.startswith('__MACOSX/') and not name.endswith('/'):z.extract(name,source)
    manager=CinterForgeLifecycleBedrock(builds,'linux',app='CinterForgeCraftMaster')
    manager.run_root.mkdir(parents=True)
    monkeypatch.setattr(manager,'accepted',lambda:True);monkeypatch.setattr(manager,'installed',lambda:True)
    monkeypatch.setattr(manager,'_live_session_locked',lambda:(None,False,False))
    monkeypatch.setattr(manager,'_prepare_run_tree',lambda:None);monkeypatch.setattr(manager,'status',lambda:{'running':False})
    copy=Mock(side_effect=AssertionError('World copy forbidden'));monkeypatch.setattr(manager,'_safe_world_copy',copy)
    world={'name':'Export','folder':'Export','path':str(source),'root':str(source.parent)}
    legacy=manager.run_root/'worlds'/('CinterForge-'+__import__('hashlib').sha256(str(source).encode()).hexdigest()[:12])
    legacy.parent.mkdir();legacy.symlink_to(source)
    state=manager.run_world('Export',launch=False,source_world=world,direct=True)
    alias=Path(state['active_world']);assert alias.name=='Export' and alias.is_symlink() and alias.resolve()==source
    assert not legacy.is_symlink()
    assert managed_world_target(manager.run_root,alias,direct_source=source)==source
    assert manager._server_configuration()['level-name']==alias.name
    (alias/'test-played-state.txt').write_text('played');assert (source/'test-played-state.txt').read_text()=='played'
    manager.run_world('Export',launch=False,source_world=world,direct=True);copy.assert_not_called()
    with pytest.raises(RuntimeError): managed_world_target(manager.run_root,alias)
    alias.unlink();alias.mkdir();(alias/'keep').write_text('old gameplay')
    with pytest.raises(RuntimeError,match='Independent|independent'): manager.run_world('Export',launch=False,source_world=world,direct=True)
    assert (alias/'keep').read_text()=='old gameplay';copy.assert_not_called()
    import shutil
    shutil.rmtree(alias);legacy.mkdir();(legacy/'keep').write_text('legacy gameplay')
    with pytest.raises(RuntimeError,match='Independent|independent'): manager.run_world('Export',launch=False,source_world=world,direct=True)
    assert (legacy/'keep').read_text()=='legacy gameplay';copy.assert_not_called()


def test_roundtrip_complete_world_and_conflicts(tmp_path,monkeypatch):
    from accept_atest import extract_fixture
    from contextlib import nullcontext
    from shutil import copyfile
    local_saves=tmp_path/'local';local_saves.mkdir()
    source=extract_fixture(driver.REPO/'tests/fixtures/atest.zip',local_saves/'Extracted')
    source=source.rename(local_saves/'atest')
    remote_data=tmp_path/'remote';(remote_data/'Worlds').mkdir(parents=True);(remote_data/'Backups').mkdir()
    remote=remote_data/'Worlds/atest'; cfg={'dataRoot':str(remote_data),'host':'example.org','sshPort':22,'installRoot':'/opt/cinterforge'}
    scratch=tmp_path/'scratch';scratch.mkdir()
    monkeypatch.setattr(driver,'java_saves_root',lambda:local_saves)
    monkeypatch.setattr(driver,'bedrock_host_lock',lambda *a:nullcontext())
    monkeypatch.setattr(dep,'_unit_active',lambda:False)
    manager=Mock();manager.status.return_value={'running':False};manager.run_root=tmp_path/'run';monkeypatch.setattr(driver,'standalone_manager',lambda t:manager)
    class Transport:
        data=str(remote_data)
        def __init__(self):self.cfg=cfg
        def upload(self,path):return str(path),dep.digest(path)
        def download(self,remote,path):copyfile(remote,path)
        def operation(self,controller,action,*args):
            if action=='sync-push-check':dep._remote_push_check(cfg,*args)
            elif action=='sync-push':
                archive,sha,folder,expected=args;assert dep.digest(archive)==sha
                dep._remote_push(cfg,Path(archive),folder,None if expected=='-' else expected)
            elif action=='sync-pull':dep._remote_retrieve(cfg,*args)
            elif action=='sync-clean':
                transfer=remote_data/'Backups'/('Transfer-'+args[0]);(transfer/'World.zip').unlink();(transfer/'WorldSnapshot.json').unlink();transfer.rmdir()
            else:raise AssertionError(action)
    ssh=Transport()
    def push(replace=False):
        with tempfile.TemporaryDirectory(dir=scratch) as d:dep._local_push(ssh,driver,None,source,Path(d),replace_existing=replace)
    def pull(replace=False):
        with tempfile.TemporaryDirectory(dir=scratch) as d:dep._local_pull(ssh,driver,None,'atest',Path(d),replace_existing=replace)
    push();assert dep._world_revision(source)==dep._world_revision(remote)
    (remote/'collaboration.txt').write_text('remote edit')
    # Actual template world files are stored only in the world-local Bedrock directory.
    converted=remote/'CinterForge/Bedrock/atest';converted.mkdir(parents=True)
    with ZipFile(driver.REPO/'data/MCTemplate.mcworld') as z:
        for name in z.namelist():
            if not name.startswith('__MACOSX/') and not name.endswith('/'):z.extract(name,converted)
    (converted/'played.txt').write_text('bedrock gameplay state')
    sounds=remote/'CinterForge/Sounds';sounds.mkdir();(sounds/'Atlas.mp3').write_bytes(b'fixture audio')
    with pytest.raises(RuntimeError,match='Remote world has changed'):push()
    pull();assert (source/'collaboration.txt').read_text()=='remote edit'
    assert (source/'CinterForge/Bedrock/atest/played.txt').read_text()=='bedrock gameplay state'
    assert (source/'CinterForge/Sounds/Atlas.mp3').read_bytes()==b'fixture audio'
    (source/'local-edit.txt').write_text('local edit');push();assert (remote/'local-edit.txt').read_text()=='local edit'
    (source/'local-edit.txt').write_text('conflicting local edit');(remote/'collaboration.txt').write_text('conflicting remote edit')
    with pytest.raises(RuntimeError,match='Local world has untracked or changed'):pull()
    assert (source/'local-edit.txt').read_text()=='conflicting local edit'
    assert (remote/'collaboration.txt').read_text()=='conflicting remote edit'
    assert list((remote_data/'Worlds/CinterForge/Backups').iterdir())
    assert list((local_saves/'CinterForge/Backups').iterdir())
    pull(replace=True);assert (source/'collaboration.txt').read_text()=='conflicting remote edit'
    assert any((d/'local-edit.txt').is_file() and (d/'local-edit.txt').read_text()=='conflicting local edit' for d in (local_saves/'CinterForge/Backups').iterdir())
    (remote/'collaboration.txt').write_text('new remote edit');(source/'local-edit.txt').write_text('force push edit')
    push(replace=True);assert (remote/'local-edit.txt').read_text()=='force push edit'
    assert any((d/'collaboration.txt').is_file() and (d/'collaboration.txt').read_text()=='new remote edit' for d in (remote_data/'Worlds/CinterForge/Backups').iterdir())


def test_direct_reconversion_preserves_or_moves_played_save(tmp_path,monkeypatch):
    from zipfile import ZipFile
    from data.CinterForgeBedrockAccess import managed_world_target
    saves=tmp_path/'Worlds';world=saves/'Java World';world.mkdir(parents=True);(world/'level.dat').touch()
    archive=world/'CinterForge/Worlds/Export/Export.mcworld';archive.parent.mkdir(parents=True)
    story='STORY-Lets-All-Go-to-the-Lobby';driver.write_json(world/'CinterForge/WorldDesign.json',{'story_id':story})
    state=world/'CinterForge/StorySessions'/story/'bedrock';state.mkdir(parents=True);(state/'offline.json').write_text('score')
    def conversion(payload):
        with ZipFile(archive,'w') as z:
            z.writestr('level.dat',payload);z.writestr('db/CURRENT','MANIFEST-000001');z.writestr('db/MANIFEST-000001',payload)
    conversion('first');cache=driver.install_converted_bedrock_world(archive,'Export');(cache/'played.txt').write_text('old gameplay')
    manager=Mock();manager._world_settings.return_value={};manager.run_root=tmp_path/'server';(manager.run_root/'worlds').mkdir(parents=True)
    alias=manager.run_root/'worlds'/cache.name;alias.symlink_to(cache)
    copy=Mock(side_effect=AssertionError('copy forbidden'));manager._safe_world_copy=copy
    monkeypatch.setattr(driver,'direct_bedrock_host',lambda:True);monkeypatch.setattr(driver,'java_saves_root',lambda:saves)
    control=driver.CraftMasterManagement('linux',tmp_path/'binary',tmp_path,manager)
    monkeypatch.setattr(control,'require_stopped',lambda:None);monkeypatch.setattr(driver,'convert_selected_world',lambda *a,**kw:{'mcworld':archive})
    row={'edition':'java','export':'Export','path':str(world),'dimensions':['overworld']}
    conversion('second');control.convert(row,replace_gameplay=False)
    assert driver.direct_converted_world(archive,'Export')==cache and (cache/'played.txt').read_text()=='old gameplay'
    assert (state/'offline.json').read_text()=='score'
    old_inode=cache.stat().st_ino
    with patch.object(driver,'install_converted_bedrock_world',side_effect=RuntimeError('install failed')):
        with pytest.raises(RuntimeError,match='install failed'):control.convert(row,replace_gameplay=True)
    assert cache.stat().st_ino==old_inode and (cache/'played.txt').read_text()=='old gameplay'
    assert (state/'offline.json').read_text()=='score'
    control.convert(row,replace_gameplay=True)
    assert not state.exists()
    backups=list((saves/'CinterForge/Backups').iterdir());assert len(backups)==1 and backups[0].stat().st_ino==old_inode
    assert (backups[0]/'played.txt').read_text()=='old gameplay' and (alias/'level.dat').read_text()=='second'
    assert managed_world_target(manager.run_root,alias,direct_source=cache)==cache;copy.assert_not_called()


@pytest.mark.parametrize('password', ['', None, 42, 'line\nbreak', 'line\rbreak', 'null\0byte'])
def test_reject_invalid_ssh_password(password,monkeypatch):
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'example.org','sshPassword':password}})
    with pytest.raises(ValueError,match='sshPassword must be'): dep.target('testhost')


def test_password_and_explicit_key_are_mutually_exclusive(tmp_path,monkeypatch):
    key=tmp_path/'key';key.write_text('fixture')
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'example.org','sshKey':str(key),'sshPassword':'fixture'}})
    with pytest.raises(ValueError,match='not both'): dep.target('testhost')
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'example.org','sshKey':str(key)}})
    ssh=dep.SSH(dep.target('testhost'),driver)
    with ssh.authentication(tmp_path):
        assert ssh.process_options()=={} and 'BatchMode=yes' in ssh.args and str(key) in ssh.args
        assert not (tmp_path/'SSHAskPass').exists()


@pytest.mark.skipif(__import__('os').name!='posix',reason='POSIX OpenSSH askpass helper')
def test_password_askpass_command_upload_download_and_cleanup(tmp_path,monkeypatch,capsys):
    import os, sys
    secret="fixture ' $ ` \\"+chr(0x2603)+" trailing "
    config=tmp_path/'config.json';config.write_text(json.dumps({'deployments':{'testhost':{'host':'example.org','sshPassword':secret}}}))
    config.chmod(0o600);monkeypatch.setattr(dep,'config_path',lambda:config)
    # Exercise the actual local askpass process and streaming command paths with
    # a disposable SSH client stand-in. No actual SSH daemon or network here.
    bin_dir=tmp_path/'bin';bin_dir.mkdir();shim=bin_dir/'ssh'
    shim.write_text('#!'+sys.executable+'\n'+r'''
import json, os, subprocess, sys
if sys.argv[1:] == ['-V']:
    print('OpenSSH_9.9p1',file=sys.stderr);sys.exit(0)
assert 'StrictHostKeyChecking=yes' in sys.argv
assert 'BatchMode=no' in sys.argv and 'PreferredAuthentications=password' in sys.argv
assert 'PubkeyAuthentication=no' in sys.argv and 'KbdInteractiveAuthentication=no' in sys.argv
assert 'NumberOfPasswordPrompts=1' in sys.argv and 'ControlPath=none' in sys.argv
assert os.environ['SSH_ASKPASS_REQUIRE']=='force'
with open(os.environ['TEST_CONFIG'],encoding='utf-8') as f:
    secret=json.load(f)['deployments']['testhost']['sshPassword']
assert all(secret not in arg for arg in sys.argv)
assert all(secret not in value for value in os.environ.values())
password=subprocess.check_output([os.environ['SSH_ASKPASS'],"root@example.org's password: "],stdin=subprocess.DEVNULL)
assert password==secret.encode('utf-8')+b'\n'
script=sys.argv[-1].replace('chgrp cinterforge ', 'test -f ')
os.execv('/bin/sh',['sh','-c',script])
''');shim.chmod(0o700)
    monkeypatch.setenv('PATH',str(bin_dir)+os.pathsep+os.environ.get('PATH',''))
    monkeypatch.setenv('TEST_CONFIG',str(config))
    cfg=dep.target('testhost');ssh=dep.SSH(cfg,driver,name='testhost')
    scratch=tmp_path/'scratch';scratch.mkdir();helper=scratch/'SSHAskPass'
    ssh.incoming=str(tmp_path/'incoming');Path(ssh.incoming).mkdir()
    assert '-i' not in ssh.args
    with pytest.raises(RuntimeError,match='not initialized'):ssh.process_options()
    with ssh.authentication(scratch):
        assert helper.stat().st_mode&0o777==0o700 and secret not in helper.read_text()
        assert secret not in str(ssh.args) and secret not in str(ssh.env)
        for prompt in ('Are you sure you want to continue connecting (yes/no)?','Enter passphrase for key:'):
            rejected=subprocess.run([str(helper),prompt],env=ssh.env,capture_output=True)
            assert rejected.returncode!=0 and not rejected.stdout and not rejected.stderr
        rejected=subprocess.run([str(helper),"root@example.org's password: "],env={**ssh.env,'SSH_ASKPASS_PROMPT':'confirm'},capture_output=True)
        assert rejected.returncode!=0 and not rejected.stdout
        ssh.run('printf command-ok','Password command fixture')
        source=tmp_path/'source.zip';source.write_bytes(b'\x00fixture'*200000)
        remote,sha=ssh.upload(source);received=tmp_path/'received.zip';ssh.download(remote,received)
        assert received.read_bytes()==source.read_bytes() and sha==dep.digest(received)
        # Remote controller settings and direct browser URL do not contain secrets.
        with patch.object(ssh,'run') as execute:
            ssh.operation('/opt/cinterforge/controller','test','archive','sha')
            assert secret not in str(execute.call_args) and 'sshPassword' not in str(execute.call_args)
        with patch("webbrowser.open",return_value=True) as open_browser:
            ssh.report_url(launch=True)
            open_browser.assert_called_once_with("http://example.org:20330/")
        config.write_text(json.dumps({'deployments':{'testhost':{'host':'other.example.org','sshPassword':secret}}}))
        rejected=subprocess.run([str(helper),"root@example.org's password: "],env=ssh.env,capture_output=True)
        assert rejected.returncode!=0 and not rejected.stdout and not rejected.stderr
    assert not helper.exists() and ssh.env is None
    output=capsys.readouterr();assert secret not in output.out+output.err
    assert 'command-ok' in output.out and 'Download SHA-256 verified' in output.out
    with pytest.raises(RuntimeError,match='fixture cleanup'):
        with ssh.authentication(scratch):raise RuntimeError('fixture cleanup')
    assert not helper.exists() and ssh.env is None


def test_password_requires_supported_openssh(tmp_path,monkeypatch):
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'example.org','sshPassword':'fixture'}})
    ssh=dep.SSH(dep.target('testhost'),driver,name='testhost')
    if __import__('os').name!='posix':
        with pytest.raises(RuntimeError,match='macOS or Linux'): 
            with ssh.authentication(tmp_path):pass
        return
    monkeypatch.setattr(dep.subprocess,'run',lambda *a,**k:subprocess.CompletedProcess(a,0,'OpenSSH_8.3p1'))
    with pytest.raises(RuntimeError,match='8.4 or newer'):
        with ssh.authentication(tmp_path):pass
    assert not (tmp_path/'SSHAskPass').exists()


def test_deployed_world_registry_and_owned_dns(monkeypatch):
    from lifecycle import deployment_registry as reg
    import hashlib
    cfg={'host':'192.0.2.9','publicHost':'candlewood.ucreg.io','worlds':['Candlewood']}
    settings=('ucreg.io','a'*32,'not-a-real-token',{})
    objects={}; records={}; requests=[]
    def r2_request(cfg,method,key='',body=b'',headers=None,**kw):
        if method=='GET':
            if key not in objects: raise RuntimeError('R2 GET '+key+' failed: HTTP 404: missing')
            value=objects[key];return 200,{'ETag':hashlib.md5(value).hexdigest()},value
        if method=='DELETE':
            objects.pop(key,None);return 204,{},b''
        assert method=='PUT';requests.append((key,headers))
        if key==reg.REGISTRY:
            if key in objects: assert headers['If-Match']==hashlib.md5(objects[key]).hexdigest()
            else: assert headers['If-None-Match']=='*'
        objects[key]=body;return 200,{},b''
    def dns(config,method,suffix='',data=None,query=None):
        if method=='GET': return [r for r in records.values() if r['name']==query['name.exact']]
        if method=='POST':
            item={**data,'id':hashlib.md5(data['name'].encode()).hexdigest()};records[item['id']]=item;return item
        if method=='DELETE':return records.pop(suffix[1:])
        raise AssertionError(method)
    report={'java_worlds':[{'name':'Candlewood','command_name':'Candlewood','id':'a'*24,'edition':'java','thumbnail':True,'atlas_url':'/atlas/'+'a'*24+'/Candlewood','public_atlas_url':'/published/Candlewood/Output/Candlewood.htm'}]}
    monkeypatch.setattr(reg.r2,'_request',r2_request);monkeypatch.setattr(reg,'dns',dns)
    monkeypatch.setattr(reg,'fetch',lambda host,path,limit:json.dumps(report).encode() if path=='/api/bedrock/report' else b'\x89PNG\r\n\x1a\nthumb')
    monkeypatch.setattr(reg.report_share,'capture',lambda d,report,icon:b'fixture card PNG')
    d=Mock()
    assert reg.publish(d,cfg,'interserver',['Candlewood'],settings)==['candlewood.ucreg.io']
    entry=json.loads(objects[reg.REGISTRY])['worlds'][0]
    assert entry['javaAddress']=='candlewood.ucreg.io:25565' and entry['bedrockAddress']=='candlewood.ucreg.io:19132'
    assert entry['atlasUrl'].startswith('http://candlewood.ucreg.io:20330/published/')
    assert reg.PREFIX+'/'+entry['thumbnail'] in objects and reg.INDEX in objects
    assert b'not-a-real-token' not in objects[reg.REGISTRY]
    share_key=reg.PREFIX+'/shares/candlewood.ucreg.io.html'
    assert entry['shareUrl'].startswith(reg.PUBLIC+'shares/candlewood.ucreg.io.html?v=')
    assert b'property="og:image"' in objects[share_key]
    assert b'http://candlewood.ucreg.io:20330/' in objects[share_key]
    assert objects[reg.PREFIX+'/report-cards/192.0.2.9.png']==b'fixture card PNG'
    reg.publish(d,cfg,'interserver',['Candlewood'],settings);assert len(records)==1
    foreign={'id':'foreign','name':'candlewood.ucreg.io','type':'A','content':'192.0.2.20','proxied':False,'comment':'other owner'}
    records['foreign']=foreign
    with pytest.raises(RuntimeError,match='ownership'):reg.unpublish(d,cfg,'interserver','Candlewood',settings)
    assert len(records)==2
    del records['foreign']
    reg.unpublish(d,cfg,'interserver','Candlewood',settings)
    assert not records and json.loads(objects[reg.REGISTRY])['worlds']==[]
    assert share_key not in objects
    records['foreign']=foreign
    auto_cfg={**cfg,'publicHost':cfg['host']}
    alias=reg.publish(d,auto_cfg,'second',['Candlewood'],settings)[0]
    assert alias.startswith('candlewood-') and alias.endswith('.ucreg.io') and records['foreign']==foreign
    reg.unpublish(d,auto_cfg,'second',None,settings);assert records=={'foreign':foreign}


def test_deployment_all_builds_and_stages_before_remote_publish(monkeypatch):
    monkeypatch.setattr(dep,'targets',lambda:{'interserver':{}})
    actions=[]
    monkeypatch.setattr(driver, 'run_platform_lifecycle', lambda target, phases: actions.append(('local', target, phases)))
    monkeypatch.setattr(dep,'local',lambda driver,action,name,world=None,**kwargs:actions.append((action,name,world,kwargs)))
    with pytest.raises(ValueError,match='password'): driver.dispatch(['all','linux','publish','interserver'])
    with pytest.raises(ValueError,match='password'): driver.dispatch(['publish','interserver'])
    assert not actions
    driver.dispatch(['all','linux','publish','interserver','fixture-password'])
    assert actions==[('local','linux',('setup','build','stage','test')),('setup','interserver',None,{}),('publish','interserver',None,{'admin_password':'fixture-password'})]
    actions.clear()
    def fail_build(target, phases):
        raise RuntimeError('fixture build failed')
    monkeypatch.setattr(driver, 'run_platform_lifecycle', fail_build)
    with pytest.raises(RuntimeError, match='fixture build failed'):
        driver.dispatch(['all','linux','publish','interserver','fixture-password'])
    assert not actions
    actions.clear();driver.dispatch(['unpublish','world','Candlewood','interserver'])
    assert actions==[('unpublish','interserver','Candlewood',{})]


def test_published_linux_download_verified(tmp_path,monkeypatch):
    import io
    from lifecycle import deployment_registry as reg
    payload=b'verified archive fixture'
    entry={'version':driver.VERSION,'platform':'linux','filename':'CinterForgeCraftMaster-linux.zip','converter_linked':True,'execution_scope':'linux-x64-guest','sha256':__import__('hashlib').sha256(payload).hexdigest(),'bytes':len(payload)}
    manifest={'schema':driver.SCHEMA,'channel':'beta','version':driver.VERSION,'artifacts':{'linux':entry}}
    calls=[]
    def open_url(request,timeout):
        calls.append(request.full_url)
        return io.BytesIO(json.dumps(manifest).encode() if request.full_url.endswith('/manifest.json') else payload)
    (tmp_path/'Incoming').mkdir();monkeypatch.setattr(dep.urllib.request,'urlopen',open_url)
    archive,checksum=dep._published_build({'dataRoot':str(tmp_path),'sourceChannel':'beta'})
    assert archive.read_bytes()==payload and checksum==entry['sha256']
    assert all(url.startswith('https://cinterforge.ucreg.io/CinterForgeCraftMaster/Distribution/beta/') for url in calls)
    entry['sha256']='0'*64
    with pytest.raises(RuntimeError,match='checksum'):dep._published_build({'dataRoot':str(tmp_path),'sourceChannel':'beta'})


def test_content_channel_publisher_commits_after_package_verification(tmp_path,monkeypatch):
    """Transport ordering with an isolated R2/CDN fixture, not live CDN acceptance."""
    import io
    from lifecycle import minecraft_data as cm, r2_transport as r2
    archive=tmp_path/'Content.zip'
    with ZipFile(archive,'w') as package: package.writestr('Content.json','{}')
    record=cm.content_receipt(archive); store={}; events=[]
    monkeypatch.setattr(driver,'ROOT',tmp_path)
    (tmp_path/'Intermediates').mkdir()
    monkeypatch.setattr(driver,'build_content',lambda:archive)
    monkeypatch.setattr(driver,'cloudflare_config',lambda bucket:{'bucket':bucket})
    monkeypatch.setattr(r2,'_cache_purge_settings',lambda cfg:None)
    monkeypatch.setattr(r2,'purge_bucket_cache',lambda cfg:events.append('purge'))
    monkeypatch.setattr(r2,'_list_remote',lambda cfg,prefix:{k[len(prefix)+1:]:{} for k in store if k.startswith(prefix+'/')})
    def put(cfg,key,path):
        assert cfg['bucket']=='cinterforge'; events.append(('put',key)); store[key]=path.read_bytes()
    def get(cfg,key,path,expected_size):
        assert len(store[key])==expected_size; events.append(('get',key)); path.write_bytes(store[key])
    def cdn(req,timeout):
        key=req.full_url.removeprefix(cm.content_artifacts().PUBLIC_WORLD_ORIGIN)
        events.append(('cdn',key)); return io.BytesIO(store[key])
    monkeypatch.setattr(r2,'_put_file',put); monkeypatch.setattr(r2,'_get_file',get)
    monkeypatch.setattr(driver.urllib.request,'urlopen',cdn)
    for channel in ('beta','release'):
        driver.publish_content_channel(channel, projects=False)
        prefix=cm.content_prefix(channel); package=prefix+'/'+record['sha256']+'.zip'; catalog=prefix+'/catalog.json'
        assert json.loads(store[catalog])==record
        assert events.index(('put',package))<events.index(('get',package))<events.index(('cdn',package))<events.index(('put',catalog))<events.index(('cdn',catalog))
    prior=dict(store)
    def corrupt(req,timeout): return io.BytesIO(b'corrupt')
    monkeypatch.setattr(driver.urllib.request,'urlopen',corrupt)
    with pytest.raises(RuntimeError,match='checksum mismatch'): driver.publish_content_channel('beta', projects=False)
    assert store==prior


def test_public_management_bind_and_same_origin(tmp_path,monkeypatch):
    management=Mock()
    preview=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=management)
    assert preview.bind_address=='0.0.0.0'
    from email.message import Message
    handler=Mock();handler.client_address=('192.0.2.5',1234);handler.headers=Message();handler.headers['Host']='candlewood.ucreg.io';handler.headers['Origin']='https://candlewood.ucreg.io';handler.headers['X-Forwarded-Proto']='https'
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','candlewood.ucreg.io');monkeypatch.setenv('CINTER_DEPLOY_ADMIN_HTTPS_PROXY','1')
    assert not preview.management_authorized(handler,write=True)
    assert not preview.admin_https(handler)
    handler.client_address=('127.0.0.1',1234)
    preview.server=Mock(server_port=20330)
    preview.admin_verifier=dep.admin_verifier('test-pass')
    assert preview.admin_verifier!=dep.admin_verifier('test-pass')
    assert preview.login(handler,'wrong')[0]==403
    status,token=preview.login(handler,'test-pass');assert status==303
    handler.headers['Cookie']='craftmaster_admin='+token
    assert preview.management_authorized(handler,write=True)
    handler.headers.replace_header('Origin','https://other.example')
    assert not preview.management_authorized(handler,write=True)
    preview.admin_sessions.clear();assert not preview.management_authorized(handler)


def test_report_share_metadata_and_first_card():
    from lifecycle import report_share as share
    first={'command_name':'A & <World>','edition':'java','id':'a'*24,'thumbnail':False}
    second={'command_name':'Second','edition':'java','id':'b'*24,'thumbnail':False}
    report={'java_worlds':[first,second],'worlds':[]}
    html=share.report_metadata(b'<html><head></head><body></body></html>',report,'world.example.org')
    assert b'A &amp; &lt;World&gt; | CinterForge CraftMaster' in html
    assert b'https://cinterforge.ucreg.io/CinterForgeCraftMaster/Deployments/report-cards/world.example.org.png' in html
    assert b'Second' not in html
    assert share.report_metadata(b'<head></head>',{'java_worlds':[],'worlds':[]},'world.example.org')==b'<head></head>'
    with pytest.raises(ValueError):share.card_key('../bad')
    capture=share.capture_html(driver.REPO/'data/BedrockReport',report,b'')
    assert 'Capture is read only' in capture and "connect-src 'none'" in capture
    assert 'function worldCard(world)' in capture and 'data:image/png;base64,' in capture
    assert 'window.fetch=async' in capture
    assert 'header,aside,footer,main h2' in capture
    assert 'id="worlds"' in capture
    assert share.preview_world({'java_worlds':[],'worlds':[second]})==second
    for selection, expected in [(second['id'],second), (None,first), ('missing',first)]:
        current_report=dict(report,selected=selection)
        assert share.preview_world(current_report)==expected
        html=share.report_metadata(b'<head></head>',current_report,'world.example.org')
        from html import escape
        assert escape(expected['command_name']).encode() in html
        capture=share.capture_html(driver.REPO/'data/BedrockReport',current_report,b'')
        import base64,re
        snapshot=json.loads(base64.b64decode(re.search(r'atob\("([A-Za-z0-9+/=]+)"\)',capture).group(1)))
        assert snapshot['java_worlds']==[expected] and snapshot['worlds']==[]
    bedrock=dict(second,edition='bedrock',id='c'*24)
    assert share.preview_world(dict(report,worlds=[bedrock],selected=bedrock['id']))==bedrock
    assert share.preview_world({'java_worlds':[],'worlds':[]}) is None



def test_native_vps_nethernet_launch_and_firewall(tmp_path,monkeypatch):
    (tmp_path/'Builds').mkdir()
    monkeypatch.setattr(driver,'BUILDS',tmp_path/'Builds')
    monkeypatch.setattr(driver,'native_target',lambda:'linux')
    monkeypatch.setenv('CINTER_DEPLOY_DIRECT_BEDROCK','1')
    monkeypatch.setenv('CINTER_DEPLOY_SHARE_HOST','192.0.2.9')
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','world.example.org')
    manager=driver.standalone_manager('linux')
    display=manager.run_root/'.cinter/display-runtime';display.mkdir(parents=True)
    (display/'enabled').touch();(display/'standalone.json').write_text('{}')
    props=manager.run_root/'server.properties'
    props.write_text('# keep this\nserver-name=My World\nlevel-name=Preserved\nmax-players=10\ntransport=raknet\nserver-port=19135\nserver-ip=127.0.0.1\n# server-udp-ports=optional\n')
    cmd,env=manager._run_command()
    text=props.read_text()
    assert '# server-udp-ports=optional\n' in text
    assert not any(line.startswith('server-udp-ports=') for line in text.splitlines())
    assert 'server-port=19132\n' in text and 'transport=nethernet\n' in text and 'server-ip=\n' in text
    assert '# keep this\nserver-name=My World\nlevel-name=Preserved\nmax-players=10\n' in text
    assert cmd[-1]==str(display/'launch.py') and not env
    before=props.stat().st_mtime_ns;manager._run_command();assert props.stat().st_mtime_ns==before
    # Normal native desktop launch must not change existing networking.
    monkeypatch.delenv('CINTER_DEPLOY_DIRECT_BEDROCK')
    props.write_text('transport=raknet\nserver-port=19135\n');manager._run_command()
    assert props.read_text()=='transport=raknet\nserver-port=19135\n'
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'192.0.2.9'}})
    ssh=dep.SSH(dep.target('testhost'),driver)
    with patch.object(ssh,'run') as execute:
        ssh.open_service_ports()
        shell=execute.call_args.args[0]
        assert all('ufw allow '+port in shell for port in ('20300:20399/tcp','25565/tcp','19132/tcp','19132/udp'))
        assert 'ufw enable' not in shell and 'set -e' in shell
        assert '19140' not in shell


def test_deployment_bedrock_preserves_explicit_udp_mapping(tmp_path,monkeypatch):
    props=tmp_path/'server.properties'
    props.write_text('transport=raknet\nserver-udp-ports=49152-49200\nonline-mode=true\n')
    monkeypatch.delenv('CINTER_DEPLOY_SHARE_HOST',raising=False)
    dep.configure_bedrock_network(tmp_path)
    text=props.read_text()
    assert 'server-udp-ports=49152-49200\n' in text
    assert 'transport=nethernet\n' in text and 'online-mode=true\n' in text


def test_direct_start_uses_playable_save_without_atlas_or_archive(tmp_path,monkeypatch):
    world=tmp_path/'Candlewood';world.mkdir();(world/'level.dat').touch()
    archive=world/'CinterForge/Worlds/Candlewood/Candlewood.mcworld';archive.parent.mkdir(parents=True)
    with ZipFile(archive,'w') as z:
        z.writestr('level.dat','gameplay');z.writestr('db/CURRENT','MANIFEST-000001');z.writestr('db/MANIFEST-000001','db')
    cache=driver.direct_converted_world(archive,'Candlewood',compare_archive=False)
    archive.unlink()
    monkeypatch.setattr(driver,'direct_bedrock_host',lambda:True)
    monkeypatch.setattr(driver,'select_java_world',lambda *a:(world,['overworld'],'Candlewood'))
    manager=Mock();manager.list_worlds.return_value={'worlds':[]}
    with patch.object(driver,'verify_converted_world',side_effect=AssertionError('Atlas must not be checked')), patch.object(driver,'sha',side_effect=AssertionError('Archive must not be hashed')), patch.object(driver,'install_converted_bedrock_world',side_effect=AssertionError('Do not copy existing save')):
        result=driver.select_bedrock_source(manager,'Candlewood',None,None)
        assert Path(result['path'])==cache
        assert (cache/'level.dat').read_text()=='gameplay'


def test_live_world_push_new_then_inactive_replacement(tmp_path,monkeypatch):
    from contextlib import contextmanager
    import hashlib
    saves=tmp_path/'Worlds';saves.mkdir();source=tmp_path/'Local'/'CinterForge TestGrounds';source.mkdir(parents=True)
    (source/'level.dat').write_bytes(b'fixture');(source/'region').mkdir();(source/'region/r.0.0.mca').write_bytes(b'region');(source/'edit.txt').write_text('first')
    candle=saves/'Candlewood';candle.mkdir();(candle/'level.dat').write_bytes(b'active')
    destination=saves/source.name
    cfg={'dataRoot':str(tmp_path)};scratch=tmp_path/'Scratch';scratch.mkdir()
    key=lambda p:hashlib.sha256(('java:'+str(p)).encode()).hexdigest()[:24]
    status={'selected':key(candle),'java_status':'running','bedrock_status':'running'}
    monkeypatch.setattr(dep,'_unit_active',lambda:True);monkeypatch.setattr(dep,'_report',lambda:dict(status))
    calls=[]
    @contextmanager
    def lock(edition='Bedrock'):
        assert edition=='WorldTransfer', 'must never acquire service lifetime locks'
        calls.append(edition);yield
    monkeypatch.setattr(driver,'bedrock_host_lock',lock)
    manager=Mock();manager.status.return_value={'running':True};manager.run_root=tmp_path/'Run'
    monkeypatch.setattr(driver,'standalone_manager',lambda _:manager)
    archive=scratch/'World.zip';manifest=dep._snapshot(source,archive,scratch,lambda _:None)
    dep._remote_push_check(cfg,source.name)
    dep._remote_push(cfg,archive,source.name,None)
    assert (destination/'edit.txt').read_text()=='first' and not calls
    assert (candle/'level.dat').read_bytes()==b'active'
    with pytest.raises(RuntimeError,match='updated CraftMaster'):dep._remote_push_check(cfg,source.name)
    status.update(world_push_guard=True,java_world_id=key(candle),bedrock_world_id=key(candle))
    (source/'edit.txt').write_text('second');archive.unlink()
    dep._snapshot(source,archive,scratch,lambda _:None)
    dep._remote_push_check(cfg,source.name)
    dep._remote_push(cfg,archive,source.name,manifest['revision'])
    assert (destination/'edit.txt').read_text()=='second' and calls
    assert (candle/'level.dat').read_bytes()==b'active'
    assert any(p.is_dir() for p in (saves/'CinterForge/Backups').iterdir())
    status['java_world_id']=key(destination)
    with pytest.raises(RuntimeError,match='Stop Java'):dep._remote_push_check(cfg,source.name)
    status['java_world_id']=key(candle);status['bedrock_world_id']=key(destination)
    with pytest.raises(RuntimeError,match='Stop Bedrock'):dep._remote_push_check(cfg,source.name)
    status['bedrock_world_id']=None
    with pytest.raises(RuntimeError,match='unknown session'):dep._remote_push_check(cfg,source.name)
    assert (destination/'edit.txt').read_text()=='second'


def test_push_rechecks_target_after_extraction(tmp_path,monkeypatch):
    from contextlib import nullcontext
    import hashlib
    saves=tmp_path/'Worlds';saves.mkdir();source=tmp_path/'Local'/'Target';source.mkdir(parents=True)
    (source/'level.dat').write_bytes(b'new');(source/'region').mkdir();(source/'region/r.0.0.mca').write_bytes(b'region');destination=saves/'Target';destination.mkdir();(destination/'level.dat').write_bytes(b'old');(destination/'region').mkdir();(destination/'region/r.0.0.mca').write_bytes(b'old region')
    cfg={'dataRoot':str(tmp_path)};scratch=tmp_path/'Scratch';scratch.mkdir()
    archive=scratch/'World.zip';dep._snapshot(source,archive,scratch,lambda _:None)
    status={'world_push_guard':True,'java_status':'stopped','bedrock_status':'stopped'}
    monkeypatch.setattr(dep,'_unit_active',lambda:True);monkeypatch.setattr(dep,'_report',lambda:dict(status))
    monkeypatch.setattr(driver,'bedrock_host_lock',lambda *a:nullcontext())
    manager=Mock();manager.status.return_value={'running':False};manager.run_root=tmp_path/'Run';monkeypatch.setattr(driver,'standalone_manager',lambda _:manager)
    unpack=dep._unpack_snapshot
    def changing(*args):
        result=unpack(*args);status.update(java_status='starting',java_world_id=hashlib.sha256(('java:'+str(destination)).encode()).hexdigest()[:24]);return result
    monkeypatch.setattr(dep,'_unpack_snapshot',changing)
    with pytest.raises(RuntimeError,match='Stop Java'):dep._remote_push(cfg,archive,'Target',dep._world_revision(destination))
    assert (destination/'level.dat').read_bytes()==b'old'


def test_remote_push_dispatch_never_stops_service(tmp_path,monkeypatch):
    cfg={'installRoot':str(tmp_path),'dataRoot':str(tmp_path)}
    monkeypatch.setattr(dep.os,'geteuid',lambda:0);monkeypatch.setattr(dep,'_identity',lambda *a,**k:None)
    monkeypatch.setattr(dep,'_release',lambda c:tmp_path/'Release')
    stop=Mock(side_effect=AssertionError('No service stop or restart'));monkeypatch.setattr(dep,'_run',stop)
    idle=Mock(side_effect=AssertionError('No global idle guard'));monkeypatch.setattr(dep,'_require_idle',idle)
    archive=tmp_path/'World.zip';archive.touch();monkeypatch.setattr(dep,'_incoming',lambda *a:archive)
    service=Mock();monkeypatch.setattr(dep,'_as_service',service);refresh=Mock();monkeypatch.setattr(dep,'_refresh_world_inventory',refresh)
    dep.remote('sync-push-check',cfg,['Target']);service.assert_called_once_with(cfg,'_sync-push-check','Target')
    dep.remote('sync-push',cfg,[str(archive),'a'*64,'Target','-'])
    service.assert_called_with(cfg,'_sync-push',str(archive),'Target','-');refresh.assert_called_once();assert not archive.exists()
    stop.assert_not_called();idle.assert_not_called()


def test_preflight_precedes_world_packaging(tmp_path,monkeypatch):
    from contextlib import nullcontext
    source=tmp_path/'Target';source.mkdir();cfg={'host':'example.org','sshPort':22,'installRoot':'/opt/cinterforge','dataRoot':'/srv/cinterforge'}
    ssh=Mock();ssh.cfg=cfg;ssh.operation.side_effect=RuntimeError('Stop Java hosting target')
    monkeypatch.setattr(driver,'bedrock_host_lock',lambda *a:nullcontext())
    manager=Mock();manager.status.return_value={'running':False};monkeypatch.setattr(driver,'standalone_manager',lambda _:manager)
    snapshot=Mock();monkeypatch.setattr(dep,'_snapshot',snapshot)
    with pytest.raises(RuntimeError,match='Stop Java'):dep._local_push(ssh,driver,'controller',source,tmp_path)
    ssh.operation.assert_called_once_with('controller','sync-push-check','Target');snapshot.assert_not_called();ssh.upload.assert_not_called()


def test_management_world_mutations_share_transfer_guard(tmp_path,monkeypatch):
    # Independent open file handles exercise the real nonblocking OS guard.
    monkeypatch.setattr(driver,'ROOT',tmp_path/'Builds')
    manager=Mock();manager._world_settings.return_value={}
    control=driver.CraftMasterManagement('linux',tmp_path/'binary',tmp_path,manager)
    refresh=Mock();monkeypatch.setattr(control,'refresh',refresh)
    monkeypatch.setattr(control,'inventory',lambda:{})
    with driver.bedrock_host_lock('WorldTransfer'):
        with pytest.raises(RuntimeError,match='WorldTransfer hosting command'):control.action('refresh',{})
        with pytest.raises(RuntimeError,match='WorldTransfer hosting command'):control.atlas_edit('a'*24,'MapAnnotations.json',{})
    refresh.assert_not_called();control.action('refresh',{});refresh.assert_called_once()


def test_upload_preserves_destination_admin_and_rejects_gameplay_conflict(tmp_path,monkeypatch):
    from contextlib import nullcontext
    saves=tmp_path/'Worlds';saves.mkdir();source=tmp_path/'Local'/'Target';source.mkdir(parents=True)
    (source/'level.dat').write_bytes(b'fixture');(source/'region').mkdir();(source/'region/r.0.0.mca').write_bytes(b'region')
    access=source/'CinterForge/PlayerAccess';access.mkdir(parents=True)
    (access/'bedrock.json').write_text('source permission');(access/'java.json').write_text('source operator')
    (source/'CinterForge/WorldProperties.json').write_text('source education')
    packs=source/'CinterForge/Packs';packs.mkdir();(packs/'current.json').write_text('source pack')
    destination=saves/'Target';cfg={'dataRoot':str(tmp_path)};scratch=tmp_path/'Scratch';scratch.mkdir();archive=scratch/'World.zip'
    monkeypatch.setattr(dep,'_unit_active',lambda:False);monkeypatch.setattr(driver,'bedrock_host_lock',lambda *a:nullcontext())
    manager=Mock();manager.status.return_value={'running':False};manager.run_root=tmp_path/'Run';monkeypatch.setattr(driver,'standalone_manager',lambda _:manager)
    first=dep._snapshot(source,archive,scratch,lambda _:None);dep._remote_push(cfg,archive,'Target',None)
    assert (destination/'CinterForge/PlayerAccess/bedrock.json').read_text()=='source permission'
    baseline='content:'+dep._sync_revision(first['java'],content_only=True)
    (destination/'CinterForge/PlayerAccess/bedrock.json').write_text('remote permission')
    (destination/'CinterForge/PlayerAccess/java.json').unlink()
    (destination/'CinterForge/PlayerAccess/Players.json').write_text('remote identities')
    (destination/'CinterForge/WorldProperties.json').write_text('remote education')
    (destination/'CinterForge/Packs/current.json').write_text('remote pack')
    (source/'region/r.0.0.mca').write_bytes(b'local changed terrain');archive.unlink()
    second=dep._snapshot(source,archive,scratch,lambda _:None);dep._remote_push(cfg,archive,'Target',baseline)
    assert (destination/'region/r.0.0.mca').read_bytes()==b'local changed terrain'
    assert (destination/'CinterForge/PlayerAccess/bedrock.json').read_text()=='remote permission'
    assert not (destination/'CinterForge/PlayerAccess/java.json').exists()
    assert (destination/'CinterForge/PlayerAccess/Players.json').read_text()=='remote identities'
    assert (destination/'CinterForge/WorldProperties.json').read_text()=='remote education'
    assert (destination/'CinterForge/Packs/current.json').read_text()=='remote pack'
    dep._remote_push(cfg,archive,'Target','content:'+dep._sync_revision(second['java'],content_only=True))
    assert (destination/'CinterForge/PlayerAccess/bedrock.json').read_text()=='remote permission'
    (destination/'region/r.0.0.mca').write_bytes(b'remote played');(source/'region/r.0.0.mca').write_bytes(b'local changed again');archive.unlink()
    dep._snapshot(source,archive,scratch,lambda _:None)
    with pytest.raises(RuntimeError,match='Remote world has changed'):dep._remote_push(cfg,archive,'Target','content:'+dep._sync_revision(second['java'],content_only=True))
    assert (destination/'region/r.0.0.mca').read_bytes()==b'remote played'
    assert (destination/'CinterForge/PlayerAccess/bedrock.json').read_text()=='remote permission'


def test_last_save_download_shared_public_and_private(tmp_path, monkeypatch):
    from accept_atest import extract_fixture
    saves=tmp_path/'Worlds';saves.mkdir();(tmp_path/'Backups').mkdir()
    source=extract_fixture(driver.REPO/'tests/fixtures/atest.zip',saves/'Extracted').rename(saves/'atest')
    monkeypatch.setattr(driver,'java_saves_root',lambda:saves)
    monkeypatch.setattr(dep,'_assert_no_legacy_played',lambda *a:None)
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
    marker=source/'CinterForge/HostedAtlas/AtlasManifest.json';marker.parent.mkdir(parents=True);marker.write_text(json.dumps({'files':{'atest.htm':{}}})); (marker.parent/'atest.htm').write_text('<html data-read-only="true"><header><h1>atest</h1></header></html>')
    record=dep.save_hosted_world(source,lambda _:None)
    archive,_=dep.saved_hosted_world(source)
    assert dep.saved_hosted_world(source,public=True) is None
    key='a'*24; management=Mock();management.selected=key
    row={'id':key,'edition':'java','path':str(source),'export':'atest','name':'atest','current':False}
    management.rows={key:row};management.inventory.return_value={'selected':key}
    preview=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=management,hosted_catalog={'worlds':[row]})
    def fetch(path,headers=None):
        conn=http.client.HTTPConnection('127.0.0.1',preview.server.server_port,timeout=10)
        conn.request('GET',path,headers=headers or {});r=conn.getresponse();result=(r.status,r.read());conn.close();return result
    private='/api/craftmaster/world/save/'+key
    public='/published/atest/Output/last-save.zip'
    with preview:
        assert fetch(private)==(200,archive.read_bytes())
        assert fetch(private,{'Host':'example.org'})[0]==403
        assert fetch(private,{'X-Forwarded-For':'192.0.2.1'})[0]==403
        assert fetch(public)[0]==404
        assert public.encode() not in fetch('/',{'Host':'example.org'})[1]
        assert private.encode() in fetch('/')[1]
        assert fetch('/api/bedrock/world/icon?id='+key,{'Host':'example.org'})[0]==200
        assert b'last-save.zip' not in fetch('/published/atest/Output/atest.htm')[1]
        record=dep.save_hosted_world(source,lambda _:None,public=True)
        archive,_=dep.saved_hosted_world(source)
        assert fetch(public,{'Host':'example.org'})==fetch(private)==(200,archive.read_bytes())
        assert public.encode() in fetch('/',{'Host':'example.org'})[1]
        status,html=fetch('/published/atest/Output/atest.htm'); assert status==200 and b'href="last-save.zip" download' in html
        with patch.object(dep,'_snapshot',side_effect=RuntimeError('injected failure')):
            with pytest.raises(RuntimeError,match='injected failure'):dep.save_hosted_world(source,lambda _:None)
        assert dep.saved_hosted_world(source)[1]==record
        marker.unlink()
        assert fetch(public)[0]==404
        assert fetch(private)[0]==200


def test_hosting_remembered_and_developer_profiles(tmp_path,monkeypatch):
    config=tmp_path/'config.json'; prefs=tmp_path/'Builds/Hosting.json'
    monkeypatch.setattr(dep,'config_path',lambda:config)
    monkeypatch.setattr(dep,'hosting_path',lambda:prefs)
    assert dep.hosting_profiles()==[]
    dep.remember_hosting('interserver',{'host':'example.org','sshUser':'root','sshPort':22})
    assert dep.target('interserver')['host']=='example.org'
    assert dep.hosting_profiles()[0]['developer'] is False
    with pytest.raises(ValueError): dep.remember_hosting('interserver',{'host':'example.org','sshPassword':'secret'})
    config.write_text(json.dumps({'deployments':{'interserver':{'host':'192.0.2.10','sshPassword':'private-secret'}}}))
    profile=dep.hosting_profiles()[0]
    assert profile['host']=='192.0.2.10' and profile['developer'] and profile['password_configured']
    assert 'private-secret' not in json.dumps(profile) and 'private-secret' not in prefs.read_text()
    with pytest.raises(ValueError,match='read-only'): dep.remember_hosting('interserver',{'host':'different.example'})


def test_delete_remembered_hosting_profile(tmp_path,monkeypatch):
    config=tmp_path/'config.json';prefs=tmp_path/'Builds/Hosting.json'
    monkeypatch.setattr(dep,'config_path',lambda:config)
    monkeypatch.setattr(dep,'hosting_path',lambda:prefs)
    dep.remember_hosting('first',{'host':'first.example'})
    dep.remember_hosting('second',{'host':'second.example'})
    config.write_text(json.dumps({'deployments':{'developer':{'host':'dev.example'}}}))
    original=config.read_bytes()
    dep.delete_hosting('first')
    assert set(dep.remembered_targets())=={'second'}
    assert {p['name'] for p in dep.hosting_profiles()}=={'second','developer'}
    for name in ('first',None,'../second'):
        with pytest.raises(ValueError): dep.delete_hosting(name)
    with pytest.raises(ValueError,match='read-only'): dep.delete_hosting('developer')
    assert config.read_bytes()==original
    dep.delete_hosting('second')
    assert dep.remembered_targets()=={}
    assert [p['name'] for p in dep.hosting_profiles()]==['developer']


@pytest.mark.parametrize('installed', [False, True])
def test_deployment_controller_carries_selected_java_patch(tmp_path, monkeypatch, installed):
    """The remote controller must not revert to the source compatibility pin."""
    import shutil
    import sys
    from lifecycle import runtime_api
    cm = driver.minecraft_data
    previous = cm._java_pin()
    selected = dict(previous, version='26.4.1', metadata_sha1='1'*40,
                    metadata_url='https://piston-meta.mojang.com/v1/packages/'+'1'*40+'/26.4.1.json',
                    server_sha1='2'*40)
    try:
        cm._select_java_pin(selected)
        monkeypatch.setenv('CINTER_CRAFTMASTER_SAVES_ROOT', str(tmp_path/'Saves'))
        cm.json_write(cm.java_release_path(), selected)
        if installed:
            package = tmp_path/'Installed'
            data = package/'data'
            shutil.copytree(driver.REPO/'data', data, ignore=shutil.ignore_patterns('__pycache__', '.DS_Store'))
            shutil.copytree(driver.REPO/'lifecycle', data/'lifecycle', ignore=shutil.ignore_patterns('__pycache__', '.DS_Store'))
            cm.json_write(data/cm.JAVA_RELEASE_RECEIPT, selected)
            monkeypatch.setattr(driver, 'REPO', package)
            monkeypatch.setattr(driver, 'INSTALLED_RESOURCES', package)
        # This test exercises the controller archive, independently of a real
        # ServerSDK build. The existing integration test covers SDK verification.
        owner = driver.REPO/'data/CinterForgeBedrockAccess.py'
        monkeypatch.setattr(runtime_api, 'server_sdk_members', lambda root: {
            'Bedrock/CinterForgeBedrockAccess.py': owner})
        archive = tmp_path/'Controller.zip'
        dep.package_controller(driver, archive)
        with ZipFile(archive) as zipped:
            assert json.loads(zipped.read('lifecycle/JavaRelease.json')) == selected
        remote = tmp_path/'Remote'
        remote.mkdir()
        dep.extract(archive, remote, lambda _: None)
        # Deliberately use an unrelated host saves root, which cannot carry
        # the authoring receipt; the extracted package is authoritative.
        env = dict(__import__('os').environ, CINTER_CRAFTMASTER_SAVES_ROOT=str(tmp_path/'OtherSaves'))
        subprocess.run([sys.executable, '-B', '-c',
                        'from lifecycle import minecraft_data as m; '
                        'assert m.JAVA_VERSION == "26.4.1"; '
                        'assert m.SERVER_SHA1 == "2"*40'], cwd=remote, env=env, check=True)
        stage = tmp_path/'Stage/data'
        stage.mkdir(parents=True)
        with pytest.raises(RuntimeError, match='Stage 26.4 differs from selected 26.4.1'):
            cm.require_packaged_java_pin(stage)
        cm.json_write(stage/cm.JAVA_RELEASE_RECEIPT, selected)
        assert cm.require_packaged_java_pin(stage) == selected
    finally:
        cm._select_java_pin(previous)


def test_published_java_archive_pair_rejects_rollback_and_controller_mismatch(tmp_path):
    cm = driver.minecraft_data
    previous = cm._java_pin()
    selected = dict(previous, version='26.4.1', metadata_sha1='1'*40,
                    metadata_url='https://piston-meta.mojang.com/v1/packages/'+'1'*40+'/26.4.1.json',
                    server_sha1='2'*40)
    app = tmp_path/'Application.zip'
    control = tmp_path/'Controller.zip'
    def write_pair(app_pin, control_pin):
        for archive, member, pin in ((app, 'CinterForgeCraftMaster/data/JavaRelease.json', app_pin),
                                     (control, 'lifecycle/JavaRelease.json', control_pin)):
            with ZipFile(archive, 'w') as out:
                if pin is not None:
                    out.writestr(member, json.dumps(pin))
    try:
        cm._select_java_pin(selected)
        write_pair(selected, None)
        with pytest.raises(RuntimeError, match='differs from deployment controller'):
            dep.validate_java_archive_pair(app, control, cm)
        write_pair(None, None)
        with pytest.raises(RuntimeError, match='publication downgrade'):
            dep.validate_java_archive_pair(app, control, cm)
        write_pair(selected, selected)
        assert dep.validate_java_archive_pair(app, control, cm) == selected
    finally:
        cm._select_java_pin(previous)


def test_controller_package_from_developer_and_installed_layout(tmp_path, monkeypatch):
    import re
    import shutil
    import sys
    from lifecycle.runtime_api import server_sdk_root

    # Use the actual owner Stage and the same controller layout as
    # minecraft_data.authored_runtime_sources / data.management.main.
    repo = driver.REPO
    stage = server_sdk_root(driver.BUILDS)
    developer = tmp_path/'Developer.zip'
    dep.package_controller(driver, developer)
    resources = tmp_path/'Installed App'/'Builds'
    package = resources/'CinterForgeCraftMaster'/driver.native_target()
    data = package/'data'
    shutil.copytree(repo/'data', data, ignore=shutil.ignore_patterns('__pycache__', '.DS_Store', '._*'))
    shutil.copytree(repo/'lifecycle', data/'lifecycle', ignore=shutil.ignore_patterns('__pycache__', '.DS_Store', '._*'))
    shutil.copytree(stage, data/'ServerSDK')
    owner = data/'ServerSDK/Bedrock/CinterForgeBedrockAccess.py'
    shutil.copy2(owner, data/'CinterForgeBedrockAccess.py')
    state = tmp_path/'CinterForge'
    state.mkdir()
    monkeypatch.setattr(driver, 'REPO', package)
    monkeypatch.setattr(driver, 'BUILDS', state)
    monkeypatch.setattr(driver, 'INSTALLED_RESOURCES', resources)
    monkeypatch.delenv('CINTERFORGE_SERVER_SDK_ROOT', raising=False)
    installed = tmp_path/'Installed.zip'
    dep.package_controller(driver, installed)
    with ZipFile(developer) as first, ZipFile(installed) as second:
        assert set(first.namelist()) == set(second.namelist())
        assert 'lifecycle/deployment.py' in second.namelist()
        assert 'lifecycle/driver.py' in second.namelist()
        assert second.read('data/CinterForgeBedrockAccess.py') == owner.read_bytes()
        assert all(first.read(name) == second.read(name) for name in first.namelist())
    assert not list(state.iterdir())
    # The remote controller can import without a checkout or developer Stage.
    remote = tmp_path/'RemoteController'
    remote.mkdir()
    dep.extract(installed, remote, lambda _: None)
    subprocess.run([sys.executable, '-B', '-I', '-c',
                    'import sys; sys.path.insert(0, sys.argv[1]); '
                    'from lifecycle import deployment, driver; '
                    'from data.CinterForgeBedrockAccess import direct_world_references',
                    str(remote)], cwd=remote, check=True)
    # Fail on actual installed damage, even with a valid developer override.
    monkeypatch.setenv('CINTERFORGE_SERVER_SDK_ROOT', str(stage))
    owner.write_bytes(owner.read_bytes()+b'\n# damaged\n')
    with pytest.raises(ValueError, match='ServerSDK manifest mismatch: Bedrock/CinterForgeBedrockAccess.py'):
        dep.package_controller(driver, tmp_path/'Damaged.zip')
    (data/'ServerSDK/Manifest.json').unlink()
    with pytest.raises(ValueError, match='ServerSDK not staged: '+re.escape(str(data/'ServerSDK'))):
        dep.package_controller(driver, tmp_path/'Missing.zip')
    (data/'lifecycle/deployment.py').unlink()
    with pytest.raises(RuntimeError, match='deployment controller member:'):
        dep.package_controller(driver, tmp_path/'MissingController.zip')
    assert not any((tmp_path/name).exists() for name in ('Damaged.zip', 'Missing.zip', 'MissingController.zip'))


def test_hosted_service_uses_release_sdks_not_controller_directory(tmp_path):
    import shutil
    import sys
    from lifecycle.runtime_api import server_sdk_root
    from lifecycle.runtime_sdk import distribution

    # Production deploy installs two independent trees; the controller ZIP
    # deliberately does not duplicate the release's executable SDK closure.
    install = tmp_path/'opt/cinterforge'
    controller = install/'Controllers/CinterForgeCraftMaster'
    controller.mkdir(parents=True)
    archive = tmp_path/'Controller.zip'
    dep.package_controller(driver, archive)
    dep.extract(archive, controller, lambda _: None)
    release = install/'Releases/linux'
    data = release/'CinterForgeCraftMaster/data'
    shutil.copytree(distribution(driver.BUILDS), data/'Projects/RuntimeSDK')
    shutil.copytree(server_sdk_root(driver.BUILDS), data/'ServerSDK')
    assert not (controller/'Projects/RuntimeSDK').exists()
    assert not (controller/'data/ServerSDK').exists()
    cfg = {'release': str(release), 'dataRoot': str(tmp_path/'srv'),
           'javaMemoryMiB': 1024, 'publicHost': 'example.org'}
    script = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from lifecycle import deployment, driver, runtime_api, story_sessions
cfg = json.loads(sys.argv[2])
data = Path(cfg['release'])/'CinterForgeCraftMaster/data'
driver.LOGS = Path(cfg['dataRoot'])/'Logs'

def probe(*, installed, **kwargs):
    assert installed[1] == data
    assert runtime_api.installed_data == data
    assert story_sessions.shared_sdk_root() == data/'Projects/RuntimeSDK'
    assert callable(story_sessions.load_python_sdk('CinterForgeStoryData').catalog_rows)
    assert callable(story_sessions.load_python_sdk('CinterForgeDialogs').text)
    assert story_sessions.shared_sdk_sources(Path('/untrusted/Story'))
    from lifecycle.npc_ui import bedrock_script_event
    assert bedrock_script_event('[Scripting] MARKER:{"nonce":"test"}', 'MARKER', 'test') == {'nonce':'test'}
    assert callable(runtime_api.native_module('Java/Events.py').decode_event_storage)
    # Missing installed resources are errors; a developer override is not used.
    try:
        story_sessions.shared_sdk_root(data=data/'Missing')
    except ValueError as error:
        assert 'Missing or unsafe owner RuntimeSDK' in str(error)
    else:
        raise AssertionError('Missing RuntimeSDK accepted')
    try:
        runtime_api.native_module('Bedrock/Transport.py', data/'Missing')
    except FileNotFoundError as error:
        assert str(data/'Missing/ServerSDK/Bedrock/Transport.py') in str(error)
    else:
        raise AssertionError('Missing ServerSDK accepted')

driver._start_craftmaster = probe
deployment.remote('_serve', cfg, [])
assert runtime_api.installed_data is None
"""
    subprocess.run([sys.executable, '-B', '-I', '-c', script, str(controller), json.dumps(cfg)],
                   cwd=controller, check=True)


def test_hosting_direct_transfer_no_cloudflare(tmp_path,monkeypatch):
    monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST',raising=False)
    monkeypatch.setattr(dep,'targets',lambda:{'interserver':{'host':'example.org'}})
    monkeypatch.setattr(driver,'ROOT',tmp_path/'Builds')
    fake=Mock();fake.authentication.side_effect=lambda _:__import__('contextlib').nullcontext();fake.controller.return_value='/controller';fake.process_options.return_value={}
    monkeypatch.setattr(dep,'SSH',lambda *a,**kw:fake)
    monkeypatch.setattr(dep.subprocess,'check_output',lambda *a,**kw:b'["Candlewood", "Remote only", "../invalid"]')
    assert dep.hosting_worlds(driver,'interserver')==['Candlewood','Remote only']
    fake.controller.assert_not_called()
    pull=Mock();push=Mock();monkeypatch.setattr(dep,'_local_pull',pull);monkeypatch.setattr(dep,'_local_push',push)
    monkeypatch.setattr('lifecycle.world_artifacts.require_closed_java_save',lambda _:None)
    monkeypatch.setattr('lifecycle.deployment_registry.settings',Mock(side_effect=AssertionError('No Cloudflare')))
    dep.hosting_worlds(driver,'interserver','pull',folder='Remote only',host_locked=True)
    assert pull.call_args.args[3]=='Remote only' and pull.call_args.kwargs['host_locked']
    dep.hosting_worlds(driver,'interserver','pull-saved',folder='Remote only',host_locked=True)
    assert pull.call_args.kwargs['saved'] and pull.call_args.args[2] is None
    dep.hosting_worlds(driver,'interserver','push',source=tmp_path/'Candlewood',host_locked=True)
    assert push.call_args.args[3]==tmp_path/'Candlewood' and push.call_args.kwargs['host_locked']
    dep.hosting_worlds(driver,'interserver','unpublish',folder='Remote only')
    fake.operation.assert_called_with('/controller','sync-unpublish','Remote only')


def test_admin_http_login_and_public_boundary(tmp_path,monkeypatch):
    from urllib.parse import urlencode
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
    monkeypatch.setenv('CINTER_DEPLOY_ADMIN_HTTPS_PROXY','1')
    management=Mock(); management.rows={}
    worlds=[{'id':str(i)*24,'name':name,'edition':'java'} for i,name in enumerate(('Candlewood','AFC','Lobby','TestGrounds'),1)]
    management.inventory.return_value={'java_worlds':worlds,'worlds':[]}
    view=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=management)
    view.admin_verifier=dep.admin_verifier('fixture-password')
    from lifecycle import minecraft_data as cm
    builds=tmp_path/'Builds'; monkeypatch.setenv('CINTER_BUILDS_ROOT',str(builds))
    archive=tmp_path/'published.zip'; archive.write_bytes(b'published content test bytes')
    receipt=cm.store_content_distribution(cm.content_root(builds)/'Distribution',archive,cm.digest(archive))
    content='/api/craftmaster/content/'
    with view:
        def request(method,path,headers=None,body=None):
            conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=5)
            conn.request(method,path,body=body,headers=headers or {}); res=conn.getresponse()
            status,data,cookie=res.status,res.read(),res.getheader('Set-Cookie');conn.close();return status,data,cookie
        plain={'Host':'example.org'}
        proxy={**plain,'X-Forwarded-Proto':'https','Origin':'https://example.org'}
        assert request('GET','/api/bedrock/report',plain)[0]==403
        assert request('GET','/api/craftmaster/resources',plain)[0]==403
        assert request('GET','/server-log/',plain)[0]==403
        assert request('GET',content+'catalog.json',proxy)[0]==403
        assert request('GET',content+receipt['sha256']+'.zip',proxy)[0]==403
        assert request('GET','/atlas/'+'a'*24+'/Worlds/Private/Private.htm',plain)[0]==403
        assert b'type="password"' not in request('GET','/admin/',plain)[1]
        assert b'type="password"' in request('GET','/admin/',proxy)[1]
        form={'Content-Type':'application/x-www-form-urlencoded'}
        body=urlencode({'password':'fixture-password'})
        assert request('POST','/admin/login',{**plain,**form,'Origin':'http://example.org'},body)[0]==403
        assert request('POST','/admin/login',{**proxy,**form},urlencode({'password':'bad'}))[0]==403
        code,_,cookie=request('POST','/admin/login',{**proxy,**form},body)
        assert code==303 and all(x in cookie for x in ('Secure','HttpOnly','SameSite=Strict'))
        session={**proxy,'Cookie':cookie.split(';')[0]}
        code,data,_=request('GET','/api/bedrock/report',session)
        assert code==200 and json.loads(data)['java_worlds']==worlds
        assert b'id="worlds"' in request('GET','/admin/',session)[1]
        assert json.loads(request('GET',content+'catalog.json',session)[1])==receipt
        assert request('GET',content+receipt['sha256']+'.zip',session)[:2]==(200,archive.read_bytes())
        assert request('GET',content+'0'*64+'.zip',session)[0]==404
        assert request('GET','/api/bedrock/report',{**plain,'Cookie':session['Cookie']})[0]==403
        assert request('POST','/api/craftmaster/manage/hosting-profiles',{**session,'Content-Type':'application/json'},'{}')[0]==403
        assert request('POST','/api/craftmaster/manage/refresh',{**session,'Origin':'https://wrong.org','Content-Type':'application/json'},'{}')[0]==403
        assert request('POST','/admin/logout',session)[0]==303
        assert request('GET','/api/bedrock/report',session)[0]==403
        assert request('GET','/api/bedrock/report')[0]==200
        monkeypatch.setenv('CINTER_DEPLOY_ADMIN_HTTPS_PROXY','0')
        assert request('POST','/admin/login',{**proxy,**form},body)[0]==403



def test_current_atlas_is_entry_for_local_and_remote(tmp_path,monkeypatch):
    from urllib.parse import urlencode
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
    monkeypatch.setenv('CINTER_DEPLOY_ADMIN_HTTPS_PROXY','1')
    key='a'*24
    world=tmp_path/'Candlewood'; world.mkdir(); (world/'level.dat').touch()
    root=world/'CinterForge'; output=root/'Worlds/Candlewood'; output.mkdir(parents=True)
    from lifecycle.world_artifacts import viewer_html
    page=output/'Candlewood.htm'; html=viewer_html('Candlewood'); page.write_text(html)
    (output/'Candlewood.pff').write_bytes(b'0123456789')
    (output/'Candlewood.mcworld').write_bytes(b'private-world-archive')
    maps=root/'Maps/Candlewood'; (maps/'Overworld').mkdir(parents=True)
    (maps/'MapPlayers.json').write_text('{"players":[]}')
    (maps/'Overworld/LiveMap POIs.json').write_text('{"originX":0,"originZ":0}')
    (maps/'Overworld/Live Map.htm').write_text('private live conversion')
    other=tmp_path/'Other'; other.mkdir(); (other/'level.dat').touch()
    other_output=other/'CinterForge/Worlds/Other'; other_output.mkdir(parents=True)
    (other_output/'Other.htm').write_text(viewer_html('Other')); (other_output/'Other.pff').touch()
    other_row={'id':'b'*24,'edition':'java','path':str(other),'export':'Other','name':'Other','current':False}
    management=Mock(); management.selected=key
    row={'id':key,'edition':'java','path':str(world),'export':'Candlewood','name':'Candlewood','current':False}
    management.rows={key:row,other_row['id']:other_row}; management.inventory.return_value={'selected':key}
    view=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=management,
                 hosted_catalog={'worlds':[row,other_row]})
    view.admin_verifier=dep.admin_verifier('fixture-password')
    private='/atlas/'+key+'/Worlds/Candlewood/Candlewood.htm'
    public='/published/Candlewood/Output/Candlewood.htm'
    proxy={'Host':'example.org','X-Forwarded-Proto':'https','Origin':'https://example.org'}
    with view:
        def request(path,headers=None,method='GET',body=None):
            conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=5)
            conn.request(method,path,body=body,headers=headers or {}); res=conn.getresponse()
            status,data,location,cookie=res.status,res.read(),res.getheader('Location'),res.getheader('Set-Cookie');conn.close()
            return status,data,location,cookie
        assert request('/')[0]==200 and private.encode() in request('/')[1]
        status,body,_,_=request(private)
        assert status==200 and body.count(b'id="atlas-admin"')==1 and b'href="/admin/">Admin' in body
        assert page.read_text()==html
        assert request('/admin/')[0]==200 and b'id="current-world-thumb"' in request('/admin/')[1]
        assert request('/admin')[2]=='/admin/'
        assert request('/atlas')[2]==private
        assert request('/atlas/')[2]==private
        assert request('/portfolio')[0] == 200
        assert request('/portfolio/?utm_source=chatgpt.com', proxy)[0] == 200
        assert request('/portfolio', proxy, 'HEAD')[0] == 200
        missing = json.loads(request('/portfolio/photos.json', proxy)[1])
        assert missing['world_name'] == 'Candlewood' and missing['world_photo_count'] == 0
        assert b'href="/portfolio">Portfolio</a>' in request('/', proxy)[1]

        assert request('/editor')[2]==private+'?edit=1'
        assert request('/editor/')[2]=='/editor'
        assert request('/atlas',proxy,'HEAD')[2]==private
        assert request('/admin',proxy)[2]=='/admin/'
        assert request('/atlas',proxy)[2]==private
        assert request('/editor',{'Host':'example.org:20330'})[2]=='https://example.org/editor'
        assert b'name="next" value="/editor"' in request('/editor',proxy)[1]
        # Current Atlas is public even with stopped games and no HostedAtlas.
        management.inventory.return_value.update(java_status='stopped',bedrock_status='stopped')
        assert request('/',proxy)[0]==200 and private.encode() in request('/',proxy)[1]
        assert request('/',{'Host':'example.org:20330'})[0]==200
        status,body,_,_=request(private,proxy)
        assert status==200 and b'id="atlas-public-edit"' in body and b'id="atlas-admin"' in body
        assert request('/atlas/'+key+'/Maps/Candlewood/MapCapabilities.json',proxy)[1]==b'{"editable":false}'
        management.players.live_positions.return_value={'players':[{'edition':'java','name':'Steve','dimension':'overworld','x':1,'y':65,'z':2}]}
        assert json.loads(request('/atlas/'+key+'/positions',proxy)[1])==management.players.live_positions.return_value
        management.players.live_positions.assert_called_once_with(key)
        assert request('/atlas/'+'b'*24+'/positions',proxy)[0]==403
        assert request('/atlas/'+'c'*24+'/positions',proxy)[0]==403
        assert request('/atlas/'+'b'*24+'/positions')[0]==200

        assert b'href="/published/Candlewood/Output/last-save.zip" download' in body
        assert b'href="Candlewood.mcworld"' not in body
        assert request('/atlas/'+key+'/Worlds/Candlewood/Candlewood.pff',{**proxy,'Range':'bytes=2-5'})[:2]==(206,b'2345')
        assert request('/atlas/'+key+'/Worlds/Candlewood/Candlewood.pff',proxy,'HEAD')[0]==200
        assert request('/atlas/'+key+'/Worlds/Candlewood/CinterForgeAtlas.js',proxy)[0]==200
        assert request('/atlas/'+key+'/Maps/Candlewood/MapPlayers.json',proxy)[:2]==(200,b'{"players": []}')
        assert request('/atlas/'+key+'/Maps/Candlewood/Overworld/LiveMap%20POIs.json',proxy)[0]==200
        assert request('/atlas/'+key+'/Maps/Candlewood/Overworld/Live%20Map.htm',proxy)[0]==403
        assert request('/atlas/'+key+'/Worlds/Candlewood/Candlewood.mcworld',proxy)[0]==403
        assert request('/atlas/'+key+'/Worlds/Candlewood/Candlewood%2emcworld',proxy)[0]==403
        assert request('/atlas/'+key+'/Worlds/Candlewood/../../level.dat',proxy)[0]==403
        assert request('/published/Candlewood/Output/last-save.zip',proxy)[0]==404
        assert request('/atlas/'+key+'/live/test-state',proxy)[0]==403
        assert request('/atlas/'+'b'*24+'/Worlds/Other/Other.htm',proxy)[0]==403
        assert request('/admin/',{'Host':'example.org:20330'})[2]=='https://example.org/admin/'
        assert b'type="password"' in request('/admin/',proxy)[1]
        snapshot=root/'HostedAtlas';snapshot.mkdir();(snapshot/'Candlewood.htm').write_text(html)
        manifest=snapshot/'AtlasManifest.json';manifest.write_text(json.dumps({'files':{'Candlewood.htm':{}}}))
        assert request('/',proxy)[0]==200 and private.encode() in request('/',proxy)[1]
        status,body,_,_=request(public,proxy)
        assert status==200 and body.count(b'id="atlas-admin"')==1 and b'href="/admin/">Admin' in body
        assert (snapshot/'Candlewood.htm').read_text()==html
        edit='/admin/edit/'+key
        assert b'id="atlas-public-edit"' in body and ('href="'+edit+'"').encode() in body
        assert request(edit)[2]==private+'?edit=1'
        assert b'type="password"' in request(edit,proxy)[1]
        assert ('name="next" value="'+edit+'"').encode() in request(edit,proxy)[1]
        assert request(edit,{'Host':'example.org'})[2]=='https://example.org'+edit
        form={**proxy,'Content-Type':'application/x-www-form-urlencoded'}
        assert request('/admin/login',form,'POST',urlencode({'password':'fixture-password','next':'//evil.example'}))[0]==400
        assert request('/admin/login',form,'POST',urlencode({'password':'fixture-password','next':'/api/bedrock/report'}))[0]==400
        assert request('/atlas/'+key+'/Maps/Candlewood/MapAnnotations.json', {**proxy,'Content-Type':'application/json'}, 'POST','{}')[0]==403
        code,_,destination,edit_cookie=request('/admin/login',form,'POST',urlencode({'password':'fixture-password','next':edit}))
        assert code==303 and destination==edit
        edit_session={**proxy,'Cookie':edit_cookie.split(';')[0]}
        assert request(edit,edit_session)[2]==private+'?edit=1'
        assert request('/atlas/'+key+'/Maps/Candlewood/MapCapabilities.json',edit_session)[1]==b'{"editable":true}'
        assert request('/admin/edit/'+'c'*24,edit_session)[0]==404
        assert request('/editor',edit_session)[2]==private+'?edit=1'
        assert request('/admin/logout',edit_session,'POST')[2]=='/'
        assert request('/editor',edit_session)[2] is None
        code,_,destination,shortcut_cookie=request('/admin/login',form,'POST',urlencode({'password':'fixture-password','next':'/editor'}))
        assert code==303 and destination=='/editor'
        shortcut_session={**proxy,'Cookie':shortcut_cookie.split(';')[0]}
        assert request('/editor',shortcut_session)[2]==private+'?edit=1'
        assert request(edit,edit_session)[2] is None
        assert request('/api/bedrock/report',proxy)[0]==403
        assert request('/cards/WorldCard.png',proxy)[0]==200
        assert request('/api/bedrock/world/icon?id='+'b'*24,proxy)[0]==403
        landing=request('/',proxy)[1]
        assert b'id="world-card"' in landing and b'prefers-reduced-motion' in landing and b'Multiplayer' in landing
        assert b'private-world-archive' not in landing and b'Other.htm' not in landing
        code,_,location,cookie=request('/admin/login',{**proxy,'Content-Type':'application/x-www-form-urlencoded'},'POST',urlencode({'password':'fixture-password'}))
        assert code==303 and location=='/admin/'
        session={**proxy,'Cookie':cookie.split(';')[0]}
        assert request('/admin/',session)[0]==200 and b'id="current-world-thumb"' in request('/admin/',session)[1]
        # Exercise the actual staged HTTP responses, not an inline browser fixture.
        import hashlib, re
        def admin_response(path, headers=session):
            conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=5)
            conn.request('GET',path,headers=headers); res=conn.getresponse()
            result=(res.status,res.read(),res.getheader('Cache-Control'));conn.close();return result
        status,admin,cache=admin_response('/admin/')
        assert status==200 and cache=='no-store' and b'id="workspace-tabs"' in admin and b'id="mobile-manage-tab"' not in admin
        for path in (b'/client/minecraft/CinterForgeBedrockReport.js',b'/css/card-frames.css'):
            match=re.search(re.escape(path)+rb'\?v=([a-f0-9]{16})',admin)
            assert match, path
            status,asset,cache=admin_response(path.decode()+'?v='+match.group(1).decode())
            assert status==200 and cache=='no-store' and hashlib.sha256(asset).hexdigest()[:16]==match.group(1).decode()
        assert admin_response('/api/bedrock/report')[2]=='no-store'
        assert admin_response('/admin/',proxy)[2]=='no-store'

        assert request('/',session)[0]==200 and private.encode() in request('/',session)[1]
        assert request('/admin/logout',session,'POST')[2]=='/'
        assert request('/',proxy)[0]==200 and private.encode() in request('/',proxy)[1]
        manifest.unlink()
        assert request('/',proxy)[0]==200 and private.encode() in request('/',proxy)[1]
        assert request(public,proxy)[0]==404
        management.selected=other_row['id']
        other_url='/atlas/'+other_row['id']+'/Worlds/Other/Other.htm'
        assert request('/',proxy)[0]==200 and other_url.encode() in request('/',proxy)[1] and request(other_url,proxy)[0]==200
        assert request(private,proxy)[0]==403
        assert request('/atlas',proxy)[2]==other_url
        assert request('/portfolio', proxy)[0] == 200
        assert json.loads(request('/portfolio/photos.json', proxy)[1])['world_name'] == 'Other'
        assert b'href="/portfolio"' in request('/', proxy)[1]

        assert request('/editor',shortcut_session)[2]==other_url+'?edit=1'
        management.selected=key
        page.unlink()
        assert request('/')[2]=='/admin/'
        management.selected=None
        assert request('/')[2]=='/admin/' and request('/',proxy)[0]==404
        assert request('/atlas',proxy)[0]==404
        assert request('/portfolio',proxy)[0]==404
        assert request('/editor',shortcut_session)[0]==404
        assert request('/admin',proxy)[2]=='/admin/'


def test_admin_password_redaction(tmp_path,monkeypatch):
    import os
    monkeypatch.setattr(tempfile,'tempdir',tempfile.tempdir)
    for key in ('TMPDIR','TMP','TEMP','XDG_CACHE_HOME','PIP_CACHE_DIR','PYTHONDONTWRITEBYTECODE'):
        monkeypatch.setenv(key,os.environ.get(key,''))
    monkeypatch.setattr(driver,'LOGS',tmp_path/'Logs');monkeypatch.setattr(driver,'ROOT',tmp_path/'Builds')
    monkeypatch.setattr(driver,'dispatch',lambda argv:None)
    password='fixture-very-private-password'
    assert driver.main(['publish','interserver',password])==0
    for path in (tmp_path/'Logs').iterdir():
        assert password not in path.name and password not in path.read_text()


def test_automatic_https_config_and_verified_download(tmp_path,monkeypatch):
    import io, tarfile, hashlib
    dns=dep._caddyfile('Candlewood.example.org')
    ip=dep._caddyfile('8.8.8.8')
    assert 'profile shortlived' not in dns and 'profile shortlived' in ip
    for conf,host in ((dns,'candlewood.example.org'),(ip,'8.8.8.8')):
        assert 'admin off' in conf and 'skip_install_trust' in conf and 'default_sni '+host in conf
        assert 'https://'+host+' {' in conf and 'reverse_proxy 127.0.0.1:20330' in conf
        assert 'header_up Host '+host in conf and 'header_up X-Forwarded-Proto https' in conf
        assert 'header_up -Forwarded' in conf and 'header_up -X-Real-IP' in conf
        assert 'tls internal' not in conf and 'acme-v02.api.letsencrypt.org' in conf
    for host in ('127.0.0.1','192.168.1.2','localhost','example.org\nadmin off','bad..example.org','239.0.0.1'):
        with pytest.raises(ValueError): dep._caddyfile(host)
    payload=io.BytesIO()
    with tarfile.open(fileobj=payload,mode='w:gz') as f:
        for name,value in (('caddy',b'fixture binary'),('LICENSE',b'fixture license'),('../../escape',b'not extracted')):
            info=tarfile.TarInfo(name);info.size=len(value);f.addfile(info,io.BytesIO(value))
    data=payload.getvalue()
    monkeypatch.setattr(dep,'CADDY_SHA256',hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(dep,'_owned_https_path',lambda *a,**kw:None) # user-owned test scratch, never /etc
    calls=[]
    def download(*args):
        calls.append(args); Path(args[args.index('--output')+1]).write_bytes(data)
    monkeypatch.setattr(dep,'_run',download)
    binary=dep._caddy_binary(tmp_path)
    assert binary.read_bytes()==b'fixture binary' and binary.stat().st_mode&0o777==0o755
    assert not (tmp_path.parent/'escape').exists() and not (tmp_path/'LICENSE').exists()
    assert dep._caddy_binary(tmp_path)==binary and len(calls)==1
    binary.write_bytes(b'corrupt');assert dep._caddy_binary(tmp_path).read_bytes()==b'fixture binary' and len(calls)==1
    (tmp_path/dep.CADDY_ASSET).write_bytes(b'bad archive')
    monkeypatch.setattr(dep,'_run',lambda *a:Path(a[a.index('--output')+1]).write_bytes(b'bad download'))
    with pytest.raises(RuntimeError,match='checksum'):dep._caddy_binary(tmp_path)


def test_automatic_https_provision_rollback_and_reuse(tmp_path,monkeypatch):
    cfg={'installRoot':str(tmp_path/'Install'),'publicHost':'example.org'}
    Path(cfg['installRoot']).mkdir()
    unit=tmp_path/'craftmaster-https.service'; monkeypatch.setattr(dep,'HTTPS_UNIT',unit)
    monkeypatch.setattr(dep,'_owned_https_path',lambda *a,**kw:None)
    monkeypatch.setattr(dep,'_caddy_binary',lambda root:root/'caddy-fixture')
    commands=[]; state={'running':False,'enabled':False}
    def run(*args,**kwargs):
        if len(args)==1 and isinstance(args[0],list):args=tuple(args[0])
        commands.append(args)
        if args[:2]==('systemctl','is-active'):return Mock(returncode=0 if state['running'] else 3)
        if args[:2]==('systemctl','is-enabled'):return Mock(returncode=0 if state['enabled'] else 1)
        if args[:2]==('systemctl','enable'):state['enabled']=True
        if args[:2]==('systemctl','disable'):state['enabled']=False
        if args[:2] in (('systemctl','start'),('systemctl','restart')):state['running']=True
        if args[:2]==('systemctl','stop'):state['running']=False
        return Mock(returncode=0)
    monkeypatch.setattr(dep,'_run',run);monkeypatch.setattr(dep.subprocess,'run',run)
    monkeypatch.setattr(dep,'_https_request',lambda *a,**kw:(502,b'backend not yet deployed'))
    config=Path(cfg['installRoot'])/'HTTPS/Caddyfile'
    with pytest.raises(RuntimeError,match='application failure'):
        with dep._provision_https(cfg):
            assert state=={'running':True,'enabled':True}
            raise RuntimeError('application failure')
    assert not unit.exists() and not config.exists() and not any(state.values())
    with dep._provision_https(cfg):pass
    assert state=={'running':True,'enabled':True} and 'DynamicUser=yes' in unit.read_text()
    original=config.read_text();original_unit=unit.read_text();commands.clear()
    with dep._provision_https(cfg):pass
    assert not any(c[:2] in (('systemctl','restart'),('systemctl','stop')) for c in commands)
    with pytest.raises(RuntimeError,match='application failure'):
        with dep._provision_https({**cfg,'publicHost':'other.example.org'}):
            raise RuntimeError('application failure')
    assert config.read_text()==original and unit.read_text()==original_unit and all(state.values())
    unit.write_text('Unrelated service')
    with pytest.raises(RuntimeError,match='another installation'):
        with dep._provision_https(cfg):pass
    assert unit.read_text()=='Unrelated service'


def test_https_verification_fails_closed_and_firewall(monkeypatch):
    requests=[]
    def request(host,path,**kwargs):
        requests.append((host,path,kwargs));return (200,b'<input type="password">') if path=='/admin/' else (403,b'')
    monkeypatch.setattr(dep,'_https_request',request)
    dep._verify_https_console('example.org',loopback=True)
    assert requests[1][2]['headers']['X-Forwarded-Host']=='localhost:20330'
    monkeypatch.setattr(dep,'_https_request',lambda *a,**kw:(200,b'private world inventory'))
    with pytest.raises(RuntimeError,match='password boundary'):dep._verify_https_console('example.org')
    monkeypatch.setattr(dep,'_https_request',Mock(side_effect=OSError('certificate invalid')))
    with pytest.raises(RuntimeError,match='HTTPS verification failed'):dep._verify_https_console('example.org')
    monkeypatch.setattr(dep,'targets',lambda:{'testhost':{'host':'8.8.8.8'}})
    ssh=dep.SSH(dep.target('testhost'),driver)
    with patch.object(ssh,'run') as execute:
        ssh.open_service_ports(https=True)
        shell=execute.call_args.args[0]
        assert 'ufw allow 80/tcp' in shell and 'ufw allow 443/tcp' in shell and 'ufw enable' not in shell


def test_local_timestamped_saves_and_download(tmp_path,monkeypatch):
    from accept_atest import extract_fixture
    monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST',raising=False)
    saves=tmp_path/'saves';saves.mkdir()
    source=extract_fixture(driver.REPO/'tests/fixtures/atest.zip',saves/'Extracted').rename(saves/'atest')
    monkeypatch.setattr(driver,'java_saves_root',lambda:saves)
    monkeypatch.setattr(dep,'_assert_no_legacy_played',lambda *a:None)
    from data import portfolio
    from test_portfolio import PNG
    alice = portfolio.import_world_photo(source, 'Alice', PNG, 'Alice caption')['photo']
    bob = portfolio.import_world_photo(source, 'Bob', PNG, 'Bob caption')['photo']
    library = source / portfolio.WORLD_LIBRARY_PATH
    (library / '.DS_Store').touch()
    (library / 'Icon\r').touch()
    (library / '__MACOSX').mkdir(); (library / '__MACOSX' / 'ignored').touch()
    (library / '._photos.json').touch()
    first=dep.save_hosted_world(source,lambda _:None);archive1,_=dep.saved_hosted_world(source)
    (source/'edited.txt').write_text('new local revision')
    second=dep.save_hosted_world(source,lambda _:None);archive2,_=dep.saved_hosted_world(source)
    assert archive1.exists() and archive1!=archive2 and archive1.name==first['archive'] and archive2.name==second['archive']
    assert archive2.name.startswith('World-') and archive2.name.endswith('.zip')
    with ZipFile(archive2) as z:
        assert z.read('Java/edited.txt') == b'new local revision'
        for minecraft_id, photo in (('Alice', alice), ('Bob', bob)):
            directory = 'Java/' + portfolio.WORLD_LIBRARY_PATH + '/' + portfolio.user_key(minecraft_id)
            assert z.read(directory + '/images/' + photo['file']) == PNG
            assert json.loads(z.read(directory + '/photos.json'))['photos'] == [photo]
        assert not any(name.endswith(('.DS_Store', 'Icon\r', '._photos.json')) or '/__MACOSX/' in name for name in z.namelist())
    key='a'*24; m=Mock();m.selected=key
    row={'id':key,'edition':'java','path':str(source),'export':'atest','name':'atest','current':False}
    m.rows={key:row};m.inventory.return_value={'selected':key}
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=m,hosted_catalog={'worlds':[row]}) as view:
        def request(path,headers=None):
            conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=10)
            conn.request('GET',path,headers=headers or {});r=conn.getresponse();out=(r.status,r.read(),r.getheader('Content-Disposition'));conn.close();return out
        status,body,header=request('/api/craftmaster/world/save/'+key)
        assert status==200 and body==archive2.read_bytes() and 'atest-' in header
        assert request('/api/craftmaster/world/save/'+key,{'X-Forwarded-For':'192.0.2.3'})[0]==403
        status,body,_=request('/api/bedrock/report');assert status==200
        assert json.loads(body)['java_worlds'][0]['last_save']['saved_at']==second['saved_at']
    # Old committed pointers remain readable after the format upgrade.
    archive2.rename(archive2.parent/'World.zip');second.pop('archive')
    pointer=dep._saved_pointer(saves/'CinterForge/Backups',source.name);pointer.write_text(json.dumps(second))
    assert dep.saved_hosted_world(source)[0].name=='World.zip'
    second['archive']='../../escape.zip';pointer.write_text(json.dumps(second))
    with pytest.raises(RuntimeError,match='Invalid saved archive name'):dep.saved_hosted_world(source)


def test_pull_new_world_and_unpublish_all_saves(tmp_path,monkeypatch):
    from accept_atest import extract_fixture
    from contextlib import nullcontext
    from shutil import copyfile
    saves=tmp_path/'local';saves.mkdir()
    remote_data=tmp_path/'remote';worlds=remote_data/'Worlds';worlds.mkdir(parents=True)
    backups=remote_data/'Backups';backups.mkdir()
    source=extract_fixture(driver.REPO/'tests/fixtures/atest.zip',worlds/'Extracted').rename(worlds/'Remote only')
    other=extract_fixture(driver.REPO/'tests/fixtures/atest.zip',worlds/'OtherExtracted').rename(worlds/'Other')
    cfg={'dataRoot':str(remote_data),'host':'example.org','sshPort':22,'installRoot':'/opt/cinterforge'}
    monkeypatch.setattr(driver,'bedrock_host_lock',lambda *a:nullcontext())
    monkeypatch.setattr(dep,'_assert_no_legacy_played',lambda *a,**kw:None)
    monkeypatch.setattr(driver,'java_saves_root',lambda:worlds)
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
    first=dep.save_hosted_world(source,lambda _:None)
    (source/'edited.txt').write_text('latest remote save')
    second=dep.save_hosted_world(source,lambda _:None)
    unrelated=dep.save_hosted_world(other,lambda _:None)
    pointer=dep._saved_pointer(backups,source.name)
    # Download the actual saved archive through a filesystem-backed SSH fixture.
    ssh=Mock();ssh.cfg=cfg;ssh.data=str(remote_data);ssh.process_options.return_value={}
    ssh.download.side_effect=copyfile
    monkeypatch.setattr(dep.subprocess,'check_output',lambda *a,**kw:pointer.read_bytes())
    monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST')
    monkeypatch.setattr(driver,'java_saves_root',lambda:saves)
    scratch=tmp_path/'scratch';scratch.mkdir()
    assert not (saves/source.name).exists()
    result=dep._local_pull(ssh,driver,None,source.name,scratch,saved=True,replace_existing=True)
    assert result==saves/source.name and (result/'edited.txt').read_text()=='latest remote save'
    assert dep._world_revision(result)==second['revision']
    assert pointer.is_file() and source.is_dir()
    # Unpublish removes every saved version and the installed remote world,
    # without affecting a different world or the downloaded local copy.
    dep._remote_unpublish(cfg,source.name)
    assert not source.exists() and not pointer.exists()
    assert other.exists() and dep._saved_pointer(backups,other.name).is_file()
    assert (backups/('Transfer-'+unrelated['token'])).is_dir()
    recovery,=backups.glob('Unpublished-*')
    assert (recovery/'Java/edited.txt').read_text()=='latest remote save'
    for record in (first,second):
        name='Transfer-'+record['token']
        assert not (backups/name).exists()
        assert (recovery/name/record['archive']).is_file()
    assert (result/'edited.txt').read_text()=='latest remote save'
    assert dep.saved_hosted_world(source) is None


def test_server_sdk_interserver_installs_sealed_stage_without_touching_release(tmp_path):
    from lifecycle import runtime_api
    from zipfile import ZipFile
    import hashlib
    cfg={'dataRoot':str(tmp_path/'State')}
    root=tmp_path/'State'
    live=root/'Release/data/ServerSDK/__init__.py'
    live.parent.mkdir(parents=True); live.write_bytes(b'live')
    archive=tmp_path/'ServerSDK.zip'
    def package(payload, corrupt=False):
        with ZipFile(archive,'w') as z:
            z.writestr('ServerSDK/__init__.py',payload)
            z.writestr('ServerSDK/Manifest.json',json.dumps({'schema':'cinterforge.server-sdk.v1',
                'files':{'__init__.py':hashlib.sha256(b'bad' if corrupt else payload).hexdigest()}}))
    package(b'first')
    dep._install_server_sdk(cfg,archive,dep.digest(archive))
    stage=runtime_api.server_sdk_root(root/'Builds')
    assert (stage/'__init__.py').read_bytes()==b'first'
    package(b'bad update',True)
    with pytest.raises(ValueError,match='manifest mismatch'):
        dep._install_server_sdk(cfg,archive,dep.digest(archive))
    assert (stage/'__init__.py').read_bytes()==b'first'
    assert live.read_bytes()==b'live'
    assert list(stage.parent.iterdir())==[stage]


def test_management_transport_detects_existing_https(monkeypatch):
    monkeypatch.setattr(dep, 'targets', lambda: {'testhost': {'host': 'example.org'}})
    ssh = dep.SSH(dep.target('testhost'), driver)
    messages = []
    monkeypatch.setattr(driver, 'say', messages.append)
    monkeypatch.setattr(dep.subprocess, 'check_output', lambda *args, **kwargs: 'https')
    ssh.detect_https()
    ssh.report_url()
    assert messages[-1] == 'CraftMaster management: https://example.org/'
    monkeypatch.setattr(dep.subprocess, 'check_output', lambda *args, **kwargs: 'http')
    ssh.detect_https()
    ssh.report_url()
    assert messages[-1] == 'CraftMaster management: http://example.org:20330/'


def test_deployment_controller_owners_are_separate(tmp_path, monkeypatch):
    monkeypatch.setattr(dep, 'targets', lambda: {'testhost': {'host': 'example.org'}})
    ssh = dep.SSH(dep.target('testhost'), driver)
    monkeypatch.setattr(dep, 'package_controller', lambda driver, path: path.write_bytes(b'authoring'))
    monkeypatch.setattr(ssh, 'upload', lambda path: ('/srv/cinterforge/Incoming/controller.zip', 'a'*64))
    commands = []
    monkeypatch.setattr(ssh, 'run', lambda script, label: commands.append(script))
    assert ssh.controller(tmp_path) == ssh.install + '/Controllers/Deployment'
    assert ssh.controller(tmp_path, tmp_path/'Published.zip') == ssh.install + '/Controllers/PublishedDeployment'
    assert ssh.install + '/Controllers/Deployment' in commands[1]
    assert ssh.install + '/Controllers/PublishedDeployment' in commands[3]


def test_current_live_atlas_public_read_only(tmp_path, monkeypatch):
    from urllib.parse import urlencode
    monkeypatch.setenv('CINTER_DEPLOY_PUBLIC_HOST','example.org')
    monkeypatch.setenv('CINTER_DEPLOY_ADMIN_HTTPS_PROXY','1')
    key='a'*24; other='b'*24
    world=tmp_path/'Candlewood'; world.mkdir(); (world/'level.dat').touch()
    row={'id':key,'edition':'java','path':str(world),'export':'Candlewood','name':'Candlewood','current':False}
    management=Mock(); management.selected=key; management.rows={key:row,other:{**row,'id':other}}
    management.inventory.return_value={}; management.players.live_positions.return_value={'players':[]}
    view=Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=management,hosted_catalog={'worlds':[row]})
    view.admin_verifier=dep.admin_verifier('fixture-password')
    live=view.begin_live_conversion(row); view.live_conversions[other]=live
    maps=live.maps; dim=maps/'Overworld'; dim.mkdir(parents=True)
    (maps/'LiveMap.json').write_text(json.dumps({'dimensions':[{'name':'Overworld','state':'rendering'}]}))
    (dim/'Live Map.htm').write_text('<html>live viewer</html>'); (dim/'LiveMap.status').write_text('rendering')
    (dim/'LiveMap POIs.json').write_text('{}')
    tiles=dim/'Candlewood Zoomify'/'TileGroup0'; tiles.mkdir(parents=True); (tiles/'0-0-0.png').write_bytes(b'1234567890')
    (maps/'MapPlayers.json').write_text('{"players":[]}')
    proxy={'Host':'example.org','X-Forwarded-Proto':'https','Origin':'https://example.org'}
    prefix='/atlas/'+key; live_url=prefix+'/live/'; map_url=live_url+'Maps/Candlewood/'
    with view:
        def request(path, method='GET', headers=None, body=None):
            conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=5)
            conn.request(method,path,headers={**proxy,**(headers or {})},body=body)
            res=conn.getresponse(); result=res.status,res.read(),res.getheader('Location'),res.getheader('Set-Cookie');conn.close();return result
        assert request('/atlas/')[2]==live_url
        assert live_url.encode() in request('/')[1]
        assert request(live_url)[0]==200
        assert json.loads(request(live_url+'test-state')[1])['url'].startswith(live_url)
        assert request(map_url+'Overworld/Live%20Map.htm')[:2]==(200,b'<html>live viewer</html>')
        assert request(map_url+'LiveMap.json')[0]==200
        assert request(map_url+'MapCapabilities.json')[:2]==(200,b'{"editable":false}')
        assert request(map_url+'Overworld/Candlewood%20Zoomify/TileGroup0/0-0-0.png',headers={'Range':'bytes=2-5'})[:2]==(206,b'3456')
        assert request(map_url+'Overworld/Candlewood%20Zoomify/TileGroup0/0-0-0.png',method='HEAD')[0]==200
        assert request(prefix+'/positions')[0]==200
        assert request('/atlas/'+other+'/live/')[0]==403
        assert request('/atlas/'+other+'/live/test-state')[0]==403
        assert request(prefix+'/live')[0]==403
        assert request(live_url+'Maps/Candlewood/../../level.dat')[0]==403
        assert request(live_url+'Maps/Candlewood/Overworld/private.dat')[0]==403
        assert request(live_url+'Worlds/Candlewood/Candlewood.mcworld')[0]==403
        assert request(prefix+'/Maps/Candlewood/MapAnnotations.json',method='POST',headers={'Content-Type':'application/json'},body='{}')[0]==403
        assert request('/api/bedrock/report')[0]==403
        assert b'type="password"' in request('/admin/')[1]
        assert b'type="password"' in request('/editor')[1]
        status,_,_,cookie=request('/admin/login',method='POST',headers={'Content-Type':'application/x-www-form-urlencoded'},body=urlencode({'password':'fixture-password'}))
        assert status==303
        assert request(map_url+'MapCapabilities.json',headers={'Cookie':cookie.split(';')[0]})[1]==b'{"editable":false}'
        live.phase='failed'; live.failure_message='private origin path'
        assert b'private origin path' not in request(live_url+'test-state')[1]
        assert request('/')[0]==404 and request('/atlas')[0]==404


def test_public_deployment_catalog_and_live_status(monkeypatch):
    from lifecycle import deployment_registry as reg
    import http.client
    key=reg.identity('interserver','Candlewood')
    host='candlewood.ucreg.io'; ip='93.184.216.34'
    path='/published/Candlewood/Output/Candlewood.htm'
    entry={'id':key,'name':'Candlewood','target':'interserver','ip':ip,'hostname':host,
           'atlasUrl':'http://'+host+':20330'+path,
           'thumbnail':'thumbs/'+key+'-'+'a'*16+'.png','sshPassword':'not-returned'}
    conn=Mock(); response=conn.getresponse.return_value; response.status=200
    response.read.return_value=json.dumps({'schema':reg.SCHEMA,'worlds':[entry]}).encode()
    https=Mock(return_value=conn);monkeypatch.setattr(http.client,'HTTPSConnection',https)
    rows=reg.public_worlds()
    assert rows[key]['published'] is True and rows[key]['hostname']==host
    assert 'sshPassword' not in rows[key]
    assert rows[key]['server_ip']==ip and rows[key]['java_address']==ip+':25565'
    assert rows[key]['bedrock_address']==ip+':19132'
    assert rows[key]['map_url']=='http://'+ip+':20330'+path
    https.assert_called_once_with('cinterforge.ucreg.io',timeout=8)
    conn.close.assert_called_once()
    response.status=302
    with pytest.raises(RuntimeError,match='HTTP 302'):reg.public_worlds()
    response.status=200
    for bad in ('127.0.0.1','10.0.0.1','169.254.169.254','224.0.0.1','0.0.0.0','candlewood.ucreg.io'):
        response.read.return_value=json.dumps({'schema':reg.SCHEMA,'worlds':[{**entry,'ip':bad}]}).encode()
        row=reg.public_worlds()[key]
        assert row['server_ip'] is None and row['map_url'] is None and row['java_address'] is None
    response.read.return_value=json.dumps({'schema':reg.SCHEMA,'worlds':[{**entry,'atlasUrl':'https://elsewhere.test/evil'}]}).encode()
    assert reg.public_worlds()[key]['map_url'] is None


def test_public_view_resolves_existing_world_card_without_snapshot(monkeypatch):
    from lifecycle import deployment_registry as reg
    from html import escape
    import http.client
    host='candlewood.ucreg.io'; ip='93.184.216.34'; base='http://'+ip+':20330'
    row={'hostname':host,'server_ip':ip,'name':'Candlewood','map_url':None}
    path='/atlas/'+'a'*24+'/Worlds/Candlewood/Candlewood.htm'
    def body(name,target,java=True,bedrock=False):
        data=escape(json.dumps({'name':name,'map':target,'java':{'online':java},'bedrock':{'online':bedrock}}),quote=True)
        return ('<article id="world-card" data-world="'+data+'"></article>').encode()
    legacy=Mock(); legacy_connect=Mock(return_value=legacy); secure=Mock()
    monkeypatch.setattr(http.client,'HTTPSConnection',secure)
    monkeypatch.setattr(http.client,'HTTPConnection',legacy_connect)
    reply=legacy.getresponse.return_value; reply.status=200; reply.read.return_value=body('Candlewood',path)
    assert reg.public_view(row)=={'site_url':base+'/', 'map_url':base+path,'status':'live','java':True,'bedrock':False}
    legacy_connect.assert_called_once_with(ip,port=20330,timeout=3)
    legacy.request.assert_called_once_with('GET','/',headers={'Accept':'text/html','Cache-Control':'no-cache'})
    secure.assert_not_called()
    reply.read.return_value=body('Candlewood',path,False,False)
    assert reg.public_view(row)['status']=='stopped'
    reply.read.return_value=body('Other',path)
    assert reg.public_view(row)['status']=='inactive' and reg.public_view(row)['map_url'] is None
    for bad in ['https://other.test/atlas/','//other.test/atlas/','/admin/','/atlas/'+'a'*24+'/Worlds/%2e%2e/admin.htm',path+'?edit=1']:
        reply.read.return_value=body('Candlewood',bad)
        assert reg.public_view(row)['map_url'] is None
    reply.status=302
    assert reg.public_view(row)['status']=='unknown'
    snapshot=base+'/published/Candlewood/Output/Candlewood.htm'
    assert reg.public_view({**row,'map_url':snapshot})['map_url']==snapshot
    assert reg.public_view({**row,'server_ip':'127.0.0.1'})['site_url'] is None
