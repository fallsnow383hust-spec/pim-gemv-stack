# 2026-11-02 · 32B采集准备授权与兼容性gate

用户明确回复“确认”，批准前轮方案：本地模型准备136 GiB、服务器新持久文件64 GiB、服务器空闲保留32 GiB、采集AS128 GiB先做Pin gate；RSS＋RAM<8 GiB、MemAvailable≥32 GiB、swap0保持。范围止于兼容性gate、官方BF16模型准备、reference和首条32B采样输入，不含正式时序矩阵。总预算从2026-11-02T02:14:30.601063Z至2026-11-03T02:14:30.601063Z，下载/等待计入，转换6h/reference2h/capture6h上限不重置。

官方Qwen2.5-32B-Instruct固定版本5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；沿用llama.cpp基底930e2fa5995789efbf249a8bf61325bb626e417b。来源哈希见前轮official-metadata和本轮metadata-fetch.json，6项旧工具哈希沿用已核验记录，不扫描历史trace/GGUF。新代码/证据仅放experiments/qwen32b-capture与reports/qwen32b-capture-20261102；服务器独立qwen32b-capture-20261102-v1。旧Stage541/542保持结束，不启动旧控制器、收集器或模拟器。

改动前仅有离线方案；本轮开始可执行资源与转换/采集兼容性验证。Pin 4.4＋冻结v12 tracer在AS128 GiB下运行微型sleep与64 GiB PROT_NONE地址预留均成功，进程树采样RSS峰值约216 MiB、swap0。这只证明地址空间兼容，不证明61 GiB模型可驻留或数值正确。新128 MiB合成文件在cgroup high48/max64 MiB、swap0下，16,777,216个uint64和32768个跨页探测全通过，maxrss42192 KiB，OOM0；证明受限文件页回收机制，不是32B资源验收。

首次服务配置使用MemoryOOMGroup被systemd在执行前拒绝，已保存PIN_SERVICE_setup_failure.json；只改为支持的OOMPolicy=kill，核验服务未启动后执行gate。Windows资源辅助代码的HANDLE类型缺失导致本地预检报错，补齐ctypes参数类型后验证通过，尚未涉及模型数据。失败证据及更正保留。

02:32:30Z以Hidden方式启动单实例官方权重下载器；依次读取17分片，每片完成后与公开LFS SHA256校验，状态见download-state.json，身份见download-launch.json。本地CPU2单线程、8 MiB块、物理可用≥8 GiB和RSS≤1 GiB守卫，下载网络中断仅恢复本任务新partial，最多3次；不恢复模型执行或重复正式case。小型配置/分词器已核验；转换、在线边界过滤、小模型兼容和32B数值gate仍待完成。PyYAML6.0.3和tokenizers0.23.3安装在本任务source/python-deps，未改全局环境。

新模型实际结果尚无，不能报告32B采样可靠或性能收益。冻结选层1/11/32/53/64＋entry/head_tail、前1/4层连续预热、BF16/F32 KV/context256/55+1+1保持；7B预取校准失败和旧负收益保留。任务处于进行中，最终代码SHA/验收和普通Git发布回执随后追加。

03:12追加：分块转换原语对65,280种有限BF16编码与固定gguf量化器完全一致，独立小型GGUF与原writer逐字节一致；固定分词器指纹qwen2/vocab152064通过。首次gate因错误假设所有added token均special而拒绝，随后严格采用固定转换器的CONTROL/USER_DEFINED判断并使用新fixture，失败保留。新输入契约独立分词55+1+1，teacher为32/4108，恰与7B相同；不因相同而省略分词器验证。

隔离source/build已完成，新增源文件清单及前后SHA、三项二进制SHA保存。修改仅强制mmap/关闭全文件预取、ROI外final logits及采集输出筛选/全局区间清单；功能仿真内核、精度、实际地址/依赖保持。新增有序边界帧、全流计数/寄存器/页区间和相同执行双输出gate；传输有限队列16 MiB、帧SHA/序号、本地128 MiB块、8 GiB总额，服务器无完整trace落盘。新构建改变PC的可能性已明确，未来正式比较须共用新输入，不能拿旧布局baseline计算收益。

