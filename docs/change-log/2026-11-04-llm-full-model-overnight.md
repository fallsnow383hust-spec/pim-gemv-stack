# 1.7B/7B 全模型缺失对照夜间并行补测

用户目标：今晚后台并行补齐此前未做的完整模型对照，尤其各种Oracle。开始前已读最新CHANGELOG、32B到期收尾、整层队列/walker/容量/冲突/预取与全模型大页报告。32B已经13/14到期退出，其失败项不在本次范围，不恢复旧controller/collector，也不重采trace。

此前完整1.7B/7B已完成baseline、L1/STLB Oracle、pc_role_stride、配对4KiB/2MiB提前放回。新增默认54项只补未做的完整对照：每模型PWC和三级PTE Oracle4项、MSHR/walker/PTE并行度8项、容量6项、相联/索引3项、walk4三档MSHR及三种经典预取6项。全部真实CPU+PIM混合全层1+1 token，原Stage541布局；不把第5层或七单元加权当作全模型。完整旧baseline复用，不为新版观察器重跑完整baseline；旧baseline不存在的逐页分段不伪造。[预登记定义与资源](../../reports/llm-full-matrix-20261104/PLAN.md)

源码只新增独立experiments/llm-full-matrix-20261104，复用固定SHA的release单元、Stage541 runner和既有已验收算法。组合版先与stock短窗完整output及历史队列短窗逐项相等，再跑完整模型。每项需输入规范化SHA/原始计数、布局、物理地址序列、资源与小文件SHA独立核验。只读取既有native输入实际回放，不额外hash大trace/GGUF；不在服务器新增持久数据。

服务器只读预检约21:15：可用61.42GB、28个物理核，原实验用户服务均未运行；全机历史swap不等于本任务swap，本轮服务须swap.max/current均0。8条独立lane使用CPU8–23、错峰加载，合计RSS加RAM<8GiB、RAM<512MiB、可用>=32GiB、AS12GiB、每case12h和整批20h。正式启动前再核对进程完整命令/start_ticks/PGID/SID/affinity；Windows原CIM读取因沙箱权限失败，未据旧PID作恢复。后续启动身份及检查结果追加。

网络/同步与运行结果以本轮CHECKPOINT和发布回执为准；当前此记录只表示准备，不能称正式结果完成。任何失败保留，不盲目重跑已启动项。后台报告自动更新；最终性能归纳需以独立验收后的同输入同布局baseline为分母。

用户随后明确选择“先补已做整层的配置，加三种经典预取器的默认配置；控制总量”，因此冻结54项，不扩张全部预取器组合。9组离线检查通过：配置差分白名单、重复配置排除、既有baseline身份与原job保持、源码/包SHA、历史70280周期短窗验收以及错误展开页计数拒绝。部署载荷仅8,510,109字节解压后小文件，完整两模型trace继续从服务器既有路径流式读取，无新的大输入传输。实际构建及29项短窗仍须服务器通过才允许正式运行。

21:29独立构建完成，实验binary SHA256为2121e6a0ce48fa564413572dcdcec920ee484288bc76b591dc060acd8a95202a。21:31共29项短窗通过，Windows再次独立核验277份小文件SHA及全部原始计数；stock/组合版/历史baseline完整output精确相等，6项历史队列配置也精确复现。随后正式启动1.7B四项PWC/PTE Oracle和7B PWC，共5项；其余在准入队列。尚无正式完整结果。

运行后修正主机耗时估计：每个1.7B实际RSS约0.84GiB、7B约2.29GiB；5路合计约5.8GiB，下一7B加载所需的4400MiB余量不足。“8路”只是队列上限，不能承诺8路常驻或一晚结束。提出24GiB选项等待用户明确答复，目前仍8GiB，没有擅自提高内存。为完成已授权54项，将本批累计墙钟保护从自定20h改为72h，起点仍为第一控制器启动；单项12h、实验定义与数量不变。

21:50临时接管测试第一次返回1，终端未保留内部stderr，只保留退出失败、源及测试目录；不把原因写成已证实。检查发现测试在done文件出现后立即断言退出状态，修正为等待两个小进程真正进入Z状态再验证；v2完整日志及身份/退出码检查通过。测试仅涉及两个临时小进程，未操作任何正式模拟。

21:55接管宿主调度，新守卫先上线，再暂停原父调度器，保留五个模拟器与五个producer继续执行原输入。新successor只接原计划未启动49项；原五项实际退出码与完整结果检查后才释放旧父调度器。22:00独立/proc核验前后十个进程的完整命令/start_ticks/PGID/SID/affinity一致，CPU ticks均继续增加，模拟器重启数0。两cgroup资源合计受原8GiB/可用32GiB/swap0守卫约束，资源日志每5秒留精简样本以免排队轮询制造大日志。新旧服务实际身份见handoff-progress-verification.json及controller-current.json。

21:59本地收集交接完成。第一次身份比较因JSON时间末尾零规范化而拒绝操作，改为比较完全相同UTC ticks；第二次因发现额外conhost先拒绝，再只读确认它是旧Hidden助手自身的控制台。最终按完整命令、启动ticks与父子关系退出旧collector/SSH/conhost，确认无旧本地助手后启用同OS锁的新Hidden collect_existing.py。服务器模拟器未停止。保活SSH助手与唯一collector分工明确，不建立临时侧会话定时任务。

GitHub两次独立ls-remote分别发生连接重置、443连接失败；未将旧回执当远端同步证据。当前本地已保存、GitHub未同步；仅本任务小文件和CHANGELOG本任务4行准备普通本地提交，其他8行与无关工作区改动保留。最终提交/后续网络核验见publication.json。
