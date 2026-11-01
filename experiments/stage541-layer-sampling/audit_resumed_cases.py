"""Read-only audit of named completed cases; never collects or schedules work."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from input_contract import TRANSPORT_SHA256, fingerprint
from remote_access import REPORT, call
from validate_case import validate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, help='New milestone filename')
    parser.add_argument('labels', nargs='+')
    args = parser.parse_args()
    assert Path(args.output).name == args.output and args.output.endswith('.json')
    dest = REPORT / 'milestones' / args.output
    assert not dest.exists(), 'Preserve previous audit evidence'
    assert len(set(args.labels)) == len(args.labels) <= 8
    pattern = r'qwen7b-(layer-(001|005|014|023|028)|head_tail)-w[14]-(baseline|pim_l1|pim_stlb|pc_role_stride)'
    assert all(re.fullmatch(pattern, label) for label in args.labels)
    remote = call(r'''
import hashlib,json,sys,time
from pathlib import Path
r=Path('/dev/shm/pim-stage541-20261029-v1');sys.path.insert(0,str(r))
from remote_common import identity
x=json.load(sys.stdin);state=json.loads((r/'state.json').read_text())
out=dict(time=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),files={},processes=[])
out['formal_observed']=sum(not z.get('gate',False) for z in state['completed'])
out['completed']={z['label']:z for z in state['completed'] if z['label'] in x['labels']}
assert len(out['completed'])==len(x['labels'])
out['settings_sha256']=hashlib.sha256((r/'qwen7b-settings.json').read_bytes()).hexdigest()
out['transport_sha256']=hashlib.sha256((r/'stream_native.py').read_bytes()).hexdigest()
for label in x['labels']:
 assert '/' not in label and '\\' not in label and label.startswith('qwen7b-')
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
''', dict(labels=args.labels))
    assert not any(p['same_identity'] for p in remote['processes'])
    settings_bytes = (REPORT / 'qwen7b-settings.json').read_bytes()
    assert hashlib.sha256(settings_bytes).hexdigest() == remote['settings_sha256']
    settings = json.loads(settings_bytes)
    assert remote['transport_sha256'] == TRANSPORT_SHA256
    assert hashlib.sha256((Path(__file__).parent / 'stream_native.py').read_bytes()).hexdigest() == TRANSPORT_SHA256
    for rel, expected in remote['files'].items():
        data = (REPORT / 'evidence' / rel).read_bytes()
        assert len(data) == expected['bytes']
        assert hashlib.sha256(data).hexdigest() == expected['sha256'], rel
    rows = []
    resource_count, minimum, peak, max_ram = 0, 2**64, 0, 0
    for label in args.labels:
        d = REPORT / 'evidence' / 'runs' / label
        result = json.loads((d / 'result.json').read_bytes())
        assert hashlib.sha256((d / 'result.json').read_bytes()).hexdigest() == remote['completed'][label]['result_sha256']
        assert result['status'] == 'validated' and result['all_children_reaped']
        assert result['producer_returncode'] == result['simulator_returncode'] == 0
        assert result['binary_sha256'] == 'a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe'
        for name, key in [('output.json', 'output_sha256'), ('producer.json', 'producer_sha256'), ('config.json', 'config_sha256')]:
            assert hashlib.sha256((d / name).read_bytes()).hexdigest() == result[key]
        config = json.loads((d / 'config.json').read_bytes())
        assert config['pim']['pim_address_mode'] == 'full_pages'
        assert config['pim']['bounded_backend']['groups'] == 2
        producer = json.loads((d / 'producer.json').read_bytes())
        assert producer['job'] == result['job']
        row = validate(json.loads((d / 'output.json').read_bytes()), settings, result['job'], result['case'])
        row['normalized_plain_sha256'] = producer['normalized_plain_sha256']
        assert row == result['metrics']
        row['semantic_input_identity_sha256'], row['instruction_body_bytes'] = fingerprint(settings, producer)
        row['label'] = label
        rows.append(row)
        for line in (d / 'resources.jsonl').read_text().splitlines():
            s = json.loads(line)
            resource_count += 1
            combined = s['aggregate_rss_bytes'] + s['ram_workspace_bytes']
            assert s['available_memory_bytes'] >= 32 * 1024**3
            assert combined < 8 * 1024**3 and s['ram_workspace_bytes'] < 512 * 1024**2
            assert all(p.get('VmSwap', 0) == 0 and p.get('VmSize', 0) <= 12 * 1024**3 for p in s['processes'].values())
            minimum = min(minimum, s['available_memory_bytes'])
            peak = max(peak, combined)
            max_ram = max(max_ram, s['ram_workspace_bytes'])
    for row in rows:
        base = next(r for r in rows if (r['unit'], r['warmup_layers'], r['case']) == (row['unit'], row['warmup_layers'], 'baseline'))
        for key in ('semantic_input_identity_sha256', 'layout_sha256', 'retired', 'pim_instructions', 'pim_translation_requests', 'cpu_translation_requests'):
            assert row[key] == base[key], key
        row['cycle_reduction'] = 1 - row['cycles'] / base['cycles']
        row['speedup'] = base['cycles'] / row['cycles']
    audit = dict(remote, scope='Named completed 7B sampled units; own warmup baseline; not whole-model calibration',
                 labels=args.labels, files_verified=len(remote['files']), rows=rows, resource_samples=resource_count,
                 min_available_gib=minimum / 1024**3, max_rss_plus_ram_gib=peak / 1024**3,
                 max_ram_mib=max_ram / 1024**2, experiment_definition_changed=False, old_large_inputs_rehashed=False)
    with dest.open('x', encoding='utf-8') as f:
        f.write(json.dumps(audit, indent=2) + '\n')
    print(json.dumps({k: audit[k] for k in ('time', 'formal_observed', 'files_verified', 'resource_samples', 'min_available_gib', 'max_rss_plus_ram_gib', 'max_ram_mib')}, indent=2))
    print(json.dumps([{k: r[k] for k in ('label', 'cycles', 'ipc', 'cycle_reduction', 'speedup', 'mean_walk_cycles', 'pim_l1_effective_misses_mpki', 'pim_stlb_effective_misses_mpki')} for r in rows], indent=2))


if __name__ == '__main__':
    main()
