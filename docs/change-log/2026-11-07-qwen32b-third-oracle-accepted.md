# 2026-11-07：32B第1层PWC Oracle验收，累计3/66

用户授权六种Oracle、66项同64GiB配对，复用旧13项baseline。本项layer-001-warm1--pim_pwc于13:05完成自动独立验收；13:08监测在13:14完成已有验收证据和现场身份复核，PTE L1D已由原队列启动。没有重新audit、重新采集输入或重跑case。

| 指标 | baseline | PWC Oracle |
|---|---:|---:|
| 测量周期 | 29,643,679 | 29,640,207 |
| 相对baseline周期减少 | — | 3,472（0.011712%） |
| 相对baseline加速比 | 1 | 1.000117138 |
| 测量退休指令 | 8,094,371 | 8,094,371 |
| PIM指令 | 476,160 | 476,160 |
| PIM独立walk | 242,741 | 242,741 |
| PIM walk周期和 | 9,264,744 | 9,238,117 |
| 平均PIM walk周期 | 38.167199 | 38.057506 |

本项收益很小；PWC Oracle没有消除独立walk。原输出全程mmu.pim_perfect_pwc_walks为865,655，证明干预实际生效，这一全程计数不冒充测量窗计数。walk周期和减少26,627不等于全局净周期减少3,472。此前L1与STLB同ROI周期分别减少6.072313%与5.927351%；三项干预收益不可相加、差值也不直接作为独立瓶颈分量。结果只限第1层warm1，不能推广为其他层、其他预热窗口或全模型结论。

## 来源、版本和验收

冻结运行器、配置定义和数据来源不变，当前HEAD d2ab04c7记录前两项结果；运行器准备9f696b30和启动/查询修复c7622fed。新增review-third-existing.py仅复核已有小文件和现场身份，不在冻结manifest中，不部署、不调用运行、采集或audit入口。

模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；64GiB布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。

PWC config SHA7aa6bc5aaa1ba4ac9aec1eadc7fa3bfc7b0777b227b6ac807793d257c4c38c2a；output SHA0b3fd3622bfbe2ae26245436704c34c39dd235c42a2a168482f3d732a831ac9f；baseline output SHAcfa75016ce0b2345c039151db70537bfce57cde329d88d8037aec46b5451955f。规范化全输入SHA3db33dfaef8801927320bcf262a9405f7cc200da79690a6be76b0f3b3f25ddd1与对应baseline及前两项一致；没有重新扫描/hash旧模型或大trace。

producer complete、sim0、两端validated、独立结果查询SSH0及两端小文件摘要复核通过；0重连、无case重试。数据转发ssh_exits=[1]为Sender.close主动关闭尚存转发的记录，保留原值，按同协议最终查询和SHA验收。已有audit SHA ff105fe7a600bdde4a76f22ba4a95bc6253a853f72a73f03f3699a93aca895cc，5480分组行、45组实际直方图、243746条walker（242741 PIM加1005 CPU）通过。全字段导出14816原始字段、56派生率、27统计族；export raw_summary与output summary一致。

walker raw31,199,488B，gzip3,763,726B；raw SHA bdb0454cfda9ea4fd071315bae1cce330912a516a6db91d33b3d6b1dfb044556；gzip SHA f2d7708b6a6b9e342554d9f59b5bbd1a4b9b85960bff8a83540663bdd92bd096。本地gzip保留、无损验证回执通过；原控制器已删除验收后的本任务重复raw和远端副本，archive-location与本地acceptance一致，旧walker不动。后续PTE L1D准入trace预算8,122,961,175B含临时副本和256MiB余量，小于8GiB，每块小于128MiB。

## 资源、现场和待办

PWC单项1655资源样本，最低MemAvailable44,245,999,616B、峰值RSS15,910,371,328B、最低磁盘free57,228,738,560B、swap0。现场累计5528样本无违规；PTE L1D启动三次50GiB门槛通过。运行中32GiB保留线、system.slice/xfy、memory.high/max=max、swap0、AS128GiB、CPU2辅助/CPU6模拟、单路均不变。

PWC sim3978309已核实退出。当前PTE L1D sim4005006/start_ticks223875139/PGID=SID4005006/CPU6，完整命令、cgroup、limits、memfd SHA现场核验。Windows sender35228双ticks未变；SSH16212/CIM639296247230414080/StartTime639296247230414084/父35228/CPU2。PID只作定位，后续仍按现场active和完整身份核对。

原服务Invocation e1bf1215bad84566bf6cbf8e6d3544f4和北京11月9日11:42:59.697194截止不变。PWC模拟1653.022秒、发送/收集1680.688秒；前三项同层warm1模拟比率外推全回放30.898小时，仅调度估计，总工期仍暂估30–36小时。继续原66项队列，失败停整批、不自动重试、不提高资源线。

这是完整ROI正式回放，不是16K小门禁，也不是数值认证。旧13项baseline不重跑，head_tail-warm4缺基线继续排除；旧32GiB不作分母。没有32B全CPU全流独立比较，旧严格数值失败和observer输出组、按角色唯一驱逐再访、全资源因果边缺口仍保留。

## 发布

12:58前两项已普通补推至d2ab04c7，独立ls-remote精确HEAD通过，publication-recheck1258.json。此前第一/第二项网络失败为历史记录。本阶段只提交本项小结果、完整统计/资源、复核助手及前阶段同步回执；排除key、walker gzip、大输入、其他脏文件及另8行CHANGELOG。按远端祖先核验后普通push、独立ls-remote精确HEAD确认同步；第三项最终回执publication-third-accepted.json随下一实质阶段提交，不循环造提交。若失败明确记录本地已保存、GitHub未同步。
