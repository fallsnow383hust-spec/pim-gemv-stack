"""Independently check locally retrieved outputs and publish compact counters and tables."""
import collections
import gzip
import hashlib
import json
from pathlib import Path
import sys

REPO=Path(__file__).resolve().parents[2]
REPORT=REPO/'reports/qwen-layer5-prefetch'; RAW=REPORT/'raw'
ORIG=REPO/'reports/stage541-layer-sampling'; OLD=REPO/'reports/qwen7b-mshr-layer5/raw'
sys.path.insert(0,str(REPO/'experiments/stage541-layer-sampling'))
from validate_case import validate
from jobs import POLICIES,SLOTS,WINDOWS
from ablate import EXTRA


def read(p): return json.loads(p.read_bytes())


def pct(value,base): return 100*(1-value/base)


def main():
    manifest=read(RAW/'setup/manifest.json'); sel=read(RAW/'selection.json'); end=read(RAW/'complete.json'); rows={}
    assert end['short_cases']==108 and end['stock_control_exact'] and end['full_control_exact']
    anchors={}
    for slots,f in [(4,ORIG/'evidence/runs/qwen7b-layer-005-w1-baseline'),(16,OLD/'frozen-16'),(1088,OLD/'observer-1088')]:
        m=read(f/'output.json')['summary']['measurement']; own=m['translation_accounting']['by_owner']; anchors[slots]=dict(cycles=m['cycles'],
          walks=sum(o['completed_walks'] for o in own.values()),pim_walks=sum(own[k]['completed_walks'] for k in ('pim_matrix','pim_vector','pim_other')),
          dram=sum(o['pte_transactions']['dram'] for o in own.values()),translation_cycles=m['cycle_partition']['translation'],l1_full=m['mmu']['l1_mshr_full_cycles'],stlb_full=m['mmu']['stlb_mshr_full_cycles'])
    expected={f'{w}-{s}-{n}' for w in WINDOWS for s in SLOTS for n in POLICIES}
    expected.update(f'q7_full-{s}-{n}' for s in SLOTS for n in sel['finalists']); expected.update(['reference-q7_early-4-role1','q7_full-4-off'])
    assert {d.name for d in (RAW/'runs').iterdir() if d.is_dir()}==expected
    peak=0;low=2**63
    for ident in sorted(expected):
        d=RAW/'runs'/ident;r=read(d/'receipt.json'); w,s,label=r['window'],r['slots'],r['policy']; spec=manifest['cases'][w]
        assert r['status']=='passed' and r['id']==ident and hashlib.sha256((d/'output.json').read_bytes()).hexdigest()==r['output_sha256']
        out=read(d/'output.json');m=out['summary']['measurement']; warm=spec['warmup'];count=spec['count']; model=spec['model']
        reference=read(ORIG/f'evidence/runs/{model}-layer-005-w1-baseline/config.json'); policy,distance=POLICIES[label]
        reference['translation_prefetch'].update(policy=policy,distance=distance)
        mmu=(REPO/'reports/stage539-full-model/collected-final/source-mmu.cfg').read_text().replace('l1_mshrs 4\n',f'l1_mshrs {s}\n')
        assert read(d/'config.json')==reference and (d/'mmu.cfg').read_text()==mmu
        job=dict(unit=w,warmup_begin=0,begin=warm,end=warm+count,expected_pim=spec['expected_pim'])
        met=validate(out,dict(model=model,page_count=manifest['controls'][model]['pages']),job,policy)
        assert met['layout_sha256']==manifest['controls'][model]['layout']==r['layout']
        assert (r['cycles'],r['issued'],r['pim_walks'],r['pf_walks'])==(m['cycles'],met['prefetch_issued'],met['independent_pim_walks'],met['prefetch_completed_walks'])
        assert r['outcomes']==m['prefetch']['outcomes'] and r['events']==m['prefetch']['event_counters']
        assert sum(o['pte_transactions']['dram'] for o in m['translation_accounting']['by_owner'].values())==r['total_pte_dram']
        assert r['min_available']>=32*1024**3 and r['peak_service_memory']+r['peak_ram']<8*1024**3
        assert s!=1088 or r['l1_full']==0
        peak=max(peak,r['peak_service_memory']+r['peak_ram']);low=min(low,r['min_available'])
        rows[ident]=r
    assert read(RAW/'runs/reference-q7_early-4-role1/output.json')['summary']['measurement']==read(RAW/'runs/q7_early-4-role1/output.json')['summary']['measurement']
    assert read(RAW/'runs/q7_full-4-off/output.json')['summary']['measurement']==read(ORIG/'evidence/runs/qwen7b-layer-005-w1-baseline/output.json')['summary']['measurement']
    def row(w,s,label):return rows[f'{w}-{s}-{label}']
    for w in WINDOWS:
        for s in SLOTS:
            base=row(w,s,'off')
            for label in POLICIES:
                r=row(w,s,label);assert (r['retired'],r['pim'],r['pim_requests'])==(base['retired'],base['pim'],base['pim_requests'])
    scores={n:sum(pct(row(w,s,n)['cycles'],row(w,s,'off')['cycles']) for w in WINDOWS[:2] for s in SLOTS)/6 for n in list(POLICIES)[1:]}
    assert max(scores,key=scores.get)==sel['winner'] and all(abs(v-100*sel['scores'][k])<1e-10 for k,v in scores.items())
    additional={};assert read(RAW/'ablations-complete.json')['cases']==18
    for w in ('q7_early','q7_mid','s17_early'):
        for s in SLOTS:
            for label,(tag,options) in EXTRA.items():
                ident=f'{tag}-{w}-{s}-{label}'; d=RAW/'ablations'/ident; r=read(d/'receipt.json'); c=read(d/'config.json')
                control=read(RAW/'runs'/f'{w}-{s}-{label}'/'config.json');control['translation_prefetch'].update(options)
                assert c==control and (d/'mmu.cfg').read_bytes()==(RAW/'runs'/f'{w}-{s}-{label}'/'mmu.cfg').read_bytes()
                assert r['status']=='passed' and r['id']==ident and hashlib.sha256((d/'output.json').read_bytes()).hexdigest()==r['output_sha256']
                spec=manifest['cases'][w];model=spec['model']; warm=spec['warmup'];job=dict(unit=w,warmup_begin=0,begin=warm,end=warm+spec['count'],expected_pim=spec['expected_pim'])
                out=read(d/'output.json'); met=validate(out,dict(model=model,page_count=manifest['controls'][model]['pages']),job,POLICIES[label][0]);
                assert (r['cycles'],r['issued'],r['pim_walks'],r['layout'])==(met['cycles'],met['prefetch_issued'],met['independent_pim_walks'],manifest['controls'][model]['layout'])
                assert r['events']==out['summary']['measurement']['prefetch']['event_counters'] and r['outcomes']==met['prefetch_outcomes']
                assert s!=1088 or r['l1_full']==0
                low=min(low,r['min_available']);peak=max(peak,r['peak_service_memory']+r['peak_ram']);additional[ident]=r
    assert {d.name for d in (RAW/'ablations').iterdir()}==set(additional) and low>=32*1024**3 and peak<8*1024**3
    audit=dict(manifest=manifest,build=read(RAW/'build.json'),selection=sel,full_baselines=anchors,min_available=low,peak_service_plus_ram=peak,rows=rows,ablations=additional)
    with (REPORT/'counters.json.gz').open('wb') as out,gzip.GzipFile(fileobj=out,mode='wb',mtime=0,filename='') as gz:
        gz.write(json.dumps(audit,sort_keys=True,separators=(',',':')).encode())
    lines=['# 层 5 翻译预取实测','', '[测试前登记](PLAN.md) · [完整计数及输入/构建身份](counters.json.gz) · [旧短窗的提前量核对](opportunity.json)','',
        '收益为相对同一窗口同一 MSHR 无预取的周期减少百分比，负数为变慢。7B 整层沿用前 1 层预热，测 4,307,759 条混合指令；短窗预热 32,768 条、测量 65,536 条。', '',
        '## 完整 7B 第 5 层','', '|策略|L1 MSHR|周期|周期减少|及时 / 发出|晚到|PIM 需求 walk|预取 walk|全部 DRAM 页表事务|翻译阻塞周期|','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for s,b in anchors.items():
        lines.append(f"|off|{s}|{b['cycles']:,}|0|0/0|0|{b['pim_walks']:,}|0|{b['dram']:,}|{b['translation_cycles']:,}|")
        for label in sel['finalists']:
            r=row('q7_full',s,label);o=r['outcomes'];lines.append(f"|{label}|{s}|{r['cycles']:,}|{pct(r['cycles'],b['cycles']):+.4f}%|{o['timely']:,}/{r['issued']:,}|{o['late']:,}|{r['pim_walks']:,}|{r['pf_walks']:,}|{r['total_pte_dram']:,}|{r['translation_cycles']:,}|")
    lines+=['','## 四个短窗','', '每格依次是 4 / 16 / 1088 项 MSHR 的周期减少百分比。Qwen 两小窗只用于筛选。1.7B 中段是预先保留的全 CPU 负对照。','',
         '|策略|7B 前段|7B 中段|1.7B 前段|1.7B 中段|','|---|---:|---:|---:|---:|']
    for label in list(POLICIES)[1:]:
        cells=[' / '.join(f"{pct(row(w,s,label)['cycles'],row(w,s,'off')['cycles']):+.3f}" for s in SLOTS) for w in WINDOWS]
        lines.append('|'+label+'|'+'|'.join(cells)+'|')
    lines+=['','## 策略为何有效或失效的计数','', '下表固定为 7B 前段、4 项 MSHR。已知页为触发指令已经包含的翻译；其余重复、队列丢弃和过期等完整计数保存在压缩 JSON。及时仅表示及时被使用，不直接表示退休节省。','',
         '|策略|候选|已知页抑制|发出|及时|晚到|冗余|逐出|候选排队 P50（周期）|L1 / STLB 满等周期|全部 DRAM 页表事务|','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for label in POLICIES:
        r=row('q7_early',4,label); e=r['events'];o=r['outcomes'];lines.append(f"|{label}|{e['candidates']}|{e['known_demand_duplicate']}|{r['issued']}|{o['timely']}|{o['late']}|{o['redundant']}|{o['evicted']}|{r['queue_wait']['p50']}|{r['l1_full']} / {r['stlb_full']}|{r['total_pte_dram']}|")
    lines+=['','按两个 7B 筛选窗及三种槽位的等权均值，入选策略为 `'+sel['winner']+'`。完整层另固定复核 `walk4`。', '', f'短窗对照 108 个通过，完整预取对照 {len(sel["finalists"])*3} 个通过；原实现的 role1 短窗与新二进制精确配对，完整无预取测量统计精确复现旧基线。系统可用内存最小 {low/1024**3:.2f} GiB，服务内存加实验 RAM 目录的保守峰值 {peak/1024**3:.2f} GiB。']
    lines+=['','## 只改一个启用条件的追加对照','', '[追加测试前登记](ABLATIONS.md)。比较 ATP 初始开启和 SBFP 低阈值。每格为相对同条件 off 的周期减少百分比，括号为及时使用/发出。','',
            '|窗口|MSHR|ATP 默认|ATP 初始开启|SBFP 默认|SBFP 低阈值|','|---|---:|---:|---:|---:|---:|']
    for w in ('q7_early','q7_mid','s17_early'):
        for s in SLOTS:
            cells=[]
            for label,(tag,_) in EXTRA.items():
                for r in [row(w,s,label),additional[f'{tag}-{w}-{s}-{label}']]:
                    cells.append(f"{pct(r['cycles'],row(w,s,'off')['cycles']):+.3f}% ({r['outcomes']['timely']}/{r['issued']})")
            lines.append(f'|{w}|{s}|'+ '|'.join(cells)+'|')
    lines+=['','## 已有的独立参照','',
            '以下只引用历史同输入配对，和本批新策略分开。Stage541 前一层预热的第 5 层 `role1`（4 项 MSHR），以及完整 decode token 的各自基线如下。','',
            '|模型|第 5 层周期减少|完整 token 周期减少|','|---|---:|---:|']
    for model in ('smollm17','qwen7b'):
        rates=[]
        for suffix in ('layer-005-w1','full'):
            b=read(ORIG/f'evidence/runs/{model}-{suffix}-baseline/metrics.json');p=read(ORIG/f'evidence/runs/{model}-{suffix}-pc_role_stride/metrics.json')
            assert p['layout_sha256']==b['layout_sha256'] and p['retired']==b['retired']; rates.append(pct(p['cycles'],b['cycles']))
        lines.append(f'|{model}|{rates[0]:+.4f}%|{rates[1]:+.4f}%|')
    lines+=['','另见 [Stage542 科学负载的已有完整参考](../stage542-science-sampling/REPORT.md)：原步长预取 ATAX 为 −0.1122%、BiCG 为 −0.0293%、两种 GESUMMV 为 +0.2794% / +0.1625%。本轮八种新对照的范围是上述两个 LLM。']
    base=anchors[4]; full=row('q7_full',4,'walk4');nextpage=row('q7_early',4,'next1')
    one=row('q7_early',4,'walk1'); four=row('q7_early',4,'walk4'); guard=row('q7_early',4,'walk4_guard')
    atp=row('q7_early',4,'atp'); sb=row('q7_early',4,'sbfp')
    warm=additional['warm-start-q7_early-4-atp']; loose=additional['low-threshold-q7_early-4-sbfp']
    notes=['## 为什么有些预取没有缩短运行时间','',
      f"7B 完整层 4 项对照中，`walk4` 的周期减少 {pct(full['cycles'],base['cycles']):.2f}%。全部来源的 walk 从 {base['walks']:,} 变为 {full['all_walks']:,}，DRAM 页表事务从 {base['dram']:,} 变为 {full['total_pte_dram']:,}，翻译阻塞从 {base['translation_cycles']:,} 变为 {full['translation_cycles']:,} 周期。这支持把等待提前、与其他工作重叠的解释。",'',
      f"**冗余和提前量。** 7B 前段 4 项的下一页策略发出 {nextpage['issued']:,} 次，其中冗余 {nextpage['outcomes']['redundant']:,} 次。新策略从一步改为四步后，当前指令已知道的页拦截从 {one['events']['known_demand_duplicate']:,} 降至 {four['events']['known_demand_duplicate']:,}，及时使用从 {one['outcomes']['timely']:,} 升至 {four['outcomes']['timely']:,}。再加主动节流则跳过 {guard['walk_audit']['throttled']:,} 个原始候选，及时数降到 {guard['outcomes']['timely']:,}。",'',
      f"**地址正确与实际使用。** 7B 前段 4 项的在线 `walk4` 中，{four['walk_audit']['correct']:,}/{four['walk_audit']['evaluated']:,} 个原始预测正好等于干预后第 4 个后续矩阵需求 walk 的页，但 {four['outcomes']['timely']:,} 个已发预取及时被用到。预取有可能使后来访问不再启动需求 walk，命中其他位置的访问也有用。两个计数的事件和分母不同。另在无预取旧短片段里，一步预测猜中的 292 页中，270 页属于当前指令、21 次需求已经提交，只有 1 次两项都满足。",'',
      f"**开关和阈值。** 在同一 7B 前段 4 项窗口，ATP 记录了 {atp['events']['atp_disabled']:,} 次禁用，默认发出 {atp['issued']} 次，初值设为 255 后发出 {warm['issued']} 次。SBFP 考虑 {sb['events']['sbfp_free_considered']:,} 个相邻翻译，{sb['events']['sbfp_to_sampler']:,} 个进入采样器，命中采样器 {sb['events']['sbfp_sampler_hits']} 次。阈值从 100 降至 0 后，实际发出从 {sb['issued']} 变成 {loose['issued']:,}，及时使用 {loose['outcomes']['timely']:,}，收益为 {pct(loose['cycles'],row('q7_early',4,'off')['cycles']):+.3f}%。其他窗口对照见表。",'',
      '**硬件余量会改变结果。** 1.7B 前段 `role4` 在 4 项和 16 项均有 82 次及时使用，但翻译阻塞分别从 39,405 降至 21,428、从 31,857 升至 32,755 周期。相同及时数对应 +6.71% 和 −0.66%。周期差涵盖共享队列和指令完成顺序，无法逐项把每个命中折算为固定收益。','']
    lines[6:6]=notes
    (REPORT/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__=='__main__':main()
