# InStat auth

Hudl InStat has **no** Auth0 `refresh_token` / `offline_access`. Live access is
always two JWTs (`authorization` + `x-auth-token`) against the Metropole shim.

## Single source of truth

GitHub Actions secrets triad (must stay warm on **both** repos):

| Secret | Role |
|--------|------|
| `INSTAT_X_AUTH_TOKEN` | Metropole `x-auth-token` JWT |
| `INSTAT_AUTHORIZATION` | `Bearer` / Auth0 access JWT |
| `INSTAT_AUTH_JSON` | base64 Playwright `auth.json` (chrome-free localStorage mint) |

Repos:

- `emilyfehr99/nhl-goalie-hub`
- `emilyfehr99/automated-scraping`

Any successful remint/harvest **must** sync both via:

```bash
GH_TOKEN=$(gh auth token) python3 tools/sync_instat_secrets.py
# defaults --also-repo emilyfehr99/automated-scraping
```

Optional password remint: `HUDL_USERNAME` / `HUDL_PASSWORD` (dedicated bot only).

## Soft-fail contract

| Job | InStat dead? |
|-----|----------------|
| `update-goalie-hub` | Soft — PBP/git continues on cache |
| `daily-metrics-warehouse` | Soft — LLD mirror/cache continues |
| `player-cards-build` auth | Soft remint → secret JWT fallback; hard only if both dead |
| `refresh-instat-auth` | Control plane — hard `HARVEST_REQUIRED` only if remint **and** secret JWTs fail probe |

## Preferred paths (no password / no Chrome)

When `HUDL_PASSWORD` is wrong/rotated, **do not** fight Auth0 ROPC.

| Path | Command |
|------|---------|
| Token bridge (best) | `python3 instat_token_bridge.py` → bookmarklet on InStat |
| DevTools paste | `python3 instat_import_headers.py --from-clipboard --verify` |
| Warm jar (no Chrome) | `ensure_auth` → `refresh_from_auth_json_localstorage` via `INSTAT_AUTH_JSON` |
| CDP (optional) | `bash instat_chrome_debug.sh` then `ensure_auth` with `INSTAT_CDP_URL` |

Then sync both repos (command above).

## Cascade (`ensure_auth`)

1. env / headers cache / `.bak` JWTs → probe  
2. **auth.json localStorage mint (no Chrome)**  
3. auth.json cookie navigation  
4. live CDP  
5. persistent profile  
6. password login only if `ALLOW_INSTAT_LOGIN=1` or `INSTAT_DEDICATED_ACCOUNT=1`

## Keepalive

```bash
python3 instat_keepalive.py --install-launchagent --every-hours 3
python3 instat_keepalive.py --once --force
```

When `INSTAT_SECRET_SYNC_TOKEN` / `GH_TOKEN` is set (env or `.instat_keepalive.env`),
keepalive also syncs the secrets triad to both repos and snapshots `durable_vault/`.

## HARVEST_REQUIRED

If CI prints `HARVEST_REQUIRED`: jars + password remint are dead. One human InStat
session → bridge/import → `sync_instat_secrets.py` → all consumers heal on next run.

## Shared scout accounts

Password remint kicks other sessions. Prefer bridge/import/jar for shared logins;
keep a bot-only Hudl user for `INSTAT_DEDICATED_ACCOUNT=1`.
