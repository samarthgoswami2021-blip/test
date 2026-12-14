# CreatorVault AI — V7 consolidated release

**Start with [START-HERE.md](START-HERE.md)** for complete installation and upgrade instructions. See [DEPLOYMENT.md](DEPLOYMENT.md), [CLIENT-TEST-CHECKLIST.md](CLIENT-TEST-CHECKLIST.md) and [TEST-RESULTS.md](TEST-RESULTS.md). The original V6 guide follows below.

# CreatorVault AI V5 — Two-way synchronization pilot

**Start here: UPGRADE-V5.md.** On Windows run `START-WINDOWS.bat`. Existing read-only modes remain available; only explicitly selected two-way sources can write. The following V4 and earlier notes describe earlier features.

# CreatorVault AI v4 — Master Cupboard

Start with **UPGRADE-V4.md** for new features and installation. The original v3 setup and sync documentation below remains applicable.

**New:** persisted automatic read-only Google Sheets sync, configurable intervals, manual run, pause/resume, last 30 run history, bulk editing and profile comparison. See `UPGRADE-V3.md` and `GOOGLE-SHEETS.md`.

# CreatorVault AI — Team Edition v2

A private, responsive influencer directory for a small internal team. Import existing spreadsheet data once, then maintain the directory in the app. This is a local pilot, **not a deployed production service**. No external accounts or API keys are required for local testing. For upgrades see UPGRADE-V2.md. Optional Google Sheets import setup: GOOGLE-SHEETS.md.

## Windows / VS Code installation

Install Python 3.11 or 3.12 from python.org (check Add Python to PATH). Open the extracted CreatorVault-AI folder in VS Code; the terminal must show the folder containing `main.py` and `requirements.txt`. In PowerShell:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

If `python` is unavailable, run `py --list`, install a compatible version, or use the installed version with `py -3.12 -m venv .venv` (only if 3.12 is actually installed). Using the venv executable directly avoids PowerShell activation-policy problems. Open http://127.0.0.1:8000. If port 8000 is already occupied, use `--port 8001` and open that port.

On first startup, read the one-time owner setup key from `data/setup-key.txt` (in a separate VS Code tab; do not share it). Enter it, your name, email and a password of at least 10 characters. The setup key file is removed after successful setup. No default password or public registration exists.

## Try the software

1. Import data → choose `samples/demo-influencers.csv` → Import records. All rows are fictional and social links use fictional handles; they are not verified real profiles. Do not contact them.
2. Overview → try `Fashion influencers in Delhi with more than 50K followers` in Smart search. Review the filters it produces. Normal search, exact category/location and audience/budget filters are also available.
3. Add influencer, View, Edit profile, favorite, archive/restore (admin). Use table or card view. Categories are created by entering their name on a profile.
4. Team access → enter email, choose a role, create invitation, copy the private link and send it to that employee yourself. Links are single-use, expire after 48 hours and require the matching email. The link itself is a secret bearer credential; this version does not independently verify mailbox ownership or send emails. On localhost test using another browser/incognito window on the same computer. Disabled users lose their sessions. Owners can assign admin roles; admins can manage editors and viewers, but not other admins/owners.
5. Settings → change your password or sign out. Export CSV as owner/admin to open in Excel.

## Import rules and limits

