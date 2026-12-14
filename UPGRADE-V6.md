# CreatorVault AI V6 — Category review and backup protection

## Upgrade from V5 (Windows)
1. Stop the old server with Ctrl+C. Make an independent copy of its complete `data` directory, including any database sidecar files. Do not copy a live database as a normal file.
2. Extract this ZIP into a new folder. Copy the saved `data` directory into the new `CreatorVault-AI` folder. Do not overwrite the old installation. If you used `CREATORVAULT_DATA`, point to the intended copied data location instead.
3. Double-click `START-WINDOWS.bat`. Enter the full Google credentials JSON path without quotes if you use sync. For a local test without sync press Enter. Open http://127.0.0.1:8000. Existing owner login continues to work.
4. Run a manual database backup from the new owner-only Database backups page. Verify your profile count, team accounts and sync settings. Use test copies of Google Sheets before enabling writes to real data.

## Category review
- Explicit categories continue to use V4 normalization and multiple tags. On imports with missing or placeholder categories, V6 recognizes additional phrases in notes, descriptive extra columns (Content themes, Content niche, Creator bio, etc.), and the source tab. Known tags are combined; profiles without evidence remain Uncategorized. Existing records are not silently reclassified during upgrade.
- Go to Category review > Needs category or All creators. The evidence shows which source field and terms matched. Type a category or several separated by semicolons, then Apply category. Only owner, admin and editor may use this page. A stale category edit returns a conflict; refresh and review.
- Suggestions are deterministic keyword matching, not a trained AI model, probability score or verified social media analysis. Ambiguous language or a misleading tab title can produce wrong tags. Explicit categories and manual review are important. One-way update sync can override a reviewed category; two-way may write changes into its mapped category column or report conflicts. No live Instagram/YouTube scraping or external AI calls.
- Try `samples/category-review-demo.csv` in Import data. It contains fictional creators, including one with no descriptive information.

## Automatic local database backups
The server checks once per minute after an owner exists. It creates the first local snapshot, then another every 24 hours by default. It retains the latest 14 managed V6 snapshots. Manual snapshots count toward retention. The owner can create an immediate snapshot and view timestamps and sizes. SQLite's backup API copies the consistent database including committed WAL data; the resulting database is quick-checked before atomic publication. The backup includes private records, accounts, session/invitation state, campaigns, history, and sync settings; not the external Google key, software, or original Google spreadsheets.

Default directory: `data/backups`. Optional PowerShell settings before starting the server:
```powershell
$env:CREATORVAULT_BACKUP_HOURS="24"
$env:CREATORVAULT_BACKUP_KEEP="14"
$env:CREATORVAULT_BACKUP_DIR="D:\CreatorVaultPrivateBackups"
```
Intervals 1–168 hours, retention 2–90 files. Use a dedicated private directory for this database only. Keep adequate free disk space. The scheduler needs a running server. Local snapshots do not protect against disk failure, theft or ransomware; separately copy encrypted snapshots to a private offsite destination. Do not publish the backups or put them in a web-served folder. The owner dashboard does not expose backup downloads.

## Restore safely
Stop the application and any other database users. Save the current entire data folder separately. Copy your selected snapshot to a **new test data folder** as `creators.db` (do not copy stale `-wal` or `-shm` sidecars). Before startup, revoke restored sessions/invites and pause all sync sources in that restored database using Python from the project directory (replace the path with the copied DB):
```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect(r'C:\RestoreTest\creators.db'); c.execute('DELETE FROM sessions'); c.execute('DELETE FROM invites'); c.execute('UPDATE sheet_sources SET enabled=0, requested=0, running=0'); c.commit(); c.close()"
$env:CREATORVAULT_DATA="C:\RestoreTest"
```
Start locally and verify owner login, counts and recent records. Reconcile sync baselines against the current Google Sheets before re-enabling any sources. An old snapshot can cause stale data/conflicts. Do not overwrite production until the restore has been validated. No automated offsite storage or restore button is provided.

## Known limitations
- Existing V5 two-way synchronization constraints remain (stable IDs, one writable source per creator, no automatic deletion, avoid sorting/editing the sheet while a sync writes, initial nonblank sheet values win).
- Real Google credentials and real browser/mobile tests are not included; test locally with a copied workbook. No public deployment, SMTP service or advanced external AI model included.
