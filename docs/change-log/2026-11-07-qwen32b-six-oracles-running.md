# 2026-11-07：32B六种Oracle服务已启动，六组小门禁通过

## 用户目标与现场结果

用户选择六种Oracle、询问几十核并发和工期，随后本人回复“已输入”。按准备提交9f696b30的66项范围首次启动；原13/14 baseline保留，缺基线head_tail-warm4不补跑。当前首项layer-001-warm1--pim_l1运行，正式接受0/66。六组16K stock/observer等价且Oracle行为核验通过，小门禁不计正式结果。

实际服务 `pim-qwen32b-oracle-20261107.service` 于北京11月7日11:42:59.697194启动，Invocation `e1bf1215bad84566bf6cbf8e6d3544f4`；48小时截止11月9日11:42:59.697194，单项计算上限2小时。命名空间qwen32b-oracle-20261107-v1、端口17741。认证等待未计时，启动/门禁/传输/审核均包含在批次窗口内。

## 入口失败和修复

原auth_entry启动后只读核验查询把Python嵌入字符串中的b'\0'转为NUL，SSH远端报“source code cannot contain null bytes”。服务早已成功激活并继续小门禁，Windows发送器未启动，尚无正式输入派发。保存entry-failure.json、authentication-return.json和activation-first-check.json。

dispatch_existing.py先确认该精确失败、认证返回0、无发送器once及无Windows重放工作进程；只将查询中的NUL分隔表达式改为bytes([0])，核对同一Invocation及完整身份、原截止和6组门禁，才首次启动唯一发送器。没有重新认证或重启服务，没有重新prepare/deploy或重新执行正式case；原部署auth_entry/manifest/失败证据未改。未来准备源码auth_entry.py同样修正，并新增远端查询编译回归测试，7项本地合成测试通过。此次修复不改变模拟器、输入或性能定义。

## 身份、资源及冻结来源

controller PID3974496/start_ticks223378350/PGID=SID3974496/CPU2；首sim PID3975486/start_ticks223391052/PGID=SID3975486/CPU6。PID只作定位，完整命令、cgroup、limits和memfd另行核验；memfd SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3匹配冻结binary。Windows sender35228及初始SSH46216的完整命令、父进程、CIM和StartTime双ticks、CPU2保存于windows-live-first.json。后续任务的sim/SSH身份按现场核验，不能沿用历史PID。

system.slice/xfy，memory.high/max=max，memory.swap.max/current0、任务VmSwap0、AS128GiB；CPU2辅助/CPU6模拟。启动三次可用内存约51.34–51.39GiB，均过50GiB；首次运行样本可用约43.71GiB、任务RSS约8.50GiB、swap0、磁盘约39.99GiB。部分运行RSS不是峰值，不据此增加并行度。原32GiB运行内存/磁盘保留线和8GiB trace总预算、128MiB单块及<16MiB队列不变。

模型revision、输入和布局同准备日志；每项正常化输入SHA最终必须匹配对应baseline。没有重新扫描/hash模型或旧大trace，旧walker只stat。输入emitted仅传输计数，不是退休/完成百分比。最终需validated producer/sim、独立observer/walker审核、全字段export和资源验证，才增加接受数。

## 结论边界、同步与跟进

预估仍为基线耗时26.697小时，含验收先预算30–36小时，待首项真实完成校正；28物理核但内存保留规则支持保守1路。不能混用旧32GiB分母，不扩大选定ROI为全模型、全CPU独立或数值认证；原observer输出组/逐角色唯一驱逐页再访/全资源因果边缺口与请求周期和的边界保留。

唯一新十分钟监测32b-oracle沿用当前继承聊天，先确认旧32b已不存在，无平行监测。运行器逐项独立验收再启动下一项；失败保存现场并停止，不自动重试。全部完成或明确失败且两端工作进程/服务/端口退出、报告及同步状态已保存后删除监测，不归档聊天。

准备提交9f696b30的两次GitHub尝试：首次远端祖先确认f06274a4后push连接重置；第二次独立预检无法连接443。回执publication-attempt1.json/publication.json保留；此前本地已保存、GitHub未同步确认。此次实质启动日志普通提交并再次核远端关系/普通push/独立ls-remote；最终以publication-running.json为准。只提交本任务小文件，另外8行CHANGELOG及其余工作区改动不动，不提交key/walker/模型/大输入。
