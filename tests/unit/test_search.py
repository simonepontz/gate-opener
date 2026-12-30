"""Search mode "scan". The models, the camera and the clock are replaced."""

from types import SimpleNamespace

import numpy as np
import pytest

from gate_opener.camera import CameraError, MotionDetector
from gate_opener.config import CameraConfig, SearchConfig
from gate_opener.decision import Read
from gate_opener.main import App
from gate_opener.recognizer import Recognizer, touches_edge
from gate_opener.search import Search, around, tiles

from .conftest import MINE, config

FRAME = np.zeros((720, 1280, 3), np.uint8)
FULL = [0.0, 0.0, 1.0, 1.0]
HALF = [0.5, 0.5]
OTHER = "XY987ZW"
STRANGER = "ZZ999ZZ"
LOWER_LEFT = (200, 560, 320, 590)
UPPER_RIGHT = (1000, 100, 1120, 130)


class World(Recognizer):
    """Plates in the picture, and a clock that only looks and pictures move forward."""

    def __init__(self, plates=None, look_s=0.1):
        self.plates = plates or {}
        self.look_s = look_s
        self.now = 1000.0
        self.areas = []

    def read_area(self, frame, area):
        self.areas.append(area)
        self.now += self.look_s
        reads = []
        for text, box in self.plates.items():
            seen = max(box[0], area[0]), max(box[1], area[1]), min(box[2], area[2]), min(box[3], area[3])
            if seen[0] < seen[2] and seen[1] < seen[3]:
                reads.append(Read(text if seen == box else text[1:], 0.99, seen, touches_edge(seen, area)))
        return reads

    def looks(self):
        """How many looks since the last call."""
        count, self.areas = len(self.areas), []
        return count


@pytest.fixture
def make(monkeypatch):
    def run(plates=None, roi=FULL, look_s=0.1, wanted=lambda read: False, **settings):
        world = World(plates, look_s)
        monkeypatch.setattr("gate_opener.search.time.monotonic", lambda: world.now)
        search_config = SearchConfig(mode="scan", **settings)
        return world, Search(config(camera=CameraConfig(roi=roi), search=search_config), world, wanted)

    return run


def texts(reads):
    return sorted(read.text for read in reads)


def test_nine_areas_in_the_full_picture():
    found = tiles(FRAME, FULL, HALF, 0.5)
    assert found == [(x, y, x + 640, y + 360) for y in (0, 180, 360) for x in (0, 320, 640)]


def test_areas_stay_inside_roi():
    found = tiles(FRAME, [0.0, 0.3, 1.0, 0.7], HALF, 0.5)
    assert found == [(x, y, x + 640, y + 360) for y in (216, 360) for x in (0, 320, 640)]
    assert tiles(FRAME, [0.25, 0.4, 0.5, 0.5], HALF, 0.5) == [(320, 288, 960, 648)]
    assert tiles(FRAME, [0.4, 0.4, 0.2, 0.2], HALF, 0.5) == [(512, 288, 768, 432)]


def test_plate_in_several_areas_is_one_read(make):
    world, search = make({MINE: (580, 345, 700, 375)})
    reads = search.read(FRAME, True)
    assert [(r.text, r.box, r.cut) for r in reads] == [(MINE, (580, 345, 700, 375), False)]
    assert world.looks() == 9


def test_different_whole_readings_of_one_plate_are_all_reported(make):
    _, search = make()
    box = (580, 345, 700, 375)
    views = [
        (Read(MINE, 0.9, box), False),
        (Read("AB128CD", 0.95, box), False),
        (Read(MINE, 0.99, box), False),
    ]
    assert texts(search._merge(views, FRAME, (0, 0, 1280, 720))) == [MINE, "AB128CD"]


def test_plate_wider_than_an_area_is_read_whole(make):
    box = (200, 300, 1000, 470)
    _, search = make({MINE: box})
    assert [(r.text, r.box, r.cut) for r in search.read(FRAME, True)] == [(MINE, box, False)]


def test_nothing_outside_roi_is_searched(make):
    # One plate on the street, and one across the border.
    world, search = make({MINE: (600, 100, 720, 130), OTHER: (200, 200, 320, 230)}, roi=[0.0, 0.3, 1.0, 0.7])
    for active in (True, True, False, False):
        assert all(read.cut for read in search.read(FRAME, active))
    assert min(area[1] for area in world.areas) == 216


def test_follows_then_searches_again_when_the_plate_is_lost(make):
    world, search = make({MINE: LOWER_LEFT})
    search.read(FRAME, True)
    assert world.looks() == 9
    search.read(FRAME, True)
    assert world.areas == [around(LOWER_LEFT, 1.5, (0, 0, 1280, 720))] == [(20, 380, 500, 720)]
    world.looks()
    world.plates = {MINE: UPPER_RIGHT}
    for _ in range(3):
        assert search.read(FRAME, True) == []
        assert world.looks() == 1
    assert texts(search.read(FRAME, True)) == [MINE]
    assert world.looks() == 9


def test_one_missed_read_is_not_lost(make):
    world, search = make({MINE: LOWER_LEFT})
    search.read(FRAME, True)
    for _ in range(4):
        world.looks()
        world.plates = {}
        search.read(FRAME, True)
        search.read(FRAME, True)
        world.plates = {MINE: LOWER_LEFT}
        assert texts(search.read(FRAME, True)) == [MINE]
        assert world.looks() == 3


def test_second_car_is_found_while_following(make):
    world, search = make({STRANGER: LOWER_LEFT})
    search.read(FRAME, True)
    world.plates[MINE] = UPPER_RIGHT
    assert texts(search.read(FRAME, True)) == [STRANGER]
    world.now += 5
    world.looks()
    assert texts(search.read(FRAME, True)) == [MINE, STRANGER]
    assert world.looks() == 9
    assert texts(search.read(FRAME, True)) == [MINE, STRANGER]
    assert world.looks() == 2


