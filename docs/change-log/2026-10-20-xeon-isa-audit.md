# 2026-10-20 · 独立 Xeon 实验的 ISA 核验

用户要求确认此前测量是否真的完成、是否使用 Xeon AMX/AVX。
在独立仓库 `standalone/xeon-llm-perf` 新增可复现脚本和动态执行证据。
本项目仅新增日志索引，未更改模拟器、资源守卫、地址模型、布局或正式实验定义。

原21次运行与本次核验二进制SHA256：
`62f3519c67cabb31e300309935284f05724a2d7e1cf720cea3c1c74622b6d7e7`。
固定llama.cpp基线 `930e2fa5995789efbf249a8bf61325bb626e417b`，使用原Stage510/512补丁。
模型和固定55-token提示、8+8 decode输入沿用原合同；未重新读取/hash大型输入。

同二进制、同输入、同单核约束下，一次GDB核验在prefill实际单步执行AMX BF16
`tdpbf16ps`，在measured decode实际单步执行AVX-512 BF16 `vdpbf16ps zmm`。
程序正常退出，算子覆盖和输出验收通过。此前只有路由和构建记录，现补充动态ISA证据；
没有将单纯CPU支持或二进制包含指令当成实际执行。

每次prefill为193次AMX GEMM；8-token measured decode为1576次CPU GEMV、
448次F32注意力调用、0次AMX GEMM。原21次阶段计数全部一致。
因此必须区分prefill使用AMX与decode使用AVX，不能说这批PMU结果是在AMX decode上测得。

原21次进程耗时合计107.176623秒，其中正式ROI合计32.401568秒。
这是每事件组3次、每次8-token的短测量，不能当成长上下文或整机多核吞吐实验。
本次GDB运行仅是小验收，时间不计入性能结果。原基线和21次计数均未改变；
不同后端、线程数或窗口需重新测量，不能混算。

只读搜索时服务器缺少rg，改用Python读取指定源码；没有更改主机配置或安装工具。
完整报告、构建与源码哈希、运行证据保存在独立仓库
`reports/2026-10-20/ISA_AUDIT.md`、`isa-evidence.json`、`original-run-summary.json`。
原始调试日志在服务器独立仓库 `runs/isa-audit-20261020/`，不纳入Git。

GitHub本次已恢复可读，现场远端原项目分支为5872802，新仓库main为37dfbe3。
本次普通push会同时补齐此前本地已保存的日志/结果；以最终远端提交核验为准。
未覆盖旧记录，未暂存本项目其他未提交代码，未启动Stage533正式实验。
