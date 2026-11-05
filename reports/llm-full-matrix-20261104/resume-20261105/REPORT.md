# 1.7B/7B 完整模型补测

独立验收 3/54 项。本页由本轮唯一后台助手更新。

既有真实 CPU+PIM trace，全层1个decode token预热、1个decode token测量。原Stage541布局与full_pages；总周期以各自旧完整baseline为分母。短窗仅作程序等价和配置门禁，不算正式结果。

|模型|配置|测量周期|相对原baseline节省|加速比|同MSHR预取净节省|主机分钟|
|---|---|---:|---:|---:|---:|---:|
|smollm17|pte_l1d|159,652,081|+6.113515%|1.065116×|—|48.6|
|smollm17|pte_l2|160,334,442|+5.712240%|1.060583×|—|49.2|
|smollm17|pte_llc|163,715,460|+3.723967%|1.038680×|—|50.9|

L1/STLB Oracle、原pc_role_stride及配对4KiB/2MiB提前放回完整结果已存在，本轮不重跑。大页使用另一套布局，结果另表保留，不能混用baseline。
pte_l1d/l2/llc为真实PTE缓存路径的服务上限Oracle；pte4为增大并行资源后的理想4周期PTE返回，二者语义不同。负值原样保留。
队列逐页分段仅对本批并行度配置启用；历史完整baseline没有该观察器，不能虚构其分段。

[配置及输入清单](manifest.json) · [计划](PLAN.md) · [状态](CHECKPOINT.json)
