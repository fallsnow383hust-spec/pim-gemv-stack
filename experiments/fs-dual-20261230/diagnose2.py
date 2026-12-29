"""Offline diagnostics. Physical/virtual addresses and sequence IDs never leave the host."""
from collections import Counter,defaultdict
from pathlib import Path
from bisect import bisect_left,bisect_right
import struct,math,sys,csv,gzip,json,statistics
from analyze import read,extract
from build import save,ROOT,OUT
ctl=ROOT/'fs-pte-time-20261229-v1'
def window(d):
    return [a['tick'] for a in read(d/'fs-events.json') if a['name'] in ('warmup_complete','measurement_complete')]
def stream(d):
    lo,hi=window(d)
    with (d/'events.log').open('rb') as fp:
        for b in iter(lambda:fp.read(48*65536),b''):
            for op,t,a,x,y,z in struct.iter_unpack('<6Q',b):
                if t>=hi:continue
                if t>=lo:yield chr(op),t,a,x,y,z
def mean(x):
    return round(sum(x)/len(x),5) if x else None
def metrics(xs):
    v=sorted(xs)
    if not v:return {'n':0,'avg':None}
    return dict(n=len(v),avg=mean(v),p50=v[(len(v)-1)//2],p90=v[math.ceil(len(v)*.9)-1])
def union(intervals):
    acc=end=0
    for a,b in sorted(intervals):
        acc+=max(0,b-max(a,end));end=max(b,end)
    return acc
def waits(rows):
    # D, X, L, R are in ticks. X strictly after D for an exposed late.
    waits=[(D,X) for D,X,L,R in rows]
    ret=dict(n=len(rows),same812=sum(D-L==8*286 and R-L==12*286 for D,X,L,R in rows),slow=sum(R-L>128*286 for D,X,L,R in rows),
             wait=metrics([(X-D)/286 for D,X in waits]),service=metrics([(R-L)/286 for D,X,L,R in rows]))
    for cut in [0,32,64,128]:
        v=[(a,b) for a,b in waits if b-a>cut*286]
        ret['gt'+str(cut)]={'n':len(v),'sum':sum(b-a for a,b in v)//286,'union':union(v)//286}
    return ret
def history(k):
    d=ctl/k
    assert read(d/'receipt.json')['status']=='verified'
    rid=set(); spans=defaultdict(list);mm=[];active={};late={};ordinals={};addr={};labels={};base={};matched=[];refrows=defaultdict(list);firstq={};pred={}
    seen_q=set()
    for op,t,a,b,c,h in stream(d):
        if op=='I':pred.clear()
        if op=='P':pred.setdefault(a,t)
        if op=='Q' and a not in seen_q:
            seen_q.add(a)
            if a in pred and pred[a]<t:firstq[a]=(t-pred[a])/286
        if op=='A' and k=='moe':addr[a]=(b,c)
        if op=='C' and k=='moe':ordinals[a]=len(ordinals)
        if op=='L':
            rid.add(c)
            assert a not in active
            active[a]=(t,b)
            assert base.setdefault(a>>9,b>>6)==b>>6
        if op=='R':
            assert active.pop(a)==(c,b)
            spans[b].append((c,t))
            if a in late:
                D,s=late.pop(a)
                assert D<=t
                if k=='moe':matched.append((s,a,D-c,t-c,D,t,c))
        if op=='M' and c:mm.append((a,t,b))
        if op=='Q' and not c and a in active:late[a]=(t,b)
    assert len(rid)==1
    cold={a for a,t,r in mm if r in rid and any(l<=t<=u for l,u in spans.get(a,()))}
    if k=='moe':
        for s,v,delta,service,D,R,L in matched:
            b,stride=addr[s]
            col=next(j for j in range(32) if (b+stride*j)>>12==v)
            ident=ordinals[s],col
            assert ident not in labels
            labels[ident]='ref812' if delta==8*286 and service==12*286 else ('refLong' if service>128*286 else 'refOtherShort')
            refrows[labels[ident]].append((D,R,L,R))
            if labels[ident]!='ref812':refrows['refOther'].append((D,R,L,R))
        assert len(labels)==136353 and list(labels.values()).count('ref812')==79705
    assert len(spans)=={'qwen':29862,'moe':24132}[k] and cold
    save(OUT/(k+'-base.json'),dict(ref_return_not_complete={l:waits(v) for l,v in refrows.items()},cold=len(cold),
        raw_lead=metrics(list(firstq.values()))))
    return cold,base,labels
def scan(k,arm,ref):
    cold,base,labels=ref
    d=OUT/(k+'-'+arm)
    rec=read(d/'receipt.json')
    assert rec['status']=='verified' and rec['checkpoint_sha']==read(ctl/k/'receipt.json')['checkpoint_sha']
    r=read(d/'result.json')
    lo,hi=window(d)
    real=arm in ('e3','e4')
    pred={};near={};firstq={};queries={};starts={};demands={};alloc={};orig={};reads={};first={};ordered={};command={}
    fills=defaultdict(list);evict=defaultdict(list);heat=defaultdict(list);access={};seen=Counter();barriers=[];leads={'both':[],'near':[]}
    active_reads=set();overlap=0
    opportunities={};prior={};ret={};cases=[];ctx=set();usage=defaultdict(list);drams=defaultdict(list);firstDemand={}
    # Identify the role of each demand via retired command and column only during analysis.
    for op,t,a,b,c,h in stream(d):
        if op=='a':command[a]=(b,c,h)
        elif op=='c':ordered[a]=len(ordered)
        elif op=='I':
            seen['invalidations']+=1
            barriers.append(t)
            near.clear();pred.clear()
        elif op in ('P','Z'):
            pred.setdefault(a,t)
            if op=='P':near.setdefault(a,t)
        elif op=='N':starts[a]=t
        elif op=='A':
            alloc[a]=t,b,c,starts[a]
        elif op=='Q':
            if a not in firstq:
                for key,ps in [('near',near),('both',pred)]:
                    if a in ps and ps[a]<t:leads[key].append((t-ps[a])/286)
            firstq.setdefault(a,t)
            queries[a]=(t,b,c,h)
        elif op=='Y':
            D,s,col,hit=queries[a]
            A,slot,g,P=alloc[a]
            assert D==t and not hit and (slot,g)==(b,c)
            demands[a]=(D,s,col,A,P,slot,g)
        elif op=='L':
            ctx.add(h)
            if a>>9 in base:assert base[a>>9]==b>>6
            assert (a,t,b) not in active_reads
            active_reads.add((a,t,b))
            reads[a]=(t,b)
            first.setdefault(b,t);usage[b].append(t)
        elif op=='R':
            active_reads.remove((a,c,b))
            if reads[a]!=(c,b):overlap+=1
            ret[a,c,b]=t
        elif op=='X' and a in demands:
            D,s,col,A,P,slot,g=demands.pop(a)
            L,pa=reads[a];R=ret[a,L,pa]
            assert P<=A<=D<=t and A<=L<=R<=t and (b,c)==(slot,g)
            cases.append((s,col//2,D,t,L,R,A,P,pa,slot,g))
        elif op=='B':
            prior[b,t,a]=c
            opportunities.setdefault(b,t)
        elif op in ('G','S'):
            depth=prior[a,t,b]
            if op=='G':assert h-t==200*286
            heat[a].append((t,depth,h))
        elif op in ('H','J','K'):access[a,t]=(op,b)
        elif op=='D':drams[a].append((b,c,h))
        elif op=='E':evict[a].append(t)
        elif op=='F':fills[a].append((t,b,c,h))
    assert not demands and len(ctx)==1 and not active_reads
    for v,t in firstq.items():
        if v>>9 in base:
            pa=(base[v>>9]<<6)+((v>>3)&63)
            firstDemand[pa]=min(firstDemand.get(pa,hi),t)
    assert len(cases)==r['spp_late_in_flight'] and len(ordered)==r['retired']
    assert sum((x[3]-x[2])//286 for x in cases)==r['spp_late_slot_cycles']
    assert sum(map(len,heat.values()))==r['bp_sent']+r['bp_granted']
    vector=int(rec['params']['MEASURE_VECTOR_BASE'],16)
    buckets=defaultdict(list)
    examples=[]
    for s,col,D,X,L,R,A,P,pa,slot,g in cases:
        row=(D,X,L,R);buckets['all'].append(row)
        if s not in ordered or col>=32:
            buckets['unclassified'].append(row);continue
        ix=ordered[s];b,stride,v=command[s]
        if k=='qwen' and v==vector:
            i=ix%4*32+col
            buckets['m0'].append(row)
            key='c00_63' if i<64 else ('c64_79' if i<80 else 'c80_127')
            buckets[key].append(row)
            examples.append((ix//4,i,D,X,L,R,A,P,slot,g))
        if k=='moe':
            label=labels.get((ix,col),'notRef')
            buckets[label].append(row)
            if label in ('refLong','refOtherShort'):buckets['refOther'].append(row)
            if not (D-L==8*286 and R-L==12*286):buckets['not812'].append(row)
            if R-L>128*286:buckets['long'].append(row)
    res={'groups':{name:waits(values) for name,values in buckets.items()},'cold':len(cold),'reference':dict(Counter(labels.values()))}
    if k=='qwen':
        assert len(ordered)==476160
        seq=list(ordered)
        for j in range(0,len(seq),4):
            b,m,v=command[seq[j]]
            for h in range(4):assert command[seq[j+h]]==(b+h*m*32,m,v)
    if examples:
        table={(x[0],x[1]):x for x in examples}
        res['strides']={}
        for j in (15,16,17):
            p=[(x,table[x[0],x[1]-j]) for x in examples if x[1]>=80 and (x[0],x[1]-j) in table]
            res['strides'][j]=[len(p),sum(x[6]==y[3] for x,y in p),sum(x[6]==y[3] and x[8]==y[8] for x,y in p)]
    res['overlap_same_vpn']=overlap
    res['invalidations']=len(barriers)
    res['lead']={n:metrics(v) for n,v in leads.items()}
    # For cold coverage use fixed physical lines that missed LLC in the
    # corresponding H8+DP reference, checked against mapping above.
    buckets=defaultdict(list); totals=Counter();cold_lead=[];remaining=[];service=[];ahead=[];toQ=[];dramqueue=[];lateWarm=[]
    lineRows=[]
    for pa in cold:
        if pa in opportunities and pa in first and opportunities[pa]<first[pa]:
            totals['opportunity']+=1
            if first[pa]-opportunities[pa]>=200*286:totals['opportunity200']+=1
            if pa not in heat or heat[pa][0][0]>=first[pa]:totals['no_early_send']+=1
            elif heat[pa][0][0]>opportunities[pa]:totals['deferred']+=1
    for pa,v in heat.items():
        for s,depth,src in v:
            end=hi;ready=None;gone=hi
            if real:
                typ,hint=access[pa,s]
                totals[typ]+=1
                if typ=='K':
                    i=bisect_left(fills[pa],(s,))
                    if i<len(fills[pa]):
                        t,rdy,rid,temp=fills[pa][i]
                        if rid==src and not temp:
                            ready=rdy
                            idx=bisect_left(drams[pa],(s,))
                            if idx<len(drams[pa]) and drams[pa][idx][-1]<=t:
                                a,b,_=drams[pa][idx]
                                dramqueue.append((b-a)/286)
                            j=bisect_right(evict[pa],t)
                            if j<len(evict[pa]):gone=evict[pa][j]
                    if ready==None:totals['unresolved']+=1
                    else:
                        service.append((ready-s)/286)
                        if pa not in first:totals['no_roi_leaf']+=1
                        if gone<first.get(pa,hi):totals['lost_before_first']+=1
                        j=bisect_right(usage[pa],s)
                        nxt=usage[pa][j] if j<len(usage[pa]) else hi
                        if nxt>=gone:totals['not_reused_in_residency']+=1
                        if gone<nxt<hi:totals['evicted_before_next']+=1
                elif typ=='H':ready=max(s,hint)
            else:
                typ='G'; ready=src
                idx=bisect_right(barriers,s)
                if idx<len(barriers):gone=barriers[idx]
            if s==v[0][0]:
                l=first.get(pa)
                if pa in firstDemand:toQ.append((firstDemand[pa]-s)/286)
                if l is not None:ahead.append((l-s)/286)
                if depth>32:totals['far_unique']+=1
                if pa not in cold:continue
                totals['cold_matched']+=1
                if l is None:totals['cold_no_leaf']+=1;continue
                if l<=s:totals['cold_after']+=1;continue
                totals['early']+=1
                if depth>32:totals['far_early']+=1
                cold_lead.append((l-s)/286)
                if l-s>=200*286:totals['ahead200']+=1
                if typ in ('J','H'):totals['existing']+=1
                elif ready is None:totals['unresolved_cold']+=1
                elif gone<=l:totals['evicted_cold' if real else 'flush_cold']+=1
                elif ready<=l:totals['timely']+=1
                else:
                    totals['pending']+=1;remaining.append((ready-l)/286)
                    if l-s>=200*286:totals['longservice']+=1
    assert totals['opportunity']==totals['no_early_send']+totals['early']
    if real:assert totals['H']+totals['J']+totals['K']==r['bp_sent']
    assert totals['early']==sum(totals[n] for n in ['pending','timely','evicted_cold','flush_cold','existing','unresolved_cold'])
    res.update(dict(counts=dict(totals),unique_warm=len(heat),unique_line=len(first),unique_unused=len(heat.keys()-first.keys()),
                    observed_ref_cold=len(first.keys()&cold),warm_to_query=metrics(toQ),dram_queue=metrics(dramqueue),cold_lead=metrics(cold_lead),all_lead=metrics(ahead),residual=metrics(remaining),pf_service=metrics(service)))
    save(d/'diagnosis.json',res)
    print(k,arm,r['cycles'],res['counts'],res['residual'],flush=True)
if __name__=='__main__':
    for k in ('qwen','moe'):
        chosen=[a for a in ['e1','e2','e3','e4'] if (OUT/(k+'-'+a)/'result.json').exists() and not (OUT/(k+'-'+a)/'diagnosis.json').exists()]
        if not chosen:continue
        ref=history(k)
        for a in chosen:scan(k,a,ref)
