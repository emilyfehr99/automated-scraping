# InStat auth

Hudl InStat has **no** Auth0 `refresh_token` / `offline_access`. Live access is
always two JWTs (`authorization` + `x-auth-token`) against the Metropole shim.

## Preferred paths (no password)

When `HUDL_PASSWORD` is wrong/rotated, **do not** fight Auth0 ROPC. Mint JWTs
from an already-logged-in human session, then sync secrets.

| Path | Command |
|------|---------|
| Token bridge (best) | `python3 instat_token_bridge.py` → click bookmarklet on InStat |
| DevTools paste | `python3 instat_import_headers.py --from-clipboard --verify` |
| CDP Chrome | `bash instat_chrome_debug.sh` then `ensure_auth` with `INSTAT_CDP_URL` |

Warm jar reuse (**no Chrome**): `ensure_auth` reads `auth0_token` /
`id_token` straight out of `auth.json` localStorage
(`refresh_from_auth_json_localstorage`). CI restores that jar via
`INSTAT_AUTH_JSON`.

Push into GitHub:

```bash
# after bridge/import writes ~/.cache/player-cards/instat_headers_cache.json
cd ../nhl-goalie-hub   # or copy cache into instat_auth_session/
GH_TOKEN=$(gh auth token) python3 tools/sync_instat_secrets.py \
  --also-repo emilyfehr99/automated-scraping
```

## Dedicated-account password remint (last resort)

```bash
INSTAT_DEDICATED_ACCOUNT=1
# HUDL_USERNAME / HUDL_PASSWORD or hudl_credentials.py
```

`ensure_auth` cascade: env/cache JWTs → **auth.json localStorage (no Chrome)**
→ cookie navigation → CDP → persistent profile → password login (opt-in).

Keepalive (when password or CDP session is healthy):

```bash
python3 instat_keepalive.py --install-launchagent --every-hours 3
python3 instat_keepalive.py --once --force
```

## Shared scout accounts

Password remint kicks other sessions. Prefer bridge/import/CDP for shared
logins; keep a bot-only Hudl user if you rely on `INSTAT_DEDICATED_ACCOUNT=1`.
