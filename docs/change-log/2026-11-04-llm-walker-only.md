# 完整第5层仅扩大walker数量的消融

2026-11-04用户要求后台补做只扩大walker数量的实验。此次新增独立目录experiments/llm-walker-only及reports/llm-walker-only，仅两个模型各1正式项，walker4→16，L1/STLB MSHR均保留4，其他配置、输入、预热和物理地址布局不变。已验收baseline复用translation-queues的两项，原measurement与Stage541精确匹配；本次3项短窗不等同完整实验。

源仍为Stage537冻结MMU/流水线和Stage541流式runner，观察器、注入点与上一轮逐字节相同。新runner仅减少实验配置和并行路数、增加可用内存加载准入条件；本地独立收集验收后自动写最终报告并只清理本轮RAM。版本/hash、输入回执、配置变化及新二进制分别保存在local-validation/manifest/build。不重新hash原大trace/GGUF，不操作32B或其他项目。

预注册判断：若只加walker无效且实际峰值仍4，说明此配置下上游MSHR未放出更多独立遍历；不能因此推出walker扩容普遍无效，上一轮同时增MSHR与walker的收益仍成立。保存负值/零值，不改定义追求通过。方案见[PLAN](../../reports/llm-walker-only/PLAN.md)。

现场预检32B模拟器CPU6、控制器CPU2，当前可用内存约48GiB；拟用CPU8/9与10/11两核对。任务RSS+RAM<8GiB、RAM<512MiB、整机可用>=32GiB、AS12GiB、任务swap0。后台部署尚未启动，无本轮性能结论；后续在此追加启动、验收、故障、清理和普通Git同步证据。

16:39隐藏助手已启动，实际Windows命令和启动时间已记录；本地语法检查先发现生成新清单时多余右括号，修正后通过，未涉及任何已启动模拟器或性能代码。两个精确单变量配置、观察源码逐字节一致及既有输入回执检查通过。等待生产构建/短窗门禁；尚无正式性能结果。

16:40，两份新RAM输入SHA通过，生产构建及3短窗门禁通过；冻结源码变换和二进制SHA与上一轮完整一致。两项正式回放并行，7B/1.7B模拟核8/10、输入核9/11；/proc实际完整命令、start_ticks、PGID/SID、亲和性与启动回执一致。现场RSS+RAM约3.44GiB、可用42.90GiB，cgroup memory.swap.max/current均0；本地隐藏助手命令及启动时间匹配，未复跑正式baseline。

启动记录普通提交0f5276c8d91f420148f0a3a34127e3e4ec06f0db已推送至codex/pim-vecmat-20261028，独立ls-remote精确匹配。仅暂存本任务小文件和CHANGELOG本任务条目，未纳入其他工作区改动。最终结果仍以完成后的独立验收和后续发布回执为准。

2026-11-04 16:46:12：2/2正式＋3/3短窗完成并独立验收。两项周期均与各自基线精确相同；虽然配了16个walker，实际最多仍只有4个同时工作。保持两级MSHR各4时，上游未送来更多独立遍历，额外walker没有发挥作用。

| smollm17 | 6,684,664 | 6,684,664 | +0.000000% | 4 → 4 |
| qwen7b | 14,651,900 | 14,651,900 | +0.000000% | 4 → 4 |

48小文件SHA、10历史进程身份，资源样本187份；本地结果已保存，GitHub同步以publication回执为准。

远端服务与实际身份已退出，独立核对本轮归档后仅释放本轮RAM目录91个文件/301543526字节；历史输入和32B任务未操作。本地收集助手完成本函数后退出，其退出另由现场核验。

16:48再次现场核验：Windows助手退出，服务器服务not-found/MainPID0、RAM根不存在，未残留本任务进程。退出后默认MemorySwapMax=infinity不代表运行时限制变化，187份运行样本及现场cgroup均为swap0。9,682,944展开请求、293,120条PIM指令的逐页观察结果与原baseline完整一致；walker饱和周期变0仅因配置阈值变化，峰值和周期不变。最终证据本地已保存，待普通GitHub同步。

最终内容提交fdd1d1822e9926f9ecef71b29303038959e528ce已普通推送至codex/pim-vecmat-20261028，独立ls-remote精确匹配；两项正式及3短窗结果、验收和无残留证据已同步。发布回执随后单独普通提交，最终HEAD以本地publication-head-check.local.json及回复为准。
