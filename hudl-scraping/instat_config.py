"""Single config source for InStat API clients."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

HUDL_ROOT = Path(__file__).resolve().parent
DEFAULT_CLARKSON_CONFIG = HUDL_ROOT.parent.parent / "clarkson-analytics" / "data" / "clarkson_config.json"
HEADERS_CACHE = Path(
    os.getenv("INSTAT_HEADERS_CACHE")
    or (Path.home() / ".cache" / "player-cards" / "instat_headers_cache.json")
)


def load_team_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load team/season paths from clarkson_config.json or INSTAT_CONFIG env."""
    path = Path(config_path or os.getenv("INSTAT_CONFIG", DEFAULT_CLARKSON_CONFIG))
    cfg: dict[str, Any] = {}
    if path.is_file():
        cfg = json.loads(path.read_text(encoding="utf-8"))
    instat = cfg.get("instat") or {}
    pbp_dir = cfg.get("pbp_dir") or str(HUDL_ROOT.parent.parent / "clarkson-analytics" / "data" / "pbp")
    return {
        "config_path": str(path),
        "team_id": int(instat.get("team_id") or os.getenv("INSTAT_TEAM_ID") or 25195),
        "season_id": int(instat.get("season_id") or cfg.get("season_id") or os.getenv("INSTAT_SEASON_ID") or 36),
        "tournament_id": int(instat.get("league_tournament_id") or os.getenv("INSTAT_TOURNAMENT_ID") or 3202),
        "focus_team": cfg.get("focus_team") or "Clarkson Golden Knights",
        "pbp_dir": Path(pbp_dir).expanduser(),
        "auth_file": Path(instat.get("auth_file") or HUDL_ROOT / "auth.json"),
        "output_dir": Path(pbp_dir).expanduser(),
        "data_dir": path.parent if path.is_file() else HUDL_ROOT.parent.parent / "clarkson-analytics" / "data",
    }


def apply_to_instat_module(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Push config into instat_api module-level constants."""
    import instat_api

    c = cfg or load_team_config()
    # Clarkson default: dedicated account auto-remints JWTs.
    # Opt out only if clarkson_config sets dedicated_account=false.
    try:
        raw_path = Path(c.get("config_path") or DEFAULT_CLARKSON_CONFIG)
        raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.is_file() else {}
        dedicated = bool((raw.get("instat") or {}).get("dedicated_account", True))
    except Exception:
        dedicated = True
    if dedicated:
        os.environ["INSTAT_DEDICATED_ACCOUNT"] = "1"
        os.environ["DISABLE_AUTO_LOGIN"] = "0"
        os.environ.pop("INSTAT_NEVER_LOGIN", None)
    elif os.getenv("DISABLE_AUTO_LOGIN") is None:
        os.environ["DISABLE_AUTO_LOGIN"] = "1"

    instat_api.TEAM_ID = c["team_id"]
    instat_api.SEASON_ID = c["season_id"]
    instat_api.OUTPUT_DIR = str(c["output_dir"])
    if c["auth_file"].is_file():
        instat_api.AUTH_FILE = str(c["auth_file"])
    return c
