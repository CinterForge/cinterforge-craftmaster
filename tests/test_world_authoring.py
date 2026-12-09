"""Offline command generation and fixed-project authoring contract tests."""
import copy
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from data import craftu_construct, world_authoring, world_commands


class WorldAuthoringTest(unittest.TestCase):
    def test_command_translation(self):
        self.assertEqual(world_commands.translate_java('/tp Alex 10 64 -5', 'bedrock'), 'tp Alex 10 64 -5')
        self.assertEqual(world_commands.translate_java('weather clear', 'bedrock'), 'weather clear')
        self.assertEqual(world_commands.translate_java('op CinterForgePete', 'bedrock'), 'op CinterForgePete')
        self.assertEqual(world_commands.translate_java('deop CinterForgePete', 'bedrock'), 'deop CinterForgePete')
        with self.assertRaises(ValueError):
            world_commands.translate_java('op @a', 'bedrock')
        with self.assertRaisesRegex(ValueError, 'not supported'):
            world_commands.translate_java('data modify block 0 64 0 value set value 1', 'bedrock')
        with self.assertRaises(ValueError):
            world_commands.translate_java('say test\nstop', 'bedrock')

    def test_native_commands(self):
        target = {'dimension':'overworld','position':[10,64,-20]}
        sign = world_authoring.live_edit_command(dict(target, kind='sign', side='back', lines=['hello','"quote"','line\n2',''], color='blue', glowing=True))
        self.assertIn('if loaded 10 64 -20 if data block 10 64 -20 back_text run data merge block', sign)
        self.assertIn('has_glowing_text:1b', sign)
        self.assertNotIn('\n', sign)
        chest = world_authoring.live_edit_command(dict(target, kind='chest', slot=3, item='minecraft:stone', replacement='minecraft:oak_planks', count=2))
        self.assertIn('item replace block 10 64 -20 container.3 with minecraft:oak_planks 2', chest)
        book = dict(target, kind='book', slot=0, path='0', target='lectern', book_type='written_book', title='Title', author='Author', pages=['one','two'])
        self.assertIn('if block 10 64 -20 minecraft:lectern', world_authoring.live_edit_command(book))
        self.assertIn('pages:[{raw:{text:"one"}},{raw:{text:"two"}}]', world_authoring.live_edit_command(book))
        with self.assertRaisesRegex(ValueError,'Nested books'):
            world_authoring.live_edit_command(dict(book,path='0/1'))

    def test_design_save_and_revision(self):
        project = craftu_construct.craftu_project(Path(__file__).resolve().parents[1])
        if project is None:
            self.skipTest('Current authored world project required')
        builds = craftu_construct.builds_root(project)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); candidate = root/'Project'; world = root/'World'
            world.mkdir(); (candidate/'Data').mkdir(parents=True)
            for path in (project/'Data').glob('*.json'):
                shutil.copy2(path, candidate/'Data'/path.name)
            files,_ = world_authoring.read_design(candidate)
            source = Path(files['world']['source']); (candidate/source).parent.mkdir(parents=True)
            shutil.copy2(project/source,candidate/source)
            self.assertFalse(world_authoring.edit_design(candidate,world,builds,{'operation':'read'})['bound'])
            design = world_authoring.edit_design(candidate,world,builds,{'operation':'bind','origin':[0,64,0],'confirm':True})
            placement = copy.deepcopy(design['files']['layout']['placements'][0]); placement['anchor'][0] += 1
            request = {'operation':'save','file':'layout','address':['placements',0],'value':placement,'revision':design['revisions']['layout']}
            saved = world_authoring.edit_design(candidate,world,builds,request)
            self.assertEqual(saved['files']['layout']['placements'][0]['anchor'],placement['anchor'])
            self.assertEqual(saved['revisions']['people'],design['revisions']['people'])
            with self.assertRaisesRegex(ValueError,'changed on disk'):
                world_authoring.edit_design(candidate,world,builds,request)
            self.assertFalse((world/'level.dat').exists())
            self.assertFalse((world/'region').exists())
