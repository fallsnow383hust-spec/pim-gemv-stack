"""Build the Chinese experiment handbook from checked, small evidence files.

No benchmark is launched. No model or trace payload is read or hashed.
Run with the Codex bundled Python (python-docx and Pillow).
"""
from pathlib import Path
import csv, json, hashlib, statistics, sys
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NATIVE = ROOT/'standalone/xeon-llm-perf'
QA = ROOT/'.tmp/experiment-guide-20261022'
QA.mkdir(parents=True, exist_ok=True)
OUT = HERE/'地址翻译实验结果与代码导读.docx'
NBASE = 'https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/485a276752c1594863bb68d3ca9f1a77802155c7/'
PBASE = 'https://github.com/fallsnow383hust-spec/pim-gemv-stack/blob/codex/larger-native-budget-20261021/'

SOURCES = {
 'R1': ('阶段 A 的配对结果', NATIVE/'reports/phase-a-2026-10-21/REPORT.md', NBASE+'reports/phase-a-2026-10-21/REPORT.md'),
 'R2': ('六模型 GEMV 对比', NATIVE/'reports/gemv-large-2026-10-22/REPORT.md', NBASE+'reports/gemv-large-2026-10-22/REPORT.md'),
 'R3': ('科学计算真机报告', NATIVE/'reports/scientific-2026-10-20/REPORT.md', NBASE+'reports/scientific-2026-10-20/REPORT.md'),
 'R4': ('ASAP 估计与 Utopia 子集', NATIVE/'reports/asap-utopia-2026-10-22/REPORT.md', NBASE+'reports/asap-utopia-2026-10-22/REPORT.md'),
 'R5': ('14B 页策略未完成记录', NATIVE/'reports/model14b-incomplete-2026-10-21/REPORT.md', NBASE+'reports/model14b-incomplete-2026-10-21/REPORT.md'),
 'R6': ('测量方法', NATIVE/'docs/MEASUREMENT_METHOD.md', NBASE+'docs/MEASUREMENT_METHOD.md'),
 'R7': ('首批 GEMV 测量', NATIVE/'reports/gemv-only-2026-10-20/REPORT.md', NBASE+'reports/gemv-only-2026-10-20/REPORT.md'),
 'R8': ('有界 PIM 后端记录', ROOT/'docs/change-log/2026-10-19-stage533-bounded-pim.md', PBASE+'docs/change-log/2026-10-19-stage533-bounded-pim.md'),
 'R9': ('页策略与 Virtuoso Oracle 记录', ROOT/'docs/change-log/2026-10-21-native-thp-virtuoso-oracle.md', PBASE+'docs/change-log/2026-10-21-native-thp-virtuoso-oracle.md'),
 'R10': ('旧长窗口 trace 删除记录', ROOT/'docs/change-log/2026-10-22-delete-old-long-traces.md', PBASE+'docs/change-log/2026-10-22-delete-old-long-traces.md'),
 'R11': ('初始真机环境与基线', NATIVE/'reports/2026-10-20/REPORT.md', NBASE+'reports/2026-10-20/REPORT.md'),
}
DATA = {
 'phase': NATIVE/'reports/phase-a-2026-10-21/comparison.csv',
 'gemv': NATIVE/'reports/gemv-large-2026-10-22/comparison/comparison.csv',
 'utopia': NATIVE/'reports/asap-utopia-2026-10-22/native/comparison.csv',
 'science': NATIVE/'reports/scientific-2026-10-20/summary.json',
}
def csvrows(key):
    with DATA[key].open(encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))
phase=csvrows('phase'); gemv=csvrows('gemv'); utopia=csvrows('utopia')
science=json.loads(DATA['science'].read_text(encoding='utf-8'))
assert len(phase)==10 and len(gemv)==6 and len(utopia)==7

doc=Document(); sec=doc.sections[0]
sec.page_width=Inches(8.5); sec.page_height=Inches(11)
sec.top_margin=Inches(.66); sec.bottom_margin=Inches(.64)
sec.left_margin=sec.right_margin=Inches(.72)
sec.header_distance=sec.footer_distance=Inches(.28)
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption']:
    s=doc.styles[name]; s.font.name='Microsoft YaHei'; s.font.color.rgb=RGBColor(0,0,0)
    s.font.italic=False
    s.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
    for border in list(s.element.iter(qn('w:pBdr'))): border.getparent().remove(border)
    s.paragraph_format.widow_control=True
doc.styles['Normal'].font.size=Pt(11)
doc.styles['Normal'].paragraph_format.line_spacing=1.20
doc.styles['Normal'].paragraph_format.space_after=Pt(7)
for name,size,before,after in [('Title',27,0,14),('Subtitle',14,0,10),('Heading 1',19,0,12),('Heading 2',13,11,6),('Heading 3',11.5,8,5)]:
    s=doc.styles[name]; s.font.size=Pt(size); s.font.bold=name!='Subtitle'
    s.paragraph_format.space_before=Pt(before); s.paragraph_format.space_after=Pt(after)
    s.paragraph_format.keep_with_next=True
doc.styles['Caption'].font.size=Pt(9)
doc.styles['Caption'].paragraph_format.space_before=Pt(4)
doc.styles['Caption'].paragraph_format.space_after=Pt(9)
h=sec.header.paragraphs[0]; h.text='地址翻译实验学习手册'; h.runs[0].font.size=Pt(8)
f=sec.footer.paragraphs[0]; f.alignment=WD_ALIGN_PARAGRAPH.RIGHT
f.add_run('实验快照 2026年10月22日   ·   ').font.size=Pt(8)
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');f._p.append(field)

def p(text, bold=False, style=None):
    x=doc.add_paragraph(style=style); r=x.add_run(text); r.bold=bold; return x
def h2(text): return doc.add_heading(text,2)
def chapter(n,title):
    title_p=doc.add_heading(f'{n:02d}  {title}',1)
    title_p.paragraph_format.page_break_before=True
def link(par,label,url):
    x=OxmlElement('w:hyperlink'); x.set(qn('r:id'),par.part.relate_to(url,RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r'); prop=OxmlElement('w:rPr'); color=OxmlElement('w:color');color.set(qn('w:val'),'24577A');prop.append(color)
    size=OxmlElement('w:sz');size.set(qn('w:val'),'18');prop.append(size)
    r.append(prop);t=OxmlElement('w:t');t.text=label;r.append(t);x.append(r);par._p.append(x)
def source(*ids):
    x=doc.add_paragraph();x.paragraph_format.space_before=Pt(2);x.paragraph_format.space_after=Pt(0)
    x.paragraph_format.line_spacing=Pt(11)
    x.add_run('核对来源  ').font.size=Pt(9)
    for k in ids: link(x,f'[{k}] {SOURCES[k][0]}  ',SOURCES[k][2])
    for r in x.runs:r.font.size=Pt(9)
def code(text):
    for line in text.splitlines():
        x=doc.add_paragraph();x.paragraph_format.space_after=Pt(1);x.paragraph_format.line_spacing=1.05
        r=x.add_run(line);r.font.name='Consolas';r.font.size=Pt(9)
        r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
def equation(lhs,num,den,suffix=''):
    x=doc.add_paragraph();x.paragraph_format.space_after=Pt(9)
    om=OxmlElement('m:oMath')
    def mr(t):
        r=OxmlElement('m:r');v=OxmlElement('m:t');v.text=t;r.append(v);return r
    om.append(mr(lhs+' = '));fr=OxmlElement('m:f')
    for name,txt in [('num',num),('den',den)]:
        node=OxmlElement('m:'+name);node.append(mr(txt));fr.append(node)
    om.append(fr)
    if suffix:om.append(mr(suffix))
    x._p.append(om)
def table(headers,rows,widths,fs=10):
    t=doc.add_table(rows=1, cols=len(headers));t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
    for col,w in zip(t.columns,widths):col.width=Inches(w)
    pr=t._tbl.tblPr;b=OxmlElement('w:tblBorders')
    for side in ['top','left','bottom','right','insideH','insideV']:
        e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'5');e.set(qn('w:color'),'D9D9D9');b.append(e)
    pr.append(b)
    for i,data in enumerate([headers]+rows):
        row=t.rows[0] if i==0 else t.add_row()
        if i==0:
            repeat=OxmlElement('w:tblHeader');row._tr.get_or_add_trPr().append(repeat)
        no=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(no)
        for j,(cell,text,width) in enumerate(zip(row.cells,data,widths)):
            cell.width=Inches(width);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tc=cell._tc.get_or_add_tcPr(); margins=OxmlElement('w:tcMar')
            for side in ['top','left','bottom','right']:
                e=OxmlElement('w:'+side);e.set(qn('w:w'),'85');e.set(qn('w:type'),'dxa');margins.append(e)
            tc.append(margins)
            sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'273E50' if i==0 else ('F1F4F6' if i%2==0 else 'FFFFFF'));tc.append(sh)
            para=cell.paragraphs[0];para.paragraph_format.space_after=Pt(0);para.paragraph_format.line_spacing=1.12
            para.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 or len(str(text))>30 else WD_ALIGN_PARAGRAPH.CENTER
            run=para.add_run(str(text));run.font.size=Pt(fs);run.bold=i==0
            if i==0:run.font.color.rgb=RGBColor(255,255,255)
    spacer=doc.add_paragraph();spacer.paragraph_format.space_after=Pt(3)
    spacer.paragraph_format.space_before=Pt(0);spacer.paragraph_format.line_spacing=Pt(1)
    spacer.add_run('').font.size=Pt(1)
    return t
