"""Shared by the unit tests."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from gate_opener.config import Config
from gate_opener.decision import Read

ITALY = "[A-HJ-NPR-TV-Z]{2}[0-9]{3}[A-HJ-NPR-TV-Z]{2}"
MINE = "AB123CD"


def config(**kwargs) -> Config:
    return Config(allowed_plates={MINE: "me", "XY987ZW": "other"}, plate_patterns=[ITALY], **kwargs)


def read(text=MINE, confidence=0.99, width=120) -> Read:
    return Read(text, confidence, (10, 10, 10 + width, 40))


class FakeHA:
    """Answers like the Home Assistant REST API and records the calls."""

    def __init__(self):
        self.state = "closed"
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.fail: int | None = None
        self.delay = 0.0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code)
                if code == 302:
                    self.send_header("Location", "http://127.0.0.1:1/")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.headers["Authorization"] != "Bearer good":
                    self.answer(401, {})
                elif self.path == "/api/states/cover.gate":
                    self.answer(200, {"entity_id": "cover.gate", "state": fake.state})
                else:
                    self.answer(404, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.headers["Authorization"] != "Bearer good":
                    return self.answer(401, {})
                fake.calls.append((self.path, body))
                time.sleep(fake.delay)
                self.answer(fake.fail or 200, [])

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def fake_ha():
    fake = FakeHA()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()
