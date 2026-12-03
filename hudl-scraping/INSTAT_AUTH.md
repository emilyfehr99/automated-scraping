# InStat auth — fully automated heal

No manual login. No JWT paste. No refresh_token.

## What works unattended

`instat_auto_heal.py`:

1. Auth0 `change_password` for `HUDL_USERNAME`  
2. IMAP-read reset mail (`GMAIL_USER` + `GMAIL_APP_PASSWORD`)  
3. Headless set new password → login → persist jar/JWTs → optional GH sync  

```bash
# GMAIL_* in CascadeProjects/.env ; HUDL_* must be the InStat scout login
INSTAT_AUTO_HEAL_SYNC=1 python3 instat_auto_heal.py
python3 instat_keepalive.py --once
```

**Hard requirement:** `GMAIL_USER` mailbox must receive mail for the **InStat scout**
Hudl user. A fan.hudl.com account can be healed but cannot mint Metropole JWTs.

## Keepalive (after heal)

```bash
python3 instat_keepalive.py --install-launchagent --every-hours 3
```

CDP auto-login with healed `HUDL_*` — no human.

## CI

Probe warm secrets first; remint only when dead. Soft-fail data jobs on InStat.
