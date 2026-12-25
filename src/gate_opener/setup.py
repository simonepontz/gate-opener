"""Questions of "sudo gate-opener setup"."""

import getpass
import re
from collections.abc import Callable
from pathlib import Path

from . import settings
from .config import Config, ConfigError, load
from .hass import SERVICES, HomeAssistant, HomeAssistantError
from .plates import normalize

Ask = Callable[[str], str]


def find_camera() -> tuple[str, int | str]:
    """The ribbon camera if there is one, else the first USB camera."""
    try:
        from picamera2 import Picamera2

        if any("usb" not in str(c.get("Id", "")).lower() for c in Picamera2.global_camera_info()):
            return "picamera", 0
    except Exception as err:  # libcamera raises many types, and a USB camera may still work
        print(f"  (Raspberry Pi camera check: {err})")
    usb = sorted(Path("/dev/v4l/by-id").glob("*-video-index0"))
    return ("usb", str(usb[0])) if usb else ("none", 0)


def _question(ask: Ask, text: str, default: str = "") -> str:
    answer = ask(f"{text} [{default}]: " if default else f"{text}: ").strip()
    return answer or default


def _ask_plates(ask: Ask, config: Config) -> dict[str, str]:
    current = ", ".join(config.allowed_plates)
    patterns = [re.compile(p) for p in config.plate_patterns]
    while True:
        answer = _question(ask, "Allowed plates, separated by commas", current)
        plates = [normalize(p) for p in answer.split(",") if normalize(p)]
        wrong = [p for p in plates if not any(r.fullmatch(p) for r in patterns)]
        if not wrong:
            return {p: config.allowed_plates.get(p, p) for p in plates}
        print(f"  Not an Italian plate format: {', '.join(wrong)}. Example: AB123CD (never I, O, Q, U)")


def _ask_gate(ask: Ask, config: Config) -> tuple[str, str, str | None]:
    url = _question(ask, "Home Assistant address", config.home_assistant.url)
    if "://" not in url:
        url = f"http://{url}"
    while True:
        entity = _question(ask, "Gate entity, for example cover.gate", config.home_assistant.entity_id or "")
        if re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity) and entity.split(".")[0] in SERVICES:
            break
        print(f"  Write it as type.name. Known types: {', '.join(SERVICES)}")
    state = config.home_assistant.state_entity
    if not entity.startswith("cover."):
        print("  If this entity toggles the gate, a command can close a gate that is already open.")
        print("  An entity that knows if the gate is open prevents this.")
        state = _question(ask, "Entity with the gate state (empty if there is none)", state or "") or None
    return url, entity, state


def run(path: Path, ask: Ask = input, ask_secret: Ask = getpass.getpass) -> Config:
    """Ask, write config.yaml and secrets.yaml, and check them. The gate does not move."""
    config = load(path)
    secrets_path = path.with_name("secrets.yaml")
    secrets = secrets_path.read_text(encoding="utf-8")
    text = path.read_text(encoding="utf-8")

    kind, device = find_camera()
    if kind == "none":
        print("Camera: none found. Connect one and run this command again.")
    else:
        print(f"Camera: found {'the Raspberry Pi camera' if kind == 'picamera' else device}")
        text = settings.set_value(text, "camera.type", kind)
        text = settings.set_value(text, "camera.device", device)

    url, entity, state = _ask_gate(ask, config)
    text = settings.set_value(text, "home_assistant.url", url)
    text = settings.set_value(text, "home_assistant.entity_id", entity)
    text = settings.set_value(text, "home_assistant.state_entity", state)

    keep = " (empty keeps the current one)" if config.ha_token else ""
    while not (
        token := ask_secret(f"Home Assistant access token, not shown{keep}: ").strip() or config.ha_token
    ):
        print("  A token is needed. In Home Assistant: your profile, Security, Long-lived access tokens")
    text = settings.set_plates(text, _ask_plates(ask, config))

    settings.write(secrets_path, settings.set_value(secrets, "ha_token", token))
    settings.write(path, text)

    config = load(path)
    try:
        ha = HomeAssistant(config.home_assistant, config.ha_token)
        print(f"Home Assistant: connected, {ha.entity_id} is '{ha.state(ha.entity_id)}'")
        if ha.state_entity and ha.state_entity != ha.entity_id:
            print(f"Home Assistant: {ha.state_entity} is '{ha.state(ha.state_entity)}'")
    except HomeAssistantError as err:
        print(f"Home Assistant: PROBLEM, {err}")
        print("The answers are saved. Run 'sudo gate-opener setup' again to correct them.")
    return config


def set_test_mode(path: Path, on: bool) -> None:
    config = load(path)
    if not on:
        if not config.allowed_plates:
            raise ConfigError("no allowed plates yet. Run: sudo gate-opener setup")
        if not config.ha_token:
            raise ConfigError("no Home Assistant token yet. Run: sudo gate-opener setup")
        ha = HomeAssistant(config.home_assistant, config.ha_token)
        ha.state(ha.state_entity or ha.entity_id)
    settings.write(path, settings.set_value(path.read_text(encoding="utf-8"), "dry_run", on))
