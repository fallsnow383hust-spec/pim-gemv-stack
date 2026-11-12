# 2026-11-12：gem5自然PWC末级命中提前释放walker Oracle

用户要求测量自然PWC命中后仅剩末级时立即释放PTW的效果。研究MMU新增默认关闭开关，释放发生在PTE发起前；原L2 MSHR承接发起、cache拒绝重试、返回与检查，沿用有限端口/完成宽度，PTE仍经计时cache/DRAM。应用于CPU/PIM所有符合条件的翻译，保留冷walk流程；不与强制PWC命中Oracle混合。

计划按原32B layer-001/warm1四级8/16、pending4/walker4运行baseline、既有cache接受后handoff、新pwc_release三项，用同一新二进制的新baseline配对。关闭压缩，输入/布局/预热/测量不变；旧结果不重跑或覆盖。handoff适用所有walk，新Oracle仅自然最深PWC命中，不能将两者差异完全归因于释放时机。SE研究MMU、理想PIM操作数，不属于原生FS性能。

沿用构建2线程/8GiB、模拟最多3lane及每条CPU100%/1GiB、主机内存/磁盘32GiB保留线、新任务33GiB准入、每项6小时。已完成现场资源核查，正在实现及验收；新正式结果0项。版本、来源、小测试/正式结果、失败及发布状态随后追加。详细记录见`gem5-extension/docs/change-log/2026-11-12-pwc-leaf-release-oracle.md`。

## 验收与正式启动

新二进制SHA256 `766e3a97e50399f22ad62ee74c4de7043cb234d3df89d7241eb257aa577c51ec`；固定上游`fed0e07e930fecf1e73dce94dd44e69a5bf70c46`，正式冻结源码`3b2e7941345c0a2a119368dda810a35797b2c74f`。212项有效服务器门控、13项本地单元测试通过；其中30项新协议逐fixture/二进制/原acceptance核对一致后复用。首轮取消控制的模拟器结果正确，Python验证器缺读默认walkers字段触发KeyError，补齐该fixture后仅重验取消两项，原失败及SHA保留，核心未重编译。

正式合同SHA256 `b4ebeeeac9c0befbc64287a259e630c6ecf8e8bf3381c702755d968b91adc8f1`，series `g6-pwc-leaf-20261112-v1`，按2lane先跑baseline与pwc_release，再跑handoff，不扩大原最多3lane上限。现场发现其他用户gem5.fast负载，不操作其任务；主机保留线不变。初步旧preflight只筛选本项目gem5.opt，其无进程结论不能外推整台服务器。

首两项实际config.ini已核验26项profile及3项设计开关，full_system=false、page_levels=4、L1压缩及其他Oracle关闭，输入/布局/原ROI不变。新Oracle并未提前绕过walker入口：仍先取得walker再查PWC，命中最深非叶位置时才交接给L2。正式任务现场有持续退休进度，目前尚未形成完整结果。源码及门控已普通push至`codex/pwc-leaf-release-20261112`，结果完成后追加复核及最终发布版本。

## 首对结果（第三项对照待收尾）

baseline与新Oracle各正式运行一次并通过worker验收，28,513,391→27,629,879周期，1.031976687×，周期减少3.0985862%。同ROI内walker平均持有45.453→2.923周期，容量等待事件8,195,203→98,068；PTE逻辑读244,793→244,766近似不变，cache拒收2,920→4,464。该结果支持提前释放能缓解walker等待，但总周期收益约3.10%，不能将阻塞事件减少直接当作CPU stall减少。handoff对照仍在运行，完整独立复核与最终发布随后追加，首对不重跑。

## 最终独立复核与资源中断

核心baseline/Oracle两项完整通过独立复核，**1.031976687×、周期减少3.0985862%**。两项都完整退休原27,121,567逻辑/28,201,694 uop/1,712,640 PIM、测量476,160 PIM，原布局15,652,692数据页/30,669页表页不变，正常退出/drain，提交/PTE/末级交接守恒，无非取消翻译错误或剩余请求。三个已启动项的实际26项MMU profile及3项设计开关均匹配。

额外handoff在预热约16,300,000条逻辑退休时，因外部负载持续增长导致主机可用内存低于32GiB，owner触发`host_reserve_below_32GiB`停止。计划3项、有效2项、资源中断1项；未到测量ROI，不计加速比，未自动重跑或提高上限。原owner active字段留有被停止unit的旧名称；现场进程及systemd均确认本项目已无模拟进程。服务器另存独立`reviews/g6-pwc-leaf-20261112-v1/REVIEWED_STATUS.json`，不改原合同/输出/owner。历史handoff 1.032328×仅作上一批参考，不冒充本批新结果；资格集合不同，不能归因两者约0.034%的周期差。

为保留内存余量，重新验证归档后仅回收旧FS及stride两份非运行debug ELF的tmpfs副本，共2,012,711,768B，原compact运行二进制和实验输出均保留，本地gzip可恢复且SHA已核验。外部负载增长仍触发控制保护；没有操作其他用户任务，归档结束也未恢复控制。归档本体不上传GitHub，仅保存小型收据。

[完整报告](../../reports/pwc-leaf-oracle-20261112/REPORT.md)与[分析JSON](../../reports/pwc-leaf-oracle-20261112/RESULTS.json)已本地保存；独立仓库保留全部小型原始证据、首轮协议验证器KeyError、修正和控制中断。212项有效门控中30项逐项核对复用，13项本地单元测试通过。结论限SE trace/O3研究MMU、理想PIM操作数和该32B单ROI，不外推官方原生MMU、FS或整模型。旧结果完整保留，没有重新扫描/hash大型输入写日志。

## 发布

独立实验仓库分支`codex/pwc-leaf-release-20261112`，最终记录提交`a02f14000e929931f7642f2615cb10cf8f12312e`，普通push后独立核对远端一致。[源码、结果与完整日志](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/a02f14000e929931f7642f2615cb10cf8f12312e/docs/change-log/2026-11-12-pwc-leaf-release-oracle.md)。运行时仍为冻结的`3b2e794`源码及前述二进制，最终提交增加分析/日志/证据，不重编译或重跑性能。

Windows最后一次直连GitHub暂时失败；改用临时SSH转发完成普通Git HTTPS推送与远端核验，凭据留本机，结束后关闭转发，没有修改全局网络配置。根项目通过隔离的`codex/gem5-pwc-leaf-oracle-20261112`分支只发布本次索引/日志及三个精简报告文件，不带主工作区其他改动或大型归档。
