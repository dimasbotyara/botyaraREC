"""Platform-aware paths for botyaraREC's settings, cache, and bundled resources."""

import os
import sys
from pathlib import Path

APP_NAME = "botyaraREC"


def _absolute_environment_path(variable):
    """Return an absolute path from an environment variable, if configured."""
    value = os.environ.get(variable)
    if not value:
        return None

    path = Path(value).expanduser()
    return path if path.is_absolute() else None


def get_config_dir():
    """Return the operating-system configuration directory for this app.

    Linux follows the XDG Base Directory specification. macOS and Windows use
    their conventional per-user application-data locations.
    """
    if sys.platform == "win32":
        base = _absolute_environment_path("APPDATA") or (
            Path.home() / "AppData" / "Roaming"
        )
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = _absolute_environment_path("XDG_CONFIG_HOME") or (
            Path.home() / ".config"
        )

    return base / APP_NAME


def get_cache_dir():
    """Return the operating-system cache directory for this app."""
    if sys.platform == "win32":
        base = _absolute_environment_path("LOCALAPPDATA") or (
            Path.home() / "AppData" / "Local"
        )
        return base / APP_NAME / "Cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / APP_NAME

    base = _absolute_environment_path("XDG_CACHE_HOME") or (
        Path.home() / ".cache"
    )
    return base / APP_NAME


def resource_path(relative_path=""):
    """Resolve a bundled resource independently of the current working dir.

    In a PyInstaller one-file/one-directory build, resources are extracted to
    ``sys._MEIPASS``. When running from source, they are next to this module.
    """
    bundle_root = getattr(sys, "_MEIPASS", None)
    root = Path(bundle_root) if bundle_root else Path(__file__).resolve().parent
    path = Path(relative_path)
    return path if path.is_absolute() else root / path
