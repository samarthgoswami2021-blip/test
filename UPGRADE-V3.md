# Upgrade V2 to V3

1. Stop the V2 server (Ctrl+C). Make a full copy of its `data` directory and store it safely. For a consistent DB-only copy, use `backup.py` while V2 is running or after stopping it.
2. Extract V3 into a new directory. Copy the old `data` folder into the new `CreatorVault-AI` directory (do not copy `.venv`). If you use CREATORVAULT_DATA, point it at a **copy** of the old persistent data for the initial migration test.
3. Install `requirements-sheets.txt` if using Google; otherwise use `requirements.txt`. Run one server worker. Existing tables are retained; new `sheet_sources` and `sheet_runs` tables are created at startup. Do not run V2 and V3 against the same database. Sign in with your existing credentials. Check profiles, campaigns, users and backups.
4. Open GOOGLE-SHEETS.md and follow private credential and source setup. New sources start paused; test and enable explicitly. Use open-ended range `Sheet1!A1:Z`.
5. All Influencers → Table view now has row selection, quick Edit, bulk edit (category, location, price or notes; max 100 selected IDs per API call) and comparison (2–5 on current page). Imported custom columns remain viewable/searchable; a full custom-column editor and Excel-style cell editing are not included. Existing smart search remains rule-based.
6. To roll back, stop V3 and restore your untouched V2 backup into a separate V2 folder. Changes made after migration are not included in that backup.

V3 verification: four pytest integration tests pass, including actual scheduler execution with mocked Google responses, source settings persistence, overdue restart run, update/add behavior, invalid rows, no deletion on missing rows, repeated sync, failure reporting, authorization, bulk edit rollback and 50,000 synthetic records. JS syntax checked with Node. Actual Google connectivity and browser/production tests remain pending.
