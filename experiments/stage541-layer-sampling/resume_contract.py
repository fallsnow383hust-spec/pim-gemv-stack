"""Fail-closed continuation contract; never choose jobs from timing results."""
from datetime import datetime

CASES = ('baseline', 'pim_l1', 'pim_stlb', 'pc_role_stride')
CAP_SECONDS = 72 * 3600


def schedule(settings):
    labels = [m + '-equivalence-gate' for m in settings]
    for model, s in settings.items():
        labels.extend(model + '-full-' + c for c in CASES)
        labels.extend(f'{model}-{u["name"]}-w{w}-{c}'
                      for u in s['plan']['units'] for w in (1, 4) for c in CASES)
    return labels


def remaining_jobs(settings, state, existing_run_labels):
    planned = schedule(settings)
    completed = [x['label'] for x in state['completed']]
    if len(planned) != 122 or len(set(planned)) != 122:
        raise ValueError('frozen 122-case schedule changed')
    if state['status'] != 'failed' or state.get('error') != "RuntimeError('task process swap detected')":
        raise ValueError('not the audited archive-wait failure')
    if len(completed) != 74 or completed != planned[:74]:
        raise ValueError('completed cases are not the audited 74-case prefix')
    if set(existing_run_labels) != set(completed):
        raise ValueError('unexpected/unvalidated run directory; refusing to replay it')
    pending = planned[74:]
    if len(pending) != 48 or any(not x.startswith('qwen7b-') for x in pending):
        raise ValueError('continuation would expand scope')
    return pending


def remaining_budget(state):
    parse = lambda x: datetime.fromisoformat(x.replace('Z', '+00:00'))
    spent = (parse(state['finished']) - parse(state['started'])).total_seconds()
    if not 0 < spent < CAP_SECONDS:
        raise ValueError('prior controller runtime invalid or exhausted')
    return dict(cap_seconds=CAP_SECONDS,prior_attempt_seconds=spent,
                remaining_seconds=CAP_SECONDS-spent,
                accounting='sum of controller-attempt wall times, including archive waits; '
                           'no-process downtime excluded; no reset to a fresh 72 hours')
