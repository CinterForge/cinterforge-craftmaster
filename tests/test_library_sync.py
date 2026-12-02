"""No network credentials: exercise the actual remote controller payloads and R2 keys."""
import hashlib
import json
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
        return json.dumps(ls.inventory(ls.library_root(self.root/'Builds',kind),kind,missing_ok=True)).encode()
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
    builds=tmp_path/'Builds'; root=ls.library_root(builds,kind); root.mkdir(parents=True)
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
    remote=ls.library_root(ssh.root/'Builds',kind)
    prefix='cinterforge/assets/beta' if kind=='assets' else 'InteractiveFiction/beta/Projects'
    index=prefix+'/index.json' if kind=='assets' else 'InteractiveFiction/beta/Projects.json'
    assert json.loads(store[index])==ls.inventory(root,kind)==ls.inventory(remote,kind)
    assert store[prefix+'/'+name]==(remote/name).read_bytes()==b'one'
    assert not any('DS_Store' in k or '__MACOSX' in k or '._copy' in k for k in store)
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
    b=tmp_path/'OtherBuilds'; r=ls.library_root(b,kind)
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


def test_selected_asset_does_not_remove_other_assets(tmp_path):
    builds=tmp_path/'Builds'; root=ls.library_root(builds,'assets'); write(root,'Schematics/A.schem',b'a'); write(root,'Images/B.png',b'b')
    ssh=LocalSSH(tmp_path/'server'); remote=ls.library_root(ssh.root/'Builds','assets')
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


def test_explicit_replace_scoped_conflict_and_finder_directory(tmp_path):
    builds=tmp_path/'Builds'; root=ls.library_root(builds,'assets'); write(root,'Schematics/Old/A.schem',b'a'); write(root,'Images/B.png',b'b')
    ssh=LocalSSH(tmp_path/'server'); remote=ls.library_root(ssh.root/'Builds','assets')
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


def test_content_publish_syncs_sources_before_same_archive_activation(tmp_path,monkeypatch):
    builds=tmp_path/'Builds'; archive=write(builds,'Assets/CraftUContent/Content.zip',b'archive fixture')
    write(builds,'InteractiveFiction/Projects/STORY-Test/Data/layout.json',b'layout')
    monkeypatch.setattr(driver,'BUILDS',builds); monkeypatch.setattr(dep,'targets',lambda:{'interserver':{}})
    events=[]
    monkeypatch.setattr(driver,'build_content',lambda:events.append(('build',)) or archive)
    def sync(d,kind,action,dest,**opts):
        assert opts['expected_local']==ls.inventory(ls.library_root(builds,kind),kind)
        assert opts['require_equal'] is True
        events.append(('sync',kind,dest))
    monkeypatch.setattr(ls,'operation',sync)
    monkeypatch.setattr(driver,'publish_content_channel',lambda channel,**opts:events.append(('r2',channel,opts['archive'],opts['projects'])))
    monkeypatch.setattr(dep,'local',lambda d,a,name,**opts:events.append(('server',name,opts['content_archive'])))
    driver.dispatch(['publish','content','beta','interserver'])
    assert events==[('build',),('sync','assets','beta'),('sync','stories','beta'),('sync','assets','interserver'),('sync','stories','interserver'),('r2','beta',archive,False),('server','interserver',archive)]
    # A source conflict must not activate new runtime content.
    events.clear()
    def fail(*args,**kw): raise RuntimeError('conflict')
    monkeypatch.setattr(ls,'operation',fail)
    with pytest.raises(RuntimeError,match='conflict'): driver.dispatch(['publish','content','beta','interserver'])
    assert events==[('build',)]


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
