# 2026-11-11：neighborhood-aware接入ChampSim并检测原32B ROI加速比

## 用户目标、范围和比较规则

用户要求检测neighborhood-aware加速比。原实现仅完成独立MMU协议/固定延迟小核，本次将同一机制接入实际ChampSim O3/cache/DRAM runner，建立新的8/16 MSHR baseline与开启版本。首批范围为原32B layer-001/warm1的完整连续ROI，只运行两个新case；不恢复旧Oracle矩阵，不称为完整32B模型或全部窗口结果，也不改gem5或服务器硬件MMU。

两项使用同一二进制、同一四级4KiB页表布局和cache/DRAM/PIM配置，L1/STLB MSHR8/16、PTW pending4、walker4；neighborhood scan_width=1、scan_latency=1，仅enabled不同。关闭预取和Oracle，机制作用于共享CPU/PIM翻译。加速比定义为本次baseline测量周期/本次neighborhood测量周期，不能使用旧4/4分母或较大MSHR/单walker合成小核的结果。

## 实现、版本和来源

- 冻结基于reports/four-route-resume-20261108/pt5/source/native/champsim_stage3，以及已通过门控的experiments/neighborhood-ptw-20261111 MMU。source-manifest.json逐文件记录来源与输出SHA；当前canonical dirty目录、旧正式程序和结果未覆盖。
- 原型生成mmu.cc SHA为`221a65313c0d02d546c3e24c5eaca6b7765e748f3df249b4bee1f79a0be9cba0`；机制逻辑未改。新增Config.neighborhood、JSON解析和Pipeline到Model构造参数，默认关闭。runner-integration.patch SHA为`d055c78b45df149f151d9807cc445e132f25e73565e966674a61f80a438ada56`。
- 增加预热边界快照与测量差分的邻域计数、各层更新、原walker occupancy sum及memory line merges、最终MSHR/PTW资源归零和有效资源配置输出。峰值明确为全程峰值，未把全程peak相减当成测量peak。
- 沿用原64GiB双通道布局、bounded_v2计算/返回/合并与CPU/PTE共享层级。PIM矩阵/向量数据供给仍是原模型理想化假设，取指/已记录路径等边界保留，不宣称新增PIM操作数DRAM流量或原生数值执行。
- 新二进制2,686,736字节，SHA`42366a1acebc5a99e9d63ae087e129c6f7543154bb400f561c64791df4013738`。按原Ninja配方重编所有本地及ChampSim核心对象，避免Config/Model ABI混用；原配方及全部命令见evidence。

## 输入与预热/测量窗口

原逻辑区间[516919283,544040850)，共27,121,567条，另含1条原有分支lookahead。预热19,027,196条（PIM1,236,480），测量8,094,371条（PIM476,160、CPU7,618,211）。全部VA、依赖、矩阵范围和156段/15,652,692页的全局inventory保留。

新派生输入595,440,594字节，压缩SHA`b37d9ce9a0dcc418a977dbf198bee738eb6164fa8aec98f52b443c24f490d8aa`。解压后9,873,304,803字节，SHA`3db33dfaef8801927320bcf262a9405f7cc200da79690a6be76b0f3b3f25ddd1`，与旧已验收layer-001/warm1 producer.json完全一致。原trace只为本次输入生成读取，已有大输入未为日志重新hash；新输入及残留前缀不上传GitHub。

首次输入准备在19,000,000条时触及脚本沿用的小核384MiB临时cache限制，尚未启动正式模拟；保留input-failure.json和有效gzip前缀。重新核对前缀实际18,998,335条后，新文件复用此前缀并接续余下记录，形成合法双member gzip；派生输入限额改为768MiB，完整计数、连续seq、解压SHA及原文件元数据复核通过。没有缩短窗口、更改依赖或覆盖失败证据。

## 资源核验与开发验收

