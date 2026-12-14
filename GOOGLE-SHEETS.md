> V5 adds optional two-way sync. Read UPGRADE-V5.md first for writable sources; the read-only instructions below still apply to skip/update modes.

# Google Sheets — automatic synchronization (v3)

## What sync does

CreatorVault is independent of Google Sheets. Optionally connect any authorized private workbook tab. A server-side scheduler reads each enabled source at the configured interval (5, 10, 15, 30, 60, 120, 360, 720 or 1440 minutes). It runs even with browsers closed, provided the server is running. Intervals are measured from the end of the previous run; jobs execute serially. Overdue enabled sources run after restart. The database persists source settings and the latest 30 runs per source. Failed runs retry at the next scheduled interval. Run a single Uvicorn worker and one app instance for this SQLite edition. Never run two instances against the same data directory.

The Google integration is read-only and one-way: Google Sheets → CreatorVault. No writes to Google; missing/deleted rows never automatically delete app data. New rows require a valid Instagram or YouTube link (name-only records are rejected in automatic sync to avoid duplicate inserts). A stable normalized profile URL is used as identity. If links change or an Instagram and YouTube link match different existing profiles, review manually. Channel IDs and handles are not automatically resolved to the same channel. Archived profiles are skipped. Identical matching records in update mode are skipped without rewriting them. Add-new mode never changes existing records. Update mode replaces supplied nonblank matching fields (including notes/extra fields), and leaves blank cells and missing fields alone. It can overwrite edits made inside the app. Keep connected source ranges nonoverlapping and designate one authoritative source per profile. No live social-media metrics are fetched.

## 1. Configure a private Google Cloud service account

1. Open https://console.cloud.google.com/ and create/select a client-owned project.
2. APIs & Services → Library → Google Sheets API → Enable.
3. IAM & Admin → Service Accounts → Create service account. No project-wide Editor role or domain-wide delegation is required. For a local test, create a JSON key only if the organization's policy permits it. Prefer managed credentials for a production redesign. Save the key outside the repository, database and static directories, e.g. `C:\PrivateKeys\creatorvault-service-account.json`.
4. Copy the service account's email (ends in `iam.gserviceaccount.com`). Open each approved Google spreadsheet → Share → add that email as **Viewer**. Do not make any spreadsheet public. If external sharing or key creation is blocked, consult the client's Workspace/Cloud administrator.
5. Official setup: https://docs.cloud.google.com/iam/docs/keys-create-delete and https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/get. Never paste your JSON key into chat, frontend code or a public repo. Restrict access to the file and rotate/revoke leaked credentials.

## 2. Install and start on Windows

Open PowerShell in the extracted CreatorVault-AI folder, stop the old server and back up data first.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-sheets.txt
$env:CREATORVAULT_GOOGLE_CREDENTIALS = "C:\PrivateKeys\creatorvault-service-account.json"
Test-Path $env:CREATORVAULT_GOOGLE_CREDENTIALS
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

Change the path to your real JSON file. Test-Path should show True. Environment variables are session-scoped; set the path again on each new terminal or configure it in the production service environment. The application can start without Google credentials, but sync will be unavailable. A configured path alone does not prove connectivity. Use an HTTPS deployment for client access.

## 3. Connect and test a source

- Sign in as owner/admin → Google Sheets Sync.
- Enter a name, spreadsheet URL/ID, range such as `Sheet1!A1:Z` or `'Influencer Data'!A1:Z`, and interval (default 15 minutes).
- The first row must contain headers. Include all relevant columns; use `A1:AZ` for more columns. Do not use a fixed ending row for automatic sync; open-ended ranges include newly appended rows. Select Add and update if the sheet should update existing records, or Add new only if app edits should win.
- Select Connect source. It starts paused. Optional: use Manual import / preview to check recognized headers and rows before first real import. Use Sync now for an actual test; refresh status and review history, then select Enable. Confirm update-mode behavior before using live client data. Repeat for each spreadsheet/tab. Maximum 50 saved ranges.
- Try a new test row with a unique social link and modify a nonblank metric in an existing row. After the next run, refresh the directory and verify both. Pause disables scheduled runs; Sync now still works. Disconnect removes sync configuration/history, not imported profiles. Settings allows interval/mode changes. History retains 30 runs per source.

## 4. Limits, errors and operations

- Current implementation fetches one configured open-ended range per API call and scans it in full. It is not a webhook or incremental delta sync. The response limit is 25 MiB, 150,000 rows and 200 columns. For oversized data, use separate tabs with headers and separate sources. For very large datasets, implement paged API reads before production. Google recommends modest payloads and applies per-minute quotas: https://developers.google.com/workspace/sheets/api/limits. Start at 15–30 minutes for a 50k-record workspace and measure actual network/DB load.
- Invalid rows and duplicate/conflict notices are reported (first 100 examples); successful rows are still imported. A Google request or workbook-wide failure does not delete existing data. Refresh the dashboard to view queued/running/result status. Check the credentials file, API enablement, exact tab name, permissions, quota and network if sync fails. Scheduled retries occur at the selected interval, not immediately.
- Imported link columns must contain actual URL/handle values; hyperlink-only display text may need preprocessing. Unknown spreadsheet columns are preserved as extra fields. Verify actual column mapping with a sample before full migration. Keep a backup and the original workbook.
- Tests mock Google downloads; live Google credentials, real API quotas/response sizes, real mobile/desktop browser workflows and deployment are not verified here. V3 retains the rule-based search helper, not a generative AI service. Configure scheduled offsite backups and do a security review before commercial delivery.
