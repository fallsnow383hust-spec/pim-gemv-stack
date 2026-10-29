# 2026-10-30：Stage541收集器一次访问错误后继续运行

01:05夜间核查时，正式完成数仍为60/120、gate2/2，7B完整baseline继续运行，无新性能结果。读取本地历史错误发现00:40:28（UTC 16:40:28）新增一次`PermissionError(13, '拒绝访问。')`，记录`simulations_restarted=false`。原collector_loop捕获异常后按既有60秒循环继续；01:05:01检查点和validation一致且已更新，01:06现场控制器/生产者/模拟器身份均匹配，Windows收集助手命令及启动ticks匹配，未发现持续收集停滞。

现有错误记录只有异常repr，没有失败文件或调用栈，不能据此认定根因；保留原错误，不伪称已修复。未改变代码、重启收集器、并发collect_once、重跑模拟器、修改权限或实验定义，无新功能测试需要运行。将该条历史错误及当前恢复证据保存在本地/Git记录；若再次持续出现，先保存详细现场后定位。

当前7B输入扫描由00:37约12,000,001条推进至01:06的58,000,001条，仍是运行中的同一case；未完成时不发布指标。MemAvailable42,732,621,824B、RSS2,512,613,376B、RAM34,425,752B、swap0，满足本轮边界。现场记录为`reports/stage541-layer-sampling/milestones/20261030-0106-live.json`，新错误在`collector-errors.jsonl`末尾。完整1.7B校准结果及其边界保持不变，不扫描/hash大输入，不影响其他项目。

上轮GitHub连接失败记录保留。本轮只提交这份小型运行记录、原错误和现场快照，再普通推送本任务积压提交并核验；无新实验启动或资源扩张。

本地提交`68a48bc95cf970768fc48618562fec24af78e7db`的普通推送仍返回`Recv failure: Connection was reset`，只读核验返回`Failed to connect to github.com port 443 after 21096 ms`。本地已保存，GitHub未确认同步；回执存`milestones/publication-20261030-0105.json`，等待后续普通重试，不影响当前实验。

01:37补记：网络恢复，普通push成功将远端从`61d1068`推进到`9101a58c180b9fe066e5b98f549b3232cfbfec41`，随后ls-remote核验一致；此前1.7B首次加权结果、完整校准和收集错误记录均已补同步。原失败证据不覆盖，成功回执存`milestones/publication-20261030-0135.json`。01:36现场7B仍为同一完整baseline，扫描已达105,000,001条；MemAvailable45,633,560,576B、RSS2,512,519,168B、RAM34,557,691B、swap0，控制器/子进程/Windows收集器身份均匹配。正式完成数60/120未变，未出现新的收集错误，无新实验操作；现场证据存`milestones/20261030-0136-live.json`。
