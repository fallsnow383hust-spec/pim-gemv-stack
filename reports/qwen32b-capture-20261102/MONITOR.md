# 32B准备接续核验

先读CHANGELOG最新条目、本REPORT、CHECKPOINT、AUTHORIZATION和download/转换状态。总截止2026-11-03T02:14:30.601063Z，不能重置24h。旧Stage541/542均已完成，禁止恢复旧控制器/收集器/模拟器。

当前隐藏下载器身份download-resume4-launch.json；转换等待助手preparation-watcher-launch.json；准备接续助手continue-preparation-launch.json。先以Win32_Process完整命令和CreationDate UTC ticks核验。PID仅定位。不得重复启动；OS锁防并发。网络失败先保存快照、核验无残留再只恢复本任务新partial；转换/模型服务once锁存在则先定位，禁止盲目重跑。

接续助手自动范围止于转换后独立GGUF解析、一次服务部署/上传和CPU参考；不自动发capture请求。服务pim-qwen32b-first-20261102.service，服务器根/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1；SSH pim-server及既有身份路径，不读密钥。禁止controller重复启动。真实身份须核对/proc完整命令、start_ticks、PGID/SID、CPU affinity及cgroup；模型接收state verified须SHA匹配转换结果。

主服务high6/max7 GiB/swap0，AS128 GiB，CPU2；新持久文件<64 GiB、磁盘≥32 GiB（启动前≥96 GiB）、MemAvailable≥32 GiB、RSS+队列余量<8 GiB；无服务器完整trace。参考≤2h、capture≤6h、全局24h。Windows实际可用≥8 GiB、转换RSS≤1 GiB、本地模型准备<136 GiB、新trace<8 GiB（包含小gate）。trace队列16 MiB、块≤128 MiB。遇守卫失败保留现场和所有失败，不改定义求通过。

小模型新旧CPU参考147456 logits字节相同，旧原生与新采集最终行49152字节相同；在线筛选与同次完整流离线冻结规则字节相同。严格CPU/native数值仍失败，证据必须保留，不称全gate通过。首条32B捕获的数值与覆盖认证分开报告；无正式时序矩阵授权。

参考完成后独立检查workload/token contract、logits有限、771tensor/449GEMV形状及资源；核验可用预算后准备selected-only传输，才可写单次capture-request。冻结层1/11/32/53/64、entry/head_tail、前1/4连续预热、BF16/F32KV/context256/55+1+1。所有正式配置未来必须使用自身同布局baseline；保留7B预取校准失败。不能把输入准备当作32B性能已验证。

普通commit/push只收本任务明确小文件；CHANGELOG另有8行无关改动，必须以index-only patch隔离。远端精确提交独立ls-remote确认才算同步；禁止force/默认分支合并。大模型和trace不进Git，不扫描历史载荷。
