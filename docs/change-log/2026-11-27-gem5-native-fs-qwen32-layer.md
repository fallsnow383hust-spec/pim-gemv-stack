# 2026-11-27 gem5 原生 Linux FS 的 32B 完整首层

用户要求补齐原生 FS 整层及 L1 DTLB MSHR 压缩与末级 PTE 释放组合。之前原生 FS 的 975,764 周期来自单条 Q 投影，首层此前只有 SE 回放。

原生 guest 载入首层七块真实 BF16 矩阵，共 930 MiB，使用原始 55 个 prompt token 的首层 KV 和后续两个 token。首层的 CPU 运算直接在 x86 O3 上执行，七次投影使用 PIM GEMV。第一个 token 的首层预热，第二个 token 的首层计时，各应退休 476,160 条 PIM 指令。

四组采用同一原生 FS 二进制和输入，四级 4 KiB 页表，ITLB/DTLB/STLB MSHR 8/8/16，4 个活动 walk，共享真实 PTE 计时路径。PIM 本地读取操作数。单核，每路上限 2 GiB 且无 swap，主机保留 32 GiB。

独立宿主参考已通过两个 token 的 10,240 个输出。四组正式结果以原生执行的数值、配置和机制计数联合验收。旧 SE 首层、旧 FS 单投影、ChampSim 完整 token 使用各自分母。

正式对照已启动，等待验收。
