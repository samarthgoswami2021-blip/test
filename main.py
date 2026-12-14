from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Depends, Form
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from contextlib import contextmanager, asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
import sqlite3, os, secrets, hashlib, hmac, time, json, csv, io, re, threading, zipfile
from openpyxl import load_workbook
from categorization import normalize, tags
import sync_v5
import classification_v6 as classify
import backups_v6 as backups
import final_features as ff

ROOT=Path(__file__).resolve().parent
DATA=Path(os.getenv('CREATORVAULT_DATA',str(ROOT/'data'))).resolve()
DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/'creators.db'; SETUP=DATA/'setup-key.txt'
SECURE=os.getenv('CREATORVAULT_SECURE_COOKIE','0')=='1'
FIELDS=['name','instagram','youtube','category','city','followers','subscribers','email','phone','price','notes']
TEXT=[x for x in FIELDS if x not in ('followers','subscribers','price')]
NUM=['followers','subscribers','price']
ROLES={'owner','admin','editor','viewer'}
@contextmanager
def db():
    c=sqlite3.connect(DB,timeout=30); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=30000')
    try:
        yield c; c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()
def stamp(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def digest(x): return hashlib.sha256(x.encode()).hexdigest()
def password_hash(p):
    salt=secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def check_password(p,stored):
    try:
        salt,expected=stored.split(':'); actual=hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex(); return hmac.compare_digest(actual,expected)
    except Exception: return False
def init():
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,name TEXT NOT NULL,password TEXT NOT NULL,role TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS invites(token TEXT PRIMARY KEY,email TEXT NOT NULL,role TEXT NOT NULL,expires INTEGER NOT NULL,created_by INTEGER NOT NULL REFERENCES users(id),used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS creators(id INTEGER PRIMARY KEY,name TEXT NOT NULL DEFAULT '',instagram TEXT NOT NULL DEFAULT '',youtube TEXT NOT NULL DEFAULT '',category TEXT NOT NULL DEFAULT '',city TEXT NOT NULL DEFAULT '',followers INTEGER,subscribers INTEGER,email TEXT NOT NULL DEFAULT '',phone TEXT NOT NULL DEFAULT '',price REAL,notes TEXT NOT NULL DEFAULT '',extra TEXT NOT NULL DEFAULT '{}',source TEXT NOT NULL DEFAULT '',updated TEXT NOT NULL,deleted INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS ig_unique ON creators(instagram COLLATE NOCASE) WHERE instagram<>'';
CREATE UNIQUE INDEX IF NOT EXISTS yt_unique ON creators(youtube COLLATE NOCASE) WHERE youtube<>'';
CREATE INDEX IF NOT EXISTS category_idx ON creators(deleted,category COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS city_idx ON creators(deleted,city COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS follower_idx ON creators(deleted,followers);
CREATE TABLE IF NOT EXISTS favorites(user_id INTEGER REFERENCES users(id),creator_id INTEGER REFERENCES creators(id),PRIMARY KEY(user_id,creator_id));
CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY,name TEXT NOT NULL,brand TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',created_by INTEGER NOT NULL REFERENCES users(id),created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS campaign_creators(campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,creator_id INTEGER NOT NULL REFERENCES creators(id),added TEXT NOT NULL,PRIMARY KEY(campaign_id,creator_id));
CREATE TABLE IF NOT EXISTS sheet_sources(id INTEGER PRIMARY KEY,label TEXT NOT NULL,sheet_id TEXT NOT NULL,range_name TEXT NOT NULL,mode TEXT NOT NULL DEFAULT 'skip',interval_minutes INTEGER NOT NULL DEFAULT 15,enabled INTEGER NOT NULL DEFAULT 1,requested INTEGER NOT NULL DEFAULT 0,next_run INTEGER NOT NULL DEFAULT 0,running INTEGER NOT NULL DEFAULT 0,last_attempt TEXT,last_success TEXT,last_status TEXT NOT NULL DEFAULT 'Never synced',last_error TEXT NOT NULL DEFAULT '',last_result TEXT NOT NULL DEFAULT '{}',created_by INTEGER REFERENCES users(id),UNIQUE(sheet_id,range_name));
CREATE TABLE IF NOT EXISTS sheet_runs(id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES sheet_sources(id) ON DELETE CASCADE,started TEXT NOT NULL,finished TEXT NOT NULL,status TEXT NOT NULL,message TEXT NOT NULL,result TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS sheet_due_idx ON sheet_sources(running,enabled,next_run);
CREATE TABLE IF NOT EXISTS creator_price_history(id INTEGER PRIMARY KEY,creator_id INTEGER NOT NULL REFERENCES creators(id),price REAL NOT NULL,observed_at TEXT NOT NULL,source TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS price_history_idx ON creator_price_history(creator_id,id);
CREATE TABLE IF NOT EXISTS creator_sources(creator_id INTEGER NOT NULL REFERENCES creators(id),source TEXT NOT NULL,tab TEXT NOT NULL,row_number INTEGER NOT NULL,raw TEXT NOT NULL,PRIMARY KEY(creator_id,source,tab));
CREATE TABLE IF NOT EXISTS cv_links(creator_id INTEGER PRIMARY KEY REFERENCES creators(id),source_id INTEGER NOT NULL REFERENCES sheet_sources(id) ON DELETE CASCADE,row_key TEXT NOT NULL,baseline TEXT NOT NULL DEFAULT '{}',UNIQUE(source_id,row_key));
CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users(id),action TEXT NOT NULL,detail TEXT NOT NULL,at TEXT NOT NULL);
''')
        if not c.execute("SELECT 1 FROM migrations WHERE name='v4_categories'").fetchone():
            for row in c.execute('SELECT id,category,notes,extra FROM creators').fetchall():
                extra=json.loads(row['extra'] or '{}')
                normalized=normalize(row['category'],row['notes'])
                if row['category'] and normalized!=row['category']: extra.setdefault('Original category',row['category'])
                c.execute('UPDATE creators SET category=?,extra=? WHERE id=?',(normalized,json.dumps(extra,ensure_ascii=False),row['id']))
            c.execute("INSERT INTO creator_price_history(creator_id,price,observed_at,source) SELECT id,price,updated,'Existing profile (migration)' FROM creators WHERE price IS NOT NULL AND NOT EXISTS(SELECT 1 FROM creator_price_history h WHERE h.creator_id=creators.id)")
            c.execute("INSERT INTO migrations VALUES('v4_categories')")
        c.execute("UPDATE sheet_sources SET running=0,last_status='Interrupted — will retry',next_run=0 WHERE running=1")
        if not c.execute('SELECT 1 FROM users').fetchone():
            setup_key=os.getenv('CREATORVAULT_SETUP_KEY')
            if setup_key is not None and len(setup_key)<32:
                raise RuntimeError('CREATORVAULT_SETUP_KEY must contain at least 32 characters')
            if setup_key is not None or not SETUP.exists():
                SETUP.write_text(setup_key if setup_key is not None else secrets.token_urlsafe(24),encoding='utf-8')
                try: SETUP.chmod(0o600)
                except OSError: pass
            print('Owner setup key: read '+str(SETUP),flush=True)
@asynccontextmanager
async def lifespan(app):
    init()
    stop=threading.Event()
    worker=threading.Thread(target=sync_loop,args=(stop,),daemon=True,name="sheet-sync")
    worker.start()
    backup_worker=threading.Thread(target=backup_loop,args=(stop,),daemon=True,name="database-backup")
    backup_worker.start()
    try: yield
    finally:
        stop.set()
        worker.join(timeout=3)
        backup_worker.join(timeout=3)
app=FastAPI(title='CreatorVault AI',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware('http')
async def protection(req,call_next):
    if req.url.path.startswith('/api/') and req.method not in ('GET','HEAD','OPTIONS') and req.headers.get('x-creatorvault')!='1':
        return JSONResponse({'detail':'Missing request protection header'},status_code=403)
    response=await call_next(req)
    if req.url.path.startswith('/api/') or req.url.path=='/': response.headers['Cache-Control']='no-store'
    if SECURE: response.headers['Strict-Transport-Security']='max-age=31536000'
    response.headers['X-Content-Type-Options']='nosniff'; response.headers['Referrer-Policy']='no-referrer'; response.headers['X-Frame-Options']='DENY'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return response
@app.get('/')
def home(): return FileResponse(ROOT/'static/index.html')
@app.get('/sw.js')
def sw(): return FileResponse(ROOT/'static/sw.js',headers={'Cache-Control':'no-cache'})
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
def err(s,code=400): raise HTTPException(code,s)
def actor(req:Request):
    t=req.cookies.get('cv_session','')
    with db() as c: r=c.execute('SELECT u.id,u.email,u.name,u.role,u.active FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1',(digest(t),int(time.time()))).fetchone()
    if not r: err('Please sign in',401)
    return dict(r)
def require(u,*roles):
    if u['role'] not in roles: err('You do not have permission for this action',403)
def audit(c,u,action,detail=''): c.execute('INSERT INTO audit(user_id,action,detail,at) VALUES(?,?,?,?)',(u['id'],action,str(detail)[:1000],stamp()))
def email_ok(s):
    s=str(s or '').strip().lower()
    if len(s)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',s): err('Enter a valid email address')
    return s
def new_password(p):
    if not isinstance(p,str) or not 10<=len(p)<=128: err('Password must be 10–128 characters')
    return password_hash(p)
def session(c,id):
    t=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<=?',(int(time.time()),)); c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(t),id,int(time.time())+604800)); r=JSONResponse({'ok':True}); r.set_cookie('cv_session',t,httponly=True,samesite='strict',secure=SECURE,max_age=604800,path='/'); return r
@app.get('/api/status')
def status():
    with db() as c: return {'needs_setup':not bool(c.execute('SELECT 1 FROM users').fetchone())}
@app.post('/api/setup')
def setup(p:dict):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM users').fetchone(): err('Already configured',409)
        if not SETUP.exists() or not hmac.compare_digest(str(p.get('key','')),SETUP.read_text().strip()): err('Invalid setup key',403)
        email=email_ok(p.get('email')); pw=new_password(p.get('password')); name=str(p.get('name','')).strip()[:120] or 'Owner'
        uid=c.execute('INSERT INTO users(email,name,password,role) VALUES(?,?,?,?)',(email,name,pw,'owner')).lastrowid
        r=session(c,uid)
    SETUP.unlink(missing_ok=True); return r
_attempts={}; _lock=threading.Lock()
def limit(key):
    now=time.monotonic()
    with _lock:
        if len(_attempts)>5000:
            for k in list(_attempts):
                if not _attempts[k] or now-_attempts[k][-1]>300: del _attempts[k]
            if len(_attempts)>5000: err('Too many requests',429)
        a=[x for x in _attempts.get(key,[]) if now-x<300]
        if len(a)>=12: err('Too many attempts. Try again in a few minutes.',429)
        _attempts[key]=a+[now]
@app.post('/api/login')
def login(req:Request,p:dict):
    email=str(p.get('email','')).strip().lower(); limit('login:'+str(req.client.host if req.client else '')+':'+email); limit('ip:'+str(req.client.host if req.client else ''))
    pw=str(p.get('password',''))
    with db() as c:
        u=c.execute('SELECT * FROM users WHERE email=? AND active=1',(email,)).fetchone()
        if not u or len(pw)>128 or not check_password(pw,u['password']): err('Invalid email or password',401)
        return session(c,u['id'])
@app.get('/api/me')
def me(u=Depends(actor)): return u
@app.post('/api/logout')
def logout(req:Request):
    with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(digest(req.cookies.get('cv_session','')),))
    r=JSONResponse({'ok':True}); r.delete_cookie('cv_session',path='/'); return r
@app.post('/api/password')
def change_password(p:dict,u=Depends(actor)):
    pw=new_password(p.get('password'))
    with db() as c:
        old=c.execute('SELECT password FROM users WHERE id=?',(u['id'],)).fetchone()[0]
        current=str(p.get('current',''))
        if len(current)>128 or not check_password(current,old): err('Incorrect current password',403)
        c.execute('UPDATE users SET password=? WHERE id=?',(pw,u['id'])); c.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],)); return session(c,u['id'])
@app.get('/api/team')
def team(u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c: return {'members':[dict(r) for r in c.execute('SELECT id,email,name,role,active FROM users ORDER BY id')],'pending':[dict(r) for r in c.execute('SELECT email,role,expires FROM invites WHERE used=0 AND expires>? ORDER BY expires DESC',(int(time.time()),))]}
@app.post('/api/team/invite')
def invite(p:dict,u=Depends(actor)):
    require(u,'owner','admin'); e=email_ok(p.get('email')); role=p.get('role','viewer')
    if role not in ('admin','editor','viewer') or (role=='admin' and u['role']!='owner'): err('Invalid role')
    t=secrets.token_urlsafe(32)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM users WHERE email=?',(e,)).fetchone(): err('Account already exists; use team management')
        c.execute('UPDATE invites SET used=1 WHERE email=? AND used=0',(e,)); c.execute('INSERT INTO invites VALUES(?,?,?,?,?,0)',(digest(t),e,role,int(time.time())+172800,u['id'])); audit(c,u,'Invitation created',e)
    path='/?invite='+t
    delivery=ff.send_invitation(e,path) if p.get('send_email') in (True,'on','true') else 'manual'
    return {'path':path,'expires_hours':48,'delivery':delivery}
@app.post('/api/team/revoke')
def revoke(p:dict,u=Depends(actor)):
    require(u,'owner','admin'); e=email_ok(p.get('email'))
    with db() as c:
        c.execute('UPDATE invites SET used=1 WHERE email=? AND used=0 AND (role<>\'admin\' OR ?=\'owner\')',(e,u['role'])); audit(c,u,'Invitation revoked',e)
    return {'ok':True}
@app.post('/api/accept')
def accept(p:dict,req:Request):
    limit('accept:'+str(req.client.host if req.client else '')); t=digest(str(p.get('token',''))); pw=new_password(p.get('password'))
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); i=c.execute('SELECT * FROM invites WHERE token=? AND used=0 AND expires>?',(t,int(time.time()))).fetchone()
        if not i or email_ok(p.get('email'))!=i['email']: err('Invalid or expired invitation',403)
        if c.execute('SELECT 1 FROM users WHERE email=?',(i['email'],)).fetchone(): err('Account already exists',409)
        uid=c.execute('INSERT INTO users(email,name,password,role) VALUES(?,?,?,?)',(i['email'],str(p.get('name','')).strip()[:120] or i['email'],pw,i['role'])).lastrowid; c.execute('UPDATE invites SET used=1 WHERE token=?',(t,)); return session(c,uid)
@app.patch('/api/team/{uid}')
def update_team(uid:int,p:dict,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); v=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not v: err('User not found',404)
        if v['role']=='owner' or uid==u['id'] or (u['role']!='owner' and v['role']=='admin'): err('Protected account',403)
        role=p.get('role',v['role']); active=p.get('active',bool(v['active']))
        if role not in ('admin','editor','viewer') or (role=='admin' and u['role']!='owner') or not isinstance(active,bool): err('Invalid role or status')
        c.execute('UPDATE users SET role=?,active=? WHERE id=?',(role,int(active),uid)); c.execute('DELETE FROM sessions WHERE user_id=?',(uid,)); audit(c,u,'Member updated',v['email'])
    return {'ok':True}

def social(value,kind):
    s=str(value or '').strip()
    if not s: return ''
    if s.startswith('@'): s=('instagram.com/' if kind=='instagram' else 'youtube.com/')+s if kind=='youtube' else 'instagram.com/'+s[1:]
    if kind=='instagram' and re.fullmatch(r'[A-Za-z0-9._]+',s): s='instagram.com/'+s
    if not re.match(r'^https?://',s,re.I): s='https://'+s
    p=urlsplit(s); host=(p.hostname or '').lower(); host=host.removeprefix('www.').removeprefix('m.')
    allowed={'instagram':['instagram.com'],'youtube':['youtube.com']}[kind]
    if host not in allowed or p.username or p.password or p.port or not p.path.strip('/') or len(s)>1000: raise ValueError('Invalid '+kind+' profile URL')
    path=p.path.strip('/')
    if kind=='instagram':
        if '/' in path or path.lower() in ('p','reel','reels','stories','explore','accounts','direct'): raise ValueError('Use an Instagram profile link, not a post')
        path=path.lower()
    elif not (path.startswith('@') and '/' not in path or re.fullmatch(r'(channel|c|user)/[^/]+',path)): raise ValueError('Use a YouTube channel or handle link')
    if kind=='youtube' and path.startswith('@'): path=path.lower()
    return 'https://'+host+'/'+path

def number(v,kind):
    if v is None or str(v).strip()=='': return None
    s=str(v).strip().lower().replace(',','').replace('₹','').replace(' ','')
    m=re.fullmatch(r'([0-9]+(?:\.[0-9]+)?)(k|m|lakh|lac|l|cr|crore)?',s)
    if not m: raise ValueError('Invalid '+kind+' value: '+str(v)[:80])
    n=float(m[1])*{None:1,'k':1000,'m':1000000,'lakh':100000,'lac':100000,'l':100000,'cr':10000000,'crore':10000000}[m[2]]
    if n>1e12 or (kind!='price' and n!=int(n)): raise ValueError('Invalid '+kind+' value')
    return n if kind=='price' else int(n)
def clean(p,require_identity=True):
    out={k:str(p.get(k) if p.get(k) is not None else '').strip()[:(5000 if k=='notes' else 1000)] for k in TEXT}
    for k in ('instagram','youtube'): out[k]=social(out[k],k)
    for k in NUM: out[k]=number(p.get(k),k)
    out['category']=normalize(out['category'],out['notes'])
    if require_identity and not any(out[k] for k in ('name','instagram','youtube')): raise ValueError('Name or social profile is required')
    return out
def record(r):
    d=dict(r); d['extra']=json.loads(d.get('extra') or '{}'); return d
def save(c,p,uid=None,extra=None,source=None):
    cols=FIELDS+['updated']; vals=[p[k] for k in FIELDS]+[stamp()]
    if extra is not None: cols+=['extra']; vals+=[json.dumps(extra,ensure_ascii=False)]
    if source is not None: cols+=['source']; vals+=[source]
    if uid is None:
        old_price=None
        uid=c.execute('INSERT INTO creators('+','.join(cols)+') VALUES('+','.join('?' for _ in cols)+')',vals).lastrowid
    else:
        old_price=c.execute('SELECT price FROM creators WHERE id=?',(uid,)).fetchone()[0]
        c.execute('UPDATE creators SET '+','.join(k+'=?' for k in cols)+' WHERE id=?',vals+[uid])
    if p['price'] is not None and p['price']!=old_price:
        c.execute('INSERT INTO creator_price_history(creator_id,price,observed_at,source) VALUES(?,?,?,?)',(uid,p['price'],stamp(),source or 'Application'))
    return uid
@app.get('/api/stats')
def stats(u=Depends(actor)):
    with db() as c:
        r=dict(c.execute("SELECT count(*) total,coalesce(sum(instagram<>''),0) instagram,coalesce(sum(youtube<>''),0) youtube FROM creators WHERE deleted=0").fetchone())
        r['team']=c.execute('SELECT count(*) FROM users WHERE active=1').fetchone()[0]
        counts={}
        for category,n in c.execute('SELECT category,count(*) FROM creators WHERE deleted=0 GROUP BY category'):
            for tag in (category or 'Uncategorized').split('; '): counts[tag]=counts.get(tag,0)+n
        r['category_list']=sorted(counts,key=str.casefold); r['categories']=len(counts)
        r['category_counts']=[{'name':tag,'count':counts[tag]} for tag in sorted(counts,key=lambda t:(t=='Uncategorized',-counts[t],t.casefold()))]
        r['city_list']=[x[0] for x in c.execute("SELECT DISTINCT city FROM creators WHERE deleted=0 AND city<>'' ORDER BY city COLLATE NOCASE")]
        return r

@app.get('/api/creators/{uid}/history')
def creator_history(uid:int,u=Depends(actor)):
    with db() as c:
        if not c.execute('SELECT 1 FROM creators WHERE id=? AND deleted=0',(uid,)).fetchone(): err('Profile not found',404)
        prices=[dict(x) for x in c.execute('SELECT price,observed_at,source FROM creator_price_history WHERE creator_id=? ORDER BY id DESC LIMIT 200',(uid,))]
        sources=[{**dict(x),'raw':json.loads(x['raw'])} for x in c.execute('SELECT source,tab,row_number,raw FROM creator_sources WHERE creator_id=? ORDER BY source,tab LIMIT 100',(uid,))]
        link=c.execute('SELECT s.label,s.enabled,l.baseline FROM cv_links l JOIN sheet_sources s ON s.id=l.source_id WHERE l.creator_id=?',(uid,)).fetchone()
        return {'prices':prices,'sources':sources,'sync_link':{'label':link['label'],'enabled':bool(link['enabled']),'pending_initial':not bool(json.loads(link['baseline']))} if link else None}

def where(q='',platform='',category='',city='',minimum=None,maximum=None,budget=None,favorite=False,deleted=False,user_id=0):
    w=['c.deleted=?']; a=[int(deleted)]
    if platform in ('instagram','youtube'): w.append(f"c.{platform}<>''")
    if platform=='both': w.append("c.instagram<>'' AND c.youtube<>''")
    if category: w.append("instr(lower('; '||c.category||'; '),lower('; '||?||'; '))>0"); a.append(category)
    if city: w.append('c.city=? COLLATE NOCASE'); a.append(city)
    field='c.subscribers' if platform=='youtube' else 'c.followers' if platform=='instagram' else 'max(coalesce(c.followers,-1),coalesce(c.subscribers,-1))'
    if minimum is not None: w.append(field+'>=?'); a.append(minimum)
    if maximum is not None: w.append(field+' BETWEEN 0 AND ?'); a.append(maximum)
    if budget is not None: w.append('c.price<=?'); a.append(budget)
    if favorite: w.append('EXISTS(SELECT 1 FROM favorites f WHERE f.creator_id=c.id AND f.user_id=?)'); a.append(user_id)
    for word in q.strip().split()[:12]:
        w.append("(c.name||' '||c.instagram||' '||c.youtube||' '||c.category||' '||c.city||' '||c.email||' '||c.phone||' '||c.notes||' '||c.extra) LIKE ? ESCAPE '\\'"); a.append('%'+word.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%')
    return ' AND '.join(w),a
@app.get('/api/creators')
def creators(q:str='',platform:str='',category:str='',city:str='',minimum:int|None=None,maximum:int|None=None,budget:float|None=None,favorite:bool=False,deleted:bool=False,page:int=1,limit:int=25,sort:str='recent',u=Depends(actor)):
    if deleted: require(u,'owner','admin')
    w,a=where(q,platform,category,city,minimum,maximum,budget,favorite,deleted,u['id']); page=max(1,page); limit=max(1,min(100,limit)); order={'recent':'c.id DESC','name':'c.name COLLATE NOCASE,c.id','followers':'coalesce(c.followers,-1) DESC,c.id','subscribers':'coalesce(c.subscribers,-1) DESC,c.id'}.get(sort,'c.id DESC')
    with db() as c:
        total=c.execute('SELECT count(*) FROM creators c WHERE '+w,a).fetchone()[0]
        rows=c.execute('SELECT c.*, EXISTS(SELECT 1 FROM favorites f WHERE f.creator_id=c.id AND f.user_id=?) favorite FROM creators c WHERE '+w+' ORDER BY '+order+' LIMIT ? OFFSET ?',[u['id']]+a+[limit,(page-1)*limit]).fetchall(); return {'items':[record(r) for r in rows],'total':total,'page':page,'limit':limit}
@app.post('/api/creators')
def create(p:dict,u=Depends(actor)):
    require(u,'owner','admin','editor')
    try:
        d=clean(p)
        with db() as c:
            uid=save(c,d,extra=ff.extras(p['custom_fields']) if 'custom_fields' in p else None); audit(c,u,'Profile created',uid)
            dest=p.get('destination_source_id')
            if dest not in (None,''):
                if not (d['instagram'] or d['youtube']):err('A social profile link is required for sheet sync')
                try: dest=int(dest)
                except (TypeError,ValueError):err('Invalid destination sheet')
                if not c.execute("SELECT 1 FROM sheet_sources WHERE id=? AND mode='two_way' AND enabled=1",(dest,)).fetchone():err('Choose an enabled two-way destination sheet')
                c.execute('INSERT INTO cv_links(creator_id,source_id,row_key) VALUES(?,?,?)',(uid,dest,sync_v5.key()))
    except ValueError as e: err(str(e))
    except sqlite3.IntegrityError: err('A profile with this social link already exists (possibly in recycle bin)',409)
    return {'id':uid}
@app.post('/api/creators/bulk-edit')
def bulk_edit(p:dict,u=Depends(actor)):
    require(u,'owner','admin','editor')
    ids=p.get('ids'); changes=p.get('changes')
    if not isinstance(ids,list) or not 1<=len(ids)<=100 or any(type(i)!=int or i<=0 for i in ids): err('Select 1–100 profiles')
    if not isinstance(changes,dict) or not changes or not set(changes)<=set(['category','city','price','notes']): err('Choose supported bulk fields')
    ids=list(dict.fromkeys(ids))
    try:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            for uid in ids:
                r=c.execute('SELECT * FROM creators WHERE id=? AND deleted=0',(uid,)).fetchone()
                if not r: err('A selected profile is unavailable; nothing saved',409)
                d=clean({**dict(r),**changes}); save(c,d,uid)
            audit(c,u,'Bulk profile edit',str(len(ids))+' profiles')
    except ValueError as e: err(str(e))
    return {'updated':len(ids)}

@app.patch('/api/creators/{uid}')
def update(uid:int,p:dict,u=Depends(actor)):
    require(u,'owner','admin','editor')
    try:
        with db() as c:
            c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT * FROM creators WHERE id=? AND deleted=0',(uid,)).fetchone()
            if not r: err('Profile not found',404)
            d=clean({**dict(r),**{k:v for k,v in p.items() if k in FIELDS}}); save(c,d,uid,extra=ff.extras(p['custom_fields'],json.loads(r['extra'])) if 'custom_fields' in p else None); audit(c,u,'Profile edited',uid)
    except ValueError as e: err(str(e))
    except sqlite3.IntegrityError: err('A profile with this social link already exists',409)
    return {'ok':True}
@app.delete('/api/creators/{uid}')
def delete(uid:int,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        if not c.execute('UPDATE creators SET deleted=1,updated=? WHERE id=? AND deleted=0',(stamp(),uid)).rowcount: err('Profile not found',404)
        audit(c,u,'Profile archived',uid)
    return {'ok':True}
@app.post('/api/creators/{uid}/restore')
def restore(uid:int,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        if not c.execute('UPDATE creators SET deleted=0,updated=? WHERE id=? AND deleted=1',(stamp(),uid)).rowcount: err('Profile not found',404)
        audit(c,u,'Profile restored',uid)
    return {'ok':True}
@app.post('/api/creators/{uid}/favorite')
def favorite(uid:int,u=Depends(actor)):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM creators WHERE id=? AND deleted=0',(uid,)).fetchone(): err('Profile not found',404)
        if c.execute('DELETE FROM favorites WHERE user_id=? AND creator_id=?',(u['id'],uid)).rowcount: return {'favorite':False}
        c.execute('INSERT INTO favorites VALUES(?,?)',(u['id'],uid)); return {'favorite':True}
ALIASES={
'name':'name,creator,creator name,influencer,influencer name,full name,profile name',
'instagram':'instagram,instagram link,instagram url,instagram profile,instagram profile link,instagram handle,ig,ig link,insta,insta link',
'youtube':'youtube,youtube link,youtube url,youtube channel,youtube channel link,youtube handle,yt,yt link',
'category':'category,niche,genre,content category,vertical,creator category,influencer category,content type,creator type', 'city':'city,location,region,base location',
'followers':'followers,instagram followers,ig followers,follower count', 'subscribers':'subscribers,youtube subscribers,yt subscribers,subscriber count',
'email':'email,email id,email address,contact email', 'phone':'phone,phone number,mobile,mobile number,contact number,whatsapp',
'price':'price,charges,collaboration price,collaboration charges,rate,budget,commercials,commercial,creator charges,asking price', 'notes':'notes,remarks,description,bio,comments'}
def norm(s): return re.sub(r'[^a-z0-9]+',' ',str(s).lower()).strip()
ALIAS={norm(a):k for k,values in ALIASES.items() for a in values.split(',')}
MAX_UPLOAD=25*1024*1024; MAX_ROWS=150000

def sheet_rows(data,filename):
    if filename.lower().endswith('.csv'):
        try: content=data.decode('utf-8-sig')
        except UnicodeDecodeError: raise ValueError('CSV must be saved as UTF-8')
        yield 'CSV',csv.reader(io.StringIO(content)); return
    if not filename.lower().endswith('.xlsx'): raise ValueError('Use .xlsx or UTF-8 .csv files')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(x.file_size for x in z.infolist())>250*1024*1024: raise ValueError('Workbook expands beyond 250 MB; split into smaller files')
    wb=load_workbook(io.BytesIO(data),read_only=True,data_only=True,keep_links=False)
    try:
        for ws in wb:
            if ws.sheet_state!='visible': continue
            if (ws.max_column or 0)>200: raise ValueError('Maximum 200 columns per sheet')
            yield ws.title,ws.values
    finally: wb.close()
def read_rows(data,filename):
    total=0
    for title,rows in sheet_rows(data,filename):
        rows=iter(rows); headers=next(rows,None)
        if not headers: continue
        if len(headers)>200: raise ValueError('Maximum 200 columns per sheet')
        cols=[]; used=set()
        for i,h in enumerate(headers):
            label=str(h or f'Column {i+1}').strip()[:200]; key=ALIAS.get(norm(label))
            if key in used: key=None
            if key: used.add(key)
            cols.append((label,key))
        for i,row in enumerate(rows,2):
            total+=1
            if total>MAX_ROWS: raise ValueError('Maximum 150,000 rows per import')
            if not any(v is not None and str(v).strip() for v in row): continue
            mapped={}; extra={}
            for j,v in enumerate(row):
                if v is None or not str(v).strip(): continue
                label,key=cols[j] if j<len(cols) else (f'Column {j+1}',None)
                val=str(v).strip()
                if key: mapped[key]=val
                else:
                    if label in extra: label+=f' ({j+1})'
                    extra[label]=val[:5000]
            yield title,i,mapped,extra
def import_records(rows, source, u, mode='skip', preview=False, automatic=False):
    if mode not in ('skip','update'): err('Invalid import mode')
    result={'inserted':0,'updated':0,'duplicates':0,'invalid':0,'errors':[],'sheets':{},'preview':preview}
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        for title,i,mapped,extra in rows:
            extra={('Imported '+k if k.startswith('Custom: ') else k):v for k,v in extra.items()}
            st=result['sheets'].setdefault(title,{'inserted':0,'updated':0,'duplicates':0,'invalid':0})
            try:
                d=clean(mapped)
                raw=json.dumps({'fields':mapped,'extra':extra},ensure_ascii=False,sort_keys=True)
                if mapped.get('category') and d['category']!=mapped['category']:
                    extra={**extra,'Original category':mapped['category']}
                if not mapped.get('category') or str(mapped.get('category')).strip().casefold() in ('uncategorized','unknown','n/a','none','-'):
                    # Tab title is descriptive context only; never infer from creator name or URL.
                    context=title if title!='CSV' else (source.rsplit(' / ',1)[-1] if source.startswith('Google Sheets ') else '')
                    d['category']=classify.inferred(d['notes'],extra,context)
                matched_id=None
                if automatic and not (d['instagram'] or d['youtube']): raise ValueError('Automatic sync requires a stable Instagram or YouTube profile link')
                matches=c.execute("SELECT * FROM creators WHERE (instagram<>'' AND instagram=? COLLATE NOCASE) OR (youtube<>'' AND youtube=? COLLATE NOCASE)",(d['instagram'],d['youtube'])).fetchall()
                if matches:
                    if len(matches)==1 and not matches[0]['deleted'] and not any(d[k] and matches[0][k] and d[k].lower()!=matches[0][k].lower() for k in ('instagram','youtube')): matched_id=matches[0]['id']
                    if mode=='skip' or len(matches)!=1 or matches[0]['deleted'] or c.execute('SELECT 1 FROM cv_links WHERE creator_id=?',(matches[0]['id'],)).fetchone():
                        status='duplicates'; reason='Existing, archived or conflicting social links; skipped'
                    else:
                        existing=matches[0]
                        # Do not replace a different existing social identity automatically.
                        if any(d[k] and existing[k] and d[k].lower()!=existing[k].lower() for k in ('instagram','youtube')):
                            status='duplicates'; reason='Conflicting social link; review manually'
                        else:
                            merged={k:d[k] if k in mapped and str(mapped[k]).strip() else existing[k] for k in FIELDS}
                            if d['category']!='Uncategorized':
                                # Preserve distinct known tags when the same creator occurs across sources.
                                if existing['category']!='Uncategorized' and existing['source'] and not existing['source'].startswith(source+' / '+title+' / row '):
                                    merged['category']=normalize(existing['category']+'; '+d['category'])
                                elif not mapped.get('category') and existing['category']!='Uncategorized':
                                    merged['category']=existing['category']
                                else: merged['category']=d['category']
                            extras={**json.loads(existing['extra'] or '{}'),**extra}
                            if automatic and all(merged[k]==existing[k] for k in FIELDS) and extras==json.loads(existing['extra'] or '{}'):
                                status='duplicates'; reason='Unchanged profile'
                            else:
                                save(c,merged,existing['id'],extra=extras,source=source+' / '+title+f' / row {i}')
                                status='updated'; reason=''
                else:
                    matched_id=save(c,d,extra=extra,source=source+' / '+title+f' / row {i}'); status='inserted'; reason=''
                if matched_id is not None:
                    c.execute('INSERT INTO creator_sources(creator_id,source,tab,row_number,raw) VALUES(?,?,?,?,?) ON CONFLICT(creator_id,source,tab) DO UPDATE SET row_number=excluded.row_number,raw=excluded.raw WHERE raw<>excluded.raw OR row_number<>excluded.row_number',(matched_id,source,title,i,raw))
            except sqlite3.IntegrityError:
                status='duplicates'; reason='Conflicting social link; review manually'
            except (ValueError,OverflowError) as e:
                status='invalid'; reason=str(e)[:200]
            if status in ('duplicates','invalid') and reason!='Unchanged profile' and len(result['errors'])<100:
                result['errors'].append({'sheet':title,'row':i,'reason':reason})
            result[status]+=1; st[status]+=1
        if preview: c.rollback()
        elif not automatic: audit(c,u,'Spreadsheet imported',source+': '+str(result['inserted'])+' added, '+str(result['updated'])+' updated')
    return result

@app.post('/api/import')
def import_file(file:UploadFile=File(...),mode:str=Form('skip'),preview:bool=Form(False),u=Depends(actor)):
    require(u,'owner','admin','editor'); filename=Path(file.filename or 'import.xlsx').name[:180]; data=file.file.read(MAX_UPLOAD+1)
    if len(data)>MAX_UPLOAD: err('Maximum upload is 25 MB; split large workbooks')
    try: return import_records(read_rows(data,filename),filename,u,mode,preview)
    except (ValueError,zipfile.BadZipFile,csv.Error,KeyError,OSError) as e: err('Import cancelled: '+str(e)[:200])

@app.get('/api/sheets/status')
def sheets_status(u=Depends(actor)):
    require(u,'owner','admin')
    return {'configured':bool(os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS'))}

def fetch_google_sheet(sheet_id,range_name):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    from urllib.parse import quote
    credentials=service_account.Credentials.from_service_account_file(os.environ['CREATORVAULT_GOOGLE_CREDENTIALS'],scopes=['https://www.googleapis.com/auth/spreadsheets.readonly'])
    url='https://sheets.googleapis.com/v4/spreadsheets/'+quote(sheet_id,safe='')+'/values/'+quote(range_name,safe='')
    with AuthorizedSession(credentials) as client:
        with client.get(url,params={'valueRenderOption':'FORMATTED_VALUE'},timeout=60,stream=True) as response:
            if response.status_code!=200: raise ValueError('Google Sheets request failed (HTTP '+str(response.status_code)+'). Check sharing, range and API settings.')
            data=bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data)>MAX_UPLOAD: raise ValueError('Google response too large; use smaller ranges')
    values=json.loads(data).get('values',[])
    if len(values)>MAX_ROWS+1 or any(len(row)>200 for row in values): raise ValueError('Sheet exceeds import limits')
    out=io.StringIO(); csv.writer(out).writerows(values)
    return out.getvalue().encode('utf-8')

@app.post('/api/sheets/import')
def import_google(p:dict,u=Depends(actor)):
    require(u,'owner','admin')
    sheet_id=str(p.get('sheet_id','')).strip(); range_name=str(p.get('range','')).strip()
    match=re.fullmatch(r'https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)(?:/[^\s]*)?',sheet_id)
    if match: sheet_id=match[1]
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,150}',sheet_id) or not range_name or len(range_name)>200: err('Enter a Google spreadsheet ID or URL and a tab/range')
    if not os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS'): err('Google Sheets credentials not configured',503)
    try: data=fetch_google_sheet(sheet_id,range_name)
    except ImportError: err('Install requirements-sheets.txt first',503)
    except ValueError as e: err(str(e))
    except Exception: err('Google connection failed. Check service account setup and connectivity.',502)
    try: return import_records(read_rows(data,'google.csv'),'Google Sheets '+sheet_id+' / '+range_name,u,p.get('mode','skip'),p.get('preview') is True)
    except (ValueError,csv.Error) as e: err(str(e))

def csvsafe(v):
    if v is None: return ''
    s=str(v)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s
@app.get('/api/export')
def export(q:str='',platform:str='',category:str='',city:str='',minimum:int|None=None,maximum:int|None=None,budget:float|None=None,favorite:bool=False,u=Depends(actor)):
    require(u,'owner','admin'); w,a=where(q,platform,category,city,minimum,maximum,budget,favorite,False,u['id'])
    def generate():
        yield '\ufeff'; buf=io.StringIO(); writer=csv.writer(buf)
        writer.writerow(FIELDS+['source','extra']); yield buf.getvalue(); buf.seek(0); buf.truncate(0)
        with db() as c:
            for r in c.execute('SELECT '+','.join(FIELDS)+',source,extra FROM creators c WHERE '+w+' ORDER BY c.id',a):
                writer.writerow([csvsafe(v) for v in r]); yield buf.getvalue(); buf.seek(0); buf.truncate(0)
    with db() as c: audit(c,u,'CSV exported')
    return StreamingResponse(generate(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="creators.csv"'})
@app.get('/api/activity')
def activity(u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c: return [dict(r) for r in c.execute('SELECT a.action,a.detail,a.at,u.email FROM audit a LEFT JOIN users u ON a.user_id=u.id ORDER BY a.id DESC LIMIT 100')]

# Shared campaign shortlists. All authenticated team members may read;
# editors may modify; only admins/owner can delete a campaign.
@app.get('/api/campaigns')
def campaigns(u=Depends(actor)):
    with db() as c:
        return [dict(r) for r in c.execute('SELECT p.*, (SELECT count(*) FROM campaign_creators m JOIN creators cr ON cr.id=m.creator_id WHERE m.campaign_id=p.id AND cr.deleted=0) count FROM campaigns p ORDER BY p.id DESC')]

def campaign_fields(p):
    name=str(p.get('name','')).strip()[:150]
    if not name: err('Campaign name required')
    return name,str(p.get('brand','')).strip()[:150],str(p.get('notes','')).strip()[:5000]

@app.post('/api/campaigns')
def campaign_create(p:dict,u=Depends(actor)):
    require(u,'owner','admin','editor')
    with db() as c:
        uid=c.execute('INSERT INTO campaigns(name,brand,notes,created_by,created) VALUES(?,?,?,?,?)',(*campaign_fields(p),u['id'],stamp())).lastrowid
        audit(c,u,'Campaign created',uid)
    return {'id':uid}

@app.get('/api/campaigns/{uid}')
def campaign_detail(uid:int,page:int=1,u=Depends(actor)):
    page=max(1,min(page,100000)); limit=50
    with db() as c:
        r=c.execute('SELECT * FROM campaigns WHERE id=?',(uid,)).fetchone()
        if not r: err('Campaign not found',404)
        total=c.execute('SELECT count(*) FROM campaign_creators m JOIN creators cr ON cr.id=m.creator_id WHERE m.campaign_id=? AND cr.deleted=0',(uid,)).fetchone()[0]
        rows=c.execute('SELECT cr.* FROM campaign_creators m JOIN creators cr ON cr.id=m.creator_id WHERE m.campaign_id=? AND cr.deleted=0 ORDER BY cr.id DESC LIMIT ? OFFSET ?',(uid,limit,(page-1)*limit))
        return {'campaign':dict(r),'items':[record(x) for x in rows],'total':total,'page':page,'limit':limit}

@app.patch('/api/campaigns/{uid}')
def campaign_update(uid:int,p:dict,u=Depends(actor)):
    require(u,'owner','admin','editor')
    with db() as c:
        if not c.execute('UPDATE campaigns SET name=?,brand=?,notes=? WHERE id=?',(*campaign_fields(p),uid)).rowcount: err('Campaign not found',404)
        audit(c,u,'Campaign updated',uid)
    return {'ok':True}

@app.delete('/api/campaigns/{uid}')
def campaign_delete(uid:int,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        if not c.execute('DELETE FROM campaigns WHERE id=?',(uid,)).rowcount: err('Campaign not found',404)
        audit(c,u,'Campaign deleted',uid)
    return {'ok':True}

@app.post('/api/campaigns/{uid}/creators')
def campaign_add(uid:int,p:dict,u=Depends(actor)):
    require(u,'owner','admin','editor'); ids=p.get('ids')
    if not isinstance(ids,list) or not 1<=len(ids)<=100 or any(type(i)!=int or not 0<i<2**63 for i in ids): err('Choose 1–100 profiles')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM campaigns WHERE id=?',(uid,)).fetchone(): err('Campaign not found',404)
        added=0
        for i in set(ids):
            if not c.execute('SELECT 1 FROM creators WHERE id=? AND deleted=0',(i,)).fetchone(): err('Profile not found',404)
            added+=c.execute('INSERT OR IGNORE INTO campaign_creators VALUES(?,?,?)',(uid,i,stamp())).rowcount
        audit(c,u,'Campaign profiles added',f'{uid}: {added}')
    return {'added':added}

@app.delete('/api/campaigns/{uid}/creators/{cid}')
def campaign_remove(uid:int,cid:int,u=Depends(actor)):
    require(u,'owner','admin','editor')
    with db() as c:
        if not c.execute('DELETE FROM campaign_creators WHERE campaign_id=? AND creator_id=?',(uid,cid)).rowcount: err('Shortlisted profile not found',404)
        audit(c,u,'Campaign profile removed',f'{uid}: {cid}')
    return {'ok':True}

@app.get('/api/campaigns/{uid}/export')
def campaign_export(uid:int,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        if not c.execute('SELECT 1 FROM campaigns WHERE id=?',(uid,)).fetchone(): err('Campaign not found',404)
        out=io.StringIO(); writer=csv.writer(out); writer.writerow(FIELDS+['source','extra'])
        for r in c.execute('SELECT '+','.join('cr.'+k for k in FIELDS+['source','extra'])+' FROM campaign_creators m JOIN creators cr ON cr.id=m.creator_id WHERE m.campaign_id=? AND cr.deleted=0 ORDER BY cr.id',(uid,)):
            writer.writerow([csvsafe(v) for v in r])
        audit(c,u,'Campaign exported',uid)
    return StreamingResponse(iter(['\ufeff'+out.getvalue()]),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="campaign-{uid}.csv"'})

# Persistent one-way Google Sheets synchronization. Run a single application worker.
def source_config(p):
    label=str(p.get('label','')).strip()
    sheet_id=str(p.get('sheet_id','')).strip()
    m=re.fullmatch(r'https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)(?:/[^\s]*)?',sheet_id)
    if m: sheet_id=m[1]
    range_name=str(p.get('range','')).strip()
    mode=p.get('mode','skip')
    try: interval=int(p.get('interval_minutes',15))
    except (ValueError,TypeError): err('Choose a valid interval')
    # Require header row and an open-ended row range to capture future appends.
    if not label or len(label)>120 or not re.fullmatch(r'[A-Za-z0-9_-]{10,150}',sheet_id): err('Enter a source name and valid Google spreadsheet link or ID')
    if len(range_name)>200 or not re.fullmatch(r"(?:'(?:[^']|'')+'|[^!']+)!A1:[A-Z]{1,3}",range_name): err("Use a named tab and open-ended range starting A1, e.g. 'Influencers'!A1:Z")
    if mode not in ('skip','update','two_way') or interval not in (5,10,15,30,60,120,360,720,1440): err('Invalid sync mode or interval')
    return label,sheet_id,range_name,mode,interval

def public_source(row):
    d=dict(row); d['last_result']=json.loads(d.get('last_result') or '{}'); return d

def workbook_id(value):
    value=str(value or '').strip()
    m=re.fullmatch(r'https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)(?:/[^\s]*)?',value)
    if m: value=m[1]
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,150}',value): err('Enter a valid Google spreadsheet URL or ID')
    return value

def fetch_workbook_tabs(sheet_id):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    credentials=service_account.Credentials.from_service_account_file(os.environ['CREATORVAULT_GOOGLE_CREDENTIALS'],scopes=['https://www.googleapis.com/auth/spreadsheets.readonly'])
    with AuthorizedSession(credentials) as client:
        r=client.get('https://sheets.googleapis.com/v4/spreadsheets/'+sheet_id,params={'fields':'properties(title),sheets(properties(title,hidden,sheetType,gridProperties(columnCount)))'},timeout=30)
        if r.status_code!=200: raise ValueError('Unable to access workbook')
        return r.json()

def col_letter(n):
    out=''
    while n:
        n,m=divmod(n-1,26);out=chr(65+m)+out
    return out

def tab_key(rng):
    name=rng.rsplit('!',1)[0]
    return name[1:-1].replace("''", "'") if name.startswith("'") and name.endswith("'") else name

@app.post('/api/sync/discover')
def discover(p:dict,u=Depends(actor)):
    require(u,'owner','admin'); sid=workbook_id(p.get('sheet_id'))
    if not os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS'): err('Configure Google credentials first',503)
    try: meta=fetch_workbook_tabs(sid)
    except Exception: err('Could not read workbook tabs. Check private sheet sharing, credentials and Google Sheets API.',502)
    with db() as c: connected={tab_key(x[0]) for x in c.execute('SELECT range_name FROM sheet_sources WHERE sheet_id=?',(sid,))}
    tabs=[]
    for sh in meta.get('sheets',[]):
        prop=sh.get('properties',{});title=prop.get('title','')
        if not title or prop.get('hidden') or prop.get('sheetType','GRID')!='GRID':continue
        rng="'"+title.replace("'","''")+"'!A1:"+col_letter(min(200,max(1,prop.get('gridProperties',{}).get('columnCount',26))))
        tabs.append({'title':title,'range':rng,'connected':title in connected})
    return {'title':meta.get('properties',{}).get('title','Workbook'),'sheet_id':sid,'tabs':tabs}

@app.post('/api/sync/connect-tabs')
def connect_tabs(p:dict,u=Depends(actor)):
    require(u,'owner','admin');sid=workbook_id(p.get('sheet_id')); tabs=p.get('tabs');enabled=p.get('enabled',False)
    if not os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS'): err('Configure Google credentials first',503)
    if not isinstance(tabs,list) or not 1<=len(tabs)<=50 or not all(isinstance(x,dict) for x in tabs) or type(enabled)!=bool:err('Select 1–50 workbook tabs')
    configs=[source_config({'label':x.get('label'),'sheet_id':sid,'range':x.get('range'),'mode':p.get('mode','update'),'interval_minutes':p.get('interval_minutes',15)}) for x in tabs]
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        existing={tab_key(r[0]) for r in c.execute('SELECT range_name FROM sheet_sources WHERE sheet_id=?',(sid,))}
        fresh=[]
        for conf in configs:
            key=tab_key(conf[2])
            if key not in existing:fresh.append(conf);existing.add(key)
        if c.execute('SELECT count(*) FROM sheet_sources').fetchone()[0]+len(fresh)>50:err('Maximum 50 connected sheet ranges')
        for label,sheet_id,rng,mode,interval in fresh:
            c.execute('INSERT INTO sheet_sources(label,sheet_id,range_name,mode,interval_minutes,enabled,next_run,created_by) VALUES(?,?,?,?,?,?,?,?)',(label,sheet_id,rng,mode,interval,int(enabled),int(time.time()),u['id']))
        audit(c,u,'Workbook tabs connected',str(len(fresh)))
    return {'connected':len(fresh),'skipped':len(tabs)-len(fresh)}

@app.get('/api/sync/destinations')
def sync_destinations(u=Depends(actor)):
    require(u,'owner','admin','editor')
    with db() as c:return [dict(r) for r in c.execute("SELECT id,label FROM sheet_sources WHERE mode='two_way' AND enabled=1 ORDER BY label")]

@app.get('/api/sync/sources')
def sync_sources(u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        return {'configured':bool(os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS')),'sources':[public_source(r) for r in c.execute('SELECT * FROM sheet_sources ORDER BY id')]}

@app.post('/api/sync/sources')
def sync_add(p:dict,u=Depends(actor)):
    require(u,'owner','admin'); label,sid,rng,mode,interval=source_config(p)
    if not os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS'): err('Configure Google credentials first',503)
    try:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT COUNT(*) FROM sheet_sources').fetchone()[0]>=50: err('Maximum 50 connected sheet ranges')
            if any(tab_key(r[0])==tab_key(rng) for r in c.execute('SELECT range_name FROM sheet_sources WHERE sheet_id=?',(sid,))):err('This tab is already connected',409)
            id=c.execute('INSERT INTO sheet_sources(label,sheet_id,range_name,mode,interval_minutes,enabled,next_run,created_by) VALUES(?,?,?,?,?,0,?,?)',(label,sid,rng,mode,interval,int(time.time()),u['id'])).lastrowid
            audit(c,u,'Sheet source connected',label)
        return {'id':id,'enabled':False}
    except sqlite3.IntegrityError: err('This spreadsheet range is already connected',409)

@app.patch('/api/sync/sources/{sid}')
def sync_change(sid:int,p:dict,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT * FROM sheet_sources WHERE id=?',(sid,)).fetchone()
        if not r: err('Source not found',404)
        if r['running']: err('Sync is running; try again after it finishes',409)
        enabled=p.get('enabled',bool(r['enabled']))
        if not isinstance(enabled,bool): err('Invalid enabled setting')
        label,_,_,mode,interval=source_config({'label':p.get('label',r['label']),'sheet_id':r['sheet_id'],'range':r['range_name'],'mode':p.get('mode',r['mode']),'interval_minutes':p.get('interval_minutes',r['interval_minutes'])})
        if r['mode']=='two_way' and mode!='two_way' and c.execute('SELECT 1 FROM cv_links WHERE source_id=?',(sid,)).fetchone():err('Disconnect and reconnect to change a linked two-way source to read-only',409)
        c.execute('UPDATE sheet_sources SET label=?,mode=?,interval_minutes=?,enabled=?,requested=0,next_run=? WHERE id=?',(label,mode,interval,int(enabled),int(time.time()),sid)); audit(c,u,'Sheet source settings changed',label)
    return {'ok':True}

@app.post('/api/sync/sources/{sid}/run')
def sync_request(sid:int,u=Depends(actor)):
    require(u,'owner','admin')
    if not os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS'): err('Configure Google credentials first',503)
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT * FROM sheet_sources WHERE id=?',(sid,)).fetchone()
        if not r: err('Source not found',404)
        if r['running']: err('Sync already running',409)
        c.execute('UPDATE sheet_sources SET requested=1,last_status=? WHERE id=?',('Queued',sid)); audit(c,u,'Sheet sync requested',r['label'])
    return {'queued':True}

@app.delete('/api/sync/sources/{sid}')
def sync_remove(sid:int,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT * FROM sheet_sources WHERE id=?',(sid,)).fetchone()
        if not r: err('Source not found',404)
        if r['running']: err('Sync is running; try again after it finishes',409)
        c.execute('DELETE FROM sheet_sources WHERE id=?',(sid,)); audit(c,u,'Sheet source disconnected',r['label'])
    return {'ok':True}

@app.get('/api/sync/sources/{sid}/history')
def sync_history(sid:int,u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        if not c.execute('SELECT 1 FROM sheet_sources WHERE id=?',(sid,)).fetchone(): err('Source not found',404)
        return [{**dict(r),'result':json.loads(r['result'])} for r in c.execute('SELECT * FROM sheet_runs WHERE source_id=? ORDER BY id DESC LIMIT 30',(sid,))]

def run_due_sync():
    """Claim one due source and process it. No browser/session required."""
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM sheet_sources WHERE running=0 AND (requested=1 OR (enabled=1 AND next_run<=?)) ORDER BY requested DESC,next_run,id LIMIT 1',(int(time.time()),)).fetchone()
        if not row: return False
        s=dict(row); started=stamp()
        c.execute('UPDATE sheet_sources SET running=1,requested=0,last_attempt=?,last_status=?,last_error=? WHERE id=?',(started,'Running','',s['id']))
    result={}; message=''; status='Success'
    try:
        if not os.getenv('CREATORVAULT_GOOGLE_CREDENTIALS'): raise RuntimeError('Missing credentials')
        if s['mode']=='two_way':result=sync_v5.run(s)
        else:
            data=fetch_google_sheet(s['sheet_id'],s['range_name'])
            result=import_records(read_rows(data,'google.csv'),'Google Sheets '+s['sheet_id']+' / '+s['range_name'],{'id':s['created_by']},s['mode'],False,automatic=True)
        if result['invalid'] or result.get('conflicts'): status='Completed with warnings'; message='Some rows need review. See history.'
    except Exception as e:
        status='Failed'
        # Avoid logging private credentials, raw URLs, or upstream response bodies.
        message=str(e)[:200] if isinstance(e,ValueError) and str(e).startswith(('Google Sheets request failed','Google response too large','Sheet exceeds import limits','Maximum ','Two-way ','Two-way sync','Profile link')) else 'Sync failed. Check Google API, private sheet sharing, credentials, range and network.'
    with db() as c:
        finished=stamp(); next_run=int(time.time())+s['interval_minutes']*60
        c.execute('UPDATE sheet_sources SET running=0,last_status=?,last_error=?,last_result=?,last_success=CASE WHEN ? THEN ? ELSE last_success END,next_run=? WHERE id=?',(status,message,json.dumps(result),int(status!='Failed'),finished,next_run,s['id']))
        c.execute('INSERT INTO sheet_runs(source_id,started,finished,status,message,result) VALUES(?,?,?,?,?,?)',(s['id'],started,finished,status,message,json.dumps(result)))
        c.execute('DELETE FROM sheet_runs WHERE source_id=? AND id NOT IN (SELECT id FROM sheet_runs WHERE source_id=? ORDER BY id DESC LIMIT 30)',(s['id'],s['id']))
    return True

def sync_loop(stop):
    while not stop.is_set():
        try: run_due_sync()
        except Exception:
            # Keep worker alive if the database is temporarily unavailable.
            print('Sheet scheduler encountered an internal error; check server/database.',flush=True)
        stop.wait(2)


def backup_loop(stop):
    while not stop.is_set():
        try:
            with db() as c: ready=c.execute('SELECT 1 FROM users LIMIT 1').fetchone()
            if ready: backups.create(DB,automatic=True)
        except Exception:
            print('Backup scheduler failed; check disk/path and backup configuration.',flush=True)
        stop.wait(60)

@app.get('/api/category-review')
def category_review(page:int=1,scope:str='uncategorized',u=Depends(actor)):
    require(u,'owner','admin','editor')
    if scope not in ('uncategorized','all'): err('Invalid scope')
    page=max(1,page); limit=25
    condition="deleted=0"+(" AND (category='' OR category='Uncategorized')" if scope=='uncategorized' else '')
    with db() as c:
        total=c.execute('SELECT count(*) FROM creators WHERE '+condition).fetchone()[0]
        rows=c.execute('SELECT id,name,category,notes,extra,source,updated FROM creators WHERE '+condition+' ORDER BY id LIMIT ? OFFSET ?',(limit,(page-1)*limit)).fetchall()
        items=[]
        for r in rows:
            d=dict(r); extra=json.loads(d.pop('extra') or '{}')
            # Source metadata is retained, but only the tab name is used for inference.
            tabs=[x[0] for x in c.execute('SELECT tab FROM creator_sources WHERE creator_id=? AND tab<>? LIMIT 5',(d['id'],'CSV'))]
            d['suggestions']=classify.suggest(d['notes'],extra,' '.join(tabs)); items.append(d)
    return {'items':items,'total':total,'page':page,'limit':limit,'categories':list(classify.ALIASES)}

@app.post('/api/category-review/{uid}')
def category_apply(uid:int,p:dict,u=Depends(actor)):
    require(u,'owner','admin','editor')
    value=str(p.get('category','')).strip()
    if not value or len(value)>1000: err('Enter a category (maximum 1000 characters)')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT * FROM creators WHERE id=? AND deleted=0',(uid,)).fetchone()
        if not r: err('Profile not found',404)
        if p.get('previous_category')!=r['category']: err('Category changed since review. Refresh before applying.',409)
        d=dict(r); d['category']=normalize(value); save(c,d,uid); audit(c,u,'Category reviewed',uid)
    return {'ok':True}

@app.get('/api/backups')
def backup_status(u=Depends(actor)):
    require(u,'owner')
    return backups.status(DB)

@app.post('/api/backups')
def backup_create(u=Depends(actor)):
    require(u,'owner')
    try: name=backups.create(DB)
    except Exception: err('Backup failed. Check server disk space and permissions.',500)
    with db() as c: audit(c,u,'Database backup created',name)
    return {'name':name}


@app.get('/api/features')
def features(u=Depends(actor)):
    return {'local_ai':ff.ai_ready(),'email':ff.mail_ready()}

@app.post('/api/ai/search')
def ai_search(p:dict,u=Depends(actor)):
    q=str(p.get('query','')).strip()
    if not 1<=len(q)<=300: err('Enter a search query (1–300 characters)')
    if not ff.ai_ready(): err('Local AI is disabled; use the standard smart search.',503)
    limit('ai:'+str(u['id']))
    st=stats(u)
    try: return {'filters':ff.ai_filters(q,st['category_list'][:300],st['city_list'][:300])}
    except Exception: err('Local AI unavailable or returned invalid filters. Use standard search.',503)

@app.post('/api/ai/category/{uid}')
def ai_category(uid:int,u=Depends(actor)):
    require(u,'owner','admin','editor')
    if not ff.ai_ready(): err('Local AI is disabled.',503)
    limit('ai:'+str(u['id']))
    with db() as c:
        r=c.execute('SELECT notes,extra FROM creators WHERE id=? AND deleted=0',(uid,)).fetchone()
        if not r: err('Profile not found',404)
        extra=json.loads(r['extra'])
    allowed=['bio','about','description','content description','content niche','creator niche','content themes','content topics','creator bio','content focus']
    description={k:str(v)[:2000] for k,v in extra.items() if norm(k) in allowed}
    # Explicit per-profile user request; model endpoint is local only.
    if r['notes']: description['Notes / bio']=r['notes'][:3000]
    if not description: err('No descriptive bio or niche field available for AI review.')
    try: return {'categories':ff.ai_categories(description,list(classify.ALIASES))}
    except Exception: err('Local AI unavailable. Use the rule-based review.',503)

@app.get('/api/sync/conflicts')
def conflicts(u=Depends(actor)):
    require(u,'owner','admin')
    with db() as c:
        rows=c.execute('SELECT id,label,sheet_id,range_name,last_status,last_attempt,last_result,last_error FROM sheet_sources ORDER BY id').fetchall()
        out=[]
        for row in rows:
            d=dict(row); result=json.loads(d.pop('last_result') or '{}')
            if result.get('conflicts') or result.get('invalid') or d['last_status']=='Failed':
                out.append({**d,'issues':result.get('errors',[]),'conflicts':result.get('conflicts',0),'invalid':result.get('invalid',0)})
        return out

@app.get('/api/backups/{name}/download')
def backup_download(name:str,u=Depends(actor)):
    require(u,'owner')
    for p in backups.files(DB):
        if p.name==name: return FileResponse(p,filename=name,media_type='application/octet-stream')
    err('Backup not found',404)

@app.get('/healthz')
def healthz():
    with db() as c: c.execute('SELECT 1').fetchone()
    return {'ok':True}

@app.get('/api/creator-detail/{uid}')
def creator_detail(uid:int,u=Depends(actor)):
    with db() as c:
        r=c.execute('SELECT * FROM creators WHERE id=? AND deleted=0',(uid,)).fetchone()
        if not r: err('Profile not found',404)
        return record(r)
