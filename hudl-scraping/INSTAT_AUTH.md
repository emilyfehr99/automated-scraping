# InStat auth — unattended CDP auto-login

No refresh_token. No manual JWT harvest. With working `HUDL_USERNAME` /
`HUDL_PASSWORD`, keepalive starts debug Chrome over CDP and logs in for you.

## Local (set and forget)

```bash
# credentials in hudl_credentials.py and/or env / GH secrets
python3 instat_keepalive.py --install-launchagent --every-hours 3
python3 instat_keepalive.py --once
```

What `--once` does:

1. Reuse live JWTs if Metropole still accepts them  
2. Else `token` cookie → `/users/token_auth`  
3. Else start/attach CDP Chrome → **auto-fill Auth0 login with HUDL_***  
4. Persist `auth.json` + headers cache → sync GH secrets when `GH_TOKEN` set  

CI then **reuses** those secrets (probe first; remint only if dead).

## Required secrets (both repos)

| Secret | Role |
|--------|------|
| `HUDL_USERNAME` / `HUDL_PASSWORD` | Unattended Auth0 login (must be current) |
| `INSTAT_X_AUTH_TOKEN` / `INSTAT_AUTHORIZATION` | Warm JWTs for CI |
| `INSTAT_AUTH_JSON` | Warm jar |

If Auth0 returns “Wrong email or password”, update the password in
`hudl_credentials.py` **and** both repos’ GH secrets — automation cannot mint
with a stale password.
