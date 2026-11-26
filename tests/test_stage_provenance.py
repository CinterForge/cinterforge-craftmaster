"""Regression checks: a failed Build can never Stage/Test a stale native executable."""
from __future__ import annotations

import tempfile
import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from lifecycle import driver


def fixture_resources(target):
    """Actual authored assets, plus test-only data closure hashes."""
    data = driver.build_runtime_data(target)
    data.mkdir(parents=True)
    for name, source in driver.minecraft_data.authored_runtime_sources(driver.REPO / 'data', driver.DATA).items():
        output = data / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, output)
    return {p.relative_to(data).as_posix(): driver.sha(p) for p in data.rglob('*') if p.is_file()}


class StageProvenanceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {'CINTER_CRAFTMASTER_SAVES_ROOT': temp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_invalid_explicit_leveldb_checkout_invalidates_setup_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt = root / 'Setup/mac.json'
            driver.write_json(receipt, {'schema': 'cinterforge.craftmaster.setup.v1'})
            with (patch.object(driver, 'ROOT', root),
                  patch.dict(os.environ, {'CINTER_LEVELDB_SOURCE': str(root / 'missing')}),
                  patch.object(driver, 'setup_minecraft_data', return_value=(None, {})) as java_setup):
                with self.assertRaisesRegex(RuntimeError, 'Incomplete LevelDB source checkout'):
                    driver.setup('mac')
                java_setup.assert_called_once()
                self.assertFalse(receipt.exists())

    def test_failed_build_invalidates_previous_success_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt = root / 'Build/linux/receipt.json'
            driver.write_json(receipt, {'schema': 'cinterforge.craftmaster.build.v2'})
            with (patch.object(driver, 'ROOT', root),
                  patch.object(driver, 'validate_setup', side_effect=RuntimeError('compile prerequisites absent'))):
                with self.assertRaisesRegex(RuntimeError, 'compile prerequisites absent'):
                    driver.build('linux')
                self.assertFalse(receipt.exists())
                with self.assertRaisesRegex(RuntimeError, 'No successful current Build'):
                    driver.stage('linux')
                with self.assertRaisesRegex(RuntimeError, 'No successful current Build'):
                    driver.validate_staged('linux')

