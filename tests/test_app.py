import os,tempfile,io,csv,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
_tmp=tempfile.TemporaryDirectory()
os.environ['CREATORVAULT_DATA']=_tmp.name
import main
from main import app, SETUP
from fastapi.testclient import TestClient
from openpyxl import Workbook
H={'X-CreatorVault':'1'}

def test_configured_setup_key(monkeypatch,tmp_path):
    key='render-demo-setup-key-'+'x'*32
    setup_file=tmp_path/'setup-key.txt'
    monkeypatch.setattr(main,'DB',tmp_path/'creators.db')
    monkeypatch.setattr(main,'SETUP',setup_file)
    monkeypatch.setenv('CREATORVAULT_SETUP_KEY',key)
    main.init()
    assert setup_file.read_text() == key
    response=main.setup({'key':key,'name':'Owner','email':'owner@example.com','password':'securepassword!'})
    assert response.status_code == 200
    assert not setup_file.exists()

def test_workspace():
    with TestClient(app,headers=H) as c:
        assert c.get('/api/creators').status_code==401
        assert c.post('/api/setup',json={'key':'wrong'}).status_code==403
        assert c.post('/api/setup',json={'key':SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        assert c.get('/api/me').json()['role']=='owner'
        assert c.post('/api/setup',json={}).status_code==409
        assert c.post('/api/creators',headers={'X-CreatorVault':'0'},json={'name':'Denied'}).status_code==403
        r=c.post('/api/creators',json={'name':'Test Fashion','instagram':'@test_fashion_demo','category':'Fashion','city':'Delhi','followers':'85K','price':'15000'}); assert r.status_code==200,r.text
        id=r.json()['id']
        assert c.post('/api/creators',json={'name':'Duplicate','instagram':'https://www.instagram.com/TEST_FASHION_DEMO/?x=1'}).status_code==409
        assert c.post('/api/creators',json={'instagram':'https://evil.example/abc'}).status_code==400
        assert c.get('/api/creators',params={'q':'Test Fashion','city':'Delhi','minimum':50000}).json()['total']==1
        assert c.patch(f'/api/creators/{id}',json={'followers':'100K'}).status_code==200
        assert c.post(f'/api/creators/{id}/favorite').json()['favorite']
        assert c.get('/api/creators?favorite=true').json()['total']==1
        assert c.delete(f'/api/creators/{id}').status_code==200
        assert c.get('/api/creators?deleted=true').json()['total']==1
        assert c.post(f'/api/creators/{id}/restore').status_code==200
        wb=Workbook();ws=wb.active;ws.title='Instagram';ws.append(['Influencer Name','Instagram Link','Niche','Location','Followers','Brand history']);ws.append(['Sample 1','@test_one','Beauty','Mumbai','1.2L','Demo']);ws.append(['Dup','@test_fashion_demo','Fashion','Delhi',50000,'']);ws.append(['Bad','https://invalid.com/test','Fashion','Delhi',50000,'']);ws=wb.create_sheet('YouTube');ws.append(['Name','YouTube Link','Subscribers']);ws.append(['Video Creator','https://youtube.com/@demo_channel',200000]);b=io.BytesIO();wb.save(b)
        r=c.post('/api/import',files={'file':('demo.xlsx',b.getvalue())});assert r.status_code==200,r.text;assert (r.json()['inserted'],r.json()['duplicates'],r.json()['invalid'])==(2,1,1)
        assert c.get('/api/creators?q=Sample+1').json()['items'][0]['extra']['Brand history']=='Demo'
        assert c.get('/api/export').status_code==200
        path=c.post('/api/team/invite',json={'email':'viewer@example.com','role':'viewer'}).json()['path']; token=path.split('=')[1]
        with TestClient(app,headers=H) as v:
            assert v.post('/api/accept',json={'token':token,'email':'viewer@example.com','password':'viewerpassword!','name':'Viewer'}).status_code==200
            assert v.post('/api/accept',json={'token':token,'email':'viewer@example.com','password':'viewerpassword!'}).status_code==403
            assert v.get('/api/creators').status_code==200
            assert v.post('/api/creators',json={'name':'No'}).status_code==403
            assert v.get('/api/export').status_code==403
            assert v.get('/api/team').status_code==403
            uid=v.get('/api/me').json()['id'];assert c.patch('/api/team/'+str(uid),json={'active':False}).status_code==200
            assert v.get('/api/me').status_code==401
        b=io.StringIO();w=csv.writer(b);w.writerow(['Name','Instagram Link','Category','City','Followers']);
        for i in range(50000):w.writerow([f'Load Creator {i}',f'@load_test_{i}','Fashion' if i%2==0 else 'Fitness','Delhi' if i%3==0 else 'Mumbai',10000+i])
        t=time.perf_counter();r=c.post('/api/import',files={'file':('load.csv',b.getvalue().encode())});assert r.status_code==200,r.text;assert r.json()['inserted']==50000;print('50,000-row CSV import seconds:',round(time.perf_counter()-t,3))
        t=time.perf_counter();r=c.get('/api/creators',params={'q':'Load Creator','category':'Fashion','city':'Delhi','minimum':50000,'limit':25});assert r.status_code==200,r.text;assert r.json()['total']>0 and len(r.json()['items'])==25;print('Filtered search seconds:',round(time.perf_counter()-t,3))
        assert c.get('/api/stats').json()['total']==50003
        assert c.get('/api/activity').status_code==200
        assert c.post('/api/logout').status_code==200
        assert c.get('/api/me').status_code==401
        assert c.post('/api/login',json={'email':'owner@example.com','password':'securepassword!'}).status_code==200
