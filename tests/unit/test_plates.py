import re

import pytest

from gate_opener.plates import differences, mask, normalize

from .conftest import ITALY, MINE


@pytest.mark.parametrize("text", ["AB123CD", "ab 123 cd", "AB-123-CD", " AB·123CD\n"])
def test_clean_up(text):
    assert normalize(text) == MINE


@pytest.mark.parametrize("text", ["AB123CD", "ZZ999ZZ", "GA000AA"])
def test_italian_format_is_accepted(text):
    assert re.fullmatch(ITALY, text)


@pytest.mark.parametrize(
    "text",
    [
        "ABO23CD",  # letter O where a digit belongs
        "AB1Z3CD",
        "0B123CD",  # digit 0 where a letter belongs
        "AO123CD",  # Italian plates have no letter O
        "AI123CD",
        "AB12CD",
        "AB1234CD",
    ],
)
def test_other_formats_and_o_for_zero_are_refused(text):
    assert not re.fullmatch(ITALY, text)


def test_clean_up_never_swaps_characters():
    assert normalize("ABO23CD") == "ABO23CD"


def test_differences():
    assert differences(MINE, MINE) == 0
    assert differences("AB128CD", MINE) == 1
    assert differences("B123CD", MINE) == 1


def test_mask():
    assert mask("ZZ999ZZ") == "ZZ*****"
