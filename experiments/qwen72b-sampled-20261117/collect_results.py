"""Collect small evidence for the registered sample run and release its own read-only mounts."""
from pathlib import Path
import argparse
import json
import shlex
import subprocess
import time
import traceback
from model_store import REPORT, WORK, save
from read_only_mount import REMOTE, ssh

WINDOWS=('layer-001','layer-014','layer-040','layer-066','layer-080','entry','head_tail')


def remote(identity,command):
    return subprocess.check_output([*ssh(identity),command],timeout=45)


def read_state(identity,relative):
    path=shlex.quote(REMOTE+'/'+relative)
    raw=remote(identity,f'if test -f {path}; then cat {path}; else echo null; fi')
    if len(raw)>8<<20:raise ValueError('unexpectedly large result evidence')
    return json.loads(raw)


def release(identity,slot):
    if slot not in ('model','trace-mount'):raise ValueError('unexpected mountpoint')
    path=shlex.quote(REMOTE+'/'+slot)
    remote(identity,f'if test "$(findmnt -n -o FSTYPE,SOURCE --mountpoint {path})" = "fuse.sshfs qwen72b-readonly"; then fusermount3 -u {path}; fi')


def monitor(identity):
    released=False
    while True:
        try:
            if not released and (REPORT/'capture-receipt.json').is_file():
                release(identity,'model')
                released=True
            state=read_state(identity,'timing/state.json')
            if (WORK/'trace-receiver-failure.json').is_file() or state and state.get('status')=='failed':
                failure='terminal-failure-r2.json' if (WORK/'attempt-r2.json').is_file() else 'terminal-failure.json'
                save(REPORT/failure,dict(time=time.time(),timing=state,
                     receiver=json.loads((WORK/'trace-receiver-failure.json').read_bytes())
                     if (WORK/'trace-receiver-failure.json').is_file() else None))
                return
            if state and state.get('status')=='completed':
                cases=state.get('cases',['baseline','mshr-release'])
                if state['results']!=len(WINDOWS)*len(cases):raise ValueError('incomplete formal result')
                evidence=dict(state=state,windows={})
                for win in WINDOWS:
                    pair=read_state(identity,'timing/'+win+'/pair.json')
                    baseline=read_state(identity,'timing/'+win+'/baseline/accepted.json')
                    oracle=read_state(identity,'timing/'+win+'/mshr-release/accepted.json')
                    if (baseline['input']!=oracle['input'] or baseline['metrics']['layout_sha256']!=oracle['metrics']['layout_sha256']
                            or pair['baseline_cycles']!=baseline['metrics']['measured_cycles']
                            or pair['oracle_cycles']!=oracle['metrics']['measured_cycles']):
                        raise ValueError('mismatched result pair '+win)
                    evidence['windows'][win]=dict(pair=pair,baseline=baseline,oracle=oracle)
                    for case in cases:
                        if case in ('baseline','mshr-release'):continue
                        row=read_state(identity,'timing/'+win+'/'+case+'/accepted.json')
                        if row['input']!=oracle['input'] or row['metrics']['layout_sha256']!=oracle['metrics']['layout_sha256']:
                            raise ValueError('PTW capacity input/layout mismatch '+win+'/'+case)
                        evidence['windows'][win][case]=row
                save(REPORT/'timing-results.json',evidence)
                release(identity,'trace-mount')
                return
        except (subprocess.SubprocessError,OSError) as error:
            save(WORK/'collection-status.json',dict(status='retrying',error=type(error).__name__,time=time.time()))
        time.sleep(60)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--identity',required=True,type=Path)
    try:monitor(p.parse_args().identity)
    except Exception:
        save(WORK/'collection-failure.json',dict(error=traceback.format_exc(),time=time.time()))
        raise
