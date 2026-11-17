"""Regression checks: a failed Build can never Stage/Test a stale native executable."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lifecycle import driver


class StageProvenanceTest(unittest.TestCase):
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
            driver.write_json(output / 'receipt.json', receipt)
            with patch.object(driver, 'ROOT', root), patch.object(driver, 'verify_magic'):
                with self.assertRaisesRegex(RuntimeError, 'source/assets changed'):
                    driver.stage('linux')
                receipt['source_sha256'] = driver.build_source_sha256()
                driver.write_json(output / 'receipt.json', receipt)
                self.assertEqual(driver.valid_build('linux')[0], binary)
                receipt.pop('source_sha256')
                driver.write_json(output / 'receipt.json', receipt)
                with self.assertRaisesRegex(RuntimeError, 'source/assets changed'):
                    driver.valid_build('linux')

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
            driver.write_json(output / 'receipt.json', receipt)
            with patch.object(driver, 'ROOT', root), patch.object(driver, 'verify_magic'):
                driver.stage('linux')
                staged_binary, _ = driver.validate_staged('linux')
                self.assertEqual(driver.sha(staged_binary), receipt['sha256'])
                # No source recompile, no current Build receipt: Test must stop.
                (output / 'receipt.json').unlink()
                with self.assertRaisesRegex(RuntimeError, 'No successful current Build'):
                    driver.validate_staged('linux')


if __name__ == '__main__':
    unittest.main()
