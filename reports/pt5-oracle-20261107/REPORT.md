# 五级页表与六种 Oracle：1.7B/7B 代表层

准备及合成门禁完成；本人认证后的独立受保护服务已启动并现场核验，当前 **等待现有32B队列退出，正式0/168**，尚未启动任何正式case。固定72小时窗口为北京时间2026-11-07 14:10:38.997187至2026-11-10 14:10:38.997187，等待和审核计入、不重置。用户已选定最右侧CROSS的MSHR参数并要求五级页表及尽量覆盖原Oracle；正式前还须通过三次50GiB准入。详见[启动记录](../../docs/change-log/2026-11-07-pt5-six-oracles-running.md)。

本轮不是完整模型回放。SmolLM2-1.7B 固定选1/5/12/19/24层，Qwen2.5-7B选1/5/14/23/28层，均另含head_tail；保留前1层、前4层连续预热。24个窗口各跑新baseline和六种Oracle，共168项（24 baseline、144 Oracle），先84项warm1，再84项warm4。entry与全模型参考不运行，不能宣称新的全模型校准或全模型加速比。

六种Oracle：PIM L1 TLB、PIM STLB、PIM PWC、PTE最迟L1D/L2/LLC返回。PTE Oracle保留上层真实命中、排队、争用和正常TLB填充，不是固定4/14/40周期旁路；CPU普通翻译未被Oracle强制命中。原预取器、容量/并行度矩阵、pte4扩资源诊断、32B及更大模型不在本轮。

## 冻结配置与比较

- 页表真实4→5级；57位canonical地址检查，增加L5描述符、PWC、PTE地址布局和分层统计。每模型使用完整原全局虚拟页清单建立新五级物理布局，各窗口及Oracle布局SHA必须一致。
- L1 DTLB / STLB MSHR：8/16；L1D/L2/LLC MSHR：16/32/64。
- TLB容量64/1536、相联度4/6，walker4、walk发起1/cycle、PTE事务槽4等保持原值。PWC从根到叶的非叶缓存容量1/2/4/32、相联度1/2/4/4，探测2周期。
- 仅采用CROSS的MSHR参数并增加第五级，不宣称完整复现其CPU、缓存容量/延迟、12路STLB或PSC设置。参考论文：https://ease-lab.github.io/ease_website/pubs/CROSS_HPCA25.pdf 。
- CPU/PIM trace、PC/VA、指令依赖和全局页清单复用，未重采模型或扫描/hash旧大输入。新规范化头排除仅用于写回执的producer_result路径，确保同窗口七配置输入SHA完全相同；指令体转换保持原逻辑。
- 旧四级13/14或21/54等结果保留且仍有效于旧配置，不能作为本轮收益分母。新收益只用同模型/窗口/预热/五级布局baseline。负值原样报告。

## 实现和验证

来源为已冻结Stage537源码和Stage541流式runner，在本任务source目录隔离修改，主工作区native和现有32B代码/进程未改。四级兼容二进制SHA f6608ed2fc2afc8279ff97b0a5a4d2ae2e97830f54a6800b7b40c99b16d411af；五级二进制SHA 3aee8d58efa701f584063215990ada518fd637178dae36777fc06557b82c4d18。逐文件来源与输出SHA见source-manifest.json。

四级回归104项、四级布局11项、五级布局11项，共126项通过；包括五级冷walk确实读取5个描述符、跨L5前缀、canonical边界、CPU走原路径、权限检查和六Oracle真实返回。原21KB合成trace上，新四级与原冻结二进制的整个JSON输出精确相等；新五级baseline与六Oracle七组门禁通过。另10项本地验证覆盖源重现、168项配对、错误布局/缺L5/计数损坏拒绝及SSH嵌入Python无NUL。小门禁均不计正式结果。

编译峰值RSS896733184B，任务文件峰值25056458B，最低MemAvailable48845549568B，swap0。编译及门禁限CPU8、1GiB地址空间/总RSS+文件守卫；没有读取模型trace。

首次构建遗漏两个冻结.inc，补齐后发现链接库顺序问题，修复后重新编译通过；首个合成门禁误继承1.7B旧四级manifest引用，原冻结二进制正确拒绝，去除引用并生成新布局后通过。错误、原脚本和日志保留；没有正式case重跑。

## 运行、资源和交接

独立目录 /dev/shm/pim-pt5-oracle-20261107-v1；唯一服务pim-pt5-oracle-20261107.service已启动，system.slice/xfy，InvocationID 3834a5c7d8e64fbe91e35177190feb7f。正式1路，模拟CPU8、输入CPU9；总RSS+任务RAM<8GiB、任务RAM<512MiB、每进程AS12GiB、swap.max/current及VmSwap=0、整机内存/磁盘保留32GiB。仅准备代码及小证据留服务器tmpfs，不新建持久大trace。原32B运行结束之前不启动正式case。

服务实际启动起72小时绝对截止，等待、计算和本地审核均计入；单case2小时，不自动重试。服务等待Windows独立验收ACK才开始下一项，断开收集超过30分钟停止。Windows为一次有期限的收集/收尾进程，不创建聊天定时监测。

按24项历史同窗口baseline耗时乘七得到22.395小时；五级新时序和输入扫描差异尚无正式测量，暂估计算25–35小时，另加32B退出等待。以首批真实完成校正，不保证线性加速。

验收检查两子进程退出0、producer完整、原始计数守恒、五级布局/PWC、Oracle服务层、同窗口输入SHA、小输出SHA及资源。输出与acceptance逐项本地保存；终态保存服务器工作进程和收集进程真实退出证据，并普通commit/push独立分支codex/pt5-oracle-20261107，独立ls-remote精确HEAD后才标记同步。正式前不再次prepare/build，不重跑旧case，不操作32B服务。

准备阶段提交01443d72已本地保存，两次GitHub预检失败；失败回执保留。最新启动阶段发布状态以publication-running.json为准，只有独立ls-remote精确HEAD后才算同步。服务启动身份见handshake-verified.json、identity-verification-running.json和windows-live-running.json；滚动结果状态见CHECKPOINT.json和RESULTS.md。此处“等待32B退出、0/168”为启动核验时快照。
