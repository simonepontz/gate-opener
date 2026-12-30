"""The second look at plates near the edge of the search area. The models are replaced."""

from types import SimpleNamespace

import numpy as np
import pytest

from gate_opener.recognizer import Recognizer, wider_area

FRAME = np.zeros((720, 1280, 3), np.uint8)
MIDDLE = [0.25, 0.25, 0.5, 0.5]  # x 320 to 960, y 180 to 540


class FakeModel:
    """Knows where the plates are. Sees only the part inside the picture it gets."""

    def __init__(self, plates, areas):
        self.plates = plates
        self.areas = areas

    def predict(self, view):
        height, width = view.shape[:2]
        left, top = self.areas[-1][:2]
        found = []
        for text, (x1, y1, x2, y2) in self.plates.items():
            box = max(x1 - left, 0), max(y1 - top, 0), min(x2 - left, width), min(y2 - top, height)
            if box[0] >= box[2] or box[1] >= box[3]:
                continue
            whole = box == (x1 - left, y1 - top, x2 - left, y2 - top)
            ocr = SimpleNamespace(text=text if whole else text[1:-1], confidence=[0.99])
            bounds = SimpleNamespace(x1=box[0], y1=box[1], x2=box[2], y2=box[3])
            found.append(SimpleNamespace(ocr=ocr, detection=SimpleNamespace(bounding_box=bounds)))
        return found


@pytest.fixture
def look(monkeypatch):
    def run(plates):
        areas = []

        def crop(frame, area):
            areas.append(area)
            return frame[area[1] : area[3], area[0] : area[2]]

        monkeypatch.setattr("gate_opener.recognizer.crop", crop)
        recognizer = Recognizer.__new__(Recognizer)
        recognizer._alpr, recognizer._roi = FakeModel(plates, areas), MIDDLE
        return recognizer.read(FRAME), len(areas)

    return run


def test_plate_inside_needs_one_look(look):
    reads, looks = look({"AB123CD": (500, 300, 650, 340)})
    assert [(r.text, r.cut) for r in reads] == [("AB123CD", False)]
    assert looks == 1


@pytest.mark.parametrize("box", [(140, 260, 1140, 480), (900, 300, 1020, 330), (600, 170, 720, 200)])
def test_plate_cut_by_the_search_area_is_read_whole(look, box):
    reads, looks = look({"AB123CD": box})
    assert [(r.text, r.cut, r.box) for r in reads] == [("AB123CD", False, box)]
    assert looks == 2


def test_plate_cut_by_the_picture_stays_cut(look):
    reads, _ = look({"AB123CD": (200, 300, 1400, 560)})
    assert [r.cut for r in reads] == [True]


def test_second_look_ignores_plates_outside_the_search_area(look):
    reads, _ = look({"AB123CD": (900, 300, 1020, 330), "XY987ZW": (1060, 300, 1180, 330)})
    assert [r.text for r in reads] == ["AB123CD"]


def test_second_look_keeps_the_other_plates(look):
    reads, _ = look({"AB123CD": (900, 300, 1020, 330), "XY987ZW": (340, 300, 460, 330)})
    assert sorted(r.text for r in reads) == ["AB123CD", "XY987ZW"]


def test_wider_area_stays_inside_the_picture():
    area = 320, 180, 960, 540
    picture = 0, 0, 1280, 720
    small = wider_area(picture, area, [(900, 300, 960, 330)])
    assert small[2] - small[0] == 640  # not larger, or small plates are missed
    assert wider_area(picture, area, [(320, 200, 960, 440)])[::2] == (0, 1280)
    x1, y1, x2, y2 = wider_area(picture, area, [(1200, 600, 1280, 700)])
    assert 0 <= x1 < x2 <= 1280 and 0 <= y1 < y2 <= 720
