# Qwen2.5-32B 取消独立在途 PTE 行上限的配对重测

用户要求把 PTE 行的接收能力交给计时缓存和内存，并在相同的新设置下重测基线与各项 Oracle。采用曾产生 1.041290× 的七个原生 decode 窗口。比较分母取本批重新执行的 8/16 基线。

## 本批修改与资源

项目 MMU 的 `memory_slots 0` 表示关闭独立的在途 PTE 行数门限；正整数仍指定有限行数。计时路径保留 64 B 物理行查重、每个消费者的操作编号和 PTE 字节地址、缓存拒绝后的重试、按返回行唤醒以及逐翻译完成。每周期至多启动一个 walk、发起一次 PTE 读和回填一次。自然命中最深 PWC 的末级读在下游接收或加入已在途的行后可释放 walker，继续占用原有 STLB MSHR，直到响应到达。释放策略作用于所有符合条件的翻译来源。[MMU 发起和返回](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc) · [运行时配置](../../reports/champsim-pte-downstream-20261118/configs)

PTE 与 CPU 数据共享 L1D、L2、LLC 和两通道 64 GiB DRAM。三级缓存分别有 16、32、64 个 MSHR，DRAM 配置的读、写队列分别为 64。CPU 取指走独立 ITLB 并共享 STLB/PTW。PIM 在内存侧计算，模型单独计时其翻译以及 PTE 读取。软件登记表可增长；硬件实现所需的返回跟踪面积、查重端口及附加查找拍数尚未建模。[四路 PIM 和缓存/DRAM 配置](../../configs/champsim_pipeline_4level_itlb_4compute.json)

## 输入与对照

冻结父版本 `2ba3096ba1f2fc13ec3ca77c122e66c4c24c54e2`，原模拟器 SHA256 为 `a78fb833b1c38d9a00b7acac9e2f43eac240022ce662a6913bcf7cd668543c85`，本批为 `87bcec374856856d39ee6c1cf42c676d5bc97c8c79a4b48b2cbaefd3a96cacda`。固定同一原生 trace、四级页表、4 KiB 页、四个独立计算组、ITLB MSHR 4 项和原物理布局。测量第 1、11、32、53、64 层、输出头/收尾、入口；各窗按原 `warm1` 指令边界从前一层预热。按所列顺序的权重分别为 1、20、21、21、1、1、1。首层预热 19,027,196 条，正式测量 8,094,371 条。七窗所得整 token 周期是分层加权估计。[原输入与边界](2026-11-16-pim-four-compute-strata.md) · [逐窗冻结输入摘要](../../experiments/champsim-ptw-capacity-20261117/controls32.json)

| 每窗重新执行的配置 | DTLB/STLB MSHR | walker / pending | 末级释放 |
| --- | --- | --- | --- |
| 基线 | 8/16 | 4/4 | 关 |
| 仅放宽 MSHR | 1088/1088 | 4/4 | 关 |
| 仅释放末级等待 | 8/16 | 4/4 | 开 |
| MSHR 加末级释放 | 1088/1088 | 4/4 | 开 |
| 仅 PIM 数据在 L1 TLB 命中 | 8/16 | 4/4 | 关 |
| 组合 Oracle 再扩 walker | 1088/1088 | 1088/4 | 开 |
| 组合 Oracle 再扩 walker 与 pending | 1088/1088 | 1088/1088 | 开 |

共 49 次独立运行。每个窗口以本批同输入的基线周期除以本批 Oracle 周期；七窗统计使用加权周期之比。旧“扩大 walker、队列、PTE 行”与旧“扩大 walker、队列”在新定义下对应同一配置，计为一项。逐项验收核对输入摘要、物理布局、预热与测量指令、PIM 工作量、输出摘要、翻译与 PTE 收发守恒、级联资源排空、缓存背压及已放宽资源的阻塞计数。[配置与检查](../../experiments/champsim-pte-downstream-20261118/profiles.py) · [正式执行](../../experiments/champsim-pte-downstream-20261118/campaign.py) · [本地独立复核](../../experiments/champsim-pte-downstream-20261118/collect.py)

## 验收与启动

独立测试向七条 PTE 行提交八个 VPN。保留四行限制时峰值为 4 行，模拟下游端口没有拒绝请求；去限后由下游五行容量限制并发，产生 281 次拒绝。两次均接受七次读，乱序返回的八个翻译全部正确，最后占用为零。另有七种配置各四次短仿真，每次预热 512 条、测量 15,872 条。新版有限模式与原二进制的全部统计相同；新版去限模式与短 trace 上未触及 1,088 行上限的原二进制统计相同。28 次短仿真独立于正式七窗计数。[验收、原始统计与二进制指纹](../../reports/champsim-pte-downstream-20261118/build.json)

