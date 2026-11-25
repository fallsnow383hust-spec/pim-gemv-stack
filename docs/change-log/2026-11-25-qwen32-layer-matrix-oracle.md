# 32B 首层同窗比较和矩阵专用 TLB Oracle

用户要求沿用 32B 实际工作负载，对比 gem5 和 ChampSim 的基线、末级释放与矩阵 L1 TLB 命中 Oracle。选择双方已有完整记录的 `layer-001/warm1`，即第二 token 的完整首层。读段为同一捕获中的 `[516919283, 544040850)`，测量区间从 535946479 开始。预热 19,027,196 条、测量 8,094,371 条、测量 PIM 476,160 条。两边各用自身时序和基线。另用独立原生 Linux FS 重测单条 Q 投影的矩阵 Oracle。[gem5 源码与五项结果](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/320a6792a716470d9fe51f8e311401aa9c48647d/docs/change-log/2026-11-25-qwen32-layer-matrix-oracle.md)

## 建模合同

ChampSim 使用共享 PTW、四级 4 KiB、ITLB/DTLB/STLB MSHR 4/8/16、四项 pending、四个活动 walk、四项 PTW MSHR，保留四组定向 PIM 计算和真实计时取指翻译。基线和末级释放复用已验收同窗结果。新开关 `pim_matrix_l1_hit` 用既有 PIM 操作数角色选择矩阵 demand，先做真实的 L1 端口仲裁与 tag 查询，tag 缺失时从同一地址空间的映射取得正确结果。向量与 CPU 维持正常的计时翻译。保持同一四组流水线、输入的规范化投喂 SHA-256 `21aeab932ee7a9d1f4128ce74a7085350d32f2de3c309d8cf7472bc3f69430a5` 和相同物理布局 `9e4f0b0ef2afcc13d343559cfd94adb92f93c65c9f86042052a5f29e756a0eca`。

gem5 完整层模式走现有 SE O3 和研究 MMU。保留 DTLB/STLB MSHR 8/16、四级 4 KiB、四个 walk 和真实计时 PTE，使用理想取指入口、二组 bounded 后端及自身物理映射。两边都在自然最深 PWC 命中、末级物理读被接受后才释放。原生 FS 单条 GEMV 继续用 Linux 页表、真实取指、PWQ 4 槽和原地 PIM 操作数。使用真实映射作功能性 Oracle，不向 CPU 或 PIM 向量强制命中。[原生 FS 与同窗 SE 的机制定义](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/320a6792a716470d9fe51f8e311401aa9c48647d/docs/change-log/2026-11-25-qwen32-layer-matrix-oracle.md)

## 验收及失败处理

ChampSim 从 `77078cf28e58d35f569a5c5045f632da494a91f2` 的冻结构建输入新增矩阵开关。编译二进制 SHA-256 为 `5003f1349107554a758606bd8114fbbd3c0ca07f6f499dbdfb9329085cfb418d`。关闭新开关的短基线、短释放逐字段复现此前的冻结输出。短 Oracle 中矩阵有效命中覆盖全部探测，CPU 和向量的强制命中为零。

首次正式启动时，旧 campaign 的入口限制了试验目录和模式名，在仿真读取第一行之前拒绝新 Oracle 的独立目录。保留首次回执，改为调用旧 campaign 自带 SHA-256 验证的同一个采样投喂函数，继续校验完整输入、布局和计数。构建最多 2 核/8 GiB。正式 ChampSim 沿用单核/20 GiB、零 swap、主机 16 GiB 运行保留。gem5 新五项每项限单核/1 GiB、零 swap、主机余量 32 GiB。

## 实测结果

| 首层同窗 | ChampSim 周期 | 相对本基线 | gem5 SE 周期 | 相对本基线 |
| --- | ---: | ---: | ---: | ---: |
| 基线 | 18,570,262 | 1.000000× | 28,513,391 | 1.000000× |
| 末级释放 | 17,788,398 | 1.043954× | 27,629,879 | 1.031977× |
| 矩阵 L1 Oracle | 16,678,687 | 1.113413× | 25,912,519 | 1.100371× |

ChampSim 的末级释放及矩阵 Oracle 分别节省 781,864 和 1,891,575 周期，总周期分别减少 4.2103% 和 10.1860%。gem5 SE 分别节省 883,512 和 2,600,872 周期，减少 3.0986% 和 9.1216%。本窗基线绝对周期相差 53.54%，两种机制的周期降幅分别相差 1.11 和 1.06 个百分点。结论覆盖这个完整首层，同窗比较仍包含取指、PIM 后端、物理布局和缓存模型差异。

ChampSim Oracle 的 15,237,120 次矩阵 L1 查询全部有效命中，CPU 和向量强制命中均为 0。实测原始投喂、布局、原始输出哈希与三组验收回执逐项复核。gem5 FS 一条 Q 投影的矩阵 Oracle 从 975,764 降至 742,982 周期，节省 232,782 周期（23.8564%），两个数值结果均 5,120/5,120 精确。原生 FS Q 投影和首层 O3 回放各用自己的测量边界和分母。所有新服务已退出。[首层输入、两边验收和失败回执](../../reports/champsim-shared-ptw-32b-20261124/layer-matrix-oracle-20261125.json)
