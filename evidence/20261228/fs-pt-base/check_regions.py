"""Check aggregate replay against the original public run evidence without the private trace."""
from pathlib import Path
import json, zipfile, re, sys

def verify(d):
    result=json.loads((d/'regions.json').read_bytes())
    prev=d.parent/'fs-dp-lines'
    h=result['hist']
    c=result['hits']
    old=json.loads((prev/'lines.json').read_bytes())
    with zipfile.ZipFile(prev/'stats.zip') as z:
        name,=[s for s in z.namelist() if s.endswith('stats.txt')]
        stats=z.read(name).decode().split('End Simulation Statistics')[0]
    w={k:int(v) for k,v in re.findall(r'research_walker\.(\w+)\s+(\d+)\s',stats)}
    assert sum(h['roi'].values())*286==result['hi']-result['lo']
    assert sum(h['busy'].values())==old['all_busy']['cycles']
    assert sum(h['full'].values())==old['full']['cycles']==sum(h['pf_full'].values())
    assert result['totals']['pure_slots']==old['all_busy']['pure_slots']
    assert result['totals']['slots']==old['all_busy']['slots']
    assert result['events']['L']==result['events']['R']==w['leaf_reads']
    for g,k in [('raw','edges'),('admit','candidates'),('suppressed','redundant'),
                ('rejected','queue_full'),('started_at_generation','started'),('started_at_launch','started')]:
        assert c[g]['count']==w['spp_'+k]
    for k in c['fresh']:
        assert c['admit'].get(k,0)+c['rejected'].get(k,0)==c['fresh'][k]
        assert c['fresh'][k]+c['suppressed'].get(k,0)==c['raw'][k]
    for g in ('raw','admit','fresh'):
        for n in (32,64,128):
            assert sum(h[g+'_'+str(n)].values())==c[g]['count']-n+1
    for g,row in c.items():
        for m in ('issue','response','cold','write_only'):
            assert row[m+'_seen']==row[m+'_earlier']<=row['count']
            for n in (1,2,4,5,6,7,8,16,32):
                assert row[m+'_'+str(n)]<=row[m+'_seen']
        assert row['issue_seen']+row.get('future_first_L',0)<=row['count']
    for k,row in result['transitions'].items():
        assert sum(row.values())==c['started_at_launch']['count']
        assert row['11']+row.get('10',0)==c['started_at_generation'][k]
        assert row['11']+row.get('01',0)==c['started_at_launch'][k]
    print('PASS',c['fresh']['count'],c['fresh']['issue_8'],c['fresh_after_full']['issue_8'])

if __name__=='__main__':
    verify(Path(sys.argv[1]))
