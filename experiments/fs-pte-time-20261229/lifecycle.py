"""Only MMU and memory events are analyzed. Addresses remain on host."""
from pathlib import Path
from collections import defaultdict,Counter
from array import array
from bisect import bisect_left,bisect_right
import struct,gzip,csv,sys,json,re
from analyze import read

def table(p,rows):
    with gzip.open(p,'wt',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

def scan(d,out):
    control=d.name in ('qwen','moe')
    assert read(d/'receipt.json')['status']=='verified'
    start,end=[r['tick'] for r in read(d/'fs-events.json') if r['name'] in ('warmup_complete','measurement_complete')]
    raw=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
    vals={s:int(n) for s,n in re.findall(r'^(\S+)\s+(\d+)\s',raw,re.M)}
    def walker(n):return vals['board.processor.switch.core.mmu.research_walker.'+n]
    def ticks(t):return t-start if t!=None else None
    def nextof(v,lo):
        i=bisect_left(v,lo)
        return v[i] if i<len(v) else None
    def lastof(v,t):
        i=bisect_right(v,t)
        return v[i-1] if i else 0
    def firstof(v,t):
        i=bisect_left(v,(t,))
        return v[i] if i<len(v) else None
    pred=defaultdict(list); demand=defaultdict(lambda:array('Q'))
    leaf=defaultdict(list); ret={}; regions={}; epoch=[0]
    evicts=defaultdict(list); fills=defaultdict(list); dram=defaultdict(list)
    inject=[]; access={}; context=set(); consumed={}
    counts=Counter(); fmt=struct.Struct('<6Q')
    def record(vpn,pa):
        assert (vpn>>3)%64==pa%64
        assert regions.setdefault(vpn>>9,pa>>6)==pa>>6
    with (d/'events.log').open('rb') as f:
        while buf:=f.read(fmt.size*65536):
            for code,t,a,b,c,h in fmt.iter_unpack(buf):
                tag=chr(code)
                if control and tag not in ('P','Q','L','R','I'):continue
                if t>=end:continue
                if t>=start:counts[tag]+=1
                if tag=='Q':
                    if t>=start:demand[a].append(t)
                elif tag=='P':
                    if t>=start:
                        pred[a].append(t)
                        context.add(c)
                elif tag=='I':epoch.append(t)
                elif tag=='L':
                    if t>=start:
                        record(a,b)
                        leaf[b].append((t,a,-1 if control else c))
                        context.add(h)
                elif tag=='R':ret[a,c]=t
                elif tag=='B':
                    if t>=start:record(a,b)
                    consumed[b,t]=a
                elif tag=='S':
                    if t>=start:inject.append((t,a,b,c,h))
                elif tag in ('H','J','K'):access[a,t]=tag
                elif tag=='E':evicts[a].append(t)
                elif tag=='F':fills[a].append((t,b,c,h))
                elif tag=='D':dram[a].append((b,c,h))
    print(d.name,counts,'spaces',len(context),flush=True)
    assert counts['P']==walker('spp_edges') and counts['L']==walker('leaf_reads') and len(context)==1
    if not control:
        assert counts['S']==walker('bp_sent') and counts['B']==walker('bp_consumed')
        prefix='board.cache_hierarchy.l2.'
        for tag,name in [('K','overallMshrMisses'),('H','overallHits')]:
            assert counts[tag]==vals.get(prefix+name+'::cache_hierarchy.pt_base_pf',0),(name,counts[tag])
        assert counts['K']+counts['H']+counts['J']==counts['S']
    # First compulsory normal read per physical line in the ROI. Only
    # predictions whose exact VPN is later demanded qualify for correct_dp.
    first=[]
    for pa,v in leaf.items():
        l,vpn,role=v[0]
        lo=max(start,lastof(epoch,l))
        hi=nextof(epoch,l+1) or end
        predictions=[];correct=[]
        for j in range(vpn&~7,(vpn&~7)+8):
            p=nextof(pred.get(j,()),lo)
            if p is None or p>=hi:continue
            predictions.append(p)
            q=nextof(demand.get(j,()),p)
            if q!=None and q<hi:correct.append((p,q,j))
        p,q,j=min(correct,default=(None,None,None))
        dpv=nextof(pred.get(vpn,()),lo)
        if dpv!=None and dpv>=hi:dpv=None
        qv=nextof(demand.get(vpn,()),dpv) if dpv!=None else None
        if qv!=None and qv>=hi:qv=None
        first.append(dict(line=len(first)+1,leaf=ticks(l),role=role,raw=ticks(min(predictions,default=None)),
            correct_dp=ticks(p),query=ticks(q),direct=int(j==vpn) if j!=None else None,
            same_dp=ticks(dpv),same_q=ticks(qv),response=ticks(ret.get((vpn,l)))))
    out.mkdir(exist_ok=True,parents=True)
    table(out/'first.csv.gz',first)
    diag=dict(events=counts,lines=len(first),spaces=len(context),cycle_ticks=286)
    if not control:
        rows=[];index={}; ctr=Counter()
        # Preserve individual transactions on the same physical line.
        for s,pa,vpn,b,src in inject:
            assert consumed[pa,b]==vpn
            kind=access[pa,s]
            ctr[kind]+=1
            ev=evicts[pa]
            lo=max(start,lastof(epoch,b),lastof(ev,b))
            p=nextof(pred.get(vpn,()),lo)
            if p==None or p>b:p=None
            q=nextof(demand.get(vpn,()),p) if p!=None else None
            stop=nextof(epoch,b+1) or end
            if q!=None and q>=stop:q=None
            # Ends at the next PT invalidation, not only the end of the ROI.
            # Retain a later use past eviction but never label it timely.
            # For a new L2 miss the current residency begins after the last
            # invalidation. Count previous Walker traffic explicitly.
            boundary=max(start,lastof(ev,s),lastof(epoch,s))
            L=firstof(leaf[pa],boundary)
            if L and L[0]>=stop:L=None
            l,j,role=L or (None,None,None)
            eviction=nextof(ev,s+1)
            fill=firstof(fills[pa],s)
            ready=queue=command=done=None
            if kind=='K':
                if fill and fill[2]==src and (eviction==None or fill[0]<=eviction):
                    ready=fill[1]
                    ctr['fills']+=1
                    ctr['temporary']+=fill[3]
                    dr=firstof(dram[pa],s)
                    if dr and dr[2]<=fill[0]:
                        queue,command,done=dr
                        ctr['dram']+=1
                else:ctr['unresolved']+=1
            before=int(l!=None and l<=s)
            gone=bool(ready!=None and eviction!=None and eviction<stop and eviction>=ready and l!=None and eviction<l)
            valid=bool(l!=None and ready!=None)
            # Also record a strictly later Walker access when the first
            # requester was already ahead of the prefetch.
            later=firstof(leaf[pa],s+1)
            if later and later[0]>=stop:later=None
            state=kind
            if kind=='K':
                if ready==None:state='unresolved'
                elif l==None:state='censored'
                elif before:state='walker_first'
                elif gone:state='lost_residency'
                elif l==ready:state='tie'
                elif l>ready:state='timely'
                elif p==None:state='left_censored'
                elif l-p>=ready-s:state='schedule'
                elif command!=None and l-p>=ready-s-(command-queue):state='queue_sensitive'
                else:state='short_or_service'
            ctr['state_'+state]+=1
            rows.append(dict(event=len(rows)+1,line=index.setdefault(pa,len(index)+1),vpn_slot=vpn%8,
                leaf_slot=j%8 if j!=None else None,role=role,kind=kind,state=state,
                p=ticks(p),b=ticks(b),s=ticks(s),f=ticks(ready),q=ticks(q),l=ticks(l),
                later=ticks(later[0] if later else None),prior=int(before),entry=ticks(queue),cmd=ticks(command),done=ticks(done),evict=ticks(eviction),
                first_response=ticks(ret.get((j,l))),lost=int(gone),cross_eviction=int(boundary>b)))
        print(ctr,flush=True)
        assert ctr['K']==counts['K'] and ctr['J']==counts['J'] and ctr['H']==counts['H']
        assert ctr['dram']<=counts['D']+2
        diag['joined']=ctr
        table(out/'sends.csv.gz',rows)
    (out/'audit.json').write_text(json.dumps(diag,indent=2)+'\n')
if __name__=='__main__':scan(Path(sys.argv[1]),Path(sys.argv[2]))
