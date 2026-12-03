#!/usr/bin/env python3
"""Fully automated InStat auth heal — no manual login / JWT paste.

Strategy (when HUDL account mailbox is reachable via IMAP):
  1) Auth0 dbconnections/change_password for HUDL_USERNAME
  2) IMAP-fetch reset link (GMAIL_USER + GMAIL_APP_PASSWORD)
  3) Headless complete reset → ROPC / browser login
  4) Persist auth.json + headers; optional GH secret sync

Requirement: GMAIL_USER must be the InStat scout Hudl login (not a fan.hudl.com
account). If GMAIL_USER ≠ HUDL_USERNAME or the Hudl user lands on fan.hudl.com,
this cannot mint Metropole JWTs.

Env:
  HUDL_USERNAME / HUDL_PASSWORD   (password may be stale — will be overwritten)
  GMAIL_USER / GMAIL_APP_PASSWORD (IMAP)
  GH_TOKEN                        (optional secret sync)
  INSTAT_AUTO_HEAL_SYNC=1         (push secrets after success)
"""

from __future__ import annotations

import email
import hashlib
import imaplib
import json
import os
import re
import subprocess
import sys
import time
from email import policy
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CLIENT_ID = "Mc6UWquyyY4Kqx3lOTEyCBDhveF92CqZ"
CONNECTION = "prod-hudl-users-terraform"
AUTH0 = "https://identity.hudl.com"


def _load_dotenv() -> None:
    for p in (
        Path("/Users/emilyfehr8/CascadeProjects/.env"),
        ROOT / ".env",
        ROOT.parent / ".env",
    ):
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.strip() or line.strip().startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _new_password() -> str:
    return "InStat!" + hashlib.sha256(f"heal-{time.time()}".encode()).hexdigest()[:10] + "Aa1"


