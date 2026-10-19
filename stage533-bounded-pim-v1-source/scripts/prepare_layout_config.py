"""Prepare a new pipeline config; never runs capture or simulation."""
import argparse,json
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('input',type=Path);p.add_argument('output',type=Path)
p.add_argument('--seed',type=int)
g=p.add_mutually_exclusive_group();g.add_argument('--manifest-out');g.add_argument('--manifest-in')
a=p.parse_args()
if a.seed is not None and not 0<=a.seed<2**64:p.error('seed must fit uint64')
c=json.loads(a.input.read_text(encoding='utf-8'))
if not c.get('memory_hierarchy',{}).get('enabled') or not c['memory_hierarchy'].get('pte_shared',True):
    p.error('native layout requires enabled shared PTE/data hierarchy')
c['physical_layout']={'policy':'champsim','seed':a.seed}
for key in ['manifest_in','manifest_out']:
    if getattr(a,key):c['physical_layout'][key]=str(Path(getattr(a,key)).resolve())
with a.output.open('x',encoding='utf-8') as out:json.dump(c,out,indent=2)
