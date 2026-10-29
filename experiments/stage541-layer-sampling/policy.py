"""One predeclared layer policy for captured and future large dense models."""
import bisect
import hashlib
import json

POLICY_ID = 'edge-plus-three-interior-strata-v1'
CASES = ('baseline', 'pim_l1', 'pim_stlb', 'pc_role_stride')
WARMUP_LAYERS = (1, 4)


def selected_strata(layers):
    if layers < 5:
        raise ValueError('policy requires at least five dense Transformer layers')
    ranges = [(0, 1)]
    ranges += [(1 + j * (layers - 2) // 3, 1 + (j + 1) * (layers - 2) // 3)
               for j in range(3)]
    ranges += [(layers - 1, layers)]
    return [dict(begin_layer=a, end_layer=b, selected_layer=(a+b-1)//2,
                 represented_layers=b-a) for a, b in ranges]


def build_plan(markers, layers, model):
    meta, total = markers[0], markers[-1]
    assert meta['memory_widths_exact'] and total['roi_closed']
    assert not total['collector_failed'] and not total['single_thread_violations']
    assert not total['core_migrations']
    starts = [r for r in markers if r['event'] == 'DECODE_BEGIN']
    assert len(starts) == total['decode_windows'] == 2
    measure = [r['seq'] for r in markers if r['event'] == 'MEASURE_BEGIN']
    assert len(measure) == 1
    measure = measure[0]
    calls = [r for r in markers if r['event'] == 'PIM_GEMV_BEGIN']
    assert len(calls) == 2*(7*layers+1)
    tokens = [calls[:7*layers+1], calls[7*layers+1:]]
    assert tokens[0][-1]['seq'] < measure <= tokens[1][0]['seq']
    qs = [[token[7*i]['seq'] for i in range(layers)] for token in tokens]
    boundaries = qs[1] + [tokens[1][-1]['seq']]
    n = total['total_instructions']-measure
    units = [dict(name='entry', begin=measure, end=qs[1][0],
                  represented_instructions=qs[1][0]-measure, layer=None)]
    for st in selected_strata(layers):
        i, a, b = st['selected_layer'], st['begin_layer'], st['end_layer']
        units.append(dict(name=f'layer-{i+1:03d}', begin=boundaries[i], end=boundaries[i+1],
                          represented_instructions=boundaries[b]-boundaries[a], layer=i,
                          stratum=st))
    units.append(dict(name='head_tail', begin=boundaries[-1], end=total['total_instructions'],
                      represented_instructions=total['total_instructions']-boundaries[-1], layer=None))
    assert sum(u['represented_instructions'] for u in units) == n
    all_q = qs[0]+qs[1]
    for u in units:
        u['instructions'] = u['end']-u['begin']
        assert u['instructions'] > 0
        u['instruction_weight'] = u['represented_instructions']/n
        u['expansion_factor'] = u['represented_instructions']/u['instructions']
        pos = bisect.bisect_left(all_q, u['begin'])
        u['warmup_begins'] = {str(w): all_q[max(0, pos-w)] for w in WARMUP_LAYERS}
        assert all(begin < u['begin'] for begin in u['warmup_begins'].values())
        relevant = [c for c in tokens[1] if u['begin'] <= c['seq'] < u['end']]
        u['expected_pim'] = sum(((c['m']+31)//32)*((c['k']+31)//32) for c in relevant)
        u['invocations'] = [c['invocation_id'] for c in relevant]
    full_pim = sum(((c['m']+31)//32)*((c['k']+31)//32) for c in tokens[1])
    return dict(schema='stage541-layer-plan-v1', policy_id=POLICY_ID, model=model, layers=layers,
                core=meta['core_id'], thread=meta['thread_id'], units=units,
                full=dict(begin=measure, end=total['total_instructions'], warmup_begin=0,
                          instructions=n, expected_pim=full_pim),
                source_total=total['total_instructions'], register_names=meta['register_map'],
                cases=list(CASES), warmup_layers=list(WARMUP_LAYERS),
                boundary_definition='Q invocation begin to next Q begin; last layer ends at lm_head begin; all intervening CPU/attention/KV retained',
                entry_and_head='always included without extrapolation',
                estimator='instruction-weighted CPI and event PKI; walk latency from weighted walk-cycle sums divided by weighted completed walks',
                history='contiguous prior one or four layer intervals, crossing the token boundary where necessary; no per-layer state reset',
                selection_uses_performance_results=False,
                scope='same-input all-layer 1+1 captured decode; not long-context, steady-state, or large-model numeric certification')


def canonical_sha(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
