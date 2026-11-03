# 从两条 x86 标记到两个 GEMV 输出

用户希望看清汇编究竟算了什么。上一张图解释了两个静态 PC 的地址关系。本次新增一张可手算的图，把矩阵列、向量分段、ZMM 累加器和最终的掩码写回放在一起。[新图 PNG](../../reports/pim-gemv-x86-loop-figure/gemv-pim-loop-worked.png) · [可编辑 SVG](../../reports/pim-gemv-x86-loop-figure/gemv-pim-loop-worked.svg) · [上一张图和二进制核对记录](2026-11-03-pim-gemv-x86-loop-figure.md)

示例取列主序 BF16 矩阵，M = K = ldm = 64，使用两个槽。x 全为 1，第 0 列为 1 到 64，第 32 列全为 2，其余列为 0。图中保留 Intel 语法，槽 0 和槽 1 的标记分别对应冻结采样程序中的 0x72b7b3 和 0x72b7e2。NOP 由 Pin 识别，矩阵和向量地址分别来自 r8 和 r9。一个满 tile 为 32 个输出各计算一段 32 项点积。两轮结束后，vmovups 掩码写回 FP32 结果。

用项目已有的 [源码解释器](../../examples/pim_gemv_contract_check/asm_model.py) 读取 [gemv.S](../../reports/trace-method-audit-20261017/source/gemv.S) 并执行该例。返回码为 0，全部 64 个输出与期望相等。y[0] = 528 + 1552 = 2080，y[32] = 64 + 64 = 128。四次标记的（矩阵、向量）字节偏移依次为 (0, 0)、(4096, 0)、(64, 64)、(4160, 64)。这是运行源码解释器的教学用例，不能据此推断 32B 的数值误差或性能。

依据的汇编源码 SHA256 为 `e324dfe37356d975601e3e5d33e991dc5452ebb2f8fd2b30e22467cde6299fb4`。PNG 为 2480 × 2072，SHA256 为 `c1c538d5a2d0aa714943677eca2313e4625db3fcb00ebb9307d59eaf73ce063e`。渲染时检查了 43 个非空文字元素，均在画布内且无互相遮挡。
