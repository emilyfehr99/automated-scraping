# InStat auth

Hudl InStat Metropole needs two JWTs (`authorization` + `x-auth-token`). The SPA
normally does **not** store a refresh token, but Hudl Auth0 **does** allow the
`refresh_token` grant on client `Mc6UWquyyY4Kqx3lOTEyCBDhveF92CqZ`.

## Durable path (API — no Chrome)

1. **One** successful remint that requests `offline_access` (Auth0 password ROPC
   or browser login with authorize rewrite) → captures `refresh_token`.
2. Persist / sync `INSTAT_REFRESH_TOKEN` (plus the JWT triad).
3. Forever after: `POST https://identity.hudl.com/oauth/token`
   `grant_type=refresh_token` → new JWTs. No Chrome. No constant harvest.

`ensure_auth` order:

1. env / headers cache JWTs → probe  
2. auth.json localStorage (chrome-free reuse)  
3. **Auth0 API** — `refresh_token`, then password ROPC  
4. cookie / CDP / profile  
5. opt-in browser login (also rewrites authorize for `offline_access`)

## Secrets (both repos)

| Secret | Role |
|--------|------|
| `INSTAT_REFRESH_TOKEN` | Durable Auth0 renewals (preferred) |
| `INSTAT_X_AUTH_TOKEN` | Metropole scout JWT |
| `INSTAT_AUTHORIZATION` | Auth0 Bearer JWT |
| `INSTAT_AUTH_JSON` | Warm Playwright jar (localStorage fallback) |
| `HUDL_USERNAME` / `HUDL_PASSWORD` | One-shot ROPC / browser remint when refresh missing |

```bash
GH_TOKEN=$(gh auth token) python3 tools/sync_instat_secrets.py
# syncs JWTs + jar + refresh_token (when present) to hub + automated-scraping
```

## Soft-fail contract

| Job | InStat dead? |
|-----|----------------|
| `update-goalie-hub` / warehouse | Soft — continue on cache/mirror |
| `refresh-instat-auth` | Hard `HARVEST_REQUIRED` only if remint **and** secret JWTs fail |

## If refresh_token missing

Fix `HUDL_PASSWORD` (ROPC returns `Wrong email or password` today) **or** bridge:

```bash
python3 instat_token_bridge.py
# or: python3 instat_import_headers.py --from-clipboard --verify
```

Then remint once with `INSTAT_DEDICATED_ACCOUNT=1` so authorize rewrite can
persist `offline_access` refresh_token for API renewals.
