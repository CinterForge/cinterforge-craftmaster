"""Bounded read-only log tails for the existing CraftMaster management service."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import stat
import sys
import threading

MAX_BYTES = 128 * 1024
SOURCES = ('management', 'java', 'bedrock', 'bedrock-install', 'display')


def tail(path, *, since=None):
    if path is None:
        return {'available': False, 'text': '', 'truncated': False}
    path = Path(path)
    try:
        if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
            return {'available': False, 'text': '', 'truncated': False}
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                return {'available': False, 'text': '', 'truncated': False}
            origin = since if isinstance(since, int) and 0 <= since <= info.st_size else 0
            start = max(origin, info.st_size - MAX_BYTES)
            stream.seek(start)
            raw = stream.read(MAX_BYTES)
        if start > origin and b'\n' in raw:
            raw = raw.split(b'\n', 1)[1]
        return {'available': True, 'text': raw.decode('utf-8', 'replace'), 'truncated': start > origin}
    except OSError:
        return {'available': False, 'text': '', 'truncated': False}


def append(path, message):
    """Append a management diagnostic to the same console as the native server."""
    path = Path(path)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise OSError('Linked managed log: ' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0), 0o640)
    with os.fdopen(fd, 'a', encoding='utf-8') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError('Not a regular managed log: ' + str(path))
        offset = os.fstat(stream.fileno()).st_size
        stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
        stream.write(f'[{stamp}] [CraftMaster] {message}\n')
        stream.flush()
        return offset


@contextmanager
def capture(directory):
    """Mirror the management service's own output; do not read global journals."""
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    path = directory / f'managed-craftmaster-{stamp}-{os.getpid()}.log'
    lock = threading.RLock()
    with path.open('x', encoding='utf-8') as stream:
        class Tee:
            def __init__(self, original): self.original = original
            def write(self, data):
                with lock:
                    self.original.write(data); self.original.flush()
                    stream.write(data); stream.flush()
                    return len(data)
            def flush(self):
                with lock:
                    self.original.flush(); stream.flush()
            def __getattr__(self, name): return getattr(self.original, name)
        stdout, stderr = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = Tee(stdout), Tee(stderr)
        try:
            yield path
        finally:
            sys.stdout, sys.stderr = stdout, stderr
