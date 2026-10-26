# 2026-10-26 · 旧矩阵基址版本的跨轮翻译与同页合并

用户疑问：GEMV每轮更新四个输出块，同一输出存在跨轮累加依赖、矩阵基址每轮只增加64B，为什么Stage524仍有大量同页walk合并。本次只读核查，未修改模拟器、配置或输入，没有启动测试、微基准、正式实验或干预运行中的Stage535队列。

## 地址调度与依赖

原生列主序GEMV汇编`reports/trace-method-audit-20261017/source/gemv.S`的`.Lrow`／`PIM_SLOT`／`.Lrow_done`显示：每个slot使用独立的ZMM累加器对，同一slot在下一轮继续更新相同架构寄存器。没有每轮等待全部PIM完成的屏障。固定输出组内，slot s、归约轮次t的矩阵基址为`A + s*(32*column_stride_bytes) + t*64`，向量基址为`X + t*64`。因此64B是同一slot跨轮的步长；同轮不同slot通常相距32个完整矩阵列，不是64B。

原生转换器`native_pim_trace.py:234`起要求PIM读写其编码的ZMM对；`:271`起要求地址/config来自可观察的CPU生产者，并检查非首轮PACC生产者恰为同一输出块的前一次PIM。地址来源为r8、r9、r10、rax、rcx，与ZMM累加链分开。该文件是保留的原生实现审核副本，不据此声称重新核验了已删除大trace的每一条事件。

Stage524 `runner.cc:159`将地址源置于全部源列表前部，`core.patch:157`起分别查询地址源就绪与全部源就绪，`pim_pipeline.cc:348`起在`early_translation=true`时仅要求地址就绪即可提交翻译。`observe`只有在翻译、全部源和排序条件满足后才进入计算就绪队列，core执行阶段也检查全部源。所以后一轮可先翻译、再等前一轮累加完成；并不代表提前使用未完成的累加值。

Stage524基线保存的config确为`early_translation=true`、TQ=32、latency=32、II=1。旧测试`same_pair_true_RAW_both_halves`（`tests.cc:250`）同时断言后一条计算启动不早于前条完成、后一条翻译可早于前条完成；`address_GPR_dependency_not_ignored`检查地址生产者不能绕过。本次只阅读断言和既有Release通过日志，没有重新执行或把它称作新验收。

## 合并为什么出现

同链地址A、A+64、A+128等在未越过页边界时使用同一个4KiB映射。上一请求的walk尚未返回，后一轮只要地址已就绪就能请求该映射；`mmu.cc:501`起在L1 miss后按`(ASID, VA>>12)`加入已有leader。无需等上一条PIM计算完成后才取得其地址。4KiB页可覆盖64个64B步进位置，但并不意味着64个请求都会同时在途或全部合并；队列、指令窗口、地址依赖及返回时间仍限制重叠。

已保存Stage524统计为799712个PIM walk返回路径请求，其中305352个独立walk、494360个合并等待者，平均每个walk服务约2.619个请求；旧平均独立walk服务约97.56周期。合并者占walk返回路径请求61.817%，占全部24118272个PIM翻译请求2.050%，分母不能混用。这是有界提前翻译与同页局部性共同作用的一种模型结果。旧`stlb_misses`字段按每个请求最终返回路径计数，合并等待者沿用leader的walk路径；它们不一定各自执行了STLB查询。不能称为799712次独立STLB tag miss或799712次独立walk。

现存汇总未保存全部合并者的VA/周期配对，因此本次确认机制和依赖规则，不宣称逐笔重建494360个等待者的来源。若目标ISA另行规定“所有输入包括旧累加器就绪之后才允许任何翻译”，它与旧`early_translation=true`的假设不同，需要明确改为晚翻译并建立配套baseline；不能仅凭累加RAW存在就认定目前翻译重叠违反数据依赖。本次不改变这一硬件约定。

## 版本、校验与历史结果

Stage524冻结源码中的core.patch、pim_pipeline.cc、runner.cc、tests.cc、mmu.cc均通过原`SOURCE_SHA256.json`逐字节核对；core.patch为`f433132797744784d909330d7c87d1d8a4da77b39fb8be0f843e56016a9ea8c5`，pim_pipeline.cc为`5c997a33fbaf0772f336d6119f4d1adc57a5a5e14a7f655cce6e33a5361ed116`。历史二进制为`fc03f8fbbc276f6388ba5adbae959e90f1e47b2b5caa65e0fdedc79f60772e1f`。

本地原生审核副本gemv.S的SHA256为`e324dfe37356d975601e3e5d33e991dc5452ebb2f8fd2b30e22467cde6299fb4`，native_pim_trace.py为`8682095d8194bc42ce73660d58a7d46559914a0aecb2931a7555a303619111e0`。没有扫描、下载或重新hash大型trace/模型。原结果未覆盖，早期32周期模型与Stage535有界后端保持区分。本次无新的实验失败或修复；后续若要求逐请求归因，需要单独设计有限的时序诊断。

本条为先前[同页合并解释](2026-10-25-stage524-merge-mechanism.md)的循环依赖补充。仅将本条与CHANGELOG通过普通Git提交同步，不纳入其它工作区改动；网络失败时如实记录同步状态。

同步状态：本轮`git ls-remote`再次触发15秒低速超时，无法核对远端分支。本地已保存、GitHub未同步，未执行push或覆盖远端。该网络问题不涉及模拟器运行。
