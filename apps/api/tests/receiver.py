"""An HTTP endpoint on the test network that keeps every request it receives: the customer's
side of a webhook (Core's customer webhooks) and of an ATS that takes referrals by webhook. It is
a real server, run in its own container; nothing here imitates Moaref or Core.

- ``POST|PUT|GET /<anything>`` records the request (with its query string) and answers
  ``{"id": "<path>#<n>"}``: the record it made, numbered per path, as an endpoint that stores
  what it is sent does. It never answers as the service a caller expected would.
- ``?status=503,200`` answers the n-th call to that path with the n-th status (the last repeats),
  so a test can watch a sender retry.
- ``GET /_received/<anything>`` lists what that path received (method, headers in lower case,
  body).

Run with ``python receiver.py <port>``; standard library only.
"""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

RECEIVED: dict[str, list[dict[str, Any]]] = {}
LOCK = threading.Lock()


class Receiver(BaseHTTPRequestHandler):
    def _record(self) -> None:
        url = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8", "replace")
        with LOCK:
            seen = RECEIVED.setdefault(url.path, [])
            headers = {name.lower(): value for name, value in self.headers.items()}
            seen.append(
                {"method": self.command, "headers": headers, "body": body, "query": url.query}
            )
            count = len(seen)
        statuses = [int(s) for s in parse_qs(url.query).get("status", ["200"])[0].split(",")]
        status = statuses[min(count, len(statuses)) - 1]
        self._answer(status, {"id": f"{url.path}#{count}"})

    def do_POST(self) -> None:
        self._record()

    def do_PUT(self) -> None:
        self._record()

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/healthz":
            self._answer(200, {"ok": True})
            return
        if not path.startswith("/_received/"):
            self._record()
            return
        with LOCK:
            items = list(RECEIVED.get(path.removeprefix("/_received"), []))
        self._answer(200, {"items": items})

    def _answer(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), Receiver).serve_forever()  # noqa: S104