小模型新旧CPU/AMX参考的三行147,456个logits逐字节一致、误差0、argmax一致。第一次native gate因启动命令漏PIM_STAGE512_NATIVE_GEMV=1，在ROI前主动拒绝，marker为空；符号/反汇编及源代码定位确认，原参考不重跑。恢复原必要环境设置后在small-compat-v2继续采集检查，原30分钟截止按v1收集启动时间计算，不重置。完整与筛选流正在传输，尚未宣称通过。其全流离线筛选比较、全局页/依赖和逐tile唯一覆盖验收代码已实现，待实际结果。

权重首分片已与官方LFS SHA匹配；网络超时、短HTTP响应及低速连接有失败快照。仅本任务partial断点接续，完整SHA门槛不变；读取改为64 MiB精确Range、低速窗口重连，三次连续零进展才退出。Windows身份核验曾因JSON日期自动转型安全拒绝，随后用UTC ticks＋完整命令核验后仅替换下载助手。最新身份download-resume3-launch.json，24h截止未变。以上尚不构成32B模型加载/数值/采样验收。

04:22Z追加：小模型同次全流104,011,941条指令已独立审计，在线筛选52,344,841条、52边界帧与冻结Stage541离线策略逐字节一致；全局页/寄存器/PC清单及所有PIM tile唯一覆盖通过，审计在原30分钟截止前结束。795份新资源快照通过，最小MemAvailable47,835,312,128 bytes，最大进程树RSS3,887,521,792 bytes，swap/OOM均0。服务器实际进程检查确认小模型任务全部退出。

严格数值gate失败并保留：新采集最终行3,630/49,152项超过atol0.02/rtol0.002，最大绝对误差0.07525146007537842，argmax相同。另运行未修改的旧native诊断程序（无时序trace、无重跑旧正式矩阵）定位：旧native对CPU三行39,957/147,456超限、最大0.12261605262756348；旧native最终行与新采集逐字节相同，SHA6f85f083e306d3bb48d4109df354565cdd232a06ce45606ead151c3596e3f5c6。新旧CPU三行此前也逐字节相同。因此只验收加载/筛选对既有语义的保持，严格CPU/PIM认证仍失败；未修改算术或门槛。原失败文件不覆盖，新增small-compatibility-preservation.json限定结论。首次本地取证用错已归档文件名导致FileNotFoundError，改用实际native-final-logits.f32后独立核验通过；未重跑模型。

新增准备服务实现：转换后独立GGUF头验证771 tensor固定形状/精度/偏移，上传读取同时检查各tensor及整文件SHA；模型写入及页缓存/reference共用high6/max7 GiB零swap cgroup，AS128 GiB/CPU2。上传协议短读/断点/错误offset/total/多余字节拒绝、GGUF小fixture及故意损坏拒绝测试通过。trace 8 GiB上限改为写入前检查；传输桥保存可核验身份。新model_controller及接收服务尚未运行，不将代码通过当作32B资源通过。

下载TLS失败证据保留；64 KiB精确Range探测恢复后仅重启下载助手，身份download-resume4-launch.json。04:07隐藏转换等待助手启动；04:20隐藏接续助手启动（continue-preparation-launch.json），自动范围为下载/转换后独立检查、一次模型上传和CPU参考，不写capture-request。所有等待仍计原24h；32B capture/正式时序均未启动。原BF16/选层/预热/地址模型定义不变，旧布局baseline不能用于未来新trace收益。

此前be7092bc普通push低速超时，独立远端核验亦连接失败：本地已保存、GitHub未同步。本次新增证据及源代码清单随后提交，发布状态以独立远端核验追加。

04:25Z追加：首条32B输入的独立验收器已实现冻结区间/顺序/跨token预热、898 GEMV形状、全局矩阵/向量页清单、压缩块SHA、逐PIM tile唯一覆盖和最终行数值分别报告。只用本轮新小模型流的前10,000条作有界读取器验证，未重新执行模型或完整gate。实际32B验收仍待采集，不以小fixture替代。

