# Stage533：有容量上限的 PIM 黑盒

本目录是当前代码快照，父版本为 `stage532-champsim-layout-v1-source`。
本次改变 PIM 翻译完成之后的执行过程，地址翻译、CPU/PTE 的共享存储层次、
Stage531 oracle 语义和 Stage532 物理布局保持原有实现。

## 模型约定

一条 PIM 指令必须先完成要求的地址翻译、源寄存器依赖及内存顺序检查，才能申请进入后端。
后端依次执行：入队 → 数据准备 → 计算 → 等待结果缓冲/返回通路 → 返回 → CPU 合并 → CPU 完成。
CPU 完成事件前不会唤醒依赖指令。这里是时间模拟，不计算实际矩阵数值。

| 参数 | 参考配置 | 含义 |
|---|---:|---|
| CPU 时钟 | 2 GHz | 一个周期 0.5 ns；沿用现有 CPU 模型 |
| 执行组 | 2 | 抽象为每组 8 个 PU，同组计算不重叠，不同组可并行 |
| 计算时间 | 96 周期 | 48 ns 建模假设；不是论文直接给出的完整指令延迟 |
| 数据准备 | 0 周期 | 默认理想供给；可以设为正数做敏感性检查 |
| 每组等待队列 | 16 条 | 不含正在计算的指令，满时阻止该组新请求进入 |
| 全局在途上限 | 64 条 | 从接受直到 CPU 确认完成，包括返回和合并阶段 |
| 请求接受间隔 | 1 周期 | CPU 提交速率，不是计算吞吐率 |
| 每组结果缓冲 | 2 条 | 包括等待返回与正在返回的结果；满时占住已完成计算的执行组 |
| 返回通路 | 2 条 | 每条每 10 周期传输 128 B；共享该通路的组按顺序竞争 |
| CPU 合并 | 延迟 4 周期，间隔 1 周期 | 一个抽象合并单元，属于明确的参考假设 |

32 个 FP32 结果始终按 128 B 返回，尾块也遵守完整双 ZMM 的接口。
两条返回通路是独立的抽象服务资源，不向真实 DRAM 队列发数据请求。
每条相当于 25.6 GB/s 的数据传输上限；它不表示原有 CPU/PTE DRAM 已改成 DDR5-6400。
论文 FP16 的 12 ns 参数只用于推导参考计算假设；本项目输入 BF16、结果 FP32，
同一 PU 的四列依次计算得到 48 ns。PU 数量是解释参数，不模拟单个乘法器。

数据准备和计算都占用执行组，默认的 0 周期数据准备明确代表理想供给。
本版不模拟 PIM 矩阵/向量读流量、行缓冲、向量复用状态，也不模拟它们对 PTE 请求的干扰。
CPU 普通数据与 PTE 之间原有的缓存、队列、bank、总线争用仍然保留。
返回与合并可以同后续计算重叠，但受到返回通路、结果缓冲和在途上限约束。

## 组归属

翻译完成后，用矩阵基址的 PA 调用现有 ChampSim DRAM 地址解码，读取 channel、bankgroup。
默认两组时 `group = channel`，返回通路始终是该 channel；不会选择任意空闲组。
设 `C` 为通道数、`G` 为执行组数：

- `G >= C`：`group = channel * (G/C) + bankgroup % (G/C)`。
- `G < C`：`group = channel % G`。
- 两个数量必须整除兼容；参考配置支持 1、2、4 组，通道数仍为 2。

这是声明的抽象归属规则，不验证整个矩阵块的每一页都位于本组可访问的 bank。
完整数据收集过程被数据供给假设覆盖；不能将本模型当作硬件布局可达性验证。
既有全操作数范围的 CPU/PIM 顺序检查仍保留。

## 配置与构建

`configs/stage533-singlebase/` 提供八组相同后端参数的 baseline/oracle/prefetch 配置。
`pim.execution_model = bounded_v1` 启用新模型，`bounded_backend` 字段全部显式填写。
旧 `latency`、`initiation_interval`、`engines` 字段在此模式下禁止混用。
旧配置默认 `legacy_fixed`，保留原行为，历史文件没有被覆盖。

生成另一个参数组只写配置，不启动实验：

```text
python scripts/make_bounded_configs.py NEW_DIRECTORY --groups 4 --compute-cycles 192 --data-cycles 64 --manifest-in /absolute/shared-layout.json
```

配置中的 `manifest_in` 必须指向该比较组的真实布局清单。首次运行只对 baseline 使用
`manifest_out` 创建新清单，随后所有 case 使用同一 `manifest_in`。
默认文件中的服务器路径是预定位置，本次没有在那里创建文件或启动实验。

Linux 构建须复制已打过 Stage532 补丁的 ChampSim 到新目录，更新新副本的 `pim_mmu/`，然后执行：

```text
python scripts/apply_bounded_core.py /path/to/new/champsim-copy
cmake -S native/champsim_stage3 -B /path/to/new/build -DCHAMPSIM_ROOT=/path/to/new/champsim-copy -DCHAMPSIM_DEPS=/path/to/vcpkg_installed/x64-linux
cmake --build /path/to/new/build -j 2
ctest --test-dir /path/to/new/build --output-on-failure
```

必须先满足既定资源守卫。CPU 补丁把完成条件连接到后端真实状态；CMake 在缺少该补丁时拒绝构建。
旧 `patches/core.patch` 是历史基础补丁，不能单独用它代替这个后续步骤。
本地 Windows 构建和小样本验收脚本见相邻 `stage533-bounded-pim-v1-driver-source/`。

## 可检查的输出

非 summary-only 输出给每条 PIM 指令添加 `bounded_backend` 时间线，包含组号、返回通路、
接受、数据准备开始、计算开始/结束、进入结果缓冲、返回开始/结束、合并开始/结束与 CPU 完成。
所有时间戳均为 CPU 周期；同周期结束/开始允许无间隙衔接，接受后的最早服务时刻是下一周期。

`summary.bounded_backend` 保存配置及其 SHA256、阶段累计周期、每组完成数、
每通路返回字节数/忙碌周期、容量峰值，以及排除预热的 `measurement_counters`。
原有完全排空的预热/测量边界会排空新后端。阶段时间的总和等于各条指令接受到完成时间之和；
这些是指令累计值，不能当作整个模拟时长的分割。阻塞周期计数可能重叠。

新模型性能比较必须使用相同后端参数、布局清单、trace、窗口的新 baseline。
旧结果保留历史意义，但不能用旧固定 32 周期 baseline 计算新后端的加速比。
本次小样本通过只能证明实现约束和兼容性；不能证明真实硬件性能或论文收益对参数稳定。
正式性能实验、完整敏感性实验，以及服务器 Linux/ASan/UBSan 验收均另行记录。
