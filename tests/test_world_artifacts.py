"""Offline publication acceptance: actual small PFF, Bedrock zip and viewer assets.
No synthetic success path in the converter; this exercises only the publisher.
"""
from __future__ import annotations

import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lifecycle import driver
from lifecycle.world_artifacts import ATLAS_ASSETS, VIEWER, inspect_pff, validated_worlds, viewer_html

# Valid tiny PNG, used only for offline publisher/format tests.
PNG = bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b49444154789c636000020000050001a5f645400000000049454e44ae426082')


def make_world(root: Path, name='Candlewood') -> Path:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / (name + '.png')).write_bytes(PNG)
    with ZipFile(directory / (name + '.mcworld'), 'w') as z:
        z.writestr('level.dat', b'level')
        z.writestr('db/CURRENT', b'MANIFEST-000001\n')
        z.writestr('db/MANIFEST-000001', b'fixture')
    # Header matches the C++ PFF writer: one base tile and one 64-bit end offset.
    header = bytearray(1064)
    for offset, value in ((4, 106), (108, 512), (116, 4), (124, 1), (1052, 1), (1056, 1)):
        struct.pack_into('>I', header, offset, value)
    with (directory / (name + '.pff')).open('wb') as f:
        f.write(header)
        f.write(struct.pack('>Q', 1064 + 8 + len(PNG)))
        f.write(PNG)
    (directory / (name + '.htm')).write_text(viewer_html(name), encoding='utf-8')
    for asset in (VIEWER, *ATLAS_ASSETS):
        (directory / asset).write_bytes((Path(driver.REPO) / 'data' / asset).read_bytes())
    return directory


def make_web_map(source: Path, name='Sample') -> Path:
    local = source / 'CinterForge'
    result = make_world(local / 'Worlds', name)
    maps = local / 'Maps' / source.name
    maps.mkdir(parents=True)
    uuid = '00000000-0000-0000-0000-000000000001'
    (maps / 'MapPlayers.json').write_text(json.dumps({'players':[
        {'uuid':uuid,'playerName':'Player','dimension':'overworld','hasPosition':True,
         'posX':0,'posY':64,'posZ':0}]}))
    (maps / 'MapAnnotations.json').write_text(json.dumps({
        'village:overworld:120:120':{'hidden':True}, 'player:'+uuid:{'number':1}}))
    profiles = maps / 'Profiles'; profiles.mkdir()
    (profiles / (uuid+'.json')).write_text(json.dumps({'name':'RealPlayer','skin':True}))
    (profiles / (uuid+'.png')).write_bytes(PNG)
    for dimension in ('Overworld', 'Nether', 'End'):
        if dimension != 'Overworld':
            for suffix in ('.pff','.png'):
                (result / (name+' '+dimension+suffix)).write_bytes((result / (name+suffix)).read_bytes())
        base = maps / dimension
        depth = base / (source.name+' Zoomify') / 'Layers' / 'DepthY'
        depth.mkdir(parents=True)
        (depth / 'r.0.0.bin').write_bytes(struct.pack('<h',64)*512*512)
        progress = depth.parents[1] / 'TileGroup0'; progress.mkdir()
        (progress / '0-0-0.png').write_bytes(PNG)
        (base / 'LiveMap POIs.json').write_text(json.dumps({'originX':0,'originZ':0,'volumes':[]}))
        villages = [{'bellX':x,'bellZ':x,'minX':x-4,'minZ':x-4,'maxX':x+4,'maxZ':x+4,'villagerCount':3} for x in (0,120)] if dimension == 'Overworld' else []
        (base / (source.name+' POIs.json')).write_text(json.dumps({'villages':villages,
            'chests':[{'x':0,'y':64,'z':0,'contents':[{'item':'minecraft:diamond','count':2}]},
                      {'x':120,'y':64,'z':120,'contents':[{'item':'minecraft:emerald','count':3}]}] if dimension=='Overworld' else [],
            'signs':[{'x':0,'y':64,'z':0,'lines':['Welcome','','','']}],
            'books':[{'x':0,'y':64,'z':0,'title':'Journal','pages':['Hello world']}]}))
    return result


class CachePurgeTest(unittest.TestCase):
    def test_full_bucket_host_purge_and_failure(self):
        import io
        from lifecycle import r2_transport as r2
        for bucket, host in [('cinterforge', 'cinterforge.ucreg.io'),
                             ('cdn-assets-dev', 'cdn-dev.ucreg.io')]:
            cfg = {'bucket': bucket, 'cache_zone_id': 'a' * 32, 'cache_api_token': 'fixture-token'}
            with patch.dict('os.environ', {'CINTERFORGE_SETUP_DISABLE_UPLOADS': '0'}), patch(
                    'urllib.request.urlopen', return_value=io.BytesIO(b'{"success":true}')) as send:
                r2.purge_bucket_cache(cfg)
                req = send.call_args.args[0]
                self.assertEqual(req.get_method(), 'POST')
                self.assertEqual(req.full_url, 'https://api.cloudflare.com/client/v4/zones/' + 'a' * 32 + '/purge_cache')
                self.assertEqual(json.loads(req.data), {'hosts': [host]})
                self.assertEqual(req.get_header('Authorization'), 'Bearer fixture-token')
            with patch.dict('os.environ', {'CINTERFORGE_SETUP_DISABLE_UPLOADS': '0'}), patch(
                    'urllib.request.urlopen', return_value=io.BytesIO(b'{"success":false}')):
                with self.assertRaisesRegex(RuntimeError, 'rejected cache purge'):
                    r2.purge_bucket_cache(cfg)
        with patch.dict('os.environ', {}, clear=True), patch('urllib.request.urlopen') as send:
            with self.assertRaisesRegex(RuntimeError, 'requires cache_zone_id'):
                r2.purge_bucket_cache({'bucket': 'cinterforge'})
            send.assert_not_called()


