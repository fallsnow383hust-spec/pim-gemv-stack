# 2026-11-07：32B Oracle复核至12/66，两个warm1窗口六种齐全

用户授权66项同64GiB配对并要求每小时监测。16:13轮次于16:14复核第11层PTE L1D/L2/LLC三个新增完整ROI结果，累计12/66；第1层与第11层warm1各六种均完成。已有audit回执、两端小文件摘要、归档及现场完整身份通过；没有重新audit、采集或回放。

第1层baseline29,643,679周期，第11层baseline29,559,280周期；每列只与自己的baseline配对。12项退休8,094,371/PIM476,160守恒。收益不可相加、差值不直接代表独立瓶颈分量，不外推全模型或其他ROI。

| Oracle | 第1层warm1周期 | 周期减少 | 第11层warm1周期 | 周期减少 |
|---|---:|---:|---:|---:|
| pim_l1 | 27,843,622 | 6.072313% | 27,572,376 | 6.721760% |
| pim_stlb | 27,886,594 | 5.927351% | 27,626,650 | 6.538150% |
| pim_pwc | 29,640,207 | 0.011712% | 29,547,734 | 0.039060% |
| pte_l1d | 27,935,326 | 5.762959% | 27,759,602 | 6.088369% |
| pte_l2 | 28,075,560 | 5.289893% | 27,929,523 | 5.513521% |
| pte_llc | 28,599,866 | 3.521199% | 28,527,883 | 3.489249% |

第11层PTE L1D/L2/LLC独立PIM walk均242,750；平均walk由baseline37.949289降为6.973998/9.974237/20.084836，walk周期和由9,212,190变为1,692,938/2,421,246/4,875,594。请求/walk周期和不等于净全局周期损失。

三种PTE Oracle均沿真实上层查询/填充路径，不是整个walk固定4/14/40周期。测量Oracle完成199,196/184,778/185,703；L1D项自然L1D命中169,357、强制返回29,839；L2项保留154,939次自然L1D，L2自然10/强制29,829；LLC项保留L1D155,864/L2 10次自然命中，LLC自然11/强制29,818。全程Oracle完成396,665/367,598/367,614另列，不能冒充测量窗。

## 验收、版本和资源

三项producer complete、sim0、两端validated、独立结果查询SSH0、规范化输入SHA与各自baseline相同，两端小文件SHA通过；重连均0、无case重试。转发ssh_exits=[1]保留为Sender.close主动关闭尚存转发的记录，不套旧协议误判。各项已有独立audit通过；均5480分组行、45组实际直方图、243756条walker（242750 PIM+1006 CPU）、14815原始字段/56派生率/27统计族，export raw_summary逐项等于output。

| 新项 | sim秒 | 发送收集秒 | 资源样本 | 最低可用内存B | 峰值RSS B | 最低磁盘B | gzip B |
|---|---:|---:|---:|---:|---:|---:|---:|
| layer-011-warm1--pte_l1d | 939.323 | 966.828 | 942 | 44625809408 | 15794577408 | 57353187328 | 3729952 |
| layer-011-warm1--pte_l2 | 944.341 | 971.375 | 947 | 44573278208 | 15794610176 | 57352101888 | 3734989 |
| layer-011-warm1--pte_llc | 959.793 | 987.532 | 962 | 44136038400 | 16330280960 | 57341767680 | 3753028 |

三项资源swap均0，运行可用内存/磁盘满足32GiB保留线；累计16,349样本无违规。已完成三个sim按launch PID+start_ticks核实退出；新本地gzip保留，raw31,200,768B每项，无损验证及gzip摘要通过，原控制器已删除已核验重复raw和远端gzip，archive-location与acceptance一致。旧walker不动；不重新扫描、复制或hash旧模型/大trace。

本阶段起点e2411395，之前第5–9项同步失败仍待补推；冻结运行器来自准备9f696b30、启动c7622fed，没有改变Oracle定义、配置、窗口或布局。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；64GiB布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。三项完整规范化输入SHA均e5f61381c23b5e4b211b8cfe9faaafc7f877785c0ef1a3574a6a72124a0c07ea，与第11层baseline相同。

每项config/output/baseline output/audit/raw/gzip SHA与详细资源/身份见[本轮批量复核](../../reports/qwen32b-oracle-20261107/hourly-1613-verification.json)及accepted目录。新增review-hourly1613-existing.py只读复核已有证据，不在冻结manifest、不部署、不执行实验或audit。历史查询交接KeyError与本地JSON替换WinError5保留，均已收敛为监测问题；本轮无新增实验故障。

## 当前队列与发布

原Invocation e1bf1215bad84566bf6cbf8e6d3544f4、北京11月9日11:42:59.697194截止不变。16:14当前layer-032-warm1--pim_l1的sim4156550/start_ticks224942193/PGID=SID4156550/CPU6，完整命令/cgroup/limits/memfd通过；sender35228双ticks未变，SSH5420/CIM639296353934362900/StartTime639296353934362904/父35228/CPU2。后续按现场身份，不凭历史PID。

当前项50GiB三读通过，trace预算8,149,181,709B含临时副本及256MiB余量<8GiB，每块<128MiB；system.slice/xfy、memory.high/max=max、swap0、AS128GiB、32GiB运行保留线、单路和CPU2辅助/CPU6模拟均不变。运行中不重套启动门槛。12项wall总量相对各自baseline估全回放30.775小时，仅调度估计，总工期仍暂估30–36小时。

完整ROI正式结果不同于16K门禁，不是数值认证；原baseline13/14不重跑，缺head_tail-warm4排除、旧32GiB不作分母。无32B全CPU全流独立比较，旧严格数值失败与observer输出组/按角色唯一驱逐再访/全资源因果边缺口仍保留。保持每小时同一监测；其他五级页表任务不属于本批次、不操作。

本轮只暂存三项小结果、完整统计/资源、复核助手与前阶段回执；排除key、walker gzip、模型/大输入、其他脏改动及非本任务CHANGELOG增量。先核远端祖先再普通push，独立ls-remote精确HEAD后才记同步；publication-twelve-accepted.json为最终回执，随下一实质阶段提交，不循环造提交。网络失败明确记录本地已保存、GitHub未同步。