    def test_build_receipt_rejects_changed_source_and_incomplete_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'Build/linux'
            output.mkdir(parents=True)
            binary = output / 'CinterForgeCraftMaster'
            binary.write_bytes(b'test-native-build')
            receipt = {'schema': 'cinterforge.craftmaster.build.v2',
                       'version': driver.VERSION, 'platform': 'linux',
                       'filename': binary.name, 'converter_linked': True,
                       'sha256': driver.sha(binary), 'bytes': binary.stat().st_size,
                       'source_sha256': 'stale'}
            receipt['resources'] = fixture_resources('linux')
            driver.write_json(output / 'receipt.json', receipt)
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'verify_magic'),
                  patch.object(driver.minecraft_data, 'runtime_resource_hashes', return_value=receipt['resources'])):
                with self.assertRaisesRegex(RuntimeError, 'source/assets changed'):
                    driver.stage('linux')
                receipt['source_sha256'] = driver.build_source_sha256()
                driver.write_json(output / 'receipt.json', receipt)
                self.assertEqual(driver.valid_build('linux')[0], binary)
                receipt.pop('source_sha256')
                driver.write_json(output / 'receipt.json', receipt)
                with self.assertRaisesRegex(RuntimeError, 'source/assets changed'):
                    driver.valid_build('linux')

    def test_only_world_publish_may_use_verified_previous_publisher(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); output = root/'Build/linux'; output.mkdir(parents=True)
            binary = output/'CinterForgeCraftMaster'; binary.write_bytes(b'test-native-build')
            with patch.object(driver,'ROOT',root), patch.object(driver,'verify_magic'):
                current = fixture_resources('linux')
                data = driver.build_runtime_data('linux')
                (data/'world_artifacts.py').write_bytes(b'previous publisher')
                resources = {**current,'world_artifacts.py':driver.sha(data/'world_artifacts.py')}
                receipt = {'schema':'cinterforge.craftmaster.build.v2','version':driver.VERSION,
                           'platform':'linux','filename':binary.name,'converter_linked':True,
                           'sha256':driver.sha(binary),'bytes':binary.stat().st_size,
                           'source_sha256':driver.build_source_sha256(publisher_hash=resources['world_artifacts.py']),
                           'resources':resources}
                driver.write_json(output/'receipt.json',receipt)
                with patch.object(driver.minecraft_data,'runtime_resource_hashes',return_value=current):
                    with self.assertRaisesRegex(RuntimeError,'source/assets changed'):
                        driver.valid_build('linux')
                    self.assertEqual(driver.valid_build('linux',allow_publisher_update=True)[0],binary)
                    with patch.object(driver,'build_source_sha256',return_value='different native source'):
                        with self.assertRaisesRegex(RuntimeError,'source/assets changed'):
                            driver.valid_build('linux',allow_publisher_update=True)
                    (data/'world_artifacts.py').write_bytes(b'corrupt previous publisher')
                    with self.assertRaisesRegex(RuntimeError,'resource integrity failure'):
                        driver.valid_build('linux',allow_publisher_update=True)

    def test_stage_and_test_share_current_build_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'Build/linux'
            output.mkdir(parents=True)
            binary = output / 'CinterForgeCraftMaster'
            binary.write_bytes(b'test-native-build')
            receipt = {'schema': 'cinterforge.craftmaster.build.v2',
                       'version': driver.VERSION, 'platform': 'linux',
                       'filename': binary.name, 'converter_linked': True,
                       'sha256': driver.sha(binary), 'bytes': binary.stat().st_size,
                       'source_sha256': driver.build_source_sha256()}
            receipt['resources'] = fixture_resources('linux')
            driver.write_json(output / 'receipt.json', receipt)
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'verify_magic'),
                  patch.object(driver.minecraft_data, 'runtime_resource_hashes', return_value=receipt['resources'])):
                driver.stage('linux')
                staged_binary, _ = driver.validate_staged('linux')
                self.assertEqual(driver.sha(staged_binary), receipt['sha256'])
                accepted_path = driver.acceptance_root('linux') / 'acceptance.json'
                accepted = {'schema':'cinterforge.craftmaster.acceptance.v1', 'target':'linux',
                            'version':driver.VERSION, 'binary_sha256':receipt['sha256'],
                            'resources':receipt['resources'], 'result':{'status':'PASS'}}
                driver.write_json(accepted_path, accepted)
                driver.stage('linux')
                self.assertEqual(__import__('json').loads(accepted_path.read_text()), accepted)
                binary.write_bytes(b'new native build')
                receipt.update(sha256=driver.sha(binary), bytes=binary.stat().st_size)
                driver.write_json(output/'receipt.json', receipt)
                driver.stage('linux')
                self.assertFalse(accepted_path.exists())
                # No source recompile, no current Build receipt: Test must stop.
                (output / 'receipt.json').unlink()
                with self.assertRaisesRegex(RuntimeError, 'No successful current Build'):
                    driver.validate_staged('linux')

    def test_package_requires_native_and_incremental_acceptance_and_exact_stage(self):
        from zipfile import ZipFile
        import stat
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = root / 'Stage/linux'
            binary = stage / 'bin/CinterForgeCraftMaster'
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'\x7fELF' + b'fixture' * 300)
            binary.chmod(0o755)
            data = stage / 'data'
            data.mkdir()
            (data / 'fixture.json').write_text('{}')
            files = {p.relative_to(stage).as_posix(): driver.sha(p) for p in stage.rglob('*') if p.is_file()}
            driver.write_json(stage / 'manifest.json', {'schema': 'cinterforge.craftmaster.stage.v1',
                'platform': 'linux', 'version': driver.VERSION, 'files': files})
            with patch.object(driver, 'ROOT', root), patch.object(driver, 'validate_staged', return_value=(binary, data)):
                receipt = driver.acceptance_root('linux') / 'acceptance.json'
                with self.assertRaisesRegex(RuntimeError, 'acceptance has not passed'):
                    driver.package('linux')
                accepted = {'schema': 'cinterforge.craftmaster.acceptance.v1', 'target': 'linux',
                            'version': driver.VERSION, 'binary_sha256': driver.sha(binary),
                            'resources': {'fixture.json': files['data/fixture.json']},
                            'result': {'status': 'PASS'}}
                driver.write_json(receipt, accepted)
                with self.assertRaisesRegex(RuntimeError, 'acceptance is stale'):
                    driver.package('linux')
                accepted['result']['incremental'] = {'status': 'PASS'}
                driver.write_json(receipt, accepted)
                (stage / 'unlisted').write_text('not part of Stage')
                with self.assertRaisesRegex(RuntimeError, 'inventory differs'):
                    driver.package('linux')
                (stage / 'unlisted').unlink()
                result = driver.package('linux')
                archive = root / 'Distribution' / result['filename']
                self.assertEqual(driver.sha(archive), result['sha256'])
                with ZipFile(archive) as package:
                    self.assertEqual(set(package.namelist()), {'CinterForgeCraftMaster/' + name for name in files} | {'CinterForgeCraftMaster/manifest.json'})
                    mode = package.getinfo('CinterForgeCraftMaster/bin/CinterForgeCraftMaster').external_attr >> 16
                    self.assertTrue(mode & stat.S_IXUSR)

    def test_cross_target_integrity_skip_does_not_erase_valid_native_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt = driver.acceptance_root('win') / 'acceptance.json'
            driver.write_json(receipt, {'existing': 'native test fixture receipt'})
            with patch.object(driver, 'validate_staged', return_value=(root/'bin', root/'data')), patch.object(driver, 'native_target', return_value='mac'):
                driver.test('win')
                self.assertEqual(__import__('json').loads(receipt.read_text()), {'existing': 'native test fixture receipt'})


