# 32B准备接续核验

先读CHANGELOG最新条目、本REPORT、CHECKPOINT、AUTHORIZATION和download/转换状态。总截止2026-11-03T02:14:30.601063Z，不能重置24h。旧Stage541/542均已完成，禁止恢复旧控制器/收集器/模拟器。

当前隐藏下载器身份download-resume4-launch.json；转换等待助手preparation-watcher-launch.json；准备接续助手continue-preparation-launch.json。先以Win32_Process完整命令和CreationDate UTC ticks核验。PID仅定位。不得重复启动；OS锁防并发。网络失败先保存快照、核验无残留再只恢复本任务新partial；转换/模型服务once锁存在则先定位，禁止盲目重跑。

接续助手自动范围止于转换后独立GGUF解析、一次服务部署/上传和CPU参考；不自动发capture请求。服务pim-qwen32b-first-20261102.service，服务器根/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1；SSH pim-server及既有身份路径，不读密钥。禁止controller重复启动。真实身份须核对/proc完整命令、start_ticks、PGID/SID、CPU affinity及cgroup；模型接收state verified须SHA匹配转换结果。

主服务high6/max7 GiB/swap0，AS128 GiB，CPU2；新持久文件<64 GiB、磁盘≥32 GiB（启动前≥96 GiB）、MemAvailable≥32 GiB、RSS+队列余量<8 GiB；无服务器完整trace。参考≤2h、capture≤6h、全局24h。Windows实际可用≥8 GiB、转换RSS≤1 GiB、本地模型准备<136 GiB、新trace<8 GiB（包含小gate）。trace队列16 MiB、块≤128 MiB。遇守卫失败保留现场和所有失败，不改定义求通过。

小模型新旧CPU参考147456 logits字节相同，旧原生与新采集最终行49152字节相同；在线筛选与同次完整流离线冻结规则字节相同。严格CPU/native数值仍失败，证据必须保留，不称全gate通过。首条32B捕获的数值与覆盖认证分开报告；无正式时序矩阵授权。

参考完成后独立检查workload/token contract、logits有限、771tensor/449GEMV形状及资源；核验可用预算后准备selected-only传输，才可写单次capture-request。冻结层1/11/32/53/64、entry/head_tail、前1/4连续预热、BF16/F32KV/context256/55+1+1。所有正式配置未来必须使用自身同布局baseline；保留7B预取校准失败。不能把输入准备当作32B性能已验证。

普通commit/push只收本任务明确小文件；CHANGELOG另有8行无关改动，必须以index-only patch隔离。远端精确提交独立ls-remote确认才算同步；禁止force/默认分支合并。大模型和trace不进Git，不扫描历史载荷。

本聊天已建立30分钟接续监测，应用ID `32b`，状态ACTIVE。接续参考/采样检查按上述条件执行；只有阶段完成、新故障、同步完成或需用户操作才通知。第一次创建因缺少destination字段未生效，补destination=thread后应用确认成功；没有重复监测。原24h预算到期须保存终止结论并删除该监测，不延长计算预算。

04:32Z最新状态更正：三个本地助手均因Windows可用物理内存<8 GiB守卫退出，CIM确认无本任务Python残留。8/17分片官方SHA通过，第9分片partial约1.61GB；转换、模型服务、参考、采样均从未启动。先等待可用≥8.5 GiB连续3次（间隔10秒）且原24h预算仍有效，再核验无残留、无conversion-state/model-service-launch/服务器once后，以新日志和launch文件Hidden恢复download_weights.py、prepare_after_download.py、continue_preparation.py。这是仅恢复准备助手，不能重跑任何模型。保存旧失败和身份；不关闭其它程序、不下调8 GiB实际守卫、不延长24h。更新CHECKPOINT当前身份和监测prompt。监测32b已纳入这次状态，正常等待不重复通知。

05:04Z内存恢复接续：三次间隔10秒实测可用内存9,246,617,600 / 9,249,193,984 / 9,226,604,544 bytes，均≥8.5 GiB。CIM核验无本任务Python残留，SSH核验新32B目录无进程及model-controller.once/model-service-launch。确认转换和模型服务从未运行后，05:02:31Z起以Hidden恢复原第9分片partial及两个准备等待助手；新身份见download-resume5-memory-0500-launch.json、preparation-watcher-resume-memory-0500-launch.json、continue-preparation-resume-memory-0500-launch.json。8/17已校验分片复用记录与size检查，不重复hash完整已验收文件；只对本轮新partial重新校验前缀。已见传输从约1.61GB推进超过1.94GB，两个助手分别等待下载/转换。旧内存失败及preserved-0430副本保留，不能把早于新启动的failure文件误判为新故障。实际运行8 GiB门槛、原24h截止、BF16/选层/预热均不变；未启动32B参考/采样/正式时序，未触碰其他程序。监测32b已更新最新身份。