def flow(name, steps, notes):
    W,H=1600,90+len(steps)*108
    im=Image.new('RGB',(W,H),'white');d=ImageDraw.Draw(im)
    font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',30);small=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',25)
    for i,(step,note) in enumerate(zip(steps,notes)):
        y=25+i*108;d.rounded_rectangle((20,y,650,y+76),radius=12,fill='#edf2f5',outline='#bcc8d0',width=2)
        d.text((40,y+17),step,font=font,fill='#172c3a');d.text((690,y+20),note,font=small,fill='#333333')
        if i<len(steps)-1:
            d.line((330,y+78,330,y+102),fill='#506b7a',width=3);d.polygon([(321,y+94),(339,y+94),(330,y+104)],fill='#506b7a')
    path=QA/(name+'.png');im.save(path);doc.add_picture(str(path),width=Inches(6.95))
def caption(text):p(text,style='Caption')

# Cover and reading contract.
doc.add_heading('地址翻译实验结果与代码导读',0)
p('大模型 科学计算与内存访问负载',style='Subtitle')
p('面向计算机本科生的学习与面试手册',style='Subtitle')
p('资料截止 2026年10月22日',True)
p('本手册把已保存的结果、测量代码和实验逻辑串成一条可检查的证据链。阅读后，你应能解释为什么选择这些工作负载、程序在哪一段计数、一个 MPKI 数字如何产生，以及它能否支持“地址翻译是性能瓶颈”的判断。')
h2('先记住四个结论')
p('1  在当前单线程短 decode 窗口中，7B 和 14B 的权重 GEMV 占插桩后 decode 时间约 99%。这是算子时间占比，并不是地址翻译时间占比。')
p('2  7B 两段短输入的 4 KiB 与 2 MiB 页策略对照，配对耗时减少约 4%。这是实测页策略效果；尚不能把它全部归因于 page walk，也不能把它叫作理想 TLB Oracle 收益。')
p('3  本次规则矩阵向量负载的翻译事件很少；随机访问的 GUPS 和 XSBench 则有明显压力。内存容量大，并不自动意味着翻译开销大。访问方式同样关键。')
p('4  14B 的 GEMV 测量已完成，14B 大页对照仍不完整；Virtuoso 只有小型合成验收，完整大模型 Oracle 尚未启动。三类结果不能混写。')
h2('文档边界')
p('本次仅整理和复算既有小型结果文件，没有启动新实验。原始报告、失败记录和数据保持原位。手册中的“我们”指项目已有工作，不代表读者亲自完成过每一项；面试陈述应按本人实际参与范围调整。')
source('R1','R2','R3','R4','R5')

chapter(1,'如何阅读与寻找证据')
p('建议先读第 2 至 7 章，理解计算任务和测量对象；再读第 8 至 15 章，追踪工具和代码；最后读结果、局限与面试章节。对代码不熟悉时，先跟随一次 token 的执行，不必一次读完整个 llama.cpp。')
table(['阅读目的','章节','读完应能回答'],[
 ['建立基础','2—7','TLB 缓存什么；GEMV 做什么；为什么随机访问不同'],
 ['读懂测量工程','8—15','ROI 放在哪；perf 如何被控制；指标如何从文件生成'],
 ['掌握结果与边界','16—21','大页收益多少；负结果和未完成项是什么'],
 ['准备面试','22—24','怎样讲项目；怎样回应因果性与复现追问'],
 ['返回原始证据','25','在哪个仓库、哪类文件、哪个版本继续检查'],
 ['理解 PIM 与批次关系','26—27','模拟器如何完成指令；哪些样本不能重复计数'],
], [1.35,.8,4.8])
h2('三个不同的实验世界')
p('Xeon 真机实验回答“现有 CPU 跑这个实现时发生了什么”。ChampSim 加 PIM 模型回答“在明确的模拟硬件假设下，机制会怎样变化”。Virtuoso Oracle 计划回答“如果某一级地址翻译理想命中，性能上限可能在哪里”。前者是观测，后两者是受模型约束的反事实。')
table(['仓库','承担的工作','当前证据状态'],[
 ['xeon-llm-perf','真机 LLM、科学计算、页策略、GEMV、GUPS/XSBench','报告与原始 PMU 数据可核对'],
 ['pim-gemv-stack','PIM ISA/trace、地址模型、ChampSim 扩展、跨仓库日志','Stage533 后端有局部验收；新正式批次未启动'],
 ['Virtuoso-cpu-prefetch','baseline 与 L1/STLB Oracle 接入','合成 smoke；完整 LLM trace 采集未打通'],
], [1.6,2.7,2.65])
p('不要把两个仓库里同名的 baseline 当成同一个基线。页布局、算术实现、测量窗口或 PIM 完成时序变化，都可能让旧加速比失去可比性。',True)
source('R8','R9')

chapter(2,'地址翻译到底在做什么')
p('程序使用的是虚拟地址。CPU 要找到真实内存中的数据，先把“虚拟页号”翻译成“物理页框号”，页内偏移保持不变。可以把页表想成按页组织的地址簿，TLB 则保存最近用过的地址簿条目。TLB 缓存的是映射与权限，数据 cache 缓存的是数据；两者不是同一件事。')
p('举例：在 4 KiB 页下，虚拟地址 0x12345 分为虚拟页号 0x12 和页内偏移 0x345。若页表把它映射到起始物理地址 0x9A000，则最终物理地址为 0x9A345。这只是教学例子，不是实验中的真实地址。')
flow('translation',['程序发出虚拟地址','查一级数据 TLB','一级未命中时查 STLB','仍未命中时进行 page walk','得到物理地址后访问数据'],['拆成页号和页内偏移','命中则可取得映射与权限','二级 TLB 可覆盖更多映射','硬件逐级查找页表条目 PTE','具体流水线可有并行与重叠'])
caption('图 1  概念上的翻译路径  并不表示每一级动作都必须完全串行')
p('Page walk 会读 PTE，PTE 可能命中页表缓存或普通数据 cache，也可能到 DRAM。因而“一次 walk”不等于“四次 DRAM 访问”。CPU 与 PIM 数据请求若共用 cache、bank 或总线，它们可能与 PTE 请求排队争用；这才是“共享内存资源争用”的含义。')
p('TLB miss 也不等于操作系统缺页。正常的硬件 walk 可以直接找到有效映射；minor/major fault 是另一类需要 OS 介入的事件。前者不一定做磁盘 I/O，后者涉及从存储获取页等开销。实验把缺页单独记录，避免混淆。')

chapter(3,'为什么页大小与访问方式都重要')
p('4 KiB 与 2 MiB 页描述相同容量内存时，需要的映射条目数相差 512 倍。大页通常扩大 TLB 能覆盖的字节范围，但不保证程序一定变快：页合并、物理布局、cache 行为和运行噪声都可能变化。')
table(['数据容量','4 KiB 页数量','2 MiB 页数量'],[['1 GiB','262144','512'],['8 GiB','2097152','4096']], [2.15,2.4,2.4])
p('这张表只做容量换算，不能据此宣称本机 TLB 有多少项。真实覆盖还受不同页大小的 TLB 组织、关联度、替换和同时访问的页集合影响。')
h2('按顺序读与到处跳着读')
p('顺序扫描一个矩阵时，同一页中的许多元素可共用一次翻译；接下来的地址也较容易预测。随机访问则可能每次落在另一个页中，刚得到的映射还没复用就被挤走。二者即使占用相同 GiB，TLB 行为也可能相差很大。')
p('计算也会改变 MPKI 的分母。若一个实现为了完成同一数学任务执行了更多循环、转换和累加指令，每千条指令对应的 miss 可能较低。因此需要一起看 MPKI、每 token 或每迭代的 walk 数、运行时间和访存模式。')
h2('内存占用并非一个数字')
p('模型文件大小表示存储空间；虚拟地址空间是进程保留的地址范围；RSS 是驻留物理内存。峰值 RSS 还包括缓冲区、KV cache、程序与库，不等于“这一瞬间正在访问的全部数据”。本项目用峰值 RSS 描述 footprint，同时保存受控映射和大页覆盖证据。')
p('Linux 的空闲内存、可用内存和磁盘空间也不同。删除 trace 主要释放磁盘容量，不等于让一个运行中的模型立即少占 RAM。资源日志必须写明测量时点。')
source('R1','R4','R10')

