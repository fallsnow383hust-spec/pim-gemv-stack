# 32B 模型从原断点续传：Windows 发送器 6.5/6 GiB

用户指定“按 6.5/6 续传”。仅本次 Windows 发送程序的启动下限改为连续三次间隔 10 秒可用内存至少 6.5 GiB，运行中低于 6 GiB 即停止。现场三次分别为 10.38、10.35、10.35 GiB。 内存指 Windows 可用物理 RAM。原规则是启动 8.5 GiB、运行 8 GiB，本变更不适用于转换、采集或服务器。

11 月 3 日北京时间 09:10:53，服务器已从 43,471,839,232 字节断点实际追加 597,753,840 字节，累计 44,069,593,072 / 65,535,969,216 字节。 当次仍在传输。两端从原断点得出的 SHA256 均为 440ba3a784657246eeb60a69fa392533c6740ad04f51af81a09b3bb8be31f3c3；Windows 前缀覆盖 516 个完整张量。新发送器确认同一 system.slice 接收器处于 waiting_upload，核验原文件 inode、CPU 2、cgroup high/max 6/7 GiB、swap 为 0；补写前再次比对断点长度与摘要。身份回执保留命令、CIM 和进程启动时间。此前内存失败和旧前缀回执保留。

输入为官方 Qwen2.5-32B-Instruct BF16 revision 5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd；复用此前 17 个已验证分片和 771 张量的 GGUF，转换 SHA256 为 15a34099c2929b3d2a4e799ecce5b10d3543ccad78a914a7a55ab69906dd4132。无需重新下载、转换或启动服务。门槛边界（差 1 字节、恰到及超过）、RSS、磁盘保留的检查通过。

全模型收齐后须核对两端全文件及实际传输的 771 个张量，再核验 32B CPU 参考，才可继续首条采样；本条不证明完整输入或数值通过。小模型筛选保持通过；其严格 CPU/native 最终行仍有 3,630/49,152 超差。没有正式时序结果。原截止仍为北京时间 11 月 3 日 10:14:30。

[授权](../../reports/qwen32b-capture-20261102/resume1-windows-upload-authorization-20261103.json) · [三次测量及服务器检查](../../reports/qwen32b-capture-20261102/resume1-preflight-m65a.json) · [发送身份](../../reports/qwen32b-capture-20261102/resume1-uploader-m65a-launch.json) · [前缀一致](../../reports/qwen32b-capture-20261102/resume1-prefix-agreement.json) · [已新增接收的字节](../../reports/qwen32b-capture-20261102/resume1-confirmed-bytes-m65a.json)。
