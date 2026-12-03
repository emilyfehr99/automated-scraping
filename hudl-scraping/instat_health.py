#!/usr/bin/env python3
"""Probe InStat API health: auth, matches list, gear cache, one PBP-related call."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

HUDL_ROOT = Path(__file__).resolve().parent
if str(HUDL_ROOT) not in sys.path:
    sys.path.insert(0, str(HUDL_ROOT))

# Shared account safety
if os.getenv("DISABLE_AUTO_LOGIN") is None:
    os.environ["DISABLE_AUTO_LOGIN"] = "1"


async def run_health(config: str | None = None) -> dict:
    from instat_config import apply_to_instat_module, load_team_config, HEADERS_CACHE
    from instat_api import InStatAPI, DATA_URL

    cfg = load_team_config(config)
    apply_to_instat_module(cfg)
    report: dict = {
        "ok": False,
        "team_id": cfg["team_id"],
        "season_id": cfg["season_id"],
        "headers_cache": str(HEADERS_CACHE),
        "headers_cache_age_hours": None,
        "checks": {},
    }

    if HEADERS_CACHE.is_file():
        age_h = (time.time() - HEADERS_CACHE.stat().st_mtime) / 3600
        report["headers_cache_age_hours"] = round(age_h, 1)

    api = InStatAPI()
    t0 = time.perf_counter()
    try:
        authed = await api.init_session(None)
        report["checks"]["auth_probe"] = {"ok": authed, "ms": round((time.perf_counter() - t0) * 1000)}
        if not authed:
            report["error"] = (
                "Auth failed. Refresh headers without kicking others:\n"
                "  python3 instat_import_headers.py --from-clipboard"
            )
            return report

        t1 = time.perf_counter()
        matches = await api.get_matches_list()
        ids = api._extract_match_ids(matches)
        report["checks"]["matches_list"] = {
            "ok": bool(ids),
            "count": len(ids),
            "ms": round((time.perf_counter() - t1) * 1000),
            "sample": ids[:3],
        }

        t2 = time.perf_counter()
        gear = await api.get_gear(15)
        gear2 = await api.get_gear(15)  # should hit instance cache
        report["checks"]["gear"] = {
            "ok": bool(gear),
            "blocks": len(gear or []),
            "cache_reuse_ok": gear is gear2 or gear == gear2,
            "ms": round((time.perf_counter() - t2) * 1000),
        }

        t3 = time.perf_counter()
        metrics = await api._pbp_metric_ids()
        metrics2 = await api._pbp_metric_ids()
        report["checks"]["pbp_metrics"] = {
            "ok": len(metrics) > 20,
            "count": len(metrics),
            "cached": metrics is metrics2,
            "ms": round((time.perf_counter() - t3) * 1000),
        }

        if ids:
            t4 = time.perf_counter()
            info = await api.get_match_info(ids[0])
            report["checks"]["match_info"] = {
                "ok": bool(info),
                "match_id": ids[0],
                "ms": round((time.perf_counter() - t4) * 1000),
            }

        report["checks"]["http_client"] = {"ok": api._http_client is not None}
        report["checks"]["data_url"] = DATA_URL
        report["ok"] = all(
            c.get("ok", True) for k, c in report["checks"].items() if isinstance(c, dict) and "ok" in c
        )
        report["total_ms"] = round((time.perf_counter() - t0) * 1000)
        return report
    finally:
        await api.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="InStat API health check")
    parser.add_argument("--config", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = asyncio.run(run_health(args.config))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "OK" if report.get("ok") else "FAIL"
        print(f"InStat API health: {status}")
        age = report.get("headers_cache_age_hours")
        if age is not None:
            print(f"  headers cache age: {age}h")
        for name, check in (report.get("checks") or {}).items():
            if isinstance(check, dict) and "ok" in check:
                mark = "✓" if check["ok"] else "✗"
                extra = {k: v for k, v in check.items() if k != "ok"}
                print(f"  {mark} {name}: {extra}")
            else:
                print(f"  · {name}: {check}")
        if report.get("error"):
            print(report["error"])
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
