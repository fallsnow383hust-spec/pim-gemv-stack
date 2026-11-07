# 2026-11-07：五级页表与1.7B/7B代表层六种Oracle准备

用户要求暂不做全模型，但将页表从四级改为五级，原Oracle尽量覆盖；明确选择截图最右CROSS的MSHR参数。隔离实现真实L5遍历、PWC、PTE物理布局、canonical检查及统计，保留可编译四级兼容模式。TLB MSHR4/4→8/16，缓存MSHR维持既有16/32/64，其他保留参数详见报告；不声称完整复现CROSS论文。

范围冻结为1.7B的1/5/12/19/24层、7B的1/5/14/23/28层及各自head_tail，前1/4层预热；24个窗口各baseline＋PIM L1/STLB/PWC＋PTE L1D/L2/LLC，共168项。新五级布局需要全部新baseline，旧四级结果保留且不混用分母。没有全模型参考、entry、预取/容量矩阵或32B新实验；原32B队列继续，未修改或终止。

源码来自冻结Stage537和Stage541流式runner，逐文件SHA见[清单](../../reports/pt5-oracle-20261107/source-manifest.json)。新五级binary SHA `3aee8d58efa701f584063215990ada518fd637178dae36777fc06557b82c4d18`，四级兼容SHA `f6608ed2fc2afc8279ff97b0a5a4d2ae2e97830f54a6800b7b40c99b16d411af`。原虚拟地址trace和全局页清单复用，没有模型采集、旧大输入重扫或hash。

126项C++检查通过；21KB原合成trace的新旧四级完整JSON相等；五级baseline和六Oracle七组门禁通过；10项本地检查通过。小门禁不算正式性能结果，当前0/168。初次漏.inc、链接库顺序和继承旧布局引用三个准备问题已定位修正，失败日志保留，没有正式case重跑。编译最高RSS约0.835GiB、最低整机可用约45.49GiB、swap0。

独立system.slice服务与tmpfs目录准备完成，等待本人sudo认证；随后先等待现有32B服务及工作进程退出，再做三次50GiB启动准入。正式单路CPU8/9、总RSS+RAM<8GiB、AS12GiB、零swap、整机内存/磁盘保留32GiB、RAM目录<512MiB；72小时服务绝对截止包含等待和审核，单case2小时。估计计算25–35小时，另加32B等待，尚无新五级模型性能结论。

为不争用主聊天Git索引，使用独立codex/pt5-oracle-20261107工作树发布，仅本任务小文件和本条CHANGELOG；不暂存主工作区其他改动或8行PPT索引。普通commit/push前核远端祖先，独立ls-remote精确HEAD后才确认。发布回执publication-prepared.json；失败明确记录本地已保存、GitHub未同步，不循环造提交。

[完整方案与边界](../../reports/pt5-oracle-20261107/REPORT.md) · [168项清单](../../reports/pt5-oracle-20261107/jobs.json) · [构建验证](../../reports/pt5-oracle-20261107/build-audit.json) · [门禁](../../reports/pt5-oracle-20261107/gate-evidence/small-gates-passed.json)
