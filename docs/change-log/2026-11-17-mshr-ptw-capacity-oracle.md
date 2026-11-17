# 32B 与 72B 的 MSHR、PTW 容量 Oracle

用户希望在“两级数据侧 MSHR 扩容＋末级 PTE 等待释放”之上，区分 walker 个数、PTW 等待队列和在途 PTE 行的作用，并明确大 MSHR 标签查找的成本。基点采用四路 PIM、四级页表、4 KiB 页、ITLB 4 项 MSHR，CPU 取指、CPU 数据及 PIM 访问均正常翻译。仅在最深 PWC 自然命中且末级 PTE 读取被缓存接受或合并时提前释放 walker，范围含取指、CPU 数据及 PIM 数据翻译。变更基于 `960e6c69bd350fa0b46d13101c3f57cb0a7e6ba4`。

## 四种状态的逐项对照

| 配置 | DTLB/STLB MSHR | walker | pending queue | MMU 在途 PTE 行 |
|---|---|---:|---:|---:|
| 既有 MSHR 扩容＋末级释放分母 | 1088/1088 | 4 | 4 | 4 |
| 扩 walker | 1088/1088 | 1088 | 4 | 4 |
| 再扩 pending queue | 1088/1088 | 1088 | 1088 | 4 |
| 再扩在途 PTE 行 | 1088/1088 | 1088 | 1088 | 1088 |

每一行固定每周期最多 1 次 PTW 入队、1 次 walk 启动、1 次 PTE 发起机会和 1 次 walk 结果回填。保留同物理 64 B 行合并、逐级 PTE 依赖、PWC、共享定时缓存及 DRAM。若真实缓存端口拒绝请求，模拟器仍须重试。MMU 的在途行表可让多个 walk 同时等待不同物理行，即使每周期只发一次也会受到在途条目上限的影响。队列存的是待启动请求，walker 则为已启动遍历保存上下文。代码允许同周期入队并启动，在途行满时仍可合并到已有的同一行。[PTW 入队、启动与 PTE 发起](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc) · [冻结配置差异与验收](../../experiments/champsim-ptw-capacity-20261117/ptw_capacity.py)

