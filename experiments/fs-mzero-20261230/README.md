# Mixtral 首行 L2 与条带过滤的两因素诊断

仓库根目录使用 Python 3.11 或更新版本进行只读复核。

```sh
python3 -B experiments/fs-mzero-20261230/verify.py evidence/20261230/fs-mzero
```

脚本核对归档的运行脚本、修改后的源文件摘要、二进制版本、三组小样本、同一存档、测量起止标记、磁盘计数和完整层第一个 stats dump。重新生成两份 CSV 并与发布版本逐字节比较。逐事件的配对在服务器上完成。归档提供汇总与计数交叉检查，不含模型、存档或含地址的原始事件。

## 代码和操作顺序

- 父版本见同仓库 [NPP 实验](../fs-sw-20261230/npp/)。在独立运行目录中以 experiments/ 存放此处各脚本。build.py 依赖固定的原生 gem5 构建树、父 NPP 源码、对象文件及原链接命令，按 sources.json 校验并应用 measurement.patch，重新编译 Walker，对未改动的对象复用父构建。不是独立的 gem5 发行包。
- labels.py 从上一轮同一存档的退休矩阵序列提取 ROI 起点、地址空间、每列首个 VPN 和条带范围。仅提取用于诊断的标签，不改变输入和映射。该表不参与预测训练。
- dispatch.py gate 串行做三个 key 小样本。通过后 dispatch.py batch 复查回执并串行恢复三次 moe 存档。run.py 实施限制与验收，boot.py 和 fs_leaf_handoff_probe.py 提供运行配置。MZERO_ARM 低位控制首行末级 L2 理想命中，次低位控制条带过滤。编号 1、2、3 对应仅首行、仅过滤和同时开启。对照来自上轮 moe-npp，未重跑。
- analyze_sw.py 读取首段 ROI 和在途差额。verify_events.py 检查候选、分配和预取生命周期。audit.py 检查每个首行末级发射和返回、过滤位置及入队记录。baseline.py 只读旧版事件，按最近一次 DP 训练对应的源指令恢复条带，并按分配槽位与世代连接启动、完成和首次消费。下一条带按退休次序认定，跨矩阵时也使用执行次序。
- stats.zip 中的 baseline.json 保存未过滤对照的来源细分，moe-m*/result.json 中的 audit 保存各组归因，m0_leaf_hist 按实际发射至返回的整周期分桶。stats 的 bp_ideal 是理想末级读次数，bp_consumed 在本实验中专用于过滤，spp_* 为共享的预取统计名。本轮启用 DP 和 NPP，未启用 SPP。
- stripe.csv 中 outside_raw 是去重前的越界输出，suppressed 是重复检查后拦下的尝试，可重复涉及同一个 VPN。nextzero 是下一条带首个页的跨界 DP，out 是其余越界 DP，in 包括未被限定的非矩阵 DP，npp 为独立页尾源。blocked_pim1 到 blocked_pim4 按触发预测的指令编号统计。started 计分配，hit 计填入后首次及时消费，late 计需求追上。未消费、取消等情况不计作及时命中。