04:30Z发布/接续追加：内容提交e87360ef1811f8c542ce65ccd2d37b76a8b48884已本地保存。独立ls-remote先低速超时、后GitHub443连接失败，未能核验当前远端祖先，因此本次不冒险push；GitHub未同步，回执publication-milestone-e87360ef.json。新建本聊天30分钟接续监测32b，遵守原24h截止和首条输入范围，正常无变化保持安静；参考完成后由后续助手独立核验再启动已授权首条采样，不启动正式时序矩阵。首次应用创建缺destination参数被拒绝且未创建，补thread目标后确认成功。

04:32Z资源守卫失败追加：第9分片下载约1,610,620,942 bytes时，本地可用物理内存跌破8 GiB，下载/转换等待/准备接续三个助手依次自行退出；8/17已校验分片及partial保留。之后CIM实际核验无本任务Python进程，现场可用7,834,132,480 bytes（约7.30 GiB），未关闭任何其他程序。转换及服务器模型服务均未开始，不存在需要重跑的模型。保存download-resume4-memory-failure、preparation-watcher-failure、continue-preparation-failure及memory-guard-evidence。应用监测32b已更新：等待系统自然恢复至≥8.5 GiB连续3次间隔10秒、无残留、无转换/模型once后，以新日志身份恢复准备助手；实际8 GiB守卫和原24h截止不变。若预算到期仍不足，保存未完成结论并结束监测，不能自动提额。

04:35Z发布更正：GitHub连接恢复。先确认远端70c3d0b为本地祖先，普通push成功；独立ls-remote精确核验6d2cedef759c59348a4301865f12174c2fb582a9，准备方案、代码、兼容性/失败证据及内存等待记录均已同步。此前“未同步”是当时真实状态，保留历史；本发布回执见publication-milestone-6d2cedef.json。当前内存约7.24 GiB，助手仍未恢复，监测32b保持ACTIVE，原截止不变。

05:04Z内存恢复接续：三次间隔10秒实测可用内存9,246,617,600 / 9,249,193,984 / 9,226,604,544 bytes，均≥8.5 GiB。CIM核验无本任务Python残留，SSH核验新32B目录无进程及model-controller.once/model-service-launch。确认转换和模型服务从未运行后，05:02:31Z起以Hidden恢复原第9分片partial及两个准备等待助手；新身份见download-resume5-memory-0500-launch.json、preparation-watcher-resume-memory-0500-launch.json、continue-preparation-resume-memory-0500-launch.json。8/17已校验分片复用记录与size检查，不重复hash完整已验收文件；只对本轮新partial重新校验前缀。已见传输从约1.61GB推进超过1.94GB，两个助手分别等待下载/转换。旧内存失败及preserved-0430副本保留，不能把早于新启动的failure文件误判为新故障。实际运行8 GiB门槛、原24h截止、BF16/选层/预热均不变；未启动32B参考/采样/正式时序，未触碰其他程序。监测32b已更新最新身份。

06:04Z第二次内存波动接续：05:34:52Z下载第14分片约1,946,173,392 bytes时，同一Windows可用内存<8 GiB守卫使三个助手自行退出；13/17官方SHA回执及size再次与固定元数据比对通过，未重扫已完成大文件。06:01连续三次间隔10秒可用内存9,838,903,296 / 9,795,428,352 / 9,785,188,352 bytes（均≥8.5 GiB），CIM确认无残留，SSH确认服务器无model-controller.once/模型服务文件或本任务进程。确认转换/模型从未运行后，06:02:09Z以Hidden和全新0600日志恢复原partial及等待助手，已核验实际命令/CreationDate/StartTime/CPU2且传输前进。身份为download-resume6-memory-0600-launch.json、preparation-watcher-resume-memory-0600-launch.json、continue-preparation-resume-memory-0600-launch.json；第二次失败保留download-resume5-memory-failure-0534和两个preserved-0534副本，首次失败仍保留。未修改代码、实际8 GiB守卫、原24h截止、模型/选层/预热或任何旧实验。转换/32B参考/采样仍未开始；监测已更新身份，同一可恢复原因不重复打扰用户。