chapter(4,'大模型为什么会执行 GEMV')
p('一个全连接投影可以写成 y = A x：输入向量 x 经过权重矩阵 A，生成新的特征向量 y。例如矩阵两行为 [1,2,3] 和 [4,5,6]，输入为 [1,2,3]，输出就是 [14,32]。GEMV 是通用矩阵向量乘，核心是很多点积。项目部分 PIM 代码写作 xA，这是矩阵存放方向与向量约定不同，阅读时要同时看维度和 stride。')
h2('Prefill 与 decode')
p('Prefill 一次处理输入提示词的多个 token，同一权重可用于多个输入向量，适合矩阵矩阵乘 GEMM。单请求 batch 为 1 的 decode 每次处理一个新 token，多个权重投影退化成 GEMV。每次仍需进行 attention、归一化和非线性计算，因此 decode 并不只有 GEMV。')
table(['阶段','主要输入形态','这套实现的已验证算术路径'],[
 ['Prefill','多个 token 的向量','AMX BF16 矩阵指令 tdpbf16ps'],
 ['Decode 权重投影','单 token 的向量','AVX-512 BF16 点积指令 vdpbf16ps'],
 ['Attention 等其他操作','KV 与中间张量','CPU 其他算子；不计为权重 GEMV'],
], [1.25,2.15,3.55])
p('AMX 是 CPU 上面向矩阵的计算单元；AVX-512 是宽向量指令体系。二者都不等于“用了 oneDNN”。这里是补丁版 llama.cpp / ggml 的 CPU 路径，没有使用 oneDNN 算子库。程序里历史路由名 pim_bf16_gemv 也不代表在 Xeon 上执行了真实 PIM 指令。')
h2('为何单 token 更容易受到搬数据限制')
p('BF16 权重元素占 2 字节。一次 GEMV 中，一个权重通常只参与一次乘加，约 2 次浮点运算对应至少 2 字节权重读取，理想化强度约为 1 FLOP/字节。GEMM 可把读到的权重用于多个向量。这个估算解释潜在访存压力，但不能单独证明当前 CPU 已跑满内存带宽。')
source('R2','R6')

chapter(5,'本次模型和输入具体是什么')
p('六种模型覆盖不同参数规模，主要用于观察 footprint 扩大之后的行为。模型之间层数、隐藏维度和词表不完全相同，所以它们不是只改变参数量的严格因果对照。')
model_names={'deepseek15':'DeepSeek R1 Distill Qwen 1.5B','smollm2-135m':'SmolLM2 135M','qwen25-05b-instruct':'Qwen2.5 0.5B Instruct','smollm2-17b-instruct':'SmolLM2 1.7B Instruct','qwen25-7b-instruct':'Qwen2.5 7B Instruct','qwen25-14b-instruct':'Qwen2.5 14B Instruct'}
order=['smollm2-135m','qwen25-05b-instruct','deepseek15','smollm2-17b-instruct','qwen25-7b-instruct','qwen25-14b-instruct']
gm={r['model']:r for r in gemv}; layers=[30,24,28,24,28,48]
table(['模型','层数','GEMV 次数每 token','峰值 RSS GiB'],[[model_names[k],L,int(gm[k]['gemv_per_token']),f"{float(gm[k]['max_rss_gib']):.3f}"] for k,L in zip(order,layers)],[3.05,.65,1.7,1.55])
p('该执行图每层有 Q、K、V、attention 输出，以及前馈网络 gate、up、down 共 7 个权重投影，最后还有 lm_head。因此预期次数为 7 × 层数 + 1。7B 为 197 次/token，8 个测量 token 共 1576 次；14B 为 337 次/token，共 2696 次。这些数字也被写入合同用于验收。')
h2('固定输入是为了比较同一件事')
p('模型先接收 55 个 prompt token，随后完成 8 次预热 decode 和 8 次测量 decode。上下文容量为 256，KV cache 用 FP32，CPU2 单线程，权重为 BF16，执行全部模型层。Teacher forcing 使用预先固定的后续 token，使两次运行不因采样分岔而执行不同输入。')
p('7B 的输入 A 与 B 长度相同、文本不同，用来检查短输入敏感性。不同模型的分词器不同，相同 token 数不保证相同文本长度。这里没有改变长上下文或并发数，不能推广为长上下文服务结论。')
source('R1','R2')

chapter(6,'科学计算负载如何理解')
p('这些任务使我们能在比大模型更清楚的数学结构下检查访存。ATAX、BiCG 和 GESUMMV 是改编的数值内核，不是完整科学应用的官方性能分数；BEM 加 GMRES 则包含真实求解过程中的多种步骤。')
table(['负载','数学操作与直观含义','本次规模'],[
 ['ATAX','先计算 t=A x，再计算 y=Aᵀt；做一次正向投影和一次转置投影','2048×3072；约 24 MiB 矩阵存储'],
 ['BiCG 内核','同时形成 q=A p 与 s=Aᵀr；双向矩阵向量乘，不是完整 BiCG 求解器','2048×3072；约 24 MiB'],
 ['GESUMMV','y=1.5Ax+1.2Bx；两套线性响应按比例相加','2048 与 4096；16 与 64 MiB'],
 ['BEM 加 GMRES','导体平板静电边界元问题；用迭代求解处理稠密线性系统','32768×32768；BF16 矩阵 2 GiB'],
], [1.3,3.5,2.15])
h2('BEM 与 GMRES 的分工')
p('BEM 将边界上的单元相互作用写成稠密矩阵 A。GMRES 要寻找让 A x 接近目标 b 的解：每次用 GEMV 生成新方向，再做正交化、残差评估和解更新。后几步仍在 CPU 上以双精度执行。因此“BEM 测量窗口”包含完整迭代工作，不能说只测 GEMV。')
p('矩阵初始化、构造转置和准备输入在测量之外；迭代中的向量精度转换、组合与 GMRES 辅助步骤在测量之内。前三类内核预热 8 次、测量 32 次；BEM 连续预热 8 次、测量后续 8 次。')
p('矩阵使用 BF16，按 32 项分组有序累加为 FP32；编译配置保持计算顺序。这里关注可比较的实现，而不是声称它达到 BLAS 库的最高吞吐。小规模参考输出和 BEM 保存状态有一致性验收，但没有新做一次完整大规模 FP64 精度认证。')
source('R3')

chapter(7,'GUPS 与 XSBench 为什么能形成对照')
p('大模型权重 GEMV 多次扫描规则数组。为了判断低翻译事件是否只属于这类访问，我们加入 Utopia 论文所用负载家族中的两种访问模式。这是原生负载子集分析，没有在 Xeon 上实现 Utopia 的地址映射机制。')
h2('GUPS 随机更新')
p('GUPS 对大型 uint64 数组随机选择位置，读出旧值、更新后写回。每个位置只有少量计算，访问位置却不断跳变，很容易跨页。本实现采用 128 条随机流，数组分别为 1 GiB 与 8 GiB，正式窗口固定 67108864 次更新，并用标量重放验证结果。它不是完整 HPCC 的官方 4N 计分流程。')
h2('XSBench 核截面查找')
p('核反应模拟需要按粒子能量查询材料的反应截面。XSBench 将这类工作简化为反复检索与插值：访问能量网格和核素数据，而非大规模矩阵乘。这里使用 355 种核素、unionized grid 的事件内核，两个网格规模对应约 1.002 和 8.787 GiB 受控数据。正式窗口固定 262144 次查找。')
table(['要隔离的问题','对照','目前可以回答'],[
 ['数据规模','GUPS 1 GiB 与 8 GiB','同类随机访问在不同规模下的变化'],
 ['页策略','各自的 4 KiB 与 THP','相同实现改变实际页覆盖后的效果'],
 ['访问方式','规则 GEMV 与随机更新或查找','不同负载家族的描述性差异'],
], [1.5,2.5,2.95])
p('约 9 GB 的 XSBench 大页条件未通过页覆盖验收，只有 4 KiB 正式结果。未运行 GraphBIG、DLRM、GenomicsBench 等其他 Utopia 负载，不能称为完整复现论文的 11 个负载。')
source('R4')

