import csv,io,time,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
from fastapi.testclient import TestClient
H={'X-CreatorVault':'1'}

def test_automatic_sync(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'creators.db');monkeypatch.setattr(main,'SETUP',tmp_path/'setup-key.txt')
    monkeypatch.setenv('CREATORVAULT_GOOGLE_CREDENTIALS','mock-only.json')
    payload=[b'Name,Instagram Link,Followers,Category\nOne,@demo_sync_1,100,Fashion\nNo link,,100,Beauty\n']
    monkeypatch.setattr(main,'fetch_google_sheet',lambda sid,rng:payload[0])
    def poll(c,id,expected_runs):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            r=c.get(f'/api/sync/sources/{id}/history').json()
            if len(r)>=expected_runs:return r[0]
            time.sleep(.1)
        raise AssertionError('Scheduled sync did not finish')
    with TestClient(main.app,headers=H) as c:
        assert c.post('/api/setup',json={'key':main.SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        p={'label':'Fashion','sheet_id':'mock_sheet_123','range':'Sheet1!A1:Z','mode':'update','interval_minutes':5}
        assert c.post('/api/sync/sources',json={**p,'range':'Sheet1!A1:Z50000'}).status_code==400
        r=c.post('/api/sync/sources',json=p);assert r.status_code==200,r.text;sid=r.json()['id'];assert not r.json()['enabled']
        assert c.post('/api/sync/sources',json=p).status_code==409
        assert c.post(f'/api/sync/sources/{sid}/run').status_code==200
        r=poll(c,sid,1);assert r['result']['inserted']==1 and r['result']['invalid']==1
        assert c.get('/api/stats').json()['total']==1
        payload[0]=b'Name,Instagram Link,Followers,Category\nOne,@demo_sync_1,200,Fashion\nTwo,@demo_sync_2,500,Beauty\n'
        assert c.patch(f'/api/sync/sources/{sid}',json={'enabled':True}).status_code==200
        # No Sync Now call: the worker picks up this enabled source automatically.
        r=poll(c,sid,2);assert r['result']['inserted']==1 and r['result']['updated']==1
        assert c.get('/api/stats').json()['total']==2
        assert c.get('/api/creators?q=One').json()['items'][0]['followers']==200
        assert c.post(f'/api/sync/sources/{sid}/run').status_code==200
        r=poll(c,sid,3);assert r['result']['inserted']==r['result']['updated']==0
        assert c.get('/api/stats').json()['total']==2
        # Removing a row from the sheet does not delete the app record.
        payload[0]=b'Name,Instagram Link,Followers\nOne,@demo_sync_1,200\n'
        assert c.post(f'/api/sync/sources/{sid}/run').status_code==200
        poll(c,sid,4);assert c.get('/api/stats').json()['total']==2
        def bad(*args):raise RuntimeError('secret test credential')
        monkeypatch.setattr(main,'fetch_google_sheet',bad)
        assert c.post(f'/api/sync/sources/{sid}/run').status_code==200
        r=poll(c,sid,5);assert r['status']=='Failed' and 'secret' not in r['message']
        assert c.get('/api/stats').json()['total']==2
        assert c.patch(f'/api/sync/sources/{sid}',json={'enabled':False}).status_code==200
        assert c.get('/api/sync/sources').json()['sources'][0]['enabled']==0
        ids=[r['id'] for r in c.get('/api/creators').json()['items']]
        assert c.post('/api/creators/bulk-edit',json={'ids':ids,'changes':{'city':'Delhi'}}).json()['updated']==2
        assert c.get('/api/creators?city=Delhi').json()['total']==2
        assert c.post('/api/creators/bulk-edit',json={'ids':ids+[999999],'changes':{'city':'Mumbai'}}).status_code==409
        assert c.get('/api/creators?city=Delhi').json()['total']==2
        inv=c.post('/api/team/invite',json={'email':'viewer@example.com','role':'viewer'}).json()['path'].split('=')[1]
        with TestClient(main.app,headers=H) as v:
            assert v.post('/api/accept',json={'token':inv,'email':'viewer@example.com','name':'Viewer','password':'viewerpassword!'}).status_code==200
            assert v.get('/api/sync/sources').status_code==403
            assert v.post(f'/api/sync/sources/{sid}/run').status_code==403
            assert v.post('/api/creators/bulk-edit',json={'ids':ids,'changes':{'city':'Mumbai'}}).status_code==403
        assert c.post('/api/logout').status_code==200
    # Sources survive a server restart. Simulate an overdue scheduled time.
    with main.db() as db:db.execute('UPDATE sheet_sources SET enabled=1,next_run=0 WHERE id=?',(sid,))
    monkeypatch.setattr(main,'fetch_google_sheet',lambda sid,rng:b'Name,Instagram Link,Followers\nThree,@demo_sync_3,400\n')
    with TestClient(main.app,headers=H) as c:
        assert c.post('/api/login',json={'email':'owner@example.com','password':'securepassword!'}).status_code==200
        r=poll(c,sid,6);assert r['result']['inserted']==1
        assert c.get('/api/stats').json()['total']==3
        assert c.delete(f'/api/sync/sources/{sid}').status_code==200
        assert c.get('/api/stats').json()['total']==3

def test_large_sync(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'creators.db');monkeypatch.setattr(main,'SETUP',tmp_path/'setup-key.txt');main.init()
    b=io.StringIO();w=csv.writer(b);w.writerow(['Name','Instagram Link','Followers'])
    for i in range(50000):w.writerow([f'Creator {i}',f'@sync_test_{i}',i])
    data=b.getvalue().encode();t=time.perf_counter()
    r=main.import_records(main.read_rows(data,'google.csv'),'Test',{'id':None},'update',automatic=True)
    assert r['inserted']==50000;print('50k sync import seconds',round(time.perf_counter()-t,2))
    t=time.perf_counter();r=main.import_records(main.read_rows(data,'google.csv'),'Test',{'id':None},'update',automatic=True)
    assert r['duplicates']==50000 and r['inserted']==r['updated']==0;print('50k repeat sync seconds',round(time.perf_counter()-t,2))
