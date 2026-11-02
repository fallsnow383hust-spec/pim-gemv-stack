"""Revisit the published offline hit rate using real submission times and instruction footprints."""
import collections
import json
from pathlib import Path
import sys

REPO=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(REPO/'experiments/qwen7b-mshr-layer5'))
import analyze as previous


def opportunity(slots):
    rows=previous.events(previous.RAW/f'observer-{slots}/sim.log')
    by_instruction=collections.defaultdict(set)
    for r in rows: by_instruction[r.insn].add(r.vpn)
    walks=sorted((r for r in rows if r.role==1 and not r.merged and r.path=='walk' and r.missed!=previous.NEVER),key=lambda r:(r.walk_start,r.tag))
    delta=[b.vpn-a.vpn for a,b in zip(walks,walks[1:])]; mid=len(walks)//2
    table=collections.defaultdict(collections.Counter)
    for i in range(1,mid-1):table[delta[i-1]][delta[i]]+=1
    fallback=collections.Counter(delta[:mid-1]).most_common(1)[0][0]
    def score(distance):
        counts=collections.Counter(); slack=[]
        for i in range(mid,len(walks)-distance):
            source,target=walks[i],walks[i+distance]; step=delta[i-1]; forecast=source.vpn
            for _ in range(distance):
                rule=table.get(step);step=rule.most_common(1)[0][0] if rule else fallback; forecast+=step
            counts['tested']+=1
            if forecast!=target.vpn: counts['wrong']+=1; continue
            counts['correct']+=1
            if forecast in by_instruction[source.insn]: counts['known_to_trigger']+=1
            elif target.submitted<=source.walk_start: counts['external_demand_already_submitted']+=1
            else:
                counts['outside_with_positive_lead']+=1; slack.append(target.submitted-source.walk_start)
        assert counts['correct']==counts['known_to_trigger']+counts['external_demand_already_submitted']+counts['outside_with_positive_lead']
        return dict(counts=counts,remaining_lead_cycles=sorted(slack))
    one=score(1);assert (one['counts']['correct'],one['counts']['tested'])==(292,336)
    return dict(one_step=one,four_steps=score(4))


if __name__=='__main__':
    report=REPO/'reports/qwen-layer5-prefetch/opportunity.json'
    report.write_text(json.dumps({s:opportunity(s) for s in (4,16,1088)},indent=2)+'\n')
