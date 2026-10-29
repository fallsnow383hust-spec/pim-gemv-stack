"""Independent count/resource gates and same-sample timing comparisons."""
from collections import Counter
import json
from pathlib import Path
import sys

from run_sample import make_config
from validate_samples import require,sha_file


def validate(response,validation,normalized):
    require(response['status']=='process_complete_pending_semantic_validation','replay process failed')
    require(response['child_reaped'] and response['returncode']==0 and response['server_files_created']==0,
            'replay process or storage contract failed')
    require(response['config']==make_config(response['model'],response['case']),'case configuration changed')
    data=next(s for s in validation['samples'] if s['name']==response['sample'])
    plan=next(s for s in validation['plan']['samples'] if s['name']==response['sample'])
    source=next(s for s in normalized['samples'] if s['name']==response['sample'])
    require(response['trace_sha256']==source['sha256'],'wrong normalized trace')
    n=plan['measured_instructions'];p=data['counts']['measured']['pim'];w=plan['warmup_instructions']
    s=response['output']['summary'];m=s['measurement']
    require(s['status']=='passed' and s['stage522']['pim_address_mode']=='full_pages','wrong implementation or address mode')
    require(s['instructions']==s['retired']==n+w and m['retired']==m['instructions']==n,'wrong retirement boundary')
    require(m['pim_instructions']==m['pim_isa']['completed']==p and m['cpu_instructions']==n-p,'instruction mix changed')
    require(m['warmup_instructions']==w and s['decode_windows']==[],'sample misrepresented as a full decode window')
    require(s['physical_layout']['data_pages']==normalized['global_page_count'],'not the global address inventory')
    if response['model']=='smollm17':
        require(s['physical_layout']['layout_sha256']=='29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8',
                'original full-model physical layout changed')
    for obj in (s,m):
        require(obj['translation_requests']==obj['translation_responses'],'unbalanced demand translation')
        require(obj['data_requests']==obj['data_responses'],'unbalanced data requests')
        require(sum(obj['cycle_partition'].values())==obj['cycles'],'cycle partition mismatch')
    b=s['bounded_backend']['measurement_counters']
    require(b['accepted']==b['started']==b['completed']==p,'PIM completion mismatch')
    require(sum(b['group_started'])==sum(b['group_completed'])==p,'PIM group count mismatch')
    require(b['returned_bytes']==sum(b['lane_returned_bytes'])==128*p,'128B result accounting mismatch')
    require(b['compute_service']==96*p,'compute assumption changed')
    a=m['translation_accounting'];owners=a['by_owner']
    require(a['retired_architectural_instructions']==n,'wrong MPKI denominator')
    for o in owners.values():
        require(o['requests']==o['completed'],'unbalanced owner requests')
        for level in ('l1','stlb'):
            t=o[level]
            require(t['tag_hits']+t['tag_misses']==t['tag_lookups'],'tag accounting mismatch')
            require(t['effective_hits']+t['effective_misses']==t['probes'],'effective accounting mismatch')
    pim=[owners[k] for k in ('pim_matrix','pim_vector','pim_other')]
    require(sum(o['requests'] for o in pim)==m['translation']['pim']['requests'],'PIM request ownership mismatch')
    walks=sum(o['completed_walks'] for o in pim)
    if response['case'] in ('pim_l1','pim_stlb'):
        require(m['stage524']['tlb_normal_lookup'] and walks==0,'Oracle failed to eliminate timed PIM walks')
    pf=m['prefetch']
    require(sum(pf['outcomes'].values())==pf['audited'],'prefetch outcomes do not conserve audited candidates')
    require(sum(pf['issued_by_trigger'].values())==pf['issued']<=pf['audited'],'issued prefetch accounting mismatch')
    require(pf['outcomes']['timely']+pf['outcomes']['late']<=pf['issued'],'useful prefetch not issued')
    if response['case']=='pc_role_stride':
        require(pf['policy']=='pc_role_stride' and pf['scope']=='pim','wrong prefetch policy')
    snapshots=response['resource_samples']+[response['before'],response['after']]
    for snap in snapshots:
        require(snap['available_memory_bytes']>=32*1024**3,'memory reserve breached')
        require(sum(v.get('VmRSS',0) for v in snap['processes'].values())<8*1024**3,'RSS limit breached')
        require(all(v.get('VmSwap',0)==0 for v in snap['processes'].values()),'process swap')
    metrics=dict(model=response['model'],sample=response['sample'],case=response['case'],cycles=m['cycles'],
                 retired=n,pim_instructions=p,ipc=n/m['cycles'],layout_sha256=s['physical_layout']['layout_sha256'],
                 trace_sha256=response['trace_sha256'],global_pages=normalized['global_page_count'],
                 cpu_translation_requests=owners['cpu']['requests'],pim_translation_requests=sum(o['requests'] for o in pim),
                 independent_pim_walks=walks,merged_pim_waiters=sum(o['merged'] for o in pim),
                 merged_pim_walk_path=sum(o['merged_walk_path'] for o in pim),
                 mean_pim_walk_cycles=sum(o['walk_cycles'] for o in pim)/walks if walks else None,
                 prefetch_issued=pf['issued'],prefetch_outcomes=pf['outcomes'],
                 prefetch_useful_translation_accuracy=pf['useful_translation_accuracy'],
                 prefetch_timeliness_among_useful=pf['timeliness_among_useful'],
                 prefetch_walks=owners['prefetch']['completed_walks'],
                 pte_references={k:sum(o['pte_references'][k] for o in pim) for k in pim[0]['pte_references']},
                 pte_transactions={k:sum(o['pte_transactions'][k] for o in pim) for k in pim[0]['pte_transactions']},
                 replay_seconds=response['replay_seconds'],
                 peak_sampled_rss_bytes=max(sum(v.get('VmRSS',0) for v in x['processes'].values()) for x in snapshots),
                 min_available_memory_bytes=min(x['available_memory_bytes'] for x in snapshots))
    for level in ('l1','stlb'):
        for kind in ('tag_misses','effective_misses'):
            count=sum(o[level][kind] for o in pim)
            metrics['pim_'+level+'_'+kind]=count
            metrics['pim_'+level+'_'+kind+'_mpki']=count*1000/n
    return metrics


def main(root):
    rows=[];failed=[]
    for directory in sorted((root/'runs').glob('*-memfd-v*')):
        f=directory/'response.json'
        if not f.exists() or not f.stat().st_size:continue
        r=json.loads(f.read_text())
        if r['status']!='process_complete_pending_semantic_validation':
            failed.append(dict(directory=directory.name,error=r.get('error')));continue
        model=r['model']
        v=json.loads((root/(model+'-validation.json')).read_text())
        n=json.loads((root/'normalized'/(model+'-v1')/'manifest.json').read_text())
        row=validate(r,v,n);row['response_sha256']=sha_file(f);row['directory']=directory.name
        rows.append(row)
    for row in rows:
        baseline=next((b for b in rows if b['model']==row['model'] and b['sample']==row['sample'] and b['case']=='baseline'),None)
        if baseline:
            for key in ('trace_sha256','layout_sha256','retired','pim_instructions','cpu_translation_requests','pim_translation_requests'):
                require(row[key]==baseline[key],'mismatched baseline: '+key)
            row['cycle_reduction']=1-row['cycles']/baseline['cycles']
            row['speedup']=baseline['cycles']/row['cycles']
            row['ipc_speedup']=row['ipc']/baseline['ipc']
    result=dict(schema='stage540-replay-validation-v1',status='validated_cases_only',validated=rows,failed=failed,
                denominator='250000 retired architectural CPU+PIM instructions per sample',
                interpretation='Diagnostic windows; no weights, no warmup convergence, no whole-model speedup estimate.',
                no_ultralarge_real_trace=True)
    (root/'replay-validation.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':main(Path(sys.argv[1]))
