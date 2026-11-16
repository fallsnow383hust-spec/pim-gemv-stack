"""Read a compact live snapshot of this campaign, with the actual simulator identity."""
from collections import deque
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys


def snapshot(work):
    unit = work.name+'.service'
    output = subprocess.check_output(['systemctl','--user','show',unit,'-p','ActiveState','-p','SubState',
        '-p','InvocationID','-p','ControlGroup','-p','Result','-p','MainPID','-p','MemoryCurrent',
        '-p','MemoryMax','-p','MemorySwapMax','-p','CPUUsageNSec'],text=True)
    service = dict(row.split('=',1) for row in output.splitlines())
    result = dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),unit=unit,service=service,
                  processes=[],input_ready=(work/'input-ready.json').is_file())
    rel = service.get('ControlGroup','').lstrip('/')
    if rel:
        cg = Path('/sys/fs/cgroup')/rel
        for key in ('memory.current','memory.peak','memory.swap.current','cpu.max'):
            if (cg/key).is_file():
                result[key]=(cg/key).read_text().strip()
        if (cg/'cgroup.procs').is_file():
            for pid in (cg/'cgroup.procs').read_text().split():
                proc = Path('/proc')/pid
                try:
                    if (proc/'comm').read_text().strip() != 'pim_ooo':
                        continue
                    fields = (proc/'stat').read_text().rsplit(')',1)[1].split()
                    result['processes'].append(dict(pid=int(pid),start_ticks=int(fields[19]),
                        cpu_ticks=int(fields[11])+int(fields[12]),command=(proc/'cmdline').read_bytes().split(b'\0')[:-1][0].decode(),
                        cgroup=(proc/'cgroup').read_text().strip()))
                except (FileNotFoundError, ProcessLookupError, PermissionError):
                    continue
    for name in ('state','campaign','failure'):
        path = work/(name+'.json')
        if path.is_file():
            result[name]=json.loads(path.read_bytes())
    case = result.get('state',{}).get('case')
    log = work/case/'sim.log' if case else None
    if log and log.is_file():
        with log.open('rb') as stream:
            progress=deque((line for line in stream if line.startswith(b'STAGE511_PROGRESS ')),maxlen=1)
        if progress:
            result['progress']=json.loads(progress[0].split(b' ',1)[1])
    return result


if __name__=='__main__':
    print(json.dumps(snapshot(Path(sys.argv[1])),indent=2))
