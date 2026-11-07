# 2026-11-07：32B Oracle复核至16/66，第32层warm1四项通过

用户授权六种Oracle/66项同64GiB配对，并要求每小时检测。17:15轮次于17:16复核四项新增自动独立验收：第32层warm1的L1、STLB、PWC和PTE L1D。原第1/11层各六项仍有效，总计16/66；未重跑baseline或Oracle、未重复audit、未重新采集输入。

| 第32层warm1 Oracle | baseline周期 | Oracle周期 | 周期减少 | 加速比 |
|---|---:|---:|---:|---:|
| pim_l1 | 29,556,527 | 27,577,685 | 6.695110% | 1.071755189 |
| pim_stlb | 29,556,527 | 27,623,567 | 6.539875% | 1.069975033 |
| pim_pwc | 29,556,527 | 29,547,763 | 0.029652% | 1.000296605 |
| pte_l1d | 29,556,527 | 27,764,788 | 6.062076% | 1.064532782 |

第32层baseline为29,556,527周期，与该层原输入、布局、窗口一致。四项退休8,094,371/PIM476,160守恒。各Oracle收益不可相加，差值不直接代表独立延迟分量；结论只覆盖对应ROI，不外推全模型、其他层或预热窗口。第32层PTE L2/LLC未纳入本快照结果。

baseline有242,724个PIM独立walk；L1/STLB降至0，PWC与PTE L1D仍242,724。PWC平均walk37.949119→37.839670，walk周期和9,211,162→9,184,596；整体只减少8,764周期（0.029652%）。全程PWC Oracle计数485,434证明干预生效，但不冒充测量窗。PTE L1D平均walk降至6.972800、周期和1,692,466；这些周期和不能当作净全局周期损失。

PTE L1D测量Oracle issued/completed201,620，其中自然L1D命中171,783、强制返回29,837；测量全部PTE读完成202,708，与Oracle计数分开。沿真实上层查询/填充路径，不是整个walk固定4周期；PIM PTE references243,789与physical transactions201,620保持不同口径。

## 证据、来源与资源

四项producer complete、sim0、两端validated、独立结果查询SSH0、规范化输入SHA与对应baseline相同及两端小文件SHA通过；重连均0、无case重试。转发ssh_exits=[1]仍为Sender.close主动关闭尚存转发的历史原值，不套旧协议误判。已有audit通过，均5480分组行、56派生率、27统计族，export raw_summary逐项等于output。零PIM walk时不虚构空直方图。

| 新项 | sim秒 | 发送收集秒 | 资源样本 | 最低可用内存B | 峰值RSS B | 最低磁盘B | 直方图组 | walker行 | gzip B | 原始字段 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| layer-032-warm1--pim_l1 | 905.270 | 931.188 | 908 | 44604276736 | 15794614272 | 57375354880 | 28 | 541 | 11707 | 14808 |
| layer-032-warm1--pim_stlb | 946.289 | 972.562 | 949 | 43648393216 | 16882761728 | 57373368320 | 34 | 541 | 11712 | 14813 |
| layer-032-warm1--pim_pwc | 991.324 | 1018.203 | 994 | 43787395072 | 16736432128 | 57336774656 | 45 | 243727 | 3768922 | 14816 |
| layer-032-warm1--pte_l1d | 928.296 | 955.547 | 931 | 44245864448 | 16245604352 | 57336614912 | 45 | 243727 | 3726179 | 14815 |

四项swap均0，运行可用内存/磁盘均满足32GiB保留线；累计20,041资源样本无违规。四个已完成sim按launch PID+start_ticks现场确认退出；本地gzip保留，无损回执和新gzip摘要复核通过，原控制器已删除本任务验收后的重复raw/远端gzip，archive-location与acceptance一致。旧walker不动，不重新扫描、复制或hash旧模型/大trace。

冻结运行器来自准备9f696b30、启动c7622fed，本阶段起点3fb864ad已同步；未改Oracle定义、输入、配置、布局或窗口。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。

四项规范化全输入SHA均90276c4c5663fda1c2260d2ab91bf7c50d543032d7220504b2b638ec71b1e759，与第32层baseline相同。各项config/output/baseline output/audit/raw/gzip SHA、完整资源与身份见[本轮批量复核](../../reports/qwen32b-oracle-20261107/hourly-1715-verification.json)及accepted目录。新增review-hourly1715-existing.py只读复核已有证据，不在冻结manifest、不部署、不运行实验或audit。历史监测交接/小JSON替换错误保留，本轮无新实验故障。

## 当前队列、边界与发布

原Invocation e1bf1215bad84566bf6cbf8e6d3544f4和北京11月9日11:42:59.697194截止不变。17:16当前layer-032-warm1--pte_l2：sim4166432/start_ticks225330007/PGID=SID4166432/CPU6，完整命令/cgroup/limits/memfd通过；sender35228双ticks未变，SSH46376/CIM639296392709657150/StartTime639296392709657156/父35228/CPU2。历史PID仅定位。

当前项50GiB三读通过，trace预算8,156,700,229B含临时副本与256MiB余量，小于8GiB，每块<128MiB。system.slice/xfy、memory.high/max=max、swap0、AS128GiB、32GiB运行保留线、单路与CPU2辅助/CPU6模拟不变；运行中不重套启动门槛。16项wall与各自baseline wall总量比率估全回放30.608小时，仅调度估计，总工期仍暂估30–36小时。

完整ROI正式结果不是16K门禁或数值认证。原baseline13/14不重跑，缺head_tail-warm4排除，旧32GiB不作分母；无32B全CPU全流独立比较，旧严格数值失败及observer输出组/按角色唯一驱逐再访/全资源因果边缺口保留。每小时同一监测，其他五级页表等待任务不属于本批次、不操作。

前12项已同步3fb864ad，旧第5–9项连接失败是历史记录。本轮只暂存四项小结果、完整统计/资源和复核助手及前阶段发布回执；排除key、walker gzip、模型/大输入、其他脏改动及非本任务CHANGELOG增量。先核远端祖先再普通push，独立ls-remote精确HEAD后才记同步；publication-sixteen-accepted.json为最终回执，随下一实质阶段提交，不循环造提交。网络失败明确记录本地已保存、GitHub未同步。
