import json
import shutil
import time

import pytest

from gate_opener import cli, doctor, setup
from gate_opener.config import ConfigError, HomeAssistantConfig, load
from gate_opener.doctor import ASSETS

from .conftest import config


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for name in ("config", "secrets"):
        shutil.copy(ASSETS / f"{name}.example.yaml", tmp_path / f"{name}.yaml")
    (tmp_path / "secrets.yaml").chmod(0o600)
    monkeypatch.setattr(setup, "find_camera", lambda: ("usb", "/dev/v4l/by-id/cam-video-index0"))
    return tmp_path


def answers(*texts):
    left = list(texts)
    return lambda prompt: left.pop(0)


def test_setup_writes_the_answers(folder, fake_ha):
    done = setup.run(
        folder / "config.yaml", answers(fake_ha.url, "cover.gate", "ab 123 cd, XY987ZW"), answers("good")
    )
    loaded = load(folder / "config.yaml")
    assert loaded == done
    assert loaded.dry_run is True
    assert loaded.ha_token == "good"
    assert loaded.camera.device == "/dev/v4l/by-id/cam-video-index0"
    assert list(loaded.allowed_plates) == ["AB123CD", "XY987ZW"]
    assert "good" not in (folder / "config.yaml").read_text()
    assert (folder / "secrets.yaml").stat().st_mode & 0o777 == 0o600
    assert fake_ha.calls == []


def test_setup_again_keeps_answers_when_empty(folder, fake_ha):
    path = folder / "config.yaml"
    first = setup.run(path, answers(fake_ha.url, "cover.gate", "AB123CD"), answers("good"))
    before = path.read_text()
    assert setup.run(path, answers("", "", ""), answers("")) == first
    assert path.read_text() == before


def test_setup_asks_again_after_wrong_answers(folder, fake_ha, capsys):
    ask = answers(fake_ha.url, "gate", "light.gate", "button.gate", "cover.gate", "ABO23CD", "AB023CD")
    done = setup.run(folder / "config.yaml", ask, answers("", "good"))
    assert done.home_assistant.entity_id == "button.gate"
    assert done.home_assistant.state_entity == "cover.gate"
    assert list(done.allowed_plates) == ["AB023CD"]
    assert "already open" in capsys.readouterr().out


def test_setup_saves_the_answers_when_home_assistant_is_away(folder, capsys):
    done = setup.run(folder / "config.yaml", answers("127.0.0.1:1", "cover.gate", "AB123CD"), answers("good"))
    assert done.home_assistant.url == "http://127.0.0.1:1"
    assert "PROBLEM" in capsys.readouterr().out


def test_live_mode_needs_plates_and_a_working_home_assistant(folder, fake_ha):
    path = folder / "config.yaml"
    with pytest.raises(ConfigError):
        setup.set_test_mode(path, on=False)
    setup.run(path, answers(fake_ha.url, "cover.gate", "AB123CD"), answers("bad"))
    assert cli.main(["-c", str(path), "enable"]) == 1
    assert load(path).dry_run is True
    setup.run(path, answers("", "", ""), answers("good"))
    assert cli.main(["-c", str(path), "enable"]) == 0
    assert load(path).dry_run is False
    assert cli.main(["-c", str(path), "disable"]) == 0
    assert load(path).dry_run is True
    assert fake_ha.calls == []


def test_doctor_reports_every_part(monkeypatch, fake_ha, capsys):
    monkeypatch.setattr(doctor, "systemd", lambda *args: "")
    monkeypatch.setattr(doctor, "check_recognition", lambda config: 1 / 0)
    monkeypatch.setattr(doctor, "CHECKS", [(n, getattr(doctor, c.__name__, c)) for n, c in doctor.CHECKS])
    ha = HomeAssistantConfig(url=fake_ha.url, entity_id="cover.gate")
    sick = config(home_assistant=ha, ha_token="good")
    sick.camera.type, sick.camera.device = "file", "/nothing"
    assert doctor.run(sick) == 1
    out = capsys.readouterr().out
    assert "FAIL  Recognition:" in out
    assert "FAIL  Camera:" in out
    assert "OK    Home Assistant: cover.gate is 'closed'" in out
    assert fake_ha.calls == []


def test_doctor_asks_the_running_service_for_the_camera(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "systemd", lambda *args: "active")
    monkeypatch.setattr(doctor, "STATUS", tmp_path / "status.json")
    assert doctor.check_camera(config())[0] == "warn"
    status = {"time": time.time(), "width": 1280, "height": 720, "scan_ms": 900}
    doctor.STATUS.write_text(json.dumps(status))
    assert doctor.check_camera(config())[0] == "ok"
    doctor.STATUS.write_text(json.dumps(status | {"time": time.time() - 100}))
    assert doctor.check_camera(config())[0] == "fail"


def test_rollback_picks_the_version_before(tmp_path, monkeypatch):
    order = ["0.1.0", "0.9.0", "0.10.0"]
    monkeypatch.setattr(
        cli,
        "_compare",
        lambda a, op, b: order.index(a) < order.index(b) if op == "lt" else order.index(a) > order.index(b),
    )
    for version in order:
        (tmp_path / f"gate-opener_{version}_arm64.deb").touch()
    chosen = cli.previous_package(tmp_path, "0.10.0")
    assert chosen is not None and "0.9.0" in chosen.name
    assert cli.previous_package(tmp_path, "0.1.0") is None
