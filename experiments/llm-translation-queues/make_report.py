"""Render the complete measured report after all fourteen cases are accepted."""
from client import REPORT,read
from audit import MODES
def main():
 summary=read(REPORT/'summary.json');assert summary['formal_accepted']==14
 by={(r['model'],r['mode']):r for r in summary['rows']}
 names={'base':'原基线','l16':'L1 MSHR 16','s16':'再加 STLB MSHR 16','w16':'再加 walker 16','mem16':'再加 PTE 事务槽 16','io4':'再加 PTE发射/回填端口各4','pte4':'再将 PIM PTE 返回理想化为4周期'}
 text=['# 完整第5层：翻译排队与并行度诊断','',
 '14/14完整层与8/8短窗口检查完成。TLB容量始终为L1 64项、STLB 1536项；改变的是未完成请求槽、walker和相关端口。两模型都沿用各自原Stage541输入、前一层连续预热、4KiB、原物理布局、两组PIM和96周期计算。', '',
 '**结论：不能把此前L1 MSHR单独扩容的有限收益解释成没有并行性问题。STLB槽位单独扩容只是移动排队位置；配合增加walker，才显著降低本层周期。页表读取并发槽还有次一级收益，发射/回填端口的额外收益较小。**','',
 '| 累积配置 | 1.7B周期 | 较基线省周期 | 7B周期 | 较基线省周期 |','|---|---:|---:|---:|---:|']
 for mode in MODES:
  a,b=(by[m,mode] for m in ('smollm17','qwen7b'))
  text.append(f"| {names[mode]} | {a['cycles']:,} | {a['save_vs_base_pct']:+.6f}% | {b['cycles']:,} | {b['save_vs_base_pct']:+.6f}% |")
 text+=['','每行累积前面的变化，不能把walker那一行当作只在原基线上单独改变walker。省周期为1−新周期/基线周期；加速比另为基线/新周期。末行是诊断Oracle：移除PIM页表的真实缓存/内存事务并固定4周期返回，不是可实现硬件，也不只是把DRAM本身变快。CPU页表访问仍正常。',
 '1.7B各配置独立PIM遍历均为32,772次；7B为113,892–113,894次，原基线113,893次。页表遍历量基本不变，性能变化主要体现在这些翻译如何重叠与等待，而非大幅减少必须做的遍历。宿主多核只用于并行多个独立实验，模拟核心数保持不变。','',
 '## 排队转移与整层收益','']
 for model in ('smollm17','qwen7b'):
  a,b,c,d,e,f,g=(by[model,k] for k in MODES)
  assert b['cycles']==c['cycles']
  stage=lambda r,k:r['critical_stage_avg'][k]
  text.append(f"- {model}：L1扩容后，选定最后完成页平均STLB槽位等待{stage(b,'stlb_mshr_wait'):.3f}周期；扩大STLB后变为PTW准入{stage(c,'ptw_admission_wait'):.3f}＋walker排队{stage(c,'walker_wait'):.3f}周期，整层周期精确不变。再扩大walker，相对前一步减少{c['cycles']-d['cycles']:,}周期（{(1-d['cycles']/c['cycles'])*100:.4f}%）。PTE事务槽4→16再减少{d['cycles']-e['cycles']:,}周期，两个端口1→4再减少{e['cycles']-f['cycles']:,}周期。理想PTE返回相对io4减少{f['cycles']-g['cycles']:,}周期。")
 text+=['',
 '原基线的STLB容量等待、PTW准入/排队均为0，原因是上游L1只有4个miss槽位；不能把“请求还没走到下游排队”理解成下游资源无限。有限资源耦合时，增加排队位置不会增加实际处理能力。此处逐项对照已经验证STLB排队搬迁与walker扩容的程序周期效果。','',
 '大部分最后完成页走STLB命中路径，也可能在拿到L1 miss槽位之前等待；自身不走walk不代表不受其他walk占位影响。改善walker会改变共享资源的释放时机。本轮给出完整干预与最后页时序，尚未输出每个等待者对应每个占位者的完整因果图，不将等待之和当作全局损失。','',
 '## 每条PIM指令最后完成页的时间分解','',
 '单位为模拟周期，表中是逐指令平均值。沿用原统计的确定性平局选择，全部并列最后页另存observer.json的tied_all；不能把所选页叫作唯一关键页。接收前＋14个MMU状态＋返回递送严格等于地址就绪到该页完成，每次完整展开请求均在运行时校验。','',
 '| 模型/配置 | 提交前 | L1槽位排队 | STLB槽位排队 | PTW准入 | 等walker | PTE发出前 | 等PTE返回 | 其余 | 合计 |','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
 keys=['before_submit','l1_mshr_wait','stlb_mshr_wait','ptw_admission_wait','walker_wait','pte_issue_wait','pte_pending']
 for model in ('smollm17','qwen7b'):
  for mode in MODES:
   r=by[model,mode];v=r['critical_stage_avg'];nums=[v[k] for k in keys];total=sum(v.values());other=total-sum(nums)
   text.append('| '+model+'/'+mode+' | '+' | '.join(f'{x:.3f}' for x in nums+[other,total])+' |')
 text+=['',
 '其余包含TLB/PWC查找、对应端口等待、TLB回填和响应递送。PTE发出前包括事务槽位与端口等待；PTE已发出后的等待含缓存/互连/DRAM内部排队及服务，不是纯DRAM延迟。各行最后完成页身份可能随配置改变，不能用某一平均时延差直接推出收益；应看上方真实整层周期。walker增多后，一些PTE请求自身可能更慢，但不同请求重叠更多、程序仍更快。','',
 '## 对程序阻塞的交叉核对','',
 '| 模型/配置 | PIM位于ROB头且翻译未完成的周期 | 最后页走L1/STLB/walk次数 |','|---|---:|---|']
 for model in ('smollm17','qwen7b'):
  for mode in ('base','l16','s16','w16','mem16','io4','pte4'):
   r=by[model,mode];p=r['critical_path_counts']
   text.append(f"| {model}/{mode} | {r['rob_head_translation_cycles'][1]:,} | {p['l1']:,} / {p['stlb']:,} / {p['walk']:,} |")
 text+=['',
 'ROB头等待也是观测口径，可能与其他执行条件重叠；严格程序收益仍以同布局的完整层周期为准。没有证明翻译是整个模型最大耗时，也未把本层结果外推到完整模型、32B或科学负载。未测试更多walker数量，16不是最优容量的证明；面积、功耗、时钟代价未建模。PTW队列4、STLB查询端口1、walker启动端口1、每周期一次MSHR分配仍保持，不能称本轮已消除所有并行性限制。','',
 '## 验收与复现','',
 '- 观察代码只接真实状态转换与退休事件，不额外查询、填充或调整调度。8项短窗中stock和观察版base完整output.json相同；两个完整base的measurement全对象与总周期精确复现历史。',
 '- 全部case使用同一组已验收输入回执；只hash本次RAM副本和新小证据，不重扫历史trace/GGUF。每个模型所有配置的PIM物理地址顺序一致。每页分段守恒、原始计数与布局通过，全部并列页保留聚合，前256条指令样例在raw内。',
 '- 首次构建因-Werror格式警告退出，未上传输入或运行case；失败日志、初始manifest和修复说明保留。后续v2构建及正式case没有因此重跑。',
 '- 输入来源、版本、参数、资源约束见[方案](PLAN.md)；所有数值见[summary.json](summary.json)；独立验收见[final-audit.json](final-audit.json)；完整操作记录见[日志](../../docs/change-log/2026-11-04-llm-translation-queues.md)。']
 resource=summary['resources']
 text+=['',f"资源：{resource['samples']:,}份采样，最高{resource['concurrent_max']}路，RSS＋本轮RAM峰值{resource['rss_plus_ram_max']/(1<<30):.4f}GiB，RAM峰值{resource['ram_max']/(1<<20):.2f}MiB，主机可用内存最低{resource['available_min']/(1<<30):.3f}GiB，任务交换全程0。最终身份和RAM收尾见closeout.json；GitHub是否已同步以publication.json及最终回执为准。",'']
 (REPORT/'REPORT.md').write_text('\n'.join(text),encoding='utf8')
 print('Wrote complete report')
if __name__=='__main__':main()
