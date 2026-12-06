"""Workspace paths and relative asset resolution."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def asset_path(saved, *, base=None):
    """Resolve a saved image path relative to the active base directory."""
    root = Path(base).resolve() if base is not None else ROOT
    path = Path(saved)
    if path.is_absolute():
        if path.exists():
            return path.resolve()
        try:
            path = path.relative_to(root)
        except ValueError:
            parts = path.parts
            if 'plottwist-bench' in parts:
                path = Path(*parts[parts.index('plottwist-bench') + 1:])
            else:
                return path
    return (root / path).resolve()


def relative(path, *, base=None):
    root = Path(base).resolve() if base is not None else ROOT
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError:
        return resolved.as_posix()
