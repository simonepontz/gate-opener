"""Search mode "scan": look for a plate in several small areas, then only around it.

The model makes its input small, so it misses narrow plates in a large picture. A round
over small, overlapping areas finds them wherever the car stops, but takes one look for
each area. Following the plate then takes one look for each picture.

A round uses one picture for all areas, because the car moves. camera.roi is the outer
limit: nothing outside it is searched.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from .camera import Box, Frame, search_area
from .config import Config, areas_along
from .decision import Read
from .recognizer import Recognizer, near_edge, overlap, wider_area

log = logging.getLogger(__name__)
MAX_IDLE = 4  # places of parked cars to look at while nothing moves


@dataclass
class Target:
    """A plate that is followed."""

    box: Box
    misses: int = 0


def tiles(frame: Frame, roi: list[float], tile: list[float], share: float) -> list[Box]:
    """The areas of one round, row by row. The last one in each direction ends at the edge of roi."""
    left, top, right, bottom = search_area(frame, roi)
    height, width = frame.shape[:2]

    def split(low: int, high: int, size: int) -> list[tuple[int, int]]:
        size = max(1, min(size, high - low))
        count = areas_along(high - low, size, share)
        starts = [low + round(i * size * (1 - share)) for i in range(count - 1)] + [high - size]
        return [(start, start + size) for start in starts]

    return [
        (x1, y1, x2, y2)
        for y1, y2 in split(top, bottom, round(tile[1] * height))
        for x1, x2 in split(left, right, round(tile[0] * width))
    ]


def around(plate: Box, margin: float, limit: Box) -> Box:
    """The plate with `margin` plate widths on every side, inside the limit."""
    space = round(margin * (plate[2] - plate[0]))
    return (
        max(plate[0] - space, limit[0]),
        max(plate[1] - space, limit[1]),
        min(plate[2] + space, limit[2]),
        min(plate[3] + space, limit[3]),
    )


def _distance(area: Box, plate: Box) -> int:
    """From centre to centre, squared. Only for sorting."""
    x = area[0] + area[2] - plate[0] - plate[2]
    y = area[1] + area[3] - plate[1] - plate[3]
    return x * x + y * y


def _best(reads: list[Read]) -> list[Read]:
    """One read for each text. Whole views of one plate can disagree. All texts are kept
    then, so that the decision rules see the doubt."""
    best: dict[str, Read] = {}
    for read in reads:
        if read.text not in best or read.confidence > best[read.text].confidence:
            best[read.text] = read
    return list(best.values())


class Search:
    def __init__(self, config: Config, recognizer: Recognizer, wanted: Callable[[Read], bool]):
        """`wanted` tells if a read can lead to an opening. The first round stops there."""
        self._roi = config.camera.roi
        self._rules = config.search
        self._slow = config.decision.window_s / 2
        self._recognizer = recognizer
        self._wanted = wanted
        self._targets: list[Target] = []
        self._last: list[Box] = []  # where plates were seen last, also after they were lost
        self._round_at = float("-inf")
        self._next_tile = 0

    def tiles(self, frame: Frame) -> list[Box]:
        return tiles(frame, self._roi, self._rules.tile, self._rules.overlap)

    def read(self, frame: Frame, active: bool) -> list[Read]:
        """The plates in this picture. `active` means that something moved a short time ago."""
        limit = search_area(frame, self._roi)
        if not active:
            return self._idle(frame, limit)
        if self._targets and time.monotonic() < self._round_at:
            reads = self._look_around([t.box for t in self._targets], frame, limit)
        else:
            reads = self._round(frame, limit)
        self._update(reads, limit)
        return reads

    def _idle(self, frame: Frame, limit: Box) -> list[Read]:
        """Nothing moves. Keep parked cars known, and look at one more area each time.

        A full round every few seconds, day and night, would only make heat. A plate that is
        not read here is not lost: without movement it must still be in its place.
        """
        areas = self.tiles(frame)
        self._next_tile = (self._next_tile + 1) % len(areas)
        tile = areas[self._next_tile]
        views = [(read, near_edge(read.box, tile)) for read in self._recognizer.read_area(frame, tile)]
        near = self._look_around(self._last, frame, limit)
        reads = self._merge([(read, False) for read in near] + views, frame, limit)
        found = [read.box for read in reads]
        self._last = (found + [b for b in self._last if not any(overlap(b, f) for f in found)])[:MAX_IDLE]
        self._targets = []  # the next movement starts a round
        return reads

    def _round(self, frame: Frame, limit: Box) -> list[Read]:
        start = time.monotonic()
        areas = self.tiles(frame)
        if self._last:
            areas.sort(key=lambda area: _distance(area, self._last[0]))
        first = not self._targets
        views: list[tuple[Read, bool]] = []
        for area in areas:
            views += [(read, near_edge(read.box, area)) for read in self._recognizer.read_area(frame, area)]
            # The next pictures show if the plate is right. A round while a plate is followed
            # is never cut short: it looks for a second car.
            if first and any(self._wanted(read) and not doubtful for read, doubtful in views):
                break
        reads = self._merge(views, frame, limit)
        end = time.monotonic()
        # Counted from the end. A round can take longer than rescan_s, and there must be time
        # to follow the plate before the next one.
        self._round_at = end + self._rules.rescan_s
        if end - start > self._slow:
            log.warning(
                "one search of %d areas took %.1f s. A smaller camera.roi or a larger search.tile is faster",
                len(areas),
                end - start,
            )
            self._slow = float("inf")  # say it once
        return reads

    def _look_around(self, plates: list[Box], frame: Frame, limit: Box) -> list[Read]:
        views = []
        for plate in plates:
            area = around(plate, self._rules.follow_margin, limit)
            views += [(read, False) for read in self._recognizer.look(frame, area, limit)]
        return self._merge(views, frame, limit)

    def _merge(self, views: list[tuple[Read, bool]], frame: Frame, limit: Box) -> list[Read]:
        """One plate can be in several areas. Use the views that show it whole.

        Each view comes with a mark: is it doubtful, because it is near the edge of its area?
        If all views of a plate are doubtful, look once more, in an area around the plate.
        """
        reads: list[Read] = []
        while views:
            group, views = views[:1], views[1:]
            grown = True
            while grown:
                same = [v for v in views if any(overlap(v[0].box, g[0].box) for g in group)]
                views = [v for v in views if v not in same]
                group += same
                grown = bool(same)
            whole = [read for read, doubtful in group if not doubtful]
            if not whole:
                boxes = [read.box for read, _ in group]
                area = wider_area(limit, self.tiles(frame)[0], boxes)
                again = self._recognizer.read_area(frame, area)
                whole = [r for r in again if any(overlap(r.box, box) for box in boxes)]
            candidates = whole or [read for read, _ in group]
            reads += _best([read for read in candidates if not read.cut] or candidates)
        return reads

    def _update(self, reads: list[Read], limit: Box) -> None:
        targets = [Target(read.box) for read in reads]
        for old in self._targets:
            area = around(old.box, self._rules.follow_margin, limit)
            if any(overlap(read.box, area) for read in reads):
                continue
            if old.misses + 1 < self._rules.lost_after:
                targets.append(Target(old.box, old.misses + 1))
            else:
                self._round_at = float("-inf")  # lost: search everywhere in the next picture
        self._targets = targets
        if targets:
            self._last = [target.box for target in targets]
