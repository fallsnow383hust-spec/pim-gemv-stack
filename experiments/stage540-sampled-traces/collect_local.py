"""Run the read-only remote sampler; store capped candidate traces locally."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time

HERE=Path(__file__).resolve().parent
REMOTE='/home/xfy/projects/pim-gemv-stack-stage512-20260927'
MODELS={
 'smollm17':('stage536-smollm17-pilot-v1/smollm2-17b',24),
 'qwen7b':('stage536-qwen-large-pilot-v1/qwen25-7b',28),
}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',choices=MODELS,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--cpu',type=int,default=2)
    p.add_argument('--max-mib',type=int,default=128)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    relative,layers=MODELS[a.model]
    code=(HERE/'sample_native_stream.py').read_bytes()
    source=f'{REMOTE}/{relative}/capture/native.jsonl.gz'
    markers=f'{REMOTE}/{relative}/capture/markers.jsonl'
    # All remote values are fixed inventory paths or parsed integers.
    command=f'python3 -B - --source {source} --markers {markers} --layers {layers} --cpu {a.cpu}'
    argv=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=30',
          '-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',command]
    def state(data):
        (a.out/'state.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    state(dict(status='starting',model=a.model,argv=argv,server_writes=False,
        sampler_sha256=hashlib.sha256(code).hexdigest(),source_sha_policy='retained capture provenance and stat identity, no rehash'))
    total=0;sha=hashlib.sha256();started=time.monotonic()
    with (a.out/'remote-progress.jsonl').open('wb') as log, (a.out/'candidates.jsonl.gz').open('xb') as target:
        proc=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log)
        try:
            proc.stdin.write(code);proc.stdin.close()
            while True:
                block=proc.stdout.read(65536)
                if not block:break
                total+=len(block)
                if total>a.max_mib*1024**2:
                    raise RuntimeError('local candidate archive cap reached')
                sha.update(block);target.write(block)
            rc=proc.wait(timeout=20)
            if rc:raise RuntimeError(f'sampler exited {rc}')
        except BaseException as exc:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=10)
            state(dict(status='failed',error=repr(exc),model=a.model,bytes=total,
                seconds=time.monotonic()-started,partial_evidence_preserved=True))
            raise
    result=dict(status='extracted_pending_validation',model=a.model,archive_bytes=total,
        archive_sha256=sha.hexdigest(),sampler_sha256=hashlib.sha256(code).hexdigest(),
        seconds=time.monotonic()-started,server_writes=False,
        whole_model_performance_accepted=False)
    state(result)
    print(json.dumps(result))


if __name__=='__main__':main()