现场无旧simulator活跃，磁盘34,122,080,256字节低于32GiB，未直接启动。先将111项可重建gem5 .o缓存共539,897,280字节归档到本地；压缩归档192,597,827字节，SHA`3d0ad0f266d54266a6b3dcd7f9f184fccbe658d9a9850256a603cacb7f7213cd`，逐member大小/哈希验证后，服务器原路径改为指向RAM副本的链接。源码、最终程序、输入与旧结果未改；磁盘恢复到34,617,532,416字节。归档本地保存，重启后须先恢复这些构建缓存再增量编译，不据此推断实验进程仍活跃。

构建采用2 jobs/CPU200%/MemoryMax8GiB、零swap、禁止core、32GiB内存/磁盘保留线；完成用时41.60秒。通过既有O3/AMX/wide/Oracle回归、layout检查、19项bounded检查，以及真实trace小gate关闭/开启验证。两项均正常退出、翻译/数据请求返回平衡、MMU资源全部归零、相同布局、当前8/16配置，启用时实际发生邻域更新。

gate全程周期68,880→67,719；其自身测量窗口周期62,287→61,877，约1.006626×。全程与测量口径分开；上述小样本不作为正式32B结果。gate测量walker启动452→247，逻辑PTE458→250，MMU line事务264→250；queue等待样本均值24.12→0.0648周期，仅是该小样本。

## 首批正式运行及状态

neighborhood-speedup-20261111-v1独立目录，formal服务invocation为`99e251453135488bba836d0006b51320`。先baseline，再neighborhood，均单通道CPU100%/CPU6、每项7200秒、不自动重试。

资源沿用已有**32B专用**通道合同：LimitAS128GiB、MemoryMax=infinity、零swap，开始前MemAvailable至少50GiB，运行时内存/磁盘各保留32GiB；这是此前真实32B配方，不套用gem5小核的1GiB限制。历史该通道RSS峰值16,961,802,240字节，本次为单个模拟器，未增加并行度或宿主上限。owner逐0.5秒核验资源，异常时只终止具有匹配start_ticks的自身子进程。

已现场核验service active、真实PID/cgroup/起始tick、CPU时间持续增长、零swap；首次快照RSS约9.94GiB并进入trace仿真。PID只作为本次快照证据，后续必须重新核验。正式加速比需两项验收后追加，不能用“已启动”代替完成。

## 同日追加：baseline通过，开启版被磁盘保护中断；仅接续中断项

v1 baseline完整通过，测量29,471,587周期，实际用时1,184.31秒，RSS峰值16,773,267,456字节；原有validate_case统计校验器亦独立通过。输出SHA为`48c01e749a2cb2c32fac0907c6e7360a90fa703f2b4869103eff716ec71a0fa7`，相同布局和全部窗口/请求守恒已核对。

v1整个owner在2,256.48秒时因磁盘降至34,264,653,824字节（约31.91GiB）触发既定32GiB保护，终止自身开启版子进程。内存最低40,834,359,296字节、零swap；不是模拟器功能断言失败。此时开启版尚无完整输出，不能用其中途前缀计算正式加速比。完整失败回执和采样保存在evidence/formal-v1-closed.json，保留原目录与日志，没有覆盖失败或把中断记为通过。

先增加磁盘余量：另314项可重建.o缓存1,074,700,568字节经本地逐member大小/哈希验证后转存RAM，压缩归档385,031,686字节、SHA`e3d6807d23e409e80c4626cd41d4f9f0ead47570a66833ea03733d9382b20889`。两次合计425项、1,614,597,848字节，永久副本均在本地artifacts目录，GitHub仅保存元数据；RAM重复压缩包在本地验证后删除，RAM目标文件及原路径链接保留。恢复后启动时磁盘35,570,327,552字节、MemAvailable55,547,269,120字节。没有查删其他实验输入/结果，也没有降低32GiB运行保留线。

