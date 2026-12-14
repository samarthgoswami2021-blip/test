"""Create a consistent SQLite backup. Store separately; contains private data."""
from pathlib import Path
import sqlite3, os, sys, datetime
root=Path(os.getenv('CREATORVAULT_DATA',str(Path(__file__).resolve().parent/'data')))
source=root/'creators.db'
if not source.is_file(): raise SystemExit('Database not found. Start the application first.')
folder=Path(sys.argv[1]) if len(sys.argv)>1 else root.parent/'backups'
folder.mkdir(parents=True,exist_ok=True)
file=folder/('creators-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.db')
with sqlite3.connect(source) as src, sqlite3.connect(file) as dst: src.backup(dst)
try: file.chmod(0o600)
except OSError: pass
print('Backup created:',file)
