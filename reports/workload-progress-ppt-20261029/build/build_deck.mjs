import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {FileBlob, PresentationFile} from 'file:///C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
import {applyPresentationChartFont, finalizePresentation} from 'file:///C:/Users/feiya/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11618/skills/presentations/container_tools/artifact_tool_utils.mjs';

const ROOT='C:/pim_gemv/reports/workload-progress-ppt-20261029';
const SKILL='C:/Users/feiya/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11618/skills/presentations';
const PYTHON='C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe';
process.env.RUNTIME_NODE_MODULES='C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
const TEMPLATE='C:/pim_gemv/reports/presentation-20261008/build/candidate-v3.pptx';
const SCI='C:/pim_gemv/reports/latpc-science-full-pages-20261029';
const LLM='C:/pim_gemv/reports/stage541-layer-sampling';
const C={navy:'#142D40',bg:'#FAFBFC',ink:'#172B3A',muted:'#566877',pale:'#EAF1F4',teal:'#007F83',red:'#BC302B',white:'#FFFFFF',border:'#D7E0E5'};
const FONT='Microsoft YaHei';
const p=await PresentationFile.importPptx(await FileBlob.load(TEMPLATE));
await fs.mkdir(ROOT+'/build/rendered',{recursive:true});
await fs.mkdir(ROOT+'/output',{recursive:true});

// Freeze only small evidence. Never read/hash model weights or traces.
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const evidence=[];
async function frozen(rel,src){
 const dst=ROOT+'/build/source-snapshot/'+rel;
 const b=await fs.readFile(dst).catch(()=>fs.readFile(src));
 await fs.mkdir(path.dirname(dst),{recursive:true});await fs.writeFile(dst,b);
 evidence.push({path:src,snapshot:rel,sha256:sha(b)});
 return JSON.parse(b.toString('utf8'));
}
const cases=['baseline','pim_l1','pim_stlb','pc_role_stride'];
const atax=[];
for(const c of cases){
 const dir=SCI+`/evidence/runs/atax-2048x3072-full-${c}`;
 const m=await frozen(`atax-${c}-metrics.json`,dir+'/metrics.json');
 const r=await frozen(`atax-${c}-result.json`,dir+'/result.json');
 if(m.retired!==7433187 || m.pim_instructions!==393216)throw new Error('ATAX ROI mismatch');
 atax.push(m);
}
const sciState=await frozen('science-state.json',SCI+'/evidence/state.json');
const llmState=await frozen('stage541-checkpoint.json',LLM+'/CHECKPOINT.json');
const baseline=atax[0];
for(const m of atax){
 if(m.layout_sha256!==baseline.layout_sha256||m.source_trace_sha256!==baseline.source_trace_sha256)throw new Error('ATAX identity mismatch');
 m.recomputed_reduction=1-m.cycles/baseline.cycles;
 m.recomputed_speedup=baseline.cycles/m.cycles;
 if(Math.abs(m.recomputed_reduction-m.cycle_reduction)>1e-12)throw new Error('reduction mismatch');
}
await fs.writeFile(ROOT+'/build/source-data.json',JSON.stringify({created_at:new Date().toISOString(),science_snapshot:sciState.time??sciState.updated_at??'2026-10-29T11:49:19Z',llm_snapshot:llmState.time,scope:'Presentation only; no simulator configuration or queue changes',atax,evidence},null,2));

