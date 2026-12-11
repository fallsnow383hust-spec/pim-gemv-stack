# gem5 原生 FS 的 32B 经典 TLB 预取基线摸底

2026-12-11。用户将重点转向 SBFP、阻塞 PTW 的 Distance/Stride，以及末级释放叠加经典预取。固定 Qwen2.5-32B 首层、单核 Linux/O3、四级 4 KiB、ITLB/DTLB/STLB MSHR 8/8/16、PWQ 4、关闭 L1 压缩。沿用同一份完整首层、两个 token 的输入，第一个 token 预热，第二个计时。

## 已有正式数据

核对历史原生 FS 结果、源分支、服务器实验目录和用户服务名。未找到满足当前合同的 SBFP、Distance 或组合正式结果。已有 ChampSim ATP/SBFP 夹具及 SE/O3 Stride 压缩不能代替。本轮未修改正式 gem5 源码、输入、布局、Oracle、测量窗或正式基线，未派发三组正式作业。

| 32B 原生 FS 组 | 整层周期 | 相对 B0 周期下降 | 等空 PWQ 槽周期 |
| --- | ---: | ---: | ---: |
| 原生 B0 | 21,390,402 | 0 | 1,860,826 |
| 仅末级释放 P0 | 20,767,604 | 2.91158% | 9,422 |
| L1 压缩加末级释放 X0 | 19,827,362 | 7.30720% | 16,301 |

B0 计时区间为 10,695,201,000 tick。原 runner 按 `simTicks` 匹配计时区间，选择第一份统计，排除计入读回参考结果的第二份 dump。B0 的 `leaf_wait_cycles_in_pwq=9,565,460`，`pwq_occupied_cycles=10,170,732`，二者相除为 **94.0489%**。分子从末级读被端口接受起累加至相应响应被 walker FIFO 接受，分母为每周期累加的活动 PWQ 槽位数。P0 将分子降至 0，末级等待从 PWQ 移到 STLB MSHR。测量窗的 B0 和 P0 的 STLB MSHR 满占用均为 0；占槽使其他请求等待与 STLB 本身满占用是不同的计数。已有数据支持 PWQ 压力，未测出 Distance 预取引入的增量。

原正式 gem5 ELF SHA256 为 `9860edba2e641b8b4230e6d7b424ad740766e5692b8f8cdc0e75f6b37e70a0a5`，计时文件所在实现链起点为 `a50fa379e83a40ea287f4abff8a00794d20a80ac`，核对了原生 FS 源分支 `f0221d5de458f0e9b1ec09695707da8f0d51194c`。统计摘录 SHA256 为 `75c92735303d059dd28ef92c7e1ee508bbd1caf62c8b3629346eefdc76e2df71`。[正式验收](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/fe7738ab79d35ce6e14b4d189c290523afb7db92/docs/change-log/2026-11-27-native-fs-qwen32-layer.md) · [Walker 原始计数摘录](../../evidence/20261211/fs-classic-tlb-prefetch/historical-fs-counters.json)

## 本轮实跑的布局枚举

核对 Linux guest 的列字节步长 `2 * reduction`、访存跨度 64 B、32 列 tile、原 manifest 七块矩阵页内偏移 1984 B。归档只记录页内偏移，枚举八种首 VPN 模 8 相位。对于每条 `m > 0` 的 PIM 指令，统计去重后的矩阵 VPN 以及它们占用的不同 PTE 行。以每行选一个需求页为几何假设，其余为该指令的同行 peer。不同指令之间重复出现的页保留计数。排除向量和 CPU 请求。

| 范围 | PIM 矩阵页请求计数 | 同行 peer 占比 |
| --- | ---: | ---: |
| 除 FFN down 的六个投影 | 10,745,856 | 65.63%–68.14% |
| FFN down | 4,418,560 | 0% |
| 完整首层 | 15,164,416 | 46.50%–48.29% |

