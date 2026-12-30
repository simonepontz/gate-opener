"""Main loop: camera, motion check, recognition, decision, Home Assistant."""

import json
import logging
import os
import time
from pathlib import Path

from .camera import Camera, MotionDetector, crop, search_area
from .config import Config
from .decision import Decider, Read
from .hass import HomeAssistant, HomeAssistantError
from .plates import mask
from .recognizer import Recognizer
from .search import Search
from .web import LiveView

log = logging.getLogger(__name__)


class Status:
    """Tells "gate-opener doctor" that the service gets pictures. The file is in memory."""

    def __init__(self) -> None:
        folder = os.environ.get("RUNTIME_DIRECTORY")
        self._path = Path(folder) / "status.json" if folder else None
        self._next = 0.0
        self.scan_ms: int | None = None

    def write(self, width: int, height: int, now: float) -> None:
        if self._path is None or now < self._next:
            return
        self._next = now + 5
        data = {"time": time.time(), "width": width, "height": height, "scan_ms": self.scan_ms}
        try:
            self._path.write_text(json.dumps(data))
        except OSError as err:
            log.warning("cannot write %s: %s", self._path, err)


class App:
    def __init__(self, config: Config):
        self.config = config
        self.ha = None
        if config.dry_run:
            log.warning("dry run: the gate will not be opened")
        else:
            self.ha = HomeAssistant(config.home_assistant, config.ha_token)
        if not config.allowed_plates:
            log.warning("allowed_plates is empty: nothing can open the gate")
        self.decider = Decider(config)
        self.recognizer = Recognizer(config.recognition, config.camera.roi)
        self.search = None
        if config.search.mode == "scan":
            self.search = Search(config, self.recognizer, self.decider.wanted)
        self._status = Status()
        self._logged: dict[str, float] = {}

    def run(self) -> None:
        """Runs until the camera stops, which raises CameraError."""
        config = self.config
        camera = Camera(config.camera)
        view = None
        try:
            if config.web.enabled:
                view = LiveView(config.web, config.web_password, camera, config.camera.roi)
                log.info("live view on port %d", view.port)
            motion = MotionDetector(config.motion.threshold)
            active_until = last_scan = float("-inf")
            number = 0
            log.info("watching for %d allowed plates", len(config.allowed_plates))
            while True:
                number, frame = camera.next(number)
                now = time.monotonic()
                self._status.write(frame.shape[1], frame.shape[0], now)
                area = search_area(frame, config.camera.roi)
                parts = None
                if self.search:
                    left, top = area[:2]
                    parts = [
                        (x1 - left, y1 - top, x2 - left, y2 - top)
                        for x1, y1, x2, y2 in self.search.tiles(frame)
                    ]
                if not config.motion.enabled or motion.moved(crop(frame, area), parts):
                    active_until = now + config.motion.hold_s
                active = now <= active_until
                if not active and now - last_scan < config.motion.idle_scan_s:
                    time.sleep(0.05)
                    continue
                last_scan = now
                reads = self.search.read(frame, active) if self.search else self.recognizer.read(frame)
                self._status.scan_ms = round((time.monotonic() - now) * 1000)
                if view:
                    view.show(reads)
                self.handle(reads, now)
                if self.search and any(self.decider.wanted(read) for read in reads):
                    # A round can take longer than hold_s. The car may have stopped meanwhile,
                    # and its plate must still be read in more pictures.
                    active_until = max(active_until, time.monotonic() + config.motion.hold_s)
        finally:
            if view:
                view.close()
            camera.close()

    def handle(self, reads: list[Read], now: float) -> None:
        for read in reads:
            self._log_read(read, now)
        plate = self.decider.update(reads, now)
        if plate is None:
            return
        name = self.config.allowed_plates[plate]
        if self.ha is None:
            log.info("dry run: would open the gate for %s (%s)", plate, name)
            self.decider.opened(plate, now)
            return
        try:
            result = self.ha.open_gate()
        except HomeAssistantError as err:
            if err.maybe_sent:
                # Not repeated: on a toggle button a second press could close the gate.
                log.error("%s (%s): command uncertain, not repeated. %s", plate, name, err)
                self.decider.opened(plate, time.monotonic())
            else:
                log.error("%s (%s): command failed, will retry. %s", plate, name, err)
                self.decider.failed(time.monotonic())
            return
        log.info("%s (%s): %s", plate, name, result)
        self.decider.opened(plate, time.monotonic())

    def _log_read(self, read: Read, now: float) -> None:
        """Log each plate at most once per 30 seconds."""
        self._logged = {k: t for k, t in self._logged.items() if now - t < 30}
        if not self.decider.is_good(read) or read.text in self._logged:
            return
        self._logged[read.text] = now
        allowed = read.text in self.config.allowed_plates
        shown = read.text if allowed or self.config.log_unknown_plates else mask(read.text)
        log.info(
            "%s plate %s, confidence %.2f, width %d px",
            "allowed" if allowed else "unknown",
            shown,
            read.confidence,
            read.width,
        )
