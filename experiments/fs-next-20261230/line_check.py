"""Read-only comparison of same-line traffic and first-row retirement spans."""
from build import OUT,save,headroom
from analyze_sw import read
import struct
from collections import Counter

def compare(d):
    lo,hi=[x['tick'] for x in read(d/'fs-events.json') if x['name'] in ('warmup_complete','measurement_complete')]
    v0=int(read(d/'receipt.json')['params']['MEASURE_VECTOR_BASE'],16)
    addr={}; cmds=[]; issue={}; returns={}; q={}; seen=set(); totals=Counter()
    lines={}; first={}; retries=Counter()
    with (d/'events.log').open('rb') as f:
        for buf in iter(lambda:f.read(48*65536),b''):
            for code,t,a,b,c,h in struct.iter_unpack('<6Q',buf):
                if not lo<=t<hi:continue
                if code==97:addr[a]=b,c,h,t
                if code==99:cmds.append((a,t))
                if code==81 and b in addr and addr[b][2]==v0 and not h:
                    assert a not in q
                    q[a]=t
                if code==84:retries[a]+=1
                if code==76:
                    first.setdefault(b,c)
                    if c==1:lines.setdefault(b,t)
                    if c==0 and a in q:
                        assert a not in issue
                        issue[a]=t,b
                        if b in lines:totals['prior_pf_same_line']+=1
                        if first[b]==1:totals['line_led_by_pf']+=1
                        if b in seen:totals['earlier_pf_return']+=1
                if code==82:
                    if a in issue and issue[a]==(c,b):returns[a]=t
                    elif b in lines and c==lines[b]:seen.add(b)
    assert len(q)==len(issue)==len(returns)==75186
    totals.update(first_row_missed=len(q),retries=sum(retries[a] for a in q),demand_lines=len({p for _,p in issue.values()}),
                  pf_led_demand_lines=sum(first[p]==1 for p in {p for _,p in issue.values()}))
    for a in q:
        start=issue[a][0];end=returns[a]
        totals['q_to_leaf_ticks']+=start-q[a]
        totals['leaf_ticks']+=end-start
        totals['q_to_return_ticks']+=end-q[a]
    i=0;tiles=[]
    while i<len(cmds):
        seq,_=cmds[i];va,stride,vec,t=addr[seq];assert vec==v0
        for j in range(4):
            assert addr[cmds[i+j][0]][:3]==(va+32*j*stride,stride,v0)
        tiles.append((va,stride))
        totals['first_row_span_ticks']+=cmds[i+3][1]-t
        totals['remaining_ticks']+=cmds[i+stride//16-1][1]-cmds[i+3][1]
        i+=stride//16
    assert len(tiles)==592 and i==len(cmds)
    totals['stripes']=len(tiles)
    totals['other_ticks']=hi-lo-totals['first_row_span_ticks']-totals['remaining_ticks']
    return tiles,dict(totals)

if __name__=='__main__':
    assert headroom()
    a,x=compare(OUT/'moe-next')
    b,y=compare(OUT/'moe-tail')
    assert a==b and not (OUT/'line-check.json').exists()
    save(OUT/'line-check.json',dict(next=x,tail=y))
    print(x,y)
