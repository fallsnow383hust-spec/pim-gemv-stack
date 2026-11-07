"""Offline contract and synthetic Linux socket checks, no real replay."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from common import *


def main():
    verify_manifest(REPORT)
    jobs=read(REPORT/'jobs.json');baselines=read(REPORT/'baseline-index.json');settings=read(REPORT/'settings.json')
    assert len(jobs)==len({j['name'] for j in jobs})==66
    assert sum(j['warmup_layers']==1 for j in jobs)==36 and sum(j['warmup_layers']==4 for j in jobs)==30
    assert all(j['expected_pim']>0 and j['baseline']!='head_tail-warm4' for j in jobs)
    for j in jobs:
        baseline=baselines[j['baseline']]['job']
        original={k:v for k,v in j.items() if k not in ('name','case','baseline')}
        assert original=={k:v for k,v in baseline.items() if k not in ('name','case')}
        cfg=config(settings,j['case'])
        assert {k:v for k,v in cfg.items() if k not in ('pim','scope')}=={k:v for k,v in settings['config'].items() if k not in ('pim','scope')}
        assert {k:v for k,v in cfg['pim'].items() if k not in CASES[j['case']]}=={k:v for k,v in settings['config']['pim'].items() if k not in CASES[j['case']]}
    p=subprocess.run([sys.executable,'-B','-X','utf8',str(Path(__file__).parent/'test_protocol.py')],capture_output=True,text=True,timeout=40)
    assert p.returncode==0,p.stdout+p.stderr
    # Run the same synthetic disconnect tests on the deployed Linux module.
    text=(Path(__file__).parent/'test_protocol.py').read_text('utf-8').replace('from prepare import render\n','')
    begin=text.index('    def test_rendered_python_and_no_old_main')
    text=text[:begin]
    code="import sys,io;sys.path.insert(0,%r)\n"%SERVER+text+"\nsink=io.StringIO();r=unittest.TextTestRunner(stream=sink,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Protocol));print(json.dumps({'passed':r.wasSuccessful(),'tests':r.testsRun,'log':sink.getvalue()}))\n"
    linux=remote(code)
    assert linux['passed'] and linux['tests']==5,linux
    state=remote("import sys,json;from pathlib import Path;root=Path(%r);sys.path.insert(0,str(root));from common import sha,verify_manifest;from controller import unit;verify_manifest(root);print(json.dumps({'binary':sha(root/'experiment'),'stock':sha(root/'stock'),'gate':sha(root/'gate.jsonl.gz'),'unit':unit(),'started':any((root/n).exists() for n in ['start.once','controller.once','runs'])}))"%SERVER)
    deployment=read(REPORT/'deployment.json')
    assert state['binary']==BIN and state['stock']==STOCK and state['gate']==deployment['gate_input']
    assert state['unit']['LoadState']=='not-found' and not state['started']
    # Ensure the actual generated Windows entry and sender can import, without main.
    code="import sys;sys.path.insert(0,%r);import send,collect,audit_base,auth_entry;from common import verify_manifest;verify_manifest(%r);print('imports passed')"%(str(REPORT),str(REPORT))
    imports=subprocess.run([sys.executable,'-B','-X','utf8','-c',code],capture_output=True,text=True,timeout=20)
    assert imports.returncode==0,imports.stderr
    save(REPORT/'offline-validation.json',dict(status='passed',at=time.time(),scope='synthetic_and_contract_only',
         formal_cases_started=0,jobs=66,windows_synthetic_tests=6,windows_log=p.stderr,linux=linux,
         independent_server=state,windows_imports=imports.stdout,normalized_input='full transfer must match existing baseline SHA',
         prior_sandbox_test='Loopback test stalled under sandbox; identity-verified synthetic test terminated, tests passed outside sandbox. No replay involved.'))
    print(json.dumps(dict(status='passed',windows_tests=6,linux_tests=5,contract_jobs=66,formal_runs=0)))


if __name__=='__main__':main()
