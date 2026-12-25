"""Small live view (MJPEG) with a password. Not made for the public internet."""

import base64
import hmac
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import cv2

from .camera import Camera, CameraError, search_area
from .config import WebConfig
from .decision import Read

log = logging.getLogger(__name__)
GREEN, ORANGE, WHITE = (0, 255, 0), (0, 140, 255), (255, 255, 255)  # blue, green, red
PAGE = b"""<!doctype html><meta name=viewport content="width=device-width">
<title>Gate camera</title><body style="margin:0;background:#111">
<img src="/stream.mjpg" alt="Gate camera" style="width:100%"></body>"""


class LiveView:
    MAX_STREAMS = 2

    def __init__(self, config: WebConfig, password: str, camera: Camera, roi: list[float]):
        self._camera = camera
        self._roi = roi
        self._pause = 1 / config.fps
        self._reads: list[Read] = []
        self._slots = threading.Semaphore(self.MAX_STREAMS)
        credentials = base64.b64encode(f"{config.username}:{password}".encode()).decode()
        view, expected = self, f"Basic {credentials}".encode()

        class Handler(BaseHTTPRequestHandler):
            timeout = 20

            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                given = (self.headers.get("Authorization") or "").encode("utf-8", "replace")
                if not hmac.compare_digest(given, expected):
                    time.sleep(1)
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Basic realm="gate"')
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                try:
                    if self.path == "/":
                        self._send("text/html; charset=utf-8", PAGE)
                    elif self.path == "/snapshot.jpg":
                        self._send("image/jpeg", view.jpeg(0)[1])
                    elif self.path == "/stream.mjpg":
                        self._stream()
                    else:
                        self.send_error(404)
                except (OSError, CameraError):
                    self.close_connection = True

            def _send(self, content_type: str, body: bytes) -> None:
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _stream(self) -> None:
                if not view._slots.acquire(blocking=False):
                    self.send_error(503, "Too many viewers")
                    return
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    number = 0
                    while True:
                        number, body = view.jpeg(number)
                        self.wfile.write(
                            b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(body)
                        )
                        self.wfile.write(body + b"\r\n")
                        time.sleep(view._pause)
                finally:
                    view._slots.release()

        self._server = ThreadingHTTPServer((config.host, config.port), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, name="web", daemon=True).start()

    def show(self, reads: list[Read]) -> None:
        self._reads = reads

    def jpeg(self, after: int) -> tuple[int, bytes]:
        number, frame = self._camera.next(after)
        frame = frame.copy()
        left, top, right, bottom = search_area(frame, self._roi)
        cv2.rectangle(frame, (left, top), (right - 1, bottom - 1), WHITE, 1)
        cv2.putText(frame, "search area", (left + 6, bottom - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, WHITE, 1)
        for read in self._reads:
            x1, y1, x2, y2 = read.box
            colour = ORANGE if read.cut else GREEN
            cv2.rectangle(frame, (x1, y1), (x2, y2), colour, 2)
            label = f"{read.text} {read.confidence:.2f} {read.width}px"
            if read.cut:
                label = f"plate cut off {read.width}px"
            place = max(x1, 4), max(y1 - 8, 16)
            cv2.putText(frame, label, place, cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2)
        ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            raise CameraError("cannot encode the picture")
        return number, data.tobytes()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