FFN down 的相邻列相隔 55,296 B，超过一条叶 PTE 行覆盖的 32 KiB。同指令同行机会为 0，跨指令同页或同行复用仍可能发生。六个投影包括 attention Q/K/V/O、FFN gate/up。此计数的分母是矩阵页请求，包含会命中 TLB 的重复访问。它没有模拟 FDT、填充延迟、驱逐、合并或前序指令预取，不能转换成实际 STLB miss 降幅或端到端时间。

本轮使用 Node.js v24.22.3 完成枚举，473,888 条 `m>0` PIM 指令。历史的 476,160 条另含 2,272 条 `m=0`；原实测 15,713,280 次翻译另含 `m=0` 及向量。枚举 JSON SHA256 为 `7cdab4a2e16e9eb7ff95873f0103558200f3765eaf0a9a7d8c33eb8e7ce90099`。[可复算代码](../../experiments/fs-classic-tlb-prefetch-20261211/sbfp-line-geometry.mjs) · [逐投影结果](../../evidence/20261211/fs-classic-tlb-prefetch/sbfp-line-geometry.json)

## 待测的三组

| 对照 | 预取候选与填充 | Walk 路径与主指标 |
| --- | --- | --- |
| SBFP | 用论文的 FDT 与 Sampler 选择同一 64 B 叶 PTE 行中的邻居，按本次要求放入实际 L2 STLB | 同行不发新 PTE 读、不申请 PWQ。测 `m>0` 需求 STLB miss、投影拆分、真正的预取命中、晚到合并、驱逐和端到端周期 |
| Distance | 采用论文的 DP，连续 STLB miss 的带符号 VPN 距离作表索引，命中最多发两个目标；结果直接入 STLB | 正常计时 walk，占用原生 4 个 PWQ 槽直至叶返回。实测需求在有预取占槽且 PWQ 满时的分配阻塞，报告预取最终使用率和 PTE 流量 |
| SBFP + Distance + Leaf Handoff | 相同两个预测器、容量与直接填充策略 | 成功接受末级读后释放 PWQ，由 STLB MSHR 接收响应。对比 B0、仅末级释放和同配置的 SBFP + Distance，区分预测预取和末级释放的增量 |

原版 SBFP 的 Sampler 有 64 项，FDT 有 14 个 10 位计数器，阈值 100。正式论文将预测项存入独立 PQ，STLB miss 后命中 PQ 才晋升。若给论文正文报告原版对照，应保留 PQ，并以「避免需求 walk」计数；直接填 STLB 的实验命名为「SBFP 预测器 + STLB 直填」。DP 本轮选为主要主动预取器，PC stride 留作单独对照时应另报。 [ISCA 2021 论文，§II、§IV](https://www.cslab.ece.ntua.gr/~vkarakos/papers/isca21_agile_tlb_prefetching.pdf)

当前原生 walker 的计时包只返回请求的 8 B。实现 SBFP 前要让 walker 从同一次 cache fill 获得实际 64 B 叶行。不得用功能读补齐另外 56 B，也不能把被拒收的包计为响应或释放槽。直接填充要沿用地址空间、代际与失效判定，继承上级权限，处理未置 A/D 位和页错误，避免旁路完成真实需求。主动预取和需求走同一 PWQ 及发送仲裁，并记需求接管；保持总容量和发起带宽。

用 guest 的 reduction 循环位置给矩阵翻译附上 `m>0` 标签，不使用虚拟页编号或静态 PIM 指令 PC 猜测。按一次需求 STLB 查找计数，细分命中、首次未命中、未命中合并，另报直接填充命中。用同一新二进制、guest 和窗口生成四组或以上的配对分母。进入正式整层前用原生 Linux 小样本过数值、权限、跨页、重映射、重复候选、关闭开关和排空。资源沿用构建两核、8 GiB 上限无 swap，模拟单核、2 GiB 无 swap，主机保留 32 GiB 内存和磁盘。Strip-PTE 的小样本处置另有记录，未纳入经典预取结果。
