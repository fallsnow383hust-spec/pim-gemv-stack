"""Publish only independently verified functional results and explicit live status."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[2]
REPORT=ROOT/'reports/stage539-full-model'
COLLECTED=REPORT/'collected-initial'


def main():
    j=json.loads((REPORT/'functional-verified.json').read_text());assert j['status']=='verified'
    f=COLLECTED/'functional';plan=json.loads((f/'functional-plan.json').read_text())
    timing_file=REPORT/'evidence/replay-validation.json'
    timing=json.loads(timing_file.read_text()) if timing_file.exists() else {'validated':[]}
    finished=timing.get('status')=='passed' and len(timing['validated'])==3
    measured=[r for r in j['counts'] if r['token']==1]
    lines=['# Stage539：完整模型权重地址工作集与真实混合trace对照','',
        f"截至2026-10-28本次快照：**32B/72B/405B的12项全投影地址序列实验完成并独立核验；1.7B完整模型full_pages时序对照已验收{len(timing['validated'])}/3项。两者不能合并成超大模型的性能结论。**",'',
        '用户指出之前单矩阵重复预热的工作集不代表真实模型。这一纠正成立：Stage537/538仍作为地址实现和测量方法校准保留，本报告不以它们代表全模型，也不把旧单矩阵baseline用于本轮收益。','',
        '## 这次访问了什么','',
        '| 模型配置 | 层数 | 不同GEMV权重矩阵 | 活跃投影权重GiB | 4KiB权重页数 | PIM指令/token |',
        '|---|---:|---:|---:|---:|---:|']
    for m in j['models']:
        lines.append(f"| {m['model']} | {m['layers']} | {m['matrices']} | {m['gib']:.3f} | {m['pages4k']:,} | {m['pim_per_token']:,} |")
    lines+=['',
        '每层依次访问Q、K、V、O、gate、up、down，最后lm_head；GQA的K/V维度按各模型KV head数计算。所有矩阵有互不重叠的虚拟地址，所有输出和归约块均执行。同一权重跨token使用同一地址。第一token从冷TLB开始，第二token接着执行，层间、矩阵间和token之间不清空TLB；仅重置统计计数。','',
        '**以上是全部稠密权重GEMV的地址工作集，不是实际RSS，也不等于任意短时间窗口内的活跃页数。** embedding查表、norm参数、attention/KV及普通CPU流量未放入结构化序列，未实际加载32B/72B/405B权重或执行数值推理。它保留了权重地址规模和访问顺序，仍不是完整decode时序模型。','',
        '矩阵按2MiB边界排列，中间留一个2MiB未访问间隔；五个输入向量缓冲区复用，QKV共享一个输入地址，gate/up共享一个输入地址。这个分配方式是公开的参考假设，不是测得的llama.cpp分配器布局。两种页策略、两种数学相同的A布局使用相同逻辑矩阵地址范围。','',
        '## 如何得到计数','',
        '按照y_new=y_old+xA，A[M=输入归约维,N=输出维]，128个输出一组、32个归约元素一步、四条32×32 PIM指令交错执行。行主序地址为base+2(iN+j)，列主序为base+2(jM+i)。每条指令覆盖整个32×32块和64B输入向量，按最小4KiB页去重，两种页策略都使用这个前端规则。','',
        '功能TLB用64项4路L1和1536项6路STLB，VPN模组数索引、组内LRU；页大小分别4KiB、2MiB，entry数不变。每次查找串行完成并立即填入缓存，整个模型连续回放两遍。模型越大不会在宿主机分配同比例的权重数组、PA表或大trace；程序只维护当前TLB标签和矩阵描述。','',
        '**这是串行功能性标签计数，没有walker并发、walk合并、PTE缓存/DRAM时序。STLB未命中不能直接叫作有时序模型的独立walk，更不能乘固定延迟得到加速比。2MiB一臂是模拟页策略，不是服务器THP/perf实测。**','',
        '独立Python实现使用页面集合去重、时间戳LRU，C++实现用顺序去重和MRU标签数组；对跨矩阵、跨token、超过STLB容量的输入逐条聚合比对。4项布局/页大小检查和2项元素完整覆盖检查通过。随后运行3模型×2布局×2页大小，共12个完整两token案例。','',
        '## 第二个完整token的结果','',
        '下表分母统一为1000条PIM指令；一条PIM指令可产生多个翻译请求，因此数值可以超过1000。**不能与Xeon每千条x86退休指令的MPKI直接横比。** 原始整数计数和第一token结果保存在functional-counts.csv。','',
        '| 模型 | A布局 | 页大小 | L1 tag miss/千条PIM | STLB tag miss/千条PIM | STLB未命中次数 |',
        '|---|---|---|---:|---:|---:|']
    for model in ('qwen32b','qwen72b','llama405b'):
        for layout in ('column','row'):
            for shift in (12,21):
                r=next(r for r in measured if (r['model'],r['layout'],r['page_shift'])==(model,layout,shift))
                lines.append(f"| {model} | {'列' if layout=='column' else '行'}主序 | {'4KiB' if shift==12 else '2MiB'} | {r['l1_mpki_pim']:.3f} | {r['stlb_mpki_pim']:.3f} | {r['stlb_misses']:,} |")
    lines+=['',
        '1. 在4KiB列主序下，第二token的STLB未命中分别约1578万、3558万、1.976亿；与第一token相同。虽然跨token权重地址复用，中间大量矩阵访问已经替换先前TLB条目，不能假定“做过一次预热就全部命中”。','2. 这个固定访问顺序下，4KiB行主序的STLB未命中约为列主序的15–16倍，而L1未命中不一定更多。访问步长和两级TLB各自的局部性都有影响，不能只凭总参数量推断未命中率。','3. 更大的页显著减少STLB未命中，但405B行主序仍有约239万次；这是当前地址布局和容量假设下的计数结果，不是性能损失或Oracle收益。','4. 本轮功能实验没有抽样，覆盖全部投影访问。因此它可以作为后续采样的全局地址/标签历史参考；带时序采样的精度仍需另外校准，尤其是关键路径收益。','',
        '## 真实混合trace时序对照','',
        '复用已有SmolLM2-1.7B完整24层、169次GEMV/token的真实CPU+PIM混合trace，1个decode预热+1个decode测量。新跑baseline、PIM L1 Oracle、PIM STLB Oracle，整个trace104,077,657条指令，测量窗口50,839,817条退休指令和1,671,168条PIM指令。当前状态见CHECKPOINT.json。','',
        '使用Stage537已验收的full_pages二进制、同一旧物理布局、同一MMU参数，保留CPU普通请求、早期翻译、同页复用、在途walk合并、有限计算和128B返回黑盒。与Stage536相比完整覆盖所有访问页面；旧matrix_base_vector结果不能充当新baseline。各Oracle使用自己的完整预热过程，同一token边界排空在途请求但保留TLB/缓存/PWC。不是8+8、不是稳态窗口。','',
        ('三个case均已通过服务器和本地独立验收，指令/请求/返回守恒、同布局与Oracle配置差异检查通过。全部进程已退出，详细状态见CHECKPOINT.json。' if finished else
         '逐项验收核对地址模式、指令/请求/返回守恒、同布局与Oracle配置差异。尚未完成的case不填入结果；baseline验收之前不计算加速比。服务器控制器自动接续，当前状态见CHECKPOINT.json。'),'',
        '## 证据、版本与资源','',
        f"- 功能回放二进制SHA256：`{plan['binary_sha256']}`。",
        f"- 功能回放C++源码SHA256：`{plan['source_sha256']}`。",
        '- 时序回放冻结二进制SHA256：`97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739`。',
        '- 时序布局内容身份：`29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`。',
        f"- 最近证据包SHA256：`{j['archive_sha256']}`；{j['files']}个小文件逐一核验通过，原始计数重新汇总一致。初次145文件包与后续包有共享文件，不相加作为唯一文件数量。",
        '- 功能case单项宿主耗时2.68–65.79秒；只维护TLB标签和算地址，没有模型加载、乘加或逐周期推进，不能当推理耗时。',
        '- 本轮没有重跑或改写历史正式数据，没有下载权重、复制大trace、重新hash旧GGUF/trace。',
        '- 完整模型时序回放CPU2/6最多2项；功能序列CPU8/10最多2项，已结束。守卫覆盖并行总RSS<8GiB、MemAvailable≥32GiB、磁盘≥115GiB、零swap、新目录<512MiB。时序每case上限12小时，功能序列3小时；不是小算子180秒超时。',
        '- 21:40:16北京时间快照：时序两个case仍存活且CPU时间推进，系统可用内存约35.0GiB、磁盘约118.7GiB；本轮新增约5.8MiB。这些是快照，不是资源预留或完成声明。','',
        '源码与执行入口见../../experiments/stage539-full-model/README.md。固定模型配置来源、每张矩阵地址、逐矩阵/逐token计数、测试、配置和快照保存在evidence/；历史导出保留在collected-initial/及后续独立目录，最终导出在collected-final/，归档不上传GitHub。']
    if timing['validated']:
        lines+=['','## 新完成的时序case','',
            '| case | 测量周期 | 退休指令 | PIM指令 | PIM翻译请求 | speedup |',
            '|---|---:|---:|---:|---:|---:|']
        for x in timing['validated']:
            speed=f"{x['speedup']:.6f}" if 'speedup' in x else '等待本轮baseline'
            lines.append(f"| {x['mode']} | {x['cycles']:,} | {x['retired']:,} | {x['pim_instructions']:,} | {x['pim_translation_requests']:,} | {speed} |")
        lines+=['','Oracle的自然tag miss和有效miss分别记录。Oracle模式下的自然标签状态不能直接替代baseline的miss统计。原始结果及本地独立复核见evidence/baseline/、evidence/pim_l1/、evidence/pim_stlb/和evidence/replay-validation.json。']
        base=next((x for x in timing['validated'] if x['mode']=='baseline'),None)
        l1=next((x for x in timing['validated'] if x['mode']=='pim_l1'),None)
        if base and l1:
            lines+=['',f"本轮L1 Oracle周期减少=1−{l1['cycles']}/{base['cycles']}={100*l1['cycle_reduction']:.4f}%；加速比={base['cycles']}/{l1['cycles']}={l1['speedup']:.6f}。因退休指令相同，IPC从{base['ipc']:.6f}变为{l1['ipc']:.6f}，IPC比值相同。",
                f"baseline的PIM自然L1 miss MPKI={base['pim_l1_tag_misses_mpki']:.3f}，自然STLB miss MPKI={base['pim_stlb_tag_misses_mpki']:.3f}，分母是该ROI全部退休指令。独立PIM walk {base['independent_pim_walks']:,}次，平均{base['mean_pim_walk_cycles']:.3f}周期；合并等待总计{base['merged_pim_waiters']:,}次，其中walk路径合并{base['merged_pim_walk_path']:,}次。合并等待不是额外独立walk，平均walk时长也不能直接当CPU停顿时间。",
                '这是一组完整1.7B、1+1窗口的匹配因果对照，不证明32B/72B/405B具有相同收益，也不证明长期稳态结果。']
        stlb=next((x for x in timing['validated'] if x['mode']=='pim_stlb'),None)
        if base and stlb:
            lines+=['',f"STLB Oracle周期减少=1−{stlb['cycles']}/{base['cycles']}={100*stlb['cycle_reduction']:.4f}%；加速比={stlb['speedup']:.6f}，IPC={stlb['ipc']:.6f}。只强制PIM翻译命中，CPU普通请求仍使用原机制；收益分母是整个decode测量窗口。L1和STLB两种干预的收益不能相加。",
                '', '| case | L1自然 / 有效miss MPKI | STLB自然 / 有效miss MPKI | 独立PIM walk | 全部合并等待 / walk路径合并 |',
                '|---|---:|---:|---:|---:|']
            for x in timing['validated']:
                lines.append(f"| {x['mode']} | {x['pim_l1_tag_misses_mpki']:.3f} / {x['pim_l1_effective_misses_mpki']:.3f} | {x['pim_stlb_tag_misses_mpki']:.3f} / {x['pim_stlb_effective_misses_mpki']:.3f} | {x['independent_pim_walks']:,} | {x['merged_pim_waiters']:,} / {x['merged_pim_walk_path']:,} |")
            lines+=['','STLB Oracle中的自然tag miss较大不表示有效miss变多；有效STLB miss与独立PIM walk均为零。普通L1查找与共享资源等待仍存在。两种Oracle下的自然标签状态均不能代替baseline状态，也不能将合并等待次数当作独立页表遍历次数。']
    if finished:
        live=json.loads((REPORT/'evidence/process-groups-final.json').read_text())
        audit=json.loads((REPORT/'evidence/resource-audit-final.json').read_text())
        lines+=['','## 最终验收与资源','',
            '12项功能回放、3项真实混合trace时序回放全部通过。STLB回放在北京时间22:51:31结束；服务器原始验收与本地复核的全部指标一致，仅源文件系统可访问性说明不同，两个验收文件分别保留。未重跑实验或改变冻结二进制。',
            f"最终现场检查时间{live['time']}，核验{len(live['checked_process_groups'])}个任务进程组无残留成员；磁盘空闲{live['disk_free']/2**30:.3f}GiB、MemAvailable {live['MemAvailable']/2**30:.3f}GiB，本轮新增{live['new_storage_bytes']/2**20:.3f}MiB。",
            f"独立复核{audit['total_samples']:,}条资源样本：MemAvailable最低{audit['min_mem_available']/2**30:.3f}GiB、磁盘最低{audit['min_disk_free']/2**30:.3f}GiB、守卫记录的combined RSS峰值{audit['max_sampled_combined_rss']/2**30:.3f}GiB、进程swap始终0。该RSS是守卫采样值，不是连续的全服务器内存审计。",
            '最终源trace size/mtime/device/inode未变，原采集SHA复用；未重新hash大输入。结束的独立控制器状态仍保留processes_complete_pending_validation历史文字，最终验收以replay-validation-server-final.json与本地replay-validation.json为准。']
    (REPORT/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
    evidence=REPORT/'evidence';evidence.mkdir(exist_ok=True)
    for n in ('functional-plan.json','functional-test-results.json','functional-results.json'):
        shutil.copy2(f/n,evidence/n)
    for model in ('qwen32b','qwen72b','llama405b'):
        shutil.copy2(f/(model+'-contract.json'),evidence/(model+'-contract.json'))
    (evidence/'raw-counts').mkdir(exist_ok=True)
    for p in (f/'results').glob('*.jsonl'):shutil.copy2(p,evidence/'raw-counts'/p.name)
    for n in ('LIVE-SNAPSHOT.json','replay-plan.json','source-layout-identity.json','source-capture-validation.json','source-trace.sha256'):
        shutil.copy2(COLLECTED/n,evidence/n)
    (evidence/'configs').mkdir(exist_ok=True)
    for mode in ('baseline','pim_l1'):
        shutil.copy2(COLLECTED/'replays'/mode/'config.json',evidence/'configs'/(mode+'.json'))
    files={str(p.relative_to(evidence)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
           for p in evidence.rglob('*') if p.is_file() and p.name!='SHA256.json'}
    (evidence/'SHA256.json').write_text(json.dumps(files,indent=2)+'\n')


if __name__=='__main__':main()
