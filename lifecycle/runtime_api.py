"""Thin REST transport adapter for the existing management HTTP listener."""
import json
import os
from pathlib import Path, PurePosixPath
import hashlib
import importlib.util
import sys

# Set by the installed management entry point from its actual release tuple.
# The hosted controller and the immutable release are separate directories.
installed_data = None


def server_sdk_members(root):
    """Resolve only verified owner-staged server files, never Story paths."""
    root = Path(root).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError('Linked ServerSDK root')
    manifest = root/'Manifest.json'
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError('ServerSDK not staged: '+str(root))
    doc = json.loads(manifest.read_text('utf-8'))
    if doc.get('schema') != 'cinterforge.server-sdk.v1' or not isinstance(doc.get('files'), dict):
        raise ValueError('Invalid ServerSDK manifest')
    result = {'Manifest.json': manifest}
    for name, expected in doc['files'].items():
        rel = PurePosixPath(name)
        if (not rel.parts or rel.is_absolute() or '..' in rel.parts or '\\' in name or ':' in name
                or any(p.startswith('.') for p in rel.parts) or name == 'Manifest.json'):
            raise ValueError('Unsafe ServerSDK member: '+name)
        path = root.joinpath(*rel.parts)
        if (not path.is_file() or any(p.is_symlink() for p in (path, *path.parents))
                or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
            raise ValueError('ServerSDK manifest mismatch: '+name)
        result[name] = path
    # Import only the sealed closure. Finder debris is never a release member.
    actual = set()
    for path in root.rglob('*'):
        rel = path.relative_to(root)
        if any(p in ('.DS_Store', '__MACOSX') or p.startswith('._') for p in rel.parts):
            continue
        if path.is_symlink() or path.suffix == '.pyc':
            raise ValueError('Linked or cached ServerSDK executable members')
        if path.is_file():
            actual.add(rel.as_posix())
    if actual != set(result) or '__init__.py' not in result:
        raise ValueError('Unexpected ServerSDK release members')
    return result


def server_sdk_root(builds=None):
    configured = os.environ.get('CINTERFORGE_SERVER_SDK_ROOT')
    if configured:
        return Path(configured)
    builds = Path(builds or os.environ.get('CINTER_BUILDS_ROOT') or Path(__file__).resolve().parents[2]/'Builds')
    return builds/'Applications/CinterForgeServer/ServerSDK/Stage/ServerSDK'


def load_server_sdk(root):
    """Import the verified owner package under a revision-specific namespace."""
    members = server_sdk_members(root)
    root = Path(root).absolute()
    name = '_cinterforge_serversdk_'+hashlib.sha256(str(root).encode()+members['Manifest.json'].read_bytes()).hexdigest()
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, members['__init__.py'], submodule_search_locations=[str(root)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        previous_bytecode = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(module)
            __import__(name+'.Common.CinterForgeREST')
        except BaseException:
            for key in list(sys.modules):
                if key == name or key.startswith(name+'.'):
                    sys.modules.pop(key, None)
            raise
        finally:
            sys.dont_write_bytecode = previous_bytecode
    return sys.modules[name+'.Common.CinterForgeREST']


from functools import lru_cache


def native_module(member, data=None):
    """Load fixed native implementation modules from the installed code closure.

    Build verifies ServerSDK hashes. Do not gate native world startup on a
    runtime content manifest. The development checkout uses the owner Stage.
    No authored path or REST input can select an executable module here.
    """
    if member not in ('Java/Console.py', 'Java/Events.py', 'Java/Dialogs.py', 'Java/Commands.py',
                      'Bedrock/Commands.py', 'Bedrock/Transport.py', 'Common/CommandInput.py',
                      'Common/InteractiveFiction/StoryEntities.py'):
        raise ValueError('Unknown native SDK module')
    if installed_data is not None:
        # No developer Stage or controller-relative fallback in an installed service.
        return _native_module_at((Path(data) if data is not None else installed_data).joinpath('ServerSDK', member).absolute(), member)
    packaged = Path(data)/'ServerSDK' if data is not None else Path(__file__).resolve().parents[1]/'data/ServerSDK'
    # Installed controller lifecycle modules are themselves in data/lifecycle
    # in some entrypoints; resolve that sibling layout too.
    if not packaged.is_dir():
        sibling = Path(__file__).resolve().parents[1]/'ServerSDK'
        if sibling.is_dir():
            packaged = sibling
    path = (packaged if packaged.is_dir() else server_sdk_root())/member
    return _native_module_at(path.absolute(), member)


@lru_cache(maxsize=None)
def _native_module_at(path, member):
    name = '_cinterforge_native_'+member.replace('/', '_').removesuffix('.py')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    # Avoid creating bytecode cache files inside the sealed distribution.
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def create(control):
    packaged = Path(control.data)/'ServerSDK'
    # Installed deployments consume their sealed runtime copy.
    sdk = load_server_sdk(packaged if installed_data is not None or packaged.exists() else server_sdk_root())
    def capabilities():
        return {'api_version': '1', 'world': control.selected,
                'editions': {'java': control.java_status(), 'bedrock': control.bedrock_status()},
                'command_results': 'submitted', 'story_rest_transport': False,
                'automatic_extension_loading': False,
                'approved_extension_reload': bool(os.environ.get('CINTERFORGE_REST_EXTENSIONS'))}
    api = sdk.RestAPI(capabilities, lambda payload: control.action('command', payload),
                      selected_world=lambda: control.selected,
                      approvals=os.environ.get('CINTERFORGE_REST_EXTENSIONS'))
    # A broken optional extension must not block the native management API.
    if api.approvals is not None:
        try:
            api.load_approved()
        except Exception as exc:
            print('[CraftMaster] Approved REST extension load failed: '+str(exc), flush=True)
    return api


def handle(owner, handler, method, path):
    """Owner-local only. Do not expose a new unauthenticated public API."""
    if not owner.owner_loopback(handler) or not owner.management_authorized(handler, write=method == 'POST'):
        return 403, {'error': 'Trusted local owner access required'}
    if handler.path != path or method not in ('GET', 'POST'):
        return 400, {'error': 'Unsupported method or query'}
    payload = None
    if method == 'POST':
        try:
            size = int(handler.headers.get('Content-Length', '0'))
            if not 1 <= size <= 65536 or handler.headers.get_content_type() != 'application/json':
                raise ValueError('Invalid request length or content type')
            raw = handler.rfile.read(size)
            if len(raw) != size:
                raise ValueError('Incomplete request body')
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError('Expected JSON object')
        except (ValueError, TypeError, UnicodeError):
            return 400, {'error': 'Invalid JSON request'}
    try:
        with owner.management.lock:
            if owner.management.closing:
                raise RuntimeError('Management is shutting down')
            if owner.runtime_api is None:
                owner.runtime_api = create(owner.management)
            return owner.runtime_api.dispatch(method, path, payload)
    except (ValueError, KeyError, TypeError) as exc:
        return 400, {'error': str(exc)}
    except (RuntimeError, OSError) as exc:
        return 409, {'error': str(exc)}
    except Exception as exc:
        print('[CraftMaster] REST extension failed: '+type(exc).__name__, flush=True)
        return 500, {'error': 'REST extension failed'}
