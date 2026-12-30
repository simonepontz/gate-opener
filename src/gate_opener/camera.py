"""Camera sources. A thread keeps only the newest frame, so slow recognition never
works on old pictures."""

import logging
import threading
import time
from collections.abc import Mapping
from typing import Any, Protocol

import cv2
import numpy as np

from .config import CameraConfig

log = logging.getLogger(__name__)


Frame = np.ndarray[Any, Any]
Box = tuple[int, int, int, int]  # left, top, right, bottom


class CameraError(Exception):
    pass


def search_area(frame: Frame, roi: list[float]) -> Box:
    """camera.roi in pixels of this frame."""
    height, width = frame.shape[:2]
    left, top = int(roi[0] * width), int(roi[1] * height)
    right = min(width, left + round(roi[2] * width))
    bottom = min(height, top + round(roi[3] * height))
    return left, top, right, bottom


def crop(frame: Frame, area: Box) -> Frame:
    left, top, right, bottom = area
    return np.ascontiguousarray(frame[top:bottom, left:right])


class _Source(Protocol):
    def read(self) -> Frame | None: ...

    def close(self) -> None: ...


def is_usb(info: Mapping[str, Any]) -> bool:
    """libcamera lists USB cameras too. Only their Id tells them apart."""
    return "usb" in str(info.get("Id", "")).lower()


def check_ribbon_camera() -> None:
    """Raise CameraError if there is no ribbon camera. Does not open it, so the service can use it."""
    try:
        from picamera2 import Picamera2
    except ImportError as err:
        raise CameraError(
            "picamera2 not found. Install python3-picamera2 with apt and create the "
            "virtual environment with --system-site-packages"
        ) from err
    cameras = Picamera2.global_camera_info()
    if not cameras:
        raise CameraError("no Raspberry Pi camera detected. Test with: rpicam-hello --list-cameras")
    if all(is_usb(info) for info in cameras):
        raise CameraError(
            "the settings say Raspberry Pi camera, but only a USB camera is connected. "
            "Run: sudo gate-opener setup"
        )


class _PiCamera:
    """Raspberry Pi camera on the ribbon cable. Needs Raspberry Pi OS and picamera2."""

    def __init__(self, config: CameraConfig):
        check_ribbon_camera()
        from libcamera import controls
        from picamera2 import Picamera2

        # Picamera2 puts USB cameras last, so camera 0 is the ribbon camera.
        self._camera = Picamera2()
        # In picamera2 "RGB888" means B, G, R byte order, which is what OpenCV uses.
        self._camera.configure(
            self._camera.create_video_configuration(
                main={"size": (config.width, config.height), "format": "RGB888"},
                controls={"FrameRate": config.fps},
            )
        )
        settings: dict[str, Any] = {}
        if config.shutter_us:
            settings["ExposureTime"] = int(config.shutter_us)
        if config.gain:
            settings["AnalogueGain"] = float(config.gain)
        if not config.shutter_us:
            modes = {
                "short": controls.AeExposureModeEnum.Short,
                "normal": controls.AeExposureModeEnum.Normal,
                "long": controls.AeExposureModeEnum.Long,
            }
            if config.exposure_mode not in modes:
                raise CameraError("camera.exposure_mode must be short, normal or long")
            settings["AeExposureMode"] = modes[config.exposure_mode]
        if "AfMode" in self._camera.camera_controls:  # Camera Module 3 only
            if config.lens_position is None:
                settings["AfMode"] = controls.AfModeEnum.Continuous
            else:
                settings["AfMode"] = controls.AfModeEnum.Manual
                settings["LensPosition"] = float(config.lens_position)
        self._camera.set_controls(settings)
        self._camera.start()

    def read(self) -> Frame | None:
        frame: Frame = self._camera.capture_array("main")
        return frame

    def close(self) -> None:
        self._camera.stop()
        self._camera.close()


class _UsbCamera:
    def __init__(self, config: CameraConfig):
        self._capture = cv2.VideoCapture(config.device, cv2.CAP_V4L2)
        if not self._capture.isOpened():
            raise CameraError(
                f"cannot open USB camera {config.device}. List them with: v4l2-ctl --list-devices"
            )
        # MJPG: raw 720p does not fit through the USB 2.0 port at a useful rate.
        self._capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*"MJPG"))
        self._capture.set(cv2.CAP_PROP_FRAME_WIDTH, config.width)
        self._capture.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height)
        self._capture.set(cv2.CAP_PROP_FPS, config.fps)
        self._capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def read(self) -> Frame | None:
        ok, frame = self._capture.read()
        return frame if ok else None

    def close(self) -> None:
        self._capture.release()


class _FileCamera:
    """Plays a video at its own speed, or repeats one image. For tests."""

    def __init__(self, config: CameraConfig):
        self._image = cv2.imread(str(config.device))
        self._pause = 1 / config.fps
        if self._image is None:
            self._capture = cv2.VideoCapture(str(config.device))
            if not self._capture.isOpened():
                raise CameraError(f"cannot open {config.device}")
            self._pause = 1 / (self._capture.get(cv2.CAP_PROP_FPS) or config.fps)

    def read(self) -> Frame | None:
        time.sleep(self._pause)
        if self._image is not None:
            still: Frame = self._image.copy()
            return still
        ok, frame = self._capture.read()
        return frame if ok else None

    def close(self) -> None:
        pass


class Camera:
    def __init__(self, config: CameraConfig):
        sources: dict[str, Any] = {"picamera": _PiCamera, "usb": _UsbCamera, "file": _FileCamera}
        self._source: _Source = sources[config.type](config)
        self._condition = threading.Condition()
        self._frame: Frame | None = None
        self._number = 0
        self._ended = False
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            while not self._stop:
                frame = self._source.read()
                if frame is None:
                    break
                with self._condition:
                    self._frame = frame
                    self._number += 1
                    self._condition.notify_all()
        except Exception:
            log.exception("camera failed")
        with self._condition:
            self._ended = True
            self._condition.notify_all()

    def next(self, after: int, timeout: float = 15.0) -> tuple[int, Frame]:
        """Wait for a frame newer than number `after`."""
        with self._condition:
            arrived = self._condition.wait_for(lambda: self._number > after or self._ended, timeout)
            if self._number > after and self._frame is not None:
                return self._number, self._frame
            raise CameraError("the camera stopped" if arrived else f"no picture for {timeout:.0f} seconds")

    def close(self) -> None:
        self._stop = True
        self._thread.join(timeout=3)
        self._source.close()


class MotionDetector:
    """Cheap check on a small grey picture: did enough pixels change?"""

    def __init__(self, threshold: float):
        self._threshold = threshold
        self._previous: Frame | None = None

    def moved(self, frame: Frame, parts: list[Box] | None = None) -> bool:
        """With parts (equal in size), it is enough that one part changed. So a car counts
        the same in a large search area as in a small one."""
        height, width = frame.shape[:2]
        parts = parts or [(0, 0, width, height)]
        x, y = 160 / (parts[0][2] - parts[0][0]), 90 / (parts[0][3] - parts[0][1])
        small = cv2.resize(frame, (round(width * x), round(height * y)), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        previous, self._previous = self._previous, small
        if previous is None:
            return True
        changed = cv2.absdiff(small, previous) > 20
        return any(
            float(np.mean(changed[round(y1 * y) : round(y2 * y), round(x1 * x) : round(x2 * x)]))
            >= self._threshold
            for x1, y1, x2, y2 in parts
        )
