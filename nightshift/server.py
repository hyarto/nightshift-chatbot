"""Minimal stdlib HTTP API (no extra dependency).

    POST /chat   {"session": "s1", "text": "你好", "debug": false}  -> {"messages": [...], "silent": false}
    GET  /open?session=s1                                          -> character speaks first
    GET  /state?session=s1                                         -> inner state (blackboard snapshot)
    GET  /health

Each message carries ``delay_ms`` + ``typing_ms`` so a client can animate a typing indicator.
"""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .engine import ChatEngine


def make_handler(engine: ChatEngine):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: Dict[str, Any]) -> None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:  # CORS preflight
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()

        def do_GET(self) -> None:
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            sid = q.get("session", "default")
            if u.path == "/health":
                self._send(200, {"ok": True})
            elif u.path == "/open":
                self._send(200, engine.opening(sid).to_dict(debug=q.get("debug") == "1"))
            elif u.path == "/state":
                self._send(200, engine.state(sid))
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:
            if urlparse(self.path).path != "/chat":
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n) or b"{}")
                text = str(body["text"])
            except (ValueError, KeyError, TypeError):
                return self._send(400, {"error": "expected JSON body {session?, text}"})
            r = engine.respond(str(body.get("session", "default")), text)
            self._send(200, r.to_dict(debug=bool(body.get("debug"))))

        def log_message(self, *a: Any) -> None:  # quiet
            pass

    return Handler


def serve(engine: ChatEngine, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(engine))


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="nightshift.server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default="nightshift.sqlite")
    ap.add_argument("--pack", default=None)
    a = ap.parse_args(argv)
    srv = serve(ChatEngine(a.pack, db_path=a.db), a.host, a.port)
    print(f"nightshift API on http://{a.host}:{a.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
