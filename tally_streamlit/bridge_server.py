r"""Lightweight Windows Bridge Server for Streamlit Cloud -> local TallyPrime & UNC PDF DMS.

Run on the office Windows PC that hosts TallyPrime (http://localhost:9000) and
has access to the Purchase Documents UNC share (e.g. \\ACCOUNTS-OMR\Purchase Documents).
Expose port 9001 via Cloudflare Tunnel (`cloudflared tunnel --url http://localhost:9001`).
"""

from __future__ import annotations

import base64
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import requests

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

_ROOT_ENV = Path(__file__).resolve().parent.parent / "tally_streamlit" / ".env"
_LOCAL_ENV = Path(__file__).resolve().parent / ".env"
if load_dotenv is not None:
    if _ROOT_ENV.exists():
        load_dotenv(_ROOT_ENV, override=False)
    if _LOCAL_ENV.exists():
        load_dotenv(_LOCAL_ENV, override=False)

BRIDGE_HOST = os.getenv("TALLY_BRIDGE_HOST", "127.0.0.1")
BRIDGE_PORT = int(os.getenv("TALLY_BRIDGE_PORT", "9001"))
TALLY_LOCAL_URL = os.getenv("TALLY_LOCAL_URL") or os.getenv("VITE_TALLY_GATEWAY_URL") or "http://localhost:9000"
DEFAULT_PDF_SAVE_DIR = os.getenv("TALLY_PDF_SAVE_DIR") or os.getenv("VITE_TALLY_PDF_SAVE_DIR") or r"\\ACCOUNTS-OMR\Purchase Documents"
BRIDGE_TOKEN = os.getenv("TALLY_BRIDGE_TOKEN", "").strip()


def _normalize_win_dir(raw_dir: str) -> str:
    d = str(raw_dir or "").strip().replace("/", "\\")
    if not d:
        return ""
    if re.match(r"^\\[^\\]", d):
        d = "\\" + d
    d = re.sub(r"^\\{3,}", r"\\\\", d)
    if not re.match(r"^[A-Za-z]:\\$", d):
        d = d.rstrip("\\")
    return d


def _sanitize_pdf_name(raw_name: str) -> str:
    base = re.split(r"[/\\]", str(raw_name or "invoice.pdf"))[-1] or "invoice.pdf"
    return re.sub(r'[<>:"/\\|?*]', "_", base)


class TallyBridgeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _check_auth(self) -> bool:
        if not BRIDGE_TOKEN:
            return True
        hdr_tok = (self.headers.get("X-Bridge-Token") or "").strip()
        auth_hdr = (self.headers.get("Authorization") or "").strip()
        bearer = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
        if hdr_tok == BRIDGE_TOKEN or bearer == BRIDGE_TOKEN:
            return True
        self._send_json(401, {"ok": False, "error": "Unauthorized: invalid bridge token"})
        return False

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length > 0 else b""

    def do_GET(self) -> None:
        if self.path.rstrip("/") == "/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "tallyLocalUrl": TALLY_LOCAL_URL,
                    "pdfSaveDir": DEFAULT_PDF_SAVE_DIR,
                    "authEnabled": bool(BRIDGE_TOKEN),
                },
            )
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        if not self._check_auth():
            return

        route = self.path.split("?", 1)[0].rstrip("/")
        body = self._read_body()

        if route == "/tally":
            try:
                res = requests.post(
                    TALLY_LOCAL_URL,
                    data=body,
                    headers={"Content-Type": "application/xml"},
                    timeout=(3, 45),
                )
                resp_bytes = res.content
                self.send_response(res.status_code)
                self.send_header("Content-Type", res.headers.get("Content-Type", "application/xml; charset=utf-8"))
                self.send_header("Content-Length", str(len(resp_bytes)))
                self.end_headers()
                self.wfile.write(resp_bytes)
            except Exception as exc:
                self._send_json(502, {"ok": False, "error": f"TallyPrime unreachable at {TALLY_LOCAL_URL}: {exc}"})
            return

        if route == "/save-pdf":
            try:
                data = json.loads(body.decode("utf-8"))
                safe_name = _sanitize_pdf_name(data.get("fileName") or "invoice.pdf")
                target_dir = _normalize_win_dir(data.get("targetDir") or DEFAULT_PDF_SAVE_DIR)
                pdf_bytes = base64.b64decode(data.get("contentBase64") or "")
                if not target_dir or not pdf_bytes:
                    self._send_json(400, {"ok": False, "error": "Missing targetDir or contentBase64"})
                    return
                try:
                    if not os.path.exists(target_dir):
                        os.makedirs(target_dir, exist_ok=True)
                except OSError:
                    pass
                full_path = f"{target_dir}{safe_name}" if target_dir.endswith("\\") else f"{target_dir}\\{safe_name}"
                with open(full_path, "wb") as f:
                    f.write(pdf_bytes)
                self._send_json(200, {"ok": True, "fileName": safe_name, "fullPath": full_path})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if route == "/delete-pdfs":
            try:
                data = json.loads(body.decode("utf-8"))
                paths = data.get("paths") or []
                deleted = []
                for p in paths:
                    norm_p = os.path.normpath(str(p or ""))
                    if norm_p.lower().endswith(".pdf") and os.path.exists(norm_p):
                        os.remove(norm_p)
                        deleted.append(norm_p)
                self._send_json(200, {"ok": True, "deleted": deleted})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        self._send_json(404, {"ok": False, "error": f"Unknown route: {route}"})

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[TallyBridge] {self.address_string()} - {format % args}")


def main() -> None:
    server = ThreadingHTTPServer((BRIDGE_HOST, BRIDGE_PORT), TallyBridgeHandler)
    print(f"[TallyBridge] Listening on http://{BRIDGE_HOST}:{BRIDGE_PORT}")
    print(f"[TallyBridge] Forwarding XML -> {TALLY_LOCAL_URL}")
    print(f"[TallyBridge] Saving PDFs    -> {DEFAULT_PDF_SAVE_DIR}")
    print(f"[TallyBridge] Auth Token     -> {'ENABLED' if BRIDGE_TOKEN else 'DISABLED (set TALLY_BRIDGE_TOKEN to secure)'}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[TallyBridge] Stopped.")


if __name__ == "__main__":
    main()
