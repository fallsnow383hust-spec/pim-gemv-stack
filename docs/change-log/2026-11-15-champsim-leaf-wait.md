# 2026-11-15　四级 ChampSim 的末级 PTE 等待与 walker 释放 Oracle

用户希望测量末级 PTE 返回占用 walker 的比例，并区分提前释放和扩充 TLB MSHR 各自带来的收益。本批选用已经完成的四级 32B `layer-001/warm1`。数据侧 DTLB／共享 STLB MSHR 使用 8／16、16／32 两档，各自运行持有 walker 和释放 walker 两种模式。ITLB MSHR 固定 4 项，PTW pending 4 项、walker 4 个、每周期发起 1 个 walk、PTE 行事务最多 4 个。全部关闭邻域扫描、预取及其他翻译 Oracle。[原始四级基线](2026-11-15-champsim-itlb-32b-complete.md)

## 从原正式结果可以确定的范围

原四级基线测量 8,094,371 条指令、29,554,469 个程序周期。4 个 walker 合计被占用 9,373,140 个槽位周期，其中 8,779,578 个在等某一级已发出的 PTE 返回。采样边界已排空。243,749 次 walk 共读取 244,759 个逻辑 PTE，每次均以一个 4 KiB 叶条目结束，上层共 1,010 个。全程最慢的物理 PTE 行事务为 413 周期，每个中途合入该行的消费者只等待剩余时间。因此末级等待在 **8,362,448–8,779,578 槽位周期**之间，占已用 walker 槽位周期 **89.22%–93.67%**，占所有可用 walker 槽位周期 **7.07%–7.43%**。范围包括缓存返回和 DRAM 返回。原始数据缺少按页表层级分解的等待时长。[计算脚本](../../experiments/champsim-leaf-wait-20261115/analyze.py) · [原始输出推算](../../reports/champsim-leaf-wait-20261115/four-level-existing.json)

同一窗口有 2,082,421 个周期 4 个 walker 全满。pending 队列等待 walker 的请求平均等待 29.49 周期，中位数为 0，P95 为 125。STLB MSHR 满且仍有请求等待分配的周期为 0，DTLB 对应周期为 12,697,773。各请求可同时等待，等待周期的累加不能换算为整段程序可省的周期。

## 计数与干预

- 每个在途逻辑 walk 从其末级 PTE 被计时缓存接受或合入在途行开始计时，到该行返回为止。同一行上后加入的请求按各自加入时刻计算。按实际应答来源分别公布 L1D、L2、LLC、DRAM 等路径。其中 DRAM 路径的时长包括整个缓存与内存往返。
- 分别记录 walker 持有期间的等待、交接后仍在 STLB MSHR 中的等待、上层 PTE 等待，以及 walker 全满、有待启动请求且至少一个 walker 正在等待末级返回的墙钟周期。按完整预热结束时的快照做差，分子分母取同一测量窗口。
- `pwc_leaf_wait_release=1` 仅作用于真实最深 PWC 命中、剩余一级的 walk。末级 PTE 已被接受或合入后释放 walker，拒收时继续持有并重试。STLB MSHR、PTE 事务槽、缓存路径、回填带宽、依赖返回和权限检查继续生效。冷 walk 继续走原路径。交接控制在模型中没有额外延迟，属于条件式 Oracle。新字段缺省关闭。[MMU 实现](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc) · [统计导出](../../experiments/champsim-itlb-4level-20261113/source/native/champsim_stage3/runner.cc)

## 实测与验收

四级和五级的协议测试均通过，覆盖冷 PWC 回退、缓存拒收、同一行合并、STLB 持有、取指与数据等待者、只读页写异常、排空和统计守恒。四级真实 trace 小样本预热 512 条、测量 15,872 条，四项的布局与测量工作量相同，各完成 452 次 walk、458 次逻辑 PTE 读。关闭 Oracle 的 8／16 控制复现原小样本周期及访存计数。[协议用例](../../experiments/champsim-leaf-wait-20261115/leaf_test.cc) · [四项小样本结果](../../reports/champsim-leaf-wait-20261115/four-level-pilot.json)

| 小样本 DTLB／STLB MSHR | 持有模式程序周期 | 释放模式程序周期 | 同容量加速比 |
|---|---:|---:|---:|
| 8／16 | 62,289 | 61,209 | 1.017644× |
| 16／32 | 62,285 | 60,606 | 1.027704× |

8／16 控制中，已占用 14,692 个 walker 槽位周期，其中等待末级返回 13,261 个（90.26%），由 DRAM 应答的末级请求等待 11,844 个（占已用槽位的 80.62%）。保持原容量时释放节省 1,080 个程序周期，扩容后释放节省 1,679 个，两者相差 599 周期。同时扩充两个 MSHR 容量测量的是接口组合，单独区分 DTLB 与 STLB 的贡献需要再做单因素对照。

## 32B 正式范围

正式批次使用原 `layer-001/warm1`，保留 19,027,196 条预热和 8,094,371 条测量指令，其中含 476,160 条 PIM 指令。四级新二进制 SHA256 为 `958dc010b9c116b1099816041248e50f3d83734621c9ca4a6cc3da923d39270b`。流水线 SHA256 为 `029af32e4263c208151722f506397748b53f08ab0e2f1473e4bbfd10bc549af7`。旧正式控制结果保留。新增计数的 8／16 持有版必须复现原控制的周期、walk 数、PTE 引用与事务数、walker 槽位周期，四项均须通过 PTE/请求守恒、排空、相同页清单与布局检查。

正式服务 `pim-leaf-wait-formal4-20261115.service` 的 invocation 为 `b9fcd08f66e34e87825e278a98ab30d1`，在既有五级配对结束后顺序运行。启动内存、磁盘余量分别为 50／33 GiB，运行期各保留 32 GiB，单核、零 swap。正式结果以 `leaf-wait-20261115-v1/formal4/result.json` 中逐项验收的数据为准。每档容量的加速比等于持有版程序周期除以同容量释放版程序周期，另以两种容量下节省周期之差报告交互。[正式控制器](../../experiments/champsim-leaf-wait-20261115/campaign.py) · [提交、构建与门控回执](../../reports/champsim-leaf-wait-20261115/submitted.json)

五级前序配对于 15:32 完成。四级原容量持有版于 15:33:35 启动，15:36:55 与 15:36:58 核对到同一模拟器、启动标识和 cgroup，CPU ticks 增长 300，swap 为零。为达到既定磁盘启动线，将此前已归档的 159 个闲置 gem5 `.o` 编译缓存（541,972,320 字节）放回既有内存盘路径。每个对象均按归档清单验证 SHA256，原路径可通过链接访问，本地持久归档 SHA256 为 `e3d6807d23e409e80c4626cd41d4f9f0ead47570a66833ea03733d9382b20889`。[现场进程采样](../../reports/champsim-leaf-wait-20261115/formal-start.json) · [逐对象清单](../../reports/champsim-leaf-wait-20261115/cache-space.json)
