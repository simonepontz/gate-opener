"""Load and check config.yaml and secrets.yaml."""

import logging
import math
import os
import re
import stat
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from .plates import normalize

log = logging.getLogger(__name__)


SYSTEM_CONFIG = Path("/etc/gate-opener/config.yaml")
MAX_AREAS = 16  # a round must stay much shorter than decision.window_s and rearm_s


class ConfigError(Exception):
    pass


@dataclass
class CameraConfig:
    type: str = "usb"
    device: int | str = 0
    width: int = 1280
    height: int = 720
    fps: int = 10
    roi: list[float] = field(default_factory=lambda: [0.0, 0.0, 1.0, 1.0])
    exposure_mode: str = "short"
    shutter_us: int | None = None
    gain: float | None = None
    lens_position: float | None = None


@dataclass
class SearchConfig:
    mode: str = "fixed"
    tile: list[float] = field(default_factory=lambda: [0.5, 0.5])
    overlap: float = 0.5
    follow_margin: float = 1.5
    lost_after: int = 3
    rescan_s: float = 5


@dataclass
class RecognitionConfig:
    detector_size: int = 384
    threads: int = 3
    detector_confidence: float = 0.4
    min_char_confidence: float = 0.85
    min_plate_width_px: int = 50


@dataclass
class DecisionConfig:
    required_reads: int = 3
    window_s: float = 10
    cooldown_s: float = 60
    rearm_s: float = 30


@dataclass
class MotionConfig:
    enabled: bool = True
    threshold: float = 0.01
    hold_s: float = 8
    idle_scan_s: float = 5


@dataclass
class HomeAssistantConfig:
    url: str = "http://homeassistant.local:8123"
    entity_id: str | None = None
    service: str | None = None
    state_entity: str | None = None
    skip_when_state: list[str] = field(default_factory=lambda: ["open", "opening"])
    timeout_s: float = 10


@dataclass
class WebConfig:
    enabled: bool = False
    host: str = "0.0.0.0"  # noqa: S104  the live view is for the home network
    port: int = 8080
    username: str = "gate"
    fps: float = 2


@dataclass
class Config:
    allowed_plates: dict[str, str]
    plate_patterns: list[str]
    dry_run: bool = True
    log_unknown_plates: bool = False
    camera: CameraConfig = field(default_factory=CameraConfig)
    search: SearchConfig = field(default_factory=SearchConfig)
    recognition: RecognitionConfig = field(default_factory=RecognitionConfig)
    decision: DecisionConfig = field(default_factory=DecisionConfig)
    motion: MotionConfig = field(default_factory=MotionConfig)
    home_assistant: HomeAssistantConfig = field(default_factory=HomeAssistantConfig)
    web: WebConfig = field(default_factory=WebConfig)
    ha_token: str = field(default="", repr=False)
    web_password: str = field(default="", repr=False)


def _section(cls: Any, name: str, data: Any) -> Any:
    data = data or {}
    if not isinstance(data, dict):
        raise ConfigError(f"'{name}' must contain settings")
    unknown = set(data) - {f.name for f in fields(cls)}
    if unknown:
        raise ConfigError(f"unknown setting in '{name}': {', '.join(sorted(map(str, unknown)))}")
    return cls(**data)


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except PermissionError as err:
        raise ConfigError(f"no permission to read {path}. Run the command with sudo") from err
    except OSError as err:
        raise ConfigError(f"cannot read {path}: {err.strerror}") from err
    except yaml.YAMLError as err:
        # The parser message can quote file content, so do not print it for secrets.
        raise ConfigError(f"{path} is not valid YAML") from err
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain settings")
    return data


def _secrets_path(config_path: Path) -> Path:
    # Under systemd the token arrives as a credential: only root can read the original.
    folder = os.environ.get("CREDENTIALS_DIRECTORY")
    if folder and (Path(folder) / "secrets.yaml").exists():
        return Path(folder) / "secrets.yaml"
    return config_path.with_name("secrets.yaml")


