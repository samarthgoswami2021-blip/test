"""Create a verified SQLite snapshot and upload it to a configured encrypted restic repository.
Run using Windows Task Scheduler or Linux cron. No credentials in source code.
"""
import os, sqlite3, subprocess, tempfile, shutil
from pathlib import Path

def snapshot(source, target):
    source=Path(source).resolve();target=Path(target).resolve()
    if not source.is_file(): raise FileNotFoundError('Database not found')
    with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=30) as src, sqlite3.connect(target,timeout=30) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise RuntimeError('Snapshot integrity check failed')
    try:target.chmod(0o600)
    except OSError:pass

def main():
    if not shutil.which('restic'):raise SystemExit('Install restic first.')
    if not os.getenv('RESTIC_REPOSITORY') or not any(os.getenv(k) for k in ('RESTIC_PASSWORD_FILE','RESTIC_PASSWORD','RESTIC_PASSWORD_COMMAND')):raise SystemExit('Configure restic repository and password first.')
    source=Path(os.getenv('CREATORVAULT_DATA',str(Path(__file__).resolve().parent/'data')))/'creators.db'
    with tempfile.TemporaryDirectory(prefix='cv-offsite-') as tmp:
        target=Path(tmp)/'creators.db';snapshot(source,target)
        with target.open('rb') as stream:
            subprocess.run(['restic','backup','--stdin','--stdin-filename','creators.db','--tag','creatorvault'],stdin=stream,check=True)
    print('Encrypted offsite snapshot completed.')

if __name__=='__main__':main()
