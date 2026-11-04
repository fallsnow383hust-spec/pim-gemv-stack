"""Linux-only ownership test using two tiny disposable children, never a simulator."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent/'handover-test-v2'


def identity(pid):
    d=Path('/proc')/str(pid);f=(d/'stat').read_text().rsplit(')',1)[1].split()
    return dict(pid=pid,start_ticks=int(f[19]),command=(d/'cmdline').read_bytes().replace(b'\0',b' ').decode(),pgid=os.getpgid(pid),sid=os.getsid(pid),affinity=sorted(os.sched_getaffinity(pid)))


def main():
    ROOT.mkdir(exist_ok=False)
    source='''import json,os,pathlib,subprocess,sys,time
r=pathlib.Path(sys.argv[1]);children=[]
for i in range(2):
 code="import pathlib,sys,time; time.sleep(1); pathlib.Path(sys.argv[1]).write_text('once');"
 children.append(subprocess.Popen([sys.executable,'-c',code,str(r/('done'+str(i)))],start_new_session=True))
(r/'children.json').write_text(json.dumps([p.pid for p in children]))
time.sleep(20)
'''
    parent=subprocess.Popen([sys.executable,'-c',source,str(ROOT)],start_new_session=True)
    try:
        until=time.monotonic()+5
        while not (ROOT/'children.json').exists():
            assert time.monotonic()<until;time.sleep(.01)
        original=identity(parent.pid);children=[identity(pid) for pid in json.loads((ROOT/'children.json').read_text())]
        assert identity(parent.pid)==original;os.kill(parent.pid,signal.SIGSTOP)
        until=time.monotonic()+5
        while not all((ROOT/('done'+str(i))).exists() for i in range(2)):
            assert time.monotonic()<until;time.sleep(.02)
        while not all((Path('/proc')/str(c['pid'])/'stat').read_text().rsplit(')',1)[1].split()[0]=='Z' for c in children):
            assert time.monotonic()<until;time.sleep(.01)
        for child in children:
            d=Path('/proc')/str(child['pid']);f=(d/'stat').read_text().rsplit(')',1)[1].split()
            assert f[0]=='Z' and int(f[19])==child['start_ticks'] and len(f)==50 and int(f[49])==0
            actual=identity(child['pid'])
            assert all(actual[k]==v for k,v in child.items() if k!='command')
        f=(Path('/proc')/str(parent.pid)/'stat').read_text().rsplit(')',1)[1].split();assert f[0]=='T'
        assert identity(parent.pid)==original
        os.kill(parent.pid,signal.SIGKILL);parent.wait(timeout=5)
        result=dict(passed=True,children_continued_while_parent_stopped=True,zombie_exit_status_exact=True,
                    identity_checks=True,restarts=0,parent=original,children=children)
        (ROOT.parent/'handover-tests.json').write_text(json.dumps(result)+'\n');print(json.dumps(result))
    finally:
        if parent.poll() is None:parent.kill();parent.wait()


if __name__=='__main__':main()
