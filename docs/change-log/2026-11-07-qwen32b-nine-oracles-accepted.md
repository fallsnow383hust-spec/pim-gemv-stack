# 2026-11-07：32B六种Oracle累计9/66，第1层warm1六项齐全

用户授权66项同64GiB Oracle配对并将本聊天监测改为每小时一次。15:15轮次发现四项新增自动独立验收，15:18批量复核已有回执、两端小文件SHA和现场身份通过：第1层PTE LLC，以及第11层L1/STLB/PWC。没有重复audit、模型/trace采集或正式回放。原13项baseline保留。

| ROI | Oracle | baseline周期 | Oracle周期 | 周期减少 | 加速比 |
|---|---|---:|---:|---:|---:|
| layer-001-warm1 | pim_l1 | 29,643,679 | 27,843,622 | 6.072313% | 1.064648809 |
| layer-001-warm1 | pim_stlb | 29,643,679 | 27,886,594 | 5.927351% | 1.063008233 |
| layer-001-warm1 | pim_pwc | 29,643,679 | 29,640,207 | 0.011712% | 1.000117138 |
| layer-001-warm1 | pte_l1d | 29,643,679 | 27,935,326 | 5.762959% | 1.061153859 |
| layer-001-warm1 | pte_l2 | 29,643,679 | 28,075,560 | 5.289893% | 1.055853525 |
| layer-001-warm1 | pte_llc | 29,643,679 | 28,599,866 | 3.521199% | 1.036497129 |
| layer-011-warm1 | pim_l1 | 29,559,280 | 27,572,376 | 6.721760% | 1.072061399 |
| layer-011-warm1 | pim_stlb | 29,559,280 | 27,626,650 | 6.538150% | 1.069955279 |
| layer-011-warm1 | pim_pwc | 29,559,280 | 29,547,734 | 0.039060% | 1.000390758 |

第1层warm1六种Oracle齐全；第11层目前只有前三种，不能补造其余结果。所有表项退休8,094,371、PIM476,160守恒。各Oracle均与自己对应ROI、同布局baseline比较，收益不可相加或将差值直接解释为独立延迟分量；不能外推全模型、其他层/预热窗。

第1层PTE LLC：PIM独立walk仍242,741；walk周期和9,264,744→4,859,851，平均38.167199→20.020726。测量Oracle发出/完成180,270，返回L1D150,435/L2 9/LLC29,826；LLC中8次自然命中、29,818次强制返回。保留真实上层查询和填充，不是全部PTE或整个walk固定40周期。全程Oracle完成606,559另列，不冒充测量窗。

第11层baseline为29,559,280周期、242,750个PIM独立walk。L1/STLB分别将PIM独立walk降至0；PWC仍242,750，平均walk37.949289→37.829726、walk周期和9,212,190→9,183,166。PWC整体仅减少11,546周期（0.039060%）；全程pim_perfect_pwc_walks485,481证明干预生效。请求/walk周期和不等于净全局周期损失。

## 验收、来源和资源

四项producer complete、sim0、两端validated、独立结果查询SSH0、同baseline规范化全输入SHA及两端小文件摘要通过；重连均0、无case重试。转发ssh_exits=[1]原值保留，系Sender.close主动结束尚存转发，不能套旧协议误判。四项均已有audit通过、不重复执行；每项5480分组行、56派生率、27统计族，export raw_summary逐项等于output。不同直方图组数代表实际存在组，不为PIM walk为0的情况虚构样本。

| 新项 | 资源样本 | 最低可用内存B | 峰值RSS B | 最低磁盘B | 直方图组 | walker行 | gzip B | 原始字段 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| layer-001-warm1--pte_llc | 1588 | 44304982016 | 16213471232 | 57359253504 | 45 | 243746 | 3740976 | 14813 |
| layer-011-warm1--pim_l1 | 936 | 43567923200 | 16924565504 | 57392803840 | 28 | 539 | 11683 | 14808 |
| layer-011-warm1--pim_stlb | 970 | 43789643776 | 16698179584 | 57391341568 | 34 | 539 | 11679 | 14813 |
| layer-011-warm1--pim_pwc | 997 | 44375343104 | 16180736000 | 57358503936 | 45 | 243756 | 3771323 | 14816 |

