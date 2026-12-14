import sys, sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main,final_features as ff,offsite_backup
from fastapi.testclient import TestClient
H={'X-CreatorVault':'1'}

def test_final_features(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'db.sqlite');monkeypatch.setattr(main,'SETUP',tmp_path/'key')
    monkeypatch.setattr(main,'sync_loop',lambda stop:stop.wait());monkeypatch.setattr(main,'backup_loop',lambda stop:stop.wait())
    monkeypatch.setenv('CV_OLLAMA_MODEL','local-test');monkeypatch.setattr(ff,'local_model',lambda prompt,schema: {'categories':['Fashion','INVALID']} if 'description' in prompt else {'category':'Fashion','minimum':50000,'budget':10000,'platform':'instagram','sql':'ignored'})
    sent=[]
    def fake_mail(email,path):sent.append((email,path));return 'sent'
    monkeypatch.setattr(ff,'send_invitation',fake_mail)
    with TestClient(main.app,headers=H) as c:
        assert c.get('/healthz').json()=={'ok':True}
        assert c.get('/api/features').status_code==401
        assert c.post('/api/setup',json={'key':main.SETUP.read_text(),'name':'Owner','email':'owner@example.com','password':'securepassword!'}).status_code==200
        assert c.post('/api/import',files={'file':('demo.csv',b'Name,Instagram Link,Category,Content themes,Original fee\nOne,@one,Fashion,streetwear,1000\n')}).json()['inserted']==1
        x=c.get('/api/creators').json()['items'][0]; uid=x['id']; assert x['extra']['Original fee']=='1000'
        assert c.patch(f'/api/creators/{uid}',json={'custom_fields':{'Manager':'Test manager'}}).status_code==200
        x=c.get('/api/creator-detail/'+str(uid)).json();assert x['extra']['Custom: Manager']=='Test manager' and x['extra']['Original fee']=='1000'
        assert c.get('/api/creators?q=Test+manager').json()['total']==1
        assert c.patch(f'/api/creators/{uid}',json={'custom_fields':[]}).status_code==400
        assert c.post('/api/ai/search',json={'query':'fashion under 10k'}).json()['filters']=={'category':'Fashion','minimum':50000,'budget':10000,'platform':'instagram'}
        assert c.post('/api/ai/category/'+str(uid)).json()['categories']==['Fashion']
        assert c.get('/api/sync/conflicts').json()==[]
        name=c.post('/api/backups').json()['name'];r=c.get('/api/backups/'+name+'/download');assert r.status_code==200 and r.content.startswith(b'SQLite format 3')
        offsite_backup.snapshot(main.DB,tmp_path/'snapshot.db')
        with sqlite3.connect(tmp_path/'snapshot.db') as db:assert db.execute('select count(*) from creators').fetchone()[0]==1
        r=c.post('/api/team/invite',json={'email':'viewer@example.com','role':'viewer','send_email':True}).json();assert r['delivery']=='sent' and sent==[('viewer@example.com',r['path'])]
        c.post('/api/logout');assert c.post('/api/accept',json={'token':r['path'].split('=')[1],'email':'viewer@example.com','password':'securepassword!','name':'Viewer'}).status_code==200
        assert c.get('/api/sync/conflicts').status_code==403
        assert c.get('/api/backups/'+name+'/download').status_code==403
        assert c.patch(f'/api/creators/{uid}',json={'custom_fields':{}}).status_code==403
        assert c.post('/api/ai/category/'+str(uid)).status_code==403

def test_mail_configuration(monkeypatch):
    monkeypatch.setenv('CV_SMTP_HOST','smtp.example');monkeypatch.setenv('CV_SMTP_FROM','invites@example.com');monkeypatch.setenv('CV_PUBLIC_URL','http://example.com');assert not ff.mail_ready();assert ff.send_invitation('test@example.com','/?invite=test')=='not_configured'
    monkeypatch.setenv('CV_PUBLIC_URL','https://example.com');assert ff.mail_ready()
