# 2026-11-17　四路 PIM 的 32B 地址翻译 Oracle 并行实验

用户要求在四路 PIM 采样基线上正式运行 Oracle，并用多个主机核同时执行独立窗口。此前四路正式批次测量基线和不同预热长度，11 月 16 日的两项 Oracle 使用另一版计算配置。本次以四路一层预热的七个已验收窗口逐项配对，采用第二个 decode token 的入口、第 1/11/32/53/64 层及输出头，共 4 × 7 = 28 项。测量段与预热段都使用各自的处理配置。[七窗分母、哈希和采样权重](../../reports/pim-four-compute-full64-20261116/strata/reserve-16gib-20261117/warm1-results.json) · [历史 Oracle 配置](2026-11-16-champsim-tlb-oracles.md)

| 处理 | DTLB／STLB MSHR | 修改的翻译路径 |
|---|---|---|
| 仅 PIM 的 L1 DTLB 命中 | 8／16 | PIM 矩阵和向量需求经过正常端口、标签查找和 L1 延迟，有效映射在 L1 完成。CPU 取指和数据按真实标签命中或缺失。 |
| 仅末级等待释放 | 8／16 | 自然最深 PWC 命中且末级读取被接受或合并时释放 walker，由原有后续逻辑完成 PTE 读取、检查和回填。 |
| 仅 MSHR 容量放开 | 1,088／1,088 | DTLB、共享 STLB 的未完成请求条目扩至翻译入口上限，验收要求两级容量阻塞周期均为零。 |
| MSHR 容量放开加末级释放 | 1,088／1,088 | 同时启用上述两项，用相同窗口的单项结果拆分贡献。 |

全部采用四级 4 KiB、ITLB MSHR 4、4 项 PTW pending、4 个 walker、每周期最多发起 1 个 walk。CPU 取指与 CPU 数据均正常翻译，共享资源扩容和释放可以影响两者的等待时间。模拟器源版本 `5ed34257cbeda4c08596b879fcecbef221284a14`，同一二进制 SHA256 为 `a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85`，四路流水线原配置为 `a43e61b81a4e0e7511508e225959644a84d236dcaccc9fe2670dce1491018af3`，基础 MMU 配置为 `e735ed60986786bd5f84ac43433960ed7fd2dcda777df72f96891ce604f164a0`。各处理实际配置的 SHA256 随作业保存。[Oracle 生成与验收](../../experiments/pim-four-compute-full64-20261116/oracle_worker.py) · [窗口和输入来源](../../reports/pim-four-compute-full64-20261116/strata-contract.json)

## 多核执行与证据

原基线服务在 CPU 6 上继续。两个新增的单核用户服务分别固定在 CPU 4 和 8，三者是不同的物理核。每个作业的 cgroup 内存上限为 20 GiB，禁用作业 swap。主机可用内存达到 33 GiB 才允许新窗口入场，运行中低于 16 GiB 则留存本次尝试并重新排队。两个 Oracle 通过文件锁协调布局初始化，留出新窗口的瞬时分配空间。两份模拟器独立读取同一冻结输入，回执和输出写入各自的尝试目录。输入生成器增加了分开指定源目录与回执目录的选项，原基线入口沿用原路径。[输入生成器](../../experiments/pim-four-compute-full64-20261116/strata_feed.py)

11:23:45 核对到三个实际模拟器。11:25:44 同样三个进程仍在各自物理核上，两个 Oracle 模拟器的 CPU ticks 分别从 8,853、2,639 增至 20,432、14,307。两条 Oracle 通道在建立物理布局时的作业内存峰值均约 14.78 GiB，随后各约 2.15 GiB，作业 swap 均为零。Oracle 模拟器使用服务器现有的 jemalloc 及时归还初始化临时内存，模型二进制和模拟计时参数与基线相同。[首次三进程现场](../../reports/pim-four-compute-oracles-20261117/parallel-start.json) · [第二次运行现场](../../reports/pim-four-compute-oracles-20261117/parallel-running.json)

## 功能验收与正式结果口径

每条通道都先对同一短 trace 跑未开启 Oracle 的原分配器和新分配器。两者最终输出的 SHA256 完全相同，均为 33,493 个模拟周期。该短样本预热 512 条、测量 15,872 条指令。四种开关均通过功能验收。PIM L1 命中测得 30,942 周期，单独扩容 33,383 周期，单独释放 32,402 周期，扩容加释放 31,691 周期。短样本用于核实开关、CPU 普通查找、叶读释放和 MSHR 条目配置。[核 4 验收](../../reports/pim-four-compute-oracles-20261117/pilots/lane-a.json) · [核 8 验收](../../reports/pim-four-compute-oracles-20261117/pilots/lane-b.json)

正式配对要求实际提交给模拟器的流摘要与对应基线相同、物理布局相同、测量指令和 PIM 数量相同、数据及翻译请求响应守恒、所有队列最终排空。验收通过后按 `基线周期 / Oracle 周期` 算单窗加速比。某一处理的七窗齐全后才计算加权 token 估计，采用基线加权总周期除以处理后的加权总周期。[按匹配分母汇总的脚本](../../experiments/pim-four-compute-full64-20261116/summarize_oracles.py)

并行启动期间，原基线第 11 层的四层预热于 11:20:52 正式通过，测量 18,472,205 周期、243,756 次 walk，包含 476,160 条 PIM 指令。对照同层一层预热的 18,460,493 周期，周期增加约 0.0634%。原始输出 SHA256 为 `d68ee0f9de1d29b80a3c60a4a717f5a1720d73cb09140abf372db4534e85658f`，已本地复核。[第 11 层四层预热回执](../../reports/pim-four-compute-full64-20261116/strata/layer-011-warm4/campaign-receipt.json)
