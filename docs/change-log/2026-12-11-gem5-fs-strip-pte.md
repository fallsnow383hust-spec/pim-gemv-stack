# gem5 原生 FS Strip-PTE 小样本记录

2026-12-11。用户最初要求在关闭 L1 压缩的 8/16/4 上做四组 Strip-PTE 对照，随后优先核对经典预取。原生候选在独立实验目录完成构建，ELF SHA256 为 fc13bc6b1c5d870e813def2f59c4630a66c8c106fc082012063536c007866eeb。原生 32B 与 72B 正式基线、输入和测量窗均保持原样。

四组 4 MiB 小样本均运行到数值检查完成，随后被同一条 LLC PTE 请求者流量断言拒绝，PTE 行读取增量无法验收。四组服务均已停，32B 和 72B 的正式实验均未派发。原始烟测证据和构建首次失败回执一并保留。[原生分支日志、补丁和小样本回执](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/3b2cc92778278badb36280d5a7198dcf64112855/docs/change-log/2026-12-11-fs-strip-pte.md)

如恢复，先核对现有小样本中真实缓存统计的请求者名与命令，再验收 LLC PTE 流量。按当前优先级继续记录经典预取的结果。[32B 经典 TLB 预取摸底](2026-12-11-gem5-fs-classic-tlb-prefetch.md)