if __name__ == '__main__':
    unittest.main()


class HostingDispatchTest(unittest.TestCase):
    def test_local_commands_reuse_verified_owner(self):
        binary, data, world = Path('/native/bin'), Path('/native/data'), Path('/saves/Candlewood')
        with (patch.object(driver, 'validate_staged', return_value=(binary, data)) as staged,
              patch.object(driver, 'discover_java_worlds', return_value=[{'name': 'Candlewood'}]) as scan,
              patch.object(driver, 'select_java_world', return_value=(world, ['overworld'], 'Candlewood')) as select,
              patch.object(driver, 'convert_selected_world', return_value={'mcworld': 'world.mcworld', 'viewer': 'map.htm'}) as convert):
            driver.dispatch(['worlds', 'local'])
            scan.assert_called_once_with(binary)
            driver.dispatch(['convert', 'Candlewood'])
            select.assert_called_once_with(binary, 'Candlewood')
            convert.assert_called_once_with(binary, data, world, ['overworld'], 'Candlewood')
            self.assertEqual(staged.call_count, 2)

    def test_java_start_requires_verified_jar_and_uses_existing_controller(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            world = root / 'saves' / 'Candlewood'; world.mkdir(parents=True)
            binary = root / 'bin'; data = root / 'data'; java = root / 'java'; java.touch()
            server = root / 'Server/Java'; server.mkdir(parents=True)
            jar = server / f'minecraft_server_{driver.minecraft_data.JAVA_VERSION}.jar'
            jar.write_bytes(b'fixture')
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'native_target', return_value='linux'),
                  patch.object(driver, 'validate_staged', return_value=(binary, data)),
                  patch.object(driver, 'select_java_world', return_value=(world, ['overworld'], 'Candlewood')),
                  patch.object(driver.java_runtime, 'native_target', return_value=('linux', 'x64')),
                  patch.object(driver.java_runtime, 'verify_jdk', return_value=java) as verify,
                  patch.object(driver.java_runtime, 'provision_jdk') as acquire,
                  patch.object(driver.minecraft_data, '_download') as download,
                  patch.object(driver.minecraft_data, 'SERVER_SHA1', driver.minecraft_data.digest(jar, 'sha1')),
                  patch.object(driver, 'run_command') as launch):
                with self.assertRaisesRegex(RuntimeError, 'EULA acceptance is required'):
                    driver.dispatch(['start', 'java', 'Candlewood'])
                launch.assert_not_called(); verify.assert_not_called()
                driver.minecraft_data.require_java_eula(server, interactive=True, input_fn=lambda _: 'accept')
                driver.dispatch(['start', 'java', 'Candlewood', '--check'])
                command = launch.call_args.args[0]
                self.assertEqual(command[2:4], [str(data / 'java_server.py'), 'serve'])
                self.assertEqual(command[command.index('--world')+1], str(world))
                self.assertEqual(command[command.index('--java')+1], str(java))
                self.assertEqual(command[command.index('--memory-mib')+1], '2048')
                self.assertIn('--check', command)
                launch.reset_mock()
                jar.write_bytes(b'wrong')
                with self.assertRaisesRegex(RuntimeError, 'server dependency missing or incompatible'):
                    driver.dispatch(['start', 'java', 'Candlewood'])
                launch.assert_not_called()
                acquire.assert_not_called(); download.assert_not_called()

    def test_native_java_setup_uses_owner_and_reuses_reference_jar(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); java = root / 'jdk/bin/java'
            reference = root / 'reference'; reference.mkdir()
            jar = reference / f'minecraft_server_{driver.minecraft_data.JAVA_VERSION}.jar'
            jar.write_bytes(b'fixture')
            server = root / 'Server/Java'
            driver.minecraft_data.require_java_eula(server, interactive=True, input_fn=lambda _: 'accept')
            def setup_data(*args, **kwargs):
                self.assertEqual(os.environ['CINTER_CRAFTMASTER_JAVA'], str(java))
                return {'java': 'verified'}
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'native_target', return_value='linux'),
                  patch.object(driver.java_runtime, 'native_target', return_value=('linux', 'x64')),
                  patch.object(driver.java_runtime, 'provision_jdk', return_value=java) as provision,
                  patch.object(driver.minecraft_data, 'setup_data', side_effect=setup_data),
                  patch.object(driver.minecraft_data, 'java_root', return_value=reference),
                  patch.object(driver.minecraft_data, 'SERVER_SHA1', driver.minecraft_data.digest(jar, 'sha1')),
                  patch.object(driver.minecraft_data, '_download') as download,
                  patch.dict(os.environ, {'CINTER_CRAFTMASTER_JAVA': 'previous'})):
                _, result = driver.setup_minecraft_data('linux', offline=False)
                self.assertEqual(result, {'java': 'verified'})
                self.assertEqual(os.environ['CINTER_CRAFTMASTER_JAVA'], 'previous')
                self.assertEqual((server/jar.name).read_bytes(), jar.read_bytes())
                provision.assert_called_once_with(server, 'linux', 'x64', driver.minecraft_data, execute=True)
                download.assert_not_called()

    def test_unfinished_modes_fail_before_touching_world(self):
        with patch.object(driver, 'validate_staged') as staged:
            with self.assertRaisesRegex(RuntimeError, 'Standalone Bedrock hosting'):
                driver.dispatch(['start', 'bedrock', 'Candlewood', '--pack', 'Pack'])
            with self.assertRaisesRegex(RuntimeError, 'Explicit Java datapack selection'):
                driver.dispatch(['start', 'java', 'Candlewood', '--pack', 'Pack'])
            staged.assert_not_called()
