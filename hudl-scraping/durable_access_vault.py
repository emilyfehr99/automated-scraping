#!/usr/bin/env python3
"""Maximize survivability of InStat + 49ing access.

What the old claim got wrong
----------------------------
- JWT/cookie caches do NOT survive forever (14d/30d TTL; Auth0 revoke risk).
- Live remint does NOT always need passwords (cookies → CDP → profile → localStorage).
- 49ing requested offline_access but discarded refresh_token (fixed in fortynine_auth.py).

What actually survives forever
------------------------------
Offline data packs: instat_cache.db, Desktop PBP dumps, outputs/49ing/*.json.

This vault
----------
1) Snapshots auth artifacts + offline DB hashes into a dated vault
2) Verifies InStat silent remint without forcing password
3) Exercises 49ing refresh_token path
4) Writes a durability report JSON

  python3 durable_access_vault.py --snapshot
  python3 durable_access_vault.py --verify
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
VAULT = Path(os.environ.get("HOCKEY_DURABLE_VAULT") or (ROOT / "durable_vault"))
CLARKSON = Path("/Users/emilyfehr8/CascadeProjects/clarkson-analytics")


def _sha256(path: Path, limit: int | None = 50_000_000) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    n = 0
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            n += len(chunk)
            if limit and n >= limit:
                break
    return h.hexdigest()


def snapshot() -> dict[str, Any]:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    dest = VAULT / stamp
    dest.mkdir(parents=True, exist_ok=True)

    copies = {
        "instat_headers_home": Path.home() / ".cache/player-cards/instat_headers_cache.json",
        "instat_headers_clarkson": CLARKSON / "data/instat_headers.json",
        "instat_auth_json": ROOT / "auth.json",
        "fortynine_token_cache": CLARKSON / "data/fortynine_token_cache.json",
        "instat_cache_db": ROOT / "instat_cache.db",
    }
    report: dict[str, Any] = {"stamp": stamp, "dest": str(dest), "artifacts": {}, "offline_packs": {}}

    for name, src in copies.items():
        entry: dict[str, Any] = {"src": str(src), "exists": src.exists()}
        if src.is_file():
            target = dest / src.name
            shutil.copy2(src, target)
            entry.update(
                {
                    "copied_to": str(target),
                    "bytes": src.stat().st_size,
                    "sha256_prefix": (_sha256(src) or "")[:16],
                }
            )
        report["artifacts"][name] = entry

    # Offline durability anchors (hash only — too large to copy every run)
    offline = [
        ROOT / "instat_cache.db",
        CLARKSON / "outputs/49ing",
        Path("/Users/emilyfehr8/Desktop/My Analytics Work/Clarkson/Instat_API_Downloads"),
    ]
    for p in offline:
        if p.is_file():
            report["offline_packs"][str(p)] = {"type": "file", "bytes": p.stat().st_size, "sha256_prefix": (_sha256(p) or "")[:16]}
        elif p.is_dir():
            files = list(p.rglob("*"))
            n_files = sum(1 for f in files if f.is_file())
            nbytes = sum(f.stat().st_size for f in files if f.is_file())
            report["offline_packs"][str(p)] = {"type": "dir", "n_files": n_files, "bytes": nbytes}

    # Keep last 20 snapshots
    stamps = sorted([d for d in VAULT.iterdir() if d.is_dir()], reverse=True)
    for old in stamps[20:]:
        shutil.rmtree(old, ignore_errors=True)

    out = dest / "snapshot_report.json"
    out.write_text(json.dumps(report, indent=2))
    (VAULT / "latest_snapshot.json").write_text(json.dumps(report, indent=2))
    return report


async def verify_instat() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT))
    # Do NOT force dedicated login — test silent remint first
    os.environ.pop("ALLOW_INSTAT_LOGIN", None)
    from instat_api import InStatAPI

    api = InStatAPI()
    from playwright.async_api import async_playwright

    result: dict[str, Any] = {"ok": False, "path": None, "error": None}
    try:
        async with async_playwright() as pw:
            ok = await api.ensure_auth(pw, force=False)
            result["ok"] = bool(ok)
            result["path"] = "ensure_auth_cascade"
            # Probe a cheap endpoint if available
            if ok and hasattr(api, "headers"):
                result["has_headers"] = bool(getattr(api, "headers", None) or getattr(api, "_headers", None))
    except Exception as e:
        result["error"] = str(e)
    return result


def verify_49ing() -> dict[str, Any]:
    sys.path.insert(0, str(CLARKSON / "pipeline"))
    from fortynine_auth import get_token, token_status, TOKEN_PATH

    out: dict[str, Any] = {"ok": False}
    try:
        # Force password once to mint refresh if missing
        st0 = token_status()
        if not st0.get("has_refresh_token"):
            get_token(force_password=True)
        # Clear memory by re-import path: expire access on disk to force refresh
        import fortynine_auth as _fa

        disk = json.loads(TOKEN_PATH.read_text()) if TOKEN_PATH.exists() else {}
        if disk.get("refresh_token"):
            disk["expires_at"] = 0  # force refresh path
            disk["access_token"] = "expired_placeholder"
            TOKEN_PATH.write_text(json.dumps(disk, indent=2))
            _fa._MEM["access_token"] = None
            _fa._MEM["expires_at"] = 0.0
            tok = get_token()  # should use refresh_token, not password
            st = token_status()
            out.update(
                {
                    "ok": True,
                    "refreshed_without_password": st.get("source") == "refresh_token",
                    "status": st,
                    "access_prefix": tok[:20] + "…",
                }
            )
        else:
            tok = get_token(force_password=True)
            out.update({"ok": True, "refreshed_without_password": False, "status": token_status(), "note": "minted password; no refresh yet"})
    except Exception as e:
        out["error"] = str(e)
    return out


def probe_puckpedia() -> dict[str, Any]:
    import httpx

    urls = [
        "https://puckpedia.com/",
        "https://puckpedia.com/teams",
        "https://capwages.com/",
        "https://capwages.com/teams/ottawa_senators",
        "https://www.capfriendly.com/",
    ]
    rows = []
    with httpx.Client(follow_redirects=True, timeout=25, headers={"User-Agent": "Mozilla/5.0"}) as c:
        for u in urls:
            try:
                r = c.get(u)
                text = r.text or ""
                rows.append(
                    {
                        "url": u,
                        "status": r.status_code,
                        "cloudflare": ("just a moment" in text.lower()),
                        "has_next_data": "__NEXT_DATA__" in text,
                    }
                )
            except Exception as e:
                rows.append({"url": u, "error": f"{type(e).__name__}: {e}"})
    return {"probes": rows}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--snapshot", action="store_true")
    p.add_argument("--verify", action="store_true")
    p.add_argument("--all", action="store_true")
    args = p.parse_args()
    if not (args.snapshot or args.verify or args.all):
        args.all = True

    report: dict[str, Any] = {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if args.snapshot or args.all:
        report["snapshot"] = snapshot()
    if args.verify or args.all:
        report["puckpedia_cap_probes"] = probe_puckpedia()
        report["fortynine"] = verify_49ing()
        try:
            import asyncio

            report["instat"] = asyncio.run(verify_instat())
        except Exception as e:
            report["instat"] = {"ok": False, "error": str(e)}

    VAULT.mkdir(parents=True, exist_ok=True)
    out = VAULT / "durability_report.json"
    out.write_text(json.dumps(report, indent=2))
    # Mirror into FO research
    mirror = Path("/Users/emilyfehr8/CascadeProjects/nhl-front-office-research/outputs/durability_report.json")
    mirror.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2)[:4000])
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
