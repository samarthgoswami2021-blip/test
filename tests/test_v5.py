import sys,copy,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main,sync_v5
from fastapi.testclient import TestClient
H={'X-CreatorVault':'1'}

def test_two_way(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'db.sqlite');monkeypatch.setattr(main,'SETUP',tmp_path/'key');monkeypatch.setenv('CREATORVAULT_GOOGLE_CREDENTIALS','fake')
    monkeypatch.setattr(main,'sync_loop',lambda stop:stop.wait())
    rows=[['Name','Instagram Link','Followers','Category','Price','CreatorVault ID','Custom detail'],['One','@one',100,'Fashion',1000,'','keep']]
    monkeypatch.setattr(sync_v5,'fetch',lambda s:copy.deepcopy(rows))
    def write(s,changes):
        for ch in changes:
            col,num=re.search(r'!([A-Z]+)(\d+)$',ch['range']).groups();j=ord(col)-65;i=int(num)-1
            while len(rows[i])<=j:rows[i].append('')
            rows[i][j]=ch['values'][0][0]
    monkeypatch.setattr(sync_v5,'write',write)
    monkeypatch.setattr(sync_v5,'append',lambda s,new:rows.extend(copy.deepcopy(new)))
    with TestClient(main.app,headers=H) as c:
        assert c.post('/api/setup',json={'key':main.SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        sid=c.post('/api/sync/sources',json={'label':'Fashion','sheet_id':'mock_sheet123','range':'Fashion!A1:G','mode':'two_way','interval_minutes':5}).json()['id']
        assert c.patch(f'/api/sync/sources/{sid}',json={'enabled':True}).status_code==200
        def run():
            assert c.post(f'/api/sync/sources/{sid}/run').status_code==200
            assert main.run_due_sync();h=c.get(f'/api/sync/sources/{sid}/history').json()[0];assert h['status']!='Failed',h;return h['result']
        assert run()['inserted']==1; assert rows[1][5].startswith('cv-')
        uid=c.get('/api/creators').json()['items'][0]['id']
        assert c.patch(f'/api/creators/{uid}',json={'price':1500}).status_code==200
        rows[1][2]=200
        r=run();assert r['pushed']==1 and rows[1][4]==1500 and rows[1][6]=='keep'
        assert c.get('/api/creators').json()['items'][0]['followers']==200
        # Concurrent edits to same field must not overwrite either side.
        rows[1][4]=2000;c.patch(f'/api/creators/{uid}',json={'price':3000})
        assert run()['conflicts']==1;assert rows[1][4]==2000
        issues=c.get('/api/sync/conflicts').json()[0]['issues'];assert issues[0]['field']=='price' and issues[0]['app_value']==3000 and issues[0]['sheet_value']==2000
        assert c.get('/api/creators').json()['items'][0]['price']==3000
        assert run()['conflicts']==1
        rows[1][4]=3000;assert run()['conflicts']==0
        # New local creator explicitly routed to source.
        r=c.post('/api/creators',json={'name':'Two','instagram':'@two','category':'Fitness','followers':55,'destination_source_id':sid});assert r.status_code==200,r.text
        assert run()['appended']==1;assert run()['appended']==0;assert len(rows)==3
        # Reordering and social-link changes use stable ID, not old row number.
        rows[1],rows[2]=rows[2],rows[1];rows[2][1]='@one_new';assert run()['updated']>=1
        assert c.get('/api/creators?q=one').json()['items'][0]['id']==uid
        # Missing row is not restored/deleted.
        rows.pop();assert run()['conflicts']==1;assert c.get('/api/stats').json()['total']==2
        # New sheet creator arrives.
        rows.append(['Three','@three',99,'Comedy',500,'','']);assert run()['inserted']==1
        assert c.get('/api/stats').json()['total']==3
