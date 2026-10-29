"""Audit existing small functional outputs; never execute a simulation.

Keep unavailable timed metrics null instead of inferring them from tag misses.
"""
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / 'reports/stage539-full-model'
EVIDENCE = REPORT / 'evidence'
COUNT_KEYS = ('pim_instructions', 'requests', 'matrix_requests',
              'vector_requests', 'l1_misses', 'stlb_misses')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    manifest = json.loads((EVIDENCE / 'SHA256.json').read_text(encoding='utf-8'))
    result_path = EVIDENCE / 'functional-results.json'
    assert digest(result_path) == manifest[result_path.name]
    results = json.loads(result_path.read_text(encoding='utf-8'))
    assert results['status'] == 'passed' and len(results['results']) == 12
    csv_path = REPORT / 'functional-counts.csv'
    with csv_path.open(encoding='utf-8', newline='') as stream:
        prior = list(csv.DictReader(stream))
    assert len(prior) == 24
    prior_by_key = {(r['model'], r['layout'], int(r['page_shift']), int(r['token'])): r for r in prior}
    assert len(prior_by_key) == 24
    source_hashes, rows = {}, []
    expected = {(m, l, s) for m in ('qwen32b', 'qwen72b', 'llama405b')
                for l in ('column', 'row') for s in (12, 21)}
    assert {(r['model'], r['layout'], r['page_shift']) for r in results['results']} == expected
    for case in results['results']:
        path = EVIDENCE / 'raw-counts' / (case['name'] + '.jsonl')
        key = path.relative_to(EVIDENCE).as_posix()
        source_hashes[key] = digest(path)
        assert source_hashes[key] == case['counts_sha256'] == manifest[key]
        contract_path = EVIDENCE / (case['model'] + '-contract.json')
        assert digest(contract_path) == manifest[contract_path.name]
        contract = json.loads(contract_path.read_text(encoding='utf-8'))
        raw = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        assert len(raw) == 2 * len(contract['matrices'])
        for token in (0, 1):
            selected = [r for r in raw if r['token'] == token]
            assert [(r['matrix'], r['layer']) for r in selected] == [
                (m['name'], m['layer']) for m in contract['matrices']]
            total = {k: sum(r[k] for r in selected) for k in COUNT_KEYS}
            old = prior_by_key[(case['model'], case['layout'], case['page_shift'], token)]
            assert all(total[k] == int(old[k]) == case['totals'][token][k] for k in COUNT_KEYS)
            assert total['pim_instructions'] == contract['pim_instructions_per_token']
            assert total['requests'] == total['matrix_requests'] + total['vector_requests']
            assert 0 <= total['stlb_misses'] <= total['l1_misses'] <= total['requests']
            l1 = 1000 * total['l1_misses'] / total['pim_instructions']
            stlb = 1000 * total['stlb_misses'] / total['pim_instructions']
            assert math.isclose(l1, float(old['l1_mpki_pim']), rel_tol=1e-12)
            assert math.isclose(stlb, float(old['stlb_mpki_pim']), rel_tol=1e-12)
            if token != 1:
                continue
            rows.append(dict(model=case['model'], layout=case['layout'], page_bytes=1 << case['page_shift'],
                token=token, counts=total, l1_tag_misses_per_1000_pim=l1,
                stlb_tag_misses_per_1000_pim=stlb,
                l1_miss_fraction_all_translation_requests=total['l1_misses']/total['requests'],
                stlb_miss_fraction_stlb_lookups=total['stlb_misses']/total['l1_misses'],
                cpu_retired_instructions=None, timed_l1_miss_mpki=None, timed_stlb_miss_mpki=None,
                independent_ptw_count=None, merged_walk_waiters=None, mean_ptw_latency_cycles=None,
                ptw_latency_percentiles=None, walker_active_cycles=None, pte_cache_service_counts=None,
                baseline_cycles=None, l1_oracle_cycles=None, stlb_oracle_cycles=None,
                oracle_speedup=None, decode_ipc=None,
                missing_reason='No cycle progression, in-flight requests, page walker or PTE/cache model in functional replay.'))
    order = {'qwen32b': 0, 'qwen72b': 1, 'llama405b': 2}
    rows.sort(key=lambda r: (order[r['model']], r['page_bytes'], r['layout']))
    audit = dict(schema='stage539-functional-microarch-metric-audit-v1', date='2026-10-29',
        status='functional_counts_verified_timed_large_model_evaluation_incomplete',
        simulation_executed=False, raw_cases_verified=12, token_aggregates_verified=24,
        denominator='1000 PIM tile instructions, excluding CPU instructions; not Xeon retired-x86 MPKI',
        full_history='All configured dense weight GEMVs and layers; two consecutive full tokens; tags retained.',
        exclusions=['attention/KV/CPU traffic', 'real numeric inference', 'timed PTW', 'large-model Oracle performance'],
        source_summary_sha256=digest(result_path), source_csv_sha256=digest(csv_path),
        functional_source_sha256=digest(ROOT/'experiments/stage539-full-model/tlb_stream.cc'),
        raw_source_sha256=source_hashes, rows=rows)
    (REPORT/'microarch-metrics.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    names = {'qwen32b': 'Qwen2.5-32B', 'qwen72b': 'Qwen2.5-72B', 'llama405b': 'Llama3.1-405B'}
    lines = ['# Stage539超大模型微架构指标：已有结果与缺项', '',
        '日期：2026-10-29。用户要求查看MPKI、Oracle与PTW延迟。本表重新聚合既有小型原始结果，不新增或重跑实验。', '',
        '**现阶段只有串行功能TLB的标签计数；32B/72B/405B的有时序Oracle和PTW延迟尚未实现、尚未运行。此前15项通过仅指12项功能回放与3项1.7B时序回放，不能理解为超大模型微架构评估完成。**', '',
        '## 已有MPKI及其分母', '',
        '`标签miss/千条PIM = 1000 × 第二个完整token的标签miss次数 / 该token的PIM指令数`。保留上一token、所有矩阵与层的TLB历史。', '',
        '分母仅为PIM指令，包含权重和向量翻译请求的miss。不是每千条x86指令，也不是完整decode全部退休指令。一条PIM指令可覆盖32个矩阵页面及1个向量页面，因此值可以超过1000；串行立即填充还使其不同于有时序模拟中的miss/合并计数。', '',
        '| 模型 | A布局 | 页大小 | L1标签miss/千条PIM | STLB标签miss/千条PIM |',
        '|---|---|---|---:|---:|']
    for r in rows:
        lines.append(f"| {names[r['model']]} | {'列主序' if r['layout']=='column' else '行主序'} | {'4KiB' if r['page_bytes']==4096 else '2MiB'} | {r['l1_tag_misses_per_1000_pim']:.3f} | {r['stlb_tag_misses_per_1000_pim']:.3f} |")
    lines += ['', '## 尚不存在的结果', '',
        '| 指标 | 32B/72B/405B状态 | 原因 |', '|---|---|---|',
        '| 有时序L1/STLB MPKI与独立walk | 未测 | 功能程序没有在途请求与合并，不能将标签miss当作独立walk |',
        '| Baseline、L1/STLB Oracle周期与加速比 | 未测 | 功能程序没有时钟、队列和计算/返回资源时序 |',
        '| PTW平均延迟、分位数、walker活跃周期 | 未测 | 没有walk发起/完成时间、排队或walker资源 |',
        '| PTE在L1D/L2/LLC/DRAM的服务分布 | 未测 | 没有PTE物理地址、共享缓存和内存服务过程 |',
        '| 完整decode IPC及周期 | 未测 | 缺少完整CPU、attention/KV流及其依赖 |', '',
        '上述缺项在microarch-metrics.json中为null，绝非零延迟、零miss或零收益。STLB miss乘固定63.25周期或套用1.7B的7.14%收益均无效。', '',
        '## 源码核查与接入时序模型所需工作', '',
        '`tlb_stream.cc`的Hierarchy::access在STLB miss后直接fill，没有周期推进；它不是完整时序模拟器。现有Stage537参数化入口只接受单矩阵，先展开vm_pages，并限制每遍不超过100万条模板指令；直接修改模型名字或层数不能得到超大模型时序结果。', '',
        '1. 将全模型矩阵清单接入同一个有时序指令源，连续保留矩阵地址、跨层依赖、TLB/PWC/PTE缓存和在途请求；不能重复模拟一张矩阵后乘层数。',
        '2. 将VA/PA与页表描述改为经等价性验证的分段或公式表示，避免为405B的约1.97亿个4KiB权重页在宿主机逐项展开；明确目标机物理容量。保留每次真实PTE访问的地址和缓存事件。',
        '3. 对相同布局/页大小/输入分别运行匹配baseline与L1/STLB Oracle；计算独立walk的完成减发起时间，单独统计排队、合并等待及PTE服务层级。',
        '4. 先验证小规模完整地址源与现有时序模型等价，再校准连续采样对Oracle差值的误差。Stage538已显示边界偏差会掩盖小收益；仅有全模型TLB标签历史还不能作为完整微架构检查点。', '',
        '只接入权重GEMV时，所得周期只能归属全模型GEMV组件；完整decode还需要CPU和attention/KV流。上述为尚待实现的工作，不是已经启动的新实验；本次没有扩展资源额度或恢复任何监测。', '',
        '## 数据核验', '',
        '12份raw-counts逐文件核对既有SHA清单与服务器结果SHA；24组逐token计数与旧CSV及合同完全一致。矩阵顺序、指令数量和请求守恒通过。新表只发布第二token的12行；原始文件、旧结果和失败证据未变。', '',
        f"- 原功能结果SHA256：`{audit['source_summary_sha256']}`。",
        f"- 原功能CSV SHA256：`{audit['source_csv_sha256']}`。",
        f"- 功能程序SHA256：`{audit['functional_source_sha256']}`。", '',
        '复算：`python experiments/stage539-full-model/export_microarch_metrics.py`。详见[microarch-metrics.json](microarch-metrics.json)、[原始逐token计数](functional-counts.csv)、[Stage539报告](REPORT.md)。']
    (REPORT/'MICROARCH_METRICS.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(json.dumps(dict(status=audit['status'], raw_cases=12, token_aggregates=24,
        published_rows=len(rows), oracle_and_ptw_metrics='null: not modeled or measured'), ensure_ascii=False))


if __name__ == '__main__':
    main()