第一次编译加载通用 ChampSim 头文件，因缺少项目的 PIM 指令字段而失败。修正为按冻结清单验证每份头文件，再复用原二进制对应的其余 28 个目标文件。首次正式启动解析到早期输入回放器，在提交第一条 trace 记录前退出。保留失败回执后，核实并锁定原实验的回放器与 ROI 检查器指纹。13:34:07 在专用内存盘重新启动服务；已核验真实模拟器进程和 CPU 计时。最多三个独立物理核；每通道单核、20 GiB、禁用 swap，入场要求主机可用 33 GiB，运行低于 16 GiB 时保留中断证据并延后重试。[首次启动记录](../../reports/champsim-pte-downstream-20261118/startup-r1.json) · [本次启动](../../reports/champsim-pte-downstream-20261118/launch.json) · [进度检查点](../../reports/champsim-pte-downstream-20261118/checkpoint.json) · [正式结果](../../reports/champsim-pte-downstream-20261118/formal.json)

第 11、32 层的新基线分别于 13:47、13:49 通过完整 ROI 验收。两者分别为 18,460,493、18,449,871 周期，与同窗旧基线逐项相等，峰值均为四条在途 PTE 行。此时两项第 11 层的末级释放 Oracle 正在独立执行。结果接收程序按输入、配置、二进制和每份原始输出的 SHA256 复核；49 项齐全后生成加权表并同步至同一分支。[已验收窗口](../../reports/champsim-pte-downstream-20261118/formal.json) · [收尾与同步程序](../../experiments/champsim-pte-downstream-20261118/archive_completed.py)

## 第 11 层首批正式配对

截至 14:00:26，七窗共通过 5/49，包括第 1、11、32 层的新基线，以及第 11 层的两个 Oracle。第 1 层新基线为 18,570,262 周期。下表以第 11 层同一段正式 ROI 为单位；最右列峰值包含预热。三个新配置均为四个 walker、四项 pending。

| 第 11 层 | 原四行门限周期 | 本次重新实测周期 | 相对本次新基线 | 本次在途 PTE 行峰值 |
| --- | ---: | ---: | ---: | ---: |
| 8/16 基线 | 18,460,493 | 18,460,493 | 1.000000× | 4 |
| 8/16，仅释放末级等待 | 17,774,872 | 17,671,595 | 1.044642× | 8 |
| 1088/1088，MSHR 扩容＋末级释放 | 17,400,364 | 16,734,642 | 1.103130× | 83 |

各自与同配置旧四行结果配对，单取消行门限的加速分别为 1.000000×、1.005844×、1.039781×。在这个窗口，四个 walker 均按原方式等待时，真实并发最多四条行。释放末级可以让更多已经发出的行继续等待返回，扩容数据侧 MSHR 后重叠更大。其余窗口及整 token 加权结果按本批独立基线另行计算。[本次测量与指纹](../../reports/champsim-pte-downstream-20261118/formal.json) · [原四行对照](../../reports/pim-four-compute-oracles-20261117/formal/layer-011-warm1)

## 旧数字和官方实现

在旧七窗里，三步扩容相对旧“MSHR 扩容＋末级释放”合计 1.041290×。固定 1,088 个 walker 与 1,088 项 pending 后，单把 PTE 行从 4 放到 1,088，分子为 1,138,360,081 周期，分母为 1,098,469,025 周期，增量 1.036315×。旧第 1 层这一步使峰值从 4 条行升到 88 条，缓存入口拒绝由 0 次升至 8,893 次，平均 PTE 响应由 32.03 升至 55.42 周期。下游已有并发与带宽限制。新配置的性能需要本批配对结果。[旧正式结果与分母](2026-11-18-ptw-capacity-complete-and-full64.md)

项目四行门限位于本项目 MMU。所核对的官方 ChampSim 在每一级向下游通道提交读取，由通道决定是否接收；收到响应时按照物理块号推进已在途的匹配 walk。官方 gem5 x86 timing walker 以 walk 状态对象管理遍历，用端口 retry 和 SenderState 返回；经典缓存可在同一物理块对应的 MSHR 上登记兼容请求。二者在上述路径均未设置项目这种独立四条 PTE 行的门限。[ChampSim PTW](https://github.com/ChampSim/ChampSim/blob/51588e1d6f97875fe8de1a3621d28668bff83fcf/src/ptw.cc#L99-L222) · [gem5 x86 walker](https://github.com/gem5/gem5/blob/fed0e07e930fecf1e73dce94dd44e69a5bf70c46/src/arch/x86/pagetable_walker.cc#L70-L164) · [gem5 classic cache](https://github.com/gem5/gem5/blob/fed0e07e930fecf1e73dce94dd44e69a5bf70c46/src/mem/cache/base.cc#L368-L409)

## 49 项正式重测结果

49/49 次正式重测于 2026-11-18T17:36:48+0800 完成。新基线加权 1,214,811,427 周期；仅末级释放 1.045349×，两级数据 MSHR 扩容加末级释放 1.103513×。[正式配对结果](../../reports/champsim-pte-downstream-20261118/RESULTS.md)
