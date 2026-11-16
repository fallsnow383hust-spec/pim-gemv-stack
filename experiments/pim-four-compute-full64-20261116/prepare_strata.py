"""Freeze existing layer windows, their original payload identities and sampling weights."""
import argparse
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def prepare(workspace):
    reports = workspace/'reports'
    capture = reports/'qwen32b-timing-input-v4'
    plan = read(capture/'timing-input-frozen-plan.json')
    jobs = read(reports/'qwen32b-replay-20261104/jobs.json')
    candidates = [reports/'qwen32b-replay-20261104/accepted', reports/'qwen32b-replay-continuation-20261104/accepted',
                  reports/'four-route-resume-20261108-r2/thirtytwo/accepted']
    inputs = {}
    for job in jobs:
        name = job['name']
        path = next(base/name/'producer.json' for base in candidates if (base/name/'producer.json').is_file())
        ref = read(path)
        assert ref['status'] == 'complete' and ref['counts']['measured_pim'] == job['expected_pim']
        assert (ref['counts']['measured_pim'] + ref['counts']['measured_cpu'] == job['end']-job['begin']
                and ref['counts']['warm_pim'] + ref['counts']['warm_cpu'] == job['begin']-job['warmup_begin'])
        inputs[name] = dict(sha256=ref['normalized_plain_sha256'],counts=ref['counts'],plain_bytes=ref['plain_bytes'],
                            source=str(path.relative_to(workspace).as_posix()),warmup_begin=job['warmup_begin'],
                            begin=job['begin'],end=job['end'])
    raw = read(capture/'qwen32b-first-v1-transport.json')['streams']['selected']
    return dict(schema='four-compute-strata-v1', policy=plan['policy_id'], profile_commit='5ed34257cbeda4c08596b879fcecbef221284a14',
                sampling=plan['units'], full_token=plan['full'], inputs=inputs,
                raw={k:raw[k] for k in ('bytes','sha256','parts')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = prepare(args.workspace)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8', newline='\n')
    print(len(result['inputs']), 'fixed baseline windows')