chapter(8,'一次测量从哪里开始到哪里结束')
p('ROI 是 Region of Interest，即真正关心的程序区间。我们要测稳定 decode，而不是模型下载、模型载入或启动成本。先把窗口讲清，才有资格比较计数器和运行时间。')
p('已保存环境为 Xeon 674X，Granite Rapids，28 核 56 线程；Linux 7.0.0-38-generic、perf 7.0.14。任务固定在逻辑 CPU2，SMT 同胞为 CPU30；没有独占机器、关闭 SMT 或锁频。它们是当时的实验配置，不是本次重新探测的系统状态。')
flow('roi',['载入模型与准备页面','处理 prompt 并预热 8 次 decode','开启测量并执行 8 次 decode','停止测量并保存原始记录','校验并形成统计结果'],['不计入 decode ROI','prefill 与预热均不计入','固定 teacher token；每步同步完成','末尾预测扫描与写文件在窗口之外','窗口错误则不能成为正式样本'])
caption('图 2  LLM decode 测量流程  科学计算采用对应的迭代边界')
h2('时间与计数器窗口的细微差别')
p('PerfWindow 在 enable 得到 perf 的 ACK 后开始 wall 计时，先停止 wall 再发送 disable。因此 PMU 区间略包住 wall 区间。getrusage 的前后读取又包住控制操作，缺页监控范围略宽。我们保留这个边界差异，不把两者称为逐周期完全相同。')
p('整段 decode 的 PMU 包含 attention 等全部窗口内操作。GEMV-only 则在每次目标算子入口与出口读取差值后求和，两者是不同的观测范围。7B 和 14B 的后者各有 24 次正式 PMU 运行，不表示有 24 个互不相同的模型。')
p('页策略的时间比较另做纯 wall 运行，避免以 PMU 运行的额外观测成本作为唯一时间依据。单线程、短窗口、未锁频、非独占服务器仍会带来波动。')
source('R6','R1','R2','R11')

chapter(9,'这些工具分别负责什么')
table(['工具或机制','在本项目中负责','不能据此宣称'],[
 ['llama.cpp 与 ggml','载入 GGUF、构建张量图、执行 CPU 算子','使用的是未改版官方最佳速度'],
 ['GCC 与 CMake','编译、链接并保留构建配置和版本','启用编译选项就一定执行该 ISA'],
 ['GDB 与反汇编','检查实际执行路径和指令','仅二进制含 AMX 就是 decode 用 AMX'],
 ['PMU 与 perf stat','硬件计数；进程外控制 ROI 和事件组','perf 能让真实 TLB 强制永远命中'],
 ['perf_event_open','程序内打开事件组，读算子边界差值','所有短区间都没有边界误差'],
 ['/proc 与 getrusage','观察页覆盖、RSS、swap、缺页和调度','RSS 等于动态工作集大小'],
 ['madvise 与 THP','局部请求与准备 2 MiB 大页','设置 HUGEPAGE 就已全部是大页'],
 ['Python 与 JSON CSV','组织实验、验收、复算指标、导出结果','脚本输出数字就自动有效'],
 ['Git 与 SHA256','保存版本关系与小文件一致性证据','哈希一致就证明实验方法正确'],
 ['Pin trace 与模拟器','记录并回放指令流；研究反事实硬件','模拟器跑通就等于真机加速'],
], [1.55,2.7,2.7],fs=9.5)
p('PMU 是硬件里的计数设施，perf 是 Linux 用来配置与读取它的工具。事件选择受具体 CPU 支持和计数器数量约束。我们将事件拆成多个组、重复运行，保存 enabled/running 时间；无法调度或缺失的事件不能填成 0。')
p('本次手册的生成工具是 Python、python-docx 与版式渲染工具，它们只整理证据，不属于被测 workload，也没有重新运行模型。')
source('R6')

chapter(10,'代码目录如何分工')
p('最值得先读的是独立真机仓库 xeon-llm-perf。配置描述“测什么”，C++ 驱动描述“执行什么与何时计数”，Python 描述“按什么顺序运行并接受什么结果”。不要只读最终 REPORT.md。')
table(['目录','核心文件','职责'],[
 ['configs/','events.json、phase-a-20261021.json、gemv-large-20261022.json','固定事件组、模型、窗口与运行范围'],
 ['src/','decode.cpp、perf_window.h','驱动模型和整段 ROI'],
 ['src/','gemv_counters.cpp、page_policy.cpp','算子差值计数与局部页面管理'],
 ['src/','utopia_gups.cpp、utopia_xsbench.cpp','随机更新与查找负载'],
 ['scripts/','experiment.py、gemv_profile.py、page_policy.py','构建、执行、资源检查与验收'],
 ['scripts/','phase_a.py、compare_gemv_translation.py、export_utopia_native.py','离线指标计算和报告导出'],
 ['vendor/ 与 tests/','保留来源、补丁、语义和边界测试','避免无法追踪的手改依赖'],
 ['reports/ 与 runs/','审阅报告与逐次执行证据','汇总可追溯到具体样本；runs 通常忽略进 Git'],
], [1.1,3.15,2.7],fs=9.5)
h2('两个容易找错的位置')
p('local.json 包含主机相关路径和资源配置，不是可直接跨服务器使用的公开配置。模型权重、构建产物和大 trace 不应塞入 Git；公开仓库保存来源、版本、合同与已批准的元数据。')
p('主 PIM 仓库根目录还保留较早迭代代码。理解 Stage533 时，应使用该阶段的源码快照与变更日志，不能因为根目录某个字段还写 latency=32，就断言最新后端也是固定 32 周期。')
source('R6','R8')

chapter(11,'沿着一个 decode token 读代码')
p('入口在 src/decode.cpp 的 main。它设置单线程 CPU、上下文容量与 KV 精度，载入固定 token 文件，初始化路由统计，再运行 prompt。测量只从第 9 次 decode 开始。下面是帮助阅读的伪代码，不是替代源文件的可编译片段。')
code('load_model_and_fixed_tokens()\nllama_decode(prompt); llama_synchronize()\nfor i in range(8 + 8):\n    if i == 8:\n        page_snapshot_before()    # 页面策略版本\n        perf_window.begin()\n    set_route_phase(i)\n    input = fixed_teacher_token[i]\n    llama_decode(input); llama_synchronize()\nperf_window.end()\nperf_window.save(8)\nvalidate_and_write_outputs()')
h2('四处决定了结果是否可信')
p('第一，固定输入避免两次采样走向不同文本。第二，llama_synchronize 确认本步计算完成，不能把异步工作漏到窗口外。第三，路由 phase 区分 prefill、预热和正式 decode，使算子筛选不会把 GEMM 算进 GEMV。第四，合同检查完整层数、token 数和预期 GEMV 次数，防止“跑得很快”其实因为少跑了工作。')
h2('Python 为什么还要检查 C++ 输出')
p('scripts/experiment.py 的 validate_workload 不只看返回码，还检查固定输入、8+8 窗口、KV 精度、CPU 路径、算子次数、溢出与错误状态。一个进程正常退出，不保证测量的是想要的工作。')
p('代码阅读锚点：decode.cpp 的 main；perf_window.h 的 begin、end、save；experiment.py 的 run_one 与 validate_workload。文件使用历史 PIM 命名是代码来源留下的痕迹，应以实际执行分支和 ISA 证据判断。')
source('R6','R2')

chapter(12,'perf 如何只记录目标窗口')
p('scripts/experiment.py 的 run_one 先检查资源，再建立控制管道和 ACK 管道，以 perf stat 启动驱动。--delay=-1 让计数器最初关闭；驱动在进入 ROI 时发 enable，退出时发 disable。等待 ACK 能避免“程序以为已经计数，但 perf 还没处理命令”的明显错位。')
code('perf stat --no-scale -x ";" --delay=-1 \\\n  --control=fd:CONTROL,ACK \\\n  -e "{cycles:u,instructions:u,指定事件:u}" -- decode ...')
p('这里是参数结构说明，CONTROL 与 ACK 是运行时文件描述符，不能直接复制为一个完整运行命令。:u 表示用户态事件；内核处理缺页的工作不靠这组事件覆盖，所以另外保存 wall 时间和缺页计数。')
h2('为何分组重复测')
p('硬件同时能容纳的事件数有限。如果 perf 对多组事件轮流调度，可能需要缩放计数。项目保存原始数值和 running 百分比，正式相关活动得到 100% running。不同事件组运行同一固定 workload，但它们仍是不同次实验，不可以把各组中位数任意拼成一条“精确总路径”。')
h2('从原始文件到可接受样本')
p('run_one 同时设置 CPU 亲和性、地址空间与超时约束，并采样启动进程树的 RSS 和 swap。parse_perf_text 解析分号 CSV，检查缺失、重复、不支持事件、运行时间与 running 比例。validate_workload 检查程序合同。任何一层失败都保留失败目录，而不是拿缺失字段填 0。')
p('高约束页对照还要求 ROI 零缺页与真实大页覆盖；GEMV-only 的合同允许并报告 minor fault，但不允许 major 或进程 swap。不同活动的门槛在正式运行前规定，因此不能把所有报告都称为“零缺页实测”。')
source('R1','R2','R6')

