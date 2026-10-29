"""Independent local validation and weighted estimates only when all units exist."""
import hashlib
import json
from pathlib import Path
from validate_case import validate,need
from input_contract import fingerprint,TRANSPORT_SHA256

HERE=Path(__file__).resolve().parent
REPORT=HERE.parents[1]/'reports/stage541-layer-sampling'
CASES=('baseline','pim_l1','pim_stlb','pc_role_stride')

def main():
    rows=[];checks=[]
    for p in (HERE/'stream_native.py',REPORT/'evidence/stream_native.py'):
        need(hashlib.sha256(p.read_bytes()).hexdigest()==TRANSPORT_SHA256,'frozen transport source changed')
    settings={m:json.loads((REPORT/(m+'-settings.json')).read_text()) for m in ('smollm17','qwen7b')}
    for p in sorted((REPORT/'evidence/runs').glob('*/result.json')):
        r=json.loads(p.read_text())
        if r['status']!='validated':continue
        folder=p.parent;output=json.loads((folder/'output.json').read_text())
        row=validate(output,settings[r['model']],r['job'],r['case'])
        producer=json.loads((folder/'producer.json').read_text())
        need(hashlib.sha256((folder/'producer.json').read_bytes()).hexdigest()==r['producer_sha256'],'producer file SHA mismatch')
        need(hashlib.sha256((folder/'output.json').read_bytes()).hexdigest()==r['output_sha256'],'output file SHA mismatch')
        need(producer['job']==r['job'],'producer and simulator job mismatch')
        row['normalized_plain_sha256']=producer['normalized_plain_sha256']
        need(row==r['metrics'],'local and remote metrics differ: '+str(p))
        row['semantic_input_identity_sha256'],row['instruction_body_bytes']=fingerprint(settings[r['model']],producer)
        row['pair_evidence']='frozen deterministic converter, source stat identity, complete semantic header, VM, ROI and body counts; not a retrospective body hash'
        need(r['all_children_reaped'],'unreaped result process')
        resources=folder/'resources.jsonl'
        if resources.exists():
            for line in resources.read_text().splitlines():
                s=json.loads(line)
                need(s['available_memory_bytes']>=32*1024**3,'memory reserve violation')
                need(s['aggregate_rss_bytes']+s['ram_workspace_bytes']<8*1024**3,'task memory violation')
                need(s['ram_workspace_bytes']<512*1024**2,'RAM storage violation')
                need(not any(x.get('VmSwap',0) for x in s['processes'].values()),'swap detected')
        row['label']=folder.name;rows.append(row)
        if r['job']['unit']=='equivalence-gate':
            old=json.loads((REPORT/(r['model']+'-expected.json')).read_text())
            need(old['measurement']==output['summary']['measurement'],'local gate equivalence failed')
    # Each intervention uses exactly its own unit's baseline and deterministic layout.
    for r in rows:
        base=next((b for b in rows if (b['model'],b['unit'],b['warmup_layers'],b['case'])==
                   (r['model'],r['unit'],r['warmup_layers'],'baseline')),None)
        if base:
            for k in ('semantic_input_identity_sha256','layout_sha256','retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):
                need(r[k]==base[k],'mismatched pair: '+r['label']+' '+k)
            r['cycle_reduction']=1-r['cycles']/base['cycles'];r['speedup']=base['cycles']/r['cycles']
    estimates=[]
    additive=('cycles','independent_pim_walks','walk_cycles','merged_pim_waiters','merged_pim_walk_path',
              'pim_l1_tag_misses','pim_l1_effective_misses','pim_stlb_tag_misses','pim_stlb_effective_misses')
    for model,s in settings.items():
        plan=s['plan'];n=plan['full']['instructions']
        for warm in (1,4):
            for case in CASES:
                selected=[]
                for u in plan['units']:
                    r=next((r for r in rows if (r['model'],r['unit'],r['warmup_layers'],r['case'])==(model,u['name'],warm,case)),None)
                    if r is None:break
                    selected.append((u,r))
                if len(selected)!=len(plan['units']):continue
                e=dict(model=model,warmup_layers=warm,case=case,retired=n,
                       estimator='sum(stratum instructions / sampled instructions * sampled raw counter)')
                for k in additive:e[k]=sum(u['expansion_factor']*r[k] for u,r in selected)
                e['ipc']=n/e['cycles'];e['mean_walk_cycles']=e['walk_cycles']/e['independent_pim_walks'] if e['independent_pim_walks'] else None
                for level in ('l1','stlb'):
                    for kind in ('tag_misses','effective_misses'):
                        key=f'pim_{level}_{kind}';e[key+'_mpki']=1000*e[key]/n
                ref=next((r for r in rows if (r['model'],r['unit'],r['case'])==(model,'full',case)),None)
                if ref:
                    e['cycle_relative_error']=e['cycles']/ref['cycles']-1
                    e['full_reference_cycles']=ref['cycles']
                    e['cycle_gate']=abs(e['cycle_relative_error'])<=.02
                    for k in ('pim_l1_tag_misses_mpki','pim_stlb_tag_misses_mpki','mean_walk_cycles'):
                        e[k+'_relative_error']=None if not ref[k] else e[k]/ref[k]-1
                    if case=='baseline':
                        e['mpki_gate']=all(abs(e[k+'_relative_error'])<=.05 if ref[k] else e[k]==0
                                          for k in ('pim_l1_tag_misses_mpki','pim_stlb_tag_misses_mpki'))
                        e['walk_latency_gate']=abs(e['mean_walk_cycles_relative_error'])<=.10 if ref['mean_walk_cycles'] else e['mean_walk_cycles'] is None
                estimates.append(e)
    for e in estimates:
        b=next((x for x in estimates if (x['model'],x['warmup_layers'],x['case'])==(e['model'],e['warmup_layers'],'baseline')),None)
        ref=next((r for r in rows if (r['model'],r['unit'],r['case'])==(e['model'],'full',e['case'])),None)
        if b:
            e['cycle_reduction']=1-e['cycles']/b['cycles'];e['speedup']=b['cycles']/e['cycles']
        if b and ref and 'cycle_reduction' in ref:
            e['full_cycle_reduction']=ref['cycle_reduction']
            e['reduction_error_percentage_points']=100*(e['cycle_reduction']-ref['cycle_reduction'])
            threshold=min(.005,max(.0005,.2*abs(ref['cycle_reduction'])))
            e['reduction_error_gate']=abs(e['cycle_reduction']-ref['cycle_reduction'])<=threshold
            e['effect_resolution']='unresolved/neutral' if abs(ref['cycle_reduction'])<.001 else 'resolved for calibration comparison'
            e['sign_gate']=(abs(e['cycle_reduction'])<.001 if abs(ref['cycle_reduction'])<.001 else
                            e['cycle_reduction']*ref['cycle_reduction']>0)
    result=dict(schema='stage541-local-validation-v1',validated_cases=len(rows),
                formal_cases=sum(r['unit']!='equivalence-gate' for r in rows),rows=rows,estimates=estimates,
                all_formal_cases_complete=sum(r['unit']!='equivalence-gate' for r in rows)==120,
                large_model_performance_measured=False)
    p=REPORT/'validation.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');tmp.replace(p)
    return result

if __name__=='__main__':
    x=main();print(json.dumps(dict(validated=x['validated_cases'],formal=x['formal_cases'],estimates=len(x['estimates']))))
