# L1 DTLB MSHR 压缩与末级释放的时空对照

在用户本机的一页可编辑 PowerPoint 上补充 L1 压缩。交付三页版 [PowerPoint](../../reports/ptw-leaf-timeline-20261118/ptw-leaf-timeline-l1-compression.pptx)。第一页保留用户现有标注，第二页对照同一个入口已满的场景，第三页列出实测的四组周期与容量等待。

## 机制与时间边界

图中 A、B 属于同一条动态矩阵指令，访问不同虚拟页及不同 PTE 物理行。其余七个 DTLB MSHR 持续占用。第 0 拍 A 启动 walker，B 的 DTLB miss 就绪。两种配置均启用末级释放。STLB 查询耗时 8 周期，预取缓冲查询 2 周期，PWC 查询 2 周期。假设下游立即接受两笔读、12 周期后返回、回填端口可用，图中选取的资源可及时仲裁。

普通分配下，B 在第 14 拍取得 A 归还的 L1 条目，第 24 拍取得 walker，第 38 拍回填。分组后，B 在第 0 拍登记到 A 的已有组，第 10 拍取得 walker，第 24 拍回填。A 在两组均于第 14 拍回填。完成时按成员清位，最后一个成员完成后回收组条目。图中 14 周期为特定时序的差值。[分组准入及展开源码](https://github.com/fallsnow383hust-spec/pim-gemv-stack/blob/07eec9fd6/experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc)

## 正式结果与验收

四级页表、4 KiB 页、四路 PIM、DTLB/STLB MSHR 8/16 的 32B 七窗补测已于 11 月 18 日验收 14/14 项。仅压缩、仅释放、组合相对基线分别为 1.002671×、1.045349×、1.081618×。组合相对仅释放为 1.034696×。先前仅核对末级释放与扩容批次所得的“缺少 ChampSim 压缩实测”结论应更新为以上结果。[七窗证据与权重](https://github.com/fallsnow383hust-spec/pim-gemv-stack/blob/07eec9fd6/reports/champsim-l1-group-20261118/RESULTS.md)

使用本地演示工具导入用户当前 PPTX、追加两页并另存。三页已重新导入渲染，首页逐项比对 65 段文本，第二页包含 127 个原生图形，第三页对照表为原生 PowerPoint 表格。已通过包完整性及布局检查。新增正式实验和小样本均为 0。输入文件 SHA256 为 `20dc89637e08064e24aa02acabc5c602a194f2dc44a27d96472a357905feb4b5`；三页版为 `6953de88631fee83f9bc05af8e34676949a04ef4a5bc3a37b2e28c61887c118b`。
