"""Start the approved bounded conversion once, after all official shard SHAs pass."""
import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import time
from local_common import ROOT,REPORT,GIB,guard,save,single_cpu


def main():
    import msvcrt
    lock=(REPORT/'preparation-watcher.lock').open('a+b');lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    single_cpu();started=time.time()
    assert json.loads((REPORT/'conversion-gate.json').read_text())['status']=='passed'
    while True:
        r=guard();download=json.loads((REPORT/'download-state.json').read_text())
        if download['status']=='complete':
            assert len(download['completed'])==17
            if r['available']>=int(8.5*GIB):break
            phase='waiting_for_memory_reserve'
        else:phase='waiting_download' if download['status']=='running' else 'waiting_download_recovery'
        save('preparation-watcher.json',dict(status=phase,started=started,updated=time.time(),download_status=download['status'],completed_shards=len(download['completed']),resource=r))
        time.sleep(10)
    assert not (REPORT/'conversion-state.json').exists(),'conversion already attempted; inspect before any recovery'
    argv=[sys.executable,'-X','utf8','-B',str(ROOT/'experiments/qwen32b-capture/convert_bounded.py'),'--convert']
    with (REPORT/'conversion.stdout.log').open('xb') as out,(REPORT/'conversion.stderr.log').open('xb') as err:
        p=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=out,stderr=err,creationflags=subprocess.CREATE_NO_WINDOW)
        class FT(ctypes.Structure):_fields_=[('lo',wintypes.DWORD),('hi',wintypes.DWORD)]
        times=[FT() for _ in range(4)]
        ctypes.windll.kernel32.GetProcessTimes.argtypes=[wintypes.HANDLE]+[ctypes.POINTER(FT)]*4
        assert ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(p._handle)),*[ctypes.byref(t) for t in times])
        receipt=dict(pid=p.pid,creation_filetime=times[0].hi*2**32+times[0].lo,command=argv,started=time.time())
        save('conversion-launch.json',receipt);save('preparation-watcher.json',dict(status='converting',child=receipt))
        # The converter enforces its own 6h, 1GiB RSS and 8GiB available guards.
        result=p.wait(timeout=6*3600+30)
        save('preparation-watcher.json',dict(status='complete' if result==0 else 'conversion_failed',returncode=result,ended=time.time(),child=receipt))


if __name__=='__main__':
    try:main()
    except BaseException as e:save('preparation-watcher-failure.json',dict(error=repr(e),at=time.time()));raise
