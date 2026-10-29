"""Upload only the two already validated small windows to RAM, verify hash."""
import hashlib
import json
from pathlib import Path
import subprocess
from remote_access import HERE,REPORT

CODE='''
import hashlib,json,sys
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1/gates');r.mkdir(exist_ok=True)
x=json.loads(sys.stdin.buffer.readline());assert x['model'] in ('smollm17','qwen7b')
p=r/(x['model']+'.jsonl.gz');h=hashlib.sha256();n=0
with p.open('xb') as f:
 while True:
  b=sys.stdin.buffer.read(65536)
  if not b:break
  n+=len(b);assert n<=128*1024**2;f.write(b);h.update(b)
assert n==x['bytes'] and h.hexdigest()==x['sha256']
print(json.dumps(dict(model=x['model'],bytes=n,sha256=h.hexdigest(),status='uploaded_to_ram')))
'''

def main():
    old=HERE.parents[1]/'reports/stage540-sampled-traces'
    results=[]
    for model in ('smollm17','qwen7b'):
        p=old/'normalized'/f'{model}-v1/front_q.jsonl.gz'
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        spec=dict(model=model,bytes=p.stat().st_size,sha256=h)
        command="python3 -B -c 'exec(bytes.fromhex(\""+CODE.encode().hex()+"\"))'"
        argv=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',command]
        proc=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        proc.stdin.write(json.dumps(spec).encode()+b'\n')
        with p.open('rb') as f:
            for block in iter(lambda:f.read(65536),b''):proc.stdin.write(block)
        proc.stdin.close()
        stdout=proc.stdout.read();stderr=proc.stderr.read();rc=proc.wait(timeout=60)
        if rc:raise RuntimeError(stderr.decode())
        results.append(json.loads(stdout));print(stdout.decode(),end='',flush=True)
        (REPORT/'gate-uploads.json').write_text(json.dumps(results,indent=2)+'\n')

if __name__=='__main__':main()
