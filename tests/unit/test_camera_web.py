import base64
import urllib.error
import urllib.request

import cv2
import numpy as np
import pytest

from gate_opener.camera import Camera, CameraError, MotionDetector, crop
from gate_opener.config import CameraConfig, WebConfig
from gate_opener.web import LiveView


@pytest.fixture
def picture(tmp_path):
    path = tmp_path / "picture.png"
    cv2.imwrite(str(path), np.full((90, 160, 3), 128, np.uint8))
    return str(path)


def test_crop_position():
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[360, 640] = 255
    view, left, top = crop(frame, [0.25, 0.4, 0.5, 0.5])
    assert view.shape == (360, 640, 3)
    assert view[360 - top, 640 - left].all()


def test_motion():
    detector = MotionDetector(0.01)
    frame = np.zeros((720, 1280, 3), np.uint8)
    assert detector.moved(frame)  # first picture
    assert not detector.moved(frame)
    changed = frame.copy()
    changed[200:500, 300:700] = 200
    assert detector.moved(changed)


def test_end_of_video_is_reported(tmp_path):
    path = str(tmp_path / "video.avi")
    writer = cv2.VideoWriter(path, cv2.VideoWriter.fourcc(*"MJPG"), 30, (160, 90))
    for _ in range(3):
        writer.write(np.zeros((90, 160, 3), np.uint8))
    writer.release()
    camera = Camera(CameraConfig(type="file", device=path))
    with pytest.raises(CameraError):
        number = 0
        while True:
            number, _ = camera.next(number, timeout=5)


def test_live_view_needs_the_password(picture):
    camera = Camera(CameraConfig(type="file", device=picture))
    view = LiveView(WebConfig(host="127.0.0.1", port=0), "long-password", camera)
    url = f"http://127.0.0.1:{view.port}"

    def get(path, password):
        auth = base64.b64encode(f"gate:{password}".encode()).decode()
        return urllib.request.urlopen(
            urllib.request.Request(url + path, headers={"Authorization": f"Basic {auth}"}), timeout=5
        )

    try:
        with pytest.raises(urllib.error.HTTPError) as err:
            get("/snapshot.jpg", "wrong")
        assert err.value.code == 401
        assert get("/snapshot.jpg", "long-password").read()[:2] == b"\xff\xd8"
        with get("/stream.mjpg", "long-password") as stream:
            assert stream.read(7) == b"--frame"
    finally:
        view.close()
        camera.close()
