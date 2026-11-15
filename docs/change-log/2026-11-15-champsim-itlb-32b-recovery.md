# 2026-11-15　32B 四级共享 STLB 基线验收，邻域合并开启版接续

本次核对 Qwen2.5-32B `layer-001/warm1` 两项正式实验，基线关闭邻域合并，另一项开启。四级页表，ITLB/DTLB 的 MSHR 分别为 4/8 项，共享 STLB MSHR 16 项、PTW 等待队列 4 项、walker 4 个，每周期最多发起 1 个 walk。预热 19,027,196 条，测量 8,094,371 条。两项复用同一输入、布局策略、模拟器和其他配置。[实验定义与小样本门控](2026-11-15-champsim-itlb-32b-pair.md)

## 原基线与故障

11:47:47（北京时间），旧控制器对基线进程的 `/proc/<pid>/io` 采样遇到 `PermissionError` 后退出，开启版因此未启动。基线模拟器已写出 `status=passed` 的完整结果，最终标准输出与结果文件的 `summary` 逐字段一致。旧控制器未记录模拟器退出码，回执中保留为 `null`。原服务、失败记录和输出均可追溯。[原始故障与独立核验](../../reports/champsim-itlb-32b-20261115/baseline-review.json)

| 正式基线指标 | 结果 |
|---|---:|
| 测量周期 | 29,554,469 |
| 测量退休指令 / 其中 PIM 指令 | 8,094,371 / 476,160 |
| 测量窗口取指翻译请求 / 完成 | 1,668,429 / 1,668,429 |
| ITLB 命中 / 未命中 / 由取指发起的 walk | 1,668,419 / 10 / 3 |
| 测量窗口 I/D 合计 walk / DRAM 读 | 243,749 / 68,701 |
| 全程 PTE 事务发出 / 完成 | 541,534 / 541,534 |
| 全程新发数据行事务 / 合入已有事务的请求 / 完成的逻辑请求 | 3,609,029 / 812,618 / 4,421,647 |

核验还覆盖全程 27,121,567 条指令、124 个代码页、15,652,692 个数据页、I/D 翻译请求收发相等，以及最终队列和 MSHR 排空。基线结果 SHA256 为 `10c0526e76063836f9dea79194afaa160d25d7052059ce4305732ced8784d530`，布局 SHA256 为 `67aad2206713959b812c5af7caa6ed747806e8b497dca70276eaa07aa79f8687`。[模拟器原始基线结果](../../reports/champsim-itlb-32b-20261115/baseline-output.json)

## 控制器修复与开启版接续

控制器现在分别读取可选的进程统计，子进程退出时某一项不可读即可跳过。主机内存、磁盘保留线和零 swap 检查仍按原设置执行。另按计时缓存的实现修正了数据计数验收。首次发起同一行的事务计入 `data_issued`，后来合入的逻辑请求计入 `data_merges`，返回时每个请求各计一次 `data_completed`。验收同时检查两者之和、完成数和模拟器的 `data_responses` 三者相等。PTE 仍逐事务核对。[计数源码](../../reports/neighborhood-speedup-20261111/source/native/champsim_stage3/shared_hierarchy.cc) · [控制器](../../experiments/champsim-itlb-32b-20261115/formal.py)

两项针对性回归均通过，覆盖采样时权限消失、子进程已退出，以及多个请求合并后缺少逻辑响应或 PTE 返回。[回归测试](../../experiments/champsim-itlb-32b-20261115/test_formal.py)

服务器使用 `itlb32b-pair-20261115-r1` 接续目录，引用原二进制和已验收的基线输出。14:01:00 启动 `pim-itlb32b-formal-20261115-r1.service` 的开启版，invocation 为 `d1b1d53172ba4f9a8f0d6c0de3879270`。14:05:26 和 14:05:29 再次核实同一模拟器进程及 cgroup，CPU ticks 由 26,574 增至 26,875，swap 为 0。日志已记录预热开始。基线仅运行了一次。[接续启动采样](../../reports/champsim-itlb-32b-20261115/recovery-start.json)

模拟器源码为 `6f0e3d256647f2826bb9b436e513988ebf8f5ae2`。本次仅修改运行控制与验收，二进制 SHA256 为 `9faeaa67a01f93e75106c2db65bdc2c823a8690fc76cefb03109fad783d20e68`，MMU 配置为 `807a87d6aaebef9023ff7bc0baf3621926a5fea0ab150d52b5fd785a07c5da97`，派生输入为 `b37d9ce9a0dcc418a977dbf198bee738eb6164fa8aec98f52b443c24f490d8aa`。开启版完成后，须验证两项工作量、布局哈希和页清单相同，再用 `29,554,469 / 开启版测量周期` 计算加速比。11 月 11 日仅数据侧的旧结果保留原口径。