06:32Z 复核。06:12:24Z，Windows 可用内存第三次跌破 8 GiB，下载及两个准备助手均按守卫退出。已将 14/17 份下载 SHA256 回执和文件大小与固定版本官方元数据逐项比对。第 15 分片在磁盘保留 3,858,053,807 字节，最后一次进度回执为 3,825,221,584 字节。CIM 核对三个旧启动身份及全部本任务 Python 进程，均已退出。间隔 10 秒的三次可用内存为 8.09, 8.19, 8.20 GiB，均低于 8.5 GiB 恢复线。任务等待下一次检查，转换、CPU 参考及首条采样仍待执行。现场及三份故障记录见 memory-guard-20261102-0630.json 和文件名含 0612 的快照。

06:34Z 发布记录。守卫现场和第 15 分片断点已本地提交 2660fd62。两次独立查询远端分支分别遇到低速超时和 GitHub 443 连接失败，未执行推送。本地已保存，GitHub 未同步。后续按 publication.json 的精确提交回执核验。

06:39Z 追加。内存随后连续三次达到 8.595、8.568、8.575 GiB。复核本地无助手、服务器无模型进程及 once 后，使用新 0635 记录启动三个隐藏准备助手。下载器完成第 15 分片，进入第 16 分片。06:37:50Z 同一 8 GiB 运行守卫再次触发，三份 stderr 和状态均指向可用内存不足。15/17 份 SHA256 回执及实际大小与官方元数据一致，第 16 分片实际保留 335,547,766 字节。退出后的 CIM 检查确认三个身份均已结束，现场可用内存 7.03 GiB。转换、CPU 参考和首条采样仍待执行。现场见 memory-guard-after-0635-launch.json。


11:48Z（北京时间 19:48）接续记录。Windows 可用内存以 10 秒间隔连续实测 8.599、8.686、8.674 GiB，启动前为 8.941 GiB。旧三个助手均已退出，本地无转换或上传启动记录，服务器无模型启动标记和进程。以新的 1147 身份恢复三个隐藏助手，复核完整命令、创建及启动时间和 CPU 2，下载第 16 个分片从 335,547,766 字节推进至 814,294,774 字节。此前 15/17 个官方分片已验收。转换、CPU 参考和首条采样等待下载完成，原截止时间为 11 月 3 日北京时间 10:14。内存核验见 memory-recovery-20261102-114725.json，进程及断点见 resume-process-check-20261102-1147.json。

北京时间 11 月 2 日 20:04，17/17 份官方 BF16 分片（65,527,841,856 字节）的下载 SHA256 与固定 revision 的 LFS OID、文件大小全部相符。转换完成，用时 220.4 秒，以 8 MiB 分块处理，进程峰值 RSS 为 153.8 MiB。新 GGUF 为 65,535,969,216 字节，转换时计算的 SHA256 为 15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132。独立头部审计核对了全部 771 个张量的名称、形状、类型、位置与边界。本地模型准备文件占用 122.07 GiB。

第一次头部审计在写回执时把文件长度整数 st_size 当作函数调用而退出。已保留 traceback 和带时间的失败回执，仅将 st_size() 改为 st_size。现场核验本地旧助手已退出，服务器一次性启动标志、模型服务和进程均不存在。用新身份只恢复转换后的验收和上传助手，复用同一个 GGUF。修复通过真实入口验证。首次启动的服务器控制器和上传桥的完整命令、start_ticks、PGID/SID 与回执一致，均绑定 CPU 2。服务 memory.high/max 为 6/7 GiB、swap.max/current 均为 0。已观测服务器接收字节增长，整文件和逐张量的传输验收尚待收齐。CPU 参考和首条 trace 尚未开始，小模型严格数值失败仍保留。

本次证据见 official-shards-accepted-20261102.json、conversion-state.json、gguf-independent-header.json、continue-preparation-header-typeerror-1202.json、model-upload-local-audit-20261102-1204.json 和 model-upload-server-audit-20261102-1204.json。

北京时间 20:42:33，本地上传的 SSH 连接被重置，上传助手抛出 BrokenPipeError。服务器随后保存断点，20:58:21 的用户管理器日志记录 default.target 停止、模型服务停止、随后用户管理器退出。服务器未重启（查询时运行时间约 21 天），两端传输进程与原服务 cgroup 均已退出。Linger=no 与最后的登录会话结束相符，现有证据不能确定是谁或什么导致最初的连接重置。