chapter(13,'GEMV 插桩到底包住了什么')
p('scripts/gemv_profile.py 在 ggml 的矩阵乘调度入口和出口插入 xeon_gemv_enter 与 xeon_gemv_leave。它校验原静态库来源，沿用原编译选项重编译调度对象，并链接为独立程序；原始程序保留。这样无需把整个模型改写成另一个 GEMV 基准。')
flow('gemv',['进入 MUL_MAT 调度函数','按 phase 形状与精度筛选','读入口计数和时钟','执行目标权重算子','读出口差值并按算子累加'],['补丁只添加成对边界','正式 decode 的 BF16 权重与单向量','首次登记算子在入口快照之前','包括窗口内的转换 调度 等待和计算','保存每算子 JSON CSV 及总量'])
caption('图 3  GEMV-only 的计数边界  它是算子区间而不是某一条乘法指令')
p('src/gemv_counters.cpp 用 perf_event_open 打开当前线程事件组，排除内核和 hypervisor，检查同一线程、无嵌套以及 enabled/running 差值。计数器可持续开启，但只有目标入口与出口之间的差值被累加。')
p('被统计时间包含权重算子内部的 F32 到 BF16 转换、调度、数据等待、点积、FP32 写回和相关 bookkeeping。因此 99% 说明优化权重算子具有覆盖面，不说明 99% 都是乘法，更不说明 99% 都是 TLB 等待。异步在途 walk 也可能跨越边界。')
p('64 次空边界用于估计读取开销，但不能覆盖全部插桩扰动，也没有从原始计数强行扣除。7B、14B gate 的整段 decode 中位耗时增加分别约 0.952%、0.220%；稀少的 TLB 事件仍须谨慎解释。')
source('R2','R7')

chapter(14,'大页对照与离线计算的代码逻辑')
h2('先使两臂可比 再确认页面真的改变')
p('src/page_policy.cpp 包装 ggml_aligned_malloc/free。较大分配使用 2 MiB 对齐的匿名映射，前后保留保护区，以便在 smaps 中准确识别。4k 臂局部 NOHUGEPAGE；THP 臂局部 HUGEPAGE，并在 prefill 之前请求 COLLAPSE。小分配仍走原分配器。')
p('两个条件使用相同匿名权重加载、相同算术二进制；差别是局部页策略。程序记录每块受控内存的 RSS、AnonHugePages、swap 和标志，要求权重大页覆盖至少 95%、4k 臂没有受控大页。请求失败或页覆盖不足，就不能宣称测到了 2 MiB 对照。没有改变全系统 THP 开关。')
h2('从文件到最终表格')
flow('evidence',['配置与输入合同','逐次原始 CSV 和 ROI JSON','检查完整性与验收门槛','同一次运行先算比率','按组取中位数与按对比较时间'],['固定源码 构建 精度 窗口 事件','同时保留页面与资源证据','CSV 和 JSON 计数必须一致','分母来自该次同一事件组','派生 JSON → comparison.csv → 报告'])
caption('图 4  数据处理链  每一层都应能回到上一层')
p('phase_a.py 的 metrics 函数逐次计算 CPI、PTW、WCPI 和路径代理；compare_gemv_translation.py 汇合旧四模型与新两模型；export_utopia_native.py 复查原始计数和完整配对。它们可以在不载入模型的条件下离线复算。report 脚本负责展示，不能替代前面的语义和门槛检查。')
source('R1','R2','R4')

chapter(15,'指标定义与一次完整手算')
p('设 I 为同次用户态退休指令数，C 为周期数，H 为一级未命中后 STLB 命中事件，W 为完成的需求 walk 数，A 为至少一个 walker 活跃的周期数。退休意味着指令最终提交；推测请求可能没有成为退休指令，因此不同事件不能按守恒关系机械相加。')
table(['指标','计算','含义'],[
 ['退休 STLB miss MPKI','1000 × (退休读 miss + 退休写 miss) / I','两分子必须来自同次合计事件组'],
 ['读 L1 miss 路径代理','1000 × (H + W) / I','可观察路径代理，不是精确 L1 miss 总数'],
 ['读 PTW PKI','1000 × W / I','每千条指令的完成 walk 数'],
 ['读 WCPI','A / I','活跃周期归一化，不是 stall CPI'],
 ['读 walker 活跃比例','100% × A / C','有 walker 工作的时间比例'],
 ['CPI','C / I','每条退休指令的平均周期数'],
], [1.75,2.55,2.65],fs=9.5)
h2('14B 的第一轮需求读遍历原始样本')
p('I=13814209183，C=54217482322，H=3828300，W=151519，A=26979407。这里是逐个 GEMV 累加后的数值，不是整个进程的计数。')
equation('读 L1 路径代理 MPKI','1000 × (3828300 + 151519)','13814209183',' = 0.288096043')
equation('读 PTW PKI','1000 × 151519','13814209183',' = 0.010968344')
p('同理，WCPI=0.001953019；活跃比例=0.049761453%；每 token 完成 walk=151519÷8=18939.875。MPKI 小于 1 并不等于没有 walk。WALK_PENDING / WALK_ACTIVE 表示活跃时平均在途数，不能直接叫作单次延迟。')
p('这些是一个样本，结果表则先逐次计算再取 3 次中位数。retired_combined 组必须使用自己的指令分母。读写分开的中位数不可相加冒充同次总值；WCPI 不可从总 CPI 中扣掉来预测 Oracle。')
source('R2');x=p('事件口径依据  ');link(x,'Intel Granite Rapids PMU 文档','https://perfmon-events.intel.com/platforms/graniterapids/core-events/core/')

chapter(16,'阶段 A 的页策略结果')
p('阶段 A 观察完整 decode。三个小模型使用已有页策略样本重新推导同口径指标；7B 的 A、B 是新增正式样本。它们共同使用同版 page-policy 二进制，但跨模型采集时点不同，横向只描述趋势。')
pm={(r['case'],r['policy']):r for r in phase}
pcases=[('smollm2-135m','135M A',-2.464),('qwen25-05b-instruct','0.5B A',3.036),('smollm2-17b-instruct','1.7B A',5.874),('qwen25-7b-input-a','7B A',4.263),('qwen25-7b-input-b','7B B',4.009)]
table(['条件','4k ms/token','THP ms/token','配对耗时减少','CPI 4k / THP'],[[label,f"{float(pm[k,'4k']['median_ms_per_token']):.3f}",f"{float(pm[k,'thp']['median_ms_per_token']):.3f}",f'{change:+.3f}%',f"{float(pm[k,'4k']['cpi']):.3f} / {float(pm[k,'thp']['cpi']):.3f}"] for k,label,change in pcases],[1.0,1.3,1.35,1.5,1.8])
p('耗时减少是每一对计算 1−TTHP/T4k，再对五对取中位数。不能用上表两个独立时间中位数相除来要求百分比完全相等。7B A 第五对为 6671158 与 6386734 微秒，所得 4.26349% 恰好是五对中位数。')
table(['条件','读 L1 路径代理 4k / THP','退休读写 STLB MPKI 4k / THP','读 PTW PKI 4k / THP'],[[label,f"{float(pm[k,'4k']['load_l1_miss_path_proxy_mpki']):.6f}\n{float(pm[k,'thp']['load_l1_miss_path_proxy_mpki']):.6f}",f"{float(pm[k,'4k']['combined_stlb_miss_mpki']):.6f}\n{float(pm[k,'thp']['combined_stlb_miss_mpki']):.6f}",f"{float(pm[k,'4k']['load_ptw_pki']):.6f}\n{float(pm[k,'thp']['load_ptw_pki']):.6f}"] for k,label,_ in pcases],[1.0,2.05,2.0,1.9],fs=9.5)
p('7B 两段输入都约快 4%，同时翻译事件下降；135M 时间反而增加，负值保留。大页还会影响布局和 cache，时间差不能全部算作 page walk 成本。五对的最小最大值也不是置信区间。')
source('R1')

