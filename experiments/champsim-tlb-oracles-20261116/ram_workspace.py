"""Linux tmpfs execution envelope for the November 16 experiment."""
import ctypes
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import time


WORK = Path(__file__).resolve().parent
SERVER = Path.home() / 'projects/pim-gemv-stack-stage512-20260927'
PREVIOUS = SERVER / 'leaf-wait-20261115-v1'
GIB = 2**30
DEFAULT_HOST_RESERVE_BYTES = 32 * GIB


class HostMemoryReserveReached(RuntimeError):
    def __init__(self, available, start_available, reserve_bytes=DEFAULT_HOST_RESERVE_BYTES):
        self.available = available
        self.start_available = start_available
        self.reserve_bytes = reserve_bytes
        super().__init__(f'host MemAvailable {available} bytes below reserve of {reserve_bytes} bytes')


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    temp = path.with_suffix('.writing')
    temp.write_text(json.dumps(value, indent=2) + '\n')
    temp.replace(path)


def available_memory():
    line = next(s for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:'))
    return int(line.split()[1]) * 1024


def timestamp():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def enter(unit):
    """Constrain this process and descendants to writes inside this job's tmpfs."""
    check(WORK.parent == Path('/tmp') and WORK.stat().st_uid == os.getuid(), 'private temp directory')
    fstype = subprocess.check_output(['findmnt', '-no', 'FSTYPE', '-T', str(WORK)], text=True).strip()
    check(fstype == 'tmpfs' and platform.machine() == 'x86_64', 'expected x86_64 tmpfs')
    cg = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
    check(cg.name == unit + '.service' and (cg/'memory.swap.max').read_text().strip() == '0', 'unit or swap limit')
    quota, period = (cg/'cpu.max').read_text().split()
    check(quota != 'max' and int(quota) <= int(period), 'one CPU quota')
    os.environ.update(TMPDIR=str(WORK), TMP=str(WORK), TEMP=str(WORK), PYTHONDONTWRITEBYTECODE='1',
                      OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    os.chdir(WORK)
    libc = ctypes.CDLL(None, use_errno=True)
    def success(result):
        if result < 0:
            err = ctypes.get_errno(); raise OSError(err, os.strerror(err))
        return result
    # Landlock ABI 3 introduced TRUNCATE. Only read/execute rights are left unhandled.
    check(success(libc.syscall(444, 0, 0, 1)) >= 3, 'Landlock ABI 3 required for write isolation')
    write_file = 1 << 1
    handled = write_file | sum(1 << bit for bit in range(4, 15))
    mask = ctypes.c_uint64(handled)
    rules = success(libc.syscall(444, ctypes.byref(mask), ctypes.sizeof(mask), 0))
    class PathRule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [('rights', ctypes.c_uint64), ('parent_fd', ctypes.c_int32)]
    try:
        for path, rights in ((WORK, handled), (Path('/dev/null'), write_file)):
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                rule = PathRule(rights, fd)
                success(libc.syscall(445, rules, 1, ctypes.byref(rule), 0))
            finally:
                os.close(fd)
        success(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
        success(libc.syscall(446, rules, 0))
    finally:
        os.close(rules)
    # Open without truncating or writing any bytes to verify an owned reference file is protected.
    try:
        fd = os.open(PREVIOUS/'formal4/result.json', os.O_WRONLY)
    except PermissionError:
        pass
    else:
        os.close(fd); raise RuntimeError('persistent reference was writable')
    return cg


def monitored(args, log, cg, *, env=None, state=None, label=None, timeout=7200,
              reserve_bytes=DEFAULT_HOST_RESERVE_BYTES):
    started = time.monotonic()
    start_available = available_memory()
    info = dict(start=timestamp(), start_available=start_available, min_mem_available=start_available,
                host_reserve_bytes=reserve_bytes, max_swap=0, peak_process_rss=0)
    if start_available < reserve_bytes:
        raise HostMemoryReserveReached(start_available, start_available, reserve_bytes)
    with log.open('x') as stream:
        proc = subprocess.Popen([str(x) for x in args], cwd=log.parent, stdout=stream, stderr=subprocess.STDOUT,
                                env=env, start_new_session=True)
        info['pid'] = proc.pid
        try:
            info['start_ticks'] = int(Path(f'/proc/{proc.pid}/stat').read_text().rsplit(')',1)[1].split()[19])
            next_sample = 0
            while proc.poll() is None:
                mem = available_memory()
                swap = int((cg/'memory.swap.current').read_text())
                info['min_mem_available'] = min(info['min_mem_available'], mem)
                info['max_swap'] = max(info['max_swap'], swap)
                check(swap == 0, 'job swap reached')
                if mem < reserve_bytes:
                    raise HostMemoryReserveReached(mem, start_available, reserve_bytes)
                check(time.monotonic()-started < timeout, 'time budget exceeded')
                if time.monotonic() >= next_sample:
                    try:
                        status = Path(f'/proc/{proc.pid}/status').read_text().splitlines()
                        rss = next((int(l.split()[1])*1024 for l in status if l.startswith('VmRSS:')), 0)
                        info['peak_process_rss'] = max(info['peak_process_rss'], rss)
                    except (FileNotFoundError, PermissionError, ProcessLookupError):
                        pass
                    if state:
                        save(state, dict(status='running', case=label, sample=timestamp(), **info))
                    next_sample = time.monotonic()+10
                time.sleep(.5)
            info.update(exit_code=proc.returncode, end=timestamp())
            check(proc.returncode == 0, f'{log.name}: exit {proc.returncode}')
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try: proc.wait(12)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL); proc.wait()
    return info
