"""Publish small, reviewable Stage537 counters and provenance; never rerun workloads."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
REPORT=ROOT/'reports/stage537-scale-pilot'
NATIVE=REPORT/'native-evidence-r2'
SIM=REPORT/'sim-evidence'

def read(path):return json.loads(path.read_text(encoding='utf-8'))
def write(name,value):
    path=REPORT/'evidence'/name;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    native=read(NATIVE/'native-results.json');simulation=read(SIM/'sim-results.json')
    raw_native=[];raw_sim=[];gates={}
    for row in native['records']:
        name=row['name'];d=NATIVE/'native-data'/name
        raw_native.append({'record':row,'original_perf_csv':(d/'perf.csv').read_text() if (d/'perf.csv').exists() else None,
                           'run_result':read(NATIVE/'runs'/name/'result.json')})
    for row in simulation['results']:
        name=row['name'];d=SIM/simulation['data_directory']/name.removesuffix('-'+row['oracle'])
        s=read(d/(name+'.json'))['summary']
        measurement={k:s['measurement'][k] for k in ('cycles','retired','instructions','pim_instructions',
            'cpu_instructions','translation_requests','translation_responses','translation','mmu')}
        measurement['translation_accounting']={k:s['measurement']['translation_accounting'][k]
            for k in ('schema','mpki_denominator','retired_architectural_instructions','by_owner')}
        raw_sim.append({'record':row,'measurement':measurement,'physical_layout':s['physical_layout'],
                        'config_as_run':read(d/(name+'.config.json'))})
    for d in (SIM/'runs').iterdir():
        if 'ctest' in d.name or 'parametric-build' in d.name or d.name=='sim-toy-full-column-baseline':
            gates[d.name]={'result':read(d/'result.json'),
                          'stdout':(d/'stdout.log').read_text(errors='replace'),
                          'stderr':(d/'stderr.log').read_text(errors='replace')}
    write('native-counters.json',{'schema':'stage537-reviewed-raw-v1','records':raw_native})
    write('sim-counters.json',{'schema':'stage537-reviewed-raw-v1','records':raw_sim,
        'metadata_correction':'The inherited assumptions.frontend text in config_as_run is incorrect for parametric input. Actual input is PIM operations and accumulator resets with ready address registers; no assembled CPU loop. Original measured configs remain unmodified. Future generator description corrected, executable settings unchanged.'})
    write('gates-and-failures.json',gates)
    write('provenance.json',{'native_build':read(NATIVE/'native-build.json'),
          'sim_binary_sha256':simulation['binary_sha256'],'mmu_config_sha256':simulation['mmu_config_sha256'],
          'frozen_source':read(SIM/'base-source.json'),
          'final_source':read(SIM/'source/source-manifest-r3.json'),
          'archive_sha256':{k:read(REPORT/(k+'-verified.json'))['archive_sha256'] for k in ('native','sim')},
          'export_manifests':{k:read(p/(k+'-export-manifest.json')) for k,p in [('native',NATIVE),('sim',SIM)]}})
    write('final-resource-snapshot.json',{'time_utc':'2026-10-28T10:32:12Z','disk_free':128336113664,
          'memory':{'MemTotal':65817497600,'MemAvailable':39473512448,'SwapTotal':8589930496,'SwapFree':4333092864},
          'stage537_file_bytes':252117450,'matching_live_processes':[],
          'native_completed':48,'sim_completed':38,
          'note':'System swap may belong to other processes; every measured task has zero process swap.'})
    for f,digest in read(NATIVE/'native-build.json')['sources'].items():
        assert hashlib.sha256((ROOT/'experiments/stage537-scale-pilot'/f).read_bytes()).hexdigest()==digest
    print(json.dumps({'published_files':len(list((REPORT/'evidence').iterdir())),
                      'published_bytes':sum(f.stat().st_size for f in (REPORT/'evidence').iterdir())}))

if __name__=='__main__':main()
