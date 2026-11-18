# 末级 PTE 读取与 walker 占用时空图

按用户给出的 LATPC 图例风格，在同一线性周期轴上画出 ChampSim 基线与提前释放。图中分别标记请求、walker 和两个 STLB MSHR 的占用区间。[高清图](../../reports/ptw-leaf-timeline-20261118/ptw-leaf-timeline.png) · [矢量图](../../reports/ptw-leaf-timeline-20261118/ptw-leaf-timeline.svg)

## 源码和示意条件

依据 32B 四级实现提交 `b54d7d82d3149403291cc806013d5058ead03a1f`。实际配置为 DTLB/STLB MSHR 8/16、pending 4、walker 4、PWC 查询 2 周期，walk 发起和翻译回填均为每周期 1 项。[运行配置](../../reports/champsim-pte-downstream-20261118/configs/baseline-slots-0.cfg) · [末级释放配置](../../reports/champsim-pte-downstream-20261118/configs/leaf-release-slots-0.cfg)

两次遍历均自然命中最深 PWC，两个末级 PTE 位于不同物理行。图的起点取 A 即将分配 walker 的时刻，A、B 已有 STLB MSHR 且都已进入 pending，其余三个 walker 持续忙。为说明两笔读如何重叠，指定缓存立即接受请求、12 周期返回，当拍可以回填。12 周期为示意参数，独立于正式 ROI 测量。

| 事件（相对周期） | 基线 | 提前释放 |
| --- | ---: | ---: |
| A 取得 walker / 读被接受 / 返回并回填 | 0 / 2 / 14 | 0 / 2 / 14 |
| A 归还 walker / 释放 STLB MSHR | 14 / 14 | 2 / 14 |
| B 取得 walker / 读被接受 / 返回并回填 | 14 / 16 / 28 | 3 / 5 / 17 |
| B 归还 walker / 释放 STLB MSHR | 28 / 28 | 5 / 17 |

当前周期内，模拟器按返回处理、回填、walker 分配、PTE 发起的顺序执行。基线可在 A 回填当拍把 walker 分给 B。提前释放发生在末级读被接受或成功并入在途行之后，下一拍可再分配。下游拒绝时原请求继续持有 walker。[模型执行顺序与释放条件](../../experiments/champsim-itlb-4level-20261113/source/native/mmu/mmu.cc)

## 图稿验收

逐项核对两幅图的返回、回填与资源释放时刻。PNG 尺寸 3168 × 1821，检查全部像素的 RGB 三通道相等。SVG 使用字形路径，已检查导出与小尺寸预览。正式实验和小样本新增均为 0。图中 B 提前 11 周期只适用于所列示例。

| 文件 | SHA256 |
| --- | --- |
| ptw-leaf-timeline.png | `559341e6dc19def609001a1aa4f9eadf9abb8ae70d743f80af9150b9151a7515` |
| ptw-leaf-timeline.svg | `748ebd119cd50fe0781c5e672c386457c94692aca84bfb0ff6ea8778b2b9a3f8` |
