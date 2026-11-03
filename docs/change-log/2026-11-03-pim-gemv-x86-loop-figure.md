# PIM GEMV 内循环的 x86-64 汇编与地址示意图

按用户提供的示例，将两条静态指令的汇编代码与三个连续迭代的地址排在同一张图上。产出可编辑的 SVG 和 2720 × 1968 的 PNG。图采用 Intel 汇编语法，选取当前冻结的 `stage513-decode` 中 `pim_native_gemv` 的前两个槽，省略槽检查、有效宽度计算与其他槽。[SVG](../../reports/pim-gemv-x86-loop-figure/gemv-pim-loop.svg) · [PNG](../../reports/pim-gemv-x86-loop-figure/gemv-pim-loop.png)

用 `nm -n` 和 `objdump -d -M intel` 核对服务器已验收的采样程序（SHA256 `a120c9b22f096770f1e1814b47faff17eb1e55d1bf6708e954ad5a0915c7adb1`），两个 ELF 指令位置分别为 `0x72b7b3` 和 `0x72b7e2`。对应的编码分别为 `0f 1f 84 00 50 49 4d 00` 与 `0f 1f 84 00 50 49 4d 01`。这两条 8 字节 NOP 供 Pin 识别为 PIM tile 操作，矩阵和向量地址分别取自 `r8` 和 `r9`。[汇编源码](../../reports/trace-method-audit-20261017/source/gemv.S) · [内核约定](../../examples/pim_gemv_contract_check/README.md)

首个完整输出组中，令 A、x 为字节基址，i 为归约行号。槽 0 的矩阵块从 A + 2i 开始，槽 1 从 A + 2i + 64 × ldm 开始，两者使用同一个 x + 2i。图中的 i 为 0、32、64。取 ldm = 5120，两槽的首址相差 327,680 字节，每个槽跨相邻两轮前进 64 字节。图展示地址关系与程序顺序，未使用实测访存延迟或采样结论。

渲染后检查了全部 51 个文字元素的边界及相互重叠，并复核 PNG 的色带、箭头与中文显示。PNG 的 SHA256 为 `055b7db178a62fc50fa772f26e95039636d5b134884395c0040115e6f75f5a90`。
