# 2026-11-01：Stage541持续实验交接与迁移归档

## 用户目标与本次范围

用户要求将长对话移至新窗口。本次生成交接说明、可直接粘贴的接续文字、代码和报告导航、小文件归档清单及SHA256；保持服务器控制器、本地collector和现有自动监测运行，没有新建/关闭聊天，也没有重复启动实验。交接快照截至北京时间14:16:45，现场进程核验截至14:13:56，不能作为未来实时状态。

## 实验状态与新完成结果

冻结检查点为84/120正式项＋2/2 gate：1.7B60/60、7B24/60，剩36项。当前为qwen7b-layer-005-w4-baseline。Stage542科学176正式＋4gate已完成；两种GESUMMV校准通过，ATAX/BiCG的6项收益误差检查失败保留，不重新运行。

本次独立复核7B第5层、前1层连续预热的四个完成结果。均退休4,307,759条、其中PIM227,584条，翻译7,510,272次，使用本单元同输入/布局/ROI的baseline。

| 配置 | 周期 | IPC | 周期减少 | 加速比 |
|---|---:|---:|---:|---:|
| baseline | 14,651,900 | 0.294006852 | — | 1.000000× |
| PIM L1 Oracle | 13,240,366 | 0.325350447 | 9.633795% | 1.106608× |
| PIM STLB Oracle | 13,275,660 | 0.324485487 | 9.392911% | 1.103666× |
| pc_role_stride | 14,615,409 | 0.294740914 | 0.249053% | 1.002497× |

40个来源小文件SHA、255份资源记录和8个旧子进程身份通过独立复核。最低MemAvailable43.292774GiB，最高RSS＋RAM2.794457GiB、RAM228.997729MiB，swap0。baseline独立需求walk113,893次，均值57.357915周期；这仍是单层结果，七单元未齐，不能发布7B整体采样误差。原始来源和精确计算见[审计](../../reports/stage541-layer-sampling/milestones/qwen7b-layer005-w1-handoff-20261101.json)。

## 身份、资源与比较边界

冻结模拟器SHA256为a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，stream_native为963cbf3ce0720cc421a27b7087087950a583ee879b7c8becdeb0681ba3ef5493。输入仍为既有全层BF16/F32 KV、context256、1+1 decode，full_pages、2组、96周期、128B；未改代码、布局、预热、选样、阈值或基线。

现场resume_controller.py及其start_ticks/PGID/SID、CPU2生产者/CPU6模拟器均匹配；本地隐藏collector身份匹配，禁止并发collect_once。服务memory.swap.max/current均0、无OOM。RSS＋RAM约2.56GiB，系统可用约43.65GiB。原8GiB任务、32GiB系统余量、12GiB AS、512MiB RAM目录、零swap/零新增服务器持久文件及累计72小时预算继续有效。身份数字只能定位，不能替代下次现场验证。

用户要求的LLM多case并行尚未切换；32B/72B/405B仅有功能地址序列和统一选层定义，没有真实混合采样trace或有时序Oracle/PTW结果。万阶科学矩阵也未新采。交接明确列为待办，不能将计划、功能计数或旧Xeon perf结果描述成新实验完成。

## 交接文件与归档验证

入口为[HANDOFF.md](../../reports/handoff-20261101-stage541/HANDOFF.md)、[NEW_CHAT_PROMPT.txt](../../reports/handoff-20261101-stage541/NEW_CHAT_PROMPT.txt)及[SOURCE_INDEX.md](../../reports/handoff-20261101-stage541/SOURCE_INDEX.md)。原有工作树未提交改动的路径列表另存，归档不混入这些源码变更。

归档只包含冻结检查点、已完成case的小型结果/配置/来源记录、选定脚本与报告；不包含模型、trace、密钥、编译产物或完整环境。对84正式＋2gate逐项检查result SHA及output/producer/config来源SHA，再对ZIP每项进行SHA和CRC检查；具体文件数、字节数与结果以MANIFEST.json、ARCHIVE.sha256、VERIFY.json为准。只读取明确小文件，不为写日志扫描/hash历史大输入。

PUBLICATION.json是归档外的Git发布回执，晚于ZIP生成，不计入该ZIP的清单。现有stage541-7b监测保留在旧聊天，新窗口应迁移既有条目而非另建重复队列或collector。本轮不停止监测。

## 验收、失败与待办

新增四case的来源、计数、资源独立验收通过；归档构建或同步若失败，保留具体失败并补记，不将未同步写成成功。旧网络失败、swap保护与采样未达标记录全部保留。当前剩余36项继续自动推进；新窗口接续前必须先读最新CHANGELOG/检查点并核验实际进程。该快照是持续任务交接，不是120项全部结束或稳态结论。

普通Git同步结果见交接目录PUBLICATION.json；只提交本轮交接、上述新结果及日志，其他工作树修改保留原状。

## 发布验收与网络失败补记

归档812个内容文件，ZIP共814项，3,071,993字节（约2.93MiB），SHA256为`c193b43b29112e92db6b6674044855840eaf2f19f073e9e5ff82be84b6025265`；逐项SHA和ZIP CRC通过，84正式＋2gate的result/output/producer/config来源一致。24条本地导航路径均存在。

内容已本地提交`622cf4c69cb5a0bdfd0cef7eb1738962e2d0e48f`，56个本任务文件、36个新增原始Git blob核验通过；其他源码与CHANGELOG中8行无关修改未暂存。通用空白检查最初将保留的CRLF当作尾空白，已仅在本交接目录声明cr-at-eol后通过，原始证据字节未改。

GitHub预检查因10秒低速超时失败，普通push随后在21.073秒后无法连接GitHub:443。**本地已保存、GitHub未同步本轮**，未强推；保留PUBLICATION.json失败回执，后续普通重试。ZIP已完成且不受网络失败影响，服务器与collector继续原任务。发布补记与回执晚于ZIP冻结，不改变归档内容。
