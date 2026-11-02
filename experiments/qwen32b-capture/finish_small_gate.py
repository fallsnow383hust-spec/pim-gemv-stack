"""Wait for the current capture, fetch only small new evidence, audit once."""
import base64
import json
from pathlib import Path
import sys
import time
from local_common import ROOT,REPORT,guard,save,single_cpu
sys.path.insert(0,str(ROOT/'experiments/stage541-layer-sampling'))
import remote_access
from audit_small_stream import main as audit

FETCH=r'''
import base64,json
from pathlib import Path
r=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1');d=r/'small-compat-v2'
out={}
for relative,name in [('small-compat-v2/result.json','result.json'),('small-compat-v2/capture/markers.jsonl','markers.jsonl'),('small-compat-v2/capture/inventory.json','inventory.json'),('small-compat-v2/capture/workload.json','workload.json'),('small-compat-v2/environment.json','environment.json'),('small-compat-v1/loader-comparison.json','loader-comparison.json'),('small-compat-v1/old-reference/logits.f32','old-reference-logits.f32'),('small-compat-v1/new-reference/logits.f32','new-reference-logits.f32'),('small-compat-v2/capture/final-logits.f32','native-final-logits.f32')]:
 p=r/relative;assert p.is_file() and p.stat().st_size<1024*1024
 out[name]=base64.b64encode(p.read_bytes()).decode()
print(json.dumps(out))
'''


def main():
    single_cpu();guard();deadline=json.loads((REPORT/'small-gate-deadline.json').read_text())['deadline_epoch']
    while True:
        assert time.time()<deadline,'original small gate deadline'
        guard();x=json.loads((REPORT/'small-compat-v2-transport.json').read_text())
        assert x['status']!='failed',x.get('error')
        if x['status']=='complete':break
        time.sleep(1)
    d=REPORT/'small-compat-v2';d.mkdir(exist_ok=True)
    for name,encoded in remote_access.call(FETCH).items():(d/name).write_bytes(base64.b64decode(encoded))
    assert (d/'old-reference-logits.f32').read_bytes()==(d/'new-reference-logits.f32').read_bytes(),'loader changed logits'
    import array,math
    a=array.array('f');a.frombytes((d/'native-final-logits.f32').read_bytes())
    b=array.array('f');b.frombytes((d/'new-reference-logits.f32').read_bytes()[-49152*4:]);assert len(a)==len(b)==49152
    assert all(math.isfinite(v) for v in a) and all(math.isfinite(v) for v in b)
    outside=sum(abs(v-w)>.02+.002*abs(w) for v,w in zip(a,b));argmax=max(range(len(a)),key=a.__getitem__)==max(range(len(b)),key=b.__getitem__)
    numeric=dict(outside_tolerance=outside,argmax_equal=argmax,max_abs=max(abs(v-w) for v,w in zip(a,b)),atol=.02,rtol=.002,passed=outside==0 and argmax,scope='one captured final row; original reference loader comparison covers all three rows')
    save('small-independent-numeric.json',numeric)
    audit()
    assert numeric['passed'],'native final-row numeric gate failed'
    save('small-compatibility-acceptance.json',dict(status='passed',at=time.time(),loader_logits_byte_equal=True,final_row_numeric=numeric,stream_audit='small-stream-audit.json',original_deadline_epoch=deadline))


if __name__=='__main__':
    try:main()
    except BaseException as e:save('small-compatibility-failure.json',dict(error=repr(e),at=time.time()));raise
