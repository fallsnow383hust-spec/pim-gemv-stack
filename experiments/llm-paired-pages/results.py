"""Write the human-readable results from locally verified case receipts only."""
from collections import Counter
from pathlib import Path
from remote_access import MODELS,REPORT,read

NAMES={'smollm17':'1.7B','qwen7b':'7B'}
def aggregate(rows,unit='delta_4k'):
    return sum((Counter({(bool(inside),delta):n for inside,delta,n in row['hist'][unit]})
                for row in rows if row['independent'] and row['role']==1),Counter())
def top(hist,n=3):
    total=sum(hist.values())
    return '、'.join(f'{delta:+d} ({amount:,} / {total:,})' for delta,amount in hist.most_common(n)) or '无相邻事件'


def write():
    cases={(p.parent.name,p.stem):read(p) for p in (REPORT/'accepted').glob('*/*.json')}
    text=['# 完整 decode 和第 5 层的配对实测', '',
          f'Windows 已独立验收 {len(cases)}/12 项正式回放。表中周期均为测量窗口内的总周期，百分比为相对同页大小基线的周期节省率。', '',
          '| 模型 | 窗口 | 页大小 | 基线周期 | 提前放回周期 | 节省周期 | 独立 PIM 遍历（基线 → 放回） | 提前取回次数 |',
          '|---|---|---:|---:|---:|---:|---:|---:|']
    windows=[(model,unit,page) for unit in ('full','layer5') for model in reversed(MODELS)
             for page in (('4k','2m') if unit=='full' else ('2m',))]
    for model,unit,page in windows:
        tag=f'{model}-{unit}-{page}'
        a,b=[cases.get((tag,k)) for k in ('baseline','resident')]
        cycles=lambda r:f"{r['metrics']['cycles']:,}" if r else '待验收'
        walks=lambda r:f"{r['witness']['actual']:,}" if r else '待验收'
        gain=f"{100*(1-b['metrics']['cycles']/a['metrics']['cycles']):+.4f}%" if a and b else '—'
        fast=f"{b['fast']:,}" if b else '—'
        text.append(f"| {NAMES[model]} | {'完整 decode' if unit=='full' else '第 5 层'} | {'4 KiB' if page=='4k' else '2 MiB'} | {cycles(a)} | {cycles(b)} | {gain} | {walks(a)} → {walks(b)} | {fast} |")
    text.extend(['','## 仅改变页大小对完整 decode 的影响',''])
    for model in reversed(MODELS):
        a,b=[cases.get((f'{model}-full-{p}','baseline')) for p in ('4k','2m')]
        if not(a and b):
            text.append(f'- {NAMES[model]} 的两份对应基线尚未全部验收。')
            continue
        assert a['physical_order']==b['physical_order'] and a['data_and_table_sha256']==b['data_and_table_sha256'] and a['input_sha256']==b['input_sha256']
        total=100*(1-b['metrics']['cycles']/a['metrics']['cycles'])
        walk=100*(1-b['witness']['actual']/a['witness']['actual'])
        speedup=a['metrics']['cycles']/b['metrics']['cycles']
        text.append(f"- {NAMES[model]} 从 4 KiB 改为 2 MiB 后，完整 decode 加速 {speedup:.4f}×，周期节省 {total:.4f}%，独立 PIM 遍历减少 {walk:.3f}%。")
    text+=['','## 同一 PIM PC 的权重页遍历步长','',
           '每个 PC 单独构造前后两次独立权重遍历，再汇总次数。每个步长后的分数是该步长次数除以该行该列所有步长数。4 KiB 子页栏用同一虚拟地址刻度；2 MiB 页号栏只计前后两次都以大页完成的遍历。', '',
           '| 模型与基线窗口 | 同一条指令内，按 4 KiB 子页 | 跨指令，按 4 KiB 子页 | 同一条指令内，按 2 MiB 页号 |',
           '|---|---|---|---|']
    for model,unit,page in windows:
        base=cases.get((f'{model}-{unit}-{page}','baseline'))
        if not base: continue
        hist=aggregate(base['strides'])
        big=aggregate(base['strides'],'delta_2m_between_large_leaves')
        part=lambda h,inside:Counter({delta:n for (same,delta),n in h.items() if same==inside})
        text.append(f"| {NAMES[model]} / {unit} / {page} | {top(part(hist,True))} | {top(part(hist,False))} | {top(part(big,True)) if page=='2m' else '不适用'} |")
    text+=['','[实验定义、旧结果范围及校准](REPORT.md) · [逐项测量、物理地址流校验及全部步长计数](accepted/)','']
    out=REPORT/'RESULTS.md'
    tmp=out.with_suffix('.writing')
    tmp.write_text('\n'.join(text),encoding='utf8');tmp.replace(out)

if __name__=='__main__':write()