- XLSX (visible sheets) and UTF-8 CSV, headers on first row, 25 MiB input, 150,000 rows per import, up to 200 columns. Workbook expansion cap 250 MiB. If large, split into chunks.
- Recognizes Name / Influencer Name / Creator Name, Instagram Link / Instagram Handle, YouTube Link / YouTube Channel, Category / Niche, City / Location, Followers, Subscribers, Email, Phone, Price, Notes, and several common aliases. Unknown columns preserved as searchable extra text shown on View (not editable in v1; CSV exports them as JSON). Name or valid profile URL required. Phone numbers should be text to preserve leading zeros. Numeric cells with K/L/lakh/M/crore suffixes supported. Blank metrics remain unknown, not zero.
- Social links are normalized. Exact matching normalized Instagram or YouTube URLs are skipped by default. V2 adds explicit update mode (nonblank incoming values overwrite matched fields), plus a rollback-only preview. Conflicting and archived profiles are skipped. Duplicate name-only records may remain. YouTube channel IDs and handles pointing to the same channel are not resolved to each other. Conflicting rows require manual review. Import summary includes first 100 rejected/skipped row details. Existing data remains untouched on workbook-level import failure.
- Formula cells use saved cached values. Hyperlink-only text without actual URLs may need preprocessing. Before full migration, test a sample, reconcile counts, check errors and compare source and destination. Keep the original spreadsheet archived. Manual import is not synchronization. V3 adds optional scheduled read-only Google Sheets polling; see GOOGLE-SHEETS.md. No two-way sync.
- Smart search is rule-based English keyword/filter parsing, not a trained AI or LLM. It recognizes available categories, cities, platform, several follower/subscriber thresholds and explicit currency budgets. Complex or Hindi/Hinglish sentences may need manual filters. It never invents profile metrics or fetches live Instagram/YouTube data. Audience filtering uses IG followers on IG view, YT subscribers on YT view, otherwise the larger recorded metric.

## Data and backup

The database is `data/creators.db` (SQLite). It stores profile information, social links, credentials as salted password hashes, sessions, invitations, favorites, and activity. It does not download photos/videos. Configure `CREATORVAULT_DATA` to an absolute persistent data directory if needed. Never put the database or backup in a public static directory. Run:

```powershell
.\.venv\Scripts\python.exe backup.py "C:\CreatorVaultBackups"
```

This uses SQLite's backup API for a consistent snapshot. Schedule and copy backups to encrypted, access-restricted separate storage. Verify recovery using a separate test directory; never overwrite the running database. For a restore, stop the server, preserve existing data, copy a verified backup to an empty directory as `creators.db`, then set CREATORVAULT_DATA to that directory and restart. Backups include private account and profile data.

## Production checklist (not yet completed)

- Deploy to a client-owned Linux server with persistent disk, HTTPS reverse proxy, a client-owned domain, a process manager and restricted firewall. Do not expose Uvicorn directly. Configure `CREATORVAULT_SECURE_COOKIE=1` with HTTPS only and a persistent `CREATORVAULT_DATA`. Start with one worker; the local login rate limiter is in-process. Configure request body size and time limits, proxy access logs (redact invitation URLs), external rate limiting, permissions, monitoring and automatic offsite encrypted backups. Test restore, simultaneous edits/imports, load and browser compatibility. Review privacy and retention, security and dependencies before commercial handoff.
- Create owner account through the protected one-time key. Do not send client developer credentials or setup secrets in chat. Store secrets and restrict host access. Plan owner password recovery and employee email verification/SMTP before final handoff if required; password change is provided, email-based reset is not.
- The responsive interface supports desktop and mobile layouts. PWA manifest and network-only service worker are included; install behavior depends on browser and HTTPS. No private data is cached offline. Mobile access on different networks requires deployment; localhost on another phone is not your computer.
- SQLite chosen for simple 3–4 user pilot, not PostgreSQL; migrate to PostgreSQL if concurrency, audit or scaling needs require it. 50,000 synthetic rows were tested locally, not the actual client data. Automatic offsite backups, AI model, automatic email delivery, and a full custom-columns editor remain future upgrades. V3 includes periodic one-way Google Sheets sync, campaign shortlists, limited bulk editing and profile comparison.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q -s
```

Tests use a temporary database, not actual client data. API integration test verifies setup, protected access, profile CRUD, spreadsheet multi-tab import, duplicates, search, favorite, archive, export permission, one-time invite and disabled session, plus 50,000 synthetic CSV rows. JavaScript syntax was checked. V2 additionally tests preview, update and campaign workflows and mocks the Google download. Actual Google API and end-to-end browser/mobile testing remain pending.

## Version 6
See UPGRADE-V6.md for the category review workflow, local automatic backups and Windows upgrade/restore steps. Existing V5 Google Sheets setup remains unchanged.
