# 14B Xeon实测：已有数据，完整正式验收未通过

用户批准本轮40GiB地址空间、28GiB磁盘保留、24GiB系统MemAvailable及30GiB新模型预算。已下载并实际运行完整48层Qwen2.5-14B-Instruct BF16，文件29,547,716,352字节；没有量化或删减层数，CPU算术仍是原llama.cpp参考库，prefill AMX、decode AVX-512 BF16，无oneDNN。

**完整实验未通过验收。** 原4k/THP配对出现ROI验收区间轻微缺页而停止。随后固定的独立4k基线在第12条运行记录1次major fault而停止，输入B未启动。保留A的11条有效前缀（5wall、3个事件组各2perf）与全部被拒绝证据；不把两次重复冒充原定三次结果，也不报告14B大页/Oracle加速比。

| 已取得的有效观察 | 数值 |
|---|---:|
| 最高RSS | 27.6761GiB |
| 5次纯wall中位数 | 1826.152875ms/token |
| 合计退休STLB-miss MPKI，两个样本 | 0.02552265 / 0.02539896 |
| CPI，两个retired_combined样本 | 3.958716 / 3.979354 |
| 读PTW PKI，两个样本 | 0.01744562 / 0.01793295 |
| 读WCPI，两个样本 | 0.00202732 / 0.00235139 |
| 读walker活跃比例 | 0.0536843% / 0.0628849% |
| 读遍历/token | 31,681.5 / 32,566.5 |

例如第1个retired_combined样本：读miss220,698、写miss150,098、退休指令14,528,117,001，故MPKI=(220,698+150,098)/14,528,117,001×1000=0.0255226469。每条原始CSV、分子/分母、页覆盖和资源证据都在独立仓库报告。缺失事件没有记0，所有有效perf running=100%。

每次先加载模型、准备页、prefill、8次预热，再只测8次decode。wall来自无perf进程内部时钟；PMU通过control/ack仅在测量窗口启用。缺页getrusage计数还包含enable/disable控制边界，不能断言所见major fault一定在GEMV内部。一次额外分段诊断未复现，原因仍未确定，诊断不计性能样本。

旧7B输入A约14,600次读遍历/token、9.4亿退休指令/token；14B有效观察约3.2万次、18.16亿条。这说明绝对遍历次数增加时，指令数也增加，MPKI不必翻倍或超过1。这里是未完成实验的描述性参考，不证明模型规模的因果影响或翻译主导瓶颈。THP失败、二进制页准备改变和独立零swap控制使比较边界必须保留。

过程保留了加载swap、用户scope会话中断、THP覆盖91.17%不足95%、THP四次minor fault、4k一次major fault。没有放宽门槛、丢弃后补跑、清缓存、修改全局THP/swap或提高锁页上限。所有实验进程已退出；收尾磁盘空闲30.565GiB、MemAvailable57.738GiB，旧文件和模型保留。

独立仓库本地结果提交：`a10111f5743eb219920042058d1c7797ec52afc7`，分支`codex/larger-model-perf-20261021`。报告目录`standalone/xeon-llm-perf/reports/model14b-incomplete-2026-10-21`，169个文件在工作区和Git归档内SHA256一致。详细方法在`docs/MEASUREMENT_METHOD.md`，专用复算脚本为`reproduce_model14b_partial.py`。

[完整报告的GitHub目标](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/codex/larger-model-perf-20261021/reports/model14b-incomplete-2026-10-21/REPORT.md)。远端是否已同步以本轮收尾核验记录为准；不能把本地提交视为push成功。

收尾：本地与服务器独立仓库均已对齐758207d，服务器工作区干净、169文件校验通过。两次GitHub收尾推送均遇网络错误，最新结果同步未确认。历史部署stash及全部模型、原始数据保留。
