"""Collection only after an identified local-owner handoff; never starts simulations."""
import msvcrt
import subprocess
import time
import traceback
from client import REPORT, collect, finish, read, save
from live_status import status


def main():
    with (REPORT/'owner.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        plan=read(REPORT/'manifest.json')
        while True:
            try:
                names=collect(plan);live=status()
                save(REPORT/'collector-live.json',live)
                if live['service']['ActiveState']!='active' and not live['running']:
                    finish(plan,names,0 if 'complete.json' in names else 1);return
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as err:
                print('Read/collection retry',repr(err),flush=True)
            time.sleep(30)


if __name__=='__main__':
    try:main()
    except Exception:
        save(REPORT/f'collector-failure-{int(time.time())}.json',dict(utc=time.time(),error=traceback.format_exc()))
        raise
