"""Remember the data folder and the pictures folder between runs."""

from __future__ import annotations

import json
from pathlib import Path

SETTINGS_NAME = "settings.json"


def settings_path(app_directory: Path) -> Path:
    return Path(app_directory) / SETTINGS_NAME


def load_settings(app_directory: Path) -> dict:
    path = settings_path(app_directory)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(app_directory: Path, settings: dict) -> None:
    path = settings_path(app_directory)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
