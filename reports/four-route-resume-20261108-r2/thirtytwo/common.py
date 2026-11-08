"""Frozen 32B Oracle scope; no workload or simulator code changes."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess

REPO = Path('C:/pim_gemv')
REPORT = REPO / 'reports/four-route-resume-20261108-r2/thirtytwo'
BASE = '/home/xfy/projects/pim-gemv-stack-stage512-20260927/'
SERVER = BASE + 'four-route-resume-20261108-r2/thirtytwo'
UNIT = 'pim-qwen32b-resume-20261108-r2.service'
PORT = 17743
GIB = 1 << 30
SPAN = 48 * 3600
CASE_SECONDS = 7200
BIN = '081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3'
STOCK = '973c3cece5abe4a23720d563609b0e2fd1c22aa3e384e9d4483bc0c4bc0ab8b4'
LAYOUT = '094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81'
CASES = {
    'baseline': {},
    'pim_l1': dict(pim_perfect_l1=True, tlb_oracle_normal_lookup=True),
    'pim_stlb': dict(pim_perfect_stlb=True, tlb_oracle_normal_lookup=True),
    'pim_pwc': dict(pim_perfect_pwc=True),
    'pte_l1d': dict(pim_pte_cache_hit='l1d', pim_all_pte_hit_latency=4),
    'pte_l2': dict(pim_pte_cache_hit='l2', pim_all_pte_hit_latency=14),
    'pte_llc': dict(pim_pte_cache_hit='llc', pim_all_pte_hit_latency=40),
}
SSH = ['ssh', '-T', '-i', 'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server',
       '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
       '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3']
HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0


def read(path):
    p = Path(path)
    assert p.stat().st_size < 8 << 20, p
    return json.loads(p.read_text('utf-8-sig'))


def save(path, value):
    p = Path(path)
    temp = p.with_suffix(p.suffix + '.writing')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temp.replace(p)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def config(settings, case):
    c = copy.deepcopy(settings['config'])
    c['pim'].update(CASES[case])
    if case!='baseline':c['scope'] = '32B paired Oracle ROI; same frozen 64GiB layout and windows; no prefetch'
    return c


def assert_oracle(output, case):
    assert case in CASES
    if case=='baseline':return
    s=output['summary'];m=s['measurement']
    if case in ('pim_l1','pim_stlb'):
        assert m['stage524']['tlb_normal_lookup']
        owners=m['translation_accounting']['by_owner']
        assert sum(owners[k]['completed_walks'] for k in ('pim_matrix','pim_vector','pim_other'))==0
    elif case=='pim_pwc':
        assert s['mmu']['pim_perfect_pwc_walks']>0, 'PWC Oracle never exercised'
    else:
        x=s['stage524']
        assert x['pte_cache_hit']==case[4:]
        assert x['oracle_issued']==x['oracle_completed']>0, 'PTE Oracle not exercised or incomplete'
        assert x['oracle_forced_returns']<=x['oracle_completed']


def remote(code, timeout=45):
    code = 'import os; os.sched_setaffinity(0,{2})\n' + code
    p = subprocess.run(SSH + ['pim-server', 'python3 -B -'], input=code.encode(),
                       capture_output=True, timeout=timeout, creationflags=HIDDEN)
    assert p.returncode == 0, p.stderr.decode(errors='replace')[-2000:]
    return json.loads(p.stdout)


def verify_manifest(root):
    root = Path(root)
    m = read(root / 'manifest.json')
    assert m['unit'] == UNIT and m['server'] == SERVER
    assert m['cases'] == CASES and m['jobs'] == 46 and m['parallelism'] == 1
    for name, digest in m['files'].items():
        assert '/' not in name and '\\' not in name
        assert sha(root / name) == digest, name
    return m


def pin():
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        assert k.SetProcessAffinityMask(k.GetCurrentProcess(), 1 << 2)
    else:
        os.sched_setaffinity(0, {2})
