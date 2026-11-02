"""Predeclared controls for why ATP stayed off and SBFP did not install translations."""
from pathlib import Path
import sys
import time
import jobs

EXTRA={'atp':('warm-start',dict(atp_enable_init=255)),'sbfp':('low-threshold',dict(fdt_threshold=0))}


if __name__=='__main__':
    root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else jobs.ROOT
    assert root in (jobs.ROOT,jobs.ROOT.parent) and (root/'manifest.json').exists()
    jobs.ROOT=root
    m=jobs.read(root/'manifest.json')
    wait_until=time.monotonic()+7200
    while not (root/'complete.json').exists():
        if time.monotonic()>wait_until or any((root/'runs').glob('*/failure.json')):raise RuntimeError('primary experiment did not finish')
        time.sleep(5)
    assert jobs.read(root/'complete.json')['short_cases']==108
    for w in ('q7_early','q7_mid','s17_early'):
        for s in jobs.SLOTS:
            for label,(tag,options) in EXTRA.items():
                jobs.run_case(m,w,s,label,gate=tag,overrides=options,area='ablations')
    jobs.save(root/'ablations-complete.json',dict(cases=18))
