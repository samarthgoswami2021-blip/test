import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
from fastapi.testclient import TestClient
H={'X-CreatorVault':'1'}

def test_cupboard_history(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'creators.db');monkeypatch.setattr(main,'SETUP',tmp_path/'setup-key.txt')
    with TestClient(main.app,headers=H) as c:
        assert c.post('/api/setup',json={'key':main.SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        b=b'Name,Instagram Link,Category,Price,Date quoted,Notes\nOne,@one_creator,Fashion Blogger / Lifestyle,10000,2026-01-01,\nTwo,@two_creator,,1000,,Gym workout\nThree,@three_creator,,,,\n'
        r=c.post('/api/import',data={'mode':'update'},files={'file':('creators.csv',b)});assert r.json()['inserted']==3,r.text
        counts={x['name']:x['count'] for x in c.get('/api/stats').json()['category_counts']}
        assert counts=={'Fashion':1,'Lifestyle':1,'Fitness':1,'Uncategorized':1},counts
        one=c.get('/api/creators?category=Fashion').json()['items'][0]; uid=one['id']; assert c.get('/api/creators?category=Lifestyle').json()['total']==1
        assert c.patch(f'/api/creators/{uid}',json={'price':15000}).status_code==200
        h=c.get(f'/api/creators/{uid}/history').json();assert [x['price'] for x in h['prices']]==[15000,10000]
        assert h['sources'][0]['raw']['extra']['Date quoted']=='2026-01-01'
        assert c.get('/api/creators?category=Uncategorized').json()['total']==1
        assert c.post('/api/import',data={'mode':'update','preview':'true'},files={'file':('creators.csv',b)}).status_code==200
        assert len(c.get(f'/api/creators/{uid}/history').json()['prices'])==2

def test_discover_tabs(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'creators.db');monkeypatch.setattr(main,'SETUP',tmp_path/'setup-key.txt')
    monkeypatch.setenv('CREATORVAULT_GOOGLE_CREDENTIALS','mock.json')
    monkeypatch.setattr(main,'fetch_workbook_tabs',lambda sid:{'properties':{'title':'Creator data'},'sheets':[{'properties':{'title':'Fashion','gridProperties':{'columnCount':35}}},{'properties':{'title':"Owner's Fitness",'gridProperties':{'columnCount':26}}},{'properties':{'title':'Hidden','hidden':True}}]})
    with TestClient(main.app,headers=H) as c:
        assert c.post('/api/setup',json={'key':main.SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        r=c.post('/api/sync/discover',json={'sheet_id':'https://docs.google.com/spreadsheets/d/mock_workbook123/edit'}); assert r.status_code==200,r.text
        r=r.json();assert len(r['tabs'])==2 and r['tabs'][0]['range']=="'Fashion'!A1:AI"
        p={'sheet_id':r['sheet_id'],'tabs':[{'label':x['title'],'range':x['range']} for x in r['tabs']],'enabled':False}
        assert c.post('/api/sync/connect-tabs',json=p).json()['connected']==2
        assert c.post('/api/sync/connect-tabs',json=p).json()['connected']==0
        assert all(x['connected'] for x in c.post('/api/sync/discover',json={'sheet_id':r['sheet_id']}).json()['tabs'])
