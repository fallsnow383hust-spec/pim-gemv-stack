# 2026-11-04：32B 原定14项基线的逐项验收进展

用户要求完成真实32B指令/地址性能重放并尽量同次保存统计，已允许相同配置的剩余项接续至北京时间21:00。仍是固定7窗口×1/4层预热14个baseline；旧服务17:32硬截止未热改，不重采、不重跑已validated项，不启动Oracle或优化矩阵。

沿用官方Qwen2.5-32B-Instruct BF16 revision 5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd及已验收输入；配置、binary、MMU和64GiB全局布局不变。binary SHA为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，布局SHA为094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。来源/门禁/首项证据见[首项日志](2026-11-04-qwen32b-first-replay-accepted.md)。

| 完成项 | 测量指令 | 测量PIM | 测量周期 | 宿主耗时 | 验收 |
|---|---:|---:|---:|---:|---|
| layer-001-warm1 | 8,094,371 | 476,160 | 29,643,679 | 1370.47秒 | 独立通过 |
| entry-warm1 | 464,252 | 0 | 1,950,603 | 994.77秒 | 独立通过 |
| layer-011-warm1 | 8,094,371 | 476,160 | 29,559,280 | 824.78秒 | 独立通过 |
| layer-032-warm1 | 8,094,371 | 476,160 | 29,556,527 | 840.31秒 | 独立通过 |
| layer-053-warm1 | 8,094,371 | 476,160 | 29,564,090 | 870.83秒 | 独立通过 |
| layer-064-warm1 | 8,101,377 | 476,160 | 29,696,445 | 894.79秒 | 独立通过 |
| head_tail-warm1 | 10,462,237 | 760,320 | 48,109,201 | 1094.85秒 | 独立通过 |
| entry-warm4 | 464,252 | 0 | 1,943,051 | 2059.06秒 | 独立通过 |
| layer-001-warm4 | 8,094,371 | 476,160 | 29,554,000 | 2436.75秒 | 独立通过 |

14:32第二项entry-warm1完成，14:34现场确认旧模拟器退出，原控制器自动开始layer-011-warm1。Windows仍为同一发送器，其当前SSH子进程的完整命令、CreationDate/StartTime分别核对；服务InvocationID仍为fb7afab869b94e8894f37414ec39e4c6，system.slice与CPU2/6、memory.high/max=max、swap.max/current=0均符合冻结合同。没有新运行故障。

entry为实际CPU入口，0条PIM是正确工作量；PIM walk平均值为null，不解释成PIM加速或完美翻译。按SHA收回本项新小证据与51,840字节walker原始事件；独立审计通过405条CPU walker的ID/时序/直方图交叉核对、11组精确直方图、1行CPU分组计数及退休/范围/周期/请求守恒。完整summary字段、派生比率和覆盖说明已导出，未改正在运行的模拟器，未重复审核。

本项995个资源样本均符合约束，最大RSS约15.35GiB，最小整机可用约42.86GiB、最小磁盘约52.14GiB，swap=0。无固定任务RAM上限；采样检查不声称覆盖采样间隙。保留数据按旧回执及新walker双份、256MiB小门禁余量保守计6,904,617,409字节，低于8GiB；未扫描旧GGUF/trace。

14:38时独立验收2/14，第三项运行中；整组仍估计约6小时，21:00最终截止不变。此为两个正式ROI，不是16K小门禁，也不是整模型性能结论。各ROI及预热对照不能重复求和；新64GiB布局不与旧32GiB基线配对算加速比。观察覆盖缺口、未建模项及旧小模型严格数值失败保留，32B全CPU清单没有独立全流比较。

[本轮报告](../../reports/qwen32b-replay-20261104/REPORT.md) · [入口窗口独立核验](../../reports/qwen32b-replay-20261104/accepted/entry-warm1/independent-audit.json) · [资源核对](../../reports/qwen32b-replay-20261104/accepted/entry-warm1/resource-audit.json)。

14:38同步：远端恢复连接后先核祖先，再普通推送到codex/pim-vecmat-20261028；独立ls-remote精确匹配内容提交8b50df5ecbcc5cfbbff20b64863e0557e7726118。此前待同步的b0f07859/c64eb985已随本次祖先链补齐，旧失败回执保留。

