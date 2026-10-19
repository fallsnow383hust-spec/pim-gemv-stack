# 2026-10-19 · Stage533 · 有容量上限的 PIM 黑盒

用户要求依照前述讨论修改代码：研究重点为地址翻译，允许简化 PIM 内部的数据供给和内存控制器，但计算资源、请求队列、返回带宽必须有限，且能解释每条指令为何开始、何时完成。

## 修改前后

Stage532 的 PIM 执行使用固定 latency/II，并选择可用 engine；没有显式的结果返回与 CPU 合并阶段。
新增 `pim.execution_model=bounded_v1`，旧配置默认 `legacy_fixed` 保持历史行为。

参考配置为2个执行组、每组8个PU的抽象计算能力，计算96个2GHz CPU周期（48ns）；
每组16条等待队列、2个结果缓冲槽，全局64条在途；CPU每周期至多接受1条。
同组数据准备/计算互斥，不同组可并行。结果缓冲满时，完成计算的请求继续占住执行组。
两条抽象返回通路分别串行处理结果，每条128B占10周期；CPU侧抽象合并延迟4周期、间隔1周期。
128B包含32个FP32及尾块的完整双ZMM返回。源寄存器、翻译、内存顺序检查通过后才准许接受；
完成返回和合并后才能通知CPU完成并唤醒依赖者，避免旧固定计时器提前完成指令。

矩阵基址PA通过现有ChampSim DRAM地址解码决定组归属，默认 `group=channel`，
扩展1/4组使用声明的channel/bankgroup规则，返回通路始终等于channel。
不在运行时任意挑空闲组，不新增页分配策略；完整块的物理数据收集仍属抽象假设。

数据准备默认0周期，明确表示理想供给，可通过正 `data_cycles` 检查供给变慢的影响。
本版不生成PIM矩阵/向量数据访问，不模拟其bank/行缓冲/向量复用和对PTE的共享争用。
CPU普通数据与PTE之间原有真实缓存、队列、DRAM争用仍保留。
返回通路是独立抽象资源，**没有把现有CPU/PTE DRAM偷偷改成论文的DDR5配置**。

## 来源、版本与文件

- 父源码 `stage532-champsim-layout-v1-source/`；本次核对128个小文件SHA256未变。
- 新源码 `stage533-bounded-pim-v1-source/`；新驱动 `stage533-bounded-pim-v1-driver-source/`。
- 基础Git提交 `bb31ee5d20cb9f6619015734ff46ef2876012976`；本次使用独立 `codex/stage533-bounded-pim` 分支。
- 主要实现：`bounded_pim.h/.cc` 状态机、`pim_pipeline` 对接、`shared_hierarchy` 只读地址解码、
  `runner` 严格配置/阶段统计/测量窗口、`scripts/apply_bounded_core.py` CPU完成条件补丁。
  CMake缺少新CPU补丁时直接拒绝；旧基础 `core.patch` 不能独立代替后续补丁。
- 八组新配置位于 `configs/stage533-singlebase/`；参数生成脚本只写新目录，不运行实验。
- 用户提供的论文只作为PU/接口参数参考，原PDF不上传。48ns是对12ns/列点积和四列串行的参考假设，
  BF16/FP32借用FP16计时；两组、队列容量和4周期CPU合并也均为本项目建模假设。
- 本地二进制SHA256：`d91a945ea1874c857442fdf0ea81eed6a75305d610483adc9fc1ecbfb997346e`。
- 后端参考参数SHA256：`7c61faa47a60c59623388c31fc2db77c3d004e41f3d341452ea7376b63017ed1`。
- 小样本布局SHA256：`cdf41e2c80333af8367bc0d6b06b407130d02c1689726cda9af978da0ab81c6c`。
  此值只对应合成输入，不能冒充未来正式负载布局。

完整逐文件哈希、源码差异和验收摘要在 `reports/stage533-bounded-pim/`。
`SOURCE_SHA256.json`/`DRIVER_SHA256.json` 是本地文件原始字节哈希；
`GIT_SOURCE_SHA256.json` 是Git暂存内容的SHA256，用于区分Git行尾规范化造成的字节差异。
源码与小型摘要纳入本次Git；本地工具链、DLL、二进制、完整合成回放JSON、论文和大输入不提交。
未修改、扫描、复制或重新hash大trace/GGUF。工作区其余既存改动不纳入本次提交。

