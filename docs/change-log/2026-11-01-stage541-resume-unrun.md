# 2026-11-01：Stage541仅接续未运行的7B 48项

用户要求实验进展并追问停止后为何没有继续。此前安全停止后仅收尾、删除监测，没有落实已授权剩余项；本次纠正执行安排，主动完成安全接续，而不是把72/120当作任务完成。

## 现场与原因

11:35:51现场核验原队列status=failed、完成74项含2gate，controller/producer/simulator均无残留，Windows旧收集进程也不存在。source stat与原合同一致，MemAvailable约45.10GiB，RAM目录约294.04MiB。原问题是收集SSH超时、助手后来退出，服务器在归档等待中发现进程swap而停止；旧失败未保存具体swap字节/PID，不能补造根因。原控制器按固定顺序从头开始，不支持直接恢复。

## 修改前后与来源

新增resume_contract.py/resume_controller.py/launch_resume.py，严格核对原122项顺序及74项已完成前缀、同一state SHA和全部既有result/output/producer/config SHA；拒绝任何额外或未验收目录。仅生成原计划48项后缀。原controller、run_remote、stream_native、validate_case、配置、MMU、模拟器字节均核对冻结哈希，未修改。源大trace仅stat身份检查，未重hash。

冻结模拟器a35215daf4e58136bfa5f08968cf50f00be48951205af3d109e4c09e188debbe，full_pages/2组/96周期/128B返回及现有共享流量抽象不变。policy规范化SHA仍7bcae73af04709c7e56067c73a80b172c3a24691c8ec6383c74b9a31d0aa6276，旧失败state字节SHA e96fc78b01daadccfa2e91a303f6091562216f89226f9fd7752d05f9fb73e7b0。具体源码和配置字节SHA列于reports/stage541-layer-sampling/milestones/resume-plan-20261101.json及resume-launch-20261101.json。

新宿主服务只对本任务设置MemorySwapMax=0，并在进入每次资源检查时读取cgroup。新guard失败保留当时snapshot，而不只写异常字符串；模拟器计算/翻译行为不变。原失败state/events/log/launch/ack资源保存在服务器recovery-20261101，历史结果和本地原失败state保留。已验证归档的265467438B旧入口新RAM副本按原授权释放，没有删除历史源trace或本地归档。

本地collect_once支持controller-current身份指针，加入OS互斥锁、SSH保活及900秒新样本传输上限，保留partial和错误；不改变流内容或独立summarize逻辑。新隐藏助手按60秒间隔收集，核验StartTime和命令，收集助手自身从不重启模拟器。此前助手实际退出原因仍未知；这次只修复可确认的无界传输/并发/新身份读取风险。

## 验收与实际启动

12项本地测试通过：原7项输入语义/选层测试，加5项接续检查，覆盖仅48项后缀、拒绝未验收目录/重复完成/其他失败以及预算不重置。一次前台收集返回identity_ok=true、72正式＋2gate，之后才隐藏启动常驻助手，未并发collect_once。

11:40:04新控制器已运行；11:42:22首层样本准备完成，361912843B，压缩SHA a399344b7103cdc6ce330b62987f5cfebb564056cf95cbfeca80031e3744a853，低于384MiB；随后实际启动qwen7b-layer-001-w1-baseline。11:42:53核验controller PID2799048、producer2799471、simulator2799472的/proc启动ticks、完整命令、PGID/SID与CPU2/6绑定，生产者scanned已超过1.2亿，emitted增长。PID只是该时刻身份，后续仍须核验。

现场RSS+RAM约2.72GiB、MemAvailable约43.46GiB，cgroup swap.max/current均0，oom/oom_kill为0。未下载模型、构建新模拟器、修改系统全局设置、增加持久服务器输出或触碰其他项目。Shell初次SSH/CIM被沙箱拒绝后使用已授权的只读提升执行；一次本地报告补丁因标题不匹配未写入，读取标题后按实际文本更新，不影响实验。

## 限额与比较边界

原8GiB RSS+RAM、32GiB系统余量、12GiB地址空间、512MiB RAM、384MiB单缓存、8GiB本地样本、零swap、CPU2/6及12h/case、6h/prepare均保持。队列预算按累计控制器尝试的wall time计：旧启动至失败89896秒，接续至多169304秒，共259200秒=72h；包含旧归档等待，不把接续重置为新的72h。已停止没有进程的时间不计运行预算，故日历结束时刻顺延，此口径在合同与报告中明确披露。用户11月1日要求继续后的新接续服务也以剩余秒数设置RuntimeMaxSec。

模拟指标可与同输入/布局/预热的原参考配对；宿主新增私有无swap服务影响的是运行控制和宿主回放时间，不改模拟周期定义。仍用原二进制和语义输入指纹、全局VM及计数核验，不把含producer_result路径的整流SHA称独立指令体hash。1.7B60项、7B12项和科学176项结果不重跑；尚无新7B采样误差，不把准备/启动作为完成。更大模型、窗口、硬件及科学矩阵扩展未启动。

## 监测和发布

本次恢复自动监测应只覆盖剩余LLM工作，读取新MONITOR与身份指针；科学已完成，不再重启。原失败和10月31日关闭监测的事实保留，不能覆盖历史。新监测只有在完整验收、最终汇总、同步及无残留核验后结束；遇故障先定位并在原授权范围内处理未运行项。

本轮仅暂存新增接续/收集代码、冻结合同、现场小证据和日志；其他源码/PPT未提交改动保留。GitHub状态以实际普通push及远端核验后补记，不在启动时预报同步成功。

自动监测恢复：应用确认创建`stage541-7b`，ACTIVE，每30分钟检查当前聊天，只在有意义变化时通知；常驻本地收集每60秒工作。第一次工具调用缺少当前线程目标，返回参数错误未创建；补上destination=thread后创建一次成功，没有重复监测。旧stage541删除历史保留。

补充验收：新增两项收集锁测试，验证竞争写入被拒绝、异常后锁正常释放，均通过；连同上述12项共14项。首次两测试受Windows沙箱默认临时目录权限限制失败，改用已核对位于项目内的临时目录后通过，生产收集逻辑未因该测试变动。首层新样本已完成本地361912843B/SHA核验，收据另存小文件，不上传trace。GitHub首次只读分支查询低速超时，保留失败，继续普通非强制推送。

发布结果：本地实现提交`25a2f1428a20febb9988162517df5dd3e86eda6c`，分支`codex/pim-vecmat-20261028`，仅26项本任务文件；暂存检查保留原报告目录的trace/日志排除规则，仅增加collector.lock，未纳入大型样本、正在变化的原始证据镜像或其他PPT/源码修改。普通push因GitHub:443连接失败；一次临时回环SSH转发只读ls-remote仍15秒低速超时，未进行第二次push，转发已确认关闭，全局Git/网络配置不变。当前**本地已保存、GitHub未同步**，留给已恢复监测普通重试。

11:49:47现场生产者已推进至seq129000001、emitted9470359；11:51:33常驻助手仍确认identity_ok=true、72正式＋2gate、首层baseline运行中。RSS+RAM约2.72GiB、系统可用约43.49GiB、任务swap0及cgroup OOM0，尚无新增正式case完成，不提前计算7B采样误差。
