# V7 verification results

Verified in this development environment:
- 9 tests passed in 7.99 seconds (test_app, test_final, test_v2, test_v4, test_v5, test_v6). Includes 50,000 CSV import, search, permission checks, category history, mock two-way edits/append/conflicts and optional feature tests.
- V3 50,000-record mock read/import and repeat-import test passed separately: 6.78 s initial, 6.79 s repeat, no duplicate insertion.
- V3 automatic scheduler test passed separately (10.78 s).
- Python compilation and JavaScript syntax checks passed.

Not verified:
- Full test suite in a single process hit the execution time limit; above tests were rerun in separate batches and passed.
- New 50,000-row two-way load test hit the 20-second execution limit, no result asserted. Small mock two-way test passed. Run this separately on target server without this short timeout. Large-scale Google network throughput is unverified.
- Chromium launched but localhost navigation failed with ERR_BLOCKED_BY_ADMINISTRATOR. Browser smoke script included; run it locally or manually test mobile/laptop browsers.
- Google API, real SMTP inbox delivery, real Ollama model, restic remote repository and deployment are not configured or verified. External integrations are tested with mocks or only local snapshot generation as applicable. Docker image not built here.
- No production security audit, real client data validation or live hosting performed.

Run on your machine from project directory:
`python -m pip install -r requirements-dev.txt`
`python -m pytest -q` (allow sufficient time for large tests)
For optional UI smoke test: install playwright and Chromium, then `python tests/browser_smoke.py`.
