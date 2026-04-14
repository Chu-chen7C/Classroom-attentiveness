"""Project-relative paths (no hard-coded drive letters)."""
import os

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def backend_dir() -> str:
    return _BACKEND_DIR


def project_root() -> str:
    return os.path.abspath(os.path.join(_BACKEND_DIR, '..'))


def resolve_under_backend(*parts: str) -> str:
    return os.path.join(_BACKEND_DIR, *parts)


def resolve_under_project(*parts: str) -> str:
    return os.path.join(project_root(), *parts)