## 14:46第三项完成

14:52对layer-011-warm1的新输出完成一次独立审核：5480行GEMV/轮次/角色计数、45组精确直方图与243,756条walker事件交叉核对通过，完整导出14,815原始字段及56派生比率。输出SHA为d9a566561adb2e0526a51ab007074e967db9f8395f542e129b9ae39d3f47a563；配置/binary/MMU/64GiB布局与前两项一致。两端producer内容SHA一致，发送SSH和模拟器均退出0，未重新模拟或重复审核。

825份资源样本全部通过：最大任务RSS14.62GiB，最小整机可用43.46GiB、磁盘52.11GiB，swap为0。新walker为31,200,768字节；旧trace回执、256MiB小门禁余量和两端新walker按实有尺寸保守计6,967,018,945字节，小于8GiB。没有重新读取旧GGUF/trace。采样资源证据不覆盖样本间隙。

14:53核验第四项layer-032-warm1由原控制器自动开始、第三项旧进程退出；Windows原发送器及新SSH子进程的命令和创建/启动时间已核对，服务InvocationID、CPU2/6、system.slice、AS128GiB、memory.high/max=max及swap0均合规。3/14已独立验收，原14项/21:00授权和旧运行脚本17:32硬截止不变。无需用户操作。

[第三项独立核验](../../reports/qwen32b-replay-20261104/accepted/layer-011-warm1/independent-audit.json) · [完整计数](../../reports/qwen32b-replay-20261104/accepted/layer-011-warm1/export/all-counters.csv) · [覆盖边界](../../reports/qwen32b-replay-20261104/accepted/layer-011-warm1/observer-coverage.json)。旧小模型严格数值失败保留；不以此次性能审核扩大32B全CPU流或数值结论。

14:46 GitHub已补同步先前回执c9b5eed1c1a1f856b438a91a7d519c34e77cd4de，独立ls-remote精确匹配；新第三项内容的同步状态另记publication.json。记录辅助脚本曾将raw_summary的52个顶层键误当展平计数而断言退出，改为计数CSV实际14,815行后继续；没有重跑实验、审核或导出。

收回文件位于accepted/<case>，原Git忽略规则只匹配一层目录；将本任务walk-events.bin规则改为任意层级匹配，避免大二进制被误暂存。仅提交小回执与计数，不提交walker输入本体。

14:57第三项结果已普通推送至codex/pim-vecmat-20261028，独立ls-remote精确匹配a1d1dbe7c585c3a0701200e19adf7d9091533674；回执见publication-third-case.json。源码/模拟参数和运行进程均未变动。

## 15:00第四项完成

第32层/1层预热完成8,094,371条测量指令、476,160条PIM指令，测量29,556,527周期，宿主耗时840.31秒。两端producer和退出0、SHA、5480行分组计数、45组直方图、243,727条walker事件及840资源样本均通过独立核验；14,815原始字段与56派生比率完整导出。最大RSS15.80GiB、最小整机可用42.37GiB、磁盘52.08GiB，swap为0。第四项新输出SHA为8036f131595e55b6f72432151377bc95b0b8e8329a1b6edd919d3600c5637e03；固定输入、binary/MMU/64GiB布局和窗口未变。新walker为31,197,056字节，收回前按既有trace回执、256MiB小门禁余量与两端新walker实有尺寸计7,029,413,057字节，小于8GiB；未扫描旧GGUF/trace。

第五项layer-053-warm1由同一原控制器自动开始；15:01 /proc核验完整命令/start_ticks/PGID/SID/cgroup/CPU2与CPU6、服务InvocationID及AS128GiB/无固定RAM上限/swap0，15:03再次核对Windows原发送器双时间戳与新SSH身份。旧第四项进程已退出，现场无failure或guard-failure，离线审核只运行一次。4/14已独立验收；仍只做原14项baseline，21:00最终授权和现有服务17:32硬截止均不变。

[第四项独立审核](../../reports/qwen32b-replay-20261104/accepted/layer-032-warm1/independent-audit.json) · [完整计数](../../reports/qwen32b-replay-20261104/accepted/layer-032-warm1/export/all-counters.csv) · [资源核对](../../reports/qwen32b-replay-20261104/accepted/layer-032-warm1/resource-audit.json)。角色/请求累计延迟与全球周期分解分开，缺独立output-group聚合、驱逐唯一页/按角色再访及全部资源占用者因果边；没有通过重放补不存在的证据。旧小模型严格数值失败和32B全CPU流比较边界保留，不与旧32GiB布局配对算speedup。

