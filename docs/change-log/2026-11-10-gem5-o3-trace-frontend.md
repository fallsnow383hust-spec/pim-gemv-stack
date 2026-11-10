# 原生O3/PIM通过，接入原32B ROI的trace前端

本文的源码、reference及evidence相对路径均属于独立仓库[pim-gemv-gem5](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/tree/codex/gem5-bootstrap)，本地位于C:/pim_gemv/gem5-extension。原项目只同步过程记录，不复制大trace或模型。

用户要求完成TLB/PTE、PIM与O3接入，并于本次工作中明确选择“保留原ROI，接入gem5 O3 trace前端”。目标仍是先建立gem5自身baseline及六Oracle，再研究真实PIM数据流；开发样本不记为正式32B结果。

## 已完成的原生验收

固定gem5 v26.0.0.0 / fed0e07e930fecf1e73dce94dd44e69a5bf70c46。o3-pim-v2构建成功，二进制SHA256为5190f00b9569edc1062695f9379ca0a5a8186fac17b65c271465eeb9fcae1b84。

原生标量x86与自定义PIM marker小核7/7通过：累加依赖、尾块、先前store、地址依赖、有限入口反压、分支取消、精确页故障。前6项正常退出并drain；故障项按预期报告0x700000，PIM未退休。反压项dispatchBlocked=574，先前store项orderWait=219，取消项accepted=2/retired=1/cancelled=1。相同二进制再次通过全部21项MMU协议测试。

证据：evidence/20261110/o3-suite-v2-results.json、mmu-o3-regression-v2.json。第一次小核运行的6项在最后线程syscall退出后的drain触发eventq空断言；保留o3-suite-v1证据，改用官方m5_exit活线程边界后通过。没有把预期fault的非零退出误计为普通成功。

这些是SE下的功能/接口验收。原生小核CPU翻译仍使用SE机制；PIM经独立计时研究MMU。它们不能证明完整AVX-512、LLM原生执行或gem5 FS模型成立。

## Trace前端实现

- 在固定上游O3 Fetch中加入可选PimTrace，产生StaticInst/DynInst，仍经过原有rename、IQ、LSQ、写回与ROB提交。默认原生路径不启用该前端。记录的分支路径及指令获取理想化，与旧输入范围一致；不是重新执行CPU数值语义。
- 保留源逻辑序号、原PC、寄存器读写依赖及地址。CPU多访存/跨64B行访问拆成依赖串联的微操作，逻辑工作量单独统计，不能用gem5微操作数与旧宏指令数直接配对。
- 有界保留尚未退休的记录，允许启动/内存顺序squash后按合成PC重取；退休顺序和逻辑序号不连续则失败。内部终止微操作不计入ROI工作与周期。
- CPU LSQ翻译通过PimCpuMmu转入与PIM共用的计时MMU，基线CPU/PIM都读取真实PTE；不会以普通SE的functional翻译充当页表遍历。
- PIM在dispatch预留有限产品槽；地址源通过O3物理寄存器记分牌确认，地址就绪后可先翻译/计算。IQ仍等待完整源依赖，再通知累加器就绪。保留旧bounded_pim服务代码的2组、96周期计算及间隔、16项组队列、每组2个返回槽、2条128B/10周期返回通道、4周期/II1合并。源码来源及SHA在reference/bounded-pim-source.json。
- 固定按矩阵基址PA的64B双通道交织路由，不挑空闲引擎。PIM数据供给继续理想化；trace模式不声称数值重执行。此前原生微核承担数值正确性验收。
- 操作审计改为有界近期记录，避免正式窗口逐条重写不断增长的JSON；总计数持续保留。

## 输入与可比性

转换器只读取所需原ROI，输入按原受验收的28个分块size/mtime核对，没有重新hash原始大trace或GGUF。5项转换器测试覆盖跨页字节覆盖、依赖串联、无访存依赖、地址溢出与保留寄存器冲突/未知事件拒绝。

