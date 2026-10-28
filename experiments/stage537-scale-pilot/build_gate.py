import json
from pathlib import Path
import sys
from guard import run,write_json,stamp

root=Path(__file__).resolve().parent
parent=root.parent/'stage534-validation-r1'
try:
    run(root,'prepare-source',[sys.executable,str(root/'prepare_source.py'),
        '--parent',str(parent/'stage534-split-pim-v1-source'),'--out',str(root/'source')],60)
    for mode,asan in [('release','OFF'),('asan','ON')]:
        run(root,mode+'-configure',['cmake','-S',str(root/'source/native/champsim_stage3'),
            '-B',str(root/mode),'-G','Ninja',
            '-DCHAMPSIM_ROOT='+str(parent/'new-champsim'),
            '-DCHAMPSIM_DEPS=/home/xfy/projects/ChampSim/vcpkg_installed/x64-linux',
            '-DCMAKE_BUILD_TYPE=Release','-DPIM_STAGE3_SANITIZE='+asan],120)
        run(root,mode+'-build',['taskset','-c','2,3','cmake','--build',str(root/mode),'-j','1'],900)
        run(root,mode+'-ctest',['ctest','--test-dir',str(root/mode),'--output-on-failure'],180,sanitizer=(mode=='asan'))
    write_json(root/'build-gate.json',{'time':stamp(),'status':'passed','scope':'Release and ASan/UBSan contracts, no formal workloads'})
except Exception as exc:
    write_json(root/'build-gate.json',{'time':stamp(),'status':'failed','error':str(exc)})
    raise