15:05第四项验收内容已同步至codex/pim-vecmat-20261028，普通推送前核对远端祖先，推送后独立ls-remote精确匹配c1ce9a1bbfe7763d60f20abff5ebf634a2385585。回执见publication-fourth-case.json。

## 15:23第五项独立验收通过

第53层/1层预热于15:15:06完成8,094,371条测量指令、476,160条PIM指令，测量29,564,090周期，宿主耗时870.83秒。两端producer和退出0、SHA、5480行分组计数、45组直方图、243,773条walker事件及870资源样本均通过独立核验；14,815原始字段与56派生比率完整导出。最大RSS15.48GiB、最小整机可用42.71GiB、磁盘52.05GiB，swap为0。输出SHA为6460920213503ac158532c1df0ed7636bae20e89c10e141b4be31bb5b01c9627，固定输入、binary/MMU/64GiB布局和窗口未变。新walker为31,202,944字节；收回前按既有trace回执、256MiB小门禁余量和两端新walker实有尺寸计7,091,818,945字节，小于8GiB，没有扫描旧GGUF/trace。

第六项layer-064-warm1由原控制器自动运行；核验完整Linux /proc命令、start_ticks、PGID/SID、cgroup、CPU2/6以及原服务InvocationID、AS128GiB、无固定RAM上限和swap0。Windows原发送器双时间戳与第六项SSH身份匹配；第五项旧模拟器确已退出，现场无failure或guard-failure。离线审核与导出各执行一次，已完成项未重跑。5/14独立验收，原14项baseline、21:00授权和现有服务17:32硬截止不变。

[第五项独立审核](../../reports/qwen32b-replay-20261104/accepted/layer-053-warm1/independent-audit.json) · [完整计数](../../reports/qwen32b-replay-20261104/accepted/layer-053-warm1/export/all-counters.csv) · [资源核对](../../reports/qwen32b-replay-20261104/accepted/layer-053-warm1/resource-audit.json)。继续保留部分覆盖说明：缺独立output-group聚合、驱逐唯一页/按角色再访、全部资源占用者因果边。请求/分组累计延迟不是净全局损失；本轮不含优化配对、旧32GiB加速比或数值认证，32B全CPU清单无独立全流比较。

15:24第五项内容已本地提交9563502a492f9c5f2df05ecb77f75675b5b572f7；首次GitHub同步在ls-remote阶段因HTTPS低速超时失败，当时为“本地已保存、GitHub未同步”，未尝试force或合并。失败回执保留publication-fifth-case.json；后续连接恢复后的独立精确HEAD核验另存，实验继续不受影响。

## 15:33第六项独立验收通过

第64层/1层预热于15:30:01完成8,101,377条测量指令、476,160条PIM指令，测量29,696,445周期，宿主耗时894.79秒。两端producer和退出0、SHA、5480行分组计数、45组直方图、243,763条walker事件及894资源样本均通过独立核验；14,815原始字段与56派生比率完整导出。最大RSS14.96GiB、最小整机可用43.18GiB、磁盘52.02GiB，swap为0。输出SHA为ebc98a5d0486a4e07f48a138616d5bb6018f6f8b1deb15bec8f87f2f60b3f974，固定输入、binary/MMU/64GiB布局和窗口未变。该层冻结测量长度8,101,377条，已按其job核对，不能套用其他层的8,094,371条。新walker为31,201,664字节；收回前按既有trace回执、256MiB小门禁余量和两端新walker实有尺寸计7,154,222,273字节，小于8GiB，没有扫描旧GGUF/trace。

第7项head_tail-warm1由原控制器自动运行；实际Linux完整命令/start_ticks/PGID/SID/cgroup/CPU2和CPU6、服务InvocationID、AS128GiB/无固定RAM上限/swap0均符合合同。Windows原发送器双时间戳与新SSH身份匹配；第六项旧模拟器确已退出，无本轮failure或guard-failure。审核与导出各执行一次，没有重跑已完成项。6/14独立验收，21:00授权、旧服务17:32硬截止和原14项baseline不变。

