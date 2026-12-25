import json

import pytest

from . import quality


@pytest.mark.data
def test_reading_quality_does_not_fall():
    if not quality.PUBLIC_PHOTOS.is_dir():
        pytest.fail("test photos missing. Run: just data-test")
    results = quality.measure()
    print("\n" + quality.table(results))
    assert quality.problems(results, json.loads(quality.BASELINE.read_text())) == []
