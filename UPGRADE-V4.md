# CreatorVault AI v4 — Master Cupboard

This release continues the original Python FastAPI + SQLite + HTML/CSS/JavaScript architecture. No Netlify/Supabase migration is required.

## Upgrade safely
1. Stop the old server (Ctrl+C). Run `python backup.py` in the old project, or copy its entire `data` directory while the server is stopped. Keep the old version and backup separately.
2. Extract v4 into a new folder. Copy the old `data` directory into the new `CreatorVault-AI` directory. Do not overwrite the backup. Existing custom `CREATORVAULT_DATA` settings may point elsewhere; make a separate copy before starting v4.
3. Open the new folder in VS Code and run these PowerShell commands:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-sheets.txt
$env:CREATORVAULT_GOOGLE_CREDENTIALS = "C:\PrivateKeys\creatorvault-service-account.json"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

The credentials variable is only required for Google Sheets; change the path to your own key. Open http://127.0.0.1:8000. Existing accounts and source settings are preserved. On first startup v4 adds tables, standardizes existing categories, and records existing known prices as migration baselines. Existing original category labels are retained in extra fields when changed. Keep a v3 backup if you need to roll back.

## Main workflow
- Overview → Master Cupboard → select a category to filter creators. A creator may appear in several categories; counts can overlap. Categories with no profiles are not shown. Unknown or unsupported explicit categories can remain custom categories. Missing categories are inferred only from recognizable keywords in notes or tab names; otherwise they appear under Uncategorized. Edit a profile to correct the category. Separate multiple tags with semicolons.
- Google Sheets Sync → Discover workbook tabs → paste authorized workbook URL → Find tabs → select visible creator-data tabs → connect. You can enable automatic sync now or leave sources paused and test with Sync now before enabling. New rows are included in each connected range; rediscover to add new tabs. Existing tab connections are skipped. Up to 50 connected ranges, 200 columns and 150,000 rows per import; use narrower tabs/ranges if response exceeds 25 MiB. The selected range uses the existing tab's column count (up to 200); expand the configured range if new columns are added. Private workbooks still require sharing with the service account (see GOOGLE-SHEETS.md).
- Use update mode if the Google Sheet should update existing profiles; add-only mode preserves app edits. Identical social URLs identify duplicates; unmatched/ambiguous social IDs require review. No live social media lookups. Conflicting links are not automatically merged. A profile can be tagged with multiple categories; conflicting category/price values across sources still require an authoritative source and manual review. Repeated imports from conflicting sources may change the displayed current values.
- View profile → Recorded price history and Original source details. New price values are observed at import/edit time, not necessarily the original quotation date. Existing date columns are retained as extra source values. Old historical changes not present in the data cannot be reconstructed. The source snapshot contains the latest accepted row's recognized fields and extra nonblank values per source/tab, not a full historical copy of a workbook. Google hyperlink-only display text and nonstandard column names/values may need mapping before import. Source records existing before v4 need re-import to populate snapshots.
- Automatic sync remains **one-way Google Sheets → CreatorVault**. App-to-sheet writeback, conflict resolution and cross-sheet authoritative routing are not implemented; Google credentials remain read-only. Missing rows are never automatically deleted from the app. Use the original workbook as backup.
- Browser/mobile workflow and live Google credentials must be tested on the client's real workbook before deployment. Tests use mocks, not a live Google connection. This is a development version; deploy with HTTPS, secure cookies, scheduled backups and a production security review.

## Tests
Install `requirements-dev.txt`, then run `python -m pytest -q`. The existing v1–v3 test suites and two v4 tests cover imports, permissions, large sync, category filtering, price history, source snapshots and mocked workbook tab discovery. JavaScript syntax checked separately with `node --check static/app.js`.
