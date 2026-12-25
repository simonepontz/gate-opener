"""The data test must notice a worse result."""

from dataclasses import asdict

import pytest

from tests.data.quality import Score, problems

GOOD = Score(photos=61, read=55, opens=54, wrong=2, wrong_opens=0)


def compare(**changes):
    return problems({"day": Score(**(asdict(GOOD) | changes))}, {"day": asdict(GOOD)})


def test_same_or_slightly_different_is_fine():
    assert compare() == []
    assert compare(read=54, opens=53, wrong=3) == []
    assert compare(read=61, opens=61, wrong=0) == []


@pytest.mark.parametrize(
    "change",
    [{"read": 53}, {"opens": 52}, {"wrong": 4}, {"wrong_opens": 2}, {"stranger_opens": 1}, {"photos": 60}],
)
def test_worse_is_a_problem(change):
    assert len(compare(**change)) == 1


def test_missing_group_is_a_problem():
    assert problems({}, {"day": asdict(GOOD)})
