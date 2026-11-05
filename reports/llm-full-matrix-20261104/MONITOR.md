# 本轮只读检查与交接

2026-11-05 当前执行服务为 `pim-llm-full-matrix-20261105-r1.service`，RAM 根为 `/dev/shm/pim-llm-full-matrix-20261105-r1`。用户已批准 24 GiB 总上限及三个指定 case 各补跑一次。八对模拟器/输入由同一个直接父进程启动和等待，退出码保存在各 case 的 `exit.json`。原批次在 11 月 4 日 22:25 停止，原根随后由用户会话清理。原调度器、旧收集助手和旧 PID 均属历史。

只读检查当前批次可执行 `resume_24g.py status`。本地唯一 Hidden 助手的命令和启动时刻记录在 [owner-launch.json](resume-20261105/owner-launch.json)，服务实际身份、亲和性、资源和两次 CPU ticks 见 [运行核验](resume-20261105/launch-verification.json)。主 [检查点](CHECKPOINT.json) 统计原 3 项与本次 51 项。本次服务及部署根采用独占创建，出现失败时应先检查原始证据和确切进程身份。

## 11 月 4 日原批次运行记录

54项正式全模型对照，不包括29项已通过的短窗门禁。1.7B/7B已有完整baseline、L1/STLB Oracle和大页对照复用；不做32B，不启动历史Stage541/542。

唯一执行根 `/dev/shm/pim-llm-full-matrix-20261104-v1`；当前服务 `pim-llm-full-matrix-20261104-v1-host-v2.service`，控制器 `successor.py`。优先读取远端 `controller-current.json`、`state.json`、`resource-policy.json`，不要根据旧PID恢复任务。

旧 `run.py` 父调度器被暂停是正常交接状态，不是卡死；其五对原模拟器/输入进程继续原运行。新控制器分别等它们实际退出、检查/proc中原start_ticks及退出码、验收完整输出；五项全部退出检查后才结束旧父调度器。严禁手动SIGCONT旧父调度器，否则可能重复派发。也不得再运行client.py run、prepare、handoff_client.py，或启动第二个successor。

当前内存仍8GiB：新旧两个cgroup的RSS和本轮RAM一起核算；系统可用>=32GiB、RAM<512MiB、每进程AS12GiB、服务交换上限与当前值0，固定CPU8–23。原五项继续使用自己的CPU；空闲lane只接从未运行的case。批次从原第一控制器启动起累计72h，单case原12h。24GiB的提议尚未获明确答复，不得自行提高。未来若用户批准，必须更新本地/远端resource-policy和新服务内存限制，并留下精确回执，不改模拟器/输入/配置。

本地 `collect_existing.py` 是唯一收集者，启动身份见collector-v2-launcher.json，OS锁owner.lock；按实际命令和CreationDate核验。`handoff_client.py` 仅保持服务器服务及SSH登录到最终归档完成，不是第二个collector。旧client.py已核对完整命令与UTC启动ticks后退出，其SSH/conhost子进程已核对并退出，见local-owner-handoff.json。重启任何收集者前必须先排除实际残留，禁止并发归档。

只读核验命令（会保存新的本任务小快照，不启动模拟器）：

```powershell
& C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe -B C:/pim_gemv/experiments/llm-full-matrix-20261104/live_status.py
```

每项完整数据通过输入规范化SHA、原始计数、布局、物理地址流、资源及小文件SHA后才进入accepted。预取净收益另用同MSHR无预取对照。遇失败保留failure/guard-failure及真实现场，不重跑已有/失败case。REPORT.md、CHECKPOINT.json自动更新；FINAL_AUDIT.json只在批次退出及本地归档完成后生成。最终归档、无残留与日志普通Git同步尚未完成，不能把运行中状态称最终验收。
