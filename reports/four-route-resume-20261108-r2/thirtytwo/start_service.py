"""One personal sudo authentication; no experiment clock before service activation."""
import os
from pathlib import Path
import subprocess
import time
from common import GIB, SERVER, SPAN, UNIT, read, save, verify_manifest
from controller import unit

ROOT = Path(__file__).resolve().parent


def main():
    assert str(ROOT) == SERVER
    verify_manifest(ROOT)
    assert unit()['LoadState'] == 'not-found'
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            assert 'pim-qwen32b-' not in (proc/'cgroup').read_text(), 'another 32B task is active'
        except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    assert not any((ROOT / n).exists() for n in ['controller.once', 'start.once', 'activation-window.json', 'failure.json'])
    # Authentication is confined to this reviewed systemd command; no credentials
    # are read, saved, passed on stdin, or reused to run arbitrary elevated code.
    subprocess.run(['sudo', '-v'], check=True)
    rows = []
    for i in range(3):
        if i:
            time.sleep(10)
        available = int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0]) * 1024
        disk = os.statvfs(ROOT)
        rows.append(dict(at=time.time(), available=available, disk_free=disk.f_bavail*disk.f_frsize))
    save(ROOT / 'authenticated-headroom.json', rows)
    assert all(x['available'] >= 50*GIB and x['disk_free'] >= 32*GIB for x in rows)
    verify_manifest(ROOT)
    assert unit()['LoadState'] == 'not-found'
    with (ROOT / 'start.once').open('x') as f:
        f.write(str(time.time()))
    cmd = ['sudo', '-n', 'systemd-run', '--unit='+UNIT, '--collect', '--uid=xfy',
           '--property=WorkingDirectory='+SERVER, '--property=MemoryAccounting=yes',
           '--property=MemoryHigh=infinity', '--property=MemoryMax=infinity', '--property=MemorySwapMax=0',
           '--property=LimitAS=137438953472', '--property=LimitCORE=0', '--property=CPUAffinity=2 6',
           '--property=KillMode=control-group', '--property=RuntimeMaxSec='+str(SPAN),
           '--property=NoNewPrivileges=yes', '/usr/bin/python3', '-B', str(ROOT/'controller.py')]
    subprocess.run(cmd, check=True)


if __name__ == '__main__':
    main()