06:04Z第二次内存波动接续：05:34:52Z下载第14分片约1,946,173,392 bytes时，同一Windows可用内存<8 GiB守卫使三个助手自行退出；13/17官方SHA回执及size再次与固定元数据比对通过，未重扫已完成大文件。06:01连续三次间隔10秒可用内存9,838,903,296 / 9,795,428,352 / 9,785,188,352 bytes（均≥8.5 GiB），CIM确认无残留，SSH确认服务器无model-controller.once/模型服务文件或本任务进程。确认转换/模型从未运行后，06:02:09Z以Hidden和全新0600日志恢复原partial及等待助手，已核验实际命令/CreationDate/StartTime/CPU2且传输前进。身份为download-resume6-memory-0600-launch.json、preparation-watcher-resume-memory-0600-launch.json、continue-preparation-resume-memory-0600-launch.json；第二次失败保留download-resume5-memory-failure-0534和两个preserved-0534副本，首次失败仍保留。未修改代码、实际8 GiB守卫、原24h截止、模型/选层/预热或任何旧实验。转换/32B参考/采样仍未开始；监测已更新身份，同一可恢复原因不重复打扰用户。

06:32Z 当前状态为等待 Windows 可用内存。0600 三份 launch 记录对应的进程均已退出，最新现场见 memory-guard-20261102-0630.json。恢复前重新进行三次间隔 10 秒的 ≥8.5 GiB 检查，并核对本地真实进程、转换/服务记录和远端 once。条件齐备时用新日志名恢复第 15 分片及两名准备助手。原全局截止为 2026-11-03T02:14:30.601063Z。

06:39Z 等待内存恢复。0635 三份 launch 回执对应的原助手均已退出，15/17 已校验，第 16 分片断点见 memory-guard-after-0635-launch.json。以 CHECKPOINT 最新状态和现场身份为准执行下次准入检查。


11:48Z（北京时间 19:48）接续记录。Windows 可用内存以 10 秒间隔连续实测 8.599、8.686、8.674 GiB，启动前为 8.941 GiB。旧三个助手均已退出，本地无转换或上传启动记录，服务器无模型启动标记和进程。以新的 1147 身份恢复三个隐藏助手，复核完整命令、创建及启动时间和 CPU 2，下载第 16 个分片从 335,547,766 字节推进至 814,294,774 字节。此前 15/17 个官方分片已验收。转换、CPU 参考和首条采样等待下载完成，原截止时间为 11 月 3 日北京时间 10:14。内存核验见 memory-recovery-20261102-114725.json，进程及断点见 resume-process-check-20261102-1147.json。 最新三个 launch 文件以 CHECKPOINT 为准。早于 11:48Z 的失败回执属于以前的尝试，须对照当次日志。

20:04 北京时间。17 个分片、转换和 GGUF 头部均已验收。已首次部署模型服务并开始上传，最新助手为 continue-preparation-header-fix-1203-launch.json。此前下载与转换助手已正常退出。1202 时刻文件长度回执故障已修复，不要重复下载、转换或部署。用 model-upload-state 和服务器 model-receive-state 跟进接收，收满且两端 SHA 通过后才可验收模型传输。参考完成后独立验收，再进行已授权首条采样。原 24h 截止及全部守卫继续生效。

北京时间 21:00 检查。SSH 上传连接重置；20:58 用户管理器停止了唯一接收服务。服务器保留 43,471,839,232 字节，原服务与桥均已退出，无 cgroup。waiting_upload 回执属于原进程。保留 once、模型 partial 及所有失败日志，不启动上传、模型服务、参考或采集。等待最新人类决策或原截止，仅在新情况通知；到期依原合同记录未完成并删除监测。见 upload-interruption-20261102-1300.json。


北京时间 21:30 最新：用户“同意续传”，按 resume1-authorization.json、CHECKPOINT 和 resume1-deployment-check.json。新系统级接收器 pim-qwen32b-resume1-20261102.service 以 xfy 身份运行，等待管理员通过 Windows 入口 start-resume32b.cmd 仅启动一次。不要动账号 linger、cron、PAM 或授权规则，不需要再要求实验确认。原 user 服务 / once / 日志 / FIFO 全部保留。Windows 等待助手以 CHECKPOINT.resume_uploader_identity 的完整命令、CreationDate 和 StartTime UTC ticks 及 CPU 2 核验；不得并发发送。已重新验证电脑上 43,471,839,232 字节；这不是服务器新的摘要。等服务独立算出 resume1-prefix-verified.json，核对双方 SHA 与 resume1-prefix-agreement.json 才确认可写。新阶段请看 resume1-model-controller-identity.json、resume1-model-receive-state.json、resume1-model-stage-resources.jsonl、resume1-model-stage-state.json 及 resume1- 前缀的失败。model_resume1.live_state() 只读检查实际服务与进程；从新 once 启动至退出期间按既有约束观察。只有同一服务仍正常等待且两端无传输残留时可按授权用新日志接续发送，不得再次启动服务。原 24h 截止、严格数值失败和全部后续验收边界不变。

