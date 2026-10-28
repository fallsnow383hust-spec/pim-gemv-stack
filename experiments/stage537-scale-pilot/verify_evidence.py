"""Portable independent raw-count validation; no simulator or native workload."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import tarfile
import shutil

def unpack(archive,out,expected_sha):
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==expected_sha
    out.mkdir(parents=True,exist_ok=False)
    with tarfile.open(archive) as tf:
        members=tf.getmembers()
        assert len(members)<2000 and sum(m.size for m in members)<64*1024**2
        for member in members:
            target=(out/member.name).resolve()
            assert out.resolve() in target.parents and member.isfile() and not member.issym()
            assert ':' not in member.name and '\\' not in member.name and member.size<8*1024**2
        # Copy validated file bytes only: do not import tar ownership/modes or links.
        # Python's Windows data-filter realpath(ALLOW_MISSING) failed under this workspace policy.
        for member in members:
            target=out/member.name;target.parent.mkdir(parents=True,exist_ok=True)
            with tf.extractfile(member) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst)
    kind='native' if 'native' in archive.name else 'sim'
    manifest=json.loads((out/(kind+'-export-manifest.json')).read_text())
    for rel,digest in manifest.items():assert hashlib.sha256((out/rel).read_bytes()).hexdigest()==digest,rel
    return len(manifest)

def native(data):
    all_data=json.loads((data/'native-results.json').read_text());records=all_data['records']
    assert all_data['status']=='passed' and len(records)==48
    groups={};pmu_runs=0;page_ratios=[];peak=0;minimum_available=None
    for record in records:
        name=record['name'];d=data/'native-data'/name
        assert record['roi']==json.loads((d/'roi.roi.json').read_text())
        assert record['case']==json.loads((data/'runs'/name/'stdout.log').read_text())
        roi=record['roi'];c=record['case']
        assert not roi['minor_faults'] and not roi['major_faults']
        assert roi['measured_iterations']==2 and c['warmup']==1 and c['measured']==2
        for phase in ['matrix_before','matrix_after']:
            p=c[phase];assert p['Swap']==0 and p['Rss']>=p['Size']>=c['payload_bytes']
            ratio=p['AnonHugePages']/p['Size'];page_ratios.append(ratio)
            assert ratio>=.95 if c['policy']=='thp' else ratio==0
        counter={}
        if record['counts'] is not None:
            pmu_runs+=1;assert roi['perf_controlled']
            for row in csv.reader((d/'perf.csv').read_text().splitlines(),delimiter=';'):
                if len(row)>=5 and row[2].strip() in record['counts']:
                    assert row[0].strip().isdigit() and float(row[4])==100 and int(row[3])>0
                    assert row[2].strip() not in counter
                    counter[row[2].strip()]=int(row[0])
            assert counter==record['counts']
            ins=counter['instructions:u'];cyc=counter['cycles:u'];assert ins>0 and cyc>0
            assert record['metrics']['cpi']==cyc/ins
            if record['group']=='load_walk':
                h=counter['dtlb_load_misses.stlb_hit:u'];w=counter['dtlb_load_misses.walk_completed:u']
                a=counter['dtlb_load_misses.walk_active:u']
                expected={'read_l1_path_proxy_mpki':1000*(h+w)/ins,'read_stlb_hit_mpki':1000*h/ins,
                    'read_ptw_pki':1000*w/ins,'read_wcpi':a/ins,
                    'read_walker_active_fraction':a/cyc,'read_walks_per_gemv':w/2}
            else:expected={'retired_read_write_stlb_miss_mpki':1000*(counter['mem_inst_retired.stlb_miss_loads:u']+counter['mem_inst_retired.stlb_miss_stores:u'])/ins}
            for k,v in expected.items():assert record['metrics'][k]==v,(name,k)
        else:assert not roi['perf_controlled']
        assert record['metrics']['wall_ms_per_gemv']==roi['wall_us']/2000
        for line in (data/'runs'/name/'resources.jsonl').read_text().splitlines():
            s=json.loads(line);assert s['job_swap']==0 and s['job_rss']<8*(1<<30)
            assert s['MemAvailable']>=32*(1<<30) and s['disk_free']>=115*(1<<30)
            peak=max(peak,s['job_rss']);minimum_available=min(minimum_available or s['MemAvailable'],s['MemAvailable'])
        groups[(record['model_shape'],c['layout'],c['policy'],record['group'])]=record
    assert len(groups)==48 and pmu_runs==32
    rows=[]
    for model in ['qwen32-ffn','qwen72-ffn','llama405-ffn','dense32768']:
        for layout in ['column','row']:
            row={'shape':model,'layout':layout}
            for policy in ['4k','thp']:
                key=(model,layout,policy)
                walk=groups[key+('load_walk',)]['metrics'];ret=groups[key+('retired_combined',)]['metrics']
                row.update({policy+'_ms_per_gemv':groups[key+('wall',)]['metrics']['wall_ms_per_gemv'],
                            policy+'_l1_path_proxy_mpki':walk['read_l1_path_proxy_mpki'],
                            policy+'_retired_stlb_miss_mpki':ret['retired_read_write_stlb_miss_mpki'],
                            policy+'_ptw_pki':walk['read_ptw_pki'],policy+'_wcpi':walk['read_wcpi']})
            row['pilot_wall_reduction']=1-row['thp_ms_per_gemv']/row['4k_ms_per_gemv'];rows.append(row)
    return {'status':'passed','cases':48,'pmu_cases':32,'wall_cases':16,
            'all_ratio_recomputations':'exact match','all_ROI_page_faults':0,
            'min_matrix_thp_fraction':min(v for v in page_ratios if v>0),
            'peak_native_tree_rss_gib':peak/(1<<30),'min_system_available_gib':minimum_available/(1<<30),
            'rows':rows,'scope':'one pilot repetition, not stable speedup estimates'}

def sim(data):
    source=json.loads((data/'sim-results.json').read_text())
    assert source['status']=='passed' and source['completed']==source['planned']==38
    records=source['results'];assert len(records)==38 and len({r['name'] for r in records})==38
    baselines={};rows=[];identities={};peak=0;minimum_available=None
    modes={'baseline':{},'pim_l1':{'pim_perfect_l1':True,'tlb_oracle_normal_lookup':True},
           'pim_stlb':{'pim_perfect_stlb':True,'tlb_oracle_normal_lookup':True},
           'pim_pwc':{'pim_perfect_pwc':True},
           'pte_l1d':{'pim_pte_cache_hit':'l1d','pim_all_pte_hit_latency':4},
           'pte_l2':{'pim_pte_cache_hit':'l2','pim_all_pte_hit_latency':14},
           'pte_llc':{'pim_pte_cache_hit':'llc','pim_all_pte_hit_latency':40}}
    for record in records:
        name=record['name'];mode=record['oracle'];label=name.removesuffix('-'+mode)
        directory=data/source['data_directory']/label
        d=json.loads((directory/'descriptor.json').read_text())
        assert hashlib.sha256((directory/'descriptor.json').read_bytes()).hexdigest()==record['descriptor_sha256']
        assert hashlib.sha256((directory/'layout.json').read_bytes()).hexdigest()==record['layout_manifest_sha256']
        s=json.loads((directory/(name+'.json')).read_text())['summary'];r=s['measurement']
        cfg=json.loads((directory/(name+'.config.json')).read_text())
        assert s['status']=='passed' and cfg['pim']['pim_address_mode']=='full_pages'
        assert r['retired']==r['instructions']==d['instructions_per_unit']==record['instructions']
        assert r['pim_instructions']==d['pim_per_unit']==record['pim_instructions']
        assert r['cycles']==record['cycles'] and [d['M'],d['N']]==record['shape']
        assert d['expected_page_count']==record['page_inventory']
        identity=(record['descriptor_sha256'],record['layout_manifest_sha256'],
                  s['physical_layout']['layout_sha256'],s['physical_layout']['inventory_sha256'])
        if mode=='baseline':
            baselines[label]=(r,cfg);identities[label]=identity
        assert identities[label]==identity
        base,base_cfg=baselines[label]
        expected=json.loads(json.dumps(base_cfg));expected['pim'].update(modes[mode])
        actual=json.loads(json.dumps(cfg))
        for c in (expected,actual):
            c['physical_layout'].pop('manifest_in',None);c['physical_layout'].pop('manifest_out',None)
        assert expected==actual,(name,'unexpected config change')
        assert record['speedup']==base['cycles']/r['cycles']
        assert record['cycle_reduction']==1-r['cycles']/base['cycles']
        a=r['translation_accounting'];owners=[a['by_owner'][k] for k in ('pim_matrix','pim_vector','pim_other')]
        ins=r['retired'];row=dict(record);row['ipc']=ins/r['cycles']
        row['pim_translation_requests']=sum(o['requests'] for o in owners)
        assert row['pim_translation_requests']==r['translation']['pim']['requests']
        for level in ('l1','stlb'):
            for field in ('tag_misses','effective_misses'):
                count=sum(o[level][field] for o in owners)
                row[level+'_'+field]=count;row[level+'_'+field+'_mpki']=count*1000/ins
            for o in owners:assert o[level]['tag_miss_mpki']==o[level]['tag_misses']*1000/ins
        for field in ('completed_walks','merged','merged_walk_path','walk_path','walk_cycles'):
            row[field]=sum(o[field] for o in owners)
        row['independent_walk_pki']=row['completed_walks']*1000/ins
        row['mean_walk_cycles']=row['walk_cycles']/row['completed_walks'] if row['completed_walks'] else None
        assert row['completed_walks']==r['mmu']['demand_walks']
        assert row['merged']==r['mmu']['request_merges']
        row['pte_reference_hits']={k:sum(o['pte_references'][k] for o in owners) for k in owners[0]['pte_references']}
        run=data/'runs'/('sim-r2-'+name)
        result=json.loads((run/'result.json').read_text());assert result['returncode']==0 and result['failure'] is None
        for line in (run/'resources.jsonl').read_text().splitlines():
            v=json.loads(line);assert v['job_swap']==0 and v['job_rss']<8*(1<<30)
            assert v['MemAvailable']>=32*(1<<30) and v['disk_free']>=115*(1<<30)
            peak=max(peak,v['job_rss']);minimum_available=min(minimum_available or v['MemAvailable'],v['MemAvailable'])
        rows.append(row)
    assert len(baselines)==10
    for label in baselines:
        actual={r['oracle'] for r in records if r['name'].removesuffix('-'+r['oracle'])==label}
        assert actual==(set(modes) if label.startswith('toy-full-') else {'baseline','pim_l1','pim_stlb'})
    for layout in ('column','row'):
        directory=data/source['data_directory']/('toy-full-'+layout)
        b=json.loads((directory/('toy-full-'+layout+'-baseline.json')).read_text())['summary']
        p=json.loads((directory/('toy-full-'+layout+'-materialized.json')).read_text())['summary']
        for key in ('cycles','retired','translation_requests','mmu','measurement'):assert b[key]==p[key],(layout,key)
    return {'status':'passed','cases':38,'generated_materialized_equivalence_cases':2,
            'config_differences':'only declared Oracle fields and manifest input/output',
            'binary_sha256':source['binary_sha256'],'mmu_config_sha256':source['mmu_config_sha256'],
            'peak_sim_tree_rss_gib':peak/(1<<30),'min_system_available_gib':minimum_available/(1<<30),
            'rows':rows,'scope':source['limitations']}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('archive',type=Path);ap.add_argument('out',type=Path);ap.add_argument('--sha256',required=True)
    ap.add_argument('--existing',action='store_true',help='Recheck an already extracted archive without overwriting files')
    a=ap.parse_args();kind='native' if 'native' in a.archive.name else 'sim'
    if a.existing:
        assert hashlib.sha256(a.archive.read_bytes()).hexdigest()==a.sha256
        manifest=json.loads((a.out/(kind+'-export-manifest.json')).read_text())
        for rel,digest in manifest.items():assert hashlib.sha256((a.out/rel).read_bytes()).hexdigest()==digest,rel
        files=len(manifest)
    else:files=unpack(a.archive,a.out,a.sha256)
    result=(native if kind=='native' else sim)(a.out);result['verified_files']=files;result['archive_sha256']=a.sha256
    (a.out.parent/(kind+'-verified.json')).write_text(json.dumps(result,indent=2)+'\n')
    with (a.out.parent/(kind+'-comparison.csv')).open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(result['rows'][0]));writer.writeheader();writer.writerows(result['rows'])
    print(json.dumps({k:v for k,v in result.items() if k!='rows'}))

if __name__=='__main__':main()
