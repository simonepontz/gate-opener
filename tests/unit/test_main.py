import time

import pytest

from gate_opener.config import HomeAssistantConfig
from gate_opener.main import App

from .conftest import config, read


@pytest.fixture
def app(fake_ha, monkeypatch):
    monkeypatch.setattr("gate_opener.main.Recognizer", lambda *args: None)

    def make(**kwargs):
        ha = HomeAssistantConfig(url=fake_ha.url, entity_id="cover.gate")
        return App(config(home_assistant=ha, ha_token="good", **kwargs))

    return make


def test_dry_run_sends_nothing(app, fake_ha):
    dry = app(dry_run=True)
    for i in range(20):
        dry.handle([read()], time.monotonic() + i)
    assert fake_ha.calls == []


def test_real_run_sends_one_command(app, fake_ha):
    real = app(dry_run=False)
    for i in range(20):
        real.handle([read()], time.monotonic() + i)
    assert len(fake_ha.calls) == 1


def test_refused_command_is_retried_uncertain_one_is_not(app, fake_ha, monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr("gate_opener.main.time.monotonic", lambda: clock["now"])

    def watch(target, frames):
        for _ in range(frames):
            clock["now"] += 1
            target.handle([read()], clock["now"])

    refused = app(dry_run=False)
    fake_ha.fail = 400
    watch(refused, 9)  # tries at the 3rd and 8th second
    assert len(fake_ha.calls) == 2
    fake_ha.calls.clear()
    uncertain = app(dry_run=False)
    fake_ha.fail = 500
    watch(uncertain, 20)
    assert len(fake_ha.calls) == 1


def test_unknown_plates_are_hidden_in_the_log(app, caplog):
    caplog.set_level("INFO")
    app().handle([read("ZZ999ZZ")], 1.0)
    assert "ZZ*****" in caplog.text and "ZZ999ZZ" not in caplog.text
