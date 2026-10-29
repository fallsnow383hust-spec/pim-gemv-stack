import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {FileBlob,PresentationFile} from 'file:///C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
import {finalizePresentation} from 'file:///C:/Users/feiya/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11618/skills/presentations/container_tools/artifact_tool_utils.mjs';

const ROOT='C:/pim_gemv/reports/workload-plan-ppt-20261030';
const SOURCE='C:/pim_gemv/reports/workload-progress-ppt-20261029/output/PIM地址翻译_工作负载选择与实验进展_20261029.pptx';
const SKILL='C:/Users/feiya/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11618/skills/presentations';
const PYTHON='C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe';
process.env.RUNTIME_NODE_MODULES='C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
const FINAL=ROOT+'/output/PIM地址翻译_工作负载选择与实验方案_6页精简版.pptx';
const FONT='Microsoft YaHei';
const C={navy:'#142D40',bg:'#FAFBFC',ink:'#172B3A',muted:'#566877',pale:'#EAF1F4',teal:'#007F83',border:'#D7E0E5',white:'#FFFFFF'};
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const sourceBytes=await fs.readFile(SOURCE);
if(sha(sourceBytes)!=='14070baf8c94dbfe2f09948b41b4623977ede52641bd2a5b0e33539bb1e7dba7')throw new Error('Source deck changed');
await fs.mkdir(ROOT+'/build/rendered',{recursive:true});
await fs.mkdir(ROOT+'/output',{recursive:true});
const p=await PresentationFile.importPptx(await FileBlob.load(SOURCE));
for(const s of p.slides.items.slice(6))s.delete();

