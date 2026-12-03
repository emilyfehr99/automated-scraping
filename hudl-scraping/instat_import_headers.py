#!/usr/bin/env python3
"""Import InStat API headers without logging in (safe for shared Hudl accounts)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from instat_config import HEADERS_CACHE


def persist(x_token: str, authorization: str) -> Path:
    HEADERS_CACHE.parent.mkdir(parents=True, exist_ok=True)
    payload = {"x-auth-token": x_token.strip(), "authorization": authorization.strip()}
    HEADERS_CACHE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return HEADERS_CACHE


def from_clipboard() -> tuple[str, str]:
    raw = subprocess.check_output(["pbpaste"], text=True)
    return _parse_raw(raw)


def _parse_raw(raw: str) -> tuple[str, str]:
    x_token = ""
    authorization = ""
    for line in raw.splitlines():
        low = line.lower().strip()
        if low.startswith("x-auth-token:"):
            x_token = line.split(":", 1)[1].strip()
        elif low.startswith("authorization:"):
            authorization = line.split(":", 1)[1].strip()
    if not x_token or not authorization:
        raise ValueError(
            "Could not find both x-auth-token and authorization in input.\n"
            "In Chrome DevTools → Network, click any api-hockey.instatscout.com request,\n"
            "copy Request Headers, then paste here or use --from-clipboard."
        )
    return x_token, authorization


def main() -> None:
    p = argparse.ArgumentParser(
        description="Save InStat API headers without Hudl login (shared-account safe)"
    )
    p.add_argument("--x-auth-token", default="", help="x-auth-token header value")
    p.add_argument("--authorization", default="", help="authorization header value")
    p.add_argument(
        "--from-clipboard",
        action="store_true",
        help="Read headers from macOS clipboard (paste from DevTools)",
    )
    p.add_argument("--file", type=Path, help="Text file with copied request headers")
    p.add_argument(
        "--verify",
        action="store_true",
        help="Run instat_health probe after writing headers",
    )
    args = p.parse_args()

    if args.from_clipboard:
        x_token, authorization = from_clipboard()
    elif args.file:
        x_token, authorization = _parse_raw(args.file.read_text(encoding="utf-8"))
    elif args.x_auth_token and args.authorization:
        x_token, authorization = args.x_auth_token, args.authorization
    else:
        print("Paste request headers (Ctrl-D when done):", file=sys.stderr)
        x_token, authorization = _parse_raw(sys.stdin.read())

    out = persist(x_token, authorization)
    print(f"Wrote headers → {out}")
    print("No Hudl login was performed. Safe for shared accounts.")

    if args.verify:
        import asyncio
        from instat_health import run_health

        report = asyncio.run(run_health())
        print("Health:", "OK" if report.get("ok") else "FAIL")
        if not report.get("ok"):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