[第六项独立审核](../../reports/qwen32b-replay-20261104/accepted/layer-064-warm1/independent-audit.json) · [完整计数](../../reports/qwen32b-replay-20261104/accepted/layer-064-warm1/export/all-counters.csv) · [资源核对](../../reports/qwen32b-replay-20261104/accepted/layer-064-warm1/resource-audit.json)。保留observer-coverage部分覆盖、旧小模型严格数值失败及32B全CPU流比较边界，不据此推出优化加速比或整模型瓶颈。

15:34 GitHub连接恢复，远端祖先核验后普通推送，独立ls-remote精确匹配ea9e3661eb181d0bf3ab1e6a922db4d4c28c8331。第五项9563502a及网络失败回执1779eced随祖先链补齐，第六项小证据与统计一并同步；旧失败记录保留。独立回执见publication-sixth-case.json。

## 15:53全部1层预热窗口完成

head_tail/1层预热于15:48:16完成10,462,237条测量指令、760,320条PIM指令，测量48,109,201周期，宿主耗时1094.85秒。两端producer和退出0、SHA、482行分组计数、40组直方图、380,650条walker事件及1095资源样本均通过独立核验；14,815原始字段与56派生比率完整导出。最大RSS15.28GiB、最小整机可用42.84GiB、磁盘51.97GiB，swap为0。输出SHA为3f51e3480c498123a720dc02ef93559148a382675fb844c556bb7fde95cd9ac4，固定输入、binary/MMU/64GiB布局和窗口未变。head/tail按自身冻结工作量验收，没有套用解码层计数。新walker为48,723,200字节；收回前按既有trace回执、256MiB小门禁余量和两端新walker实有尺寸计7,251,668,673字节，小于8GiB，没有扫描旧GGUF/trace。

原服务已自动进入entry-warm4，旧head_tail-warm1模拟器退出；当前Linux完整身份、system.slice/InvocationID/CPU2和CPU6、AS128GiB/无固定RAM上限/swap0以及Windows原发送器双时间戳、新SSH身份均匹配，无本轮failure或guard-failure。7/14独立验收；剩余是原定7项4层预热对照，没有新配置或新增实验。审核和导出各一次。完成项目数量不等于耗时完成比例；15:45向用户说明余下约4–5小时是速度估计，不更改21:00授权及旧服务17:32硬截止。

[head/tail独立审核](../../reports/qwen32b-replay-20261104/accepted/head_tail-warm1/independent-audit.json) · [完整计数](../../reports/qwen32b-replay-20261104/accepted/head_tail-warm1/export/all-counters.csv) · [资源核对](../../reports/qwen32b-replay-20261104/accepted/head_tail-warm1/resource-audit.json)。保留observer-coverage部分覆盖、旧小模型严格数值失败和32B全CPU流比较边界；目前未形成1层/4层预热完整配对，不计算优化加速比或外推整模型。

15:55第七项内容提交00a977c710a278ae86363a0ed3358daa1c57aae0的同步检查遇到GitHub HTTPS低速超时，尚未执行推送；本地已保存、GitHub未同步。此前独立验证的远端HEAD仍为ff600f2fb06cc745003d874687d17e8a0fd0b686。失败回执见publication-seventh-case.json；该网络问题不影响正在运行的entry-warm4。后续若连接恢复，仍须重新核祖先、普通推送并独立ls-remote精确核验。

16:00一次有界补同步仍未连通GitHub 443端口，未执行推送。内容00a977c7与失败回执29d44b3c本地保留，GitHub尚未同步；独立远端确认仍停留在ff600f2f。第二次连接失败现场保存于head-verification-seventh-receipt.json；不循环重试，不影响实验服务。

## 16:26第八项独立验收通过

entry/4层预热于16:22:36完成464,252条CPU测量指令、0条PIM，测量1,943,051周期，宿主耗时2059.06秒。两端producer与退出0、SHA、1行CPU分组计数、11组直方图、405条walker及2057份资源样本通过一次独立核验；14,815原始字段和56派生比率完整导出。最大任务RSS14.65GiB、最小整机可用43.35GiB、磁盘51.97GiB，swap=0；不声称覆盖资源样本间隙。输出SHA为0114727fd0b2331a174583c2e2ccbf41e9d1199d75faa3ee5efb93aef0a31947。