chapter(17,'GEMV 是主要计算对象但翻译未必主导')
p('旧四模型 96 次 PMU 加上新 7B、14B 的 48 次 PMU，共覆盖六模型。下表沿用各自原始 mmap 加载路径，没有强制同一 4k/THP 配对，不与上一章的时间分母拼接。')
short={'deepseek15':'DeepSeek 1.5B','smollm2-135m':'Smol 135M','qwen25-05b-instruct':'Qwen 0.5B','smollm2-17b-instruct':'Smol 1.7B','qwen25-7b-instruct':'Qwen 7B','qwen25-14b-instruct':'Qwen 14B'}
table(['模型','GEMV ms/token','插桩 decode ms/token','GEMV 时间占比'],[[short[k],f"{float(gm[k]['gemv_ms_per_token']):.3f}",f"{float(gm[k]['instrumented_decode_ms_per_token']):.3f}",f"{100*float(gm[k]['gemv_fraction']):.3f}%"] for k in order],[1.5,1.7,2.0,1.75])
table(['模型','读 L1 路径代理','合计 STLB MPKI','读 PTW PKI','读 walk/token'],[[short[k],f"{float(gm[k]['read_l1_path_proxy_mpki']):.6f}",f"{float(gm[k]['retired_read_write_stlb_miss_mpki']):.6f}",f"{float(gm[k]['read_ptw_pki']):.6f}",f"{float(gm[k]['read_walks_per_token']):.1f}"] for k in order],[1.35,1.4,1.5,1.3,1.4],fs=9.5)
p('14B 的 RSS 大于 7B，但本组读 L1 路径代理、STLB MPKI 和 walk/token 并没有更高。因此数据不支持“不断加大模型就必然得到更高翻译压力”。算子布局、指令量、访问复用和运行条件仍可能影响结果；目前没有逐项隔离根因。')
p('GEMV 占比是每次运行先算 GEMV 时间/插桩 decode 时间，再汇总。7B、14B 正式窗口分别记录 9、15 个 minor fault，major 与进程 swap 为零。成功完成这组测量不代表修复了 14B 的页策略实验，也不代表已经测出 GEMV 专属的大页收益。')
source('R2','R7')

chapter(18,'科学计算结果与解释')
p('五个案例各有 7 个事件组、每组 3 次，共 105 次 PMU。下表时间取各案例 21 次 PMU 运行的中位数，与页策略的纯 wall 配对不是同一种时间采样。')
scases=[('atax-2048x3072','ATAX',4.196),('bicg-2048x3072','BiCG',4.208),('gesummv-2048','GESUMMV 2048',2.789),('gesummv-4096','GESUMMV 4096',11.393),('bem-32768','BEM 32768',375.912)]
# Names below are verified against the saved summary before use.
if set(k for k,_,_ in scases)!=set(science):
    raise ValueError('Scientific case names changed: '+str(list(science)))
table(['案例','读 STLB MPKI','写 STLB MPKI','ms/迭代'],[[label,f"{science[k]['retired_loads']['median']['mem_inst_retired.stlb_miss_loads.per_ki']:.8f}",f"{science[k]['retired_stores']['median']['mem_inst_retired.stlb_miss_stores.per_ki']:.8f}",f'{ms:.3f}'] for k,label,ms in scases],[1.8,1.8,1.8,1.55])
table(['案例','读 walk/迭代','读 PTW PKI','读 walker 活跃比例'],[[label,f"{science[k]['load_walk']['median']['dtlb_load_misses.walk_completed.per_iteration']:.2f}",f"{science[k]['load_walk']['median']['dtlb_load_misses.walk_completed.per_ki']:.8f}",f"{science[k]['load_walk']['median']['dtlb_load_misses.walk_active.percent_cycles_not_stalls']:.6f}%"] for k,label,_ in scases],[1.8,1.55,1.8,1.8])
p('读、写 STLB 来自不同事件组，因此这里保留分列，没有强行相加成总数。小内核 ROI 有少量 minor fault，BEM 为零；全部 major 为零，映射证据不含受控大页或 swap。')
h2('可以说到哪一步')
p('这些有序 BF16 参考实现的归一化 walk 和 walker 活动很低，不能据此断言科学计算普遍没有翻译开销。每迭代约 3312 万到 40.69 亿条 CPU 指令会显著影响 MPKI；若换成更快 BLAS、不同数据布局或随机稀疏矩阵，结论可能变化。')
p('ATAX 最早两次 ROI 约 218 ms，随后约 134 ms，指令数近似不变而周期数不同，所有样本保留。现有证据不足以归因于频率、cache、主机干扰或 TLB。')
source('R3')

chapter(19,'随机访问结果与论文比较')
table(['负载与页策略','STLB MPKI','读 PTW PKI','读 walker 活跃比例','wall ms'],[[r['name']+' '+r['policy'],f"{float(r['stlb_miss_mpki']):.6f}",f"{float(r['load_ptw_pki']):.6f}",f"{100*float(r['load_active_fraction']):.3f}%",f"{float(r['wall_ms']):.3f}"] for r in utopia],[2.0,1.25,1.25,1.4,1.05],fs=9.5)
p('GUPS 1 GiB、8 GiB 与 XSBench 1 GiB 的大页配对耗时减少分别为 22.095%、29.883%、14.150%。若用速度提高表达，则分别为 28.362%、42.619%、16.482%；时间减少与速度提高不能使用同一百分数。')
p('GUPS 1 GiB 大页的 walk 近乎消失，但 L1→STLB 路径仍活跃，说明大页不是 L1 全命中。GUPS 8 GiB 即使大页覆盖达到 100%，仍有高 STLB miss，不能拿该 THP 时间当作无 walk Oracle。约 99% 的读 walker 活跃比例也不意味着 99% 的 CPU 时间能被消去。')
h2('与大模型和 Utopia 的对照')
p('同台机器上，GUPS/XSBench 小页的 STLB MPKI 约 17—76，LLM 阶段 A 则约 0.02—0.09。这个数量级差异支持“访问方式决定压力的重要部分”，但不能把 MPKI 倍数当作性能损失倍数。')
p('Utopia MICRO23 在模拟器中选择高 TLB MPKI 的负载，报告基线平均约 39、最高约 77。我们的随机访问结果仍是数十量级，方向相符。然而论文与本机的 CPU、cache、输入、页混合、ROI 和 miss 计数对象均不同，不能计算仅由硬件变化造成的误差。论文机制约 24% 的速度提升，也不是我们测到的 THP 效果。')
source('R4');x=p('论文  ');link(x,'Utopia MICRO23 原文','https://arxiv.org/pdf/2211.12205')

chapter(20,'怎样估计关键路径上的 page walk 成本')
p('Walker 在工作时，CPU 可能同时进行其他计算。只有去掉之后能缩短总完成时间的那部分等待，才在性能关键路径上。于是 active 比例是一种忙碌程度，不能直接当成可去除的耗时。')
p('ASAP MICRO19 第 5.3 节用小数据集和大页显著压低 walk，再将时间差视为关键路径成本，结合其机制减少 walk 延迟的幅度估计收益。该部分讨论虚拟化环境；我们只能借用推理形式，不能照搬论文的成本百分数。')
equation('f_page','T4k − TTHP','T4k')
p('若额外假设时间变化全部来自关键路径 walk、THP 残余 walk 可忽略且其余因素不变，才可以用 f_page 近似 f_walk。设优化消掉该成本的比例为 r，则预期耗时减少为 r×f_walk，速度倍数如下。')
equation('速度倍数','1','1 − r × f_walk')
table(['条件','已测页策略耗时减少','假设 r=50% 的耗时减少','对应速度提高'],[
 ['0.5B A','3.036%','1.518%','1.541%'],['1.7B A','5.874%','2.937%','3.026%'],['7B A','4.263%','2.132%','2.178%'],['7B B','4.009%','2.004%','2.045%'],
], [1.0,2.0,2.2,1.75])
p('右两列是条件情景，不是实现 ASAP 后的测量，也不是被证明的严格上界或保证收益。135M 的负时间差保留为负结果，不解释为“负的可消除 walk 成本”。7B 页对照里读 walker 活跃比例仅约 0.055%，却有约 4% 时间差，更不能未经验证把后者全归于 walk。')
p('GEMV-only 尚无同版算子级页配对，所以不能把约 99% 占比乘另一个版本的约 4% 就称为实测 GEMV 翻译收益。后续需要算子级配对或严谨的模拟器 Oracle，并检查 PIM 改变计算与重叠后关键路径是否迁移。')
source('R4');x=p('论文  ');link(x,'ASAP MICRO19 第 5.3 节','https://homepages.inf.ed.ac.uk/bgrot/pubs/ASAP_MICRO19.pdf')

