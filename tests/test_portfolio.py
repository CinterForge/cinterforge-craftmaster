"""Real management HTTP requests and idempotent project photo storage."""
import base64
import http.client
import json
from unittest.mock import Mock

import pytest
from data import portfolio
from data.preview import TestPreview as Preview
from lifecycle import driver

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')


def test_merge_and_caption(tmp_path):
    first = portfolio.import_photo(tmp_path, PNG, 'Alice', 'Campus')
    second = portfolio.import_photo(tmp_path, PNG, 'Bob', 'Second caption')
    assert first['duplicate'] is False and second['duplicate'] is True
    photos = portfolio.gallery(tmp_path)['photos']
    assert len(photos) == 1 and photos[0]['photographers'] == ['Alice', 'Bob']
    assert photos[0]['caption'] == 'Campus'
    users = portfolio.gallery(tmp_path)['users']
    assert [user['name'] for user in users] == ['Alice', 'Bob']
    for user in users:
        user_index = tmp_path / portfolio.LIBRARY_PATH / 'users' / user['id'] / 'photos.json'
        assert json.loads(user_index.read_text())['photos'] == [photos[0]['id']]
    assert len(list((tmp_path / portfolio.LIBRARY_PATH / 'images').iterdir())) == 1
    (tmp_path / 'Data/craftu/portfolio/images/.DS_Store').touch()
    assert portfolio.import_photo(tmp_path, PNG, 'Alice')['duplicate']
    portfolio.edit_photo(tmp_path, {'id': photos[0]['id'], 'action': 'caption', 'caption': 'New'})
    assert portfolio.gallery(tmp_path)['photos'][0]['caption'] == 'New'
    portfolio.edit_photo(tmp_path, {'id': photos[0]['id'], 'action': 'delete'})
    assert portfolio.gallery(tmp_path)['photos'] == []
    assert all(user['count'] == 0 for user in portfolio.gallery(tmp_path)['users'])
    assert (tmp_path / 'Data/craftu/portfolio/images' / photos[0]['file']).read_bytes() == PNG


def test_invalid_image_and_path(tmp_path):
    with pytest.raises(ValueError):
        portfolio.import_photo(tmp_path, b'<svg onload="alert(1)">')
    with pytest.raises(ValueError):
        portfolio.project_directory(tmp_path, '../outside')
    (tmp_path / 'Data/craftu').mkdir(parents=True)
    (tmp_path / 'Data/craftu/portfolio').symlink_to(tmp_path.parent)
    with pytest.raises(ValueError):
        portfolio.import_photo(tmp_path, PNG)


def test_world_owner_copies_and_metadata(tmp_path):
    world = tmp_path / 'Candlewood'; world.mkdir()
    alice = portfolio.import_world_photo(world, 'Alice', PNG, 'First')
    bob = portfolio.import_world_photo(world, 'Bob', PNG, 'Second')
    assert not alice['duplicate'] and not bob['duplicate']
    assert portfolio.import_world_photo(world, 'alice', PNG)['duplicate']
    first = portfolio.world_photo_file(world, 'Alice', alice['photo']['file'])
    second = portfolio.world_photo_file(world, 'Bob', bob['photo']['file'])
    assert first != second and first.read_bytes() == second.read_bytes() == PNG
    assert first.stat().st_ino != second.stat().st_ino
    assert portfolio.world_gallery(world, 'Alice')['photos'][0]['caption'] == 'First'
    assert portfolio.world_gallery(world, 'Bob')['photos'][0]['caption'] == 'Second'
    (world / portfolio.WORLD_LIBRARY_PATH / '.DS_Store').touch()
    assert portfolio.world_photo_count(world) == 2
    assert portfolio.world_gallery(world, 'UnconfiguredUser')['photos'] == []
    with pytest.raises(ValueError):
        portfolio.import_world_photo(world, '', PNG)
    portfolio.edit_world_photo(world, 'Alice', {'id': alice['photo']['id'], 'action': 'delete'})
    assert portfolio.world_gallery(world, 'Alice')['photos'] == []
    assert portfolio.world_photo_count(world) == 1
    assert portfolio.world_photo_file(world, 'Bob', bob['photo']['file']).read_bytes() == PNG
    with pytest.raises(ValueError):
        portfolio.world_photo_file(world, 'Alice', alice['photo']['file'])


