# gem5基础构建完成与通用内存计时验收

用户要求核实gem5实验进展；已确认的顺序仍是先32B六Oracle对照和资源扫描，再引入真实PIM数据流与争用。此前状态为基础编译进行中；本次现场确认构建完成，并补充一个有界的小样本验收，没有启动正式模型矩阵。

## 实际结果

北京时间2026-11-10 10:19:53，r2基础构建正常结束，耗时约59分22秒、returncode=0，日志末尾为`scons: done building targets.`。固定gem5 v26.0.0.0提交`fed0e07e930fecf1e73dce94dd44e69a5bf70c46`，PIM_MICRO配置BUILD_ISA=n、RUBY=n；它不是x86/O3实验二进制。源码归档SHA256 `d7e2d13c9aaa1544be3ffdb62729fc699aaedbed9ec7b75446ecadfef633e081`，产物790,890,904字节、SHA256 `137531a877817eb4ee90cfb08987a4ad9515b13463a10116c1c2d07f243c7fa8`。构建仍遵守2作业/8GiB/零swap/CPU200%与32GiB主机保留线。

11:22:28执行新增memory_smoke.py，MemTest经16KiB/4路缓存与总线访问64MiB SimpleMemory，2GHz、内存延迟50ns、Cache MSHR4/每项目标8；关闭functional/uncacheable/atomic访问。读数上限1,000、tick上限100,000,000；服务限制1核、1GiB、零swap和60秒。启动前主机可用内存61,804,044,288字节、磁盘39,479,361,536字节，均高于32GiB保留线。

测试完成读1,000次、写578次，缓存miss1,424、内存响应读1,422/写回462；在20,719,000 tick因`maximum number of loads reached`正常退出，进程和仿真退出码均0。服务耗时228ms、内存峰值26.4M、swap0。本次只验收通用缓存/内存timing请求与返回，不是PTE、TLB、PIM或模型仿真，也不宣称在退出时所有在途请求已经drain。验收校验配置SHA为`8a4917ff4d0c460880107621f6c74c1cead56f1145cc8994cdd2673f793b55bd`，并确认读写计数、实际缓存/内存活动和提前于tick上限正常退出。

## 失败证据与结论边界

`gem5.opt --version`探测返回2，因为固定版本不支持此选项；随后从成功执行的横幅确认26.0.0.0。这不是编译失败。依赖缺失导致可选PNG/HDF5/protobuf/Capstone支持关闭，缺pydot只影响拓扑图输出；这些能力没有计为通过。先前首次构建被用户服务管理器退出打断的证据保留在前一记录，修复后本次现场Linger=yes。

**当前PTE微测试0项，PIM/MMU及O3接入未完成，32B gem5 baseline/Oracle结果0项，没有正式gem5模型实验在运行。** 下一步仍是最小PTE计时请求链路，验证多级读取、合并、有限MSHR/walker、retry/backpressure、故障和资源回收，再推进PIM/O3及单ROI对照。应分别记录前级MSHR阻塞与walker排队，避免忽略用户指出的前级并发限流。

没有修改旧Oracle、页表布局、地址模型、预热/测量窗口或性能基线；旧32B的14项baseline/61项Oracle仍属于原模拟器，不能作为gem5加速比分母。未重启其他旧批次，未扫描、复制或hash模型/大trace。

## 保存和同步

本地小型证据在reports/gem5-assessment-20261110/latest-build-status.json、memory-smoke-acceptance.json、gem5-smoke-publication.json。完整配置、stdout/stderr/config.ini/stats.txt和CLI失败探测在独立gem5仓库evidence/20261110/。

独立gem5仓库分支`codex/gem5-bootstrap`已普通提交/推送，远端核验提交`5db3699ebb3db57a2a810fde73ab8706561b8a1d`。[完整构建和验收记录](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/5db3699ebb3db57a2a810fde73ab8706561b8a1d/docs/change-log/2026-11-10-base-build-and-memory-smoke.md)。原项目使用独立发布工作树的`codex/gem5-assessment-20261109`同步本记录，避免纳入主工作区其他未提交变更。
