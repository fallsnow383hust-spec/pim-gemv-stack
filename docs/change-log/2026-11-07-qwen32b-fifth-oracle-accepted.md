# 2026-11-07：32B第1层PTE L2 Oracle验收，累计5/66

用户授权六种Oracle/66项同64GiB配对，复用旧13项baseline。本项layer-001-warm1--pte_l2于13:57:56完成自动独立验收；14:00监测于14:01复核已有验收回执和现场身份，原队列已进入PTE LLC。没有重新audit、重跑case、采集输入或调整资源线。

| 同层warm1配置 | 周期 | 相对baseline减少 | 加速比 |
|---|---:|---:|---:|
| baseline | 29,643,679 | — | 1 |
| L1 TLB Oracle | 27,843,622 | 6.072313% | 1.064648809 |
| STLB Oracle | 27,886,594 | 5.927351% | 1.063008233 |
| PWC Oracle | 29,640,207 | 0.011712% | 1.000117138 |
| PTE L1D Oracle | 27,935,326 | 5.762959% | 1.061153859 |
| PTE L2 Oracle | 28,075,560 | 5.289893% | 1.055853525 |

本项减少1,568,119周期，较PTE L1D多140,234周期。退休8,094,371、PIM476,160守恒；PIM独立walk仍242,741，walk周期和9,264,744→2,418,576，平均38.167199→9.963607。walk周期和变化不是净全局周期变化；各Oracle收益不可相加或将差值直接解释为独立延迟分量。只覆盖第1层warm1完整ROI，不外推全模型。

## Oracle路径和验收

PTE L2沿真实上层cache查询/填充路径，不是全部PTE或整个walk统一14周期。测量窗Oracle issued/completed180,339，其中自然L1D命中150,504，转发到L2的29,835次由9次自然命中和29,826次强制返回组成。测量窗全部PTE读完成181,425，不能与Oracle完成数混用。PIM PTE references为L1D176,939/L2 66,628，physical transactions为L1D150,504/L2 29,835；共享合并口径保留。全程Oracle完成610,498另列，不冒充测量窗。

producer complete、sim0、两端validated、独立结果查询SSH0、同baseline规范化输入SHA及两端小文件摘要复核通过；重连0，无case重试。转发ssh_exits=[1]保留为Sender.close主动关闭尚存转发的记录，不套旧协议误判失败。已有audit SHAe90da6705a6cf598c7b2097cf9583f0188b543ae9d0ad55964d3ccba43a3c813通过；5480行、45组实际直方图、243746条walker（242741 PIM+1005 CPU）。全字段导出14815原始字段、56派生率、27统计族，raw_summary逐项等于原output。

本阶段起点bbe87af8已同步；冻结运行器来源准备9f696b30、启动c7622fed，未改定义、布局或输入。新增review-fifth-existing.py只复核小文件和现场身份，不在manifest、不部署、不执行实验或audit。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；64GiB布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。

本项config SHAc3e97eb1c3e2ddd49602cc47eefee069f05fe175f15c3d217ea4e883ad3f9e1a；output SHA8e29a538093680b8a7fabf172c3903205b9d8790770c09059b61746991a77c7a；baseline output SHAcfa75016ce0b2345c039151db70537bfce57cde329d88d8037aec46b5451955f。规范化全输入SHA3db33dfaef8801927320bcf262a9405f7cc200da79690a6be76b0f3b3f25ddd1与对应baseline及前四项一致；没有扫描或hash旧模型/大trace。

walker raw31199488B、gzip3736646B；raw SHAe8cb2702f9e6157e9f354d7ee5475e4219c10fd39ec96e4134f977d8407a23ca；gzip SHAd0fa8de1f1b3e620b0c78f7ac11173a221dbcd06d8ae055c92b70310a796ee9e。无损验证回执及本地gzip摘要通过；原控制器已删除本任务已验收重复raw/远端副本，archive-location与本地acceptance相同，旧walker不动。下一PTE LLC准入trace预算8,130,428,079B含临时副本及256MiB余量，小于8GiB，每块小于128MiB。

## 资源、当前身份和待办

本项1557资源样本：最低MemAvailable44,343,898,112B，峰值RSS16,190,267,392B，最低磁盘free57,362,427,904B，swap0。现场累计8303样本无违规，PTE LLC启动三次50GiB门槛通过。运行32GiB保留线、system.slice/xfy、memory.high/max=max、swap0、AS128GiB、CPU2辅助/CPU6模拟及单路不变。

PTE L2 sim4135943已核实退出；当前PTE LLC sim4137804/start_ticks224190535/PGID=SID4137804/CPU6，完整命令/cgroup/limits/memfd核验通过。Windows sender35228双ticks未变；当前SSH49108/CIM639296278771050710/StartTime639296278771050710/父35228/CPU2。历史PID仅定位，后续继续现场核完整身份。

原Invocation e1bf1215bad84566bf6cbf8e6d3544f4和北京11月9日11:42:59.697194截止不变。本项模拟1555.466秒、发送/收集1583.281秒；前五项同层warm1比率外推全回放30.612小时，仅调度估计，总工期仍暂估30–36小时。

此前13:30监测KeyError为validated交接时无simulator字段，证据保留；本轮无新故障。后续先区分running/validated，交接阶段无simulator不能判失败。完整ROI正式结果不同于16K门禁，也不是数值认证。原baseline13/14不重跑、head_tail-warm4缺基线排除、旧32GiB不作分母。无32B全CPU全流独立比较，旧严格数值失败及observer输出组/按角色唯一驱逐再访/全资源因果边缺口保留。继续原66项队列，失败停整批、不自动重试、不提高资源线。

## 发布

前四项已同步bbe87af8，独立ls-remote精确HEAD通过，publication-fourth-accepted.json。本阶段只提交第五项小结果、完整统计/资源与复核证据，以及前阶段回执；排除key、walker gzip、大输入、其他脏文件及非本任务12行CHANGELOG（原8行加其他任务新增4行）。先核远端祖先再普通push，独立ls-remote精确HEAD确认后才记同步；publication-fifth-accepted.json为本阶段最终回执，随下一实质阶段提交，不循环造提交。网络失败时明确记录本地已保存、GitHub未同步。
