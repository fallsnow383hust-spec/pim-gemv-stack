# 2026-11-07：32B首项L1 TLB Oracle独立验收，1/66

## 目标、结果与可比基线

继续用户授权的六种Oracle/66项同64GiB配对，复用原13项基线。12:10自动完成layer-001-warm1--pim_l1；12:18监测复核既有验收回执及两端小证据，未重复audit或回放。当前1/66，第二项同层warm1的STLB Oracle已由同一控制器依序启动。

| 指标 | 同窗口baseline | L1 TLB Oracle |
|---|---:|---:|
| 测量周期 | 29,643,679 | 27,843,622 |
| 测量退休指令 | 8,094,371 | 8,094,371 |
| PIM指令 | 476,160 | 476,160 |
| PIM独立walk | 242,741 | 0 |
| PIM L1 effective miss | 9,751,282 | 0 |

周期减少1,800,057，即6.072313089%；同工作量加速比1.064648809。L1 Oracle仍执行并记录tag探测，实际TLB状态演化随干预变化，不能把Oracle的tag miss数量当作原基线的局部性结论。此结果只限第1层warm1完整ROI，不外推全模型或其余六种/66项。独立walk周期和9,264,744不是可直接相减的净全局损失。

## 来源与冻结条件

运行实现基于准备9f696b30和启动c7622fed；本次没有源码、配置或运行参数变化。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd，冻结binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2，64GiB布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。

本项config SHA53a003ab77540e4f57a85a1f35b8b7b8334620f5cb46c0a21b2537dd0762f78d；output SHA1a4acd8af6a284cf97468143e1dff9c7867bdd5799ac32d67788faeb7797aa14，对照baseline output SHAcfa75016ce0b2345c039151db70537bfce57cde329d88d8037aec46b5451955f。规范化完整输入SHA3db33dfaef8801927320bcf262a9405f7cc200da79690a6be76b0f3b3f25ddd1与已验收baseline一致。27121568条传输包含一条lookahead；测量、预热和输入总量分开，不把传输进度当退休。

## 验收与资源

producer complete、sim退出0、server/client validated；1528个资源样本swap0，整机最低可用40,150,978,560B，任务峰值RSS15,770,202,112B，磁盘最低42,688,077,824B，原32GiB保留线全部通过。不是小样本门禁，而是完整所选ROI的正式配对。

自动独立audit通过，5480行分组、29组实际存在直方图、631条CPU walker一致；PIM walk被Oracle消除，未伪造无样本直方图。全字段导出14,808原始字段、56派生率、27组统计。此次只核对已存在audit的SHA及内容与两端文件摘要，不重复audit。walker原始80768B，gzip13927B，两端解压SHA验证后保留本地gzip；只删除本任务重复raw和远端gzip，远端archive-location回执与本地acceptance完全一致，历史数据不动。

原数据转发SSH关闭记录返回1；发送器close实现会主动结束尚存转发进程，不能把它当成独立结果查询的返回码。最终结果查询SSH返回0，收回gzip命令成功且摘要匹配；producer完整输入SHA/counts及sim0独立验证通过。帧数16261、重连0，未重送case。所有错误/退出记录原样保留。

## 运行接续与时间估算

同服务Invocation e1bf1215bad84566bf6cbf8e6d3544f4，原11月9日11:42:59.697194截止不变。首sim3975486已退出；当前STLB sim3977253/start_ticks223546546/PGID=SID3977253/CPU6，完整命令、cgroup、limits、memfd SHA现场核验。Windows sender35228的原双ticks不变；当前SSH8804，CIM ticks639296214376055860、StartTime639296214376055868，父35228、CPU2。PID仅定位，后续仍须现场完整核对。

首项模拟1526.918秒，发送与验收总1534.937秒，baseline1370.465秒。用此单项比率校正全矩阵回放约29.745小时，仅作调度估计；不同Oracle及warm4耗时待实测，含验收继续预算30–36小时。原资源边界和1路不变，累计2248资源样本无违规。已有13项baseline不重跑，head_tail-warm4继续排除。

32B无独立全CPU全流对照；旧严格数值失败及observer缺输出组、按角色唯一驱逐再访和全资源因果边等边界保留。不能以旧32GiB计算speedup，不能把请求延迟和当净全局周期损失。

本阶段将正式结果小文件、完整统计、验收/资源、前阶段同步回执和日志普通提交。排除gzip walker、key、大输入及其他工作区改动/另8行CHANGELOG。先核远端祖先，普通push后独立ls-remote精确HEAD才称同步，回执publication-first-accepted.json；网络失败如实记录，不循环单独提交回执。
