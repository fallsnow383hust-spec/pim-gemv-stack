"""Read-only check for the existing user cgroup launch facility."""
import json
from remote_access import call

print(json.dumps(call(r'''
import json,os,subprocess
from pathlib import Path
out=dict(uid=os.getuid(),cgroup=Path('/proc/self/cgroup').read_text())
for name,argv in [('version',['systemd-run','--version']),('user',['systemctl','--user','show','--property=Version']),('cores',['lscpu','-p=CPU,CORE,SOCKET,ONLINE'])]:
 p=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10,text=True)
 out[name]=dict(returncode=p.returncode,stdout=p.stdout,stderr=p.stderr)
print(json.dumps(out))
'''),indent=2))
