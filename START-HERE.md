# CreatorVault AI — consolidated release (V7)

This is the complete V6 application plus V7 features, not a patch. Keep Python FastAPI + SQLite and the responsive HTML/CSS/JS interface. It is a release candidate for client acceptance testing, not a certified production deployment.

## 1. Run locally (Windows)
1. Stop the old server. Make a separate copy of its entire `data` directory while stopped. Extract this ZIP into a new folder, copy old `data` into the folder containing `main.py` if upgrading. Do not overwrite your only backup.
2. Install Python 3.11 or 3.12 (enable PATH), then double-click `START-WINDOWS.bat` in the extracted folder. Enter the actual Google JSON key path when asked, or press Enter to skip.
3. Open http://127.0.0.1:8000. If new installation, read `data/setup-key.txt` and create an owner account. If upgraded, sign in with your existing account. Never share the setup key.
4. Import `samples/master-cupboard-demo.csv`, review categories, search and open creator details. Try `samples/two-way-demo.csv` in a TEST Google Sheet. See GOOGLE-SHEETS.md for setup.

Manual PowerShell (run from the folder containing main.py):
```
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-sheets.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

## 2. Google Sheets
Follow GOOGLE-SHEETS.md and UPGRADE-V5.md. Use a client-approved service account and keep its private JSON outside source code. For read-only, share as Viewer. For two-way sync, share only approved TEST tabs as Editor and add a blank `CreatorVault ID` header in the connected range. One writable row per creator; duplicate source rows can be read-only. Connect via Google Sheets Sync, discover tabs or connect manually, Sync now while paused, review history, enable only when correct. Default 15-minute intervals, minimum 5 minutes. App-side additions must choose a destination source. No automatic deletion. Conflicts show values and row IDs in Sync review; pause source, verify the ID, make the chosen values match in both places, then run again. Google API does not provide atomic compare-and-set for these cell writes; avoid sorting or editing during a sync. Unsupported/custom fields are preserved in the app but not written back. Use a copy of all production sheets until acceptance tests pass.

## 3. V7 features
- Team Access: optional SMTP email delivery; secure single-use 48-hour link remains available if email fails. SMTP success only indicates the mail server accepted the message, not confirmed inbox delivery.
- Custom profile fields: add/edit/delete app-only fields in each profile; searchable via existing keyword search, shown in details and preserved in the CSV extra JSON. Imported raw columns remain intact in source history.
- Sync review: latest run issues, conflicting values and stable row ID, direct link to source sheet and creator editing. Manual reconciliation rather than risky auto-overwrite.
- Optional local AI search and category suggestions: no paid API required. Standard smart search and automatic keyword classification always work without an AI model.
- Backup download for owner, scheduled local backups and optional encrypted offsite backup script.
- Deployment examples, security settings, health endpoint, and client acceptance checklist.

## 4. Configure optional email and local AI
SMTP requires a provider and a real HTTPS public base URL. In a PowerShell terminal before starting the app, set `CV_PUBLIC_URL`, `CV_SMTP_HOST`, `CV_SMTP_PORT`, `CV_SMTP_TLS` (starttls or ssl), `CV_SMTP_FROM`, `CV_SMTP_USER`, and `CV_SMTP_PASSWORD` using `$env:NAME="value"`. Use an app password or SMTP credential issued by your mail provider. Keep secrets out of git, screenshots, ZIP files and chat. For local testing skip email and copy invitation links. For deployment use the supplied environment file template. No email is sent until an authorized admin requests it.

Optional model: install Ollama from https://ollama.com/ and pull a compatible downloaded local model (e.g. `ollama pull qwen2.5:3b` if your machine has enough RAM). Ensure Ollama is listening on 127.0.0.1:11434, set `$env:CV_OLLAMA_MODEL="qwen2.5:3b"` before launching CreatorVault. Local AI search proposes filters only; review them. Local AI category review sends only recognized descriptive fields and notes/bio to the local model, not all records, and requires human approval. Do not configure cloud-routed models. Keep the Ollama service private; additional RAM/CPU may be required. No model is bundled or required. In Docker the model endpoint is not available by default because localhost is inside the container; use native server installation for optional AI.

## 5. Mobile and laptop
Localhost runs on this PC only. For a trusted temporary LAN test, start with `--host 0.0.0.0` and open `http://PC-LAN-IP:8000` on a phone on the same Wi-Fi; configure the firewall for private network only. This is HTTP: use dummy data and do not expose port 8000 publicly. For real client use deploy an HTTPS server. A custom domain is optional when a host provides an HTTPS subdomain. Both devices use one URL and database. Use the browser's home-screen installation where supported (PWA needs HTTPS outside localhost).

## 6. Hosting, security and acceptance
See DEPLOYMENT.md. Real hosting, Google permission approval, SMTP credentials, offsite repository and live data cannot be supplied by source code alone. Do not deploy a SQLite database to an ephemeral filesystem or run multiple workers with this scheduler. Do not treat this build as security-audited. Before production, complete CLIENT-TEST-CHECKLIST.md.
