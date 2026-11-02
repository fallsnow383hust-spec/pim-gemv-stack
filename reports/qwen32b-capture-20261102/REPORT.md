# 32B 输入准备进展（2026-11-02）

范围为已批准的24小时输入准备、兼容性验证、CPU参考与首条采样输入；正式时序矩阵未启动。截止2026-11-03T02:14:30.601063Z，下载、等待、传输和验收均计入；不重置预算。

## 已验证的范围

- 固定Pin在AS128 GiB及额外64 GiB虚拟预留下通过；128 MiB合成文件在64 MiB cgroup下正确读出。这是工具/文件回收机制测试。
- 分块转换原语对65,280种有限BF16编码通过；新小型GGUF与固定writer逐字节一致，分词器为qwen2/vocab152064。
- 新旧CPU参考的147,456个logits逐字节一致。新采集最终49,152个logits与未修改旧原生诊断程序逐字节一致。
- 同次1.7B采集全流104,011,941条指令，其中CPU100,669,605、PIM3,342,336。在线筛选52,344,841条与冻结Stage541离线规则逐字节一致；52个边界帧、全局页/寄存器/PC清单及每个PIM tile一次覆盖通过。验收在原30分钟截止前完成。
- 新小模型及数值定位任务795份资源快照复核：最小MemAvailable47,835,312,128 bytes，最大进程树RSS3,887,521,792 bytes，cgroup最大3,570,487,296 bytes，swap和OOM均为0。
- 独立GGUF头解析与逐tensor上传校验已用小fixture验证。模型接收协议的短读、断点、错误offset/total及额外字节拒绝验证通过。

## 保留的数值失败

严格门槛仍为abs(error)≤0.02+0.002×abs(reference)。新采集最终行有3,630/49,152项超限，最大绝对误差0.07525146007537842，argmax相同。旧原生诊断对CPU三行有39,957/147,456项超限，最大绝对误差0.12261605262756348；旧原生最终行与新采集逐字节一致。因此加载/输出筛选兼容性成立，严格CPU/PIM数值认证失败，不能合并为“所有gate通过”。未修改算术、门槛、模型、窗口或选层。参见small-independent-numeric.json、small-compatibility-failure.json和small-compatibility-preservation.json。

## 正在执行和接续边界

17个官方BF16分片按固定revision顺序下载，每片与公开LFS SHA匹配；实时状态见download-state.json。Hidden转换助手在17/17通过且本地可用≥8.5 GiB后，只启动一次≤8 MiB块的转换；实际本地可用≥8 GiB、RSS≤1 GiB守卫保持。

Hidden接续助手等转换完成，独立解析771 tensor的形状、BF16/F32类型和偏移；校验通过后才启动单一服务器服务接收模型并运行CPU参考。模型写入/页缓存/reference共用cgroup high6 GiB/max7 GiB/swap0，AS128 GiB、CPU2；服务器新持久文件总额<64 GiB、保留磁盘≥32 GiB、RSS+传输余量<8 GiB、MemAvailable≥32 GiB。最终模型传输同时核对全文件和每个tensor SHA，断线保留本轮新partial。接续助手不写capture-request；参考和资源独立检查之后再进入已授权首条采样。

服务器32B模型接收、参考与采样目前均未开始；以实际model-service-launch/receive/state与进程身份为准，不能凭旧PID恢复。现有Stage541/542不动。尚无32B采样可靠性或性能结论。

## 发布

分支codex/pim-vecmat-20261028。先前内容提交be7092bc已本地保存，普通push网络失败，GitHub未同步；最新提交及独立远端核验以publication.json和日志追加为准。

04:30Z更新：e87360ef内容已本地提交，远端核验仍网络失败，GitHub未同步。应用接续监测32b已建立，每30分钟检查同一24h任务，负责参考后的独立验收和已授权首条采样接续；不扩大范围。

04:32Z最新状态：8/17官方分片已校验，下载第9片期间Windows可用内存降至8 GiB以下，三准备助手均自行退出，实际CIM确认无本任务残留。现场可用7.30 GiB；新失败和partial保留。转换/服务器模型接收/CPU参考/采样仍从未开始。监测等待系统自然恢复到≥8.5 GiB并稳定3次后再恢复准备助手，运行门槛仍8 GiB，原24h截止不变。详见memory-guard-evidence.json。此前“正在下载/等待转换”状态已被本条取代。