function text(s,str,x,y,w,h,size=26,color=C.ink,bold=false,align='left'){
 const q=s.shapes.add({geometry:'textbox',name:'plan-text',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 q.text=str;q.text.style={fontSize:size,typeface:FONT,color,bold,alignment:align,verticalAlignment:'top',wrap:'square',autoFit:'none',insets:0};return q;
}
function base(i,title,subtitle){
 const s=p.slides.items[i-1];let a,b;
 for(const q of [...s.shapes.items]){
  const y=q.position.top;
  if(y>=35&&y<80&&!a)a=q;
  else if(y>=110&&y<145&&!b)b=q;
  else s.shapes.deleteById(q.id);
 }
 for(const t of [...s.tables.items])s.tables.deleteById(t.id);
 if(a){a.text=title;a.text.style={fontSize:43,typeface:FONT,bold:true,color:C.navy,autoFit:'none',insets:0};}
 else text(s,title,64,40,1152,72,43,C.navy,true);
 if(b){b.text=subtitle;b.text.style={fontSize:24,typeface:FONT,color:C.muted,autoFit:'none',insets:0};}
 else text(s,subtitle,64,118,1152,48,24,C.muted);
 s.background.fill=C.bg;
 text(s,'PIM 地址翻译研究',64,674,900,24,17,C.muted);
 text(s,`${i}/6`,1120,674,94,24,18,C.muted,false,'right');return s;
}
function table(s,values,widths,{height=320,font=25,rowHeights=null}={}){
 const t=s.tables.add({rows:values.length,columns:values[0].length,left:64,top:182,width:1152,height,columnWidths:widths,values});
 t.styleOptions={headerRow:false,bandedRows:false};t.borders.assign({fill:C.border,width:1,style:'solid'});
 for(let r=0;r<values.length;r++){
  t.rows[r].height=rowHeights?.[r]??height/values.length;
  for(let c=0;c<values[r].length;c++){
   const z=t.getCell(r,c);z.fill=r===0?C.navy:(r%2===1?C.pale:C.white);
   z.text.style={typeface:FONT,fontSize:font,bold:r===0,color:r===0?C.white:C.ink,alignment:'left',verticalAlignment:'middle',wrap:'square',autoFit:'none',insets:{left:13,right:12,top:7,bottom:7}};
  }
 }return t;
}
function notes(s,str,refs){s.speakerNotes.text=str+'\n\n来源：\n'+refs.join('\n');}
const L='C:/pim_gemv/reports/stage541-layer-sampling';
const S='C:/pim_gemv/reports/latpc-science-full-pages-20261029';

{
 const s=p.slides.items[0];
 for(const q of s.shapes.items){
  const y=q.position.top;
  if(y<210)q.text='PIM 地址翻译';
  else if(y<350)q.text='工作负载选择与实验方案';
  else if(y<490)q.text='为什么选这些负载，如何检验翻译优化';
  else if(y<630)q.text='目标应用：大模型 decode\n对照负载：LATPC 中的稠密科学内核';
  else q.text='1/6';
 }
 notes(s,'研究问题：PIM GEMV一次覆盖多个页面时，地址翻译在多大程度上限制完整应用性能，预取能改善多少。大模型decode提供目标应用，科学内核用于解释依赖和复用的影响。工作负载选择覆盖计算适配、工作集和访问模式。具体性能结论需要同负载配对与代表性验证。',[S+'/WORKLOAD_PROGRESS.md',L+'/PLAN.md']);
}
{
 const s=base(2,'大模型工作负载的选择依据','batch=1 decode 的权重投影包含大量 GEMV，与 32×32 PIM 指令适配。');
 table(s,[['选取的模型','为什么选择','实验角色'],['SmolLM2-135M\nQwen2.5-0.5B','提供较小权重工作集，\n观察不同页面数量下的翻译压力','已有 Xeon 真机对照'],['DeepSeek 1.5B／SmolLM2-1.7B\nQwen2.5-7B／14B','扩大工作集，同时观察\n模型结构和投影形状的差异','已有 Xeon 真机对照\n1.7B／7B 用于 PIM 校准'],['Qwen2.5-32B／72B\nLlama3.1-405B','覆盖更多层与更大的权重矩阵，\n检查 TLB 容量与页面复用的影响','大规模扩展目标\n当前已有功能地址验证']],[438,424,290],{height:336,font:24,rowHeights:[54,88,104,90]});
 text(s,'PIM 先用 1.7B／7B：已有完整真实 trace，可检验采样误差。',64,550,1152,47,29,C.teal,true);
 text(s,'同一模型内做严格配对。跨模型比较同时受层数、词表、矩阵形状影响。',64,615,1152,40,22,C.muted);
 notes(s,'完整名称：SmolLM2-135M、Qwen2.5-0.5B-Instruct、DeepSeek-R1-Distill-Qwen-1.5B、SmolLM2-1.7B-Instruct、Qwen2.5-7B-Instruct、Qwen2.5-14B-Instruct。已有真机数据观察压力，不作为PIM Oracle的baseline。本轮PIM校准仅使用1.7B与7B既有全层混合trace。32B/72B/405B功能地址序列验证覆盖，不等于真实时序推理。选择依据是GEMV适配、工作集与结构覆盖，不按测得收益挑模型。',[S+'/WORKLOAD_PROGRESS.md',L+'/PLAN.md','https://github.com/fallsnow383hust-spec/xeon-llm-perf']);
}
{
 const s=base(3,'科学计算负载的选择依据','参考 LATPC 的规则访存科学内核，用不同依赖和复用方式解释结果。');
 table(s,[['负载与本轮尺寸','核心计算','为什么需要这个对照'],['ATAX\n2048×3072','t = Ax\ny = Aᵀt','两次 GEMV 串行依赖，\n观察等待能否被其他工作覆盖'],['BiCG 内核\n2048×3072','q = Ap\ns = Aᵀr','两次 GEMV 产生独立输出，\n与 ATAX 比较不同数据依赖'],['GESUMMV\n2048² 与 4096²','y = 1.5Ax＋1.2Bx','两个矩阵共享同一向量，\n比较 16／64 MiB 矩阵工作集']],[310,322,520],{height:330,font:26,rowHeights:[54,92,92,92]});
 text(s,'同为稠密 GEMV，比较依赖、复用与工作集，解释翻译收益差异。',64,550,1152,72,28,C.teal,true);
 text(s,'使用 BF16／FP32 适配实现。LATPC 提供选负载依据，本轮尚未实现其硬件。',64,625,1152,33,21,C.muted);
 notes(s,'LATPC表3将ATAX/BiCG/GESUMMV列为规则高压力GPU负载。选它们因为适配32×32稠密GEMV且已有数值验收，不追求复现论文MPKI。ATAX/BiCG矩阵存储含预先准备的转置共24MiB，转置生成在ROI外。ATAX保留中间向量BF16转换。BiCG是双matvec内核而非完整迭代求解器；数学上两次GEMV无结果依赖，不表示软件执行必然并行。GESUMMV的CPU合并在窗口内。MVT本轮未实现，BEM/GMRES属于历史额外应用。GPU/PIM硬件与MPKI分母不同，不能直接相除。',['LATPC, MICRO2025, https://doi.org/10.1145/3725843.3756069，第9页/印刷页426表3',S+'/PLAN.md']);
}
{
 const s=base(4,'同一负载的四种翻译对照','固定 trace、地址布局、测量窗口和 PIM 计算资源，只改变指定翻译机制。');
 table(s,[['配置','翻译行为','比较目的'],['baseline','正常 TLB 与页表遍历','建立该负载自己的性能基线'],['PIM L1 Oracle','PIM 地址理想命中一级 TLB','估计改进 PIM 翻译路径的收益上限'],['PIM STLB Oracle','PIM 地址理想命中二级 TLB','估计消除 PIM 需求 page walk 的收益'],['步长预取器','pc_role_stride 预测后续页面','检验实际预取能兑现多少收益']],[260,418,474],{height:316,font:24,rowHeights:[52,66,66,66,66]});
 text(s,'LLM：全层 1 个 token 预热＋1 个 token 测量，并做整层样本对照。\n科学计算：8 次迭代预热＋32 次迭代测量，四种尺寸共 16 项正式配对。',64,531,1152,82,25);
 text(s,'full_pages 覆盖全部操作数页面。2 个执行组、96 周期计算、128 B 返回，CPU 普通请求机制不变。',64,625,1152,36,20,C.muted);
 notes(s,'每项使用自身同输入同布局baseline，不能混用旧matrix-base或别的模型。PIM计算和返回有限，CPU侧合并。PIM数据/PTE共享流量争用仍是已声明的抽象边界。两种Oracle收益不能相加。现有预取器并非LATPC硬件。Xeon 4KiB/2MiB页策略是背景证据，不能称理想TLB Oracle。科学迭代和decode token的单位不同。CPU翻译机制不变不等于干预后CPU的共享TLB状态与时序不变。',[L+'/PLAN.md',S+'/PLAN.md']);
}
{
 const s=base(5,'整层采样与代表性验证','用可完整回放的 1.7B／7B 校准，再评估向更大模型迁移的条件。');
 table(s,[['设计','具体做法','逻辑'],['统一选样','首末层＋中间三段各取一层\n入口和输出头完整保留','覆盖不同执行位置，\n选层规则在看结果前冻结'],['保留真实执行','层窗口包含全部权重投影、\nattention、KV 和普通 CPU 指令','保留依赖、重叠与页面复用，\n评估完整应用中的翻译开销'],['连续预热与重建','对比前 1／4 层连续历史\n保持全模型地址与物理布局','按实际指令量加权 CPI，\n估计总周期并对照完整回放']],[230,477,445],{height:328,font:25,rowHeights:[54,90,94,90]});
 text(s,'校准目标：周期误差 ≤2%，baseline MPKI 误差 ≤5%，walk 延迟误差 ≤10%。',64,545,1152,75,26,C.teal,true);
 text(s,'还需单独检查优化收益误差。完整周期接近，不足以证明微小加速比可信。',64,625,1152,36,22,C.muted);
 notes(s,'1.7B选1/5/12/19/24层，7B选1/5/14/23/28层。窗口从本层Q入口至下一层Q入口，末层至lm_head；入口与输出头补齐完整ROI。连续预热可跨token，保留真实历史。五层+入口+输出头=7单元，2模型×(4完整参考+7×2预热×4配置)=120项。各段实际指令数×样本CPI之和估计总周期，各配置分别重建后计算收益，不平均窗口加速比。收益误差阈值abs(sample-full)<=min(0.005,max(0.0005,0.2*abs(full)))；小于0.1个百分点的收益按当前分辨率记未确定。门槛为工程校准目标，不是普适定律。局部128输出试跑不能替代本校准。',[L+'/PLAN.md',L+'/POLICY.json']);
}
{
 const s=base(6,'实验逻辑与结论依据','把翻译事件、关键路径影响和实际优化收益连接起来。');
 table(s,[['要回答的问题','采用的比较','判断依据'],['翻译压力来自哪里？','不同模型规模与科学访存模式\n在统一指标口径下比较','页面数、L1/STLB MPKI、独立 walk\n及 PTE 在各缓存层的命中'],['压力是否限制性能？','同一负载 baseline 对比\nL1／STLB Oracle','周期减少和 IPC 变化\n区分频繁 miss 与实际执行等待'],['预取能改善多少？','步长预取对比 baseline\n并与同负载 Oracle 对照','实际收益、及时性、独立 walk\n及额外请求造成的影响'],['结论能推广到哪里？','采样对比完整回放\nLLM 对比科学内核','先报告采样误差，再解释\n不同依赖与工作集下的差异']],[305,418,429],{height:372,font:24,rowHeights:[56,79,79,79,79]});
 text(s,'LLM 检验应用价值，科学内核帮助解释机制，完整回放校准采样结论。',64,580,1152,69,28,C.teal,true);
 notes(s,'实验不预设所有负载都有正收益。高MPKI可能伴随较小周期损失，因为walk短或与计算重叠；额外预取请求也可能使性能变差。保留负收益和未达标校准，不按结果重新挑层。MPKI分母为ROI退休架构指令，单条PIM可覆盖多个页面，不能把不同定义下的PIM/GPU/Xeon MPKI直接比较。完整回放校准通过也不能直接证明所有超大模型、长上下文或MoE适用。',[L+'/PLAN.md',S+'/PLAN.md',S+'/WORKLOAD_PROGRESS.md']);
}

const sources=[];
for(const file of [L+'/PLAN.md',L+'/POLICY.json',S+'/PLAN.md',S+'/WORKLOAD_PROGRESS.md'])sources.push({path:file,sha256:sha(await fs.readFile(file))});
await fs.writeFile(ROOT+'/build/source-manifest.json',JSON.stringify({source_pptx:SOURCE,source_sha256:sha(sourceBytes),sources,slide_count:6,scope:'Selection and methodology; two result slides pending complete evidence.'},null,2));
const candidate=ROOT+'/build/candidate-v1.pptx';
await (await PresentationFile.exportPptx(p)).save(candidate);
for(const [i,s] of p.slides.items.entries()){
 const b=await p.export({slide:s,format:'png',scale:1});
 await fs.writeFile(ROOT+`/build/rendered/slide-${i+1}.png`,new Uint8Array(await b.arrayBuffer()));
}
if(process.argv.includes('--finalize')){
 const owners=[2,3,4,5,6];
 const r=await finalizePresentation({workspaceDir:ROOT,candidatePath:candidate,finalPath:FINAL,pythonExecutable:PYTHON,
 integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',
 layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit',...owners.flatMap(n=>['--require-native-table-slide',String(n)])],
 explicitTotalSlideCount:6,requiredNativeTableOwnerSlides:owners,requiredNativeChartOwnerSlides:[],fontPolicy:{basis:'reference',families:[FONT],referencePath:SOURCE,referenceSha256:sha(sourceBytes)},verifyArtifactToolImport:true,receiptPath:ROOT+'/build/final-validation.json'});
 console.log(JSON.stringify({finalPath:r.finalPath,sha256:r.finalSha256,bytes:r.byteCount,passed:true}));
 const fp=await PresentationFile.importPptx(await FileBlob.load(FINAL));
 await fs.mkdir(ROOT+'/build/final-rendered',{recursive:true});
 for(const [i,s] of fp.slides.items.entries()){
  const b=await fp.export({slide:s,format:'png',scale:1});
  await fs.writeFile(ROOT+`/build/final-rendered/slide-${i+1}.png`,new Uint8Array(await b.arrayBuffer()));
 }
 await fs.writeFile(ROOT+'/build/final-inspection.ndjson',(await fp.inspect({kind:'slide,textbox,table,notes',maxChars:100000})).ndjson);
}
console.log('completed six-slide revision');process.exit(0);
