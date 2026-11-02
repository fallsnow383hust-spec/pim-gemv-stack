"""Audit layer timing and analyze the chronological, observed matrix miss sequences."""
import collections
import hashlib
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
ARCHIVE = REPO / 'reports/stage541-layer-sampling'
REPORT = REPO / 'reports/qwen7b-mshr-layer5'
RAW = REPORT / 'raw'
sys.path.insert(0,str(REPO/'experiments/stage541-layer-sampling'))
from validate_case import validate

Event = collections.namedtuple('Event','insn tag pc role vpn submitted missed joined done capacity owner merged path walk_start')
NEVER = 2**64-1
BOUNDARY = 4307759
SPAN = 16384


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def events(path):
    result=[]
    with path.open() as stream:
        for line in stream:
            if not line.startswith('PIMTRACE,'): continue
            data=line.strip().split(',')[1:]
            r=Event(*(s if i==12 else int(s) for i,s in enumerate(data)))
            assert BOUNDARY < r.insn <= BOUNDARY+SPAN and r.role in (1,2)
            assert r.submitted<=r.done and (r.missed==NEVER or r.submitted<=r.missed<=r.joined<=r.done)
            result.append(r)
    assert result and len({r.tag for r in result})==len(result)
    return sorted(result,key=lambda r:(r.insn,r.tag))


def transitions(rows, key):
    rows=sorted(rows,key=key)
    buckets={name:collections.Counter() for name in ('all','within_instruction','between_instructions')}
    for a,b in zip(rows,rows[1:]):
        delta=b.vpn-a.vpn
        buckets['all'][delta]+=1
        buckets['within_instruction' if a.insn==b.insn else 'between_instructions'][delta]+=1
    return buckets


def check_stride(rows,key):
    # Discard the single transition across the train/test boundary. Within each
    # half, use hardware timestamps, breaking same-cycle ties by request tag.
    # Cut on timestamp-ordered event index, so training always precedes testing.
    ordered=sorted(rows,key=key)
    mid=len(ordered)//2
    train=transitions(ordered[:mid],key); test=transitions(ordered[mid:],key)
    scores={}
    for name,prior in train.items():
        if not prior: continue
        delta=prior.most_common(1)[0][0]; actual=test[name]
        scores[name]=dict(trained_delta_pages=delta, correct=actual[delta],tested=actual.total(),
                          top_test_deltas=actual.most_common(5))
    # Once the current miss has happened, its delta from the previous miss is
    # known. Learn a one-delta transition table on the first half only.
    all_deltas=[b.vpn-a.vpn for a,b in zip(ordered,ordered[1:])]
    history=collections.defaultdict(collections.Counter)
    for previous,current in zip(all_deltas[:mid-2],all_deltas[1:mid-1]):
        history[previous][current]+=1
    fallback=train['all'].most_common(1)[0][0]
    lookup={previous:counts.most_common(1)[0][0] for previous,counts in history.items()}
    correct=sum(lookup.get(all_deltas[i-1],fallback)==all_deltas[i] for i in range(mid,len(all_deltas)))
    scores['given_previous_delta']=dict(correct=correct,tested=len(all_deltas)-mid,training_states=len(lookup),
         common_rules=[dict(previous=d,prediction=lookup[d],training_votes=history[d][lookup[d]],training_total=history[d].total())
                       for d in sorted(history,key=lambda x:-history[x].total())[:5]])
    return scores


