"""Opt-in two-way sync. Stable row IDs, per-field baselines, no deletes."""
import json, re, secrets
from urllib.parse import quote


def request(sheet_id, suffix, *, params=None, body=None):
    import os
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    cred=service_account.Credentials.from_service_account_file(os.environ['CREATORVAULT_GOOGLE_CREDENTIALS'],scopes=['https://www.googleapis.com/auth/spreadsheets'])
    url='https://sheets.googleapis.com/v4/spreadsheets/'+quote(sheet_id,safe='')+suffix
    with AuthorizedSession(cred) as client:
        with client.request('GET' if body is None else 'POST',url,params=params,json=body,timeout=60,stream=True) as r:
            if r.status_code!=200: raise ValueError('Two-way Google request failed (HTTP '+str(r.status_code)+'); check Editor access and range.')
            data=bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data)>25*1024*1024: raise ValueError('Two-way Google response too large; split into tabs.')
            return json.loads(data)


def fetch(s):
    # FORMULA returns literals for ordinary cells and formulas for formula cells.
    return request(s['sheet_id'],'/values/'+quote(s['range_name'],safe=''),params={'valueRenderOption':'FORMULA'}).get('values',[])


def write(s, changes):
    if changes: request(s['sheet_id'],'/values:batchUpdate',body={'valueInputOption':'RAW','data':changes})


def append(s, rows):
    if rows: request(s['sheet_id'],'/values/'+quote(s['range_name'],safe='')+':append',params={'valueInputOption':'RAW','insertDataOption':'INSERT_ROWS'},body={'values':rows})


def key(): return 'cv-'+secrets.token_hex(16)


