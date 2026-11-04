import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {FileBlob,PresentationFile} from 'file:///C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
import {finalizePresentation,applyPresentationChartFont} from 'file:///C:/Users/feiya/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11618/skills/presentations/container_tools/artifact_tool_utils.mjs';

const ROOT='C:/pim_gemv/reports/llm-results-ppt-20261104/academic';
const EVIDENCE='C:/pim_gemv/reports/llm-results-ppt-20261104';
const SOURCE=EVIDENCE+'/output/PIM地址翻译_实验结果与miss规律_汇报版_20261104.pptx';
const SOURCE_SHA='af8671774054b3b5e455bf7e587f8d3cd9cf12a6d1b0f89e598c0e99f0d813d5';
const SKILL='C:/Users/feiya/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11618/skills/presentations';
const PYTHON='C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe';
process.env.RUNTIME_NODE_MODULES='C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
const FINAL=ROOT+'/output/PIM地址翻译_实验结果与miss规律_简洁学术版_20261104.pptx';
const FONT='Microsoft YaHei', N=19;
const C={navy:'#242B33',bg:'#FFFFFF',ink:'#303740',muted:'#69727D',pale:'#F2F4F6',teal:'#356A98',red:'#AE493E',white:'#FFFFFF',border:'#DFE3E7',grey:'#9098A2',blue:'#356A98',orange:'#B37A43'};
const D=JSON.parse(await fs.readFile(EVIDENCE+'/data/evidence.json','utf8'));
const P=D.patterns;
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
if(sha(await fs.readFile(SOURCE))!==SOURCE_SHA)throw new Error('Source template changed');
await fs.mkdir(ROOT+'/build/rendered',{recursive:true});
await fs.mkdir(ROOT+'/output',{recursive:true});
await fs.mkdir(ROOT+'/data',{recursive:true});
const p=await PresentationFile.importPptx(await FileBlob.load(SOURCE));
while(p.slides.items.length<N)p.slides.add({background:{fill:C.bg}});
const tableSlides=new Set(),chartSlides=new Set(),outline=[];
const refs={
 capacity:'C:/pim_gemv/reports/llm-seven-tlb-capacity/LAYER5.md',
 conflict:'C:/pim_gemv/reports/llm-tlb-conflict-burst/REPORT.md',
 queues:'C:/pim_gemv/reports/llm-translation-queues/REPORT.md',
 walkers:'C:/pim_gemv/reports/llm-walker-only/REPORT.md',
 prefetch:'C:/pim_gemv/reports/qwen-layer5-prefetch/REPORT.md',
 paired:'C:/pim_gemv/reports/llm-paired-pages/REPORT.md',
 final:'C:/pim_gemv/reports/stage541-layer-sampling/FINAL_REPORT.md',
 science:'C:/pim_gemv/reports/stage542-science-sampling/REPORT.md',
 pattern:EVIDENCE+'/data/miss-patterns.json',
 evidence:EVIDENCE+'/data/evidence.json',
 manifest:EVIDENCE+'/data/source-manifest.json'
};
function text(s,str,x,y,w,h,size=26,color=C.ink,bold=false,align='left'){
 const q=s.shapes.add({geometry:'textbox',name:'report-text',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 q.text=str;q.text.style={fontSize:size,typeface:FONT,color,bold,alignment:align,verticalAlignment:'top',wrap:'square',autoFit:'none',insets:0};return q;
}
function base(i,title,subtitle){
 const s=p.slides.items[i-1];let a,b;
 for(const q of [...s.shapes.items]){
  if(q.position.top>=35&&q.position.top<80&&!a)a=q;
  else if(q.position.top>=110&&q.position.top<145&&!b)b=q;
  else s.shapes.deleteById(q.id);
 }
 for(const t of [...s.tables.items])s.tables.deleteById(t.id);
 for(const ch of [...s.charts.items])s.charts.deleteById(ch.id);
 if(a){a.text=title;a.position={left:64,top:40,width:1152,height:72};a.text.style={fontSize:43,typeface:FONT,bold:true,color:C.navy,autoFit:'none',insets:0};}
 else text(s,title,64,40,1152,72,43,C.navy,true);
 if(b){b.text=subtitle;b.position={left:64,top:118,width:1152,height:48};b.text.style={fontSize:24,typeface:FONT,color:C.muted,autoFit:'none',insets:0};}
 else text(s,subtitle,64,118,1152,48,24,C.muted);
 s.background.fill=C.bg;
 // A single quiet page number replaces the previous repeated footer label.
 text(s,String(i).padStart(2,'0'),1125,675,90,24,17,C.muted,false,'right');
 outline.push({slide:i,title,subtitle});return s;
}
function table(s,values,widths,{x=64,y=182,w=1152,height=320,font=25,rowHeights=null}={}){
 const t=s.tables.add({rows:values.length,columns:values[0].length,left:x,top:y,width:w,height,columnWidths:widths,values});
 tableSlides.add(p.slides.items.indexOf(s)+1);
 t.styleOptions={headerRow:false,bandedRows:false};t.borders.assign({fill:C.border,width:0.5,style:'solid'});
 for(let r=0;r<values.length;r++){
  t.rows[r].height=rowHeights?.[r]??height/values.length;
  for(let c=0;c<values[r].length;c++){
   const z=t.getCell(r,c);z.fill=r===0?C.pale:C.white;
   z.text.style={typeface:FONT,fontSize:font,bold:r===0,color:C.ink,alignment:(r>0&&c>0&&/^[−+0-9][0-9.,% /×→+−]*$/.test(String(values[r][c])))?'right':'left',verticalAlignment:'middle',wrap:'square',autoFit:'none',insets:{left:13,right:12,top:7,bottom:7}};
  }
 }return t;
}
function note(s,body,keys){s.speakerNotes.text=body+'\n\n数据来源与口径：\n'+keys.map(k=>refs[k]??k).join('\n')+'\n全部小证据来源、大小和SHA256见：'+refs.manifest;}
function takeaway(s,str,y=555){text(s,str,64,y,1152,66,28,C.ink,true);}
function foot(s,str,y=630,size=19){text(s,str,64,y,1152,34,size,C.muted);}
function bars(s,categories,series,{y=184,h=350,w=1152,max=.10,min=0,major=.02,fmt='0.0%',labels=true}={}){
 const ch=s.charts.add('bar',{position:{left:64,top:y,width:w,height:h},categories,series:series.map((z,i)=>({name:z.name,values:z.values.map(v=>Number(v.toFixed(10))),fill:[C.grey,C.blue,C.orange][i]})),hasLegend:true,
 legend:{position:'bottom',overlay:false,textStyle:{fontSize:20,fill:C.ink}},
 barOptions:{direction:'column',grouping:'clustered',gapWidth:110},
 xAxis:{visible:true,textStyle:{fontSize:18,fill:C.ink},majorGridlines:null},
 yAxis:{visible:true,min,max,majorUnit:major,numberFormatCode:fmt,textStyle:{fontSize:18,fill:C.muted},majorGridlines:{fill:C.border,width:1}},
 dataLabels:{showValue:labels,position:'outEnd',numberFormatCode:fmt,textStyle:{fontSize:20,fill:C.ink}},
 chartFill:'none',chartLine:{fill:'none',width:0},plotAreaFill:'none'});
 applyPresentationChartFont(ch,{fontFamily:FONT});chartSlides.add(p.slides.items.indexOf(s)+1);return ch;
}
const pct=(v,n=3)=>(100*v).toFixed(n)+'%';
const cap=(m,c)=>D.capacity[m].find(r=>r.config===c).reduction;
const q=(m,mode)=>D.queue.rows.find(r=>r.model===m&&r.mode===mode);

// Redesigned academic cover. The previous deck is a content source, not a style template.
{
 const s=p.slides.items[0];
 for(const q of [...s.shapes.items])s.shapes.deleteById(q.id);
 s.background.fill=C.white;
 text(s,'PIM 地址翻译',76,170,1128,95,68,C.navy,true);
 text(s,'实验结果与 miss 规律',76,274,1128,85,50,C.navy,false);
 text(s,'容量、请求并行度与页面访问模式',78,382,1100,52,28,C.muted);
 text(s,'SmolLM2-1.7B / Qwen2.5-7B',78,527,1100,42,25,C.ink);
 text(s,'2026年11月4日',78,578,1100,36,23,C.muted);
 outline.push({slide:1,title:'PIM 地址翻译：实验结果与 miss 规律'});
 note(s,'建议汇报约15分钟。主报告14页，附录5页。研究对象是当前PIM模拟配置中的地址翻译开销。先区分容量与请求并行度，再报告真实miss序列的空间规律。PTE缓存行/2MiB区域统计来自已归档的完整第5层baseline。新模式统计尚未转化为新预测器性能结果。',['queues','walkers','pattern','final']);
}
{
 const s=base(2,'TLB 容量与请求并行度','TLB 保存已有翻译，MSHR 跟踪未完成请求，walker 执行页表查询。');
 table(s,[['资源','作用','原始配置'],['L1 TLB / STLB','一级 / 二级翻译缓存\n决定能保存多少条页号映射','64 / 1536 项'],['两级 MSHR','记录正在处理的 miss\n决定能接收多少个未完成请求','L1 4 项 / STLB 4 项'],['Page Table Walker','真正执行页表查询的单元\n受请求入口与访存资源共同限制','4 个 walker']],[320,560,272],{height:300,font:25,rowHeights:[52,84,84,80]});
 takeaway(s,'主要诊断窗口：完整第5层，包含 CPU 与 PIM 的真实混合执行。',520);
 foot(s,'统一指标：周期减少率 = 1 − 实验周期 / 配对基线周期。完整模型对照见附录。',625,22);
 note(s,'两个模型均采用第5层完整窗口，前1层连续预热，固定4KiB页面与Stage541物理布局。两模型baseline分别6,684,664和14,651,900周期。完整第5层不等于完整模型。主机并行执行多个独立仿真只缩短等待时间，并不改变模拟核数或模拟硬件。MSHR扩容与TLB条目扩容是不同干预，不能混称容量。',['queues','capacity','final']);
}
{
 const s=base(3,'扩大 TLB 能减少 miss，但总周期收益有限','完整第5层｜相同输入、地址布局和命中延迟，仅改指定的容量或相联度。');
 bars(s,['L1 128项','L1 256项','L1 全相联256项'],[
 {name:'1.7B',values:[cap('smollm17','128 / 1536'),cap('smollm17','256 / 1536'),.00804408]},
 {name:'7B',values:[cap('qwen7b','128 / 1536'),cap('qwen7b','256 / 1536'),.00347928]}
 ],{w:835,max:.01,min:0,major:.002,fmt:'0.00%'});
 text(s,'0.81%',950,238,265,76,52,C.blue,true);
 text(s,'1.7B 最大周期减少',952,319,262,65,24,C.muted);
 text(s,'0.35%',950,394,265,76,52,C.blue,true);
 text(s,'7B 最大周期减少',952,475,262,65,24,C.muted);
 takeaway(s,'全相联256项使 L1 miss 减少约92% / 94%，总周期仍只省0.80% / 0.35%。');
 foot(s,'单独将 STLB 扩到6144项：1.7B为 −0.0011%，7B为0。接近零收益，负值保留。');
 note(s,'图中前两组仅扩大L1，最后一组同时使用256项全相联L1；各自对原始baseline。STLB单独扩容的近零结果列于页下注。FA256将L1 miss从1,414,535降到109,898，7B从4,373,088降到259,585。少了很多重复查询，但独立权重页遍历几乎不减少。64项全相联的收益为+0.122%/-0.054%，说明不能把分组冲突消除直接等同于明显加速。本实验固定命中延迟，不计硬件面积、频率成本。',['capacity','conflict']);
}
{
 const s=base(4,'真正的权重页遍历，几乎都发生在首次遇到该页','统计独立 weight walk，保留预热历史；重复请求合并后只计一次遍历。');
 table(s,[['完整第5层','权重独立 walk','首次页 / 再次页','首次占比'],['1.7B','32,772','32,768 / 4','99.9878%'],['7B','113,797','113,793 / 4','99.9965%']],[264,270,350,268],{height:242,font:28,rowHeights:[58,92,92]});
 text(s,'“新页”可以来自同一个权重矩阵的后续列或分块，\n并不表示每一次都换了新的矩阵。',64,460,1152,80,29);
 takeaway(s,'在需要等待 walk 的 PIM 指令中，约94%涉及多个页面。',565);
 foot(s,'首次指本次预热＋测量历史中首次，不代表整个推理生命周期；计数范围不含普通向量页。');
 note(s,'1.7B全部独立PIM walk为32,772。7B全部独立PIM walk为113,893，其中113,797为权重、96为向量。权重新页占比很高，解释了为什么只留住旧翻译的TLB容量扩容作用有限，但不能据此排除并行性问题。多页等待占94.04%/93.97%，分母仅是需要等待walk的PIM指令，不是全部PIM指令。',['conflict']);
}
{
 const s=base(5,'MSHR 与 walker 协同扩容，收益明显','下图是逐项累加配置：每向右一步，都保留前面已做的修改。');
 const modes=['l16','s16','w16','mem16','io4'];
 bars(s,['L1 MSHR 16','加STLB MSHR16','再加 walker 16','再加 PTE槽 16','再加双端口 4'],[
  {name:'1.7B',values:modes.map(m=>q('smollm17',m).save_vs_base_pct/100)},
  {name:'7B',values:modes.map(m=>q('qwen7b',m).save_vs_base_pct/100)}
 ],{max:.10,major:.02});
 takeaway(s,'两级MSHR各16 + walker16：1.7B省5.09%，7B省7.49%周期。');
 foot(s,'PTE槽指并发页表访存数；“双端口4”指访存发射与回填端口各4。不是单独walker实验。');
 note(s,'严格累加消融：l16只改L1 MSHR；s16再改STLB MSHR；w16再改walker；mem16再改PTE并发事务槽；io4再改访存发射与回填端口。原始各MSHR/walker/PTE槽均4、两个端口均1。7B周期序列14,651,900 /14,493,093 /14,493,093 /13,554,151 /13,461,156 /13,460,598。walker步骤相对前一配置省6.4785%，相对原始baseline累计省7.4922%。PTE4cycle理想实验另省到9.5106%，这是Oracle，不画成可落地配置。',['queues']);
}
{
 const s=base(6,'单独扩大 walker 数量的消融','独立消融：只改 walker 数量，两级 MSHR 仍各4项，其余完全相同。');
 table(s,[['模型','4个 walker 周期','16个 walker 周期','实际峰值'],['1.7B','6,684,664','6,684,664','4 → 4'],['7B','14,651,900','14,651,900','4 → 4']],[200,344,344,264],{height:252,font:28,rowHeights:[64,94,94]});
 text(s,'新增的12个 walker 没有被用起来。\n前面的请求入口仍受限，后面的空闲单元无法独自解决堵塞。',64,470,1152,82,29);
 takeaway(s,'结论：单独扩 walker 不够，不能据此说并行性已经足够。',580);
 note(s,'2项完整层和3项短窗均已验收，cycle、walker忙周期及关键观测与配对baseline一致。实际walker峰值4是预热+测量全程峰值，不是单独ROI峰值。原两级MSHR均4，限制可进入的独立未完成翻译，增加可用walker不会自行增加输入请求。与上一页的累加实验合起来才形成正确因果解释。',['walkers','queues']);
}
{
 const s=base(7,'扩大 STLB 请求槽，只把排队搬到了下游','7B｜逐条选取每条PIM指令最后完成的页面，再拆分它的翻译等待。');
 const modes=['l16','s16','w16'];
 const av=m=>q('qwen7b',m).critical_stage_avg;
 table(s,[['平均等待 / 周期','L1 MSHR16','加STLB MSHR16','再加walker16'],
 ['等 STLB 请求槽',...modes.map(m=>av(m).stlb_mshr_wait.toFixed(3))],
 ['等 PTW 接收',...modes.map(m=>av(m).ptw_admission_wait.toFixed(3))],
 ['等空闲 walker',...modes.map(m=>av(m).walker_wait.toFixed(3))],
 ['完整运行周期','14,493,093','14,493,093','13,554,151']],[366,262,262,262],{height:320,font:25,rowHeights:[60,62,62,62,74]});
 takeaway(s,'7.907周期的STLB排队，变成4.208周期接收等待 + 3.700周期walker等待。',540);
 foot(s,'等待均值属于所选页面，不能相加当作整个模型损失；walker开始后仍可能等待PTE访存。',625,20);
 note(s,'L1 MSHR16和再加STLB16的总周期完全一致，所选页面总翻译阶段均值也同为118.604周期。只是STLB请求槽等待7.907102被搬到PTW admission4.207501和walker队列3.699601。walker16后选页总均值下降到76.664，L1 MSHR等待85.135降到49.850。PTE pending均值4.237/4.237/3.288是混合了命中与walk路径的选页均值，不能说每次walk只需这点时间。等待诊断与总周期干预应合看。',['queues']);
}
{
 const s=base(8,'预取要同时满足“猜中、尚未请求、来得及”','walk4：从已发生的矩阵walk学习步长转换，沿已学转换向前推4步，再尝试预取。');
 table(s,[['L1 MSHR','无预取周期','walk4 周期','周期减少'],['4 项','14,651,900','14,478,696','1.1821%'],['16 项','14,493,093','14,300,397','1.3296%']],[220,330,330,272],{height:208,font:27,rowHeights:[56,76,76]});
 text(s,'另一个短窗的一步预测检查：292个猜中的页中',64,425,1152,44,27,C.navy,true);
 table(s,[['270 个','21 个','1 个'],['已在当前指令的地址集合内','其他指令的需求已经发出','集合之外且需求尚未发出']],[384,384,384],{y:485,height:106,font:23,rowHeights:[46,60]});
 foot(s,'最后1个仅具备“可能提前”的机会，还未证明翻译能及时完成。此短窗统计不等于 walk4 的准确率。',625,19);
 note(s,'walk4只读取已经启动的矩阵需求walk，用64项有标签步长转换表和置信度在线学习，依已学转换向前预测4次；不读取未来trace。表来自7B完整第5层正式配对，每个MSHR配置使用自己的无预取baseline。MSHR4时需求walk113,893降到81,755，但增加39,508次预取walk，总walk从114,474升到121,844，说明需求miss下降不等于总流量下降。经典预取器的108项短窗筛选不是全部全层收益结论。292/336一步预测是另一短窗事后诊断：270当前指令已知，21其他需求已提交，1有正的需求提交领先；没有证明实际硬件看得到这些地址或可完成翻译。因此不能宣传86.9%有效预取率。',['prefetch','evidence','C:/pim_gemv/reports/qwen-layer5-prefetch/PLAN.md']);
}
{
 const s=base(9,'miss 的步长首先受矩阵列间距影响','完整第5层｜同一 PIM PC、同一矩阵、同一动态指令内，相邻权重 walk 的 VPN 差。');
 table(s,[['模型 / 列间距','常见 VPN 步长','该类指令内步长的占比'],['1.7B / 4 KiB','+1 页','100%'],['1.7B / 16 KiB','+4 页','100%'],['7B / 7 KiB','+1 / +2 / +7 页','15.0% / 44.4% / 40.6%'],['7B / 37 KiB','+9 / +10 / +37 页','9.1% / 2.7% / 88.2%']],[360,370,422],{height:340,font:25,rowHeights:[60,70,70,70,70]});
 takeaway(s,'+4页来自16 KiB列间距；更大的步长还受“哪些列刚跨入新页”影响。');
 foot(s,'这里包含一条PIM指令内部展开的地址，不是只看基地址；跨指令还会出现回跳。');
 note(s,'1.7B BF16列间距4KiB或16KiB，对应每列1或4页。7B列间距7KiB=1.75页、37KiB=9.25页，对齐相位每4列重复。初始遍历可能按相邻列产生1/2页或9/10页差；之后只有同一对齐相位的列进入新页，4列间隔表现为7页或37页。分母分别23,619、7,921、74,524和29,317个指令内相邻walk对，按PC和矩阵拆流，不把矩阵切换拼到步长里。这是已发生walk序列，不等于所有地址访问序列。',['pattern','conflict']);
}
{
 const s=base(10,'PTE 缓存行与 2 MiB 区域的分析口径','仍然使用4 KiB页的baseline，只把页号按更粗的空间单位分组。');
 table(s,[['粒度','本次定义','要观察什么'],['4 KiB 页','VPN = 虚拟页号','哪一页需要独立遍历'],['叶级 PTE 缓存行','每8个相邻VPN一组\n逻辑行号 = floor(VPN / 8)','同一行的8个位置\n按什么顺序被需要'],['2 MiB 区域','每512个相邻VPN一组\n区域号 = floor(VPN / 512)','是否一直向前\n还是在几个区域间往返']],[278,456,418],{height:320,font:25,rowHeights:[58,74,94,94]});
 takeaway(s,'看的是已发生的 miss 序列与空间复用，当前还没有新的预测器收益。');
 foot(s,'按walker开始时间排序；跨行/区域步长按PC与矩阵拆流。逻辑PTE行号不是实际物理地址。',625,19);
 note(s,'使用已验收的两个小型walk-events.tsv诊断文件，分别32,772和113,797条权重walk。已核对归档SHA。每PTE8项依据本模拟配置64B行/8B页表项，只统计叶级PTE的逻辑归组，不测PTE缓存本身miss率。2MiB空间分组与改成2MiB大页是两种不同实验。行内顺序跨PC聚合但按矩阵/行拆分，取每个页第一次出现，且仅保留8个位置齐全的组；行间/区域间相邻对按PC和矩阵拆分。',['pattern','manifest','conflict']);
}
{
 const s=base(11,'同一条 PTE 行内部，存在稳定但不同的访问顺序','0～7 表示一条叶级PTE行内的8个位置；以下只统计8个位置都被访问到的行。');
 table(s,[['模型 / 列间距','行内首次使用顺序','覆盖情况'],['1.7B / 4 KiB','0 1 2 3 4 5 6 7','3,070 / 3,070 行'],['1.7B / 16 KiB','1 5 2 6 3 7 0 4','1,008 / 1,023 行\n98.53%'],['7B / 7 KiB','例：0 2 3 5 7 4 6 1','共10种顺序\n此例1,440 / 10,077 行'],['7B / 37 KiB','0 1 2 3 4 5 6 7\n以及不同起点的循环移位','4,144 / 4,144 行']],[300,448,404],{height:360,font:25,rowHeights:[58,66,78,80,78]});
 takeaway(s,'同一行会分多次用到不同PTE，访问顺序随矩阵形状和对齐相位变化。',570);
 foot(s,'行内顺序跨PC合并后统计。覆盖率是事后模式占比，不是在线预测准确率。',635,19);
 note(s,'1.7B 16KiB还有15行边界模式1 2 3 0 4 5 6 7，不能省略成100%规律。7B 7KiB共有10种顺序，前5种各1,440行，每种仅约14.29%，不可宣称一个顺序统一预测全部。37KiB的4,144行是8种循环移位，起点0有1,036行，其余多为448，起点7有420。跨PC合并适合观察一条PTE行最终如何被用完，不等于单PC可直接看到完整训练序列。完整频数在miss-patterns.json。',['pattern']);
}
{
 const s=base(12,'PTE 行间呈现“分批向前扫描，再回跳”','7B / 37 KiB列间距｜同一PC、同一矩阵中，连续3条产生miss的动态指令。');
 text(s,'纵轴：相对逻辑PTE行号',64,169,650,30,20,C.muted);
 const ch=s.charts.add('line',{position:{left:64,top:205,width:1152,height:307},categories:Array.from({length:24},(_,i)=>String(i+1)),
  series:[{name:'相对逻辑PTE行号',values:P.qwen7b.example.flatMap(x=>x.pte_lines),line:{fill:C.teal,width:3},marker:{symbol:'circle',size:6,fill:C.teal}}],
  hasLegend:false,lineOptions:{smooth:false},xAxis:{visible:true,tickLabelPosition:'low',textStyle:{fontSize:16,fill:C.ink},majorGridlines:null},
  yAxis:{visible:true,min:-5,max:35,majorUnit:10,crossesAt:-5,textStyle:{fontSize:18,fill:C.muted},majorGridlines:{fill:C.border,width:1}},
  chartFill:'none',chartLine:{fill:'none',width:0},plotAreaFill:'none'});
 applyPresentationChartFont(ch,{fontFamily:FONT});chartSlides.add(12);
 text(s,'第1～8点：round 8          第9～16点：round 24          第17～24点：round 40',120,519,1090,35,22,C.muted);
 takeaway(s,'每批内部主要跨4～5条PTE行，下一批回到前面的行，取其中另一个页。',565);
 foot(s,'24次对应24个不同VPN，全部为首次权重页walk；省略了中间没有miss的指令。',635,19);
 note(s,'真实片段：PC0x72b533、矩阵band13、group0。round8相对行号0,5,9,14,18,23,28,32；round24为-1,3,8,13,17,22,27,31；round40为-2,2,7,12,16,21,25,30。每批8点是同一动态PIM指令的独立walk。图中不同批次不是相邻动态指令，中间命中指令没有进入walk日志。当前坐标是相对逻辑叶级PTE行号，不是页表实际物理缓存行地址。回到相同PTE行不等于重复访问同一VPN。模式体现+37页步长在除8后的+4/+5行，以及跨批回跳。',['pattern']);
}
{
 const s=base(13,'2 MiB 区域经常复用，跨区域也不总是向前','同一个7B片段：A、B是两个相邻2 MiB区域，表中每格是一条权重walk。');
 table(s,[['批次','1','2','3','4','5','6','7','8'],...P.qwen7b.example.map(x=>['round '+x.round,...x.regions.map(r=>r===0?'A':'B')])],[224,...Array(8).fill(116)],{height:238,font:27,rowHeights:[52,62,62,62]});
 table(s,[['全层，同PC同矩阵相邻walk对','1.7B','7B'],['仍在同一2 MiB区域','99.09%','95.28%'],['发生区域切换时，回到前一个区域','10.77%','42.66%']],[644,254,254],{y:450,height:156,font:23,rowHeights:[52,52,52]});
 foot(s,'7B的回跳比例为2,289 / 5,366次区域切换；不是占全部walk的42.66%。',635,20);
 note(s,'区域统计按PC和矩阵拆流，1.7B32,744相邻对中32,447同区，297切换含265次+1和32次-1；7B113,769相邻对中108,403同区，5,366切换含2,996次+1、2,289次-1、81次+2。负步长全部发生在跨动态指令边界。回到前一个区域指区域号差为-1。观察结果说明大区域有复用，但一个区域包含512页，区域相同远不足以决定下一个VPN。',['pattern']);
}
{
 const s=base(14,'结论与待验证问题','证据支持两条方向：翻译请求的并行处理，以及有时机约束的空间规律利用。');
 text(s,'1  旧映射保留不是主要收益来源',64,191,1152,44,30,C.navy,true);
 text(s,'权重walk几乎都来自新页。扩大TLB能降低miss计数，但完整层只省不到1%周期。',106,244,1090,64,26);
 text(s,'2  并行性确实重要，需要整条路径配合',64,324,1152,44,30,C.navy,true);
 text(s,'单独walker扩容为0收益；两级MSHR16 + walker16使7B完整层省7.49%。',106,377,1090,64,26);
 text(s,'3  miss 有结构，尚未证明能转化为及时预取',64,457,1152,44,30,C.navy,true);
 text(s,'PTE行内顺序、分批扫描与区域回跳都可复现；还需量化在线命中、领先时间和额外流量。',106,510,1090,80,26);
 foot(s,'这些是当前模型配置与完整第5层的结论；新消融和新模式尚未做完整模型性能外推。',635,20);
 note(s,'主报告结束。不要说工作集太大所以所有优化都没用，也不要把页表查询说成模型的绝对最大瓶颈。现有Oracle显示翻译改进有数个百分点的整体空间，队列实验证明并行入口与walker需协同。下一步科学问题是在严格只用过去可见信息时，按PC/矩阵相位利用模式能否产生尚未请求且足够提前的VPN，代价是多少。这里仅提出验证问题，不承诺已实现新预测器。',['queues','walkers','pattern','capacity']);
}
{
 const s=base(15,'附录：配置与结果验收范围','本次PPT仅汇总已有1.7B / 7B及科学负载，未运行新性能实验。');
 table(s,[['项目','固定内容 / 验收范围'],['模拟配置','full_pages；2组PIM；96周期计算；128 B返回\nL1 TLB 64项4路 / STLB 1536项6路；命中1 / 8周期'],['主报告窗口','完整第5层，前1层连续预热；同一trace与物理布局\n1.7B：65,536条PIM；7B：227,584条PIM'],['最近三组独立验收','容量冲突：8完整层 + 5短窗\n翻译队列：14完整层 + 8短窗；只扩walker：2完整层 + 3短窗'],['证据与边界','原始计数、SHA、资源、进程身份已核对\n保留负收益与失败证据；共享流量模型仍有抽象']],[290,862],{height:390,font:24,rowHeights:[56,84,84,84,82]});
 foot(s,'这里的“通过验收”指数据与执行可信，不代表每种优化有效，也不等于真机收益。',635,21);
 note(s,'最近三组小文件SHA数分别119、218、48；资源样本1,305、3,324、187；独立实验均有无残留核验。队列14正式项是2模型×7模式。各层baseline只在同配置与观察器等价性核验成立后复用；主报告旧layout不能与新大页layout交叉计算。PPT额外操作仅为读取小型已归档诊断、计算离线频数和制作可编辑图表。32B主线程状态不纳入本报告。',['conflict','queues','walkers','manifest']);
}
{
 const s=base(16,'附录：完整decode的大页对照','在新的配对物理布局中比较4 KiB / 2 MiB页，1个token预热、1个token完整测量。');
 table(s,[['模型','4 KiB 周期','2 MiB 周期','周期减少 / 加速比'],['1.7B','170,041,214','157,264,799','7.514% / 1.0812×'],['7B','447,905,974','405,793,888','9.402% / 1.1038×']],[190,300,300,362],{height:224,font:27,rowHeights:[64,80,80]});
 text(s,'PIM独立walk减少约99.4% / 99.2%。\n4 KiB下，STLB已有翻译理想提前放回L1：再省0.893% / 0.270%。\n2 MiB下，同一提前放回实验的周期收益为0。',64,449,1152,137,27);
 foot(s,'大页会同时影响CPU翻译；PIM Oracle仅改PIM路径。两者不可当作完全等价的干预。',635,20);
 note(s,'完整decode覆盖全部层，1.7B1,671,168条PIM，7B6,904,576条。独立PIM walk 835,681降至5,070、3,455,216降至26,606。4KiB提前放回周期168,522,396和446,696,202；7B向量walk增648，不掩盖变化。2MiB仍有4KiB边缘映射与初始并发重复walk，因此walk不为0。这组固定数据物理地址，对页表布局做配对设计，与Stage541旧layout基线170,047,991/448,658,956不同，严禁混算收益。提前放回是理想的resident-STLB映射提升，不是已落地预取器。',['paired']);
}
{
 const s=base(17,'附录：整层趋势接近，不代表所有采样都合格','Oracle = PIM翻译理想命中L1 / STLB；同窗口、同Stage541布局做配对。');
 table(s,[['模型 / 优化','完整第5层','完整模型'],['1.7B：PIM L1 / STLB Oracle','7.057% / 6.660%','7.143% / 6.507%'],['7B：PIM L1 / STLB Oracle','9.634% / 9.393%','9.507% / 9.265%'],['1.7B：pc_role_stride','1.622%','1.491%'],['7B：pc_role_stride','0.249%','0.057%']],[536,308,308],{height:306,font:25,rowHeights:[58,62,62,62,62]});
 text(s,'七单元加权校准：1.7B全部通过。\n7B的baseline与两种Oracle通过，预取收益两种预热均未通过。',64,521,1152,78,27,C.teal,true);
 foot(s,'7B收益误差 +0.095927 / +0.088763 个百分点，超0.05门槛，且中性分类失败。',635,20);
 note(s,'Stage541120正式+2等价性gate已独立验收。七单元是五个代表层加入口、输出头，按原始周期/计数加权，不平均速度比。两种连续预热采用报告中的w1与w4冻结定义。7B完整模型stride收益0.056976%低于0.1%中性门槛，样本夸大微小收益。Oracle趋势相近不能证明新walker配置或新PTE序列在全模型同样成立。',['final','evidence']);
}
{
 const s=base(18,'附录：科学内核的翻译收益更小，负值保留','完整参考：8次迭代预热 + 32次测量；表中均为相对自身baseline的周期减少率。');
 table(s,[['科学负载','PIM L1 Oracle','PIM STLB Oracle','pc_role_stride'],['ATAX 2048×3072','0.982%','0.251%','−0.112%'],['BiCG 2048×3072','0.553%','−0.288%','−0.029%'],['GESUMMV 2048²','2.086%','1.713%','0.279%'],['GESUMMV 4096²','1.737%','1.441%','0.163%']],[390,254,254,254],{height:324,font:25,rowHeights:[60,66,66,66,66]});
 takeaway(s,'miss很多，也不一定有明显加速空间。依赖、复用和等待重叠都要考虑。',550);
 foot(s,'176项 + 4 gate已验收；GESUMMV采样校准通过，ATAX / BiCG保留6项收益校准失败。',635,20);
 note(s,'科学负载完整参考页表遍历均值约13.70–14.84周期，而LLM完整baseline约63.25/57.89周期，不能只按miss率比较瓶颈。Oracle负收益在共享缓存、请求时序改变的模拟下仍保留，不为了获得正值重新选窗或改定义。GESUMMV两尺寸采样全过，ATAX/BiCG若干收益误差超限，不是原始数据无效。科学与LLM指令构成不同，MPKI分母必须明确后再比较。',['science','final']);
}
{
 const s=base(19,'附录：数据来源','各类实验分别保留原始计数、配置和归档证据。');
 table(s,[['问题','仓库内来源（reports/ 下）'],['容量、冲突与新页比例','llm-seven-tlb-capacity / llm-tlb-conflict-burst'],['MSHR、walker、PTE并行度','llm-translation-queues / llm-walker-only'],['预取与完整大页对照','qwen-layer5-prefetch / llm-paired-pages'],['完整模型及科学校准','stage541-layer-sampling / stage542-science-sampling'],['本次miss模式复算','llm-results-ppt-20261104/data/miss-patterns.json']],[358,794],{height:366,font:23,rowHeights:[56,62,62,62,62,62]});
 takeaway(s,'后续验证：利用已观察到的空间规律，提前准备尚未请求的新页。',574);
 foot(s,'最后一项是后续验证方向。当前PTE行/2 MiB统计是描述性分析，没有新预测器性能结果。',635,19);
 note(s,'本材料源数据快照时间与repo head保存在data/evidence.json。33个来源文件的路径、字节数、SHA256在data/source-manifest.json。离线复算脚本src/extract_data.py，PPT构建src/build_deck.mjs。原图表数字可从各报告和当前数据快照复核，图中百分比为cycle reduction，不是Cbase/Cnew的加速比。主报告限定完整第5层，完整模型、大页和科学负载使用各自同布局配对参考。',['manifest','evidence','pattern','queues','final']);
}

await fs.writeFile(ROOT+'/data/slide-outline.json',JSON.stringify(outline,null,2)+'\n');
await fs.writeFile(ROOT+'/build/notes.txt',p.slides.items.map((s,i)=>`SLIDE ${i+1}\n${s.speakerNotes.text}`).join('\n\n'));
const candidate=ROOT+'/build/candidate.pptx';
await(await PresentationFile.exportPptx(p)).save(candidate);
console.log('Exported candidate',candidate);
for(let i=0;i<N;i++){
 const b=await p.export({slide:p.slides.items[i],format:'png',scale:1});
 await fs.writeFile(ROOT+`/build/rendered/slide-${i+1}.png`,new Uint8Array(await b.arrayBuffer()));
}
const result=await finalizePresentation({
 workspaceDir:ROOT,candidatePath:candidate,finalPath:FINAL,pythonExecutable:PYTHON,
 integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',
 layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',
 layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit',...([...tableSlides].flatMap(i=>['--require-native-table-slide',String(i)]))],
 explicitTotalSlideCount:N,requiredNativeTableOwnerSlides:[...tableSlides],requiredNativeChartOwnerSlides:[...chartSlides],
 materializeLiteralChartWorkbooks:true,
 fontPolicy:{basis:'design',families:[FONT]},
 verifyArtifactToolImport:true,receiptPath:ROOT+'/build/final-validation.json'
});
console.log(JSON.stringify(result));
const final=await PresentationFile.importPptx(await FileBlob.load(FINAL));
await fs.mkdir(ROOT+'/build/final-rendered',{recursive:true});
for(let i=0;i<final.slides.items.length;i++){
 const b=await final.export({slide:final.slides.items[i],format:'png',scale:1});
 await fs.writeFile(ROOT+`/build/final-rendered/slide-${i+1}.png`,new Uint8Array(await b.arrayBuffer()));
}
console.log('Final rendered',final.slides.items.length);process.exit(0);
