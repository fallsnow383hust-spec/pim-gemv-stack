"""Read two process samples and the owner's status without changing the running pair."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def snapshot(root):
    path=root/'formal-state.json'
    owner=json.loads(path.read_text()) if path.exists() else {}
    info=dict(time_beijing=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec='seconds'),
              owner=owner)
    unit=('pim-itlb32b-formal-20261115-r1.service' if root.name=='itlb32b-pair-20261115-r1'
          else 'pim-itlb32b-formal-20261115-v2.service')
    binary = root/'build-itlb/pim_ooo'
    if root.name == 'itlb32b-official5-20261115-v1':
        unit = 'pim-itlb32b-official5-formal-20261115.service'
        binary = root/'build/pim_ooo'
    command=['systemctl','--user','show',unit]
    for key in ('ActiveState','MainPID','InvocationID','MemorySwapCurrent','LimitAS','CPUQuotaPerSecUSec'):
        command.extend(['-p',key])
    info['unit']=dict(l.split('=',1) for l in subprocess.check_output(command,text=True).splitlines() if '=' in l)
    if owner.get('pid'):
        proc=Path('/proc')/str(owner['pid'])
        try:
            stat=(proc/'stat').read_text().rsplit(')',1)[1].split()
            exe=os.readlink(proc/'exe')
            cgroup=(proc/'cgroup').read_text().strip()
            info['process']=dict(pid=owner['pid'],start_ticks=int(stat[19]),cpu_ticks=int(stat[11])+int(stat[12]),
                executable=exe,cgroup=cgroup,matched=int(stat[19])==owner['start_ticks'] and
                Path(exe).samefile(binary) and cgroup.endswith('/'+unit))
        except (OSError,IndexError):
            pass
    info['phases']={}
    for mode in ('baseline','neighborhood'):
        folder=root/('formal-'+mode)
        log=folder/'sim.log'
        item=dict(started=folder.exists(),output_exists=(folder/'output.json').exists())
        if log.exists():
            with log.open('rb') as f:
                item['progress']=[json.loads(l.split(' ',1)[1]) for l in
                    f.read(8192).decode(errors='replace').splitlines() if l.startswith('STAGE511_PROGRESS ') and l.endswith('}')]
        info['phases'][mode]=item
    return info


if __name__=='__main__':
    root=Path(sys.argv[1]).resolve()
    first=snapshot(root)
    time.sleep(3)
    print(json.dumps(dict(first=first,second=snapshot(root))))