chapter(21,'未完成项与复现边界')
h2('14B 停止的原因')
p('14B 已运行全层模型。原页策略配对因 4 个 minor fault 不满足零缺页合同而停止；另开的独立 4k 活动在第 12 条出现 1 个 major fault，前 11 条有效记录保留。其中 5 次纯 wall 的中位数为 1826.153 ms/token，6 次 PMU 只有各组 2 次，不是计划中的 3 次。输入 B 仅准备，不能填造缺失样本。')
p('一次诊断未复现，未定位具体缺页对象。释放磁盘与 GEMV 另一次活动成功都不等于这个根因已修复。目前不能报告 14B 的 4k/THP 收益。')
h2('模拟器与真机进度分开')
p('Stage533 的 PIM 黑盒增加有限队列、固定组归属、每组计算占用、返回通路和 CPU 合并延迟。参考配置为 2 组、48 ns 纯计算、128 B 返回；48 ns 是建模假设，不是论文直接给出的整指令实测延迟。理想数据供给省略了 PIM 数据对 bank/总线的请求，已有 CPU 数据与 PTE 争用仍保留。结论应限定在这个假设下。')
p('Stage533 已有本地功能验收，但新大规模正式批次与 Linux/ASan 验收未完成。Virtuoso 的 baseline/L1/STLB Oracle 仅完成约 50k 合成 smoke；完整 LLM 采集链受 recorder 兼容性等问题阻塞。它们不能充当本手册真机数据的 Oracle 结果。')
h2('删除 trace 后还能复现什么')
p('按用户指令，旧 DeepSeek 长窗口的 mixed 与 native 两份 trace 共约 80.941 GiB 已删除，本地未完成传输的片段也已清理；没有完整本地备份。相关小型合同、标记、历史结果与校验记录保留。该旧 8 次预热加 32 次测量窗口若重放，须重新采集与转换。')
p('这次清理没有删除本手册所用真机 PMU 报告。手册可从小文件复算，不依赖旧大 trace。磁盘空闲量是有时点的资源快照，不能自动授权新实验或提高限额。')
source('R5','R8','R9','R10')

chapter(22,'工业界面试怎样讲项目')
h2('两分钟叙述示例')
p('“我研究 CPU 推理和数值计算中的地址翻译行为。先把问题限定为单线程稳定 decode，再建立从固定输入、ROI 控制、PMU 分组到原始证据校验的测量链。我进一步在 ggml 权重算子边界做差值计数，区分整段 decode 与 GEMV 的开销。”')
p('“结果显示当前 7B、14B 实现中 GEMV 占插桩 decode 时间约 99%，但这不等于翻译占 99%。7B 大页页策略对照有约 4% 的时间减少，而随机访问 GUPS/XSBench 的翻译压力明显更大。因此我没有只按模型大小推断瓶颈，而是结合访问模式、计数口径、每 token 绝对事件数和配对时间。”')
p('“工程上我保留源码版本、构建哈希、输入合同、原始 CSV 和失败记录，对缺失事件、swap、页覆盖和窗口错误做门槛检查。仍未完成的 14B 大页对照和完整模拟器 Oracle 会单独报告，不混进完成结果。”')
h2('根据岗位挑选重点')
table(['岗位方向','优先展示的能力','最适合带到现场的证据'],[
 ['系统与性能工程','从指标识别假设；控制观测扰动；定位范围','ROI 时序、perf 参数、原始计数手算'],
 ['推理与算子优化','GEMM/GEMV、数据复用、ISA 路由和算子覆盖','代码调用链、实际指令证据、GEMV 占比'],
 ['基础架构与平台','自动化验收、资源约束、版本与复现','合同、失败日志、导出器与 SHA256'],
 ['体系结构','解释硬件行为与模型边界','TLB/PTW 区别、有限资源模型、Oracle 设计'],
], [1.45,2.7,2.8])
p('简历表述建议：构建覆盖 6 种模型权重 GEMV 和多类科学计算的地址翻译测量流程，结合算子级计数、页覆盖校验和配对计时，辨析翻译压力与端到端收益。若非本人独立完成全部代码，应明确本人负责的模块，避免把团队或工具完成的工作表述为个人独立实现。')

chapter(23,'工业面试常见追问与回答')
h2('为什么不直接运行 perf stat 整个程序')
p('模型加载和 prefill 会稀释或改变 decode 事件。我们用程序内边界通过管道控制 perf，并单独保存缺页与时间；还检查固定输入与算子次数，确保测量窗口完整。')
h2('如何证明真正执行了 AMX 或 AVX')
p('编译选项或反汇编中出现指令都不够，需要结合运行时路由与 GDB 实际执行证据。本项目 prefill 确认 AMX BF16，decode 权重计算确认 AVX-512 BF16；不能把 prefill 的证据推广到 decode。')
h2('为什么 MPKI 低仍然值得研究')
p('MPKI 分母是所有退休指令，而非访存次数。14B 的一个 GEMV 样本仍有约 1.89 万次需求读 walk/token。是否值得优化最终看关键路径成本、潜在收益和方案成本，不能只由低 MPKI 或高绝对次数决定。')
h2('GEMV 占比高是否就是优化后一定大幅加速')
p('它说明优化覆盖面大，但实际收益取决于该算子内部可消除部分。按 Amdahl 定律，若仅加速总时间中比例 f 的部分 s 倍，总速度倍数是 1/[(1−f)+f/s]。TLB 优化只影响其中部分等待，不能把 f 直接取成 GEMV 的 99%。')
h2('怎样知道数据没有被统计脚本写错')
p('导出时重新解析原始 CSV，与计数 JSON 比较，检查事件完整、running、合同和配对，再逐次计算比率。用一条原始样本手工复算；保留负值和失败样本。自动化测试验证指标语义和协议边界，不能代替真实运行的验收。')
h2('如果继续做性能优化 会先改什么')
p('先补齐同一算术版本的算子级页配对，并增加足够重复、观察频率与干扰；再按热点和数据路径判断是否值得改布局、预取或算子实现。任何代码优化都需同版正确性和性能对照，不能用换了工作量的更快结果作证明。')

chapter(24,'申博面试怎样形成研究问题')
p('申博面试更看重能否把一个有趣现象转化成可反驳的假设。最稳妥的起点是：规则 GEMV 与随机查表在同机上表现不同；PIM 将改变 CPU 计算、数据搬运和地址请求节奏，因此真机低 MPKI 不能直接推出 PIM 翻译机制没有价值，也不能反向证明一定有价值。')
h2('可检验的假设')
table(['研究问题','拟做的对照','什么结果会削弱假设'],[
 ['PIM 加快计算后翻译是否进入关键路径','保持地址序列与正确语义，扫描 PIM 计算时间和组数；比较 baseline 与翻译 Oracle','Oracle 收益持续很小，翻译仍被隐藏'],
 ['收益来自哪一级翻译或缓存','分别设置 L1、STLB、PWC 与 PTE cache 层的 Oracle；独立记录请求','加速只来自错误的地址布局或缓存记账'],
 ['是否只对某类访问有效','规则 GEMV、跨页与随机访问；多个 footprint 与上下文','只在一个人为配置或极短窗口出现'],
 ['机制是否值得实现','记录覆盖率、准确率、污染、带宽与有限资源排队','收益被硬件开销或内存争用抵消'],
], [1.65,3.15,2.15],fs=9.5)
h2('如何回应论文贡献的追问')
p('“我目前的真机工作提供测量基础和负载差异证据，尚未证明某种新翻译机制的加速。下一步贡献需要包括明确机制、正确性条件、有限资源模型和同基线对照；Oracle 只能定位机会，不能替代可实现方案。”')
p('“PIM 数据流量可以在第一阶段采用理想供给假设，使研究集中在翻译；但必须说明省略了哪些 bank/总线争用，并用计算吞吐、组数、返回带宽和后续争用敏感性分析验证结论是否稳健。”')
p('面试时应主动说出最强的反证：14B 更大却没有更高 MPKI；135M 翻译事件下降却变慢；大页仍可能有很多 walk；当前没有完整 LLM Oracle。这些并不削弱严谨性，反而限定了真正值得继续研究的问题。')
source('R1','R2','R4','R8','R9')

