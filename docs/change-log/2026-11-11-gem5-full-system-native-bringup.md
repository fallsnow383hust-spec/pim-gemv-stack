本文同步自独立gem5仓库；相对源码与evidence路径位于`C:/pim_gemv/gem5-extension/`。

# 2026-11-11：转入full-system主线，实际启动Linux和原生O3验收

## 用户目标和范围

用户追问“为什么不改做full system的模拟”，据此从仅评估转入实际FS实施。首先完成Linux guest启动、Atomic到O3切换、原生MMU权限/失效小核和BF16 GEMV数值检查；随后才接PIM FS翻译、显式操作数数据流和32B代表ROI。原SE七项、输入、结果及失败证据保留，不作为新FS分母。

本次配置启用真实X86Board Linux FS，CPU使用原生X86MMU，不加载PimTrace、PimCpuMmu、PimMmu或PimEngine。当前小核是原生CPU数值与MMU接口验收，不能称为FS PIM或32B正式性能结果。后续验收和失败在本文追加。

## 现场条件和可恢复存储处理

09:18（北京时间）现场核查：项目所在磁盘可用33,486,020,608字节，低于32GiB保留线873,717,760字节；没有本项目gem5运行单元。KVM设备存在但当前用户没有读写权限。gcc、mke2fs、debugfs可用。证据见evidence/20261111/fs-preflight.json。

为在原资源上限内推进，tools/archive_build_objects.py只选择本项目build/PIM_MICRO下可重建、非符号链接、单硬链接的.o文件。先流式归档至本地，再逐文件校验SHA256、大小及清单，所有文件验证后才移除远端副本；未动源码、最终二进制、原始trace/GGUF、正式结果和失败日志。

已归档369个对象，释放约2GiB。本地压缩包位于artifacts/build-object-archive/20261111-fs-f0/objects.tar.gz，762,542,826字节；文件/归档SHA和原路径、mtime_ns均记录于evidence/20261111/build-object-archive.json。处理后远端空闲35,633,590,272字节，回到保留线以上。**后续增量编译前必须恢复或重新构建这些对象；归档不是删除历史证据。** 本地归档受artifacts忽略规则保护，不上传GitHub。

## 已实现的启动和验收通路

- configs/fs_native_probe.py：X86Board、512MiB guest、单核；Atomic启动Linux，首次guest m5 exit切至2GHz O3。Classic L1I/L1D各32KiB、L2 256KiB，SingleChannelDDR4_2400；O3 ROB192和512物理FP片段用于匹配当前编译ISA寄存器命名空间。该配置是新FS开发原型，不追求与旧64GiB trace配置等价。
- workloads/fs_probe.c：无libc、无trace前端的原生Linux PID1。先报告guest uname，切O3后检查64页访存、mprotect只读页在fork子进程中触发SIGSEGV、恢复写权限及同VA unmap/remap。GEMV使用32×32 BF16输入、FP32运算、4KiB列stride，与独立整数期望逐输出核对；2轮预热、16轮测量。
- tools/build_fs_assets.py：无root/loop挂载创建32MiB ext2根文件系统，使用debugfs写入guest console设备节点。独立HOST_CHECK版本先在宿主验证程序逻辑；其输出不是FS通过证据。
- tools/run_fs_bringup.py：冻结二进制和源码SHA，限制开发墙钟，持续监测32GiB宿主可用内存/磁盘保留线，核对FS配置、guest串口、O3阶段、原生MMU统计和drain，满足全部条件才接受。
- tools/deploy_fs_bringup.py：独占目录及服务名，拒绝覆盖已有尝试，冻结二进制硬链接。单CPU100%/MemoryMax1GiB/零swap/禁止core dump，单次服务最多2100秒，其中模拟最多1800秒；现有资源上限不变。

## 内核、输入和版本

固定上游gem5 v26.0.0.0 / fed0e07e930fecf1e73dce94dd44e69a5bf70c46。复用已验证二进制SHA256 `9ea6b72803487e15fd3e6cf41d8f85a235f1076434ec4041b9ba37311a36ed01`，本次没有修改原生x86 MMU C++。

