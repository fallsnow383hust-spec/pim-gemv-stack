# 2026-11-04：32B固定14项重放到期收尾，13项验收

用户目标是完成固定14项基线并尽量保存全部现有指标；最新延时授权止于北京时间21:00。本记录区分已完成基线与到期未完成项，保留全部失败及现场证据。

## 21:00最终截止：13/14验收完成，本轮已终止

用户授权的最终截止为2026-11-04T13:00:00Z（北京时间21:00），等待、传输、验收均计入，未延长或重置。到期前正在运行head_tail-warm4；最终保留原9项及接续4项，共13个完整ROI基线，最后1项未完成。没有启动新模型、参考、采集、门禁、Oracle、优化矩阵、接续服务或重复审核。

服务端21:00:00.811记录deadline守卫，21:00:01.725保存head_tail失败结果，模拟器退出码-15。退出延迟是原1秒资源检查/进程轮询粒度，未人工延时或发送终止信号。触发样本的整机可用内存50,704,326,656字节、磁盘55,207,350,272字节、swap=0，均满足资源边界；任务RSS10,743,480,320字节仅记录，没有恢复8GiB RAM停机。Windows记录BrokenPipe，发送结果为failed、SSH退出码仍为0，不能据SSH0宣称输入完整。两台主机时钟不同，不用跨主机小数秒推断事件先后。

21:00后现场证实controller、模拟器、Windows waiter/sender/SSH均退出，17737监听消失，transient服务已collect为not-found/inactive。到期前的完整命令/start_ticks/PGID/SID/CPU/cgroup及Windows命令/CIM/StartTime分别ticks与此前身份逐项一致。没有根据PID盲目终止进程，也未影响其他任务。xfy可读journal只包含本用户调用，系统管理器日志不可见；该限制如实保留。

最后输入进度文件为27,900,000/42,846,727条，仅表示最后一次已记录的发送进度，不是服务端处理/退休量或最终精确传输量。head_tail的producer/output/observer/metrics均未形成；新walker文件为空0字节，只保存尺寸，没有复制或hash该partial。原17:32 partial及全部once/旧失败记录仍保留。没有在截止后运行新的实验审核，也不把本项计入性能结果。

[最终结果索引](../../reports/qwen32b-replay-continuation-20261104/FINAL_RESULTS.json)、[汇总CSV](../../reports/qwen32b-replay-continuation-20261104/FINAL_RESULTS.csv)、[退出身份与触发证据](../../reports/qwen32b-replay-continuation-20261104/final-exit-verification.json)、[两端小证据清单](../../reports/qwen32b-replay-continuation-20261104/deadline-evidence/collection.json)已保存。以下是已经验收的同64GiB布局基线；warm1/warm4差异只表示预热敏感性，不是PIM优化收益：

| 窗口 | warm1周期 | warm4周期 | warm4相对warm1 |
|---|---:|---:|---:|
| entry | 1,950,603 | 1,943,051 | -0.3871623% |
| layer-001 | 29,643,679 | 29,554,000 | -0.3025232% |
| layer-011 | 29,559,280 | 29,571,066 | +0.0398724% |
| layer-032 | 29,556,527 | 29,573,231 | +0.0565154% |
| layer-053 | 29,564,090 | 29,582,523 | +0.0623493% |
| layer-064 | 29,696,445 | 29,701,306 | +0.0163690% |
| head_tail | 48,109,201 | 未完成 | 不作比较 |

已验收项的完整原始字段、派生率和observer统计保持各自既有export目录，汇总索引逐项指向原结果及原审核回执；没有重新审核或重放。第13项为8,101,377条测量指令、476,160 PIM、29,701,306周期，原详细验收仍见acceptance-layer064.json。head_tail-warm4没有完整结果，不能用其他窗口填补，也不据此给出全模型时延。

模型、真实指令/地址输入、固定teacher/选层/测量窗口及64GiB布局沿用本轮冻结合同，收尾没有重采或重新扫描/hash旧trace/GGUF。固定模拟器081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3、config887c788e13333d911202d874f51e4319b7a3ab5ee0022162c4021cf78fc982a2、MMU2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2、布局094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81未改。已验收capture来源回执SHA为b3ae245cf268a7d98fabbeba1aa44b2a8c015ba371a541d3f16820aa44abd9b1，只引用既有证据。

结论边界保持：64GiB不与旧32GiB布局算speedup；旧小模型筛选保持通过与严格数值失败分别保存，没有新增32B数值认证。32B全CPU清单没有独立全流比较；observer缺独立output-group、驱逐唯一页/按角色再访、全部资源占用者因果边；请求/entry周期和不等于净全局周期损失。原16K小样本观察器门禁不是全32B独立全流认证。本轮明确终止于13/14，剩余head_tail-warm4未授权继续。

仅保存本任务小日志和回执，密钥/凭据、walker二进制及大输入不提交，CHANGELOG其他8行保持未暂存。普通Git同步须先核远端祖先，再以独立ls-remote精确HEAD为准；此前push超时不等于远端确定失败或成功，最终同步状态以publication.json为准。报告与同步状态保存后删除监测32b-replay-11-4，不关闭或归档聊天。


21:04收尾同步预检连接GitHub 443失败，本地已保存、GitHub未同步核验；publication-final-precheck.json保留错误。此前第13项push曾超时，不能仅凭历史回执判断远端当前HEAD。最终提交及独立精确HEAD结果另存publication.json，不覆盖失败记录。
