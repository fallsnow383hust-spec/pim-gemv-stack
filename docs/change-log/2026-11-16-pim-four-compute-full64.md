# 2026-11-16　落实四路 PIM 计算与完整 64 层测量合同

用户指出循环内四条不同 PC 的 PIM 指令使用四条独立累加链，当前两组后端限制了实际计算并行，同时要求扩大测量层数，随后明确要求修改。本次工作在独立 codex/pim-four-compute-full64-20261116 工作树实施，以 6727e8aaa09de06bba7aed30a2612ce80965a2d9 为父版本。

## 行为与配置

新增 configs/champsim_pipeline_4level_itlb_4compute.json，计算组由 2 调为 4，每组计算槽位为 1、延迟/启动间隔均为 96 周期。按原固定地址规则，双通道时 group=channel*2+bankgroup%2。每组队列由 16 调为 8、结果缓冲由 2 调为 1，全局队列/结果总容量分别为 32/4。返回通道为 2，每条 128B/10 周期，指令在途上限为 64。采用四个物理计算组是针对用户四路并行目标的本次研究配置选择，硬件时间参数的目标拓扑校准仍待后续工作。

当前配置选择入口更新为该 profile 和 configs/qwen32b_full64_trace.json。DTLB/STLB MSHR 使用 8/16，ITLB MSHR 为 4，pending4/walker4、四级 4KiB 页表。CPU 翻译按正常路径参与共享资源竞争，默认 Oracle/预取/邻域合并关闭。

源码在已有四级 runner 的覆盖层新增 bounded_pim.h/.cc、bounded_json.h，并更新 runner.cc 的统计导出。后端新增实际计算峰值和并行数周期直方图，计时范围为 compute_start<=cycle<compute_done。预热快照按桶扣除，数据准备和计算完成后的结果缓冲等待分别计数。原有同组排队和有限返回仍生效。正常 build.py 会自动选取覆盖层。

## 全量 trace 与预热

新合同采用同一 Qwen2.5-32B-Instruct、固定 revision 5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd、BF16 权重/F32 KV、context256、55 个 prompt token、1 个预热和 1 个测量 decode token、四组累加器。测量覆盖第二个 token 的入口、全部 64 层和输出阶段，449 个 GEMV、31,234,560 条 PIM 指令。默认完整第一个 token 预热，同一测量区间可对照前 1 层、前 4 层和完整 token 三档历史。

复用现有 Pin 采集器的 -sample_layers 0 全量输出能力。full_decode.py 的 plan 模式生成新采集 argv 与上述回放范围，normalize 模式复用原 Normalizer 和全局页策略，检查连续源序号、CPU 指令索引、GEMV 边界、所有 tile 顺序和依赖、CPU 页面及精确计数后写出 v12 输入。筛选流、缺号、断流或已有输出会被拒收。

现有输入元数据说明原执行 1,064,455,466 条指令，只保留 223,761,347 条筛选记录。完整 marker 和页面库存本身不能恢复缺失指令。故本次输入状态为需要新全量采集。报告中的 capture-plan.json 是基于既有小型元数据生成的配置，完整 64 层正式性能结果为 0 项。

## 验收

- 9 项 Python 验收通过，覆盖全层/预热范围、资源容量、历史筛选输入拒绝、依赖和页库存、缺号及断流。
- C++ 四路后端验收读取新正式 profile，实际计算峰值 4；同组冲突峰值 1，返回 512B 守恒，两条返回通道及 ROI 快照扣除通过。
- 正常 O3/MMU/后端入口的 8 条架构指令小核通过。4 条 PIM 分别使用独立 PC/累加器，计算峰值 4，93 个周期同时计算。该容量门控只对 PIM 启用 L1 命中以隔离翻译等待，CPU ITLB 保持正常路径，实际 DTLB/STLB MSHR 8/16。
- 既有 bounded19、layout11、核心72、AMX9、宽 trace15、Oracle8 项回归均通过。全部属于功能验收，未计为模型性能结果。

Linux 验收在用户明确批准源码上传后，于专属 /dev/shm/pim-four-compute-full64-20261116-side-01a1e3e8 运行。构建固定单核，地址空间上限 2GiB，禁止 core，临时文件置于本作业内存盘；最低主机可用内存 57,577,795,584 字节，超过 32GiB 保留线。65 个源码/配置小文件的归档为 242,247 字节，SHA256 为 7abc3b3b881587e1d231bb0cbb16880de6828ed17bece449369ee95f57be5c98。构建后 runner SHA256 为 a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85。新 pipeline 在本地测试时的文件 SHA256 为 a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3。

原始结果和短日志已取回 reports/pim-four-compute-full64-20261116，validation.json 保存逐项退出码、耗时、构建和小核输出。验收使用固定 Stage534 ChampSim 核心及已有依赖，构建入口核验 VirtualMemory 源码 SHA。

## 失败、修复与后续

本地 Cygwin 编译先后遇到沙箱对象权限、DLL 搜索路径、PowerShell 路径参数拆分及编译子进程失败。Zig 也未能启动 libc++ 子编译。改用项目原 Linux 服务器完成同一源码验收。首次默认 SSH 身份失败，项目专用身份通过。自动审批首次拒绝上传小型源码包，理由为目标接收本批源码的授权证据不足；用户在本侧对话明确回复“允许，继续验证”后，同一上传获准并完成。失败保留于本条记录和本地临时构建证据。

并行度与测量范围均已变化，新性能实验须以四路配置、全量输入、相同布局/预热和相同 Oracle 作用对象建立自身基线。原首层结果继续按旧定义归档。全量输入的实际采集、预热收敛对照和 64 层性能测量属于后续工作；本次新增正式模型实验 0 项，运行范围为配置、转换入口及功能验收。
