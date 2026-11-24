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
            self.assertEqual(set(p.name for p in destination.iterdir()), set(driver.DATA) | set(m.REFERENCE_NAMES) | {'ResourcesNew.json'})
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
