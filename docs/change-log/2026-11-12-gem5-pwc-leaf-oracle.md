# 2026-11-12：gem5自然PWC末级命中提前释放walker Oracle

用户要求测量自然PWC命中后仅剩末级时立即释放PTW的效果。研究MMU新增默认关闭开关，释放发生在PTE发起前；原L2 MSHR承接发起、cache拒绝重试、返回与检查，沿用有限端口/完成宽度，PTE仍经计时cache/DRAM。应用于CPU/PIM所有符合条件的翻译，保留冷walk流程；不与强制PWC命中Oracle混合。

计划按原32B layer-001/warm1四级8/16、pending4/walker4运行baseline、既有cache接受后handoff、新pwc_release三项，用同一新二进制的新baseline配对。关闭压缩，输入/布局/预热/测量不变；旧结果不重跑或覆盖。handoff适用所有walk，新Oracle仅自然最深PWC命中，不能将两者差异完全归因于释放时机。SE研究MMU、理想PIM操作数，不属于原生FS性能。

沿用构建2线程/8GiB、模拟最多3lane及每条CPU100%/1GiB、主机内存/磁盘32GiB保留线、新任务33GiB准入、每项6小时。已完成现场资源核查，正在实现及验收；新正式结果0项。版本、来源、小测试/正式结果、失败及发布状态随后追加。详细记录见`gem5-extension/docs/change-log/2026-11-12-pwc-leaf-release-oracle.md`。

## 验收与正式启动

新二进制SHA256 `766e3a97e50399f22ad62ee74c4de7043cb234d3df89d7241eb257aa577c51ec`；固定上游`fed0e07e930fecf1e73dce94dd44e69a5bf70c46`，正式冻结源码`3b2e7941345c0a2a119368dda810a35797b2c74f`。212项有效服务器门控、13项本地单元测试通过；其中30项新协议逐fixture/二进制/原acceptance核对一致后复用。首轮取消控制的模拟器结果正确，Python验证器缺读默认walkers字段触发KeyError，补齐该fixture后仅重验取消两项，原失败及SHA保留，核心未重编译。

正式合同SHA256 `b4ebeeeac9c0befbc64287a259e630c6ecf8e8bf3381c702755d968b91adc8f1`，series `g6-pwc-leaf-20261112-v1`，按2lane先跑baseline与pwc_release，再跑handoff，不扩大原最多3lane上限。现场发现其他用户gem5.fast负载，不操作其任务；主机保留线不变。初步旧preflight只筛选本项目gem5.opt，其无进程结论不能外推整台服务器。

首两项实际config.ini已核验26项profile及3项设计开关，full_system=false、page_levels=4、L1压缩及其他Oracle关闭，输入/布局/原ROI不变。新Oracle并未提前绕过walker入口：仍先取得walker再查PWC，命中最深非叶位置时才交接给L2。正式任务现场有持续退休进度，目前尚未形成完整结果。源码及门控已普通push至`codex/pwc-leaf-release-20261112`，结果完成后追加复核及最终发布版本。
