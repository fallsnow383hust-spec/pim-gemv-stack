# 2026-11-01 13:45轮次：7B首层两种预热八项完成

继续用户已授权的Stage541原48项后缀。最新人类问题询问为何未并行及为何未启动超大模型；上一轮已经核实并解释，目前尚未切换并行或启动超大模型。本次监测保持原实验范围、资源和进程，不将讨论当成已实现的变更，Stage542科学176项不重跑。

## 新完成与比较

qwen7b-layer-001-w4-pim_stlb于13:22:33完成，周期13,309,575，IPC0.323658644；pc_role_stride于13:45:23完成，周期14,619,619，IPC0.294656037。两者使用自身前4层预热baseline14,613,480周期，周期减少分别8.922618021%/−0.042009159%，speedup及IPC比1.097967441/0.999580085。公式为1−C_case/C_baseline、C_baseline/C_case、retired/C_case，不与前1层baseline混算。

首层前1/4层预热共8项全部齐全。L1周期收益8.521960862%→9.177827595%，变化+0.655866733个百分点；STLB为8.345356121%→8.922618021%，变化+0.577261900个百分点。baseline周期变化−0.615763497%。stride为−0.051523318%→−0.042009159%，变化低于原0.1个百分点分辨线，没有明确加速。保留负值；不能据单层差异判定七单元加权误差或更改预热规则追求通过。

各项均测量退休4,307,759条、PIM227,584条，PIM/CPU翻译请求7,510,272/705,767。w4 STLB的有效STLB miss和独立PIM walk为0、均值null，自然tag另存；w4 stride有效L1/STLB MPKI1055.309500833/26.435090728，独立需求walk79,835、walk_cycles6,024,238、均值75.458608380周期，合并等待324,855（walk路径142,368），预取另完成34,083次walk。MPKI分母为全部退休指令。PTE引用/事务层级及全部预取outcomes保存在原始结果和审计rows。

## 来源及独立验收

用既有只读audit_resumed_cases.py核验80个小文件来源SHA、state.completed的result SHA、output/producer/config SHA、原始ROI、翻译/data/compute/128B返回守恒，未并发运行collect_once。前1层配对身份0ddeb87945600060b0448f6ec598be9c4e44ffd1e407f4c2064e22682d86664f，前4层9afe08fd7e084e8286c278c8bd6cca76577178abe2f87572d31fb6a26ffbde04；二者测量范围相同但预热输入不同。layout均4df1f08b66c4b5c647f7e5401175e558d9ec47a73d02b420df575274c407133f。来源是固定转换器、source stat、全局VM/header/ROI/计数合同，不称为独立指令体hash。

binary仍a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe；full_pages、2组、96周期、128B及原CPU/PTE层级与PIM流量抽象不变。1471份已完成资源记录全部满足原限制，最低MemAvailable35.560302734GiB，最高RSS＋RAM2.951312667GiB、RAM389.606919MiB，AS≤12GiB、进程swap0；16个旧子进程实际身份均已消失。审计见milestones/qwen7b-layer001-warmups-complete-20261101-1345.json；先完成的STLB三项审计另存qwen7b-layer001-w4-oracles-20261101-1345.json，未覆盖历史证据。

13:46现场controller PID2799048、start_ticks171520779、完整命令、PGID/SID匹配。首层361,912,843B样本已获匹配本地SHA确认（a399344b7103cdc6ce330b62987f5cfebb564056cf95cbfeca80031e3744a853），控制器按原合同释放该新RAM副本并自动进入第5层prepare。准备进程2820130在CPU2，日志扫描139000001→144000001，当时没有第5层模拟器，不能把prepare称为测量开始。没有删除历史输入，也未重新扫描/hash旧trace/GGUF作日志。本地助手13376的命令和StartTime匹配；活动服务swap.max/current=0、OOM0。现场快照resume-live-20261101T054614Z.json。

## 状态与发布

冻结检查点13:46:47为80/120正式＋2gate，7B20/60，余40项；七单元未齐，不发布7B加权采样误差。32B/72B/405B真实混合采样及有时序评估尚未启动，不把当前1.7B/7B结果外推。只提交新增两项完成case的小结果和本轮文档，忽略资源历史和trace；保留其他工作区改动。

GitHub查询返回602c79c8ce031b4ab994eb7703f0e82628a6ea33，检查关系后普通commit/push与独立远端核验，实际发布以补记为准。继续stage541-7b监测，不需要用户操作，不因当前首层完成而停止整个队列。

13:49收尾：确认远端为本地祖先，提交565505850b01ca16f7b18f921dd4aa8d0a98da65并普通push成功，独立ls-remote返回同一SHA。25个明确任务路径，新增18个原始Git blob对来源SHA通过；CHANGELOG其他8行改动保留未暂存。发布回执milestones/publication-layer001-warmups-complete-20261101.json。当前无需干预队列，自动监测保持ACTIVE。