服务器实际断点为 43,471,839,232 / 65,535,969,216 字节（66.33%），剩余 22,064,129,984 字节。断点文件长度与接收回执相同，回执中的前缀 SHA256 为 440ba3a784657246eeb60a69fa392533c6740ad04f51af81a09b3bb8be31f3c3，本轮仅核对长度和历史记录。完整模型传输、CPU 参考和首条采样尚未验收。17 份官方分片和本地 771 张量 GGUF 的既有结论继续有效。全段 1,634 次资源记录中，MemAvailable 最低 44.86 GiB、峰值 RSS 合计 42.3 MiB，swap 与 OOM 计数均为 0。

恢复边界：原授权只允许在原接收服务仍存活并等待同一模型时续传。当前一次性标记保留，等待状态文件早于进程退出，不能据此再开上传。当前服务器空闲 58.65 GiB，低于新启动所需的 96 GiB。原首次启动为 99.14 GiB，按当前剩余量写完约余 38.10 GiB（尚未扣后续小文件）。若获单独授权，新接收器须保留原 once、日志及部分文件，先确保会话退出后接收仍可存活、满足启动磁盘规则、重新独立比对该新模型两端前缀，匹配后仅写剩余字节，最后核验整文件和 771 份张量摘要。若将原 96 GiB 视为仅首次启动的准入，需要明确变更该恢复条款。以上为待审方案，不是已执行动作。24h 截止时间仍为北京时间 11 月 3 日 10:14。 [中断证据](../../reports/qwen32b-capture-20261102/upload-interruption-20261102-1300.json)。


北京时间 21:30，用户明确“同意续传”。首次启动已满足 96 GiB；本次只允许对同一 32B BF16 模型创建一个独立于登录的系统服务，以“剩余量＋64 MiB 小文件余量＋32 GiB 最终空闲”检查磁盘，其他预算及 11 月 3 日 10:14 北京时间截止不变。现场可用磁盘 58.65 GiB，补写 22,064,129,984 字节后预计余 38.10 GiB。未更改模型、二进制、采样或后续参考定义，未重新下载或转换。

新接收器与上传桥使用专用 FIFO、once 和证据文件；老接收器及其现场全部保留。Windows 发送助手已核验完整命令、CIM CreationDate、StartTime 与 CPU 2，重新读取本轮模型前 43,471,839,232 字节；SHA256 为 440ba3a784657246eeb60a69fa392533c6740ad04f51af81a09b3bb8be31f3c3，与旧接收回执相同，516 个完整张量在读取时通过摘要。新接收器启动后须在受限 cgroup 内重新验证同一前缀；双方匹配才通过 FIFO 只追加余量，最终仍需完整 SHA 和 771 个张量验收。服务器真实 FIFO 小样本证明：坏摘要不改变原文件的内容、长度和修改时间；错位协议头拒绝写入；正确尾部保留同一 inode，完整摘要一致。仅为恢复程序测试，尚无新增的模型字节、参考或采样结果。

系统调度实测：普通 SSH 身份启动系统级瞬态服务被要求交互认证，sudo -n 也要求认证。cron 的非交互 PAM 不建立独立 systemd 登录会话，cron cgroup 对 xfy 不可写；未修改 linger、crontab、PAM 或权限。已将专属启动入口部署到服务器，预检成功，运行身份为 xfy（1001），system.slice、CPU 2、内存 high/max 6/7 GiB、swap 0、AS 128 GiB。实际 cgroup 与服务器前缀仍须在启动后验证。用户只需在 Windows 终端运行 experiments/qwen32b-capture/start-resume32b.cmd，并在服务器 sudo 提示输入密码；现有 Windows 助手等待，勿重复启动。自动监测已更新。此前 GitHub 443 连接失败，发布状态以 publication.json 的精确提交回执为准。

[授权](../../reports/qwen32b-capture-20261102/resume1-authorization.json) · [准入与源码摘要](../../reports/qwen32b-capture-20261102/resume1-deployment-check.json) · [本地前缀](../../reports/qwen32b-capture-20261102/resume1-local-prefix.json) · [小样本结果](../../reports/qwen32b-capture-20261102/resume1-fixture-and-status.json)。