def test_http_upload(tmp_path, monkeypatch):
    from urllib.parse import urlencode
    world = tmp_path / 'Candlewood'; world.mkdir()
    other = tmp_path / 'Other'; other.mkdir()
    key, other_key = 'a' * 24, 'b' * 24
    management = Mock(); management.selected = key
    management.rows = {key: {'path': str(world), 'edition': 'java', 'name': 'Candlewood'},
                       other_key: {'path': str(other), 'edition': 'java', 'name': 'Other'}}
    monkeypatch.delenv('CINTER_DEPLOY_PUBLIC_HOST', raising=False)
    with Preview(tmp_path, 'NoAtlas', 'NoAtlas', browser=False, hosted=True, management=management) as preview:
        port = preview.server.server_port
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
        def request(method, path, body=None, headers=None):
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        def query(owner, selected=key):
            return '?' + urlencode({'minecraft_id': owner, 'world': selected})
        status, page = request('GET', '/portfolio?utm_source=chatgpt.com')
        assert status == 200 and b'Minecraft ID required' in page and b'people-tab' not in page
        assert '/portfolio' in preview.atlas_portfolio_link('<header></header>', management.rows[key])
        missing = json.loads(request('GET', '/portfolio/photos.json')[1])
        assert missing['photos'] == [] and missing['world_photo_count'] == 0 and not missing['editable']
        origin = {'Origin': f'http://127.0.0.1:{port}'}
        assert request('POST', '/portfolio/upload' + query('Alice'), PNG, {'Origin': 'https://evil.example'})[0] == 403
        assert request('POST', '/portfolio/upload?world=' + key, PNG, origin)[0] == 400
        code, data = request('POST', '/portfolio/upload' + query('Alice'), PNG, origin)
        assert code == 200
        photo = json.loads(data)['photo']
        assert request('GET', '/portfolio/images/' + photo['file'] + query('Alice')) == (200, PNG)
        assert request('GET', '/portfolio/images/' + photo['file'] + query('Bob'))[0] == 404
        assert request('GET', '/portfolio/images/' + photo['file'])[0] == 404
        assert json.loads(request('GET', '/portfolio/photos.json' + query('Bob'))[1])['photos'] == []
        assert json.loads(request('GET', '/portfolio/photos.json')[1])['world_photo_count'] == 1
        assert request('POST', '/portfolio/upload' + query('Bob'), PNG, origin)[0] == 200
        assert json.loads(request('GET', '/portfolio/photos.json')[1])['world_photo_count'] == 2
        assert len(json.loads(request('GET', '/portfolio/photos.json' + query('Alice'))[1])['photos']) == 1
        assert request('GET', '/projects/STORY-Test/Data/craftu/portfolio/photos.json')[0] == 404
        management.selected = other_key
        assert request('GET', '/portfolio')[0] == 200
        assert json.loads(request('GET', '/portfolio/photos.json')[1])['world_name'] == 'Other'
        assert json.loads(request('GET', '/portfolio/photos.json')[1])['world_photo_count'] == 0
        assert request('POST', '/portfolio/upload' + query('Alice'), PNG, origin)[0] == 400
        assert request('GET', '/portfolio/images/' + photo['file'] + query('Alice'))[0] == 404
        connection.close()


def test_project_publication_keeps_photos_out_of_runtime(tmp_path):
    from lifecycle import minecraft_data as content
    project = tmp_path / 'STORY-Test'
    data = project / 'Data'
    for pack in content.PROJECT_PACKS:
        (data / pack).mkdir(parents=True)
    atlas = data / 'bedrock_craftu_resources/textures/item_texture.json'
    atlas.parent.mkdir(); atlas.write_text('{"texture_data": {}}')
    (data / 'craftu/portfolio.html').write_text('<html>Portfolio</html>')
    photo = portfolio.import_photo(project, PNG, 'Alice')['photo']
    library = project / portfolio.LIBRARY_PATH
    (library / '.DS_Store').touch()
    runtime = content.project_pack_sources(data)
    assert 'craftu/portfolio.html' in runtime
    assert not any(name.startswith('craftu/portfolio/') for name in runtime)
    published = content.project_files(tmp_path)
    assert 'STORY-Test/' + portfolio.LIBRARY_PATH + '/images/' + photo['file'] in published
    assert not any('.DS_Store' in name for name in published)


def test_restore_does_not_replace_live_photo_library(tmp_path):
    from lifecycle import minecraft_data as content
    from io import BytesIO
    from urllib.parse import unquote, urlsplit
    source = tmp_path / 'Source'
    project = source / 'STORY-Test'
    photo = portfolio.import_photo(project, PNG, 'Alice', 'Published caption')['photo']
    files = content.project_files(source)
    remote = {name: path.read_bytes() for name, path in files.items()}
    manifest = json.dumps(content.project_manifest(files)).encode()
    def open_url(url):
        if url.endswith('/Projects.json'):
            return BytesIO(manifest)
        name = unquote(urlsplit(url).path.split('/Projects/', 1)[1])
        return BytesIO(remote[name])
    builds = tmp_path / 'Builds'
    root = content.restore_projects(builds, 'beta', open_url, 'https://example.test', lambda _: None)
    local = root / 'STORY-Test'
    assert portfolio.gallery(local)['photos'][0]['caption'] == 'Published caption'
    portfolio.edit_photo(local, {'id':photo['id'], 'action':'caption', 'caption':'Local edit'})
    content.restore_projects(builds, 'beta', open_url, 'https://example.test', lambda _: None)
    assert portfolio.gallery(local)['photos'][0]['caption'] == 'Local edit'
