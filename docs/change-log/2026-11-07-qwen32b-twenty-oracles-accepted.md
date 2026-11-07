# 2026-11-07：32B Oracle复核至20/66，第32层六项齐全

用户已授权六种Oracle/66项同64GiB配对并要求每小时检测。本轮18:18监测在18:20:07完成既有证据复核，新增第32层warm1 PTE L2/LLC、第53层warm1 L1/STLB四项，总计20/66。第1/11/32层warm1六种均齐全，第53层其余四项尚未计入本快照。未重跑baseline或Oracle、未重复audit、未重新采集输入。

| 新验收项 | 同布局baseline周期 | Oracle周期 | 周期减少 | 加速比 |
|---|---:|---:|---:|---:|
| layer-032-warm1--pte_l2 | 29,556,527 | 27,938,383 | 5.474743% | 1.057918313 |
| layer-032-warm1--pte_llc | 29,556,527 | 28,526,927 | 3.483495% | 1.036092216 |
| layer-053-warm1--pim_l1 | 29,564,090 | 27,574,561 | 6.729546% | 1.072150886 |
| layer-053-warm1--pim_stlb | 29,564,090 | 27,624,524 | 6.560547% | 1.070211744 |

第32层baseline29,556,527、第53层baseline29,564,090，分别与各自原输入、64GiB布局和窗口匹配。20项退休8,094,371/PIM476,160守恒。各项收益不可相加，不把两个层的分母混用；仅为对应ROI比较，不外推全模型或其他预热窗口。

第32层PTE L2/LLC的独立PIM walk均仍242,724；平均walk由37.949119降至9.984311/20.093159，周期和由9,211,162降至2,423,432/4,877,092。这些请求周期和不是净全局损失。PTE L2测量Oracle issued/completed186,088，L1D自然命中156,251、L2返回29,837（自然13、强制29,824）。PTE LLC测量Oracle完成184,027，返回L1D/L2/LLC为154,190/13/29,824，其中LLC自然6、强制29,818。全程Oracle完成369,900/368,558另列，不冒充测量窗。保留真实上层查询/填充，并非整个walk固定14/40周期。

第32层PTE L2的PIM PTE references L1D/L2为176,280/67,298，transactions为156,251/29,837；LLC项references L1D/L2/LLC为176,167/31/67,379，transactions为154,190/13/29,824，不混用逻辑引用和物理事务。第53层baseline有242,767个独立PIM walk，L1/STLB均为0，归档中保留540条CPU walker，零PIM walk不虚构无样本直方图。

## 证据、来源与资源

四项producer complete、sim0、两端validated、独立结果查询SSH0、对应baseline规范化输入SHA和两端小文件SHA通过；重连均0，无case重试。转发ssh_exits=[1]是Sender.close主动关闭尚存数据转发的原始值，不套旧协议误判。已有audit/acceptance/export均通过；四项均5480分组行、56派生率、27统计族，export raw_summary与output一致。

| 新项 | sim秒 | 发送收集秒 | 资源样本 | 最低可用内存B | 峰值RSS B | 最低磁盘B | 直方图组 | walker行 | gzip B | 原始字段 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| layer-032-warm1--pte_l2 | 937.328 | 964.500 | 939 | 44606144512 | 15793438720 | 57337548800 | 45 | 243727 | 3733875 | 14813 |
| layer-032-warm1--pte_llc | 956.321 | 984.000 | 959 | 44088360960 | 16417931264 | 57331904512 | 45 | 243727 | 3747537 | 14815 |
| layer-053-warm1--pim_l1 | 915.779 | 942.422 | 919 | 44243173376 | 15793561600 | 57356234752 | 29 | 540 | 11720 | 14808 |
| layer-053-warm1--pim_stlb | 966.254 | 993.282 | 969 | 44590379008 | 15793618944 | 57355702272 | 35 | 540 | 11693 | 14811 |

所有新项swap0、运行可用内存/磁盘满足32GiB保留线；累计23,879资源样本无违规。四个已完成sim按launch PID+start_ticks现场核实退出。本地gzip保留，既有无损证明与新gzip摘要复核通过；原控制器已删除本任务验收后的重复raw/远端gzip，archive-location与acceptance相同。旧walker不动，不重新扫描、复制或hash旧模型/大trace。

冻结运行器来自准备9f696b30、启动c7622fed；本阶段起点0f7f8235，未改Oracle定义、输入、配置、布局和窗口。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。

第32层两项输入SHA90276c4c5663fda1c2260d2ab91bf7c50d543032d7220504b2b638ec71b1e759；第53层两项ffe7a2b6971e96ac8e99738cd98cfa010bcc9e402e2f1e463809d6735e5b4a79，分别等于各自原baseline。各项config/output/baseline output/audit/raw/gzip SHA及完整资源、身份见[本轮批量复核](../../reports/qwen32b-oracle-20261107/hourly-1818-verification.json)和accepted目录。新增review-hourly1818-existing.py只读既有证据，不在冻结manifest、不部署、不运行实验或audit。历史监测状态交接/JSON替换错误保留，本轮无新实验故障。

## 当前队列、边界与发布

原Invocation e1bf1215bad84566bf6cbf8e6d3544f4和北京11月9日11:42:59.697194截止不变。18:20:07现场layer-053-warm1--pim_pwc：sim4176828/start_ticks225718472/PGID=SID4176828/CPU6，完整命令/cgroup/limits/memfd通过；sender35228双ticks未变，SSH60268/CIM639296431551803960/StartTime639296431551803966/父35228/CPU2。PID仅定位，队列自动继续，下次按实时active/accepted核验。

当前项50GiB三读通过，trace预算8,164,205,054B含临时副本与256MiB余量，小于8GiB。system.slice/xfy、memory.high/max=max、swap0、AS128GiB、32GiB运行保留线、单路与CPU2辅助/CPU6模拟不变；运行中不重套启动门槛。20项模拟wall与各自baseline wall总量比率估全回放30.410小时，仅调度估计，总工期仍暂估30–36小时。

完整ROI结果不是16K门禁或数值认证。原baseline13/14有效且不重跑，缺head_tail-warm4排除，旧32GiB不作分母；没有32B全CPU全流独立比较，旧严格数值失败及observer输出组/按角色唯一驱逐再访/全资源因果边缺口保留。每小时同一监测，另五级页表等待任务不属于本批次，不操作。

前12项已同步3fb864ad，第13–16项0f7f8235预检连接重置尚未push，历史失败保留。此阶段只暂存四项小结果、统计/资源、复核助手及前阶段发布回执；排除key、walker gzip、模型/大输入、其他脏改动及非本任务CHANGELOG增量。先核远端祖先再普通补推，独立ls-remote精确HEAD才算同步；publication-twenty-accepted.json为最终回执，回执随下一实质阶段提交，不循环造提交。网络失败明确记录本地已保存、GitHub未同步。