def run(s):
    import main as m
    values=fetch(s)
    if not values or len(values)>m.MAX_ROWS+1 or any(len(r)>200 for r in values): raise ValueError('Two-way sync requires a header and at most 150,000 rows / 200 columns.')
    headers=values[0]; idcols=[i for i,h in enumerate(headers) if m.norm(h)=='creatorvault id']
    if len(idcols)!=1: raise ValueError('Two-way mode requires exactly one CreatorVault ID header in row 1. Add a blank ID column within the connected range.')
    idx=idcols[0]; cols={}
    for j,h in enumerate(headers):
        k=m.ALIAS.get(m.norm(h))
        if k:
            if k in cols: raise ValueError('Two-way sync needs unique mapped column headers; remove duplicate aliases.')
            cols[k]=j
    if not {'instagram','youtube'} & cols.keys(): raise ValueError('Two-way sync needs an Instagram or YouTube profile column.')
    tab="'"+m.tab_key(s['range_name']).replace("'","''")+"'"
    result=dict(inserted=0,updated=0,duplicates=0,invalid=0,conflicts=0,pushed=0,appended=0,errors=[])
    changes=[]; additions=[]; seen=set(); seen_creators=set(); rows=[]
    def issue(row,reason,kind='conflicts',**detail):
        result[kind]+=1
        if len(result['errors'])<100:result['errors'].append({'row':row,'reason':reason,**detail})
    def cell(row,j):return row[j] if j<len(row) else ''
    def setcell(i,j,v): changes.append({'range':tab+'!'+m.col_letter(j+1)+str(i),'values':[[v if v is not None else '']]})
    # Validate IDs across the entire tab before any writes.
    for i,row in enumerate(values[1:],2):
        if not any(str(v).strip() for v in row):continue
        rid=str(cell(row,idx)).strip()
        if rid:
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',rid) or rid in seen:raise ValueError('Two-way sync: duplicate or invalid CreatorVault ID; fix the ID column before syncing.')
            seen.add(rid)
        rows.append((i,row,rid))
    source='Google Sheets '+s['sheet_id']+' / '+s['range_name']
    with m.db() as c:
        c.execute('BEGIN IMMEDIATE')
        links={r['row_key']:dict(r) for r in c.execute('SELECT * FROM cv_links WHERE source_id=?',(s['id'],))}
        for i,row,rid in rows:
            raw={k:cell(row,j) for k,j in cols.items()}
            extra={str(h):str(cell(row,j)) for j,h in enumerate(headers) if j!=idx and j not in cols.values() and str(cell(row,j)).strip()}
            extra={('Imported '+k if k.startswith('Custom: ') else k):v for k,v in extra.items()}
            if any(isinstance(v,str) and v.startswith('=') for v in raw.values()):issue(i,'Formula in a mapped cell: row skipped to protect formulas','invalid');continue
            try:
                d=m.clean(raw)
                if not (d['instagram'] or d['youtube']):raise ValueError('Profile link required')
            except (ValueError,OverflowError) as e:issue(i,str(e),'invalid');continue
            if 'category' not in cols or not raw.get('category'):
                d['category']=m.classify.inferred(d['notes'],extra,m.tab_key(s['range_name']))
            link=links.get(rid) if rid else None
            matches=c.execute("SELECT * FROM creators WHERE (instagram<>'' AND instagram=? COLLATE NOCASE) OR (youtube<>'' AND youtube=? COLLATE NOCASE)",(d['instagram'],d['youtube'])).fetchall()
            if link:
                existing=c.execute('SELECT * FROM creators WHERE id=?',(link['creator_id'],)).fetchone()
                if any(x['id']!=existing['id'] for x in matches):issue(i,'Social link belongs to another profile');continue
            else:
                if len(matches)>1:issue(i,'Social links match different profiles');continue
                existing=matches[0] if matches else None
                if existing and any(d[k] and existing[k] and d[k].lower()!=existing[k].lower() for k in ('instagram','youtube')):issue(i,'Different social identities; review manually');continue
                if existing and c.execute('SELECT 1 FROM cv_links WHERE creator_id=?',(existing['id'],)).fetchone():issue(i,'Profile already linked to a writable row; preserve its ID or use read-only source');continue
            if existing and (existing['deleted'] or existing['id'] in seen_creators):issue(i,'Archived or repeated profile; no changes');continue
            if not rid:rid=key();seen.add(rid);setcell(i,idx,rid)
            if not existing:
                uid=m.save(c,d,extra=extra,source=source+' / row '+str(i)); result['inserted']+=1
                app=dict(d); sheet={k:d[k] for k in cols}
            else:
                uid=existing['id']; app={k:existing[k] for k in m.FIELDS}; sheet={k:d[k] for k in cols}; before=app.copy()
                baseline=json.loads(link['baseline']) if link else {}
                if not baseline:
                    # Initial enrollment: existing nonblank sheet values win; blanks preserve app values.
                    for k in cols:
                        if str(raw[k]).strip():app[k]=sheet[k]
                else:
                    for k in cols:
                        if k not in baseline: # Newly mapped field: require manual agreement or nonblank sheet value.
                            if str(raw[k]).strip():app[k]=sheet[k]
                            continue
                        ba,bs=baseline[k]; av,sv=app[k],sheet[k]
                        ac,sc=av!=ba,sv!=bs
                        if ac and sc and av!=sv:
                            issue(i,'Both sides changed '+k+'; make the values agree or revert one side.',creator_id=uid,row_key=rid,field=k,app_value=av,sheet_value=sv);continue
                        if sc:app[k]=sv
                        elif ac and av!=sv:
                            setcell(i,cols[k],av);sheet[k]=av;result['pushed']+=1
                # Validate merged social identities before saving, no unsafe partial row writes.
                try:
                    for k in ('instagram','youtube'):
                        if app[k] and c.execute('SELECT 1 FROM creators WHERE id<>? AND '+k+'=? COLLATE NOCASE',(uid,app[k])).fetchone():raise ValueError('Merged social identity already exists')
                    if not (app['instagram'] or app['youtube']):raise ValueError('At least one social link required')
                except ValueError:raise ValueError('Two-way sync aborted: merged social identity needs review.')
                extras={**json.loads(existing['extra'] or '{}'),**extra}
                if before!=app or extras!=json.loads(existing['extra'] or '{}'):
                    m.save(c,app,uid,extra=extras,source=source+' / row '+str(i));result['updated']+=1
                else:result['duplicates']+=1
            # Keep prior baselines for actual simultaneous conflicts; otherwise record both sides.
            old=json.loads(link['baseline']) if link else {}
            baseline={k:old[k] if k in old and app[k]!=old[k][0] and sheet[k]!=old[k][1] and app[k]!=sheet[k] else [app[k],sheet[k]] for k in cols}
            c.execute('INSERT INTO cv_links(creator_id,source_id,row_key,baseline) VALUES(?,?,?,?) ON CONFLICT(creator_id) DO UPDATE SET baseline=excluded.baseline',(uid,s['id'],rid,json.dumps(baseline)))
            c.execute('INSERT INTO creator_sources(creator_id,source,tab,row_number,raw) VALUES(?,?,?,?,?) ON CONFLICT(creator_id,source,tab) DO UPDATE SET row_number=excluded.row_number,raw=excluded.raw',(uid,source,m.tab_key(s['range_name']),i,json.dumps({'fields':raw,'extra':extra},ensure_ascii=False)))
            seen_creators.add(uid)
        for link in links.values():
            if link['creator_id'] in seen_creators:continue
            if link['row_key'] in seen:continue # row was present but invalid
            if json.loads(link['baseline']):issue('—','Linked row missing; not recreated or deleted. Restore its CreatorVault ID.');continue
            r=c.execute('SELECT * FROM creators WHERE id=? AND deleted=0',(link['creator_id'],)).fetchone()
            if not r:continue
            if not any(r[k] for k in ('instagram','youtube') if k in cols):issue('—','New profile has no social link supported by destination sheet');continue
            row=['']*len(headers);row[idx]=link['row_key']
            for k,j in cols.items():row[j]=r[k] if r[k] is not None else ''
            additions.append(row);result['appended']+=1
            c.execute('UPDATE cv_links SET baseline=? WHERE creator_id=?',(json.dumps({k:[r[k],r[k]] for k in cols}),r['id']))
        if changes or additions:
            # Detect edits / sorting between initial read and write. Sheets has no atomic compare-and-set.
            if fetch(s)!=values:raise ValueError('Two-way sync postponed: sheet changed during processing. Retry after edits finish.')
            # Bounded write batches. No automatic HTTP retries for ambiguous append responses.
            for i in range(0,len(changes),500):write(s,changes[i:i+500])
            for i in range(0,len(additions),500):append(s,additions[i:i+500])
    return result
