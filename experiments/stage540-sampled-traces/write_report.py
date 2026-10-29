"""Publish small, independently validated evidence; exclude all trace archives."""
from collections import Counter
import datetime
import hashlib
import json
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
ROOT=REPO/'reports/stage540-sampled-traces'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    v=json.loads((ROOT/'replay-validation.json').read_text())
    rows=v['validated'];failure=v['failed']
    models=('smollm17','qwen7b');cases=('baseline','pim_l1','pim_stlb','pc_role_stride')
    expected={(m,c) for m in models for c in cases}
    actual={(r['model'],r['case']) for r in rows if r['sample']=='front_q'}
    status='eight_front_window_cases_validated' if actual==expected and not failure else 'partial'
    assert status=='eight_front_window_cases_validated','final export requires all eight cases; keep the current checkpoint'
    audit=json.loads((ROOT/'process-audit-final.json').read_text())
    assert audit['status']=='passed' and len(audit['processes'])==8,'post-run identity audit incomplete'
    assert all(r['sample']=='front_q' for r in rows),'report scope must be updated for additional windows'
    evidence=ROOT/'evidence';evidence.mkdir(exist_ok=True)
    for r in rows:
        directory=ROOT/'runs'/r['directory'];dest=evidence/r['directory'];dest.mkdir(exist_ok=True)
        for name in ('request.json','source.json','response.json','transport-status.json','transport.log'):
            source=directory/name
            assert source.stat().st_size<=4*1024**2
            target=dest/name
            if target.exists():assert target.read_bytes()==source.read_bytes(),'do not overwrite changed evidence'
            else:shutil.copy2(source,target)
    now=datetime.datetime.now().astimezone().isoformat()
    checkpoint=dict(schema='stage540-local-checkpoint-v1',time=now,status=status,
                    completed=['8 candidate windows independently validated','8 mixed-v12 replay inputs',
                               '7B full-capture VA inventory',f'{len(rows)} front-window timing cases validated'],
                    running=[],not_started=['remaining six windows timing','warmup convergence and full-prefix calibration',
                                            'representative window weights','32B/72B/405B real trace capture','Virtuoso PIM adapter'],
                    formal_whole_model_sampling_accepted=False,source_models=['SmolLM2-1.7B','Qwen2.5-7B'],
                    limits=dict(server_persistent_storage_bytes=0,per_replay_seconds=180,rss_gib=8,
                                address_space_gib=12,available_memory_gib=32,swap_bytes=0,concurrent_replays=1),
                    failed=failure,do_not_restart=['Stage536','Stage539','completed Stage540 cases'],
                    binary_sha256='97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739')
    (ROOT/'CHECKPOINT.json').write_text(json.dumps(checkpoint,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    labels={'smollm17':'SmolLM2-1.7B','qwen7b':'Qwen2.5-7B'}
    lines=['# Stage540：PIM 混合指令采样与首轮时序验收','',
      f'更新时间：{now}。已完成 {len(rows)}/8 个前部窗口时序 case；状态 `{status}`。','',
      '本轮回应用户要求：采样获取保留 PIM 新指令的 trace，送入模拟器分析翻译和预取。完成的是采样链路及两个可核查模型的短窗口时序对照。没有取得 32B/72B/405B 的真实全模型 trace，也没有完成代表性采样或预热收敛校准。','',
      '## 仓库核查与纠正','',
      'ChampSim 的 PIM 扩展确实已经实现，本轮直接使用既有 Stage537 `pim_ooo`，没有重新实现 PIM 后端。此前把 CPU 原生入口与 PIM 入口的区别变成让用户重新选择路线，不符合本项目已有目标。','',
      '另一窗口《TRAIL_MICRO26》2026-10-18 10:38 的 Virtuoso PIM 讨论，最后明确写“当前已做的是可行性核验，代码尚未修改”。现场核查的 `Virtuoso-cpu-prefetch` 已实现 CPU/TLB 预取、BF16 CPU trace 和 CPU Oracle；PIM reader、多地址分组和完成反馈当时属于建议移植项。其 ROI 钩子名称不是 PIM ISA 时序支持的证据。本轮没有改动这些仓库或其中的运行任务。','',
      '## 从什么数据取得样本','',
      '| 来源模型 | 原捕获范围 | 原动态指令 | 全局 4KiB 页清单 | 每模型候选窗口 |','|---|---|---:|---:|---|',
      '| SmolLM2-1.7B | 完整24层、1+1 decode | 104,077,657 | 861,008 | 前/中/后层Q、lm_head |',
      '| Qwen2.5-7B | 完整28层、1+1 decode | 259,831,602 | 3,460,895 | 前/中/后层Q、lm_head |','',
      'BF16、F32 KV、context256、单应用线程，沿用 Stage536 保留的逐指令 CPU/PIM 捕获；没有重新执行模型或下载模型。两份采样归档分别 96,139,564 与 89,772,757 字节，仅保存在 Windows。每份恰好 5,000,004 条候选指令：4 ×（1,000,000 预热 + 250,000 测量 + 1 前瞻）。','',
      '独立校验了完整采样归档 SHA256、gzip CRC/EOF、源文件 size/mtime/inode/device、sidecar SHA、每条 CPU 索引、PIM slot/shape/GPR 地址、依赖和精确访存范围。规范化保留原 PC、VA、absolute seq 和访问方向/宽度，只有 replay event_seq 与寄存器编号按既有规则转换；每条 PIM 仍退休一次。八个窗口末条测量指令均非 taken branch，前瞻记录不计入退休，内部 taken branch 的下一条 PC 保留。','',
      '1.7B 使用原全模型物理布局，SHA `29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`。7B 扫描了全部原 CPU/PC 访问，并合并所有 394 次 GEMV 调用的完整矩阵/向量/输出范围；使用同一全局清单建立新物理布局，不把每个样本重新映射为一个小矩阵。7B 的所有配对布局 SHA 必须一致。','',
      '**完整地址清单只保证地址归属与物理布局，并不等于完整执行历史。** 当前每窗只有100万条连续前置指令；还没有证明这足以恢复完整 TLB/PWC/PTE cache/预测器状态。窗口前后 drain 与完整执行也可能不同。因此这里所有数字均为窗口诊断，不是稳态或全模型估计。','',
      '## 同窗口时序结果','',
      '只对两个模型的前部 Q 锚点窗口执行时序对照。窗口会继续包含随后实际执行的 CPU/PIM 操作，不等于“只测一个Q算子”。每项测量退休250,000条；1.7B含12,288条PIM，7B含16,128条PIM。','',
      '| 模型 | 对照 | 测量周期 | 周期减少 | 加速比 | IPC |','|---|---|---:|---:|---:|---:|']
    for model in models:
        for case in cases:
            r=next((x for x in rows if x['model']==model and x['case']==case),None)
            if r:lines.append(f"| {labels[model]} | {case} | {r['cycles']:,} | {100*r['cycle_reduction']:+.4f}% | {r['speedup']:.6f}× | {r['ipc']:.6f} |")
    lines+=['','计算：周期减少 = 1 − C_case/C_baseline；加速比 = C_baseline/C_case；IPC = 250,000/C_case。每个模型只使用自己的同一窗口、trace、布局和配置 baseline，不与 Stage539 全token或另一个模型相除。','',
      '## 翻译与页表遍历','',
      '下表 PIM MPKI 分母均为该窗口250,000条退休CPU+PIM架构指令。不是每千条PIM，不是每千次访存，也不同于真实Xeon退休load/store PMU事件口径。一条PIM可以需要多页翻译，MPKI可以超过1000。','',
      '| 模型 | 对照 | L1 tag / effective MPKI | STLB tag / effective MPKI | 独立PIM walk | 平均walk周期 | 合并等待 |','|---|---|---:|---:|---:|---:|---:|']
    for model in models:
        for case in cases:
            r=next((x for x in rows if x['model']==model and x['case']==case),None)
            if not r:continue
            latency='—' if r['mean_pim_walk_cycles'] is None else f"{r['mean_pim_walk_cycles']:.3f}"
            lines.append(f"| {labels[model]} | {case} | {r['pim_l1_tag_misses_mpki']:.3f} / {r['pim_l1_effective_misses_mpki']:.3f} | {r['pim_stlb_tag_misses_mpki']:.3f} / {r['pim_stlb_effective_misses_mpki']:.3f} | {r['independent_pim_walks']:,} | {latency} | {r['merged_pim_waiters']:,} |")
    lines+=['','L1/STLB tag miss来自该次执行中实际检查的标签，effective miss是Oracle处理后的有效未命中。Oracle改变填充与时序后，tag miss不必降低，不能把Oracle中的tag miss解释为baseline反事实miss。Oracle无独立PIM walk时平均延迟为null，表中用“—”，不能记成0周期walk。平均walk周期=独立walk周期总和/独立完成walk数；合并等待不重复算独立walk。','',
      'PTE命中位置按原始 owner 分别保存为 `pte_references` 和合并后的 `pte_transactions`，不能混为同一计数。原始结果还保留队列、关键子请求、PTE层级与CPU/PIM归属。','',
      '## 预取器对照','',
      '采用已有 `pc_role_stride`，PIM scope，distance=1，有限队列、walker与已知页过滤保持原设置。它不是本轮提出的新算法，也不是Virtuoso TRAIL。','',
      '| 模型 | 发出预取 | timely | late | 有用翻译准确率 | 加速比 |','|---|---:|---:|---:|---:|---:|']
    for r in rows:
        if r['case']=='pc_role_stride':
            accuracy='—' if r['prefetch_useful_translation_accuracy'] is None else f"{100*r['prefetch_useful_translation_accuracy']:.3f}%"
            lines.append(f"| {labels[r['model']]} | {r['prefetch_issued']} | {r['prefetch_outcomes']['timely']} | {r['prefetch_outcomes']['late']} | {accuracy} | {r['speedup']:.6f}× |")
    lines+=['','准确率=(timely+late)/issued；timeliness_among_useful=timely/(timely+late)。按测量期触发指令归属，并保留最终drain结果。结束时仍resident的预取属于观察窗口截断，不能直接判为永久无用。未准入候选计入audited而非issued，验收分别核对；不能仅看miss下降判断预取有效。','',
      '## 资源、验证与后续','',
      '冻结二进制 SHA `97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739`，MMU SHA `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`。PIM每组96周期、2组、128B返回、4周期CPU合并；完整页面翻译，计算仍为黑盒，PIM数据流量与PTE的共享争用仍未模拟。','',
      '每次只运行一项，CPU6，180秒上限、12GiB地址空间、RSS<8GiB、MemAvailable≥32GiB、进程swap=0。使用匿名内存文件存输入/配置/输出；服务器持久新增文件0字节。没有修改旧阶段磁盘阈值、删除历史数据、恢复Stage536/Stage539或操作Virtuoso任务。每个进程的完整命令、start_ticks、PGID/SID、返回码及资源样本都回传本地。',
      f"已完成case的模拟进程累计 wall={sum(r['replay_seconds'] for r in rows):.3f}秒（不含采样、传输与输入展开）；峰值观测RSS={max((r['peak_sampled_rss_bytes'] for r in rows),default=0)/1024**3:.3f}GiB。",'',
      '10项针对边界与信息保真的测试通过；每个完成case另核对退休指令、翻译/data请求守恒、PIM计算服务量、128B返回量及物理布局一致。工具初次SSH读取受沙箱网络限制，按同一已授权只读动作通过权限审核后执行；没有模拟失败需要重跑。','',
      '仍待完成：其余六个窗口的时序运行、更多算子/阶段覆盖、预热长度与完整前缀校准、预先冻结采样权重；32B/72B/405B真实执行trace的获取；Virtuoso自有PIM适配与等价性验收。不能把当前结果外推为超大模型Oracle收益。','',
      '完整代码和运行说明见 [README](../../experiments/stage540-sampled-traces/README.md)；整数计数与比率见 [replay-validation.json](replay-validation.json)，原始输出见 `evidence/`，本地大trace被排除在Git之外。','']
    (ROOT/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    selected=[p for p in evidence.rglob('*') if p.is_file()]
    selected+=list(HERE.glob('*.py'))
    selected+=[HERE/'README.md',ROOT/'process-audit-final.json',ROOT/'CHECKPOINT.json',ROOT/'tests.log']
    selected+=[p for p in (ROOT/'inputs').iterdir() if p.is_file()]
    selected+=[ROOT/'smollm17-plan.json',ROOT/'qwen7b-plan.json']
    selected+=[ROOT/n for n in ('smollm17-validation.json','qwen7b-validation.json','qwen7b-global-inventory.json',
                                'smollm17-normalized-manifest.json','qwen7b-normalized-manifest.json','replay-validation.json','REPORT.md')]
    hashes={str(p.relative_to(REPO)).replace('\\','/'):sha(p) for p in sorted(selected)}
    (ROOT/'SHA256.json').write_text(json.dumps(hashes,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=status,cases=len(rows),evidence_files=len(selected),failures=len(failure))))


if __name__=='__main__':main()
