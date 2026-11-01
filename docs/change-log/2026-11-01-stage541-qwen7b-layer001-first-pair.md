# 2026-11-01 12:15：7B首层首批配对独立验收

用户要求继续原Stage541校准，本轮心跳监测保持原范围和硬件。先核验本地collector的实际Windows命令、StartTime与最新launch匹配，没有并发collect_once；再只读核验服务器新controller、producer和simulator的完整命令、启动ticks、PGID/SID、CPU2/6及日志前进。没有重启或新增队列。

冻结本地检查点12:15:13：75/120正式＋2gate，1.7B60项和7B15项。新增qwen7b-layer-001-w1-baseline/pim_l1/pim_stlb于11:54:09/12:03:51/12:13:58完成；随后自动运行该单元pc_role_stride。现场12:16:21生产者已scanned123000001、emitted3470359，controller身份匹配。仍缺45项，不能称全部校准完成。

## 结果及比较边界

三项周期为14,704,022 /13,450,951 /13,476,919，退休指令4,307,759，PIM227,584。L1/STLB周期减少分别8.521960862%/8.345356121%，speedup及IPC比1.093158543/1.091052191。均使用本单元、同预热baseline，不用完整decode或旧布局baseline。

baseline有效L1/STLB MPKI1046.256533850/26.441590628，独立walk113904、walk_cycles6466647，均值56.772782343周期。两种Oracle独立PIM walk=0、均值null；STLB Oracle合并等待124864而walk路径合并为0。自然tag观察不是有效miss，也不是baseline影子统计，CPU机制保持但共享状态可改变。上述周期减少不是从walk均值直接推导的CPU停顿比例。

全部仍是同一1+1捕获中的首层连续片段，保留前1层预热，测量不是孤立矩阵。七单元尚未齐全，不给7B加权采样误差，不代表32B/72B/405B、长上下文或稳态。旧完整参考、1.7B校准和科学结果未改，不因当前收益更改定义。

## 原始来源与验收

模拟器SHA a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，full_pages/2组/96周期/128B与原共享流量抽象保持。沿用冻结stream_native.py、source stat和完整全局VM；没有为日志hash旧trace/GGUF。三项语义输入指纹0ddeb87945600060b0448f6ec598be9c4e44ffd1e407f4c2064e22682d86664f，布局SHA4df1f08b66c4b5c647f7e5401175e558d9ec47a73d02b420df575274c407133f。每份整流SHA仍含输出路径而不同，没有将语义身份说成独立指令体hash。

新增只读audit_layer001_first_pair.py直接从原始output/producer重算，不调用会写validation的summarize入口，也不与常驻收集竞争。30个小文件逐一对服务器SHA，result再对state.completed SHA；校验配置、生产者、输出、计数、退出码和all_children_reaped。378份资源记录全部满足原8GiB/32GiB/12GiB/512MiB及零swap要求。MemAvailable最低43.150245667GiB，RSS＋RAM最高2.948838036GiB，RAM最高387.073435783MiB；原6个子进程现场身份核验均已退出。活动服务swap.max/current均0、OOM0。

源码、各文件SHA、公式、三项原始指标及进程核验均见reports/stage541-layer-sampling/milestones/qwen7b-layer001-first-pair-20261101-1215.json；现场快照为milestones/resume-live-20261101T041621Z.json。资源原件保留本地/服务器，按原规则不进入Git。只提交本轮3个已完成case的小结果与报告/日志，保留其他未提交改动，不包含trace和运行中case。

## 发布与待办

此前接续实现25a2f14与失败回执517c8b4待普通同步。当前本轮GitHub只读查询进行中，实际发布以工具回执和后续补记为准；不能把启动或本地提交当作已同步。继续原队列，无用户操作要求，自动监测保持ACTIVE。

只读分支查询随后返回10秒低速超时；保留该失败，普通push继续依靠非快进保护，不使用force。

发布收尾：结果提交`6c0bea467a2744f235127bcda754d421e6d8e64a`已本地保存，36个任务路径中27个原始Git blob再次核对来源SHA一致，三份资源历史按原规则不进Git，大trace及其他工作区改动未暂存。普通push连接github.com:443约21.101秒后失败；当前**本地已保存、GitHub未同步**，先前25a2f14/517c8b4也未确认上传。实验自动接续和收集正常，监测保留ACTIVE，后续普通重试，不需要用户操作。
