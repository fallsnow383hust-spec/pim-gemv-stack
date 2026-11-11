本文同步自独立gem5仓库；源码与evidence路径位于`C:/pim_gemv/gem5-extension/`。

# 2026-11-11：接入PIM的Linux FS原生翻译与计时操作数接口

## 用户目标及本次行为变化

用户指出上一轮只验收CPU/MMU，要求立即开始PIM FS接口。上一轮F0的Linux5.4.49启动、Atomic→O3、CPU权限/重映射和CPU GEMV通过记录保留；本次直接修改PIM引擎和原生O3桥接，进行真实Linux guest PIM小核验收。不会把CPU小核或HOST_CHECK当成PIM通过，也不会将本次开发门控称作32B正式性能结果。

修改前：PimEngine必须绑定SE Process及研究PimMmu，用预置页表翻译，数值操作数通过sendFunctional读取。修改后新增显式native_fs模式：不创建Process/PimMmu/fixture，从发出指令的DynInst取得ThreadContext，调用该线程原生MMU的translateTiming；使用原生Fault对象向O3完成队列返回异常。正常模式只接收cacheable RAM，设备/不可缓存映射被显式拒绝；旧SE/trace路径继续保留原定义。

## 源码及资源定义

- src/pim/PimEngine.py、pim_engine.hh/.cc：原生翻译待返回槽4、每周期最多提交2个翻译；4个操作数读取槽（包括等待retry的包）、每周期最多1个新64B读取；每个命令最多66条cache line的有界数据缓冲。操作保留至翻译、阻塞包和响应全部返回；取消后不写回寄存器。
- src/pim/pim_o3.cc：原生指令传递真实TC/PC，保留地址/累加器依赖、旧store等待、有限dispatch reservation、IEW完成及ROB异常/提交；FS页故障保留x86原异常类型，不改成SE GenericPageTableFault。
- configs/fs_pim_probe.py：保持F0的单核2GHz O3、512MiB guest和Classic 32KiB L1I/D、256KiB L2、DDR4_2400原型；PIM作为CPU缓存之外的coherent SystemXBar请求者，通过1ns、单请求/单响应槽Bridge连接，实际读取脏CPU缓存或DRAM，并强制覆盖拒收/retry。引擎队列2项、两个96周期计算槽。该Bridge和资源设置属于功能原型定义，不用于预测32B性能。
- workloads/fs_pim_probe.c与fs_pim.S：真实Linux PID1发出原生marker ISA；32×32矩阵列起点距页尾32B、向量距页尾16B，覆盖完整跨页数据；17×7尾块与两次累加、旧CPU脏store、8个独立命令、错路径取消、PIM首次触页引发Linux缺页并重试、PROT_NONE子进程SIGSEGV、mremap将不同已驻留物理页移至同VA。单独HOST_CHECK仅检查guest程序与整数期望逻辑。
- tools/build_fs_assets.py复用已经SHA校验的官方Linux5.4.49内核，重新生成小型ext2；固定上游gem5 fed0e07e930fecf1e73dce94dd44e69a5bf70c46及既有x86/O3 marker补丁不变。新二进制和输入SHA随构建/运行回执保存。

计算延迟仍是有限的96周期抽象；真实计时数据读取完成之后才开始计算延迟。不是完整DRAM内部PIM电路、bank内计算或AVX-512实现。当前FS范围是单核、该原生marker小核及只读正常RAM操作数；多核并发写、任意进程间扩展寄存器保存恢复和32B运行合同仍需独立验证。

## 构建与现场证据

先现场确认F0服务已inactive且无残余本次进程，不能靠历史PID判定仍在运行。为保留32GiB磁盘/内存底线，将上次归档的369个可重建对象逐文件SHA核验恢复至/dev/shm/pim-gem5-objects-20261111-p1，再在原build位置建立符号链接；总2,146,805,408字节，未恢复到空间紧张的根磁盘。原归档仍保留于Windows。

tools/link_compact.py在RAM临时区链接完整ELF，再以strip --strip-debug生成运行副本并原子替换build目标；旧冻结二进制的硬链接不被打开覆盖，完整ELF保留以供校验归档。源码、旧正式结果、旧最终二进制及失败证据均不删除。

