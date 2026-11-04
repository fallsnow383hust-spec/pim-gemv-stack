"""Cross-case consistency and final archival receipt checks, local small evidence only."""
import json
from client import REPORT,ROOT,read,save
from audit import sha,MODES

def main():
    expected={m+'-'+v for m in ('smollm17','qwen7b') for v in MODES}
    assert {p.stem for p in (REPORT/'accepted').glob('*.json')}==expected
    checked=0;gates=0;cores=[]
    for f in (REPORT/'raw').glob('*/accepted.json'):
        r=read(f)
        for n,h in r['evidence'].items():assert sha(f.parent/n)==h;checked+=1
        launch=read(f.parent/'launch.json')
        for role in ('sim','producer'):
            p=launch[role];assert p['start_ticks']>0 and p['pid']==p['pgid']==p['sid'] and len(p['affinity'])==1
        if f.parent.name.startswith('gate-'):gates+=1;continue
        model,mode=f.parent.name.split('-',1)
        assert (launch['model'],launch['mode'],launch['gate'])==(model,mode,False)
        assert ROOT+'/'+f.parent.name+'/config.json' in launch['sim']['command']
        assert model+'-layer-005.jsonl.gz' in launch['producer']['command']
        cores.extend(launch[p]['affinity'][0] for p in ('sim','producer'))
        assert read(REPORT/'accepted'/(f.parent.name+'.json'))['archive_sha256']==sha(f.parent/'evidence.tgz')
    assert gates==5 and sorted(cores)==list(range(8,24))
    assert read(REPORT/'raw/gate-base-stock/output.json')==read(REPORT/'raw/gate-base-experiment/output.json')
    for model in ('smollm17','qwen7b'):
        assert len({read(REPORT/'accepted'/(model+'-'+m+'.json'))['physical_order'] for m in MODES})==1
        raw=read(REPORT/'raw'/(model+'-base')/'output.json')['summary'];ref=read(REPORT/(model+'-reference.json'))
        assert raw['measurement']==ref['measurement'] and raw['cycles']==ref['whole_cycles']
    assert read(REPORT/'closeout.json')['processes_absent'] and read(REPORT/'closeout.json')['root_absent']
    # PowerShell writes this small receipt with a UTF-8 BOM.
    local=json.loads((REPORT/'local-closeout.json').read_text(encoding='utf-8-sig'))
    assert local['local_helpers_absent']
    result=dict(formal=8,gates=gates,small_file_sha_checks=checked,matched_baselines=2,physical_order_pairs=2,
                actual_host_cpu_pairs=8,no_residue=True,resources=read(REPORT/'summary.json')['resources'])
    save(REPORT/'final-audit.json',result);print(json.dumps(result))
if __name__=='__main__':main()
