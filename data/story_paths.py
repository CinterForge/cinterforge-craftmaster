"""Resolve normalized Story inputs and legacy projects without moving user data."""
from pathlib import Path

def authored_root(project):
    project = Path(project)
    return project/'Source' if (project/'Source/world.json').is_file() else project/'Data'