构建fs-pim-p1-build-20261111-v1已实际启动，service invocation 9d8619c25a2f4145bb0b38d72c931c28；仍限制2 jobs/CPU200%/MemoryMax8GiB/无swap/禁止core。开发模拟仍每通道CPU100%/1GiB、最多3通道，宿主可用内存和磁盘各保留32GiB。不启动或重跑旧正式矩阵。后续结果及失败追加于下。

## 可比性和未完成项

FS原生MMU、guest动态页表、真实数据流、PIM总线位置及缓存已改变；旧SE七项结果只能作为历史定义，不能作为本系列加速比分母。此前CPU-only F0是接口参考，不是同工作量PIM性能baseline。当前正在编译/开发验收，尚未根据源码变更宣称PIM FS通过。下一步须取得实际guest串口、config.ini、原生MMU统计、PIM timing请求/响应守恒、数值与异常检查、资源及drain证据；正式32B另需可运行输入和匹配FS基线合同。

## 10:27—10:35追加：构建通过、装配失败修复及共享接口回归

v1构建正常完成，墙钟282.1秒。完整ELF大小1,006,010,128字节，SHA256 `f5fe8aa3b478d6d002904d5571c436a8b0ce6030075a69b1d2b39a11aba82015`。但SCons忽略未注册的LINK命令行覆盖，未走初版RAM链接包装；现场读到根磁盘空闲34,361,360,384字节，仍高于32GiB但仅约1.55MiB余量，因此未在该余量下生成guest镜像。

tools/compact_completed_build.py先复制新ELF到RAM并逐字节SHA校验，确认新build目标只有一个硬链接，再用strip --strip-debug生成运行副本；未打开修改旧F0/G3冻结链接。首次压缩检查把自身systemd单元当成竞争任务而提前拒绝，未改二进制；v2显式排除且只允许自身单元后通过。运行副本68,864,472字节，SHA256 `e221550fa8f26a5b40be8139d9fef299d8d4adb43e41221b0f0cde6d8ccef2b3`。失败和成功回执分别保存在evidence/20261111/fs-pim-p1-build-v1-compaction*.json。

之后将包装改为由受支持的LINKFLAGS_EXTRA=-B<dir>选择ld，并新增独立微型ELF的真实gcc/ld调用检查。该检查已通过，完整/去调试副本均可执行；它验证工具接线，不是FS或PIM性能测试。v1成功gem5本身使用事后校验压缩路径，没有冒称走了修订后的RAM链接路径。

FS门控v1在SimObject装配阶段失败：显式system=board在board尚无父对象时将board收为engine子对象，形成循环。该尝试尚未启动guest；HOST_CHECK通过不能替代FS通过。修正为既有Parent.any解析后，以独立fs-pim-p1-20261111-v2启动；invocation 01957151ff9e47648a4d78925f6ebf7e，实际串口已进入Linux5.4.49内核。旧失败目录保留。

对同一新二进制运行7项SE/O3功能回归，7/7通过，包括累加器依赖、尾块、旧store、地址依赖、队列反压、错路径取消，以及预期失败的精确缺页（返回-6且fault/retire审计符合预期，core被禁止）。证据fs-pim-p1-se-regression-result.json。该回归只检验共享接口兼容性，不重跑旧正式ROI，也不算FS通过。

原生FS入口的translation_slots=4表示PIM未完成翻译上限，**不是4个硬件walker**。此次复用CPU原生X86MMU/DTLB与原生walker，未宣称已实现旧研究模型的独立两级TLB/MSHR，也未接PIM专属六Oracle；后续需保留请求归属并独立验收。

## 10:37追加：实际Linux FS PIM验收通过

fs-pim-p1-20261111-v2已正常结束，退出码0、drain完成，服务inactive、MainPID=0。完整证据位于evidence/20261111/fs-pim-p1-20261111-v2-final.json，装配失败证据位于同目录v1-final.json。v2素材准备和仿真总墙钟306.7秒；服务记录内存峰值287.7MiB。61次资源采样最低可用内存56,672,382,976字节、磁盘35,295,006,720字节，均高于32GiB。

