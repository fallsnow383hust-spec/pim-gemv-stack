"""Complete only two preserved failed/aborted cases after CPU4 scheduling failure."""
import hashlib,json,queue
from pathlib import Path
import sim_calibrate as sim
from sim_guard import write_json,stamp
ROOT=Path(__file__).resolve().parent

def main():
    assert json.loads((ROOT/'sim-state.json').read_text())['status']=='failed'
    rows=json.loads((ROOT/'sim-partial.json').read_text());assert len(rows)==40
    failed=ROOT/'runs/sim-column-full-0-pim_l1'
    cleanup=json.loads((failed/'affinity-cleanup.json').read_text());assert cleanup['proc_exists'] is False
    old_pid=json.loads((failed/'launch.json').read_text())['identity']['pid']
    assert not Path('/proc',str(old_pid)).exists()
    plan=json.loads((ROOT/'sim-plan.json').read_text())
    missing=[s for s in plan['specs'] if s['name'] not in {r['name'] for r in rows}]
    assert {s['name'] for s in missing}=={'column-full-0-pim_l1','row-history-31-pim_stlb'}
    expected_binary='97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739'
    assert sim.sha(sim.PARENT/'release/pim_ooo')==expected_binary
    manifest_hash=sim.sha(ROOT/'layout.json')
    assert {r['manifest_sha256'] for r in rows}=={manifest_hash}
    sim.CPUS=queue.Queue()
    for c in (2,6):sim.CPUS.put(c)
    for r in rows:r.update(data_directory='sim-data/'+r['name'],run_name='sim-'+r['name'],attempt='initial')
    for spec in missing:
        assert sim.sha(Path(spec['trace']))==spec['trace_sha256']
        write_json(ROOT/'sim-recovery-state.json',{'time':stamp(),'status':'running','completed':len(rows),'planned':42,'case':spec['name']})
        attempt=dict(spec,name=spec['name']+'-retry1')
        r=sim.execute(attempt)
        r.update(data_directory='sim-data/'+attempt['name'],run_name='sim-'+attempt['name'],
                 name=spec['name'],attempt='retry1_after_CPU4_cleanup')
        rows.append(r)
    assert len(rows)==42 and len({r['name'] for r in rows})==42
    assert {r['manifest_sha256'] for r in rows}=={manifest_hash}
    write_json(ROOT/'sim-results.json',{'time':stamp(),'status':'passed','completed':42,'planned':42,
        'shape':[sim.M,sim.N],'binary_sha256':expected_binary,'results':rows,
        'preserved_failure':'sim-state.json; runs/sim-column-full-0-pim_l1; runs/sim-row-history-31-pim_stlb',
        'recovery':'CPU4 had no observed CPU time, pending SIGKILL; affinity migration to CPU6 allowed exit. Retry only failed/aborted cases on CPU2/6; identical binary, inputs and global layout.',
        'limitations':['fixed 3-position estimator, not unbiased random sampling','history replay has real host cost',
                      'measurement boundaries drain; full reference has no per-block drains','synthetic GEMV only']})
    write_json(ROOT/'sim-recovery-state.json',{'time':stamp(),'status':'passed','completed':42,'planned':42})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        write_json(ROOT/'sim-recovery-state.json',{'time':stamp(),'status':'failed','error':repr(exc)})
        raise
