from pathlib import Path
from lifecycle import scan
import subprocess as sp
import sys
from build import OUT,ROOT,headroom
assert headroom() and sp.run(['pgrep','-x','gem5.opt'],stdout=sp.DEVNULL).returncode==1
for base,arms in [(ROOT/'fs-pte-time-20261229-v1',['']),(OUT,['-w16','-lossless'])]:
    for arm in arms:
        for k in ('qwen','moe'):
            folder=OUT/sys.argv[1]/(k+arm)
            if not (folder/'audit.json').exists():
                scan(base/(k+arm),folder)
