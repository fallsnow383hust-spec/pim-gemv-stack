"""Restore only never-started prepared files under a live owner SSH session."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parent
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','pim-server']
def main():
    assert not (ROOT/'owner.once').exists(),'Never restore an attempted campaign automatically'
    plan=json.loads((ROOT/'activation-files.json').read_bytes())
    for name,section in plan.items():
        files={}
        for rel,meta in section['files'].items():
            data=(ROOT/meta['local']).read_bytes()
            assert hashlib.sha256(data).hexdigest()==meta['sha256'] and len(data)<8*1024**2
            files[rel]=base64.b64encode(data).decode()
        code='''import pathlib,json,base64,hashlib,subprocess
section=SECTION;files=FILES
u=subprocess.run(['systemctl','show',section['unit'],'-p','ActiveState','-p','MainPID'],capture_output=True,text=True,check=True)
u=dict(s.split('=',1) for s in u.stdout.splitlines());assert u['MainPID']=='0' and u['ActiveState'] in ('inactive','failed')
r=pathlib.Path(section['remote']);restored=False
if not r.exists():
 r.mkdir(parents=True,exist_ok=False);restored=True
 for rel,encoded in files.items():
  p=r/rel;assert p.resolve().is_relative_to(r.resolve());p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(base64.b64decode(encoded))
else:
 assert not any((r/n).exists() for n in ['controller.once','attempt.once','runs','cases','activation-window.json'])
for rel,meta in section['files'].items():assert hashlib.sha256((r/rel).read_bytes()).hexdigest()==meta['sha256'],rel
print(json.dumps({'restored':restored,'verified':True,'root':str(r)}))
'''.replace('SECTION',repr(section)).replace('FILES',repr(files))
        result=subprocess.run(SSH+['python3','-B','-'],input=code.encode(),capture_output=True,timeout=120,creationflags=0x08000000)
        assert result.returncode==0,result.stderr.decode(errors='replace')[-1500:]
        (ROOT/(name+'-activation-files-verified.json')).write_text(result.stdout.decode(),encoding='utf8')
if __name__=='__main__':main()
