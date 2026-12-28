"""Offline data ownership/closure tests. Fixtures are not Minecraft parity evidence."""
from __future__ import annotations
import tempfile
import errno
import shutil
import io
import tarfile
import os
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from lifecycle import minecraft_data as m
from lifecycle import driver
from data.CinterForgeBedrockAccess import authored_essentials_roots, authored_essentials_sources


class ReferenceDataTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {'CINTER_CRAFTMASTER_SAVES_ROOT': temp.name})
        env.start()
        self.addCleanup(env.stop)

    @property
    def project_data(self):
        return m.project_content_data(driver.REPO/'data')

    def test_java_provider_uses_owner_paths_in_foreign_interpreter(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            foreign = root / 'lifecycle'
            foreign.mkdir()
            (foreign / '__init__.py').write_text('')
            (foreign / 'application_paths.py').write_text(
                'raise AssertionError("Foreign application paths imported")')
            stage = root / 'stage/data'
            stage.mkdir(parents=True)
            files = {}
            for name in ('minecraft_data.py', 'application_paths.py', 'story_paths.py',
                         'world_artifacts.py', 'java_server.py', 'JavaGenerate.mcfunction',
                         'CinterForgeJava.py'):
                source = driver.REPO / 'lifecycle' / name
                if not source.is_file():
                    source = driver.REPO / 'data' / name
                shutil.copyfile(source, stage / name)
                files['data/' + name] = m.digest(stage / name)
            pin = dict(m._java_pin(), version='26.4.1', metadata_sha1='1'*40,
                       metadata_url='https://piston-meta.mojang.com/v1/packages/'+'1'*40+'/26.4.1.json',
                       server_sha1='2'*40)
            m.json_write(stage / 'JavaRelease.json', pin)
            files['data/JavaRelease.json'] = m.digest(stage / 'JavaRelease.json')
            (stage.parent / 'manifest.json').write_text(json.dumps({
                'schema': 'cinterforge.craftmaster.stage.v1', 'files': files}))
            script = """
import importlib.util
from pathlib import Path
import sys
import lifecycle
source, stage, expected = map(Path, sys.argv[1:])
spec = importlib.util.spec_from_file_location('java_owner', source / 'data/CinterForgeJava.py')
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)
for location, staged in ((source / 'lifecycle', False), (stage, True)):
    provider = owner.provider(location, staged=staged)
    assert provider.application_root() == expected
    assert provider.projects_root() == expected / 'Projects'
    assert provider.JAVA_VERSION == ('26.4.1' if staged else '26.4')
assert 'lifecycle.application_paths' not in sys.modules
(stage / 'application_paths.py').write_text('changed')
try:
    owner.provider(stage)
except RuntimeError as exc:
    assert 'checksum mismatch: application_paths.py' in str(exc)
else:
    raise AssertionError('Tampered helper accepted')
"""
            env = dict(os.environ, CINTERFORGE_ROOT=str(root / 'native'))
            env.pop('CINTERFORGE_PROJECTS_ROOT', None)
            subprocess.run([sys.executable, '-B', '-c', script, str(driver.REPO),
                            str(stage), str(root / 'native')], cwd=root, env=env, check=True)

    def test_build_resource_scratch_cleanup_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'source.json'
            source.write_bytes(b'new resource')
            destination = root/'Runtime/linux/data'
            destination.mkdir(parents=True)
            (destination/'old.json').write_bytes(b'previous resource')
            original_rmtree = shutil.rmtree
            original_replace = os.replace
            with (patch.object(m, 'reference_root', return_value=root),
                  patch.object(m, 'REFERENCE_NAMES', ()),
                  patch.object(m, 'authored_runtime_sources', return_value={'new.json': source}),
                  patch.object(m, 'craftu_runtime_sources', return_value={}),
                  patch.object(m, 'reviewed_overlay', return_value=source),
                  patch.object(m.time, 'sleep')):
                # Actual shared-mount symptom: repeated ENOTEMPTY removing a
                # retired directory must not invalidate the installed closure.
                error = OSError(errno.ENOTEMPTY, 'Directory not empty')
                with (patch.object(m.shutil, 'rmtree', side_effect=error) as cleanup,
                      patch('sys.stderr', new_callable=io.StringIO) as stderr):
                    hashes = m.stage_build_resources(root, root, destination, ())
                    self.assertEqual(cleanup.call_count, 6)
                    self.assertIn('cleanup deferred', stderr.getvalue())
                self.assertEqual(hashes, {'new.json': m.digest(source), 'ResourcesNew.json': m.digest(source)})
                self.assertEqual((destination/'new.json').read_bytes(), b'new resource')
                self.assertFalse((destination/'old.json').exists())
                self.assertEqual({p.name for p in destination.iterdir()}, set(hashes))
                for retired in destination.parent.glob('Resources-*'):
                    original_rmtree(retired)
                # A failed actual replacement must still fail, not be treated
                # as harmless cleanup. The previous installed tree survives.
                def fail_install(src, dst):
                    if Path(src).name == 'data' and Path(dst) == destination and Path(src) != destination:
                        raise OSError(errno.EIO, 'install failed')
                    return original_replace(src, dst)
                source.write_bytes(b'next version')
                with patch.object(m.os, 'replace', side_effect=fail_install):
                    with self.assertRaisesRegex(OSError, 'install failed'):
                        m.stage_build_resources(root, root, destination, ())
                self.assertEqual((destination/'new.json').read_bytes(), b'new resource')
                self.assertEqual(list(destination.parent.glob('Resources-*')), [])

    def test_repository_content_commands_do_not_require_stage(self):
        with tempfile.TemporaryDirectory() as temp:
            builds = Path(temp) / 'Builds'
            root = builds / 'Applications/CinterForgeCraftMaster'
            with patch.object(driver, 'BUILDS', builds), patch.object(driver, 'ROOT', root), \
                    patch.dict(os.environ, {'CINTER_CRAFTMASTER_REFERENCE_ROOT': '',
                                            'CINTERFORGE_SETUP_DISABLE_UPLOADS': '0'}), \
                    patch.object(m, 'setup_content') as install, \
                    patch.object(m, 'installed_content_setup', side_effect=AssertionError('Stage is not required')), \
                    patch.object(driver, 'build_content') as build:
                for channel in ('local', 'beta', 'release'):
                    with self.subTest(channel=channel):
                        driver.dispatch(['setup', 'content', channel])
                        install.assert_called_with(builds, driver.REPO/'data', channel, interserver_url=None)
                build.assert_not_called()
                driver.dispatch(['publish', 'content', 'local'])
                build.assert_called_once_with()
                install.assert_called_with(builds, driver.REPO/'data', 'local')
                self.assertFalse((root/'Stage').exists())

    def test_multi_story_legacy_content_owner(self):
        from data import craftu_construct as c
        with tempfile.TemporaryDirectory() as temp:
            builds = Path(temp) / 'Builds'
            projects = builds.parent / 'CinterForge/Projects'
            owner = projects / 'STORY-CraftMaster-University'
            lobby = projects / 'STORY-Lets-All-Go-to-the-Lobby'
            dracula = projects / 'STORY-Dracula'
            for project in (owner, lobby, dracula):
                (project / 'Data').mkdir(parents=True)
                (project / 'Data/layout.json').write_text('{}')
            with patch.dict(os.environ, {'CINTER_WORLD_PROJECT': '', 'CINTER_CRAFTU_PROJECT': '', 'CINTERFORGE_PROJECTS_ROOT': str(projects)}), \
                    patch.object(driver, 'BUILDS', builds), \
                    patch.object(c, 'prepare_structures', return_value={'variants': 1}) as prepare:
                self.assertEqual(c.project_content_data(driver.REPO, builds), owner / 'Data')
                self.assertEqual(driver.setup_mosaicary_structures(), {'variants': 1})
                self.assertEqual(prepare.call_args.args[1], owner)
                with self.assertRaisesRegex(ValueError, 'Multiple world projects'):
                    c.craftu_project(driver.REPO, builds)
                with patch.dict(os.environ, {'CINTER_WORLD_PROJECT': str(lobby)}):
                    self.assertEqual(c.craftu_project(driver.REPO, builds), lobby)
                    self.assertEqual(c.project_content_data(driver.REPO, builds), owner / 'Data')
                    self.assertEqual(driver.setup_mosaicary_structures(), {'variants': 1})
                    self.assertEqual(prepare.call_args.args[1], owner)

    def test_project_owned_content_sources(self):
        from data import craftu_construct as owner
        from lifecycle.runtime_api import server_sdk_root
        from lifecycle.runtime_sdk import distribution
        authored = driver.REPO/'data'
        canonical = owner.canonical_lobby(driver.REPO,driver.BUILDS)
        sdk = driver.REPO/'RuntimeSDK'
        with tempfile.TemporaryDirectory(dir=driver.BUILDS) as directory:
            builds = Path(directory)
            local = builds/'OwnerSDK'
            shutil.copytree(sdk,local,ignore=shutil.ignore_patterns('__pycache__','.DS_Store','._*','Intermediates','Build','Index'))
            lobby = builds/'Projects'/canonical.name
            shutil.copytree(canonical,lobby,ignore=shutil.ignore_patterns('__pycache__','.DS_Store','._*','Intermediates','Build','Index','Game','Site'))
            staged = builds/'Applications/CinterForgeServer/ServerSDK/Stage/ServerSDK'
            shutil.copytree(server_sdk_root(driver.BUILDS),staged)
            shutil.copytree(distribution(driver.BUILDS),distribution(builds))
            for story in ('STORY-Dracula','STORY-Candlewood'):
                path=builds/'Projects'/story/'Data'
                path.mkdir(parents=True); (path/'layout.json').write_text('{}')
            (lobby/'Source/Intermediates').mkdir()
            (lobby/'Source/Intermediates/stale.json').write_text('{}')
            (lobby/'Source/.DS_Store').write_text('noise')
            with patch.dict(os.environ,{'CINTER_BUILDS_ROOT':str(builds),'CINTERFORGE_ASSETS_ROOT':str(builds/'Assets'),'CINTERFORGE_PROJECTS_ROOT':str(builds/'Projects'),'CINTER_CRAFTU_PROJECT':'','CINTER_WORLD_PROJECT':''}), patch.object(driver,'BUILDS',builds), patch.object(owner,'craftmaster_assets',return_value=local):
                standalone=m.authored_runtime_sources(authored,driver.DATA,builds)
                shared=local/'Java'
                self.assertEqual(standalone['java_object_resources/pack.mcmeta'],shared/'java_object_resources/pack.mcmeta')
                self.assertEqual(standalone['java_object_resources/assets/cinterforge/textures/object/arcade_screen.png'],shared/'java_object_resources/assets/cinterforge/textures/object/arcade_screen.png')
                for member in ('font/dialog_pixels.json','textures/font/dialog_pixels.png'):
                    name='java_object_resources/assets/cinterforge/'+member
                    self.assertEqual(standalone[name],shared/name)
                packs,bindings=m.story_item_pack_inputs(lobby)
                self.assertEqual(set(bindings),{'gold-coin','popcorn'})
                java=packs['java_object_resources']
                self.assertEqual(len(java),8)
                self.assertNotIn('assets/cinterforge/textures/object/arcade_screen.png',java)
                self.assertEqual(len(json.loads(java['assets/minecraft/atlases/items.json'])['sources']),2)
                self.assertFalse(any('/item/story/' in n or '/items/story/' in n for n in standalone if n.startswith('java_object_resources/')))
                self.assertEqual(standalone['java_object_datapack/pack.mcmeta'],shared/'java_object_datapack/pack.mcmeta')
                prefix='Projects/'+m.LOBBY_PROJECT+'/'
                self.assertFalse(any(n.startswith(prefix+'Data/') for n in standalone))
                for pack in ('bedrock_status_bridge','bedrock_terminal_resources'):
                    self.assertEqual(standalone[pack+'/manifest.json'],authored_essentials_roots(authored,builds)[pack]/'manifest.json')
                    self.assertFalse(any(n.startswith(prefix+'Source/'+pack+'/') for n in standalone))
                for name in ('Events.js','Status.js','PlayerPositions.js','Inventory.js','Forms.js','Observations.js'):
                    self.assertEqual(standalone['bedrock_status_bridge/scripts/'+name],staged/'Bedrock'/name)
                for name in ('TerminalGeometry.js','StoragePolicy.js','SpatialPolicy.js'):
                    self.assertEqual(standalone['bedrock_status_bridge/scripts/'+name],staged/'Bedrock/JavaScript'/name)
                policy=staged/'Bedrock/JavaScript/SpatialPolicy.js'
                original=policy.read_bytes()
                try:
                    policy.write_bytes(original+b'\n// changed after Stage')
                    with self.assertRaisesRegex(RuntimeError,'unverified Essentials member'):
                        m.authored_runtime_sources(authored,driver.DATA,builds)
                finally:
                    policy.write_bytes(original)
                self.assertIn(prefix+'Source/bedrock_object_datapack/manifest.json',standalone)
                self.assertIn(prefix+'Source/bedrock_object_resources/manifest.json',standalone)
                self.assertFalse(any('Intermediates' in n or '.DS_Store' in n for n in standalone if n.startswith(prefix)))
                self.assertTrue(all(path.is_relative_to(lobby) for name,path in standalone.items() if name.startswith(prefix)))
                layout=lobby/'Source/layout.json'; layout.rename(layout.with_suffix('.missing'))
                with self.assertRaisesRegex(RuntimeError,'Missing canonical Lobby'):
                    m.authored_runtime_sources(authored,driver.DATA,builds)
                layout.with_suffix('.missing').rename(layout)
                self.assertFalse(any(n.startswith('craftu/') for n in standalone))
                self.assertEqual(m.craftu_runtime_sources(builds,authored),{})
                self.assertIsNone(driver.setup_mosaicary_structures())
                driver.asset_check(authored,authored=True)
                self.assertFalse((builds/'Assets/CraftMaster').exists())

    def test_new_runtime_resources_discovered_without_allowlist(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'data'
            for name in ('NewEditor.js','new_module.py','BedrockReport/new.html','new_pack/assets/file.json','mappings/draft.json','.DS_Store','new_pack/.DS_Store','new_pack/Icon\r','new_pack/._file.json','__MACOSX/noise','__pycache__/module.pyc'):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
            from data import craftu_construct
            lobby=craftu_construct.canonical_lobby(driver.REPO,driver.BUILDS)
            from lifecycle.runtime_sdk import distribution
            with patch.object(craftu_construct,'canonical_lobby',return_value=lobby), patch.object(craftu_construct,'craftu_content_project',return_value=None), patch.object(m,'base_project_pack_sources',return_value={}):
                sources=m.authored_runtime_sources(root,(),driver.BUILDS,runtime_sdk=distribution(driver.BUILDS))
            expected={'NewEditor.js','new_module.py','BedrockReport/new.html','new_pack/assets/file.json'}
            self.assertTrue(expected <= set(sources))
            self.assertFalse(any(n.startswith(('mappings/','__MACOSX/','__pycache__/')) or '.DS_Store' in n or '._' in n for n in sources))

    def test_craftu_item_artwork_closure(self):
        from html.parser import HTMLParser
        from zipfile import ZipFile
        from io import BytesIO
        import sys, runpy
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            addon_archive = runpy.run_path(str(driver.REPO / 'data/java_server.py'))['addon_archive']
        data = self.project_data
        sources = m.authored_runtime_sources(driver.REPO/'data', driver.DATA)
        catalog = json.loads((data / 'craftu/item-artwork.json').read_text())['records']
        self.assertEqual(len(catalog), 682)
        self.assertEqual(sum(r['kind'] in ('sale item', 'sale container') for r in catalog.values()), 519)
        atlas = json.loads((data / 'bedrock_craftu_resources/textures/item_texture.json').read_text())['texture_data']
        with ZipFile(BytesIO(addon_archive(data, 'java_object_resources', 'assets'))) as archive:
            for row in catalog.values():
                self.assertIn(row['texture'], sources)
                self.assertEqual(archive.read(row['texture'].split('/', 1)[1]), sources[row['texture']].read_bytes())
                if row['java_model']:
                    item = row['java_model'].split(':', 1)[1]
                    model = json.loads(archive.read('assets/cinterforge/items/' + item + '.json'))['model']['model']
                    texture = json.loads(archive.read('assets/cinterforge/models/' + model.split(':', 1)[1] + '.json'))['textures']['layer0']
                    self.assertIn('assets/cinterforge/textures/' + texture.split(':', 1)[1] + '.png', archive.namelist())
                    entry = atlas[row['bedrock_icon']]['textures']
                    self.assertEqual(sources['bedrock_craftu_resources/' + entry + '.png'], sources[row['texture']])
        class Icons(HTMLParser):
            def __init__(self):
                super().__init__(); self.paths = []
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'img' and attrs.get('class') == 'item-icon': self.paths.append(attrs['src'])
        count = merchandise = 0
        for page in (data / 'craftu').rglob('*.html'):
            parser = Icons(); parser.feed(page.read_text())
            count += len(parser.paths)
            if page.parent.name == 'faculty': merchandise += len(parser.paths)
            for path in parser.paths:
                self.assertIn((page.parent / path).resolve(), sources.values())
        self.assertEqual(count, 622)
        self.assertEqual(merchandise, 519)

    def test_craftu_model_viewer_resources(self):
        import hashlib
        from html.parser import HTMLParser
        from urllib.parse import urlsplit, parse_qs
        data = self.project_data
        site = data / 'craftu'
        vendor = site / 'vendor/babylon/9.26.1'
        manifest = json.loads((vendor / 'manifest.json').read_text())
        self.assertEqual(manifest['babylon_version'], '9.26.1')
        self.assertEqual(manifest['files'][0]['sha256'], '2aa5ca3f8c6710f0a9e6db0eabf0772a1c950a431241a1197c5e7f68f33bc6d6')
        self.assertEqual(hashlib.sha256((vendor / 'babylon.js').read_bytes()).hexdigest(), manifest['files'][0]['sha256'])
        self.assertEqual((vendor / 'babylon.js').stat().st_size, manifest['files'][0]['bytes'])
        sources = m.authored_runtime_sources(driver.REPO/'data', driver.DATA)
        for name in ('models.html', 'minecraft-model.js', 'offline-assets.js', 'vendor/babylon/9.26.1/babylon.js', 'vendor/babylon/9.26.1/LICENSE.txt'):
            self.assertIn('craftu/' + name, sources)
        catalog = json.loads((site / 'item-artwork.json').read_text())['records']
        self.assertEqual((site / 'offline-assets.js').read_text(), m.craftu_offline_assets(data))
        class Links(HTMLParser):
            def __init__(self): super().__init__(); self.links=[]
            def handle_starttag(self, tag, attrs):
                attrs=dict(attrs)
                if tag=='a' and attrs.get('class')=='model-thumbnail': self.links.append(attrs['href'])
        count=0
        for page in site.rglob('*.html'):
            parser=Links();parser.feed(page.read_text())
            for link in parser.links:
                target=urlsplit(link);key=parse_qs(target.query)['item'][0]
                self.assertEqual((page.parent / target.path).resolve(), site / 'models.html')
                row=catalog[key]
                self.assertTrue(row['texture'])
                count+=1
        self.assertEqual(count,652)

    def test_craftu_education_standin_pack_closure(self):
        import sys, runpy
        from zipfile import ZipFile
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            archive = runpy.run_path(str(driver.REPO / 'data/java_server.py'))['addon_archive']
        data = self.project_data
        sources = m.authored_runtime_sources(driver.REPO/'data', driver.DATA)
        catalog = json.loads((data / 'craftu/item-artwork.json').read_text())['records']
        variants = {row['minecraft_id']: row for row in catalog.values() if 'java_standin' in row}
        self.assertEqual(len(variants), 192)
        self.assertEqual(len({row['java_standin']['geometry'] for row in variants.values()}), 15)
        self.assertEqual(sum(row['java_standin']['collision'] == 'barrier' for row in variants.values()), 145)
        self.assertFalse(any('whiteboard' in key for key in variants))
        with ZipFile(io.BytesIO(archive(data, 'java_object_resources', 'assets'))) as rp, ZipFile(io.BytesIO(archive(data, 'java_object_datapack', 'data'))) as dp:
            sprites = {entry['resource'] for entry in json.loads(rp.read('assets/minecraft/atlases/items.json'))['sources']}
            for identity, row in variants.items():
                key = identity.split(':')[1]
                standin = row['java_standin']
                item = 'assets/cinterforge/items/standin/' + key + '.json'
                model = json.loads(rp.read(item))['model']['model'].split(':')[1]
                model = json.loads(rp.read('assets/cinterforge/models/' + model + '.json'))
                family = json.loads(rp.read('assets/cinterforge/models/' + model['parent'].split(':')[1] + '.json'))
                self.assertTrue(family['elements'])
                for elem in family['elements']:
                    self.assertTrue(all(-16 <= a < b <= 32 for a,b in zip(elem['from'],elem['to'])))
                    self.assertTrue(all(face['texture'][1:] in model['textures'] for face in elem['faces'].values()))
                self.assertTrue(set(model['textures'].values()) <= sprites)
                self.assertIn(standin['texture'], sources)
                self.assertEqual(rp.read(standin['texture'].split('/',1)[1]), sources[standin['texture']].read_bytes())
                for action in ('give','place','mount','remove'):
                    name = 'data/cinterforge/function/standin/' + action + '/' + key + '.mcfunction'
                    self.assertIn('java_object_datapack/' + name, sources)
                    command = dp.read(name).decode()
                    self.assertIn(key, command)
                    if action == 'mount':
                        self.assertIn('minecraft:air', command)
                        self.assertIn('cinterforge:consume_one', command)
                        self.assertIn(standin['placed_model'], command)
                    if action == 'remove':
                        self.assertIn('distance=..0.2', command)
                self.assertEqual(standin['bedrock_conversion'], 'pending')

    def test_craftu_faculty_lectern_skins(self):
        import hashlib
        data = self.project_data
        assets = data / 'java_object_resources/assets/cinterforge'
        records = json.loads((data / 'craftu/item-artwork.json').read_text())['records']
        stations = {key: row for key, row in records.items() if row['kind'] == 'workstation'}
        self.assertEqual(len(stations), 30)
        hashes = set()
        for station, row in stations.items():
            key = station.removeprefix('station-')
            self.assertEqual(row['workstation_model'], 'cinterforge:workstation/' + key)
            skin = data / row['texture']
            hashes.add(hashlib.sha256(skin.read_bytes()).hexdigest())
            item = json.loads((assets / 'items/workstation' / (key + '.json')).read_text())
            model = json.loads((assets / 'models' / (item['model']['model'].split(':')[1] + '.json')).read_text())
            self.assertEqual(model['parent'], 'minecraft:block/lectern')
            self.assertEqual(set(model['textures'].values()), {'cinterforge:object/workstation/' + key})
            self.assertIn('../../' + row['texture'], (data / 'craftu/faculty' / (key + '.html')).read_text())
        self.assertEqual(len(hashes), 30)
        code = (driver.REPO/'data/craftu_construct.py').read_text()
        self.assertNotIn('function cinterforge:visual/attach_cinterforge', code)
        self.assertIn('minecraft:lectern[facing=', code)

    def test_craftu_faculty_trade_catalog(self):
        from data import craftu_construct as c
        data=self.project_data
        project=c.craftu_project(driver.REPO,driver.BUILDS)
        if project is None or not (project/'Data/world.json').is_file():
            self.skipTest('Optional current authored CraftU project not available')
        people=c.entities(project,'Characters'); items=c.entities(project,'Items')
        art=json.loads((data/'craftu/item-artwork.json').read_text())['records']
        offers,deferred=c.faculty_offers(people,items,art,data)
        self.assertEqual(len(offers),30)
        self.assertEqual(sum(map(len,offers.values())),511)
        self.assertEqual(len(deferred),8)
        self.assertEqual(len(offers['dmitri-mendeleev']),125)
        for person,recipes in offers.items():
            expected=[key for key in people[person]['merchandise_ids'] if key not in deferred]
            self.assertEqual(len(recipes),len(expected))
            for key,recipe in zip(expected,recipes):
                record=items[key];price=record['emerald-price']
                self.assertIn('"craftu_id":'+c.quote(key),recipe)
                self.assertIn('buy:{id:"minecraft:emerald",count:'+str(price)+'}',recipe)
                self.assertIn('priceMultiplier:0f',recipe)
                if art[key].get('java_standin'):
                    self.assertIn('kind:"education_standin"',recipe)
                    self.assertIn(c.quote(art[key]['java_model']),recipe)
        self.assertTrue(all(items[k]['minecraft_id'].startswith('cinter:whiteboard_') for k in deferred))
        broken=dict(people); broken['dmitri-mendeleev']=dict(people['dmitri-mendeleev'],merchandise_ids=[])
        with self.assertRaisesRegex(ValueError,'merchandise list mismatch'):
            c.faculty_offers(broken,items,art,data)

    def test_craftu_variable_authoring_inventory(self):
        import copy, shutil
        from data import craftu_construct as c
        project=c.craftu_project(driver.REPO,driver.BUILDS); models=driver.BUILDS/'Assets/Mosaicary'
        if project is None or not (models/'Structures/Index.json').is_file():
            self.skipTest('Current project and prepared structures required')
        scratch=driver.ROOT/'Tests'; scratch.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as temp:
            candidate=Path(temp)/project.name; shutil.copytree(project/'Data',candidate/'Data')
            data=candidate/'Data'; world=m.json_read(data/'world.json'); campus=m.json_read(data/'layout.json')
            source=candidate/world['source']; source.parent.mkdir(parents=True)
            source.write_bytes((project/world['source']).read_bytes()+b'\n[fixture-only source change]\n')
            art=m.json_read(data/'craftu/item-artwork.json'); records=art['records']
            baseline_world=(project/'Data/world.json').read_bytes()
            baseline_campus=(project/'Data/layout.json').read_bytes()
            groups = {'Locations':'places','Characters':'people','Items':'things'}
            def add(kind,row):
                path=data/(groups[kind]+'.json')
                rows=m.json_read(path); rows.append(row); m.json_write(path,rows)
            def clone(kind,old,key,name):
                row=copy.deepcopy(next(row for row in m.json_read(data/(groups[kind]+'.json')) if row['id']==old))
                row.update(id=key,name=name)
                position=campus['positions'].get(groups[kind],{}).get(old)
                if position is not None: campus['positions'][groups[kind]][key]=copy.deepcopy(position)
                return row
            def remove(kind,key):
                path=data/(groups[kind]+'.json'); m.json_write(path,[row for row in m.json_read(path) if row['id']!=key])
                campus['positions'].get(groups[kind],{}).pop(key,None)
            room=clone('Locations','computer-science-and-ai-building','fixture-room','Fixture Room')
            room['kind']='room'; room['connections']={}; add('Locations',room)
            person=clone('Characters','alan-turing','fixture-professor','Fixture Professor')
            person.update(workstation_id='station-fixture-professor',merchandise_list_id='fixture-merchandise-list',merchandise_ids=['fixture-supply']); add('Characters',person)
            station=clone('Items','station-alan-turing',person['workstation_id'],'Fixture Workstation')
            station.update(assigned_worker_id=person['id']); add('Items',station)
            listing=clone('Items','alan-turing-merchandise-list',person['merchandise_list_id'],'Fixture Merchandise')
            listing.update(list_owner_id=person['id'],merchandise_ids=person['merchandise_ids']); add('Items',listing)
            supply=clone('Items','alan-turing-supply','fixture-supply','Fixture Supply')
            supply.update(seller_id=person['id'],initial_holder={'category':'Characters','id':person['id']},runtime_id=10000,short_id='I10000'); add('Items',supply)
            for old,row in (('station-alan-turing',station),('alan-turing-merchandise-list',listing),('alan-turing-supply',supply)):
                records[row['id']]=dict(records[old],name=row['name'])
            m.json_write(data/'layout.json',campus); m.json_write(data/'craftu/item-artwork.json',art)
            # Historical counts/source hash intentionally unchanged. The explicit
            # inventory and real references determine the actual input closure.
            groups=c.validate_project_records(candidate,world,campus)
            original=tuple(len(c.entities(project,k)) for k in ('Locations','Characters','Items'))
            self.assertEqual(tuple(map(len,groups)),(original[0]+1,original[1]+1,original[2]+3))
            resolved=c.resolve_campus(candidate,models,driver.BUILDS/'Assets')
            (Path(temp)/'Resolved').mkdir()
            closure=m._craftu_construction_sources(candidate,models,models/'Structures',resolved=resolved,generated=Path(temp)/'Resolved')
            self.assertIn('craftu_construction/Project/Data/things.json',closure)
            plan=Path(temp)/'Plan.mcfunction'; logs=[]
            c.create(candidate,models,(0,64,0),plan,logs.append,structures=models/'Structures',data=data,authoring=True)
            text=plan.read_text(); self.assertIn('craftu.fixture-professor',text); self.assertIn('fixture-supply',text)
            self.assertIn('cinterforge:workstation/alan-turing',text)
            if world.get('source_sha256'): self.assertTrue(any('Inform source differs' in line for line in logs))
            # Incomplete additions and dangling references must fail with IDs.
            remove('Items','fixture-supply')
            with self.assertRaisesRegex(ValueError,'merchandise_ids references missing Items record.*fixture-supply'):
                c.validate_project_records(candidate,world,campus)
            for kind,keys in (('Characters',[person['id']]),('Items',[station['id'],listing['id']]),('Locations',[room['id']])):
                for key in keys: remove(kind,key)
            for key in (station['id'],listing['id'],supply['id']): del records[key]
            m.json_write(data/'layout.json',campus); m.json_write(data/'craftu/item-artwork.json',art)
            self.assertEqual(tuple(map(len,c.validate_project_records(candidate,world,campus))),original)
            c.create(candidate,models,(0,64,0),plan,lambda _:None,structures=models/'Structures',data=data,authoring=True)
            self.assertNotIn('craftu.fixture-professor',plan.read_text())
            removed='alan-turing-supply'
            for kind,key in (('Characters','alan-turing'),('Items','alan-turing-merchandise-list')):
                path=data/(groups[kind]+'.json'); rows=m.json_read(path)
                next(row for row in rows if row['id']==key)['merchandise_ids'].remove(removed); m.json_write(path,rows)
            remove('Items',removed); del records[removed]
            m.json_write(data/'layout.json',campus); m.json_write(data/'craftu/item-artwork.json',art)
            self.assertEqual(tuple(map(len,c.validate_project_records(candidate,world,campus))), (original[0],original[1],original[2]-1))
            c.create(candidate,models,(0,64,0),plan,lambda _:None,structures=models/'Structures',data=data,authoring=True)
            self.assertNotIn('"craftu_id":"alan-turing-supply"',plan.read_text())
            self.assertEqual((project/'Data/world.json').read_bytes(),baseline_world)
            self.assertEqual((project/'Data/layout.json').read_bytes(),baseline_campus)

    def test_craftu_staged_construction_without_authoring_workspace(self):
        import subprocess, sys
        from data import craftu_construct as c
        from lifecycle import deployment as dep
        authored=driver.REPO/'data'
        if c.craftu_project(driver.REPO,driver.BUILDS) is None or not (driver.BUILDS/'Assets/Mosaicary/Models').is_dir():
            self.skipTest('Optional authored CraftU inputs absent')
        inputs=m.craftu_runtime_sources(driver.BUILDS,authored)
        self.assertIn('craftu_construction/Project/Data/layout.json',inputs)
        self.assertIn('craftu_construction/Mosaicary/MosaicaryStructures.zip',inputs)
        test_root=driver.BUILDS/'Applications/CinterForgeCraftMaster/Tests';test_root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            root=Path(temp); stage=root/'Stage/linux'; staged=stage/'data'; isolated=root/'EmptyBuilds'
            isolated.mkdir(); world=root/'World';world.mkdir()
            m.setup_references(driver.BUILDS,lambda _:None)
            m.compiled_overlay(authored,lambda _:None,write=True)
            sealed=m.stage_build_resources(driver.BUILDS,authored,staged,driver.DATA)
            self.assertEqual({p.relative_to(staged).as_posix():m.digest(p) for p in staged.rglob('*') if p.is_file()}, sealed)
            # Exercise the real named-deployment packager and archive extractor,
            # not only the Build data copier. ELF-shaped fixture is not a native test.
            binary=stage/'bin/CinterForgeCraftMaster'; binary.parent.mkdir()
            binary.write_bytes(b'\x7fELF'+bytes(1024)); binary.chmod(0o755)
            def seal_stage():
                records={p.relative_to(stage).as_posix():m.digest(p) for p in stage.rglob('*')
                         if p.is_file() and p!=stage/'manifest.json'}
                driver.write_json(stage/'manifest.json',{'schema':'cinterforge.craftmaster.stage.v1',
                    'version':driver.VERSION,'platform':'linux','files':records,'build_sha256':m.digest(binary)})
                return records
            records=seal_stage()
            expected={'data/'+name:m.digest(path) for name,path in inputs.items()}
            self.assertEqual(m.verify_craftu_deployment_sources(staged,records),expected)
            with patch.object(driver,'ROOT',root):
                # Application deployment is independent of construction content.
                closure=staged/'craftu_construction'; saved=root/'SavedClosure'; closure.rename(saved)
                seal_stage()
                with patch.object(m,'craftu_runtime_sources',return_value={}):
                    driver.package('linux',deployment=True)
                    dep.validate_deployment_stage(stage)
                saved.rename(closure);seal_stage()
                artifact=driver.package('linux',deployment=True)
            remote=root/'Remote'; remote.mkdir()
            dep.extract(root/'Distribution'/artifact['filename'],remote,lambda _:None)
            _, remote_data=dep._stage(remote)
            self.assertEqual(m.verify_craftu_deployment_sources(remote_data,records),expected)
            # A genuine installed Python process receives the same data-dir as the
            # VPS controller. No local project/models or source modules are on its path.
            script="""
from pathlib import Path
import sys, java_server as j, craftu_construct as c
root=Path(sys.argv[1]); world=root/'World'; data=Path.cwd()
project,models=j.craftu_construction_inputs(root,data)
assert project.is_relative_to(data) and models.is_relative_to(data)
pack,index=j.mosaicary_cache(root,data)
j.install_mosaicary_pack(world,root,data)
assert c.sha(world/'datapacks'/j.MOSAICARY_PACK)==index['pack_sha256']
count=c.create(project,models,(0,64,0),root/'Plan.mcfunction',structures=pack.parent/'Structures')
assert count>1000, count
print('Pack and plan verified:',count)
"""
            env=dict(os.environ,CINTER_BUILDS_ROOT=str(isolated),CINTER_CRAFTU_PROJECT='',CINTER_CRAFTU_MODELS='',PYTHONPATH='')
            result=subprocess.run([sys.executable,'-B','-c',script,str(root)],cwd=remote_data,env=env,capture_output=True,text=True,timeout=90)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('Pack and plan verified:',result.stdout)
            self.assertFalse(any(isolated.iterdir()))
            self.assertTrue((root/'Plan.mcfunction').is_file())
            print(result.stdout)

    def test_content_finder_metadata_does_not_block_startup(self):
        """Finder may create/change/remove metadata after content activation."""
        from zipfile import ZipFile
        from lifecycle import world_artifacts
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            engine = root/'Engine'; engine.mkdir()
            for name in ('craftu_construct.py', 'java_server.py'):
                (engine/name).write_text('engine fixture', encoding='utf-8')
            source = root/'Source'; data = source/'data'
            for pack in m.PROJECT_PACKS:
                (data/pack).mkdir(parents=True)
            for pack in ('java_object_datapack', 'java_object_resources'):
                (data/pack/'pack.mcmeta').write_text('{}', encoding='utf-8')
            atlas = data/'bedrock_craftu_resources/textures/item_texture.json'
            atlas.parent.mkdir(); atlas.write_text('{"texture_data":{}}', encoding='utf-8')
            (data/'craftu/item-artwork.json').write_text('{}', encoding='utf-8')
            functions = data/'java_object_datapack/data/cinter/function'
            functions.mkdir(parents=True)
            for name in ('help', 'give', 'construct_craftu', 'construct_testgrounds', 'cancel'):
                (functions/(name+'.mcfunction')).write_text('say fixture', encoding='utf-8')
            payload = m.content_members(data)
            manifest = {'schema':m.CONTENT_SCHEMA,
                        'engine':{name:m.digest(engine/name) for name in ('craftu_construct.py', 'java_server.py')},
                        'files':{name:m.digest(path) for name,path in payload.items()}}
            m.json_write(source/'Content.json', manifest)
            archive = root/'Content.zip'
            with ZipFile(archive, 'w') as package:
                for name,path in payload.items():
                    package.write(path, name)
                package.write(source/'Content.json', 'Content.json')
                package.writestr('__MACOSX/._Content.json', b'archive metadata')
                package.writestr('data/.DS_Store', b'archive metadata')
            builds = root/'Builds'
            revision = m.digest(archive)
            # Only the unrelated schematic closure is mocked; installation,
            # archive verification, activation and content-pack validation are real.
            with patch.object(m, 'verify_craftu_deployment_sources', return_value={}):
                active = m.install_content(builds, engine, archive, revision, lambda _:None)
                self.assertFalse((active/'.DS_Store').exists())
                self.assertFalse((active.parent/'__MACOSX').exists())
                metadata = (active.parent/'.DS_Store', active/'.DS_Store',
                            active/'java_object_resources/.DS_Store',
                            active/'java_object_resources/._pack.mcmeta',
                            active/'java_object_resources/__MACOSX/other')
                for path in metadata:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'Finder metadata')
                self.assertEqual(m.active_content(builds, engine), active)
                self.assertFalse(any(world_artifacts.is_filesystem_metadata(name)
                                     for name in m.content_members(active)))
                # Older manifests might have captured metadata: ignore its
                # presence, absence, or changed bytes, not real payload changes.
                manifest['files']['data/.DS_Store'] = '0'*64
                m.json_write(active.parent/'Content.json', manifest)
                for path in metadata:
                    path.write_bytes(b'changed metadata')
                self.assertEqual(m.active_content(builds, engine), active)
                for path in metadata:
                    path.unlink()
                self.assertEqual(m.active_content(builds, engine), active)
                # An application update or hand-edited payload must never
                # turn runtime selection into an integrity gate.
                (engine/'java_server.py').write_text('new engine version')
                self.assertEqual(m.active_content(builds, engine), active)
                m.verify_content(active.parent, engine)
                extra = active/'unexpected.json'; extra.write_text('{}')
                self.assertEqual(m.active_content(builds, engine), active)
                with self.assertRaisesRegex(RuntimeError, r'extra=\[.*unexpected.json'):
                    m.verify_content(active.parent, engine)
                extra.unlink()
                real = active/'java_object_resources/pack.mcmeta'
                real.write_text('changed payload')
                self.assertEqual(m.active_content(builds, engine), active)
                with self.assertRaisesRegex(RuntimeError, r'modified=\[.*pack.mcmeta'):
                    m.verify_content(active.parent, engine)
                real.unlink()
                self.assertEqual(m.active_content(builds, engine), active)
                with self.assertRaisesRegex(RuntimeError, r'missing=\[.*pack.mcmeta'):
                    m.verify_content(active.parent, engine)
                real.write_text('{}')
                (active/'.DS_Store').symlink_to(real)
                self.assertEqual(m.active_content(builds, engine), active)
                m.verify_content(active.parent, engine)
                (active.parent/'Content.json').unlink()
                self.assertEqual(m.active_content(builds, engine), active)

    def test_public_project_tree_roundtrip(self):
        from lifecycle import r2_transport as r2, world_artifacts as a
        from urllib.parse import unquote, urlsplit
        import hashlib
        with tempfile.TemporaryDirectory() as temp:
            scratch = Path(temp)
            builds = scratch/'Builds'
            projects = builds/'Projects'
            page = projects/'STORY-CraftMaster-University/Data/craftu/index.html'
            page.parent.mkdir(parents=True)
            page.write_text('<html>Campus</html>')
            (page.parent/'models.html').write_text('<html>Models</html>')
            (page.parent/'.DS_Store').write_bytes(b'Finder')
            (page.parent/'._models.html').write_bytes(b'AppleDouble')
            (projects/'__MACOSX').mkdir()
            (projects/'__MACOSX/file').write_bytes(b'Finder archive')
            second = projects/'STORY-Other/Source/My Story.ni'
            second.parent.mkdir(parents=True)
            second.write_text('Another story')
            scratch_names = (
                'STORY-CraftMaster-University/Source/Intermediates/SiteBuild/Site-build-retained/previous-Site/item.png',
                'STORY-Other/Intermediates/SiteBuild/Site-build-active/previous-Site/item.png',
            )
            for name in scratch_names:
                path = projects / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if hasattr(os, 'mkfifo'):
                    os.mkfifo(path)
                else:
                    path.write_bytes(b'scratch')
            compiled = projects / 'STORY-Other/Intermediates/reference.ulx'
            compiled.parent.mkdir(parents=True, exist_ok=True)
            compiled.write_bytes(b'compiled story')
            # Finder custom folder icons have a carriage return in the name.
            # Reproduce the actual Dracula publication failure on POSIX.
            icon_name = 'STORY-Dracula/Source/dracula.materials/Icon\r'
            self.assertTrue(a.is_filesystem_metadata(icon_name))
            self.assertFalse(a.is_filesystem_metadata('STORY-Dracula/Source/Icon.png'))
            if os.name != 'nt':
                icon = projects / icon_name
                icon.parent.mkdir(parents=True)
                icon.write_bytes(b'Finder custom folder icon')
                unsafe = icon.parent / 'ordinary\rfile.txt'
                unsafe.write_text('not Finder metadata')
                with self.assertRaisesRegex(ValueError, 'Unsafe package path'):
                    m.project_files(projects)
                unsafe.unlink()
            remote = {}
            uploaded = []
            def put(cfg, key, path):
                remote[key] = path.read_bytes()
                uploaded.append(key)
            def listing(cfg, prefix):
                return {key[len(prefix)+1:]: {'size': len(value),
                        'etag': hashlib.md5(value).hexdigest()}
                        for key,value in remote.items() if key.startswith(prefix+'/')}
            def open_url(request, **kwargs):
                url = request if isinstance(request,str) else request.full_url
                return io.BytesIO(remote[unquote(urlsplit(url).path.lstrip('/'))])
            with patch.dict(os.environ, {'CINTERFORGE_PROJECTS_ROOT': str(projects)}), patch.object(driver, 'BUILDS', builds), patch.object(r2,'_put_file',side_effect=put), \
                    patch.object(r2,'_list_remote',side_effect=listing), patch.object(r2,'purge_bucket_cache'), \
                    patch.object(m.urllib.request,'urlopen',side_effect=open_url):
                driver.publish_projects('beta', {}, scratch)
                prefix = 'InteractiveFiction/beta/'
                self.assertEqual(set(remote), {prefix+'Projects.json', *(
                    prefix+'Projects/'+name for name in m.project_files(projects))})
                self.assertIn(prefix+'Projects/STORY-CraftMaster-University/Data/craftu/index.html',remote)
                self.assertFalse(any(a.is_filesystem_metadata(key) for key in remote))
                self.assertNotIn(prefix+'Projects/'+icon_name, remote)
                # Metadata appearing in an old manifest must not be restored.
                old_manifest = json.loads(remote[prefix+'Projects.json'])
                old_manifest['files'][icon_name] = {'sha256': '0'*64, 'bytes': 0}
                self.assertNotIn(icon_name, m.validate_project_manifest(old_manifest))
                for name in scratch_names:
                    self.assertNotIn(prefix+'Projects/'+name, remote)
                    old_manifest['files'][name] = {'sha256': '0'*64, 'bytes': 0}
                self.assertTrue(all(name not in m.validate_project_manifest(old_manifest) for name in scratch_names))
                self.assertIn(prefix+'Projects/'+compiled.relative_to(projects).as_posix(), remote)
                remote[prefix+'Projects.json'] = json.dumps(old_manifest).encode()
                uploaded.clear()
                driver.publish_projects('beta', {}, scratch)
                self.assertEqual(uploaded,[prefix+'Projects.json'])
                driver.publish_projects('release', {}, scratch)
                self.assertIn('InteractiveFiction/Projects/STORY-CraftMaster-University/Data/craftu/index.html',remote)
                restored = scratch/'Restored'
                local = restored/'Projects/LOCAL/notes.txt'
                os.environ['CINTERFORGE_PROJECTS_ROOT'] = str(restored/'Projects')
                local.parent.mkdir(parents=True); local.write_text('keep')
                restored_root = m.restore_projects(restored,'beta',open_url,a.PUBLIC_WORLD_ORIGIN,lambda _:None)
                self.assertEqual((restored_root/page.relative_to(projects)).read_bytes(),page.read_bytes())
                self.assertEqual((restored_root/second.relative_to(projects)).read_bytes(),second.read_bytes())
                self.assertEqual(local.read_text(),'keep')
                self.assertTrue(all(not (restored_root/name).exists() for name in scratch_names))
                self.assertEqual((restored_root/compiled.relative_to(projects)).read_bytes(), compiled.read_bytes())
                self.assertFalse((restored_root/page.parent.relative_to(projects)/'.DS_Store').exists())
                # A failed explicit download must preserve the existing file.
                target=restored_root/page.relative_to(projects)
                target.write_text('my local edits')
                remote[prefix+'Projects/'+page.relative_to(projects).as_posix()]=b'bad'
                with self.assertRaisesRegex(RuntimeError, 'Project file checksum mismatch'):
                    m.restore_projects(restored,'beta',open_url,a.PUBLIC_WORLD_ORIGIN,lambda _:None)
                self.assertEqual(target.read_text(),'my local edits')

    def test_project_publication_keeps_exact_uploaded_bytes_when_source_changes(self):
        from lifecycle import r2_transport as r2, world_artifacts as a
        from urllib.parse import unquote, urlsplit
        import hashlib
        with tempfile.TemporaryDirectory() as temp:
            scratch = Path(temp)
            builds = scratch/'Builds'
            root = builds/'Projects'
            page = root/'STORY-Test/index.html'
            page.parent.mkdir(parents=True)
            page.write_bytes(b'original')
            other = page.with_name('second.html')
            other.write_bytes(b'second')
            store = {}
            uploaded = []
            def put(cfg, key, path):
                if key.endswith('/index.html'):
                    # Simulate an editor saving after the upload begins.
                    page.write_bytes(b'edited')
                    page.with_name('.DS_Store').write_bytes(b'Finder')
                store[key] = path.read_bytes()
                uploaded.append(key)
            def listing(cfg, prefix):
                return {key[len(prefix)+1:]: {'size':len(value),
                    'etag':hashlib.md5(value).hexdigest()}
                    for key,value in store.items() if key.startswith(prefix+'/')}
            def open_url(request, **kwargs):
                url = request if isinstance(request,str) else request.full_url
                return io.BytesIO(store[unquote(urlsplit(url).path.lstrip('/'))])
            with patch.dict(os.environ, {'CINTERFORGE_PROJECTS_ROOT': str(root)}), patch.object(driver,'BUILDS',builds), patch.object(r2,'_put_file',side_effect=put), \
                    patch.object(r2,'_list_remote',side_effect=listing), patch.object(r2,'purge_bucket_cache'), \
                    patch.object(m.urllib.request,'urlopen',side_effect=open_url):
                prefix = 'InteractiveFiction/beta/'
                key = prefix+'Projects/STORY-Test/index.html'
                driver.publish_projects('beta', {}, scratch)
                self.assertEqual(store[key], b'original')
                manifest = json.loads(store[prefix+'Projects.json'])
                self.assertEqual(manifest['files']['STORY-Test/index.html']['sha256'],hashlib.sha256(b'original').hexdigest())
                uploaded.clear()
                driver.publish_projects('beta', {}, scratch)
                self.assertEqual(store[key], b'edited')
                self.assertEqual(uploaded, [key, prefix+'Projects.json'])
                uploaded.clear()
                driver.publish_projects('beta', {}, scratch)
                self.assertEqual(uploaded, [prefix+'Projects.json'])

    def test_project_multipart_etag_matches_upload_parts(self):
        from lifecycle import r2_transport as r2
        import hashlib
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp)/'fixture.bin'
            file.write_bytes(b'abcdefghij')
            with patch.object(r2,'_MULTIPART_THRESHOLD_BYTES',6), patch.object(r2,'_MULTIPART_PART_BYTES',4):
                parts = [b'abcd',b'efgh',b'ij']
                expected = hashlib.md5(b''.join(hashlib.md5(part).digest() for part in parts)).hexdigest()+'-3'
                self.assertEqual(r2.upload_etag(file),expected)

    def test_java_pack_bytes_ignore_finder_metadata(self):
        import runpy, sys
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data':m, 'world_artifacts':world_artifacts}):
            addon_archive = runpy.run_path(str(driver.REPO/'data/java_server.py'))['addon_archive']
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp); root = data/'java_object_resources'; assets = root/'assets'
            assets.mkdir(parents=True)
            (root/'pack.mcmeta').write_text('{}')
            (assets/'asset.json').write_text('{}')
            original = addon_archive(data, root.name, 'assets')
            (assets/'.DS_Store').write_bytes(b'Finder')
            (assets/'._asset.json').write_bytes(b'AppleDouble')
            (assets/'__MACOSX').mkdir()
            (assets/'__MACOSX/other').write_bytes(b'archive metadata')
            self.assertEqual(addon_archive(data, root.name, 'assets'), original)
            (assets/'asset.json').write_text('real change')
            self.assertNotEqual(addon_archive(data, root.name, 'assets'), original)

    def test_craftu_content_activation_and_reload(self):
        import runpy, sys
        from unittest.mock import Mock
        from lifecycle import deployment as dep, world_artifacts
        from data import craftu_construct as c
        from zipfile import ZipFile
        authored=driver.REPO/'data'
        if c.craftu_project(driver.REPO,driver.BUILDS) is None or not (driver.BUILDS/'Assets/Mosaicary/Models').is_dir():
            self.skipTest('Optional authored CraftU inputs absent')
        archive=driver.build_content()
        revision=m.digest(archive)
        test_root=driver.BUILDS/'Applications/CinterForgeCraftMaster/Tests'; test_root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            root=Path(temp); builds=root/'Builds'; builds.mkdir()
            world=root/'World'; world.mkdir(); hosting=root/'Hosting'; hosting.mkdir()
            self.assertEqual(m.active_content(builds,authored),authored)
            dep.activate_content(builds,authored,archive,revision)
            data=m.active_content(builds,authored)
            self.assertEqual(data.parent.name,revision)
            self.assertFalse((world/'datapacks').exists())
            pointer=m.content_root(builds)/'Active.json'; before=pointer.read_bytes()
            bad=root/'Bad.zip'
            with ZipFile(archive) as src, ZipFile(bad,'w') as dst:
                for member in src.namelist():
                    dst.writestr(member, b'{}' if member.endswith('layout.json') else src.read(member))
            with self.assertRaisesRegex(RuntimeError,'checksum mismatch'):
                dep.activate_content(builds,authored,bad,m.digest(bad))
            self.assertEqual(pointer.read_bytes(),before)
            with self.assertRaisesRegex(RuntimeError,'checksum mismatch'):
                dep.activate_content(builds,authored,archive,'0'*64)
            self.assertEqual(pointer.read_bytes(),before)
            # Install the exact published package from local distribution with
            # only the runtime scripts and receipt, not the authoring checkout.
            import shutil, subprocess, io
            engine=root/'Installed/data'; engine.mkdir(parents=True)
            files={}
            for name, source in (('minecraft_data.py',driver.REPO/'lifecycle/minecraft_data.py'),
                                 ('world_artifacts.py',driver.REPO/'lifecycle/world_artifacts.py'),
                                 ('craftu_construct.py',authored/'craftu_construct.py'),
                                 ('java_server.py',authored/'java_server.py')):
                shutil.copyfile(source,engine/name); files['data/'+name]=m.digest(engine/name)
            m.json_write(engine.parent/'manifest.json',{'schema':'cinterforge.craftmaster.stage.v1','files':files})
            state=root/'CinterForge'; state.mkdir()
            env=dict(os.environ,PYTHONPATH='',CINTER_BUILDS_ROOT='',CINTER_CRAFTU_PROJECT='',CINTER_CRAFTU_MODELS='')
            result=subprocess.run([sys.executable,'-I','-B','-c',
                'import sys,runpy; sys.path.insert(0,sys.argv[1]); sys.argv=sys.argv[2:]; runpy.run_path(sys.argv[0],run_name="__main__")',
                str(engine),str(engine/'minecraft_data.py'),'setup-content',str(state),'local',str(archive.parent),''],
                cwd=state,env=env,capture_output=True,text=True,timeout=90)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(m.json_read(m.content_root(state)/'Active.json'),{'sha256':revision})
            self.assertFalse((state/'Assets').exists())
            catalog=m.content_receipt(archive); payload=archive.read_bytes(); requests=[]
            def open_url(request,timeout):
                requests.append(request.full_url)
                return io.BytesIO(json.dumps(catalog).encode() if request.full_url.endswith('/catalog.json') else payload)
            for channel in ('beta','release'):
                with patch.object(m.urllib.request,'urlopen',side_effect=open_url):
                    m.setup_content(builds,authored,channel,report=lambda _:None)
                self.assertEqual(requests[-2:], [world_artifacts.PUBLIC_WORLD_ORIGIN+m.content_prefix(channel)+'/catalog.json',world_artifacts.PUBLIC_WORLD_ORIGIN+m.content_prefix(channel)+'/'+revision+'.zip'])
            payload=b'corrupt'
            with patch.object(m.urllib.request,'urlopen',side_effect=open_url):
                with self.assertRaisesRegex(RuntimeError,'checksum mismatch'):
                    m.setup_content(builds,authored,'beta',report=lambda _:None)
            self.assertEqual(pointer.read_bytes(),before)
            with patch.dict(sys.modules,{'minecraft_data':m,'world_artifacts':world_artifacts}):
                j=runpy.run_path(str(authored/'java_server.py'))
            with patch.dict(os.environ,{'CINTER_TERMINAL_RUNTIME_MODE':'installed','CINTER_TERMINAL_WRITABLE_ROOT':str(state),'CINTER_BUILDS_ROOT':str(builds)}):
                self.assertEqual(j['selected_content'](hosting,engine),m.content_root(state)/revision/'data')
            j['install_addon_data'](world,self.project_data)
            j['install_mosaicary_pack'](world,hosting,data)
            original=(world/'datapacks'/j['PACK_NAME']).read_bytes()
            server=Mock()
            reload=j['reload_content']
            with patch.dict(reload.__globals__,{'craftu_batch':Mock(return_value=['Failed to load function cinter:give'])}):
                with self.assertRaisesRegex(RuntimeError,'invalid published function'):
                    reload(server,hosting,world,data,self.project_data)
            self.assertEqual((world/'datapacks'/j['PACK_NAME']).read_bytes(),original)
            batch=Mock(side_effect=[['Storage cinterforge:craftu has the following contents: "'+revision+'"'],
                ['file/'+j['PACK_NAME']+' file/'+j['MOSAICARY_PACK']]])
            with patch.dict(reload.__globals__,{'craftu_batch':batch}):
                reload(server,hosting,world,data,self.project_data)
            with ZipFile(world/'datapacks'/j['PACK_NAME']) as installed:
                self.assertIn(revision,installed.read('data/cinterforge/function/content_revision.mcfunction').decode())
            self.assertTrue(any(call.args==('reload',) for call in server.send.call_args_list))
            self.assertEqual(pointer.read_bytes(),before)

    def test_mosaicary_structure_setup_cache(self):
        from data import craftu_construct as c
        import gzip
        import struct
        from zipfile import ZipFile
        test_root=driver.BUILDS/'Applications/CinterForgeCraftMaster'/'Tests'
        test_root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            root=Path(temp); builds=root/'Builds'; models=builds/'Assets'/'Mosaicary'; folder=models/'Models'/'Example'
            pack_meta=self.project_data/'java_object_datapack/pack.mcmeta'
            folder.mkdir(parents=True); source=folder/'Asset.schem'
            (folder/'Metadata.json').write_text(json.dumps({'id':'example'}))
            def write_source(solid):
                palette=c.compound(c.named(3,'minecraft:air',c.integer(0)),
                                   c.named(3,solid,c.integer(1)),
                                   c.named(3,'minecraft:water[level=0]',c.integer(2)),
                                   c.named(3,'minecraft:oak_slab[type=bottom,waterlogged=true]',c.integer(3)))
                blocks=c.compound(c.named(10,'Palette',palette),c.named(7,'Data',c.integer(4)+bytes([1,2,3,0])),
                                  c.named(9,'BlockEntities',c.nlist(10,[])))
                payload=c.compound(c.named(3,'Version',c.integer(3)),c.named(3,'DataVersion',c.integer(3955)),
                                   *(c.named(2,name,struct.pack('>h',2 if name=='Width' else 1 if name=='Length' else 2)) for name in ('Width','Height','Length')),
                                   c.named(11,'Offset',c.integer(3)+c.integer(0)*3),c.named(10,'Blocks',blocks))
                source.write_bytes(gzip.compress(c.named(10,'',c.compound(c.named(10,'Schematic',payload)))))
            write_source('minecraft:stone')
            directory=c.structure_root(models,builds)
            self.assertEqual(directory,models/'Structures')
            self.assertEqual(c.structure_root(models),directory)
            with patch.object(driver,'BUILDS',builds), patch.dict(os.environ,{'CINTER_WORLD_PROJECT':'','CINTER_CRAFTU_PROJECT':''},clear=False):
                first=driver.setup_mosaicary_structures()
            from lifecycle import world_artifacts
            import sys, runpy
            with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
                cache=runpy.run_path(str(driver.REPO/'data/java_server.py'))['mosaicary_cache']
            with patch.dict(os.environ,{'CINTER_BUILDS_ROOT':str(builds)}):
                self.assertEqual(cache(builds/'Applications/CinterForgeCraftMaster'/'Run')[0],models/'MosaicaryStructures.zip')
                story=root/'Story'; (story/'Data').mkdir(parents=True); (story/'Data'/'layout.json').write_text('{}')
                with patch.dict(os.environ,{'CINTER_WORLD_PROJECT':'','CINTER_CRAFTU_PROJECT':str(story)}):
                    self.assertEqual(c.inputs(root),(story,models))
            self.assertEqual(first['converted'],1)
            index=c.load_structure_index(directory); entry=index['variants']['Example/Asset.schem@1x1x1']
            self.assertEqual([s['pass'] for s in entry['sections']],['solid','liquid','solid','liquid'])
            self.assertTrue(all(s['size'][1]==1 for s in entry['sections']))
            first_bytes=(directory/entry['sections'][0]['file']).read_bytes()
            with ZipFile(directory.parent/'MosaicaryStructures.zip') as z:
                self.assertIsNone(z.testzip())
                self.assertIn('data/mosaicary/function/example/1x1x1.mcfunction',z.namelist())
            again=c.prepare_structures(models,None,builds,lambda _:None,pack_meta=pack_meta)
            self.assertEqual((again['converted'],again['reused']),(0,1))
            self.assertEqual(again['pack_sha256'],first['pack_sha256'])
            write_source('minecraft:bricks')
            changed=c.prepare_structures(models,None,builds,lambda _:None,pack_meta=pack_meta)
            self.assertEqual(changed['converted'],1)
            self.assertNotEqual(first_bytes,(directory/entry['sections'][0]['file']).read_bytes())
            # No sibling project is required: Setup and a staged Java host use
            # the same Server-owned Builds project and its requested scale.
            canonical=builds/'Projects/STORY-CraftMaster-University'
            (canonical/'Data/java_object_datapack').mkdir(parents=True)
            (canonical/'Data/java_object_datapack/pack.mcmeta').write_bytes(pack_meta.read_bytes())
            (canonical/'Data/layout.json').write_text(json.dumps({'placements':[
                {'id':'example','path':'Assets/Mosaicary/Models/Example/Asset.schem','anchor':[0,0,0],'scale_xyz':[2,1,2],'source_grade_y':0}]}))
            with patch.object(driver,'BUILDS',builds), patch.dict(os.environ,{'CINTER_BUILDS_ROOT':str(builds),'CINTER_WORLD_PROJECT':'','CINTER_CRAFTU_PROJECT':'','CINTER_CRAFTU_MODELS':''}):
                scaled=driver.setup_mosaicary_structures()
                self.assertEqual((scaled['variants'],scaled['converted']),(2,1))
                self.assertEqual(c.inputs(builds/'Applications/CinterForgeCraftMaster/Run'),(canonical,models))
                self.assertIn('Example/Asset.schem@2x1x2',c.load_structure_index(directory)['variants'])
                with patch.dict(os.environ,{'CINTER_WORLD_PROJECT':'','CINTER_CRAFTU_PROJECT':str(root/'NoStory')}):
                    with self.assertRaisesRegex(ValueError,'Configured CraftU project missing'):
                        driver.setup_mosaicary_structures()
            plan=c.Plan(); plan.command(6,0,127,127,'place template mosaicary:example/1x1x1/0000 127 64 127')
            path=root/'plan.mcfunction'; plan.write(path)
            self.assertIn('# window 6 0 0 0 175 175',path.read_text())
            self.assertEqual(len(index['utilities']),5)
            utility=index['utilities']['path_5']
            nbt=c.NBT(directory/utility['file']).root()
            self.assertEqual(len(nbt['blocks']),25)
            lantern={'Name':'minecraft:lantern','Properties':{'hanging':'true','waterlogged':'false'}}
            self.assertIn(lantern,nbt['palette'])
            lantern_id=nbt['palette'].index(lantern)
            self.assertEqual({tuple(b['pos']) for b in nbt['blocks'] if b['state']==lantern_id},{(1,1,z) for z in range(0,41,10)})
            with ZipFile(directory.parent/'MosaicaryStructures.zip') as z:
                self.assertIn('data/mosaicary/structure/_craftu/path_5.nbt',z.namelist())
                self.assertFalse(any('/ceiling_' in name for name in z.namelist()))
            plan=c.Plan([1]); plan.fill(1,0,0,-64,0,127,63,127,'minecraft:air')
            self.assertEqual(len(plan.groups[1,0,(0,0)]),2)
            for cmd in plan.groups[1,0,(0,0)]:
                x,y,z,x1,y1,z1=map(int,cmd.split()[1:7])
                self.assertLessEqual((x1-x+1)*(y1-y+1)*(z1-z+1),c.LIMIT)

    def test_external_schematic_authoring_and_cache(self):
        from data import craftu_construct as c
        import gzip, struct, shutil
        from zipfile import ZipFile
        from lifecycle import world_artifacts
        import runpy, sys
        test_root=driver.BUILDS/'Applications/CinterForgeCraftMaster/Tests'; test_root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            builds=Path(temp); assets=builds/'Assets'; models=assets/'Mosaicary'
            base=models/'Models/Existing/Asset.schem'; base.parent.mkdir(parents=True)
            outside=assets/'Schematics/Outside Building.schem'; outside.parent.mkdir()
            project=builds/'Project'; (project/'Data').mkdir(parents=True)
            path=project/'Data/layout.json'
            def v2_schematic(block):
                palette=c.compound(c.named(3,'minecraft:air',c.integer(0)),c.named(3,block,c.integer(1)))
                entity=c.compound(c.named(8,'Id',c.nstr('minecraft:chest')),
                                  c.named(11,'Pos',c.integer(3)+c.integer(0)*3),
                                  c.named(8,'CustomName',c.nstr('Outside')))
                return gzip.compress(c.named(10,'Schematic',c.compound(
                    c.named(3,'Version',c.integer(2)),c.named(3,'DataVersion',c.integer(3955)),
                    *(c.named(2,k,struct.pack('>h',1)) for k in ('Width','Height','Length')),
                    c.named(11,'Offset',c.integer(3)+c.integer(4)+c.integer(0)*2),
                    c.named(10,'Palette',palette),c.named(7,'BlockData',c.integer(1)+bytes([1])),
                    c.named(9,'BlockEntities',c.nlist(10,[entity])))),mtime=0)
            # Self-contained v3 base model plus v2 loose model; no optional library.
            blocks=c.compound(c.named(10,'Palette',c.compound(c.named(3,'minecraft:stone',c.integer(0)))),
                c.named(7,'Data',c.integer(1)+bytes([0])),c.named(9,'BlockEntities',c.nlist(10,[])))
            base.write_bytes(gzip.compress(c.named(10,'Schematic',c.compound(
                c.named(3,'Version',c.integer(3)),c.named(3,'DataVersion',c.integer(3955)),
                *(c.named(2,k,struct.pack('>h',1)) for k in ('Width','Height','Length')),
                c.named(11,'Offset',c.integer(3)+c.integer(0)*3),c.named(10,'Blocks',blocks))),mtime=0))
            (base.parent/'Metadata.json').write_text(json.dumps({'id':'existing'}))
            (base.parent/'._Asset.schem').write_text('AppleDouble debris')
            noise=models/'Models/__MACOSX/Noise.schem'; noise.parent.mkdir(); noise.write_text('metadata')
            outside.write_bytes(v2_schematic('minecraft:chest'))
            (project/'Source').mkdir(); (project/'Source/story.ni').write_text('Fixture')
            for file,value in {'world':{'source':'Source/story.ni','start_location_id':'start'},
                               'people':[],'places':[{'id':'start'}],'things':[],
                               'walkthrough':[],'map':{}}.items():
                (project/'Data'/(file+'.json')).write_text(json.dumps(value))
            authored={'placements':[{'id':'outside','path':'Assets/Schematics/Outside Building.schem','anchor':[10,0,20]}]}
            path.write_text(json.dumps(authored)); original=path.read_bytes()
            campus,paths,meta=c.resolve_campus(project,models,assets)
            p=campus['placements'][0]; name=p['source_name']; key=c.variant_key(name+'/Asset.schem',[1,1,1])
            self.assertEqual(p['bounds_xz'],[10,20,10,20]); self.assertEqual(p['source_grade_y'],0)
            self.assertEqual(p['source_sha256'],c.sha(outside)); self.assertEqual(meta[name]['id'],name)
            self.assertEqual(paths[name],outside); self.assertFalse((outside.parent/'Metadata.json').exists())
            root,dimensions,values=c.schematic(outside)
            self.assertEqual((dimensions,values),((1,1,1),['minecraft:chest']))
            self.assertIn(b'Outside',c.typed_payload(root,root['Blocks']['BlockEntities'][0]))
            pack_meta=project/'Data/java_object_datapack/pack.mcmeta'; pack_meta.parent.mkdir()
            pack_meta.write_text(json.dumps({'pack':{'pack_format':48,'description':'Fixture'}}))
            first=c.prepare_structures(models,project,builds,lambda _:None,pack_meta=pack_meta)
            self.assertEqual((first['converted'],first['reused']),(2,0))
            index=c.load_structure_index(c.structure_root(models,builds)); self.assertIn(key,index['variants'])
            entry=index['variants'][key]; section=entry['sections'][0]
            nbt=c.NBT(c.structure_root(models,builds)/section['file']).root()
            self.assertEqual(nbt['blocks'][0]['nbt']['CustomName'],'Outside')
            directory=c.structure_root(models,builds); pack=directory.parent/'MosaicaryStructures.zip'
            member='data/mosaicary/structure/'+section['id'].split(':')[1]+'.nbt'
            self.assertIn('/rev_'+entry['files'][section['file']]+'/',section['id'])
            with ZipFile(pack) as archive:
                self.assertEqual(archive.read(member),(directory/section['file']).read_bytes())
            # Verify the deployed closure and install the actual native pack as the Java controller does.
            closure=m._craftu_construction_sources(project,models,directory,resolved=(campus,paths,meta),
                    generated=builds/'Resolved',assets=assets)
            installed=builds/'Installed'; records={}
            for filename,source in closure.items():
                dest=installed/filename; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(source,dest)
                records['data/'+filename]=m.digest(source)
            self.assertEqual(m.verify_craftu_deployment_sources(installed,records),records)
            world=builds/'World'; world.mkdir()
            with patch.dict(sys.modules,{'minecraft_data':m,'world_artifacts':world_artifacts}):
                j=runpy.run_path(str(driver.REPO/'data/java_server.py'))
            # Deployed content may have been built by a different compatible
            # construction script. Test both legacy and versioned receipts.
            runtime_index=installed/'craftu_construction/Mosaicary/Structures/Index.json'
            receipt=json.loads(runtime_index.read_text())
            self.assertEqual(receipt['structure_format'],c.STRUCTURE_FORMAT_VERSION)
            self.assertEqual(receipt['converter_sha256'],c.sha(Path(c.__file__)))
            legacy={k:v for k,v in receipt.items() if k!='structure_format'}
            legacy['converter_sha256']='a'*64
            for compatible in (legacy,{**receipt,'converter_sha256':'b'*64}):
                runtime_index.write_text(json.dumps(compatible))
                _,checked=j['mosaicary_cache'](builds,installed)
                self.assertEqual(checked,compatible)
                j['install_mosaicary_pack'](world,builds,installed)
            runtime_index.write_text(json.dumps({**receipt,'structure_format':c.STRUCTURE_FORMAT_VERSION+1}))
            with self.assertRaisesRegex(ValueError,'Unsupported native structure format'):
                j['mosaicary_cache'](builds,installed)
            runtime_index.write_text(json.dumps(receipt))
            # Exercise the exact hot-reload entry point with a different
            # producer hash and actual installed structure bytes. Only the
            # Minecraft console and unrelated Essentials pack are mocked.
            from unittest.mock import Mock
            revision='d'*64
            live_data=builds/revision/'data'
            shutil.copytree(installed,live_data)
            live_index=live_data/'craftu_construction/Mosaicary/Structures/Index.json'
            live_index.write_text(json.dumps(legacy))
            essentials=world/'datapacks'/j['PACK_NAME']
            server=Mock()
            def install_essentials(*args,**kwargs): essentials.write_bytes(b'Essentials fixture')
            console=Mock(side_effect=[['Storage cinterforge:craftu has the following contents: "'+revision+'"'],
                                     ['file/'+j['PACK_NAME']+' file/'+j['MOSAICARY_PACK']]])
            with patch.dict(j['reload_content'].__globals__,{'addon_archive':Mock(return_value=b'same resource pack'),
                         'install_addon_data':install_essentials,'craftu_batch':console}):
                j['reload_content'](server,builds,world,live_data,installed)
            server.send.assert_called_once_with('reload')
            self.assertEqual(console.call_count,2)
            with ZipFile(world/'datapacks/MosaicaryStructures.zip') as archive:
                self.assertEqual(archive.read(member),(directory/section['file']).read_bytes())
            # A pack can have a valid outer checksum and still omit a resource.
            broken=builds/'Broken.zip'
            with ZipFile(pack) as archive, ZipFile(broken,'w') as output:
                for filename in archive.namelist():
                    if filename!=member: output.writestr(filename,archive.read(filename))
            with self.assertRaisesRegex(ValueError,'Native structure pack inventory mismatch'):
                c.verify_structure_pack(broken,index)
            # Recompute the outer ZIP digest, simulating a bad but internally
            # consistent receipt: missing native resources must still fail.
            runtime_pack=runtime_index.parent.parent/'MosaicaryStructures.zip'
            original_pack=runtime_pack.read_bytes()
            runtime_pack.write_bytes(broken.read_bytes())
            runtime_index.write_text(json.dumps({**receipt,'pack_sha256':c.sha(runtime_pack)}))
            with self.assertRaisesRegex(ValueError,'Native structure pack inventory mismatch'):
                j['mosaicary_cache'](builds,installed)
            runtime_pack.write_bytes(original_pack)
            runtime_index.write_text(json.dumps(receipt))
            # Unrelated converter source edits must not regenerate valid NBT.
            (directory/'Index.json').write_text(json.dumps({**index,'converter_sha256':'c'*64}))
            again=c.prepare_structures(models,project,builds,lambda _:None,pack_meta=pack_meta)
            self.assertEqual((again['converted'],again['reused']),(0,2))
            legacy_cache={k:v for k,v in index.items() if k!='structure_format'}
            legacy_cache['converter_sha256']='06e9e0de711e43168226fc450eb6828944cb8ca7033830004f00dab8aec7d243'
            (directory/'Index.json').write_text(json.dumps(legacy_cache))
            migrated=c.prepare_structures(models,project,builds,lambda _:None,pack_meta=pack_meta)
            self.assertEqual((migrated['converted'],migrated['reused']),(0,2))
            self.assertEqual(c.load_structure_index(directory)['structure_format'],c.STRUCTURE_FORMAT_VERSION)
            outside.write_bytes(v2_schematic('minecraft:trapped_chest'))
            changed=c.prepare_structures(models,project,builds,lambda _:None,pack_meta=pack_meta)
            self.assertEqual((changed['converted'],changed['reused']),(1,1))
            resolved,_,_=c.resolve_campus(project,models,assets)
            self.assertNotEqual(resolved['placements'][0]['source_sha256'],p['source_sha256'])
            self.assertEqual(resolved['placements'][0]['source_name'],name)
            changed_index=c.load_structure_index(directory)
            changed_section=changed_index['variants'][key]['sections'][0]
            self.assertNotEqual(changed_section['id'],section['id'])
            self.assertEqual(changed_index['variants']['Existing/Asset.schem@1x1x1'],index['variants']['Existing/Asset.schem@1x1x1'])
            with ZipFile(pack) as archive:
                self.assertNotIn(member,archive.namelist())
                self.assertIn('data/mosaicary/structure/'+changed_section['id'].split(':')[1]+'.nbt',archive.namelist())
            # No Mosaicary library or sidecar metadata is required for a loose schematic.
            shutil.rmtree(models/'Models')
            only=c.prepare_structures(models,project,builds,lambda _:None,pack_meta=pack_meta)
            self.assertEqual((only['models'],only['variants'],only['reused']),(1,1,1))
            with patch.object(driver,'BUILDS',builds), patch.dict(os.environ,{'CINTER_WORLD_PROJECT':str(project),'CINTER_CRAFTU_MODELS':''}):
                self.assertEqual(driver.setup_mosaicary_structures()['models'],1)
                self.assertTrue(m.craftu_runtime_sources(builds,driver.REPO/'data'))
            self.assertEqual(path.read_bytes(),original)
            for invalid in ('../outside.schem','/outside.schem','Schematics/missing.schem'):
                path.write_text(json.dumps({'placements':[dict(authored['placements'][0],path='Assets/'+invalid)]}))
                with self.assertRaisesRegex(ValueError,'(?i)schematic'):
                    c.resolve_campus(project,models,assets)

    def test_authored_light_post_content_and_placement(self):
        from data import craftu_construct as c
        import gzip, struct, shutil
        from zipfile import ZipFile
        test_root=driver.BUILDS/'Applications/CinterForgeCraftMaster/Tests'; test_root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as temp:
            builds=Path(temp); assets=builds/'Assets'; models=assets/'Mosaicary'
            base=models/'Models/Base/Asset.schem'; base.parent.mkdir(parents=True)
            post=assets/'Schematics/Decorations/LightPost.schem'; post.parent.mkdir(parents=True)
            project=builds/'Project'; data=project/'Data'; data.mkdir(parents=True)
            (project/'Source').mkdir(); (project/'Source/story.ni').write_text('Fixture')
            for name,value in {'world':{'source':'Source/story.ni','start_location_id':'start'},
                               'people':[],'places':[{'id':'start'}],'things':[],
                               'walkthrough':[],'map':{}}.items():
                (data/(name+'.json')).write_text(json.dumps(value))
            pack_meta=data/'java_object_datapack/pack.mcmeta'; pack_meta.parent.mkdir()
            pack_meta.write_text(json.dumps({'pack':{'pack_format':48,'description':'Fixture'}}))
            def write_schematic(path, dimensions, cells):
                w,h,d=dimensions; states=['minecraft:air']+sorted(set(cells.values()))
                values=bytearray(w*h*d)
                for (x,y,z),state in cells.items(): values[(y*d+z)*w+x]=states.index(state)
                palette=c.compound(*(c.named(3,state,c.integer(i)) for i,state in enumerate(states)))
                blocks=c.compound(c.named(10,'Palette',palette),c.named(7,'Data',c.integer(len(values))+values),
                                  c.named(9,'BlockEntities',c.nlist(10,[])))
                payload=c.compound(c.named(3,'Version',c.integer(3)),c.named(3,'DataVersion',c.integer(3955)),
                    *(c.named(2,k,struct.pack('>h',v)) for k,v in zip(('Width','Height','Length'),dimensions)),
                    c.named(11,'Offset',c.integer(3)+c.integer(0)*3),c.named(10,'Blocks',blocks))
                path.write_bytes(gzip.compress(c.named(10,'',c.compound(c.named(10,'Schematic',payload))),mtime=0))
            write_schematic(base,(1,1,1),{(0,0,0):'minecraft:stone'})
            cells={(1,2,1):'minecraft:stone_bricks',(1,3,1):'minecraft:stone_bricks',
                   (3,4,2):'minecraft:sea_lantern'}
            write_schematic(post,(5,6,4),cells)
            layout={'overall_xz':[-60,-60,60,60],'land_xz':[-55,-55,55,55],'placements':[],
                'construction':{'steps':[{'region':'paths'},'furnishings'],'regions':{'paths':[
                    {'from':[-55,0,-3],'to':[55,0,3],'block':'stone_bricks'},
                    {'from':[-3,0,-55],'to':[3,0,55],'block':'stone_bricks'}]},
                    'outdoor_lighting':True,'light_post':{'path':'Assets/Schematics/Decorations/LightPost.schem','spacing':12}}}
            authored=data/'layout.json'; authored.write_text(json.dumps(layout)); original=authored.read_bytes()
            directory=c.structure_root(models,builds)
            first=c.prepare_structures(models,project,builds,lambda _:None)
            index=c.load_structure_index(directory)
            campus,paths,meta=c.resolve_campus(project,models,assets); info=c.resolved_light_post(campus,index)
            self.assertEqual((info['size'],info['spacing'],info['batch_size']),([3,3,2],12,4))
            section=index['utilities']['path_4']; native=c.NBT(directory/section['file']).root()
            self.assertEqual(native['size'],[3,3,38]); self.assertEqual(len(native['blocks']),12)
            self.assertEqual({tuple(b['pos']) for b in native['blocks']},
                             {(x-1,y-2,z-1+i*12) for x,y,z in cells for i in range(4)})
            with ZipFile(directory.parent/'MosaicaryStructures.zip') as archive:
                self.assertEqual(archive.read('data/mosaicary/structure/'+section['id'].split(':')[1]+'.nbt'),
                                 (directory/section['file']).read_bytes())
            plan,config=c.construction_plan(campus,data,(17,64,-29))
            land=layout['land_xz']; reserved=[(27,-19)]; footprint=[(25,-10,40,10)]
            count,batches=c.outdoor_post_plan(plan,campus,index,config,(17,64,-29),footprint,land,reserved)
            self.assertGreater(count,0); self.assertLess(batches,count)
            posts=[]
            for commands in plan.groups.values():
                for command in commands:
                    if not command.startswith('place template '): continue
                    _,_,identifier,x,y,z,*_=command.split(); x,y,z=map(int,(x,y,z))
                    key=next(k for k,v in index['utilities'].items() if v['id']==identifier)
                    self.assertEqual(y,65)
                    posts.extend((x,z+i*12) for i in range(int(key.split('_')[1])))
            self.assertEqual(len(posts),count)
            used=set()
            for x,z in posts:
                for xx in range(x,x+3):
                    for zz in range(z,z+2):
                        self.assertNotIn((xx,zz),used); used.add((xx,zz))
                        self.assertTrue(abs(xx-17)>4 and abs(zz+29)>4)
                        self.assertFalse(23<=xx<=42 and -12<=zz<=12)
                        self.assertNotIn((xx,zz),reserved)
            # Exact standalone content closure, including the original authored asset.
            closure=m._craftu_construction_sources(project,models,directory,resolved=(campus,paths,meta),
                    generated=builds/'Resolved',assets=assets)
            self.assertEqual(closure['craftu_construction/Mosaicary/LightPost.schem'],post)
            installed=builds/'Installed'; records={}
            for name,source in closure.items():
                dest=installed/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(source,dest)
                records['data/'+name]=m.digest(source)
            self.assertEqual(m.verify_craftu_deployment_sources(installed,records),records)
            runtime_project=installed/'craftu_construction/Project'
            runtime_models=installed/'craftu_construction/Mosaicary'
            runtime_campus=c.read_layout(runtime_project)
            runtime_index=c.load_structure_index(runtime_models/'Structures')
            self.assertEqual(c.resolved_light_post(runtime_campus,runtime_index),info)
            again=c.prepare_structures(models,project,builds,lambda _:None)
            self.assertEqual(again['pack_sha256'],first['pack_sha256']); self.assertEqual(again['reused'],1)
            write_schematic(post,(5,6,4),{**cells,(3,4,2):'minecraft:glowstone'})
            updated,_,_=c.resolve_campus(project,models,assets)
            with self.assertRaisesRegex(ValueError,'Stale light post'): c.resolved_light_post(updated,index)
            changed=c.prepare_structures(models,project,builds,lambda _:None)
            changed_index=c.load_structure_index(directory)
            self.assertNotEqual(changed['pack_sha256'],first['pack_sha256'])
            self.assertNotEqual(changed_index['utilities']['path_4']['id'],section['id'])
            self.assertEqual(changed['reused'],1); self.assertEqual(authored.read_bytes(),original)
            config=updated['construction']; config['outdoor_lighting']=False
            self.assertEqual(c.outdoor_post_plan(c.Plan(),updated,changed_index,config,(0,64,0),[],land,[]),(0,0))
            alternate=post.with_name('Alternate.schem'); shutil.copyfile(post,alternate)
            layout['construction']['light_post']={'path':'Assets/Schematics/Decorations/Alternate.schem','spacing':24}
            authored.write_text(json.dumps(layout))
            c.prepare_structures(models,project,builds,lambda _:None)
            alternate_index=c.load_structure_index(directory)
            alternate_campus,_,_=c.resolve_campus(project,models,assets)
            alternate_info=c.resolved_light_post(alternate_campus,alternate_index)
            self.assertEqual((alternate_info['path'],alternate_info['spacing'],alternate_info['batch_size']),
                             ('Schematics/Decorations/Alternate.schem',24,2))
            self.assertEqual(set(alternate_index['utilities']),{'path_1','path_2'})
            self.assertFalse((directory/'_craftu/path_4.nbt').exists())
            alternate.unlink()
            with self.assertRaisesRegex(ValueError,'Missing or unsafe light_post'): c.resolve_campus(project,models,assets)
            layout['construction']['light_post']['path']='Assets/Schematics/Decorations/LightPost.schem'
            layout['construction']['light_post']['spacing']=2; authored.write_text(json.dumps(layout))
            with self.assertRaisesRegex(ValueError,'spacing must be at least'): c.resolve_campus(project,models,assets)
            layout['construction']['light_post']['path']='Assets/../outside.schem'; authored.write_text(json.dumps(layout))
            with self.assertRaisesRegex(ValueError,'relative to Builds/Assets'): c.resolve_campus(project,models,assets)
            layout['construction'].pop('light_post'); authored.write_text(json.dumps(layout))
            c.prepare_structures(models,project,builds,lambda _:None)
            default_index=c.load_structure_index(directory)
            self.assertEqual(default_index['utilities']['path_5']['id'],'mosaicary:_craftu/path_5')
            self.assertEqual(len(c.NBT(directory/default_index['utilities']['path_5']['file']).root()['blocks']),25)

    def test_bound_story_lobby_construction_and_attachment(self):
        from data import craftu_construct as c, world_authoring as design
        from data.CinterForgeBedrockAccess import world_story_pack
        import hashlib, runpy, sys
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data':m,'world_artifacts':world_artifacts}):
            runtime=runpy.run_path(str(driver.REPO/'data/java_server.py'))
        canonical=c.canonical_lobby(driver.REPO,driver.BUILDS)
        with tempfile.TemporaryDirectory(dir=driver.BUILDS) as directory:
            root=Path(directory); world=root/'World'; world.mkdir()
            # Materialize the Build-owned Lobby closure, never a repo duplicate.
            runtime_data=root/'Runtime/data'
            sources=m.authored_runtime_sources(driver.REPO/'data',driver.DATA,driver.BUILDS)
            for relative, source in sources.items():
                if relative.startswith(('Projects/'+canonical.name+'/', 'Projects/RuntimeSDK/')):
                    target=runtime_data/relative
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(source,target)
            bundled=c.bundled_lobby(runtime_data)
            # Stopped-save metadata fixture only, not a Minecraft world.
            (world/'level.dat').write_bytes(b'fixture; no Minecraft data')
            projects=root/'Custom Projects'; projects.mkdir()
            project=projects/bundled.name
            shutil.copytree(bundled,project)
            # Prove the selected copy wins, not the packaged source or CraftU.
            layout_path=project/'Source/layout.json'; layout=json.loads(layout_path.read_text())
            layout['things']['map']['anchor']=[1,2,-6]
            layout_path.write_text(json.dumps(layout))
            with patch.dict(os.environ,{'CINTER_WORLD_PROJECT':'','CINTERFORGE_PROJECTS_ROOT':''}):
                self.assertEqual(c.story_project(bundled.name,root,runtime_data),bundled)
                self.assertIsNone(runtime['bound_construction_project'](world,root,runtime_data,projects))
                # Test the real installed entry point, without an authoring
                # checkout on its import path. This is a stopped-save fixture.
                import subprocess
                modules=('minecraft_data.py','story_sessions.py','world_artifacts.py',
                         'world_authoring.py','world_commands.py','craftu_construct.py','story_paths.py')
                for name in modules:
                    shutil.copy2(sources[name],runtime_data/name)
                for name, path in sources.items():
                    if name.startswith(('java_object_resources/','java_object_datapack/','ServerSDK/')):
                        dest = runtime_data/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(path,dest)
                manifest={'schema':'cinterforge.craftmaster.stage.v1', 'files':{
                    'data/'+name:m.digest(runtime_data/name) for name in modules}}
                (runtime_data.parent/'manifest.json').write_text(json.dumps(manifest))
                env=dict(os.environ); env.pop('PYTHONPATH',None)
                env.pop('CINTERFORGE_ASSETS_ROOT',None)
                env['CINTER_BUILDS_ROOT']=str(root/'Builds')
                command=[sys.executable,'-B',str(runtime_data/'minecraft_data.py'),
                         'story','attach',str(project),str(world)]
                result=subprocess.run(command,cwd=runtime_data,env=env,capture_output=True,text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                pack=world/'CinterForge/StoryPacks.zip'
                self.assertTrue(pack.is_file())
                self.assertIn('World Story resources:',result.stdout)
                # Reattachment must refuse an altered owner runtime.
                with (runtime_data/'story_sessions.py').open('a') as out: out.write('\n# altered\n')
                rejected=subprocess.run(command,cwd=runtime_data,env=env,capture_output=True,text=True,timeout=120)
                self.assertNotEqual(rejected.returncode,0)
                self.assertIn('attach runtime checksum mismatch',rejected.stderr)
                shutil.copy2(sources['story_sessions.py'],runtime_data/'story_sessions.py')
                self.assertEqual(json.loads(design.binding_path(world).read_text()),{'story_id':project.name})
                self.assertIsNone(design.design_binding(world,project.name))
                self.assertFalse((project/'Source/Intermediates').exists())
                self.assertEqual(world_story_pack(world)[1]['story'],project.name)
                self.assertEqual(set(world_story_pack(world)[1]['items']),{'gold-coin','popcorn'})
                novel=world_story_pack(world)[1]['graphic_novels']['graphic-novel']
                self.assertTrue(novel['item'].startswith('cinter:novel_'))
                import io, zipfile
                with zipfile.ZipFile(pack) as attached, zipfile.ZipFile(io.BytesIO(attached.read('BedrockBehavior.mcpack'))) as behavior:
                    definition=json.loads(behavior.read('items/'+novel['item'].split(':',1)[1]+'.json'))['minecraft:item']
                    self.assertEqual(definition['description']['identifier'],novel['item'])
                    self.assertEqual(definition['description']['menu_category'],{'category':'items','is_hidden_in_commands':False})
                    coin=json.loads(behavior.read('items/gold_coin.json'))['minecraft:item']
                    self.assertEqual(coin['description']['menu_category'],{'category':'items','is_hidden_in_commands':False})
                    self.assertEqual(definition['components']['minecraft:icon']['textures']['default'],'cinter_graphic_novel')
                self.assertEqual(runtime['bound_construction_project'](world,root,runtime_data,projects),project)
                with patch.dict(os.environ,{'CINTER_WORLD_PROJECT':str(projects/'STORY-Other')}):
                    with self.assertRaisesRegex(ValueError,'differs from bound Story'):
                        runtime['bound_construction_project'](world,root,runtime_data,projects)
                warnings=[]; plan=root/'Construct.mcfunction'
                count=c.create(project,None,(100,64,100),plan,warnings.append,data=project/'Source')
                commands=[line for line in plan.read_text().splitlines() if not line.startswith('#')]
                self.assertEqual(len(commands),count)
                self.assertFalse(any(line.startswith('WARNING:') for line in warnings),warnings)
                self.assertEqual([line for line in commands if line.startswith('fill ') and not line.endswith('minecraft:air')],['fill 92 63 94 108 63 106 minecraft:smooth_stone', 'fill 92 64 94 108 70 94 minecraft:smooth_stone', 'fill 99 66 94 103 69 94 minecraft:green_concrete'])
                first_build=next(i for i,line in enumerate(commands) if line.endswith('minecraft:smooth_stone'))
                self.assertTrue(all(line.startswith('kill ') or line.endswith('minecraft:air') for line in commands[:first_build]))
                self.assertIn('fill 92 64 94 108 70 110 minecraft:air',commands[:first_build])
                self.assertIn('kill @e[type=!minecraft:player,x=92,y=64,z=94,dx=16,dy=6,dz=16]',commands[:first_build])
                moved=root/'Moved.mcfunction'
                c.create(project,None,(0,-60,0),moved,warnings.append,data=project/'Source',previous_origin=(100,64,100))
                moved_commands=[line for line in moved.read_text().splitlines() if not line.startswith('#')]
                first_moved_build=next(i for i,line in enumerate(moved_commands) if line.endswith('minecraft:smooth_stone'))
                clearing=moved_commands[:first_moved_build]
                self.assertIn('fill 92 64 94 108 70 110 minecraft:air',clearing)
                self.assertIn('fill 92 63 94 108 63 106 minecraft:air',clearing)
                self.assertIn('fill -8 -60 -6 -1 -54 -1 minecraft:air',clearing)
                self.assertIn('fill 0 -60 0 8 -54 10 minecraft:air',clearing)
                self.assertTrue(all(line.startswith('kill ') or line.endswith('minecraft:air') for line in clearing))
                # The entry location is outside the slab. Its geometry and sign
                # are authored independently of the Story achievement rule.
                self.assertEqual(layout['places']['outside']['bounds_xz'], [-8,7,8,10])
                self.assertEqual(layout['places']['outside']['anchor'], [0,0,9])
                self.assertEqual(layout['places']['lobby']['bounds_xz'], [-8,-6,8,6])
                self.assertTrue(any(line.startswith('setblock 106 64 106 minecraft:oak_sign')
                                    and 'CINTERFORGE' in line and 'LOBBY' in line for line in commands))
                self.assertTrue(any('cinterforge.visual.cinterforge' in line and line.startswith('summon ') for line in commands))
                self.assertTrue(any('minecraft:block_display' in line and '"scale":[5.0f,4.0f,0.0625f]' in line for line in commands))
                self.assertTrue(any(line.startswith('summon minecraft:block_display 99 66 95.0625') and 'cinterforge.story_map.map' in line for line in commands))
                self.assertTrue(any(line.startswith('summon minecraft:interaction 94.5 64 105.5') and 'cinterforge.story_arcade.workstation' in line for line in commands))
                self.assertTrue(any('cinterforge.visual.collection' in line and line.startswith('summon ') for line in commands))
                from lifecycle.story_sessions import catalog_rows
                from data.story_paths import authored_root
                pdf=authored_root(project)/catalog_rows(project,'things')['graphic-novel']['pdf']
                self.assertTrue(any('chiseled_bookshelf' in line and hashlib.sha256(pdf.read_bytes()).hexdigest() in line for line in commands))
                vendor = next(line for line in commands if 'cinterforge.story_person.cinter' in line and line.startswith('summon minecraft:villager '))
                self.assertIn('Recipes:[]', vendor)  # Story purchases, never vanilla offers
                self.assertIn('NoAI:1b', vendor)
                self.assertIn('cinterforge.stationary_vendor', vendor)
                self.assertIn('profession:"minecraft:librarian"', vendor)
                self.assertIn('"minecraft:job_site":{value:{dimension:"minecraft:overworld",pos:[I;94,64,105]}}', vendor)
                self.assertTrue(any(line.startswith('setblock 94 64 105 minecraft:lectern') for line in commands))
                self.assertFalse(any('minecraft:emerald' in line or 'place template ' in line for line in commands))
                # Simulate only the final metadata receipt; construction itself
                # is verified on the native Java host, never by this fixture.
                design.bind_design(world,project.name,[100,64,100],project=project)
                self.assertEqual(design.design_binding(world,project.name),[100,64,100])
                self.assertEqual(runtime['story_spawn_commands'](project,(100,64,100)), [
                    'execute in minecraft:overworld run setworldspawn 100 64 109 180 0',
                    'gamerule respawn_radius 0'])
                self.assertIn('lobby',runtime['construction_aliases'](project.name))
                self.assertNotIn('craftu',runtime['construction_aliases'](project.name))
                self.assertEqual((world/'level.dat').read_bytes(),b'fixture; no Minecraft data')
                self.assertEqual(m.attach_story_item_packs(project,world),pack)
                self.assertEqual(design.design_binding(world,project.name),[100,64,100])
                self.assertFalse((project/'Source/Intermediates').exists())

    def test_lobby_stationary_vendor_and_visual_sync(self):
        from data import craftu_construct as c
        project = c.canonical_lobby(driver.REPO, driver.BUILDS)
        data = project/'Source'
        with tempfile.TemporaryDirectory() as temp:
            plan = Path(temp)/'Construct.mcfunction'
            c.create(project, None, (0,-60,0), plan, data=data)
            vendor = next(line for line in plan.read_text().splitlines()
                          if line.startswith('summon minecraft:villager ') and 'cinterforge.story_person.cinter' in line)
            self.assertTrue(vendor.startswith('summon minecraft:villager -5.5 -60 4.5 '))
            self.assertIn('NoAI:1b', vendor)
            self.assertIn('cinterforge.stationary_vendor', vendor)
            self.assertIn('Offers:{Recipes:[]}', vendor)
            commands=plan.read_text().splitlines()
            global_kill='kill @e[type=minecraft:villager,tag=cinterforge.story_person.cinter]'
            self.assertLess(commands.index(global_kill),commands.index(vendor))
            self.assertGreater(commands.index('scoreboard players operation #lobby_vendor cf_id = #next cf_id'),commands.index(vendor))
        from lifecycle.npc_ui import java_event_members, configure_java_volumes
        from unittest.mock import Mock
        members=java_event_members(project)
        prefix='data/cinterforge/function/events/'
        guard=members[prefix+'lobby_vendor_guard.mcfunction'].decode()
        for dimension in ('minecraft:overworld','minecraft:the_nether','minecraft:the_end'):
            self.assertIn(f'execute in {dimension} as @e[type=minecraft:villager,tag=cinterforge.story_person.cinter,distance=0..] unless score @s cf_id = #lobby_vendor cf_id run kill @s',guard)
        self.assertIn('unless data entity @s {NoAI:1b} run data merge entity @s {NoAI:1b}',guard)
        self.assertNotIn('run tp @s',guard)
        self.assertIn(b'NoAI:1b',members[prefix+'characters.mcfunction'])
        self.assertIn(b'cf_evt_ack',members[prefix+'retry.mcfunction'])
        self.assertIn(b'\"index\":1',members[prefix+'enter_1.mcfunction'])
        self.assertIn(b'arcade_interact',members['data/cinterforge/function/arcade/workstation.mcfunction'])
        self.assertIn('fill -2 -58 -6 2 -55 -6 minecraft:green_concrete',commands)
        self.assertTrue(any('minecraft:interaction' in line and 'cinterforge.story_arcade.workstation' in line for line in commands))
        self.assertIn(b'schedule function cinterforge:events/lobby_vendor 1t replace',members[prefix+'init.mcfunction'])
        server=Mock()
        with patch('data.world_authoring.design_binding',return_value=[0,-60,0]):
            configure_java_volumes(server,project,Path('/unused'))
        server.send.assert_any_call('data modify storage cinterforge:event_config lobby_vendor set value {"x":-5.5,"y":-60,"z":4.5}')
        funcs = c.shared_java_data(driver.REPO, driver.BUILDS)/'java_object_datapack/data/cinterforge/function/cinter'
        sync = (funcs/'sync.mcfunction').read_text().splitlines()
        # The existing tick must not undo construction's stationary policy.
        self.assertFalse([line for line in sync if 'NoAI:0b' in line])
        self.assertIn('execute unless data entity @s {NoAI:1b} run data merge entity @s {NoAI:1b}', sync)
        self.assertIn('NoAI:1b', (funcs/'spawn.mcfunction').read_text())
        # The legacy University overlay can replace the base pack member.
        # Verify the actual Build-selected source, not just the Lobby copy.
        sources = m.authored_runtime_sources(driver.REPO/'data', driver.DATA, driver.BUILDS)
        self.assertEqual(sources['java_object_datapack/data/cinterforge/function/cinter/sync.mcfunction'].read_text(),
                         (funcs/'sync.mcfunction').read_text())

    def test_ordered_layout_v2_grids_and_air(self):
        from data import craftu_construct as c
        root=driver.ROOT/'Tests'; root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as temp:
            temp=Path(temp); builds=temp/'Builds'; models=builds/'Assets/Mosaicary'; project=temp/'Project'; data=project/'Data'; data.mkdir(parents=True)
            meta=data/'java_object_datapack/pack.mcmeta'; meta.parent.mkdir(); meta.write_text('{"pack":{"description":"test","pack_format":48}}')
            asset=models/'Models/Block/Asset.schem'; asset.parent.mkdir(parents=True)
            (asset.parent/'Metadata.json').write_text('{"id":"test-block"}')
            # Two cells, one stone and one air. Two variants of the same source
            # must coexist; including air cannot invalidate the ordinary model.
            def sponge():
                return c.gzip.compress(c.named(10,'',c.compound(c.named(3,'Version',c.integer(3)),c.named(3,'DataVersion',c.integer(3955)),c.named(2,'Width',c.struct.pack('>h',2)),c.named(2,'Height',c.struct.pack('>h',1)),c.named(2,'Length',c.struct.pack('>h',1)),c.named(11,'Offset',c.integer(3)+c.integer(0)*3),c.named(10,'Blocks',c.compound(c.named(10,'Palette',c.compound(c.named(3,'minecraft:stone',c.integer(0)),c.named(3,'minecraft:air',c.integer(1)))),c.named(7,'Data',c.integer(2)+bytes([0,1])),c.named(9,'BlockEntities',c.nlist(10,[])))),c.named(9,'Entities',c.nlist(10,[])))))
            asset.write_bytes(sponge())
            layout={'schema':'cinterforge.world.layout.v2','overall_xz':[-10,-10,10,10],'land_xz':[-9,-9,9,9],
                    'construction':{'steps':['places',{'fill':'base'},{'grid':'native'},{'grid':'models'},'things',{'thing':'first'}],
                                    'fills':{'base':[{'from':[0,1,0],'to':[2,2,0],'block':'stone'},{'from':[0,1,0],'to':[0,1,0],'block':'air'}]},
                                    'grids':{'native':[{'from':[0,1,0],'to':[2,2,0],'object':'minecraft:air','xStep':2},{'from':[3,1,0],'to':[3,1,0],'object':'minecraft:gold_block'}],'models':[{'from':[128,0,0],'to':[129,0,0],'path':'Assets/Mosaicary/Models/Block/Asset.schem','include_air':True}]}},
                    'places':{'p':{'anchor':[0,0,0],'path':'Assets/Mosaicary/Models/Block/Asset.schem'},'q':{'anchor':[0,0,0],'path':'Assets/Mosaicary/Models/Block/Asset.schem'},'missing':{'anchor':[0,0,0],'path':'Assets/Schematics/Missing.schem'}},
                    'people':{},'things':{'first':{'anchor':[128,2,0],'object':'minecraft:gold_block'},'second':{'anchor':[0,2,0],'object':'minecraft:stone'},'third':{'anchor':[128,2,0],'object':'minecraft:air'},'bad':{'anchor':[0,2,0],'object':'cinter:unknown'}}}
            (data/'layout.json').write_text(json.dumps(layout))
            c.prepare_structures(models,project,builds,lambda _:None,pack_meta=meta)
            directory=c.structure_root(models,builds)
            index=c.load_structure_index(directory); self.assertEqual(len(index['variants']),2); self.assertEqual(index['utilities'],{})
            normal=next(v for k,v in index['variants'].items() if not k.startswith('_external/'))
            air=next(v for k,v in index['variants'].items() if k.startswith('_external/'))
            self.assertEqual(sum(s['blocks'] for s in normal['sections']),1)
            self.assertEqual(sum(s['blocks'] for s in air['sections']),2)
            self.assertTrue(any(b['Name']=='minecraft:air' for section in air['sections'] for b in c.NBT(directory/section['file']).root()['palette']))
            campus,_,_=c.resolve_campus(project,models,builds/'Assets')
            # Deployment serializes dictionaries with sort_keys; record_order must still win.
            campus=json.loads(json.dumps(campus,sort_keys=True)); logs=[]; plan=temp/'Plan.mcfunction'
            c.create_layout_v2(campus,(0,64,0),plan,directory,data,{},{},{},{},logs.append)
            commands=[line for line in plan.read_text().splitlines() if not line.startswith('#')]
            self.assertEqual(sum(line.startswith('place template ') for line in commands),4)
            self.assertEqual([line for line in commands if line.startswith('setblock 128 66 0')],['setblock 128 66 0 minecraft:gold_block strict','setblock 128 66 0 minecraft:air strict','setblock 128 66 0 minecraft:gold_block strict'])
            self.assertIn('setblock 2 66 0 minecraft:air strict',commands)
            self.assertLess(commands.index('fill 0 65 0 2 66 0 minecraft:stone'),commands.index('fill 0 65 0 0 65 0 minecraft:air'))
            self.assertLess(commands.index('fill 0 65 0 0 65 0 minecraft:air'),commands.index('setblock 0 65 0 minecraft:air strict'))
            self.assertIn('setblock 3 65 0 minecraft:gold_block strict',commands)
            # Previously published v2 content using regions is still usable.
            legacy=json.loads(json.dumps(campus)); cfg=legacy['construction']; cfg['regions']=cfg.pop('fills')
            cfg['steps']=[{'region':step['fill']} if isinstance(step,dict) and 'fill' in step else step for step in cfg['steps']]
            legacy_plan=temp/'Legacy.mcfunction'
            c.create_layout_v2(legacy,(0,64,0),legacy_plan,directory,data,{},{},{},{},lambda _:None)
            self.assertEqual(plan.read_bytes(),legacy_plan.read_bytes())
            self.assertTrue(any('footprints overlap' in log for log in logs)); self.assertTrue(any('Unresolved schematic' in log for log in logs)); self.assertTrue(any('No registered physical representation' in log for log in logs))
            self.assertTrue(plan.read_text().startswith('# semantics ordered-v2\n'))
            c.verify_structure_pack(directory.parent/'MosaicaryStructures.zip',index)
            self.assertEqual(c.prepare_structures(models,project,builds,lambda _:None,pack_meta=meta)['reused'],2)
            self.assertEqual(c.load_structure_index(directory)['pack_sha256'],index['pack_sha256'])

    def test_ordered_layout_v2_live_command_warnings(self):
        import runpy,sys
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data':m,'world_artifacts':world_artifacts}):
            runtime=runpy.run_path(str(driver.REPO/'data/java_server.py'))
        check=runtime['craftu_command_warnings']; logs=[]
        commands={0:'place template mosaicary:test 0 64 0',1:'setblock 0 64 0 minecraft:air strict',2:'setblock 1 64 0 minecraft:stone strict'}
        response=['Storage has the following contents: {t0: 0b, t1: 1b, t2: 1b}']
        self.assertEqual(check(response,commands,True,logs.append),1)
        self.assertEqual(len(logs),1); self.assertIn(commands[0],logs[0])
        self.assertEqual(check(['Storage has the following contents: {t0: 1b}'],{0:commands[0]},True,logs.append),0)
        with self.assertRaisesRegex(RuntimeError,'verification failed'): check(response,commands,False,logs.append)

    def test_craftu_project_construction_steps(self):
        from data import craftu_construct as c
        root=driver.ROOT/'Tests'; root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as temp:
            temp=Path(temp); data=self.project_data
            campus={'overall_xz':[-212,-212,211,211],'land_xz':[-204,-204,203,203],'moat_width':8,
                    'construction':{'steps':['cleanup',{'function':'cinter:campus/garden_bench','at_xyz':[20,1,20],'bounds_xz':[20,20,21,20]},'buildings']}}
            plan,_=c.construction_plan(campus,data,(17,64,-29))
            plan.command(6,0,37,-9,'setblock 37 65 -9 minecraft:stone')
            plan.command(0,0,37,-9,'setblock 37 64 -9 minecraft:grass_block')
            plan.command(7,0,37,-9,'setblock 37 65 -9 minecraft:gold_block')
            path=temp/'Plan.mcfunction'; self.assertEqual(plan.write(path),3)
            text=path.read_text(); self.assertIn('# window 101 0 32 -16 47 -1',text)
            self.assertIn('execute positioned 37 65 -9 run function cinter:campus/garden_bench',text)
            self.assertLess(text.index('minecraft:grass_block'),text.index('run function cinter:campus/'))
            self.assertLess(text.index('run function cinter:campus/'),text.index('minecraft:stone'))
            self.assertNotIn('minecraft:gold_block',text)
            hook=campus['construction']['steps'][1]
            hook['bounds_xz']=[-212,-212,211,211]
            with self.assertRaisesRegex(ValueError,'256 chunks'): c.construction_plan(campus,data,(0,64,0))
            hook['bounds_xz']=[20,20,21,20]; hook['function']='cinter:campus/missing'
            with self.assertRaisesRegex(ValueError,'Missing or unsafe campus script'): c.construction_plan(campus,data,(0,64,0))
            hook['function']='cinter:construct_craftu'
            with self.assertRaisesRegex(ValueError,'under cinter:campus'): c.construction_plan(campus,data,(0,64,0))
            campus['construction']['steps']=['faculty','workstations']
            with self.assertRaisesRegex(ValueError,'workstations first'): c.construction_plan(campus,data,(0,64,0))

    def test_craftu_data_driven_regions(self):
        from data import craftu_construct as c
        data=self.project_data
        campus=c.normalize_layout(json.loads((data/'layout.json').read_text()))
        cfg=campus['construction']
        # Removing these references must not emit their commands; arbitrary
        # new names use the same generic primitive, not hardcoded Python stages.
        for region in ('walls','moat_floor','moat','water'):
            cfg['steps'].remove({'region':region})
        cfg['regions']['plaza']=[{'from_xyz':[10,0,10],'to_xyz':[12,0,12],'block':'minecraft:gold_block'}]
        cfg['steps'].insert(cfg['steps'].index('buildings'),{'region':'plaza'})
        plan,_=c.construction_plan(campus,data,(17,70,-29))
        self.assertEqual(plan.region_min_y,66)
        self.assertEqual(set(plan.names.values()),{'foundation','clear','grade','paths','plaza'})
        commands=[v for batch in plan.groups.values() for v in batch]
        self.assertIn('fill 27 70 -19 29 70 -17 minecraft:gold_block',commands)
        self.assertTrue(any('minecraft:grass_block' in v for v in commands))
        self.assertTrue(any('minecraft:stone_bricks' in v for v in commands))
        self.assertFalse(any('minecraft:water' in v for v in commands))
        self.assertTrue(all('minecraft:stone_bricks' not in v or (v.split()[2]==v.split()[5]=='70') for v in commands))
        campus['land_xz']=campus['overall_xz'][:]
        c.construction_plan(campus,data,(17,70,-29))  # no mandatory moat margin
        cfg['regions']['plaza'][0]['to_xyz']=[999,0,12]
        with self.assertRaisesRegex(ValueError,'outside campus'): c.construction_plan(campus,data,(17,70,-29))
        cfg['regions']['plaza'][0]['to_xyz']=[12,0,12]
        cfg['regions']['plaza'][0]['block']='minecraft:stone\nkill @a'
        with self.assertRaisesRegex(ValueError,'Invalid region block'): c.construction_plan(campus,data,(17,70,-29))

    def test_craftu_manual_campus_controls(self):
        import shutil
        from data import craftu_construct as c
        project=c.craftu_project(driver.REPO,driver.BUILDS); models=driver.BUILDS/'Assets/Mosaicary'
        if project is None or not (models/'Structures/Index.json').is_file():
            self.skipTest('Current project and prepared schematic library required')
        scratch=driver.ROOT/'Tests'; scratch.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as temp:
            temp=Path(temp); candidate=temp/project.name
            shutil.copytree(project/'Data',candidate/'Data')
            world=m.json_read(project/'Data/world.json'); source=candidate/world['source']; source.parent.mkdir(parents=True)
            shutil.copy2(project/world['source'],source)
            path=candidate/'Data/layout.json'; campus=m.json_read(path)
            before=(project/'Data/layout.json').read_bytes()
            p=next(p for p in campus['placements'] if p['id']=='north-pyramid'); p.update(rotation=90); p['anchor'][1]=2
            cfg=campus['construction']
            for row in cfg['regions']['paths']: row['block']='minecraft:polished_andesite'
            cfg['faculty']['alan-turing']={'position_xyz':[-137,1,102],'facing':'east'}
            cfg['fixtures']['chemistry-building-equipment-chest']={'position_xyz':[-140,1,-113],'facing':'east'}
            cfg['steps'].insert(cfg['steps'].index('buildings')+1,{'function':'cinter:campus/garden_bench','at_xyz':[20,1,20],'bounds_xz':[20,20,21,20]})
            m.json_write(path,campus); authored=path.read_bytes()
            plan=temp/'Plan.mcfunction'; total=c.create(candidate,models,(0,64,0),plan,lambda _:None,structures=models/'Structures',data=candidate/'Data',authoring=True)
            text=plan.read_text(); self.assertGreater(total,1000)
            self.assertIn('minecraft:polished_andesite',text)
            self.assertIn('execute positioned 20 65 20 run function cinter:campus/garden_bench',text)
            self.assertIn('place template mosaicary:large_sand_pyramid/1x1x1/',text)
            self.assertRegex(text,r'place template mosaicary:large_sand_pyramid/1x1x1/[^\n]+ clockwise_90')
            self.assertIn('summon minecraft:villager -136.5 65 102.5 {Tags:["craftu.faculty","craftu.alan-turing"]',text)
            self.assertIn('setblock -140 65 -113 minecraft:chest[facing=east,type=single]{CustomName:{"text":"Chemistry Building equipment chest"}',text)
            resolved,_,_=c.resolve_campus(candidate,models,driver.BUILDS/'Assets')
            row=next(p for p in resolved['placements'] if p['id']=='north-pyramid')
            self.assertEqual(row['bounds_xz'],[-23,-190,22,-143])
            self.assertEqual(path.read_bytes(),authored); self.assertEqual((project/'Data/layout.json').read_bytes(),before)
            cfg['faculty']['alan-turing']['position_xyz']=[999,1,999]; m.json_write(path,campus)
            with self.assertRaisesRegex(ValueError,'Manual faculty/workstation position'):
                c.create(candidate,models,(0,64,0),plan,lambda _:None,structures=models/'Structures',data=candidate/'Data',authoring=True)

    def test_craftu_atlas_label_stage(self):
        import shutil
        from data import craftu_construct as c
        project=c.craftu_project(driver.REPO,driver.BUILDS); models=driver.BUILDS/'Assets/Mosaicary'
        if project is None or not (models/'Structures/Index.json').is_file():
            self.skipTest('Current project and prepared schematic library required')
        scratch=driver.ROOT/'Tests'; scratch.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as temp:
            temp=Path(temp); candidate=temp/project.name
            shutil.copytree(project/'Data',candidate/'Data')
            world=m.json_read(project/'Data/world.json'); source=candidate/world['source']; source.parent.mkdir(parents=True)
            shutil.copy2(project/world['source'],source)
            path=candidate/'Data/layout.json'; campus=m.json_read(path)
            campus['construction']['steps']=['labels']
            campus['placements'][0]['atlas_name']='Manual School Name'
            m.json_write(path,campus); authored=path.read_bytes()
            plan=temp/'Plan.mcfunction'
            total=c.create(candidate,models,(17,64,-29),plan,lambda _:None,structures=models/'Structures',data=candidate/'Data',authoring=True)
            self.assertEqual(total,23)
            lines=[line for line in plan.read_text().splitlines() if line and not line.startswith('#')]
            self.assertTrue(all(line.startswith('setblock ') and 'minecraft:oak_sign' in line for line in lines))
            self.assertEqual(sum('[Place]' in line for line in lines),22)
            self.assertEqual(sum('[Campus]' in line for line in lines),1)
            self.assertTrue(any('Manual School Name' in line for line in lines))
            self.assertTrue(any('-195 -241' in line and '228 182' in line for line in lines))
            self.assertEqual(path.read_bytes(),authored)

    def test_craftu_dorm_floor_template(self):
        from data import craftu_construct as c
        dims=(31,100,28); w,h,d=dims
        values=['minecraft:air']*(w*h*d)
        for y in range(34,63,4):
            values[y*w*d:(y+1)*w*d]=['minecraft:oak_planks']*(w*d)
        floors,cells=c.dorm_floor_layout(dims,values)
        self.assertEqual(floors,list(range(35,64,4)))
        self.assertEqual(len(cells),8)
        self.assertEqual(len({pos for pos,_,_ in cells}),8)
        self.assertEqual(sum('part=head' in state for _,state,_ in cells),4)
        self.assertEqual(sum('part=foot' in state for _,state,_ in cells),4)
        for (x,_,z),state,_ in cells:
            if 'part=foot' in state:
                head_z=z-1 if 'facing=north' in state else z+1
                self.assertIn(((x,0,head_z),state.replace('part=foot','part=head')),[(p,s) for p,s,_ in cells])
        values[35*w*d+3*w+11]='minecraft:stone'
        with self.assertRaisesRegex(ValueError,'obstructed'):
            c.dorm_floor_layout(dims,values)
        code=(Path(__file__).resolve().parents[1]/'data/craftu_construct.py').read_text()
        self.assertIn("placement_command(dorm_section,(px,y,pz))",code)
        self.assertIn('minecraft:bell[attachment=floor',code)

    def test_craftu_interior_lighting(self):
        from data import craftu_construct as c
        # Two isolated rooms, one tall and one low, and an uncovered yard.
        w,h,d=15,7,7; values=['minecraft:air']*(w*h*d)
        def put(x,y,z,state='minecraft:stone'):
            values[y*w*d+z*w+x]=state
        for z in range(d):
            for x in range(w): put(x,0,z)
        for x0,x1,roof in ((0,6,5),(7,11,3)):
            for y in range(1,roof+1):
                for z in range(d):
                    for x in range(x0,x1+1):
                        if x in (x0,x1) or z in (0,d-1) or y==roof: put(x,y,z)
        original=list(values)
        lights,coverage=c.interior_lighting((w,h,d),values,(1,1,1),0)
        self.assertEqual(values,original)
        self.assertEqual(coverage,{'floor_cells':40,'covered_cells':40})
        self.assertTrue(any(x<6 and 'lantern[hanging=true' in state for (x,y,z),state in lights.items()))
        self.assertTrue(any(7<x<11 and 'wall_torch' in state for (x,y,z),state in lights.items()))
        for (x,y,z),state in lights.items():
            self.assertEqual(values[y*w*d+z*w+x],'minecraft:air')
            self.assertLess(x,12)
            if 'lantern' in state: self.assertGreaterEqual(y,3)
        for y in range(1,3):
            for z in range(d):
                for x in range(7,12):
                    if x in (7,11) or z in (0,d-1): put(x,y,z,'minecraft:glass_pane')
        lights,coverage=c.interior_lighting((w,h,d),values,(1,1,1),0)
        self.assertEqual(coverage['floor_cells'],coverage['covered_cells'])
        self.assertTrue(any(7<x<11 and state.startswith('minecraft:light[') for (x,y,z),state in lights.items()))

    def test_craftu_roof_and_monument_lighting(self):
        from data import craftu_construct as c
        w,h,d=18,14,18; values=['minecraft:air']*(w*h*d)
        def put(x,y,z,state): values[y*w*d+z*w+x]=state
        # A solid roof, a separate bottom-slab roof and a tall shaft.
        for x in range(9):
            for z in range(9): put(x,3,z,'minecraft:stone')
        for x in range(12,18):
            for z in range(12,18): put(x,5,z,'minecraft:oak_slab[type=bottom,waterlogged=false]')
        for y in range(1,13):
            for x in (8,9):
                for z in (8,9): put(x,y,z,'minecraft:stone')
        original=list(values)
        roof=c.roof_lighting((w,h,d),values,(1,1,1),0)
        self.assertEqual(original,values)
        self.assertTrue(any(state.startswith('minecraft:lantern[hanging=false') for state in roof.values()))
        self.assertTrue(any(x>=12 and z>=12 and state.startswith('minecraft:light[') for (x,y,z),state in roof.items()))
        self.assertTrue(any(y==13 for x,y,z in roof))
        for (x,y,z),state in roof.items():
            self.assertTrue(y>=h or values[y*w*d+z*w+x] in c.AIR)
            if state.startswith('minecraft:lantern'):
                self.assertEqual(values[(y-1)*w*d+z*w+x],'minecraft:stone')
        monument=c.roof_lighting((w,h,d),values,(1,1,1),0,monument=True)
        self.assertTrue(set(roof.items())<=set(monument.items()))
        self.assertEqual({state for state in monument.values() if 'wall_torch' in state},
                         {'minecraft:wall_torch[facing='+f+']' for f in ('north','south','east','west')})

    def test_craftu_sheltered_faculty_and_outdoor_lamps(self):
        from data import craftu_construct as c
        local={(x,0,z):'minecraft:stone' for x in range(12) for z in range(12)}
        for x in range(1,7):
            for z in range(1,7):
                local[x,4,z]='minecraft:stone'
                if x in (1,6) or z in (1,6):
                    for y in (1,2,3): local[x,y,z]='minecraft:stone'
        # Real room, open courtyard, rooftop and roofed open-sided stall.
        bounds=(0,0,11,11)
        self.assertTrue(c.sheltered_floor(local,3,1,3,bounds))
        self.assertFalse(c.sheltered_floor(local,9,1,9,bounds))
        self.assertFalse(c.sheltered_floor(local,3,5,3,bounds))
        local[9,4,9]='minecraft:stone'
        self.assertFalse(c.sheltered_floor(local,9,1,9,bounds))
        self.assertTrue(c.sheltered_floor(local,9,1,9,bounds,allow_open=True))
        # Dense reusable rows, no posts or hanging arms in buildings or paths.
        footprint=[(20,20,40,40)]
        runs=list(c.outdoor_lamp_runs(0,0,footprint))
        posts=[(x,z+10*i) for x,z,n in runs for i in range(n)]
        self.assertGreater(len(posts),1400)
        self.assertEqual(len(posts),len(set(posts)))
        self.assertTrue(all(1<=n<=5 for _,_,n in runs))
        for x,z in posts:
            for xx in (x,x+1):
                self.assertTrue(abs(xx)>4 and abs(z)>4)
                self.assertFalse(18<=xx<=42 and 18<=z<=42)
        self.assertEqual(list(c.outdoor_lamp_runs(17,-29,[(37,-9,57,11)])),[(x+17,z-29,n) for x,z,n in runs])

    def test_craftu_entity_cleanup(self):
        from data import craftu_construct as c
        from io import BytesIO
        from zipfile import ZipFile
        import runpy, sys
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data':m,'world_artifacts':world_artifacts}):
            runtime=runpy.run_path(str(driver.REPO/'data/java_server.py'))
        # Non-aligned bounds, negative coordinates, and below-grade foundations.
        plan=c.Plan(); c.campus_entity_cleanup(plan,-212,-212,211,211,59)
        expected=list(c.tiles(-212,-212,211,211))
        self.assertEqual(len(expected),16)
        self.assertEqual(len(plan.groups),32)
        for tile,(a,b,d,e) in expected:
            box=f'x={a},y=59,z={b},dx={d-a},dy=260,dz={e-b}'
            self.assertEqual(plan.groups[0,0,tile],[f'kill @e[type=!minecraft:player,{box}]'])
            self.assertEqual(plan.groups[10,0,tile],[f'kill @e[type={kind},{box}]' for kind in
                ('#cinterforge:craftu_hostile','minecraft:item','minecraft:experience_orb')])
        # The final pass must not target faculty, displays or passive mobs.
        with ZipFile(BytesIO(runtime['addon_archive'](self.project_data,'java_object_datapack','data'))) as pack:
            tag=json.loads(pack.read('data/cinterforge/tags/entity_type/craftu_hostile.json'))
        types={v if isinstance(v,str) else v['id'] for v in tag['values']}
        self.assertTrue({'minecraft:creeper','minecraft:zombie','minecraft:skeleton','minecraft:spider'}<=types)
        self.assertFalse({'minecraft:player','minecraft:villager','minecraft:item_display','minecraft:wolf','minecraft:cow'}&types)
        with self.assertRaises(ValueError): c.campus_entity_cleanup(plan,0,0,1,1,-65)

    def test_construction_feedback_preserves_live_rule(self):
        import runpy, sys
        from unittest.mock import Mock
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        scope = runtime['construction_feedback']
        rule = 'gamerule send_command_feedback'
        for initial in ('true', 'false', None):
            for fail in (False, True):
                with self.subTest(initial=initial, fail=fail):
                    server = Mock(); server.proc.poll.return_value = None
                    state = [initial]; sent = []
                    def batch(server, commands, timeout=180):
                        sent.extend(commands)
                        if commands == [rule]:
                            if state[0] is None:
                                return ['[12:00:00] [Server thread/INFO]: <Player> Game rule send_command_feedback is currently set to false']
                            return ['[12:00:00] [Server thread/INFO]: System chat: Game rule send_command_feedback is currently set to '+state[0]]
                        if commands[0].startswith(rule+' '):
                            state[0] = commands[0].split()[-1]
                        return []
                    def construction():
                        with scope(server):
                            self.assertEqual(state[0], 'false')
                            if fail:
                                raise RuntimeError('Construction cancelled')
                    with patch.dict(scope.__wrapped__.__globals__, {'craftu_batch': batch, 'log': Mock()}):
                        if fail:
                            with self.assertRaisesRegex(RuntimeError, 'Construction cancelled'):
                                construction()
                        else:
                            construction()
                    self.assertEqual(state[0], initial or 'true')
                    self.assertEqual(sent, [rule] if initial == 'false' else
                                     [rule, rule+' false', rule+' true', rule, 'save-all flush'])
                    self.assertFalse(any('command_block_output' in cmd for cmd in sent))
        # Even when the disabling command was delivered but its barrier failed,
        # try to restore the original rule and preserve the underlying exception.
        server = Mock(); server.proc.poll.return_value = None
        batch = Mock(side_effect=[['Game rule send_command_feedback: true'],
                                  RuntimeError('barrier failed'), [],
                                  ['Game rule send_command_feedback: true'], []])
        with patch.dict(scope.__wrapped__.__globals__, {'craftu_batch': batch, 'log': Mock()}):
            with self.assertRaisesRegex(RuntimeError, 'barrier failed'):
                with scope(server):
                    self.fail('Construction should not begin after a failed barrier')
        self.assertEqual(batch.call_args_list[2].args[1], [rule+' true'])

    def test_craftu_large_fill_batch_and_rule(self):
        import runpy, sys
        from lifecycle import world_artifacts
        from unittest.mock import Mock
        with patch.dict(sys.modules, {'minecraft_data':m,'world_artifacts':world_artifacts}):
            runtime=runpy.run_path(str(driver.REPO/'data/java_server.py'))
        large='fill 0 -64 0 127 -1 127 minecraft:air'
        small='setblock 0 64 0 minecraft:stone'
        self.assertEqual(list(runtime['craftu_groups']([small,large,small,small])),[[small],[large],[small,small]])
        mock=Mock(); mock.wait.return_value=['[Server thread/INFO]: Game rule max_block_modifications is currently set to: 32768']
        self.assertEqual(runtime['craftu_fill_limit'](mock),32768)
        mock.wait.return_value=['[Server thread/INFO]: No matching rule']
        with self.assertRaisesRegex(RuntimeError,'Could not read Java'):
            runtime['craftu_fill_limit'](mock)


    def test_bedrock_binder_storage_pack(self):
        root=Path(driver.REPO) / 'data'
        bp=authored_essentials_roots(root,driver.BUILDS)['bedrock_status_bridge']
        item=json.loads((bp/'items/binder.json').read_text())['minecraft:item']['components']
        self.assertEqual(item['minecraft:storage_item']['allowed_items'], ['cinter:card'])
        self.assertEqual(item['minecraft:storage_item']['max_slots'],64)
        self.assertIn('minecraft:bundle_interaction',item)
        novel=json.loads((bp/'items/graphic_novel.json').read_text())
        self.assertEqual(novel['minecraft:item']['components']['minecraft:max_stack_size'],16)
        self.assertIn('minecraft:bookshelf_books',novel['minecraft:item']['components']['minecraft:tags']['tags'])
        resource=authored_essentials_roots(root, driver.BUILDS)['bedrock_terminal_resources']
        textures=json.loads((resource/'textures/textures_list.json').read_text())
        for suffix in ('','_open_front','_open_back'):
            name='textures/items/cinter_binder'+suffix
            self.assertIn(name,textures)
            self.assertTrue((resource/(name+'.png')).is_file())
        behavior=json.loads((bp/'manifest.json').read_text())
        resources=json.loads((resource/'manifest.json').read_text())
        dep=next(d for d in behavior['dependencies'] if d.get('uuid')==resources['header']['uuid'])
        self.assertEqual(dep['version'],resources['header']['version'])
        self.assertGreaterEqual(behavior['header']['min_engine_version'],[1,21,110])

    def test_cinter_native_character_pack_closure(self):
        root=driver.REPO/'data'
        packs=authored_essentials_roots(root, driver.BUILDS); bp=packs['bedrock_status_bridge']; rp=packs['bedrock_terminal_resources']
        load=lambda path: json.loads(path.read_text())
        entity=load(bp/'entities/cinter.json')['minecraft:entity']
        client=load(rp/'entity/cinter.entity.json')['minecraft:client_entity']['description']
        egg=load(bp/'items/cinter_spawn_egg.json')['minecraft:item']
        self.assertEqual(entity['description']['identifier'],client['identifier'])
        self.assertEqual(egg['description']['identifier'],'cinter:cinter_spawn_egg')
        self.assertEqual(egg['components']['minecraft:entity_placer']['entity'],client['identifier'])
        geometry=load(rp/'models/entity/cinter_character.geo.json')['minecraft:geometry'][0]
        self.assertEqual(client['geometry']['default'],geometry['description']['identifier'])
        cubes=[cube for bone in geometry['bones'] for cube in bone.get('cubes',[])]
        bounds=[max(c['origin'][i]+c['size'][i] for c in cubes)-min(c['origin'][i] for c in cubes) for i in range(3)]
        self.assertEqual(bounds,[28,32,10])
        self.assertEqual(entity['components']['minecraft:collision_box'],{'width':1.75,'height':2.0})
        self.assertTrue((rp/(client['textures']['default']+'.png')).is_file())
        animations=load(rp/'animations/cinter.animation.json')['animations']
        controllers=load(rp/'animation_controllers/cinter.animation_controllers.json')['animation_controllers']
        self.assertTrue(set(client['animations'].values())<=set(animations)|set(controllers))
        render=load(rp/'render_controllers/cinter.render_controllers.json')['render_controllers']
        self.assertTrue(set(client['render_controllers'])<=set(render))
        trades=load(bp/entity['components']['minecraft:economy_trade_table']['table'])['tiers'][0]['trades']
        self.assertEqual(len(trades),15)
        self.assertTrue(entity['components']['minecraft:economy_trade_table']['persist_trades'])
        self.assertNotIn('minecraft:behavior.move_to_block',entity['components'])
        for name in ('work_completed','resupplying'):
            self.assertEqual(entity['description']['properties']['cinter:'+name],
                             {'type':'bool','default':False,'client_sync':False})
        self.assertEqual(entity['component_groups']['cinter:trade_resupply'],{'minecraft:trade_resupply':{}})
        self.assertEqual(entity['events']['cinter:work_completed']['set_property'],{'cinter:work_completed':True})
        self.assertEqual(entity['events']['cinter:resupply_trades']['add']['component_groups'],['cinter:trade_resupply'])
        self.assertEqual(entity['events']['cinter:clear_resupply']['remove']['component_groups'],['cinter:trade_resupply'])
        self.assertTrue(all('minecraft:economy_trade_table' not in group for group in entity['component_groups'].values()))
        self.assertEqual(entity['components']['minecraft:movement'],{'value':0.17})
        self.assertNotIn('minecraft:behavior.random_stroll',entity['components'])
        interaction=entity['components']['minecraft:interact']['interactions'][0]
        self.assertFalse(interaction['use_item'])
        self.assertEqual(interaction['on_interact']['filters']['all_of'][1]['value'],'cinterforge.story_person.cinter')
        self.assertIn(interaction['on_interact']['event'],entity['events'])
        self.assertNotIn('minecraft:timer',entity['components'])
        self.assertEqual(entity['components']['minecraft:scale'],{'value':1.0})
        self.assertEqual(entity['component_groups']['cinter:body_v118'],
                         {k:entity['components'][k] for k in ('minecraft:movement','minecraft:scale','minecraft:collision_box')})
        self.assertEqual(entity['events']['cinter:normalize_body_v118'],{'add':{'component_groups':['cinter:body_v118']}})
        self.assertEqual([name for name,group in entity['component_groups'].items() if 'minecraft:movement' in group],['cinter:body_v118'])
        self.assertEqual(client['geometry']['default'],'geometry.cinterforge.cinter.character.v2')
        cycle=controllers[client['animations']['cycle_controller']]['states']
        self.assertEqual(cycle['clip_0']['transitions'],[{'clip_1':'query.ground_speed > 0.01'}])
        self.assertEqual(cycle['clip_1']['transitions'],[{'clip_0':'query.ground_speed <= 0.01'}])
        self.assertTrue(all(clip['loop'] is True for clip in animations.values()))
        java=(self.project_data/'java_object_datapack/data/cinterforge/function/cinter/init.mcfunction').read_text().splitlines()[0]
        import re
        prices=[int(v) for v in re.findall(r'buy:\{id:"minecraft:emerald",count:(\d+)\}',java)]
        self.assertEqual([t['wants'][0]['quantity'] for t in trades],prices)
        items={load(p)['minecraft:item']['description']['identifier'] for p in (bp/'items').glob('*.json')}
        for trade in trades:
            name=trade['gives'][0]['item']
            self.assertTrue(name in items or name in {'minecraft:undyed_shulker_box','cinter:magazine_rack'})
        import struct
        for name in ('cinter_spawn_egg','cinter_arcade'):
            tex=load(rp/'textures/item_texture.json')['texture_data'][name]['textures']
            artwork=(rp/(tex+'.png')).read_bytes()
            self.assertEqual(artwork[:8],b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack('>IIBB',artwork[16:26]),(32,32,8,6))
        java_egg=self.project_data/'java_object_resources/assets/cinterforge/textures/object/cinter_spawn_egg.png'
        self.assertEqual(java_egg.read_bytes(),(rp/'textures/items/cinter_spawn_egg.png').read_bytes())

    def test_storage_pack_and_installed_closure(self):
        import runpy
        root=driver.REPO/'data'; packs=authored_essentials_roots(root, driver.BUILDS); bp=packs['bedrock_status_bridge']; rp=packs['bedrock_terminal_resources']
        load=lambda path: json.loads(path.read_text())
        geometries={g['description']['identifier']:g for g in load(rp/'models/entity/cinter_storage.geo.json')['minecraft:geometry']}
        controllers=load(rp/'render_controllers/cinter_storage.render_controllers.json')['render_controllers']
        animations=load(rp/'animations/cinter_storage.animation.json')['animations']
        for kind,limit,slots in (('collection',4,4),('magazine_rack',63,6)):
            entity=load(bp/f'entities/{kind}_visual.json')['minecraft:entity']
            client=load(rp/f'entity/{kind}_visual.entity.json')['minecraft:client_entity']['description']
            self.assertEqual(entity['description']['identifier'],client['identifier'])
            self.assertEqual(entity['description']['properties']['cinter:contents']['range'],[0,limit])
            self.assertTrue(entity['description']['properties']['cinter:contents']['client_sync'])
            self.assertEqual(entity['components']['minecraft:collision_box'],{'width':0,'height':0})
            geo=geometries[client['geometry']['default']]
            self.assertEqual([bone['name'] for bone in geo['bones']],['body']+[f'slot{i}' for i in range(slots)])
            self.assertEqual(len(controllers[client['render_controllers'][0]]['part_visibility']),slots)
            self.assertTrue(set(client['animations'].values())<=set(animations))
            self.assertTrue((rp/(client['textures']['default']+'.png')).is_file())
        rack=geometries['geometry.cinterforge.magazine_rack']
        self.assertEqual(rack['description']['visible_bounds_offset'],[0,-0.5,0])
        self.assertEqual(animations['animation.cinterforge.storage.rack_anchor']['bones']['body']['position'],[0,-16,0])
        self.assertEqual(animations['animation.cinterforge.storage.orientation']['bones']['body']['rotation'][1],"query.property('cinter:orientation') * 90")
        # The two-block Arcade is the Java-authored librarian workstation,
        # not a new game engine. Keep its native Lectern and reserve a distinct
        # upper cell so Cinter's AI does not target unrelated Lecterns.
        arcade=load(bp/'entities/cinterforge_visual.json')['minecraft:entity']
        client=load(rp/'entity/cinterforge_visual.entity.json')['minecraft:client_entity']['description']
        upper=load(bp/'blocks/cinterforge_upper.json')['minecraft:block']
        self.assertEqual(arcade['description']['identifier'],client['identifier'])
        self.assertTrue(arcade['description']['properties']['cinter:ready']['client_sync'])
        self.assertEqual(arcade['components']['minecraft:collision_box'],{'width':0,'height':0})
        self.assertEqual(upper['description']['identifier'],'cinter:cinterforge_upper')
        self.assertNotIn('menu_category',upper['description'])
        self.assertTrue(upper['components']['minecraft:collision_box'])
        self.assertFalse(upper['components']['minecraft:selection_box'])
        self.assertFalse(upper['components']['minecraft:destructible_by_mining'])
        self.assertFalse(upper['components']['minecraft:destructible_by_explosion'])
        self.assertNotIn('minecraft:behavior.move_to_block',load(bp/'entities/cinter.json')['minecraft:entity']['components'])
        self.assertEqual(load(bp/'items/cinterforge.json')['minecraft:item']['components']['minecraft:block_placer']['block'],'minecraft:lectern')
        java=self.project_data/'java_object_resources/assets/cinterforge'
        cabinet=load(java/'models/object/cinterforge.json')
        cubes=geometries[client['geometry']['default']]['bones'][0]['cubes']
        self.assertEqual(len(cubes),len(cabinet['elements']))
        self.assertEqual(max(c['origin'][1]+c['size'][1] for c in cubes),32)
        self.assertEqual(sum('rotation' in c for c in cubes),sum('rotation' in e for e in cabinet['elements']))
        self.assertEqual(controllers[client['render_controllers'][0]]['part_visibility'],[{'body':"query.property('cinter:ready')"}])
        self.assertTrue(set(client['animations'].values())<=set(animations))
        self.assertTrue((rp/(client['textures']['default']+'.png')).is_file())
        texture=load(rp/'textures/terrain_texture.json')['texture_data']['cinter_arcade_upper']['textures']
        self.assertTrue((rp/(texture+'.png')).is_file())
        self.assertEqual(load(bp/'blocks/magazine_rack.json')['minecraft:block']['description']['identifier'],'cinter:magazine_rack')
        self.assertIn("import './storage.js'",(bp/'scripts/main.js').read_text())
        driver.asset_check(root, authored=True)
        install=runpy.run_path(str(root/'CinterForgeBedrockAccess.py'))['install_world_status_bridge']
        # Real installer, actual authored files, disposable offline filesystem.
        # Not a BDS acceptance test or playable world.
        with tempfile.TemporaryDirectory(dir=os.environ.get('CINTER_TEST_TMPDIR')) as temp:
            server=Path(temp); world=server/'worlds/fixture'; world.mkdir(parents=True)
            existing={'pack_id':'existing','version':[1,0,0]}
            for name in ('world_behavior_packs.json','world_resource_packs.json'):
                (world/name).write_text(json.dumps([existing]))
            for name, source in authored_essentials_sources(root, driver.BUILDS).items():
                destination = server/'deployment'/name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
            install(server,world,server/'deployment'/bp.name)
            for source,dest in ((server/'deployment'/bp.name,server/'behavior_packs/cinterforge-status-bridge'),(server/'deployment'/rp.name,server/'resource_packs/cinterforge-terminal-resources')):
                for member in source.rglob('*'):
                    if member.is_file():
                        self.assertEqual((dest/member.relative_to(source)).read_bytes(),member.read_bytes(),str(member))
            registries=[world/'world_behavior_packs.json',world/'world_resource_packs.json']
            before=[p.read_bytes() for p in registries]
            install(server,world,server/'deployment'/bp.name)
            self.assertEqual([p.read_bytes() for p in registries],before)
            self.assertTrue(all(existing in json.loads(p.read_text()) for p in registries))
            # Actual assembled native scripts, with only the platform event API
            # stubbed. This checks imports, route ordering and console envelopes;
            # it is NOT a real Bedrock launch, forms or world mutation test.
            import subprocess
            if shutil.which('node'):
                harness = server/'JavaScriptFixture'
                shutil.copytree(server/'behavior_packs/cinterforge-status-bridge/scripts', harness/'scripts')
                (harness/'package.json').write_text('{"type":"module"}')
                for module, code in {
                    'server': r"""
export const listeners = new Map();
function events(group) { return new Proxy({}, {get(_, name) {
    return {subscribe(fn) {const key=group+':'+name;
        if(!listeners.has(key)) listeners.set(key, []); listeners.get(key).push(fn);}};
}}); }
export const ScriptEventSource={Server:'server'}, DisplaySlotId={Sidebar:'Sidebar'}, ObjectiveSortOrder={Descending:'Descending'};
const objectives=new Map();let displayed;
const scoreboard={getObjective:id=>objectives.get(id),getObjectiveAtDisplaySlot:()=>displayed?{objective:displayed}:undefined,
addObjective:(id,displayName)=>{const scores=new Map();const obj={id,displayName,scores,setScore:(name,rank)=>scores.set(name,rank),removeParticipant:name=>scores.delete(name)};objectives.set(id,obj);return obj;},
removeObjective:id=>objectives.delete(id),setObjectiveAtDisplaySlot:(slot,options)=>{displayed=options.objective;},clearObjectiveAtDisplaySlot:()=>{displayed=undefined;}};
export const world={scoreboard,beforeEvents:events('before'),afterEvents:events('after'),getAllPlayers:()=>[
    {name:'Tester',location:{x:-2,y:64,z:3},dimension:{id:'minecraft:overworld'},getRotation:()=>({y:90})},
    {get location(){throw Error('disconnected');}}
]};
export const intervals=[];
export const system={beforeEvents:events('systemBefore'),afterEvents:events('systemAfter'),run:fn=>fn(),runInterval(fn,ticks){intervals.push({fn,ticks});},runTimeout(){},clearRun(){}};
export class ItemStack {} export class BlockPermutation {}
export const ItemTypes={get:id=>({id})};
export const GameMode={}, CommandPermissionLevel={Admin:1,Any:0}, CustomCommandParamType={String:0,Integer:1}, CustomCommandStatus={Success:0,Failure:1}, InputPermissionCategory={};
""",
                    'server-ui': r"""
export const formResponses=[]; export const displayed=[]; export const uiManager={closeAllForms(){}};
export class ActionFormData {title(v){this.titleValue=v;return this;} body(v){this.bodyValue=v;return this;} button(v){(this.buttons??=[]).push(v);return this;} async show(){displayed.push(this);return formResponses.shift();}}
export class ModalFormData {title(v){this.titleValue=v;return this;} textField(...v){this.field=v;return this;} async show(){displayed.push(this);return formResponses.shift();}}
"""
                }.items():
                    folder = harness/'node_modules/@minecraft'/module
                    folder.mkdir(parents=True)
                    (folder/'package.json').write_text('{"type":"module","exports":"./index.js"}')
                    (folder/'index.js').write_text(code)
                (harness/'test.mjs').write_text(r"""
import assert from 'node:assert/strict';
import {listeners,world,intervals} from '@minecraft/server';
const logs=[]; console.warn=console.error=(value)=>logs.push(String(value));
await import('./scripts/main.js');
assert.equal(listeners.get('systemAfter:scriptEventReceive').length,1);
const fire=listeners.get('systemAfter:scriptEventReceive')[0];
assert.ok(logs.includes('CINTERFORGE_MC_STATUS_BRIDGE_READY'));
logs.length=0;
const actor={name:'Tester',typeId:'minecraft:player'};
for (const id of ['cinter:npc_ui_show','cinter:terminal_import','cinter:terminal','cinter:atlas_positions','cinter:event','other:test']) {
    fire({id,message:'bad',sourceType:'entity',sourceEntity:actor});
}
assert.equal(logs.length,0,'reserved/foreign events never become shell commands');
fire({id:'cinter:atlas_positions',message:'bad',sourceType:'server'});
assert.equal(logs.length,0);
const token='a'.repeat(32);
fire({id:'cinter:atlas_positions',message:token,sourceType:'server'});
assert.deepEqual(JSON.parse(logs[0].split('CINTERFORGE_ATLAS_PLAYER:')[1]),{token,name:'Tester',dimension:'minecraft:overworld',x:-2,y:64,z:3,yaw:90});
assert.equal(logs[1],'CINTERFORGE_ATLAS_END:'+token);
assert.equal(logs.length,2);
logs.length=0;
fire({id:'cinter:status',message:'ready',sourceType:'server'});
fire({id:'cinter:play',message:'Zork I',sourceEntity:actor});
listeners.get('after:chatSend')[0]({sender:actor,message:'hello'});
const rows=logs.map(line=>JSON.parse(line.split('CINTERFORGE_MC_STATUS:')[1]));
assert.deepEqual(rows,[{type:'status',sender:'World',message:'ready'},{type:'command',sender:'Tester',command:'play Zork I'},{type:'chat',sender:'Tester',message:'hello'}]);
const registry=[];
listeners.get('systemBefore:startup')[0]({customCommandRegistry:{registerCommand(spec,handler){registry.push(spec.name);}}});
assert.deepEqual(registry,['cinter:terminal','cinter:play','cinter:craftmaster','cinter:help']);
const {applyInventoryChanges,inventorySnapshot}=await import('./scripts/Inventory.js');
const counts=new Map([['minecraft:emerald',2],['minecraft:bread',0]]), commands=[];
const player={getComponent:()=>({container:{size:2,getItem(i){const [typeId,amount]=[...counts][i];return {typeId,amount};}}}),runCommand(command){commands.push(command);const [op,_,item,...args]=command.split(' '); counts.set(item,counts.get(item)+(op==='give'?Number(args[0]):-Number(args[1])));}};
const purchase=[{item:'minecraft:bread',before:0,after:1},{item:'minecraft:emerald',before:2,after:1}];
const itemTypes={get:id=>counts.has(id)?{id}:undefined};
applyInventoryChanges(player,purchase,itemTypes);
assert.deepEqual(inventorySnapshot(player),[{slot:0,item:'minecraft:emerald',count:1},{slot:1,item:'minecraft:bread',count:1}]);
assert.deepEqual(commands,['clear @s minecraft:emerald 0 1','give @s minecraft:bread 1']);
assert.throws(()=>applyInventoryChanges(player,purchase,itemTypes),/expected 0, actual 1/);
assert.equal(commands.length,2);
assert.throws(()=>applyInventoryChanges(player,[{item:'minecraft:bread\nstop',before:1,after:2}],itemTypes),/Invalid native inventory binding/);
assert.equal(commands.length,2);
player.runCommand=()=>{throw Error('native failure');};
assert.throws(()=>applyInventoryChanges(player,[{item:'minecraft:bread',before:1,after:2}],itemTypes),/give @s minecraft:bread 1: Error: native failure/);
assert.throws(()=>applyInventoryChanges(player,[{item:'cinter:gold_coin',before:0,after:2}],itemTypes),/Native item is not registered: cinter:gold_coin/);
const {formResponses,displayed}=await import('@minecraft/server-ui');
const {showNpcMenu}=await import('./scripts/npc_ui.js');
const {showActionForm}=await import('./scripts/Forms.js');
const view={schema:'cinterforge.npc-view.v1',story:'example',person:'vendor',title:'Vendor',body:'Welcome\nPage 1 of 2',buttons:[{label:'Buy Popcorn',action:{kind:'buy',item:'popcorn'}},{label:'Talk',action:{kind:'talk'},input:{label:'Say something',placeholder:'Your message',maxLength:160}},{label:'Close',action:null}]};
const dispatched=[];
const send=action=>dispatched.push(action);
formResponses.push({selection:0});
await showNpcMenu(player,view,send);
assert.deepEqual(dispatched,[{story:'example',person:'vendor',kind:'buy',item:'popcorn'}]);
assert.deepEqual(displayed[0].buttons,['Buy Popcorn','Talk','Close']);
formResponses.push({selection:1},{formValues:[' hello ']});
await showNpcMenu(player,view,send);
assert.deepEqual(dispatched[1],{story:'example',person:'vendor',kind:'talk',message:'hello'});
for(const response of [{selection:2},{selection:99},{canceled:true}]) {
 formResponses.push(response);await showNpcMenu(player,view,send);
}
formResponses.push({selection:1},{canceled:true});await showNpcMenu(player,view,send);
assert.equal(dispatched.length,2);
formResponses.push({canceled:true,cancelationReason:'UserBusy'});
await assert.rejects(()=>showActionForm(player,view),/Native form canceled: UserBusy/);
await assert.rejects(()=>showActionForm(player,{...view,buttons:[{label:'bad\nlabel'}]}),/Invalid native form text/);
const {dimensions,panelCells,anchoredPanel}=await import('./scripts/TerminalGeometry.js');
assert.deepEqual(dimensions(),[5,4]);
assert.throws(()=>dimensions(8,4),/dimensions/);
const origin={x:-3,y:-60,z:-8};
for(const [face,dx,dz] of [['south',0,1],['north',0,-1],['east',1,0],['west',-1,0]]) {
 const backing=panelCells(origin,dx,dz,5,4);
 const valid=new Set(backing.map(p=>JSON.stringify(p)));
 const inspect=p=>({valid:valid.has(JSON.stringify(p)),backing:'stone',front:'air'});
 const panel=anchoredPanel(origin,face,5,4,inspect);
 assert.equal(panel.cells.length,20);
 assert.deepEqual(panel.cells[0],{x:origin.x+dx,y:origin.y,z:origin.z+dz});
 assert.throws(()=>anchoredPanel(origin,face,5,4,()=>({valid:false})),/Invalid backing/);
 assert.throws(()=>anchoredPanel(origin,face,5,4,()=>({valid:true})),/exactly/);
}
const {rackProjection,collectionProjection,rackDirection,isShulker}=await import('./scripts/StoragePolicy.js');
assert.deepEqual(rackProjection(63,3),{mask:63,direction:3});
assert.throws(()=>rackProjection(64,3),/occupancy/);
assert.equal(collectionProjection(Array(27).fill('cinter:binder')),4);
assert.equal(collectionProjection(Array(27).fill('minecraft:stone')),0);
assert.throws(()=>collectionProjection([]),/inventory unavailable/);
assert.equal(rackDirection(-90),1);assert.equal(isShulker('minecraft:red_shulker_box'),true);
const {placeAt,placeTransitions}=await import('./scripts/SpatialPolicy.js');
const volumes=[{id:'lobby',min:[-3,-60,-8],max:[1,-60,-4]}];
assert.equal(placeAt({x:-2.1,y:-59.1,z:-4.1},'overworld',volumes,'outside'),'lobby');
assert.equal(placeAt({x:-3.1,y:-60,z:-4},'overworld',volumes,'outside'),'outside');
assert.equal(placeAt(origin,'nether',volumes,'outside'),null);
assert.equal(placeAt(origin,'overworld',[...volumes,{...volumes[0],id:'other'}],'outside'),null);
assert.deepEqual(placeTransitions(false,undefined,'outside'),[{type:'player_join'},{type:'place_enter',place:'outside'}]);
assert.deepEqual(placeTransitions(true,'outside','lobby'),[{type:'place_exit',place:'outside'},{type:'place_enter',place:'lobby'}]);
assert.deepEqual(placeTransitions(true,'lobby','lobby'),[]);
assert.deepEqual(placeTransitions(true,'lobby',null),[{type:'place_exit',place:'lobby'}]);
// Exercise the real application callbacks registered through the generic sensor.
const nonce='b'.repeat(48), wire=(id,payload)=>fire({id:'cinter:npc_ui_'+id,sourceType:'server',message:JSON.stringify({nonce,...payload})});
const receiptToken='c'.repeat(32), receipts=()=>logs.filter(line=>line.startsWith('CINTERFORGE_NPC_COMMAND_RECEIPT:')).map(line=>JSON.parse(line.split('CINTERFORGE_NPC_COMMAND_RECEIPT:')[1]));
logs.length=0;
wire('scoreboard',{_receipt:receiptToken,ScoreboardOperation:'Show',Arguments:{}});
assert.equal(receipts()[0].status,'failed');
wire('config',{_receipt:receiptToken,story:'example',people:[],fallback:'outside'});
wire('people',{_receipt:receiptToken,people:['vendor']});
wire('volumes',{_receipt:receiptToken,volumes});wire('ready',{_receipt:receiptToken,volume_count:volumes.length});
wire('scoreboard',{_receipt:receiptToken,ScoreboardOperation:'SetTitle',Arguments:{Text:'THE LOBBY'}});
wire('scoreboard',{_receipt:receiptToken,ScoreboardOperation:'Show',Arguments:{}});
assert.deepEqual(receipts().map(r=>r.status),['failed','ok','ok','ok','ok','ok','ok']);
assert.equal(world.scoreboard.getObjectiveAtDisplaySlot('Sidebar').objective.displayName,'§r§rTHE LOBBY');
assert.ok(logs.includes('CINTERFORGE_STORY_READY story=example people=1 volumes=1'));
assert.ok(logs.includes('CINTERFORGE_SCOREBOARD_READY story=example'));
const add=world.scoreboard.addObjective;world.scoreboard.addObjective=()=>{throw Error('fixture native render failure');};
wire('scoreboard',{_receipt:receiptToken,ScoreboardOperation:'SetTitle',Arguments:{Text:'Different'}});
assert.equal(receipts().at(-1).status,'failed');world.scoreboard.addObjective=add;

const observed={id:'test-player',name:'Tester',location:{x:-4,y:-60,z:-8},dimension:{id:'minecraft:overworld'}};
logs.length=0;
world.getAllPlayers=()=>[observed];
const scan=intervals.find(row=>row.ticks===10).fn;
// Players already online when configuration completes are picked up by the
// actual periodic native sensor. Walk, do not simulate a dimension change.
scan();scan();
observed.location={...origin};scan();scan();
observed.location={x:-4,y:-60,z:-8};scan();
observed.location={...origin};scan();
observed.dimension={id:'minecraft:nether'};scan();
observed.dimension={id:'minecraft:overworld'};scan();
for(const cb of listeners.get('after:playerLeave'))cb({playerId:observed.id,playerName:observed.name});
const seen=logs.filter(line=>line.startsWith('CINTERFORGE_NPC_REQUEST:')).map(line=>JSON.parse(line.split('CINTERFORGE_NPC_REQUEST:')[1]));
assert.deepEqual(seen.map(row=>[row.type,row.place??null]),[['player_join',null],['place_enter','outside'],['place_enter','lobby'],['place_enter','outside'],['place_enter','lobby'],['place_exit','lobby'],['place_enter','lobby'],['place_exit','lobby'],['player_leave',null]]);
assert.deepEqual(seen.filter(row=>row.type==='place_enter').map(row=>row.position),[[-4,-60,-8],[origin.x,origin.y,origin.z],[-4,-60,-8],[origin.x,origin.y,origin.z],[origin.x,origin.y,origin.z]]);
assert.ok(seen.every(row=>row.nonce===nonce&&row.player==='Tester'));
// Exercise the real live form dispatcher, not only the standalone form helper.
const npcPlayer={id:'live-player',name:'Tester',location:{x:-2,y:-60,z:-8},sendMessage:message=>logs.push(message),dimension:{id:'minecraft:overworld',getEntities:()=>[{getTags:()=>['cinterforge.story_person.vendor']}],getBlock:()=>({typeId:'minecraft:lectern'}),runCommand:command=>logs.push(command)}};
world.getAllPlayers=()=>[npcPlayer];
logs.length=0;
const clickNpc=target=>{const e={player:npcPlayer,target,cancel:false};for(const cb of listeners.get('before:playerInteractWithEntity'))cb(e);return e;};
const target={typeId:'minecraft:villager',id:'vendor-actor',getTags:()=>['cinterforge.story_person.vendor']};
assert.equal(clickNpc(target).cancel,true);
assert.ok(logs.some(line=>line.includes('CINTERFORGE_NPC_CLICK')));
assert.ok(logs.some(line=>line.includes('"kind":"open"')));
const originalNearby=npcPlayer.dimension.getEntities;npcPlayer.dimension.getEntities=()=>[];
clickNpc(target);assert.ok(logs.some(line=>line.includes('Story Person is outside interaction range')));
npcPlayer.dimension.getEntities=originalNearby;
wire('people',{people:['cinter'],_receipt:receiptToken});
assert.equal(clickNpc({typeId:'cinter:cinter',id:'cinter-actor',getTags:()=>[]}).cancel,true);
assert.ok(logs.some(line=>line.includes('Missing authored Story Person tag')));
logs.length=0;
formResponses.push({selection:1},{formValues:[' hello ']});
wire('show',{player:'Tester',ticket:'a'.repeat(32),menu:view});
await new Promise(resolve=>setImmediate(resolve));
const liveRequests=()=>logs.filter(line=>line.startsWith('CINTERFORGE_NPC_REQUEST:')).map(line=>JSON.parse(line.split('CINTERFORGE_NPC_REQUEST:')[1]));
assert.deepEqual(liveRequests().at(-1).action,{kind:'talk',message:'hello'});
assert.equal(liveRequests().at(-1).person,'vendor');
// The next dialog must be admitted after the submitted form closes.
formResponses.push({selection:2});
wire('show',{player:'Tester',ticket:'b'.repeat(32),menu:{...view,body:'Fixture reply'}});
await new Promise(resolve=>setImmediate(resolve));
assert.equal(displayed.at(-1).bodyValue,'Fixture reply');
wire('arcades',{_receipt:receiptToken,arcades:[{id:'workstation',position:[-3,-60,-8],facing:'north'}]});
assert.equal(receipts().at(-1).status,'ok');
world.getDynamicProperty=()=>undefined;
const click={player:npcPlayer,block:{location:{x:-3,y:-60,z:-8},dimension:npcPlayer.dimension,typeId:'minecraft:lectern'},isFirstEvent:true,cancel:false};
for(const cb of listeners.get('before:playerInteractWithBlock'))cb(click);
assert.equal(click.cancel,true);
assert.ok(logs.some(line=>line.startsWith('scriptevent cinter:terminal_arcade_open ')));
// MediaPlayer discovers a physical wall using the operator's feet and facing.
// First mount must use the upper cabinet's exact front cell, then restore the
// player's location and rotation on acknowledgement, including failure.
const mountDim=npcPlayer.dimension;
const beforeMount={x:-2,y:-60,z:-10},beforeRotation={x:12,y:75};
npcPlayer.location={...beforeMount};npcPlayer.getRotation=()=>({...npcPlayer.rotation});npcPlayer.rotation={...beforeRotation};
const teleports=[];npcPlayer.teleport=(p,o)=>{teleports.push([p,o.rotation]);npcPlayer.location={...p};npcPlayer.rotation={...o.rotation};};
npcPlayer.getDynamicProperty=()=>undefined;
let mounted=false;
mountDim.getBlock=p=>{
  if(p.x===-3&&p.z===-8&&p.y===-60)return {typeId:'minecraft:lectern',isAir:false,isLiquid:false};
  if(p.x===-3&&p.z===-8&&p.y===-59)return {typeId:'cinter:cinterforge_upper',isAir:false,isLiquid:false};
  if(mounted&&p.x===-3&&p.z===-9&&p.y===-59)return {typeId:'minecraft:frame',isAir:false,isLiquid:false,permutation:{getState:k=>k==='facing_direction'?2:true}};
  return {typeId:'minecraft:air',isAir:true,isLiquid:false};
};
const properties=new Map();world.getDynamicProperty=k=>properties.get(k);world.setDynamicProperty=(k,v)=>properties.set(k,v);
const arcadeEvent={id:'cinter:terminal_arcade_open',sourceType:'server',message:JSON.stringify({player:'Tester',row:{id:'workstation',position:[-3,-60,-8],facing:'north'}})};
const mountRequest=()=>JSON.parse(logs.findLast(l=>l.startsWith('scriptevent cinter:terminal_place_provider ')).split(' ').slice(2).join(' '));
const mountResult=(q,ok)=>fire({id:'cinter:terminal_display_result',sourceType:'server',message:JSON.stringify({id:q.id,screen:q.screen,ok,reason:ok?'':'fixture materialize failure'})});
fire(arcadeEvent);const firstMount=mountRequest();
assert.deepEqual([firstMount.width,firstMount.height,firstMount.origin,firstMount.dx,firstMount.dz],[1,1,{x:-3,y:-59,z:-9},0,-1]);
assert.deepEqual(npcPlayer.location,{x:-2.5,y:-58.95,z:-8.5});assert.deepEqual(npcPlayer.rotation,{x:0,y:0});
mountResult(firstMount,false);assert.deepEqual(npcPlayer.location,beforeMount);assert.deepEqual(npcPlayer.rotation,beforeRotation);
assert.equal(teleports.length,2);
fire(arcadeEvent);const secondMount=mountRequest();mounted=true;mountResult(secondMount,true);
assert.deepEqual(npcPlayer.location,beforeMount);assert.deepEqual(npcPlayer.rotation,beforeRotation);assert.equal(teleports.length,4);
assert.ok(logs.some(l=>l.startsWith('scriptevent cinter:terminal_open_provider ')));
// Clicking an installed cabinet releases and reacquires focus without moving.
fire(arcadeEvent);fire(arcadeEvent);assert.equal(teleports.length,4);
// Native mount request replaces the old form path. The provider reports the
// authorized screen binding after mounting; a forged player event is ignored.
const screen='cinter_'+'1'.repeat(32);
const native=(kind,extra={})=>fire({id:'cinter:npc_ui_arcade_native',sourceType:'server',message:JSON.stringify({kind,player:'Tester',object:'workstation',screen,...extra})});
native('arcade_open');assert.equal(liveRequests().at(-1).kind,'arcade_open');
assert.equal(liveRequests().at(-1).object,'workstation');
native('arcade_chat',{command:'play zork1'});assert.equal(liveRequests().at(-1).kind,'arcade_chat');
assert.equal(liveRequests().at(-1).command,'play zork1');
native('arcade_close');assert.equal(liveRequests().at(-1).kind,'arcade_close');
console.log('Assembled Bedrock imports, native transport, forms, inventory and portable geometry/storage/spatial policies PASS');
""")
                result = subprocess.run(['node', str(harness/'test.mjs')], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                print(result.stdout.strip())

    def test_mixed_essentials_manifest_dependencies_rejected_before_install(self):
        import shutil
        from data.CinterForgeBedrockAccess import (install_world_status_bridge,
                                                  validate_essentials_dependencies)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / 'data'
            for name, source in authored_essentials_sources(driver.REPO/'data', driver.BUILDS).items():
                target = data / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            validate_essentials_dependencies(data)
            resource = data / 'bedrock_terminal_resources/manifest.json'
            original = resource.read_bytes()
            changed = json.loads(original)
            changed['header']['version'] = [1, 0, 12]
            resource.write_text(json.dumps(changed))
            with self.assertRaisesRegex(RuntimeError, r'pack dependency mismatch:.*1, 0, 15.*1, 0, 12'):
                validate_essentials_dependencies(data)
            with self.assertRaisesRegex(RuntimeError, 'pack dependency mismatch'):
                driver.asset_check(data)
            world = root / 'worlds/fixture'; world.mkdir(parents=True)
            with self.assertRaisesRegex(RuntimeError, 'pack dependency mismatch'):
                install_world_status_bridge(root, world, data / 'bedrock_status_bridge')
            self.assertEqual(list(world.iterdir()), [])
            self.assertFalse((root / 'behavior_packs').exists())
            self.assertFalse((root / 'resource_packs').exists())
            resource.write_bytes(original)
            validate_essentials_dependencies(data)

    def test_converted_terminal_seed_manifest(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            row={'size':'xl','x':-2,'y':64,'z':16,'dx':0,'dz':1}
            path=root/'cinterforge-terminal-import-0.json'
            path.write_text(json.dumps([row,row]))
            records=driver.converted_terminal_seeds(root)
            self.assertEqual(len(records),1)
            self.assertEqual(records[0]['dimension'],'minecraft:overworld')
            self.assertEqual(len(records[0]['key']),32)
            self.assertEqual(records,driver.converted_terminal_seeds(root))
            manager=Mock();driver.register_converted_terminals(manager,records)
            command=manager.console_command.call_args.args[0]
            self.assertTrue(command.startswith('scriptevent cinter:terminal_import '))
            self.assertEqual(json.loads(command.split(' ',2)[2]),records[0])
            path.write_text(json.dumps([{**row,'dx':1}]))
            with self.assertRaises(RuntimeError):driver.converted_terminal_seeds(root)

    def test_java_op_management_http_route(self):
        # Exercise the real HTTP handler and action dispatch; the captured
        # console stream is not evidence of native Minecraft permissions.
        import urllib.request
        import urllib.error
        from unittest.mock import Mock
        from data.preview import TestPreview
        manager = Mock()
        manager._world_settings.return_value = {'management_selected': 'test-world'}
        control = driver.CraftMasterManagement('mac', None, None, manager)
        control.java_key = 'test-world'
        control.java = Mock()
        control.java.stdin = io.BytesIO()
        with patch.object(control, 'java_status', return_value='running'), patch.object(control, 'inventory', return_value={}):
            with TestPreview(Path(os.environ['CINTER_CRAFTMASTER_SAVES_ROOT']), 'NoAtlas', 'NoAtlas',
                             browser=False, hosted=True, management=control) as viewer:
                def request(player, origin=None):
                    return urllib.request.Request(viewer.url + 'api/craftmaster/manage/java-op',
                        data=json.dumps({'player': player}).encode(),
                        headers={'Content-Type': 'application/json', 'Origin': origin or viewer.url.rstrip('/')})
                with urllib.request.urlopen(request('Tester'), timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn('submitted for Tester', json.load(response)['message'])
                self.assertEqual(control.java.stdin.getvalue(), b'op Tester\n')
                for player, origin, status in (('@a', None, 409), ('Tester', 'https://invalid.example', 403)):
                    with self.assertRaises(urllib.error.HTTPError) as raised:
                        urllib.request.urlopen(request(player, origin), timeout=5)
                    self.assertEqual(raised.exception.code, status)
                self.assertEqual(control.java.stdin.getvalue(), b'op Tester\n')

    def test_native_saves_paths_are_platform_specific(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'
            roaming = Path(temp) / 'roaming'
            with patch.dict(os.environ, {'APPDATA': str(roaming)}, clear=True), patch.object(Path, 'home', return_value=home):
                for system, expected in (
                        ('Darwin', home / 'Library/Application Support/minecraft/saves'),
                        ('Windows', roaming / '.minecraft/saves'),
                        ('Linux', home / '.minecraft/saves')):
                    with patch.object(m.platform, 'system', return_value=system):
                        self.assertEqual(m.java_saves_root(), expected.resolve())
                        self.assertEqual(m.data_root(), expected.resolve() / 'CinterForge/ReferenceData')

    def test_compiler_reference_mount_does_not_replace_native_saves(self):
        with tempfile.TemporaryDirectory() as temp:
            shared = Path(temp) / 'reference'
            shared.mkdir()
            guest_home = Path(temp) / 'guest'
            with patch.dict(os.environ, {
                'CINTER_CRAFTMASTER_REFERENCE_ROOT': str(shared),
                'CINTER_CRAFTMASTER_DATA_OFFLINE': '1',
            }, clear=True), patch.object(Path, 'home', return_value=guest_home), patch.object(m.platform, 'system', return_value='Linux'):
                self.assertEqual(m.data_root(), shared.resolve())
                self.assertEqual(m.java_saves_root(), guest_home / '.minecraft/saves')
                self.assertEqual(driver.build_runtime_data('win'), shared / 'Runtime/win/data')
                self.assertEqual(driver.acceptance_root('linux'),
                                 guest_home / '.minecraft/saves/CinterForge/Acceptance/linux')
                for args in (['setup', 'worlds'], ['worlds'], ['publish', 'world'],
                             ['test', 'linux'], ['preview', 'Candlewood']):
                    with self.assertRaisesRegex(RuntimeError, 'native Minecraft host'):
                        driver.dispatch(args)
                os.environ.pop('CINTER_CRAFTMASTER_DATA_OFFLINE')
                with self.assertRaisesRegex(RuntimeError, 'offline'):
                    m.data_root()

    def test_no_saves_or_reference_data_under_builds(self):
        with tempfile.TemporaryDirectory() as temp:
            builds = Path(temp) / 'Builds'
            synthetic = builds / 'CFTVM/U/home/.minecraft/saves'
            synthetic.mkdir(parents=True)
            with patch.dict(os.environ, {
                'CINTER_BUILDS_ROOT': str(builds),
                'CINTER_CRAFTMASTER_SAVES_ROOT': str(synthetic),
            }, clear=True):
                with self.assertRaisesRegex(RuntimeError, 'inside Builds'):
                    m.java_saves_root()
                with self.assertRaisesRegex(RuntimeError, 'inside Builds'):
                    m.data_root()
                os.environ['CINTER_CRAFTMASTER_REFERENCE_ROOT'] = str(synthetic)
                os.environ['CINTER_CRAFTMASTER_DATA_OFFLINE'] = '1'
                with self.assertRaisesRegex(RuntimeError, 'inside Builds'):
                    m.data_root()

    def test_full_registry_validation_and_corrupt_state_rejection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            reports = root / 'datagen/reports'
            blocks = {'minecraft:fixture': {'properties': {'axis': ['x','y']}, 'states': [
                {'id': 1, 'properties': {'axis':'x'}, 'default':True},
                {'id': 2, 'properties': {'axis':'y'}}]}}
            regs = {'minecraft:block':{'entries':{'minecraft:fixture':{}}},
                    'minecraft:entity_type':{'entries':{'minecraft:fixture':{}}},
                    'minecraft:block_entity_type':{'entries':{'minecraft:fixture':{}}}}
            m.json_write(reports/'blocks.json', blocks)
            m.json_write(reports/'registries.json', regs)
            self.assertEqual(m.read_reports(root)[0], blocks)
            blocks['minecraft:fixture']['states'][1]['properties']['axis']='z'
            m.json_write(reports/'blocks.json', blocks)
            with self.assertRaisesRegex(RuntimeError,'Invalid state properties'):
                m.read_reports(root)

    def test_versioned_datagen_receipt_rejects_changed_reports_and_server(self):
        # A small local fixture exercises cache integrity, not Minecraft parity.
        builds = Path('/unused-builds')
        root = m.java_root(builds)
        reports = root / 'datagen/reports'
        jar = root / f'minecraft_server_{m.JAVA_VERSION}.jar'
        root.mkdir(parents=True)
        jar.write_bytes(b'verified-server-fixture')
        server_hash = m.digest(jar, 'sha1')
        metadata = root / 'version.json'
        m.json_write(metadata, {'id': m.JAVA_VERSION,
                               'downloads': {'server': {'sha1': server_hash}}})
        blocks = {'minecraft:fixture': {'states': [{'id': 0, 'default': True}]}}
        regs = {'minecraft:block': {'entries': {'minecraft:fixture': {}}},
                'minecraft:entity_type': {'entries': {'minecraft:fixture': {}}},
                'minecraft:block_entity_type': {'entries': {'minecraft:fixture': {}}}}
        m.json_write(reports / 'blocks.json', blocks)
        m.json_write(reports / 'registries.json', regs)
        with patch.object(m, 'VERSION_SHA1', m.digest(metadata, 'sha1')), \
             patch.object(m, 'SERVER_SHA1', server_hash):
            with self.assertRaisesRegex(RuntimeError, 'missing or invalid'):
                m.verify_java(builds)
            receipt = {'version': m.JAVA_VERSION, 'server_sha1': m.SERVER_SHA1,
                       'metadata_sha1': m.VERSION_SHA1, 'reports': m._report_hashes(root)}
            m.json_write(root / 'Datagen.json', receipt)
            self.assertEqual(m.verify_java(builds)['states'], 1)
            receipt['version'] = '26.2'
            m.json_write(root / 'Datagen.json', receipt)
            with self.assertRaisesRegex(RuntimeError, 'datagen receipt mismatch'):
                m.verify_java(builds)
            receipt['version'] = m.JAVA_VERSION
            m.json_write(root / 'Datagen.json', receipt)
            blocks['minecraft:fixture']['states'][0]['id'] = 2
            m.json_write(reports / 'blocks.json', blocks)
            with self.assertRaisesRegex(RuntimeError, 'datagen receipt mismatch'):
                m.verify_java(builds)
            jar.write_bytes(b'wrong-server')
            with self.assertRaisesRegex(RuntimeError, 'JAR checksum mismatch'):
                m.verify_java(builds)

    def test_reference_closure_and_draft_is_not_runtime_overlay(self):
        with tempfile.TemporaryDirectory() as temp:
            builds = Path(temp) / 'Builds'
            authored = driver.REPO / 'data'
            doc = m.setup_references(builds, print)
            self.assertEqual(m.setup_references(builds, print, offline=True), doc)
            draft = m.data_root() / 'DraftMappings/ResourcesNew.json'
            m.json_write(draft, {'blocks': [{'minecraft_id': 'minecraft:fixture'}]})
            m.compiled_overlay(authored, print, write=True)
            destination = m.data_root() / 'TestRuntime'
            actual_sources = m.authored_runtime_sources
            # The reference-cache fixture deliberately uses a distinct temporary
            # Builds root, while Story inputs remain the real authoring fixture.
            with patch.object(m, 'authored_runtime_sources', wraps=lambda root, names, _builds: actual_sources(root, names)):
                sealed=m.stage_build_resources(builds, authored, destination, driver.DATA)
            self.assertTrue((destination / 'ResourcesNew.json').is_file())
            self.assertNotEqual(m.digest(draft), m.digest(destination / 'ResourcesNew.json'))
            self.assertEqual({p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file()}, set(m.authored_runtime_sources(authored, driver.DATA)) | set(m.REFERENCE_NAMES) | {'ResourcesNew.json'})
            self.assertEqual({p.relative_to(destination).as_posix(): m.digest(p) for p in destination.rglob('*') if p.is_file()},
                             sealed)
            self.assertFalse(builds.exists())
            (m.reference_root(builds) / m.REFERENCE_NAMES[0]).write_text('invalid')
            with self.assertRaisesRegex(RuntimeError, 'not provisioned'):
                m.setup_references(builds, print, offline=True)

    def test_stable_java_patch_setup_verifies_and_persists_selection(self):
        previous = m._java_pin()
        self.addCleanup(m._select_java_pin, previous)
        builds = Path('/unused-builds')
        logs = []
        datagen_calls = []
        downloads = []

        def datagen(command, *, cwd, stage):
            datagen_calls.append(command)
            reports = cwd / 'datagen/reports'
            m.json_write(reports / 'blocks.json', {'minecraft:fixture': {
                'states': [{'id': 0, 'default': True}]}})
            m.json_write(reports / 'registries.json', {
                'minecraft:block': {'entries': {'minecraft:fixture': {}}},
                'minecraft:entity_type': {'entries': {'minecraft:fixture': {}}},
                'minecraft:block_entity_type': {'entries': {'minecraft:fixture': {}}}})

        def acquire(server, revision, *, invalid=False, corrupt=False):
            server_hash = m.hashlib.sha1(server).hexdigest()
            server_url = f'https://piston-data.mojang.com/v1/objects/{server_hash}/server.jar'
            metadata = json.dumps({
                'id': '26.4.1', 'type': 'release', 'javaVersion': {'majorVersion': 26 if invalid else 25},
                'downloads': {'server': {'sha1': server_hash, 'url': server_url}},
                'releaseTime': revision,
            }).encode()
            metadata_hash = m.hashlib.sha1(metadata).hexdigest()
            metadata_url = f'https://piston-meta.mojang.com/v1/packages/{metadata_hash}/26.4.1.json'
            manifest = {'latest': {'release': '26.4.1', 'snapshot': '26.5-snapshot-1'},
                        'versions': [{'id': '26.4.1', 'type': 'release',
                                      'url': metadata_url, 'sha1': metadata_hash}]}
            responses = {m.JAVA_RELEASE_MANIFEST: json.dumps(manifest).encode(),
                         metadata_url: b'corrupt metadata' if corrupt else metadata,
                         server_url: server}

            def fetch(request, **kwargs):
                url = request.full_url
                downloads.append(url)
                return io.BytesIO(responses[url])

            with (patch.object(m.urllib.request, 'urlopen', side_effect=fetch),
                  patch.object(m, 'java_command', return_value='java')):
                return m.setup_java(builds, logs.append, datagen)

        server = b'official server fixture'
        result = acquire(server, 'initial')
        self.assertEqual(result['version'], '26.4.1')
        selected = m._java_pin()
        self.assertEqual(m.json_read(m.java_release_path()), selected)
        root = m.java_root(builds)
        jar = root / 'minecraft_server_26.4.1.jar'
        self.assertEqual(m.digest(jar, 'sha1'), selected['server_sha1'])
        self.assertEqual(len(datagen_calls), 1)
        jar_mtime = jar.stat().st_mtime_ns
        reports = {name: (root / 'datagen/reports' / name).stat().st_mtime_ns for name in m.REPORT_NAMES}

        # Mojang can revise release metadata without changing the server.
        # Reproduce the exact same-version rejection from the real Setup log.
        downloads.clear()
        refreshed = acquire(server, 'metadata revision')
        revised = m._java_pin()
        self.assertEqual(refreshed, result)
        self.assertNotEqual(revised['metadata_sha1'], selected['metadata_sha1'])
        self.assertEqual(revised['server_sha1'], selected['server_sha1'])
        self.assertEqual(downloads, [m.JAVA_RELEASE_MANIFEST, revised['metadata_url']])
        self.assertEqual(len(datagen_calls), 1)
        self.assertEqual(jar.stat().st_mtime_ns, jar_mtime)
        self.assertEqual({name: (root / 'datagen/reports' / name).stat().st_mtime_ns for name in m.REPORT_NAMES}, reports)
        self.assertEqual(m.json_read(m.java_release_path()), revised)
        self.assertEqual(m.json_read(root / 'Datagen.json')['metadata_sha1'], revised['metadata_sha1'])
        self.assertTrue(any('verified server and datagen reports reused' in line for line in logs))

        # Invalid official metadata or a corrupt response cannot replace the
        # existing metadata or selection, and must leave no failed candidate.
        for invalid, corrupt, message in ((True, False, 'different JDK'),
                                          (False, True, 'Download integrity failure')):
            with self.subTest(invalid=invalid, corrupt=corrupt):
                with self.assertRaisesRegex(RuntimeError, message):
                    acquire(server, 'invalid revision', invalid=invalid, corrupt=corrupt)
                self.assertEqual(m._java_pin(), revised)
                self.assertEqual(m.json_read(m.java_release_path()), revised)
                self.assertEqual(m.verify_java(builds), refreshed)
                self.assertEqual(list(root.glob('version.json-*')), [])
        self.assertEqual(len(datagen_calls), 1)

        # A verified server reissue is a real data input change, not a
        # metadata-only update. Rebuild through the same owner acquisition.
        downloads.clear()
        result = acquire(b'official revised server fixture', 'server revision')
        reissued = m._java_pin()
        self.assertNotEqual(reissued['server_sha1'], revised['server_sha1'])
        self.assertEqual(len(datagen_calls), 2)
        self.assertEqual(m.digest(jar, 'sha1'), reissued['server_sha1'])
        self.assertEqual(m.json_read(m.java_release_path()), reissued)
        self.assertEqual(m.verify_java(builds), result)
        self.assertEqual(downloads, [m.JAVA_RELEASE_MANIFEST, reissued['metadata_url'],
                         f"https://piston-data.mojang.com/v1/objects/{reissued['server_sha1']}/server.jar"])

        # A separate Build/Stage process resolves the persisted pin without HTTP.
        m._select_java_pin(previous)
        with patch.object(m.urllib.request, 'urlopen', side_effect=AssertionError('offline network')):
            m._load_java_pin()
            self.assertEqual(m._java_pin(), reissued)
            self.assertEqual(m.setup_java(builds, lambda _: None, datagen, offline=True), result)

    def test_java_owner_provider_uses_explicit_native_reference_root(self):
        from data import CinterForgeJava as owner
        selected = dict(m._java_pin(), version='26.4.1', metadata_sha1='1'*40,
                        metadata_url='https://piston-meta.mojang.com/v1/packages/'+'1'*40+'/26.4.1.json',
                        server_sha1='2'*40)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = root/'ActualSaves/CinterForge/ReferenceData'
            m.json_write(reference/'Java/JavaRelease.json', selected)
            # The host process can have a synthetic HOME or saves override.
            with patch.dict(os.environ, {'HOME': str(root/'SyntheticHome'),
                                         'CINTER_CRAFTMASTER_SAVES_ROOT': str(root/'WrongSaves')}):
                cm = owner.provider(driver.REPO/'lifecycle', staged=False, reference_root=reference)
                self.assertEqual(cm._java_pin(), selected)
                self.assertEqual(cm.java_root(None), reference/'Java/26.4.1')

    def test_java_patch_setup_failure_keeps_previous_selection(self):
        previous = m._java_pin()
        self.addCleanup(m._select_java_pin, previous)
        selected = dict(previous, version='26.4.1', metadata_sha1='1'*40,
                        metadata_url='https://piston-meta.mojang.com/v1/packages/'+'1'*40+'/26.4.1.json',
                        server_sha1='2'*40)
        m.json_write(m.java_release_path(), previous)
        with (patch.object(m, 'discover_java_release', return_value=selected),
              patch.object(m, '_setup_selected_java', side_effect=RuntimeError('datagen failed'))):
            with self.assertRaisesRegex(RuntimeError, 'datagen failed'):
                m.setup_java(Path('/unused-builds'), lambda _: None, None)
        self.assertEqual(m._java_pin(), previous)
        self.assertEqual(m.json_read(m.java_release_path()), previous)

    def test_java_discovery_rejects_snapshots_new_release_train_and_downgrade(self):
        for version, kind, message in (
                ('26.4.1-rc-4', 'snapshot', 'Not a stable'),
                ('26.5', 'release', 'compatibility review'),
                ('26.3', 'release', 'refusing downgrade'),
                ('26.4.1', 'snapshot', 'one stable version')):
            with self.subTest(version=version, kind=kind):
                manifest = {'latest': {'release': version}, 'versions': [{'id': version, 'type': kind}]}
                with (patch.object(m.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(manifest).encode())),
                      patch.object(m, '_download') as download):
                    with self.assertRaisesRegex(RuntimeError, message):
                        m.discover_java_release(Path('/unused-builds'), lambda _: None)
                    download.assert_not_called()

    def test_java_current_release_ignores_snapshot_without_downloading(self):
        pin = m._java_pin()
        manifest = {'latest': {'release': pin['version'], 'snapshot': '26.4.1-rc-4'},
                    'versions': [{'id': pin['version'], 'type': 'release',
                                  'sha1': pin['metadata_sha1'], 'url': pin['metadata_url']}]}
        with (patch.object(m.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(manifest).encode())),
              patch.object(m, '_download') as download):
            self.assertEqual(m.discover_java_release(Path('/unused-builds'), lambda _: None), pin)
            download.assert_not_called()

    def test_developer_server_jar_cache_only_never_downloads(self):
        from data import CinterForgeJava as owner
        root = m.data_root() / 'TestServer'
        cached = m.data_root() / 'owner.jar'
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(b'verified server')
        with (patch.object(m, 'SERVER_SHA1', m.digest(cached, 'sha1')),
              patch.object(m, '_download') as download):
            target = owner.server_jar(root, m, acquire=True, cached=cached, cache_only=True)
            self.assertEqual(target.read_bytes(), cached.read_bytes())
            target.write_bytes(b'corrupt')
            cached.unlink()
            with self.assertRaisesRegex(RuntimeError, 'Verified local Minecraft Java'):
                owner.server_jar(root, m, acquire=True, cached=cached, cache_only=True)
            download.assert_not_called()

    def test_offline_setup_never_downloads(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(m,'_download') as download:
            with self.assertRaisesRegex(RuntimeError,'missing or invalid'):
                m.setup_java(Path(temp),print,lambda *a,**kw:None,offline=True)
            download.assert_not_called()

    def test_real_recovered_mappings_preserve_current_indices_and_rules(self):
        authored = driver.REPO / 'data'
        # Exercise the actual Setup mapping input closure, including ZIP filename encoding.
        inputs = m.recovered_inputs(authored)
        self.assertEqual(set(inputs), set(m.json_read(authored / 'mappings/Recovery.json')['files']))
        source = authored / 'mappings/RecoveredResources.json'
        original = m.json_read(source)['blocks']
        restored, report = m.recovered_overlay(authored, source)
        base = {b['minecraft_id']: b for b in m.json_read(authored / 'Resources.json')['blocks']}
        expected = {b['minecraft_id']: b for b in original}
        actual = {b['minecraft_id']: b for b in restored['blocks']}
        self.assertEqual(set(actual), set(expected))
        self.assertEqual(report['unique_mapping_ids'], 1514)
        self.assertEqual(report['base_ids'], 1168)
        for key, block in actual.items():
            self.assertEqual(block['export'], expected[key]['export'])
            self.assertEqual(block['bedrock_id'], expected[key]['bedrock_id'])
            self.assertEqual(block.get('blockindex'), base.get(key, {}).get('blockindex'))
            self.assertNotIn('color', block)
        self.assertEqual(actual['minecraft:nether_portal']['bedrock_id'], 'minecraft:portal')
        self.assertTrue(actual['minecraft:oak_door']['export']['state_rules'])
        for name in ('chest','trapped_chest','lectern','chiseled_bookshelf'):
            export=actual['minecraft:'+name]['export']
            rule=next(r for r in export['state_rules'] if r.get('java_state')=='facing')
            self.assertEqual(set(rule['value_map']),{'north','south','east','west'})
            if name=='chiseled_bookshelf':
                self.assertEqual(rule['value_map'],{'south':'0','west':'1','north':'2','east':'3'})
                self.assertEqual(export['defaults']['books_stored'],'0')
            else:
                self.assertEqual(rule['bedrock_state'],'minecraft:cardinal_direction')
                self.assertEqual(rule['value_map'],{v:v for v in ('north','south','east','west')})
        path = m.compiled_overlay(authored, print, write=True)
        self.assertEqual(m.compiled_overlay(authored, print), path)
        path.write_text('{}')
        with self.assertRaisesRegex(RuntimeError, 'stale'):
            m.compiled_overlay(authored, print)

    def test_recovered_block_state_corrections(self):
        authored = driver.REPO / 'data'
        restored, _ = m.recovered_overlay(authored, authored / 'mappings/RecoveredResources.json')
        blocks = {b['minecraft_id']: b for b in restored['blocks']}
        def mapping(name, prop, target):
            rules = blocks['minecraft:'+name]['export']['state_rules']
            return next(r['value_map'] for r in rules
                        if r.get('java_state') == prop and r.get('bedrock_state') == target)
        for name, prop, target in (('water','level','liquid_depth'),('lava','level','liquid_depth'),
                                   ('redstone_wire','power','redstone_signal'),
                                   ('light_weighted_pressure_plate','power','redstone_signal'),
                                   ('heavy_weighted_pressure_plate','power','redstone_signal'),
                                   ('oak_sign','rotation','ground_sign_direction')):
            self.assertEqual(mapping(name,prop,target), {str(i):str(i) for i in range(16)})
        self.assertEqual(mapping('piston','facing','facing_direction'),
                         {'north':'3','south':'2','east':'4','west':'5','up':'1','down':'0'})
        self.assertEqual(mapping('oak_wall_sign','facing','facing_direction'),
                         {'north':'2','south':'3','east':'5','west':'4'})
        self.assertEqual(mapping('snow','layers','height'), {str(i):str(i-1) for i in range(1,9)})
        self.assertEqual(mapping('red_candle','candles','candles'), {str(i):str(i-1) for i in range(1,5)})
        self.assertEqual(mapping('bamboo','age','bamboo_stalk_thickness'), {'0':'thin','1':'thick'})
        self.assertEqual(mapping('bamboo','stage','age_bit'), {'0':'false','1':'true'})
        self.assertEqual(mapping('hopper','enabled','toggle_bit'), {'false':'true','true':'false'})
        for name in ('furnace','blast_furnace','smoker'):
            rules = blocks['minecraft:'+name]['export']['state_rules']
            self.assertIn({'when':{'java_state':'lit','equals':'true'},'bedrock_id':'minecraft:lit_'+name},rules)
        for block in blocks.values():
            self.assertFalse(any('bedrock_id_template' in r for r in block['export'].get('state_rules',[])))
        light = blocks['minecraft:light']['export']['state_rules']
        self.assertEqual({r['when']['equals']:r['bedrock_id'] for r in light},
                         {str(i):'minecraft:light_block_'+str(i) for i in range(16)})
        for name in ('light_weighted_pressure_plate','light_blue_carpet','light_gray_carpet',
                     'light_blue_candle','light_gray_candle','light_blue_candle_cake','light_gray_candle_cake'):
            self.assertEqual(blocks['minecraft:'+name]['bedrock_id'],'minecraft:'+name)

    def test_block_state_coverage_reports_missing_values_and_rules(self):
        # Small registry-shaped fixture checks reporting, not native conversion.
        blocks = {'minecraft:test': {'properties': {'level':['0','1','2','3'],
                  'waterlogged':['false','true']},'states':[{}]*8},
                  'minecraft:missing': {'states':[{}]},
                  'minecraft:chiseled_bookshelf': {'properties': {'slot_0_occupied':['false','true']},'states':[{},{}]}}
        overlay = {'blocks': [{'minecraft_id':'minecraft:test','bedrock_id':'minecraft:base',
            'export': {'defaults':{'count':'0'},'allowed_bedrock_states':[{'name':'count','valid_values':'0 - 2'}],
                       'state_rules':[{'java_state':'level','bedrock_state':'count','value_map':{'0':'0','1':'9'}},
                                      {'when':{'java_state':'level','equals':'2'},'bedrock_id':'minecraft:variant'},
                                      {'when':{'java_state':'level','equals':'*'},'bedrock_id_template':'minecraft:light_block_{level}'}]}},
            {'minecraft_id':'minecraft:chiseled_bookshelf','bedrock_id':'minecraft:chiseled_bookshelf','export':{}}]}
        report = m.reference_state_coverage(blocks,overlay,{'minecraft:base','minecraft:chiseled_bookshelf'})
        row = report['blocks']['minecraft:test']
        self.assertEqual(row['properties']['level']['rule_accounted'],['0','2'])
        self.assertEqual(row['properties']['level']['unaccounted'],['1','3'])
        self.assertEqual(row['ignored_rule_indices'],[2])
        self.assertEqual(row['rule_domain_mismatches'][0]['invalid_target_values'],{'count':'9'})
        self.assertEqual(row['targets_not_in_recovered_inventory'],['minecraft:variant'])
        self.assertEqual(row['properties']['waterlogged']['native_special'],['false','true'])
        self.assertEqual(row['properties']['waterlogged']['unaccounted'],[])
        self.assertEqual(report['totals']['missing_mapping_ids'],1)
        self.assertEqual(report['totals']['native_special_values'],4)
        self.assertEqual(report['totals']['property_values'],8)
        self.assertEqual(report['totals']['unaccounted_values'],2)

    def test_java_eula_explicit_consent_and_persistent_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / 'Server/Java'
            receipt = root / 'eula-acceptance.json'
            with self.assertRaisesRegex(RuntimeError, 'not accepted'):
                m.require_java_eula(root, interactive=True, input_fn=lambda _: 'no')
            self.assertFalse(receipt.exists())
            with self.assertRaisesRegex(RuntimeError, 'interactive terminal'):
                m.require_java_eula(root, interactive=False)
            self.assertFalse(receipt.exists())
            m.require_java_eula(root, interactive=True, input_fn=lambda _: 'accept')
            self.assertTrue(m.java_eula_accepted(root))
            doc = m.json_read(receipt)
            self.assertEqual(doc['eula'], m.JAVA_EULA_URL)
            self.assertEqual(doc['privacy'], m.JAVA_PRIVACY_URL)
            with patch('builtins.input', side_effect=AssertionError('must not prompt again')):
                m.require_java_eula(root, interactive=False)
                m.require_java_eula(root, interactive=True)
            self.assertEqual(m.json_read(receipt), doc)
            doc['accepted'] = 'true'
            m.json_write(receipt, doc)
            self.assertFalse(m.java_eula_accepted(root))
            with self.assertRaisesRegex(RuntimeError, 'interactive terminal'):
                m.require_java_eula(root, interactive=False)
            receipt.write_text('[]')
            self.assertFalse(m.java_eula_accepted(root))

    def test_mac_setup_decline_blocks_runtime_acquisition(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with patch.object(driver, 'ROOT', root), patch.object(driver, 'native_target', return_value='mac'), \
                    patch.object(driver, 'asset_check'), patch.object(m.sys.stdin, 'isatty', return_value=True), \
                    patch('builtins.input', return_value='decline'), patch.object(m, 'setup_mac_jdk') as jdk, \
                    patch.object(m, 'setup_data') as data:
                with self.assertRaisesRegex(RuntimeError, 'not accepted'):
                    driver.setup('mac')
                jdk.assert_not_called()
                data.assert_not_called()
                self.assertFalse((root / 'Server/Java/eula-acceptance.json').exists())

    def test_leveldb_setup_clones_once_and_preserves_existing_checkout(self):
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            repo = root / 'craftmaster'
            repo.mkdir()
            upstream = root / 'upstream'
            upstream.mkdir()
            (upstream / 'include/leveldb').mkdir(parents=True)
            (upstream / 'CMakeLists.txt').write_text('# test fixture only')
            (upstream / 'include/leveldb/db.h').write_text('// test fixture only')
            subprocess.run(['git', 'init', '-q', str(upstream)], check=True)
            subprocess.run(['git', '-C', str(upstream), 'add', '.'], check=True)
            subprocess.run(['git', '-C', str(upstream), '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture'], check=True)
            with patch.object(driver, 'REPO', repo), patch.object(driver, 'LEVELDB_REMOTE', str(upstream)), \
                    patch.dict(driver.os.environ, {'CINTER_LEVELDB_SOURCE': '', 'CINTER_CRAFTMASTER_DATA_OFFLINE': '0'}):
                with self.assertRaisesRegex(RuntimeError, 'Run online CraftMaster Setup'):
                    driver.leveldb_source()
                with patch.dict(driver.os.environ, {'CINTER_CRAFTMASTER_DATA_OFFLINE': '1'}):
                    with self.assertRaisesRegex(RuntimeError, 'Run online CraftMaster Setup'):
                        driver.leveldb_source(acquire=True)
                target = driver.leveldb_source(acquire=True)
                self.assertEqual(target, root / 'cinterforge-leveldb')
                header = target / 'include/leveldb/db.h'
                header.write_text('// local edit')
                with patch.object(driver, 'run_command', side_effect=AssertionError('must not clone or pull')):
                    self.assertEqual(driver.leveldb_source(acquire=True), target)
                    self.assertEqual(header.read_text(), '// local edit')
                    header.unlink()
                    with self.assertRaisesRegex(RuntimeError, 'Incomplete LevelDB'):
                        driver.leveldb_source(acquire=True)
                self.assertFalse(list(root.glob('CraftMaster-LevelDB-*')))

    def test_mac_jdk_pin_and_platform_boundary(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(m.platform, 'system', return_value='Darwin'), patch.object(m.platform, 'machine', return_value='arm64'):
                dest, name, pin = m.mac_jdk_paths(root)
                self.assertTrue(dest.is_relative_to(root / 'Toolchains/Java/mac'))
                self.assertIn('aarch64_mac', name)
                self.assertEqual(len(pin), 64)
                with patch.object(m, '_download') as download:
                    with self.assertRaises(OSError):
                        m.setup_mac_jdk(root, print, offline=True)
                    download.assert_not_called()
            with patch.object(m.platform, 'system', return_value='Linux'):
                with self.assertRaisesRegex(RuntimeError, 'native macOS'):
                    m.mac_jdk_paths(root)

    def test_mac_jdk_extracts_verified_cached_archive_without_python_tar_filter(self):
        with tempfile.TemporaryDirectory() as temp:
            builds = Path(temp).resolve()
            root = builds / 'jdk'
            root.mkdir()
            filename = 'fixture.tar.gz'
            cached = root / filename
            with tarfile.open(cached, 'w:gz') as archive:
                java = tarfile.TarInfo('jdk/Contents/Home/bin/java')
                java.mode = 0o755
                payload = b'fixture executable'
                java.size = len(payload)
                archive.addfile(java, io.BytesIO(payload))
                link = tarfile.TarInfo('jdk/Contents/Home/bin/java-link')
                link.type = tarfile.SYMTYPE
                link.linkname = 'java'
                archive.addfile(link)
            pin = m.digest(cached)
            version = f'openjdk version "{m.MAC_JDK_VERSION.split("+")[0]}"\n{m.MAC_JDK_VERSION}'
            with patch.object(m, 'mac_jdk_paths', return_value=(root, filename, pin)), \
                    patch.object(m.urllib.request, 'urlopen', side_effect=AssertionError('cached archive must be reused')), \
                    patch.object(m.subprocess, 'check_output', return_value=version), \
                    patch.object(tarfile.TarFile, 'extractall', side_effect=AssertionError('must not use Python tar extraction')):
                result = m.setup_mac_jdk(builds, lambda _: None)
                self.assertEqual(Path(result['java']).read_bytes(), payload)
                self.assertTrue(os.access(result['java'], os.X_OK))
                self.assertEqual(Path(result['java']).with_name('java-link').read_bytes(), payload)
                self.assertEqual(m.setup_mac_jdk(builds, lambda _: None), result)
                self.assertEqual(m.digest(cached), pin)

    def test_mac_jdk_failed_archive_extraction_does_not_install_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            filename = 'fixture.tar.gz'
            cached = root / filename
            with tarfile.open(cached, 'w:gz') as archive:
                entry = tarfile.TarInfo('../../escaped')
                entry.size = 1
                archive.addfile(entry, io.BytesIO(b'x'))
            pin = m.digest(cached)
            with patch.object(m, 'mac_jdk_paths', return_value=(root, filename, pin)), \
                    patch.object(m.urllib.request, 'urlopen', side_effect=AssertionError('cached archive must be reused')):
                with self.assertRaisesRegex(RuntimeError, 'archive extraction failed'):
                    m.setup_mac_jdk(root, lambda _: None)
            self.assertFalse((root / 'escaped').exists())
            self.assertFalse((root / 'Runtime').exists())
            self.assertFalse((root / 'Runtime.json').exists())

    def test_smoke_reuses_canonical_save_and_preserves_numbered_saves(self):
        saves = driver.java_saves_root()
        previous = saves / driver.JAVA_SMOKE_NAME
        previous.mkdir()
        (previous/'level.dat').write_bytes(b'previous save')
        # A failed/partial generation directory is also occupied.
        (saves / (driver.JAVA_SMOKE_NAME+' 2')).mkdir()
        with patch.object(driver.subprocess, 'check_output', return_value=driver.JAVA_SMOKE_NAME+'\n'):
            self.assertEqual(driver.next_java_smoke_world(Path('cli')), previous)
        self.assertEqual((previous/'level.dat').read_bytes(), b'previous save')
        self.assertTrue(driver.java_smoke_name(driver.JAVA_SMOKE_NAME+' 12'))
        self.assertFalse(driver.java_smoke_name('Unapproved World'))

    def test_java_generation_uses_save_name_as_level_name(self):
        import runpy
        import sys
        from types import SimpleNamespace
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            args = SimpleNamespace(world=root/'CinterForge TestGrounds 2',
                                   port=25565, check=False, seed='12345')
            runtime['java_properties'](root, args, generating=True)
            properties = (root/'server.properties').read_text().splitlines()
            self.assertIn('level-name=CinterForge TestGrounds 2', properties)
            self.assertIn('gamemode=survival', properties)
            self.assertIn('broadcast-console-to-ops=false', properties)
            self.assertIn('broadcast-rcon-to-ops=false', properties)
            # Hosting preserves a previously authored server configuration.
            runtime['java_properties'](root, args, generating=False)
            self.assertEqual((root/'server.properties').read_text().splitlines(), properties)
            # A fresh hosting configuration uses the same quiet defaults.
            path = root/'server.properties'
            path.unlink()
            runtime['java_properties'](root, args, generating=False)
            self.assertIn('broadcast-console-to-ops=false', path.read_text().splitlines())
            self.assertIn('broadcast-rcon-to-ops=false', path.read_text().splitlines())
            # Explicit administrator overrides are preserved.
            existing = path.read_text().replace('broadcast-console-to-ops=false', 'broadcast-console-to-ops=true')
            path.write_text(existing)
            runtime['java_properties'](root, args, generating=False)
            self.assertEqual(path.read_text(), existing)

    def test_java_public_essentials_namespace(self):
        import runpy, sys, io
        from zipfile import ZipFile
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        public = runtime['PUBLIC_CONSOLE_COMMANDS']
        self.assertEqual(set(public), {'cinter:help', 'cinter:give item [variant]', 'cinter:construct x y z', 'cinter:construct_craftu x y z',
                         'cinter:construct_testgrounds x y z', 'cinter:cancel'})
        with patch.dict(runtime['essentials_help'].__globals__, {'log': lambda msg: messages.append(msg)}):
            messages = []
            runtime['essentials_help']()
            for usage in public: self.assertTrue(any(usage in line for line in messages))
        data = self.project_data
        catalog=json.loads((data/'craftu/item-artwork.json').read_text())
        registry=catalog['public_give']
        prefix='data/cinter/function/'
        with ZipFile(io.BytesIO(runtime['addon_archive'](data, 'java_object_datapack', 'data'))) as pack:
            self.assertEqual({n for n in pack.namelist() if n.startswith(prefix) and '/' not in n[len(prefix):]}, {prefix+name+'.mcfunction' for name in ('give','help','construct_craftu','construct_testgrounds','cancel')})
            load=pack.read('data/cinterforge/function/load.mcfunction').decode()
            for alias, entry in registry.items():
                self.assertIn('data modify storage cinterforge:public_give items.'+json.dumps(alias)+' set value '+json.dumps(entry,ensure_ascii=False,separators=(',',':')),load)
                command=entry['command']
                if command.startswith('function '):
                    self.assertIn('data/cinterforge/function/'+command.split(':',1)[1]+'.mcfunction',pack.namelist())
                else: self.assertTrue(command.startswith('give @s '))
                self.assertEqual(runtime['public_give_command']('cinter:give '+alias,data),'execute as @p run function cinter:give '+json.dumps({'item':alias},separators=(',',':')))
            for size in ('1','2','3','4','sm','med','lg','xl'):
                self.assertEqual(registry['terminal '+size]['command'],'function cinterforge:give/terminal_'+size)
            self.assertEqual(registry['element hydrogen']['command'],'function cinterforge:standin/give/element_1')
            self.assertEqual(registry['balloon red']['command'],'function cinterforge:standin/give/red_balloon')
            for row in catalog['records'].values():
                if row.get('public_name') and not row.get('public_deferred'): self.assertIn(row['public_name'][7:],registry)
            self.assertNotIn('whiteboard 1',registry)
            self.assertIn('cinter:cancel',pack.read(prefix+'help.mcfunction').decode())
        with self.assertRaises(ValueError): runtime['public_give_command']('cinter:give not_a_real_item',data)
        sources=m.authored_runtime_sources(driver.REPO/'data', driver.DATA)
        for name in ('give', 'help', 'construct', 'construct_craftu', 'construct_testgrounds', 'cancel'):
            self.assertIn('java_object_datapack/'+prefix+name+'.mcfunction', sources)
        for name, action in (('construct_craftu',1),('construct_testgrounds',2),('cancel',3),('construct',4)):
            body=sources['java_object_datapack/'+prefix+name+'.mcfunction'].read_text()
            coords='$(x),$(y),$(z)' if action!=3 else '0,0,0'
            self.assertNotIn('fill ',body)
            if action==4:
                self.assertIn('{aliases:["$(story)"]}',body)
                self.assertNotIn('$(rotation)',body)
                self.assertIn('positioned $(x) $(y) $(z) align xyz summon minecraft:marker run function cinterforge:construction/enqueue',body)
                helper=sources['java_object_datapack/data/cinterforge/function/construction/enqueue.mcfunction'].read_text()
                self.assertIn('pending set value [I;4,0,0,0]',helper)
                for index in range(3):
                    self.assertIn(f'pending[{index+1}] int 1 run data get entity @s Pos[{index}] 1',helper)
                self.assertIn('requests append from storage cinterforge:construction pending',helper)
                self.assertIn('kill @s',helper)
                # Native Java resolves relative tokens; the host only sees absolute block integers.
                for coordinates in [('100','64','200'),('~','~','~-10')]:
                    expanded=body.replace('$(story)','lobby')
                    for name,value in zip('xyz',coordinates):
                        expanded=expanded.replace('$('+name+')',value)
                    self.assertIn('positioned '+' '.join(coordinates)+' align xyz',expanded)
            else:
                self.assertIn(f'data modify storage cinterforge:construction requests append value [I;{action},{coords}]',body)

    def test_java_ingame_construction_bridge(self):
        import runpy, sys, queue
        from unittest.mock import Mock
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        console=runtime['Console'].__new__(runtime['Console'])
        console.lines=queue.Queue(); console.request_handler=Mock(); console.send=Mock()
        console.request_pending=False; console.request_polled_at=-1e10
        prefix='[13:01:37] [Server thread/INFO]: '
        # Real Minecraft 26.3 startup response, captured from the user's Java log.
        startup='[14:38:47] [Server thread/INFO]: System chat: Storage cinterforge:construction has the following contents: []'
        self.assertEqual(runtime['construction_requests'](startup), [])
        legacy=prefix+'cinterforge:construction has the following contents: '
        self.assertEqual(runtime['construction_requests'](legacy+'[]'), [])
        self.assertIsNone(runtime['construction_requests'](prefix+'<Steve> System chat: Storage cinterforge:construction has the following contents: []'))
        self.assertIsNone(runtime['construction_requests'](prefix+'System chat: Storage cinterforge:craftu has the following contents: []'))
        reply=prefix+'System chat: Storage cinterforge:construction has the following contents: '
        console.poll_construction(); console.poll_construction()
        console.send.assert_called_once_with('data get storage cinterforge:construction requests')
        # Ordinary chat and unrelated storage cannot become requests.
        self.assertFalse(console.consume_construction(prefix+'<Steve> '+reply+'[[I;1,0,64,0]]'))
        self.assertFalse(console.consume_construction(prefix+'other:storage has the following contents: [[I;1,0,64,0]]'))
        self.assertTrue(console.request_pending)
        console.lines.put(reply+'[[I;1,0,64,0], [I; 2, -32, 70, 16], [I;3,0,0,0], [I;4,100,64,100]]')
        console.lines.put(prefix+'[Server] CINTER_DONE_example')
        result=console.wait(lambda line: console.said(line,'CINTER_DONE_example'),1)
        self.assertEqual(result,[prefix+'[Server] CINTER_DONE_example'])
        self.assertEqual([c.args[0] for c in console.request_handler.call_args_list],
                         ['cinter:construct_craftu 0 64 0','cinter:construct_testgrounds -32 70 16','cinter:cancel','cinter:construct 100 64 100'])
        self.assertEqual([c.args[0] for c in console.send.call_args_list[1:]],
                         ['data remove storage cinterforge:construction requests[0]']*4)
        self.assertFalse(console.consume_construction(reply+'[[I;1,0,64,0]]'))
        console.request_polled_at=-1e10; console.poll_construction()
        self.assertTrue(console.consume_construction(reply+'[]'))
        self.assertEqual(console.request_handler.call_count,4)
        with self.assertRaisesRegex(RuntimeError,'Invalid Java construction request'):
            runtime['construction_requests'](reply+'[[I;1,0,64]]')

    def test_java_essentials_is_world_name_independent(self):
        import runpy, sys, io, threading
        from unittest.mock import Mock
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        self.assertNotIn('testgrounds_enabled',runtime)
        self.assertNotIn('java_testgrounds_mode',runtime)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); world = root/'Ordinary World'; world.mkdir()
            flag=world/'CinterForge/Packs/testgrounds.json'; flag.parent.mkdir(parents=True)
            flag.write_text('{"enabled":true,"edition":"java"}')
            props=root/'server.properties'; original='gamemode=survival\nforce-gamemode=false\nspawn-protection=16\n'; props.write_text(original)
            # The fixture command requires explicit coordinates and does not emit global settings.
            clear,rebuild=runtime['reset_testgrounds_commands'](64,driver.REPO/'data')
            self.assertFalse(any(cmd.startswith(('gamerule','defaultgamemode','setworldspawn')) for cmd in clear+rebuild))
            self.assertEqual(props.read_text(),original)
            self.assertTrue(flag.exists())

    def test_java_essentials_pack_install_and_http_download(self):
        import runpy
        import sys
        import hashlib
        import zipfile
        from urllib.request import urlopen, Request
        from urllib.error import HTTPError
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            world = root/'world'; world.mkdir()
            (world/'datapacks').mkdir()
            other = world/'datapacks/Unrelated.zip'; other.write_bytes(b'keep')
            data = self.project_data
            runtime['install_addon_data'](world, data)
            target = world/'datapacks'/runtime['PACK_NAME']
            first = target.read_bytes()
            with zipfile.ZipFile(target) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn('data/cinterforge/function/give/all.mcfunction', archive.namelist())
                self.assertEqual(len([n for n in archive.namelist() if '/terminal/place/' in n]),8)
                fixture = archive.read('data/cinterforge/function/testgrounds/prepare.mcfunction').decode().splitlines()
                self.assertEqual(sum(line.startswith('summon minecraft:item_display ') for line in fixture), 9)
                stock = [line for line in fixture if line.startswith('item replace block ~4 ~ ~-5 container.')]
                self.assertEqual(len(stock), 16)
                self.assertTrue(stock[15].endswith("minecraft:emerald 64"))
                self.assertIn("NoAI:1b", stock[13])
                self.assertNotIn("NoAI:0b", stock[13])
                self.assertIn('minecraft:villager_spawn_egg', stock[13])
                self.assertIn('minecraft:lectern', stock[14])
                self.assertIn('minecraft:entity_data=', stock[13])
                offers = archive.read('data/cinterforge/function/cinter/init.mcfunction').decode()
                self.assertEqual(offers.count('sell:{id:'), 15)
                self.assertNotIn('Offers:', stock[13])
                self.assertIn('cinterforge:cinter_spawn_egg', offers)
                self.assertIn('cinterforge:cinterforge', offers)
                self.assertTrue(stock[13].endswith(' 64'))
                self.assertNotIn('CINTERFORGE_JAVA_TESTGROUNDS_EXISTING', '\n'.join(fixture))
                self.assertIn('data/minecraft/tags/function/tick.json', archive.namelist())
                self.assertIn('data/cinterforge/advancement/place_magazine_rack.json', archive.namelist())
                self.assertEqual(json.loads(archive.read('data/cinterforge/advancement/place_magazine_rack.json'))['criteria']['place']['conditions']['location']['type'], 'minecraft:match_tool')
                function = lambda name: archive.read(f'data/cinterforge/function/{name}.mcfunction').decode()
                self.assertIn('NoAI:1b', function('cinter/spawn'))
                self.assertIn('NoAI:1b', offers)
                self.assertIn('unless data entity @s {NoAI:1b} run data merge entity @s {NoAI:1b}', function('cinter/sync'))
                self.assertIn('teleport_duration:1', function('cinter/init_visual'))
                self.assertIn('rotated as @s rotated ~ 0', function('cinter/sync'))
                self.assertNotIn('rotated ~180', function('cinter/sync'))
                self.assertIn('Rotation:[0f,0f]', function('visual/update_collection'))
                self.assertIn('profession:"minecraft:librarian"', function('cinter/spawn'))
                self.assertIn('sell:{id:"minecraft:lectern"', offers)
                self.assertIn('minecraft:lectern[', function('give/cinterforge'))
                self.assertIn('].sell.id set value "minecraft:lectern"', function('cinter/sync'))
                self.assertNotIn('Brain.memories', function('cinter/sync'))
                advancement = json.loads(archive.read('data/cinterforge/advancement/place_cinterforge.json'))
                self.assertEqual(advancement['criteria']['place']['conditions']['location']['predicate']['items'], ['minecraft:lectern', 'minecraft:dropper'])
                self.assertIn('minecraft:lectern if data block', function('visual/ray'))
                upgrade = function('visual/upgrade_cinterforge')
                self.assertIn('execute if data block ~ ~ ~ Items[0] run return 0', upgrade)
                self.assertIn('execute if items block ~ ~ ~ container.* * run return 0', upgrade)
                self.assertIn('execute if data block ~ ~ ~ LootTable run return 0', upgrade)
                self.assertIn('components."minecraft:custom_data".cinterforge{kind:"cinterforge"} run return 0', upgrade)
                self.assertIn('components set from storage cinterforge:visual legacy_components', upgrade)
                self.assertIn('run function cinterforge:visual/upgrade_cinterforge', function('visual/update_cinterforge'))
                for facing in ('north', 'south', 'east', 'west'):
                    self.assertIn(f'minecraft:lectern[facing={facing}]', upgrade)
                for kind in ('magazine_rack', 'cinterforge'):
                    self.assertIn('tag @s add cinterforge.visual_pending', function(f'visual/placed_{kind}'))
                    self.assertIn('translation:[0f,-1f,0f]', function(f'visual/attach_{kind}'))
                    self.assertIn('facing=north] unless data entity @s {Rotation:[180f,0f]}', function(f'visual/update_{kind}'))
                    self.assertIn('facing=south] unless data entity @s {Rotation:[0f,0f]}', function(f'visual/update_{kind}'))
                for name, callee, count in [('attach','scan_row',13),('scan_row','scan_column',13),('scan_column','ray',13)]:
                    self.assertEqual(function('visual/'+name).count('function cinterforge:visual/'+callee),count)
                self.assertIn('as @a[tag=cinterforge.visual_pending]', function('tick'))
                self.assertIn('tp @s ~ ~1 ~', function('visual/lift'))
                collection = [line for line in fixture if line.startswith('item replace block ~5 ~ ~-5 container.')]
                self.assertEqual(len(collection), 27)
                self.assertTrue(all('minecraft:bundle_contents=[{id:"minecraft:paper",count:64,' in line for line in collection))
                self.assertEqual(sum(line.startswith('item replace block ~6 ~ ~-5 container.') for line in fixture), 6)
                # The integer console positioned 0 Y 0 centers X/Z at .5.
                # Resolve the actual packaged commands, not a duplicate layout.
                import math
                for kind, block_id in (('collection', 'shulker_box'),
                                       ('magazine_rack', 'chiseled_bookshelf'),
                                       ('cinterforge', 'lectern')):
                    block = next(line for line in fixture if line.startswith('setblock ') and
                                 f'minecraft:{block_id}[' in line)
                    relative = lambda base, tokens: tuple(v + float(t[1:] or 0) for v,t in zip(base,tokens))
                    for origin in ((0.5, 64, 0.5), (0, 64, 0), (-10.5, 80, -12.5)):
                        backing = tuple(math.floor(v) for v in relative(origin, block.split()[1:4]))
                        related = [line for line in fixture if line.startswith('execute positioned ') and
                                   (f'visual/attach_{kind}' in line or f'tag=cinterforge.visual.{kind},' in line)]
                        self.assertEqual(len(related), 4)
                        for command in related:
                            words = command.split()
                            self.assertEqual(words[5:8], ['align', 'xyz', 'positioned'])
                            center = relative(tuple(math.floor(v) for v in relative(origin, words[2:5])), words[8:11])
                            expected = tuple(v + 0.5 for v in backing)
                            if kind != "collection" and "tag=cinterforge.visual." in command:
                                expected = (expected[0], expected[1]+1, expected[2])
                            self.assertEqual(center, expected)
                # Java 26.3 renamed the loot function discriminator to type.
                modifier = json.loads(archive.read('data/cinterforge/item_modifier/consume_one.json'))
                self.assertEqual(modifier, {'type': 'minecraft:set_count', 'count': -1, 'add': True})
                self.assertIn('data modify storage cinterforge:testgrounds prepared set value 1b', fixture)
                failures = [line.rsplit('BLOCKED_', 1)[1] for line in fixture if ' run say CINTERFORGE_JAVA_TESTGROUNDS_BLOCKED_' in line]
                self.assertEqual(len(failures), 69)
                self.assertEqual(len(set(failures)), 69)
                self.assertIn('CHEST_SLOT_13', failures)
                self.assertIn('CHEST_EMERALDS', failures)
                self.assertIn('COLLECTION_SLOT_26', failures)
                self.assertIn('RACK_OCCUPANCY', failures)
                self.assertIn('CINTER_TRADES', failures)
                self.assertIn('CINTER_VISUAL', failures)
                self.assertIn('WORKBENCH_UPPER', failures)
                attach = function('visual/attach_cinterforge')
                update = function('visual/update_cinterforge')
                remove = function('visual/remove_cinterforge')
                self.assertIn('unless block ~ ~1 ~ minecraft:air run return 0', attach)
                self.assertIn('if block ~ ~1 ~ minecraft:air run setblock ~ ~1 ~ minecraft:barrier', update)
                self.assertIn('unless entity @s[tag=cinterforge.arcade_upper] unless block ~ ~1 ~ minecraft:air run return run kill @s', update)
                self.assertIn('if entity @s[tag=cinterforge.arcade_upper] if block ~ ~1 ~ minecraft:barrier run setblock ~ ~1 ~ minecraft:air', remove)
                self.assertEqual(remove.splitlines()[-1], 'kill @s')
                checks = [line for line in fixture if ' run scoreboard players add #cf_fixture_fail cf_place 1' in line]
                self.assertEqual(len(checks), len(failures))
                for check in checks:
                    i = fixture.index(check)
                    self.assertEqual(check.split(' run scoreboard')[0], fixture[i+1].split(' run say')[0])
                self.assertLess(fixture.index('execute if score #cf_fixture_fail cf_place matches 1.. run return 0'), fixture.index('data modify storage cinterforge:testgrounds prepared set value 1b'))
                verify = runtime['verify_testgrounds_fixtures']
                said = runtime['Console'].said
                verify(['[Server] CINTERFORGE_JAVA_TESTGROUNDS_READY'], said)
                with self.assertRaisesRegex(RuntimeError, 'CHEST_SLOT_13, CINTER_VISUAL'):
                    verify(['[Server] CINTERFORGE_JAVA_TESTGROUNDS_BLOCKED_CHEST_SLOT_13', '[Server] CINTERFORGE_JAVA_TESTGROUNDS_BLOCKED_CINTER_VISUAL', '[Server] CINTERFORGE_JAVA_TESTGROUNDS_READY'], said)
                with self.assertRaisesRegex(RuntimeError, 'without completion marker'):
                    verify(['[Server] CINTERFORGE_JAVA_TESTGROUNDS_BLOCKED'], said)


            # Simulate a previously installed Essentials archive with the old schema.
            with zipfile.ZipFile(io.BytesIO(first)) as source:
                with zipfile.ZipFile(target, 'w') as stale:
                    for name in source.namelist():
                        payload = source.read(name)
                        if name == 'data/cinterforge/item_modifier/consume_one.json':
                            payload = json.dumps({'function': 'minecraft:set_count', 'count': -1, 'add': True}).encode()
                        stale.writestr(name, payload)
            runtime['install_addon_data'](world, data)
            self.assertEqual(target.read_bytes(), first)
            runtime['install_addon_data'](world, data)
            self.assertEqual(target.read_bytes(), first)
            self.assertEqual(other.read_bytes(), b'keep')
            props = root/'server.properties'; props.write_text('server-port=25565\nmotd=Keep Me\n')
            with runtime['java_resource_pack'](root, data, isolated=True) as url:
                with urlopen(url, timeout=5) as response:
                    payload = response.read()
                with urlopen(Request(url, method='HEAD'),timeout=5) as response:
                    self.assertEqual(int(response.headers['Content-Length']), len(payload))
                with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertIn('pack.mcmeta', archive.namelist())
                    self.assertIn('assets/cinterforge/items/terminal_xl.json', archive.namelist())
                    self.assertEqual(len([n for n in archive.namelist() if n.startswith('assets/cinterforge/items/magazine_rack_placed_')]),64)
                    self.assertIn('assets/cinterforge/items/cinter_spawn_egg.json', archive.namelist())
                    arcade = json.loads(archive.read('assets/cinterforge/models/object/cinterforge.json'))
                    self.assertEqual(max(e['to'][1] for e in arcade['elements']), 32)
                    self.assertEqual(min(e['from'][1] for e in arcade['elements']), 0)
                    self.assertTrue(any(e.get('rotation', {}).get('angle') == 22.5 and e['faces']['north']['texture'] == '#screen' for e in arcade['elements']))
                    self.assertTrue(any(e['faces']['north']['texture'] == '#marquee' for e in arcade['elements']))
                    cinter = json.loads(archive.read('assets/cinterforge/models/object/cinter.json'))
                    for cloth in ('robe', 'trim', 'belt'):
                        self.assertTrue(any(e['faces']['north']['texture'] == '#'+cloth for e in cinter['elements']))
                    # All authored item/display model textures are custom sprite IDs.
                    # Java does not discover textures/object automatically. Verify the
                    # actual served archive has a single, complete items atlas mapping.
                    atlas = json.loads(archive.read('assets/minecraft/atlases/items.json'))
                    sprites = set()
                    for entry in atlas['sources']:
                        self.assertEqual(entry['type'], 'minecraft:single')
                        namespace, path = entry['resource'].split(':', 1)
                        self.assertEqual(namespace, 'cinterforge')
                        self.assertTrue(path.startswith(('object/', 'item/craftu/')))
                        self.assertIn(f'assets/{namespace}/textures/{path}.png', archive.namelist())
                        sprite = entry.get('sprite', entry['resource'])
                        self.assertNotIn(sprite, sprites)
                        sprites.add(sprite)
                    for name in archive.namelist():
                        if name.startswith('assets/cinterforge/models/') and name.endswith('.json'):
                            model = json.loads(archive.read(name))
                            for texture in model.get('textures', {}).values():
                                if texture.startswith('cinterforge:'):
                                    self.assertIn(texture, sprites, name)
                    self.assertEqual(sprites, {
                        'cinterforge:' + name.removeprefix('assets/cinterforge/textures/').removesuffix('.png')
                        for name in archive.namelist()
                        if name.startswith('assets/cinterforge/textures/object/') and name.endswith('.png')} | {
                        'cinterforge:item/craftu/' + name.rsplit('/', 1)[-1].removesuffix('.json')
                        for name in archive.namelist() if name.startswith('assets/cinterforge/items/craftu/') and name.endswith('.json')})
                    self.assertNotIn('assets/minecraft/atlases/blocks.json', archive.namelist())
                    self.assertFalse(any(n.startswith('Artwork/') for n in archive.namelist()))
                self.assertIn('resource-pack-sha1='+hashlib.sha1(payload).hexdigest(), props.read_text())
                self.assertIn('require-resource-pack=true', props.read_text())
                self.assertIn('motd=Keep Me', props.read_text())
                with self.assertRaises(HTTPError) as caught:
                    urlopen(url.rsplit('/',1)[0]+'/../server.properties',timeout=5)
                self.assertEqual(caught.exception.code, 404)
            with runtime['java_resource_pack'](root, data, isolated=True) as second:
                self.assertEqual(second.rsplit('/',1)[1],url.rsplit('/',1)[1])
            props.write_text('resource-pack=https://example.org/other.zip\n')
            with self.assertRaisesRegex(RuntimeError,'unrelated'):
                with runtime['java_resource_pack'](root, data, isolated=True): pass
            self.assertEqual(props.read_text(),'resource-pack=https://example.org/other.zip\n')

    def test_java_resource_pack_normal_hosting_blank_bind(self):
        import runpy
        import sys
        from urllib.parse import urlsplit
        from urllib.request import urlopen
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            props = root/'server.properties'
            for text in ('server-ip=\nonline-mode=true\n',
                         'server-ip=  \r\nonline-mode=true\r\n',
                         'server-ip=0.0.0.0\nonline-mode=true\n',
                         'online-mode=true\n'):
                props.write_bytes(text.encode('utf-8'))
                bind, address = runtime['pack_address'](props, False)
                self.assertEqual(bind, '0.0.0.0')
                import ipaddress
                self.assertFalse(ipaddress.IPv4Address(address).is_unspecified)
            props.write_text('server-ip=127.0.0.1\nonline-mode=true\n')
            self.assertEqual(runtime['pack_address'](props, False), ('127.0.0.1', '127.0.0.1'))
            props.write_text('server-ip=\nonline-mode=true\n')
            with runtime['java_resource_pack'](root, self.project_data, isolated=False) as url:
                parsed = urlsplit(url)
                # Real HTTP request to the wildcard listener without relying on LAN routing.
                with urlopen(f'http://127.0.0.1:{parsed.port}{parsed.path}', timeout=5) as response:
                    self.assertEqual(response.read(), runtime['addon_archive'](self.project_data, 'java_object_resources', 'assets'))
                self.assertIn('server-ip=\nonline-mode=true\n', props.read_text())
                self.assertIn('resource-pack='+url, props.read_text())

    def test_explicit_testgrounds_reset_commands(self):
        import runpy, sys, threading
        from unittest.mock import Mock
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        clear, rebuild = runtime['reset_testgrounds_commands'](64, driver.REPO/'data')
        self.assertEqual(len(clear), 130)
        self.assertEqual(clear[32], 'fill -32 60 0 32 74 0 minecraft:air')
        self.assertTrue(all('type=!minecraft:player' in c for c in clear[65:]))
        self.assertIn('fill -32 63 0 32 63 0 minecraft:grass_block', rebuild)
        self.assertFalse(any(c.startswith(('gamerule ','defaultgamemode ','setworldspawn ')) for c in rebuild))
        self.assertTrue(any('minecraft:cobblestone' in c for c in rebuild))
        server=Mock(); server.proc.poll.return_value=None; server.said.return_value=True
        server.batch.return_value=[]
        # Use the existing fixture verifier's positive marker, not real gameplay.
        server.batch.side_effect=lambda commands,*args: ['[Server] CINTERFORGE_JAVA_TESTGROUNDS_READY'] if any('function cinterforge:testgrounds/prepare' in x for x in commands) else []
        with tempfile.TemporaryDirectory() as temp:
            runtime['prepare_testgrounds'](server,Path(temp),driver.REPO/'data',(128,64,-128),threading.Event())
        sent=[cmd for call in server.batch.call_args_list for cmd in call.args[0]]
        self.assertIn('execute in minecraft:overworld run fill 96 60 -128 160 74 -128 minecraft:air',sent)
        self.assertIn('execute in minecraft:overworld positioned 128 64 -128 run function cinterforge:testgrounds/prepare',sent)
        self.assertFalse(any('setworldspawn' in cmd for cmd in sent))
        with self.assertRaises(ValueError): runtime['reset_testgrounds_commands'](320,driver.REPO/'data')
        self.assertIn('data modify storage cinterforge:testgrounds armed set value 1b',sent)
        self.assertIn('data remove storage cinterforge:testgrounds armed',sent)

    def test_fixture_cannot_overwrite_existing_craftu(self):
        import runpy, sys, threading
        from unittest.mock import Mock
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        with tempfile.TemporaryDirectory() as temp:
            world = Path(temp)
            plan = world/'CinterForge'/'CraftU.mcfunction'
            plan.parent.mkdir()
            plan.write_text('# CraftU construction; generated from verified local sources\n'
                            '# window 4 0 -256 -256 -129 -129\n'
                            'fill -212 65 -212 -129 319 -129 minecraft:air\n'
                            '# window 4 0 128 128 255 255\n'
                            'fill 128 65 128 211 319 211 minecraft:air\n')
            for origin in ((0,64,0),(243,64,0),(-244,64,0)):
                server = Mock()
                with self.assertRaisesRegex(RuntimeError, 'overlaps CraftU'):
                    runtime['prepare_testgrounds'](server,world,driver.REPO/'data',origin,threading.Event())
                self.assertEqual(server.mock_calls, [])
            for origin in ((244,64,0),(-245,64,0),(0,64,244)):
                runtime['reject_fixture_campus_overlap'](world, origin)
            plan.write_text('invalid plan')
            with self.assertRaisesRegex(RuntimeError, 'Cannot verify existing CraftU footprint'):
                runtime['reject_fixture_campus_overlap'](world,(0,64,0))
        functions = self.project_data/'java_object_datapack/data/cinterforge/function'
        fixture = (functions/'testgrounds/prepare.mcfunction').read_text().splitlines()
        commands = [line for line in fixture if line and not line.startswith('#')]
        self.assertEqual(commands[:2], ['execute unless data storage cinterforge:testgrounds {armed:1b} run return 0',
                                       'data remove storage cinterforge:testgrounds armed'])
        self.assertIn('data remove storage cinterforge:testgrounds armed', (functions/'load.mcfunction').read_text())
        self.assertNotIn('testgrounds/prepare', (functions/'tick.mcfunction').read_text())

    def test_verify_spawn_radius_java_26_3_console(self):
        import runpy, sys
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        # Actual 26.3 response from Drop 90 native run; retain legacy colon form.
        class ConsoleFixture:
            def __init__(self, response):
                self.response = response
                self.block_batches = 0
            def batch(self, commands):
                if commands == ['gamerule respawn_radius']:
                    return [self.response]
                self.block_batches += 1
                return ['[Server] ' + commands[0].rsplit(' run say ', 1)[1]]
            said = staticmethod(runtime['Console'].said)
        for response in ('[11:49:55] [Server thread/INFO]: System chat: Game rule respawn_radius is currently set to 0',
                         'Game rule respawn_radius: 0'):
            server = ConsoleFixture(response)
            runtime['verify_default_spawn'](server, 64)
            self.assertEqual(server.block_batches, 101)
        for response in ('Game rule respawn_radius is currently set to 10',
                         'Game rule respawn_radius is currently set to 1',
                         'Game rule respawn_radius: 10', 'unrelated: 0'):
            server = ConsoleFixture(response)
            with self.assertRaisesRegex(RuntimeError, 'Spawn radius is not verified as zero'):
                runtime['verify_default_spawn'](server, 64)
            self.assertEqual(server.block_batches, 0)

    def test_default_spawn_command_geometry(self):
        import runpy
        import sys
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        expected = list(runtime['default_spawn_columns']())
        self.assertEqual(len(expected), 3209)
        self.assertEqual(sum(lower == 'torch' for _,_,lower,_ in expected), 12)
        self.assertEqual(sum(lower == 'cobblestone' for _,_,lower,_ in expected), 244)
        chunks = [c for batch in runtime['batches'](driver.JAVA_SMOKE_SIZE) for c in batch]
        self.assertEqual(set(chunks), {(x,z) for x in range(-32,32) for z in range(-32,32)})
        self.assertEqual(len(chunks), 4096)
        template = (driver.REPO/'data/JavaGenerate.mcfunction').read_text().splitlines()
        for feet in (65, 134, -20, 317):
            commands = runtime['expand_spawn_commands'](template, feet)
            blocks = {}
            heights = (feet-4, feet-3, feet-2, feet-1, feet, feet+1, feet+2, 319)
            for line in commands:
                words = line.split()
                if not words or words[0] not in ('fill','setblock'):
                    continue
                if words[0] == 'fill':
                    x,y,z,xx,yy,zz = map(int,words[1:7]); block = words[7]
                else:
                    x,y,z = map(int,words[1:4]); xx,yy,zz = x,y,z; block = words[4]
                self.assertLessEqual((xx-x+1)*(yy-y+1)*(zz-z+1), 32768)
                for a in range(x,xx+1):
                    for b in range(z,zz+1):
                        for h in heights:
                            if y<=h<=yy:
                                blocks[a,h,b] = block
            for x,z,lower,upper in expected:
                ground = 'dirt' if lower=='cobblestone' else 'grass_block'
                for y,block in ((feet-4,'dirt'),(feet-3,'dirt'),(feet-2,'dirt'),(feet-1,ground),(feet,lower),(feet+1,upper),(feet+2,'air'),(319,'air')):
                    self.assertEqual(blocks[x,y,z], 'minecraft:'+block, (x,y,z))
            self.assertEqual({(x,z) for x,y,z in blocks}, {(x,z) for x,z,_,_ in expected})
            self.assertIn('defaultgamemode survival', commands)
            self.assertIn(f'setworldspawn 0 {feet} 0 0 0', commands)
            support = list(runtime['natural_support_commands'](feet))
            self.assertEqual(len(support), len(expected))
            self.assertEqual(len(set(support)), len(expected))
            self.assertTrue(all('positioned over ocean_floor' in c for c in support))

    def test_spawn_height_uses_server_heightmap_and_keeps_water_below_grass(self):
        import runpy
        import sys
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        class ConsoleFixture:
            def __init__(self, height, wet=False):
                self.height, self.wet = height, wet
                self.commands = []
            said = staticmethod(runtime['Console'].said)
            def batch(self, commands):
                command = commands[0]; self.commands.append(command)
                if 'data get entity' in command:
                    return [f'Marker has the following entity data: {self.height}.0d']
                if 'minecraft:water run say ' in command and self.wet:
                    return ['[Server] '+command.split()[-1]]
                return []
        for height, wet, expected in ((134,False,134),(63,True,64),(-20,False,-20)):
            server = ConsoleFixture(height,wet)
            self.assertEqual(runtime['spawn_height'](server),expected)
            self.assertIn('positioned over motion_blocking_no_leaves',server.commands[0])
            self.assertIn('run kill ',server.commands[-1])

    def test_java_console_rejects_actual_spawn_syntax_failure(self):
        import runpy
        import sys
        import queue
        from lifecycle import world_artifacts
        with patch.dict(sys.modules, {'minecraft_data': m, 'world_artifacts': world_artifacts}):
            runtime = runpy.run_path(str(driver.REPO/'data/java_server.py'))
        console = runtime['Console'].__new__(runtime['Console'])
        console.lines = queue.Queue()
        console.lines.put('[13:01:37] [Server thread/INFO]: Incomplete (expected 2 coordinates)')
        console.lines.put('[Server] CINTER_DONE_example')
        with self.assertRaisesRegex(RuntimeError, 'Incomplete'):
            console.wait(lambda line: console.said(line, 'CINTER_DONE_example'), 1)

    def test_smoke_publication_requires_exact_test_receipt(self):
        # Offline gate test only: never certifies a generated Minecraft world.
        from lifecycle.world_artifacts import java_content_hashes
        root = driver.acceptance_root('mac')
        root.mkdir(parents=True, exist_ok=True)
        world = driver.java_saves_root() / driver.JAVA_SMOKE_NAME
        output = world / 'CinterForge/Worlds' / world.name
        output.mkdir(parents=True)
        (world/'level.dat').write_bytes(b'fixture')
        pff = output / (world.name+'.pff')
        mcworld = output / (world.name+'.mcworld')
        pff.write_bytes(b'fixture map'); mcworld.write_bytes(b'fixture world')
        binary = root/'binary'; binary.write_bytes(b'fixture')
        data = root/'data'; data.mkdir(); (data/'resource').write_bytes(b'data')
        receipt = {'status':'PASS','world':str(world), 'map':{'width':1024,'height':1024}, 'binary_sha256':driver.sha(binary),
                   'resources':{'resource':driver.sha(data/'resource')}, 'java_files':java_content_hashes(world),
                   'output_files':{p.name:driver.sha(p) for p in output.iterdir()},
                   'pff':str(pff),'mcworld':str(mcworld),'pff_sha256':driver.sha(pff),
                   'mcworld_sha256':driver.sha(mcworld)}
        with patch.object(driver,'native_target',return_value='mac'), patch.object(driver,'validate_staged',return_value=(binary,data)):
            driver.write_json(root/'JavaSmoke.json', receipt)
            with self.assertRaisesRegex(RuntimeError, 'no matching complete native smoke evidence'):
                driver.verified_java_smoke_world()
            driver.write_json(root/'JavaSmoke'/'native-run'/'JavaSmoke.json', receipt)
            with self.assertRaisesRegex(RuntimeError, 'no matching complete native smoke evidence'):
                driver.verified_java_smoke_world()
            for name in ('TestResult.json', 'IncrementalResult.json'):
                driver.write_json(root/name, {'status':'PASS'})
            self.assertEqual(driver.verified_java_smoke_world()[0],world)
            numbered = dict(receipt, world=str(world.with_name(world.name+' 2')))
            driver.write_json(root/'JavaSmoke.json', numbered)
            driver.write_json(root/'JavaSmoke'/'native-run'/'JavaSmoke.json', numbered)
            with self.assertRaisesRegex(RuntimeError, 'not for canonical TestGrounds'):
                driver.verified_java_smoke_world()
            driver.write_json(root/'JavaSmoke.json', receipt)
            driver.write_json(root/'JavaSmoke'/'native-run'/'JavaSmoke.json', receipt)
            self.assertFalse((root/'acceptance.json').exists())
            driver.write_json(root/'acceptance.json', {'result':{'java_server':{}}})
            with self.assertRaisesRegex(RuntimeError, 'acceptance is stale'):
                driver.verified_java_smoke_world()
            driver.write_json(root/'acceptance.json', {'result':{'java_server':receipt}})
            self.assertEqual(driver.verified_java_smoke_world()[0],world)
            (root/'acceptance.json').unlink()
            binary.write_bytes(b'changed binary')
            with self.assertRaisesRegex(RuntimeError,'acceptance is stale'):
                driver.verified_java_smoke_world()
            binary.write_bytes(b'fixture')
            pff.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError,'deliverables changed'):
                driver.verified_java_smoke_world()
            pff.write_bytes(b'fixture map')
            (world/'level.dat').write_bytes(b'edited')
            with self.assertRaisesRegex(RuntimeError,'save changed'):
                driver.verified_java_smoke_world()

if __name__ == '__main__':
    unittest.main()


class BedrockOwnershipTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.native = Path(temp.name).resolve() / 'CinterForge'
        env = patch.dict(os.environ, {'CINTERFORGE_ROOT': str(self.native)})
        env.start()
        self.addCleanup(env.stop)

    def test_bedrock_consent_migrates_existing_receipt_across_apps_and_clean_builds(self):
        from data import CinterForgeLifecycleBedrock as b
        with tempfile.TemporaryDirectory() as directory:
            builds = Path(directory).resolve() / 'Builds'
            builds.mkdir()
            legacy = builds / 'Servers/Run/Bedrock/CinterForgeTerminal/eula-acceptance.json'
            legacy.parent.mkdir(parents=True)
            original = {'schema': 'cinterforge.bedrock.acceptance.v1', 'accepted': True,
                        'eula': b.EULA_URL, 'privacy': b.PRIVACY_URL, 'timestamp_utc': 1700000000.0,
                        'application': 'CinterForgeTerminal'}
            legacy.write_text(json.dumps(original), encoding='utf-8')
            def no_prompt(_):
                self.fail('Existing explicit acceptance must not prompt again')
            b.require_bedrock_eula(builds, 'mac', app='CinterForgeCraftMaster',
                                   input_fn=no_prompt, interactive=False)
            receipt = self.native / 'Settings/Licenses/Bedrock.json'
            self.assertEqual(json.loads(receipt.read_text()), original)
            self.assertEqual(json.loads(legacy.read_text()), original)
            shutil.rmtree(builds)
            builds.mkdir()
            b.require_bedrock_eula(builds, 'linux', app='CinterForgeTerminal',
                                   input_fn=no_prompt, interactive=False)
            installed = b.CinterForgeLifecycleBedrock(builds, 'linux', app='CinterForgeCraftMaster',
                                                      installed_servers=self.native / 'Servers')
            self.assertTrue(installed.accepted())
            self.assertEqual(installed.receipt, receipt)
            self.assertEqual(json.loads(receipt.read_text()), original)

    def test_bedrock_consent_requires_explicit_acceptance_and_is_root_scoped(self):
        from data import CinterForgeLifecycleBedrock as b
        with tempfile.TemporaryDirectory() as directory:
            builds = Path(directory).resolve() / 'Builds'
            builds.mkdir()
            manager = b.CinterForgeLifecycleBedrock(builds, 'linux')
            self.assertFalse(manager.accepted())
            with self.assertRaisesRegex(ValueError, 'Explicit EULA acceptance'):
                manager.accept(False)
            with self.assertRaisesRegex(RuntimeError, 'not accepted'):
                b.require_bedrock_eula(builds, 'linux', interactive=True, input_fn=lambda _: 'no')
            self.assertFalse(manager.receipt.exists())
            manager.accept(True)
            accepted = json.loads(manager.receipt.read_text())
            # A declined or outdated authoritative receipt may not be overridden by old receipts.
            legacy = manager.run_root / 'eula-acceptance.json'
            legacy.parent.mkdir(parents=True)
            legacy.write_text(json.dumps(accepted))
            for invalid in ({'accepted': False}, {'privacy': 'https://example.invalid/old'}):
                manager.receipt.write_text(json.dumps(dict(accepted, **invalid)))
                self.assertFalse(manager.accepted())
            manager.receipt.write_text('not JSON')
            with self.assertRaisesRegex(RuntimeError, 'Invalid Bedrock license receipt'):
                manager.accepted()
            manager.accept(True)
            with patch.dict(os.environ, {'CINTERFORGE_ROOT': str(self.native.parent / 'remote')}):
                remote_builds = self.native.parent / 'remote/Builds'
                remote_builds.mkdir(parents=True)
                remote = b.CinterForgeLifecycleBedrock(remote_builds, 'linux')
                self.assertFalse(remote.accepted())
                self.assertNotEqual(remote.receipt, manager.receipt)
                self.assertFalse(remote.receipt.exists())

    def test_official_setup_download_native_first_and_checks_pin(self):
        from data import CinterForgeBedrockAccess as a, CinterForgeLifecycleBedrock as b
        from urllib.error import HTTPError
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'Builds'; root.mkdir()
            manager = b.CinterForgeLifecycleBedrock(root, 'mac', app='CinterForgeCraftMaster')
            manager.accept(True)
            fixture = root / 'fixture.zip'
            with ZipFile(fixture, 'w') as package:
                package.writestr('bedrock_server', b'fixture; not an executable')
            entry = dict(b.compatible_bds_entry('linux'), sha256=b._sha256(fixture))
            error = HTTPError(entry['url'], 403, 'Forbidden', {'Server': 'fixture'}, None)
            def curl(url, partial, report):
                self.assertEqual(url, entry['url'])
                self.assertTrue(partial.is_relative_to(root))
                partial.write_bytes(fixture.read_bytes())
            with (patch.object(b, 'compatible_bds_entry', return_value=entry),
                  patch.object(a.urllib.request, 'build_opener') as opener,
                  patch.object(a.shutil, 'which', return_value='/usr/bin/curl'),
                  patch.object(a, '_curl_download', side_effect=curl) as native):
                opener.return_value.open.side_effect = error
                archive = b.prepare_official_bedrock_archive(root, 'linux', system='mac', app=manager.app)
                self.assertEqual(archive.read_bytes(), fixture.read_bytes())
                native.assert_called_once()
                opener.assert_not_called()
                b.prepare_official_bedrock_archive(root, 'linux', system='mac', app=manager.app)
                native.assert_called_once()
                archive.unlink()
                def denied(url, partial, report):
                    partial.write_bytes(b'partial diagnostic bytes')
                    raise RuntimeError('HTTP 403')
                native.side_effect = denied
                with self.assertRaisesRegex(RuntimeError, 'retained acquisition folder'):
                    b.prepare_official_bedrock_archive(root, 'linux', system='mac', app=manager.app)
                self.assertFalse(archive.exists())
                opener.return_value.open.assert_called_once()  # no loop on a permanent denial
                request = opener.return_value.open.call_args.args[0]
                self.assertEqual(request.get_header('User-agent'), 'Mozilla/5.0')
                self.assertIsNone(request.get_header('Referer'))
                self.assertIsNone(request.get_header('Range'))
                self.assertTrue(any(path.read_bytes() == b'partial diagnostic bytes'
                                    for path in archive.parent.glob('bedrock-download-*/*.part*')))

    def test_official_curl_get_uses_clean_request_without_range(self):
        from data import CinterForgeBedrockAccess as a
        from unittest.mock import Mock
        url = a.compatible_bds_entry('linux')['url']
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / 'server.zip.part'
            def launch(command, stdout, stderr):
                self.assertEqual(command[:2], ['/usr/bin/curl', '--disable'])
                self.assertEqual(command[command.index('--user-agent') + 1], 'Mozilla/5.0')
                self.assertNotIn('--referer', command)
                self.assertNotIn('--continue-at', command)
                self.assertNotIn('--retry-all-errors', command)
                self.assertEqual(command[-1], url)
                archive.write_bytes(b'PK\x03\x04')
                stdout.write(f'HTTP 200 final={url} bytes=4\n'.encode())
                stdout.flush()
                proc = Mock()
                proc.poll.return_value = 0
                proc.wait.return_value = 0
                return proc
            with (patch.object(a.shutil, 'which', return_value='/usr/bin/curl'),
                  patch.object(a.subprocess, 'Popen', side_effect=launch)):
                a._curl_download(url, archive, lambda _: None)
            self.assertEqual(archive.read_bytes(), b'PK\x03\x04')

    def test_official_download_falls_back_to_python_after_native_failure(self):
        from data import CinterForgeBedrockAccess as a
        from zipfile import ZipFile
        from unittest.mock import Mock
        url = a.compatible_bds_entry('linux')['url']
        fixture = io.BytesIO()
        with ZipFile(fixture, 'w') as package:
            package.writestr('bedrock_server', b'fixture')
        data = fixture.getvalue()
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / 'server.zip'
            response = Mock()
            response.geturl.return_value = url
            response.status = 200
            response.headers = {'Content-Length': str(len(data))}
            response.read.side_effect = [data, b'']
            with (patch.object(a.shutil, 'which', return_value='/usr/bin/curl'),
                  patch.object(a, '_curl_download', side_effect=RuntimeError('transport failure')),
                  patch.object(a.urllib.request, 'build_opener') as opener):
                from contextlib import nullcontext
                opener.return_value.open.return_value = nullcontext(response)
                a.download_official_bedrock(url, archive)
            self.assertEqual(archive.read_bytes(), data)

    def test_pinned_archive_requires_consent_and_reuses_verified_cache(self):
        from data import CinterForgeLifecycleBedrock as b
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = 'CinterForgeCraftMaster'
            with patch.object(b, 'download_official_bedrock') as download:
                with self.assertRaises(PermissionError):
                    b.prepare_official_bedrock_archive(root, 'linux', system='linux', app=app)
                download.assert_not_called()
                self.assertFalse(b.bedrock_archive_path(root, 'linux').exists())
                b.require_bedrock_eula(root, 'linux', app=app, interactive=True, input_fn=lambda _: 'accept')
                self.assertTrue(b.CinterForgeLifecycleBedrock(root, 'linux', app='CinterForgeTerminal').accepted())
                legacy = root / 'Intermediates/CinterForgeTerminal/LinuxKit/Downloads/bedrock-server-linux.zip'
                legacy.parent.mkdir(parents=True)
                with ZipFile(legacy, 'w') as archive:
                    archive.writestr('bedrock_server', b'unit-test archive, not a server')
                entry = dict(b.compatible_bds_entry('linux'), sha256=b._sha256(legacy))
                with patch.object(b, 'compatible_bds_entry', return_value=entry):
                    result = b.prepare_official_bedrock_archive(root, 'linux', system='linux', app=app)
                    self.assertEqual(result, b.bedrock_archive_path(root, 'linux'))
                    self.assertFalse(legacy.exists())
                    self.assertEqual(b.official_bedrock_archive(root, 'linux'), result)
                    self.assertEqual(b.prepare_official_bedrock_archive(root, 'linux', system='linux', app=app), result)
                    download.assert_not_called()
                    result.write_bytes(b'corrupt')
                    with self.assertRaises(RuntimeError):
                        b.official_bedrock_archive(root, 'linux')
                    download.side_effect = lambda url, path: path.write_bytes(b'wrong digest')
                    with self.assertRaisesRegex(RuntimeError, 'SHA-256 mismatch'):
                        b.prepare_official_bedrock_archive(root, 'linux', system='linux', app=app)
                    self.assertEqual(result.read_bytes(), b'corrupt')

    def test_shared_bds_pins_and_raknet_parser(self):
        from data import CinterForgeBedrockAccess as a
        for target in ('linux', 'win'):
            pin = a.compatible_bds_entry(target)
            receipt = {'schema': 'cinterforge.bedrock.package.v1', 'platform': target,
                       'sha256': pin['sha256'], 'version': None}
            self.assertEqual(a.verified_bds_receipt(receipt, target)['version'], pin['version'])
            with self.assertRaises(ValueError):
                a.verified_bds_receipt(dict(receipt, sha256='0'*64), target)
        motd = b'MCPE;CraftMaster;1'
        packet = b'\x1c' + bytes(16) + a._RAKNET_MAGIC + len(motd).to_bytes(2, 'big') + motd
        self.assertEqual(a._parse_raknet_pong(packet, '127.0.0.1', 19132)['name'], 'CraftMaster')
        self.assertIsNone(a._parse_raknet_pong(packet[:-1], '127.0.0.1', 19132))

    def test_shared_mac_launch_uses_property_aware_relay(self):
        from data import CinterForgeBedrockAccess as a
        with tempfile.TemporaryDirectory() as temp:
            builds = Path(temp)
            guest = builds / 'Applications/CinterForgeServer/Dependencies/LinuxKit/mac/arm64'
            run = builds / 'Servers/Run/Bedrock/CinterForgeCraftMaster'
            run.mkdir(parents=True)
            for name in ('CinterBDSVM', 'cinter-bds-kernel', 'cinter-bds-initrd.img',
                         'cinter-bds-cmdline', 'GuestRuntime/glibc-x86_64/ld-linux-x86-64.so.2',
                         'GuestRuntime/cinter-nethernet-probe', 'CinterBDSNetRelay'):
                path = guest / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'fixture')
            launcher = guest / 'run-mac-bds.sh'
            launcher.write_text('CinterBDSNetRelay CINTER_BDS_NETWORK host-relay')
            with self.assertRaisesRegex(RuntimeError, 'stale'):
                a.mac_bedrock_run_command(builds, run)
            launcher.write_text('CinterBDSNetRelay CINTER_BDS_PROPERTY_PORTS_V1')
            with self.assertRaisesRegex(RuntimeError, 'runtime incomplete'):
                a.mac_bedrock_run_command(builds, run)
            for name in ('bedrock_server', 'server.properties'):
                (run / name).write_bytes(b'fixture')
            self.assertEqual(a.mac_bedrock_run_command(builds, run),
                             (['/bin/sh', str(launcher), str(run)], {}))
            (guest / 'CinterBDSNetRelay').unlink()
            with self.assertRaisesRegex(RuntimeError, 'networking dependency missing'):
                a.mac_bedrock_run_command(builds, run)

    def test_provider_install_preserves_world_and_repairs_corruption(self):
        from data import CinterForgeBedrockAccess as a
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            for target, python, plugin in (
                    ('linux', 'python/bin/python3', 'endstone_mediaplayer.so'),
                    ('win', 'python/python.exe', 'endstone_mediaplayer.dll')):
                with self.subTest(target=target):
                    source = base / target / 'source'
                    run = base / target / 'Run'
                    files = {python: b'python fixture', plugin: b'plugin fixture',
                             'site/endstone/__init__.py': b'package fixture'}
                    for name, data in files.items():
                        path = source / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(data)
                    meta = {'schema': 'cinterforge.terminal.bedrock-display.v1', 'target': target,
                            'files': {name: a._pack_sha256(source / name) for name in files}}
                    # Legacy producer receipt includes metadata which Finder
                    # may rewrite or remove after the receipt was issued.
                    meta['files']['python/.DS_Store'] = '0'*64
                    meta['files']['python/lib/.DS_Store'] = '1'*64
                    meta['files']['python/lib/encodings/__pycache__/__init__.cpython-311.pyc'] = '2'*64
                    meta['files']['site/endstone/stale.pyc'] = '3'*64
                    (source/'site/endstone/stale.pyc').write_bytes(b'changed cache')
                    (source/'python/.DS_Store').write_bytes(b'changed metadata')
                    (source / 'receipt.json').write_text(json.dumps(meta))
                    (source / 'unreceipted').write_text('not part of the provider')
                    world = run / 'worlds/play/level.dat'
                    world.parent.mkdir(parents=True)
                    world.write_bytes(b'played world')
                    plugins = run / 'plugins'
                    plugins.mkdir()
                    (plugins / 'other.plugin').write_bytes(b'other plugin')
                    root = a.prepare_display_provider(source, run, target)
                    self.assertFalse((root / 'enabled').exists())
                    self.assertFalse((root / 'unreceipted').exists())
                    self.assertFalse((root/'python/.DS_Store').exists())
                    self.assertEqual((root/'receipt.json').read_bytes(), (source/'receipt.json').read_bytes())
                    if os.name != 'nt':
                        metadata = source/'python/.DS_Store'
                        metadata.unlink(); metadata.symlink_to(source/python)
                        with self.assertRaisesRegex(RuntimeError, 'Missing or linked Bedrock display dependency'):
                            a._display_provider_members(source, meta, target)
                        metadata.unlink()
                    self.assertEqual((root / python).read_bytes(), files[python])
                    (root / 'launch.py').write_text('application adapter')
                    (root / 'enabled').touch()
                    self.assertEqual(a.prepare_display_provider(source, run, target), root)
                    self.assertTrue((root / 'launch.py').is_file())
                    self.assertFalse((root / 'enabled').exists())
                    (root / plugin).write_bytes(b'corrupt')
                    a.prepare_display_provider(source, run, target)
                    a.install_display_native_plugin(root, run, target)
                    self.assertEqual((plugins / plugin).read_bytes(), files[plugin])
                    self.assertEqual((plugins / 'other.plugin').read_bytes(), b'other plugin')
                    self.assertEqual(world.read_bytes(), b'played world')
                    (root / 'enabled').touch()
                    (source / plugin).write_bytes(b'bad new source')
                    (root / plugin).write_bytes(b'bad cached copy')
                    with self.assertRaisesRegex(RuntimeError, 'Corrupt Bedrock display dependency'):
                        a.prepare_display_provider(source, run, target)
                    self.assertFalse((root / 'enabled').exists())
                    self.assertEqual(world.read_bytes(), b'played world')
                    self.assertEqual((plugins / plugin).read_bytes(), files[plugin])
                    meta['files']['../escape'] = '0' * 64
                    (source / 'receipt.json').write_text(json.dumps(meta))
                    (source / plugin).write_bytes(files[plugin])
                    with self.assertRaisesRegex(RuntimeError, 'Invalid Bedrock display dependency member'):
                        a.prepare_display_provider(source, run, target)
                    self.assertFalse((base / target / 'escape').exists())

    def test_managed_world_copy_preserves_source_and_existing_save(self):
        from data import CinterForgeBedrockAccess as a
        from data import CinterForgeLifecycleBedrock as b
        self.assertIs(b.CinterForgeLifecycleBedrock._safe_world_copy, a.copy_managed_world)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, target = root / 'source', root / 'server/worlds/save'
            (source / 'db').mkdir(parents=True)
            (source / 'level.dat').write_bytes(b'fixture-level')
            (source / 'db/CURRENT').write_bytes(b'fixture-db')
            a.copy_managed_world(source, target)
            self.assertEqual((target / 'db/CURRENT').read_bytes(), b'fixture-db')
            (target / 'level.dat').write_bytes(b'played')
            with self.assertRaisesRegex(RuntimeError, 'already exists'):
                a.copy_managed_world(source, target)
            self.assertEqual((target / 'level.dat').read_bytes(), b'played')
            self.assertEqual((source / 'level.dat').read_bytes(), b'fixture-level')
            self.assertFalse(list(target.parent.glob('world-import-*')))
            if os.name != 'nt':
                (source / 'alias').symlink_to(source / 'level.dat')
                with self.assertRaisesRegex(RuntimeError, 'symlink'):
                    a.copy_managed_world(source, target.parent / 'another')
                self.assertFalse((target.parent / 'another').exists())

    def test_selected_addon_utility_uses_only_selected_items_and_preserves_registry(self):
        from data import CinterForgeBedrockAccess as a
        from zipfile import ZipFile
        import hashlib
        import uuid
        with tempfile.TemporaryDirectory() as temp:
            server = Path(temp)
            world = server / 'worlds/save'
            world.mkdir(parents=True)
            registry = world / 'world_behavior_packs.json'
            unrelated = {'pack_id': str(uuid.uuid4()), 'version': [1, 0, 0]}
            registry.write_text(json.dumps([unrelated]))
            other = server / 'behavior_packs/unrelated'
            (other / 'items').mkdir(parents=True)
            (other / 'manifest.json').write_text(json.dumps({'header': {'uuid': unrelated['pack_id']}}))
            def item(identifier):
                return json.dumps({'minecraft:item': {'description': {'identifier': identifier}}})
            (other / 'items/no.json').write_text(item('cinter:unrelated'))
            selected = str(uuid.uuid4())
            inner = io.BytesIO()
            with ZipFile(inner, 'w') as module:
                module.writestr('manifest.json', json.dumps({'header': {'uuid': selected, 'version': [1, 0, 0]}, 'modules': [{'type': 'data'}]}))
                for index in range(28):
                    module.writestr(f'items/{index}.json', item(f'cinter:item{index:02}'))
                module.writestr('items/vanilla.json', item('minecraft:ignored'))
            addon = server / 'fixture.mcaddon'
            with ZipFile(addon, 'w') as package:
                package.writestr('behavior.mcpack', inner.getvalue())
            record = {'name': 'fixture', 'sha256': hashlib.sha256(addon.read_bytes()).hexdigest(), 'bytes': addon.stat().st_size}
            a.install_selected_world_pack(server, world, record, addon)
            messages = []
            result = a.install_cinter_utility_pack(server, world, report=messages.append)
            self.assertEqual(result, {'items': 28, 'chests': 2, 'enabled': True, 'command': '/function cinter/makechests'})
            pack = next((server / 'behavior_packs').glob('cinterforge_*'))
            function = pack / 'functions/cinter/makechests.mcfunction'
            original = function.read_bytes()
            before = registry.read_bytes()
            lines = original.decode().splitlines()
            self.assertEqual(len(lines), 30)
            self.assertIn('setblock ^2 ^ ^3 chest replace', lines)
            self.assertNotIn('unrelated', original.decode())
            self.assertNotIn('minecraft:', original.decode())
            self.assertIn(unrelated, json.loads(before))
            self.assertTrue(any('CINTER_UTILITY_READY items=28 chests=2' in x for x in messages))
            a.install_cinter_utility_pack(server, world)
            self.assertEqual(function.read_bytes(), original)
            self.assertEqual(registry.read_bytes(), before)
            real_replace = os.replace
            def fail_registry(src, dst):
                if dst == registry:
                    raise OSError('fixture registry write failed')
                return real_replace(src, dst)
            with patch.object(a.os, 'replace', side_effect=fail_registry):
                with self.assertRaisesRegex(OSError, 'fixture registry write failed'):
                    a.install_cinter_utility_pack(server, world)
            self.assertEqual(registry.read_bytes(), before)
            self.assertEqual(function.read_bytes(), original)
            a.install_selected_world_pack(server, world, None)
            self.assertEqual(a.install_cinter_utility_pack(server, world), {'items': 0, 'chests': 0, 'enabled': False})
            self.assertEqual(json.loads(registry.read_bytes()), [unrelated])
            with self.assertRaisesRegex(RuntimeError, 'managed Bedrock world'):
                a.install_cinter_utility_pack(server, server)
            # A save-owned Story pack created before command visibility was
            # explicit is migrated in the runtime copy, not the attached ZIP.
            legacy = server/'legacy-story.zip'
            story_uuid = str(uuid.uuid4())
            old = io.BytesIO()
            with ZipFile(old,'w') as pack:
                pack.writestr('manifest.json',json.dumps({'header':{'uuid':story_uuid,'version':[1,0,0]},'modules':[{'type':'data','version':[1,0,0]}]}))
                pack.writestr('items/gold_coin.json',item('cinter:gold_coin'))
            with ZipFile(legacy,'w') as pack:pack.writestr('BedrockBehavior.mcpack',old.getvalue())
            legacy_bytes=legacy.read_bytes()
            record={'name':'STORY-Fixture','sha256':hashlib.sha256(legacy_bytes).hexdigest(),'bytes':len(legacy_bytes)}
            for _ in range(2):
                a.install_selected_world_pack(server,world,record,legacy,story=True,story_items={'cinter:gold_coin'})
                installed=server/'behavior_packs'/('cinterforge-story-'+story_uuid)
                definition=json.loads((installed/'items/gold_coin.json').read_text())['minecraft:item']['description']
                self.assertEqual(definition,{'identifier':'cinter:gold_coin','menu_category':{'category':'items','is_hidden_in_commands':False}})
                self.assertEqual(json.loads((installed/'manifest.json').read_text())['header']['version'],[1,0,1])
                self.assertEqual(json.loads(registry.read_bytes()),[unrelated,{'pack_id':story_uuid,'version':[1,0,1]}])
                self.assertEqual(legacy.read_bytes(),legacy_bytes)


    def test_package_refresh_keeps_played_world_and_settings(self):
        from data import CinterForgeBedrockAccess as a
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package, run = root / 'package', root / 'run'
            package.mkdir()
            (package / 'bedrock_server').write_bytes(b'old executable')
            (package / 'bedrock_server').chmod(0o755)
            (package / 'server.properties').write_text('level-name=default\n')
            (package / 'receipt.json').write_text(json.dumps({'sha256': 'a'*64, 'version': 'old'}))
            a.sync_package_run_tree(package, run, 'linux', live=lambda: False)
            self.assertEqual((run / 'bedrock_server').read_bytes(), b'old executable')
            (run / 'worlds/played/db').mkdir(parents=True)
            (run / 'worlds/played/db/CURRENT').write_bytes(b'played world')
            (run / 'server.properties').write_text('level-name=played\n')
            marker = run / '.cinter/run-package.json'
            old_receipt = marker.read_bytes()
            (package / 'bedrock_server').write_bytes(b'new executable')
            (package / 'receipt.json').write_text(json.dumps({'sha256': 'b'*64, 'version': 'new'}))
            with self.assertRaisesRegex(RuntimeError, 'Stop Bedrock'):
                a.sync_package_run_tree(package, run, 'linux', live=lambda: True)
            self.assertEqual(marker.read_bytes(), old_receipt)
            self.assertEqual((run / 'bedrock_server').read_bytes(), b'old executable')
            messages = []
            a.sync_package_run_tree(package, run, 'linux', live=lambda: False, report=messages.append)
            self.assertEqual((run / 'bedrock_server').read_bytes(), b'new executable')
            if os.name != 'nt':
                self.assertTrue((run / 'bedrock_server').stat().st_mode & 0o111)
            self.assertEqual((run / 'server.properties').read_text(), 'level-name=played\n')
            self.assertEqual((run / 'worlds/played/db/CURRENT').read_bytes(), b'played world')
            self.assertEqual(json.loads(marker.read_bytes())['sha256'], 'b'*64)
            self.assertTrue(messages)
            self.assertFalse(list(run.glob('bedrock-runtime-*')))
            if os.name != 'nt':
                (package / 'linked').symlink_to(package / 'bedrock_server')
                with self.assertRaisesRegex(RuntimeError, 'Linked Bedrock package'):
                    a.sync_package_run_tree(package, run, 'linux', live=lambda: False)

    @unittest.skipIf(os.name == 'nt', 'LinuxKit library aliases are a Mac/Linux fixture')
    def test_package_refresh_repairs_linuxkit_leaf_aliases_only(self):
        from data import CinterForgeBedrockAccess as a
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package, run = root / 'package', root / 'run'
            lib = Path('.cinter/glibc-x86_64')
            (package / lib).mkdir(parents=True)
            (package / 'bedrock_server').write_bytes(b'official executable')
            (package / 'receipt.json').write_text(json.dumps({'sha256': 'a'*64, 'version': 'pinned'}))
            (package / lib / 'libseccomp.so.2').write_bytes(b'verified library')
            (package / lib / 'libseccomp.so.2.5.4').write_bytes(b'verified library')
            a.sync_package_run_tree(package, run, 'linux', live=lambda: False)
            alias = run / lib / 'libseccomp.so.2'
            marker = run / '.cinter/run-package.json'
            original_receipt = marker.read_bytes()
            (run / 'worlds/played/db').mkdir(parents=True)
            world = run / 'worlds/played/db/CURRENT'
            world.write_bytes(b'played world')
            outside = root / 'outside'
            outside.write_bytes(b'never change this')
            # The launcher can reintroduce a relative alias after every launch.
            # Absolute and dangling leaf links are replaced without opening
            # their targets, even when the package receipt is unchanged.
            for target in ('libseccomp.so.2.5.4', str(outside), 'missing'):
                alias.unlink()
                alias.symlink_to(target)
                with self.assertRaisesRegex(RuntimeError, 'Stop Bedrock'):
                    a.sync_package_run_tree(package, run, 'linux', live=lambda: True)
                self.assertTrue(alias.is_symlink())
                a.sync_package_run_tree(package, run, 'linux', live=lambda: False)
                self.assertFalse(alias.is_symlink())
                self.assertEqual(alias.read_bytes(), b'verified library')
                self.assertEqual(outside.read_bytes(), b'never change this')
                self.assertEqual(world.read_bytes(), b'played world')
                self.assertEqual(marker.read_bytes(), original_receipt)
            # Other runtime leaf links and linked directories are never allowed.
            (package / 'server.properties').write_text('level-name=default')
            (run / 'server.properties').symlink_to(outside)
            with self.assertRaisesRegex(RuntimeError, 'Linked Bedrock runtime destination'):
                a.sync_package_run_tree(package, run, 'linux', live=lambda: False)
            (run / 'server.properties').unlink()
            (run / lib).rename(run / '.cinter/old-libs')
            (run / lib).symlink_to('old-libs', target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, 'Linked Bedrock runtime destination'):
                a.sync_package_run_tree(package, run, 'linux', live=lambda: False)
            self.assertEqual(outside.read_bytes(), b'never change this')
            self.assertEqual(world.read_bytes(), b'played world')

    def test_standalone_offline_install_uses_verified_setup_archive(self):
        from data import CinterForgeLifecycleBedrock as b, CinterForgeBedrockAccess as a
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'Builds'; root.mkdir()
            manager = b.CinterForgeLifecycleBedrock(root, 'linux', app='CinterForgeCraftMaster')
            with self.assertRaises(PermissionError):
                manager.install_from_setup()
            manager.accept(True)
            archive = b.bedrock_archive_path(root, 'linux'); archive.parent.mkdir(parents=True)
            with ZipFile(archive, 'w') as package:
                package.writestr('bedrock_server', b'fixture executable, never launched')
                package.writestr('server.properties', b'level-name=fixture\n')
            pin = dict(b.compatible_bds_entry('linux'), sha256=b._sha256(archive))
            with (patch.object(b, 'compatible_bds_entry', return_value=pin),
                  patch.object(a, 'compatible_bds_entry', return_value=pin),
                  patch.object(b, 'download_official_bedrock') as download,
                  patch.object(manager, '_manifest') as registry):
                manager.install_from_setup()
                self.assertEqual((manager.package/'bedrock_server').read_bytes(), b'fixture executable, never launched')
                with patch.object(manager, '_install_archive_payload', wraps=manager._install_archive_payload) as install:
                    manager.install_from_setup(); install.assert_not_called()
                    (manager.package/'bedrock_server').write_bytes(b'corrupt')
                    manager.install_from_setup(); install.assert_called_once()
                self.assertEqual((manager.package/'bedrock_server').read_bytes(), b'fixture executable, never launched')
                archive.write_bytes(b'corrupt setup archive')
                with self.assertRaisesRegex(RuntimeError, 'Missing or incompatible Setup Bedrock archive'):
                    manager.install_from_setup()
                download.assert_not_called(); registry.assert_not_called()
