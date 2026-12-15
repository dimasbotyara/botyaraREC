"""Load and save user preferences outside the source tree."""

import json

from app_paths import get_config_dir
from quality import (
    DEFAULT_FPS,
    DEFAULT_RESOLUTION,
    FPS_OPTIONS,
    RESOLUTION_CHOICES,
)

SETTINGS_FILENAME = "settings.json"
DEFAULT_SETTINGS = {
    "microphone_source": None,
    "record_mic": True,
    "record_system": True,
    "output_directory": None,
    "fps": DEFAULT_FPS,
    "resolution": DEFAULT_RESOLUTION,
}


def settings_path():
    """Return the per-user settings file location."""
    return get_config_dir() / SETTINGS_FILENAME


def _normalize_settings(values):
    """Keep the persisted schema predictable and reject malformed values."""
    if not isinstance(values, dict):
        values = {}

    microphone_source = values.get("microphone_source")
    if not isinstance(microphone_source, str) or not microphone_source:
        microphone_source = None

    output_directory = values.get("output_directory")
    if not isinstance(output_directory, str) or not output_directory:
        output_directory = None

    record_mic = values.get("record_mic")
    if not isinstance(record_mic, bool):
        record_mic = DEFAULT_SETTINGS["record_mic"]

    record_system = values.get("record_system")
    if not isinstance(record_system, bool):
        record_system = DEFAULT_SETTINGS["record_system"]

    fps = values.get("fps")
    if not isinstance(fps, int) or isinstance(fps, bool) or fps not in FPS_OPTIONS:
        fps = DEFAULT_SETTINGS["fps"]

    resolution = values.get("resolution")
    if resolution not in RESOLUTION_CHOICES:
        resolution = DEFAULT_SETTINGS["resolution"]

    return {
        "microphone_source": microphone_source,
        "record_mic": record_mic,
        "record_system": record_system,
        "output_directory": output_directory,
        "fps": fps,
        "resolution": resolution,
    }


def load_settings():
    """Load preferences, returning safe defaults if the file is absent/bad."""
    try:
        values = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        values = {}

    return _normalize_settings(values)


def save_settings(values):
    """Atomically write preferences to the OS-specific config directory."""
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f"{path.name}.tmp")

    try:
        temporary_path.write_text(
            json.dumps(_normalize_settings(values), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(path)
    except OSError:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise
