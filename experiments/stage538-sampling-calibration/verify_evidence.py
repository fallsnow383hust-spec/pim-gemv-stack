"""Independent archive, raw PMU, pairing and simulator-window verification."""
import argparse,csv,hashlib,json,shutil,statistics,tarfile
from pathlib import Path

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def unpack(archive,out,expected,kind):
    assert sha(archive)==expected;out.mkdir(exist_ok=False)
    with tarfile.open(archive) as tf:
        members=tf.getmembers();assert len(members)<5000 and sum(m.size for m in members)<96*1024**2
        for m in members:
            target=(out/m.name).resolve()
            assert out.resolve() in target.parents and m.isfile() and not m.issym()
            assert ':' not in m.name and '\\' not in m.name and m.size<8*1024**2
        for m in members:
            p=out/m.name;p.parent.mkdir(parents=True,exist_ok=True)
            with tf.extractfile(m) as src,p.open('xb') as dest:shutil.copyfileobj(src,dest)
    manifest=read(out/(kind+'-manifest.json'))
    for rel,h in manifest.items():assert sha(out/rel)==h,rel
    return len(manifest)

def native(data,stride=False):
    a=read(data/('results.json' if stride else 'native-results.json'))
    total=56 if stride else 176;assert a['status']=='passed' and len(a['records'])==a['completed']==total
    groups={};raw=[];peak=0;min_available=None;all_nodes=set()
    for r in a['records']:
        name=r['name'];d=data/'native-data'/name;run=data/'runs'/name
        c=read(run/'stdout.log');roi=read(d/'roi.roi.json')
        assert c==r['case'] and roi==r['roi']
        assert roi['minor_faults']==roi['major_faults']==0 and roi['measured_iterations']==2
        assert c['warmup']==1 and c['measured']==2 and c['cpu_before']==c['cpu_after']==2
        for phase in ('matrix_before','matrix_after'):
            p=c[phase];assert p['Swap']==0 and p['Size']==p['Rss']>=c['payload_bytes']
            assert p['AnonHugePages']>=p['Size']*.95 if c['policy']=='thp' else p['AnonHugePages']==0
        for phase in ('numa_before','numa_after'):
            nodes={k:v for k,v in c[phase].items() if k.startswith('N')};assert nodes
            assert sum(nodes.values())*4096==c['matrix_before']['Size']
            all_nodes.add(tuple(sorted(nodes)))
        metrics={'wall_ms_per_gemv':roi['wall_us']/2000}
        counts={}
        if r['counts'] is not None:
            assert roi['perf_controlled']
            for x in csv.reader((d/'perf.csv').read_text().splitlines(),delimiter=';'):
                if len(x)>=5 and x[2].strip() in r['counts']:
                    assert x[0].strip().isdigit() and float(x[4])==100 and int(x[3])>0
                    key=x[2].strip();assert key not in counts;counts[key]=int(x[0])
            assert counts==r['counts']
            ins=counts['instructions:u'];cyc=counts['cycles:u'];assert ins>0 and cyc>0
            metrics['cpi']=cyc/ins
            if r['group']=='load_walk':
                h=counts['dtlb_load_misses.stlb_hit:u'];w=counts['dtlb_load_misses.walk_completed:u'];act=counts['dtlb_load_misses.walk_active:u']
                metrics.update(read_l1_path_proxy_mpki=(h+w)*1000/ins,read_stlb_hit_mpki=h*1000/ins,
                    read_ptw_pki=w*1000/ins,read_wcpi=act/ins,read_walker_active_fraction=act/cyc,read_walks_per_gemv=w/2)
            elif r['group']=='retired_combined':
                metrics['retired_read_write_stlb_miss_mpki']=(counts['mem_inst_retired.stlb_miss_loads:u']+counts['mem_inst_retired.stlb_miss_stores:u'])*1000/ins
            elif r['group']=='cache':
                for level in ('l1','l2','l3'):metrics[level+'_cache_miss_mpki']=counts['mem_load_retired.'+level+'_miss:u']*1000/ins
        else:assert r['group']=='wall' and not roi['perf_controlled']
        if 'metrics' in r:
            for k,v in r['metrics'].items():assert metrics[k]==v,(name,k)
        rr=read(run/'result.json');assert rr['returncode']==0 and rr['failure'] is None
        for line in (run/'resources.jsonl').read_text().splitlines():
            v=json.loads(line);assert v['job_swap']==v['combined_swap']==0
            assert v['job_rss']<8*(1<<30) and v['combined_rss']<8*(1<<30)
            assert v['MemAvailable']>=32*(1<<30) and v['disk_free']>=115*(1<<30)
            peak=max(peak,v['combined_rss']);min_available=min(min_available or v['MemAvailable'],v['MemAvailable'])
        key=(r['model_shape'],c['layout'],r.get('padding',0),r['group'],r['repeat'],c['policy'])
        assert key not in groups;groups[key]=metrics
        raw.append(dict(r,recomputed_metrics=metrics,original_perf_csv=(d/'perf.csv').read_text() if counts else None))
    rows=[]
    for model,layout,pad in sorted({k[:3] for k in groups}):
        row={'shape':model,'layout':layout,'padding_elements':pad,'pairs':5}
        reductions=[]
        for rep in range(1,6):
            t={p:groups[(model,layout,pad,'wall',rep,p)]['wall_ms_per_gemv'] for p in ('4k','thp')}
            reductions.append(1-t['thp']/t['4k'])
        row.update(paired_reduction_median=statistics.median(reductions),paired_reduction_min=min(reductions),
                   paired_reduction_max=max(reductions),positive_pairs=sum(v>0 for v in reductions),paired_reductions=reductions)
        for p in ('4k','thp'):
            row[p+'_ms_per_gemv']=statistics.median(groups[(model,layout,pad,'wall',rep,p)]['wall_ms_per_gemv'] for rep in range(1,6))
            for group in (['load_walk','retired_combined','cache'] if stride else ['load_walk','retired_combined']):
                samples=[groups[(model,layout,pad,group,rep,p)] for rep in range(1,4)]
                for k in samples[0]:
                    if k!='wall_ms_per_gemv':row[p+'_'+group+'_'+k]=statistics.median(s[k] for s in samples)
        rows.append(row)
    return {'status':'passed','cases':total,'binary_sha256':a['binary_sha256'],'rows':rows,'raw':raw,
            'all_ROI_faults':0,'all_counter_running_pct':100,'observed_matrix_node_sets':[list(n) for n in sorted(all_nodes)],
            'peak_combined_rss_gib':peak/(1<<30),'min_system_available_gib':min_available/(1<<30)}

def simulation(data,segments=False):
    a=read(data/'sim-results.json');assert a['status']=='passed' and a['completed']==42 and len(a['results'])==42
    plan=read(data/'sim-plan.json');specs={s['name']:s for s in plan['specs']}
    if segments:
        extension=read(data/'segments-results.json');assert extension['status']=='passed' and extension['completed']==36
        assert extension['binary_sha256']==a['binary_sha256']
        a['results']+=extension['results'];assert len(a['results'])==78
        specs.update({s['name']:s for s in read(data/'segments-plan.json')['specs']})
    rows=[];raw=[];manifest=sha(data/'layout.json');group={};peak=0
    for rec in a['results']:
        spec=specs[rec['name']];d=data/rec['data_directory'];s=read(d/'result.json')['summary'];r=s['measurement'];cfg=read(d/'config.json')
        assert s['status']=='passed' and rec['manifest_sha256']==manifest
        assert r['retired']==r['instructions']==spec['measured_instructions']==rec['retired']
        assert r['pim_instructions']==spec['pim_instructions'] and r['cycles']==rec['cycles']
        assert rec['trace_sha256']==spec['trace_sha256'] and s['physical_layout']['data_pages']==4097
        assert rec['layout_sha256']==s['physical_layout']['layout_sha256']
        owners=[r['translation_accounting']['by_owner'][k] for k in ('pim_matrix','pim_vector','pim_other')]
        for level in ('l1','stlb'):
            for field in ('tag_misses','effective_misses'):
                assert rec[level+'_'+field]==sum(o[level][field] for o in owners)
        assert rec['independent_walks']==sum(o['completed_walks'] for o in owners)==r['mmu']['demand_walks']
        assert rec['merged']==sum(o['merged'] for o in owners)==r['mmu']['request_merges']
        key=(rec['layout'],rec['history'],rec['start_block'],rec['oracle']);assert key not in group
        group[key]=(rec,cfg);rows.append(rec)
        run=data/'runs'/rec['run_name'];rr=read(run/'result.json');assert rr['returncode']==0 and rr['failure'] is None
        for line in (run/'resources.jsonl').read_text().splitlines():
            v=json.loads(line);assert v['job_swap']==v['combined_swap']==0 and v['combined_rss']<8*(1<<30)
            assert v['MemAvailable']>=32*(1<<30) and v['disk_free']>=115*(1<<30);peak=max(peak,v['combined_rss'])
        raw.append({'record':rec,'config':cfg,'counts':{k:r[k] for k in ('cycles','retired','pim_instructions','translation','mmu')},
                    'owners':r['translation_accounting']['by_owner'],'physical_layout':s['physical_layout']})
    assert len({r['layout_sha256'] for r in rows})==1
    estimates=[];metrics=['cycles','independent_walks','merged','l1_tag_misses','stlb_tag_misses']
    for key,(rec,cfg) in group.items():
        baseline=group[key[:3]+('baseline',)][1]
        b=json.loads(json.dumps(baseline));actual=json.loads(json.dumps(cfg))
        for c in (b,actual):
            c['physical_layout'].pop('manifest_in',None);c['physical_layout'].pop('manifest_out',None)
        if rec['oracle']!='baseline':
            b['pim']['tlb_oracle_normal_lookup']=True;b['pim']['pim_perfect_l1' if rec['oracle']=='pim_l1' else 'pim_perfect_stlb']=True
        assert actual==b,(key,'unexpected config difference')
    for layout in ('column','row'):
        for history in (('local','history','segments8','segments16') if segments else ('local','history')):
            if history.startswith('segments'):
                length=int(history.removeprefix('segments'));positions=list(range(0,32,length));weights=[1]*len(positions)
                assert sum(group[(layout,history,p,'baseline')][0]['retired'] for p in positions)==group[(layout,'full',0,'baseline')][0]['retired']
            else:positions=plan['positions'];weights=plan['weights']
            for mode in ('baseline','pim_l1','pim_stlb'):
                ref=group[(layout,'full',0,mode)][0]
                est={k:sum(w*group[(layout,history,p,mode)][0][k] for w,p in zip(weights,positions)) for k in metrics}
                row={'layout':layout,'warmup':history,'oracle':mode}
                for k in metrics:
                    row['reference_'+k]=ref[k];row['estimated_'+k]=est[k]
                    row[k+'_relative_error']=est[k]/ref[k]-1 if ref[k] else None
                    row[k+'_absolute_error']=est[k]-ref[k]
                full_base=group[(layout,'full',0,'baseline')][0]['cycles']
                estimate_base=sum(w*group[(layout,history,p,'baseline')][0]['cycles'] for w,p in zip(weights,positions))
                row.update(reference_speedup=full_base/ref['cycles'],estimated_speedup=estimate_base/est['cycles'],
                    reference_cycle_reduction=1-ref['cycles']/full_base,estimated_cycle_reduction=1-est['cycles']/estimate_base)
                estimates.append(row)
    return {'status':'passed','cases':len(rows),'same_layout_for_all_cases':True,'rows':rows,'estimates':estimates,'raw':raw,
            'peak_combined_rss_gib':peak/(1<<30),'binary_sha256':a['binary_sha256'],
            'limitations':a['limitations'],'recovery':a['recovery']}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('kind',choices=['native','sim','stride','segments']);ap.add_argument('archive',type=Path);ap.add_argument('out',type=Path);ap.add_argument('--sha256',required=True);ap.add_argument('--existing',action='store_true');a=ap.parse_args()
    if a.existing:
        assert sha(a.archive)==a.sha256;manifest=read(a.out/(a.kind+'-manifest.json'))
        for p,h in manifest.items():assert sha(a.out/p)==h
        count=len(manifest)
    else:count=unpack(a.archive,a.out,a.sha256,a.kind)
    result=simulation(a.out,a.kind=='segments') if a.kind in ('sim','segments') else native(a.out,a.kind=='stride')
    raw=result.pop('raw');result.update(archive_sha256=a.sha256,verified_files=count)
    root=a.out.parent;ed=root/'evidence';ed.mkdir(exist_ok=True)
    (root/(a.kind+'-verified.json')).write_text(json.dumps(result,indent=2)+'\n')
    (ed/(a.kind+'-raw-counts.json')).write_text(json.dumps(raw,indent=2)+'\n')
    table=result['estimates'] if a.kind in ('sim','segments') else result['rows']
    with (root/(a.kind+'-comparison.csv')).open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(table[0]));writer.writeheader();writer.writerows(table)
    print(json.dumps({k:v for k,v in result.items() if k not in ('rows','estimates')}))
if __name__=='__main__':main()
