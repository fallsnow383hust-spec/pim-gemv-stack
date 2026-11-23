# ChampSim 四级共享 PTW 与有界 PTW MSHR

用户指定参考 iTP+xPTP Artifact 的共享 PTW，把一个 PTW 引擎、四个活动 walk 与 PTW MSHR 容量放入同一更新。选择用户允许的 4 项 PTW MSHR。源码基于本项目 `afdd29fea6241a8b56e1186bd21d65796332b44a`，参照 iTP 公布版本 `00591b110795e4c039f4bbe3022c9aef878779cb` 的 PTE 步进、按 walk 登记和同一物理行的返回方式。该参考实现配置了 5 项 PTW MSHR，新读追加到 PTW MSHR 的代码路径未检查该值。本项目在发出首笔读或合并之前检查空位。[参考源码](https://github.com/dchasap/itp_asplos25_AE/blob/00591b110795e4c039f4bbe3022c9aef878779cb/ChampSim/src/ptw.cc#L103-L151)

## 配置与执行

当前四级基线配置在 [选择表](../../configs/champsim_mmu_baseline_current.json) 和 [实际 cfg](../../configs/champsim_mmu_4level_shared_ptw_8_16.cfg)。与 11 月 18 日七窗 8/16 基线 cfg 逐键比对，将 `walkers` 的旧上下文计数替换为单引擎设置，并新增两个 PTW 参数。ITLB/DTLB/STLB MSHR 为 4/8/16，pending 4，4 KiB 页，PWC、端口和共享缓存/DRAM 参数沿用配对参考。walk 启动、PTE 发起机会和 walk 回填各为 1 项每周期，`memory_slots 0` 由原计时缓存和 DRAM 提供读请求背压。

1. STLB miss 预留 STLB MSHR 后进入待启动队列。一个 PTW 调度器从队列中启动最多四个活动 walk，并在活动请求之间调度下一笔 PTE 读。
2. 当首笔 PTE 读获下游接受或加入在途行时，该 walk 占用一项 PTW MSHR。共享表通过操作编号引用原来的 VA、页表级数和页表页地址。已占条目的 walk 推进下一级时复用原项，容量满时仍可推进。合并到同一 PTE 行的不同 walk 各登记一项，物理读合用。
3. 基线在翻译完成回填后归还上下文与 PTW MSHR。末级提前释放模式在自然命中最深 PWC 且读被接收或合并时归还两个 PTW 资源。原 STLB MSHR 和行回包关联继续等待完成。下游拒绝首读时保留活动上下文，等待重试后才登记 PTW MSHR。

输出的 `mmu_resources` 记录引擎数、并发限制和 PTW MSHR 容量。`peak_walkers` 仍按活动上下文计数，并独立输出 PTW MSHR 峰值、满表导致的阻塞周期和回收后占用。旧 cfg 省略新增字段时保持原路径。完整 64 层的旧 cfg、七窗分母和原始结果继续按各自版本归档。新架构的正式比较使用自己的配对基线。[共享 PTW 源码](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc) · [历史正式结果](2026-11-23-mmu-results.md)

## 功能验收与短 trace

Linux 构建及 MMU / O3 自检通过，日志共 236 行 PASS。定向夹具验证单引擎下 4 个活动 walk 和 4 项 PTW MSHR 等待 3 条物理行。把测试表设为 2 项后，第三个 walk 会等待，即便请求可合到同一行。上层读返回后，下一层读被拒绝时仍保留已分配的条目。早释放夹具观察到 6 项 STLB 等待 5 条在途行，PTW 已回收全部 MSHR，乱序返回后完成 6 次正确翻译并排空。[定向测试](../../experiments/champsim-itlb-4level-20261113/tests/shared_ptw_test.cc)

同一短 trace 预热 512 条、测量 15,872 条。原二进制与新二进制加载旧 cfg 时四模式的统计逐字段相同。新二进制加载共享 PTW cfg 后，除新增的资源与统计字段外，四模式逐字段相同。峰值覆盖预热和测量。

| 模式 | 测量周期 | 活动 walk 峰值 | PTW MSHR 峰值 | 在途 PTE 行峰值 |
| --- | ---: | ---: | ---: | ---: |
| 基线 | 33,493 | 4 | 4 | 3 |
| 仅末级释放 | 32,402 | 4 | 4 | 4 |
| 仅 L1 压缩 | 33,424 | 4 | 4 | 3 |
| 压缩加末级释放 | 31,499 | 4 | 4 | 7 |

首轮兼容性短测报告 `incomplete config`。新增字段被加入必填表，使历史 cfg 被拒绝。将它们归入兼容的可选键集合，并在启用共享 PTW 时成对验证。独立目录的复测通过。短测流水线文件与冻结原版经换行归一后逐字节相同。新二进制 SHA-256 为 `b2d8c34f8401c2d648779bbce7c8eb0860591d28a2b1fb03209a7805ee843f23`，cfg SHA-256 为 `93599f3de0055eac87f8297b061eb331aafd13a39782ee0145c9a7efcc93ebf9`。原二进制、源码、输入、首轮失败摘要和复测统计见 [验收回执](../../reports/champsim-shared-ptw-20261123/qualification.json)。本次验收范围为功能测试和短 trace，新正式 32B 性能项为 0。
