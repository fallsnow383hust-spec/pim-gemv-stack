"""Read-only remote snapshot; never starts, stops, or retries an experiment."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-retry-20261106-v1')
UNIT = 'pim-qwen32b-retry-20261106.service'
os.sched_setaffinity(0, {2})
files = {}
names = ['activation-window.json', 'active.json', 'resources-current.json', 'resources.jsonl',
         'completed.json', 'result.json', 'failure.json', 'guard-failure.json', 'controller.once',
         'runs/head_tail-warm4/result.json', 'runs/head_tail-warm4/producer.json',
         'runs/head_tail-warm4/launch.json', 'runs/head_tail-warm4/job.json',
         'runs/head_tail-warm4/config.json', 'runs/head_tail-warm4/sim.log']
for name in names:
    p = ROOT / name
    if not p.exists():
        files[name] = None
        continue
    assert p.stat().st_size < 8 * 1024 * 1024, name
    data = p.read_bytes()
    files[name] = dict(size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                       base64=base64.b64encode(data).decode())
processes = []
for p in Path('/proc').iterdir():
    if not p.name.isdigit():
        continue
    try:
        command = (p/'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
        cgroup = (p/'cgroup').read_text()
        if str(ROOT) not in command and UNIT not in cgroup:
            continue
        pid = int(p.name)
        row = dict(pid=pid, command=command, cgroup=cgroup,
                   start_ticks=int((p/'stat').read_text().rsplit(')',1)[1].split()[19]),
                   pgid=os.getpgid(pid), sid=os.getsid(pid), affinity=sorted(os.sched_getaffinity(pid)),
                   limits=(p/'limits').read_text(), status=(p/'status').read_text(),
                   wchan=(p/'wchan').read_text(), stat=(p/'stat').read_text())
        if pid == 3880134 and row['start_ticks'] == 216145255:
            row['memfd_sha256'] = hashlib.sha256((p/'exe').read_bytes()).hexdigest()
        processes.append(row)
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        continue
cg = Path('/sys/fs/cgroup/system.slice') / UNIT
limits = {n:(cg/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max','memory.swap.current','cgroup.procs'] if (cg/n).exists()}
case_files = {p.name:p.stat().st_size for p in (ROOT/'runs/head_tail-warm4').iterdir() if p.is_file()}
result = dict(at=time.time(),unit=subprocess.run(['systemctl','show',UNIT,
    '--property=LoadState,ActiveState,SubState,InvocationID,MainPID,Result,ExecMainStatus,ControlGroup,RuntimeMaxUSec'],
    capture_output=True,text=True).stdout, files=files, processes=processes, limits=limits,
    case_file_sizes=case_files, sockets=subprocess.run(['ss','-tanp','sport = :17740'],capture_output=True,text=True).stdout)
print(json.dumps(result))
