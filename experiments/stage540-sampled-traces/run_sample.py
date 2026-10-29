"""Send one validated mixed sample to a diskless bounded replay; save locally."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import time

from validate_samples import require,sha_file

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]


def make_config(model,case):
    cfg=json.loads((REPO/'reports/stage539-full-model/evidence/configs/baseline.json').read_text())
    cfg['scope']='Stage540 diagnostic contiguous CPU/PIM sample; not full decode or representative whole-model performance'
    cfg['description']='Frozen full_pages PIM implementation; only the input window and selected translation intervention change'
    cfg['simulation']=dict(max_cycles=50000000,summary_only=True)
    if model=='qwen7b':cfg['physical_layout']=dict(policy='champsim',seed=None)
    if case=='pim_l1':
        cfg['pim']['pim_perfect_l1']=True
        cfg['pim']['tlb_oracle_normal_lookup']=True
    elif case=='pim_stlb':
        cfg['pim']['pim_perfect_stlb']=True
        cfg['pim']['tlb_oracle_normal_lookup']=True
    elif case=='pc_role_stride':
        cfg['translation_prefetch']['policy']='pc_role_stride'
        cfg['translation_prefetch']['distance']=1
    elif case!='baseline':raise ValueError(case)
    return cfg


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--normalized',type=Path,required=True)
    p.add_argument('--sample',choices=('front_q','middle_q','late_q','lm_head'),required=True)
    p.add_argument('--case',choices=('baseline','pim_l1','pim_stlb','pc_role_stride'),required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--cpu',type=int,default=6)
    a=p.parse_args()
    m=json.loads((a.normalized/'manifest.json').read_text())
    row=next(s for s in m['samples'] if s['name']==a.sample)
    trace=a.normalized/row['trace']
    require(m['status']=='replay_inputs_prepared' and sha_file(trace)==row['sha256'],'trace changed')
    a.out.mkdir(parents=True,exist_ok=False)
    code=(HERE/'replay_memfd.py').read_bytes()
    spec=dict(model=m['model'],sample=a.sample,case=a.case,cpu=a.cpu,seconds=180,
              trace_sha256=row['sha256'],trace_bytes=row['bytes'],config=make_config(m['model'],a.case))
    (a.out/'request.json').write_text(json.dumps(spec,indent=2)+'\n',encoding='utf-8')
    (a.out/'source.json').write_text(json.dumps(dict(wrapper_sha256=hashlib.sha256(code).hexdigest(),
            normalized_manifest_sha256=sha_file(a.normalized/'manifest.json')),indent=2)+'\n',encoding='utf-8')
    # The remote -c payload is a fixed hexadecimal encoding, never shell text
    # interpolated from trace contents, filenames, JSON, or user input.
    command="python3 -B -c 'exec(bytes.fromhex(\""+code.hex()+"\"))'"
    argv=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=30',
          '-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',command]
    started=time.monotonic()
    with (a.out/'response.json').open('xb') as target,(a.out/'transport.log').open('xb') as err:
        proc=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=target,stderr=err)
        try:
            proc.stdin.write(json.dumps(spec,separators=(',',':')).encode()+b'\n')
            with trace.open('rb') as source:
                for block in iter(lambda:source.read(65536),b''):proc.stdin.write(block)
            proc.stdin.close()
            rc=proc.wait(timeout=440)
        except BaseException:
            proc.terminate();proc.wait(timeout=10);raise
    response=json.loads((a.out/'response.json').read_text())
    status=dict(status=response['status'],returncode=rc,seconds=time.monotonic()-started,
                response_sha256=sha_file(a.out/'response.json'),server_files_created=response['server_files_created'])
    (a.out/'transport-status.json').write_text(json.dumps(status,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(status),flush=True)
    require(rc==0 and status['status']=='process_complete_pending_semantic_validation','replay failed; evidence retained')


if __name__=='__main__':main()