开发前缀：原序号[492636170,492736170)，100,000条逻辑指令、100,096微操作、7,713条PIM。开发预热25,000条只用于门控，不能与原正式warm4配对。

完整layer-001/warm1已转换：原序号[516919283,544040850)，27,121,567条逻辑指令，其中预热19,027,196条，测量8,094,371条；总PIM1,712,640、测量PIM476,160。转换为28,201,694个微操作；压缩输入148,452,688字节。输入流明文SHA256 e3e1bfffb1770ab002fdc378cf27f4908c22952815937834a842dccd45f5c141。转换成功不代表已经仿真。

gem5系列采用独立的顺序物理布局：原156个虚拟区间共15,652,692页保持VA，数据从PA0x10000000按序分配；页表保留区[0x04000000,0x10000000)。**它与旧ChampSim布局SHA094768...不同，必须用同一新布局的gem5 baseline计算六Oracle加速比，不能沿用旧分母。** 原布局和旧结果保持不变。

正式配置拟采用48KiB/2MiB/16MiB Classic缓存、MSHR16/32/64及gem5原生双通道DDR4_2400_16x4，总物理容量64GiB。gem5 DRAM时序/替换/互连并非旧模拟器的复刻；源模型、原ROI和依赖相同不等于两模拟器周期一一等价。CPU store排序当前保守等待所有更早store完成，暂未复现旧地址消歧规则；正式资格须明确处理该差异。

## 开发失败与修复状态

trace-o3-v1因误用不存在的IsMemRef标志编译失败，改为IsLoad/IsStore。trace-synthetic-v1误用旧numIQEntries参数，改用v26的IQUnit(numEntries=64)。两次失败保留。

trace-synthetic-v2停滞：逐源readySrcIdx并不随IQ无索引唤醒更新，地址就绪检查失效；改为读取IEW所持物理记分牌。trace-synthetic-v3已退休13条逻辑指令/8条PIM，8条都在累加器就绪前启动计算，全部请求返回；但在最后逻辑提交之后直接exit导致drain缺少后续提交边界。保留证据并停止这个专属测试，加入不计入ROI的非推测终止微操作。

本记录初写时，trace-oracle-v4正在编译上述drain修复与六Oracle。L1/STLB/PWC仅强制PIM请求；PTE Oracle通过原生Cache派生类在指定层解析PIM PTE miss，保留更高层自然命中、目标层访问延迟和原生队列/返回路径。目标层强制命中不填充真实cache tag；CPU-only PTE与CPU数据始终走普通路径。MMU把walker容量等待与walk发起端口等待分别计数。

**本记录初写时，trace前端尚未完整通过drain验收，六Oracle尚未验收，正式32B结果仍0项。** 后续结果追加，不能依据这份实施记录启动重复批次。

## 资源与待办

编译仍为2作业/CPU200%/8GiB/零swap/3小时上限；开发仿真串行或在既有3模拟器lane上限内，单项1CPU/1GiB且有限墙钟/tick，主机内存和磁盘保留32GiB。未重启旧ChampSim批次。

待办：完成trace终止/回放/故障和六Oracle门控；用同一最终二进制回归21项MMU与7项原生O3测试；32B开发前缀计数/页覆盖/资源回收验收；冻结正式合同、输入/布局/配置/二进制哈希后启动完整ROI自身baseline及六Oracle。保留所有失败，完成与失败均同步本地和GitHub。

## 2026-11-10追加：trace drain通过，Oracle首次门控18/24

trace-oracle-v4二进制SHA256 b4c862acedb34e16ecfef11a6bb994c0530421888a89219672f70a0e2f989565。trace-synthetic-v4完整通过：13条逻辑指令、16个工作微操作、8条PIM、内部终止指令退休、保留回放条目和后端资源均为0，并完成drain。ROI区间[4500,986000]ticks，不含终止指令。

