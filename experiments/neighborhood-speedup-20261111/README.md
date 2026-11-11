# Neighborhood-aware在实际ChampSim上的配对测量

当前范围为32B原layer-001/warm1，四级4KiB页表，L1/STLB MSHR8/16、pending4、walker4；与开启版本使用同一二进制和布局。机制来自相邻目录的已验收MMU原型，扫描1项/周期、延迟1周期，CPU/PIM共享生效，预取和Oracle关闭。原32B输入的明文SHA保持完全一致，新的baseline作为性能分母。

prepare.py冻结源码、增加默认关闭的JSON接口与测量窗口计数；build_remote.py重编所有受ABI影响的对象，并执行回归及真实trace小gate。source快照、源码SHA及接入补丁保存在reports/neighborhood-speedup-20261111/。这些工具不覆盖旧正式程序或重跑已完成项。

input.py第一次触及384MiB临时缓存限额，失败及有效前缀保留；resume_input.py核对前缀、接续原ROI，派生文件限额768MiB。两个gzip member合起来的明文和旧已验收输入完全相同。原始trace、派生输入和可重建对象归档均仅本地保存，不上传GitHub。

start.py仅启动baseline/neighborhood两个新case；run_remote.py单通道、沿用32B专用128GiB地址空间限制/零swap/50GiB入场与32GiB运行保留线。不能将此预算写成gem5小核的1GiB预算。已有formal.once拒绝重复启动，失败不自动重试。status.py只读现场状态，collect.py用唯一标签保存证据，禁止覆盖已有回执。

开发gate的全程周期与测量周期分开；正式结果仅在两项均通过退休/翻译/数据守恒、布局SHA及资源归零后计算。少发逻辑PTE、少启动walker、MMU line事务、cache命中和DRAM请求分别报告；不把满walker周期当成CPU停顿，也不把此单ROI外推为整个32B模型。

本次为恢复磁盘保留线，将111项可重建gem5 .o缓存校验归档到Windows并保留RAM副本，原路径为符号链接；服务器重启后需要从本地归档恢复再进行gem5增量编译。最终模拟器、源码和既有实验结果未移动。

v1 baseline通过29,471,587周期；开启版被32GiB磁盘保护中断，失败及采样保留。space_recovery.py另归档314项可重建缓存，增加磁盘余量；recovery_start.py在相同模型/输入上只接续开启版，硬链接保留原baseline。run_remote.py新增启动前33GiB磁盘余量检查，运行保留线仍32GiB；--neighborhood-only需验证retained-baseline.json与原输出SHA。status.py/collect.py加--recovery读取该独立目录。两次对象归档均有本地永久副本，RAM重复压缩包验证后释放；重启恢复缓存的要求不变。