def load(path: Path) -> Config:
    raw = _read_yaml(path)
    sections = {
        "camera": CameraConfig,
        "search": SearchConfig,
        "recognition": RecognitionConfig,
        "decision": DecisionConfig,
        "motion": MotionConfig,
        "home_assistant": HomeAssistantConfig,
        "web": WebConfig,
    }
    for name, cls in sections.items():
        raw[name] = _section(cls, name, raw.get(name))
    raw["allowed_plates"] = raw.get("allowed_plates") or {}
    raw.setdefault("plate_patterns", [])

    secrets_path = _secrets_path(path)
    if secrets_path.exists():
        if stat.S_IMODE(secrets_path.stat().st_mode) & 0o077:
            log.warning("other users can read %s. Run: chmod 600 %s", secrets_path, secrets_path)
        secrets = _read_yaml(secrets_path)
        raw["ha_token"] = str(secrets.get("ha_token") or "")
        raw["web_password"] = str(secrets.get("web_password") or "")

    config: Config = _section(Config, "config", raw)
    _check(config)
    return config


def areas_along(length: float, size: float, overlap: float) -> int:
    """How many areas of this size cover the length, when neighbours share `overlap` of it."""
    if size >= length:
        return 1
    # An area more for the last 2 percent, or for a rounding error, is not worth its time.
    return max(2, 1 + math.ceil((length - size) / (size * (1 - overlap)) - 0.02))


def _check_search(search: SearchConfig, roi: list[float]) -> None:
    if search.mode not in ("fixed", "scan"):
        raise ConfigError("search.mode must be fixed or scan")
    if not isinstance(search.tile, list) or len(search.tile) != 2 or not all(0 < t <= 1 for t in search.tile):
        raise ConfigError("search.tile must be [width, height], fractions of the picture")
    if not 0 <= search.overlap < 1:
        raise ConfigError("search.overlap must be 0 or more, and less than 1")
    if not 0.5 <= search.follow_margin <= 10:
        raise ConfigError("search.follow_margin must be between 0.5 and 10")
    if search.lost_after < 1:
        raise ConfigError("search.lost_after must be 1 or more")
    if search.rescan_s <= 0:
        raise ConfigError("search.rescan_s must be more than 0")
    across, down = (areas_along(roi[2 + i], search.tile[i], search.overlap) for i in (0, 1))
    if search.mode == "scan" and across * down > MAX_AREAS:
        raise ConfigError(
            f"the search settings give {across * down} areas ({across} x {down}), the limit is {MAX_AREAS}. "
            "Use a larger search.tile, less search.overlap or a smaller camera.roi"
        )


def _check(config: Config) -> None:
    if not isinstance(config.dry_run, bool):
        raise ConfigError("dry_run must be true or false")
    if not config.plate_patterns:
        raise ConfigError("plate_patterns is empty")
    try:
        patterns = [re.compile(p) for p in config.plate_patterns]
    except re.error as err:
        raise ConfigError(f"plate_patterns: {err}") from err

    if not isinstance(config.allowed_plates, dict):
        raise ConfigError('allowed_plates must look like  AB123CD: "name"')
    plates = {}
    for plate, name in config.allowed_plates.items():
        text = normalize(str(plate))
        if not any(p.fullmatch(text) for p in patterns):
            hint = (
                ". Italian plates have no letter I, O, Q or U: did you mean 1 or 0?"
                if set(text) & set("IOQU")
                else ""
            )
            raise ConfigError(f"allowed plate '{plate}' does not match any plate_patterns{hint}")
        plates[text] = str(name or text)
    config.allowed_plates = plates

    cam = config.camera
    if cam.type not in ("picamera", "usb", "file"):
        raise ConfigError("camera.type must be picamera, usb or file")
    roi = cam.roi
    if (
        len(roi) != 4
        or min(roi) < 0
        or min(roi[2:]) <= 0
        or roi[0] + roi[2] > 1.001
        or roi[1] + roi[3] > 1.001
    ):
        raise ConfigError("camera.roi must be [left, top, width, height], fractions inside 0 to 1")
    _check_search(config.search, roi)

    if config.recognition.detector_size not in (256, 384):
        raise ConfigError("recognition.detector_size must be 256 or 384")
    if not 0 < config.recognition.min_char_confidence <= 1:
        raise ConfigError("recognition.min_char_confidence must be between 0 and 1")
    if config.decision.required_reads < 1:
        raise ConfigError("decision.required_reads must be 1 or more")

    if config.web.enabled and len(config.web_password) < 8:
        raise ConfigError("web is enabled: set web_password (8 characters or more) in secrets.yaml")
    if not config.dry_run and not config.ha_token:
        raise ConfigError("dry_run is false: set ha_token in secrets.yaml")
    if not config.dry_run and not config.home_assistant.entity_id:
        raise ConfigError("dry_run is false: set home_assistant.entity_id")