def _trigger_reset(hudl_user: str) -> None:
    import urllib.request

    req = urllib.request.Request(
        f"{AUTH0}/dbconnections/change_password",
        data=json.dumps(
            {
                "client_id": CLIENT_ID,
                "email": hudl_user,
                "connection": CONNECTION,
            }
        ).encode(),
        headers={"content-type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read().decode("utf-8", "replace")
        print(f"reset_api HTTP {resp.status}: {body[:120]}")


def _imap_reset_link(gmail_user: str, gmail_app_password: str, *, wait_s: float = 20) -> str:
    time.sleep(min(8, wait_s))
    M = imaplib.IMAP4_SSL("imap.gmail.com")
    M.login(gmail_user, gmail_app_password)
    M.select("INBOX")
    deadline = time.time() + wait_s
    link = ""
    while time.time() < deadline and not link:
        typ, data = M.search(None, '(FROM "identity.hudl.com" SUBJECT "password")')
        ids = data[0].split()
        for num in reversed(ids[-10:]):
            typ, msgd = M.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(msgd[0][1], policy=policy.default)
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() in ("text/plain", "text/html"):
                        body += part.get_content() or ""
            else:
                body = msg.get_content() or ""
            links = re.findall(r"https://identity\.hudl\.com/[^\s\"'<>]+", body)
            for L in links:
                if any(x in L.lower() for x in ("reset", "password", "ticket", "lo/")):
                    link = L
                    break
            if links and not link:
                link = links[0]
            if link:
                break
        if not link:
            time.sleep(3)
    M.logout()
    if not link:
        raise RuntimeError(
            "No Auth0 reset email in GMAIL inbox — GMAIL_USER must own HUDL_USERNAME mailbox"
        )
    return link


async def _complete_reset_and_login(reset_link: str, hudl_user: str, new_pw: str) -> bool:
    from playwright.async_api import async_playwright
    import instat_api
    from instat_api import InStatAPI, _auth_file_path

    instat_api.USERNAME = hudl_user
    instat_api.PASSWORD = new_pw
    os.environ["INSTAT_DEDICATED_ACCOUNT"] = "1"
    os.environ["ALLOW_INSTAT_LOGIN"] = "1"
    os.environ["DISABLE_AUTO_LOGIN"] = "0"
    os.environ.pop("INSTAT_NEVER_LOGIN", None)

    pw = await async_playwright().start()
    browser = await pw.chromium.launch(channel="chrome", headless=True)
    page = await browser.new_page()
    try:
        await page.goto(reset_link, wait_until="domcontentloaded", timeout=90000)
        fields = page.locator('input[type="password"]')
        n = await fields.count()
        if n < 1:
            raise RuntimeError(f"Reset page has no password fields ({page.url})")
        for i in range(n):
            await fields.nth(i).fill(new_pw)
        clicked = False
        for name in ("Reset password", "Change password", "Submit", "Continue", "Save"):
            b = page.get_by_role("button", name=re.compile(name, re.I))
            if await b.count():
                await b.first.click()
                clicked = True
                break
        if not clicked:
            sub = page.locator('button[type="submit"]')
            if await sub.count():
                await sub.first.click()
        await page.wait_for_timeout(4000)

        api = InStatAPI()
        ok = await api.login(pw)
        if not ok:
            return False
        # Reject fan accounts — InStat must be reachable
        await page.goto("https://app.hudl.com/instat/hockey/", wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        if "fan.hudl.com" in page.url:
            raise RuntimeError(
                "Healed Hudl user is a fan.hudl.com account — not an InStat scout login"
            )
        await api._ensure_http_client()
        if not await api.probe_auth():
            return False
        await page.context.storage_state(path=_auth_file_path())
        api._persist_auth_headers()
        return True
    finally:
        await browser.close()
        await pw.stop()


def _write_credentials(hudl_user: str, new_pw: str) -> None:
    for cred in (ROOT / "hudl_credentials.py", ROOT.parent / "hudl_credentials.py"):
        if not cred.is_file():
            continue
        text = cred.read_text(encoding="utf-8")
        text = re.sub(
            r"HUDL_PASSWORD\s*=\s*['\"][^'\"]*['\"]",
            f'HUDL_PASSWORD = "{new_pw}"',
            text,
        )
        text = re.sub(
            r"HUDL_USERNAME\s*=\s*['\"][^'\"]*['\"]",
            f'HUDL_USERNAME = "{hudl_user}"',
            text,
        )
        cred.write_text(text, encoding="utf-8")
        print(f"updated {cred}")


def _sync_secrets() -> None:
    hub = Path("/Users/emilyfehr8/CascadeProjects/nhl-goalie-hub")
    sync = hub / "tools" / "sync_instat_secrets.py"
    token = (
        os.getenv("GH_TOKEN")
        or os.getenv("INSTAT_SECRET_SYNC_TOKEN")
        or subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
    )
    if not sync.is_file() or not token:
        print("secret sync skipped")
        return
    import shutil

    session = hub / "instat_auth_session"
    session.mkdir(parents=True, exist_ok=True)
    cache = Path.home() / ".cache" / "player-cards" / "instat_headers_cache.json"
    if cache.is_file():
        shutil.copy2(cache, session / "instat_headers_cache.json")
    auth = ROOT / "auth.json"
    if auth.is_file():
        shutil.copy2(auth, session / "auth.json")
    env = {**os.environ, "GH_TOKEN": token}
    r = subprocess.run(
        [sys.executable, str(sync), "--also-repo", "emilyfehr99/automated-scraping"],
        cwd=str(hub),
        env=env,
        capture_output=True,
        text=True,
    )
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        raise SystemExit(r.returncode)
    # Keep HUDL_* secrets aligned with healed password
    for repo in ("emilyfehr99/nhl-goalie-hub", "emilyfehr99/automated-scraping"):
        subprocess.run(
            ["gh", "secret", "set", "HUDL_USERNAME", "--repo", repo, "--body", os.environ["HUDL_USERNAME"]],
            check=False,
            env=env,
        )
        subprocess.run(
            ["gh", "secret", "set", "HUDL_PASSWORD", "--repo", repo, "--body", os.environ["HUDL_PASSWORD"]],
            check=False,
            env=env,
        )


def main() -> int:
    import asyncio

    _load_dotenv()
    try:
        from hudl_credentials import HUDL_USERNAME as _U
    except Exception:
        _U = ""
    hudl_user = os.getenv("HUDL_USERNAME", _U).strip()
    gmail_user = os.getenv("GMAIL_USER", "").strip()
    gmail_app = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    if not hudl_user or not gmail_user or not gmail_app:
        print("Need HUDL_USERNAME + GMAIL_USER + GMAIL_APP_PASSWORD", file=sys.stderr)
        return 1
    if gmail_user.lower() != hudl_user.lower():
        print(
            f"WARN: GMAIL_USER≠HUDL_USERNAME — reset email must land in GMAIL inbox "
            f"(gmail_sha={hashlib.sha256(gmail_user.encode()).hexdigest()[:8]} "
            f"hudl_sha={hashlib.sha256(hudl_user.encode()).hexdigest()[:8]})"
        )

    new_pw = _new_password()
    _trigger_reset(hudl_user)
    link = _imap_reset_link(gmail_user, gmail_app)
    print("reset link fetched via IMAP")
    ok = asyncio.run(_complete_reset_and_login(link, hudl_user, new_pw))
    if not ok:
        print("heal failed after reset", file=sys.stderr)
        return 1
    os.environ["HUDL_USERNAME"] = hudl_user
    os.environ["HUDL_PASSWORD"] = new_pw
    _write_credentials(hudl_user, new_pw)
    if os.getenv("INSTAT_AUTO_HEAL_SYNC", "").strip() == "1":
        _sync_secrets()
    print("HEAL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
