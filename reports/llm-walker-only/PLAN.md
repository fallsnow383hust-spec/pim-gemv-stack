# 仅扩大walker数量，预注册范围

用户2026-11-04要求后台增加walker-only消融。两个正式case：1.7B、7B各自完整第5层，连续前1层预热；仅walker从4增加到16。L1 MSHR=4、STLB MSHR=4、L1 TLB=64项/4路、STLB=1536项/6路、PTW队列4、PTE并发槽4、访问/填充端口1、4KiB页和全展开页翻译保持。

比较基线为reports/llm-translation-queues/raw/{model}-base：测量周期6,684,664和14,651,900。冻结源与观察器保持，与Stage541同输入同物理布局的原始measurement精确匹配已验收。此次不重跑完整baseline；3项短窗为stock原配置、观察器原配置、观察器walker16，只检查构建和观察口径，不计正式结果。

待检验假设：两级MSHR仍各4时，独立遍历数量受上游限制，增加walker可能无法增加实际并行数。结果不预设为0。记录周期、独立PIM遍历数、实际walker峰值、walker忙周期、关键最后页各段等待、原始完整输出、逐页分段守恒、输入/地址布局。峰值是预热加测量的峰值，其余测量口径以原输出为准；饱和周期会随配置门槛变化，不能把饱和消失当性能收益。

用两个不重叠物理核对8/9、10/11并行。现场32B模拟器CPU6、控制器CPU2，未操作其进程；预检整机可用约48GiB。新RAM目录/dev/shm/pim-llm-walker-only-20261104-v1，服务同名，8GiB任务RSS加RAM上限、RAM<512MiB、MemAvailable>=32GiB、单缓存<384MiB、AS12GiB、MemoryMax7400MiB和任务swap0。加载动态准入；所有实际身份核验start_ticks/命令/PGID/SID/affinity。每case及服务12h上限，不扩大32B或历史任务范围。

输入只用已授权smollm17-layer-005.jsonl.gz（93,931,859字节）与qwen7b-layer-005.jsonl.gz（191,608,582字节），源自Stage541小层输入。既有大文件不重hash，仅依据既有receipt，传输后的新RAM副本核验SHA。源、配置和输入摘要详见manifest.json/build.json。独立归档小证据并验收后才释放本轮新RAM；失败保留证据，不自动重跑。
