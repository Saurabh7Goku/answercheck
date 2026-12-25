"""A small local page where a person marks answers without seeing what the judge said."""

from __future__ import annotations

import json
import random
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

from .marks import Marks, answer_key


def start_marking(run: dict, marks: Marks, port: int = 8765) -> tuple[ThreadingHTTPServer, str]:
    answers = {}
    for r in run["results"]:
        if r["answer"] is not None:
            answers.setdefault(answer_key(r), r)
    # Shuffled, so stopping halfway still leaves a fair sample.
    order = sorted(answers)
    random.Random(7).shuffle(order)
    page = files("answercheck").joinpath("pages/mark.html").read_bytes()
    lock = threading.Lock()

    def visible(key: str) -> dict:
        r = answers[key]
        return {"key": key, "mark": marks.get(key)} | {k: r[k] for k in ("ask", "history", "expect", "answer", "passages", "facts")}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not self._local():
                return self._send(403)
            if self.path == "/":
                return self._send(200, page, "text/html; charset=utf-8")
            if self.path == "/answers":
                body = {"suite": run["suite"], "run": run["name"], "answers": [visible(k) for k in order]}
                return self._send(200, json.dumps(body).encode(), "application/json")
            self._send(404)

        def do_POST(self):
            # Browsers do not let another website add this header, so only our own page can save marks.
            if not self._local() or self.headers.get("X-AnswerCheck") != "mark":
                return self._send(403)
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 10_000)))
                key, right = body["key"], body["right"]
            except (ValueError, KeyError, TypeError):
                return self._send(400)
            if self.path != "/mark" or key not in answers or right not in (True, False, None):
                return self._send(400)
            with lock:
                marks.set(run, key, right)
            self._send(204)

        def _local(self) -> bool:
            return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

        def _send(self, status: int, body: bytes = b"", kind: str = "text/plain"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/"
