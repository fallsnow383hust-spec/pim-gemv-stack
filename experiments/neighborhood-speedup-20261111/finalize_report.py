"""Append final measured evidence; retain the startup and interruption history."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/neighborhood-speedup-20261111'
result=json.loads((OUT/'RESULTS.json').read_text());assert result['accepted']
evidence=json.loads((OUT/'evidence/final.json').read_text());formal=evidence['json_files']['formal-result.json']
assert 'ActiveState=inactive' in evidence['services']['pim-neighborhood-speedup-formal-20261111-r1']
assert 'MainPID=0' in evidence['services']['pim-neighborhood-speedup-formal-20261111-r1']
b,n=result['rows'];reduction=result['cycle_reduction_fraction'];direction='减少' if reduction>=0 else '增加'
table_fields=[('测量周期','cycles'),('实际walker启动','walker_starts'),('逻辑PTE读取','logical_pte_reads'),('MMU cacheline事务','mmu_line_transactions'),('LLC的PTE miss','pte_llc_misses'),('总DRAM读请求（CPU＋PTE）','total_dram_read_requests'),('ROB头部translation周期','translation_head_cycles')]
table='\n'.join(f'|{label}|{b[key]:,}|{n[key]:,}|' for label,key in table_fields)
r=formal['resources'];peak=max(row['peak_rss'] for row in formal['cases'])
append=f'''

## 同日追加：最终完整配对通过

仅重试中断的neighborhood项后，baseline与neighborhood均完成原27,121,567条退休，测量8,094,371条/476,160条PIM；全部翻译/数据请求返回平衡、MMU资源归零，相同布局SHA和8/16资源通过。使用原validate_case再次独立复核两项，原baseline输出SHA保持不变。

**本次正式加速比为{result['speedup']:.9f}×，测量周期{direction}{abs(reduction)*100:.6f}%。** 分母仅为本次新baseline，结果范围为四级、原32B layer-001/warm1单ROI，不能外推全部层、全模型或五级配置。

|测量窗口指标|baseline|neighborhood|
|---|---:|---:|
{table}

neighborhood测量期扫描{n['neighborhood']['scanned']:,}项，更新{n['neighborhood']['updates']:,}项，其中叶层完成{n['neighborhood']['leaf_completions']:,}、非叶推进{n['neighborhood']['nonleaf_updates']:,}；各自读取自己的PTE。全程候选峰值{n['neighborhood_whole_run_peaks']['candidates_peak']}，与L1 MSHR8下至多7个其他候选的边界一致，不是额外的16项GPU buffer。

少启动walker、逻辑PTE数量、MMU line事务、LLC miss和DRAM读分别列出，不能互相替代。原基线已有活动walk同line合并；全部DRAM请求还包括CPU数据，不能当作单独PTE DRAM统计。queue-wait样本数随实际walker启动减少而变化，不将其均值直接当作所有原请求等待改善的证明；满walker周期也不等于CPU停顿。slot_stalls未独立实现采样，不用其0值推断没有反压。

同一开启版重试前后的0/10M/20M退休前缀，模拟周期和状态逐项一致。C++程序与模型/输入未改，修复仅涉及空间和控制器；首次磁盘保护中断仍保留，合计3次模拟器启动、2个有效配置结果、1次中断，没有重跑已通过baseline。

成功重试的资源采样{r['samples']:,}次，最低MemAvailable{r['minimum_mem_available']:,}字节、磁盘{r['minimum_disk_free']:,}字节、最大cgroup memory{r['maximum_cgroup_memory']:,}字节；两个有效case的RSS峰值{peak:,}字节。首次失败的31.91GiB磁盘低点单独保留，未混写成整次运行始终高于32GiB。重试完成后现场service inactive/MainPID0，无继续运行的本次simulator。

完整结果在reports/neighborhood-speedup-20261111/RESULTS.json、evidence/final.json及SHA256SUMS.txt；失败在formal-v1-closed.json。原型小gate、正式单ROI与历史合成结果保持独立。PIM数据供给等模型假设仍按本记录前文，未加入压缩、预取、Oracle或改变资源定义以追求正收益。
'''
log=ROOT/'docs/change-log/2026-11-11-neighborhood-speedup.md';text=log.read_text(encoding='utf8');assert '## 同日追加：最终完整配对通过' not in text;log.write_text(text+append,encoding='utf8')
index=ROOT/'CHANGELOG.md';text=index.read_text(encoding='utf8');heading,rest=text.split('\n## ',1);old,others=rest.split('\n## ',1);assert old.startswith('2026-11-11 — neighborhood-aware')
entry=f'''2026-11-11 — neighborhood-aware32B正式配对完成：{result['speedup']:.6f}×

当前8/16 MSHR、同程序/布局/原layer-001 warm1，baseline {b['cycles']:,}周期、开启版{n['cycles']:,}周期，周期{direction}{abs(reduction)*100:.4f}%。保留磁盘保护中断，仅重试失败项，2个有效配置结果通过；限定本单ROI。[结果、证据和边界](docs/change-log/2026-11-11-neighborhood-speedup.md)
'''
index.write_text(heading+'\n## '+entry+'\n## '+others,encoding='utf8')
print(json.dumps(dict(speedup=result['speedup'],baseline=b['cycles'],neighborhood=n['cycles'],cycle_change=direction+f'{abs(reduction)*100:.6f}%'),ensure_ascii=False,indent=2))
