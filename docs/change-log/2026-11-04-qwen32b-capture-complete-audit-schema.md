# 32B 真实输入完整性验收通过与格式修复

用户目标是同一官方 32B 模型的真实指令/地址时序输入，不以数值认证作为门槛。本轮已授权窗口仍截止 2026-11-04T09:32:00Z（北京时间 17:32），不延长，也未启动正式时序矩阵。

## 数据来源与采集完成

- 官方 Qwen2.5-32B-Instruct，revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，BF16；沿用已验收的 65,535,969,216 字节模型，SHA256 `15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132`。未重读/hash 模型。
- capture binary SHA256 `a120c9b22f096770f1e1814b47faff17eb1e55d1bf6708e954ad5a0915c7adb1`；冻结参数见 [原始 launch](../../reports/qwen32b-timing-input-v4/qwen32b-capture/launch.json) 与 [capture-plan 源码](../../experiments/qwen32b-capture/timing_profile.py)。pintool SHA256 `41fb6faa3851bbf7fd42326b64972ed55478f38ef8de47e7cc2e86ada41219e0` 未变。
- 55 prompt、1 warmup、1 measured teacher-forced decode、context 256、F32 KV、CPU 2/单应用线程；选层 1/11/32/53/64 加 entry/head_tail，前 1/4 层连续预热含跨 token。未改变二进制、模型、输入、选层、地址布局或窗口。
- 唯一服务 `pim-qwen32b-timing-input-v4.service`、InvocationID `73f43b3bb5634308988a78056e37a4f3`；实际采集 01:50:11.716827Z 至 03:07:13.984229Z，4,622.267 秒，正常退出 0。11:12 再查服务 inactive、MainPID 0、Result success，无本任务 `/proc` 残留或服务端 failure/swap-trigger/host-memory-stop。
- Windows 已收齐 **3,716,156,622 字节、28 个压缩块**，单块至多 128 MiB；两端压缩 SHA256 为 `42410530f51ab079ff9577ada9efe36d4de202db9b30901371884facaf1cc56c`。传输 footer 声明解压字节数 71,254,631,931，原始流 SHA256 `6c5504bec02890b213990755c047c590fc653be0cca7048a3aa717d102e187d6`，仍待独立全流核验。没有在服务器保存整份 trace。
- 依据既有小回执累计保留 trace **6,573,679,297 字节 < 8 GiB**，未扫描旧 trace。13 个新 sidecar 的远端/本地 SHA 已对应。2,312 份资源样本及其中 289 份磁盘读数显示无交换/OOM、所有被记录进程均在 CPU 2；主机可用最低约 50.40 GiB、磁盘最低约 37.35 GiB、任务 RSS 最高约 54.78 GiB。任务 memory.high/max=max，RSS 只观察。

[完成核对与全部小证据摘要](../../reports/qwen32b-timing-input-v4/capture-completion-verification.json) · [接收回执](../../reports/qwen32b-timing-input-v4/receiver-result.json) · [服务端退出现场](../../reports/qwen32b-timing-input-v4/server-after-capture.json)。资源原始 JSONL 保留在本地，其 138,181 字节压缩归档和原文 SHA 一并保存；模型、输入块及令牌不入 Git。

## 验收程序错误及修复

11:07 原自动验收错误地对每一条数据行先访问 `core_id`，在第一条 `SAMPLE_SEGMENT` 报 `KeyError('core_id')`。11:17 首次修复只把控制帧提前分类，漏查 CPU/PIM 数据行的实际格式；该次接续在第一条 CPU 指令再次报同样错误。这是验收程序错误，不能据此判定采集输入损坏或已通过。

本轮只限量查看新 trace 前缀 34,470 字节、149 行，取得控制、CPU、PIM 三种真实记录，并核对 `sample_inventory.inc` 与冻结 v12/v10 原生记录写出源码。`native-pim-jsonl-v1` 的核心/线程身份保存在 marker 元数据、GEMV/ROI/decode 边界及总结中，三类流记录均不重复携带这两个字段。采集器的 `require_owner` 检查与违反计数仍是原来的严格 1C1T 规则。

最终修复在 `timing_input.py` 校验固定格式、严格单线程、全部 marker 核心 2/线程 0、零迁移/违规、唯一线程的全程指令计数；流中如有显式身份则必须与该身份一致。控制帧仍按冻结位置、顺序、token/segment/keep 字段核对，指令地址、寄存器依赖、连续窗口、tile、清单、SHA/CRC/EOF 等原检查保留。没有给原始数据补写身份字段，不声称逐条指令有独立核心测量。

