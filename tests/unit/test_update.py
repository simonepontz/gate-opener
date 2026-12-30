"""An upgrade adds new settings to config.yaml, a rollback removes them. Values never change."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from gate_opener import cli, update
from gate_opener.config import ConfigError, load

RELEASES = sorted((Path(__file__).parent / "configs").glob("*.yaml"))
EXAMPLE = update.EXAMPLE.read_text()
OLDEST = (Path(__file__).parent / "configs/0.1.0.yaml").read_text()


def names(text):
    data = yaml.safe_load(text)
    return {(k, s) for k, v in data.items() for s in (v if isinstance(v, dict) else [None])}


def own_values(text):
    """The file of a user who changed some settings."""
    for old, new in (
        ("allowed_plates: {}", 'allowed_plates:\n  "AB123CD": "Maria"\n# AB124CD: "sold"'),
        ("type: picamera ", "type: usb "),
        ("roi: [0.25, 0.4, 0.5, 0.5]", "roi: [0.0, 0.3, 1.0, 0.7]  # my gate"),
        ("required_reads: 3", "required_reads: 4"),
    ):
        assert old in text
        text = text.replace(old, new)
    return text


@pytest.fixture
def path(tmp_path):
    return tmp_path / "config.yaml"


@pytest.mark.parametrize("release", RELEASES, ids=lambda p: p.stem)
def test_upgrade_from_each_release(release, path):
    path.write_text(own_values(release.read_text()))
    path.chmod(0o640)
    before, old = load(path), path.read_text()
    update.upgrade(path)
    text = path.read_text()
    assert load(path) == before
    assert names(text) - {("allowed_plates", "AB123CD")} >= names(EXAMPLE) - {("allowed_plates", None)}
    assert set(old.splitlines()) <= set(text.splitlines())  # each line and comment is still there
    assert path.stat().st_mode & 0o777 == 0o640
    assert update.upgrade(path) == []
    assert path.read_text() == text
    assert list(path.parent.iterdir()) == [path]


def test_upgrade_from_the_first_release_adds_the_search_section(path):
    path.write_text(OLDEST)
    assert update.upgrade(path) == ["search"]
    section = EXAMPLE[EXAMPLE.index("search:\n") : EXAMPLE.index("recognition:\n")].strip()
    assert path.read_text() == f"{OLDEST}\n{section}\n"


def test_a_section_written_by_hand_is_completed(path):
    path.write_text(f"{OLDEST}\nsearch:\n    mode: scan")  # other indent, no line end
    added = update.upgrade(path)
    assert added == [
        f"search.{key}" for key in ("tile", "overlap", "follow_margin", "lost_after", "rescan_s")
    ]
    assert load(path).search.mode == "scan"
    assert "\n    rescan_s: 5 " in path.read_text()


def test_a_missing_setting_gets_the_value_in_use_not_the_example(path):
    line = next(line for line in EXAMPLE.splitlines() if line.startswith("  roi:"))
    path.write_text(EXAMPLE.replace(f"{line}\n", ""))
    assert update.upgrade(path) == ["camera.roi"]
    assert load(path).camera.roi == [0.0, 0.0, 1.0, 1.0]


@pytest.mark.parametrize("extra", ["search: {mode: scan}\n", "serach:\n  mode: scan\n"])
def test_a_file_it_cannot_change_stays_as_it_is(extra, path):
    path.write_text(OLDEST + extra)
    with pytest.raises(ConfigError):
        update.upgrade(path)
    assert path.read_text() == OLDEST + extra
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("release", RELEASES, ids=lambda p: p.stem)
def test_rollback_removes_only_what_the_older_release_does_not_know(release, path):
    older = own_values(release.read_text())
    path.write_text(older)
    update.upgrade(path)
    text, _ = update.remove_unknown(path.read_text(), EXAMPLE, release.read_text())
    assert text == older


def test_rollback_removes_a_single_setting_with_its_comment():
    older = EXAMPLE.replace(
        "  # Entity that says whether the gate is open. For a cover, null uses the cover.\n", ""
    )
    start = older.index("  # Set this if entity_id is")
    end = older.index("  skip_when_state")
    older = older[:start] + older[end:]
    text, removed = update.remove_unknown(EXAMPLE, EXAMPLE, older)
    assert removed == ["home_assistant.state_entity"]
    assert text == older


@pytest.mark.parametrize("apt", [0, 100])
def test_rollback_command(apt, path, tmp_path, monkeypatch, capsys):
    path.write_text(own_values(EXAMPLE))
    before = path.read_text()
    real, seen = subprocess.run, []

    def run(command, **kwargs):
        if command[0] == "dpkg-query":
            return subprocess.CompletedProcess(command, 0, stdout="0.3.0")
        if command[0] == "apt-get":
            seen.append(path.read_text())
            return subprocess.CompletedProcess(command, apt)
        return real(command, **kwargs)

    monkeypatch.setattr(cli, "SYSTEM_CONFIG", path)
    monkeypatch.setattr(cli, "_need_root", lambda _: None)
    monkeypatch.setattr(cli, "previous_package", lambda *_: tmp_path / "gate-opener_0.1.0_arm64.deb")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(shutil, "chown", lambda *_: None)
    monkeypatch.setattr(update, "example_in", lambda _: OLDEST)
    assert cli.main(["rollback"]) == apt
    assert "\nsearch:" not in seen[0]
    assert path.read_text() == (before if apt else seen[0])
    assert (tmp_path / "config.yaml.0.3.0").read_text() == before


@pytest.mark.skipif(shutil.which("dpkg-deb") is None, reason="needs dpkg-deb")
def test_example_in_a_package(tmp_path):
    root = tmp_path / "root"
    (root / "DEBIAN").mkdir(parents=True)
    (root / "DEBIAN/control").write_text(
        "Package: x\nVersion: 1\nArchitecture: all\nMaintainer: x <x@localhost>\nDescription: x\n"
    )
    package = tmp_path / "x.deb"
    build = ["dpkg-deb", "--root-owner-group", "-b", str(root), str(package)]
    subprocess.run(build, check=True, capture_output=True)
    with pytest.raises(ConfigError):
        update.example_in(package)
    share = root / "usr/share/gate-opener"
    share.mkdir(parents=True)
    (share / "config.example.yaml").write_text(OLDEST)
    subprocess.run(build, check=True, capture_output=True)
    assert update.example_in(package) == OLDEST


def test_the_command_reports_what_it_added(path, capsys):
    path.write_text(OLDEST)
    assert cli.main(["-c", str(path), "update-config"]) == 0
    assert "added search" in capsys.readouterr().out
