"""Native CinterForge storage paths and shared Bedrock license consent."""
import json
import math
import os
import platform
import tempfile
import time
from pathlib import Path

def application_root(explicit=None, *, create=False):
    """Resolve the one native per-user CinterForge root, without Steam discovery."""
    value = explicit or os.environ.get('CINTERFORGE_ROOT')
    if value:
        root = Path(value).expanduser()
    else:
        system = platform.system()
        home = Path.home()
        if system != 'Windows':
            import pwd
            home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        if system == 'Darwin':
            root = home / 'Library/Application Support/CinterForge'
        elif system == 'Windows':
            root = Path(os.environ.get('LOCALAPPDATA') or home / 'AppData/Local') / 'CinterForge'
        else:
            base = Path(os.environ.get('XDG_DATA_HOME') or home / '.local/share')
            root = base / 'CinterForge'
    if not root.is_absolute() or root.is_symlink() or (root.exists() and not root.is_dir()):
        raise ValueError(f'Unsafe CinterForge application root: {root}')
    if any(part.casefold() == 'steamapps' for part in root.resolve().parts):
        raise ValueError(f'CinterForge root cannot be inside Steam: {root}')
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root.resolve()



def projects_root():
    """Authored Projects are independent of generated Builds and runtime packs."""
    configured = os.environ.get('CINTERFORGE_PROJECTS_ROOT')
    root = Path(configured).expanduser() if configured else application_root() / 'Projects'
    if not root.is_absolute() or any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError('Unsafe Projects root: ' + str(root))
    return root


class BedrockConsent:
    """One explicit license receipt per native user (or configured server root)."""

    EULA = 'https://www.minecraft.net/en-us/eula'
    PRIVACY = 'https://www.minecraft.net/en-us/privacy'
    SCHEMA = 'cinterforge.bedrock.acceptance.v1'

    def __init__(self, native, app, run_root, *, developer_builds=None):
        native = Path(native)
        self.app = app
        self.receipt = native / 'Settings/Licenses/Bedrock.json'
        roots = [Path(run_root).parent, native / 'Servers/Bedrock/Run']
        if developer_builds is not None:
            roots.append(Path(developer_builds) / 'Servers/Run/Bedrock')
        self.legacy = tuple(dict.fromkeys(
            folder / name / 'eula-acceptance.json'
            for folder in roots
            for name in (app, 'CinterForgeTerminal', 'CinterForgeCraftMaster')
        ))

    @staticmethod
    def _check_path(path):
        if any(part.is_symlink() for part in (path, *path.parents)):
            raise RuntimeError('Unsafe linked Bedrock license path: ' + str(path))

    def _read(self, path):
        self._check_path(path)
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return None
        except (ValueError, UnicodeError) as error:
            raise RuntimeError('Invalid Bedrock license receipt: ' + str(path)) from error
        if not isinstance(record, dict):
            raise RuntimeError('Invalid Bedrock license receipt: ' + str(path))
        timestamp = record.get('timestamp_utc')
        valid = (record.get('schema') == self.SCHEMA and
                 record.get('accepted') is True and
                 record.get('eula') == self.EULA and
                 record.get('privacy') == self.PRIVACY and
                 type(timestamp) in (int, float) and math.isfinite(timestamp) and timestamp > 0)
        return record if valid else {}

    def _write(self, record):
        self._check_path(self.receipt)
        self.receipt.parent.mkdir(parents=True, exist_ok=True)
        pending = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=self.receipt.parent, prefix='Bedrock-',
                                             suffix='.tmp', delete=False) as stream:
                pending = Path(stream.name)
                json.dump(record, stream, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(pending, self.receipt)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)

    def accepted(self):
        record = self._read(self.receipt)
        if record is not None:
            # An existing shared receipt is authoritative, even if declined or outdated.
            return bool(record)
        for path in self.legacy:
            record = self._read(path)
            if record and record.get('application') == path.parent.name:
                # Preserve the original explicit acceptance and its timestamp.
                self._write(record)
                print('Bedrock EULA acceptance migrated: ' + str(self.receipt), flush=True)
                return True
        return False

    def accept(self, confirmed):
        if confirmed is not True:
            raise ValueError('Explicit EULA acceptance is required')
        self._write({'schema': self.SCHEMA, 'accepted': True,
                     'eula': self.EULA, 'privacy': self.PRIVACY,
                     'timestamp_utc': time.time(), 'application': self.app})
        return {'eula_accepted': True}
