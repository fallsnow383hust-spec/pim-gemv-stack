"""Check new accounting against existing accepted fixtures and rejected mutations."""
import argparse, copy, json
from pathlib import Path
from campaign import CASES, check_summary, metrics

def main(folder):
    passed=[]; rejected=[]
    for case in CASES:
        s=json.loads((folder/('bounded-'+case+'.json')).read_text())['summary']
        contract=dict(total_instructions=s['retired'], measurement_begin_event_seq=s['measurement']['warmup_instructions'],
                      decode_windows=s['decode_windows'], pim_instructions=s['pim_issued'])
        check_summary(s,contract,case); row=metrics(s)
        assert row['ipc']==s['measurement']['retired']/s['measurement']['cycles']
        passed.append(case)
        for label in ('retired','response','wrong_denominator','matrix_count','return_bytes'):
            bad=copy.deepcopy(s)
            if label=='retired': bad['retired']-=1
            if label=='response': bad['measurement']['translation_responses']-=1
            if label=='wrong_denominator': bad['measurement']['translation_accounting']['retired_architectural_instructions']+=1
            if label=='matrix_count': bad['translation_accounting']['by_owner']['pim_matrix']['requests']+=1
            if label=='return_bytes': bad['bounded_backend']['counters']['returned_bytes']-=128
            try:check_summary(bad,contract,case)
            except RuntimeError:rejected.append(case+'/'+label)
            else:raise AssertionError('invalid fixture accepted: '+case+'/'+label)
    print(json.dumps(dict(status='passed',accepted=passed,rejected_mutations=len(rejected))))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('fixtures',type=Path);main(p.parse_args().fixtures)
