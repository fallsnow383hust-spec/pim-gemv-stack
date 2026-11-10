# 原实验终态核验、gem5基础构建与用户服务修复

用户确认gem5“先做1再做2”：先32B自身基线、六Oracle及资源扫描，再加入真实PIM数据流/争用；本轮又询问实验进展。现场核查日期2026-11-10，北京时间09:11起。

|路线|已验收|现场状态|
|---|---:|---|
|32B baseline|14/14|完成，未重跑|
|32B Oracle|61/66|仍为原截止附近失败收尾，1项中断、4项未启动|
|旧四级1.7B/7B完整模型|39/54|11月9日22:24:45停止；不再是running|
|独立五级代表窗口|168/168|完成，未重跑|
|gem5|正式性能结果0项|依赖与配置通过，基础编译推进；PIM/MMU尚未实现|

## 新增已验收结果与旧任务停止

本地完整模型r2有18个独立验收回执，加原21项，合计39/54。新增qwen7b-fa256：447,403,847周期，对照同布局baseline448,658,956，周期减少0.279746784%，加速比1.002805316。配置将L1 TLB改为256项、256路，其他按原合同；相对于baseline同时改变容量与相联度，不能把收益全部归因于冲突消除。源文件full/accepted/qwen7b-fa256.json及其证据哈希保留，另保存小型快照，未重跑独立audit。

最后未验收项为smollm17-fa256，不能计为通过。journal明确记录完整模型服务于2026-11-09T22:24:45+08:00被停止，同时用户管理器退出：Main User Target、basic/sockets停止，进入shutdown与exit。服务器boot ID及28天以上uptime排除本次服务器重启。现场服务LoadState=not-found，/dev/shm中的完整模型与五级工作目录均不存在。not-found服务返回的默认success/0不是任务成功证据。

原CURRENT_STATUS与full/CHECKPOINT的running是11月9日晚的旧快照，已先归档再校正为stopped_user_manager_exit；原OWNER_STATUS保留为历史。停止前39个通过结果保留，剩余15项未宣布完成。没有擅自重启旧矩阵或延长旧截止。

## gem5执行准备与生命周期修复

固定上游fed0e07e930fecf1e73dce94dd44e69a5bf70c46。官方源码归档、SCons4.11.1 wheel与Ubuntu26.04 m4 1.4.21-1包已下载并按锁文件核验。用户级部署到/home/xfy/projects/pim-gemv-gem5-g1，无系统包安装；之前审阅的六个上游文件SHA全部一致。依赖版本检查与SCons defconfig返回0，构建目标PIM_MICRO（无ISA、无Ruby），只为后续PTE协议微测试准备基础，不是x86/O3模型运行器。

首次开发构建于09:18:06启动，10秒后随用户服务管理器退出收到SIGTERM。现场Linger=no，复现了SSH会话结束后后台用户服务不能独立存活的问题。执行当前账号loginctl --no-ask-password enable-linger xfy成功，复核Linger=yes，无sudo且不提高资源上限。保留首轮失败输出后，以r2继续同一增量构建。

断开原SSH，再两次独立连接，r2服务仍active；同身份SCons PID/start_ticks的CPU从318增至575，编译输出推进。实际cgroup限制MemoryMax8589934592、MemorySwapMax0、CPUQuota200%，swap使用0；最多2编译作业、最长3小时开发窗口，控制器每3秒检查32GiB可用内存/磁盘保留线。最新构建内存约0.86GiB，未出现新失败。

旧任务用户管理器退出与本次复现机制一致，但日志没有标明是谁结束最后会话；不猜测人为操作或网络首因。启用linger只修复后续用户服务生命周期，不恢复已消失的旧临时文件。新工作目录改为持久磁盘路径。

## 版本、验收边界与同步

新增bootstrap_linux.py、build_guard.py及依赖锁；语法检查和真实配置检查通过，首次信号中断后自身进程组收尾生效。gem5完整编译尚未通过，PTE微测试及正式模型仿真均0项。后续仍须完成二进制验证、PTE计时链路、TLB/PIM/O3接入和新baseline；旧ideal-data和代表窗口局限保留，不能使用旧模拟器周期作gem5分母。

未重新扫描、复制或hash大trace/GGUF。源MMU/布局/模型版本沿用11月9日评估记录；本次新仓库提交c3ffa14590644fff9dd1acc5ad2a26fea2c3ba2c（codex/gem5-bootstrap）已普通push并独立核验。[新仓库记录](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/c3ffa14590644fff9dd1acc5ad2a26fea2c3ba2c/docs/change-log/2026-11-10-build-and-lifecycle.md)。原项目本日志、小型停止证据及校正检查点另在codex/gem5-assessment-20261109分支普通提交同步，不包含其他工作区改动。