04:35Z发布更正：普通push已成功，独立ls-remote核验6d2cedef759c59348a4301865f12174c2fb582a9，以上内容已同步GitHub。内存仍低于门槛，准备等待状态不变。

05:04Z内存恢复接续：三次间隔10秒实测可用内存9,246,617,600 / 9,249,193,984 / 9,226,604,544 bytes，均≥8.5 GiB。CIM核验无本任务Python残留，SSH核验新32B目录无进程及model-controller.once/model-service-launch。确认转换和模型服务从未运行后，05:02:31Z起以Hidden恢复原第9分片partial及两个准备等待助手；新身份见download-resume5-memory-0500-launch.json、preparation-watcher-resume-memory-0500-launch.json、continue-preparation-resume-memory-0500-launch.json。8/17已校验分片复用记录与size检查，不重复hash完整已验收文件；只对本轮新partial重新校验前缀。已见传输从约1.61GB推进超过1.94GB，两个助手分别等待下载/转换。旧内存失败及preserved-0430副本保留，不能把早于新启动的failure文件误判为新故障。实际运行8 GiB门槛、原24h截止、BF16/选层/预热均不变；未启动32B参考/采样/正式时序，未触碰其他程序。监测32b已更新最新身份。

06:04Z第二次内存波动接续：05:34:52Z下载第14分片约1,946,173,392 bytes时，同一Windows可用内存<8 GiB守卫使三个助手自行退出；13/17官方SHA回执及size再次与固定元数据比对通过，未重扫已完成大文件。06:01连续三次间隔10秒可用内存9,838,903,296 / 9,795,428,352 / 9,785,188,352 bytes（均≥8.5 GiB），CIM确认无残留，SSH确认服务器无model-controller.once/模型服务文件或本任务进程。确认转换/模型从未运行后，06:02:09Z以Hidden和全新0600日志恢复原partial及等待助手，已核验实际命令/CreationDate/StartTime/CPU2且传输前进。身份为download-resume6-memory-0600-launch.json、preparation-watcher-resume-memory-0600-launch.json、continue-preparation-resume-memory-0600-launch.json；第二次失败保留download-resume5-memory-failure-0534和两个preserved-0534副本，首次失败仍保留。未修改代码、实际8 GiB守卫、原24h截止、模型/选层/预热或任何旧实验。转换/32B参考/采样仍未开始；监测已更新身份，同一可恢复原因不重复打扰用户。

06:32Z 复核。06:12:24Z，Windows 可用内存第三次跌破 8 GiB，下载及两个准备助手均按守卫退出。已将 14/17 份下载 SHA256 回执和文件大小与固定版本官方元数据逐项比对。第 15 分片在磁盘保留 3,858,053,807 字节，最后一次进度回执为 3,825,221,584 字节。CIM 核对三个旧启动身份及全部本任务 Python 进程，均已退出。间隔 10 秒的三次可用内存为 8.09, 8.19, 8.20 GiB，均低于 8.5 GiB 恢复线。任务等待下一次检查，转换、CPU 参考及首条采样仍待执行。现场及三份故障记录见 memory-guard-20261102-0630.json 和文件名含 0612 的快照。

06:34Z 发布记录。守卫现场和第 15 分片断点已本地提交 2660fd62。两次独立查询远端分支分别遇到低速超时和 GitHub 443 连接失败，未执行推送。本地已保存，GitHub 未同步。后续按 publication.json 的精确提交回执核验。

06:39Z 追加。内存随后连续三次达到 8.595、8.568、8.575 GiB。复核本地无助手、服务器无模型进程及 once 后，使用新 0635 记录启动三个隐藏准备助手。下载器完成第 15 分片，进入第 16 分片。06:37:50Z 同一 8 GiB 运行守卫再次触发，三份 stderr 和状态均指向可用内存不足。15/17 份 SHA256 回执及实际大小与官方元数据一致，第 16 分片实际保留 335,547,766 字节。退出后的 CIM 检查确认三个身份均已结束，现场可用内存 7.03 GiB。转换、CPU 参考和首条采样仍待执行。现场见 memory-guard-after-0635-launch.json。
