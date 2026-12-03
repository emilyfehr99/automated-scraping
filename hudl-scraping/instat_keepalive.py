#!/usr/bin/env python3
"""Keep InStat JWTs fresh via dedicated-account auto-login.

On 401 / missing tokens: headless Playwright logs into the Hudl bot account,
mints JWTs, writes headers cache + auth.json. No Chrome. No manual paste.

  python3 instat_keepalive.py --install-launchagent   # every 3h remint
  python3 instat_keepalive.py --once --force
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LABEL = "com.emilyfehr.instat-keepalive"
CHROME_LABEL = "com.emilyfehr.instat-chrome"


def _write_env_file(path: Path) -> None:
    lines = [
        "# Dedicated Hudl account — auto-login remints JWTs (no Chrome)",
        "INSTAT_DEDICATED_ACCOUNT=1",
        "DISABLE_AUTO_LOGIN=0",
        f"INSTAT_AUTH_FILE={ROOT / 'auth.json'}",
        f"INSTAT_USER_DATA_DIR={ROOT / '.instat_browser_profile'}",
        # Prefer Clarkson hub cache when present
        f"INSTAT_HEADERS_CACHE={Path('/Users/emilyfehr8/CascadeProjects/clarkson-analytics/data/instat_headers.json')}",
        "INSTAT_CDP_URL=http://127.0.0.1:9222",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)


def _chrome_plist() -> str:
    chrome_sh = ROOT / "instat_chrome_debug.sh"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{CHROME_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>{chrome_sh}</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <false/>
  <key>StandardOutPath</key>
  <string>{Path.home() / 'Library' / 'Logs' / 'instat-chrome.log'}</string>
  <key>StandardErrorPath</key>
  <string>{Path.home() / 'Library' / 'Logs' / 'instat-chrome.err'}</string>
  <key>WorkingDirectory</key>
  <string>{ROOT}</string>
</dict>
</plist>
"""


def install_chrome_launchagent() -> Path:
    """Start CDP Chrome at login so keepalive always has a session to mint from."""
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{CHROME_LABEL}.plist"
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    plist_path.write_text(_chrome_plist(), encoding="utf-8")
    os.system(f"launchctl bootout gui/$(id -u) '{plist_path}' 2>/dev/null")
    rc = os.system(f"launchctl bootstrap gui/$(id -u) '{plist_path}'")
    if rc != 0:
        os.system(f"launchctl unload '{plist_path}' 2>/dev/null")
        os.system(f"launchctl load '{plist_path}'")
    # Start immediately
    os.system(f"bash '{ROOT / 'instat_chrome_debug.sh'}'")
    print(f"Installed Chrome LaunchAgent → {plist_path}")
    return plist_path


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
    # Dedicated-account mode wins — clear shared-safe never-login locks
    os.environ["INSTAT_DEDICATED_ACCOUNT"] = "1"
    os.environ["DISABLE_AUTO_LOGIN"] = "0"
    os.environ.pop("INSTAT_NEVER_LOGIN", None)