def main():
    base=ARCHIVE/'evidence/runs/qwen7b-layer-005-w1-baseline'
    baseline=read(base/'output.json')['summary']; job=read(base/'job.json'); settings=read(ARCHIVE/'qwen7b-settings.json')
    report={}; footprints=None; baseline_walks=None
    original_mmu=(REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text().splitlines()
    for slots in (4,16,1088):
        folder=RAW/f'observer-{slots}'; receipt=read(folder/'result.json'); out=read(folder/'output.json')
        assert receipt['status']=='passed' and sha(folder/'output.json')==receipt['output_sha256']
        assert (folder/'mmu.cfg').read_text().splitlines()==[f'l1_mshrs {slots}' if line=='l1_mshrs 4' else line for line in original_mmu]
        metrics=validate(out,settings,job,'baseline'); m=out['summary']['measurement']
        assert out['summary']['physical_layout']==baseline['physical_layout'] and metrics['prefetch_issued']==0
        if slots==4: assert m==baseline['measurement'] and out['summary']['cycles']==baseline['cycles']
        if slots==16:
            frozen=read(RAW/'frozen-16/output.json')['summary']
            assert m==frozen['measurement'] and out['summary']['cycles']==frozen['cycles']
        if slots==1088: assert m['mmu']['l1_mshr_full_cycles']==0
        rows=events(folder/'sim.log')
        signature=[(r.insn,r.pc,r.role,r.vpn) for r in rows]
        if footprints is None: footprints=signature
        assert footprints==signature,'sampled dynamic instruction or footprint mismatch'
        misses=[r for r in rows if r.role==1 and r.missed!=NEVER]
        walks=[r for r in misses if not r.merged and r.path=='walk']
        assert walks and len(walks)==len({r.owner for r in walks})
        ordered_walks=sorted(walks,key=lambda r:(r.walk_start,r.tag))
        walk_keys=[(r.insn,r.vpn) for r in ordered_walks]
        if baseline_walks is None: baseline_walks=walk_keys
        pairs=list(zip(ordered_walks,ordered_walks[1:]))
        overlap=sum(b.walk_start<a.done for a,b in pairs)
        first=min(r.vpn for r in misses)
        selected=sorted(misses,key=lambda x:(x.missed,x.tag))[:40]
        example=[dict(insn=r.insn,pc=r.pc,vpn_relative=r.vpn-first,miss_at=r.missed,
                      acquired_or_merged_at=r.joined,returned_at=r.done, path=r.path,
                      merged=bool(r.merged),owner=r.owner) for r in selected]
        waits=[r.joined-r.missed for r in misses]; cap=[r.capacity for r in misses]
        report[slots]=dict(cycles=m['cycles'],cycles_saved_pct=100*(1-m['cycles']/baseline['measurement']['cycles']),
                           retired=m['retired'],pim=m['pim_instructions'],translation_requests=m['translation_requests'],
                           whole_run_peak_l1_mshr=out['summary']['mmu']['peak_l1_mshrs'],roi_translation_cycles=m['cycle_partition']['translation'],
                           l1_full_cycles=m['mmu']['l1_mshr_full_cycles'],stlb_full_cycles=m['mmu']['stlb_mshr_full_cycles'],
                           ptw_queue_full_cycles=m['mmu']['ptw_queue_full_cycles'],pim_walks=metrics['independent_pim_walks'],
                           pim_l1_misses=metrics['pim_l1_effective_misses'],layout=metrics['layout_sha256'],
                           sampled_pim_instructions=len({r.insn for r in rows}),sampled_requests=len(rows),matrix_l1_misses=len(misses),
                           merged_matrix_misses=sum(r.merged for r in misses),matrix_walk_owners=len(walks),
                           neighboring_matrix_walks=len(pairs),next_walk_started_before_previous_return=overlap,
                           walk_instruction_and_vpn_sequence_equals_4=(walk_keys==baseline_walks),
                           first_walk_vpns_relative=[r.vpn-ordered_walks[0].vpn for r in ordered_walks[:32]],
                           mean_wait_to_acquire_or_merge=sum(waits)/len(waits),mean_capacity_wait=sum(cap)/len(cap),
                           l1_stride=check_stride(misses,lambda r:(r.missed,r.tag)),
                           walk_stride=check_stride(walks,lambda r:(r.walk_start,r.tag)),example=example,
                           full_run_receipt=receipt,raw_log_sha256=sha(folder/'sim.log'))
    info=dict(window_inclusive=[BOUNDARY+1,BOUNDARY+SPAN],warmup_layers=1,baseline_control_exact=True,
              script_sha256={f.name:sha(f) for f in Path(__file__).resolve().parent.glob('*.py')},
              observer_16_control_exact=True,observer_build=read(RAW/'observer-build.json'),rows=report)
    (REPORT/'results.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__': main()