oracle-gates-v1为18/24通过：L1/STLB/PWC、所有CPU-only隔离项、上层自然命中项已通过。6个PTE强制命中/权限项失败于Packet::allocate重复分配已存在缓冲区，证据保存为oracle-gates-v1-results.json及failure-heads。修复复用原请求/缓存miss packet的已有缓冲区，不绕开断言或禁用检查。

trace-oracle-v5同时加入trace地址消歧：只等待与矩阵各列有效字节或向量范围重叠的较早CPU store完成；未知原生store地址保持保守。上文“所有更早store”属于此前实现状态，后续以v5验收为准。v5在本追加时正在链接。

完整ROI已部署到服务器inputs/qwen32b-layer001-warm1-trace-v1并独立核验传输：压缩流SHA256 d4a75c4fe412540346e272a825e76604045366cd7043e7315b949f7c22d7d414；新布局文件SHA256 cd33a4596bc906d3f7fa0f2395fa484df93b808741eb6d941e84fef8276a5e55。未启动正式矩阵。


实施检查点已同步至独立仓库分支`codex/gem5-bootstrap`，提交[591e82522d3d](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/commit/591e82522d3d2ec872cbd3136e87a43ee546e6db)并独立核验远端。该提交为开发候选及验收记录；不代表32B正式完成。


## 2026-11-10追加：最终二进制55项验收通过，准备冻结首个原ROI矩阵

trace-oracle-v6通过21项MMU、7项原生O3/PIM、24项Oracle和3项trace依赖/地址排序，共55项。3项trace检查包括地址先就绪/累加器后就绪、重叠旧store必须等待、不重叠旧store不等待；后两项明确验证v5的地址消歧修复。

原32B的100k开发前缀第一次遇到AddrRange字符串位置参数与交织关键字不兼容，修正为显式start/size。第二次在页表初始化失败：4KiB functional写跨越64B交织通道，SystemXBar不能确定单一目的地。trace-oracle-v7将初始化写拆成64B片段；只改初始化传输粒度，不减少PTE、改变页表布局或给计时cache预热。两次失败保留为trace-qwen32b-100k-v6及v6-r2。

**最终v7二进制SHA256：6c33f1c27204f150734c0d6f759b149ede04200599935231e624da4ff9be4486。** 它重新通过全部55项，见evidence/20261110/candidate-gates-v7-results.json。同一二进制、完整156区间/15,652,692页布局与双通道64GiB DRAM上的100k基线前缀也通过：100,000逻辑指令、100,096工作微操作、7,713 PIM、所有返回及资源回收守恒。13项本地Python检查通过。

新增run_roi_case/run_roi_matrix/deploy_formal_roi：正式合同固定源码版本、二进制/配置/布局/输入/receipt哈希、原warm及测量计数；必须核验55项及7种100k前缀在同一二进制/配置上通过，才可启动。每个case使用独占目录、不覆盖结果、不自动重试；owner最多3个1CPU/1GiB/零swap通道，单项墙钟6小时，主机内存和磁盘保留32GiB；SSH退出后由已启用linger的用户服务继续运行。owner记录实际服务状态与退休进度，不能只依据PID或launch回执判断运行。

首批范围为**layer-001/warm1的baseline及六Oracle共7项**，保留原27,121,567条逻辑工作、19,027,196条预热和8,094,371条测量，其中测量PIM476,160。它是完整的这个原ROI，**不是80层完整模型或全部旧32B窗口的完成**。PIM数据供给仍理想化，四级4KiB不可变页表、trace地址/依赖回放及自有PA/DDR4基线的边界不变。L2 TLB MSHR和walker容量均不因本次集成放大；后续资源扫描另行记录。此段写入时尚未启动正式7项，启动及结果在后续追加。


13:45现场核验：上述7种100k前缀（none、l1、stlb、pwc、pte_l1d、pte_l2、pte_llc）已全部通过，同一v7二进制、同一配置、原虚拟布局及新PA映射，均正常drain且terminal_retired=true、retained=0。所有小样本的formal_32b_results仍为0。完整原ROI首批7项具备启动资格；每项必须完成原测量窗口后才能记为正式结果。
