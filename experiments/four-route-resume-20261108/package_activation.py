"""Keep the small verified PT5 executable locally, avoiding rebuild on login loss."""
import base64
import hashlib
import json
import time
from prepare import OUT,SOURCE,remote,read,sha,write

def main():
    root='/dev/shm/pim-pt5-resume-20261108-v1'
    response=remote("import pathlib,hashlib,json,base64;p=pathlib.Path(%r)/'build-5-link-fix/pim_ooo';assert p.stat().st_size<8*1024**2;b=p.read_bytes();print(json.dumps({'data':base64.b64encode(b).decode(),'sha256':hashlib.sha256(b).hexdigest()}))"%root)
    data=base64.b64decode(response['data'])
    assert hashlib.sha256(data).hexdigest()==response['sha256']==read(OUT/'pt5/runtime-verified.json')['binary']
    target=OUT/'pt5/build-5-link-fix/pim_ooo';target.parent.mkdir(exist_ok=True);target.write_bytes(data)
    manifest=read(OUT/'pt5/runtime-manifest.json')
    canonical=(OUT/'pt5/runtime-manifest.json').read_bytes()
    receipt=remote("import pathlib,json,base64,hashlib;p=pathlib.Path(%r)/'runtime-manifest.json';b=base64.b64decode(%r);assert json.loads(p.read_bytes())==json.loads(b);p.write_bytes(b);print(json.dumps({'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))"%(root,base64.b64encode(canonical).decode()))
    assert receipt['sha256']==hashlib.sha256(canonical).hexdigest()
    names=list(manifest['files'])+['runtime-manifest.json','build-5-link-fix/pim_ooo']
    pt5=dict(remote=root,unit='pim-pt5-resume-20261108.service',files={n:dict(local='pt5/'+n,sha256=sha(OUT/'pt5'/n)) for n in names})
    fullnames=[p.name for p in (OUT/'full/bundle').iterdir() if p.is_file()]
    full=dict(remote='/dev/shm/pim-full-resume-20261108-v1',unit='pim-full-resume-20261108.service',files={n:dict(local='full/bundle/'+n,sha256=sha(OUT/'full/bundle'/n)) for n in fullnames})
    write(OUT/'activation-files.json',dict(pt5=pt5,full=full))
    for n in ['owner.py','auth.py','restore_tmpfs.py','server_start.py']:write(OUT/n,(SOURCE/n).read_text('utf8'))
    write(OUT/'pt5/binary-local-receipt.json',dict(time=time.time(),bytes=len(data),sha256=response['sha256'],purpose='small executable backup only; no model or trace copied'))
    print(json.dumps(dict(pt5_executable_bytes=len(data),restorable_files=len(names)+len(fullnames))))
if __name__=='__main__':main()
