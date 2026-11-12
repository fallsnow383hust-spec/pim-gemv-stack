# 2026-11-12：gem5 L1 stride压缩＋L2末级等待接管

## 用户目标与实现

用户提供Base＋字节Stride＋Index压缩、原L2 MSHR接管末级等待方案并要求执行。已在gem5研究MMU实现两个默认关闭开关及四组对照；这是SE trace/O3，不是FS。用户原方案SHA256 bae19c4157611a773015bdd2ab763cb12286054ddaeb887747dd3cb8afc33332，原文保存于独立仓库reference/stride-leaf-spec-20261112.md。文中首次遍历比例/扩容饱和为待关联原证据的背景，本轮不据此断言瓶颈。

L1按当前PimCommand的实际Base/字节Stride/Count/片段长度保存不可变描述，2×column＋page-part最多64个index，跨页必须齐备，同页可以共享。只有真实L1 miss登记组；L1命中不送后端。L1共8项由普通请求和压缩组共享，展开引用流水最多8项并共享既定PB/STLB/Fill端口，L2仍独立VPN最多16项、pending4/walker4、合并等待者上限32。

后端保留先取得PTW、查询原PWC和必要上层读取的入口。仅末级sendTimingReq被cache接受（包括重试接受），且原L2上下文/serial/物理PTE地址齐备后才释放walker。拒绝仍持有walker；结果按稳定L2编号返回，经有限Fill完成，不重新申请walker。不新增预取、未来指令预测、PTE行批处理或L2压缩。BF16偶数字节padding与不可变配置快照受验收；未新建tilecfg ISA。

## 同一合同、版本与配置

L1/STLB MSHR8/16、pending4、walker4，四级profile源cfg SHA256 378838f4a2efd209a67faad051889438cf15243a88cfa9b4c2cc8e659e9b215a。cache/DRAM、64GiB物理布局、预热和窗口与上一批四级相同。四模式共用二进制，新测baseline为分母；旧14项结果保留。

固定gem5上游fed0e07e930fecf1e73dce94dd44e69a5bf70c46；运行源码 `507680cb1f9da321b1d0fa0d939739103b23ee38`；二进制SHA256 `7bec7655f19728304c11b8713c13e7280e7d30e51194f557788459c750fec2ba`；合同SHA256 `3e9f1e3ab7e6a8c3043ddfd2c8de9b543640664cc908714489015617454faed0`。源trace及原156个VA/PA范围原地复用，不扫描原大型GGUF/trace写日志。

原layer-001/warm1：总逻辑27,121,567、预热19,027,196、测量8,094,371、退休PIM1,712,640、测量PIM476,160；四项退休uop28,201,694，数据页15,652,692、四级页表页30,669。两个机制bool外，实际config.ini的26项profile相同，Oracle均关闭。

## 结果与关键指标

|方案|测量周期|加速比|周期减少|翻译phase均值/周期|tail均值/周期|
|---|---:|---:|---:|---:|---:|
|基线|28,513,391|1.000000×|0.0000%|303.921|547.573|
|仅L1压缩|28,026,316|1.017379×|1.7082%|145.225|162.453|
|仅末级交接|27,620,485|1.032328×|3.1315%|296.836|532.405|
|组合|26,554,974|1.073750×|6.8684%|107.654|123.641|

基线逐周期复现上一批28,513,391。phase从首个翻译提交成功至最后必需页返回，tail从PIM入队起算；均值按成功翻译完成窗口，包含推测与跨窗口在途，不强称为严格退休PIM cohort。峰值/最大值含预热，未相减。

组合walker平均持有45.453→2.255周期、平均占用0.3886→0.0215，但walker峰值仍4，L2峰值16。L1仍8个物理条目，逻辑子请求峰值256不代表256个同时walk；仅压缩/组合每占用L1条目周期的逻辑miss积分比约17.4178/16.7975。PTE逻辑读244,793→245,745未减少，cache拒绝2,920→21,089，部分压力转向cache；完整报告同时保留阶段等待、native cache/DRAM及吞吐统计。

保守逻辑字段预算：普通L1条目319bit、压缩组721bit、展开引用144bit、L2末级扩展66bit（含4bit固定延迟倒计时）。逐条目按字节取整后的可变机制预算基线320B、仅压缩872B、仅交接464B、组合1016B；不是RTL、等面积对照或真实mm²。公共L2/消费者关联、PIM命令与结果map未省略，结果map仍最多66页×128bit=1056B/PIM。原预算快照保留，v2补齐倒计时，取整字节预算不变。

## 失败、修复与独立复核

176项有效服务器门控（含90个逐fixture核对相同的复用结果）、13项本地单元测试通过。首轮92协议中2个取消用例在安排取消前就因相邻PTE同cacheline命中而返回；改用不同PTE行确保在途取消，原失败证据保留，仅重验这2项。核心二进制未因此改变。

四项正式模拟各运行一次、returncode=0，原ROI全部退休且正常drain。原worker把总faults==0当门槛，误将预期Cancelled(enum5)算成翻译故障，因此仅压缩/组合原result.json拒收，owner原计数仍2通过/2拒收。这些原始文件、源合同及SHA均未改写。

仅压缩/组合分别689/796个Cancelled子请求，faults恰好等于取消数，非取消错误均0。修正后续worker，并独立从服务器原文件重验全部工作、配置、PTE/提交/末级交接守恒、无剩余及退出条件。另存reviews/g5-stride-leaf-20261112-v1/REVIEWED_STATUS.json，记录4个有效结果、原通过数2、原文件SHA；不改参数、二进制、ROI或分母，不重跑模拟。

O3推测/squash/replay使原始PIM翻译尝试数不相同（56,550,112/56,549,248/56,551,036/56,549,390），不能强行要求其相等来证明输入工作相同。已退休逻辑/PIM/uop及输入hash一致。压缩描述符取消保护与普通路径处理未做额外等化消融，因此不能把全部收益归因于一个细分环节。

## 资源与结论边界

现场开始无模拟/编译进程，1642个既有RAM对象链接均有效，无新缓存迁移或大输入复制。构建2 jobs/8GiB/CPU200%，约285.24秒成功；模拟全局最多3条lane，各CPU100%/1GiB/swap/core0；主机内存与磁盘保留32GiB，新任务磁盘准入33GiB，每项新6小时限额。四项已收尾，当前无gem5进程；没有自动重跑旧批次。

结论仅限此32B单ROI的SE研究MMU和理想PIM数据；未实现native shootdown、可变页表、huge page、FS或整模型端到端性能。组合在本配置快于单项，但前端状态更宽、cache压力增加，不能据此宣称等面积或真实硬件同幅收益。

独立源码、设计及完整小型证据已普通push并远端核验：分支 `codex/stride-leaf-handoff-20261112`，提交 `0a8a2f7c1ed7d866b3bb543a4dce071654dd66c8`。[完整日志](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/0a8a2f7c1ed7d866b3bb543a4dce071654dd66c8/docs/change-log/2026-11-12-stride-leaf-handoff.md)。

根项目只提交本次日志/索引及精简REPORT.md、RESULTS.json、GEM5_PUBLICATION.json，不混入主工作区其他改动。[结果报告](../../reports/stride-leaf-20261112/REPORT.md) · [精简JSON](../../reports/stride-leaf-20261112/RESULTS.json)。
