#!/usr/bin/env python3
"""Force InStat re-login and persist auth headers to cache.

WARNING: Credential login kicks other users on shared Hudl accounts.
Prefer instat_import_headers.py (DevTools copy) instead.
Requires ALLOW_INSTAT_LOGIN=1 to run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from instat_config import HEADERS_CACHE, apply_to_instat_module, load_team_config


def persist_headers(headers: dict[str, str]) -> Path:
    HEADERS_CACHE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "x-auth-token": headers.get("x-auth-token", ""),
        "authorization": headers.get("authorization", ""),
    }
    HEADERS_CACHE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return HEADERS_CACHE


async def login_and_persist(*, headless: bool = True) -> Path:
    from playwright.async_api import async_playwright

    from instat_api import InStatAPI

    if os.getenv("ALLOW_INSTAT_LOGIN", "").strip() != "1":
        raise RuntimeError(
            "instat_auth.py blocked: credential login kicks shared Hudl sessions.\n"
            "Use instead (no login):\n"
            "  python3 instat_import_headers.py --from-clipboard --verify\n"
            "Only if you accept kickouts: ALLOW_INSTAT_LOGIN=1 python3 instat_auth.py"
        )

    cfg = apply_to_instat_module()
    async with async_playwright() as p:
        api = InStatAPI()
        # Force credential path
        os.environ["ALLOW_INSTAT_LOGIN"] = "1"
        await api.login(p)
        browser = await p.chromium.launch(headless=headless)
        auth_path = os.getenv("INSTAT_AUTH_FILE", str(cfg["auth_file"]))
        context = await browser.new_context(
            storage_state=auth_path if Path(auth_path).is_file() else None
        )
        page = await context.new_page()

        captured: dict[str, str] = {}

        async def capture(request):
            if "api-hockey.instatscout.com" in request.url and request.method == "POST":
                h = request.headers
                if "x-auth-token" in h:
                    captured["x-auth-token"] = h["x-auth-token"]
                if "authorization" in h:
                    captured["authorization"] = h["authorization"]

        page.on("request", capture)
        await page.goto(
            f"https://app.hudl.com/instat/hockey/teams/{cfg['team_id']}/games",
            wait_until="load",
            timeout=90000,
        )
        await asyncio.sleep(10)
        if captured.get("x-auth-token") and captured.get("authorization"):
            api.auth_headers = captured
        await browser.close()

        if not api.auth_headers.get("x-auth-token"):
            raise RuntimeError("Failed to capture InStat auth headers")
        path = persist_headers(api.auth_headers)
        await api.close()
        return path


def main() -> None:
    p = argparse.ArgumentParser(
        description="Re-login to InStat (KICKS shared sessions — prefer import_headers)"
    )
    p.add_argument("--config", type=Path, default=None, help="Path to clarkson_config.json")
    p.add_argument("--headed", action="store_true", help="Show browser during login")
    p.add_argument(
        "--i-accept-kicking-others",
        action="store_true",
        help="Required flag acknowledging shared-account kickout risk",
    )
    args = p.parse_args()
    if not args.i_accept_kicking_others and os.getenv("ALLOW_INSTAT_LOGIN") != "1":
        print(
            "Refusing to login (would kick shared Hudl sessions).\n"
            "Safe path: python3 instat_import_headers.py --from-clipboard --verify\n"
            "Unsafe path: ALLOW_INSTAT_LOGIN=1 python3 instat_auth.py --i-accept-kicking-others",
            file=sys.stderr,
        )
        raise SystemExit(2)
    os.environ["ALLOW_INSTAT_LOGIN"] = "1"
    if args.config:
        os.environ["INSTAT_CONFIG"] = str(args.config)
    load_team_config(args.config)
    out = asyncio.run(login_and_persist(headless=not args.headed))
    print(f"Wrote auth headers → {out}")
    print("WARNING: This login may have kicked other users off the shared account.")


if __name__ == "__main__":
    main()
