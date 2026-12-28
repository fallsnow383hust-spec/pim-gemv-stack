"""Offline 2 MiB region and PT-base availability replay. No raw addresses exported."""
from collections import Counter, defaultdict, deque, OrderedDict
from pathlib import Path
import sys, json, re

CAP=(1,2,4,5,6,7,8,16,32)
WINDOW=(32,64,128)
def run(d):
    marks={r['name']:r['tick'] for r in json.loads((d/'fs-events.json').read_text())}
    lo,hi=marks['warmup_complete'],marks['measurement_complete']
    stats=(d/'stats.txt').read_text().split('End Simulation Statistics')[0]
    w={k:int(v) for k,v in re.findall(r'research_walker\.(\w+)\s+(\d+)\s',stats)}
    assert (hi-lo)==20089671*286
    hist=defaultdict(Counter)
    totals=Counter()
    def sample(s,t):
        if s is None:return
        start,all_n,pf_n,count,pure=s
        delta=min(hi,t)-max(lo,start)
        if delta<=0:return
        assert delta%286==0
        n=delta//286
        hist['roi'][all_n]+=n
        if not count:return
        totals['slots']+=count*n
        totals['pure_slots']+=pure*n
        hist['busy'][all_n]+=n
        hist['pf_busy_den'][pf_n]+=n
        if pure:hist['pf_active'][pf_n]+=n
        if count==16:
            hist['full'][all_n]+=n
            hist['pf_full'][pf_n]+=n
    windows={k:{m:(deque(),Counter()) for m in WINDOW} for k in ['raw','fresh','admit']}
    def slide(group,r):
        for m,(q,h) in windows[group].items():
            if len(q)==m:
                x=q.popleft()
                h[x]-=1
                if not h[x]:del h[x]
            q.append(r)
            h[r]+=1
            if len(q)==m:hist[group+'_'+str(m)][len(h)]+=1

    # Independent caches. No insertion on a lookup miss. Do not use the
    # candidate stream to teach an address until there is an actual L or R.
    class Table:
        def __init__(self):
            self.seen={}
            self.cache={n:OrderedDict() for n in CAP}
        def put(self,r,t):
            self.seen.setdefault(r,t)
            for n,c in self.cache.items():
                c[r]=1
                c.move_to_end(r)
                if len(c)>n:c.popitem(last=False)
        def lookup(self,r,t,touch):
            out=[]
            if r in self.seen:
                out.append('seen')
                if self.seen[r]<t:out.append('earlier')
            for n,c in self.cache.items():
                if r in c:
                    out.append(str(n))
                    if touch:c.move_to_end(r)
            return out
    models=['issue','response','write_only','cold']
    tables={name:Table() for name in models}
    def teach(names,r,t):
        for name in names:tables[name].put(r,t)
    hits=defaultdict(Counter)
    unresolved=defaultdict(Counter)
    def score(group,features):
        c=hits[group]
        c['count']+=1
        c.update(features)
    def probe(r,t,fresh):
        return [name+'_'+x for name,tab in tables.items()
                for x in tab.lookup(r,t,fresh and name!='write_only')]
    alloc={}
    slots=[None]*16
    state=None
    bases={}
    outstanding={}
    queued={}
    counted=Counter()
    prev=0
    transitions=defaultdict(Counter)
    pending_R=[]
    last_flush=-1
    for line in (d/'events.log').open('rb'):
        if line[:1] not in (b'S',b'L',b'R',b'I',b'A',b'a',b'B',b'P',b'Q',b'G'):continue
        a=line.split()
        t=int(a[1])
        if t>=hi:break
        assert t>=prev and line.endswith(b'\n')
        if t>prev:
            for rr,rt in pending_R:teach(('response',),rr,rt)
            pending_R.clear()
        prev=t
        tag=a[0].decode()
        roi=t>=lo
        if roi:counted[tag]+=1
        if tag=='I':
            tables={name:Table() for name in models}
            queued.clear()
            pending_R.clear()
            last_flush=t
            continue
        if tag=='S':
            sample(state,t)
            mask,pure=map(int,a[2:4])
            assert not pure & ~mask
            active={slots[i] for i in range(16) if mask>>i&1}
            pf={slots[i] for i in range(16) if pure>>i&1}
            assert None not in active
            state=t,len(active),len(pf),mask.bit_count(),pure.bit_count()
            continue
        key=tuple(a[2:7])
        vpn=int(a[6])
        r=(*key[:-1],vpn>>9)
        if tag in ('a','A'):
            j=int(a[7])
            alloc[j]=(key,int(a[8]))
            slots[j]=r
            if tag=='A':
                rec=queued.pop(key,None)
                if roi:
                    assert rec and rec[0]>=lo
                    score('started_at_generation',rec[1])
                    now=probe(r,t,False)
                    score('started_at_launch',now)
                    for size in (4,6,8,'seen'):
                        k='issue_'+str(size)
                        transitions[k][str(int(k in rec[1]))+str(int(k in now))]+=1
            continue
        if tag=='G':
            queued.pop(key,None)
            continue
        if tag=='L':
            j=int(a[7])
            pa_line=int(a[8])
            assert (pa_line & 63)==((vpn>>3)&63)
            assert alloc[j][0]==key
            base=pa_line>>6
            assert bases.setdefault(r,base)==base
            outstanding[j]=(key,alloc[j][1],t)
            teach(('issue','write_only'),r,t)
            if roi:teach(('cold',),r,t)
            for group,n in unresolved.pop(r,{}).items():
                hits[group]['future_first_L']+=n
            continue
        if tag=='R':
            rec=outstanding.pop(int(a[7]),None)
            assert rec and rec[:2]==(key,int(a[8]))
            if rec[2]>last_flush:
                pending_R.append((r,t))
            elif roi:totals['R_cross_invalidation']+=1
            continue
        assert tag in ('B','P','Q')
        features=probe(r,t,tag!='B')
        if tag=='P':queued[key]=(t,features)
        if not roi:continue
        groups=['raw']
        if tag=='B':groups.append('suppressed')
        else:groups.extend(['fresh','admit' if tag=='P' else 'rejected'])
        if tag!='B' and state and state[3]==16 and state[0]<t:
            groups.append('fresh_after_full')
        for group in groups:
            if group in windows:slide(group,r)
            score(group,features)
            if 'issue_seen' not in features:unresolved[r][group]+=1
    sample(state,hi)
    assert sum(hist['roi'].values())==20089671
    assert sum(hist['busy'].values())==1733616 and totals['slots']==20249885
    assert sum(hist['full'].values())==w['stlb_mshr_full_cycles']==873974
    assert totals['pure_slots']==w['pure_pf_slot_cycles']==14742585
    for k,stat in zip('BPQAL',['spp_redundant','spp_candidates','spp_queue_full','spp_started','leaf_reads']):
        assert counted[k]==w[stat],(k,counted[k],w[stat])
    assert hits['raw']['count']==w['spp_edges']
    for group in windows:
        for n in WINDOW:
            assert sum(hist[group+'_'+str(n)].values())==hits[group]['count']-n+1
    return dict(transitions=transitions,events=counted,totals=totals,hist=hist,hits=hits,lo=lo,hi=hi)

if __name__=='__main__':
    print(json.dumps(run(Path(sys.argv[1])),sort_keys=True))
