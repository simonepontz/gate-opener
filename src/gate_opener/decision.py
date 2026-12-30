"""Decide when a series of plate reads is good enough to open the gate.

Rules:
* The text must match an allowed plate exactly. Characters are never "corrected".
* The same plate must be read in several different frames.
* A plate that is only partly visible never counts.
* A confident read that is almost, but not exactly, the allowed plate cancels the
  reads collected so far. This covers a visitor whose plate is one character away.
* After an opening there is a cooldown, and the plate must leave the view before
  it can open the gate again. A car parked in front of the camera opens it once.
"""

import re
from collections import defaultdict, deque
from dataclasses import dataclass

from .config import Config
from .plates import differences


@dataclass(frozen=True)
class Read:
    text: str
    confidence: float  # of the weakest character
    box: tuple[int, int, int, int]  # x1, y1, x2, y2 in the full frame
    cut: bool = False  # part of the plate is outside the picture that was searched

    @property
    def width(self) -> int:
        return self.box[2] - self.box[0]


class Decider:
    NEAR_MISS = 2

    def __init__(self, config: Config):
        self._allowed = config.allowed_plates
        self._patterns = [re.compile(p) for p in config.plate_patterns]
        self._rules = config.decision
        self._min_confidence = config.recognition.min_char_confidence
        self._min_width = config.recognition.min_plate_width_px
        self._reads: dict[str, deque[float]] = defaultdict(deque)
        self._last_seen: dict[str, float] = {}
        self._blocked: set[str] = set()  # opened, and still in view since then
        self._last_open: float | None = None
        self._retry_at = 0.0

    def is_good(self, read: Read) -> bool:
        return (
            not read.cut
            and read.confidence >= self._min_confidence
            and read.width >= self._min_width
            and any(p.fullmatch(read.text) for p in self._patterns)
        )

    def wanted(self, read: Read) -> bool:
        """This read counts for an opening. False for a car that already opened the gate."""
        return self.is_good(read) and read.text in self._allowed and read.text not in self._blocked

    def update(self, reads: list[Read], now: float) -> str | None:
        """Add the reads of one frame. Returns a plate if the gate should open."""
        for plate in list(self._blocked):
            if now - self._last_seen.get(plate, now) >= self._rules.rearm_s:
                self._blocked.discard(plate)

        good = {r.text for r in reads if self.is_good(r)}
        # Any sighting counts as "still in view", even a weak one.
        for text in {r.text for r in reads} & self._allowed.keys():
            self._last_seen[text] = now

        for text in good - self._allowed.keys():
            for plate, times in self._reads.items():
                if differences(text, plate) <= self.NEAR_MISS:
                    times.clear()

        for plate in sorted(good & self._allowed.keys()):
            times = self._reads[plate]
            times.append(now)
            while times and now - times[0] > self._rules.window_s:
                times.popleft()
            if len(times) >= self._rules.required_reads and self._may_open(plate, now):
                return plate
        return None

    def _may_open(self, plate: str, now: float) -> bool:
        if plate in self._blocked or now < self._retry_at:
            return False
        return self._last_open is None or now - self._last_open >= self._rules.cooldown_s

    def opened(self, plate: str, now: float) -> None:
        """Call after the command was sent, or may have been sent."""
        self._last_open = now
        self._last_seen[plate] = now
        self._blocked.add(plate)
        self._reads.clear()

    def failed(self, now: float, retry_after: float = 5.0) -> None:
        """Call when the command was certainly not carried out."""
        self._retry_at = now + retry_after
