"""Small, human-readable application settings stored under %APPDATA%."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

APP_DIR_NAME = "StableBoard"


def _appdata_dir() -> Path:
    override = os.environ.get("STABLEBOARD_CONFIG_DIR")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_DIR_NAME
    return Path.home() / f".{APP_DIR_NAME.lower()}"


def config_dir() -> Path:
    path = _appdata_dir()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return path


def log_path() -> Path:
    return config_dir() / "stableboard.log"


@dataclass
class AppSettings:
    pen_color: str = "#ffffff"
    pen_width: int = 4
    eraser_width: int = 30
    snow_enabled: bool = True
    snow_speed: float = 1.0
    snow_size: float = 1.0
    last_dir: str = ""

    def normalized(self) -> "AppSettings":
        color = str(self.pen_color or "#ffffff").lower()
        if not (len(color) == 7 and color.startswith("#")):
            color = "#ffffff"
        try:
            int(color[1:], 16)
        except ValueError:
            color = "#ffffff"
        try:
            pen_width = int(self.pen_width)
        except (TypeError, ValueError):
            pen_width = 4
        try:
            eraser_width = int(self.eraser_width)
        except (TypeError, ValueError):
            eraser_width = 30
        try:
            snow_speed = float(self.snow_speed)
        except (TypeError, ValueError):
            snow_speed = 1.0
        try:
            snow_size = float(self.snow_size)
        except (TypeError, ValueError):
            snow_size = 1.0
        return AppSettings(
            pen_color=color,
            pen_width=max(1, min(32, pen_width)),
            eraser_width=max(4, min(180, eraser_width)),
            snow_enabled=bool(self.snow_enabled),
            snow_speed=max(0.5, min(2.0, snow_speed)),
            snow_size=max(0.5, min(1.5, snow_size)),
            last_dir=str(self.last_dir or ""),
        )

    @property
    def path(self) -> Path:
        return config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "AppSettings":
        path = config_dir() / "settings.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        known = {field: raw[field] for field in cls.__dataclass_fields__ if field in raw}
        try:
            return cls(**known).normalized()
        except TypeError:
            return cls()

    def save(self) -> None:
        settings = self.normalized()
        target = settings.path
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + f".tmp-{os.getpid()}")
        try:
            temporary.write_text(
                json.dumps(asdict(settings), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(temporary, target)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def remember_dir(self, directory: str) -> None:
        if directory:
            self.last_dir = directory
