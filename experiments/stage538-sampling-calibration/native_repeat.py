"""Predeclared 3 PMU pairs and 5 wall pairs. No simulator jobs overlap."""
import hashlib,json,sys
from pathlib import Path
from guard import run,write_json,stamp
import prepare_native
ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent/'stage537-scale-pilot-v1'
sys.path.append(str(PARENT))
import native_pilot as old
old.ROOT=ROOT

def main():
    assert not (ROOT/'native-results.json').exists()
    prepare_native.main()
    run(ROOT,'native-compile',['g++','-std=c++17','-O3','-Wall','-Wextra','-ffp-contract=off',
        '-mavx512f','-mavx512bw','-mavx2','-DLLM_PAIRED_BOUNDARY_WARM',str(ROOT/'native_shape.cpp'),'-o',str(ROOT/'native_shape')],180)
    run(ROOT,'native-disassembly',['objdump','-d','-C',str(ROOT/'native_shape')],30)
    assembly=(ROOT/'runs/native-disassembly/stdout.log').read_text()
    assert all(x in assembly for x in ('vmulps','zmm','column_gemv(','row_gemv('))
    for layout in ('column','row'):
        for policy in ('4k','thp'):
            old.case('native-gate-'+layout+'-'+policy,64,96,layout,policy,'load_walk')
    records=[]
    for shape,m,n in old.SHAPES:
        for layout in ('column','row'):
            for group in ('wall','load_walk','retired_combined'):
                repetitions=5 if group=='wall' else 3
                for rep in range(repetitions):
                    policies=['4k','thp'] if (rep+list(old.GROUPS).index(group))%2==0 else ['thp','4k']
                    for policy in policies:
                        name=f'native-{shape}-{layout}-{group}-r{rep+1}-{policy}'
                        write_json(ROOT/'native-state.json',{'time':stamp(),'status':'running','completed':len(records),'planned':176,'case':name})
                        r=old.case(name,m,n,layout,policy,group)
                        assert r['case']['cpu_before']==r['case']['cpu_after']==2
                        r.update(model_shape=shape,repeat=rep+1,pair_order=policies,
                                 scope='Stage538 fixed 3 PMU / 5 wall alternating pairs; full synthetic GEMV')
                        write_json(ROOT/'native-data'/name/'validated.json',r)
                        records.append(r);write_json(ROOT/'native-partial.json',records)
    result={'time':stamp(),'status':'passed','completed':len(records),'planned':176,
            'binary_sha256':hashlib.sha256((ROOT/'native_shape').read_bytes()).hexdigest(),'records':records,
            'scope':'full shape-derived synthetic GEMV, same kernels as Stage537, no full LLM'}
    write_json(ROOT/'native-results.json',result)
    write_json(ROOT/'native-state.json',{k:result[k] for k in ('time','status','completed','planned')})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        write_json(ROOT/'native-state.json',{'time':stamp(),'status':'failed','error':repr(exc)})
        raise
