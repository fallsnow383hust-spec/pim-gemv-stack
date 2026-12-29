"""Pooled request CDFs for each workload and arm. All intervals in CPU cycles."""
import csv,io,gzip,json,math,sys
from collections import Counter
from pathlib import Path
def read(p):return json.loads(p.read_bytes())
def vals(p):
    with gzip.open(p,'rt') as f:
        for row in csv.DictReader(f):
            yield {k:(v if k in ('state','kind') else (int(v) if v else None)) for k,v in row.items()}
def quantiles(xs):
    xs=sorted(xs)
    return [len(xs)]+[round(xs[math.ceil(p*len(xs)/100)-1]/286,4) if xs else '' for p in (25,50,75,90,99)]
def analysis(folder,write=False):
    path=folder/'joined'
    all_d=[];summary={};header=['workload','mode','scope','metric','n','p25','p50','p75','p90','p99']
    cdfs=io.StringIO()
    cw=csv.writer(cdfs,lineterminator='\n')
    cw.writerow(['workload','mode','scope','metric','ticks','cycles','cumulative','n','cdf'])
    for name in ('qwen','moe'):
        for mode in ('h8','w16','lossless'):
            p=path/(name+('' if mode=='h8' else '-'+mode))
            aud=read(p/'audit.json')
            totals=summary[name+'-'+mode]=dict()
            first=list(vals(p/'first.csv.gz'))
            assert len(first)==aud['lines']
            def dist(scope,metric,rows,early,late):
                xs=[r[late]-r[early] for r in rows if r[late]!=None and r[early]!=None]
                all_d.append([name,mode,scope,metric,*quantiles(xs)])
                seen=0
                for v,c in sorted(Counter(xs).items()):
                    seen+=c
                    cw.writerow([name,mode,scope,metric,v,round(v/286,6),seen,len(xs),round(seen/len(xs),9)])
            totals['distinct_leaf_lines']=len(first)
            totals['correct_first']=sum(r['correct_dp']!=None for r in first)
            totals['first_pred_late']=sum(r['correct_dp']!=None and r['correct_dp']>=r['leaf'] for r in first)
            for metric,early,late in [('correct_dp_to_q','correct_dp','query'),('correct_dp_to_leaf','correct_dp','leaf'),('raw_to_leaf','raw','leaf'),('leaf_to_r','leaf','response'),('same_dp_to_q','same_dp','same_q')]:
                dist('first_line',metric,first,early,late)
            if mode=='h8':continue
            sends=list(vals(p/'sends.csv.gz'))
            new=[r for r in sends if r['kind']=='K']
            matched=[r for r in new if r['f']!=None and r['l']!=None]
            led=[r for r in matched if r['s']<r['l']]
            for r in sends:
                if r['p']!=None:assert r['p']<=r['b']<=r['s']
                if r['entry']!=None:assert r['s']<=r['entry']<=r['cmd']<=r['done']<=r['f']
                if r['f']!=None and r['p']!=None and r['l']!=None:
                    assert r['l']-r['f']==(r['l']-r['p'])-(r['s']-r['p'])-(r['f']-r['s'])
            totals.update(sent=len(sends),new=len(new),matched=len(matched),led=len(led),
                          states=dict(Counter(r['state'] for r in sends)),all_first=sum(r['prior'] for r in sends),
                          sent_prior_no_leaf=sum(r['l']==None for r in sends),drams=sum(r['cmd']!=None for r in new))
            assert len(sends)==aud['events']['S'] and len(new)==aud['events']['K']
            for scope,rows in [('all_sends',sends),('new',new),('matched',matched),('led',led),
                               ('correct',[r for r in led if r['q']!=None]),('same',[r for r in led if r['vpn_slot']==r['leaf_slot']]),
                               ('sibling',[r for r in led if r['vpn_slot']!=r['leaf_slot']]),
                               ('demand',[r for r in led if r['role'] in (0,2)]),('spec',[r for r in led if r['role']==1])]:
                timely=[r for r in rows if r['state']=='timely']
                early=[r for r in rows if r['f']!=None and r['l']!=None and r['f']<r['l']]
                totals[scope+'_counts']=dict(n=len(rows),early=len(early),timely=len(timely),lost=sum(r['lost'] for r in rows),
                    in_flight=sum(r['f']!=None and r['l']!=None and r['s']<r['l']<r['f'] for r in rows),
                    tie=sum(r['state']=='tie' for r in rows),promoted=sum(r['role']==2 for r in rows),
                    states=dict(Counter(r['state'] for r in rows)))
                for metric,early,late in [('dp_to_q','p','q'),('dp_to_leaf','p','l'),('dp_to_trigger','p','b'),
                        ('trigger_to_send','b','s'),('dp_to_send','p','s'),('send_to_fill','s','f'),
                        ('send_to_leaf','s','l'),('slack','f','l'),('dram_queue','entry','cmd'),
                        ('dram_service','cmd','done'),('send_to_dram','s','entry'),('dram_to_fill','done','f')]:
                    dist(scope,metric,rows,early,late)
    ss=io.StringIO()
    w=csv.writer(ss,lineterminator='\n')
    w.writerow(header);w.writerows(all_d)
    for file,data in [('metrics.csv',ss.getvalue()),('counts.json',json.dumps(summary,indent=2)+'\n'),('cdf.csv.gz',cdfs.getvalue())]:
        dst=folder/file
        if write:dst.write_bytes(gzip.compress(data.encode(),mtime=0) if file.endswith('gz') else data.encode())
        else:assert (gzip.decompress(dst.read_bytes()) if file.endswith('gz') else dst.read_bytes()).decode().replace('\r\n','\n')==data
    return summary
if __name__=='__main__':analysis(Path(sys.argv[1]),'--save' in sys.argv)
