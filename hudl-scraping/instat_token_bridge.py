#!/usr/bin/env python3
"""Local receiver for the InStat token bookmarklet (shared-account safe).

Someone already logged into Hudl for normal work clicks the bookmarklet.
We write JWTs to the headers cache — no password login, no session kick.

  Terminal A:  python3 instat_token_bridge.py
  Chrome:      click bookmarklet while on app.hudl.com/instat/...
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from instat_import_headers import persist  # noqa: E402


BOOKMARKLET = (
    "javascript:(async()=>{"
    "const a=localStorage.getItem('auth0_token');"
    "const u=JSON.parse(localStorage.getItem('AuthUser')||'{}');"
    "const x=localStorage.getItem('id_token')||u.token;"
    "if(!a||!x){alert('InStat tokens not found — open an InStat page first');return;}"
    "const auth=a.startsWith('Bearer ')?a:('Bearer '+a);"
    "try{"
    "const r=await fetch('http://127.0.0.1:8765/token',{"
    "method:'POST',headers:{'content-type':'application/json'},"
    "body:JSON.stringify({'x-auth-token':x,authorization:auth})"
    "});"
    "const t=await r.text();alert(r.ok?('InStat tokens saved: '+t):('Bridge error: '+t));"
    "}catch(e){alert('Start bridge first: python3 instat_token_bridge.py\\n'+e)}"
    "})();"
)


class Handler(BaseHTTPRequestHandler):
    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS, GET")
        self.send_header("Access-Control-Allow-Headers", "content-type")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/bookmarklet"):
            body = BOOKMARKLET.encode()
            self.send_response(200)
            self._cors()
            self.send_header("content-type", "text/plain; charset=utf-8")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path in ("/", "/health"):
            body = b"instat_token_bridge ok — POST /token\n"
            self.send_response(200)
            self._cors()
            self.send_header("content-type", "text/plain")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            data = {}
            # also accept form
            try:
                qs = parse_qs(raw.decode("utf-8"))
                data = {k: v[0] for k, v in qs.items()}
            except Exception:
                pass
        xt = (data.get("x-auth-token") or data.get("x_auth_token") or "").strip()
        auth = (data.get("authorization") or "").strip()
        if not xt or not auth:
            msg = b"need x-auth-token and authorization\n"
            self.send_response(400)
            self._cors()
            self.send_header("content-type", "text/plain")
            self.send_header("content-length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)
            return
        out = persist(xt, auth)
        msg = str(out).encode()
        self.send_response(200)
        self._cors()
        self.send_header("content-type", "text/plain")
        self.send_header("content-length", str(len(msg)))
        self.end_headers()
        self.wfile.write(msg)
        print(f"saved tokens → {out}", flush=True)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main() -> None:
    p = argparse.ArgumentParser(description="Receive InStat tokens from bookmarklet")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--print-bookmarklet", action="store_true")
    args = p.parse_args()
    if args.print_bookmarklet:
        print(BOOKMARKLET)
        return
    print(f"Listening on http://127.0.0.1:{args.port}/token")
    print("Bookmarklet (drag to bookmarks bar):")
    print(BOOKMARKLET)
    print("Or open http://127.0.0.1:%d/bookmarklet" % args.port)
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
