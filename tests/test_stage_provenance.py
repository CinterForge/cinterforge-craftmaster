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
        shutil.copy2(source, data / name)
    return {p.name: driver.sha(p) for p in data.iterdir()}


class StageProvenanceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {'CINTER_CRAFTMASTER_SAVES_ROOT': temp.name})
        env.start()
        self.addCleanup(env.stop)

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


if __name__ == '__main__':
    unittest.main()
