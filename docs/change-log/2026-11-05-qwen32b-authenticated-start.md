# 2026-11-05：32B 最后一项认证后启动；整机可用内存触发停止

用户指定“现在安排，认证后计时”。昨晚 cont2 等到截止仍未启动。此次准备、认证等待不占运行窗口；由新 system.slice 系统服务的 ExecMainStartTimestampMonotonic 锚定 7,200 秒。系统服务按普通用户 xfy 运行，控制器、模拟器和 Windows 发送器各启动一次。服务启动时间为北京时间 08:24:26.869405，最终截止 10:24:26.869405。

沿用原 64 GiB 地址布局、第 14 项 head_tail-warm4 作业、相同数据和模拟器，只更改服务命名、认证入口和计时起点。模拟器 SHA256 `081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3`，作业 SHA256 `1eaa326fb3f762eedfc12d8917d3bf12cdad88a88d920ac02b00892d7072514b`，设置 SHA256 `bd0a252848eb9d8086088c267ee2083d1de4f623537bdc6774657d796b9a2482`。11 份部署文件摘要及模拟器独立核对通过；无需记录或重读原模型、轨迹。离线检查校验冻结的重放/发送路径、时钟锚点及非法起点的拒绝，它不是完整实验结果。

正式作业于 08:26:35.186 触发整机守卫：MemAvailable=33,271,713,792 B（30.99 GiB），低于保留线 32 GiB；任务 RSS 11.63 GiB，磁盘 51.05 GiB，swap=0。服务器模拟器 exit −15，耗时 127.00 秒，Windows BrokenPipe；两端无任务进程残留。130 个资源样本、14 份小文件及 SHA 保留。这不是认证失败、运行超时或 8 GiB 的任务配额。没有生产完成回执、性能输出或 walker；不以发送进度冒充测量，也不运行验收求通过。

启动准入只看到了当时可用的 42.21 GiB，未留出部署后的实际内存增长。新增只读候选检查：基于原 13 项资源样本，32 GiB + 峰值 15.80 GiB + 2 GiB，取整为 50 GiB。三次读数（相邻间隔十秒）均不足；磁盘和当时剩余时间足够。检查不启动服务、不提高 RAM 配额、不修改运行门槛或其他任务。

最终仍为 **13/14**，历史所有输出照旧。同布局 warm1/warm4 仅用于预热敏感性；本项无新数据，不得计算差值，亦不可与旧 32 GiB 布局计算加速比。任务源码位于 experiments/qwen32b-replay/ 的 activation_contract.py、activation_entry.py、prepare_activated.py、finalcase_headroom.py。详见[本次报告与边界](../../reports/qwen32b-replay-final-20261105/REPORT.md)、[触发与验证](../../reports/qwen32b-replay-final-20261105/failure-evidence/verification.json)、[调度读数](../../reports/qwen32b-replay-final-20261105/readiness-after-guard.json)。后续只读跟进，失败不重试、不重新计时。
