# 2026-11-04：32B 原截止退出，部署原定剩余五项接续

用户目标仍是固定 7 窗口 × 1/4 层预热的 14 个 64GiB baseline，并已授权剩余项到北京时间 21:00。原运行脚本没有热改，17:32 按其原截止退出，9 项完整结果保留；未完成的第11层/4层预热保留 partial 和失败。

截止触发样本中的主机可用内存为50,547,212,288字节、磁盘可用54,228,492,288字节、swap=0；此次停止是原 deadline，未恢复8GiB RAM限制。模拟器返回-15，发送器在关闭连接后 BrokenPipe；两端旧实际进程、cgroup及监听已退出。18份小证据收齐核SHA，partial walker仅stat为15,867,904字节，不当作正式结果。原目录deadline-evidence/collection.json及两端deadline快照保留真实失败。

首次接续准备在创建新目录前因“future server observation”拒绝。三次实时探测发现服务器时钟比Windows快约0.31秒；这是跨主机新鲜度比较错误，不是截止延长或实验失败。修改continuation_contract.py及prepare_continuation.py，以本机完成实时SSH读取的时刻核对新鲜度，读取限定30秒并核对单调时长；服务器准入仍用同机时间。绝对截止、已完成项剔除、身份/资源/失败守卫保持不变。新增3项回归后合计25项离线测试通过，包括未来/陈旧本地回执拒绝和不能延长绝对窗口。原22项历史验证及本次初始拒绝不覆盖；没有运行性能门禁或正式case来测试这个修正。

准入通过后，只把layer-011/032/053/064-warm4和head_tail-warm4部署到独立cont1根；这5个完整job均来自原清单，原9项validated全部排除。11份小文件两端独立SHA核对通过。模拟器仍为081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3，验收器233a12f9b460865460bedc55dffc343b2b0f4642f905ff30e89d76d0d16ba372；源/生成脚本SHA见continuation-freshness-validation.json与deployment-independent-check.json。没有重新build、运行模型或扫描/hash旧trace/GGUF。

17:38非交互sudo明确要求本人认证，服务未启动；17:39唯一Hidden waiter已核验命令、CreationDate/StartTime及CPU2，等待服务后只启动一个sender。首次PowerShell入口无SSH子进程，17:46改用直接CMD入口后核实有认证SSH连接，只重开认证入口，不重复启动waiter。当前等待用户本人输入sudo密码，不重复请求实验授权。接续进程实际开始时间和InvocationID必须随后独立核验，部署不等于启动。

系统服务pim-qwen32b-replay-cont1-20261104.service，独立根/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-cont1。system.slice、xfy、CPU6模拟器/CPU2输入、memory.high/max=max、swap.max/current0、AS128GiB、整机内存/磁盘各>=32GiB及队列/trace预算保持原样。任务RSS仅观察，Windows无固定RAM配额；最终截止21:00不重置。已完成项不能重跑，原partial纳入新收回数据预算。

64GiB新布局不能与旧32GiB计算speedup；当前入口/第1层预热差异只是敏感性。观察覆盖缺口、旧小模型严格数值失败及32B全CPU无独立全流比较边界保持。新case须validated、producer complete、模拟器退出0，两端小证据与walker摘要一致后仅审核一次并导出所有字段。目前新5项尚无性能结果。

[接续报告](../../reports/qwen32b-replay-continuation-20261104/REPORT.md) · [旧截止证据](../../reports/qwen32b-replay-20261104/deadline-evidence/collection.json) · [25项验证](../../reports/qwen32b-replay-20261104/continuation-freshness-validation.json) · [部署独立核验](../../reports/qwen32b-replay-continuation-20261104/deployment-independent-check.json)

原9项提交612217af26a89acbade8005f301b7434b2fad7e9已独立远端核验。本次新修改及退出/接续证据先保存本地，普通提交/推送与精确远端HEAD结果以本目录publication回执为准；不包含密钥、大输入或其他任务CHANGELOG改动。
