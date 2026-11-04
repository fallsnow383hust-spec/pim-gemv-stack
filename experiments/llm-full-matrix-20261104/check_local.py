"""Check frozen inputs/configurations and deliberate validator rejection offline."""
import copy
import json
import shutil
import tempfile
from pathlib import Path
from common import BASE, configs, digest, modes, read, save, sha, verify
from client import HERE, REPO, REPORT, STAGE


def main():
    checked=[];plan=read(REPORT/'manifest.json')
    assert len(plan['modes'])==27 and len(plan['cases'])==54 and not plan['expanded']
    assert plan['modes']==modes() and len(set(map(tuple,plan['cases'])))==54
    checked.append('54 unique authorized full-model cases')
    for path in HERE.glob('*.py'):compile(path.read_text(encoding='utf8'),str(path),'exec')
    for name,h in plan['files'].items():assert sha(REPORT/'bundle'/name)==h,name
    checked.append('syntax and frozen deployment hashes')
    for model in plan['models']:
        reference=read(REPORT/'bundle'/(model+'-reference.json'))
        fingerprints=set()
        for mode in plan['modes']:
            cfg,mmu=configs(reference,mode);fingerprint=digest([cfg,mmu,mode['name']=='xor8'])
            assert fingerprint not in fingerprints;fingerprints.add(fingerprint)
            expected=copy.deepcopy(reference['config']);expected['pim'].update(mode['pim']);expected['translation_prefetch'].update(mode['pf'])
            assert cfg==expected
            a=dict(s.split() for s in reference['mmu'].splitlines());b=dict(s.split() for s in mmu.splitlines())
            a.update({k:str(v) for k,v in mode['mmu'].items()});assert a==b
            assert not mode['observe'] or not mode['pf'],'queue observer must not track prefetch requests'
        checked.append(model+' exact configuration allowlist; no duplicate existing full case')
        old=STAGE/'evidence/runs'/f'{model}-full-baseline'
        assert sha(old/'output.json')==plan['models'][model]['baseline_output_sha256']
        assert read(old/'job.json')==read(REPORT/'bundle'/(model+'-job.json'))
        checked.append(model+' unchanged job header and historical baseline identity')
    prior=REPO/'reports/llm-translation-queues/raw/gate-base-experiment'
    obs=read(prior/'observer.json')
    with tempfile.TemporaryDirectory(dir=REPORT,prefix='offline-validator-') as d:
        d=Path(d)
        for n in ('output.json','config.json','mmu.cfg'):shutil.copyfile(prior/n,d/n)
        save(d/'physical.json',dict(pim=obs['retired_pim'],pages=obs['requests'],hash=obs['physical_order']))
        spec=dict(plan['models']['smollm17']);spec['job']=plan['gate']['job']
        ref=read(REPORT/'bundle/smollm17-reference.json')
        good=verify(d,'smollm17',BASE,spec,ref,gate=True)
        assert good['metrics']['cycles']==70280
        checked.append('known historical short gate accepted without modification')
        broken=read(d/'physical.json');broken['pages']+=1;save(d/'physical.json',broken)
        try:verify(d,'smollm17',BASE,spec,ref,gate=True)
        except AssertionError:checked.append('incorrect expanded-page count rejected')
        else:raise AssertionError('corrupt count was accepted')
    gates=read(REPORT/'bundle/gate-original-output.json')
    assert gates==read(prior/'output.json')
    checked.append('stock gate entire output frozen')
    save(REPORT/'local-validation.json',dict(passed=True,checks=checked,formal_cases=54,short_gates=29))
    print(json.dumps(dict(passed=True,checks=len(checked),formal=54,gates=29)))


if __name__=='__main__':main()
