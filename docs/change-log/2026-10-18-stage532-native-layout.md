# 2026-10-18 · Stage532 · 原生物理布局与对话交接

用户要求将数据页和页表页布局改用 ChampSim 的原生功能，随后要求生成可迁移归档，并从此在本地和 GitHub 同步保存修改日志。本次未启动新布局的正式大规模实验。

## 行为变化

原先 trace 转换器提供数据页 `VM_MAP`，自定义 MMU 用独立的高地址分配器建立页表页。现在新增显式 `physical_layout.policy=champsim`：直接调用项目固定版本 `VirtualMemory::get_pte_pa`、`va_to_pa` 分配各级页表和数据页，将地址导入既有 MMU 与单地址模型的完整访存范围排序表。

旧 trace 可直接复用：新模式只采用其中的虚拟页清单，明确忽略旧 PA；另支持无 PA 的 `VM_PAGES`。旧配置默认 `trace`，保持历史结果可复现。新单地址八组配置显式选择原生布局。

固定分配顺序为 `(ASID, VA)` 排序、每页先 PTE 第4/3/2/1级再数据页。各组共享一个带 SHA256 的布局清单；不以不同 oracle 的运行时序分别决定物理布局。null seed 使用原生不打乱的空闲表，指定 seed 使用原生排列。

这调用原生分配算法，但不声称复现 stock ChampSim 的运行时分配时序，也不读取 OS 的真实物理映射。范围为四级页表、4KiB 数据页、低半部 canonical 用户 VA；大页、推断的物理共享别名及其他范围明确拒绝。

## 保留的正确性

Stage531 的 TLB/PWC/PTE oracle 计时及回填逻辑保留。TLB/PWC 先查真实有限表并更新 LRU；PWC 的叶 PTE 仍真实访存；PTE oracle 保留上层真实命中和正常回填。目标层 miss 强制返回，不能用旧固定4/14/40周期旁路解释。

新接口补上两项兼容处理：物理根页表地址0合法；单地址模型的功能排序表必须导入与需求 MMU 相同的原生映射。

## 版本与位置

- 新源码：`stage532-champsim-layout-v1-source/`。
- 构建/小规模验收驱动：`stage532-champsim-layout-v1-driver-source/`。
- 本地详细证据：`reports/stage532-champsim-layout/REPORT.md`、`LOCAL_VERIFICATION.json`、`SOURCE_CHANGES.patch`。
- 本地交接：`reports/handoff-20261018-stage532/HANDOFF.md`、`NEW_CHAT_PROMPT.txt` 和同目录 ZIP/SHA256。
- 本地日志：根 `CHANGELOG.md`；未来执行规则：根 `AGENTS.md`。
- Release 二进制 SHA256：`c7d5b0448ae0757d54bf4cb53222804ef63626dc47eb6017aa622d321512ae62`。
- 小样本布局 SHA256：`f8594c0aa9bcfb583a422351765a934e0d71972189429b827f08a674242a53a7`。该值不代表未来正式大 trace 的布局。
- 原生分配器源码 SHA256：vmem.cc `318f763b38b8e0cd66282528ad595e99442a1caf8514839f929d62cbd8277343`；vmem.h `c1495a28eb6bcbfec259c0ff1326f8fdb66ad4d58cae6037f2fec997505e73ff`。

本次 GitHub 提交记录日志与协作规则；大 trace、模型、可执行程序和详细本地实验目录不在此日志提交中。完整源码与选定小证据随本地迁移包提供。

## 验收

Release 和 ASan/UBSan 均通过91项原有集成测试、9项新布局测试、83项独立MMU测试，以及主机异步/精确统计测试。512阶科学输入的两模型各八组：旧布局16组完整JSON与修改前一致，新布局16组通过并共享同一布局SHA。

最终补充验收通过：VM_MAP 与 VA-only VM_PAGES 的 1543966 行头部/映射后的 trace 记录逐行不变，回放完整JSON相等；VA-only Release与ASan/UBSan完整JSON相等；六个PTE oracle均满足目标层forwarded_reads=0和返回计数守恒。下载358个小证据逐一校验SHA通过，本地/服务器源码与驱动一致，112个旧源码文件未变。

本地报告与迁移包保留各次失败及最终通过证据；归档包旁提供SHA256，包内提供逐文件清单。

开发中保留了初期失败证据，修复了新接口漏同步单地址排序表的问题。小测试曾因单bank退化配置在原生DRAM地址计算中超时，改用既有已验证的测试配置。正式内存配置和 oracle 定义未改。

资源守卫曾在磁盘空闲124.99GiB时停止后续验收。只清理本次72个可再生成的.o/.a编译中间文件，共135799986字节，保留清单、源码、程序和所有日志后继续；未降低资源停止线。

## 结论边界与下一步

本次是布局实现与功能验收，512阶结果不能当作32768阶性能。新物理布局可能改变周期，后续正式实验必须使用相同新布局、同地址模型的 baseline。旧单地址baseline188893646周期不能作为新布局oracle的分母。

此前Stage531修PWC后，正式单地址188891740周期、展开477305170周期，完整结果与旧PWC相同。因此不能将旧展开模型减速归因为LRU问题已被实验证实，更不能宣称修复后已消除减速。

用户当前关注单地址模型；正式新布局实验尚未启动。本轮新增日志同步流程，不合并默认分支，不force push，不夹带原工作区其他改动。
