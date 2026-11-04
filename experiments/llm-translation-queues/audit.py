"""Exact definitions and independent acceptance of seven paired queue controls."""
import hashlib,json,copy
from pathlib import Path
from validate_case import validate
MODES=('base','l16','s16','w16','mem16','io4','pte4')
CHANGES={
 'base':{},'l16':{'l1_mshrs':16},
 's16':{'l1_mshrs':16,'stlb_mshrs':16},
 'w16':{'l1_mshrs':16,'stlb_mshrs':16,'walkers':16},
 'mem16':{'l1_mshrs':16,'stlb_mshrs':16,'walkers':16,'memory_slots':16},
 'io4':{'l1_mshrs':16,'stlb_mshrs':16,'walkers':16,'memory_slots':16,'memory_ports':4,'fill_ports':4},
 'pte4':{'l1_mshrs':16,'stlb_mshrs':16,'walkers':16,'memory_slots':16,'memory_ports':4,'fill_ports':4},
}
STAGES=['before_submit','l1_port_wait','l1_lookup','l1_mshr_wait','pb_port_wait','pb_lookup','stlb_port_wait','stlb_lookup','stlb_mshr_wait','ptw_admission_wait','walker_wait','psc_lookup','pte_issue_wait','pte_pending','fill_wait','response_delivery']
def read(p):return json.loads(Path(p).read_bytes())
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def save(p,x):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix('.writing');t.write_text(json.dumps(x,indent=1,allow_nan=False)+'\n',encoding='utf8');t.replace(p)
def config_mmu(source,mode):
 for key,value in CHANGES[mode].items():
  lines=[x for x in source.splitlines() if x.startswith(key+' ')];assert len(lines)==1
  source=source.replace(lines[0]+'\n',f'{key} {value}\n')
 return source
def config_json(source,mode):
 out=copy.deepcopy(source)
 if mode=='pte4':out['pim'].update(pim_all_pte_hit='l1d',pim_all_pte_hit_latency=4)
 return out
def verify(folder,model,mode,spec,reference,gate=False):
 f=Path(folder);out=read(f/'output.json');s=out['summary'];m=s['measurement'];obs=read(f/'observer.json')
 metrics=validate(out,dict(model=model,page_count=spec['pages']),spec['job'],'baseline')
 assert metrics['layout_sha256']==spec['layout'] and metrics['prefetch_issued']==0
 assert read(f/'config.json')==config_json(reference['config'],mode)
 assert (f/'mmu.cfg').read_text()==config_mmu(reference['mmu'],mode)
 if not gate:
  for k in ('retired','pim_instructions','pim_translation_requests','cpu_translation_requests'):assert metrics[k]==reference['metrics'][k],k
  if mode=='base':assert m==reference['measurement'] and s['cycles']==reference['whole_cycles'],'baseline changed'
 assert obs['retired_pim']==metrics['pim_instructions'] and obs['requests']==obs['checked']==metrics['pim_translation_requests']
 selected=obs['selected'];assert selected[0]['count']==metrics['pim_instructions']
 for field in ('count','merged','tie_count_sum'):assert selected[0][field]==sum(x[field] for x in selected[1:])
 for i in range(16):assert selected[0]['sum'][i]==sum(x['sum'][i] for x in selected[1:])
 critical=m['pim_critical_subaddress']
 # The complete stage sum must reproduce the frozen last-address statistic.
 assert sum(selected[0]['sum'])==critical['all_translation_cycles']['sum'],(sum(selected[0]['sum']),critical.keys())
 return dict(model=model,mode=mode,metrics=metrics,measurement_sha256=digest(m),physical_order=obs['physical_order'],observer=obs)
