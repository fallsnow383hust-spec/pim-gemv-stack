# Stage534：部分积与 CPU 累加分阶段执行

父版本为 stage533-bounded-pim-v1-source。新行为由 pim.execution_model=bounded_v2 显式启用；
bounded_v1 和 legacy_fixed 保留历史行为。本文描述模型，不报告正式工作负载性能。

## 指令依赖和有限缓冲

对 C_new=C_old+A*x，地址、翻译、输入生产者存储及内存顺序满足后可下放 A*x，不再等待旧累加器。
结果回来后，CPU 加法必须同时等待部分积、正确重命名版本的旧累加器和合并端口。
最后的双 ZMM 写回仍作为同一条架构指令完成，消费者不会只收到部分积，IPC/MPKI 分母不增加内部阶段。

每条 PIM 在按程序顺序进入 ROB 时预留一个私有 128 B 部分积槽，到最终完成才释放。
容量等于 pim.inflight，默认 64 槽/8 KiB，覆盖尚在翻译和等待地址的指令。
年轻请求不能占用老生产者尚未申请的最后一个槽形成循环等待。满时阻塞分派；
执行组请求队列、活动计算槽、组侧结果缓冲和返回带宽仍分别有限。
这比 Stage533 的“开始下放才占全局在途”更早约束容量，属于明确的模型变化。

CPU 在本周期后端推进之后报告寄存器就绪，新就绪的加法最早下一周期开始。
early_translation=false 仍保留保守开关语义；新参考配置为 true。
本模型只计时，不计算实际矩阵数值，不新增缓存一致性协议或错误路径执行模型。

## 参数依据与敏感性

| 参数 | 参考值 | 来源与边界 |
|---|---:|---|
| 计算几何 | 32×32，BF16 输入、FP32 输出 | 本项目 ISA；结果 128 B |
| 计算延迟 | 96 周期＝48 ns | 既有 8-PU 组参考假设，非直接测得的整指令延迟 |
| 计算启动间隔 | 96 周期 | 新字段 compute_interval，与延迟独立 |
| 活动计算槽/组 | 1 | compute_slots_per_group，只有有限活动槽可用于流水重叠 |
| 执行组数 | 2 | 项目参考配置，不宣称由论文唯一确定 |
| 数据准备 | 0 周期 | 理想供给；正值占用组输入路径 |
| 组排队/组结果槽 | 16 / 2 | 满时反压；结果槽满仍占住活动计算槽 |
| 返回通路 | 2 条，每条 128 B/10 周期 | 25.6 GB/s 载荷带宽推导；独立于 CPU/PTE DRAM 总线 |
| CPU 加法 | 延迟 4 周期、间隔 1 周期 | 既有建模假设；旧累加器等待单独计数 |

可以参考外部论文/源码的拓扑、流水方式和带宽作为锚点。本版显式表达有限计算流水，
但对齐外部实现必须采用完整 profile，不能混合单 bank 列间隔、另一种多 PU 分工和不同结果精度。
详细私有资料对照保存在本地审查报告，未复制到本源码。

敏感性检查在完整参考 profile 附近改变有理由变化的参数，检查翻译方案的收益和排序是否稳定。
0.5×/2× 变化是稳健性测试，不称为论文测量；有参考配置仍不等于结论已被证明对参数稳定。
本轮只准备配置与合成验收，不启动正式敏感性实验。

生成匹配配置（不启动运行）：

```text
python scripts/make_split_configs.py NEW_DIRECTORY --manifest-in /absolute/shared-layout.json
python scripts/make_split_configs.py OTHER_DIRECTORY --manifest-in /absolute/shared-layout.json --compute-cycles 96 --compute-interval 24 --compute-slots 4
```

第二条仅演示有限流水语法，不是已校准硬件。数据准备与计算输入合用组输入路径，
连续服务启动间距至少 data_cycles+compute_interval；活动计算还受槽数与结果背压限制。
已有输出目录拒绝覆盖。参考配置中的 REQUIRED_SHARED_LAYOUT_MANIFEST.json 必须换成真实清单；
先由 baseline 的 manifest_out 创建清单，随后同组各 case 统一使用 manifest_in。

## 地址和供给契约

保留矩阵基址＋向量的需求翻译，完整操作数范围只用于顺序检查。
省略页仍须在静态映射中合法、可读；功能查询不产生 TLB 请求或预取训练。
矩阵基址 PA 经既有 DRAM 解码固定组，返回 lane 等于 channel，不任意挑选空闲组。
完整矩阵块的物理收集仍被抽象，地址解码不是跨页物理布局可达性的证明。

不新增 PIM 数据流量、行状态、向量复用或与 PTE 的共享争用。
CPU 普通数据/PTE 的既有缓存、队列和 DRAM 争用保留。PLB、成块及主动预计算未启用。

## 新统计

bounded_backend 新增 accumulator_ready、accumulator_wait 和 merge_resource_wait。
后两者之和等于原 merge_wait，不重复相加。生命周期是单指令累计，不是全程序互斥周期划分。
既有 ROB 头部无退休原因统计保留，等待不自动等于因果性能损失。

translation_accounting 分全程与排除预热的窗口，记录实际 L1/STLB tag 查询、自然命中、
有效/Oracle 命中、请求/合并等待者、walk 返回路径请求、独立完成 walk 及平均服务时间。
所有者分 CPU、PIM 矩阵、PIM 向量、未分类 PIM、预取；合并或晋升不重写原始所有者。

PTE 物理事务按首次发起者归属，描述符引用按 walk 所有者归属。
实际返回层级为 DRAM/L1D/L2/LLC；固定 backing 和旧计时 Oracle 单列。
返回时已存在的 CPU/PIM 受益者可重叠，另列共享子集，不能把两类受益者直接相加。
迟于该 PTE 返回才加入的等待者不追溯计入其受益者集合。

完全排空的预热/测量边界支持计数相减。独立 walk PKI、真实 tag-miss MPKI 和返回路径 MPKI 分别输出，
分母为同窗口退休架构指令。旧 stlb_misses 保持兼容含义，历史数据不改写。
空样本平均值和零分母 MPKI 输出 null。

## 构建、验收与比较

将已有基础补丁的 ChampSim 复制到新目录，把本版 native/mmu 同步到新副本 pim_mmu，
执行 scripts/apply_bounded_core.py，再用 native/champsim_stage3 的 CMake 构建。
脚本幂等，未知 CPU 代码拒绝；CMake 同时验证最终完成和新源角色条件。
历史 core.patch 不能单独替代后续补丁，不在历史源码目录原位操作。

相邻 stage534-split-pim-v1-driver-source 保存构建/合成验收工具。
新测试覆盖旧累加器延迟、连续累加的寄存器版本、乱序返回时的槽预留、输入存储可见性、
有限流水和返回反压、真实 TLB 查询/合并区分、PTE 所有者/共享受益者与 Oracle 计数。
每个新 profile 使用同版 baseline；旧 Stage524/Stage533 数字不能充当新模型基线。
