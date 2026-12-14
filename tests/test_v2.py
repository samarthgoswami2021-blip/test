import tempfile, os, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
from fastapi.testclient import TestClient
H={'X-CreatorVault':'1'}

def test_v2(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'creators.db'); monkeypatch.setattr(main,'SETUP',tmp_path/'setup-key.txt')
    with TestClient(main.app,headers=H) as c:
        assert c.post('/api/setup',json={'key':main.SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        id=c.post('/api/creators',json={'name':'Original','instagram':'@demo123','followers':100,'city':'Delhi'}).json()['id']
        sheet=b'Name,Instagram Link,Followers,City,Notes\nUpdated,@demo123,200,,New note\nNew,@demo456,300,Mumbai,\n'
        def imp(preview,mode='update'):
            r=c.post('/api/import',data={'mode':mode,'preview':str(preview).lower()},files={'file':('new.csv',sheet)}); assert r.status_code==200,r.text;return r.json()
        r=imp(True); assert (r['updated'],r['inserted'])==(1,1); assert c.get('/api/stats').json()['total']==1; assert c.get('/api/creators').json()['items'][0]['name']=='Original'
        r=imp(False); assert (r['updated'],r['inserted'])==(1,1); assert c.get('/api/stats').json()['total']==2
        rows=c.get('/api/creators?q=Updated').json()['items']; assert rows[0]['city']=='Delhi' and rows[0]['followers']==200
        assert imp(False,'skip')['duplicates']==2
        cid=c.post('/api/campaigns',json={'name':'Summer Campaign','brand':'Demo Brand'}).json()['id']
        assert c.post(f'/api/campaigns/{cid}/creators',json={'ids':[id]}).json()['added']==1
        assert c.post(f'/api/campaigns/{cid}/creators',json={'ids':[id]}).json()['added']==0
        assert c.get(f'/api/campaigns/{cid}').json()['total']==1
        assert 'Updated' in c.get(f'/api/campaigns/{cid}/export').text
        assert c.patch(f'/api/campaigns/{cid}',json={'name':'Revised','brand':'Demo'}).status_code==200
        assert c.delete(f'/api/creators/{id}').status_code==200
        assert c.get(f'/api/campaigns/{cid}').json()['total']==0
        assert c.post(f'/api/creators/{id}/restore').status_code==200
        assert c.get(f'/api/campaigns/{cid}').json()['total']==1
        token=c.post('/api/team/invite',json={'email':'viewer@example.com','role':'viewer'}).json()['path'].split('=')[1]
        with TestClient(main.app,headers=H) as v:
            assert v.post('/api/accept',json={'token':token,'email':'viewer@example.com','password':'viewerpassword!'}).status_code==200
            assert v.get('/api/campaigns').status_code==200
            assert v.post('/api/campaigns',json={'name':'Forbidden'}).status_code==403
            assert v.post(f'/api/campaigns/{cid}/creators',json={'ids':[id]}).status_code==403
            assert v.get(f'/api/campaigns/{cid}/export').status_code==403
            assert v.post('/api/sheets/import',json={}).status_code==403
        monkeypatch.delenv('CREATORVAULT_GOOGLE_CREDENTIALS',raising=False)
        body={'sheet_id':'https://docs.google.com/spreadsheets/d/abcdef123456/edit','range':'Sheet1!A1:Z100','preview':True}
        assert c.post('/api/sheets/import',json=body).status_code==503
        monkeypatch.setenv('CREATORVAULT_GOOGLE_CREDENTIALS','fake.json')
        monkeypatch.setattr(main,'fetch_google_sheet',lambda sid,rng:b'Name,Instagram Link\nGoogle Demo,@google_demo\n')
        r=c.post('/api/sheets/import',json=body);assert r.status_code==200,r.text;assert r.json()['inserted']==1
        assert c.get('/api/creators?q=Google+Demo').json()['total']==0
        body['preview']=False
        assert c.post('/api/sheets/import',json=body).json()['inserted']==1
        assert c.get('/api/creators?q=Google+Demo').json()['total']==1
        assert c.delete(f'/api/campaigns/{cid}/creators/{id}').status_code==200
        assert c.delete(f'/api/campaigns/{cid}').status_code==200
        assert c.get('/api/creators?q=Updated').json()['total']==1
