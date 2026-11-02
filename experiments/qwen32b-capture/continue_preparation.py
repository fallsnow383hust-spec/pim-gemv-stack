"""After the existing converter finishes, verify/transfer/reference once. No capture request."""
import json
import time
import sys
from local_common import ROOT,REPORT,guard,save,single_cpu
sys.path.insert(0,str(ROOT/'experiments/stage541-layer-sampling'))
import remote_access


def main():
    import msvcrt
    lock=(REPORT/'continue-preparation.lock').open('a+b');lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    single_cpu();started=time.time()
    while True:
        r=guard();p=REPORT/'conversion-state.json'
        state=json.loads(p.read_text()) if p.exists() else {'status':'not_started'}
        assert state['status']!='failed',state.get('error')
        if state['status']=='complete':break
        save('continue-preparation.json',dict(status='waiting_conversion',conversion_status=state['status'],started=started,updated=time.time(),resource=r))
        time.sleep(10)
    import validate_gguf,prepare_model_service,upload_model
    save('continue-preparation.json',dict(status='verifying_new_gguf',started=started,updated=time.time()))
    validate_gguf.main();prepare_model_service.main()
    code="""import json;from pathlib import Path
r=Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1')
out={}
for name in ['model-receive-state.json','model-controller-identity.json','model-controller-failure.json','model-stage-guard-failure.json']:
 p=r/name
 if p.exists():out[name]=json.loads(p.read_text())
print(json.dumps(out))"""
    for _ in range(15):
        guard();x=remote_access.call(code);save('model-service-initial-status.json',x)
        assert not any('failure' in k for k in x),x
        if x.get('model-receive-state.json',{}).get('status')=='waiting_upload':break
        time.sleep(2)
    else:raise RuntimeError('new service did not reach waiting_upload; inspect, do not relaunch')
    save('continue-preparation.json',dict(status='uploading_model_then_reference',started=started,updated=time.time()))
    upload_model.main()
    save('continue-preparation.json',dict(status='transfer_sent_reference_pending',started=started,ended=time.time(),capture_request_written=False))


if __name__=='__main__':
    try:main()
    except BaseException as e:save('continue-preparation-failure.json',dict(error=repr(e),at=time.time()));raise
