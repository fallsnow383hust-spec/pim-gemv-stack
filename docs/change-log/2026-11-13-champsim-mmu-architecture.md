# 2026-11-13　ChampSim 官方与项目 MMU 微架构对照图

本次交付[可编辑 PowerPoint](../../reports/mmu-architecture-20261113/ChampSim-MMU.pptx)。用户希望按所给示意图的配色、直角模块和带编号箭头，比较两套地址翻译路径，并能从图中读出每个主要硬件条目保存的关键信息。

## 两套图的来源和读法

- 上游使用 ChampSim 提交 `cc508a563345eeceece3b3f8a36449ece3b83878`，展示仓库自带单核示例在五级页表下从 DTLB 经 STLB 到 PTW 的数据翻译路径。TLB、翻译 MSHR、PSCL 和 walker 在途记录的字段分别核对相应定义。[官方配置](https://github.com/ChampSim/ChampSim/blob/cc508a563345eeceece3b3f8a36449ece3b83878/champsim_config.json) · [CACHE 源码](https://github.com/ChampSim/ChampSim/blob/cc508a563345eeceece3b3f8a36449ece3b83878/inc/cache.h) · [PTW 源码](https://github.com/ChampSim/ChampSim/blob/cc508a563345eeceece3b3f8a36449ece3b83878/src/ptw.cc)
- 本项目使用[当前基线选择入口](../../configs/champsim_mmu_baseline_current.json)指向的[四级配置](../../configs/champsim_mmu_4level_8_16.cfg)，SHA256 `378838f4a2efd209a67faad051889438cf15243a88cfa9b4c2cc8e659e9b215a`。按[冻结的 MMU 状态机](../../experiments/neighborhood-ptw-20261111/reference/mmu.cc)和[条目定义](../../experiments/neighborhood-ptw-20261111/reference/mmu.h)核对了同页合并、资源预约、PWC 查询、PTE 返回和回填。
- 项目数据侧依次查 L1 DTLB、STLB、预取翻译缓冲 PB。STLB 与 PB 均 miss 后取得 STLB MSHR。处于 `PTWQueueWait` 的请求持有翻译 MSHR，进入 `WalkWait` 后才占用 pending queue。walker 获得请求后探测 PWC，从最深命中的页表位置继续读取。L1/STLB MSHR 容量为 8/16 项；pending queue 和 walker 各 4 项，每周期最多启动 1 个 walk。

## 交付验收

共 6 页，包括参数对照、官方与项目两张流程图、PWC 命中后的末级读取算例、条目字段对照和资源占用时序。已将最终演示文件重新导入核对，亦逐页读取最终包中的文字。PPTX 为 59,801 字节，SHA256 为 `b338f08c3346d982325286c8bf0ccc672f89d5cdf0248b520524347a87579e5b`。

## 范围

本次工作只增加汇报材料。原模拟器、各实验配置、页表布局与已发布结果均保持原状。示例页解释一条翻译请求的执行过程。没有新增正式实验、小样本测量或性能结论。项目基线图按单页跟踪翻译，请另见已有记录中的分组压缩、叶级交接和邻域加速实验。
