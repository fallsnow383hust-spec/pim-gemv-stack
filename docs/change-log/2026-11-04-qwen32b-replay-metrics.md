# 32B 重放统计清单和完整计数导出

用户要求记住统计数据，参考侧边实验，尽量一次重放收齐能同时观察的指标。此前 32B 真实轨迹已完成输入完整性验收，没有性能重放结果；历史观察器分散，普通简表容易漏掉分布、分母、请求身份和缺项。

新增 experiments/qwen32b-replay-metrics/contract.json、collect_metrics.py、test_collect_metrics.py。27 组统计和验收要求分成 18 组现成时序输出、8 组待统一集成/验证的被动观察、1 组必须独立配对的收益。完整保留 summary 与未知字段，CSV 标明 measurement/whole-run；56 项派生比率带分子、分母和单位，零分母为 null/原因。coverage 明示缺失观察项，字段存在不代表已完成科学验收。

已对照侧边正在执行的完整第 5 层 TLB 冲突/遍历方案（首次/重复请求、pending、真实合并、GEMV/输出组/归约轮次、PTE事务等），以及 Stage541、1.7B/7B 的 MSHR、单页拖尾、驱逐再访、配对页观察器。没有操作该侧会话的服务和文件。没有把主仓库 native 的其他未提交修改当成正式运行二进制，也没有把其全相联、xor、resident 等干预合入 32B。

11 项检查通过。既有 7B 第 5 层 output.json 为 354,060 字节，SHA256 ba97461e0d2b3a27c657ac3ed8933110d17b9c1279d0464a237aaf7e826793f4 与旧回执一致，导出前后不变。离线输出保留 14,815 个原始叶子/空容器项、56 个派生比率；原周期、独立 walker 和 MPKI 与旧 metrics.json 一致。源码、配置和产物摘要写入 validation.json，未重复提交原始结果。

32B 输入继续使用官方 revision 5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd，已验收 plain SHA256 6c5504bec02890b213990755c047c590fc653be0cca7048a3aa717d102e187d6。本次不启动新模拟、小样本硬件实验、32B 重放或正式矩阵，不重读模型或大 trace。Oracle、地址布局、窗口、硬件/性能基线和资源政策未改，旧结果比较范围不变；旧数值失败证据保留，数值认证不作为此轮门槛。

当前交付是统计准备和后处理；8 组补充观察仍需统一接入及开/关观察器等价性检查，不声称已全部就绪。下一次基线前按清单补齐，保留原始小 JSON、直方图、紧凑事件和身份。基线不能直接产出优化净收益，不以一次统计为由混跑新配置。提交只包含本任务文件；CHANGELOG 其他任务旧 8 行及本轮新增侧边实验条目都不纳入。

[指标口径与缺项](../../reports/qwen32b-replay-metrics/METRICS.md) · [验证与 SHA](../../reports/qwen32b-replay-metrics/validation.json) · [已完成采集](../../reports/qwen32b-timing-input-v4/REPORT.md)

12:44 同步：内容提交 b43b2cff1736442125ef963d11e25109f978495f 已在核对远端祖先后普通推送，独立 ls-remote 精确一致。此前 32B 输入验收 e08d5df5 和收尾 0c2a39d8 也包含在该提交祖先中并一并补同步。原网络失败记录保留，当前未启动性能重放。
