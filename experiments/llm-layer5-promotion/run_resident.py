"""Primary all-resident experiment; the first paired run supplies the exact walk list."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
import time
from run_promotion import HERE,REPORT,read,save,verify,replay,check_walks
from replay_eviction import SSH
import walk_witness

DEST=REPORT/'resident'
def check(blob,model,plan):
    orig=(REPORT/'raw'/model/'evidence.tgz').read_bytes()
    r=verify(blob,model,plan,refblob=orig)
    assert r['cases']['baseline']==read(REPORT/(model+'.json'))['cases']['baseline']
    return r

def run(model):
    src=REPORT/'raw'/model; ref=REPORT/(model+'.json')
    for _ in range(1000):
        if ref.exists() and (src/'walk-witness.json').exists():break
        time.sleep(1)
    prior=read(ref);check_walks(src,prior)
    evidence=DEST/'references'/model/'reference.json';evidence.parent.mkdir(parents=True,exist_ok=True)
    save(evidence,dict(walk_audit=prior['walk_audit']))
    replay(model,report=DEST,extra=[HERE/n for n in ('resident.py','resident.h','observe.py','timing.h')]+
               [evidence,src/'walks.local.z'],prefix='pim-resident',check=check,entry='resident.py')
    code=(HERE/'walk_witness.py').read_text().replace('pim-promote-','pim-resident-')
    out=subprocess.run([*SSH,'python3 -B - --remote '+model],input=code.encode(),capture_output=True,timeout=45,check=True)
    d=DEST/'raw'/model
    assert len(out.stdout)<3*1024**2
    (d/'walks.local.z').write_bytes(out.stdout);save(d/'walk-witness.json',walk_witness.compare(out.stdout))
    check_walks(d,read(DEST/(model+'.json')))

if __name__=='__main__':
    models=('smollm17','qwen7b')
    if sys.argv[1:]==['--audit-only']:
        for model in models:
            d=DEST/'raw'/model
            r=check((d/'evidence.tgz').read_bytes(),model,read(d/'manifest.json'))
            assert r==read(DEST/(model+'.json'));check_walks(d,r);print(model,r['savings_percent'])
    elif sys.argv[1:2]==['--model'] and len(sys.argv)==3 and sys.argv[2] in models:
        run(sys.argv[2])
    elif not sys.argv[1:]:
        with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(run,models))
    else: raise SystemExit('unknown argument')
