# InStat auth (no refresh_token)

Hudl Auth0 SPA does not give us a usable `refresh_token` path. Durable access is:

1. **Keep a logged-in Chrome** (CDP) → harvest JWTs on a timer  
2. **`token` cookie → `POST /users/token_auth {tk}`** when that cookie is warm  
3. Sync the JWT triad to GitHub secrets so CI **reuses** tokens (does not remint)

## Do this once (local)

```bash
bash instat_chrome_debug.sh          # opens Chrome; log into InStat once
python3 instat_keepalive.py --install-launchagent --every-hours 3
python3 instat_keepalive.py --once   # harvest now + sync secrets if GH_TOKEN set
```

When SSO eventually dies (days later), log into that same Chrome window again — you are **not** minting JWTs constantly; keepalive only copies live headers into secrets.

Backup harvest (any already-open InStat tab):

```bash
python3 instat_token_bridge.py
# or: python3 instat_import_headers.py --from-clipboard --verify
```

## `ensure_auth` order

1. env / cache JWTs → probe (reuse if still live — **no remint**)  
2. auth.json localStorage  
3. **`/users/token_auth` with opaque `token` cookie** (SPA’s own cookie remint)  
4. optional Auth0 password ROPC (dedicated bot only)  
5. cookie nav / CDP / profile  
6. password browser login only if explicitly allowed  

Refresh-token grant is **off** unless `INSTAT_ALLOW_REFRESH_TOKEN=1`.

## Secrets (both repos)

| Secret | Role |
|--------|------|
| `INSTAT_X_AUTH_TOKEN` | Metropole scout JWT |
| `INSTAT_AUTHORIZATION` | Auth0 Bearer JWT |
| `INSTAT_AUTH_JSON` | Warm jar (`token` cookie + localStorage) |

```bash
GH_TOKEN=$(gh auth token) python3 ../nhl-goalie-hub/tools/sync_instat_secrets.py
```

## CI contract

Data jobs soft-fail InStat and continue on cache. Prefer probing existing secrets
before `--force-remint`. Local keepalive is the control plane that keeps secrets warm.
