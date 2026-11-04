"""Summarize only independently checked full cases and retain small/negative effects."""
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[1]
sys.path.append(str(HERE.parent/'stage541-layer-sampling'))
from audit import read,save,FIELDS,MODES
from geometry_analysis import analyze
REPORT=REPO/'reports/llm-tlb-conflict-burst'
def main():
    results={};lines=['# 两个完整第 5 层：TLB 组冲突与遍历时序','',
        '各项均采用原 Stage541 的 4 KiB 输入、物理布局及前一层连续预热。表中为测量周期，不是宿主墙钟。',
        '', '| 模型 | 配置 | 总周期 | 相对原配置省周期 | PIM L1 miss | 独立 PIM walk |', '|---|---|---:|---:|---:|---:|']
    for model in ('smollm17','qwen7b'):
        rows={mode:read(REPORT/'accepted'/(model+'-'+mode+'.json')) for mode in MODES}
        base=rows['base']['metrics']['cycles'];ref=read(REPORT/(model+'-reference.json'))
        old=REPO/'reports/llm-seven-tlb-capacity/raw'
        if model=='qwen7b':old/= 'layer5-v3'
        previous=read(old/('l1x4-'+model+'-layer-005-4-off.json'))['counts']
        for mode,r in rows.items():
            m=r['metrics'];r['cycle_saving_percent']=100*(1-m['cycles']/base)
            raw=read(REPORT/'raw'/(model+'-'+mode)/'output.json')['summary']['measurement']
            r['global_translation_block_cycles']=raw['cycle_partition']['translation']
            c=r['counts'];walks=c['1']['walks']+c['2']['walks']
            r['avg_pim_walk_service_cycles']=(c['1']['walk_cycles']+c['2']['walk_cycles'])/walks
            r['avg_pim_before_walk_cycles']=(c['1']['before_walk_cycles']+c['2']['before_walk_cycles'])/walks
            r['avg_pim_instruction_translation_span']=c['3']['translation_span']/c['3']['instructions']
            lines.append(f"| {model} | {mode} | {m['cycles']:,} | {r['cycle_saving_percent']:+.6f}% | {m['pim_l1_tag_misses']:,} | {m['independent_pim_walks']:,} |")
        rows['fa256']['versus_old_256way4_percent']=100*(1-rows['fa256']['metrics']['cycles']/previous['cycles'])
        obs=read(REPORT/'raw'/(model+'-base')/'observer.json')
        # All phase shares below use independent walk counts, not all L1 misses.
        matrix=[r for r in obs['rows'] if r[2]==1]
        total=sum(r[3+FIELDS.index('walks')] for r in matrix)
        hist={}
        for r in matrix:
            phase=r[1]%64
            hist[phase]=hist.get(phase,0)+r[3+FIELDS.index('walks')]
        analysis=dict(matrix_walks=total,matrix_first_walks=sum(r[3+FIELDS.index('first_walk')] for r in matrix),
                      matrix_rewalks=sum(r[3+FIELDS.index('rewalk')] for r in matrix),
                      walk_by_round_mod64=hist,old_256way4=previous,
                      translation_partition=ref['measurement']['cycle_partition']['translation'])
        events=[]
        for line in (REPORT/'raw'/(model+'-base')/'walk-events.tsv').open():events.append(tuple(map(int,line.split())))
        assert len(events)==rows['base']['metrics']['independent_pim_walks']
        streams={};deltas={};relations={'within_instruction':0,'across_instruction':0,'future_demand_after_trigger':0,'future_demand_already_submitted':0}
        for e in sorted(events,key=lambda e:(e[5],e[0],e[3])):
            ident=(e[1],e[2]);p=streams.get(ident);streams[ident]=e
            if p:
                within=e[0]==p[0];relations['within_instruction' if within else 'across_instruction']+=1
                d=e[3]-p[3];key=f'{e[2]}/{int(within)}/{d}';deltas[key]=deltas.get(key,0)+1
                if not within:relations['future_demand_after_trigger' if e[4]>p[5] else 'future_demand_already_submitted']+=1
        analysis['walk_chain_relations']=relations
        analysis['top_walk_deltas']=sorted(deltas.items(),key=lambda x:-x[1])[:24]
        analysis['prediction_limit']='Future demands in this hindsight chain are not predictor successes. Timing is MMU admission, not architectural address readiness; no claim of achievable prefetch coverage.'
        geometry_file=REPORT/'geometry-analysis.json'
        analysis['geometry']=read(geometry_file)[model] if geometry_file.exists() else analyze(REPORT,model)
        results[model]=dict(cases=rows,analysis=analysis)
    resources=[json.loads(x) for x in (REPORT/'raw/resources.jsonl').read_text().splitlines()]
    for r in resources:
        assert r['rss']+r['ram']<8*(1<<30) and r['ram']<512*(1<<20) and r['available']>=32*(1<<30) and r['swap']==0
    audit=dict(samples=len(resources),max_rss_plus_ram=max(r['rss']+r['ram'] for r in resources),
               max_ram=max(r['ram'] for r in resources),min_available=min(r['available'] for r in resources),
               max_concurrent=max(len(r['active']) for r in resources),swap=0)
    launched=[];ended=[]
    for f in (REPORT/'raw').glob('*/launch.json'):
        if f.parent.name.startswith('gate-'):continue
        launched.append(read(f)['utc']);ended.append(read(f.parent/'accepted.json')['utc'])
    elapsed=max(ended)-min(launched)
    save(REPORT/'summary.json',dict(results=results,resources=audit,formal_wall_seconds=elapsed))
    lines+=['','全相联仍用原命中延迟，只隔离原因，不包含硬件代价。`xor8`只改变STLB索引，不改变容量/相联度。',
       '',f"资源独立审计：{audit['samples']}份样本，最高{audit['max_concurrent']}路并行，RSS加本轮RAM峰值{audit['max_rss_plus_ram']/(1<<30):.3f}GiB，可用内存最低{audit['min_available']/(1<<30):.3f}GiB，任务swap=0。",'',
       '逐轮统计按真实矩阵尺寸归类；round%64仅是4KiB/64B的分析坐标，不能自动等同于所有列共同的跨页边界。首次遍历包含预热历史，重访仅限本次两层输入。',
       '', '独立遍历事件链只用于解释规律；不能把事后知道的下一次miss当作预测器命中，也不能将逐指令等待相加后当成全局性能收益。']
    lines+=['',f'正式8项从首项启动至末项验收用时{elapsed/60:.2f}分钟，受加载峰值约束最高5路并发。',
            '', '[原因分析与逐轮规律](ANALYSIS.md) · [最终独立验收](final-audit.json) · [资源与全部计数](summary.json) · [收尾](closeout.json)']
    (REPORT/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    print('\n'.join(lines[:15]))
if __name__=='__main__':main()
