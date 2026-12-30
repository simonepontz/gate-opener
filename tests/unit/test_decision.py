import pytest

from gate_opener.decision import Decider, Read

from .conftest import MINE, config, read


def feed(decider, frames, start=100.0, step=1.0):
    """Returns the times at which the gate would open."""
    opened = []
    for i, reads in enumerate(frames):
        now = start + i * step
        plate = decider.update(reads, now)
        if plate:
            decider.opened(plate, now)
            opened.append(now)
    return opened


def test_opens_on_third_read():
    assert feed(Decider(config()), [[read()]] * 3) == [102.0]


@pytest.mark.parametrize(
    "bad",
    [
        read("AB128CD"),  # one character different
        read("ZZ999ZZ"),
        read(confidence=0.5),
        read(width=20),
        read("AB123C"),
        read("AB123CDE"),
    ],
)
def test_never_opens_on_bad_reads(bad):
    assert feed(Decider(config()), [[bad]] * 50) == []


def test_same_plate_twice_in_one_frame_is_one_read():
    assert feed(Decider(config()), [[read(), read()]] * 2) == []


def test_near_miss_cancels_reads():
    neighbour = [read("AB128CD")]
    assert feed(Decider(config()), [[read()], [read()], neighbour, [read()], [read()]]) == []
    assert feed(Decider(config()), [[read()], neighbour] * 20) == []


def test_unrelated_plate_does_not_cancel():
    assert feed(Decider(config()), [[read(), read("ZZ999ZZ")]] * 3) == [102.0]


def test_old_reads_expire():
    assert feed(Decider(config()), [[read()]] * 10, step=6.0) == []


def test_parked_car_opens_once():
    assert feed(Decider(config()), [[read()]] * 600) == [102.0]


def test_opens_again_after_leaving():
    assert feed(Decider(config()), [[read()]] * 5 + [[]] * 70 + [[read()]] * 5) == [102.0, 177.0]


def test_cooldown_applies_to_second_car():
    opened = feed(Decider(config()), [[read()]] * 3 + [[read("XY987ZW")]] * 100)
    assert opened == [102.0, 162.0]


def test_cut_plate_never_counts():
    decider = Decider(config())
    cut = Read(MINE, 0.99, (10, 10, 130, 40), cut=True)
    assert [decider.update([cut], float(second)) for second in range(5)] == [None] * 5
