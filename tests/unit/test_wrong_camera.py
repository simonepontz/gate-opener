"""The settings say Raspberry Pi camera, but another camera or none is connected."""

import sys
from types import ModuleType

import pytest

from gate_opener import cli, doctor, setup
from gate_opener.camera import CameraError, check_ribbon_camera
from gate_opener.doctor import ASSETS

from .conftest import config

USB = {"Id": "/base/soc/usb@7e980000/hub@1-1.2:1.0-1bcf:2b8a", "Model": "GENERAL WEBCAM"}
RIBBON = {"Id": "/base/soc/i2c0mux/i2c@1/imx708@1a", "Model": "imx708"}


@pytest.fixture
def connect(monkeypatch):
    """Pretend that these cameras are connected."""

    def cameras(*found):
        class Picamera2:
            @staticmethod
            def global_camera_info():
                return list(found)

            def __init__(self):
                raise RuntimeError("Control FrameDurationLimits is not advertised by libcamera")

        module = ModuleType("picamera2")
        monkeypatch.setattr(module, "Picamera2", Picamera2, raising=False)
        monkeypatch.setitem(sys.modules, "picamera2", module)

    return cameras


def test_only_a_usb_camera(connect):
    connect(USB)
    with pytest.raises(CameraError, match=r"only a USB camera is connected\. Run: sudo gate-opener setup"):
        check_ribbon_camera()


def test_no_camera(connect):
    connect()
    with pytest.raises(CameraError, match="no Raspberry Pi camera detected"):
        check_ribbon_camera()


@pytest.mark.parametrize("found", [(RIBBON,), (RIBBON, USB)])
def test_a_ribbon_camera_is_accepted(connect, found):
    connect(*found)
    check_ribbon_camera()
    assert setup.find_camera() == ("picamera", 0)


def test_the_service_stops_with_one_short_line(connect, monkeypatch, capsys):
    connect(USB)
    monkeypatch.setattr("gate_opener.main.Recognizer", lambda *args: None)
    assert cli.main(["-c", str(ASSETS / "config.example.yaml"), "run"]) == 1
    lines = [line for line in capsys.readouterr().err.splitlines() if line.startswith("error:")]
    assert len(lines) == 1
    assert lines[0].endswith("only a USB camera is connected. Run: sudo gate-opener setup")


def test_doctor_names_the_problem_while_the_service_restarts(connect, monkeypatch, tmp_path, capsys):
    settings = config()
    settings.camera.type = "picamera"
    monkeypatch.setattr(doctor, "STATUS", tmp_path / "status.json")
    monkeypatch.setattr(doctor, "CHECKS", [("Camera", doctor.check_camera)])
    for state in ("active", "activating"):  # it is "activating" in the pause before a restart
        monkeypatch.setattr(doctor, "systemd", lambda *args, state=state: state)
        connect(USB)
        assert doctor.run(settings) == 1
        assert "FAIL  Camera:         the settings say Raspberry Pi camera" in capsys.readouterr().out
    monkeypatch.setattr(doctor, "systemd", lambda *args: "active")
    connect(RIBBON)
    assert doctor.run(settings) == 0
    assert "has not reported a picture yet" in capsys.readouterr().out
