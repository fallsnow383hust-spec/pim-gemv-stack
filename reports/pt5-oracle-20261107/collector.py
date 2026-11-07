"""Bounded Windows collector and local acceptance; never starts a simulation."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from validate import validate
from runtime import config

ROOT=Path(__file__).resolve().parent
SERVER='/dev/shm/pim-pt5-oracle-20261107-v1'
SSH=['ssh','-T','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','-o','BatchMode=yes','-o','ConnectTimeout=15','pim-server']
HIDDEN=0x08000000


def save(path,value):
    p=Path(path);q=p.with_suffix(p.suffix+'.writing')
    q.write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n',encoding='utf8');q.replace(p)


def remote(code):
    p=subprocess.run(SSH+['python3','-'],input=code.encode(),capture_output=True,timeout=90,creationflags=HIDDEN)
    if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace'))
    return json.loads(p.stdout)


def report():
    rows=[json.loads(p.read_bytes()) for p in sorted((ROOT/'accepted').glob('*/acceptance.json'))] if (ROOT/'accepted').exists() else []
    text=['# 五级页表与六种 Oracle（代表层）','',f'已独立验收 {len(rows)}/168；当前状态见 CHECKPOINT.json。',
          '', '1.7B、7B五个固定代表层及输出窗口，前1/4层预热；仅与同条件新五级baseline配对。',
          '采用CROSS的MSHR参数，其他保留项见manifest；不是完整CROSS复现，不是完整模型性能。','',
          '|模型|窗口|预热层数|配置|测量周期|周期减少|加速比|','|---|---|---:|---|---:|---:|---:|']
    for r in rows:
        m=r['metrics'];red=m.get('cycle_reduction');speed=m.get('speedup')
        text.append(f'|{m["model"]}|{m["unit"]}|{m["warmup_layers"]}|{r["mode"]}|{m["cycles"]:,}|'+('—' if red is None else f'{red*100:+.6f}%')+'|'+('—' if speed is None else f'{speed:.6f}×')+'|')
    (ROOT/'RESULTS.md').write_text('\n'.join(text)+'\n',encoding='utf8')
    return len(rows)


def main():
    import msvcrt
    lock=(ROOT/'collector.lock').open('a+b');lock.seek(0);lock.write(b'1');lock.flush();lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    with (ROOT/'collector.once').open('x') as f:f.write(str(os.getpid()))
    planned={v['label']:v for v in json.loads((ROOT/'jobs.json').read_bytes())}
    failures=0
    while True:
        try:
            status=remote("import pathlib,json,time\nr=pathlib.Path(%r)\np=r/'collector-alive.json';q=p.with_suffix('.writing');q.write_text(json.dumps({'time':time.time()}));q.replace(p)\nprint(json.dumps({n:json.loads((r/n).read_text()) if (r/n).exists() else None for n in ['state.json','failure.json','activation-window.json']}))\n"%SERVER)
            failures=0
        except Exception as exc:
            failures+=1;save(ROOT/'collector-transport-failure.json',dict(time=time.time(),attempt=failures,error=repr(exc)))
            if failures>=6:raise
            time.sleep(30);continue
        save(ROOT/'CHECKPOINT.json',dict(time=time.time(),accepted=report(),total=168,server=status))
        state=status['state.json'] or {}
        if state.get('status')=='waiting_local_acceptance':
            label=state['current'];assert label in planned
            out=ROOT/'accepted'/label
            if not (out/'acceptance.json').exists():
                files=remote("import pathlib,json,base64,hashlib\nr=pathlib.Path(%r)/'runs'/%r\nnames=['output.json','metrics.json','producer.json','config.json','job.json','result.json','launch.json','resources.jsonl']\nassert sum((r/n).stat().st_size for n in names)<16*1024**2\nprint(json.dumps({n:dict(data=base64.b64encode((r/n).read_bytes()).decode(),sha256=hashlib.sha256((r/n).read_bytes()).hexdigest()) for n in names}))\n"%(SERVER,label))
                out.mkdir(parents=True,exist_ok=False)
                for n,v in files.items():
                    data=base64.b64decode(v['data']);assert hashlib.sha256(data).hexdigest()==v['sha256'];(out/n).write_bytes(data)
                result=json.loads((out/'result.json').read_bytes());item=result['item'];job=item['job'];mode=item['mode']
                assert item==planned[label],'server case differs from frozen local plan'
                assert result['status']=='validated' and result['producer_rc']==result['simulator_rc']==0
                assert files['result.json']['sha256']==state['result_sha256']
                assert result['binary_sha256']==json.loads((ROOT/'runtime-manifest.json').read_bytes())['binary_sha256']
                for n in ('output','metrics','producer'):assert result[n+'_sha256']==files[n+'.json']['sha256']
                settings=json.loads((ROOT/(job['model']+'-settings.json')).read_bytes())
                assert json.loads((out/'config.json').read_bytes())==config(settings,mode)
                base_label=f'{job["model"]}-{job["unit"]}-w{job["warmup_layers"]}-baseline'
                base=None if mode=='baseline' else json.loads((ROOT/'accepted'/base_label/'acceptance.json').read_bytes())
                metrics=validate(json.loads((out/'output.json').read_bytes()),settings,job,mode,None if base is None else base['metrics'])
                producer=json.loads((out/'producer.json').read_bytes());assert producer['status']=='passed'
                assert producer['source_identity']==settings['source_identity']
                counts=producer['counts']
                assert counts['measured_pim']==job['expected_pim']
                assert counts['measured_cpu']+counts['measured_pim']==job['end']-job['begin']
                assert counts['warm_cpu']+counts['warm_pim']==job['begin']-job['warmup_begin']
                if base is not None:
                    assert producer['normalized_plain_sha256']==base['input_sha256']
                    b=base['metrics']['cycles'];metrics.update(baseline_cycles=b,cycle_reduction=1-metrics['cycles']/b,speedup=b/metrics['cycles'])
                assert metrics==json.loads((out/'metrics.json').read_bytes())
                resources=[json.loads(s) for s in (out/'resources.jsonl').read_text().splitlines()]
                assert resources and all(s['available']>=32*1024**3 and s['rss']+s['ram']<8*1024**3 and s['ram']<512*1024**2 and s['vm_swap']==s['swap_current']==0 and s['swap_max']=='0' and s['disk_free']>=32*1024**3 for s in resources)
                save(out/'acceptance.json',dict(time=time.time(),mode=mode,metrics=metrics,input_sha256=producer['normalized_plain_sha256'],result_sha256=state['result_sha256'],sha256={k:v['sha256'] for k,v in files.items()}))
            accepted=json.loads((out/'acceptance.json').read_bytes());assert accepted['result_sha256']==state['result_sha256']
            remote("import pathlib,json\nr=pathlib.Path(%r)/'acks';r.mkdir(exist_ok=True)\np=r/%r\nv=%r\nif p.exists():assert json.loads(p.read_text())==v\nelse:\n q=p.with_suffix('.writing');q.write_text(json.dumps(v));q.replace(p)\nprint(json.dumps({'acknowledged':True}))\n"%(SERVER,label+'.json',dict(result_sha256=state['result_sha256'])))
        if status['failure.json'] or state.get('status')=='complete':
            save(ROOT/'terminal-state.json',status);report();return
        if status['activation-window.json'] and time.time()>status['activation-window.json']['deadline']+300:raise TimeoutError('collector deadline')
        time.sleep(20)


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        save(ROOT/'collector-failure.json',dict(time=time.time(),error=repr(exc)))
        raise