## 验收与失败记录

验证环境为本机Windows，使用项目tmp目录的Zig 0.13.0和已有zlib/liblzma DLL。
原Stage532已打补丁的ChampSim及依赖头文件从服务器只读复制小文件到本地；
新旧版使用相同Windows兼容适配，旧源目录未改。

1. 91项原有集成测试（59核心、9 AMX、15宽trace、8 oracle）通过。
2. 9项布局测试、14项新后端测试通过；新测试覆盖固定组归属、计算互斥/并行、队列反压、
   缓冲反压、返回带宽、合并、非法配置、计时与累计时间守恒。
3. 原有host async和exact latency两个独立测试程序通过。
4. 合成trace含36条PIM（6预热、30测量）、CPU RAW依赖和普通数据读取。八组优化配置共享同一布局；
   全部完成、返回字节数、各阶段时间、CPU唤醒、预热扣除检查通过。
5. 另有1/4组、慢返回小缓冲、64周期数据供给四例，以及4种非法配置拒绝检查通过。
6. 旧模式单基址/展开各八组，新旧程序完整JSON逐对象相等，共16组。
7. 后端单元测试还遍历1/2/4组与48/96/192计算周期九种组合，仅为资源约束测试。
8. summary-only 与完整输出的全部模拟计数和布局哈希相等；仅输出模式标记与布局创建/读取来源元数据不同。

第一次完整本地构建因原代码Windows LLP64类型差异失败；第二次因 `fsync` 接口失败；
第三次因旧测试使用POSIX `setenv/unsetenv` 失败。修复仅施加到构建副本或构建兼容头，
第四次完整构建成功。日志保留于本地 `build-logs/new/r1` 至 `r4`，补充测试构建为 `r5-aux`。
新旧版采用同样适配后才进行JSON对照，不能把Windows相等解释为Linux跨平台相等已验收。
补充summary-only检查初次因上述两项预期元数据差异被过严断言判失败；
保留gate-r3证据，只排除这两项元数据后在gate-r4复核，未修改模拟代码或任何模拟计数。
只读SSH曾被本地sandbox阻止；按权限机制重试后成功读取磁盘，没有写服务器文件。

服务器复核可用 `113867005952` 字节（约106.0GiB），低于既定125GiB停止条件；
因此本次没有服务器构建、运行或删除文件，也未放宽资源上限。
Linux Release/ASan/UBSan仍待资源条件恢复后验收。

## 比较边界与待办

Stage531 oracle、Stage532原生页布局和本次既有MMU源码保持原实现，但PIM执行时间和排队会改变重叠关系。
新优化收益必须使用相同trace、测量窗口、布局清单和后端参数的新baseline。
旧固定32周期或旧布局baseline不能用于新模型加速比。旧模式16组相等只证明本轮小样本兼容。

本次未启动正式BEM/LLM实验，也未证明论文结论对硬件参数稳定。
后续须先完成服务器Linux/ASan/UBSan验收，再由用户决定正式运行范围；
正式敏感性检查应比较执行组数、计算时间、数据供给和返回速率变化下的翻译优化收益。
省略PIM数据/PTE共享争用的结论边界必须写入论文，不能据此声称翻译完全不受PIM内存压力影响。

## 同步状态

推送前记录：**本地已保存，GitHub未同步。** GitHub HTTPS直连超时；经临时本机SSH转发的备用连接
分别遇到TLS断开与SOCKS连接超时。未关闭证书校验，临时转发已关闭。
本地使用独立 `codex/stage533-bounded-pim` 分支，普通push结果另存于本地报告；
仅在push和远端提交核验成功后才可把本节更新为已同步。没有force push或合并默认分支。

2026-10-19 同步补记：随后HTTPS直连恢复，普通 `git push` 成功创建
`codex/stage533-bounded-pim`。源码、配置与首份验收日志提交为
`f739726f622e54411fe225f58d13ecc055e45fa0`，`ls-remote` 核对远端提交完全一致。
**源码和日志已同步GitHub。** 上述连接失败保留为过程记录，不再表示最终同步状态。
远端记录：https://github.com/fallsnow383hust-spec/pim-gemv-stack/blob/codex/stage533-bounded-pim/docs/change-log/2026-10-19-stage533-bounded-pim.md
