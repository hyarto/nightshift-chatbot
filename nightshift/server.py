"""Minimal stdlib HTTP API (no extra dependency).

    POST /chat   {"session": "s1", "text": "你好", "debug": false}  -> {"messages": [...], "silent": false}
    POST /chat   {"session": "s1", "texts": ["在吗", "我跟你说"]}    -> several messages in a row, answered once
    GET  /open?session=s1                                          -> character speaks first
    GET  /state?session=s1                                         -> inner state (blackboard snapshot)
    POST /idle   {"session": "s1", "idle_s": 60}                    -> she may speak first (None -> {"messages": [], "nudged": false})
    GET  /health

Each message carries ``delay_ms`` + ``typing_ms`` so a client can animate a typing indicator; ``hesitate_ms`` > 0 means
"typing..." shows, stops, and ``hesitate_gap_ms`` later the real typing starts.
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
            path = urlparse(self.path).path
            if path == "/idle":
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(n) or b"{}")
                    idle_s = float(body["idle_s"])
                except (ValueError, KeyError, TypeError):
                    return self._send(400, {"error": "expected JSON body {session?, idle_s}"})
                r = engine.nudge(str(body.get("session", "default")), idle_s)
                if r is None:
                    return self._send(200, {"messages": [], "silent": False, "nudged": False})
                return self._send(200, {**r.to_dict(debug=bool(body.get("debug"))), "nudged": True})
            if path != "/chat":
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n) or b"{}")
                texts = [str(x) for x in body["texts"]] if isinstance(body.get("texts"), list) else None
                text = "" if texts is not None else str(body["text"])
            except (ValueError, KeyError, TypeError):
                return self._send(400, {"error": "expected JSON body {session?, text} or {session?, texts: [...]}"})
            sid = str(body.get("session", "default"))
            r = engine.respond_burst(sid, texts) if texts is not None else engine.respond(sid, text)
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
    ap.add_argument("--realtime", action="store_true", help="use the wall clock for what she is doing right now")
    a = ap.parse_args(argv)
    srv = serve(ChatEngine(a.pack, db_path=a.db, realtime=a.realtime), a.host, a.port)
    print(f"nightshift API on http://{a.host}:{a.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
