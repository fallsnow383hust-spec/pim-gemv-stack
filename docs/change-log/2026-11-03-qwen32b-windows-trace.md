# 32B 时序输入采用 Windows 流式落盘

用户选择把选中窗口的压缩轨迹保存到 Windows，并询问接收时的内存限制。上次等待首帧时，Windows 整机可用内存降到 7.83 GiB，接收器自身 RSS 约 20.9 MiB。此前共用的模型准备检查要求整机至少剩余 8 GiB，同时检查进程 RSS。这两个固定 RAM 数字在本次 Windows 接收器的启动、等待和写入期间仅作记录。它仍逐帧校验、按最多 128 MiB 分块写盘，检查可用磁盘、累计轨迹量和原截止时间。[上次故障证据](../../reports/qwen32b-timing-input-v1/capture-closeout.json)

使用独立的 `qwen32b-timing-input-v2` 目录和单次受保护系统服务。真实模型、二进制、数据来源、原有窗口、服务器限额和两端文件 SHA 见本轮报告。2.67 GiB 来自 7B 推算。12 项本地回归通过，包括按上次故障的内存数值模拟等待、收帧、校验与落盘，以及原截止和磁盘余量检查。九份服务器部署文件 SHA 核对通过。北京时间 16:30，服务器要求终端交互认证，尚无新请求或轨迹。启动与后续核验使用报告中的 Windows 入口。[报告、来源与操作命令](../../reports/qwen32b-timing-input-v2/REPORT.md) · [部署 SHA](../../reports/qwen32b-timing-input-v2/deployment-check.json) · [启动现场](../../reports/qwen32b-timing-input-v2/start-observation.json)
