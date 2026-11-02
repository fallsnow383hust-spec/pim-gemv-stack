# 2026-11-02 · 32B混合trace来源与采集资源准入

用户要求先32B，明确“采样回放可行不等于模型采集也可行”。本轮从已结束的Stage541转入只读来源和预算核验，没有启动新正式实验、下载权重、扫描/hash旧GGUF/trace或改变资源上限。Stage541及Stage542保持完成状态，监测不恢复。

此前32B只有Stage539全投影权重地址序列和Stage541选层规则；现在确定候选来源为官方Qwen2.5-32B-Instruct固定版本 `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd` 的BF16权重，经过冻结GGUF转换及既有Stage513逐指令CPU/PIM采集。来源路线明确，尚无已验收32B混合trace/数值结果，不能把官方权重存在或7B采集成功写成32B采集已经可信。

新增[报告](../../reports/qwen32b-capture-readiness-20261102/REPORT.md)、官方小型元数据/17分片公开哈希、主机资源快照、紧凑源码证据和[离线预算脚本](../../experiments/qwen32b-capture-readiness/assess.py)。官方配置SHA为 `9c6772f138ef9e5b3d1c18f2c87e451bbc01f5f1a4eabb36f9bf4f53829b903e`；索引SHA为 `0183543f2e6e40d3d1e863ed0b2a8c9cdaf2ee4045ce724a45cea30e9995a0af`。捕获程序、reference、Pin、tracer、normalizer和checker当前小文件SHA与7B历史manifest全部一致；具体版本见source-audit.json。未重新构建模拟器或采集器。

09:01北京时间快照：物理内存61.2973 GiB、MemAvailable46.0000 GiB、磁盘空闲99.9099 GiB；保留32 GiB后内存余量约14 GiB。只对已登记模型根和一层子目录stat，未发现32B。官方tensor载荷61.0275 GiB，投影59.5752 GiB、embedding1.4502 GiB；KV/F32/context256理论容量128 MiB。原程序完整映射GGUF并执行全模型prefill/1+1，AS12 GiB确定不够；RSS8 GiB限驻留没有实现/验收。PIM直接用原权重VA，AMX只有约4.22 MiB panel/activation临时块，不错误计入第二套完整权重。

服务器零新增持久文件也阻断模型获取；常规保留源分片和BF16 GGUF的载荷下界超过122.0529 GiB，当前空闲不够。按7B采集PIM tile比例粗估32B完整1+1原始gzip约12.4177 GiB、采集2.09小时；明确为未实测、无误差上界的外推，不据此接受时间或采样存储预算。现有Stage541读旧trace的采样器尚非在线采集过滤器。

验收：官方17分片/公开LFS标识和大小关系通过；32B形状独立复算与旧功能合同一致：449 GEMV/token、31,234,560 PIM/token；6/6小工具身份一致。离线脚本通过并保存budget.json，决策 `DO_NOT_LAUNCH`。初次远端rg缺失改为有界Python检索，初次脚本合同路径错误改为已验收reports/evidence；均为核验工具问题，没有正式实验失败或资源超限现场。发布前逐字节核验发现Windows新JSON的CRLF与Git的LF规范化导致文件SHA不同，统一本轮小证据为LF并重建清单；原始来源载荷标识和实验历史未改。

本轮资源边界沿用最新Stage541，不将旧Stage536的7B/14B专属增额或已结束72小时预算转给32B。保留已有1.7B校准通过、7B两个Oracle通过及pc_role_stride两种预热收益/中性失败，不更改baseline、页表、窗口、选层或硬件。后续需落实合规采集环境/预算或另行验证限驻留加载实现、完整数值/覆盖合同、在线流式筛选及独立32B回放准入；没有批准提高资源上限或承诺已有外部trace。

Git仅暂存本轮脚本、报告、小证据和本条索引；CHANGELOG中其它任务8行与其余工作区改动保留未提交。分支 `codex/pim-vecmat-20261028`，通过普通commit/push发布并独立核验远端精确提交；实际提交与同步结果在本聊天最终回复及本地publication.json记录。

## 发布失败追加

内容提交 `2fb0f217858c87b3f68c5fb0fde60a41a6bf1b59` 已完成。首次推送工具请求因自动审批审查未在期限内结束而未执行；按工具允许重试后获得执行，故审批不是当前阻断。实际两次普通HTTP/1.1 push分别报 `Operation too slow` 和 `Failed to connect to github.com port 443`，最后独立ls-remote亦报443连接失败。准备阶段曾现场确认远端为 `70c3d0b269313d40f09318148dc8e946aac15377` 且为本地祖先；失败后不能用该旧值冒充当前远端核验。当前为**本地已保存、GitHub未同步**，没有force、改写默认分支或通过其它发布方式绕过普通commit/push规则。此追加及更新后的证据清单再次本地提交，待网络恢复同步。
