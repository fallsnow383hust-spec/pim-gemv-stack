"""Collect small global VA metadata; no files are created on the server."""
import argparse
import json
from pathlib import Path
import subprocess

from collect_local import MODELS,REMOTE,HERE


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',choices=MODELS,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--cpu',type=int,default=2)
    a=p.parse_args()
    assert not a.out.exists()
    a.out.parent.mkdir(parents=True,exist_ok=True)
    relative,_=MODELS[a.model]
    root=f'{REMOTE}/{relative}/capture'
    command=f'python3 -B - --source {root}/native.jsonl.gz --markers {root}/markers.jsonl --cpu {a.cpu}'
    argv=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=30',
          '-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',command]
    with a.out.with_suffix('.progress.jsonl').open('xb') as err:
        proc=subprocess.run(argv,input=(HERE/'inventory_native_stream.py').read_bytes(),
                            stdout=subprocess.PIPE,stderr=err,timeout=1840)
    if proc.returncode:
        a.out.with_suffix('.failure.txt').write_bytes(proc.stdout)
        raise RuntimeError(f'inventory failed: {proc.returncode}; stderr retained')
    assert len(proc.stdout)<4*1024**2
    result=json.loads(proc.stdout)
    assert result['status']=='full_capture_inventory_passed'
    a.out.write_bytes(json.dumps(result,indent=2).encode()+b'\n')
    print(json.dumps({k:result[k] for k in ('status','total_instructions','page_count','seconds')}))


if __name__=='__main__':main()