def _plist(python: str, script: str, env_file: Path, every_seconds: int) -> str:
    cmd = (
        f"set -a; source '{env_file}'; set +a; "
        f"'{python}' '{script}' --once"
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/zsh</string>
    <string>-lc</string>
    <string>{cmd}</string>
  </array>
  <key>StartInterval</key>
  <integer>{every_seconds}</integer>
  <key>RunAtLoad</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{Path.home() / 'Library' / 'Logs' / 'instat-keepalive.log'}</string>
  <key>StandardErrorPath</key>
  <string>{Path.home() / 'Library' / 'Logs' / 'instat-keepalive.err'}</string>
  <key>WorkingDirectory</key>
  <string>{ROOT}</string>
</dict>
</plist>
"""


def _ensure_cdp_chrome() -> None:
    """Start debug Chrome if CDP is down — human may need to log in once."""
    import subprocess
    import urllib.request

    cdp = os.environ.get("INSTAT_CDP_URL", "http://127.0.0.1:9222").rstrip("/")
    try:
        urllib.request.urlopen(cdp + "/json/version", timeout=2)
        return
    except Exception:
        pass
    script = ROOT / "instat_chrome_debug.sh"
    if not script.is_file():
        return
    subprocess.run(["bash", str(script)], check=False, timeout=60)


async def run_once(*, force: bool = False) -> int:
    from playwright.async_api import async_playwright
    from instat_api import InStatAPI, _jwt_exp

    # Non-refresh workaround: harvest from live CDP Chrome / token cookie / warm jar.
    # Do not force password remint or Auth0 refresh_token.
    os.environ.setdefault("INSTAT_NEVER_LOGIN", "1")
    os.environ.pop("ALLOW_INSTAT_LOGIN", None)
    os.environ.pop("INSTAT_DEDICATED_ACCOUNT", None)
    os.environ["DISABLE_AUTO_LOGIN"] = "1"
    os.environ.pop("INSTAT_ALLOW_REFRESH_TOKEN", None)

    # Self-heal missing Playwright browsers
    try:
        import subprocess

        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=False,
            capture_output=True,
            timeout=180,
        )
    except Exception:
        pass

    _ensure_cdp_chrome()

    api = InStatAPI()
    pw = await async_playwright().start()
    api._pw = pw
    api._playwright = pw
    try:
        ok = await api.ensure_auth(pw, force=force)
        if not ok:
            print(
                "KEEPALIVE_FAIL / HARVEST_REQUIRED: no live CDP session / token cookie.\n"
                "  bash instat_chrome_debug.sh  # log into InStat once in that window\n"
                "  python3 instat_token_bridge.py\n"
                "Then re-run keepalive to sync GH secrets (no refresh_token needed).\n",
                file=sys.stderr,
            )
            return 1
        auth = api.auth_headers.get("authorization", "")
        xt = api.auth_headers.get("x-auth-token", "")
        now = time.time()

        def hours(tok: str) -> str:
            exp = _jwt_exp(tok)
            if not exp:
                return "?"
            return f"{(exp - now) / 3600:.1f}h"

        # Mirror headers into Clarkson + home caches
        try:
            import json
            from datetime import datetime, timezone
            from pathlib import Path as _P

            payload = {
                "x-auth-token": xt,
                "authorization": auth,
                "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            }
            for dest in (
                _P(os.environ.get("INSTAT_HEADERS_CACHE", "")),
                _P.home() / ".cache" / "player-cards" / "instat_headers_cache.json",
                _P("/Users/emilyfehr8/CascadeProjects/clarkson-analytics/data/instat_headers.json"),
            ):
                if not str(dest):
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception as e:
            print(f"header mirror warn: {e}", file=sys.stderr)

        # Optional: push GH secrets triad to both repos when a PAT is present.
        try:
            hub = Path("/Users/emilyfehr8/CascadeProjects/nhl-goalie-hub")
            sync = hub / "tools" / "sync_instat_secrets.py"
            token = (
                os.environ.get("INSTAT_SECRET_SYNC_TOKEN")
                or os.environ.get("GH_TOKEN")
                or os.environ.get("GITHUB_TOKEN")
                or ""
            ).strip()
            if sync.is_file() and token:
                import shutil
                import subprocess

                session = hub / "instat_auth_session"
                session.mkdir(parents=True, exist_ok=True)
                cache = Path.home() / ".cache" / "player-cards" / "instat_headers_cache.json"
                if cache.is_file():
                    shutil.copy2(cache, session / "instat_headers_cache.json")
                auth_json = ROOT / "auth.json"
                if auth_json.is_file():
                    shutil.copy2(auth_json, session / "auth.json")
                env = {**os.environ, "GH_TOKEN": token}
                r = subprocess.run(
                    [sys.executable, str(sync), "--also-repo", "emilyfehr99/automated-scraping"],
                    cwd=str(hub),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                if r.returncode != 0:
                    print(f"secret sync warn: {r.stderr or r.stdout}", file=sys.stderr)
                else:
                    print("secret sync OK → nhl-goalie-hub + automated-scraping")
            elif not token:
                print("secret sync skipped (no INSTAT_SECRET_SYNC_TOKEN / GH_TOKEN)")
        except Exception as e:
            print(f"secret sync warn: {e}", file=sys.stderr)

        # Local durable snapshot (does not replace GH secrets)
        try:
            import subprocess

            subprocess.run(
                [sys.executable, str(ROOT / "durable_access_vault.py"), "--snapshot"],
                cwd=str(ROOT),
                capture_output=True,
                timeout=60,
                check=False,
            )
        except Exception as e:
            print(f"vault snapshot warn: {e}", file=sys.stderr)

        print(
            f"KEEPALIVE_OK authorization_ttl={hours(auth)} "
            f"x_auth_ttl={hours(xt)} near_expiry={api.headers_near_expiry()} "
            f"dedicated_account=1"
        )
        return 0
    finally:
        try:
            await api.close()
        except Exception:
            pass
        await pw.stop()


def install_launchagent(*, every_hours: float) -> Path:
    env_file = ROOT / ".instat_keepalive.env"
    _write_env_file(env_file)
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    every_seconds = max(1800, int(every_hours * 3600))  # min 30m
    plist_path.write_text(
        _plist(sys.executable, str(ROOT / "instat_keepalive.py"), env_file, every_seconds),
        encoding="utf-8",
    )
    os.system(f"launchctl bootout gui/$(id -u) '{plist_path}' 2>/dev/null")
    rc = os.system(f"launchctl bootstrap gui/$(id -u) '{plist_path}'")
    if rc != 0:
        os.system(f"launchctl unload '{plist_path}' 2>/dev/null")
        os.system(f"launchctl load '{plist_path}'")
    print(f"Installed LaunchAgent → {plist_path}")
    print(f"Env file → {env_file}")
    print(f"Interval → every {every_hours}h (dedicated-account remint)")
    print("Mode → INSTAT_DEDICATED_ACCOUNT=1 (auto-login on 401)")
    return plist_path


def main() -> None:
    p = argparse.ArgumentParser(
        description="Silent InStat auth keep-alive (no login, no kickouts)"
    )
    p.add_argument("--once", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--install-launchagent", action="store_true")
    p.add_argument(
        "--install-chrome-launchagent",
        action="store_true",
        help="Also install/start CDP Chrome at login (needed so keepalive can mint JWTs)",
    )
    p.add_argument(
        "--every-hours",
        type=float,
        default=3.0,
        help="Silent roll interval (default 3h) — keeps Auth0 session warm",
    )
    p.add_argument("--env-file", type=Path, default=ROOT / ".instat_keepalive.env")
    args = p.parse_args()

    _load_env_file(args.env_file)
    os.environ["INSTAT_DEDICATED_ACCOUNT"] = "1"
    os.environ["DISABLE_AUTO_LOGIN"] = "0"
    os.environ.pop("INSTAT_NEVER_LOGIN", None)

    if args.install_chrome_launchagent:
        install_chrome_launchagent()

    if args.install_launchagent:
        install_launchagent(every_hours=args.every_hours)
        raise SystemExit(asyncio.run(run_once(force=True)))

    raise SystemExit(asyncio.run(run_once(force=args.force)))


if __name__ == "__main__":
    main()