function text(s,str,x,y,w,h,size=26,color=C.ink,bold=false,align='left'){
 const q=s.shapes.add({geometry:'textbox',name:'report-text',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 q.text=str;q.text.style={fontSize:size,typeface:FONT,color,bold,alignment:align,verticalAlignment:'top',wrap:'square',autoFit:'none',insets:0};return q;
}
function footer(s,i){
 text(s,'工作负载选择与实验进展  ·  2026-10-29',64,674,900,24,17,C.muted);
 text(s,`${i}/13`,1120,674,94,24,18,C.muted,false,'right');
}
function base(i,title,subtitle){
 const s=p.slides.items[i-1];
 // Keep original title/subtitle objects and their geometry; replace all obsolete body content.
 let titleShape=null,subShape=null;
 for(const q of [...s.shapes.items]){
  const top=q.position.top;
  if(top>=35&&top<80&&!titleShape)titleShape=q;
  else if(top>=110&&top<145&&!subShape)subShape=q;
  else s.shapes.deleteById(q.id);
 }
 for(const t of [...s.tables.items])s.tables.deleteById(t.id);
 if(titleShape){titleShape.text=title;titleShape.text.style={fontSize:43,typeface:FONT,bold:true,color:C.navy,autoFit:'none',insets:0};}
 else text(s,title,64,40,1152,72,43,C.navy,true);
 if(subShape){subShape.text=subtitle;subShape.text.style={fontSize:23,typeface:FONT,color:C.muted,autoFit:'none',insets:0};}
 else text(s,subtitle,64,118,1152,48,23,C.muted);
 s.background.fill=C.bg;footer(s,i);return s;
}
function table(s,values,widths,{y=182,height=330,font=25,x=64,w=1152,rowHeights=null}={}){
 const t=s.tables.add({rows:values.length,columns:values[0].length,left:x,top:y,width:w,height,columnWidths:widths,values});
 t.styleOptions={headerRow:false,bandedRows:false};
 t.borders.assign({fill:C.border,width:1,style:'solid'});
 for(let r=0;r<values.length;r++){
  t.rows[r].height=rowHeights?.[r]??height/values.length;
  for(let c=0;c<values[r].length;c++){
   const z=t.getCell(r,c);z.fill=r===0?C.navy:(r%2===1?C.pale:C.white);
   z.text.style={typeface:FONT,fontSize:font,bold:r===0,color:r===0?C.white:C.ink,alignment:'left',verticalAlignment:'middle',wrap:'square',autoFit:'none',insets:{left:13,right:12,top:7,bottom:7}};
  }
 }
 return t;
}
function callout(s,str,y=556,size=29){text(s,str,64,y,1152,73,size,C.teal,true);}
function note(s,str,y=625){text(s,str,64,y,1152,38,19,C.muted);}
function notes(s,body,refs=[]){s.speakerNotes.text=body+'\n\n来源与口径：\n'+refs.join('\n');}
const report=SCI+'/WORKLOAD_PROGRESS.md';
const latpc='LATPC, MICRO 2025, DOI https://doi.org/10.1145/3725843.3756069；第9页（印刷页426）表3。';

// 1 — Retain the reference cover's native text boxes and background.
{
 const s=p.slides.items[0];
 for(const q of s.shapes.items){
  const top=q.position.top;
  if(top<210)q.text='PIM 地址翻译';
  else if(top<350)q.text='工作负载选择与实验进展';
  else if(top<490)q.text='大模型采样与 LATPC 科学计算对照';
  else if(top<630)q.text='2026-10-29  ·  组会汇报\n已完成证据、进行中验证与结论边界';
  else q.text='1/13';
 }
 notes(s,'汇报目标：解释为什么选择这些大模型和科学计算负载、怎样做可校准的采样，以及目前真正得到哪些证据。状态快照来自10月29日晚的小型检查点，不代表全部队列已完成。',[report]);
}
// 2
{
 const s=base(2,'先明确：三条实验路线回答不同问题','目标：PIM GEMV 的地址翻译是否限制性能，优化能兑现多少周期收益？');
 table(s,[['证据路线','做什么','能回答什么'],['Xeon 真机','perf 计数＋执行时间\n4 KiB／2 MiB 页策略配对','真实 CPU 翻译压力；\n改变页策略后的实际效果'],['PIM 时序回放','真实 CPU/PIM 混合 trace\nfull_pages＋有限计算资源','完整访问页面的翻译开销；\nOracle／预取器的性能收益'],['大规模地址验证','32B／72B／405B\n权重投影的功能地址序列','覆盖范围、页面数和地址正确性；\n真实时序收益仍待验证']],[224,390,538],{height:350,font:25,rowHeights:[55,98,98,99]});
 callout(s,'工作负载 = 模型或内核＋输入＋精度＋执行方式＋测量窗口',555,28);
 note(s,'小页／大页效果不能直接叫“理想 TLB 收益”；功能地址验证也不是完整推理计时。');
 notes(s,'先把证据分开。真机不具备理想TLB开关；大页会同时改变地址映射、物理布局及缓存等因素。PIM结果依赖明确声明的硬件时序假设。功能地址序列验证地址生成，不给出真实模型吞吐。',[report]);
}
// 3
{
 const s=base(3,'大模型选择：覆盖规模，也保留结构差异','Xeon 已测六个模型；在同一模型内做配对，在模型之间观察趋势。');
 table(s,[['模型','规模位置','选择理由'],['SmolLM2-135M','小工作集起点','观察翻译事件少时，页策略是否仍影响计时'],['Qwen2.5-0.5B-Instruct','较小 Qwen','构成 Qwen 家族的规模起点'],['DeepSeek-R1-Distill-Qwen-1.5B','中等工作集','与 SmolLM2-1.7B 比较结构和投影形状差异'],['SmolLM2-1.7B-Instruct','中等工作集','已有完整 PIM trace，可承担采样校准'],['Qwen2.5-7B／14B-Instruct','较大权重工作集','增大实际常驻内存和遍历页面数']],[480,205,467],{height:348,font:23,rowHeights:[48,60,60,60,60,60]});
 text(s,'常用真机合同：全层 BF16 权重、F32 KV、context 256、单应用线程。\n8 次 decode 预热＋8 次测量；装载、页准备、prefill 在窗口外。',64,551,1152,73,25);
 note(s,'模型大小不是唯一变量：层数、词表、矩阵形状和指令量也会变化。');
 notes(s,'六个模型均来自既有Xeon实验。这里的8+8描述真机常用合同，不描述本轮PIM1+1校准。跨模型不是只改变参数量的严格因果实验；每个页策略或Oracle收益都使用自己的同版基线。',[report,'C:/pim_gemv/standalone/xeon-llm-perf/CHANGELOG.md','https://github.com/fallsnow383hust-spec/xeon-llm-perf']);
}
// 4
{
 const s=base(4,'当前 PIM 大模型：先校准，再扩展','用可以完整回放的模型检验采样，之后才评估向更大模型迁移的条件。');
 table(s,[['模型与输入','当前证据','下一步要证明'],['SmolLM2-1.7B，24 层\nQwen2.5-7B，28 层','已有真实完整混合 trace\n本轮使用 1 预热＋1 测量 token','整层样本能否重建完整回放的\n周期、翻译行为与优化收益'],['Qwen2.5-32B／72B\nLlama3.1-405B','功能地址序列已完成\n五层选择规则已冻结','取得真实时序输入；\n检查校准结论是否还能成立'],['DeepSeek 1.5B 等历史 PIM','保留旧 8＋8、长窗口结果\n地址模型与布局曾改变','只在兼容的合同与布局内比较，\n不能混用历史 baseline']],[350,390,412],{height:330,font:25,rowHeights:[54,92,92,92]});
 callout(s,'“32B／72B／405B 已做地址验证” ≠ “已测得模型加速比”',550,29);
 note(s,'完整页面翻译 full_pages 与旧矩阵基址模型，必须分别建立匹配的 baseline。');
 notes(s,'本轮采用真实完整trace的1.7B和7B作为校准对象。超大模型目前是全部权重投影的功能地址覆盖，不是实际运行模型取得的完整时间轨迹。不能把这些状态压缩成“都跑完了”。',[report,LLM+'/PLAN.md',LLM+'/POLICY.json']);
}
// 5
{
 const s=base(5,'128 个输出试跑：完整归约，局部输出','一条 PIM 指令：32 个输入 × 32×32 子矩阵，更新 32 个输出。');
 table(s,[['输入块推进','4 条 PIM 指令分别更新','迭代之间的关系'],['第 1 轮：x[0…31]','y[0…31]、y[32…63]\ny[64…95]、y[96…127]','每条指令生成一个 32 输出的部分和'],['第 2 轮：x[32…63]','仍是以上四组输出','继续累加到同一组 128 个输出'],['直到遍历全部输入维度','完成这 128 个输出的归约','没有计算矩阵其余输出；\n没有完整模型的层间执行历史']],[330,410,412],{height:332,font:25,rowHeights:[58,90,82,102]});
 callout(s,'这一轮验证：大尺寸地址与时序实现能运行。',550,30);
 note(s,'它尚不能代表完整矩阵或模型；代表性需要与完整执行对照，而不是凭“输出够大”判断。');
 notes(s,'用户关心每轮的计算粒度。这里每次推进的是32个输入，不是1个输入。四条32×32指令覆盖128个输出，下一轮继续累加。行主序/列主序改变物理连续方向和跨页覆盖，不必改变这里的逻辑tile遍历顺序。局部试跑只证明实现路径，尚未校准性能代表性。',[report]);
}
// 6
{
 const s=base(6,'整层采样：统一规则，不按收益挑样本','首层＋末层＋中间三段各取中间层；另保留完整入口和输出头。');
 table(s,[['模型','总层数','选中层（从 1 开始）','当前用途'],['SmolLM2-1.7B','24','1、5、12、19、24','真实 trace 校准'],['Qwen2.5-7B','28','1、5、14、23、28','真实 trace 校准'],['Qwen2.5-32B','64','1、11、32、53、64','规则冻结，时序输入待取得'],['Qwen2.5-72B','80','1、14、40、66、80','规则冻结，时序输入待取得'],['Llama3.1-405B','126','1、22、63、104、126','规则冻结，时序输入待取得']],[305,110,355,382],{height:346,font:24,rowHeights:[56,58,58,58,58,58]});
 text(s,'每模型共 7 个单元：5 个层单元＋入口＋输出头。\n先固定选样规则，再看测量结果；不能事后只留下收益高的层。',64,555,1152,75,27);
 notes(s,'首末层可能有不同的状态和边界行为，因此显式保留。中间分三段取中点用于覆盖执行位置，不等于已证明同段内完全同质。入口和输出头独立保留，防止层样本漏掉非重复部分。',[LLM+'/POLICY.json',LLM+'/PLAN.md']);
}
// 7
{
 const s=base(7,'怎样保留真实执行历史，并估计总周期','一个层窗口从本层 Q 投影入口开始，到下一层 Q 投影入口结束。');
 table(s,[['环节','保留什么','为什么'],['测量窗口','七个权重投影、attention、KV\n以及普通 CPU 指令','保留应用依赖和重叠机会，\n避免只测独立 GEMV'],['窗口前预热','真实连续的前 1 层或 4 层历史','让 TLB、缓存、预取器继承执行状态'],['地址与布局','全模型页面清单、原 VA\n同一物理布局与依赖','防止“缩小样本”同时缩小地址工作集']],[205,475,472],{height:300,font:25,rowHeights:[54,88,70,88]});
 text(s,'估计周期  Ĉ = Σ（该层段实际指令量 Nᵢ × 样本 CPIᵢ）',64,514,1152,48,31,C.teal,true);
 text(s,'分别估计 baseline 和优化配置的总周期，再求加速比。\n入口与输出头单独计入；不能直接平均各窗口加速比。',64,576,1152,70,25);
 notes(s,'连续预热可以跨越前一个token，不能复制一个小矩阵来代替真实历史。加权使用层段真实指令量，而不是层数等权。每种配置都独立重建周期，最后计算baseline/优化；MPKI和walk延迟也使用对应计数加权，不能平均百分比。',[LLM+'/PLAN.md',LLM+'/POLICY.json',report]);
}
// 8
{
 const s=base(8,'什么才算“样本可以代表完整模型”？','周期相近还不够；必须同时检查翻译行为和优化收益。');
 table(s,[['校准对象','预先固定的判据','防止什么误判'],['总周期','相对误差 ≤ 2%','样本整体执行成本偏离完整模型'],['baseline PIM MPKI','相对误差 ≤ 5%','时间碰巧接近，但翻译压力不相似'],['平均独立 walk 延迟','相对误差 ≤ 10%','页表缓存层级和延迟环境不同'],['优化周期减少量','严格限制收益误差；\n很小的收益单独标为难以分辨','1% 的周期误差，可能淹没\n远小于 1% 的真实优化收益']],[310,365,477],{height:340,font:25,rowHeights:[54,64,64,64,94]});
 callout(s,'当前：2 个入口 gate 已过；120 项校准中 3 项完成。',551,28);
 note(s,'截至 20:00：完成的是 1.7B 完整参考 baseline／L1／STLB，五层采样尚未判定通过。');
 notes(s,'工程判据来自Stage541冻结方案，不是普适定律。收益误差阈值为min(0.005,max(0.0005,0.2×|完整参考周期减少量|))，量纲为比例；低于0.001即0.1个百分点的效应标为难以分辨。需区分总周期相对误差和收益百分点误差。120=2模型×(4完整参考+7单元×2预热长度×4配置)。状态使用本PPT冻结的20:00检查点。',[LLM+'/PLAN.md',ROOT+'/build/source-snapshot/stage541-checkpoint.json']);
}
// 9
{
 const s=base(9,'科学负载：参考 LATPC，匹配 GEMV 指令','用可解释的依赖和复用模式，对照复杂的大模型 decode。');
 table(s,[['负载','计算含义','本轮输入／状态'],['ATAX','t = Ax；y = Aᵀt\n后一次 matvec 依赖前一次结果','2048×3072；双布局 24 MiB\n已完成四种配置'],['BiCG 内核','q = Ap；s = Aᵀr\n同一矩阵及转置产生两组输出','2048×3072；双布局 24 MiB\n是双 matvec 内核，不是完整求解器'],['GESUMMV','y = 1.5Ax＋1.2Bx\n两个矩阵共享向量，再在 CPU 合并','2048²／4096²；16／64 MiB\n用于比较工作集大小与向量复用'],['MVT','矩阵与转置分别做乘加','LATPC 中的候选；本轮尚未实现']],[213,475,464],{height:360,font:24,rowHeights:[54,84,84,84,54]});
 text(s,'选择依据：ATAX 的串行依赖、BiCG 的两组输出、GESUMMV 的共享向量。',64,563,1152,47,26,C.teal,true);
 note(s,'LATPC 是 GPU 论文；这里借鉴负载，采用 BF16／FP32 适配实现，未复现其硬件。');
 notes(s,'LATPC表3中ATAX/BiCG/GESUMMV/MVT列为规则高压力负载，GPU L2 TLB MPKI分别78.46/78.52/79.20/40.00。我们的尺寸、指令和分母不同，不能直接相除。ATAX中间向量有BF16舍入；转置在ROI前预备，工作集包含双布局。BEM/GMRES是已有额外应用，并非LATPC表3子集，本轮未加入。',[latpc,report,'C:/pim_gemv/stage517-scientific-v1-source/README.md']);
}
// 10
{
 const s=base(10,'科学计算对照：只改变翻译干预','4 种尺寸 × 4 种配置 = 16 项；短 gate 与正式性能统计分开。');
 table(s,[['配置','改变什么','要回答的问题'],['baseline','正常完整页面翻译','当前模型下翻译压力与运行周期是多少？'],['PIM L1 Oracle','PIM 翻译按理想一级命中处理','去掉更深翻译路径后，端到端上限多大？'],['PIM STLB Oracle','PIM 二级按理想命中处理','避免需求 page walk 后，收益多大？'],['pc_role_stride','现有按 PC／角色追踪的步长预取','可实现的预测是否减少等待并加速？']],[245,410,497],{height:320,font:24,rowHeights:[56,66,66,66,66]});
 text(s,'正式窗口：8 次真实科学迭代预热＋32 次测量，使用完整内核。\n每个负载用自己的同 trace、同布局、同 ROI baseline。',64,531,1152,78,26);
 note(s,'full_pages；2 组、96 周期计算、128 B 返回、CPU 合并。尚未实现 LATPC 预取／MSHR 压缩。',624);
 notes(s,'固定当前Stage537二进制及MMU配置；PIM计算和返回有限，PIM数据/PTE共享流量争用仍是抽象边界。CPU普通请求不接受PIM Oracle。四项1+1短gate全部通过后才开始16项8+32。首次gate只因验收字段读取错误失败，保留证据后修复并重验原始输出，未为性能重跑。',[SCI+'/PLAN.md',SCI+'/evidence/baseline-template.json',ROOT+'/build/source-snapshot/science-state.json']);
}
// 11
{
 const s=base(11,'首个完整配对：ATAX 的收益较小','同一 trace、布局与 ROI；32 次测量迭代，退休指令均为 7,433,187。');
 text(s,'周期减少（正值表示更快）',64,180,550,40,26,C.ink,true);
 const chart=s.charts.add('bar',{
  position:{left:55,top:226,width:565,height:308},
  categories:['L1 Oracle','STLB Oracle','步长预取器'],
  // Twelve significant digits preserve the measured precision and Excel workbook portability.
  series:[{name:'周期减少',values:atax.slice(1).map(m=>Number(m.recomputed_reduction.toPrecision(12))),valuesFormatCode:'0.00%',fill:C.teal,points:[{idx:0,fill:C.teal},{idx:1,fill:'#548B9C'},{idx:2,fill:C.red}]}],
  hasLegend:false,barOptions:{direction:'column',grouping:'clustered',gapWidth:100},
  xAxis:{visible:true,textStyle:{fontSize:19,fill:C.ink},line:{fill:C.border,width:1},tickLabelPosition:'low'},
  yAxis:{visible:true,min:-0.004,max:0.012,majorUnit:0.004,numberFormatCode:'0.0%',textStyle:{fontSize:18,fill:C.muted},majorGridlines:{fill:C.border,width:1}},
  dataLabels:{showValue:true,numberFormatCode:'0.00%;-0.00%',position:'outEnd',textStyle:{fontSize:23,bold:true,fill:C.ink}},
  chartFill:C.bg,plotAreaFill:C.bg,chartLine:{fill:'none',width:0}
 });applyPresentationChartFont(chart,{fontFamily:FONT});
 const labels=['baseline','L1 Oracle','STLB Oracle','步长预取'];
 const vals=[['配置','周期','加速比'],...atax.map((m,i)=>[labels[i],m.cycles.toLocaleString('en-US'),m.recomputed_speedup.toFixed(6)+'×'])];
 table(s,vals,[154,202,196],{x:664,w:552,y:182,height:330,font:22,rowHeights:[58,68,68,68,68]});
 callout(s,'L1：+0.9816%    STLB：+0.2514%    预取器：−0.1122%',559,28);
 note(s,'周期减少 = 1 − C优化/C基线；加速比 = C基线/C优化。结果保留负收益，尚不能推广到其他负载。');
 notes(s,'原始cycles：baseline21006353，L120800157，STLB20953533，prefetch21029931。每项393216条测量PIM指令、7433187条退休指令，所以IPC比值等于周期加速比。图表数据从已验证metrics逐项重新计算，采用原始计数而非从圆整百分比倒推。配对的source_trace_sha256、layout_sha256必须相同。该结果是确定模拟配置的一次完整回放，不是硬件重复抽样统计。',evidence.filter(x=>x.snapshot.includes('metrics')).map(x=>x.path)) ;
}
// 12
{
 const s=base(12,'怎样解释：miss 多，不等于关键路径损失大','本轮 ATAX：翻译事件明显，但理想 L1 的端到端收益不足 1%。');
 table(s,[['baseline 指标','ATAX 数值','解释'],['PIM L1 自然 tag miss MPKI','1,001.82','一次 PIM 可发出多个页面查询；\n每千条指令的 miss 可以超过 1,000'],['PIM STLB 自然 tag miss MPKI','26.45','反映该定义下的二级未命中频度'],['独立 PIM walk／平均延迟','196,608／13.73 周期','独立 walk 不等于所有等待请求；\n延迟不能直接乘成 CPU 总停顿'],['PTE 引用命中位置','L1D、L2\n无 DRAM 引用','PTE 主要在片上缓存命中；\n实际损失还取决于重叠与依赖']],[405,282,465],{height:352,font:24,rowHeights:[54,80,60,80,78]});
 text(s,'19:49 快照：科学 4/4 gate、4/16 正式完成；BiCG baseline 在跑。\n仍待：其余科学配对、LLM 采样校准，以及跨负载机制比较。',64,554,1152,75,26,C.teal,true);
 note(s,'计数分母为本 ROI 全部退休指令。Oracle 自然 tag miss 与干预后有效 miss 必须分别解释。',634);
 notes(s,'ATAX baseline PTE references：L1D98208、L298560，DRAM0、LLC0。这是模拟器归类，不能泛化所有负载。baseline合并等待计数与独立walk不是一一对应。比较GPU论文、真机退休读miss、PIM页面请求时，必须注明分子与分母；不能直接比较MPKI大小推断谁更有价值。Science快照11:49:19Z/北京时间19:49，4门限+4正式。',[ROOT+'/build/source-snapshot/atax-baseline-metrics.json',ROOT+'/build/source-snapshot/science-state.json',latpc]);
}
// 13
{
 const s=base(13,'工具、代码与下一步证据链','从真实执行到受控模拟，再到可复算的结论。');
 table(s,[['环节','工具／代码','产物与用途'],['真机测量','llama.cpp CPU＋perf','PMU、计时与页覆盖证据'],['真实执行捕获','Pin 混合 trace＋转换工具','指令顺序、访存与依赖'],['时序与翻译模拟','ChampSim 扩展 pim_ooo／MMU','翻译与有限后端的周期计数'],['代表性校准','stage541-layer-sampling','完整参考与采样误差验证'],['科学计算对照','latpc-science-full-pages-20261029','资源验收与原始结果导出']],[230,473,449],{height:340,font:23,rowHeights:[50,58,58,58,58,58]});
 text(s,'GitHub：fallsnow383hust-spec/xeon-llm-perf\nGitHub：fallsnow383hust-spec/pim-gemv-stack',64,545,1152,72,25,C.ink);
 note(s,'下一步重点：先完成采样校准与科学配对，再讨论向更大模型外推；未完成项不填加速比。');
 notes(s,'本报告的科学侧任务使用独立目录与CPU4，不改主Stage541队列、二进制或参数。全套报告来源见WORKLOAD_PROGRESS，PPT图表数值快照及生成代码可复算。核心方法论：先定义完整工作负载，再定义公平对照，最后验证样本代表性。工具名不是结果，必须把输入合同、原始输出、派生公式和结论边界连接起来。',['https://github.com/fallsnow383hust-spec/xeon-llm-perf','https://github.com/fallsnow383hust-spec/pim-gemv-stack',report,ROOT+'/build/source-data.json']);
}

await fs.writeFile(ROOT+'/build/deck-inspection.ndjson',(await p.inspect({kind:'slide,textbox,table,chart,notes',maxChars:180000})).ndjson);
const candidate=ROOT+'/build/candidate-v1.pptx';
await (await PresentationFile.exportPptx(p)).save(candidate);
for(const [i,s] of p.slides.items.entries()){
 const blob=await p.export({slide:s,format:'png',scale:1});
 await fs.writeFile(ROOT+`/build/rendered/slide-${i+1}.png`,new Uint8Array(await blob.arrayBuffer()));
 console.log('rendered',i+1);
}
const shouldFinalize=process.argv.includes('--finalize');
if(shouldFinalize){
 const final=ROOT+'/output/PIM地址翻译_工作负载选择与实验进展_20261029.pptx';
 const result=await finalizePresentation({
  workspaceDir:ROOT,candidatePath:candidate,finalPath:final,pythonExecutable:PYTHON,
  integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',
  layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',
  layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit',...[2,3,4,5,6,7,8,9,10,11,12,13].flatMap(n=>['--require-native-table-slide',String(n)])],
  requiredNativeTableOwnerSlides:[2,3,4,5,6,7,8,9,10,11,12,13],requiredNativeChartOwnerSlides:[11],
  materializeLiteralChartWorkbooks:true,
  fontPolicy:{basis:'reference',families:[FONT],referencePath:TEMPLATE,referenceSha256:sha(await fs.readFile(TEMPLATE))},
  verifyArtifactToolImport:true,receiptPath:ROOT+'/build/final-validation.json'
 });
 console.log('FINALIZED',JSON.stringify(result));
}
// The graphics runtime otherwise retains a background worker on this Windows bundle.
process.exit(0);
