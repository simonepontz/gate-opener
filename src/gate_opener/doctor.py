"""Checks of "sudo gate-opener doctor". They never move the gate."""

import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import cv2

from .camera import Camera, check_ribbon_camera
from .config import Config
from .hass import HomeAssistant
from .recognizer import Recognizer

ASSETS = Path(__file__).parent / "assets"
SAMPLE_PLATE = "WV374ZT"
STATUS = Path("/run/gate-opener/status.json")

Result = tuple[str, str]  # "ok", "warn" or "fail", and a sentence


def systemd(*args: str) -> str:
    try:
        done = subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip()


def check_plates(config: Config) -> Result:
    count = len(config.allowed_plates)
    return ("ok", f"{count} allowed") if count else ("warn", "the list is empty, nothing can open the gate")


def check_recognition(config: Config) -> Result:
    frame = cv2.imread(str(ASSETS / "sample.jpg"))
    if frame is None:
        return "fail", "the test picture is missing"
    recognizer = Recognizer(config.recognition, [0.0, 0.0, 1.0, 1.0])
    recognizer.read(frame)
    start = time.perf_counter()
    texts = [read.text for read in recognizer.read(frame)]
    speed = f"{(time.perf_counter() - start) * 1000:.0f} ms per picture"
    if texts != [SAMPLE_PLATE]:
        return "fail", f"read {texts or 'nothing'} instead of {SAMPLE_PLATE} on the test picture"
    return "ok", f"test picture read correctly, {speed}"


def check_camera(config: Config) -> Result:
    if systemd("is-active", "gate-opener") == "active":
        # The service holds the camera, so ask the service.
        try:
            status = json.loads(STATUS.read_text())
        except (OSError, ValueError):
            if config.camera.type == "picamera":
                check_ribbon_camera()  # the service may be failing and restarting because of this
            return "warn", "the service has not reported a picture yet. Try again in 30 seconds"
        age = time.time() - status["time"]
        text = f"service gets {status['width']}x{status['height']} pictures, last report {age:.0f} s ago"
        return ("ok" if age < 30 else "fail"), text
    camera = Camera(config.camera)
    try:
        number = 0
        for _ in range(5):  # the first pictures are often dark
            number, frame = camera.next(number)
    finally:
        camera.close()
    brightness = float(frame.mean())
    text = f"{frame.shape[1]}x{frame.shape[0]}, brightness {brightness:.0f} of 255"
    return ("ok", text) if brightness > 15 else ("warn", f"{text}. Too dark to read a plate")


def check_home_assistant(config: Config) -> Result:
    if not config.ha_token:
        return "fail", "no token. Run: sudo gate-opener setup"
    ha = HomeAssistant(config.home_assistant, config.ha_token)
    text = f"{ha.entity_id} is '{ha.state(ha.entity_id)}', command {ha.domain}.{ha.service}"
    if ha.state_entity is None:
        return "warn", f"{text}. No state_entity: an open gate could get the command too"
    if ha.state_entity != ha.entity_id:
        text += f", state from {ha.state_entity}: '{ha.state(ha.state_entity)}'"
    return "ok", text


def check_outside(config: Config) -> Result:
    if os.environ.get("ORT_DISABLE_TELEMETRY") != "1":
        return "fail", "the usage data of ONNX Runtime is not switched off"
    rules = systemd("show", "gate-opener", "--property=IPAddressDeny", "--value")
    if not rules:
        return "warn", "usage data is off, but the service has no block for internet addresses"
    return "ok", "usage data is off, and the service may use only home network addresses"


def check_service(config: Config) -> Result:
    state = systemd("is-active", "gate-opener") or "unknown"
    mode = "test mode, the gate does not move" if config.dry_run else "live, the gate opens"
    return ("ok" if state == "active" else "warn"), f"{state}, {mode}"


CHECKS: list[tuple[str, Callable[[Config], Result]]] = [
    ("Plates", check_plates),
    ("Recognition", check_recognition),
    ("Camera", check_camera),
    ("Home Assistant", check_home_assistant),
    ("Internet", check_outside),
    ("Service", check_service),
]


def results(config: Config) -> Iterator[tuple[str, str, str]]:
    for name, check in CHECKS:
        try:
            level, text = check(config)
        except Exception as err:  # one broken part must not hide the other checks
            level, text = "fail", str(err) or type(err).__name__
        yield name, level, text


def run(config: Config) -> int:
    failed = False
    for name, level, text in results(config):
        failed |= level == "fail"
        print(f"{level.upper():4}  {name + ':':16}{text}", flush=True)
    return 1 if failed else 0
