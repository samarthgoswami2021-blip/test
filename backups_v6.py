"""Consistent local snapshots, atomic publish, bounded retention."""
import os, sqlite3, threading, re, time
from pathlib import Path
from datetime import datetime, timezone
LOCK=threading.Lock()
NAME=re.compile(r'^cv6-\d{8}-\d{6}-\d{6}\.db$')
ERROR=''

def settings(db):
    interval=max(1,min(168,int(os.getenv('CREATORVAULT_BACKUP_HOURS','24'))))
    keep=max(2,min(90,int(os.getenv('CREATORVAULT_BACKUP_KEEP','14'))))
    folder=Path(os.getenv('CREATORVAULT_BACKUP_DIR',str(Path(db).parent/'backups'))).resolve()
    return interval,keep,folder

def files(db):
    _,_,folder=settings(db)
    if not folder.exists(): return []
    return sorted((p for p in folder.iterdir() if NAME.fullmatch(p.name) and p.is_file() and not p.is_symlink()),key=lambda p:p.name,reverse=True)

def status(db):
    hours,keep,folder=settings(db)
    return {'hours':hours,'keep':keep,'folder':str(folder),'error':ERROR,'files':[{'name':p.name,'bytes':p.stat().st_size,'created':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()} for p in files(db)]}

def create(db, automatic=False):
    global ERROR
    with LOCK:
        hours,keep,folder=settings(db)
        prev=files(db)
        if automatic and prev and time.time()-prev[0].stat().st_mtime<hours*3600: return None
        folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        name='cv6-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.db'
        dest=folder/name; tmp=folder/(name+'.tmp')
        try:
            fd=os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
            src=sqlite3.connect(str(db),timeout=30); dst=sqlite3.connect(str(tmp),timeout=30)
            try:
                src.backup(dst)
                if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise RuntimeError('Snapshot integrity check failed')
            finally: dst.close(); src.close()
            os.replace(tmp,dest)
            for old in files(db)[keep:]: old.unlink()
            ERROR=''
            return name
        except Exception:
            ERROR='Backup failed. Check server disk space, path and permissions.'
            tmp.unlink(missing_ok=True)
            raise