入口的1层/4层预热首次形成匹配对照：测量指令、binary、config、MMU及64GiB布局一致，4层预热比1层少7,552周期（0.3872%）。这里只是CPU入口的预热敏感性，不能解释为PIM优化收益、整模型speedup，其他6组预热对照仍未完成。新walker为51,840字节，收回前保守预算7,251,772,353字节，小于8GiB，未扫描旧trace/GGUF。第9项layer-001-warm4已由同一控制器和发送器自动开始，旧entry-warm4进程退出，实际完整身份、cgroup/CPU及Windows双时间戳现场核验通过。

[第八项独立审核](../../reports/qwen32b-replay-20261104/accepted/entry-warm4/independent-audit.json) · [完整计数](../../reports/qwen32b-replay-20261104/accepted/entry-warm4/export/all-counters.csv) · [入口预热对照](../../reports/qwen32b-replay-20261104/warmup-comparison-entry.json)。

16:33同步尝试先独立读到远端ff600f2fb06cc745003d874687d17e8a0fd0b686并确认祖先关系，普通推送9509190d0712b8ddb75fd6fdb4d08b4f3f7262d2在35秒内未返回。16:35再次独立ls-remote未能连接GitHub 443，无法确认推送是否已被接收；按“本地已保存、GitHub未同步”处理，不重复推送或声称成功。失败与独立核验回执分别为publication-eighth-case-continuation.json、publication-eighth-case-independent-head.json。第7/8项结果和接续准备均本地保留；实验继续，连接恢复后按当前远端与HEAD补同步。

16:51连接恢复，独立ls-remote精确匹配本地HEAD 7d20016ea8b893417640ec5d6897602e7c2f80ac，并核实本任务内容9509190d及回执3bbadc57均为其祖先；此前第7/8项与接续准备的待同步状态已解除。共享分支上的其他任务提交保留，不改写、不重复暂存。此前超时/连接失败回执仍保留，不能倒称当时已验证成功；后续新增回执HEAD另需独立核验。


## 17:03第九项完成，17:06独立验收通过

第1层/4层连续预热完成8,094,371条测量指令、476,160条PIM，测量29,554,000周期，宿主耗时2436.75秒。两端producer的归一化内容SHA一致，发送SSH与模拟器退出0；新小证据及31,199,488字节walker按两端SHA核验后，仅执行一次离线审核。5480行GEMV/轮次/角色计数、45组精确直方图、243,746条walker的唯一ID和时间戳交叉核对通过，27组统计中的14,815个原始字段与56项派生比率全部导出。输出SHA为87b4e00208b3aea545cce6f7e4daaba8046cdc06606395099aa4c0e16863da11。

2434份资源样本通过：最大任务RSS15.09GiB、最小整机可用41.51GiB、磁盘50.93GiB，swap=0。RSS仅观察；不声称覆盖采样间隙。收回前以旧输入验收回执、256MiB余量和两端新walker实际尺寸保守计7,314,171,329字节，小于8GiB；没有重新扫描旧trace/GGUF。旧模拟器退出与下一项真实完整命令/start_ticks/PGID/SID/CPU/cgroup/AS已核对；Windows原发送器及新SSH的完整命令、CreationDate和StartTime分别核验。原服务自动开始第10项layer-011-warm4，没有重启服务、发送器、门禁或已完成项。

第1层的1层/4层预热匹配对照：测量窗口、指令/PIM数量、binary、config、MMU和64GiB布局一致，4层预热少89,679周期（0.3025%）。这是预热长度敏感性，不是PIM优化或整模型speedup；其余5组配对尚未完成。完整证据见accepted/layer-001-warm4，匹配回执为warmup-comparison-layer-001.json。保留observer-coverage的部分覆盖和旧小模型严格数值失败，不扩大32B全CPU独立全流结论；请求延迟之和不作净全局周期损失。原17:32运行时截止与21:00最终授权不变，接续程序仍仅在本地准备、未部署或启动。

此前内容及同步回执304a5183748be55602e5d00b1220104264019db2于16:59经普通push和独立ls-remote精确核验同步，原网络失败记录保留；第9项新结果的发布以publication.json及独立完整HEAD回执为准。
