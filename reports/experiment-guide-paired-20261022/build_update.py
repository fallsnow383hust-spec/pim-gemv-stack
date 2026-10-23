"""Produce a dated revision, preserving the original handbook and old evidence."""
from pathlib import Path
import argparse
import hashlib
import json
import statistics as st
from copy import deepcopy
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
NATIVE=ROOT/'standalone/xeon-llm-perf'
ORIGINAL=ROOT/'reports/experiment-guide-20261022/地址翻译实验结果与代码导读.docx'
OUT=HERE/'地址翻译实验结果与代码导读 配对补充版.docx'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
LABELS={'gemv-135m':'135M GEMV','gemv-05b':'0.5B GEMV','gemv-deepseek15':'DeepSeek 1.5B GEMV',
        'gemv-17b':'1.7B GEMV','gemv-7b':'7B GEMV','gemv-14b':'14B GEMV',
        'decode-14b-a':'14B decode A','decode-14b-b':'14B decode B'}
ORDER=list(LABELS)

def build(reports,commit,completed_date):
    all_data={};origins={};evidence=[];formal=gates=0
    for folder in reports:
        for rel,digest in read(folder/'SHA256.json').items():
            assert sha(folder/rel.replace(chr(92),"/"))==digest, f'source hash mismatch: {folder/rel}'
        accept=read(folder/'acceptance.json')
        assert accept['passed']
        formal+=accept['formal_runs'];gates+=accept['gate_runs']
        for name,data in read(folder/'overview.json').items():
            assert name not in all_data
            all_data[name]=data;origins[name]=folder
        for filename in ('overview.json','acceptance.json','build.json','comparison.csv','REPORT.md','SHA256.json'):
            p=folder/filename;evidence.append({'path':str(p.relative_to(ROOT)),'sha256':sha(p)})
    assert set(all_data)==set(ORDER) and formal==224 and gates==80
    for rel in ('reports/paired-fault-diagnostics-2026-10-22/REPORT.md',
                'reports/paired-fault-diagnostics-2026-10-22/overview.json',
                'reports/paired-fault-diagnostics-2026-10-22/SHA256.json',
                'reports/paired-failures-2026-10-22/README.md',
                'reports/paired-failures-2026-10-22/SHA256.json',
                'reports/paired-completion-2026-10-22/acceptance.json',
                'reports/paired-14b-a-2026-10-22/acceptance.json',
                'reports/paired-14b-a-2026-10-22/overview.json',
                'reports/paired-14b-a-2026-10-22/SHA256.json',
                'reports/paired-heap-diagnostics-2026-10-22/REPORT.md',
                'reports/paired-heap-diagnostics-2026-10-22/overview.json',
                'reports/paired-heap-diagnostics-2026-10-22/SHA256.json'):
        file=NATIVE/rel;evidence.append({'path':str(file.relative_to(ROOT)),'sha256':sha(file)})
    assert sha(ORIGINAL)=='58fc66c4e3897d9a7255197f71be124d2a34f0d7eba86192b16720ed042aeca8'
    doc=Document(ORIGINAL)
    changes=[]
    for section in doc.sections:
        for para in section.footer.paragraphs:
            for run in para.runs:
                if '实验快照 2026年10月22日' in run.text:
                    run.text=run.text.replace('实验快照 2026年10月22日','实验快照 '+completed_date)
    settings=doc.settings.element
    update=settings.find(qn('w:updateFields'))
    if update is None:
        update=OxmlElement('w:updateFields');settings.append(update)
    update.set(qn('w:val'),'true')
    replacements={
      '资料截止 2026年10月22日':f'资料截止 {completed_date}  同版页配对补充版',
      '21  未完成项与复现边界':'21  历史失败与复现边界',
      '14B 停止的原因':'旧版14B停止的原因',
      '4  14B 的 GEMV 测量已完成':'4  本版已补齐六模型 GEMV 页对照及 14B 完整 decode 页对照，新增结果见第28至31章。Virtuoso 完整大模型 Oracle 尚未完成；大页效果仍不能称为纯翻译收益。',
      '本次仅整理和复算既有小型结果文件':'前27章保留已有实验与代码导读，本版对过时状态作日期说明，并增加本轮真实运行的配对结果。原版、历史数据和失败记录保留。面试陈述应按本人实际参与范围调整。',
      '本次手册的生成工具是 Python':'手册生成使用 Python、python-docx 与版式渲染工具；它们只整理证据。模型运行由独立实验脚本执行。本版新增运行的范围和验收见第28至31章。',
      '高约束页对照还要求 ROI 零缺页':'旧页对照要求 ROI 零缺页和真实大页覆盖；旧 mmap GEMV 合同允许并报告 minor fault。新增同版 GEMV 页对照也要求零缺页。各批次门槛不同，详见第31章。',
      'GEMV-only 尚无同版算子级页配对':'这是补充前的证据缺口。本版第28至30章已新增同版算子页配对，可计算 GEMV 的页策略效果；约99%的旧占比仍不能与另一版本时间差拼接，也不能直接外推 PIM 收益。',
      '一次诊断未复现，未定位具体缺页对象':'以上是旧14B失败记录，缺页根因未被该诊断定位。本版新增独立完整配对，结果见第28至31章；旧失败前缀仍不进入新统计。成功运行也不等于证明了旧故障的唯一根因。',
      '“工程上我保留源码版本':'“工程上我保留版本、构建哈希、输入合同、原始计数和失败记录，检查缺失事件、swap、页覆盖和窗口错误。现在已补齐14B与GEMV页对照，完整模拟器Oracle仍未完成；两者明确区分。”',
      '先补齐同一算术版本的算子级页配对':'本版已补齐同版算子页对照。下一步应观察计时离散度、频率与干扰，再按热点判断是否值得改布局、预取或实现。代码优化仍需独立正确性和性能对照，不能拿改变工作量的结果证明收益。',
      '本轮整理没有启动任何上表中的活动':'上表保留补充前的批次关系。本版随后新增224次正式配对运行和80次最终预验收，另保留资源中止、ROI缺页拒绝和独立诊断，详见第28至31章。旧报告原件与失败证据均保持原位。'
    }
    for para in doc.paragraphs:
        for start,new in replacements.items():
            if para.text.startswith(start):
                old=para.text;para.text=new;changes.append({'before':old,'after':new});break
    def replace_cell(cell,value):
        para=cell.paragraphs[0]
        props=deepcopy(para.runs[0]._r.rPr) if para.runs and para.runs[0]._r.rPr is not None else None
        para.text=value
        if props is not None:para.runs[0]._r.insert(0,props)
    for table in doc.tables:
        for row in table.rows:
            if row.cells and row.cells[0].text=='14B 页策略':
                replace_cell(row.cells[1],'旧批次未完成')
                replace_cell(row.cells[2],'旧11条4k前缀保留；新增完整配对见第28章')
    navigation=doc.tables[0]
    target=next(row for row in navigation.rows if row.cells[0].text=='掌握结果与边界')
    for cell,value in zip(target.cells,
                          ['掌握结果与边界','16—21','大页收益与复现边界；新增配对见28—31章']):
        replace_cell(cell,value)

    def p(text):return doc.add_paragraph(text)
    def chapter(number,title):
        q=doc.add_heading(f'{number:02d}  {title}',1);q.paragraph_format.page_break_before=True
    def table(headers,rows,widths,fs=10):
        t=doc.add_table(rows=1,cols=len(headers));t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
        for c,w in zip(t.columns,widths):c.width=Inches(w)
        border=OxmlElement('w:tblBorders')
        for side in ('top','left','bottom','right','insideH','insideV'):
            node=OxmlElement('w:'+side);node.set(qn('w:val'),'single');node.set(qn('w:sz'),'5');node.set(qn('w:color'),'D9D9D9');border.append(node)
        t._tbl.tblPr.append(border)
        for i,values in enumerate([headers]+rows):
            row=t.rows[0] if i==0 else t.add_row();row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
            if i==0:row._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
            for j,(cell,value,w) in enumerate(zip(row.cells,values,widths)):
                cell.width=Inches(w);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                tc=cell._tc.get_or_add_tcPr();mar=OxmlElement('w:tcMar')
                for side in ('top','left','bottom','right'):
                    n=OxmlElement('w:'+side);n.set(qn('w:w'),'85');n.set(qn('w:type'),'dxa');mar.append(n)
                tc.append(mar);bg=OxmlElement('w:shd');bg.set(qn('w:fill'),'273E50' if i==0 else ('F1F4F6' if i%2==0 else 'FFFFFF'));tc.append(bg)
                q=cell.paragraphs[0];q.paragraph_format.space_after=Pt(0);q.paragraph_format.line_spacing=1.12
                q.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 or len(str(value))>30 else WD_ALIGN_PARAGRAPH.CENTER
                r=q.add_run(str(value));r.font.size=Pt(fs);r.bold=i==0
                if i==0:r.font.color.rgb=RGBColor(255,255,255)
        p('').paragraph_format.space_after=Pt(1)
        return t
    def link(label,url):
        q=p('');q.paragraph_format.space_after=Pt(4)
        x=OxmlElement('w:hyperlink');x.set(qn('r:id'),q.part.relate_to(url,RT.HYPERLINK,is_external=True))
        r=OxmlElement('w:r');props=OxmlElement('w:rPr')
        color=OxmlElement('w:color');color.set(qn('w:val'),'245A81');props.append(color)
        size=OxmlElement('w:sz');size.set(qn('w:val'),'18');props.append(size);r.append(props)
        t=OxmlElement('w:t');t.text=label;r.append(t);x.append(r);q._p.append(x)
    def refs():
        for folder in reports:
            rel=folder.relative_to(NATIVE).as_posix()
            link('原始证据与复算结果 '+folder.name,f'https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/{commit}/{rel}/REPORT.md')

    chapter(28,'新增同版页配对结果')
    p('本轮把此前缺少的两类证据补齐：六模型的权重GEMV算子页对照，以及14B完整decode的两组输入页对照。完整对照共224次正式运行、80次对应预验收。另有中途停止的样本单独保留。每条件五对计时及三组PMU各三次；全部有效正式样本零缺页、进程零swap、计数器running为100%。')
    p('下表每个数字都只比较同一个条件的两种页策略。GEMV时间是8个decode token中实际权重算子的时间之和；decode时间还包含attention等其它操作。加载、prefill、页准备和8个预热token均不计入。两类ROI的百分比分母不同。')
    p('尤其不能拿14B GEMV这一行除以完整decode那一行计算占比：它们来自不同插桩程序、准备版本和采集批次。占比只使用同一进程的GEMV子窗口与外层decode窗口；汇总已逐次检查子窗口不超过外层窗口。')
    rows=[]
    for name in ORDER:
        x=all_data[name];a,b=(x['policies'][k]['ms_per_token'] for k in ('4k','thp'))
        rows.append([LABELS[name],f'{a:.3f}',f'{b:.3f}',f"{100*x['paired_wall']['median_time_reduction_fraction']:+.3f}%",
                     f"{100*x['pair_range'][0]:+.2f}% 至 {100*x['pair_range'][1]:+.2f}%"])
    table(['测量条件','4k\nms/token','THP\nms/token','配对耗时减少','五对最小至最大'],rows,[1.58,1.0,1.0,1.15,2.22])
    p('“耗时减少”先逐对计算1−大页时间/小页时间，再取五对中位数。范围是五个实测值的最小和最大，不是置信区间。负值表示该对大页更慢，全部保留，没有为了正收益删样本。THP指实测权重大页覆盖至少95%，并非宣称全部内存都是2MiB页。')
    p('两臂各自的时间中位数，不能相除来重算“逐对百分比的中位数”。0.5B正好展示这种区别：少数慢样本影响时间排序，而逐对比值有自己的排序。原始五对数据全部公开。')
    x=all_data['gemv-05b']
    p(f"0.5B的范围达到{100*x['pair_range'][0]:.2f}%至{100*x['pair_range'][1]:.2f}%，包含明显波动。服务器非独占、未锁频、SMT未关闭，因此不能只看中位数就声称该条件收益稳定或显著。")
    p('14B GEMV的五对结果全部为负：大页虽然显著减少翻译事件，却没有缩短这批计时。因此不为它构造正的可消除walk收益，也不为得到正收益重新采样。')
    p('14B输入A/B分别使用同一v5程序完成配对，但采集时间不同。两组收益之差同时包含输入和批次变化，不能单独归因于文本内容；每组页效果只用自身的交替配对计算。')
    refs()

    chapter(29,'新增翻译指标与结论边界')
    p('MPKI按同一次运行中的退休指令数归一化。下表分别列两种页策略，每项先对三次PMU运行计算比率再取中位数。GEMV行只包含权重算子，decode行包含整段测量；旧mmap数据未作为这里的分母。')
    rows=[]
    for name in ORDER:
        for policy,v in all_data[name]['policies'].items():
            rows.append([LABELS[name]+' '+('4k' if policy=='4k' else 'THP'),f"{v['load_l1_path_proxy_mpki']:.4f}",
                f"{v['combined_stlb_miss_mpki']:.4f}",f"{v['load_ptw_pki']:.4f}",f"{v['load_wcpi']:.6f}",f"{100*v['load_active_fraction']:.4f}%"])
    table(['条件与页策略','读L1代理\nMPKI','读写STLB\nMPKI','读PTW\nPKI','读WCPI','读walker\n活跃比例'],rows,[1.95,1.0,1.0,.85,1.05,1.1],9.5)
    p('读L1代理=(STLB_HIT+WALK_COMPLETED)×1000/instructions；请求合并及推测/退休口径差异使它不等于精确的全部L1 miss。STLB列是同一事件组的退休读写miss之和。写方向、分项、CPI及逐次原值见附带JSON/CSV。')
    p('WCPI=WALK_ACTIVE/instructions，活跃比例=WALK_ACTIVE/cycles。walker活跃可能与计算重叠，二者均不是可直接扣掉的CPU停顿时间。页策略效果还可能来自STLB路径、物理布局和缓存等变化，不能把时间差全部归因于需求page walk。')
    p('计时表使用不打开PMU的独立进程，CPI等指标来自另外的计数进程。因此CPI下降与纯计时变慢可以同时出现，不能拿两张表的中位数直接拼成一条运行记录，更不能据此确定频率、调度或缓存中的哪一种因素造成差异。')
    check=all_data['decode-14b-a'];small=check['policies']['4k']
    p(f"本轮14B输入A小页最大RSS为{small['max_rss_gib']:.3f}GiB；需求读walker活跃比例为{100*small['load_active_fraction']:.4f}%，而页策略耗时减少为{100*check['paired_wall']['median_time_reduction_fraction']:.3f}%。这两个量不在同一量级，当前数据不足以把整个时间差认定为需求page walk直接阻塞。写方向也不能与读方向的组内中位数直接相加当总停顿。")
    link('Intel Granite Rapids PMU事件定义','https://perfmon-events.intel.com/platforms/graniterapids/core-events/core/')

    chapter(30,'从原始数据计算收益情景')
    folder=origins['gemv-14b'];row=next(x for x in read(folder/'gemv-14b/measured/measurements.json') if x['run']=='r1-4k-load_walk')
    counts={k.removesuffix(':u'):v['value'] for k,v in row['pmu']['events'].items()}
    i,c,h,w,a=[counts[k] for k in ('instructions','cycles','dtlb_load_misses.stlb_hit','dtlb_load_misses.walk_completed','dtlb_load_misses.walk_active')]
    p('以本轮14B GEMV小页第一份需求读计数为例。原始文件中的各算子计数先相加得到下表；分子和分母都来自这一次运行，不能换用另一轮的指令数。')
    table(['原始量','计数'],[['退休指令 I',f'{i:,.0f}'],['周期 C',f'{c:,.0f}'],['STLB命中路径 H',f'{h:,.0f}'],['完成walk W',f'{w:,.0f}'],['walker活跃周期 A',f'{a:,.0f}']],[3.8,3.15])
    p(f'读L1路径代理=1000×(H+W)/I={1000*(h+w)/i:.6f}；PTW PKI=1000×W/I={1000*w/i:.6f}；WCPI=A/I={a/i:.8f}；活跃比例=100×A/C={100*a/c:.5f}%；CPI=C/I={c/i:.5f}。每token完成的需求读walk为W/8={w/8:.3f}。')
    p(f"这里的读L1代理是第一份原始运行的计算例子；汇总表中的{all_data['gemv-14b']['policies']['4k']['load_l1_path_proxy_mpki']:.6f}是三次运行分别求比率后再取中位数，两者不必相等。")
    p('条件估计沿用ASAP的思路：额外假设整个页策略时间差都来自可消除的关键路径walk、THP残余成本可忽略、其余工作与频率不变。若该分量只减少一半，ROI耗时投影减少0.5×f，速度倍数为1/(1−0.5×f)。这不是实测ASAP收益，也不是已识别的纯walk损失或严格上界。')
    rows=[]
    for name in ORDER:
        x=all_data[name]
        candidates=x['only_gemv_conditional_decode_scenarios'] if x['scope']=='gemv' else x['conditional_scenarios']
        half=next((v for v in candidates if v['assumed_removal_fraction']==.5),None)
        value=(half['median_conditional_decode_time_reduction'] if x['scope']=='gemv' else half['conditional_roi_time_reduction']) if half else None
        rows.append([LABELS[name],f"{100*x['paired_wall']['median_time_reduction_fraction']:+.3f}%",f'{100*value:.3f}%' if value is not None else '不定义正收益'])
    table(['基于哪个配对','实测该ROI页效果','仅减半假定分量\n完整decode耗时投影'],rows,[2.5,1.8,2.65])
    p('仅优化GEMV时，逐对使用0.5×(GEMV小页时间−GEMV大页时间)/同一次小页decode时间，再取中位数。此处decode是同一插桩计时进程的整段时间，不是另一个无插桩程序，不能将两种版本相减来分解非GEMV成本。其余比例及逐对计算保存在overview.json，负样本仍保留。')
    p('14B GEMV没有从时间差推导正的walk收益。这不表示消除页表遍历本身会让程序变慢，而是因为本批页策略时间差没有识别出一个正的、可单独归给walk的成本；不能强行套用收益公式。')
    link('ASAP MICRO19 原文 第5.3节','https://homepages.inf.ed.ac.uk/bgrot/pubs/ASAP_MICRO19.pdf')

    chapter(31,'本轮代码与验收过程')
    p('算术仍使用原补丁版llama.cpp CPU库，prefill AMX、decode AVX-512 BF16，无oneDNN。每个准备版本分别构建完整decode和GEMV插桩程序；每一配对的两臂使用同一程序。五个较小模型采用v1，14B GEMV采用提前建页v4，完整decode A/B采用延长稳定期v5；跨模型只作描述性比较。静态算术库哈希、插桩调度对象的原C编译参数均被核对。')
    table(['文件','职责'],[
        ['src/perf_window.h','新构建在测量前预热禁用状态控制/ACK路径；不改变缺页统计区间。'],
        ['src/gemv_counters.cpp','预热中注册并触碰算子统计行，ROI前清零；新增不打开PMU的算子计时模式。'],
        ['scripts/paired_completion.py','冻结配对顺序，运行gate、计时与PMU，检查输入、算子次数、页覆盖和资源。'],
        ['src/aux_heap_prefault.h','v2仅预填辅助堆页表，放在最后一个既有预热token前，保存范围与驻留证据。'],
        ['src/page_policy.cpp','v3保留已准备大页，停止继续自动合页；预热前有界等待后台迁移计数稳定。'],
        ['scripts/paired_populated_weights.py','v4两臂提前建权重页，已完成14B GEMV；不替换负结果。'],
        ['scripts/paired_decode_quiet.py','v5延长预热前稳定期，仅补齐两组完整decode，保留原总限额。'],
        ['scripts/export_paired_completion.py','独立核对原始CSV/算子JSON、完整配对、零缺页、零swap并重新计算。']],[2.55,4.4],10)
    p('首轮14B有3次gate通过，第4次在准备阶段触发24GiB系统可用内存保留线，正式实验尚未开始。用户随后批准仅本轮14B保留20GiB；小模型仍保留24GiB。40GiB进程地址空间、28GiB磁盘、256MiB目录、180秒/次、单进程和私有MemorySwapMax=0均未放宽。旧失败单独保存，新14B从完整配对重新开始。')
    p('本轮没有提高memlock、清缓存、修改全局THP或swap、删除历史数据或下载第二份模型。所有最终样本要求ROI零minor/major fault、进程零swap、PMU running100%，4k无受控大页、THP权重覆盖≥95%。GEMV gate还核对算子次数、预测token以及插桩开销；Linux40项基础检查与2项恢复检查通过；Windows34项基础检查通过、6项Linux专属跳过，另2项恢复检查通过。')
    p('另一次活动触发256MiB目录预算，在DeepSeek条件中途停止。已完整完成的前三模型保留；DeepSeek的18条正式前缀单独存档，随后整组重新执行。存储改为进程结束后压缩小型证据，逐文件SHA256校验后移除展开副本；测量窗口内不做压缩，未提高目录预算。')
    p('14B输入A完成后，输入B第22次正式因2次minor停止，保留21条通过前缀和1条拒绝样本。四次独立诊断的ROI minor为0、1、0、0；其中一次在ggml_vec_dot_bf16的AVX-512 BF16指令上定位到堆访问缺页。具体机制仍未完全确定，不能声称修复了根因。随后一次剩余活动在14B GEMV第6次gate再次出现2 minor，未进入正式。v2改为在最后一个既有预热token前预填辅助堆页表；三个14B条件全部重新配对，输入与8+8窗口不变。旧A完整结果独立保留，其3.280082%不作为v2基线。')
    p('v2仍在第8次GEMV gate出现2 minor。额外诊断在stack和已预填heap上复现缺页，同时观察到后台压缩迁移计数增长。v3在prefill后停止受控区域继续自动合页，检查现有总大页字节不变；在原8次预热前等待相关全局计数连续4秒稳定，最多约30秒。v3又在第27次正式因94.912872%权重大页覆盖而停止。v4改为两臂在读取权重前建页，GEMV完整配对成功，负结果原样保留；随后decode A第2次正式出现2 minor而停止。v5仅对decode A/B要求预热前稳定30秒、最多60秒，保留原180秒总限额。全局计数关联及准备成功都不是逐页根因证明。')
    p('v5输入A在第25次正式阶段的预热和计数开始之前，因60秒内未达到连续30秒稳定而退出，没有产生ROI。独立复核原4个gate和24条正式后，按原二进制与顺序补齐尚未开始的4次PMU；五对计时全部保留，原停止活动不覆盖。来源哈希检查保证接受前缀未变。此规则只用于同版、已证明未进入ROI的准备中止，不用于测量中故障或换版本。输入B从头独立采集。')
    p('普通TLB未命中可以由硬件查页表解决；minor fault则需要进入操作系统处理。页面已在内存中也可能因为映射或迁移而短暂缺页。这里没有把缺页次数当成TLB miss，更没有将诊断工具耗时混入性能数据。停止继续合页也不等于拆掉已有大页：是否仍有2MiB页由实际页覆盖证据确认。')
    p('主表为224次完整正式、80次对应gate；另有旧A的28次完整正式和4次gate、70次未纳入主表的正式阶段尝试、50次额外gate及12次诊断尝试，共468个workload进程尝试。诊断中有1次记录器收尾失败，原件与修复版本保留。诊断采样额外覆盖退出阶段，但这些退出fault与ROI分开，诊断时间也不用于性能表。全部原件保留。')
    link('14B缺页定位的四次独立观察',f'https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/{commit}/reports/paired-fault-diagnostics-2026-10-22/REPORT.md')
    p('面试可这样概括新增工作：“我把算子占比观察推进为同版页策略实验，分别测完整decode与GEMV；用实际页覆盖和原始PMU校验比较是否成立，保留噪声和失败，再用明确假设给出条件收益投影。结果仍不能替代完美TLB Oracle，也不直接外推PIM。”')
    p(f'原28页版本与其历史来源清单保留。前27章中未被本轮重新测量的科学计算、Utopia、PIM和Virtuoso内容仍是历史快照。新增证据按以下{len(reports)}个来源批次保存，只有每个条件完整成对的样本进入主表。')
    refs()
    doc.save(OUT)
    evidence += [{'path':str(ORIGINAL.relative_to(ROOT)),'sha256':sha(ORIGINAL)}]
    (HERE/'evidence-update.json').write_text(json.dumps({'native_commit':commit,'completed_date':completed_date,'formal_runs':formal,'gate_runs':gates,
        'source_files':evidence,'inline_changes':changes,'original_preserved':True,'output_sha256':sha(OUT)},ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(OUT)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--reports',nargs='+',required=True,type=Path);p.add_argument('--native-commit',required=True)
    p.add_argument('--completed-date',required=True,help='Human-readable actual completion date')
    a=p.parse_args();build([x.resolve() for x in a.reports],a.native_commit,a.completed_date)