11 月 3 日北京时间 01:12:59，Windows 发送程序等待服务器身份验证期间，可用内存跌破 8 GiB，程序按原保护规则退出。01:34 复核时，双方均无发送、接收或桥接进程，新系统服务尚未启动。服务器仍保留 43,471,839,232 字节，本轮补传 0 字节。电脑已完成的前缀校验仍有回执，服务器端独立校验、32B 参考与采样均待执行。

管理员仍使用已经部署的 start-resume32b.cmd 完成一次终端验证。以 CHECKPOINT 及 resume1-uploader-memory-stop-20261103-0112.json 为准：旧 Windows 身份已退出。先等唯一获准的系统接收器进入 waiting_upload 并核对其进程、cgroup 和前缀。再排除两端 SSH、桥、发送进程残留，确认 Windows 连续三次间隔 10 秒可用内存至少 8.5 GiB、原预算内，才以全新日志和身份 Hidden 接续发送助手。保留旧回执，8 GiB 运行下限和北京时间 10:14 原截止不变。相同等待不重复通知。

11 月 3 日北京时间 08:51，管理员启动了获准的系统接收服务。服务器重新校验了已有的 43,471,839,232 字节，SHA256 与此前 Windows 独立计算的结果一致。剩余 22,064,129,984 字节待传。08:52 前后 Windows 可用物理内存连续三次实测为 6.72、6.45、6.41 GiB，间隔 10 秒，均低于 8.5 GiB 续传门槛。发送程序尚未启动，32B CPU 参考和首条采样待执行。

接收器已经就绪，管理员操作已完成。每次接续先查同一系统服务的实时身份、当前阶段和最新回执。若仍为 waiting_upload，确认两端无旧发送或桥接进程、断点匹配、Windows 可用内存连续三次间隔 10 秒均至少 8.5 GiB 且在北京时间 10:14:30 截止前，用新日志和身份 Hidden 接续原发送器。保留原 Windows 前缀及失败回执。在接收服务运行期间不要再次执行启动脚本。 [本次日志](../../docs/change-log/2026-11-03-qwen32b-receiver-ready.md)。

11 月 3 日北京时间 09:10:53，服务器已从 43,471,839,232 字节断点实际追加 597,753,840 字节，累计 44,069,593,072 / 65,535,969,216 字节。 已核验唯一发送器和 SSH/桥接进程。最新 Windows 身份以 resume1-uploader-m65a-launch.json 为准；实时查看 resume1-model-upload-state.json 和服务端 resume1-model-receive-state.json，不能将本快照当作今后进程仍存在的证明。只有同一系统接收器实际处于 waiting_upload 且已核验身份、资源、断点、前缀和两端无残留发送器/桥/上传 SSH，才可在原截止前以新日志/身份接续；启动前三次间隔 10 秒 Windows 可用物理内存均 >=6.5 GiB，读取前缀和传输期间 <6 GiB 停止。若已在接收则不启动第二个助手。此例外仅适用于这一个 Windows 续传发送器。 重新启动前先保存历史同名回执。其余 Windows 准备的 8 GiB 限额和服务器 6/7 GiB、零交换、原截止、参考及采样验收要求保持不变。

模型传输已验收。11 月 3 日北京时间 09:28:28，服务器确认收齐 65,535,969,216 字节，两端整文件 SHA256 一致，Windows 已核对全部 771 个张量。09:28:59，CPU 参考运行约 31 秒后触发服务器内存保护。参考进程和控制器的常驻内存合计 8.2765 GiB，加 32 MiB 传输预留为 8.3077 GiB，超过严格小于 8 GiB 的要求。参考未生成 logits，未发出首条采样请求。 [资源及退出证据](resume1-reference-failure-evidence/verification.json)。本轮计算已停止；保留整模型和失败现场。原截止北京时间 10:14:30.601063（02:14:30.601063Z），只跟进记录和同步。到期保存最终未完成结论并删除监测 32b，聊天保留。 接收及参考均已有一次性标记与真实失败，不再次启动发送器、接收器、参考或采集。若 GitHub 待同步，仅核对远端祖先并按原授权普通推送，独立 ls-remote 精确 HEAD 后才算同步。

## 原截止到期

原定 24 小时已于 2026 年 11 月 3 日北京时间 10:14:30.601063 到期。本轮模型输入准备完成，32B CPU 参考因服务器内存保护失败，首条采样未启动，32B 数值未验收。 北京时间 10:14:31 复核两端无本任务进程。[到期记录](deadline-closeout-20261103.json)。

到期结论已保存。应用确认已删除监测 `32b`。
