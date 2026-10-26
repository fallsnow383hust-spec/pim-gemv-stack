# 2026-10-26 · Stage536资源守卫触发，Qwen队列停止

## 目标、前后状态和范围

用户已授权1.7B/7B/14B全层BF16、F32 KV、context256、单应用线程、1＋1、每模型baseline加六种Oracle，共21项，允许夜间自动接续且不重复确认。该授权不允许增额或盲目重启失败队列。本次继续检查原控制器，没有启动新实验、改模拟器或资源门槛。

此前1.7B七项已完成并独立复算，7B采集覆盖通过、转换中，14B等待内存准入。22:43:37原控制器自动放行14B参考执行；22:43:41触发 task RSS/swap guard，控制器停止自己的7B转换和14B参考执行后退出。本次现场核对启动记录、状态/事件和相关进程组及任务路径，确认无本任务残留进程；没有操作其他Virtuoso项目。

最终仍为**7/21项**：1.7B成功结果有效；7B原始native采集文件2,947,436,045字节保留，但转换/native操作数验证未完成，没有Qwen模拟回放结果；14B参考执行未验收、未采集trace。不能把中止的准备阶段补成结果，不能宣称三模型完成。

## 确认的触发条件和证据缺口

冻结源码判定是运行中job进程树RSS合计小于40GiB且VmSwap合计为0；联合错误表示至少一项不满足。**没有保存触发时RSS和VmSwap的具体数值，无法确定是RSS达到40GiB，还是出现非零swap。**

旧守卫在抛错前尚未写出失败样本；两份GNU time资源报告及未完成的conversion.json均为0字节。最后resources-current.json修改时刻22:43:37，比失败早4秒，只含磁盘、系统MemAvailable和存储量，不含job RSS/swap。该样本磁盘/系统内存正常不能反证随后任务资源触发。停止后的系统可用内存及全局swap也不能用来还原失败瞬间或归因给本任务。

14B参考日志最后的AMX/CPU缓冲选择信息不构成资源异常的根因证据。本次失败发生在宿主准备阶段，Qwen尚未开始PIM模拟回放；没有证据将其写成PIM时序/Oracle验收失败。

## 保存的证据和来源

reports/stage536-multimodel/failure-evidence-20261026-2243/保留17个小型状态/日志/配置文件（99,547字节）、进程及当前内存检查记录，另取两个小型源码并核对冻结清单。下载字节SHA256全部相等；没有扫描、复制或重新hash模型/trace/大布局，没有删除历史输入。

- 运行驱动campaign.py SHA256：a760d32dd61ecf39475a30d6096f0a157a6e4bb226123124f50c6364fcb498b2。
- 资源守卫linux_gate.py SHA256：2e50d09287050bb853f4ee8a4577f909ebdbbeebdfb182eeebdf5f5822ca2e9f。
- Stage534模拟器身份不变：0561d792a3e6f8ccec3917dd0bb4e2a0ce8b6690d650a1611d0fd71bbe38f565；本次仅读取已有manifest，不重hash二进制。
- 原失败目录：/home/xfy/projects/pim-gemv-stack-stage512-20260927/stage536-qwen-large-pilot-v1。原控制器为一次性启动设计，禁止再次对该目录prepare/run。

原始小文件哈希、阶段、空报告、守卫逻辑及未知数值见[结构化失败记录](../../reports/stage536-multimodel/RESOURCE_FAILURE_20261026.json)。本次只做只读核查和记录，没有通过改变窗口、上限或舍弃样本修出正收益；没有新增功能测试或重跑正式case。

## 停止、监测与后续条件

由于触发样本缺失且原控制器已终态失败，不能确认安全恢复方式。本轮保持停止，保留7B采集；恢复前应让独立运行逐job保存RSS、VmSwap、PID启动时刻和失败前后样本，分别记录哪项触线，然后再决定任务隔离方式。未擅自实施重跑、放宽零swap要求或提高40GiB上限。

应用工具已删除stage536监测自动化，返回deleteStatus=deleted。原定义备份在AUTOMATION_BEFORE.toml，删除回执在AUTOMATION_DELETED.json；聊天及数据未归档/删除。删除无可推进任务的重复巡检，不代表21项实验完成，也不承诺资源恢复后自行重启。新的恢复运行应保留原失败目录，使用独立目录、相同Stage534及实验定义，继续各模型自己的trace/布局/baseline配对；不重跑1.7B或拿其作Qwen基线。

检查点和恢复事项见[停止交接](../../reports/stage536-multimodel/STOPPED_20261026.md)。NIGHT_STATUS和NIGHT_MONITOR顶部已标记终态，历史启动记录保留但不再作为当前运行依据。

此前成功记录已确认推送至c944368。本次只暂存本任务失败记录/检查点，普通commit/push到codex/stage536-multimodel-20261026，若网络失败则明确区分本地保存与远端同步；不force push、不合并默认分支。

## 本轮推送记录

停止及失败记录已本地提交为99af0a0。第一次普通push连接github.com:443约21秒后失败（Could not connect to server），尚未确认新失败记录同步；上次确认远端为c944368。保留错误后在当前回合做一次有界普通重试。监测自动化已删除，不承诺后续定时自动推送，也不因此重启实验。