|验收|实际结果|
|---|---|
|真实FS/O3|Root.full_system=true；Linux5.4.49，tick1,738,607,463,500从Atomic切O3；活动CPU board.processor.switch.core，原生X86MMU|
|PIM接线|PimEngine.native_fs=true，mmu/process均Null、fixture为空，CPU.pim_engine连接真实引擎；无PimCpuMmu、PimMmu、PimTrace实例。page_table_root旧参数在native_fs分支不使用，翻译取真实TC的guest页表上下文|
|数值/依赖|32×32 BF16、矩阵与向量跨页、17×7尾块、两次累加、8个独立命令结果逐元素匹配独立整数期望；旧CPU脏store修改确实被PIM读到|
|Linux异常/失效|PIM首次访问尚未驻留的两个数据页，原生#PF经ROB提交进入Linux并重新执行；PROT_NONE子进程的PIM读触发SIGSEGV；不同已驻留物理页mremap到原VA后PIM读取新值|
|生命周期|accepted=completed=24，成功retired=19；3个fault完成指令、2个取消操作均未成功退休；没有剩余操作、reservation、原生翻译或数据包|
|原生翻译|526次PIM页面翻译提交，103次延迟；待返回峰值4。5次翻译请求返回原生fault，分属3次fault指令完成，不能把5解读为5条架构异常指令|
|计时数据|961次64B请求、961次响应，共61,504字节；functional_data_bytes=0；1898次拒收/重试，待响应/重试包峰值2（配置上限4）|
|有限队列|操作峰值2（上限2），dispatch_blocked=11,154，旧store等待351周期；错路径取消2项，无被取消结果退休|
|实际DRAM|测量段4次PIM共264条64B读，DRAM按pim_engine归属记录numReads=264、bytesRead=16,896；不是只有审计中的延迟计数|
|预热/测量|tick1,739,566,512,000结束功能/预热并reset统计，tick1,739,670,882,500结束4轮小核测量；启动、Atomic、异常小核和预热不混入该段|

961条读取数与工作量一致：14个完整块各66条、两个尾块各15条、两次单页重映射各2条、首次零页跨页操作3条（两个VA映射同一零页但使用两个不同物理line）。所有成功退休操作满足翻译完成→计时数据返回→计算启动→完成，计算延迟仍是显式96周期模型。该检查证明此原型数据链路不是ideal-data供应，不构成32B性能结论。

v2 root.ext2 SHA256 `97afd30b86443dbd78ea6bb3cd8ccbc0e3289ecf6b22fceb593abf15f2486191`；guest init SHA256 `ff9a956360e382bf725c6a060fe66f3675841b43b97d92bbc16a923e2030ed46`。内核SHA与F0一致；完整源码/编译命令/配置SHA见运行回执。完整调试ELF也已流式归档到Windows，解压SHA核验通过；本地artifacts/build-binary-archive/20261111-fs-p1/gem5.opt.full.gz与摘要清单fs-pim-p1-binary-archive.json保留，不上传二进制。

仍保留DDR4名义容量与512MiB映射不匹配、fninit/fwait未实现、ACPI/IDE等警告。仅所选单核Linux/标量SSE/自定义PIM marker路径通过；没有宣称完整AVX-512、多核一致性、任意任务切换保存所有扩展寄存器或DRAM内部bank级PIM已经建模。README和AGENTS的过时阶段描述已随实际验收更新。

后续：为32B选择可在guest执行的代表GEMV/ROI和工作集、页策略与自身FS baseline；PIM专属Oracle、独立两级翻译资源以及模型数值输入分别接入。本次已完成用户要求启动并落实的PIM FS接口及真实计时数据读取；正式32B FS结果仍为0，未启动新正式矩阵或提高资源上限。旧SE与F0通过结果、v1失败均保留，禁止为写日志重跑。

收尾现场核验所有pim-gem5服务均无运行项；旧F0冻结二进制SHA仍为9ea6b728...，与修改前一致。build目录仍含360个有效的RAM对象链接、没有断链；这些是可重建编译缓存，服务器重启后应先按校验归档恢复/重建再增量编译，不能把断链当作源码或运行结果丢失。正式运行副本、guest资产和结果均保存在磁盘，不依赖RAM对象缓存。最终状态证据fs-pim-p1-final-state.json。


PIM FS源码及实际通过/失败证据已同步独立仓库分支`codex/gem5-bootstrap`，提交[4f0e3a321036](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/commit/4f0e3a3210364c6afff629db68181183e443903d)，远端已独立核验。当前通过FS原生MMU及计时数据PIM小核，正式32B FS仍0项。
