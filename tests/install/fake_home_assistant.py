"""Answers like Home Assistant on port 8123 and writes the commands to a file."""

import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def answer(self, body: bytes) -> None:
        allowed = self.headers["Authorization"] == "Bearer test-token"
        self.send_response(200 if allowed else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.answer(b'{"state": "closed"}')

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        with Path(sys.argv[1]).open("a") as file:
            file.write(self.path + "\n")
        self.answer(b"[]")


HTTPServer(("127.0.0.1", 8123), Handler).serve_forever()
