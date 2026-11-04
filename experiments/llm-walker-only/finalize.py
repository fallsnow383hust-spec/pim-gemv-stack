"""Independently audit two archived controls and report their matched baselines."""
import json
import time
from client import REPORT, REPO, ROOT, read, save
from audit import sha, digest, verify, STAGES

LOG = REPO / 'docs/change-log/2026-11-04-llm-walker-only.md'

def main():
    assert read(REPORT/'COMPLETE.json')['accepted'] == 2
    plan = read(REPORT/'manifest.json')
    previous = REPORT.parent/'llm-translation-queues'
    assert read(previous/'final-audit.json')['formal'] == 14
    build, old_build = read(REPORT/'build.json'), read(previous/'build.json')
    for unit in ('runner.cc', 'mmu.cc', 'pim_pipeline.cc'):
        assert build[unit] == old_build[unit], unit
    for name in ('observer.h', 'observer_test.cc', 'instrument.py'):
        assert plan['files'][name] == sha(REPO/'experiments/llm-translation-queues'/name)
    checked = 0
    identities = []
    expected = {'gate-base-stock', 'gate-base-experiment', 'gate-walker16-experiment',
                'smollm17-walker16', 'qwen7b-walker16'}
    assert {p.parent.name for p in (REPORT/'raw').glob('*/accepted.json')} == expected
    for f in (REPORT/'raw').glob('*/accepted.json'):
        for name, h in read(f)['evidence'].items():
            assert sha(f.parent/name) == h, (f.parent.name, name)
            checked += 1
        launch = read(f.parent/'launch.json')
        for role in ('sim', 'producer'):
            p = launch[role]
            assert p['pid'] == p['pgid'] == p['sid'] and p['start_ticks'] > 0
            assert len(p['affinity']) == 1 and p['affinity'][0] in plan['cpus']
            identities.append(p)
    assert read(REPORT/'raw/gate-base-stock/output.json') == read(REPORT/'raw/gate-base-experiment/output.json')
    rows = []
    for model in ('smollm17', 'qwen7b'):
        case = model+'-walker16'
        folder = REPORT/'raw'/case
        a = read(REPORT/'accepted'/(case+'.json'))
        ref = read(REPORT/(model+'-reference.json'))
        independent = verify(folder, model, 'walker16', plan['models'][model], ref)
        for k, v in independent.items():
            assert digest(v) == digest(a[k]), (model, k)
        assert sha(folder/'evidence.tgz') == a['archive_sha256']
        base = read(previous/'raw'/(model+'-base')/'output.json')['summary']
        current = read(folder/'output.json')['summary']
        assert base['measurement'] == ref['measurement'] and base['cycles'] == ref['whole_cycles']
        old_obs = read(previous/'raw'/(model+'-base')/'observer.json')
        assert a['physical_order'] == old_obs['physical_order']
        before = dict(x.split() for x in ref['mmu'].splitlines())
        after = dict(x.split() for x in (folder/'mmu.cfg').read_text().splitlines())
        assert {k for k in before if before[k] != after[k]} == {'walkers'}
        assert (before['walkers'], after['walkers']) == ('4', '16')
        assert before['l1_mshrs'] == after['l1_mshrs'] == before['stlb_mshrs'] == after['stlb_mshrs'] == '4'
        obs = a['observer']; chosen = obs['selected'][0]
        row = dict(model=model, baseline_cycles=ref['metrics']['cycles'], cycles=a['metrics']['cycles'],
                   cycles_saved_pct=(1-a['metrics']['cycles']/ref['metrics']['cycles'])*100,
                   speedup=ref['metrics']['cycles']/a['metrics']['cycles'],
                   baseline_peak_walkers_whole=base['mmu']['peak_walkers'],
                   peak_walkers_whole=current['mmu']['peak_walkers'],
                   walker_busy_cycles=current['measurement']['mmu']['walker_busy_cycles'],
                   baseline_walker_busy_cycles=base['measurement']['mmu']['walker_busy_cycles'],
                   independent_pim_walks=a['metrics']['independent_pim_walks'],
                   baseline_independent_pim_walks=ref['metrics']['independent_pim_walks'],
                   critical_stage_avg={s:chosen['sum'][i]/chosen['count'] for i,s in enumerate(STAGES)},
                   observer_exactly_matches_baseline=obs == old_obs,
                   per_request_conservation_checked=obs['checked'], critical_instructions=obs['retired_pim'],
                   seconds=a['seconds'])
        rows.append(row)
    resources = [json.loads(line) for line in (REPORT/'raw/resources.jsonl').read_text().splitlines()]
    assert resources and all(r['rss']+r['ram'] < 8*(1<<30) and r['ram'] < 512*(1<<20)
                             and r['available'] >= 32*(1<<30) and r['swap'] == 0 for r in resources)
    summary = dict(utc=time.time(), formal=2, gates=3, rows=rows, small_file_sha_checks=checked,
                   process_identities=len(identities), same_source_and_physical_layout=True,
                   resources=dict(samples=len(resources), rss_plus_ram_max=max(r['rss']+r['ram'] for r in resources),
                                  ram_max=max(r['ram'] for r in resources), available_min=min(r['available'] for r in resources),
                                  concurrent_max=max(len(r['active']) for r in resources), swap=0))
    save(REPORT/'summary.json', summary)
    table = '\n'.join(f"| {r['model']} | {r['baseline_cycles']:,} | {r['cycles']:,} | {r['cycles_saved_pct']:+.6f}% | {r['baseline_peak_walkers_whole']} → {r['peak_walkers_whole']} |" for r in rows)
    no_effect = all(r['cycles'] == r['baseline_cycles'] and r['peak_walkers_whole'] == 4 for r in rows)
    conclusion = ('两项周期均与各自基线精确相同；虽然配了16个walker，实际最多仍只有4个同时工作。保持两级MSHR各4时，上游未送来更多独立遍历，额外walker没有发挥作用。'
                  if no_effect else '结果见表；应结合实际walker峰值、上游等待及逐页时序解释，不能只凭配置数量推断可用并行度。')
    text = f'''# 仅扩大 walker 数量的消融实验

2/2完整层和3/3短窗已独立验收。只将walker从4改为16；L1/STLB MSHR各4、TLB容量、PTE并发槽/端口、页大小、物理布局与输入均不变。沿用已验收同输入基线，不重跑正式baseline。

| 模型 | 原基线周期 | walker16周期 | 周期减少 | 实际walker峰值 |
|---|---:|---:|---:|---:|
{table}

{conclusion}

峰值统计覆盖预热加测量，周期和收益仅算测量区。范围是各模型完整第5层、前1层连续预热，不是完整模型。此前同时扩大两级MSHR和walker的5.086%/7.492%收益是另一组配置，不能归因于单独增加walker。

验收：{checked}个小文件SHA、{len(identities)}个子进程身份；逐页分段守恒、原始指令/翻译计数和物理地址顺序一致。资源见[summary.json](summary.json)，全过程任务交换为0。远端释放及GitHub同步以各自回执为准。
'''
    (REPORT/'REPORT.md').write_text(text, encoding='utf8')
    with LOG.open('a', encoding='utf8') as f:
        f.write('\n'+time.strftime('%Y-%m-%d %H:%M:%S')+'：2/2正式＋3/3短窗完成并独立验收。'+conclusion+'\n\n'+table+'\n\n'+f'{checked}小文件SHA、{len(identities)}历史进程身份，资源样本{len(resources)}份；本地结果已保存，GitHub同步以publication回执为准。\n')
    print(json.dumps(summary), flush=True)

def mark_closed():
    c = read(REPORT/'closeout.json')
    assert c['root_absent'] and c['processes_absent']
    assert c['evidence_sha_checked'] == read(REPORT/'summary.json')['small_file_sha_checks']
    with LOG.open('a', encoding='utf8') as f:
        f.write(f"\n远端服务与实际身份已退出，独立核对本轮归档后仅释放本轮RAM目录{c['files']}个文件/{c['released_bytes']}字节；历史输入和32B任务未操作。本地收集助手完成本函数后退出，其退出另由现场核验。\n")

if __name__ == '__main__':
    main()
