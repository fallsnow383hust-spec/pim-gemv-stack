"""Collect and independently check an already running campaign without starting cases."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

import campaign
from remote_access import HERE,MODELS,REPORT,ROOT,SSH,STAGE,UNIT,read,remote,save
from layout import placement

sys.path.insert(0,str(HERE.parent/'stage541-layer-sampling'))
from check import verify

AREA=REPORT/'independent'
campaign.REPORT=AREA
def validate_collected():
    for dest in sorted((AREA/'results').glob('*/*.json')):
        pair=dest.parent.name
        target=REPORT/'accepted'/pair/dest.name
        if target.exists():continue
        model,unit,page=pair.split('-')
        mode=dest.stem;case=AREA/'raw'/pair/mode
        old=STAGE/'evidence/runs'/(model+'-'+('full' if unit=='full' else 'layer-005-w1')+'-baseline')
        oldmetrics=read(old/'metrics.json');job=read(old/'job.json')
        spec=dict(old_counts={k:oldmetrics[k] for k in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests')})
        settings=read(STAGE/(model+'-settings.json'))
        independent=verify(case,model,mode,page,placement(settings['vm_map']),job,spec)
        receipt=read(dest)
        assert all(receipt[k]==v for k,v in independent.items())
        if unit=='full':
            prod=read(case/'producer.json'); historical=read(old/'producer.json')
            for k in ('normalized_plain_sha256','plain_bytes','emitted','counts','source_identity','job'):
                assert prod[k]==historical[k]
        raw=read(case/'observer.json')
        receipt['strides']=raw['strides']
        receipt['windows_local_verification']=True
        save(target,receipt)
        print('Audited',pair,mode,'cycles',receipt['metrics']['cycles'],'PIM walks',receipt['witness']['actual'],flush=True)


def check_all():
    results={}
    for model in MODELS:
        results[model]={}
        for unit,pages in [('full',('4k','2m')),('layer5',('2m',))]:
            cells={}
            for page in pages:
                base,ideal=[read(REPORT/'accepted'/f'{model}-{unit}-{page}'/(mode+'.json')) for mode in ('baseline','resident')]
                assert base['layout']==ideal['layout'] and base['physical_order']==ideal['physical_order']
                assert base['witness']['actual']==ideal['witness']['protected'] and base['witness']['sha256']==ideal['witness']['baseline_sha256']
                cells[page]=dict(baseline=base['metrics']['cycles'],resident=ideal['metrics']['cycles'],
                                 reduction_percent=100*(1-ideal['metrics']['cycles']/base['metrics']['cycles']),
                                 baseline_walks=base['witness']['actual'],resident_walks=ideal['witness']['actual'],
                                 physical_order=base['physical_order'],placement=base['data_and_table_sha256'])
            if unit=='full':
                assert cells['4k']['physical_order']==cells['2m']['physical_order'] and cells['4k']['placement']==cells['2m']['placement']
                cells['page_reduction_percent']=100*(1-cells['2m']['baseline']/cells['4k']['baseline'])
            results[model][unit]=cells
    save(REPORT/'summary.json',results)


def main():
    lock=REPORT/'audit-running.lock'
    with lock.open('x') as f:f.write(str(os.getpid()))
    hold=subprocess.Popen(SSH+["printf 'READY\\n'; timeout 73800 cat >/dev/null"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        assert hold.stdout.readline().strip()==b'READY'
        deadline=time.monotonic()+20*3600
        while time.monotonic()<deadline:
            try:
                names=campaign.collect()
                validate_collected()
                if (AREA/'gate-passed.json').exists() and not (REPORT/'gate-passed.json').exists():
                    save(REPORT/'gate-passed.json',read(AREA/'gate-passed.json'))
                if 'complete.json' in names or 'failure.json' in names:
                    with (AREA/'raw/resources.jsonl').open('wb') as out:remote(f'cat {ROOT}/resources.jsonl',stdout=out,timeout=90)
                    if 'failure.json' in names:raise RuntimeError(read(AREA/'raw/failure.json'))
                    check_all()
                    break
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as e:
                print('Read-only collection retry',e,flush=True)
            time.sleep(45)
        else:raise TimeoutError('read-only audit expired')
    except Exception:
        save(REPORT/f'audit-failure-{int(time.time())}.json',dict(error=traceback.format_exc()))
        raise
    finally:
        hold.stdin.close();hold.wait(timeout=25);lock.unlink(missing_ok=True)

if __name__=='__main__':main()
