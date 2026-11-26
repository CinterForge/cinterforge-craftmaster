"""Offline data ownership/closure tests. Fixtures are not Minecraft parity evidence."""
from __future__ import annotations
import tempfile
import io
import tarfile
import os
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from lifecycle import minecraft_data as m
from lifecycle import driver


class ReferenceDataTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {'CINTER_CRAFTMASTER_SAVES_ROOT': temp.name})
        env.start()
        self.addCleanup(env.stop)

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
            m.stage_build_resources(builds, authored, destination, driver.DATA)
            self.assertTrue((destination / 'ResourcesNew.json').is_file())
            self.assertNotEqual(m.digest(draft), m.digest(destination / 'ResourcesNew.json'))
            self.assertEqual({p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file()}, set(driver.DATA) | set(m.REFERENCE_NAMES) | {'ResourcesNew.json', 'world_artifacts.py', 'minecraft_data.py'})
            self.assertEqual({p.relative_to(destination).as_posix(): m.digest(p) for p in destination.rglob('*') if p.is_file()},
                             m.runtime_resource_hashes(builds, authored, driver.DATA))
            self.assertFalse(builds.exists())
            (m.reference_root(builds) / m.REFERENCE_NAMES[0]).write_text('invalid')
            with self.assertRaisesRegex(RuntimeError, 'not provisioned'):
                m.setup_references(builds, print, offline=True)

    def test_offline_setup_never_downloads(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(m,'_download') as download:
            with self.assertRaisesRegex(RuntimeError,'missing or invalid'):
                m.setup_java(Path(temp),print,lambda *a,**kw:None,offline=True)
            download.assert_not_called()

    def test_real_recovered_mappings_preserve_current_indices_and_rules(self):
        authored = driver.REPO / 'data'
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
        path = m.compiled_overlay(authored, print, write=True)
        self.assertEqual(m.compiled_overlay(authored, print), path)
        path.write_text('{}')
        with self.assertRaisesRegex(RuntimeError, 'stale'):
            m.compiled_overlay(authored, print)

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

    def test_smoke_new_world_names_preserve_previous_saves(self):
        saves = driver.java_saves_root()
        previous = saves / driver.JAVA_SMOKE_NAME
        previous.mkdir()
        (previous/'level.dat').write_bytes(b'previous save')
        # A failed/partial generation directory is also occupied.
        (saves / (driver.JAVA_SMOKE_NAME+' 2')).mkdir()
        with patch.object(driver.subprocess, 'check_output', return_value=driver.JAVA_SMOKE_NAME+'\n'):
            self.assertEqual(driver.next_java_smoke_world(Path('cli')), saves/(driver.JAVA_SMOKE_NAME+' 3'))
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
            # Hosting preserves a previously authored server configuration.
            runtime['java_properties'](root, args, generating=False)
            self.assertEqual((root/'server.properties').read_text().splitlines(), properties)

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
        world = driver.java_saves_root() / (driver.JAVA_SMOKE_NAME+' 2')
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
                self.assertFalse(b.CinterForgeLifecycleBedrock(root, 'linux', app='CinterForgeTerminal').accepted())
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
