"""One-shot cleanup of the identity-verified failed 2026-11-06 case only."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

ROOT = Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-retry-20261106-v1')
UNIT = 'pim-qwen32b-retry-20261106.service'
CGROUP = '0::/system.slice/' + UNIT + '\n'

def ident(pid):
    p = Path('/proc') / str(pid)
    return dict(pid=pid, command=(p/'cmdline').read_bytes().split(b'\0')[:-1],
                start_ticks=int((p/'stat').read_text().rsplit(')', 1)[1].split()[19]),
                pgid=os.getpgid(pid), sid=os.getsid(pid), affinity=sorted(os.sched_getaffinity(pid)),
                cgroup=(p/'cgroup').read_text(), limits=(p/'limits').read_text(),
                status=(p/'status').read_text(), wchan=(p/'wchan').read_text())

def unit():
    r = subprocess.run(['systemctl', 'show', UNIT,
        '--property=LoadState,ActiveState,SubState,InvocationID,MainPID,Result,ExecMainStatus,ControlGroup'],
        capture_output=True, text=True, check=True)
    return dict(x.split('=', 1) for x in r.stdout.splitlines())

u = unit()
assert u['InvocationID'] == 'd29b75dabc3c4d64a9928fb99e55ae76'
assert u['MainPID'] == '3878625' and u['ActiveState'] == 'active'
controller = ident(3878625)
sim = ident(3880134)
expected_commands = [
    [b'/usr/bin/python3', b'-B', str(ROOT/'controller.py').encode()],
    [b'/proc/self/fd/5', str(ROOT/'runs/head_tail-warm4/config.json').encode(),
     b'/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage536-smollm17-pilot-v1/smollm2-17b/mmu.cfg',
     b'-', str(ROOT/'runs/head_tail-warm4/output.json').encode()]]
for p, tick, cpu, command in zip([controller, sim], [216111941,216145255], [2,6], expected_commands):
    assert p['command'] == command and p['start_ticks'] == tick
    assert p['pgid'] == p['sid'] == p['pid'] and p['affinity'] == [cpu]
    assert p['cgroup'] == CGROUP
    assert '137438953472' in p['limits']
    assert next(x.split()[1] for x in p['status'].splitlines() if x.startswith('VmSwap:')) == '0'
    p['command'] = [x.decode() for x in p['command']]
cg = Path('/sys/fs/cgroup/system.slice') / UNIT
limits = {n:(cg/n).read_text().strip() for n in ['memory.high','memory.max','memory.swap.max','memory.swap.current']}
assert limits == {'memory.high':'max','memory.max':'max','memory.swap.max':'0','memory.swap.current':'0'}
binary_sha = hashlib.sha256(Path('/proc/3880134/exe').read_bytes()).hexdigest()
assert binary_sha == '081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3'
window = json.loads((ROOT/'activation-window.json').read_text())
assert window['invocation_id'] == u['InvocationID'] and window['span_seconds'] == 7200
receipt = dict(at=time.time(),reason='Windows sender failed with BrokenPipeError and SSH connection reset at 1793952133.0543792; sender and SSH exit independently verified. No restart.',
               before=dict(unit=u,controller=controller,simulator=sim,limits=limits,binary_sha256=binary_sha,
               resources=json.loads((ROOT/'resources-current.json').read_text()),
               sockets=subprocess.run(['ss','-tnp','sport = :17740'],capture_output=True,text=True).stdout),
               action='SIGTERM to verified simulator process group only; controller records failure and exits')
print(json.dumps(receipt), flush=True)
# Re-check start ticks and process group immediately before signalling.
again = ident(3880134)
assert again['start_ticks'] == 216145255 and again['pgid'] == 3880134 and again['cgroup'] == CGROUP
os.killpg(3880134, signal.SIGTERM)
for _ in range(40):
    if not Path('/proc/3880134').exists() and not Path('/proc/3878625').exists():
        break
    time.sleep(0.5)
receipt['after'] = dict(at=time.time(),unit=unit(),
    old_pid_exists={str(p):Path('/proc',str(p)).exists() for p in [3878625,3880134]},
    listener=subprocess.run(['ss','-ltnp','sport = :17740'],capture_output=True,text=True).stdout)
print(json.dumps(receipt), flush=True)
