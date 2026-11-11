"""Freeze the optional neighborhood MMU into an independent ChampSim runner."""
import copy, difflib, hashlib, json, shutil, subprocess, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
OUT=ROOT/'reports/neighborhood-speedup-20261111'
SOURCE=OUT/'source';SOURCE.mkdir(exist_ok=False)
native=SOURCE/'native/champsim_stage3';native.mkdir(parents=True)
base=ROOT/'reports/four-route-resume-20261108/pt5/source/native/champsim_stage3'
hashes={}
for p in base.iterdir():
 if p.is_file():
  (native/p.name).write_bytes(p.read_bytes());hashes[p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
mmu=SOURCE/'native/mmu'
subprocess.run([sys.executable,'-B',str(ROOT/'experiments/neighborhood-ptw-20261111/prepare_variant.py'),'--output',str(mmu)],check=True,stdout=subprocess.DEVNULL)
assert hashlib.sha256((mmu/'mmu.cc').read_bytes()).hexdigest()=='221a65313c0d02d546c3e24c5eaca6b7765e748f3df249b4bee1f79a0be9cba0'
patch=[]
def edit(name,old,new):
 path=native/name;text=path.read_text();assert text.count(old)==1,(name,old[:100]);changed=text.replace(old,new,1)
 patch.extend(difflib.unified_diff(text.splitlines(True),changed.splitlines(True),fromfile='a/'+name,tofile='b/'+name))
 path.write_text(changed,encoding='utf8',newline='\n')
edit('pim_pipeline.h','  mmu::PrefetchConfig prefetch;','  mmu::PrefetchConfig prefetch;\n  mmu::NeighborhoodConfig neighborhood;')
edit('pim_pipeline.h','  const mmu::Stats& mmu_stats() const { return mmu_.stats(); }','  const mmu::Stats& mmu_stats() const { return mmu_.stats(); }\n  const mmu::NeighborhoodStats& neighborhood_stats() const { return mmu_.neighborhood_stats(); }\n  std::array<u64,5> mmu_occupancy() const { return mmu_.occupancy(); }')
edit('pim_pipeline.cc','mmu_(scoped_mmu(config, mmu_config), pte_memory, config.prefetch)','mmu_(scoped_mmu(config, mmu_config), pte_memory, config.prefetch, config.neighborhood)')
edit('runner.cc','    Config c; CoreConfig core;','''    Config c; CoreConfig core;
    if (j.contains("neighborhood")) {
      const auto& n = j.at("neighborhood");
      c.neighborhood.enabled = n.value("enabled", false);
      c.neighborhood.scan_width = n.value("scan_width", 1u);
      c.neighborhood.scan_latency = n.value("scan_latency", 1u);
    }''')
edit('runner.cc','  mmu::Stats warm_mmu;','  mmu::Stats warm_mmu;\n  mmu::NeighborhoodStats warm_neighborhood;')
edit('runner.cc','      warm_stats = cpu.pim_backend->stats(); warm_mmu = cpu.pim_backend->mmu_stats();','      warm_stats = cpu.pim_backend->stats(); warm_mmu = cpu.pim_backend->mmu_stats();\n      warm_neighborhood = cpu.pim_backend->neighborhood_stats();')
fields=['line_events','candidates','scanned','updates','nonleaf_updates','leaf_completions','faults','levels_advanced','walker_holds','resumed_walks','slot_stalls','scan_cycles']
body='''  const auto neighborhood_json = [&](const mmu::NeighborhoodStats& all, const mmu::NeighborhoodStats& before) {
    json result = {{"enabled", config.neighborhood.enabled}, {"scan_width", config.neighborhood.scan_width},
      {"scan_latency", config.neighborhood.scan_latency}};
'''+''.join(f'    result["{field}"] = all.{field} - before.{field};\n' for field in fields)+'''
    result["updates_by_level"] = json::array();
    for (unsigned i=0; i<mmu::page_table_levels; ++i) result["updates_by_level"].push_back(all.by_level[i]-before.by_level[i]);
    return result;
  };
  run.summary["neighborhood"] = neighborhood_json(cpu.pim_backend->neighborhood_stats(), {});
  run.summary["neighborhood"]["candidates_peak"] = cpu.pim_backend->neighborhood_stats().candidates_peak;
  run.summary["neighborhood"]["scan_jobs_peak"] = cpu.pim_backend->neighborhood_stats().scan_jobs_peak;
  run.summary["mmu_final_occupancy"] = cpu.pim_backend->mmu_occupancy();
  run.summary["mmu"]["walker_occupancy_sum"] = m.walker_occupancy_sum;
  run.summary["mmu"]["memory_line_merges"] = m.memory_line_merges;
  run.summary["mmu_resources"] = {{"l1_mshrs", mmu_config.l1_mshrs}, {"stlb_mshrs", mmu_config.stlb_mshrs},
    {"pending_queue", mmu_config.ptw_queue_entries}, {"walkers", mmu_config.walkers}, {"page_table_levels", mmu::page_table_levels}};
'''
edit('runner.cc','  if (config.pim_perfect_l1) run.summary["pim_perfect_l1_counterfactual"] = true;',body+'  if (config.pim_perfect_l1) run.summary["pim_perfect_l1_counterfactual"] = true;')
edit('runner.cc','    run.summary["measurement"] = std::move(measured);','''    measured["neighborhood"] = neighborhood_json(cpu.pim_backend->neighborhood_stats(), warm_neighborhood);
    measured["mmu"]["walker_occupancy_sum"] = m.walker_occupancy_sum - warm_mmu.walker_occupancy_sum;
    measured["mmu"]["memory_line_merges"] = m.memory_line_merges - warm_mmu.memory_line_merges;
    run.summary["measurement"] = std::move(measured);''')
(OUT/'runner-integration.patch').write_text(''.join(patch),encoding='utf8')

settings=json.loads((ROOT/'reports/qwen32b-replay-20261104/settings.json').read_text())
job=next(j for j in json.loads((ROOT/'reports/qwen32b-replay-20261104/jobs.json').read_text()) if j['name']=='layer-001-warm1')
for enabled,name in [(False,'baseline'),(True,'neighborhood')]:
 config=copy.deepcopy(settings['config']);config['neighborhood']=dict(enabled=enabled,scan_width=1,scan_latency=1)
 config['scope']='neighborhood matched 8/16 baseline; original 32B layer-001 warm1; shared CPU/PIM; no prefetch or Oracle'
 (OUT/(name+'.json')).write_text(json.dumps(config,indent=2)+'\n')
for level in [4,5]:shutil.copyfile(ROOT/f'configs/champsim_mmu_{level}level_8_16.cfg',OUT/f'mmu{level}.cfg')
shutil.copyfile(ROOT/'reports/qwen32b-replay-20261104/gate.jsonl.gz',OUT/'gate.jsonl.gz')
settings['expected_layout_sha256']='094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81'
(OUT/'settings.json').write_text(json.dumps(settings,indent=2)+'\n')
(OUT/'job.json').write_text(json.dumps(job,indent=2)+'\n')
manifest=dict(scope='paired original 32B layer-001 warm1, ChampSim O3/cache/DRAM, 8/16 MSHR; no whole-model extrapolation',base_native_sha256=hashes,neighborhood_source='experiments/neighborhood-ptw-20261111',source_sha256={p.relative_to(SOURCE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in SOURCE.rglob('*') if p.is_file()},formal_experiments_started=0)
(OUT/'source-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps(dict(prepared=True,source_files=len(manifest['source_sha256']),roi={k:v for k,v in job.items() if k!='bands'}),indent=2))
