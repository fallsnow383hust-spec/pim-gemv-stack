"""Collect and cross-check the two models against archived fifth-layer outputs."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'llm-layer5-eviction'))
from replay_eviction import replay,HIST,REPO,read,save
from evidence import digest,validate

REPORT=REPO/'reports/llm-layer5-promotion'
def verify(blob,model,plan,refblob=None):
    unit=model+'-layer-005'; orig=HIST/'evidence/runs'/(unit+'-w1-baseline')
    stock=read(orig/'output.json')['summary']; cases={}
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as tar:
        def data(n):
            if refblob is not None and n.startswith('runs/baseline-'):
                with tarfile.open(fileobj=io.BytesIO(refblob),mode='r:gz') as baseline:
                    return baseline.extractfile(n).read()
            return tar.extractfile(n).read()
        rec=json.loads(data('complete.json')); binaries=json.loads(data('build.json'))
        if refblob is not None:
            with tarfile.open(fileobj=io.BytesIO(refblob),mode='r:gz') as baseline:
                rec['rows']['baseline']=json.loads(baseline.extractfile('complete.json').read())['rows']['baseline']
        assert binaries['stock']==plan['stock'] and rec['unit']==unit
        for mode in ('baseline','ideal'):
            d='runs/'+mode+'-'+unit+'-4-off/'
            r=json.loads(data(d+'receipt.json'));assert r==rec['rows'][mode] and r['status']=='passed'
            raw=data(d+'output.json'); assert hashlib.sha256(raw).hexdigest()==r['output_sha256']
            out=json.loads(raw);s=out['summary'];m=s['measurement']
            if mode=='baseline':assert m==stock['measurement'] and s['cycles']==stock['cycles']
            assert s['physical_layout']==stock['physical_layout'] and m['warmup_cycles']==stock['measurement']['warmup_cycles']
            assert json.loads(data(d+'config.json'))==read(orig/'config.json')
            assert data(d+'mmu.cfg').decode().splitlines()==(REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text().splitlines()
            metrics=validate(out,dict(model=model,page_count=plan['controls'][model]['pages']),read(orig/'job.json'),'baseline')
            assert r['measurement_sha256']==digest(m) and not metrics['prefetch_issued']
            assert r['min_available']>=32*2**30 and r['peak_ram']<512*2**20 and r['peak_service_memory']+r['peak_ram']<8*2**30
            lines=data(d+'audit.log').decode().splitlines()
            def fields(prefix):return [x.split()[1:] for x in lines if x.startswith(prefix+' ')]
            t,=fields('TIMING'); n,pages,ties,half,quarter,gap,total,walkunique,*bins=map(int,t)
            c=m['pim_critical_subaddress'];assert n==c['instructions']==m['pim_instructions'] and pages==metrics['pim_translation_requests']
            assert total==c['all_translation_cycles']['sum'] and gap==c['slowest_only_tail_cycles']['sum']
            assert sum(bins)==n and bins[0]==ties and half<=quarter<=n-ties and walkunique<=c['path_counts'].get('walk',0)
            f,=fields('PROMOTION'); fast,l1,st,merge=map(int,f);assert (fast>0)==(mode=='ideal')
            residual=fields('RESIDUAL')
            clocks={a[0]:dict(zip(('sum','p50','p95','max'),map(int,a[1:]),strict=True)) for a in fields('CLOCK')}
            assert clocks['from_first']['sum']+clocks['before_first']['sum']==total
            if mode=='ideal':assert fast==sum(v['l1']['oracle_resolved_misses'] for k,v in m['translation_accounting']['by_owner'].items() if k.startswith('pim'))
            cases[mode]=dict(cycles=m['cycles'],walks=r['pim_walks'],cpu_walks=m['translation_accounting']['by_owner']['cpu']['completed_walks'],
              requests=pages,pim=n,retired=m['retired'],cpu_requests=metrics['cpu_translation_requests'],critical=c,clocks=clocks,
              tail_bins_0_1_2to4_5to8_9to32_gt32=bins,tail_ge_half=half,tail_ge_quarter=quarter,walk_unique=walkunique,
              fast=fast,protected_l1_hits=l1,protected_stlb_hits=st,protected_merge_op_cycles=merge,
              stlb_hits=sum(v['stlb']['tag_hits'] for k,v in m['translation_accounting']['by_owner'].items() if k.startswith('pim')),
              output_sha256=r['output_sha256'],measurement_sha256=r['measurement_sha256'],seconds=r['wall_seconds'],
              min_available=r['min_available'],peak_service_ram=r['peak_service_memory'],peak_files=r['peak_ram'])
            if refblob is not None and mode=='ideal':
                bins,=residual; cases[mode]['residual_reasons']=list(map(int,bins))
                assert sum(map(int,bins[:2]))==cases[mode]['stlb_hits']
    b,i=cases.values();w=rec['walk_audit']
    assert all(b[k]==i[k] for k in ('pim','requests','retired','cpu_requests'))
    assert w['original_sha256']==w['retained_sha256'] and w['missing']==0 and w['baseline']==b['walks'] and w['intervention']==i['walks']==b['walks']+w['extra']
    return dict(cases=cases,walk_audit=w,savings_percent=100*(b['cycles']-i['cycles'])/b['cycles'],
                binaries=binaries,input_sha256=plan['cases'][unit]['sha256'],archive_sha256=hashlib.sha256(blob).hexdigest())

def run(model):
    replay(model,report=REPORT,extra=[HERE/n for n in ('promotion.h','timing.h','observe.py')],
           prefix='pim-promote',check=verify)

def check_mix(path,result):
    v=read(path/'route-mix.json')
    b=result['cases']['baseline']
    assert v['baseline_routes_sha256']==result['walk_audit']['baseline_routes_sha256']
    assert v['instructions']==b['pim'] and sum(v['route_counts'].values())==b['requests']
    h=v['by_number_independent_walks']
    assert sum(h.values())==b['pim'] and sum(int(k)*x for k,x in h.items())==b['walks']
    h=v['by_number_walk_path_pages']; counts=v['route_counts']
    assert sum(h.values())==b['pim'] and sum(int(k)*x for k,x in h.items())==sum(counts.get(k,0) for k in ('3','7'))
    return v

def check_walks(path,result):
    from walk_witness import compare
    witness=read(path/'walk-witness.json')
    if (path/'walks.local.z').exists():assert compare((path/'walks.local.z').read_bytes())==witness
    w=result['walk_audit']
    assert witness['baseline_sha256']==w['original_sha256'] and witness['ideal_sha256']==w['actual_sha256']
    assert (witness['original'],witness['actual'],witness['missing'],witness['extra'])==(w['baseline'],w['intervention'],0,w['extra'])
    assert witness['extra_examples']==w['extra_examples']

if __name__=='__main__':
    models=('smollm17','qwen7b')
    if sys.argv[1:]==['--audit-only']:
        for model in models:
            path=REPORT/'raw'/model
            result=verify((path/'evidence.tgz').read_bytes(),model,read(path/'manifest.json'))
            assert result==read(REPORT/(model+'.json')); check_mix(path,result);check_walks(path,result)
            print(model,result['savings_percent'])
    elif not sys.argv[1:]:
        with ThreadPoolExecutor(max_workers=2) as pool: list(pool.map(run,models))
    else: raise SystemExit('unknown argument')