def test_first_round_starts_at_the_last_place_and_stops_at_a_wanted_plate(make):
    world, search = make({MINE: LOWER_LEFT}, wanted=lambda read: read.text == MINE)
    search.read(FRAME, True)
    assert world.looks() == 7  # row by row, the lower left area is the 7th
    world.now += 5
    search.read(FRAME, True)
    assert world.looks() == 9  # while following, a round is always full
    world.plates = {}
    for _ in range(3):
        search.read(FRAME, True)
    world.looks()
    world.plates = {MINE: LOWER_LEFT}
    assert texts(search.read(FRAME, True)) == [MINE]
    assert world.looks() == 1


def test_idle_keeps_the_parked_car_known_with_few_looks(make):
    world, search = make({MINE: LOWER_LEFT})
    search.read(FRAME, True)
    world.looks()
    for _ in range(5):
        assert texts(search.read(FRAME, False)) == [MINE]
        assert world.looks() <= 2
    world.plates = {}  # light on the plate: longer than lost_after
    for _ in range(5):
        assert search.read(FRAME, False) == []
    world.plates = {MINE: LOWER_LEFT}
    assert texts(search.read(FRAME, False)) == [MINE]
    world.looks()
    search.read(FRAME, True)
    assert world.looks() == 9  # movement starts a round


def test_idle_looks_at_every_area_in_turn(make):
    world, search = make()
    for _ in range(9):
        search.read(FRAME, False)
    assert sorted(world.areas) == sorted(search.tiles(FRAME))


def test_a_car_is_movement_in_a_large_search_area_too():
    # 60 x 40 px is 1.04 percent of one area, but 0.26 percent of the full picture.
    changed = FRAME.copy()
    changed[100:140, 100:160] = 200
    for parts, expected in ((None, False), (tiles(FRAME, FULL, HALF, 0.5), True)):
        detector = MotionDetector(0.01)
        assert detector.moved(FRAME, parts)  # first picture
        assert not detector.moved(FRAME, parts)
        assert detector.moved(changed, parts) is expected


class Film:
    """A camera that gives a picture every 0.1 seconds. A car is grey, its plate comes with it."""

    def __init__(self, world, cars, end):
        self.world, self.cars, self.start, self.end = world, cars, world.now, end

    def next(self, number):
        self.world.now += 0.1
        now = self.world.now - self.start
        if now > self.end:
            raise CameraError("end")
        frame = FRAME.copy()
        self.world.plates = {}
        for text, box, arrives, leaves in self.cars:
            if arrives <= now < leaves:
                self.world.plates[text] = box
                frame[max(box[1] - 80, 0) : box[3] + 20, max(box[0] - 80, 0) : box[2] + 80] = 200
        return number + 1, frame

    def close(self):
        pass


@pytest.fixture
def film(monkeypatch):
    """Runs the main loop and returns the seconds at which the gate opened."""

    def run(cars, look_s, end=115.0, mode="scan"):
        world = World(look_s=look_s)
        world._roi = FULL
        clock = SimpleNamespace(
            monotonic=lambda: world.now,
            time=lambda: world.now,
            sleep=lambda s: setattr(world, "now", world.now + s),
        )
        monkeypatch.setattr("gate_opener.main.time", clock)
        monkeypatch.setattr("gate_opener.search.time", clock)
        monkeypatch.setattr("gate_opener.main.Recognizer", lambda *args: world)
        monkeypatch.setattr("gate_opener.main.Camera", lambda *args: Film(world, cars, end))
        app = App(config(camera=CameraConfig(roi=FULL), search=SearchConfig(mode=mode)))
        opened: list[float] = []

        def open_gate():
            opened.append(world.now - 1000)
            return "sent"

        monkeypatch.setattr(app, "ha", SimpleNamespace(open_gate=open_gate))
        with pytest.raises(CameraError):
            app.run()
        return opened

    return run


@pytest.mark.parametrize("look_s", [0.03, 0.3, 1.0])
@pytest.mark.parametrize("arrives", [3.0, 23.7, 41.2])
def test_a_car_that_stays_opens_the_gate_once(film, look_s, arrives):
    opened = film([(MINE, LOWER_LEFT, arrives, 999)], look_s)
    assert len(opened) == 1
    # At worst the car arrives just after a round began: two rounds, then two more looks.
    assert opened[0] - arrives < 2 * 9 * look_s + 3 * look_s + 6


@pytest.mark.parametrize("look_s", [0.03, 0.3, 1.0])
def test_a_parked_car_does_not_hide_mine(film, look_s):
    opened = film([(STRANGER, LOWER_LEFT, 0, 999), (MINE, UPPER_RIGHT, 40, 999)], look_s)
    assert len(opened) == 1
    assert opened[0] < 40 + 5 + 2 * 9 * look_s + 6 * look_s + 1


def test_a_car_that_comes_back_opens_again(film):
    assert len(film([(MINE, LOWER_LEFT, 5, 60), (MINE, LOWER_LEFT, 100, 999)], 0.3)) == 2


def test_fixed_mode_does_not_use_the_scan(film, monkeypatch):
    monkeypatch.setattr("gate_opener.main.Search", None)
    assert len(film([(MINE, LOWER_LEFT, 5, 999)], 0.3, mode="fixed")) == 1


def test_a_slow_round_is_reported_once(make, caplog):
    _, search = make(look_s=1.0)
    search.read(FRAME, True)
    search.read(FRAME, True)
    assert caplog.text.count("9 areas took 9.0 s") == 1
