# 2026-10-29 · Stage540 PIM采样、仓库核查与时序试跑

## 目标及纠正

用户要求采样获取保留PIM新指令的trace，送入ChampSim/Virtuoso验证地址翻译和预取器，并指出已有扩展。研究路线继续是CPU/PIM混合流，不需要重新选择CPU/PIM方向。

现场核查ChampSim已有full_pages PIM实现。另一聊天《TRAIL_MICRO26》2026-10-18 10:38的Virtuoso PIM讨论结尾明确为“当前已做的是可行性核验，代码尚未修改”；其后完成的CPU/TLB预取、BF16 CPU Oracle和名为pim_trace的ROI钩子不等于PIM ISA时序适配。本轮检查的三个Virtuoso目录未发现已验收的自有PIM reader/分组/完成反馈路径，不宣称覆盖所有未提供的仓库。此前让用户重新选路线的问题已纠正；没有改动另一项目的源码或运行任务。

## 来源、变更与版本

基点`ddd36b3febd4d1126f28049b5bcff95ade679015`，分支`codex/pim-vecmat-20261028`。原工作区其他未提交修改全部保留，不参与提交。

新增`experiments/stage540-sampled-traces/`的只读采样、完整VA清单、校验、mixed-v12转换、匿名内存回放、结果验收、报告及进程核查工具。模拟器未修改：使用Stage537隔离Release `pim_ooo`，SHA256 `97e5ad01f4d486433df196ce9aec8459a91b82dc1a00f0db2e7f47f4aa0aa739`；MMU SHA `2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2`。逐次核验二者。

输入为Stage536保留的完整24层1.7B、28层7B、1+1 decode原始逐指令捕获，共104,077,657及259,831,602条指令，BF16、F32 KV、context256、单应用线程。7B原capture-check的coverage pass和非数值认证边界保留。未下载模型，未重新执行推理，未为日志hash原大trace/GGUF。新采样输出有SHA与完整gzip CRC，原输入沿用stat身份、sidecar、小型合同与捕获验收证据。

每模型预先选四个锚点：前部Q、中部Q、末层Q、lm_head。每窗100万条前置指令、25万测量、1条前瞻，总计每模型5,000,004条。PC、VA、CPU精确宽度、PIM shape/slot/依赖保留；只按现有规则转换寄存器编号和event_seq。八个末条测量指令均非taken branch，前瞻不退休，内部taken branch后继PC保留；未来不满足条件会拒绝，而非静默改变ROI。

1.7B复用原完整VM_MAP和布局，共861,008页，布局SHA `29682c7622c728647cd38318c57dc043607e32b19eccb969d21777acf33a67f8`。7B完整扫描CPU/PC，合并全部394次GEMV范围，得到3,460,895页；所有样本使用同一全局清单，各对照核对相同物理布局SHA。没有把不同矩阵重定位到同一小范围。

## 已完成的试跑

八个候选窗口提取、独立验收、规范化完成。仅两个前部Q锚点窗口分别执行baseline、PIM L1、PIM STLB、pc_role_stride，共8项时序；这是诊断试跑，不是整decode或稳态实验。

| 模型 | baseline周期 | L1周期／加速 | STLB周期／加速 | 预取周期／加速 |
|---|---:|---:|---:|---:|
| 1.7B窗口 | 1,050,540 | 962,535／1.091430× | 967,510／1.085818× | 1,020,892／1.029041× |
| 7B窗口 | 1,008,610 | 895,975／1.125712× | 898,037／1.123127× | 1,008,464／1.000145× |

Oracle保留normal lookup统计，仅干预PIM翻译；预取器为已有pc_role_stride、PIM scope、distance=1，不是新算法或TRAIL。硬件为原full_pages、2组、96周期计算、128B返回和CPU合并；PIM数据/PTE共享争用仍被抽象。

baseline的PIM L1 tag MPKI分别893.048/1253.060，STLB为24.584/32.268，分母均为各25万条退休CPU+PIM指令；独立walk平均72.893/70.733周期。保存tag/effective、独立walk/合并等待、PTE references/transactions和预取timely/late等整数证据。Oracle无独立walk时均值为null，不补0周期。

10项边界/信息保真测试通过。8项分别验收退休数、PIM数、翻译/data守恒、cycle partition、96周期服务量、128B返回量、同输入/布局、Oracle零计时PIM walk、预取audited/issued/outcomes守恒。原始response、配置、源码哈希、资源采样在evidence中；小文件SHA见报告清单。

## 资源和失败记录

新服务器持久文件为0字节，memfd保存输入/配置/日志/结果后回传Windows；已有输入、二进制及布局只读。回放单实例CPU6，12GiB地址空间、RSS<8GiB、系统可用内存≥32GiB、进程swap=0、180秒/项。7B清单扫描CPU2、地址空间1GiB、RSS<512MiB、1800秒。观测回放峰值RSS约3.26GiB。最终核验8个子进程的完整命令、start_ticks、PGID/SID均无原任务残留。

服务器最终磁盘空闲约114.47GiB；未将其误报为满足旧115GiB线。没有改旧Stage539磁盘阈值，而是在已结束的旧阶段之外采用零新增持久文件的本轮方式；未删除数据或恢复Stage536/539。初次SSH受沙箱网络限制，按同一已授权只读动作通过权限审核后成功。没有模拟case失败或为获得正收益重跑。开发审查明确了Oracle normal lookup与预取outcomes对audited的计数口径，最终测试/验收覆盖。

## 结论边界和待办

现在已打通真实捕获PIM混合trace的采样时序链路。7B该窗口的L1 Oracle约12.57%加速，而当前步长预取器几乎没有周期改善，可继续分析原因；不能外推全模型。

完整VA清单不恢复历史TLB/PWC/PTE cache/预测器状态。仍待做预热收敛、完整前缀误差、更多阶段及权重；其余六个窗口尚未跑时序；32B/72B/405B真实trace尚未取得，旧功能地址流不能改名为真实trace；Virtuoso PIM适配仍待实现和验收。旧Stage539完整token结果不作本轮baseline。所有比率仅用同模型、同窗口、同布局的新baseline。

入口：[报告](../../reports/stage540-sampled-traces/REPORT.md)、[代码说明](../../experiments/stage540-sampled-traces/README.md)、[检查点](../../reports/stage540-sampled-traces/CHECKPOINT.json)。按用户授权普通commit/push，仅本轮小文件；实际同步回执随后追加。

同步回执：实验提交`22fe379cbb501a61f18bb308c7c50bd27123360b`已普通push至`codex/pim-vecmat-20261028`，随后`git ls-remote`与本地提交精确一致。只提交77个明确列出的本任务文件；70项源码/证据SHA在暂存区逐字节核验通过，大trace/模型和其他未提交修改均未入提交。原始Windows证据保留CRLF，局部gitattributes声明cr-at-eol以避免将行尾当作数据修改。