Linux 5.4.49来自[gem5官方分发](https://dist.gem5.org/dist/v22-1/kernels/x86/static/vmlinux-5.4.49)，26,557,912字节；与[官方旧资源清单](https://gem5.googlesource.com/public/gem5-resources/+/be861ad98424d943addd540205d1d4ad2456b367/resources.json)中MD5 60a53c7d47d7057436bf4b9df707a841一致，实际SHA256 `da3d5e7dbf696b977f635d1123e06b324af873183d90111101ced005dc64e174`。

v1自建root.ext2 SHA256 `2eceeee9737e1cfe9fc2f7b8256bc6f5ebdfcf1287d1f4b28c30def895b89581`；guest init SHA256 `7047ce8db7ce47c5b2c8559ebef08937108b6bfe986a73620c3ef2579037d37b`。详细构建命令和HOST_CHECK结果保存在该尝试assets/assets.json。

## v1启动和进度证据

服务pim-gem5-fs-native-f0-20261111-v1于09:28启动，invocation `314657b4deb04b11a7a2d39f4d572b55`。服务器目录fs-native-f0-20261111-v1。内核与ext2素材构建/宿主逻辑检查通过后，实际启动gem5，串口已报告Linux 5.4.49、内核命令行及E820 RAM表，证明进入Linux FS引导；尚未据此宣称完整启动或O3通过。

09:30及之后现场快照显示进程CPU时间和串口内容持续推进。采用固定源码init_signals.cc中支持的SIGUSR1仅dump、不reset统计：09:30:48统计显示约348,138,747条启动阶段指令、0.326737秒guest仿真时间，Atomic原生数据/指令TLB miss及cache中的walker请求均非0；O3 miss此时仍0，尚未进入O3阶段。统计文件为evidence/20261111/fs-native-f0-20261111-v1-stats-*.json。不能用服务active或历史PID代替阶段完成证明。

## 结论边界和待办

内核启动、切O3、原生MMU动态页表测试、CPU GEMV与PIM设备完整集成分别验收。当前FS guest地址由Linux分配，物理布局和缓存状态已不同于旧SE；未来任何FS Oracle须使用同一FS合同的自身基线。OS启动和Atomic阶段不计入测量，切换后须明确预热。新原型内存范围小于DRAM器件名义容量的警告已保留，本阶段只作功能/协议门控，不能据此给32B性能结论。

后续待办：完成并现场核验本次F0/F1小核，接入PIM的FS上下文、权限/异常和失效；再添加有限timing数据读取、数值及一致性验证，最后推进模型ROI。若当前尝试失败，保留失败并以新尝试名修复；不重跑旧SE通过项。

## 09:33追加：实际Linux＋原生O3/MMU门控通过

fs-native-f0-20261111-v1已完整通过，退出码0、drain完成。素材准备和仿真总墙钟约311.8秒；系统服务日志记录约858.7MiB内存峰值。证据见evidence/20261111/fs-native-f0-final.json，包含最终result、实际config.ini相关节及SHA、完整guest串口、原生MMU统计和资源最低值。

|阶段|实际结果|
|---|---|
|Linux用户态|guest uname报告Linux 5.4.49，进入自建/init；与HOST_CHECK的宿主7.0内核输出分别保存|
|Atomic→O3|在tick1,738,520,873,000切换，活动CPU路径board.processor.switch.core，MMU为X86MMU|
|原生MMU小核|64页读写、mprotect只读后fork子进程写入触发SIGSEGV、恢复写权限、同VA unmap/remap通过；MADV_NOHUGEPAGE成功|
|GEMV|32×32 BF16输入、FP32计算和独立整数期望逐元素匹配；2轮预热、16轮ROI均通过|
|预热/ROI|O3预热结束tick1,739,192,617,000；ROI结束tick1,739,407,158,500；启动/Atomic和预热未混入该ROI|
|运行配置|Root.full_system=true，原生X86MMU/TLB；配置中没有PimTrace、PimCpuMmu、PimMmu、PimEngine实例|
|退出与资源|正常m5 exit，原生O3 drain完成；服务已inactive、无剩余本次进程|

原生O3预热及MMU小核阶段，DTLB读miss1,022、写miss5,237，ITLB执行miss24；统计reset后的GEMV ROI有DTLB读miss5。此前SIGUSR1 dump的O3统计为0，与切换前阶段一致；不能将Atomic阶段miss混充O3。61次资源采样的宿主最低可用内存59,961,532,416字节、最低磁盘35,605,667,840字节，均高于32GiB保留线。

串口保留ACPI/legacy IDE提示，模拟器保留fninit/fwait未实现、DRAM名义容量与512MiB映射不匹配等警告。这些门控只验收所选Linux/标量SSE路径和指定MMU行为，未证明完整x87、AVX-512、多核shootdown或任意Linux程序兼容。当前阶段仍无PIM设备、PIM数据争用或32B FS性能结果。

FS已从评估转为实际可运行主线。后续将基于这个原生FS参考接入PIM翻译/异常/失效及显式数据流；不把旧SE的1.552×作为FS预测值。新增rootfs/guest VA和内存系统均使用新的实验定义，未来正式FS Oracle另建匹配基线。


FS源码、输入构建工具及实际Linux/O3验收证据已同步独立仓库分支`codex/gem5-bootstrap`，提交[554527209095](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/commit/5545272090953e1289a49db60bfd60e7b51ed91a)，远端已独立核验；当前通过的是原生CPU/MMU小核，PIM及32B FS尚待实现。
