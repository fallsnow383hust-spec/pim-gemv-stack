"""Rebuild the accepted four-level runner and exercise both experiment profiles."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import traceback

from ram_workspace import WORK, SERVER, PREVIOUS, check, enter, monitored, read, save, timestamp


SOURCE = Path('experiments/champsim-itlb-4level-20261113')
PIPE = SERVER/'itlb32b-pair-20261115-v2/source/configs/champsim_pipeline_4level_itlb.json'
OLD_BIN = PREVIOUS/'build4/pim_ooo'
BIN = WORK/'build/pim_ooo'
OLD_SHA = '958dc010b9c116b1099816041248e50f3d83734621c9ca4a6cc3da923d39270b'
PIPE_SHA = '029af32e4263c208151722f506397748b53f08ab0e2f1473e4bbfd10bc549af7'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    cg = enter('pim-tlb-oracles-build-20261116')
    check(sha(OLD_BIN) == OLD_SHA and sha(PIPE) == PIPE_SHA, 'previous binary and pipeline')
    source = WORK/'source'
    source.mkdir()
    (source/'reports').symlink_to(PREVIOUS/'source/reports', target_is_directory=True)
    dst = source/SOURCE
    shutil.copytree(PREVIOUS/'source'/SOURCE, dst)
    for path in (Path('mmu/mmu.cc'), Path('mmu/mmu.h'), Path('champsim_stage3/runner.cc')):
        shutil.copyfile(WORK/'overlay'/path, dst/'source/native'/path)
    core = SERVER/'stage534-validation-r1/new-champsim'
    include = Path.home()/'projects/ChampSim/vcpkg_installed/x64-linux/include'
    for name, digest in read(dst/'core-sha256.json').items():
        check(sha(core/name) == digest, 'unexpected frozen ChampSim source '+name)
    out = WORK/'build'
    result = dict(start=timestamp(), binary_control_sha256=OLD_SHA, pipeline_sha256=PIPE_SHA)
    result['compile'] = monitored(['taskset','-c','7',sys.executable,'-B',dst/'build.py','--champsim',core,
        '--include',include,'--build',out,'--page-table-levels','4','--jobs','1'], WORK/'compile.log', cg)
    result['binary_sha256'] = sha(BIN)
    result['source_sha256'] = {p.name:sha(p) for p in sorted((WORK/'overlay').rglob('*')) if p.is_file()}
    for name, test, args in [('oracles',WORK/'oracle_test.cc',[WORK/'all-hit.cfg',WORK/'mshr-release.cfg']),
                             ('leaf',PREVIOUS/'leaf_test.cc',[])]:
        testbin = WORK/(name+'-test')
        monitored(['c++','-std=c++17','-O1','-DPIM_PAGE_TABLE_LEVELS=4','-I'+str(out/'source/mmu'),test,
                   out/'mmu.o',out/'translation_prefetch.o',out/'neighborhood.o','-o',testbin], WORK/(name+'-compile.log'), cg)
        monitored([testbin,*args], WORK/(name+'-test.log'), cg)
        result[name] = (WORK/(name+'-test.log')).read_text().strip()
    base = PREVIOUS/'formal4/original-hold/mmu.cfg'
    small = SERVER/'neighborhood-speedup-20261111-v1/gate.jsonl.gz'
    previous = read(PREVIOUS/'gate4/original-hold/output.json')['summary']
    from campaign import inspect_output
    result['pilots'] = {}
    for name, exe, cfg in [('control',BIN,base),('mshr-release',OLD_BIN,WORK/'mshr-release.cfg'),('all-hit',BIN,WORK/'all-hit.cfg')]:
        folder=WORK/('gate-'+name); folder.mkdir()
        output=folder/'output.json'
        monitored(['taskset','-c','7',exe,PIPE,cfg,small,output],folder/'sim.log',cg,timeout=300)
        if name=='control':
            current=read(output)['summary']
            check(current['measurement']==previous['measurement'] and current['physical_layout']==previous['physical_layout'],
                  'new OFF binary differs from archived pilot')
            result['pilots'][name]=dict(cycles=current['measurement']['cycles'],sha256=sha(output))
        else:
            result['pilots'][name]=inspect_output(output,name,previous,formal=False)
    result.update(status='passed',end=timestamp())
    save(WORK/'gates.json',result)


if __name__=='__main__':
    try: main()
    except Exception:
        save(WORK/'build-failure.json',dict(time=timestamp(),error=traceback.format_exc()));raise
