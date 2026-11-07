"""Recover only the pre-dispatch identity-query NUL quoting error.

The original entry, failure receipt, manifest and live controller are immutable.
This helper cannot authenticate, start a service, change a deadline or rerun a job.
"""
import json
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT=Path('C:/pim_gemv/reports/qwen32b-oracle-20261107')
sys.path.insert(0,str(ROOT))
import auth_entry as entry
from common import HIDDEN, pin, read, save, verify_manifest


def main():
    pin();verify_manifest(ROOT)
    failure=read(ROOT/'entry-failure.json')
    assert 'SyntaxError: source code cannot contain null bytes' in failure['error']
    assert read(ROOT/'authentication-return.json')['ssh_returncode']==0
    assert not any((ROOT/n).exists() for n in ['sender.once','sender-launch.json','sender-failure.json','dispatch-existing.once'])
    assert not entry.windows_rows(), 'a replay/authentication helper is present'
    source=(ROOT/'auth_entry.py').read_text('utf-8')
    function=source[source.index('def observe():'):source.index('\ndef main():')]
    assert function.count("b'\\0'")==1
    fixed=function.replace("b'\\0'",'bytes([0])')
    scope=dict(entry.__dict__)
    exec(compile(fixed,'<fixed-existing-service-observation>','exec'),scope)
    until=time.time()+300
    while time.time()<until:
        state=scope['observe']()
        if state['status']=='verified':break
        assert state['status']!='failed',state
        time.sleep(5)
    else:raise TimeoutError('same service listener not verified; no dispatch')
    assert state['window']['invocation']=='e1bf1215bad84566bf6cbf8e6d3544f4'
    assert time.time()<state['window']['deadline_utc']
    assert state['gates']['status']=='passed' and len(state['gates']['cases'])==6
    assert not entry.windows_rows()
    with (ROOT/'dispatch-existing.once').open('x') as f:f.write(str(time.time()))
    save(ROOT/'handshake-verified.json',state)
    save(ROOT/'activation-window.json',state['window'])
    with (ROOT/'sender.stdout.log').open('xb') as out,(ROOT/'sender.stderr.log').open('xb') as err:
        p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/'send.py')],stdout=out,stderr=err,creationflags=HIDDEN)
    row=next(v for v in entry.windows_rows() if v['pid']==p.pid)
    assert row['affinity']==4 and str(ROOT/'send.py') in row['command']
    save(ROOT/'sender-launch.json',row)
    save(ROOT/'dispatch-recovery.json',dict(status='dispatched_same_service',at=time.time(),invocation=state['window']['invocation'],
         original_entry_preserved=True,change="embedded remote b'\\0' replaced with bytes([0]) in observation only",service_restarted=False,
         deadline_reset=False,formal_cases_retried=0,sender=row))
    print(json.dumps(dict(status='dispatched_same_service',sender_pid=p.pid,invocation=state['window']['invocation'])))


if __name__=='__main__':
    try:main()
    except BaseException:
        save(ROOT/'dispatch-recovery-failure.json',dict(at=time.time(),error=traceback.format_exc()))
        raise
