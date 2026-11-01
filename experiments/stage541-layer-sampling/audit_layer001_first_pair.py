"""Read-only independent audit of the first three resumed measured cases."""
import hashlib
import json
from pathlib import Path
from remote_access import call, REPORT
from validate_case import validate
from input_contract import fingerprint, TRANSPORT_SHA256

LABELS=['qwen7b-layer-001-w1-'+c for c in ('baseline','pim_l1','pim_stlb')]


def main():
    remote=call(r'''
import hashlib,json,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1');sys.path.insert(0,str(r))
from remote_common import identity
x=json.load(sys.stdin);out=dict(time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),files={},processes=[])
state=json.loads((r/'state.json').read_text())
out['completed']={z['label']:z for z in state['completed'] if z['label'] in x['labels']}
assert len(out['completed'])==3
for label in x['labels']:
 assert label in ('qwen7b-layer-001-w1-baseline','qwen7b-layer-001-w1-pim_l1','qwen7b-layer-001-w1-pim_stlb')
 d=r/'runs'/label
 for p in d.iterdir():
  if p.is_file():
   assert p.stat().st_size<16*1024**2
   out['files'][str(p.relative_to(r))]=dict(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
 result=json.loads((d/'result.json').read_text())
 for role,old in result['processes'].items():
  try:now=identity(old['pid'])
  except FileNotFoundError:now=None
  out['processes'].append(dict(label=label,role=role,recorded=old,actual=now,same_identity=now==old))
print(json.dumps(out))
''',dict(labels=LABELS))
    assert not any(p['same_identity'] for p in remote['processes'])
    hashes={}
    for rel,expected in remote['files'].items():
        data=(REPORT/'evidence'/rel).read_bytes()
        assert len(data)==expected['bytes']
        assert hashlib.sha256(data).hexdigest()==expected['sha256'],rel
        hashes[rel]=expected
    settings=json.loads((REPORT/'qwen7b-settings.json').read_text())
    assert hashlib.sha256((Path(__file__).parent/'stream_native.py').read_bytes()).hexdigest()==TRANSPORT_SHA256
    rows=[];resource_count=0;minimum=2**64;peak=0;max_ram=0
    for label in LABELS:
        d=REPORT/'evidence/runs'/label
        result=json.loads((d/'result.json').read_text())
        assert hashlib.sha256((d/'result.json').read_bytes()).hexdigest()==remote['completed'][label]['result_sha256']
        assert result['status']=='validated' and result['all_children_reaped']
        assert result['producer_returncode']==result['simulator_returncode']==0
        assert result['binary_sha256']=='a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe'
        for name,key in [('output.json','output_sha256'),('producer.json','producer_sha256'),('config.json','config_sha256')]:
            assert hashlib.sha256((d/name).read_bytes()).hexdigest()==result[key]
        producer=json.loads((d/'producer.json').read_text())
        row=validate(json.loads((d/'output.json').read_text()),settings,result['job'],result['case'])
        row['normalized_plain_sha256']=producer['normalized_plain_sha256']
        assert row==result['metrics']
        row['semantic_input_identity_sha256'],row['instruction_body_bytes']=fingerprint(settings,producer)
        row['label']=label;rows.append(row)
        assert row['retired']==4307759 and row['pim_instructions']==227584
        for line in (d/'resources.jsonl').read_text().splitlines():
            s=json.loads(line);resource_count+=1
            assert s['available_memory_bytes']>=32*1024**3
            combined=s['aggregate_rss_bytes']+s['ram_workspace_bytes']
            assert combined<8*1024**3 and s['ram_workspace_bytes']<512*1024**2
            assert all(p.get('VmSwap',0)==0 and p.get('VmSize',0)<=12*1024**3 for p in s['processes'].values())
            minimum=min(minimum,s['available_memory_bytes']);peak=max(peak,combined);max_ram=max(max_ram,s['ram_workspace_bytes'])
    base=rows[0]
    for row in rows:
        for key in ('semantic_input_identity_sha256','layout_sha256','retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
            assert row[key]==base[key],key
        row['cycle_reduction']=1-row['cycles']/base['cycles']
        row['speedup']=base['cycles']/row['cycles']
    audit=dict(time=remote['time'],scope='7B first selected layer; previous 1 layer warmup; not full-model sampling calibration',
        labels=LABELS,formal_frozen=75,gates_frozen=2,files_verified=len(hashes),file_hashes=hashes,
        processes=remote['processes'],rows=rows,resource_samples=resource_count,
        min_available_gib=minimum/1024**3,max_rss_plus_ram_gib=peak/1024**3,max_ram_mib=max_ram/1024**2,
        new_failures=[],experiment_definition_changed=False,old_large_inputs_rehashed=False)
    dest=REPORT/'milestones/qwen7b-layer001-first-pair-20261101-1215.json'
    dest.write_text(json.dumps(audit,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:audit[k] for k in ('time','files_verified','resource_samples','min_available_gib','max_rss_plus_ram_gib','max_ram_mib')},indent=2))
    print(json.dumps([{k:r[k] for k in ('case','cycles','ipc','cycle_reduction','speedup','mean_walk_cycles','pim_l1_effective_misses_mpki','pim_stlb_effective_misses_mpki')} for r in rows],indent=2))


if __name__=='__main__':main()
