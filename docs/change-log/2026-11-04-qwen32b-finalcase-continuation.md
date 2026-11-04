# 32B最后一项：按新指令继续原head_tail-warm4

用户在原21:00到期收尾后要求“继续实验”。本次只补原14项中唯一未完成的`head_tail-warm4`；13项既有独立验收结果、原v1与cont1的deadline失败、once和partial保持。旧模拟器没有保存可恢复的执行状态，因此从相同4层预热边界重新重放这一项，不能从发送器的27,900,000条进度恢复，也不把该进度当退休比例。

## 来源、范围与实现

- 复用已经验收的32B真实轨迹、原job完整对象、64GiB新基线settings。没有模型/参考/采集、旧gate、Oracle或优化矩阵；不改硬件、算术、窗口和统计定义。
- 独立服务器根`qwen32b-replay-20261104-cont2`，系统单位`pim-qwen32b-replay-cont2-20261104.service`，端口17738；普通用户xfy、system.slice。本地新目录`reports/qwen32b-replay-finalcase-20261104`。
- 新准备器`prepare_finalcase.py`和准入`finalcase_contract.py`读取原v1/cont1现场及13份本地已通过的audit，只接受唯一缺项。部署runtime从cont1冻结副本生成；逐字反向替换测试证实controller/send/start_service/wait_service的变化仅目录、服务、端口和新截止，准入单独更新。旧部署文件未修改。
- 冻结模拟器SHA256：`081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3`；验证器`233a12f9b460865460bedc55dffc343b2b0f4642f905ff30e89d76d0d16ba372`。settings仍为`bd0a252848eb9d8086088c267ee2083d1de4f623537bdc6774657d796b9a2482`。其他小文件、源码和新的runtime完整SHA见本轮`continuation.json`、`source-sha256.json`及独立部署回执。
- 本次处理始于北京时间21:26，按单项35–45分钟估计安排至23:26（2026-11-04T15:26:00Z）的程序保护窗口，准备、认证等待、传输、审核均计入，完成即停止。这是本次执行安排，不冒充用户指定“两小时”；旧21:00到期结论不变。

## 检查与启动状态

9项离线测试通过，包括两轮历史deadline及身份、活进程/监听残留、主机可用量/磁盘/swap、已完成项排除、冻结job/settings/binary、跨主机时钟新鲜度、重复waiter/sender和runtime变化范围。第一轮临时目录在沙箱用户Temp内无法写入；测试scratch改到仓库`.tmp`后通过，不涉及运行实验。最初SSH探测在受限环境被拒绝，授权网络执行后只读探测通过，失败调用没有部署或启动服务。

21:36完成一次部署，随后12份小文件两端SHA与新复制的冻结模拟器SHA独立通过。旧两轮进程及监听为空，13项本地audit仅只读核验。准备时主机可用约51.41GiB、磁盘约51.41GiB；保守保留预算7,848,079,553字节，小于8GiB，包括6,573,679,297字节输入回执、旧两端walker（含15,867,904字节原partial、cont1 head_tail的0字节partial）、新两端各128MiB上界和256MiB余量。只stat旧walker，未扫描/hash旧trace/GGUF。

非交互启动返回`sudo: interactive authentication is required`。21:40启动一个Hidden waiter并打开一次本人认证CMD入口；等待助手完整命令、CIM CreationDate与StartTime分别ticks、CPU2匹配`waiter-launch.json`和`waiter-identity.json`。21:45实际系统服务仍not-found，认证启动脚本正在等待，sender/正式模拟器尚未运行，不能称已开始重放。一个Windows受限CIM探测失败产生的空列表不作为退出证明；提升只读权限后的`windows-live-2146e.json`核验了真实等待助手，原错误保留说明。

原监测在21:10收尾时已删除。本次恢复每10分钟监测被自动审批拒绝；核对现存自动化均属其他聊天、更新旧ID返回不存在后，再次创建仍要求用户单独确认调度。已通过异步问题请求仅此定时跟进的确认，不把它混同实验授权。未建立替代cron/后台监测，不自动循环开认证入口。

## 资源、验收与结论边界

保留无固定任务/Windows RAM配额，memory.high/max=max，RSS只观察；swap.max/current0、VmSwap0、AS128GiB，主机可用>=32GiB、磁盘>=32GiB，输入/控制器/Windows助手及审核CPU2、模拟器CPU6，队列<16MiB、块<=128MiB，无服务器整trace。原13项不得重跑。新case退出0且两端validated/producer complete后收小证据，核两端SHA和实际walker预算，原`audit_completed.py`只审核一次，`collect_metrics.py`完整导出统计，与原13项求并集。

仍为64GiB选窗baseline，不能与旧32GiB算speedup；1/4层预热差只为敏感性。输入、性能、旧小模型严格数值失败分报。observer缺独立output-group、驱逐唯一页/按角色再访、全部占用者因果边，32B全CPU清单没有独立全流比较；请求/entry周期和不等于净全局损失。

当前待本人认证和唯一末项运行/验收，不提前宣称14/14。发生非截止故障保留触发与身份，不盲重试。23:26之后仅保存现场、结果、退出与同步。旧网络失败回执保留；本轮提交、普通推送和独立精确远端HEAD结果见`publication.json`，没有精确核验则只称本地已保存。


21:55最新现场：21:45:40的sudo日志记录认证会话未完成（conversation failed/auth could not identify password），不能据此推断密码输错；日志属于同一认证时间段和xfy，但未捕获sudo父子边。21:52两端认证/发送/模拟器进程已无残留，唯一waiter仍为原完整命令、CIM/StartTime双时间戳、CPU2。新系统服务not-found，21:54复查controller.once/listener/failure/guard/active均未出现；没有启动正式case。见authentication-ended-2155.json。等待用户在终端运行本目录start-finalcase.cmd完成本人认证；不得自动重开认证入口或再启动waiter。

21:51接续准备与之前收尾内容已普通推送，独立ls-remote精确匹配f01148e08facdfa7d2a2022a3520661279d1ef03，见publication-prepared.json。认证结束的新现场另按publication更新，不能把准备已同步说成实验已完成。自动定时跟进仍等待用户单独同意，未建立替代调度。
