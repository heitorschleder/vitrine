"""A minimal in-process stand-in for Vintém's webhook-endpoint API."""

from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "vk_test_SamplePadariaCentralSandbox00001"


class FakeVintem:
    def __init__(self):
        self.endpoints: list[dict] = []
        self.requests: list[tuple[str, str]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, status: int, body: object | None = None) -> None:
                data = b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _authorized(self) -> bool:
                if self.headers.get("Authorization") != f"Bearer {KEY}":
                    self._reply(401, {"type": "unauthenticated"})
                    return False
                return True

            def do_GET(self):
                fake.requests.append(("GET", self.path))
                if self.path == "/actuator/health":
                    self._reply(200, {"status": "UP"})
                elif self._authorized():
                    self._reply(200, {"data": [{"id": e["id"], "url": e["url"]} for e in fake.endpoints]})

            def do_POST(self):
                fake.requests.append(("POST", self.path))
                if not self._authorized():
                    return
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                endpoint = {
                    "id": str(uuid.uuid4()),
                    "url": body["url"],
                    "secret": "whsec_" + uuid.uuid4().hex,
                }
                fake.endpoints.append(endpoint)
                self._reply(201, endpoint)

            def do_DELETE(self):
                fake.requests.append(("DELETE", self.path))
                if not self._authorized():
                    return
                endpoint_id = self.path.rsplit("/", 1)[-1]
                fake.endpoints = [e for e in fake.endpoints if e["id"] != endpoint_id]
                self._reply(204)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
