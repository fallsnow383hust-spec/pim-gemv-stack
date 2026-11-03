"""Use the existing host and bounded task-only tmpfs. Do not read identity files."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from layout import placement

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
STAGE=REPO/'reports/stage541-layer-sampling'
REPORT=REPO/'reports/llm-paired-pages'
ROOT='/dev/shm/pim-llm-paired-pages-20261103-v3'
UNIT='pim-llm-paired-pages-20261103-v3'
MODELS=('qwen7b','smollm17')
SSH=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no',
     '-o','IdentitiesOnly=yes','-o','ConnectTimeout=10','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=4',
     '-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server']
def read(p):
    return json.loads(p.read_bytes())
def save(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,indent=2)+'\n',encoding='utf8')
def remote(cmd,**kwargs):
    if 'input' not in kwargs and 'stdin' not in kwargs:
        kwargs['stdin']=subprocess.DEVNULL
    return subprocess.run(SSH+[cmd],check=True,**kwargs)
def bundle(files):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():
            z.writestr(name,data)
    return out.getvalue()
def upload(files):
    archive=bundle(files)
    python=("import hashlib,io,sys,zipfile,pathlib; "
            "data=sys.stdin.buffer.read(16000000); assert hashlib.sha256(data).hexdigest()==\'%s\'; "
            "z=zipfile.ZipFile(io.BytesIO(data)); "
            "assert all(pathlib.Path(n).name==n and not pathlib.Path(n).exists() for n in z.namelist()); "
            "z.extractall()" % hashlib.sha256(archive).hexdigest())
    remote(f'cd {ROOT} && python3 -B -c "{python}"',input=archive,timeout=90)
def systemd(entry,unit,elapsed):
    return (f'systemd-run --user --quiet --wait --pipe --collect --unit={unit} '
            f'-p WorkingDirectory={ROOT} -p MemoryMax=7400M -p MemorySwapMax=0 '
            f'-p LimitAS=12884901888 -p LimitCORE=0 -p Nice=15 -p RuntimeMaxSec={elapsed} '
            '-p AllowedCPUs=8-15 -p KillMode=control-group '
            f'/usr/bin/taskset -c 8-15 /usr/bin/python3 -B -u {ROOT}/{entry}')
def build_only():
    files={p.name:p.read_bytes() for p in [HERE/'instrument.py',HERE/'paired_layout.h',HERE/'walks.h',
            HERE.parent/'qwen-layer5-prefetch/build.py',HERE.parent/'qwen-layer5-prefetch/walk_delta.h',
            STAGE/'evidence/runner.cc']}
    remote(f'umask 077; mkdir {ROOT}',timeout=30)
    upload(files)
    built=subprocess.run(SSH+[systemd('instrument.py',UNIT+'-build',450)],capture_output=True,timeout=500)
    if built.returncode:
        log=built.stderr.decode('utf8',errors='replace')
        errors=[line for line in log.splitlines() if 'error:' in line or 'Error:' in line]
        save(REPORT/(UNIT+'-build-failure.json'),dict(errors=errors[:12],exit=built.returncode))
        raise RuntimeError('\n'.join(errors[:6]) or log[:1300])
    r=remote(f'cat {ROOT}/build.json',capture_output=True)
    save(REPORT/'build.json',json.loads(r.stdout))
    print('Build verified',json.loads(r.stdout)['experiment'],flush=True)
def inputs():
    files={p.name:p.read_bytes() for p in [HERE/'run.py',HERE/'layout.py',HERE/'check.py',
            HERE.parent/'stage541-layer-sampling/validate_case.py']}
    text=(HERE.parent/'stage541-layer-sampling/stream_native.py').read_text(encoding='utf8')
    for old,new in [('os.sched_setaffinity(0,{2})',"os.sched_setaffinity(0,{int(os.environ['PAIR_PROD_CPU'])})"),
                    ("Path(job['producer_result'])","Path(os.environ['PAIR_PRODUCER_RESULT'])")]:
        assert text.count(old)==1
        text=text.replace(old,new)
    files['stream_native.py']=text.encode()
    specs={}
    for model in MODELS:
        settings=STAGE/(model+'-settings.json')
        files[settings.name]=settings.read_bytes()
        control=read(settings)
        plan=placement(control['vm_map'])
        assert plan['data_pages']==control['page_count']
        files[model+'-layout.json']=json.dumps(plan,separators=(',',':')).encode()
        specs[model]={}
        for unit,oldunit in [('full','full'),('layer5','layer-005-w1')]:
            old=STAGE/'evidence/runs'/f'{model}-{oldunit}-baseline'
            job=read(old/'job.json')
            receipt=read(old/'producer.json')
            config=read(old/'config.json')
            config['physical_layout'].pop('manifest_in',None)
            assert config['translation_prefetch']['policy']=='none'
            tag=f'{model}-{unit}'
            files[tag+'-config.json']=json.dumps(config).encode()
            files[tag+'-job.json']=(old/'job.json').read_bytes()
            m=read(old/'metrics.json')
            specs[model][unit]=dict(old_counts={k:m[k] for k in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests')},
                                   normalized_sha256=receipt['normalized_plain_sha256'],source_identity=receipt['source_identity'],
                                   inputs=receipt['counts'],page_count=control['page_count'],mmu_sha256=control['mmu_sha256'])
        archived=read(REPO/'reports/llm-layer5-promotion/resident/raw'/model/'manifest.json')['cases'][model+'-layer-005']
        specs[model]['archive']={k:archived[k] for k in ('sha256','bytes','file')}
    files['specs.json']=json.dumps(specs).encode()
    files['inputs.json']=json.dumps({n:hashlib.sha256(b).hexdigest() for n,b in files.items()}).encode()
    upload(files)
    save(REPORT/'inputs.json',json.loads(files['inputs.json']))
def send_sample(model):
    assert model in MODELS
    archived=read(REPO/'reports/llm-layer5-promotion/resident/raw'/model/'manifest.json')['cases'][model+'-layer-005']
    file=STAGE/'traces'/archived['file']
    assert file.stat().st_size==archived['bytes']<384*2**20
    n=file.name
    cmd=(f'cd {ROOT} && umask 077 && test ! -e {n}.part && test ! -e {n} && '
         f'set -C && cat > {n}.part && echo "{archived["sha256"]}  {n}.part" | sha256sum -c - && mv -T {n}.part {n}')
    with file.open('rb') as f:remote(cmd,stdin=f,timeout=900)

if __name__=='__main__':
    action=sys.argv[1]
    if action=='build':build_only()
    elif action=='inputs':inputs()
    elif action=='sample':send_sample(sys.argv[2])
    elif action=='run':remote(systemd('run.py',UNIT,20*3600),timeout=20*3600+60)
    elif action=='campaign':
        from campaign import main
        main()
    else:raise ValueError(action)