15 项小测试通过，包含三类真实记录夹具、冲突身份/迁移/多线程证据拒绝，以及恢复锁只能使用一次、原失败不覆盖等测试。对实际 149 行前缀及 1,805 个 marker 的额外小检查通过；该小检查不是 223,761,347 条记录的全流验收。初次沙箱测试的临时目录权限错误单列在回执中，正常临时目录权限下通过。

两份原始 audit failure、两份旧 once、第一次不完整修复补丁和当时测试回执均保留。`timing_profile.py` 的接续入口只允许已定位的 v4 格式错误，核对旧证据且用全新的单次锁；它不会重新启动采集、接收或服务。11:23 启动唯一 `--resume-record-schema-audit`，实际 Windows 完整命令、CreationDate/StartTime ticks 和 CPU 2 已核对，见 [身份](../../reports/qwen32b-timing-input-v4/audit-record-schema-launch.json)。

[原始字段诊断](../../reports/qwen32b-timing-input-v4/audit-instruction-schema-diagnosis.json) · [15 项测试及修复源码 SHA](../../reports/qwen32b-timing-input-v4/audit-record-schema-tests.json) · [真实前缀小检查](../../reports/qwen32b-timing-input-v4/audit-record-schema-preflight.json)。采集时的 `source-sha256.json` 仍代表原部署；本次只修本地验收脚本，不改其历史值。

## 最终验收与结论边界

11:34:02 完整验收通过，耗时 657.91 秒。独立检查了 223,761,347 条记录（CPU 210,336,707、PIM 13,424,640）和 132 个控制帧，28 个块 SHA、合并压缩摘要、解压原始流摘要及 CRC/EOF、连续窗口、每个 tile 仅一次、矩阵/向量全局清单均通过。898 个 GEMV 边界和 62,469,120 全 PIM 规模符合冻结合同；全 CPU 清单仍只核对所选记录的包含关系。完整审核已退出，11:36 服务器无任务进程/新故障；本轮原始采集仍只有一次。[完整输入验收](../../reports/qwen32b-timing-input-v4/timing-input-acceptance.json) · [冻结窗口](../../reports/qwen32b-timing-input-v4/timing-input-frozen-plan.json) · [收尾证据](../../reports/qwen32b-timing-input-v4/closeout-verification.json)。

本轮不评估 logits 数值、不输出模拟周期或加速比。旧小模型全流筛选保持通过与严格数值失败均原样保留，32B 全 CPU 清单没有独立全流对照，不能扩大结论。Oracle、布局、地址模型、窗口与性能基线未改；本次没有新增可用于计算加速比的性能数据。计算与审核已经结束，现仅保存并普通同步日志，随后删除本轮监测；聊天不关闭或归档。

## 11:50 收尾与同步

最终输入验收、两次程序错误及修复证据已本地提交 e08d5df5230d50996a0d1b63ae924f544d443508，分支 codex/pim-vecmat-20261028。上文传输阶段的“仍待独立全流核验”已由 11:34 的完整验收解决；原始流 SHA 与 footer 对应，历史阶段文字保留。

GitHub 的最新查询先超时、后明确 443 连接失败，因此没有核验当前远端祖先，也没有推送最终结果，**本地已保存、GitHub 未同步**。之前独立精确核验的远端 85ab09338142f02d07eab3b705d915652f8b5c88 仅含先前进展。两次失败分别保存在 [查询超时](../../reports/qwen32b-timing-input-v4/publication-closeout-20261104.json) 和 [443 不可达](../../reports/qwen32b-timing-input-v4/publication-closeout-attempt2-20261104.json)，后续连接恢复应先核对当前 HEAD/远端祖先，再普通推送并独立精确核验。

输入验收通过且两端任务均已退出，已通过应用工具删除 32b-11-4；再次核验返回不存在，自动化配置目录也不存在。[移除回执](../../reports/qwen32b-timing-input-v4/automation-removal.json)。本轮未再启动任何采集或审核，聊天未关闭或归档。收尾提交只包含本任务小日志/回执，CHANGELOG 其他任务的 8 行与工作区其他修改保持未暂存。

12:44 同步恢复更正：GitHub 连接恢复，核对远端祖先后已普通推送；独立 ls-remote 精确确认 b43b2cff1736442125ef963d11e25109f978495f，其中包含最终验收 e08d5df5 与收尾 0c2a39d8。此前“本地已保存、GitHub 未同步”为当时状态，现已补同步，失败回执仍保留。监测继续保持已删除，无重新采集或审核。原始查询/推送回执见 reports/qwen32b-replay-metrics/publication.json。
