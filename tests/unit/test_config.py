import os
import subprocess
import sys

import pytest
import yaml

from gate_opener.config import ConfigError, SearchConfig, load
from gate_opener.doctor import ASSETS
from gate_opener.settings import set_plates, set_value, write

EXAMPLE = (ASSETS / "config.example.yaml").read_text()


def save(tmp_path, text=EXAMPLE, secrets=None):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    if secrets:
        (tmp_path / "secrets.yaml").write_text(secrets)
    return path


def test_example_is_valid_and_safe(tmp_path):
    loaded = load(save(tmp_path))
    assert loaded.dry_run is True
    assert loaded.web.enabled is False
    assert loaded.allowed_plates == {}


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("dry_run: true", "dry_run: false", "ha_token"),
        ("dry_run: true", "dry_runn: true", "unknown setting"),
        ("allowed_plates: {}", "allowed_plates: {AB12: me}", "plate_patterns"),
        ("allowed_plates: {}", "allowed_plates: {ABO23CD: me}", "did you mean 1 or 0"),
        ("enabled: false ", "enabled: true ", "web_password"),
        ("[0.25, 0.4, 0.5, 0.5]", "[0.5, 0.0, 0.8, 1.0]", "roi"),
        ("detector_size: 384", "detector_size: 300", "256 or 384"),
        ("mode: fixed", "mode: scann", "fixed or scan"),
        ("tile: [0.5, 0.5]", "tile: [0.5, 0]", "tile"),
        ("tile: [0.5, 0.5]", "tile: 0.5", "tile"),
        ("overlap: 0.5", "overlap: 1", "overlap"),
        ("lost_after: 3", "lost_after: 0", "lost_after"),
    ],
)
def test_wrong_config_is_refused(tmp_path, old, new, message):
    assert old in EXAMPLE
    with pytest.raises(ConfigError, match=message):
        load(save(tmp_path, EXAMPLE.replace(old, new)))


def test_old_config_without_search_section_stays_fixed(tmp_path):
    start, end = EXAMPLE.index("search:\n"), EXAMPLE.index("recognition:\n")
    loaded = load(save(tmp_path, EXAMPLE[:start] + EXAMPLE[end:]))
    assert loaded.search == load(save(tmp_path)).search == SearchConfig(mode="fixed")


def test_too_many_areas_are_refused(tmp_path):
    scan = EXAMPLE.replace("mode: fixed", "mode: scan").replace("[0.25, 0.4, 0.5, 0.5]", "[0, 0, 1, 1]")
    assert load(save(tmp_path, scan)).search.mode == "scan"
    with pytest.raises(ConfigError, match=r"49 areas \(7 x 7\)"):
        load(save(tmp_path, scan.replace("tile: [0.5, 0.5]", "tile: [0.25, 0.25]")))


def test_secrets_are_not_printed(tmp_path):
    loaded = load(save(tmp_path, secrets="ha_token: very-secret\n"))
    assert loaded.ha_token == "very-secret"
    assert "very-secret" not in repr(loaded)


def test_token_from_systemd_comes_first(tmp_path, monkeypatch):
    folder = tmp_path / "credentials"
    folder.mkdir()
    (folder / "secrets.yaml").write_text("ha_token: from-systemd\n")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(folder))
    assert load(save(tmp_path, secrets="ha_token: from-file\n")).ha_token == "from-systemd"


def test_usage_data_is_switched_off_before_the_engine_loads():
    code = "import gate_opener.recognizer, os; print(os.environ['ORT_DISABLE_TELEMETRY'])"
    env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"}
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert result.stdout.strip() == "1"


def test_changing_a_value_keeps_the_rest(tmp_path):
    text = set_value(EXAMPLE, "home_assistant.url", "http://10.0.0.2:8123")
    text = set_value(text, "camera.type", "usb")
    text = set_value(text, "dry_run", True)
    loaded = load(save(tmp_path, text))
    assert loaded.home_assistant.url == "http://10.0.0.2:8123"
    assert loaded.camera.type == "usb"
    changed = [
        i for i, (a, b) in enumerate(zip(EXAMPLE.splitlines(), text.splitlines(), strict=True)) if a != b
    ]
    assert len(changed) == 2
    assert '# "picamera" (ribbon cable)' in text


def test_a_value_is_changed_only_in_its_section():
    text = set_value(EXAMPLE, "web.enabled", True)
    changed = yaml.safe_load(text)
    assert changed["web"].pop("enabled") is True
    before = yaml.safe_load(EXAMPLE)
    assert before["web"].pop("enabled") is False
    assert changed == before
    with pytest.raises(ConfigError):
        set_value(EXAMPLE, "web.type", "usb")
    with pytest.raises(ConfigError):
        set_value(EXAMPLE, "nothing.type", "usb")


def test_plates_are_replaced_as_a_block(tmp_path):
    text = set_plates(EXAMPLE, {"AB123CD": 'Maria "M"', "XY987ZW": "Luca"})
    text = set_plates(text, {"AB123CD": 'Maria "M"'})
    assert load(save(tmp_path, text)).allowed_plates == {"AB123CD": 'Maria "M"'}
    assert set_plates(text, {}) == EXAMPLE


def test_write_keeps_the_rights(tmp_path):
    path = save(tmp_path)
    path.chmod(0o600)
    write(path, "new")
    assert path.read_text() == "new"
    assert path.stat().st_mode & 0o777 == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["config.yaml"]
