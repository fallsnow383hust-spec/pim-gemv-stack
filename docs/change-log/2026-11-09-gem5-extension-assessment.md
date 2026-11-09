# gem5扩展评估与独立仓库准备

用户提出考虑将实验扩展到gem5，并允许新开GitHub仓库。本次建立私有仓库[pim-gemv-gem5](https://github.com/fallsnow383hust-spec/pim-gemv-gem5)，分支codex/gem5-bootstrap，提交514c95694de30610f1f38843bb78599137e5dfd3已通过普通Git push和独立ls-remote核验。本地工作目录为gem5-extension，与原仓库独立管理。

## 修改内容与范围

修改前没有gem5准备项目、上游版本锁或专用对照检查。修改后增加[移植方案](https://github.com/fallsnow383hust-spec/pim-gemv-gem5/blob/514c95694de30610f1f38843bb78599137e5dfd3/docs/PORT_PLAN.md)、源码差异核查、32B小型参考清单导出/校验、服务器只读preflight与8项检查。首阶段按32B六Oracle对照准备，五级、资源扫描和显式PIM数据流另立系列。

本次只完成可行性评估及准备工具，**PIM/MMU gem5移植未实现，gem5编译0次、gem5正式/小样本仿真均0次**。既有实验未重启、未停止、资源上限及截止未改动；现场查看旧完整模型服务仍active，32B和五级服务inactive，未以历史PID推定运行。

## 源码、配置与数据来源

- gem5上游固定v26.0.0.0，提交fed0e07e930fecf1e73dce94dd44e69a5bf70c46。通过官方GitHub读取该提交的x86 TLB、walker、Cache.py和SConstruct六个文件；逐文件SHA/行号保存在新仓库evidence/upstream-audit.json。
- 原32B配置来自four-route-resume-20261108-r2/thirtytwo/settings.json。冻结MMU cfg经SSH只读获取且SHA验证一致：2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2。
- 原32B二进制SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3；64GiB布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81。
- 导出14项baseline、61项Oracle与1项中断/4项未启动清单，沿用11组×6计划；head_tail/warm4基线补齐不自动新增六Oracle。导出清单SHA为b03afcb397b5cb8e02d90fc110d6bfd381a4994b523a4b22ec30c82bd860ea52。
- 仅读取已保存的小型JSON/配置，不重跑audit，不扫描、复制或hash大trace/GGUF。没有将当前dirty native源码当作冻结实现移植。

## 可行性结论、验收与局限

stock gem5 x86 SE的TLB miss走EmulationPageTable查询，不是FS硬件walker计时路径。原STLB/MSHR/四walker组织无法仅凭现有参数直接复现；所查walker有排队和同页合并TODO，未见PML5/LA57入口。Classic cache MSHR与TLB MSHR、PTW queue必须分开。

方案采用分阶段验收：翻译/PTE微测试 → PIM/O3功能与依赖语义 → 单ROI新baseline与六Oracle → 代表窗口矩阵 → 独立真实数据流/五级/资源系列。最终FS/O3路线仍需核查指令兼容、checkpoint/预热和页表构造；复用原MMU只可作桥接验证，不能宣称独立验证原MMU。

8项准备工具检查全部通过，覆盖配对集合与算术，以及拒绝跨布局、错误分母、缺失结果、错误加速比、伪gem5结果、静默矩阵扩展和参考清单运行授权。此验收不等于gem5构建或仿真验收。

服务器preflight检测到GCC15.2、Python3.14.4开发头、zlib1.3.1；SCons与m4缺失，明确记录preflight_blocked。未安装依赖或启动编译。资源快照约52.6GiB可用内存、44.1GiB可用磁盘；后续预备构建建议2个作业、8GiB预算及原32GiB保留线，启动前须再核查并加运行时保护。

旧周期只用于参考，gem5 Oracle必须配新的同模拟器/同ROI/同预热/同布局baseline。显式PIM数据争用另建baseline，不能与当前ideal-data结果混用。原代表窗口、数值认证和observer局限保留，不能把迁移解释成全模型正确性或实机收益认证。

## 发布故障与处理

GitHub仓库创建成功，但初次普通HTTPS Git push直连超时。核查发现Python GitHub API使用已有Windows系统代理，而Git未采用它。只在本次Git命令通过http.proxy使用该既有代理，未修改全局设置；随后普通push成功，独立ls-remote确认新仓库远端提交514c9569。没有force push、API拼装提交或改动旧默认分支。

新仓库仅保存17个源码/配置/工具/小型证据文件，不上传凭据、权重或大trace。原项目本记录通过独立codex/gem5-assessment-20261109分支提交同步，不暂存原工作区其他改动。小型准备与新仓库发布回执见reports/gem5-assessment-20261109/ASSESSMENT.json和new-repo-publication.json。

下一步是受控构建环境与G1微测试；正式gem5矩阵尚未启动，运行范围与新截止应在可运行合同建立后确定，不继承已经过期的32B窗口。
