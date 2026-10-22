# 2026-10-22 实验结果与代码学习手册

## 用户目标与范围

用户要求整理实验结果，按计算机本科生水平解释大模型和科学计算工作负载，重点解释代码结构、工具与逻辑，并提炼工业界和申博面试内容，最终生成Word文档。

本次只读已有报告、配置和相关源码，复算小型数据并生成文档。没有启动新正式实验或验收进程，没有调整资源限额，没有搬移/删除历史报告，没有重新扫描或hash模型和大trace。

## 产物与前后变化

此前结果分散于真机与PIM仓库的多个报告；本次新增统一的28页、27章Word手册，23张表、4幅流程图、4个原生可编辑OMML公式，另附结果文件索引、31个小文件来源哈希、数值校验与生成脚本。

目录：`reports/experiment-guide-20261022/`。主文件为 `地址翻译实验结果与代码导读.docx`。

手册解释GEMM/GEMV与prefill/decode、ATAX/BiCG/GESUMMV/BEM、GUPS/XSBench、TLB/STLB/PTW、ROI、PMU/perf、perf_event_open、GDB/ISA验证、局部THP与页面证据。代码部分追踪decode入口、perf管道ACK、GEMV插桩、原始CSV/JSON到派生指标，以及Stage533有限资源完成逻辑。面试部分包括两分钟讲述、岗位侧重点、常见追问与可反驳的研究假设。

## 数据来源和版本

- 真机仓库 `standalone/xeon-llm-perf`，分支 `codex/larger-model-perf-20261021`，快照 `485a276752c1594863bb68d3ca9f1a77802155c7`。
- 主项目整理前HEAD `d1bd9e8`，本次使用 `codex/larger-native-budget-20261021`。
- 重点来源为phase-a、gemv-only、gemv-large、scientific、asap-utopia、14B未完成报告与Stage533/Virtuoso/trace清理日志。
- Intel Granite Rapids事件定义、ASAP MICRO19原文5.3节和Utopia MICRO23原文用于检查概念与论文比较；不将论文模拟数据混入真机测量。
- 来源小文件哈希见 `evidence-index.json`；产物与脚本哈希见 `SHA256.json`；未修改原始数据。

## 验收与失败修复

生成程序直接读取10行阶段A、6行GEMV、7行Utopia对照与5个科学计算案例的机器可读结果。8个原始计数计算示例保存在索引；检查包括14B读L1路径代理/PTW/WCPI/活跃比例、同次合计STLB分母、7B配对耗时和GUPS合计MPKI。

标准 `render_docx.py` 因本机未安装LibreOffice失败，另出现sandbox临时目录清理权限错误；改用隐藏Microsoft Word实例只读导出PDF，运行时Poppler生成110dpi PNG。初次33页中发现空白页和孤立来源行，修正段落分页/表后间距/继承标题边框后完成28页。所有页面逐页人工视觉检查；最终三处修订后9/16/27页重新检查，其余25页PNG哈希不变。

`verify_guide.py` 检查31个来源哈希、DOCX ZIP、23表/4公式/27章节/4图、关键结果、28页与非空页。详见 `QA.json`。本次是文档和分析验收，不是新的workload性能测量，也没有声称重新完成Linux/ASan测试。

## 可比性与结论边界

保留负时间收益、14B页策略失败与约9GB XSBench大页缺失；没有将未完成项填零。六模型GEMV原mmap与phase-a匿名页策略不拼接加速比；读写不同PMU组不相加成同次总量；GEMV约99%不等于翻译成本约99%；walker活动不等于关键路径停顿；ASAP形式投影只是条件情景。

Stage533新正式批次、Linux/ASan和完整LLM Virtuoso Oracle仍未完成。旧长窗口trace已删除的复现边界明确写入。文档讨论后续实验设计，不授权自动执行。

## Git同步

普通网络隔离下读取GitHub失败；经网络权限执行 `ls-remote` 后，目标分支当前为 `6b908f2bdf2ba60b643db89229edc164d4fcdff6`，没有额外远端更新。本次仅提交本手册目录和本条日志及CHANGELOG索引；工作区其他预存修改不纳入。提交后执行普通push，最终结果以本条后续记录和任务回复为准。

### 同日同步结果

文档与来源/校验/生成文件共10个任务文件已提交为 `a06c92a`，普通push成功，远端由 `6b908f2` 前进到 `a06c92a`。此前两条清理日志提交也随同这次正常快进上传；没有force push或默认分支合并。Word SHA256为 `58fc66c4e3897d9a7255197f71be124d2a34f0d7eba86192b16720ed042aeca8`，356519字节。

追加同步确认提交 `de92e73` 的两次普通push均因github.com:443连接约21秒超时失败。**文档及主日志已在GitHub的a06c92a；追加的同步状态记录本地已保存、GitHub未同步**。这是网络连接失败，不是自动审批拒绝；没有修改或回退已成功上传的内容。
