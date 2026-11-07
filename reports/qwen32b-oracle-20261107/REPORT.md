# 32B 六种Oracle已启动：0/66

最新状态（2026-11-07 11:48后）：本人认证成功，服务11:42:59.697194实际启动；六组16K真实输入stock/observer输出完全相同且Oracle行为门禁通过，首项layer-001-warm1--pim_l1已开始。仍无正式验收结果，基线13/14不变。唯一十分钟监测32b-oracle已建立，沿用当前聊天，只在实质变化时通知。

同一Invocation `e1bf1215bad84566bf6cbf8e6d3544f4`，绝对截止北京2026-11-09 11:42:59.697194。启动后身份查询出现嵌入NUL转义错误，原入口/回执保留；仅修正只读查询，完整身份和6组门禁通过后首次派发。没有重新认证、重启服务、重置截止或重跑正式case。Windows双ticks、模拟器命令/start_ticks/PGID/SID/cgroup/CPU/limits和实际memfd SHA均已核验。

当前GitHub：准备提交9f696b30本地已保存，两次网络同步尝试分别连接重置和无法连接；未能独立确认远端精确HEAD。以最新publication.json为准，不能称已同步。启动/修复阶段日志将普通提交；同步回执随下一实质阶段提交，避免循环造提交。

[启动与核验日志](../../docs/change-log/2026-11-07-qwen32b-six-oracles-running.md)。下面保留准备阶段的范围、预算与结论边界；其中“等待认证”是历史状态。

## 准备阶段记录

状态：0/66，新服务尚未启动，基线仍13/14。2026-11-07用户要求继续此前Oracle并明确选择六种；不是恢复旧失败case。

## 范围与可比性

L1 TLB、STLB、PWC及PTE命中L1D/L2/LLC；PTE采用原真实上层查询/填充路径定义，不是固定4周期全PTE替换。五个代表层的warm1/warm4及head_tail-warm1共11项，每项六种Oracle，共66项。先warm1共36项，再warm4共30项。entry没有PIM，复用原基线，不新增Oracle；head_tail-warm4无可比基线，排除。原13项不重跑。

原模型revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`、原接受输入、64GiB物理布局、4KiB地址模型、窗口、预热、PIM计算/返回假设及模拟器不变。每项使用原baseline job作为输入header，最终规范化全输入SHA必须等于对应已验收baseline。布局SHA `094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81`；binary `081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3`。不从当前dirty native源码重建。

## 并行与耗时

现场28物理核/56逻辑核，物理内存61.297GiB，可用约56.50GiB。保留32GiB后约24.5GiB可用于任务，历史单任务峰值约15.8GiB，采用1路。两路加保留线与2GiB波动余量需约65.6GiB可用，已超过物理总量；不能仅凭核心数开几十路。

按11项基线真实wall time乘六：warm1 9.827小时，warm4 16.870小时，合计26.697小时。总工期先预算30–36小时，实际Oracle速度、输入扫描、验收和网络会影响结果，首项完成后校正。3MiB随机数据SSH确认帧小测试约9.89MiB/s；沿用基线压缩字节估算66项约39.77GiB传输，单独传输约1.14小时，不能据此承诺正式耗时。

## 新运行保护

唯一新命名空间 `qwen32b-oracle-20261107-v1`，服务 `pim-qwen32b-oracle-20261107.service`，端口17741。从实际systemd服务启动起48小时批次硬截止，单项计算2小时；认证等待不计时。先六组16K真实输入stock/observer等价门禁，通过后开始正式case，门禁不是性能结果。

system.slice/xfy；memory.high/max=max，无固定RAM封顶；任务swap=0，AS128GiB，整机可用内存和磁盘均至少32GiB；每项前50GiB三次10秒准入。模拟CPU6，输入、审核及辅助CPU2。若条件不足或正式case失败则停，不自动重跑、不提高资源线。

新传输最多一个64KiB压缩帧在途、逐帧SHA与序号ACK。最多三次有界重连，仅连接同一个仍运行的模拟器及同一zlib状态；丢失ACK只能重发完全相同的最后一帧，接收端去重。消费/模拟错误不进入网络重连。最终单独SSH核验producer完整SHA/count及simulator结果；旧SSH重置网络根因仍未确定。

旧模型/大trace未扫描、复制或重新hash；旧walker仅stat。保留的既有输入和两端walker约6.809GiB，新单项四份raw/gzip临时空间512MiB及256MiB余量后约7.559GiB（8116515009B），上限仍8GiB。每项完整验收后，无损压缩walker，两端与解压SHA核对，保留本地gzip并仅删除本任务已核对的重复raw/远端副本；旧证据不动。压缩总量持续计账，不够则不启动下一项。

## 验证与待办

23份部署文件两次SSH独立摘要核验，冻结两binary和小门禁输入再次核验。Windows六项、Linux五项合成/契约测试通过，涵盖半帧断线、ACK丢失、去重、乱序、哈希变化、消费失败及过期；66项范围/配置/窗口检查通过。第一次沙箱内回环测试等待，核对完整测试进程身份后只停止该测试，脱离沙箱重做通过；没有真实回放受影响。

当前等待本人sudo认证，这是启动system.slice保护服务所需的交互，不是重复请求实验授权。认证后服务运行六组小门禁，完整身份核验后仅启动一个Windows发送器。每项需要完整原始output/observer/metrics/launch/result/SHA、独立audit、全字段export及资源证据才能计入接受数。

结论仍限选定ROI的同布局配对，不是32B全流/全CPU独立比较，也不是新数值认证；不混用旧32GiB baseline。Observer缺output-group聚合、逐角色唯一驱逐页再访和全部资源占用因果边；请求周期和不能称净全局周期损失。GitHub同步以publication.json和独立ls-remote为准。

启动前追加检查：发送器失败可向同一Invocation提交失败收尾请求，由既有保护线程处理；无发送器连接的空闲等待限制十分钟。此修订发生在认证/激活前，旧小脚本和manifest摘要保留，最终清单及合成测试再次通过。无正式运行或失败case重启。
