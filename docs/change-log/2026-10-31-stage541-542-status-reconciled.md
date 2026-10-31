# 2026-10-31：科学队列完整验收，大模型保护终止与滞后状态更正

用户询问实验进展。本轮首先检查旧记录、真实服务器状态和Windows助手，不使用10月30日09时的过期PID/完成数推断当前运行。科学Stage542已完成；LLM Stage541已保护终止。范围、baseline、选样、预热及硬件未变，没有prepare/build/deploy或重跑。

## 实际完成范围与结果

Stage542于10月30日10:49:58完成176正式＋4gate：ATAX/BiCG2048×3072、GESUMMV2048²/4096²各44正式，完整8+32及第1/6/16/26/32轮×前1/4轮×四配置。全部运行数据验收通过，采样校准不全通过。两种GESUMMV满足原适用目标；ATAX前4轮STLB/stride、BiCG前1轮L1/STLB/stride及前4轮stride共6个收益误差检查未过。所有32份周期、8份baseline MPKI和walk均值检查通过。阈值不变、负值和不通过项原样保留。

四科学完整L1周期收益为0.981589%/0.552683%/2.086464%/1.737135%，STLB为0.251448%/−0.288023%/1.713040%/1.440636%，stride为−0.112242%/−0.029337%/0.279351%/0.162527%。各自使用本轮完整baseline，不与旧轮次基线混算。最大周期误差依次0.101356%/0.144086%/0.012008%/0.008426%，最大收益误差0.170080/0.177407/0.015372/0.004198个百分点。BiCG前1轮stride从完整−0.029337%误估为+0.148070%，说明低周期误差也可能误判微小优化，不能只看周期就宣布采样通用有效。

Stage541已完成72正式＋2gate：1.7B60项全齐；7B4完整参考和8入口样本完成。新增7B完整stride为448,403,327周期，对照自身448,658,956 baseline减少0.056976%，speedup/IPC比1.000570，低于预声明0.1个百分点分辨线。7B L1/STLB完整收益仍为9.506743%/9.264790%，并非预取器已取得同等收益。剩余48项代表层/输出头样本未运行，无7B整体采样误差。

## 停止机制与回收

旧本地最后成功时间10月30日09:13:49；后51条SSH超时从09:15:04至10:17:37。今天Win32_Process确认旧collector_loop和collect_once均无运行实例，未知助手确切退出原因/时间。不能编造电脑关机或网络具体故障根因。

7B完整stride于10月30日11:02:24结束，入口新样本11:04:16准备好，入口8case于12:47:03结束。原ack仍为smollm17-head_tail，所以控制器等待本地归档。18:11:34在wait_archived→guard(snapshot())发现任务进程swap而退出；异常并非发生在模拟测量case中。失败瞬间未保存完整资源快照，无法恢复具体swap字节及PID，最后零swap文件不能冒充失败现场。保留controller.py.log、events.jsonl、state.json和旧collector-errors.jsonl。

确认无并发收集后，分别执行一次Stage542 manage collect和Stage541 collect_once。后者将本轮新qwen7b-entry采样265,467,438B下载到本地并核验SHA 7a8a5c631af5cfb97182f6527da2c1970c5d196bd2f45dbb64e87fcbaa5c5783，保存收据并发送ack。未重新hash旧trace/GGUF，未删除服务器历史，新样本不进入Git。本地新trace总量944,921,633B，未超过8GiB。控制器已退出，ack不会自动续跑；没有重启它。后续如恢复应仅处理未运行的48项并保留本次失败，不能重复已有case或改定义追求校准通过。

## 来源、验收与资源

输入仍是scientific-stage517-v3与Stage536既有真实捕获；原settings、global VM和layout均保持。运行二进制a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，MMU 2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2，full_pages、2组、96周期和128B返回不变。7Bstride config SHA cd912f3e6c81b934b941c445960bdcb7d4e19799299ad5e43f90268346794c17。每项output/producer/result/config SHA对服务器小文件清单复核，result SHA再与state.completed一致；原validate_case重算计数和同输入/布局基线配对。

独立复核LLM805个小文件38,538,775B、科学1,625个小文件80,450,342B，共2,430个；两份audit-20261031.json记录逐文件SHA和派生结果。科学32个估计再次从五单元原始整数乘预定权重计算；walk均值以周期总和/独立walk数求，不平均walk均值或速度比。无walk时为null。

LLM13,945份已完成回放资源记录通过，MemAvailable最低36.338146GiB、RSS＋RAM最高3.207629GiB、RAM最高293.622872MiB，测量任务swap0；这不覆盖后续归档等待失败时刻。科学1,450份资源通过，MemAvailable最低36.296738GiB、科学RSS＋RAM最高0.293027GiB、与LLM合计最高3.159449GiB，任务swap0。资源和时间上限没有增加。148个LLM旧回放子进程和360个科学旧子进程均现场/proc验证退出，两个控制器消失，按两个RAM目录命令扫描无残留。

## 结论边界、状态与发布

1.7B及两种GESUMMV的本轮工程校准通过；ATAX/BiCG部分收益精度不足；7B校准未完成。这些不是扩大矩阵新采集，不是32B/72B/405B真实性能，不是稳态、长上下文或实际Xeon PIM硬件实测。CPU普通翻译、共享TLB状态和既有PIM数据/PTE共享流量简化仍沿用，完整周期收益不能机械解释为直接walk关键路径损失。

更新两个REPORT、CHECKPOINT、MONITOR和CHANGELOG，保留所有旧进度为历史。科学队列收尾、LLM安全终止且当前无安全的原控制器自动续跑动作，联合监测应在本次验收和日志同步后结束；实验目标仍有48项及大规模新采等未完成，不把“停止监测”称作全部研究完成。只暂存本轮新增/更新的小证据与文档，排除大样本、PPT与其他源码改动。远端已恢复可读并核验仍在c6b28a3，为本地祖先；本次普通push将包含此前fe199bf/c08540f未同步记录，只有实际推送及远端核验后才确认同步。

发布完成：结果提交417d3fdb2d9445b13cbd320ead8c107302fae0ae已普通push，独立ls-remote返回同一提交；fe199bf/c08540f也已随祖先补同步。1,633个暂存变更严格限本任务，其中1,614个原始证据Git blob再次核对来源SHA，75份资源历史按既有规则不进入Git，大trace/PPT/其他源码未入索引。应用随后返回automationId=stage541、deleteStatus=deleted；联合监测结束，无实验重启。回执见reports/stage541-layer-sampling/milestones/closeout-publication-20261031.json。
