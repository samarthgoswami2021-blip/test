import sys, sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main,classification_v6 as cl,backups_v6 as b
from fastapi.testclient import TestClient
H={'X-CreatorVault':'1'}

def test_suggestions():
    assert cl.inferred('',{'Content themes':'streetwear and styling tips'})=='Fashion'
    assert cl.inferred('',{'Contact email':'fitness@example.com'})=='Uncategorized'
    assert {x['category'] for x in cl.suggest('sketch comedy and pilates')}=={'Comedy','Fitness'}
    assert cl.inferred('')=='Uncategorized'

def test_v6_review_backup(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'creators.db');monkeypatch.setattr(main,'SETUP',tmp_path/'key');monkeypatch.setattr(main,'sync_loop',lambda stop:stop.wait());monkeypatch.setattr(main,'backup_loop',lambda stop:stop.wait())
    monkeypatch.setenv('CREATORVAULT_BACKUP_KEEP','2');monkeypatch.delenv('CREATORVAULT_BACKUP_DIR',raising=False)
    with TestClient(main.app,headers=H) as c:
        assert c.get('/api/backups').status_code==401
        assert c.post('/api/setup',json={'key':main.SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        data=b'Name,Instagram Link,Content themes\nA,@a_creator,streetwear\nB,@b_creator,\n'
        assert c.post('/api/import',files={'file':('test.csv',data)}).json()['inserted']==2
        assert c.get('/api/creators?category=Fashion').json()['total']==1
        r=c.get('/api/category-review').json();assert r['total']==1
        x=r['items'][0];url='/api/category-review/'+str(x['id'])
        assert c.post(url,json={'category':'Fitness','previous_category':'bad'}).status_code==409
        assert c.post(url,json={'category':'Fitness','previous_category':x['category']}).status_code==200
        assert c.get('/api/category-review').json()['total']==0
        for i in range(3):assert c.post('/api/backups').status_code==200
        r=c.get('/api/backups').json();assert len(r['files'])==2
        path=Path(r['folder'])/r['files'][0]['name']
        with sqlite3.connect(path) as db:assert db.execute('SELECT count(*) FROM creators').fetchone()[0]==2
        assert b.create(main.DB,automatic=True) is None
        inv=c.post('/api/team/invite',json={'email':'view@example.com','role':'viewer'}).json()
        token=inv['path'].split('invite=')[1]
        c.post('/api/logout');assert c.post('/api/accept',json={'token':token,'email':'view@example.com','name':'Viewer','password':'securepassword!'}).status_code==200
        assert c.get('/api/backups').status_code==403
        assert c.post('/api/backups').status_code==403
        assert c.get('/api/category-review').status_code==403
