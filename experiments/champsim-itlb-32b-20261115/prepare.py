"""Build and gate the November 13 four-level runner on the experiment host."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
import traceback


ROOT = Path(__file__).resolve().parent
REPO = ROOT / 'source'
TOOLS = REPO / 'experiments/champsim-itlb-4level-20261113'
CONFIGS = REPO / 'configs'
CFG = CONFIGS / 'champsim_mmu_4level_itlb_8_16.cfg'
PIPE = CONFIGS / 'champsim_pipeline_4level_itlb.json'
CORE = ROOT.parent / 'stage534-validation-r1/new-champsim'
HIST = ROOT.parent / 'neighborhood-speedup-20261111-v1'
INC = Path.home() / 'projects/ChampSim/vcpkg_installed/x64-linux/include'
BUILD = ROOT / 'build-itlb'
SIM = BUILD / 'pim_ooo'
GIB = 2**30


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    temp = path.with_name(path.name + '.writing')
    temp.write_text(json.dumps(data, indent=2) + '\n')
    os.replace(temp, path)


def available():
    mem = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                   if line.startswith('MemAvailable:'))) * 1024
    return mem, shutil.disk_usage(ROOT).free


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def monitored(argv, log, *, cwd=ROOT, env=None, monitor=None, on_start=None, timeout=1800):
    started = time.monotonic()
    with log.open('x') as f:
        proc = subprocess.Popen(list(map(str, argv)), cwd=cwd, env=env, stdout=f,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            if on_start:
                on_start(proc)
            while proc.poll() is None:
                mem, disk = available()
                check(mem >= 32*GIB and disk >= 32*GIB,
                      f'32 GiB reserve reached: memory={mem} disk={disk}')
                if monitor:
                    monitor(proc, mem, disk)
                check(time.monotonic() - started < timeout, f'timeout {timeout}s: {log.name}')
                time.sleep(.5)
            check(proc.returncode == 0, f'{log.name}: exit {proc.returncode}')
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(15)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


def prepare():
    check(sha(CFG) == '807a87d6aaebef9023ff7bc0baf3621926a5fea0ab150d52b5fd785a07c5da97', 'MMU cfg')
    hashes = read(TOOLS / 'core-sha256.json')
    for name, expected in hashes.items():
        check(sha(CORE / name) == expected, f'core mismatch: {name}')
    on = read(PIPE)
    check(on['neighborhood'] == dict(enabled=False, scan_latency=1, scan_width=1), 'baseline config')
    on['neighborhood']['enabled'] = True
    save(ROOT / 'neighborhood.json', on)
    check(not BUILD.exists(), 'build dir already exists')
    monitored(['python3','-B',TOOLS/'build.py','--champsim',CORE,'--include',INC,'--build',BUILD,'--jobs','2'],
              ROOT/'build.log')
    env = dict(os.environ, RUNNER_TEMP=str(ROOT), OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    monitored(['bash',TOOLS/'qualify.sh','frontend'], ROOT/'frontend-gates.log', env=env)
    # Use the previous small real-trace fixture to exercise both mechanisms with I-side requests.
    small = []
    for name, pipeline in [('baseline', PIPE), ('neighborhood', ROOT/'neighborhood.json')]:
        output = ROOT / (name + '-gate.json')
        monitored([SIM,pipeline,CFG,HIST/'gate.jsonl.gz',output], ROOT/(name+'-gate.log'), env=env)
        s = read(output)['summary']
        f = s['instruction_translation']
        check(s['status']=='passed' and f['requests']==f['completed']>0 and f['final_itlb_mshrs']==0,
              'gate instruction translation or drain: '+name)
        check(s['mmu_final_occupancy']==[0]*5 and s['neighborhood']['enabled']==(name=='neighborhood'),
              'gate resources or mode: '+name)
        check(s['neighborhood']['updates']>0 if name=='neighborhood' else s['neighborhood']['updates']==0,
              'gate neighborhood did not exercise expected path')
        small.append(dict(case=name, layout=s['physical_layout']['layout_sha256'],retired=s['retired'],
                          itlb_requests=f['requests'],walks=f['walks'],updates=s['neighborhood']['updates']))
    check(small[0]['layout']==small[1]['layout'] and small[0]['retired']==small[1]['retired'],'unmatched gates')
    return dict(accepted=True, source_commit='6f0e3d256647f2826bb9b436e513988ebf8f5ae2',
                core_files=len(hashes), binary_sha256=sha(SIM),cfg_sha256=sha(CFG),
                baseline_sha256=sha(PIPE),neighborhood_sha256=sha(ROOT/'neighborhood.json'),gates=small)


if __name__ == '__main__':
    try:
        result = prepare()
    except BaseException:
        save(ROOT/'build-result.json',dict(accepted=False,traceback=traceback.format_exc(),time=time.time()))
        raise
    save(ROOT/'build-result.json',dict(result,time=time.time()))
