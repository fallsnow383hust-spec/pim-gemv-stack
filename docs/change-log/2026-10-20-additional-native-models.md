# 2026-10-20 · 更换大模型负载并记录 perf 数据

用户要求换一些其他大模型测量并保存perf结果。本次只扩展独立私有仓库
[xeon-llm-perf](https://github.com/fallsnow383hust-spec/xeon-llm-perf)，
原PIM项目仅新增本日志和CHANGELOG索引，没有修改模拟器、Oracle、物理布局或Stage533配置。

## 输入、代码与资源

复用既有SmolLM2-135M BF16 GGUF，新增Qwen2.5-0.5B-Instruct与SmolLM2-1.7B-Instruct。
新增GGUF来自Mungert公开转换仓库，分别固定提交
`f1f5eaa67428ec48d9e3c5d40d2768d7560dd96a`、
`76c73ad963e17ba171e80721a01f0969ad6f1631`。
精确来源、大小、发布方SHA256见独立仓库`configs/additional-models.json`。
只读取GGUF元数据/张量目录核验全部矩阵为BF16，没有重新hash大模型载荷；
不把发布方校验值说成本地完整验证结果。135M原下载提交未在本轮重新追溯。

原流程绑定DeepSeek输入和调用次数，现允许模型专属输入路径及按层数的调用数合同。
仍复用原CPU二进制，SHA256为
`62f3519c67cabb31e300309935284f05724a2d7e1cf720cea3c1c74622b6d7e7`，
llama.cpp版本`930e2fa5995789efbf249a8bf61325bb626e417b`；没有改内核或使用oneDNN。
新增词表准备工具、分模型预验收、完整事件矩阵检查、原始计数导出及测试。
代码/结果提交为独立仓库`main`上的`8cbfed2fdb15df018e030478942e23caf6672cb8`。

两个新增输入共4,418,893,312字节（约4.115GiB），下载到仓库外专用模型目录，预算5GiB。
官方直连超时/不可达，部分候选元数据请求403或仓库不存在；采用可达公开镜像固定版本后下载成功。
保留所有旧数据，没有修改网络策略、安装系统依赖或重跑大trace。
原生守卫仍为64GiB磁盘预留、32GiB内存预留、12GiB单进程地址空间、180秒超时、
256MiB代码日志目录预算，单应用线程绑定CPU2。下载完成后才进行正式计时。

## 验收与实际结果

三模型分别用各自词表编码同一公开合成文本，截取55个prompt及16个teacher token，
连续8个decode预热后测8个；F32 KV、context256、GPU层数0、关闭Flash Attention。
排除加载、prefill、greedy扫描及文件写入，全部层数参与。
135M为30层，每窗口1688次权重GEMV和480次注意力调用；两种24层模型为1352/384。

每模型无perf/有perf各一次预验收，共6次，验证完整窗口、有限logits、算子覆盖和首尾greedy预测一致。
随后3次GDB单指令核验，三模型均实际执行prefill AMX BF16、measured decode AVX-512 BF16，
调试耗时不计入性能结果，不声称做过独立框架的全logit数值等价校验。
Linux12项测试通过，Windows11项通过、1项Linux管道测试跳过。

正式每模型7组事件×3次，共63次全部通过，所有事件running=100%，无复用缩放。
没有失败测量替换或丢弃样本。窗口内minor/major faults全为0，
读写分页事件只观察到4KiB类别，smaps摘要没有大页/Swap。
本地独立重算全部汇总、重解析63份CSV，与保存的JSON完全一致。

| 模型 | ms/token中位数 | 退休读STLB-miss MPKI | 退休写STLB-miss MPKI | 需求读walker活跃周期 |
|---|---:|---:|---:|---:|
| SmolLM2-135M | 19.58175 | 0.03598048 | 0.03892639 | 0.191002% |
| Qwen2.5-0.5B-Instruct | 60.49950 | 0.03113224 | 0.01558830 | 0.159889% |
| SmolLM2-1.7B-Instruct | 212.89600 | 0.04396829 | 0.05012731 | 0.119610% |

需求读walk/token分别1595.625、3805.750、12777.750。
正式进程耗时累计179.630秒，测量ROI累计49.347秒，不含下载/预验收/GDB。
导出时现场确认无本轮decode运行进程，磁盘空闲约74.632GiB、独立目录约41.895MiB。

## 保存、比较边界与待办

完整报告和63份计数CSV位于独立仓库
[reports/additional-models-2026-10-20](https://github.com/fallsnow383hust-spec/xeon-llm-perf/tree/main/reports/additional-models-2026-10-20)；
本地对应`standalone/xeon-llm-perf/reports/additional-models-2026-10-20/`。
服务器完整原始日志保留在该独立仓库忽略的`runs/additional-measured-20261020/`。
代码、来源清单、聚合数据和日志用普通Git提交/push同步，不上传权重或私人主机路径。

新输入不是旧DeepSeek capture token，跨词表也不保证相同文本前缀，
不能称为只换权重的严格配对实验。旧DeepSeek和科学负载结果仍可按各自原合同解释。
这是单线程共享服务器、短上下文8-token窗口，不能推广到长上下文/多线程/优化库。
WALK_ACTIVE不是CPU停顿或可消除开销；不能相加读写取指活动，
不能把退休miss、需求walk或预取相关翻译混成一种请求。
后续优化收益需要另立受控实验，不能把本轮计数直接换算成加速比。
原PIM布局、预热测量定义、性能基线未改；Stage533正式实验仍未因此启动。

同日同步记录：独立仓库结果`8cbfed2`已同步本地和服务器。
首次GitHub HTTPS推送停滞，后续查询443连接失败；命令级HTTP/1.1有界重试成功，
独立仓库`main`已推送`8cbfed2`，本项目`codex/stage533-bounded-pim`已推送`7697d8e`。
本条网络记录另行普通提交同步，不改变实验数据，也未使用force push。
