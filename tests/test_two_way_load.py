"""Synthetic Google transport: measures database/merge logic, not network performance."""
import sys,copy,re,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main,sync_v5

def test_two_way_50000(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DB',tmp_path/'db.sqlite');monkeypatch.setattr(main,'SETUP',tmp_path/'key');main.init()
    rows=[['Name','Instagram Link','Followers','Category','Price','CreatorVault ID']]+[[f'Creator {i}',f'@cv_test_{i}',i,'Fashion',1000,''] for i in range(50000)]
    monkeypatch.setattr(sync_v5,'fetch',lambda s:copy.deepcopy(rows))
    def write(s,changes):
        for ch in changes:
            col,num=re.search(r'!([A-Z]+)(\d+)$',ch['range']).groups();rows[int(num)-1][ord(col)-65]=ch['values'][0][0]
    monkeypatch.setattr(sync_v5,'write',write)
    with main.db() as c:
        sid=c.execute("INSERT INTO sheet_sources(label,sheet_id,range_name,mode) VALUES('Load','testsheet','Fashion!A1:F','two_way')").lastrowid
    source={'id':sid,'sheet_id':'testsheet','range_name':'Fashion!A1:F'}
    t=time.perf_counter();a=sync_v5.run(source);print('50k two-way initial seconds',round(time.perf_counter()-t,2));assert a['inserted']==50000
    with main.db() as c:
        c.execute("UPDATE creators SET price=2000 WHERE id=1")
    rows[-1][2]=123456
    t=time.perf_counter();b=sync_v5.run(source);print('50k two-way repeat seconds',round(time.perf_counter()-t,2));assert b['inserted']==0 and b['pushed']==1 and b['updated']==1 and b['conflicts']==0;assert rows[1][4]==2000
    with main.db() as c:
        assert c.execute('SELECT count(*) FROM creators').fetchone()[0]==50000
        assert c.execute('SELECT followers FROM creators WHERE id=50000').fetchone()[0]==123456
