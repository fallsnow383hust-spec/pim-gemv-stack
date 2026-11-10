# gem5计时MMU实现与O3/PIM接入

用户确认32B正式实验尚未启动后要求“做”。本次实际进入源码实现，保持先gem5自身baseline/六Oracle、后真实PIM数据流的顺序；正式32B结果仍为0，不将小样本测试冒充模型实验。

## 已完成验收

在独立gem5仓库实现PimMmu与测试器：PTE通过gem5真实timing port访问缓存/内存，返回后解析四级页表及权限；包含两级有限TLB MSHR、PTW队列、walker、位置缓存、同页合并、重试和资源回收。固定gem5 v26.0.0.0提交fed0e07e930fecf1e73dce94dd44e69a5bf70c46。

21/21协议测试通过。Cache拒收测试触发31次拒收、31次retry，32次PTE请求全部返回。分别限流时：L1 MSHR=1产生L1阻塞3290、walker等待0；STLB MSHR=1产生STLB阻塞3227、walker等待0；上游放宽至8/8、walker=1时出现walker等待3233和PTW队列阻塞9675。这些是小型人工工作负载，部分等待计数按多个条目累加，不等于32B全局停顿周期。

模型只支持不可变四级4KiB页表，A/D预置；非法地址、缺页、权限错误及不支持的大页/A位状态显式fault。它不是原生X86TLB或已完整复现旧MMU，未实现页表失效/A-D更新/完整x86异常，也未实施叶PTE绕过walker方案。21项测试及每次源码SHA见独立仓库evidence/20261110/translation-v2-suite.json和launch.json。

## 正在推进的O3/PIM部分

x86基础构建北京时间11:50:45开始、12:05:31成功结束。已有PIM_MICRO构建目录重新配置为BUILD_ISA=y、USE_X86_ISA=y、RUBY=n。新增PIM异步后端、双ZMM片段重命名、有限入口预留、CPU先前store顺序、squash后的晚到响应检查，以及IEW写回/ROB提交接入；已准备7项native标量x86小核。

该小核使用SE和独立PTE fixture；CPU普通SE翻译仍是功能路径，数据计算是BF16/FP32功能检查和96周期ideal-data后端，不代表完整AVX-512支持、FS或32B性能。当前PIM路径等待全部源寄存器就绪，尚未对齐旧32B的地址先行、partial-product与CPU merge流水。源码已写不等于O3验收通过。

首次MMU链接缺Packet模板定义头，补mem/packet_access.hh后通过。首次O3补丁编译遇到头文件不完整类型引用，改为.cc实现后启动第二次构建；失败证据和历史补丁保留。本条创建时第二次O3/PIM编译尚在进行，后续追加验收事实。

## 范围与同步

开发构建保持2作业、8GiB、零swap、CPU200%、最多3小时以及32GiB主机内存/磁盘保留线；小样本串行且有墙钟/tick截止。未启动旧正式批次，未扫描/复制/hash大trace或模型。旧结果仍可作为历史参考，不能用来当gem5加速比分母；新小样本与原ROI不直接可比。

独立gem5仓库分支codex/gem5-bootstrap已同步并核验提交273de21dbdad92c26a8ae1b6102d863382b5464c：[完整实现和阶段记录](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/273de21dbdad92c26a8ae1b6102d863382b5464c/docs/change-log/2026-11-10-translation-and-o3-bringup.md)。原项目使用codex/gem5-assessment-20261109独立发布工作树同步本记录，避免纳入其他未提交改动。