1,088 对应本批入口的未完成请求上限。每项按实际峰值、原始配置 SHA256 和容量阻塞计数验证。MSHR 以地址空间与 4 KiB VPN 查重，保留已有的合并、仲裁与分配顺序。DTLB 标签查询仍为 1 周期、STLB 仍为 8 周期。当前计时模型没有随 MSHR 项数增长而增加的搜索时延、搜索端口争用、面积或能耗参数。单独分析工程实现时，需要指定比较位宽、端口和分组，验证其时序。对额外查重拍数做敏感性分析应施加在相应 miss 路径上。[MSHR 查重与分配实现](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc) · [CACTI 对关联结构时延、端口和面积的建模说明](https://github.com/HewlettPackard/cacti/blob/master/README)

## 32B 第 1 层的正式对照

19:52 开始在核 14 运行既有 32B 七窗、一层预热的三档增量对照，共 21 项。复用此前已验收的七个组合分母，输入摘要、模拟器、模拟 DRAM（64 GiB）、物理页及 PTE 映射、ROI、PIM 配置均按窗匹配。原生 64 层连续 token 的两项既有计时服务继续独立运行。这里的层级结果属于采样实验。[分母原始摘要及权重](../../experiments/champsim-ptw-capacity-20261117/controls32.json) · [运行及独立复核](../../experiments/champsim-ptw-capacity-20261117/collect32.py)

20:06 首个窗口验收。第 1 层测量 8,094,371 条指令，含 476,160 条 PIM 指令，前史 19,027,196 条指令。基线 8/16 为 18,570,262 周期，原组合为 17,520,456 周期。三处都扩容后为 17,046,212 周期，相对原组合节省 474,244 周期（2.7068%），增量加速比 1.027821×。相对 8/16 的累计加速比 1.089407×。两种分母各自固定。[首层原组合](../../reports/pim-four-compute-oracles-20261117/formal/layer-001-warm1/mshr-release/output.json) · [新结果和独立校验](../../reports/champsim-ptw-capacity-20261117/formal32.json)

同窗测量段有 243,749 个 walk。原组合平均入队前等待 386.05 周期，入队后等 walker 17.30 周期。三处扩容后两者均为 0。整次运行含预热的峰值为 DTLB/STLB MSHR 各 193，walker 193，在途 PTE 行 88。测量段内 MMU 发往缓存的 PTE 请求被拒次数从 0 到 8,893，接受后平均行事务时延从 30.34 到 55.42 周期。队列等待时间可跨请求重叠，不能直接累加为节省的总周期。全容量配置中发出真实 PTE 行数从 160,398 到 148,331，与仍然开启的行合并和新的请求到达次序有关。[正式原始输出](../../reports/champsim-ptw-capacity-20261117/raw/layer-001-warm1--walkers-queue-pte.json.gz)

作为独立功能验收，在 15,872 条测量指令的短 trace 上四组分别得到 31,691、31,427、31,427、31,035 周期。这组短 trace 用于校验开关、边界和计数守恒。七窗整 token 加权估计须待七个正式窗口全数配对。[短 trace 回执](../../reports/champsim-ptw-capacity-20261117/short32.json)

20:21 仅扩 walker 的同窗回执通过。20:35 又完成只增加 pending queue 容量的配对。下表的加速比统一用原组合的 17,520,456 周期作分子。

| walker / pending queue / 在途 PTE 行 | 测量周期 | 比上一档节省的周期 | 相对原组合的加速比 |
|---|---:|---:|---:|
| 4 / 4 / 4 | 17,520,456 | — | 1.000000× |
| 1088 / 4 / 4 | 17,431,423 | 89,033 | 1.005108× |
| 1088 / 1088 / 4 | 17,431,423 | 0 | 1.005108× |
| 1088 / 1088 / 1088 | 17,046,212 | 385,211 | 1.027821× |

walker 扩容后，即使队列只有 4 项，入队前与入队后等待已均为 0。队列 4 项与 1,088 项的原始测量统计逐项相同。两档都有 1,020,345 个测量周期遇到 4 个在途 PTE 行槽已满且仍有读请求等待。再放宽在途行上限，节省 385,211 周期，占这条逐项扩容路径总节省的 81.23%。这个比例对应第 1 层及此扩容顺序。20:38 已验收首层 3/21 项，第 11 层正在运行。[仅扩 walker](../../reports/champsim-ptw-capacity-20261117/raw/layer-001-warm1--walkers.json.gz) · [另扩队列](../../reports/champsim-ptw-capacity-20261117/raw/layer-001-warm1--walkers-queue.json.gz) · [20:38 现场](../../reports/champsim-ptw-capacity-20261117/checkpoint.json)

20:46 第 11 层三处一起扩容的正式结果通过独立复核。本层同窗口原组合 17,400,364 周期，扩容后 16,689,557 周期，增量加速 1.042590×。入队前和入队后平均等待均为 0，在途 PTE 行峰值 88。20:48 核验该组已完成 4/21，第 11 层的单独 walker 对照运行中，72B 正在采集，正式计时 0/35。[第 11 层正式输出](../../reports/champsim-ptw-capacity-20261117/raw/layer-011-warm1--walkers-queue-pte.json.gz) · [逐窗验收指标](../../reports/champsim-ptw-capacity-20261117/formal32.json)

32B 使用二进制 `a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85`，72B 使用仅改变主机布局初始化的 `dc1e40ec15c98f073377073a95dc6d634748d18614c2f1fc9d12933fd47b0533`。32B 启动大型试验前要求主机可用 33 GiB，运行预留 16 GiB，cgroup 上限 20 GiB、任务 swap 为 0。两端保留原生输入，读取原 SHA 和文件身份回执。

## 72B 采集恢复与同输入对照

17:59 运行的 72B 原生采集在 19:06 中断。Windows 在下载官方第 4 个分片时遇到连续 TLS EOF，八次未取得新字节后退出模型只读服务，服务器端 mmap 读收到了 SIGBUS（Pin 返回 -7）。采集服务内存峰值为 9,541,603,328 字节，退出时没有 ROI 标记，压缩输出仅 13 字节。首轮失败证据已原样归档。32B 连续全量输入已于 17:59:32 完成，共 10,290,735,708 压缩字节。[首轮退出、资源与压缩回执](../../reports/champsim-ptw-capacity-20261117/capture72-retry.json)

恢复版在网络临时中断时保存下载偏移、退避并继续只读服务，分片仍需完整匹配官方 LFS SHA256 方可供模型读取。已复验官方断点返回 HTTP 206。注入 9 次连续 TLS EOF 后，测试从同一偏移恢复并通过整分片 SHA256。另一次测试验证 HTTP 404 终止且不发布文件。第二轮复用已经校验的分片和原 token、采样定义，沿用模型缓存与采样 trace 各 16 GiB 上限、任务 20 GiB 上限、主机运行预留 16 GiB 和零任务 swap。[断点传输](../../experiments/qwen72b-sampled-20261117/model_store.py) · [回归测试](../../experiments/qwen72b-sampled-20261117/test_shard_retry.py)

20:06 起的新服务对 72B 的 7 个原生窗口各登记 5 种配置，即原 14 项加上新增 21 项。新配置的三项 256 GiB 短 trace 均已通过。20:38 现场核实原生采集在运行，尚未进入 ROI，正式计时 0/35。正式运行先等 72B 原生输入验收，按既有策略让先前的 32B 连续 token 计时优先。72B 使用自己的 256 GiB 模拟 DRAM 分母。[72B 实验与验收](../../experiments/qwen72b-sampled-20261117/sample_replay.py) · [三种扩容的短测](../../reports/champsim-ptw-capacity-20261117/short72.json)
