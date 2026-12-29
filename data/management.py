"""Launch the existing CraftMaster management controller from an installed Stage.

Terminal supplies only its writable state and shared installed server paths.
This entry point never reads a source checkout or runs a build lifecycle.
The private stdin pipe represents the lifetime of the owning Terminal service.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import sys
import threading


def resource_root(package: Path, target: str, *, mode: str, developer_builds: str | None) -> Path:
    """Bind the exact owner resource closure for the selected runtime mode."""
    if target not in ('mac', 'linux', 'win') or package.name != target:
        raise RuntimeError('Invalid CraftMaster target layout: ' + str(package))
    if mode == 'developer':
        if not developer_builds:
            raise RuntimeError('Developer CraftMaster requires the explicit sibling Builds root')
        builds = Path(developer_builds)
        if (not builds.is_absolute() or builds.name != 'Builds' or
                any(p.is_symlink() for p in (builds, *builds.parents)) or
                package != builds / 'Applications/CinterForgeCraftMaster/Stage' / target):
            raise RuntimeError('Invalid developer CraftMaster resource layout: ' + str(package))
        # Server owner resources are siblings of the CraftMaster owner, not
        # children of its Stage. Keep the verified native package unchanged.
        return builds / 'Applications'
    resources = package.parent.parent
    if package.parent.name != 'CinterForgeCraftMaster' or resources.name != 'Builds':
        raise RuntimeError('Invalid installed CraftMaster resource layout: ' + str(package))
    return resources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', required=True, type=Path)
    parser.add_argument('--servers', required=True, type=Path)
    parser.add_argument('--java-saves', required=True, type=Path)
    args = parser.parse_args()
    data = Path(__file__).resolve().parent
    package = data.parent
    target = {'Darwin': 'mac', 'Linux': 'linux', 'Windows': 'win'}[platform.system()]
    # Capture the development binding before CINTER_BUILDS_ROOT is repurposed
    # as the writable controller state. Never infer development from a path.
    resources = resource_root(package, target,
                              mode=os.environ.get('CINTER_TERMINAL_RUNTIME_MODE', 'installed'),
                              developer_builds=os.environ.get('CINTER_BUILDS_ROOT'))
    state = args.state.absolute()
    servers = args.servers.absolute()
    for path in (state, servers, args.java_saves.absolute()):
        if any(p.is_symlink() for p in (path, *path.parents)) or path == package or path.is_relative_to(package):
            raise RuntimeError('Unsafe installed management state: ' + str(path))
    state.mkdir(parents=True, exist_ok=True)
    # Driver state uses its existing layout, rooted outside the app payload.
    os.environ['CINTER_BUILDS_ROOT'] = str(state)
    os.environ['CINTER_CRAFTMASTER_INSTALLED_SERVERS'] = str(servers)
    os.environ['CINTER_CRAFTMASTER_LOG_ROOT'] = str(servers.parent / 'Logs/CinterForgeCraftMaster')
    os.environ['CINTER_CRAFTMASTER_SAVES_ROOT'] = str(args.java_saves.absolute())
    for key in ('CINTER_WORLD_PROJECT', 'CINTER_CRAFTU_PROJECT', 'CINTER_DEPLOY_PUBLIC_HOST',
                'CINTER_DEPLOY_DIRECT_BEDROCK', 'CINTER_CRAFTMASTER_REFERENCE_ROOT'):
        os.environ.pop(key, None)
    # Only the two installed package namespaces are added to isolated Python.
    sys.path[:0] = [str(package), str(data)]
    from lifecycle import driver
    driver.REPO = package
    driver.INSTALLED_SERVERS = servers
    driver.INSTALLED_RESOURCES = resources
    os.environ['CINTER_CRAFTMASTER_INSTALLED_RESOURCES'] = str(resources)
    print('[CRAFTMASTER] Admin resources: ' + str(resources), flush=True)
    if driver.native_target() != target:
        raise RuntimeError('CraftMaster controller target differs from host')
    binary = package / 'bin' / driver.target_exe(target)
    stop = threading.Event()

    def watch_owner():
        # EOF also covers a crashed Terminal. Never stop an external service.
        try:
            while os.read(sys.stdin.fileno(), 4096):
                pass
        finally:
            stop.set()

    threading.Thread(target=watch_owner, daemon=True).start()
    # The owning Terminal is the only account/entitlement authority. Strip
    # the private grant from the environment before starting any game process.
    from http.client import HTTPConnection, HTTPException
    import json
    import re
    owner_port = os.environ.pop('CINTER_CRAFTMASTER_OWNER_PORT', '')
    owner_grant = os.environ.pop('CINTER_CRAFTMASTER_OWNER_GRANT', '')
    def publisher_authorizer(handler):
        if not owner_port.isdecimal() or not 0 < int(owner_port) < 65536 or not re.fullmatch(r'[A-Za-z0-9_-]{64}', owner_grant):
            return False
        connection = HTTPConnection('127.0.0.1', int(owner_port), timeout=5)
        try:
            # Cookies are scoped to the loopback host, not to its port. Forward
            # only the UCReg cookie; do not expose it to remote worlds.
            from http.cookies import SimpleCookie, CookieError
            cookies = SimpleCookie(handler.headers.get('Cookie', ''))
            cookie = cookies.get('cinterforge_ucreg_session')
            headers = {'X-Cinter-Owner': owner_grant}
            if cookie and re.fullmatch(r'[0-9a-f]{64}', cookie.value):
                headers['Cookie'] = cookie.key + '=' + cookie.value
            connection.request('GET', '/_craftmaster_publisher', headers=headers)
            with connection.getresponse() as response:
                return response.status == 200 and json.loads(response.read(4096)).get('allowed') is True
        except (OSError, HTTPException, ValueError, TypeError, CookieError):
            return False
        finally:
            connection.close()
    driver.start_craftmaster(installed=(binary, data), bind_address='127.0.0.1', stop_event=stop,
                             publisher_authorizer=publisher_authorizer)


if __name__ == '__main__':
    main()
