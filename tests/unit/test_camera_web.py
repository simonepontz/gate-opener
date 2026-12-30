import base64
import urllib.error
import urllib.request

import cv2
import numpy as np
import pytest

from gate_opener.camera import Camera, CameraError, MotionDetector, crop, search_area
from gate_opener.config import CameraConfig, WebConfig
from gate_opener.decision import Read
from gate_opener.web import LiveView


@pytest.fixture
def picture(tmp_path):
    path = tmp_path / "picture.png"
    cv2.imwrite(str(path), np.full((90, 160, 3), 128, np.uint8))
    return str(path)


def test_crop_position():
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[360, 640] = 255
    area = search_area(frame, [0.25, 0.4, 0.5, 0.5])
    left, top = area[:2]
    view = crop(frame, area)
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
    view = LiveView(WebConfig(host="127.0.0.1", port=0), "long-password", camera, [0.0, 0.0, 1.0, 1.0])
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


def test_live_view_shows_the_search_area_and_cut_plates(picture):
    camera = Camera(CameraConfig(type="file", device=picture))
    view = LiveView(WebConfig(host="127.0.0.1", port=0), "long-password", camera, [0.25, 0.25, 0.5, 0.5])

    def pixel(x, y):
        frame = cv2.imdecode(np.frombuffer(view.jpeg(0)[1], np.uint8), cv2.IMREAD_COLOR)
        assert frame is not None
        return frame[y, x].astype(int)

    try:
        assert pixel(80, 22).min() > 170  # white line at the top of the area, on a grey picture
        view.show([Read("AB123CD", 0.99, (50, 30, 110, 50))])
        _, green, red = pixel(80, 50)
        assert green > red + 50
        view.show([Read("B123C", 0.99, (50, 30, 110, 50), cut=True)])
        _, green, red = pixel(80, 50)
        assert red > green + 50
    finally:
        view.close()
        camera.close()
