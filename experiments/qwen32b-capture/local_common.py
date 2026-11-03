"""Resource checks and atomic small receipts for this authorized preparation."""
import ctypes
from ctypes import wintypes
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import time

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT/'reports/qwen32b-capture-20261102'
GIB = 2**30


class AvailableMemoryLow(AssertionError):
    def __init__(self, snapshot, floor):
        super().__init__(f'Windows available physical memory below {floor} GiB')
        self.snapshot = snapshot


def save(name, data):
    p = REPORT/name
    tmp = p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8', newline='\n')
    tmp.replace(p)


def resource_snapshot():
    class Memory(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
            (n, ctypes.c_ulonglong) for n in ['total', 'available', 'total_page', 'available_page', 'total_virtual', 'available_virtual', 'extended']]
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ['peak_rss', 'rss', 'peak_pool', 'pool', 'peak_nonpool', 'nonpool', 'pagefile', 'peak_pagefile']]
    m = Memory(); m.length = ctypes.sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)): raise ctypes.WinError()
    c = Counters(); c.cb = ctypes.sizeof(c)
    ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    if not ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(c), c.cb): raise ctypes.WinError()
    return dict(at=time.time(), pid=os.getpid(), available=m.available, rss=c.rss,
                peak_rss=c.peak_rss, disk_free=shutil.disk_usage(REPORT).free)


def check_deadline_and_disk():
    auth = json.loads((REPORT/'AUTHORIZATION.json').read_text(encoding='utf-8'))
    assert time.time() < datetime.fromisoformat(auth['deadline_utc']).timestamp(), '24h total deadline'
    r = resource_snapshot()
    assert r['disk_free'] >= 32*GIB, 'local disk reserve'
    return r


def guard(*, min_available_gib=8):
    r = check_deadline_and_disk()
    if r['available'] < min_available_gib*GIB:
        raise AvailableMemoryLow(r, min_available_gib)
    assert r['rss'] <= GIB, 'local preparation RSS above 1 GiB'
    return r


def single_cpu():
    ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    h = ctypes.windll.kernel32.GetCurrentProcess()
    ctypes.windll.kernel32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    if not ctypes.windll.kernel32.SetProcessAffinityMask(h, ctypes.c_size_t(4)): raise ctypes.WinError()
