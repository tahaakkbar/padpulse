"""Local HTTP server for the PadPulse interactive controller dashboard."""

from __future__ import annotations

import json
import mimetypes
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

from . import __version__
from .profiles import DEFAULT_PROFILE_DIR, load_all_profiles, save_profile_file, validate_profile
from .xinput_bridge import XInputReader

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = 256 * 1024


def make_handler(profile_dir: Path | None = None):
    target_profiles = profile_dir or DEFAULT_PROFILE_DIR

    class PadPulseHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # Keep terminal output clean during normal use and tests
            return

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _serve_static(self, rel_path: str) -> None:
            clean = rel_path.lstrip("/") or "index.html"
            candidate = (WEB_DIR / clean).resolve()
            if WEB_DIR.resolve() not in candidate.parents and candidate != WEB_DIR.resolve():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden"})
                return
            if not candidate.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            mime, _ = mimetypes.guess_type(str(candidate))
            content = candidate.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"ok": True, "app": "padpulse", "version": __version__})
                return
            if path == "/api/profiles":
                try:
                    profiles = load_all_profiles(target_profiles)
                    self._send_json(HTTPStatus.OK, {"profiles": profiles})
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return
            if path == "/api/xinput":
                reader = XInputReader()
                slots = reader.connected_slots() if reader.available else []
                self._send_json(
                    HTTPStatus.OK,
                    {"available": reader.available, "connected_slots": slots},
                )
                return
            self._serve_static(path)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path != "/api/profiles":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
                return
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid request body size"})
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})
                return
            ok, errors = validate_profile(payload)
            if not ok:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Validation failed", "details": errors})
                return
            saved = save_profile_file(payload, target_profiles)
            self._send_json(HTTPStatus.CREATED, {"saved": saved.name, "profile": payload})

    return PadPulseHandler


def create_server(host: str = "127.0.0.1", port: int = 8765, profile_dir: Path | None = None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(profile_dir))


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> int:
    server = create_server(host, port)
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"PadPulse running at {url} (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down PadPulse.")
    finally:
        server.server_close()
    return 0
