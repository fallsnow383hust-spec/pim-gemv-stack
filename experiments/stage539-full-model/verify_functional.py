"""Verify exported raw events/contracts and recompute published statistics."""
import csv
import hashlib
import json
from pathlib import Path
import sys
import tarfile


def sha(b):return hashlib.sha256(b).hexdigest()


def main(archive,dest,expected):
    assert sha(archive.read_bytes())==expected
    dest.mkdir(exist_ok=False)
    with tarfile.open(archive) as t:
        for member in t.getmembers():
            p=dest/member.name
            assert member.isfile() and dest.resolve() in p.resolve().parents
            assert member.size<=16*1024**2
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(t.extractfile(member).read())
    manifest=json.loads((dest/'SNAPSHOT-MANIFEST.json').read_text())
    for n,m in manifest.items():
        b=(dest/n).read_bytes();assert len(b)==m['bytes'] and sha(b)==m['sha256'],n
    f=dest/'functional'
    results=json.loads((f/'functional-results.json').read_text());assert results['status']=='passed'
    plan=json.loads((f/'functional-plan.json').read_text())
    assert {(s['model'],s['layout'],s['page_shift']) for s in plan['cases']}=={
        (m,l,p) for m in ('qwen32b','qwen72b','llama405b') for l in ('row','column') for p in (12,21)}
    output=[];models=[]
    for model in ('qwen32b','qwen72b','llama405b'):
        c=json.loads((f/(model+'-contract.json')).read_text());shapes=c['matrices'];cfg=c['source']
        assert len(shapes)==7*cfg['layers']+1
        h,ff=cfg['input_dim'],cfg['ffn_dim'];kv=h*cfg['kv_heads']//cfg['attention_heads']
        expected_shape={'q':(h,h),'k':(h,kv),'v':(h,kv),'o':(h,h),'up':(h,ff),'gate':(h,ff),'down':(ff,h)}
        for layer in range(cfg['layers']):
            part=[a for a in shapes if a['layer']==layer]
            assert len(part)==7 and {a['role'] for a in part}==set(expected_shape)
            assert all((a['m'],a['n'])==expected_shape[a['role']] for a in part)
        assert (shapes[-1]['m'],shapes[-1]['n'])==(h,cfg['vocab_size'])
        assert len({a['base'] for a in shapes})==len(shapes)
        ranges=sorted((a['base'],a['base']+a['m']*a['n']*2) for a in shapes)
        assert all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:]))
        weight_bytes=sum(2*a['m']*a['n'] for a in shapes)
        tiles=sum(a['m']*a['n']//1024 for a in shapes)
        assert weight_bytes==c['active_projection_bytes'] and tiles==c['pim_instructions_per_token']
        assert c['inventory_sha256']==sha((f/(model+'.txt')).read_bytes())
        models.append(dict(model=model,layers=cfg['layers'],matrices=len(shapes),bytes=weight_bytes,
                           gib=weight_bytes/2**30,pages4k=c['active_projection_4k_pages'],pim_per_token=tiles))
    for case in results['results']:
        c=json.loads((f/(case['model']+'-contract.json')).read_text())
        raw=f/'results'/(case['name']+'.jsonl')
        assert sha(raw.read_bytes())==case['counts_sha256']
        rows=[json.loads(l) for l in raw.read_text().splitlines()]
        assert len(rows)==2*len(c['matrices'])
        for token in (0,1):
            selected=[r for r in rows if r['token']==token]
            assert [r['matrix'] for r in selected]==[m['name'] for m in c['matrices']]
            totals={k:sum(r[k] for r in selected) for k in (
                'pim_instructions','requests','matrix_requests','vector_requests','l1_misses','stlb_misses')}
            assert all(totals[k]==case['totals'][token][k] for k in totals)
            assert totals['pim_instructions']==c['pim_instructions_per_token']
            assert totals['vector_requests']==totals['pim_instructions']
            assert totals['requests']==totals['matrix_requests']+totals['vector_requests']
            totals.update(model=case['model'],layout=case['layout'],page_shift=case['page_shift'],token=token,
                          l1_mpki_pim=1000*totals['l1_misses']/totals['pim_instructions'],
                          stlb_mpki_pim=1000*totals['stlb_misses']/totals['pim_instructions'])
            output.append(totals)
    assert len(output)==24
    report=dict(status='verified',files=len(manifest),archive_sha256=expected,models=models,counts=output,
                full_trace_replay_state=json.loads((dest/'replay-state.json').read_text()),
                snapshot=json.loads((dest/'LIVE-SNAPSHOT.json').read_text()))
    (dest.parent/'functional-verified.json').write_text(json.dumps(report,indent=2)+'\n')
    with (dest.parent/'functional-counts.csv').open('w',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=list(output[0]));writer.writeheader();writer.writerows(output)
    print(json.dumps(dict(status='verified',files=len(manifest),models=models,
                         measured=[r for r in output if r['token']==1])))


if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
