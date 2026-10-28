# 2026-10-28 · 两种布局、大模型与大矩阵的规模扩展方案

用户目标：同时考虑行主序/列主序，探讨几十B至几百B大模型以及几万×几万科学矩阵；在服务器磁盘与内存有限的条件下，判断采样和其他实验方式是否可信。

## 范围及修改前后

当前分支`codex/pim-vecmat-20261028`，开始时HEAD为`c8a3e91bb21845a08a8807ff15b9039eefcdd56e`。此前建议沿用列主序并把行主序留作后续候选；本轮明确两者均进入后续研究矩阵，数学坐标仍为A[输入,输出]及`y_new=y_old+xA`。保留`codex/pim-matvec-20261028`参考分支，不改其实现或历史。

新增[规模与采样设计](../design/large-workload-sampling.md)和[可复算预算资料](../../reports/scale-sampling-20261028/inputs.json)，补充原[布局合同](../design/pim-vecmat-layout.md)的最新范围。没有修改模拟器、生产驱动、ROI、实际布局或资源限额，没有新增正式实验；原有工作区未提交源码改动不纳入本次提交。

## 依据与版本

- Qwen2.5-32B-Instruct官方config固定提交`5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，原文件663B，SHA256 `9c6772f138ef9e5b3d1c18f2c87e451bbc01f5f1a4eabb36f9bf4f53829b903e`。
- Qwen2.5-72B-Instruct官方config固定提交`495f39366efef23836d0cfae4fbe635880d2be31`，原文件663B，SHA256 `14ca217334fe0fd10148413592d68c99eeb33431ed89c1afa130fee560be2a29`。
- Llama 3.1-405B取Meta作者的`meta-pytorch/torchtune`构造函数`llama3_1_405b`；GitHub连接器返回源码blob `62a591b4b9da28f265c04d67ed8c9c81a5dadc64`。仅保存所需数值字段和来源，不复制模型权重。
- SimPoint官网/FAQ、SMARTS ISCA 2003原论文用于采样、加权及预热的方法依据；不挪用原论文精度作为本项目验收结果。SuiteSparse官网作为稀疏科学计算的候选来源，未下载数据集。
- 读取冻结Stage534的runner.cc、physical_layout.h和mmu.h：已有流式逐条trace入口，VM映射/物理布局/页表描述仍有逐页存储；小文件SHA256保存在budget.json。未hash大型trace/GGUF。
- 对照本地历史`standalone/xeon-llm-perf/reports/scientific-2026-10-20/REPORT.md`，确认已有32768² BF16 BEM/GMRES；读取asap-utopia-2026-10-22报告，区分GUPS/XSBench与稠密GEMV。历史报告未覆盖或重跑。

## 资源与验收

2026-10-28 15:57:41北京时间通过既有SSH身份只读查询disk_usage和/proc/meminfo：MemTotal 61.297GiB、MemAvailable 34.058GiB、磁盘空闲120.350GiB、系统swap已用4.417GiB。没有读取密钥内容、扫描目录或干预其他项目。系统swap不是本任务进程swap的证据，快照不是资源准入批准。

calculate_budget.py仅做整数算术、JSON读写和三个小源码哈希，不分配矩阵、不联网、不运行内核；6项算术断言全部通过。确认32768²/65536² BF16分别2/8GiB，一张32B/72B/405B典型FFN矩阵分别270/462/1664MiB；名义405B全部BF16参数约754.37GiB、4KiB页约1.978亿。预算排除KV/激活/副本，不能当总进程承诺。没有功能验收或性能采样完成项，亦无新增正式实验失败。

收尾检查：三份设计/日志的相对链接均存在，budget.json记录的输入SHA256与inputs.json原始字节相等，Git空白检查通过；预算资料目录仅12,254B。提交前暂存区为空。

## 方法与比较边界

将真机单算子、模型派生模拟、采样外推和完整推理分开。结构化生成省输入存储；连续窗口采样省详细模拟时间。必须保留不同层地址、跨token复用、相应容量的目标物理内存、PTE身份、有限资源和CPU/KV行为；当前按页显式元数据需要另行设计，不能宣称大逻辑地址空间零成本。

采样维护TLB/PWC/PTE缓存等历史，baseline/Oracle各自预热，同一窗口/映射配对；权重还原计数后取比率，先对可跑全量的小负载验证误差，尤其Oracle差值。不能每隔若干请求只留一条，不能以小矩阵重复执行冒充几百B的不同层。两种布局分别建立baseline，不以旧matrix_base_vector结果推算新完整页收益。

待办：完整页与两布局实现验收；实际shape算子资源预验收；按需地址/指令源及页表表示；采样校准和明确正式预算。上述是可 review 的方案，本轮不启动这些实验，不恢复Stage536。

## Git同步

仅提交本轮设计文档、容量脚本/JSON、日志与CHANGELOG。普通commit/push后以远端核验记录结果；不force push、不合并默认分支、不提交其他工作区改动。

提交前只读核验远端：vecmat为`c8a3e91bb21845a08a8807ff15b9039eefcdd56e`，与本地起点一致；matvec参考分支仍为`f6db533d8ef83f715ada9a8c5ecdac69c9ef48cf`。不存在本次需合并的远端更新；最终同步状态以本次push及后续远端核验为准。

首次同步记录：设计与预算本地提交`d1fd5a7`完成；普通push报`curl 52 Empty reply from server`及连接断开。随后ls-remote确认远端仍为c8a3e91，故首次尝试为“本地已保存、GitHub未同步”，没有把输出中的Everything up-to-date误判为成功。追加保留本失败证据后进行普通非强制重试，最终结果另以远端核验和本轮回复为准。

最终同步核验：失败记录提交4899aae后，以临时HTTP/1.1（未修改持久配置）普通非强制重试，仍报curl 52。再次ls-remote确认远端vecmat仍为`c8a3e91bb21845a08a8807ff15b9039eefcdd56e`。本轮方案和证据均已本地保存/提交，GitHub未同步；未强推、未改变认证、未创建替代远端提交。网络恢复后可普通push接续。
