"""Offline data ownership/closure tests. Fixtures are not Minecraft parity evidence."""
from __future__ import annotations
import tempfile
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
            self.assertEqual(set(p.name for p in destination.iterdir()), set(driver.DATA) | set(m.REFERENCE_NAMES) | {'ResourcesNew.json', 'world_artifacts.py'})
            self.assertEqual({p.name: m.digest(p) for p in destination.iterdir()},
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

if __name__ == '__main__':
    unittest.main()
