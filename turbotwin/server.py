"""HTTP layer: a JSON API plus the static dashboard, using only the standard library."""
from __future__ import annotations

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .service import TwinService

DASHBOARD = Path(__file__).resolve().parent.parent / "dashboard"
REPORTS = Path(__file__).resolve().parent.parent / "reports"


def make_handler(service: TwinService):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/state":
                return self._json(200, service.snapshot())
            if path == "/api/report":  # offline evaluation results, shown in the Results section
                report = REPORTS / "eval_metrics.json"
                return self._send(200, report.read_bytes() if report.exists() else b"{}", "application/json")
            target = (DASHBOARD / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
            if DASHBOARD not in target.parents or not target.is_file():
                return self._send(404, b"not found", "text/plain")
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._send(200, target.read_bytes(), ctype)

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("request body must be a JSON object")
                if self.path == "/api/command":
                    service.command(int(body["unit"]), str(body["action"]))
                elif self.path == "/api/config":
                    service.configure(body)
                else:
                    return self._json(404, {"error": "unknown endpoint"})
                return self._json(200, {"ok": True, "state": service.snapshot()})  # instant UI feedback
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                return self._json(400, {"error": str(exc)})

    return Handler


def serve(service: TwinService, host: str = "127.0.0.1", port: int = 8050) -> None:
    service.start()
    httpd = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"TurboTwin dashboard: http://{host}:{port}   (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        service.stop()
        httpd.server_close()
