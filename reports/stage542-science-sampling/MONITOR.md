# Stage542接续与监测

## 2026-10-31收尾状态

发布已核验到417d3f；应用工具已确认删除联合自动监测stage541，回执见../stage541-layer-sampling/milestones/closeout-publication-20261031.json。下述原“等待同步后删除”步骤已完成，不要重复创建监测或启动队列。

队列于2026-10-30T02:49:58Z（北京时间10:49:58）完成176正式＋4gate，10月31日全部回收、独立计数/小文件SHA/资源/权重验收完成。科学控制器和360个原子进程均已退出，按本目录命令扫描无残留。两种GESUMMV采样校准通过，ATAX/BiCG共6项收益误差未过阈值；运行完成不能写成全部校准通过。详情见REPORT.md与milestones/audit-20261031.json。

不再collect、prepare、deploy或重跑本队列。Stage541为已保存证据的安全终止状态，当前无实际进程；本轮日志同步核验后结束联合自动监测并保存工具回执。更大矩阵新采与7B剩余48项仍是未完成工作，不能自动扩大或从头重启。下文是原运行规则和历史身份。

服务器ROOT=/dev/shm/pim-stage542-science-20261030-v1，2026-10-30T00:48:36Z启动。当前launch.json记录控制器2495037/start_ticks153212040；PID只用于定位，必须读取/proc完整命令、start_ticks、PGID/SID。禁止再次prepare/deploy，不启动第二个控制器，不重跑已有case。当前版本launch.source_files给出所有服务器源码、配置/布局SHA；后续本地manage导出改进不等于服务器代码变化。

SSH别名pim-server，身份路径C:/Users/feiya/.ssh/id_ed25519_codex_pim_server，不读取密钥。只读执行本地`experiments/stage542-science-sampling/manage.py collect`，使用bundled Python。Stage542没有常驻本地collector，不能两个collect并行；不要混用Stage541的collect_once。collect只读远端小文件、核验SHA/原始计数/来源配对/资源并写本地CHECKPOINT/validation，既不启动也不修改模拟器。

同时独立读取state.json、resources-current.json、当前producer/simulator日志尾部、四条workload实际/proc身份和affinity。输入扫描序号增长证明在推进；active为空且status=passed表示结束，不能仅凭旧PID猜测。任一worker或资源失败会令本队列停止其他本轮worker；保存失败和残留证据，不自动重跑失败case或提高预算。导出/汇总的纯读取问题可修，必须保留原错误。

范围固定4条件×44正式=176，另4gate。CPU模拟器4/5/7/8，输入9/10/11/12；科学RSS＋RAM<2GiB、与Stage541合计<8GiB、MemAvailable≥32GiB、AS4GiB、swap0、RAM目录<128MiB、服务器持久新增0字节，gate900秒、正式7200秒、队列36小时。不得改模拟器、选轮、预热、尺寸、布局或旧任务；更大矩阵新采不能宣称已在运行。

四gate已经通过并本地复核。输入是既有真实40轮混合trace，完整测量32轮；第1/6/16/26/32轮代表首/末/三个内部分段，每样本前1/4轮预热。保留所有CPU控制、两GEMV、整张矩阵和全局VM。每组同输入、同布局、同warmup自己的baseline才可比较。新流SHA没有输出路径可直接配对，但它仍是运行流的SHA，源旧trace只核stat和旧捕获哈希。五单元齐全才加权原始计数，不平均速度比/延迟均值。记录负收益及未过阈值，不为通过改定义。

完成一个负载的完整四项或完整采样校准时写阶段记录；普通尚在运行不重复通知。按AGENTS.md只提交本任务文件，普通commit/push并远端核验，失败如实记录。4gate＋176正式全部独立验证、报告误差/收益和边界、无本轮进程残留及同步之后，本队列才结束。现有自动监测id=stage541已扩展到Stage541/542，必须等两个队列分别完结/安全终止后再结束监测，不能因为一边完成而漏掉另一边。
