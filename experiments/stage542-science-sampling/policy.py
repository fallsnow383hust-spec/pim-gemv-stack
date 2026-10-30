"""Predeclared scientific iteration sampling; keep complete matrix operations."""
CASES = ('baseline', 'pim_l1', 'pim_stlb', 'pc_role_stride')
SELECTED = (0, 5, 15, 25, 31)
STRATA = ((0, 1), (1, 11), (11, 21), (21, 31), (31, 32))


def make_plan(contract):
    windows = contract['conversion']['decode_windows']
    assert len(windows) == 40
    assert [w['phase'] for w in windows] == ['warmup'] * 8 + ['measured'] * 32
    begin, end = contract['job']['begin'], contract['job']['end']
    # Include phase-transition instructions in the first measured iteration,
    # inter-iteration control in the preceding one, and the final tail once.
    bounds = [begin] + [w['begin_event_seq'] for w in windows[9:]] + [end]
    assert len(bounds) == 33 and all(a < b for a, b in zip(bounds, bounds[1:]))
    per_pim, remainder = divmod(contract['job']['expected_pim'], 32)
    assert remainder == 0
    units = []
    for i, (lo, hi) in zip(SELECTED, STRATA):
        assert lo <= i < hi
        n = bounds[i + 1] - bounds[i]
        represented = bounds[hi] - bounds[lo]
        units.append(dict(name=f'iteration-{i+1:02}', iteration=i+1,
            begin=bounds[i], end=bounds[i+1], expected_pim=per_pim,
            represented_instructions=represented, expansion_factor=represented/n,
            stratum_iterations=[lo+1, hi],
            warmup_begin={str(w): windows[8+i-w]['begin_event_seq'] for w in (1, 4)}))
    assert sum(u['represented_instructions'] for u in units) == end-begin
    return dict(policy_id='science-edge-plus-three-interior-strata-v1',
        full=dict(contract['job'], unit='full'), units=units,
        selected_iterations_one_based=[x+1 for x in SELECTED],
        measured_iterations=32, full_warmup_iterations=8,
        sample_warmup_iterations=[1, 4], cases=list(CASES),
        full_retired=end-begin, formal_cases=44,
        gates=dict(cycle_relative_error_max=.02, baseline_mpki_relative_error_max=.05,
            baseline_walk_latency_relative_error_max=.10,
            reduction_error='abs(sample-full)<=min(0.005,max(0.0005,0.2*abs(full)))',
            neutral_resolution=.001))


def jobs(settings):
    c = settings['contracts']['capture']
    yield dict(c['job'], unit='full', kind='capture', warmup_iterations=8)
    for unit in settings['plan']['units']:
        for w in (1, 4):
            yield dict(unit=unit['name'], kind='capture', begin=unit['begin'],
                end=unit['end'], expected_pim=unit['expected_pim'],
                warmup_begin=unit['warmup_begin'][str(w)], warmup_layers=None,
                warmup_iterations=w)
