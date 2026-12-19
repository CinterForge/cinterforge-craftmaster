"""No network credentials: exercise the actual remote controller payloads and R2 keys."""
import hashlib
import json
import os
from pathlib import Path
import shutil
from urllib.error import HTTPError

import pytest
from lifecycle import library_sync as ls, deployment as dep, driver, r2_transport as r2


def write(root, name, data):
    p=root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data); return p


class LocalSSH:
    def __init__(self, remote):
        self.data=str(remote); self.root=remote; self.uploaded=[]
        (remote/'Incoming').mkdir(parents=True)
    def capture_operation(self, controller, action, kind):
        assert action=='library-report'
        return json.dumps(ls.inventory(self.root/'Projects' if kind == 'stories' else self.root/'Builds'/ls.ROOTS[kind],kind,missing_ok=True)).encode()
    def upload(self, path):
        dst=self.root/'Incoming'/path.name; shutil.copyfile(path,dst); self.uploaded.append(path.name)
        return str(dst),dep.digest(dst)
    def operation(self, controller, action, *args):
        if action=='library-sync':
            kind,path,sha,token=args
            assert dep.digest(Path(path))==sha
            try: ls.remote_sync({'dataRoot':self.data},'sync',kind,path,token)
            finally: Path(path).unlink()
        elif action=='library-clean':
            shutil.rmtree(self.root/'Backups'/('Library-'+args[0]))
        else: raise AssertionError(action)
    def download(self, remote, path): shutil.copyfile(remote,path)


@pytest.mark.parametrize('kind', ['assets','stories'])
def test_identical_r2_and_server_roundtrip(tmp_path,monkeypatch,kind):
    builds=tmp_path/'Builds'
    monkeypatch.setenv('CINTERFORGE_ROOT', str(tmp_path/'CinterForge'))
    monkeypatch.delenv('CINTERFORGE_PROJECTS_ROOT', raising=False)
    root=ls.library_root(builds,kind); root.mkdir(parents=True)
    assert root == tmp_path/'CinterForge'/ls.ROOTS[kind]
    write(builds, 'Assets/LegacyOnly.png', b'not part of the native library')
    name='Schematics/LightPost.schem' if kind=='assets' else 'STORY-Test/Data/layout.json'
    gone='Schematics/Old.schem' if kind=='assets' else 'STORY-Test/Data/old.json'
    new='Schematics/New.schem' if kind=='assets' else 'STORY-Test/Data/new.json'
    write(root,name,b'one'); write(root,gone,b'delete me'); write(root,'junk/.DS_Store',b'ignore')
    write(root,'__MACOSX/ignored',b'ignore'); write(root,'._copy',b'ignore')
    if kind=='assets': (root/'Empty').mkdir()
    store={}; events=[]
    def request(cfg, method, key):
        if method=='DELETE': store.pop(key); events.append(('delete',key)); return 204,{},b''
        if key not in store: raise HTTPError(key,404,'Missing',{},None)
        return 200,{},store[key]
    def put(cfg,key,p): store[key]=p.read_bytes(); events.append(('put',key))
    def get(cfg,key,p,expected_size):
        assert len(store[key])==expected_size; write(p.parent,p.name,store[key])
    monkeypatch.setattr(r2,'_request',request); monkeypatch.setattr(r2,'_put_file',put)
    monkeypatch.setattr(r2,'_get_file',get); monkeypatch.setattr(r2,'_cache_purge_settings',lambda cfg:None)
    monkeypatch.setattr(r2,'purge_bucket_cache',lambda cfg:None)
    ssh=LocalSSH(tmp_path/'server')
    count=0
    def run(action, backend, src=root, local_builds=builds, selection=None):
        nonlocal count
        count+=1; scratch=tmp_path/f'work-{count}'; scratch.mkdir()
        transport=(ls.R2Transport({'object_prefix':'cinterforge'},'beta',kind,scratch,lambda s:None)
                   if backend=='beta' else ls.ServerTransport(ssh,'controller',kind,scratch,lambda s:None))
        return ls.synchronize(src,local_builds,kind,backend,transport,action,scratch,selection=selection,report=lambda s:None)
    run('publish','beta'); run('publish','server')
    remote=ssh.root/'Projects' if kind == 'stories' else ssh.root/'Builds'/ls.ROOTS[kind]
    prefix='cinterforge/assets/beta' if kind=='assets' else 'InteractiveFiction/beta/Projects'
    index=prefix+'/index.json' if kind=='assets' else 'InteractiveFiction/beta/Projects.json'
    assert json.loads(store[index])==ls.inventory(root,kind)==ls.inventory(remote,kind)
    assert store[prefix+'/'+name]==(remote/name).read_bytes()==b'one'
    assert not any('DS_Store' in k or '__MACOSX' in k or '._copy' in k or 'LegacyOnly.png' in k for k in store)
    # No unchanged file transfer.
    events.clear(); ssh.uploaded.clear(); run('publish','beta'); run('publish','server')
    assert not events and not ssh.uploaded
    # Local edits + deletion -> identical changed bytes at both destinations.
    write(root,name,b'two'); (root/gone).unlink(); write(root,new,b'added')
    if kind=='assets': (root/'Empty').rmdir()
    run('publish','beta'); run('publish','server')
    assert json.loads(store[index])==ls.inventory(root,kind)==ls.inventory(remote,kind)
    assert prefix+'/'+gone not in store and not (remote/gone).exists()
    # A different author downloads directly from the server, then uploads an edit.
    b=tmp_path/'OtherBuilds'; r=tmp_path/'OtherCinterForge'/ls.ROOTS[kind]
    run('setup','server',r,b); assert ls.inventory(r,kind)==ls.inventory(remote,kind)
    write(r,name,b'three'); (r/new).unlink(); run('publish','server',r,b)
    status=run('report','server'); assert status['counts']['download']==2
    run('setup','server'); assert (root/name).read_bytes()==b'three' and not (root/new).exists()
    run('publish','beta'); assert json.loads(store[index])==ls.inventory(remote,kind)
    # Concurrent edits must not overwrite either copy.
    write(root,name,b'local'); write(remote,name,b'remote')
    assert run('report','server')['counts']['conflict']==1
    with pytest.raises(RuntimeError,match='conflicts'): run('publish','server')
    with pytest.raises(RuntimeError,match='conflicts'): run('setup','server')
    assert (root/name).read_bytes()==b'local' and (remote/name).read_bytes()==b'remote'


