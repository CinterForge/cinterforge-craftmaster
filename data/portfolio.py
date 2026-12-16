"""World-owned photograph storage and legacy project snapshot compatibility.

The management service owns the live gallery; old project snapshots are retained for compatibility.
Image identities are hashes of the original bytes, not filenames or import times.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading

MAX_IMAGE_BYTES = 25 * 1024 * 1024
PROJECT_NAME = r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}'
PAGE_PATH = 'Data/craftu/portfolio.html'
LIBRARY_PATH = 'Data/craftu/portfolio'
IMAGE_NAME = r'[0-9a-f]{64}\.(?:png|jpg|webp|gif)'
LOCK = threading.RLock()


def project_directory(builds, name):
    if not re.fullmatch(PROJECT_NAME, name):
        raise ValueError('Invalid project name')
    from lifecycle.application_paths import projects_root
    root = projects_root()
    project = root / name
    if project.resolve() != project or not project.is_dir():
        raise ValueError('Project not available')
    return project


def safe_path(project, relative):
    relative = Path(relative)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Invalid portfolio path')
    path = project / relative
    if path.resolve() != path:
        raise ValueError('Linked portfolio path')
    return path


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='Portfolio-', delete=False) as output:
            pending = Path(output.name)
            output.write(content)
        os.replace(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def gallery(project):
    manifest = safe_path(project, LIBRARY_PATH + '/photos.json')
    if not manifest.exists():
        return {'photos': []}
    return json.loads(manifest.read_text('utf-8'))


def user_key(name):
    """Readable directory name with a stable suffix; display names are not login IDs."""
    canonical_name = name.casefold()
    slug = re.sub(r'[^a-z0-9]+', '-', canonical_name).strip('-')[:48] or 'user'
    suffix = hashlib.sha256(canonical_name.encode('utf-8')).hexdigest()[:16]
    return slug + '-' + suffix


def write_json(path, value):
    atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def save_gallery(project, manifest):
    # The shared catalog is authoritative. User folders contain derived references,
    # never additional image bytes. Retain known users when their gallery is empty.
    previous = gallery(project)
    users = {}
    for user in previous.get('users', []):
        name = user['name']
        users[user_key(name)] = {'id': user_key(name), 'name': name, 'photos': []}
    for photo in manifest['photos']:
        for name in photo['photographers']:
            key = user_key(name)
            if key not in users:
                users[key] = {'id': key, 'name': name, 'photos': []}
            if photo['id'] not in users[key]['photos']:
                users[key]['photos'].append(photo['id'])
    manifest['users'] = []
    for key, user in sorted(users.items(), key=lambda entry: entry[1]['name'].casefold()):
        write_json(safe_path(project, LIBRARY_PATH + '/users/' + key + '/photos.json'), user)
        manifest['users'].append({'id': key, 'name': user['name'], 'count': len(user['photos'])})
    write_json(safe_path(project, LIBRARY_PATH + '/photos.json'), manifest)


def image_extension(content):
    if content.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if content.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if content[:4] == b'RIFF' and content[8:12] == b'WEBP':
        return 'webp'
    if content[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    raise ValueError('Choose a PNG, JPEG, WebP or GIF image')


def text_field(value, limit):
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ValueError('Invalid photograph text')
    return value.strip()


def import_photo(project, content, photographer='', caption=''):
    """Idempotent import. Preserve the original caption and add new associations."""
    if not 1 <= len(content) <= MAX_IMAGE_BYTES:
        raise ValueError('Photograph must be between 1 byte and 25 MB')
    extension = image_extension(content)
    photographer = text_field(photographer, 128)
    caption = text_field(caption, 2000)
    identity = hashlib.sha256(content).hexdigest()
    filename = identity + '.' + extension
    with LOCK:
        manifest = gallery(project)
        image = safe_path(project, LIBRARY_PATH + '/images/' + filename)
        if not image.exists():
            atomic_write(image, content)
        for photo in manifest['photos']:
            if photo['id'] != identity:
                continue
            if photographer and photographer.casefold() not in [name.casefold() for name in photo['photographers']]:
                photo['photographers'].append(photographer)
                save_gallery(project, manifest)
            elif 'users' not in manifest:
                save_gallery(project, manifest)
            return {'photo': photo, 'duplicate': True}
        photo = {'id': identity, 'file': filename, 'photographers': [photographer] if photographer else [],
                 'caption': caption, 'added': datetime.datetime.now(datetime.timezone.utc).isoformat()}
        manifest['photos'].append(photo)
        save_gallery(project, manifest)
        return {'photo': photo, 'duplicate': False}


def edit_photo(project, request):
    identity = request.get('id', '')
    if not isinstance(identity, str) or not re.fullmatch(r'[0-9a-f]{64}', identity):
        raise ValueError('Invalid photograph identity')
    with LOCK:
        manifest = gallery(project)
        for photo in manifest['photos']:
            if photo['id'] != identity:
                continue
            if request.get('action') == 'caption':
                photo['caption'] = text_field(request.get('caption'), 2000)
            elif request.get('action') == 'delete':
                # Remove from the gallery, but retain the original image for
                # recovery and existing shared links (including published copies).
                manifest['photos'].remove(photo)
            else:
                raise ValueError('Unknown photograph action')
            save_gallery(project, manifest)
            return {'ok': True}
    raise ValueError('Photograph not found')


# Live galleries belong to the save, not to Interactive Fiction content.
WORLD_LIBRARY_PATH = 'CinterForge/portfolio'


def world_user_directory(world, minecraft_id):
    minecraft_id = text_field(minecraft_id, 128)
    if not minecraft_id:
        raise ValueError('Enter your Minecraft ID in Settings')
    return safe_path(world, WORLD_LIBRARY_PATH + '/' + user_key(minecraft_id))


def world_gallery(world, minecraft_id):
    directory = world_user_directory(world, minecraft_id)
    manifest = safe_path(directory, 'photos.json')
    if not manifest.is_file():
        return {'photos': []}
    return json.loads(manifest.read_text('utf-8'))


def world_photo_count(world):
    from lifecycle.world_artifacts import is_filesystem_metadata
    root = safe_path(world, WORLD_LIBRARY_PATH)
    if not root.is_dir():
        return 0
    with LOCK:
        count = 0
        for directory in root.iterdir():
            if is_filesystem_metadata(directory.name) or directory.is_symlink() or not directory.is_dir():
                continue
            if not re.fullmatch(r'[a-z0-9-]+-[0-9a-f]{16}', directory.name):
                continue
            manifest = safe_path(directory, 'photos.json')
            if manifest.is_file():
                count += len(json.loads(manifest.read_text('utf-8'))['photos'])
        return count


def import_world_photo(world, minecraft_id, content, caption=''):
    """Owner-specific import for web uploads and future verified native importers."""
    directory = world_user_directory(world, minecraft_id)
    if not 1 <= len(content) <= MAX_IMAGE_BYTES:
        raise ValueError('Photograph must be between 1 byte and 25 MB')
    extension = image_extension(content)
    caption = text_field(caption, 2000)
    identity = hashlib.sha256(content).hexdigest()
    filename = identity + '.' + extension
    with LOCK:
        manifest = world_gallery(world, minecraft_id)
        image = safe_path(directory, 'images/' + filename)
        if not image.exists():
            atomic_write(image, content)
        for photo in manifest['photos']:
            if photo['id'] == identity:
                return {'photo': photo, 'duplicate': True}
        photo = {'id': identity, 'file': filename, 'caption': caption,
                 'added': datetime.datetime.now(datetime.timezone.utc).isoformat()}
        manifest['photos'].append(photo)
        write_json(safe_path(directory, 'photos.json'), manifest)
        return {'photo': photo, 'duplicate': False}


def world_photo_file(world, minecraft_id, filename):
    if not re.fullmatch(IMAGE_NAME, filename):
        raise ValueError('Invalid photograph filename')
    with LOCK:
        if not any(photo['file'] == filename for photo in world_gallery(world, minecraft_id)['photos']):
            raise ValueError('Photograph not found')
        return safe_path(world_user_directory(world, minecraft_id), 'images/' + filename)


def edit_world_photo(world, minecraft_id, request):
    directory = world_user_directory(world, minecraft_id)
    identity = request.get('id', '')
    if not isinstance(identity, str) or not re.fullmatch(r'[0-9a-f]{64}', identity):
        raise ValueError('Invalid photograph identity')
    with LOCK:
        manifest = world_gallery(world, minecraft_id)
        for photo in manifest['photos']:
            if photo['id'] != identity:
                continue
            if request.get('action') == 'caption':
                photo['caption'] = text_field(request.get('caption'), 2000)
            elif request.get('action') == 'delete':
                manifest['photos'].remove(photo)
            else:
                raise ValueError('Unknown photograph action')
            write_json(safe_path(directory, 'photos.json'), manifest)
            return {'ok': True}
    raise ValueError('Photograph not found')