控制器增加启动磁盘至少33GiB的余量检查，保留运行期32GiB线；补充中断case退出元数据及显式--neighborhood-only接续入口。不改C++模拟器、模型配置、ROI、布局或预热定义。新目录neighborhood-recovery-r1硬链接复用已通过baseline及同SHA程序/配置，逐项验hash；新owner源码SHA`09da7b82385cf0d601259ca62e99d195432e28f11bea8dd865b3146e272ffba0`，formal invocation为`462c3a1ad4804106b2478ba5cd407cb0`。

重试仅运行开启版一个case，仍单CPU100%、CPU6、LimitAS128GiB/零swap/原宿主保留线；从相同完整预热起点运行，不把部分前缀拼成性能结果。baseline周期29,471,587及其输出保持原样，最终配对须待新开启版完整验收。该修复针对实际磁盘保护失败，不是无条件自动重试，也没有将旧已通过项重新执行。


## 同日追加：最终完整配对通过

仅重试中断的neighborhood项后，baseline与neighborhood均完成原27,121,567条退休，测量8,094,371条/476,160条PIM；全部翻译/数据请求返回平衡、MMU资源归零，相同布局SHA和8/16资源通过。使用原validate_case再次独立复核两项，原baseline输出SHA保持不变。

**本次正式加速比为1.008911906×，测量周期减少0.883319%。** 分母仅为本次新baseline，结果范围为四级、原32B layer-001/warm1单ROI，不能外推全部层、全模型或五级配置。

|测量窗口指标|baseline|neighborhood|
|---|---:|---:|
|测量周期|29,471,587|29,211,259|
|实际walker启动|243,746|161,524|
|逻辑PTE读取|244,770|162,081|
|MMU cacheline事务|165,681|162,081|
|LLC的PTE miss|29,899|29,899|
|总DRAM读请求（CPU＋PTE）|68,701|68,701|
|ROB头部translation周期|1,392,883|1,165,381|

neighborhood测量期扫描248,564项，更新83,911项，其中叶层完成82,222、非叶推进1,689；各自读取自己的PTE。全程候选峰值7，与L1 MSHR8下至多7个其他候选的边界一致，不是额外的16项GPU buffer。

少启动walker、逻辑PTE数量、MMU line事务、LLC miss和DRAM读分别列出，不能互相替代。原基线已有活动walk同line合并；全部DRAM请求还包括CPU数据，不能当作单独PTE DRAM统计。queue-wait样本数随实际walker启动减少而变化，不将其均值直接当作所有原请求等待改善的证明；满walker周期也不等于CPU停顿。slot_stalls未独立实现采样，不用其0值推断没有反压。

同一开启版重试前后的0/10M/20M退休前缀，模拟周期和状态逐项一致。C++程序与模型/输入未改，修复仅涉及空间和控制器；首次磁盘保护中断仍保留，合计3次模拟器启动、2个有效配置结果、1次中断，没有重跑已通过baseline。

成功重试的资源采样2,328次，最低MemAvailable39,281,696,768字节、磁盘35,544,907,776字节、最大cgroup memory16,334,155,776字节；两个有效case的RSS峰值16,773,267,456字节。首次失败的31.91GiB磁盘低点单独保留，未混写成整次运行始终高于32GiB。重试完成后现场service inactive/MainPID0，无继续运行的本次simulator。

完整结果在reports/neighborhood-speedup-20261111/RESULTS.json、evidence/final.json及SHA256SUMS.txt；失败在formal-v1-closed.json。原型小gate、正式单ROI与历史合成结果保持独立。PIM数据供给等模型假设仍按本记录前文，未加入压缩、预取、Oracle或改变资源定义以追求正收益。

流量解释：walker启动减少82,222次，恰与邻域叶层直接完成82,222次对应；逻辑PTE读取减少82,689次。原baseline已有79,089次活动walk的同物理line合并，因此后端事务实际仅减少3,600次（约2.17%），而非减少8万次DRAM访问。LLC的PTE miss仍29,899，总DRAM读仍68,701，较大的逻辑请求削减没有转化为同等内存流量或总周期削减。此结论来自该完整配对的计数关系，不凭walker满槽或位置缓存命中率单独判定瓶颈。