chapter(25,'结果文件索引与复核路线')
p('证据日期为 2026年10月22日。真机快照 485a276，分支 codex/larger-model-perf-20261021；主仓库整理前快照 d1bd9e8，分支 codex/larger-native-budget-20261021。Virtuoso Oracle 交接点 aa0b578 不代表当前 HEAD，也未声称同步至用户 GitHub fork。')
x=p('GitHub 仓库  ');link(x,'xeon-llm-perf','https://github.com/fallsnow383hust-spec/xeon-llm-perf');x.add_run('   ');link(x,'pim-gemv-stack','https://github.com/fallsnow383hust-spec/pim-gemv-stack')
p('本地真机根目录为 C:/pim_gemv/standalone/xeon-llm-perf。下表路径均相对该目录；PIM 历史状态请看主仓库 docs/change-log。')
table(['问题','优先打开的结果目录或文件'],[
 ['4k 与 THP 的 decode 差异','reports/phase-a-2026-10-21/\nREPORT.md、comparison.csv、各条件 phase-a-metrics.json'],
 ['六模型 GEMV 与新大模型','reports/gemv-large-2026-10-22/\ncomparison/comparison.csv、模型目录逐算子 JSON/CSV'],
 ['最初 96 次算子实验','reports/gemv-only-2026-10-20/'],
 ['科学计算与每组计数','reports/scientific-2026-10-20/\nREPORT.md、summary.json'],
 ['随机访问与 ASAP 条件估计','reports/asap-utopia-2026-10-22/\nnative/formal、native/comparison.csv、decode-estimates.json'],
 ['14B 为什么没有页策略结论','reports/model14b-incomplete-2026-10-21/REPORT.md'],
], [2.05,4.9],fs=9.5)
h2('只读复核顺序')
p('先读 REPORT 的窗口和门槛；再找 comparison 行；回到该模型该事件组的逐次 JSON；最后对照原始 perf.csv、ROI、合同和页覆盖。确认分子分母同次、样本数完整，再做自己的图或统计。复制到新的输出目录复算，不覆盖历史报告。')
p('evidence-index.json 保存本次小文件来源与 SHA256；build_guide.py 保存生成逻辑。未重新扫描或 hash 模型和 trace。下面可打开原报告；主仓库清理日志若仍未推送，以本地记录为准。')
source('R1','R2','R3','R4','R5')

chapter(26,'PIM 仓库的代码与执行逻辑')
p('PIM 的目标是让计算靠近内存。它改变了指令与地址请求的路径，因此真机的计数器数据只能帮助选择负载和提出假设。主仓库把 trace 转换、翻译模型、CPU/PIM 完成时序和共享内存系统分开，以便逐层检查。下表应结合 Stage533 源码快照阅读。')
table(['模块','承担的任务','它与上一层的关系'],[
 ['integrations/llama_cpp','张量算子识别、参考计算、路由和标记','指出哪个操作可表示为 PIM 工作'],
 ['integrations/champsim 与 pimstack/','采集或转换 trace，解释张量地址与合同','将执行记录变成可回放请求'],
 ['native/mmu/','TLB、page walk、PWC 及相关策略','把虚拟页请求变成翻译完成事件'],
 ['native/champsim_stage3/pim_pipeline','组织 PIM 请求与依赖','等待翻译、源数据就绪和资源'],
 ['bounded_pim.h 与 .cc','有限队列、计算组、结果缓冲与返回','决定请求何时启动、何时结束'],
 ['shared_hierarchy 与 runner','共享层次、地址解码、配置与统计','给出归属和时序；校验运行范围'],
], [2.35,2.25,2.35],fs=9.5)
h2('一条指令何时才算完成')
p('逻辑顺序为：翻译与源寄存器就绪 → 等待目标执行组 → 数据准备 → 计算 → 等待并传输结果 → CPU 合并旧累加器 → 完成。组归属来自声明的布局及 PA 到 DRAM 的解码，不能临时挑一个空闲组；有限队列满时必须反压。')
p('参考配置中同组计算不重叠，不同组可并行；48 ns 在仿真设定的 2 GHz 下为 96 周期。32 个 FP32 结果为 128 B，抽象返回占用每通路 10 周期，CPU 合并再用 4 周期。只把 latency 改成 96，而不处理归属、队列和返回，无法解释指令何时真正完成。')
p('当前 data_cycles=0 表示理想数据供给，没有 PIM 数据 bank/行缓冲/总线请求，也没有向量复用模型。这种简化可以用于隔离翻译机制，但必须把未建模争用写进结论边界，不能声称完整 PIM 内存控制器已经被验证。CPU 完成条件补丁由 scripts/apply_bounded_core.py 对接。')
source('R8')

chapter(27,'实验批次与比较关系')
p('同一批原始数据可以被多份报告重新解释，所以报告数量不能当作实验数量。下表集中列出本手册的主要结果来源；gate 是正式采集前的验收，不能和正式性能样本混为一谈。')
table(['活动','已完成正式样本','对比目的与关系'],[
 ['科学计算真机','105 次 PMU','5 案例 × 7 事件组 × 3 次；观察规则访问'],
 ['首批 GEMV-only','96 次 PMU','4 模型 × 8 组 × 3 次；独立圈住权重算子'],
 ['7B 与 14B GEMV','新增 48 次 PMU','2 模型 × 8 组 × 3 次；旧 96 次未重跑'],
 ['三个小模型页策略','174 次\n144 perf + 30 wall','每模型 8 组 × 3 对 perf，加 5 对 wall'],
 ['阶段 A 的 7B A/B','新增 56 次\n36 perf + 20 wall','两输入各 3 组 × 3 对 perf，加 5 对 wall'],
 ['Utopia 家族原生子集','98 次\n63 perf + 35 wall','7 有效条件，各 3 组 × 3 次 perf、5 次 wall'],
 ['14B 页策略','未完成矩阵','11 个独立 4k 有效前缀；不能视为完整配对'],
 ['Virtuoso Oracle','仅合成 smoke','不是完整模型正式实验'],
], [1.75,1.8,3.4],fs=9.5)
p('阶段 A 还引用三个小模型的旧页策略数据；GEMV 新报告也重新派生旧四模型的指标。这两部分都不应再次加到正式运行总数中。本表不是主仓库所有历史 Stage 的总清单，也不把早期不同地址模型的模拟结果并入真机汇总。')
h2('让一次比较成立的最小条件')
p('数学工作量和输入相同；算术实现与精度相同；ROI 和预热相同；页与地址语义清楚；事件口径相同；分子分母属于同次运行；样本数量及失败处理预先定义。若其中一项变化，应单独命名并说明旧结果还能比较什么。')
p('本轮整理没有启动任何上表中的活动。文档表格从已保存 CSV/JSON 与报告生成，原件留在原目录，新的来源索引和生成脚本与 Word 同目录保存。')
source('R1','R2','R3','R4','R5','R9')

# Save an auditable small-file evidence index and validate worked examples.
checks={
 '14b_first_read_l1_proxy':1000*(3828300+151519)/13814209183,
 '14b_first_read_ptw_pki':1000*151519/13814209183,
 '14b_first_read_wcpi':26979407/13814209183,
 '14b_first_read_active_percent':100*26979407/54217482322,
 '14b_first_read_walks_per_token':151519/8,
 '14b_first_combined_stlb_mpki':1000*(125395+33967)/13813942117,
 '7b_a_pair5_time_reduction_percent':100*(1-6386734/6671158),
 'gups8g_first_combined_stlb_mpki':1000*(61655711+5110372)/876422955,
}
assert abs(checks['14b_first_read_l1_proxy']-.288096043)<1e-8
assert abs(checks['7b_a_pair5_time_reduction_percent']-4.26349)<1e-5
files=[]
for key,(title,path,url) in SOURCES.items():
    assert path.is_file(),path
    files.append({'key':key,'title':title,'path':str(path.relative_to(ROOT)).replace('\\','/'),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'url':url})
codefiles=['src/decode.cpp','src/perf_window.h','src/gemv_counters.cpp','src/page_policy.cpp','scripts/experiment.py','scripts/gemv_profile.py','scripts/page_policy.py','scripts/phase_a.py','scripts/compare_gemv_translation.py','scripts/export_utopia_native.py','scripts/scientific.py','scripts/utopia_native.py','scripts/verify_isa.py','configs/phase-a-20261021.json','configs/gemv-large-20261022.json','configs/utopia-native-20261022.json']
for key,path in list(DATA.items())+[(x,NATIVE/x) for x in codefiles]:
    assert path.is_file(),path
    files.append({'key':key,'path':str(path.relative_to(ROOT)).replace('\\','/'),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
index={'date':'2026-10-22','native_commit':'485a276752c1594863bb68d3ca9f1a77802155c7','parent_preparation_commit':'d1bd9e8','scope':'Read-only synthesis of saved results; no new experiments; no large data hashing','source_files':files,'numeric_checks':checks,'table_rows':{'phase_a':len(phase),'gemv':len(gemv),'utopia':len(utopia),'scientific':len(science)}}
(HERE/'evidence-index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
doc.core_properties.title='地址翻译实验结果与代码导读'
doc.core_properties.subject='大模型 科学计算 地址翻译测量 代码结构与面试准备'
doc.core_properties.author='PIM GEMV 实验项目'
doc.core_properties.keywords='TLB;PTW;GEMV;perf;llama.cpp;实验复现'
doc.save(OUT)
print(json.dumps({'docx':str(OUT),'bytes':OUT.stat().st_size,'paragraphs':len(doc.paragraphs),'tables':len(doc.tables),'source_files':len(files)},ensure_ascii=False))
