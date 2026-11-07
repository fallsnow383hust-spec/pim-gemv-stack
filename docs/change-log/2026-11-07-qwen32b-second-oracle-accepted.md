# 2026-11-07：32B第1层STLB Oracle验收，累计2/66

用户授权六种Oracle/66项同64GiB配对，复用旧13项baseline。本项layer-001-warm1--pim_stlb已完整运行并独立验收，12:38监测只复核已有audit回执、两端小文件摘要及新任务归档，不重复audit或回放。PWC项已由原服务依序启动。

| 指标 | baseline | L1 Oracle | STLB Oracle |
|---|---:|---:|---:|
| 周期 | 29,643,679 | 27,843,622 | 27,886,594 |
| 相对baseline周期减少 | — | 6.072313% | 5.927351% |
| 相对baseline加速比 | 1 | 1.064648809 | 1.063008233 |
| 测量退休指令 | 8,094,371 | 8,094,371 | 8,094,371 |
| PIM指令 | 476,160 | 476,160 | 476,160 |
| PIM独立walk | 242,741 | 0 | 0 |

STLB减少1,757,085周期；比L1 Oracle多42,972周期。两种干预的收益不能相加，差值也不直接作为独立净延迟分量。STLB的L1 effective miss仍9,386,146，STLB effective miss为0；保留真实tag探测计数。该结果只覆盖第1层warm1完整ROI，不外推全模型或数值认证。

## 来源和验收

无代码/配置修订，无新输入采集；运行器仍冻结于准备9f696b30及启动c7622fed，首项结果本地提交6e892445尚待同步。本项仅原计划的STLB Oracle字段不同。模型revision5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd、binary SHA081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3、MMU SHA2b53770a3a6747f4024bd42564558cb465541bd6f4236c925b4052cbdbba49d2、64GiB布局SHA094768688022f3cbd18efc5ca4e142772113938bfe0eb44668a21be1383c6f81均不变。

STLB config SHAd1e34fe92e6639b26fae000022059de3686b7286775dcb5520f1cf6a56f2541e；output SHA617a55890b4952d9d73d49fa443a65877c370c897ab479b5129883dc46c444db；baseline output SHAcfa75016ce0b2345c039151db70537bfce57cde329d88d8037aec46b5451955f。规范化完整输入SHA3db33dfaef8801927320bcf262a9405f7cc200da79690a6be76b0f3b3f25ddd1与同baseline及首项L1一致。

producer complete、sim0、两端validated、独立结果查询SSH0；数据转发退出记录仍原样保留，按新协议最终查询和归档SHA判定，不套用旧转发进程条件。重连0，无case重试。已有audit SHA d6ae3c556900c77c42b745777ce4ef1ccbed6c4f811e92d5afb717e7259de17c通过复核，5480行分组、35组实际存在直方图、631条CPU walker一致。全字段导出14,813原始字段、56派生率、27组统计；export raw_summary与原output summary逐项相同。

walker raw80768B，gzip13951B，gzip SHA69d4fc6c41f4aee2220c31a2160a48d4f1873f78e19f42ec20572cf9f1c9a14d、raw SHA f335fca0bbc48a9b147c27887763e2827426ecd99751bb53978e07c2daa10146；本地gzip保留，已验证重复raw和远端副本由原控制器清理，archive-location与本地acceptance相同。下一PWC准入预算8119197449B含单项两端raw/gzip临时量和256MiB余量，低于8GiB；旧walker仅stat，旧模型/大trace未重新扫描或hash。

## 资源、运行状态与边界

本项1580资源样本，最低整机可用44,047,302,656B、峰值RSS16,570,368,000B、磁盘最低37,925,576,704B、swap0；均满足32GiB运行保留线。下一PWC启动三读约56.35GiB均过50GiB，累计3456样本无违规。资源上限、CPU2辅助/CPU6模拟、1路、AS128GiB和system.slice/xfy不变。

STLB sim3977253已核实退出；PWC sim3978309/start_ticks223707090/PGID=SID3978309/CPU6，完整命令、cgroup、limits和memfd SHA已现场核验。Windows sender35228双ticks不变；当前SSH51088/CIM639296230423447090/StartTime639296230423447093/父35228/CPU2。历史PID只作定位，后续仍现场核身份。

原Invocation e1bf1215bad84566bf6cbf8e6d3544f4、11月9日11:42:59.697194截止不变。STLB模拟1578.424秒、发送/收集1604.719秒；前两项均只覆盖同层warm1，按平均比例估全回放30.246小时，含后续验收仍暂估30–36小时。PWC/PTE与其他窗口尚待实测。

已有13项baseline不重跑，缺head_tail-warm4不纳入。旧32GiB不作加速比分母；无32B全CPU全流独立对照、旧严格数值失败及observer输出组/按角色唯一驱逐再访/全资源因果边缺口仍保留。请求和walk周期和不等于净全局周期损失。

## 发布

首项6e892445两次GitHub预检分别连接重置/无法连接443，未进入push，回执保留。本阶段普通提交本项小结果、全部统计/资源、接续记录和前阶段回执；排除key、walker gzip、旧大输入、其他工作区改动及另8行CHANGELOG。先核远端祖先再普通push、独立ls-remote精确HEAD后才记同步；回执publication-second-accepted.json。网络失败明确记录本地已保存、GitHub未同步，回执随下一实质阶段提交，勿循环造提交。
