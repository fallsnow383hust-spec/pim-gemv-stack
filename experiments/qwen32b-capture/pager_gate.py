"""128 MiB file correctness under a 64 MiB cgroup. Not a model test."""
import json
import os
from pathlib import Path
from gate_probe import job,resources,write

ROOT=Path(__file__).resolve().parent
def main():
    fd=os.open(ROOT/'pager-gate.once',os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd)
    cgline=next(x for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::'))
    cg=Path('/sys/fs/cgroup')/cgline[3:].lstrip('/')
    limits={n:(cg/n).read_text().strip() for n in ['memory.max','memory.high','memory.swap.max']}
    assert limits=={'memory.max':str(64*2**20),'memory.high':str(48*2**20),'memory.swap.max':'0'}
    start=resources(cg)
    build=job('pager-build',['gcc','-O2',ROOT/'pager_probe.c','-o',ROOT/'pager-probe'],cg)
    assert build['returncode']==0,build['stderr']
    run=job('pager-file-128m',['/usr/bin/time','-v',ROOT/'pager-probe',ROOT/'pager-fixture.bin'],cg)
    end=resources(cg)
    if run['returncode']==0:
        counts=json.loads(run['stdout'])
        assert counts['file_bytes']==128*2**20 and counts['all_words_checked']==(128*2**20)//8
        assert counts['strided_pages_checked']==32768
    else:counts=None
    ev={k:int(v) for k,v in (l.split() for l in end['events'].splitlines())}
    ok=run['returncode']==0 and not run.get('failure') and ev.get('oom_kill',0)==0 and end['swap_current']==0
    write('pager-gate-result.json',dict(status='passed' if ok else 'failed',limits=limits,
        scope='New synthetic 128 MiB file, whole-word and strided-page correctness under 64 MiB cgroup; not 32B residency certification',
        counts=counts,before=start,after=end,run=run))
    return 0 if ok else 2
if __name__=='__main__':raise SystemExit(main())