class WorldArtifactsTest(unittest.TestCase):
    def test_standalone_pff_output_preserves_java_package(self):
        from lifecycle.world_artifacts import package_java_world, prepare_web_output, sha256
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / 'Sample # (Sample)'
            source.mkdir(); (source/'level.dat').write_bytes(b'fixture')
            (source/'region').mkdir(); (source/'region/r.0.0.mca').write_bytes(b'fixture')
            result = make_web_map(source)
            scratch = source/'CinterForge/Publication-test'; scratch.mkdir()
            before = package_java_world(source, 'Sample', scratch/'before.zip')
            output = prepare_web_output(source, 'Sample', scratch)
            self.assertEqual(output,source/'CinterForge/Output')
            for pff in result.glob('*.pff'):
                self.assertEqual(sha256(pff),sha256(output/pff.name))
            self.assertEqual(len(list(output.glob('*.pff'))),3)
            self.assertFalse(any('Zoomify' in p.name or 'TileGroup' in p.name for p in output.rglob('*')))
            html = (output/'Sample.htm').read_text()
            self.assertIn('data-read-only="true"',html)
            for script in (VIEWER, 'CinterForgeAtlas.js'):
                self.assertIn(f'src="{script}?v={sha256(output/script)}"',html)
            self.assertIn('href="../../catalog.json" data-java-world="Sample"',html)
            self.assertNotIn('href="Sample.mcworld" download',html)
            self.assertIn('href="Sample.mcworld" download', viewer_html('Sample'))
            self.assertIn('data-map-base="Maps/Sample%20%23%20%28Sample%29/Overworld/"',html)
            self.assertNotIn('../../Maps/',html)
            maps = output/'Maps'/source.name
            self.assertTrue((maps/'Overworld/DepthY/r.0.0.bin').is_file())
            self.assertEqual(json.loads((maps/'MapCapabilities.json').read_text()),{'editable':False})
            uid = '00000000-0000-0000-0000-000000000001'
            self.assertEqual(json.loads((maps/'Profiles'/ (uid+'.json')).read_text())['skin'],'Profiles/'+uid+'.png')
            after = package_java_world(source,'Sample',scratch/'after.zip')
            self.assertEqual(before,after)
            with ZipFile(scratch/'after.zip') as z:
                self.assertFalse(any(n.startswith('CinterForge/Output/') for n in z.namelist()))
                self.assertTrue(any('TileGroup0/' in n for n in z.namelist()))

    def test_share_metadata_uses_generated_map_and_selected_channel(self):
        from html.parser import HTMLParser
        from urllib.parse import quote
        from lifecycle.world_artifacts import prepare_web_output, set_atlas_share_metadata, sha256
        class Metadata(HTMLParser):
            def __init__(self, html):
                super().__init__(); self.tags = {}; self.feed(html)
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'meta' and 'content' in attrs:
                    key = attrs.get('property', attrs.get('name'))
                    if key in self.tags:
                        raise AssertionError('Duplicate share tag: ' + key)
                    self.tags[key] = attrs['content']
        with tempfile.TemporaryDirectory() as temp:
            name = 'Sample & Friends'; source = Path(temp) / 'Sample'; source.mkdir()
            result = make_web_map(source)
            scratch = source / 'CinterForge/Publication-test'; scratch.mkdir()
            output = prepare_web_output(source, 'Sample', scratch, public_name=name, atlas_only=True)
            image = output / (name + '.png'); page = output / (name + '.htm')
            self.assertEqual(image.read_bytes(), (result / 'Sample.png').read_bytes())
            for host, channel in (('cdn-dev.ucreg.io', ''), ('cinterforge.ucreg.io', '/beta'), ('cinterforge.ucreg.io', '')):
                base = 'https://' + host + '/CinterForgeCraftMaster/Worlds' + channel + '/' + quote(name, safe='') + '/Output'
                urls = set_atlas_share_metadata(output, name, base)
                html = page.read_text('utf-8'); tags = Metadata(html).tags
                self.assertEqual(tags['og:title'], name + ' | CinterForge Atlas')
                self.assertEqual(tags['og:url'], base + '/' + quote(page.name, safe=''))
                self.assertEqual(tags['og:image'], base + '/' + quote(image.name, safe='') + '?v=' + sha256(image))
                self.assertEqual(tags['og:image'], tags['twitter:image'])
                self.assertEqual(tags['og:image:type'], 'image/png')
                self.assertEqual(tags['twitter:card'], 'summary_large_image')
                self.assertEqual((tags['og:image:width'], tags['og:image:height']), ('1', '1'))
                self.assertEqual(urls[image.name], tags['og:image'])
                self.assertIn('data-read-only="true"', html)
                self.assertEqual(json.loads((output/'AtlasManifest.json').read_text())['files'][page.name]['sha256'], sha256(page))
                set_atlas_share_metadata(output, name, base)
                self.assertEqual(html, page.read_text('utf-8'))

    def test_optional_world_soundtrack_publication_and_java_package(self):
        from lifecycle.world_artifacts import package_java_world, prepare_web_output
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'Sample'; source.mkdir()
            (source/'level.dat').write_bytes(b'fixture')
            (source/'region').mkdir(); (source/'region/r.0.0.mca').write_bytes(b'fixture')
            make_web_map(source)
            local = source / 'CinterForge'
            sounds = local / 'Sounds'; sounds.mkdir()
            (sounds/'Atlas.mp3').write_bytes(b'ID3-atlas-fixture')
            (sounds/'Updating.mp3').write_bytes(b'ID3-update-fixture')
            (sounds/'Unrelated.mp3').write_bytes(b'private')
            scratch = local/'Publication-test'; scratch.mkdir()
            package_java_world(source, 'Sample', scratch/'save.zip')
            with ZipFile(scratch/'save.zip') as z:
                for name in ('Atlas.mp3','Updating.mp3'):
                    self.assertEqual(z.read('CinterForge/Sounds/'+name), (sounds/name).read_bytes())
            output = prepare_web_output(source, 'Sample', scratch)
            self.assertEqual(json.loads((output/'Sounds/Tracks.json').read_text()),
                             {'tracks':['Atlas.mp3','Updating.mp3'], 'updating':False})
            manifest = json.loads((output/'AtlasManifest.json').read_text())['files']
            for name in ('Atlas.mp3','Updating.mp3'):
                self.assertEqual((output/'Sounds'/name).read_bytes(), (sounds/name).read_bytes())
                self.assertIn('Sounds/'+name, manifest)
            self.assertFalse((output/'Sounds/Unrelated.mp3').exists())
            (sounds/'Atlas.mp3').unlink(); (sounds/'Updating.mp3').unlink()
            output = prepare_web_output(source, 'Sample', scratch)
            self.assertEqual(json.loads((output/'Sounds/Tracks.json').read_text())['tracks'], [])
            self.assertFalse((output/'Sounds/Atlas.mp3').exists())

    def test_standalone_http_relative_paths_and_pff_ranges(self):
        from functools import partial
        from http.server import ThreadingHTTPServer
        from html.parser import HTMLParser
        from threading import Thread
        from urllib.parse import quote, urljoin
        from urllib.request import Request, urlopen
        from data.preview import RangeHandler
        from lifecycle.world_artifacts import prepare_web_output
        class QuietHandler(RangeHandler):
            def log_message(self, *args): pass
        class Links(HTMLParser):
            def __init__(self): super().__init__(); self.urls=[]; self.bases=[]
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                self.urls.extend(attrs[key] for key in ('src','data-pff') if key in attrs)
                if 'data-map-base' in attrs: self.bases.append(attrs['data-map-base'])
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/'nested/beta/Sample # (Sample)'; source.mkdir(parents=True)
            result=make_web_map(source); scratch=source/'CinterForge/Publication-test'; scratch.mkdir()
            output=prepare_web_output(source,'Sample',scratch)
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(QuietHandler,directory=str(root)))
            thread=Thread(target=server.serve_forever,daemon=True); thread.start()
            try:
                url=f'http://127.0.0.1:{server.server_port}/'+quote((output/'Sample.htm').relative_to(root).as_posix(),safe='/')
                with urlopen(url,timeout=5) as response: html=response.read().decode()
                links=Links(); links.feed(html)
                for rel in links.urls:
                    target=urljoin(url,rel)
                    self.assertTrue(target.startswith(url.rsplit('/',1)[0]+'/'))
                    if rel.endswith('.pff'):
                        with urlopen(Request(target,headers={'Range':'bytes=0-1063'}),timeout=5) as response:
                            self.assertEqual(response.status,206)
                            self.assertEqual(len(response.read()),1064)
                        with urlopen(Request(target,headers={'Range':'bytes=1064-1071'}),timeout=5) as response:
                            self.assertEqual(response.status,206)
                            end=struct.unpack('>Q',response.read())[0]
                        with urlopen(Request(target,headers={'Range':f'bytes=1072-{end-1}'}),timeout=5) as response:
                            self.assertEqual(response.status,206); self.assertEqual(response.read(),PNG)
                    else:
                        with urlopen(target,timeout=5) as response:
                            self.assertEqual(response.status,200); response.read()
                for base in links.bases:
                    for rel in ('LiveMap%20POIs.json',quote(source.name+' POIs.json',safe=''),'DepthY/r.0.0.bin','../MapPlayers.json','../MapAnnotations.json'):
                        with urlopen(urljoin(urljoin(url,base),rel),timeout=5) as response:
                            self.assertEqual(response.status,200); self.assertTrue(response.read())
            finally:
                server.shutdown(); server.server_close(); thread.join()

    def test_web_output_upload_is_separate_and_incremental(self):
        from lifecycle.world_artifacts import prepare_web_output, upload_web_output
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/'Sample'; source.mkdir(); make_web_map(source)
            scratch = source/'CinterForge/Publication-test'; scratch.mkdir()
            output = prepare_web_output(source,'Sample',scratch)
            prefix='CinterForgeCraftMaster/Worlds/beta/Sample/Output'
            remote={}; uploads=[]
            def listing(cfg,prefix):
                return {k[len(prefix)+1:]:{'size':len(v)} for k,v in remote.items() if k.startswith(prefix+'/')}
            def put(cfg,key,path):
                uploads.append(key);remote[key]=path.read_bytes()
            with (patch('lifecycle.r2_transport._list_remote',side_effect=listing),
                  patch('lifecycle.r2_transport._cache_purge_settings'),
                  patch('lifecycle.r2_transport.purge_bucket_cache'),
                  patch('lifecycle.r2_transport._put_file',side_effect=put),
                  patch('lifecycle.r2_transport._request',side_effect=lambda cfg,method,*,key:(200,{},remote[key]))):
                upload_web_output({},prefix,output)
                self.assertTrue(all(k.startswith(prefix+'/') for k in uploads))
                self.assertEqual(len([k for k in uploads if k.endswith('.pff')]),3)
                uploads.clear(); upload_web_output({},prefix,output)
                self.assertEqual(uploads,[prefix+'/AtlasManifest.json'])
                # A missing remote PFF is repaired rather than skipped.
                del remote[prefix+'/Sample.pff']; uploads.clear()
                upload_web_output({},prefix,output)
                self.assertIn(prefix+'/Sample.pff',uploads)

    def test_validate_complete_world_and_pff_index(self):
        with tempfile.TemporaryDirectory() as temp:
            world = make_world(Path(temp))
            output = validated_worlds(Path(temp))
            self.assertEqual(set(output), {'Candlewood'})
            self.assertEqual(output['Candlewood']['map'], {'width': 1, 'height': 1, 'tiles': 1})
            self.assertEqual(inspect_pff(world / 'Candlewood.pff')['tiles'], 1)

    def test_conversion_validation_uses_explicit_staged_template(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            local = root / 'Candlewood' / 'CinterForge'
            worlds = local / 'Worlds'
            world = make_world(worlds)
            maps = local / 'Maps'
            dim = maps / 'Candlewood' / 'Overworld'
            tiles = dim / 'Candlewood Zoomify'
            (tiles / 'TileGroup0').mkdir(parents=True)
            (tiles / 'ImageProperties.xml').write_text('<IMAGE_PROPERTIES/>')
            (tiles / 'TileGroup0/0-0-0.png').write_bytes(PNG)
            (dim / 'Candlewood Zoomify.pff').write_bytes((world / 'Candlewood.pff').read_bytes())
            staged = root / 'Stage' / 'data'
            staged.mkdir(parents=True)
            template = staged / 'world-template.htm'
            template.write_text((driver.REPO / 'data/world-template.htm').read_text(encoding='utf-8') + '\n<!-- staged template -->\n', encoding='utf-8')
            html = world / 'Candlewood.htm'
            html.write_text(viewer_html('Candlewood', template_path=template), encoding='utf-8')
            result = driver.verify_converted_world(maps, worlds, 'Candlewood', 'Candlewood', ['overworld'], data=staged)
            self.assertEqual(result['map'], {'width': 1, 'height': 1, 'tiles': 1})
            # Default validation must still reject a different template.
            with self.assertRaisesRegex(RuntimeError, 'HTML is stale'):
                validated_worlds(worlds)
            # Explicit staged validation must still reject stale HTML.
            html.write_text(viewer_html('Candlewood'), encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, 'HTML is stale'):
                driver.verify_converted_world(maps, worlds, 'Candlewood', 'Candlewood', ['overworld'], data=staged)

    def test_town_vocabulary_is_validated_and_required(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sources = driver.minecraft_data.authored_runtime_sources(driver.REPO/'data', driver.DATA)
            for asset, source in sources.items():
                (root / asset).parent.mkdir(parents=True, exist_ok=True)
                (root / asset).write_bytes(source.read_bytes())
            driver.asset_check(root)
            # Model an incomplete incremental overlay: even if the source
            # inventory was computed after the missing member disappeared,
            # Setup must diagnose that exact required entrypoint.
            missing = 'java_object_datapack/data/cinterforge/function/terminal/place/xl.mcfunction'
            (root / missing).unlink()
            with patch.object(driver, 'DATA', tuple(n for n in driver.DATA if n != missing)):
                with self.assertRaisesRegex(RuntimeError, missing):
                    driver.asset_check(root)
            (root / missing).write_bytes(sources[missing].read_bytes())
            atlas = 'java_object_resources/assets/minecraft/atlases/items.json'
            (root / atlas).unlink()
            with patch.object(driver, 'DATA', tuple(n for n in driver.DATA if n != atlas)):
                with self.assertRaisesRegex(RuntimeError, atlas):
                    driver.asset_check(root)
            (root / atlas).write_bytes(sources[atlas].read_bytes())
            (root / 'TownNames.json').write_text('{"prefixes":[],"suffixes":["wood"]}')
            with self.assertRaisesRegex(RuntimeError, 'TownNames.json'):
                driver.asset_check(root)
        with tempfile.TemporaryDirectory() as temp:
            world = make_world(Path(temp))
            (world / 'TownNames.json').unlink()
            with self.assertRaisesRegex(RuntimeError, 'TownNames.json'):
                validated_worlds(Path(temp))

    def test_dimension_pairs_and_navigation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            world = make_world(root)
            for dimension in ('Nether', 'End'):
                for suffix in ('.pff', '.png'):
                    (world / ('Candlewood ' + dimension + suffix)).write_bytes(
                        (world / ('Candlewood' + suffix)).read_bytes())
            (world / 'Candlewood.htm').write_text(viewer_html('Candlewood', ('Overworld', 'Nether', 'End')))
            result = validated_worlds(root)['Candlewood']['files']
            self.assertIn('Candlewood Nether.pff', result)
            self.assertIn('Candlewood End.png', result)
            (world / 'Candlewood End.png').unlink()
            with self.assertRaises(RuntimeError):
                validated_worlds(root)

    def test_reject_corrupt_pff_and_missing_viewer(self):
        with tempfile.TemporaryDirectory() as temp:
            world = make_world(Path(temp))
            (world / VIEWER).unlink()
            with self.assertRaises(RuntimeError):
                validated_worlds(Path(temp))
            (world / VIEWER).write_bytes((driver.REPO / 'data' / VIEWER).read_bytes())
            with (world / 'Candlewood.pff').open('ab') as stream:
                stream.write(b'junk')
            with self.assertRaises(ValueError):
                validated_worlds(Path(temp))

    def test_ignore_finder_metadata_without_publishing_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            world = make_world(root)
            (root / '.DS_Store').write_bytes(b'Finder metadata')
            (world / '.DS_Store').write_bytes(b'Finder metadata')
            (world / '._Candlewood.pff').write_bytes(b'AppleDouble metadata')
            result = validated_worlds(root)
            self.assertEqual(list(result), ['Candlewood'])
            self.assertEqual(set(result['Candlewood']['files']),
                             {'Candlewood.mcworld', 'Candlewood.pff',
                              'Candlewood.png', 'Candlewood.htm', VIEWER, *ATLAS_ASSETS})

    def test_reject_unexpected_world_files_and_metadata_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            world = make_world(root)
            (world / 'unexpected.bin').write_bytes(b'not a deliverable')
            with self.assertRaises(RuntimeError):
                validated_worlds(root)
            (world / 'unexpected.bin').unlink()
            (root / '.DS_Store').symlink_to(world / 'Candlewood.png')
            with self.assertRaises(RuntimeError):
                validated_worlds(root)

    def test_scoped_acceptance_ignores_unrelated_incomplete_world(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_world(root, 'atest')
            partial = root / 'Candlewood'
            partial.mkdir()
            (partial / 'Candlewood.png').write_bytes(PNG)
            self.assertEqual(set(validated_worlds(root, only='atest')), {'atest'})
            with self.assertRaisesRegex(RuntimeError, 'Candlewood'):
                validated_worlds(root)
            with self.assertRaisesRegex(RuntimeError, 'Candlewood'):
                validated_worlds(root, only='Candlewood')
            with self.assertRaisesRegex(RuntimeError, 'No completed worlds'):
                validated_worlds(root, only='missing')
            # Scoped acceptance is still strict about the selected world.
            (root / 'atest' / VIEWER).unlink()
            with self.assertRaisesRegex(RuntimeError, 'atest'):
                validated_worlds(root, only='atest')

    def test_old_flat_worlds_are_never_published(self):
        with tempfile.TemporaryDirectory() as temp:
            make_world(Path(temp))
            (Path(temp) / 'Candlewood.mcworld').write_bytes(b'old')
            self.assertEqual(list(validated_worlds(Path(temp))), ['Candlewood'])

    def test_publish_native_build_does_not_publish_unlisted_worlds(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            worlds_root = root / 'CraftMaster/Worlds'
            make_world(worlds_root)
            dist = root / 'CinterForgeCraftMaster/Distribution'
            dist.mkdir(parents=True)
            details = {}
            for target in driver.TARGETS:
                build_file = dist / ('CinterForgeCraftMaster-' + target + '.zip')
                build_file.write_bytes(('fake-package-only-for-transport-test-' + target).encode())
                details[target] = {'filename': build_file.name, 'platform': target, 'version': driver.VERSION,
                                   'bytes': build_file.stat().st_size, 'sha256': driver.sha(build_file)}
            remote: dict[str, bytes] = {}

            def put(_cfg, key, source):
                remote[key] = source.read_bytes()

            def get(_cfg, key, path, expected_size=None):
                path.write_bytes(remote[key])
                if expected_size is not None:
                    assert path.stat().st_size == expected_size

            def request(_cfg, method, *, key):
                return 200, {}, remote[key]

            with (patch.object(driver, 'BUILDS', root), patch.object(driver, 'ROOT', root / 'CinterForgeCraftMaster'),
                  patch.object(driver, 'package', side_effect=lambda target, **_: details[target]),
                  patch('lifecycle.r2_transport._load_config', return_value={}),
                  patch('lifecycle.r2_transport._list_remote', return_value=[]),
                  patch('lifecycle.r2_transport._cache_purge_settings'),
                  patch('lifecycle.r2_transport.purge_bucket_cache'),
                  patch('lifecycle.r2_transport._put_file', side_effect=put),
                  patch('lifecycle.r2_transport._get_file', side_effect=get),
                  patch('lifecycle.r2_transport._request', side_effect=request)):
                driver.publish('internal')
            self.assertFalse(any('/Worlds/' in k for k in remote))
            for target in driver.TARGETS:
                self.assertIn('CinterForgeCraftMaster/Distribution/CinterForgeCraftMaster-' + target + '.zip', remote)
            self.assertEqual(list(remote)[-1], 'CinterForgeCraftMaster/Distribution/manifest.json')
            manifest = json.loads(remote['CinterForgeCraftMaster/Distribution/manifest.json'])
            self.assertEqual(manifest['worlds'], {})
            self.assertEqual(set(manifest['artifacts']), set(driver.TARGETS))

    def test_publish_existing_java_save_without_native_cli_or_conversion(self):
        from accept_atest import extract_fixture
        from lifecycle.world_artifacts import install_java_package, java_content_hashes
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            saves = root / 'saves'
            source = extract_fixture(driver.REPO / 'tests/fixtures/atest.zip', saves / 'source')
            source.rename(saves / 'Approved')
            source = saves / 'Approved'
            # No CraftMaster output exists. Publication must not create any.
            self.assertFalse((source / 'CinterForge').exists())
            original = java_content_hashes(source)
            inventory = {'approved': {'name': 'Approved', 'folder': 'Approved', 'channels': ['internal']}}
            remote = {}
            def put(_cfg, key, path):
                remote[key] = path.read_bytes()
            def get(_cfg, key, path, expected_size=None):
                path.write_bytes(remote[key])
                self.assertEqual(path.stat().st_size, expected_size)
            with (patch.object(driver, 'java_saves_root', return_value=saves),
                  patch.object(driver, 'published_world_inventory', return_value=inventory),
                  patch.object(driver, 'validate_staged', side_effect=AssertionError('Native CLI not required')),
                  patch.object(driver, 'convert_selected_world', side_effect=AssertionError('Publish must not convert')),
                  patch.object(driver, 'cloudflare_config', return_value={}),
                  patch('lifecycle.r2_transport._list_remote', return_value=[]),
                  patch('lifecycle.r2_transport._cache_purge_settings'),
                  patch('lifecycle.r2_transport.purge_bucket_cache'),
                  patch('lifecycle.r2_transport._put_file', side_effect=put),
                  patch('lifecycle.r2_transport._get_file', side_effect=get),
                  patch('lifecycle.r2_transport._request', side_effect=lambda _cfg, method, *, key: (200, {}, remote[key]))):
                driver.dispatch(['publish', 'world', 'Approved', 'internal'])
            self.assertEqual(java_content_hashes(source), original)
            self.assertFalse((source / 'CinterForge').exists())
            catalog = json.loads(next(v for k,v in remote.items() if k.endswith('/catalog.json')))
            entry = catalog['worlds']['Approved']
            archive = root / 'received.zip'
            archive.write_bytes(next(v for k,v in remote.items() if k.endswith('.zip')))
            installed = install_java_package(archive, root / 'receiver', 'Approved', entry, 'internal')
            self.assertEqual(java_content_hashes(installed), original)
            self.assertFalse((installed / 'CinterForge/JavaSourceFiles.json').exists())

    def test_publication_preserves_existing_conversion_snapshot(self):
        from accept_atest import extract_fixture
        from lifecycle.world_artifacts import package_java_world, install_java_package
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = extract_fixture(driver.REPO / 'tests/fixtures/atest.zip', root / 'source')
            local = source / 'CinterForge'
            output = make_world(local / 'Worlds', 'atest')
            def metadata(path):
                st = path.stat()
                return {'size': st.st_size, 'mtime_ns': st.st_mtime_ns}
            def java_inventory(save):
                return {p.relative_to(save).as_posix(): metadata(p) for p in save.rglob('*')
                        if p.is_file() and not p.is_relative_to(save / 'CinterForge')
                        and p.name != 'session.lock' and p.name != '.DS_Store' and not p.name.startswith('._')}
            snapshot = java_inventory(source)
            receipt = local / 'JavaSourceFiles.json'
            receipt.write_text(json.dumps({'schema':'cinterforge.craftmaster.java-source-files.v1',
                'source':str(source.resolve()), 'archive':'atest.mcworld', 'files':snapshot}))
            original_archive = (output / 'atest.mcworld').read_bytes()
            for state in ('current', 'stale'):
                if state == 'stale':
                    (source / 'new-java-edit.txt').write_text('not in the Bedrock conversion')
                    # A partial map output must not block Java world publication.
                    (output / 'atest.png').unlink()
                archive = root / (state + '.zip')
                details = package_java_world(source, 'atest', archive)
                entry = {**details, 'folder':source.name, 'archive':details['sha256']+'.zip'}
                installed = install_java_package(archive, root / state, 'atest', entry, 'internal')
                result = json.loads((installed / 'CinterForge/JavaSourceFiles.json').read_text())
                self.assertEqual(result['source'], str(installed.resolve()))
                self.assertEqual(result['files'] == java_inventory(installed), state == 'current')
                self.assertEqual((installed / 'CinterForge/Worlds/atest/atest.mcworld').read_bytes(), original_archive)
                self.assertEqual(json.loads(receipt.read_text())['files'], snapshot)
                self.assertEqual((installed / 'CinterForge/Worlds/atest/atest.png').exists(), state == 'current')

    def test_public_beta_named_install_update_and_local_protection(self):
        """Real HTTP GETs, a real Java fixture, and the shared package installer."""
        import functools
        import threading
        from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
        from accept_atest import extract_fixture
        from lifecycle import world_artifacts as publications
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = extract_fixture(driver.REPO / 'tests/fixtures/atest.zip', root / 'publisher')
            saves = root / 'receiver'
            remote = root / 'cdn'
            prefix = remote / publications.public_world_prefix('beta')
            package_dir = prefix / 'Candlewood'
            package_dir.mkdir(parents=True)
            requests = []
            class Handler(SimpleHTTPRequestHandler):
                def do_GET(self):
                    requests.append((self.path, self.headers.get('Cache-Control'), self.headers.get('Authorization')))
                    super().do_GET()
                def log_message(self, *args):
                    pass
            server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(remote)))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            def publish_revision():
                archive = root / 'package.zip'
                details = publications.package_java_world(source, 'Candlewood', archive)
                entry = {**details, 'folder': source.name, 'archive': details['sha256'] + '.zip'}
                archive.rename(package_dir / entry['archive'])
                # Another catalog entry must never be fetched by a named launch.
                other = {**entry, 'folder': 'Other'}
                (prefix / 'catalog.json').write_text(json.dumps({
                    'schema':'cinterforge.craftmaster.java-catalog.v1',
                    'worlds':{'Candlewood':entry, 'Other':other}}))
                return entry
            def install(revision=None, name='Candlewood'):
                args = ['setup', 'worlds', 'beta', name]
                if revision is not None:
                    args.append(revision)
                with patch.object(driver, 'java_saves_root', return_value=saves):
                    driver.dispatch(args)
                return saves / source.name
            with patch.object(publications, 'PUBLIC_WORLD_ORIGIN', f'http://127.0.0.1:{server.server_port}/'):
                first = publish_revision()
                destination = install(first['sha256'])
                self.assertEqual(publications.java_content_hashes(source), publications.java_content_hashes(destination))
                self.assertEqual(destination, saves / source.name)
                self.assertEqual(len(requests), 2)
                self.assertEqual(requests[0][1], 'no-cache')
                self.assertTrue(all(auth is None for _, _, auth in requests))
                self.assertEqual(install(), destination)
                self.assertEqual(len(requests), 3)  # catalog only; no repeated download
                before = len(requests)
                with self.assertRaisesRegex(RuntimeError, 'differs from requested SHA-256'):
                    install('0' * 64)
                with self.assertRaisesRegex(RuntimeError, 'not in beta catalog'):
                    install(name='Missing')
                self.assertEqual(len(requests), before + 2)  # catalog only
                with self.assertRaisesRegex(ValueError, 'lowercase SHA-256'):
                    install('bad-digest')
                self.assertEqual(len(requests), before + 2)
                annotations = destination / 'CinterForge/Maps' / destination.name / 'MapAnnotations.json'
                annotations.parent.mkdir(parents=True, exist_ok=True)
                annotations.write_text('{"village:overworld:16:32":{"name":"Local"}}')
                (source / 'publication-revision.txt').write_text('second')
                second = publish_revision()
                self.assertNotEqual(first['sha256'], second['sha256'])
                with self.assertRaisesRegex(RuntimeError, 'differs from requested SHA-256'):
                    install(first['sha256'])
                install(second['sha256'])
                self.assertEqual((destination / 'publication-revision.txt').read_text(), 'second')
                self.assertIn('Local', annotations.read_text())
                (source / 'publication-revision.txt').write_text('third')
                publish_revision()
                (destination / 'publication-revision.txt').write_text('local edit')
                before = len(requests)
                with self.assertRaisesRegex(RuntimeError, 'Preserving locally modified'):
                    install()
                self.assertEqual(len(requests), before+1)  # refuses before downloading
                self.assertEqual((destination / 'publication-revision.txt').read_text(), 'local edit')
                self.assertTrue(all('/Other/' not in path for path, _, _ in requests))

    def test_java_package_roundtrip_and_protect_local_changes(self):
        from accept_atest import extract_fixture
        from lifecycle.world_artifacts import package_java_world, install_java_package, java_content_hashes
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = extract_fixture(driver.REPO / 'tests/fixtures/atest.zip', root / 'source')
            generated = source / 'CinterForge'
            # Existing small publication-format fixture; real native conversion is
            # covered separately by accept_atest.py. This tests actual archive I/O.
            make_world(generated / 'Worlds', 'atest')
            maps = generated / 'Maps/atest/Overworld'
            maps.mkdir(parents=True)
            (maps / 'Progress.json').write_text('{"complete":true}')
            saves = root / 'saves'
            archive = root / 'package.zip'
            first = package_java_world(source, 'atest', archive)
            entry = {**first, 'folder': 'atest', 'archive': first['sha256'] + '.zip'}
            installed = install_java_package(archive, saves, 'atest', entry, 'internal')
            self.assertEqual(java_content_hashes(source), java_content_hashes(installed))
            self.assertEqual((installed / 'CinterForge/Maps/atest/Overworld/Progress.json').read_bytes(),
                             (maps / 'Progress.json').read_bytes())
            self.assertEqual(install_java_package(archive, saves, 'atest', entry, 'internal'), installed)
            # New source revision reaches unmodified installed saves.
            (source / 'publication-test.txt').write_text('revision two')
            second = package_java_world(source, 'atest', archive)
            next_entry = {**second, 'folder': 'atest', 'archive': second['sha256'] + '.zip'}
            install_java_package(archive, saves, 'atest', next_entry, 'internal')
            self.assertEqual((installed / 'publication-test.txt').read_text(), 'revision two')
            # Locally authored changes survive subsequent Setup.
            (installed / 'publication-test.txt').write_text('local play')
            (source / 'publication-test.txt').write_text('revision three')
            third = package_java_world(source, 'atest', archive)
            third_entry = {**third, 'folder': 'atest', 'archive': third['sha256'] + '.zip'}
            with self.assertRaisesRegex(RuntimeError, 'Preserving locally modified'):
                install_java_package(archive, saves, 'atest', third_entry, 'internal')
            self.assertEqual((installed / 'publication-test.txt').read_text(), 'local play')


    def test_complete_world_package_preserves_playable_bedrock(self):
        from accept_atest import extract_fixture
        from lifecycle.world_artifacts import package_java_world, install_java_package
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = extract_fixture(driver.REPO / 'tests/fixtures/atest.zip', root / 'source')
            bedrock = source / 'CinterForge/Bedrock/atest'
            (bedrock / 'db').mkdir(parents=True)
            (bedrock / 'db/CURRENT').write_bytes(b'fixture Bedrock database content')
            marker = bedrock / 'cinter-craftmaster-world.json'
            marker.write_text(json.dumps({'schema':'cinterforge.terminal.craftmaster-world.v1', 'source':str(source.resolve()), 'world':'atest'}))
            archive = root / 'complete.zip'
            details = package_java_world(source, 'atest', archive, complete=True)
            self.assertTrue(details['complete'])
            entry = {**details, 'folder':source.name, 'archive':details['sha256']+'.zip'}
            installed = install_java_package(archive, root / 'saves', 'atest', entry, 'beta')
            destination = installed / 'CinterForge/Bedrock/atest'
            self.assertEqual((destination/'db/CURRENT').read_bytes(), (bedrock/'db/CURRENT').read_bytes())
            self.assertEqual(json.loads((destination/marker.name).read_text())['source'], str(installed.resolve()))
            self.assertEqual(json.loads(marker.read_text())['source'], str(source.resolve()))



if __name__ == '__main__':
    unittest.main()

class LocalPreviewRangeTest(unittest.TestCase):
    def test_live_zfy_preview_routes_and_cache_headers(self):
        import http.client
        import threading
        from functools import partial
        from http.server import ThreadingHTTPServer
        from data.preview import RangeHandler
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            zoomify = folder / 'Candlewood Zoomify' / 'TileGroup0'
            zoomify.mkdir(parents=True)
            (zoomify / '0-0-0.png').write_bytes(PNG)
            (zoomify.parent / 'ImageProperties.xml').write_text(
                '<IMAGE_PROPERTIES WIDTH="512" HEIGHT="512" NUMTILES="1" TILESIZE="512" />')
            (folder / 'Live Map.htm').write_text('<canvas data-zfy="Candlewood%20Zoomify"></canvas>')
            (folder / 'LiveMap.status').write_text('rendering\n')
            handler = partial(RangeHandler, directory=str(folder))
            with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                    for path, expected in (
                            ('/Live%20Map.htm', b'data-zfy'),
                            ('/LiveMap.status?v=7', b'rendering'),
                            ('/Candlewood%20Zoomify/TileGroup0/0-0-0.png?v=1', PNG)):
                        conn.request('GET', path)
                        response = conn.getresponse()
                        self.assertEqual(response.status, 200, path)
                        self.assertEqual(response.getheader('Cache-Control'), 'no-store')
                        self.assertIn(expected, response.read())
                    conn.close()
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    def test_selected_world_preview_live_to_final_and_scope(self):
        import http.client
        from data.preview import TestPreview
        from urllib.parse import quote
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            world = 'Candlewood (Candlewood)'
            export = 'Candlewood'
            final = make_world(root / 'Worlds', export)
            maps = root / 'Maps' / world
            for dim in ('Overworld', 'Nether', 'End'):
                folder = maps / dim
                folder.mkdir(parents=True)
                (folder / 'Live Map.htm').write_text('<canvas data-zfy="map"></canvas>')
                (folder / 'LiveMap.status').write_text('rendering\n')
                for asset in (VIEWER, *ATLAS_ASSETS):
                    (folder / asset).write_bytes((driver.REPO / 'data' / asset).read_bytes())
                (folder / 'LiveMap POIs.json').write_text('{"originX":-512,"originZ":0,"volumes":[]}')
            depth_dir = maps / 'Nether' / (world + ' Zoomify') / 'Layers' / 'DepthY'
            depth_dir.mkdir(parents=True)
            depth_bytes = struct.pack('<hhh', -64, 319, -32768) + bytes(512*512*2-6)
            (depth_dir / 'r.-1.0.bin').write_bytes(depth_bytes)
            (depth_dir / 'private.bin').write_bytes(b'private')
            manifest = maps / 'LiveMap.json'
            manifest.write_text('{"phase":"complete","dimensions":[{"name":"Overworld","state":"complete"}]}')
            with TestPreview(root, world, export, browser=False) as preview:
                conn = http.client.HTTPConnection('127.0.0.1', preview.server.server_port, timeout=5)
                def get(path, expected=200, headers=None):
                    conn.request('GET', path, headers=headers or {})
                    response = conn.getresponse()
                    self.assertEqual(response.status, expected, path)
                    self.assertEqual(response.getheader('Cache-Control'), 'no-store')
                    return response.read()
                self.assertIn(b'location.replace', get('/'))
                self.assertEqual(json.loads(get('/test-state'))['phase'], 'waiting')
                get('/Worlds/Candlewood/Candlewood.htm', 404)
                manifest.write_text(json.dumps({'phase':'rendering','active':'Nether','dimensions':[
                    {'name':'Overworld','state':'complete'}, {'name':'Nether','state':'rendering'},
                    {'name':'End','state':'waiting'}]}))
                live = json.loads(get('/test-state'))
                self.assertEqual(live['phase'], 'live')
                self.assertIn(b'data-zfy', get(live['url']))
                prefix = '/Maps/' + quote(world, safe='')
                self.assertIn(b'Nether', get(prefix + '/LiveMap.json'))
                self.assertIn(b'data-zfy', get(prefix + '/Nether/Live%20Map.htm'))
                self.assertEqual(json.loads(get(prefix + '/Nether/LiveMap%20POIs.json'))['originX'], -512)
                for asset in (VIEWER, *ATLAS_ASSETS):
                    self.assertEqual(get(prefix + '/Nether/' + asset), (driver.REPO / 'data' / asset).read_bytes())
                get(prefix + '/Nether/TownNames.json.part', 404)
                get(prefix + '/Nether/../LiveMap.json', 404)
                get(prefix + '/Nether/RegionState/private', 404)
                depth_prefix = prefix + '/Nether/' + quote(world + ' Zoomify', safe='') + '/Layers/DepthY/'
                self.assertEqual(get(depth_prefix + 'r.-1.0.bin'), depth_bytes)
                get(depth_prefix + 'private.bin', 404)
                get(depth_prefix + '../private.bin', 404)
                preview.complete()
                complete = json.loads(get('/test-state'))
                self.assertEqual(complete['phase'], 'complete')
                self.assertIn(b'<canvas', get(complete['url']))
                for asset in (VIEWER, *ATLAS_ASSETS):
                    self.assertEqual(get('/Worlds/Candlewood/' + asset), (driver.REPO / 'data' / asset).read_bytes())
                self.assertEqual(get('/Worlds/Candlewood/Candlewood.pff', 206,
                                     {'Range':'bytes=1052-1059'}), struct.pack('>II', 1, 1))
                conn.close()

    def test_world_soundtrack_scoped_ranges_and_update_state(self):
        import http.client
        from data.preview import TestPreview
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/'Sample'; source.mkdir(); (source/'level.dat').write_bytes(b'level')
            root = source/'CinterForge'; make_world(root/'Worlds', 'Sample')
            sounds = root/'Sounds'; sounds.mkdir(); (sounds/'Atlas.mp3').write_bytes(b'ID3-atlas-fixture')
            (sounds/'Updating.mp3').write_bytes(b'ID3-update-fixture')
            (sounds/'Other.mp3').write_bytes(b'private')
            key = 'a'*24
            row = {'id':key,'edition':'java','path':str(source),'export':'Sample','name':'Sample','current':False}
            with TestPreview(Path(temp)/'Service','None','None',browser=False,hosted=True,
                             hosted_catalog={'worlds':[row]},management=object()) as preview:
                conn = http.client.HTTPConnection('127.0.0.1',preview.server.server_port,timeout=5)
                prefix = '/atlas/'+key+'/Sounds/'
                def get(path, status=200, headers=None):
                    conn.request('GET',path,headers=headers or {})
                    response=conn.getresponse(); self.assertEqual(response.status,status,path)
                    body=response.read(); return body,response
                self.assertEqual(json.loads(get(prefix+'Tracks.json')[0]),
                                 {'tracks':['Atlas.mp3','Updating.mp3'],'updating':False})
                live=preview.begin_live_conversion(row)
                self.assertTrue(json.loads(get(prefix+'Tracks.json')[0])['updating'])
                live_prefix='/atlas/'+key+'/live/Sounds/'
                self.assertTrue(json.loads(get(live_prefix+'Tracks.json')[0])['updating'])
                body,response=get(live_prefix+'Updating.mp3',206,{'Range':'bytes=0-2'})
                self.assertEqual(body,b'ID3'); self.assertEqual(response.getheader('Content-Type'),'audio/mpeg')
                self.assertEqual(get(live_prefix+'Updating.mp3',206,{'Range':'bytes=-7'})[0],b'fixture')
                live.phase='failed'
                self.assertFalse(json.loads(get(prefix+'Tracks.json')[0])['updating'])
                live=preview.begin_live_conversion(row); live.phase='complete'
                self.assertFalse(json.loads(get(prefix+'Tracks.json')[0])['updating'])
                get(prefix+'Other.mp3',404); get(prefix+'../level.dat',404)
                (sounds/'Atlas.mp3').unlink()
                (sounds/'Atlas.mp3').symlink_to(source/'level.dat')
                self.assertEqual(json.loads(get(prefix+'Tracks.json')[0])['tracks'],['Updating.mp3'])
                get(prefix+'Atlas.mp3',404)
                get('/atlas/'+'b'*24+'/Sounds/Updating.mp3',404)
                conn.close()

    def test_range_handler_serves_only_requested_slice(self):
        import http.client
        import threading
        from functools import partial
        from http.server import ThreadingHTTPServer
        from data.preview import RangeHandler
        with tempfile.TemporaryDirectory() as temp:
            world = make_world(Path(temp))
            handler = partial(RangeHandler, directory=str(world))
            with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                    conn.request('GET', '/Candlewood.pff', headers={'Range': 'bytes=1052-1059'})
                    result = conn.getresponse()
                    self.assertEqual(result.status, 206)
                    self.assertEqual(result.read(), struct.pack('>II', 1, 1))
                    conn.close()
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

class BedrockCatalogHandoffTest(unittest.TestCase):
    def test_validated_conversion_registers_only_bedrock_worlds(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            world = make_world(root / 'Worlds', 'Candlewood')
            destination = root / 'Servers/Bedrock/CuratedWorlds'
            source = world / 'Candlewood.mcworld'
            installed = driver.install_converted_bedrock_world(source, 'Candlewood', destination_root=destination)
            self.assertEqual(installed, destination / 'Candlewood')
            self.assertEqual((installed / 'levelname.txt').read_text(), 'Candlewood\n')
            self.assertTrue((installed / 'db/MANIFEST-000001').is_file())
            self.assertEqual(driver.install_converted_bedrock_world(source, 'Candlewood', destination_root=destination), installed)
            # The Terminal contract is a normal unpacked Bedrock save.
            self.assertTrue((installed / 'level.dat').is_file())
            self.assertTrue((installed / 'db').is_dir())
            self.assertEqual((installed / 'levelname.txt').read_text(), 'Candlewood\n')

    def test_rejects_unowned_world_or_unsafe_mcworld(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            destination = root / 'CuratedWorlds'
            old = destination / 'Candlewood'
            old.mkdir(parents=True)
            (old / 'important-user-data.txt').write_text('do not overwrite')
            world = make_world(root / 'Worlds', 'Candlewood')
            source = world / 'Candlewood.mcworld'
            with self.assertRaisesRegex(RuntimeError, 'unowned'):
                driver.install_converted_bedrock_world(source, 'Candlewood', destination_root=destination)
            self.assertEqual((old / 'important-user-data.txt').read_text(), 'do not overwrite')
            bad = root / 'invalid.mcworld'
            with ZipFile(bad, 'w') as z:
                z.writestr('../escape.txt', 'payload')
            with self.assertRaisesRegex(RuntimeError, 'Unsafe Bedrock archive'):
                driver.install_converted_bedrock_world(bad, 'OtherWorld', destination_root=destination)
            self.assertFalse((root / 'escape.txt').exists())
            self.assertFalse((destination / 'OtherWorld').exists())

    def test_reconversion_updates_only_its_owned_world(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            destination = root / 'CuratedWorlds'
            world = make_world(root / 'Worlds', 'Candlewood')
            source = world / 'Candlewood.mcworld'
            target = driver.install_converted_bedrock_world(source, 'Candlewood', destination_root=destination)
            with ZipFile(source, 'w') as z:
                z.writestr('level.dat', b'updated')
                z.writestr('db/CURRENT', b'MANIFEST-000002\n')
                z.writestr('db/MANIFEST-000002', b'new fixture')
            target_after = driver.install_converted_bedrock_world(source, 'Candlewood', destination_root=destination)
            self.assertEqual(target_after, target)
            self.assertEqual((target / 'level.dat').read_bytes(), b'updated')
            self.assertFalse((target / 'db/MANIFEST-000001').exists())
            self.assertTrue((target / 'db/MANIFEST-000002').is_file())


class MapAnnotationAndRetryTest(unittest.TestCase):
    def test_map_annotations_http_and_stable_numbers(self):
        import http.client
        from data.preview import TestPreview, map_players
        from urllib.parse import quote
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            name = 'Candlewood (Candlewood)'
            folder = root / 'Maps' / name
            folder.mkdir(parents=True)
            first = '00000000-0000-0000-0000-000000000002'
            second = '00000000-0000-0000-0000-000000000001'
            source = folder / 'MapPlayers.json'
            source.write_text(json.dumps({'players':[{'uuid':first,'x':1,'y':64,'z':2}]}))
            self.assertEqual(map_players(folder)['players'][0]['number'], 1)
            source.write_text(json.dumps({'players':[{'uuid':second},{'uuid':first}]}))
            self.assertEqual([p['number'] for p in map_players(folder)['players']], [2,1])
            with TestPreview(root, name, 'Candlewood', browser=False) as preview:
                conn = http.client.HTTPConnection('127.0.0.1', preview.server.server_port, timeout=5)
                target = '/Maps/' + quote(name, safe='') + '/MapAnnotations.json'
                edit = json.dumps({'key':'village:overworld:16:-32','name':'Everwake','color':'#123abc'})
                for origin, expected in (('http://wrong.example',403),(preview.url.rstrip('/'),200)):
                    conn.request('POST',target,edit,{'Origin':origin,'Content-Type':'application/json'})
                    response=conn.getresponse();self.assertEqual(response.status,expected);response.read()
                conn.request('GET',target)
                response=conn.getresponse();self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read())['village:overworld:16:-32']['name'],'Everwake')
                # A villager name is a world-local annotation keyed by stable
                # entity identity, not position or a modification of the save.
                merchant = 'villager:00000001000000020000000300000004'
                headers = {'Origin':preview.url.rstrip('/'),'Content-Type':'application/json'}
                for body, expected in (({'key':merchant,'name':'Edwin'},200),
                                       ({'key':merchant,'name':'Edwin Ash'},200),
                                       ({'key':merchant,'number':4},400),
                                       ({'key':merchant,'name':'Edwin','hidden':True},400),
                                       ({'key':'villager:../x','name':'Invalid'},400)):
                    conn.request('POST',target,json.dumps(body),headers)
                    response=conn.getresponse();self.assertEqual(response.status,expected);response.read()
                conn.request('GET',target)
                response=conn.getresponse();self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read())[merchant],{'name':'Edwin Ash'})
                biome = 'biome:overworld:minecraft:forest:-4:-3:0'
                for body, expected in (({'key':biome,'name':'Blackwood'},200),
                                       ({'key':biome,'name':'Old Blackwood'},200),
                                       ({'key':biome,'bounds':None},400),
                                       ({'key':'biome:moon:minecraft:forest:0:0:0','name':'Invalid'},400)):
                    conn.request('POST',target,json.dumps(body),headers)
                    response=conn.getresponse();self.assertEqual(response.status,expected);response.read()
                conn.request('GET',target)
                response=conn.getresponse();self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read())[biome],{'name':'Old Blackwood'})
                structure = 'structure:overworld:minecraft:stronghold:-2:3'
                for body, expected in (({'key':structure,'name':'The Deep Keep'},200),
                                       ({'key':structure,'name':'Deep Keep'},200),
                                       ({'key':structure,'bounds':None},400),
                                       ({'key':'structure:moon:minecraft:stronghold:0:0','name':'Invalid'},400)):
                    conn.request('POST',target,json.dumps(body),headers)
                    response=conn.getresponse();self.assertEqual(response.status,expected);response.read()
                conn.request('GET',target)
                response=conn.getresponse();self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read())[structure],{'name':'Deep Keep'})
                key = 'place-order:overworld'
                order = ['village:overworld:16:-32', 'village:overworld:0:0']
                headers = {'Origin':preview.url.rstrip('/'),'Content-Type':'application/json'}
                for value, expected in ((order,200), (order[::-1],200), (order + order,400), (['village:nether:0:0'],400), (['player:'+first],400)):
                    conn.request('POST',target,json.dumps({'key':key,'order':value}),headers)
                    response=conn.getresponse();self.assertEqual(response.status,expected);response.read()
                conn.request('GET',target)
                response=conn.getresponse();self.assertEqual(response.status,200)
                persisted=json.loads(response.read())
                self.assertEqual(persisted[key]['order'], order[::-1])
                self.assertEqual(persisted[order[0]], {'name':'Everwake','color':'#123abc'})
                bounds = {'minX': -100, 'maxX': 100, 'minZ': -200, 'maxZ': 300}
                for poi_key, value, expected in (
                        (order[0], bounds, 200),
                        (order[0], {**bounds, 'minX': 101}, 400),
                        (order[0], {**bounds, 'minZ': 301}, 400),
                        (order[0], {**bounds, 'minX': True}, 400),
                        (order[0], {**bounds, 'maxX': 30000001}, 400),
                        (order[0], {'minX': 1}, 400),
                        ('player:'+first, bounds, 400)):
                    conn.request('POST',target,json.dumps({'key':poi_key,'bounds':value}),headers)
                    response=conn.getresponse();self.assertEqual(response.status,expected);response.read()
                conn.request('GET',target)
                response=conn.getresponse();self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read())[order[0]], {'name':'Everwake','color':'#123abc','bounds':bounds})
                conn.request('POST',target,json.dumps({'key':order[0],'bounds':None}),headers)
                response=conn.getresponse();self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read())[order[0]], {'name':'Everwake','color':'#123abc'})
                conn.request('POST',target,json.dumps({'key':order[0],'bounds':bounds}),headers)
                response=conn.getresponse();self.assertEqual(response.status,200);response.read()
                conn.close()
            persisted=json.loads((folder/'MapAnnotations.json').read_text())
            self.assertEqual(persisted[order[0]]['bounds'],bounds)
            self.assertEqual(persisted['player:'+first]['number'],1)
            self.assertEqual(persisted[key]['order'], order[::-1])

    def test_named_world_publication_installs_exact_conversion(self):
        import io
        from urllib.parse import unquote
        from lifecycle import world_artifacts as wa
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); saves = root/'saves'; name = driver.JAVA_SMOKE_NAME
            source = saves/name; source.mkdir(parents=True)
            (source/'level.dat').write_bytes(b'publication fixture')
            (source/'region').mkdir(); (source/'region/r.0.0.mca').write_bytes(b'fixture')
            result = make_web_map(source, source.name)
            st = (source/'level.dat').stat()
            (source/'CinterForge/JavaSourceFiles.json').write_text(json.dumps({
                'schema':'cinterforge.craftmaster.java-source-files.v1', 'source':str(source),
                'archive':source.name+'.mcworld', 'files':{'level.dat':{'size':st.st_size,'mtime_ns':st.st_mtime_ns}}}))
            smoke = {'java_files':wa.java_content_hashes(source),
                     'pff_sha256':wa.sha256(result/(source.name+'.pff')),
                     'mcworld_sha256':wa.sha256(result/(source.name+'.mcworld'))}
            inventory={name.casefold():{'name':name,'folder':name,'channels':['beta']}}
            remote={}; requests=[]; uploads=[]; deny=True
            def put(_cfg,key,path):
                uploads.append(key); remote[key]=path.read_bytes()
            def get(_cfg,key,path,expected_size=None):
                path.write_bytes(remote[key]); self.assertEqual(path.stat().st_size,expected_size)
            def listing(_cfg,prefix):
                return {k[len(prefix)+1:]:{'size':len(v)} for k,v in remote.items() if k.startswith(prefix+'/')}
            def public(req,timeout):
                from urllib.error import HTTPError
                self.assertEqual(req.get_header('User-agent'),'CinterForgeCraftMaster/0.2')
                key, _, query = unquote(req.full_url.split('ucreg.io/',1)[1]).partition('?'); requests.append(key)
                if key.endswith('/'+name+'.png'):
                    self.assertEqual(query, 'v=' + wa.sha256(result/(name+'.png')))
                if deny and key.endswith('.htm'):
                    raise HTTPError(req.full_url,403,'Forbidden',{'CF-Ray':'fixture-ray'},None)
                return io.BytesIO(remote[key])
            with (patch.object(driver,'java_saves_root',return_value=saves),
                  patch.object(driver,'acceptance_root',return_value=root),
                  patch.object(driver,'published_world_inventory',return_value=inventory),
                  patch.object(driver,'cloudflare_config',return_value={}),
                  patch('lifecycle.r2_transport._list_remote',side_effect=listing),
                  patch('lifecycle.r2_transport._cache_purge_settings'),
                  patch('lifecycle.r2_transport.purge_bucket_cache'),
                  patch('lifecycle.r2_transport._put_file',side_effect=put),
                  patch('lifecycle.r2_transport._get_file',side_effect=get),
                  patch('lifecycle.r2_transport._request',side_effect=lambda _cfg,method,*,key:(200,{},remote[key])),
                  patch('urllib.request.urlopen',side_effect=public)):
                prefix=wa.public_world_prefix('beta'); web=prefix+'/'+name+'/Output/'
                with self.assertRaisesRegex(RuntimeError,'HTTP 403.*CF-Ray=fixture-ray'):
                    driver.publish_world(name,'beta')
                self.assertIn(web+name+'.htm',remote)
                self.assertFalse(any(k.endswith('.zip') for k in uploads))
                self.assertFalse((root/'PublishedSmoke.json').exists())
                deny=False
                driver.publish_world(name,'beta')
                self.assertEqual(remote[web+name+'.pff'],(result/(source.name+'.pff')).read_bytes())
                self.assertEqual(remote[web+name+'.mcworld'],(result/(source.name+'.mcworld')).read_bytes())
                self.assertIn('Maps/CinterForge%20TestGrounds/Overworld/',remote[web+name+'.htm'].decode())
                catalog=json.loads(remote[prefix+'/catalog.json'])['worlds']
                self.assertEqual(set(catalog),{name}); entry=catalog[name]
                self.assertEqual(entry['folder'],source.name)
                self.assertIn('href="../../catalog.json" data-java-world="'+name+'"',remote[web+name+'.htm'].decode())
                self.assertNotIn('.mcworld" download',remote[web+name+'.htm'].decode())
                archive=root/'download.zip';archive.write_bytes(remote[prefix+'/'+name+'/'+entry['archive']])
                installed=wa.install_java_package(archive,root/'receiver',name,entry,'beta')
                self.assertEqual(wa.java_content_hashes(installed),smoke['java_files'])
                self.assertEqual(wa.sha256(installed/'CinterForge/Worlds'/source.name/(source.name+'.mcworld')),smoke['mcworld_sha256'])
                self.assertEqual(json.loads((installed/'CinterForge/JavaSourceFiles.json').read_text())['archive'],source.name+'.mcworld')
                self.assertFalse((root/'PublishedSmoke.json').exists())

    def test_public_403_retry_reuses_package_and_preserves_catalog_gate(self):
        import io
        from urllib.error import HTTPError
        from urllib.parse import unquote
        with tempfile.TemporaryDirectory() as temp:
            saves=Path(temp)/'saves'; source=saves/'Approved'; source.mkdir(parents=True)
            (source/'level.dat').write_bytes(b'publication fixture')
            (source/'region').mkdir();(source/'region/r.0.0.mca').write_bytes(b'fixture')
            make_web_map(source, 'Approved')
            inventory={'approved':{'name':'Approved','folder':'Approved','channels':['beta']}}
            remote={}; uploads=[]; deny=True
            def put(_cfg,key,path):
                uploads.append(key);remote[key]=path.read_bytes()
            def get(_cfg,key,path,expected_size=None):
                path.write_bytes(remote[key]);self.assertEqual(path.stat().st_size,expected_size)
            def listing(_cfg,prefix):
                return {k[len(prefix)+1:]:{'size':len(v)} for k,v in remote.items() if k.startswith(prefix+'/')}
            def public(req,timeout):
                url=req if isinstance(req,str) else req.full_url
                if deny and url.endswith('.zip'): raise HTTPError(url,403,'Forbidden',{},None)
                key, _, query = unquote(url.split('ucreg.io/',1)[1]).partition('?')
                if key.endswith(('/CinterForgeAtlas.js', '/zoomify-viewer.min.js', '/Approved.png')):
                    import hashlib
                    self.assertEqual(query, 'v=' + hashlib.sha256(remote[key]).hexdigest())
                return io.BytesIO(remote[key])
            with (patch.object(driver,'java_saves_root',return_value=saves),
                  patch.object(driver,'published_world_inventory',return_value=inventory),
                  patch.object(driver,'cloudflare_config',return_value={}),
                  patch('lifecycle.r2_transport._list_remote',side_effect=listing),
                  patch('lifecycle.r2_transport._cache_purge_settings'),
                  patch('lifecycle.r2_transport.purge_bucket_cache'),
                  patch('lifecycle.r2_transport._put_file',side_effect=put),
                  patch('lifecycle.r2_transport._get_file',side_effect=get),
                  patch('lifecycle.r2_transport._request',side_effect=lambda _cfg,method,*,key:(200,{},remote[key])),
                  patch('urllib.request.urlopen',side_effect=public)):
                with self.assertRaisesRegex(RuntimeError,'HTTP 403'):
                    driver.publish_world('Approved','beta')
                self.assertTrue(uploads[-1].endswith('.zip'))
                first_uploads = uploads[:]
                self.assertTrue(all('/Output/' in k for k in first_uploads[:-1]))
                self.assertTrue(any(k.endswith('/Output/Approved.htm') for k in remote))
                self.assertEqual(len([k for k in remote if '/Output/' in k and k.endswith('.pff')]), 3)
                self.assertFalse(any('/Output/' in k and 'TileGroup' in k for k in remote))
                self.assertFalse(any(k.endswith('catalog.json') for k in remote))
                deny=False
                driver.publish_world('Approved','beta')
                self.assertEqual(len(uploads),len(first_uploads)+2)
                self.assertTrue(uploads[-2].endswith('/Output/AtlasManifest.json'))
                self.assertTrue(uploads[-1].endswith('/catalog.json'))
                self.assertEqual(len([k for k in uploads if k.endswith('.zip')]),1)
                uploads.clear()
                original_catalog = next(v for k,v in remote.items() if k.endswith('/catalog.json'))
                sounds = source/'CinterForge/Sounds'; sounds.mkdir(); (sounds/'Atlas.mp3').write_bytes(b'new soundtrack')
                with patch('lifecycle.world_artifacts.package_java_world',side_effect=AssertionError('Atlas publish must not package a world')):
                    driver.publish_world('Approved','beta',atlas_only=True)
                self.assertTrue(any(k.endswith('/Sounds/Atlas.mp3') for k in uploads))
                self.assertFalse(any(k.endswith(('.zip','.mcworld','/catalog.json')) for k in uploads))
                self.assertEqual(next(v for k,v in remote.items() if k.endswith('/catalog.json')),original_catalog)

