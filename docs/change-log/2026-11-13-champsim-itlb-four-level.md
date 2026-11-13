# 2026-11-13：ChampSim 四级页表，取指和数据共享 STLB

用户要求后续实验计入 ITLB 对 STLB 的影响，统一采用四级页表。11 月 11 日的 32B neighborhood 正式配对本来就是四级，但取指没有向该研究 MMU 提交请求。五级历史配置及所有已存结果均保留。

- 输入与版本：以 11 月 11 日 neighborhood 冻结源码和四级 8/16 数据侧 cfg 为底，新增 [源码覆盖层与门控](../../experiments/champsim-itlb-4level-20261113/README.md)；[新 cfg](../../configs/champsim_mmu_4level_itlb_8_16.cfg) SHA256 为 `807a87d6aaebef9023ff7bc0baf3621926a5fea0ab150d52b5fd785a07c5da97`。构建时固定页表级数，并检查原生 VirtualMemory 源码哈希。
- 修改：O3 真实取指总线请求经独立 ITLB，等待翻译回调后才向前端返回。ITLB 128 项/8 路/1 周期、1 查询/周期、4 项 MSHR；数据侧仍有 8 项 MSHR。下游共用一个 STLB 查询端口、16 项 STLB MSHR、4 项 PTW pending 和 4 个 walker，1 walk/周期。同一 ASID、同一 4 KiB 页的同时 miss 可共用一次下游翻译，各自完成；仅统计未命中并不能证明竞争拖慢了程序。
- 物理布局：在保留原数据页映射的基础上补代码页；I/D 使用相同翻译和计时 PTE 读取路径。PIM 操作数在内存侧使用，未新增主机搬运。不对阵列/bank 内部操作数供给逐拍建模。已翻译的取指字节仍按理想供给；不宣称建模 I-cache 的指令行流量、NX 或 OS 页表修改。
- 门控范围：四级冷遍历、共享端口、同页合并、ASID 分离、逐等待者故障和背压，以及六条指令的 O3 取指/数据端到端对照。Windows 本地可编译独立 MMU 门控，应用控制阻止运行。实验服务器根卷可用约 29 GiB，低于 32 GiB 保留线。为小门控准备单独 Linux 验证；执行结果以保留的验收记录为准。
- 正式结果：本次未启动 32B 正式批次，也没有新加速比。旧 1.008912× 仍只代表旧四级数据侧配对。后续 baseline 和机制必须匹配取指模式、物理布局、四级页表、窗口、版本及资源，再计算加速比。

Linux 实际验收（小样本）：[首次运行](https://github.com/fallsnow383hust-spec/pim-gemv-stack/actions/runs/43429408926)通过 6 项新增 MMU 用例、83 项原 MMU 回归和 11 项原 neighborhood 回归，完整 runner 编译因托管机缺少 `lzma.h` 中断。安装开发头文件后，[第二次运行](https://github.com/fallsnow383hust-spec/pim-gemv-stack/actions/runs/43430065757)重新构建并通过真实 O3、布局和取指端到端门控。6 条 CPU 指令收到 6 个取指翻译返回；5 次 ITLB miss 发起 3 次取指侧 walk。相同的 CPU load（PA 1064977）在旧取指路径需 walk，开启 ITLB 后命中此前取指回填的 STLB。这个六指令案例没有跨侧在途合并；该行为由独立的同页同时 miss 用例验证。

[最终 Linux 门控](https://github.com/fallsnow383hust-spec/pim-gemv-stack/actions/runs/43430271603)在提交 `23a069816669943b1e533a2d6e7f7038e63a6944` 全部通过。完整二进制 SHA256 为 `f6c4538b5f36484f5035e8860b8fd4a592646f4cbdc14621e61a9144453326e7`。用[配套流水线配置](../../configs/champsim_pipeline_4level_itlb.json)额外检验一条 CPU 寄存器生产指令及一条真实经 O3 退休的合成 PIM GEMV 指令；测量窗只有后者。其指令页在 ITLB miss 后发起 1 次遍历，2 个矩阵页和 1 个向量页均完成地址翻译，归属矩阵的计时 PTE 事务为 2，主机数据通道操作数读取为 0。保留[步骤、计数与验收回执](../../reports/champsim-itlb-4level-20261113/linux-gates.json)。这证明新路径已接通，不能从合成计数外推 32B 加速比。
