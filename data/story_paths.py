"""Resolve authored Story roles through the existing ServerSDK contract.

Legacy flat projects remain readable without a native session. Organized
projects require the current owner-staged ServerSDK, not a second path map.
"""
from pathlib import Path


def _layout_contract():
    try:
        from lifecycle.runtime_api import native_module
    except ModuleNotFoundError:
        from runtime_api import native_module
    return native_module('Common/InteractiveFiction/StoryEntities.py')


def organized_source(root):
    root = Path(root)
    marker = root / 'Story'
    if root.name != 'Source' or not (marker.exists() or marker.is_symlink()):
        return False
    return _layout_contract().organized_source(root)


def authored_root(project):
    project = Path(project)
    source = project / 'Source'
    return source if organized_source(source) or (source / 'world.json').is_file() else project / 'Data'


def authored_member(root, role):
    root = Path(root)
    return _layout_contract().authored_member(root, role) if organized_source(root) else root / role


def project_member(project, role):
    """Return a project-relative path for an internal authored role."""
    project = Path(project)
    return authored_member(authored_root(project), role).relative_to(project).as_posix()


def semantic_directory(project):
    project = Path(project)
    return project / ('Intermediates' if organized_source(project / 'Source') else 'Source/Intermediates')