四项swap均0，运行可用内存和磁盘均满足32GiB保留线；累计12,964资源样本无违规，历史峰值RSS16,924,565,504B仅作观察。四项已完成模拟器均按launch的PID+start_ticks现场核实退出；本地gzip保留，无损校验回执与新gzip摘要通过，远端已验证重复raw/gzip由原控制器删除，archive-location与acceptance一致。旧walker不动，只按既有预算stat；不重新扫描/hash旧模型或大trace。

冻结运行器来源准备9f696b30、启动c7622fed，本阶段起点f3071dff（上次网络失败尚待补推），无实验配置/布局/窗口/输入定义修订。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；64GiB布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。

第1层规范化输入SHA3db33dfaef8801927320bcf262a9405f7cc200da79690a6be76b0f3b3f25ddd1；第11层为e5f61381c23b5e4b211b8cfe9faaafc7f877785c0ef1a3574a6a72124a0c07ea，分别与各自已接受baseline相同。每项config/output/audit/baseline output/归档SHA、完整身份、资源及指标见[本轮批量复核](../../reports/qwen32b-oracle-20261107/hourly-1515-verification.json)及对应accepted目录；不跨ROI混用输入摘要或分母。

新增review-hourly1515-existing.py只读批量复核四项已有证据，不在冻结manifest、不部署、不执行audit或回放。15:16监测小JSON在第二次原子替换时出现WinError5；已有完整现场和待替换文件均保存，核对两份内容仅新增状态字段后重试同一小文件替换成功，见monitor-20261107-1515-save-recovery.json。未改运行器common.py，也没有实验操作；后续监测先另名保存原始快照再写核验结果，避免立即覆盖同一小文件。此前validated交接无simulator的只读查询错误保持历史记录，不当作case失败。

## 当前队列、边界及发布

原服务Invocation e1bf1215bad84566bf6cbf8e6d3544f4、北京11月9日11:42:59.697194截止不变。当前layer-011-warm1--pte_l1d：sim4148801/start_ticks224649610/PGID=SID4148801/CPU6，完整命令、cgroup、limits、memfd核验通过；sender35228双ticks未变，SSH46264/CIM639296324676690480/StartTime639296324676690487/父35228/CPU2。PID只作定位。

当前项启动50GiB三读通过，trace预算8,137,963,740B含临时副本及256MiB余量，小于8GiB；每块<128MiB。system.slice/xfy、memory.high/max=max、swap0、AS128GiB、运行32GiB保留线、单路及CPU2辅助/CPU6模拟均不变；运行中不重套50GiB准入。

按已完成9项模拟wall总量/各自baseline wall总量比率外推66项约30.797小时回放，仅调度估计，总工期仍暂估30–36小时。其他warm4和ROI尚待实测。每小时沿用同一监测，资源守卫与实验自动逐项执行不依赖聊天频率；只在实质变化时通知。

完整ROI正式结果不同于16K门禁，不是数值认证；旧32GiB不作分母、缺head_tail-warm4排除，原baseline13/14不重跑。无32B全CPU全流独立比较；旧严格数值失败及observer输出组/按角色唯一驱逐再访/全资源因果边缺口保留。另一个五级页表任务已有独立等待服务，不属于本批次，不操作它。

上次第五项f3071dff因GitHub443连接失败未进入push，本轮将先核远端祖先，再普通提交/push当前四项与前阶段证据；独立ls-remote精确HEAD后才记同步。最终回执publication-nine-accepted.json随下一实质阶段提交，不循环造提交。仅暂存本任务小文件与索引片段，排除key、walker gzip、模型/大输入、其他脏改动，以及目前16行无关CHANGELOG（具体数量可随其他任务变化）。网络失败时明确记录本地已保存、GitHub未同步。
