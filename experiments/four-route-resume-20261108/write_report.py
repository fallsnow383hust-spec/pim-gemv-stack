"""Save the explicit preparation outcome and compact continuation entry point."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import json
import time
from prepare import OUT,SOURCE,REPO,read,sha,write

def main():
    now=datetime.now(timezone(timedelta(hours=8))).isoformat()
    write(OUT/'CURRENT_STATUS.json',dict(time=time.time(),status='prepared_awaiting_personal_sudo_authentication',formal_started=0,
        baseline=dict(accepted=13,total=14,pending=1),oracle=dict(accepted=21,total=66,pending=45),
        full=dict(accepted=21,total=54,pending=33),pt5=dict(accepted=0,total=168,pending=168,old_execution_outcome='unknown'),
        next_action='Run START_AUTHENTICATED.cmd once; user enters server sudo password in SSH terminal',
        publication='pending'))
    write(OUT/'FAILURES_AND_FIXES.json',dict(time=time.time(),events=[
        dict(event='temporary_directories_disappeared_after_short_ssh_sessions',formal_started=0,
             observation='Both newly prepared /dev/shm task roots absent, persistent 32B root intact. Linger=no; effective default RemoveIPC indicated yes; no privileged journal evidence.',
             cause_status='consistent with logout cleanup; exact deleting actor not proven',
             repair='Bounded persistent SSH session during preparation and owner lifetime; verified local small executable backup and never-started-only restoration; no system policy change.'),
        dict(event='deployment_receipt_included_itself_on_recovery',formal_started=0,
             repair='Explicit PT5 payload allowlist; capture expected hashes before writing deployment receipt; independent runtime verification passed.'),
        dict(event='runtime_manifest_serialization_hash_mismatch',formal_started=0,
             repair='Assert JSON objects identical, then store exact canonical local bytes remotely; restoration hashes passed.'),
        dict(event='sudo_noninteractive_unavailable',formal_started=0,repair='Await personal authentication; never read or submit a password.')]))
    sources={p.relative_to(REPO).as_posix():sha(p) for p in SOURCE.glob('*.py')}
    prepared={p.relative_to(OUT).as_posix():sha(p) for p in OUT.rglob('*') if p.is_file() and p.suffix in ('.py','.cfg','.json','.cmd') and p.stat().st_size<8*2**20 and not any(k in p.parts for k in ('first-build-before-tmpfs-loss','source'))}
    write(OUT/'source-provenance.json',dict(time=time.time(),base_commit='09a269beca856b97db78fb66d045a3c99f76070d',
        prior_pt5_commit='c1a058f17823f2f58d319f55b31924bb13391921',source_files=sources,prepared_files=prepared,
        binaries=dict(thirtytwo='081e042570b2b80d947b42d47de35eaea7b3740bec4a45cefb6da984e5f55da3',
                      full='2121e6a0ce48fa564413572dcdcec920ee484288bc76b591dc060acd8a95202a',
                      pt5='3aee8d58efa701f584063215990ada518fd637178dae36777fc06557b82c4d18'),
        old_inputs='stat only; no old trace/GGUF scans or hashes'))
    body=f'''# 四路线接续准备 — 2026-11-08

更新时间：{now}。**准备和部署校验完成，等待本人sudo认证；本次正式启动0项。**

用户明确授权“四条路线都继续，保留已通过结果、接续未完成项”。入口为本目录 `START_AUTHENTICATED.cmd`；只运行一次，在SSH终端中本人输入服务器sudo密码。没有密码时不能启动受保护服务。启动会先核验/恢复尚未运行的临时小文件，再按先五级、后32B、最后旧完整模型的顺序准入；不是重置旧服务。`CURRENT_STATUS.json`只计独立验收回执。

|路线|保留通过|本次最多新尝试|执行范围|
|---|---:|---:|---|
|32B基线|13/14|1|head_tail-warm4；原64GiB布局|
|32B六Oracle|21/66|45|原11窗口中未验收的45项；不增加缺失窗口的新Oracle|
|旧1.7B/7B完整模型|21/54|33|原完整模型配置，旧四级layout及原baseline|
|五级页表代表层|0项本地验收|168|24窗口各新baseline及六Oracle；旧临时目录丢失，无法证明此前执行到何处|

两条32B路线共用CPU6/输入CPU2，先补基线后接续Oracle；五级CPU8/9单路；旧完整模型CPU10/11单路，三路模拟器可以重叠。旧完整模型从8路降低到1路以给32B和五级留余量，不提高任何原资源上限。32GiB整机可用内存及磁盘保留、swap0不变。32B仍AS128GiB、无固定任务RAM配额，启动每项须3次50GiB；低于准入线只等待到原截止，不先启动再补检查。五级8GiB、AS12GiB；旧完整模型24GiB、AS12GiB；两者任务RAM目录仍小于512MiB。32B现有输入和walker加新项余量共8,165,655,758B，小于8GiB；只stat旧大输入。

32B缺失基线保留从新服务启动到审核完成最多2小时；Oracle沿用原绝对截止**11月9日11:42:59.697194**；五级沿用**11月10日14:10:38.997187**。旧完整模型原批次已结束，本次为独立新尝试、从认证后启动起最多72小时，旧截止和失败记录不改写。所有路线新尝试失败均保留证据，不在本次自动重试。受剩余截止约束，不保证本轮全部完成。

## 校验与故障

`VALIDATION.json`核对待跑集合、保留项排除、32B及五级全部原窗口/预热/配置不变；新三槽CPU不交叉。五级从冻结源码重建，二进制SHA仍为3aee8d58…4d18；126项原C++自测、四级完整输出等价与七组五级合成门禁通过。两次构建都只是恢复临时二进制，没有正式case重放。32B/旧完整模型使用原冻结081e0425…55da3 / 2121e6a0…202a二进制。部署与来源SHA见source-provenance、deployment-check及各路回执。合成门禁和离线检查不计正式结果。

新临时目录在短SSH退出后消失；现场Linger=no，配置显示默认RemoveIPC=yes，但没有系统日志证明具体删除者。修复使用有期限的持久SSH会话和本地约2.7MB已校验二进制备份，不修改系统策略。恢复入口仅在新服务非活动、无本次owner.once/正式启动标志时允许恢复；正式开始后目录丢失必须停止并调查，不自动重建重跑。首次构建回执和准备失败均保留。sudo -n提示需要交互认证，因此当前仍未启动。

## 解释边界与下一步

所有旧结果只在各自原定义内比较。旧四级与新五级baseline不能交叉作收益分母；32B不能拿旧32GiB结果算64GiB加速比。原Oracle定义、预热、测量窗、地址布局及输入未改，不把walk周期和当净全局损失，不外推完整模型或相加Oracle收益；数值认证及observer缺口不因接续而消失。

认证后核对三个服务Invocation、控制器/工作进程身份、CPU/cgroup/limits/swap及实际内存；新增结果由原独立验收路径收回。所有旧accepted目录只读。后台是有限期收集器，未创建聊天定时监测。GitHub同步以publication.json为准；不上传密钥、模型、trace、walker或二进制。
'''
    write(OUT/'REPORT.md',body)
    log=body.replace('# 四路线接续准备 — 2026-11-08','# 2026-11-08：四路线接续准备，等待本人认证',1)
    log+='\n本次源码在experiments/four-route-resume-20261108，隔离运行资料在reports/four-route-resume-20261108；旧实验目录和其他工作区改动不覆盖。按AGENTS普通提交到独立codex/four-route-resume-20261108分支，先检查远端关系，push后独立ls-remote核验。\n'
    write(REPO/'docs/change-log/2026-11-08-four-route-resume.md',log)
    section='## 2026-11-08 — 四路线接续准备：1+45+33+168项，等待本人认证\n\n保留13/14、21/66和21/54；三模拟器槽位，原资源和Oracle/五级绝对截止不变。五级同SHA重建及门禁通过；修复临时目录会话退出丢失，正式尚未启动。[准备、验证与认证入口](docs/change-log/2026-11-08-four-route-resume.md)\n\n'
    write(OUT/'changelog-section.txt',section)
    p=REPO/'CHANGELOG.md';text=p.read_text('utf8');anchor='## 2026-11-08 — GEMV/PIM精简迁移包'
    assert section.splitlines()[0] not in text and anchor in text
    text=text.replace(anchor,section+anchor,1);write(p,text)
    print('Saved report, current status, failure evidence, source hashes and dated changelog')
if __name__=='__main__':main()