@pytest.mark.parametrize('kind', ['assets', 'stories', 'content'])
def test_internal_publish_and_setup_use_native_library(tmp_path, monkeypatch, kind):
    builds = tmp_path / 'Builds'
    author = tmp_path / 'Author' / 'CinterForge'
    recipient = tmp_path / 'Recipient' / 'CinterForge'
    monkeypatch.setattr(driver, 'BUILDS', builds)
    monkeypatch.setattr(driver, 'ROOT', tmp_path / 'CraftMaster')
    driver.ROOT.mkdir()
    monkeypatch.setenv('CINTERFORGE_ROOT', str(author))
    monkeypatch.delenv('CINTERFORGE_PROJECTS_ROOT', raising=False)
    monkeypatch.delenv('CINTERFORGE_SETUP_DISABLE_UPLOADS', raising=False)
    name = 'Artwork/Cover.png' if kind == 'assets' else 'STORY-Test/Data/layout.json'
    content_files = ('Templates/SVG/Test.svg', 'Templates/RAG/cinter/records.jsonl',
                     'RAG/corpus/records.jsonl',
                     'SharedCode/Steam/steamworks_sdk_163/sdk/public/steam/steam_api.h',
                     'SharedCode/Steam/steamworks_sdk_163/sdk/redistributable_bin/steam_api.dll',
                     'SharedCode/CraftMaster/ui/www/index.html')
    tooling_files = (
        'SharedCode/Steam/steamworks_sdk_163/sdk/tools/ContentBuilder/content/CinterForge.app/Contents/MacOS/CinterForge',
        'SharedCode/Steam/steamworks_sdk_163/sdk/tools/ContentBuilder/builder_osx/Frameworks/Breakpad.framework/Versions/A/Breakpad',
        'SharedCode/CraftMaster/ui/www/Data/private.json',
    )
    registry_files = ('Registry/Input/Example/Cards.csv',
                      'Registry/RawData/Example/source.json',
                      'Registry/Output/Cards.zip', 'Registry/UCReg/RawImages/image.jpg',
                      'Registry/UCReg/Database/data.db', 'Registry/UCReg/RawData/old.json',
                      'SharedCode/Deprecated/Instacard/Registry/Baseball/2017/TOPP/1939/description.md')
    excluded_files = ('Templates/Output/CONV-CINTER.jpg', 'Templates/Installers/LAGOMORPH-Food.jpg',
                      'Templates/Manifest/template_generation_report.json', 'Lagomorph/Original --> Classic',
                      'Intermediates/RAG/generated.json', 'RegistryBackup/file.json',
                      'RAGBackup/file.json', 'Logs/Registry/update.log')
    local_logs = ('Registry/Logs/update.log', 'Registry/UCReg/registry_cron.log',
                  'RAG/minecraft/datagen_attempt_1.log', 'RAG/minecraft/logs/latest.log')
    if kind == 'content':
        name='SharedCode/compile.sh'
        for folder in ls.CONTENT_FOLDERS:
            (builds/folder).mkdir(parents=True,exist_ok=True)
        write(builds,name,b'authored content').chmod(0o755)
        write(builds,'Applications/DoNotSync.bin',b'generated')
        assert ls.CONTENT_FOLDERS == ('Templates', 'SharedCode', 'Research', 'RAG')
        for rel in (*content_files, *registry_files, *excluded_files, *local_logs):
            path = builds / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(rel.encode())
        for rel in tooling_files[:2]:
            path = builds / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'local publishing tool')
        private = tmp_path / 'PrivateDocuments'
        private.mkdir()
        (private / 'private.json').write_bytes(b'not shared')
        data_mount = builds / 'SharedCode/CraftMaster/ui/www/Data'
        data_mount.parent.mkdir(parents=True, exist_ok=True)
        frameworks = builds / 'SharedCode/Steam/steamworks_sdk_163/sdk/tools/ContentBuilder/Frameworks'
        try:
            data_mount.symlink_to(private, target_is_directory=True)
            frameworks.symlink_to('MacOS/Frameworks', target_is_directory=True)
        except (OSError, NotImplementedError):
            # Windows may not grant symlink creation to the test account.
            # The same exclusion must hold for regular local-only content.
            if not data_mount.is_symlink():
                data_mount.mkdir()
                (data_mount / 'private.json').write_bytes(b'not shared')
        assert not any(rel in ls.inventory(builds, 'content')['files'] for rel in tooling_files)
    else:
        write(author / ls.ROOTS[kind], name, b'authored content')
    story_scratch = (
        'STORY-Test/Source/Intermediates/SiteBuild/Site-build-retained/previous-Site/media/benzene_compound.png',
        'STORY-Test/Intermediates/SiteBuild/Site-build-active/previous-Site/media/item.png',
        'STORY-Test/Source/Repository/zork/.git/index',
        'STORY-Test/Source/Repository/worktree/.git',
    )
    retained_story_files = (
        'STORY-Test/Source/Intermediates/reference.ulx',
        'STORY-Test/Intermediates/semantic.json',
        'STORY-Test/Site/index.html',
        'STORY-Test/Game/index.html',
    )
    if kind == 'stories':
        for rel in story_scratch:
            path = author / 'Projects' / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if hasattr(os, 'mkfifo'):
                os.mkfifo(path)
            else:
                path.write_bytes(b'disposable build scratch')
        for rel in retained_story_files:
            write(author / 'Projects', rel, rel.encode())
    write(builds, 'Assets/LegacyOnly.png', b'legacy content')
    store = {}

    def cloudflare_config(bucket):
        assert bucket == 'cdn-assets-dev'
        return {'object_prefix': 'cinterforge'}

    def request(cfg, method, key):
        assert method == 'GET'
        if key not in store:
            raise HTTPError(key, 404, 'Missing', {}, None)
        return 200, {}, store[key]

    def get(cfg, key, path, expected_size):
        assert len(store[key]) == expected_size
        write(path.parent, path.name, store[key])
        return hashlib.sha256(store[key]).hexdigest()

    monkeypatch.setattr(driver, 'cloudflare_config', cloudflare_config)
    monkeypatch.setattr(r2, '_request', request)
    monkeypatch.setattr(r2, '_put_file', lambda cfg, key, path: store.update({key: path.read_bytes()}))
    monkeypatch.setattr(r2, '_get_file', get)
    monkeypatch.setattr(r2, '_list_remote', lambda cfg, prefix: {
        key[len(prefix)+1:]: {'size': len(data), 'etag': hashlib.sha256(data).hexdigest()}
        for key, data in store.items() if key.startswith(prefix+'/')})
    monkeypatch.setattr(r2, '_cache_purge_settings', lambda cfg: None)
    monkeypatch.setattr(r2, 'purge_bucket_cache', lambda cfg: None)
    driver.dispatch(['publish', kind, 'internal'])
    assert any(key.endswith('/' + name) for key in store)
    if kind == 'content':
        prefix = 'cinterforge/BuildsContent/Files/'
        uploaded = [key[len(prefix):] for key in store if key.startswith(prefix)]
        assert uploaded == sorted(uploaded)
        assert not any(name.startswith('Registry/') for name in uploaded)
        assert list(store)[-1] == 'cinterforge/BuildsContent/index.json'
    assert not any('LegacyOnly.png' in key for key in store)
    if kind == 'stories':
        index = 'InteractiveFiction/Projects.json'
        prefix = 'InteractiveFiction/Projects/'
        assert set(json.loads(store[index])['files']) == {name, *retained_story_files}
        assert not any('SiteBuild' in key for key in store)
        # Old remote manifests may refer to scratch from before this fix.
        # Setup must not request those objects, even when they still exist.
        doc = json.loads(store[index])
        for rel in story_scratch:
            data = b'old scratch'
            store[prefix + rel] = data
            doc['files'][rel] = {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
        store[index] = json.dumps(doc).encode()
        before = dict(store)

    monkeypatch.setenv('CINTERFORGE_ROOT', str(recipient))
    monkeypatch.setattr(driver, 'BUILDS', tmp_path / 'RecipientBuilds')
    driver.dispatch(['setup', kind, 'internal'])
    destination = driver.BUILDS/name if kind=='content' else recipient/ls.ROOTS[kind]/name
    assert destination.read_bytes() == b'authored content'
    if kind == 'stories':
        assert store == before
        for rel in story_scratch:
            assert not (recipient / 'Projects' / rel).exists()
            assert (author / 'Projects' / rel).exists()
        for rel in retained_story_files:
            assert (recipient / 'Projects' / rel).read_bytes() == rel.encode()
        # A real change rewrites the normalized index without deleting old
        # out-of-scope remote scratch objects.
        destination.write_bytes(b'new authored revision')
        driver.dispatch(['publish', 'stories', 'internal'])
        assert set(json.loads(store[index])['files']) == {name, *retained_story_files}
        assert all(store[prefix + rel] == before[prefix + rel] for rel in story_scratch)
    if kind=='content':
        assert destination.stat().st_mode & 0o777 == 0o755
        assert not (driver.BUILDS/'Applications/DoNotSync.bin').exists()
        assert all((driver.BUILDS/folder).is_dir() for folder in ls.CONTENT_FOLDERS)
        assert set(store) == ({'cinterforge/BuildsContent/index.json', 'cinterforge/BuildsContent/Files/'+name} |
                              {'cinterforge/BuildsContent/Files/'+rel for rel in content_files})
        transfers_before=dict(store)
        driver.dispatch(['setup','content','internal'])
        assert store==transfers_before
        for rel in content_files:
            assert (driver.BUILDS / rel).read_bytes() == rel.encode()
        assert not (driver.BUILDS / 'Registry').exists()
        legacy = ls.manifest('content', {
            'Registry/Output/Cards.zip': {'sha256': 'a'*64, 'bytes': 1, 'mode': 0o644},
            'Registry/UCReg/': ls.DIR,
        })
        assert ls.validate('content', legacy) == ls.manifest('content', {})
        for rel in tooling_files:
            legacy['files'][rel] = {'sha256': 'a'*64, 'bytes': 1, 'mode': 0o644}
            assert not (driver.BUILDS / rel).exists()
            assert ls.ignored('content', rel)
        filtered = ls.validate('content', legacy)
        assert not filtered['files']
        nested_registry = registry_files[-1]
        legacy['files'][nested_registry] = {'sha256': 'a'*64, 'bytes': 1, 'mode': 0o644}
        legacy['directories'].append(str(Path(nested_registry).parent.as_posix()))
        assert nested_registry not in ls.validate('content', legacy)['files']
        assert not any('/Instacard/Registry' in name for name in
                       ls.validate('content', legacy)['directories'])
        assert all(not ls.ignored('content', rel) for rel in content_files)
        # Unexpected links remain errors; the exclusion is not a global bypass.
        unexpected = builds / 'SharedCode/UnexpectedLink'
        try:
            unexpected.symlink_to(private, target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        else:
            with pytest.raises(RuntimeError, match='Linked library member'):
                ls.inventory(builds, 'content')
            unexpected.unlink()

        for rel in local_logs:
            assert not (driver.BUILDS / rel).exists()
            assert ls.ignored('content', rel)
        for rel in ('Applications/Bad', 'RAG', *excluded_files[4:]):
            assert not (driver.BUILDS / rel).is_file()
            bad = ls.manifest('content', {rel: {'sha256': 'a'*64, 'bytes': 1, 'mode': 0o644}})
            with pytest.raises(ValueError, match='Outside Builds content scope'):
                ls.validate('content', bad)
        for rel in ('RegistryBackup', 'RAGBackup', 'Intermediates/RAG', 'Logs'):
            bad = ls.manifest('content', {rel + '/': ls.DIR})
            with pytest.raises(ValueError, match='Outside Builds content scope'):
                ls.validate('content', bad)
    assert not (driver.BUILDS / 'Assets').exists()
    # The same internal protocol is used by Terminal and CraftMaster. Old
    # published indexes (including Kevin's RAG conflicts) must not abort Setup.
    if kind == 'assets':
        index = 'cinterforge/assets/index.json'
        prefix = 'cinterforge/assets/'
    elif kind == 'content':
        index = 'cinterforge/BuildsContent/index.json'
        prefix = 'cinterforge/BuildsContent/Files/'
    receipt = ls.receipt_path(driver.BUILDS, kind, 'internal')
    doc = json.loads(store[index]); doc.pop('modified_ns', None)
    base = json.loads(receipt.read_text()); base.pop('modified_ns', None)
    receipt.write_text(json.dumps(base))
    local_data = b'local changed revision'; remote_data = b'remote changed revision'
    destination.write_bytes(local_data)
    doc['files'][name].update(sha256=hashlib.sha256(remote_data).hexdigest(), bytes=len(remote_data))
    store[index] = json.dumps(doc).encode(); store[prefix+name] = remote_data
    unchanged = dict(store)
    driver.dispatch(['setup', kind, 'internal'])
    assert destination.read_bytes() == remote_data
    assert (receipt.parent/'Recovered'/kind/hashlib.sha256(local_data).hexdigest()/name).read_bytes() == local_data
    driver.dispatch(['setup', kind, 'internal'])
    assert store == unchanged


def test_selected_asset_does_not_remove_other_assets(tmp_path, monkeypatch):
    monkeypatch.setenv('CINTERFORGE_ROOT', str(tmp_path/'CinterForge'))
    builds=tmp_path/'Builds'; root=ls.library_root(builds,'assets'); write(root,'Schematics/A.schem',b'a'); write(root,'Images/B.png',b'b')
    ssh=LocalSSH(tmp_path/'server'); remote=ssh.root/'Builds/Assets'
    for index,selection in enumerate([None,'Schematics/A.schem']):
        scratch=tmp_path/f'work-{index}'; scratch.mkdir()
        if selection: (root/selection).unlink(); (root/'Images/B.png').unlink()
        ls.synchronize(root,builds,'assets','server',ls.ServerTransport(ssh,'controller','assets',scratch,lambda _:None),
                       'publish',scratch,selection=selection,report=lambda _:None)
    assert not (remote/'Schematics/A.schem').exists() and (remote/'Images/B.png').read_bytes()==b'b'


def test_corrupt_delta_preserves_original(tmp_path):
    root=tmp_path/'Assets'; f=write(root,'A.schem',b'old'); original=ls.inventory(root,'assets')
    correct=write(tmp_path,'correct',b'new'); damaged=write(tmp_path,'damaged',b'bad')
    desired=ls.manifest('assets',{'A.schem':ls.record(correct)})
    scratch=tmp_path/'scratch'; scratch.mkdir()
    with pytest.raises(RuntimeError,match='checksum'): ls.apply_local(root,'assets',original,desired,['A.schem'],{'A.schem':damaged},scratch)
    assert f.read_bytes()==b'old'


def test_cli_stacked_targets_and_selection(monkeypatch):
    calls=[]; monkeypatch.setattr(dep,'targets',lambda:{'interserver':{}})
    monkeypatch.setattr(ls,'operation',lambda d,k,a,dest,sel,**opts: calls.append((k,a,dest,sel)))
    monkeypatch.setattr(ls,'inventory',lambda *a,**k:ls.manifest('assets',{}))
    driver.dispatch(['publish','assets','beta','interserver','--select','Schematics/A.schem'])
    assert calls==[('assets','publish','beta','Schematics/A.schem'),('assets','publish','interserver','Schematics/A.schem')]


def test_explicit_replace_scoped_conflict_and_finder_directory(tmp_path, monkeypatch):
    monkeypatch.setenv('CINTERFORGE_ROOT', str(tmp_path/'CinterForge'))
    builds=tmp_path/'Builds'; root=ls.library_root(builds,'assets'); write(root,'Schematics/Old/A.schem',b'a'); write(root,'Images/B.png',b'b')
    ssh=LocalSSH(tmp_path/'server'); remote=ssh.root/'Builds/Assets'
    def run(i, action='publish', **opts):
        scratch=tmp_path/f'work-{i}'; scratch.mkdir()
        return ls.synchronize(root,builds,'assets','server',ls.ServerTransport(ssh,'controller','assets',scratch,lambda _:None),action,scratch,report=lambda _:None,**opts)
    run(1)
    write(root,'Images/B.png',b'local'); write(remote,'Images/B.png',b'remote')
    run(2,selection='Images/B.png',replace=True)
    assert (remote/'Images/B.png').read_bytes()==b'local'
    write(remote,'Schematics/Old/.DS_Store',b'Finder'); shutil.rmtree(root/'Schematics/Old')
    run(3)
    assert not (remote/'Schematics/Old').exists()
    assert ls.inventory(remote,'assets')==ls.inventory(root,'assets')


def test_sdk_publish_uses_one_archive_without_syncing_source_libraries(tmp_path,monkeypatch):
    from lifecycle import runtime_sdk
    builds=tmp_path/'Builds'
    archive=write(builds,'Applications/CinterForgeCraftMaster/RuntimeSDK/Distribution/Content.zip',b'archive fixture')
    monkeypatch.setattr(driver,'BUILDS',builds)
    monkeypatch.setattr(dep,'targets',lambda:{'interserver':{}})
    events=[]
    monkeypatch.setattr(runtime_sdk,'require_current',lambda *a,**kw:pytest.fail('Publish must not reopen SDK authoring inputs'))
    def build():
        events.append(('build',))
        return archive
    monkeypatch.setattr(driver,'build_content',build)
    monkeypatch.setattr(ls,'operation',lambda *a,**kw:pytest.fail('SDK must not sync authored libraries'))
    monkeypatch.setattr(driver,'publish_content_channel',lambda channel,**opts:events.append(('r2',channel,opts['archive'],opts['projects'])))
    monkeypatch.setattr(dep,'local',lambda d,a,name,**opts:events.append(('server',name,opts['content_archive'])))
    driver.dispatch(['publish','sdk','internal','beta','release','interserver'])
    assert events==[('build',),('r2','internal',archive,False),('r2','beta',archive,False),('r2','release',archive,False),('server','interserver',archive)]
    for channel in ('beta','release','interserver'):
        with pytest.raises(ValueError,match='internal only'):
            driver.dispatch(['publish','content',channel])
    events.clear()
    monkeypatch.setattr(driver.minecraft_data,'setup_content',lambda *a,**kw:events.append((a[2],kw)))
    monkeypatch.setattr(driver,'story_reader',lambda c:'private reader')
    driver.dispatch(['setup','sdk','internal'])
    assert events==[('internal',{'private_reader':'private reader','sdk':True})]



def test_stack_application_publishes_exact_artifacts(tmp_path,monkeypatch):
    root=tmp_path/'CraftMaster'; distribution=root/'Distribution'; distribution.mkdir(parents=True)
    monkeypatch.setattr(driver,'ROOT',root); monkeypatch.setattr(dep,'targets',lambda:{'interserver':{}})
    monkeypatch.setattr(dep,'target',lambda name:{'host':'example.org'})
    monkeypatch.setattr(driver,'deployment_password',lambda name:'fixture-password')
    events=[]
    def package(platform,**opts):
        events.append(('package',platform)); p=write(distribution,'CinterForgeCraftMaster-linux.zip',b'linux fixture')
        return {'filename':p.name,'sha256':driver.sha(p)}
    def controller(d,p):
        events.append(('controller',)); p.write_bytes(b'controller fixture'); return {'filename':p.name,'sha256':driver.sha(p)}
    monkeypatch.setattr(driver,'package',package); monkeypatch.setattr(dep,'package_controller',controller)
    monkeypatch.setattr(driver,'publish',lambda ch,platforms,**opts:events.append(('publish',ch,opts['prepared']['linux']['sha256'])))
    monkeypatch.setattr(dep,'local',lambda d,a,name,**opts:events.append(('deploy',name,driver.sha(opts['application_archive']))))
    driver.publish_destinations(['internal','beta','interserver'])
    checksum=driver.sha(distribution/'CinterForgeCraftMaster-linux.zip')
    assert events==[('package','linux'),('controller',),('publish','internal',checksum),('publish','beta',checksum),('deploy','interserver',checksum)]


def test_sdk_publish_reads_only_sealed_stage(tmp_path, monkeypatch):
    from lifecycle import runtime_sdk
    from data import craftu_construct
    builds = tmp_path/'Builds'
    root = builds/'Applications/CinterForgeCraftMaster'
    stage = root/'Stage/mac'
    names = ('data/craftu_construction/Project/Data/layout.json',
             'data/java_object_datapack/pack.mcmeta',
             'data/Projects/RuntimeSDK/Manifest.json')
    files = {name: write(stage, name, name.encode()) for name in names}
    hashes = {name: driver.sha(path) for name, path in files.items()}
    write(stage, 'manifest.json', json.dumps({'schema':'cinterforge.craftmaster.stage.v1',
         'platform':'mac','version':driver.VERSION,'files':hashes}).encode())
    monkeypatch.setattr(driver, 'BUILDS', builds)
    monkeypatch.setattr(driver, 'ROOT', root)
    monkeypatch.setattr(driver, 'native_target', lambda:'mac')
    def forbidden(*args, **kwargs):
        pytest.fail('SDK Publish must not open authored Projects or run Setup')
    monkeypatch.setattr(craftu_construct, 'craftu_content_project', forbidden)
    monkeypatch.setattr(runtime_sdk, 'require_current', forbidden)
    monkeypatch.setattr(driver, 'setup_mosaicary_structures', forbidden)
    monkeypatch.setattr(driver.minecraft_data, 'verify_craftu_deployment_sources',
                        lambda data, declared: {names[0]:declared[names[0]]})
    monkeypatch.setattr(driver.minecraft_data, 'content_members',
                        lambda data: {names[1]:files[names[1]]})
    monkeypatch.setattr(runtime_sdk, 'release_members',
                        lambda builds, *, root: {'Manifest.json':files[names[2]]})
    assert driver.staged_sdk_content() == (files, hashes)
    files[names[1]].write_bytes(b'changed')
    with pytest.raises(RuntimeError, match='Invalid SDK Stage member'):
        driver.staged_sdk_content()


def test_sdk_structure_preparation_uses_native_assets_and_owned_intermediates(tmp_path, monkeypatch):
    from data import craftu_construct
    native = tmp_path/'Native'
    builds = tmp_path/'Builds'
    models = native/'Assets/Mosaicary/Models'
    models.mkdir(parents=True)
    monkeypatch.setenv('CINTERFORGE_ROOT', str(native))
    monkeypatch.delenv('CINTER_CRAFTU_MODELS', raising=False)
    monkeypatch.setattr(driver, 'BUILDS', builds)
    monkeypatch.setattr(craftu_construct, 'craftu_content_project', lambda *args: None)
    seen = []
    def prepare(models, project, builds, log, *, assets, structures):
        seen.append((models, assets, structures))
        return {'prepared': True}
    monkeypatch.setattr(craftu_construct, 'prepare_structures', prepare)
    assert driver.setup_mosaicary_structures() == {'prepared': True}
    assert seen == [(models.parent, native/'Assets',
                     builds/'Applications/CinterForgeCraftMaster/Intermediates/Mosaicary/Structures')]
    assert not (builds/'Assets').exists()


@pytest.mark.parametrize('metadata', ['.DS_Store', '._model.bin', 'Icon\r', '__MACOSX'])
def test_library_scratch_removes_late_finder_metadata(tmp_path, monkeypatch, metadata):
    import os
    import errno

    messages = []
    original_rmtree = shutil.rmtree

    def rmtree(path, *, onerror=None):
        if Path(path).name.startswith('Library-'):
            directory = Path(path) / 'Upload'
            # Simulate Finder writing after the initial directory enumeration.
            for child in directory.iterdir():
                child.unlink()
            late = directory / metadata
            if metadata == '__MACOSX':
                late.mkdir()
                (late / '._model.bin').write_bytes(b'metadata')
            else:
                late.write_bytes(b'metadata')
            error = OSError(errno.ENOTEMPTY, 'Directory not empty', str(directory))
            onerror(os.rmdir, str(directory), (OSError, error, None))
        original_rmtree(path, onerror=onerror)

    monkeypatch.setattr(shutil, 'rmtree', rmtree)
    with ls.library_scratch(tmp_path, 'Library-', messages.append) as scratch:
        write(scratch, 'Upload/model.bin', b'payload')
    assert not scratch.exists()
    assert any('Removing late macOS metadata' in message for message in messages)


def test_library_scratch_preserves_transfer_failure_when_cleanup_fails(tmp_path, monkeypatch):
    messages = []

    def fail_cleanup(path, report):
        raise OSError('unexpected scratch entry')

    monkeypatch.setattr(ls, 'remove_library_scratch', fail_cleanup)
    with pytest.raises(RuntimeError, match='R2 PUT assets/model.bin failed: HTTP 403'):
        with ls.library_scratch(tmp_path, 'Library-', messages.append):
            raise RuntimeError('R2 PUT assets/model.bin failed: HTTP 403')
    assert any('unexpected scratch entry' in message for message in messages)
    assert any('Original library failure' in message and 'HTTP 403' in message
               for message in messages)


def test_library_scratch_reports_cleanup_failure_after_success(tmp_path, monkeypatch):
    def fail_cleanup(path, report):
        raise OSError('unexpected scratch entry')

    monkeypatch.setattr(ls, 'remove_library_scratch', fail_cleanup)
    with pytest.raises(OSError, match='unexpected scratch entry'):
        with ls.library_scratch(tmp_path, 'Library-', lambda message: None):
            pass


def test_library_scratch_rejects_unexpected_late_payload(tmp_path, monkeypatch):
    import os
    import errno

    scratch = tmp_path / 'Library-owned'
    unexpected = write(scratch, 'Upload/unexpected.bin', b'not Finder metadata')
    metadata = write(scratch, 'Upload/.DS_Store', b'metadata')

    def rmtree(path, *, onerror=None):
        directory = Path(path) / 'Upload'
        error = OSError(errno.ENOTEMPTY, 'Directory not empty', str(directory))
        onerror(os.rmdir, str(directory), (OSError, error, None))

    monkeypatch.setattr(shutil, 'rmtree', rmtree)
    with pytest.raises(OSError, match='unexpected.bin'):
        ls.remove_library_scratch(scratch, lambda message: None)
    assert unexpected.read_bytes() == b'not Finder metadata'
    assert metadata.exists()


def test_r2_failed_upload_does_not_commit_index(tmp_path, monkeypatch):
    root = tmp_path / 'Assets'
    name = 'Animated/model.bin'
    write(root, name, b'asset')
    desired = ls.inventory(root, 'assets')
    expected = ls.manifest('assets', {})
    messages = []
    events = []

    def put(cfg, key, path):
        events.append(key)
        raise RuntimeError('HTTP 403: access denied')

    monkeypatch.setattr(r2, '_put_file', put)
    monkeypatch.setattr(r2, '_cache_purge_settings', lambda cfg: None)
    monkeypatch.setattr(r2, '_get_file', lambda *args, **kwargs: pytest.fail('GET after failed PUT'))
    with ls.library_scratch(tmp_path, 'Library-', messages.append) as scratch:
        transport = ls.R2Transport({}, 'internal', 'assets', scratch, messages.append)
        monkeypatch.setattr(transport, 'get_manifest', lambda: expected)
        with pytest.raises(RuntimeError, match='HTTP 403: access denied'):
            transport.push(expected, desired, [name], {name: root / name})
    assert events == ['assets/Animated/model.bin']
    assert any('assets/Animated/model.bin' in message and 'HTTP 403' in message
               for message in messages)


@pytest.mark.parametrize('scenario', ['interrupted', 'legacy-orphans', 'wrong-prefix', 'missing-index', 'different-orphan', 'mode-only', 'interrupted-update'])
def test_content_incremental_publication(tmp_path, monkeypatch, scenario):
    """Actual Content synchronization with an object store that survives cancellation."""
    from urllib.error import HTTPError
    library = ls
    wire = r2
    root = tmp_path / 'Builds'
    for folder in library.CONTENT_FOLDERS:
        (root / folder).mkdir(parents=True)
    first = 'Research/first.txt'
    second = 'Templates/SVG/second.svg'
    (root / first).write_bytes(b'first bytes')
    write(root, second, b'second bytes')
    cfg = {'bucket': 'cdn-assets-dev', 'object_prefix': 'cdn-assets-dev',
           'endpoint_url': 'https://fixture.invalid'}
    prefix = 'cdn-assets-dev/BuildsContent/Files/'
    index = 'cdn-assets-dev/BuildsContent/index.json'
    store = {}
    puts, gets, reports = [], [], []
    fail_on = None

    def etag(data):
        return hashlib.sha256(data).hexdigest()

    def request(cfg, method, key):
        if method == 'DELETE':
            del store[key]
            return 204, {}, b''
        assert method == 'GET'
        if key not in store:
            raise HTTPError(key, 404, 'Missing', {}, None)
        return 200, {}, store[key]

    def listing(cfg, object_prefix):
        assert object_prefix + '/' == prefix
        return {key[len(prefix):]: {'size': len(data), 'etag': etag(data)}
                for key, data in store.items() if key.startswith(prefix)}

    def put(cfg, key, path):
        puts.append(key)
        if key == fail_on:
            raise KeyboardInterrupt()
        store[key] = path.read_bytes()

    def get(cfg, key, path, expected_size):
        gets.append(key)
        data = store[key]
        assert len(data) == expected_size
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return etag(data)

    monkeypatch.setattr(wire, '_request', request)
    monkeypatch.setattr(wire, '_list_remote', listing)
    monkeypatch.setattr(wire, '_put_file', put)
    monkeypatch.setattr(wire, '_get_file', get)
    monkeypatch.setattr(wire, '_cache_purge_settings', lambda cfg: None)
    monkeypatch.setattr(wire, 'purge_bucket_cache', lambda cfg: None)

    def publish():
        import tempfile
        with tempfile.TemporaryDirectory(dir=tmp_path) as work:
            scratch = Path(work)
            transport = library.R2Transport(cfg, 'internal', 'content', scratch, reports.append)
            return library.synchronize(root, root, 'content', 'internal', transport,
                                       'publish', scratch, report=reports.append)

    if scenario == 'wrong-prefix':
        store['BuildsContent/index.json'] = json.dumps(library.inventory(root, 'content')).encode()
        with pytest.raises(RuntimeError, match='manifest exists at bucket=.*key=BuildsContent/index.json'):
            publish()
        assert not puts and not gets
        return
    if scenario == 'legacy-orphans':
        store[prefix + first] = (root / first).read_bytes()
        store[prefix + second] = (root / second).read_bytes()
        publish()
        assert puts == [index]
        assert gets == [prefix + first, prefix + second]
    elif scenario == 'different-orphan':
        store[prefix + second] = b'other unindexed revision'
        with pytest.raises(RuntimeError, match='Unindexed or changed R2 content object'):
            publish()
        assert not puts and index not in store
        return
    elif scenario == 'interrupted-update':
        publish()
        original_index = store[index]
        (root / first).write_bytes(b'changed first')
        (root / second).write_bytes(b'changed second')
        fail_on = prefix + second
        with pytest.raises(KeyboardInterrupt):
            publish()
        assert store[index] == original_index
        puts.clear()
        gets.clear()
        fail_on = None
        publish()
        assert puts == [prefix + second, index]
        assert gets == [prefix + second]
        assert any('1 uploads, 1 verified objects reused' in line for line in reports)
    elif scenario == 'interrupted':
        fail_on = prefix + second
        with pytest.raises(KeyboardInterrupt):
            publish()
        assert index not in store and prefix + first in store
        puts.clear()
        gets.clear()
        fail_on = None
        publish()
        assert puts == [prefix + second, index]
        assert gets == [prefix + second]
        assert any('1 uploads, 1 verified objects reused' in line for line in reports)
    else:
        publish()
        puts.clear()
        gets.clear()
        if scenario == 'missing-index':
            del store[index]
            with pytest.raises(RuntimeError, match='Previously synchronized Content manifest is missing'):
                publish()
            assert not puts and not gets
            return
        if os.name == 'nt':
            pytest.skip('POSIX permission mode test')
        (root / first).chmod(0o755 if (root / first).stat().st_mode & 0o777 != 0o755 else 0o644)
        publish()
        assert puts == [index]
        assert not gets

    assert json.loads(store[index]) == library.inventory(root, 'content', with_times=True)
    puts.clear()
    gets.clear()
    publish()
    assert not puts and not gets
    # One real content change does not cause the other file to be transferred.
    (root / first).write_bytes(b'new first revision')
    publish()
    assert puts == [prefix + first, index]
    assert gets == [prefix + first]
    puts.clear()
    gets.clear()
    publish()
    assert not puts and not gets


def test_content_excludes_legacy_generated_templates_and_lagomorph(tmp_path):
    retained = ('Templates/SVG/Current.svg', 'Templates/RAG/cinter/records.jsonl')
    obsolete = ('Templates/Output/CONV-CINTER.jpg', 'Templates/Installers/LAGOMORPH-Food.jpg',
                'Templates/Manifest/old.json', 'Templates/Legacy.jpg', 'Lagomorph/Old --> Name')
    for name in retained + obsolete:
        write(tmp_path, name, b'fixture')
    local = ls.inventory(tmp_path, 'content')
    assert set(local['files']) == set(retained)
    receipt = {'sha256': 'a' * 64, 'bytes': 1, 'mode': 0o644}
    legacy = ls.manifest('content', {name: receipt for name in retained + obsolete})
    assert set(ls.validate('content', legacy)['files']) == set(retained)
    assert all((tmp_path / name).is_file() for name in obsolete)
    for folder in ls.CONTENT_FOLDERS:
        (tmp_path/folder).mkdir(exist_ok=True)
    doc = ls.inventory(tmp_path, 'content')
    ls.require_content_folders(doc, 'Published library')
    assert 'Lagomorph' not in doc['directories']
    assert (tmp_path/'Lagomorph/Old --> Name').read_bytes() == b'fixture'
