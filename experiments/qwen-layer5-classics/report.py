"""Render the numeric tables from the audited evidence."""
from replay import REPORT, read

WINDOWS = {'q7_early':'7B 前段','q7_mid':'7B 中段','s17_early':'1.7B 前段','s17_mid':'1.7B 中段（纯 CPU）'}
SLOTS = (4,16,1088)
POLICIES = ('next1','pc_stride','role1','markov_top1','ghb_pcdc','walk4')


def tables(data):
    rows = {**data['reference'], **data['runs']}
    def row(w,s,p):
        return rows[f'{w}-{s}-{p}']
    def gain(w,s,p):
        return 100*(1-row(w,s,p)['cycles']/row(w,s,'off')['cycles'])
    output = ['## 与无预取的周期对照','',
              '正值表示节省周期。每格按 4 / 16 / 1088 个 L1 MSHR 排列，单位为 %。每项使用自己的同窗同槽位基线。','',
              '|策略|'+'|'.join(WINDOWS.values())+'|','|---|'+'---:|'*4]
    for p in POLICIES:
        values = [' / '.join(f'{gain(w,s,p):+.3f}' for s in SLOTS) for w in WINDOWS]
        output.append('|'+p+'|'+'|'.join(values)+'|')
    output += ['','## 16 个 L1 MSHR 的逐项诊断','',
               '正确/可核对为过滤前的原始候选。Markov 以全体 PIM 需求中的下一页为目标，GHB 以同 PC 的下一页为目标。已知页指当前指令已包含。及时指翻译在需求前准备完成。提前量只对及时使用取中位数。','',
               '|窗口 / 策略|周期|候选|正确/可核对|已知页|发出|及时|晚到|冗余|及时提前周期 P50|翻译阻塞周期|DRAM 页表事务|',
               '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for w,label in WINDOWS.items():
        for p in ('off',*POLICIES):
            r = row(w,16,p)
            a = r.get('audit')
            accuracy = f"{a['correct']}/{a['evaluated']}" if a and a['evaluated'] else '—'
            o = r['outcomes']
            lead = r['timely_lead_p50'] if o['timely'] else '—'
            values = (f'{label} / {p}',r['cycles'],r['candidates'],accuracy,r['known'],r['issued'],
                      o['timely'],o['late'],o['redundant'],lead,r['translation_cycles'],r['total_pte_dram'])
            output.append('|'+ '|'.join(map(str,values)) +'|')
    (REPORT/'TABLES.md').write_text('\n'.join(output)+'\n',encoding='utf-8')


if __name__ == '__main__':
    tables(read(REPORT/'results.json'))
