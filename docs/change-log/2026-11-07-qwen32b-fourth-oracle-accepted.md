# 2026-11-07：32B第1层PTE L1D Oracle验收，累计4/66

用户授权六种Oracle/66项同64GiB配对，复用旧13项baseline。本项layer-001-warm1--pte_l1d于13:31:33完成自动独立验收；本轮13:30监测于13:32复核已有证据，原队列已进入PTE L2。没有重新audit、重跑case、采集模型/输入或改变资源线。

| 同层warm1配置 | 周期 | 相对baseline减少 | 加速比 |
|---|---:|---:|---:|
| baseline | 29,643,679 | — | 1 |
| L1 TLB Oracle | 27,843,622 | 6.072313% | 1.064648809 |
| STLB Oracle | 27,886,594 | 5.927351% | 1.063008233 |
| PWC Oracle | 29,640,207 | 0.011712% | 1.000117138 |
| PTE L1D Oracle | 27,935,326 | 5.762959% | 1.061153859 |

PTE L1D减少1,708,353周期。退休8,094,371、PIM476,160守恒；PIM独立walk仍242,741，walk周期和9,264,744→1,692,837、平均38.167199→6.973840。walk周期和变化不等于整体净周期变化，四项干预收益不可相加，只覆盖第1层warm1完整ROI。

PTE Oracle沿真实上层cache查询和填充路径工作，不是将整个walk直接改为固定4周期。测量窗PIM-bearing物理PTE Oracle发出/完成均197,566，其中自然L1D命中167,731、强制返回29,835；测量窗全部PTE读完成198,652，二者不能混用。PIM PTE references243,690、transactions197,566，均归L1D；保留共享/合并口径。全程675,984次Oracle完成另列，不冒充测量窗值。

## 来源、验收与归档

冻结运行器、64GiB布局、输入、窗口和模拟配置定义不变；本阶段起点提交65adc475已同步，准备9f696b30和启动c7622fed。新增review-fourth-existing.py仅复核已有回执和现场身份，未部署、不在manifest、不执行实验或audit。

模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2；布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。本项config SHAf8a0aa9eb71b988536eec826f973d68d1073dc1d436a93d2d23dc539a71e0a9b；output SHA9f9a0e24a43c933b0bfe4bd6c0973fc09d558a0c737a1f98e9e08fdaa9b5c368；baseline output SHAcfa75016ce0b2345c039151db70537bfce57cde329d88d8037aec46b5451955f。规范化全输入SHA3db33dfaef8801927320bcf262a9405f7cc200da79690a6be76b0f3b3f25ddd1与对应baseline和前三项相同。没有为写日志扫描或hash旧模型/大trace。

producer complete、sim0、两端validated、独立结果查询SSH0及两端小文件SHA通过；重连0，无case重试。转发ssh_exits=[1]为Sender.close主动关闭尚存转发的记录，保留原值，不能套用旧协议判失败。已有audit SHA76f96d293276d036c67f3479b63dfe32342de59c0a36b625eacc2737e32db00f通过复核；5480行、45组实际直方图、243746条walker（242741 PIM+1005 CPU）。全字段导出14815原始字段、56派生率、27统计族；export raw_summary与output逐项一致。

walker raw31199488B、gzip3730258B；raw SHAd5e64a9a4e1f8de42f7868f85d069be8241548a9469876b2f10683f210dde38d；gzip SHAbac57ff473cf702e55946a7438bda687be7930ecaa0701625ccd19e0e2d32253。无损验证回执及本地gzip摘要核对通过，原控制器已删除本任务已验收重复raw/远端副本，archive-location与acceptance一致；本地gzip保留，旧walker不动。PTE L2准入trace预算8,126,691,433B含单项临时副本及256MiB余量，低于8GiB，各块小于128MiB。

## 资源、交接查询和继续范围

本项1545资源样本：最低MemAvailable43,449,253,888B，峰值RSS15,766,679,552B，最低磁盘free57,337,593,856B，swap0。累计6590资源样本无违规。PTE L2启动三次50GiB准入通过；运行保留32GiB、system.slice/xfy、memory.high/max=max、swap0、AS128GiB和CPU2辅助/CPU6模拟、单路不变。

13:30只读监测恰逢项间切换，active.json已为validated、无simulator字段，首次查询报KeyError。追加只读状态查询确认第四项accepted、原服务active且无failure；这是监测对运行态结构的假设失效，不是实验失败。原始查询错误及交接现场保存在monitor-20261107-1330-transition.json；随后按新active完整核验，无任何重启或重跑。后续监测先分支处理running/validated状态，validated阶段不能据无simulator判失败。

PTE L1D sim4005006已核实退出；当前PTE L2 sim4135943/start_ticks224032242/PGID=SID4135943/CPU6，命令/cgroup/limits/memfd核验通过。Windows sender35228双ticks未变；SSH19776/CIM639296262938182790/StartTime639296262938182796/父35228/CPU2。后续继续现场核完整身份，PID只作定位。

原Invocation e1bf1215bad84566bf6cbf8e6d3544f4、北京11月9日11:42:59.697194截止不变。本项模拟1543.495秒、发送/收集1570.781秒；前四项同层warm1比率外推全回放30.690小时，仅调度估计，总工期仍暂估30–36小时。

完整ROI正式结果不同于16K门禁，不是数值认证；原baseline13/14不重跑、缺head_tail-warm4不纳入，旧32GiB不作分母。无32B全CPU全流独立比较，旧严格数值失败与observer输出组/按角色唯一驱逐再访/全资源因果边缺口仍保留。继续原66项队列，失败停整批、不自动重试、不提高资源线。

## 发布

前三项已同步65adc475，独立ls-remote精确HEAD通过，回执publication-third-accepted.json。本阶段只提交第四项小结果、完整统计/资源和只读复核证据，以及前阶段回执；排除key、walker gzip、旧大输入、其他脏改动及另8行CHANGELOG。先核远端祖先再普通push，独立ls-remote精确HEAD才记同步；publication-fourth-accepted.json为本阶段回执，随下一实质阶段提交，不循环造提交。若网络失败明确记录本地已保存、GitHub未同步。
