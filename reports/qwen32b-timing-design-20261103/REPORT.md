# 抽象 PIM 的 32B GEMV 输入：只验执行轨迹

时序模型需要知道哪条指令在什么时候依赖哪项输入、去哪里读写、访问多宽。它不消费点积的数值或最后一个 token 的分数。新配置 `timing-input-v1` 因而取消独立运行 CPU 参考、导出 logits 和逐项比对的前置条件。旧轮仍按旧规则结案。

## 本次实际跑了什么

读取两份原已验收的 32B 小文件（固定输入及执行配置的 workload、按阶段和形状统计的 routing），与固定 revision 的输入约定核对。两次解码各 449 次 GEMV。对其中的五种不同矩阵形状，各选一整次 GEMV，按 x86 内循环的顺序枚举所有 32×32 块；校验槽号、矩阵/向量字节偏移和唯一覆盖。此检查不读矩阵或向量内容。

| 归约长度 M | 输出列 K | 本次实际检查的块 |
| ---: | ---: | ---: |
| 5,120 | 1,024 | 5,120 |
| 5,120 | 5,120 | 25,600 |
| 5,120 | 27,648 | 138,240 |
| 27,648 | 5,120 | 138,240 |
| 5,120 | 152,064 | 760,320 |
| **合计** | | **1,067,520** |

独立用源码解释器走过原 `gemv.S` 的控制流、地址寄存器和输出存储，PIM 标记只记地址，不执行乘加。64×64、96×160、32×256 三例共 27 条标记的槽号及偏移逐项一致，覆盖最后一组槽未满以及跨组的情况。[五种形状与摘要](shape-exercise.json) · [汇编核对回执](assembly-check.json)

按调用次数推得，真实采样时两个 token 应合计 62,469,120 条 PIM 操作，冻结窗口并集应有 13,424,640 条（含跨 token 预热），另有 132 个控制帧。这些是将来要核对的数量；本次没有把推导偏移当成实际虚拟地址，没有产生 CPU 动态指令流、TLB 命中率、周期或加速比。上轮实际收到 0 帧，仍为失败；小模型已通过的筛选保持与未通过的严格数值测试仍保留。

## 混合轨迹怎样验收

新的[采集参数](capture-plan.json)复用原 BF16 模型、Pin 和解码程序、固定的 55+1+1 输入、CPU 2 和 1/11/32/53/64 层及首尾窗口。命令不带输出 logits 的选项。真实宿主执行仍可计算后续控制流需要的值；不会用零替换真实分支或捏造访存。模型 revision、GGUF、采集程序和 Pin 工具摘要见[变更记录](../../docs/change-log/2026-11-03-qwen32b-abstract-timing-input.md)和采集参数。

新的独立审计只接受同一轮成功退出、完整 selected 传输和与服务器摘要一致的 workload、routing、markers、inventory、launch 与退出回执。采样版 routing 的来源是 Pin 边界标记；不能拿 CPU 参考版 routing 冒充。审计核对压缩块 SHA、解压 CRC/EOF、明文 SHA、连续窗口、控制帧、调用形状和顺序、每个调用的 tile 顺序与地址、ZMM 依赖、CPU 分支及读写字段，以及全局矩阵/向量清单。输入验收独立于数值测试，不能用于宣称完整 CPU 全流已独立比对。

本轮改动未启动新服务器任务。上轮接收器因 Windows 可用物理内存低于 8 GiB 退出，不是数值对照导致。新接收器保留同一下限，并在守卫触发时保存当次可用内存字节数。下一次真实采样仍需新的单次名额、独立目录、经验证的服务/接收器身份与握手；不得重启旧轮。未更改硬件、页表、地址映射或性能基线。

本地复现（从仓库根运行，均不启动服务器）：

```text
python experiments/qwen32b-capture/timing_input.py --exercise
python experiments/qwen32b-capture/timing_input.py --tile 5120 5120 4
python experiments/qwen32b-capture/check_timing_assembly.py
python experiments/qwen32b-capture/test_timing_input.py -v
python experiments/qwen32b-capture/timing_profile.py plan
```

汇编核对另需本地的历史汇编和源码解释器，版本摘要已随回执记录。需要真实采样时，新目录使用本次的 `reference_round2.py`、`timing_profile.py`、`timing_input.py`、`stream_bridge.py` 及原保护依赖；本地入口是 `timing_profile.py receive` 和 `audit`。新目录若无对应授权不能启动；保留系统服务 cgroup、原 20:23 截止与独占 once。只收集这轮资料，`capture-evidence-sha.json` 用 `run` 和按相对路径索引的远端 `sha256` 关联六份小文件。完整传输前不开始审计。
