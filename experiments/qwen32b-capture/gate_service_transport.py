"""Small real SSH/Windows transport test; never starts or reads a model."""
from datetime import datetime,timezone
import gzip
import hashlib
import json
from pathlib import Path
import queue
import secrets
import subprocess
import sys
import threading
import time

import local_common as common
import receive_stream
from service_transport import MAGIC,ssh_forward_command


REMOTE=r'''
import hashlib,json,os,resource,sys,tempfile,time,types
from pathlib import Path
root=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-timing-input-v3')
assert os.getuid()==1001
assert hashlib.sha256((root/'gate_probe.py').read_bytes()).hexdigest()==probe_sha
sys.path.insert(0,str(root));os.sched_setaffinity(0,{2})
resource.setrlimit(resource.RLIMIT_AS,(512<<20,512<<20))
for name,source in sources.items():
 m=types.ModuleType(name);m.__file__=str(root/(name+'.py'));sys.modules[name]=m
 exec(compile(source,'candidate:'+name,'exec'),m.__dict__)
from service_transport import ServiceTransport
from gate_probe import proc
with tempfile.TemporaryDirectory(prefix='q32-transport-gate-') as tmp:
 dest=Path(tmp)/'qwen32b-first-v1';dest.mkdir()
 payload=bytes(range(256))*1024
 (dest/'selected.fifo').write_bytes(payload)
 t=ServiceTransport(dest,deadline,secret,dict(controller_pid=os.getpid(),invocation_id='ssh-short-gate'))
 print(json.dumps(dict(endpoint=t.endpoint,identity=proc(os.getpid()))),flush=True)
 try:
  while not t.done.wait(.1):t.check()
  t.finish()
  print(json.dumps(dict(result=json.loads((dest.parent/'transport-result.json').read_bytes()),
                       identity=proc(os.getpid()),plain_sha256=hashlib.sha256(payload).hexdigest())),flush=True)
 finally:t.close()
'''


def main():
    report=common.ROOT/'reports/qwen32b-timing-input-v4'
    auth=json.loads((report/'AUTHORIZATION.json').read_bytes())
    deadline=min(time.time()+90,datetime.fromisoformat(auth['deadline_utc']).timestamp())
    assert deadline-time.time()>60
    dest=report/'transport-gate';dest.mkdir(exist_ok=False)
    (dest/'AUTHORIZATION.json').write_text(json.dumps(dict(fixture_only=True,deadline_utc=datetime.fromtimestamp(deadline,timezone.utc).isoformat())))
    sources={n:Path(__file__).with_name(n+'.py').read_text(encoding='utf-8') for n in ['stream_bridge','service_transport']}
    proof=json.loads((report.parent/'qwen32b-timing-input-v3/deployment-check.json').read_bytes())
    secret=secrets.token_bytes(32)
    remote='sources='+repr(sources)+'\nsecret='+repr(secret)+'\ndeadline='+repr(deadline)+'\nprobe_sha='+repr(proof['remote_sha256']['gate_probe.py'])+'\n'+REMOTE
    ssh=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server','python3 -B -']
    with (dest/'server.stderr.log').open('xb') as err:
        p=subprocess.Popen(ssh,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err)
        try:
            p.stdin.write(remote.encode());p.stdin.close()
            lines=queue.Queue()
            def read_lines():
                for line in p.stdout:lines.put(line)
                lines.put(None)
            threading.Thread(target=read_lines,daemon=True).start()
            first=lines.get(timeout=20)
            assert first is not None,'SSH short-gate server exited before listener'
            admission=json.loads(first);endpoint=admission['endpoint']
            common.REPORT=receive_stream.REPORT=dest
            sys.argv[1:]=['small-service-stream','selected']
            receive_stream.main(resource_guard=common.check_deadline_and_disk,
                                ssh_argv=ssh_forward_command(endpoint['port']),auth_bytes=MAGIC+secret,
                                expected_handshake={k:endpoint[k] for k in ['transport','token_sha256','invocation_id','controller_pid']})
            final=json.loads(lines.get(timeout=10))
            assert p.wait(timeout=10)==0
            receipt=json.loads((dest/'small-service-stream-transport.json').read_bytes())
            assert receipt['status']=='complete' and final['result']['status']=='complete'
            chunks=[]
            for part in receipt['streams']['selected']['parts']:
                data=(dest/'traces/small-service-stream'/part['file']).read_bytes()
                assert len(data)==part['bytes'] and hashlib.sha256(data).hexdigest()==part['sha256']
                chunks.append(data)
            payload=gzip.decompress(b''.join(chunks))
            assert payload==bytes(range(256))*1024
            assert hashlib.sha256(payload).hexdigest()==final['plain_sha256']==receipt['footer']['streams']['selected']['plain_sha256']
            result=dict(status='passed',fixture_only=True,loads_model=False,at=time.time(),
                        plaintext_bytes=len(payload),compressed_bytes=receipt['streams']['selected']['bytes'],
                        ssh_exit=p.returncode,receiver_ssh_pid=receipt['ssh_pid'],
                        server=final,admission=admission,receiver_status=receipt['status'],
                        source_sha256={n:hashlib.sha256(Path(__file__).with_name(n+'.py').read_bytes()).hexdigest()
                                       for n in ['stream_bridge','service_transport','receive_stream','gate_service_transport']})
            with (report/'short-gate-ssh.json').open('x',encoding='utf-8') as out:json.dump(result,out,indent=2)
            print(json.dumps({k:result[k] for k in ['status','fixture_only','loads_model','plaintext_bytes','compressed_bytes','ssh_exit','receiver_status']}))
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)


if __name__=='__main__':main()
