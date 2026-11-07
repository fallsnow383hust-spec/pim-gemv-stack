# 2026-11-08：32B六种Oracle传输失败收尾，21/66保留

用户授权的同64GiB六种Oracle/66项批次在2026-11-07 18:43:59.069北京时间失败停止；11月8日03:25心跳接续后现场确认。本次新增复核第21项第53层warm1 PWC，保留21项完整独立验收；第22项第53层PTE L1D失败，后44项未启动。warm1为21通过/1失败/14未启动，warm4为0通过/30未启动。原baseline13/14保持，缺head_tail-warm4仍排除。

## 故障与真实退出

第22项18:30:19.745启动，运行819.326秒，服务器读取输入帧头遇EOF，随后同一存活case未在限定时间内重连，报 `same live case did not reconnect in time`。原控制器按既有失败保护核对start_ticks并SIGTERM，模拟器实际退出码-15；失败证据保存后控制器自行退出。没有达到单项2小时或原48小时截止，没有触发资源守卫。帧错误中的“no bytes consumed”只指不完整帧，不表示此前整个case没有消耗输入。并非Oracle性能或数值验收失败。

本地最后progress为18:40:50，emitted10,700,000/16,188,743只是输入传输数量，不是退休/完成比例。Windows sender.stdout/stderr和该项ssh.stderr均0字节，没有sender-failure回执；只据此不能判断发送器是被关闭、系统中断还是网络故障。选定时间段电源/启动事件只发现Kernel-General时间类事件，没有足够证据归因睡眠/关机。服务器journal的BrokenPipe出现在控制器异常清理之后，不作为Windows侧断线根因。原失败、空日志和不确定性均保留，不以猜测填补退出码。

03:29现场独立退出核验通过：原controller3974496/start_ticks223378350、第22项sim4179493/start_ticks225822355及第21项sim4176828/start_ticks225718472均已退出；扫描任务命令和cgroup没有本任务工作进程，原service inactive/not-found、cgroup不存在、17741监听和连接均为空。Windows成功CIM与Get-Process查询无本任务sender/SSH/audit工作进程；不是查询失败的空数组。没有重新发送终止信号，也没有操作独立五级页表服务。原Invocation e1bf1215bad84566bf6cbf8e6d3544f4及原11月9日11:42:59.697194截止保留为历史身份，未重置或重新启动。

## 第21项正式结果

第53层warm1 PWC baseline29,564,090→29,552,954周期，减少11,136（0.037667%），speedup1.000376815。退休8,094,371/PIM476,160守恒；独立PIM walk仍242,767，walk周期和9,305,598→9,276,288，平均38.331396→38.210663；周期和不等于净全局损失。全程perfectPWC485,512证明干预生效，但不冒充测量窗计数。

既有producer complete、sim0、独立结果查询SSH0、两端validated、输入SHA等于对应baseline、audit/acceptance/export及两端小文件SHA通过复核，没有重跑audit或性能case。数据转发ssh_exits=[1]仍为Sender.close主动结束转发的原值；收回与独立查询成功不能按旧协议误判。第21项模拟1011.373秒、发送收集1039.515秒、重连0；5480分组行、45组真实直方图、243773条walker（242767 PIM+1006 CPU）、14814原始字段/56派生率/27统计族。raw31,202,944B，已验证无损gzip3,759,140B本地保留，原控制器已删除验收后的远端重复副本；archive-location与acceptance匹配。

第21项1014资源样本，最低可用内存43,619,598,336B、最低磁盘57,319,141,376B、峰值RSS16,879,771,648B、swap0。失败第22项819样本，最低可用内存44,554,604,544B、最低磁盘57,349,545,984B、峰值RSS15,793,545,216B、swap0。全服务25,311资源样本无违规，最低可用内存40,150,978,560B、最低磁盘37,925,576,704B、峰值RSS16,924,565,504B。原32GiB运行保留线/50GiB启动三读、AS128GiB、单路CPU2辅助/CPU6模拟、memory.high/max=max和swap0均保持，RSS仅观察。

第22项启动trace预算8,167,964,194B含临时空间和256MiB余量，仍小于8GiB。失败partial walker4,218,880B留在原服务器目录，仅stat，没有读取、hash、复制或删除；没有完整producer/output/observer/metrics或正式结果，不计接受项、不做性能推导。既有原始模型/大trace和旧walker不动。

## 来源、边界和后续

冻结准备9f696b30、启动c7622fed，上一记录提交1e746cac；本次未更改Oracle、布局、窗口、输入或运行器。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81；MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2。第21项输入SHAffe7a2b6971e96ac8e99738cd98cfa010bcc9e402e2f1e463809d6735e5b4a79，与第53层原baseline一致。

[第21项两端复核](../../reports/qwen32b-oracle-20261107/twentyfirst-accepted-verification.json)、[失败/退出及逐文件SHA](../../reports/qwen32b-oracle-20261107/failure-close-20261108/verification.json)、[资源和根因边界摘要](../../reports/qwen32b-oracle-20261107/failure-close-20261108/summary.json)及server小文件副本保留。review-close-existing.py只复核新发现的一项既有验收，不在冻结manifest、不部署；未执行audit_completed或collect_metrics。小文件逐字节复制并独立核SHA；日志中的失败和真实partial不能当成完整正式统计。

21项仅为各自同64GiB ROI配对，不能相加Oracle收益、混用旧32GiB分母或外推全模型；无32B全CPU全流独立比较，不是数值认证，observer output-group/按角色唯一驱逐再访/全部资源占用者因果边缺口仍在。此前30–36小时仅调度估计，本批已失败停止，不再给完成时间。

按失败停整批合同不自动重试，后续恢复须另有明确授权和方案。两端无残留及报告/同步状态保存后删除唯一32b-oracle监测，不归档聊天。只同步本任务小文件，排除key、walker/模型/大trace、其他脏改动和非本任务CHANGELOG增量。第13–20项此前0f7f8235/1e746cac预检失败，先核远端祖先再普通补推；独立ls-remote精确HEAD才算同步，以publication-close.json为最终状态。网络失败记本地已保存、GitHub未同步，回执保存在本地，不循环造提交。
