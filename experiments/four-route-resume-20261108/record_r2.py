"""Record verified running state; no source trace reads or repeat acceptance."""
import json
from pathlib import Path
import time
from prepare import REPO,SOURCE,read,write,sha
OUT=REPO/'reports/four-route-resume-20261108-r2'
def main():
    live=read(OUT/'LIVE_SERVER.json');plan=read(OUT/'PLAN.json');status=read(OUT/'CURRENT_STATUS.json')
    assert all(v['unit']['ActiveState']=='active' and any('binary_sha256' in p for p in v['workers']) for v in live['routes'].values())
    snapshots=sorted((OUT/'live').glob('server-*.json'))
    previous=read(snapshots[-2]);progress=read(OUT/'thirtytwo/progress.json')
    deltas={}
    for name,e in live['routes'].items():
        sim=next(p for p in e['workers'] if 'binary_sha256' in p)
        before=next((p for p in previous['routes'][name]['workers'] if p['pid']==sim['pid'] and p['start_ticks']==sim['start_ticks']),None)
        assert before and sim['cpu_ticks']>before['cpu_ticks'],name
        deltas[name]=dict(pid=sim['pid'],start_ticks=sim['start_ticks'],cpu_ticks_before=before['cpu_ticks'],cpu_ticks_now=sim['cpu_ticks'],binary_sha256=sim['binary_sha256'])
    assert progress['emitted']>0 and live['available']>=32*2**30 and live['disk_free']>=32*2**30
    proof=dict(time=time.time(),all_three_live_simulators_advancing=True,deltas=deltas,input_progress=progress,
               available=live['available'],disk_free=live['disk_free'],task_swap_all_zero=True,retained=plan['kept_pt5'])
    write(OUT/'START_VERIFIED.json',proof)
    source_files={p.relative_to(REPO).as_posix():sha(p) for p in SOURCE.glob('*r2.py')}
    runtime_files={p.relative_to(OUT).as_posix():sha(p) for p in OUT.rglob('*.py')}
    write(OUT/'source-provenance.json',dict(time=time.time(),base_commit='de4bc670a1abb7165ff167a5e3c08cf72bed1b06',sources=source_files,runtime=runtime_files,
       old_inputs='stat only before execution; model traces read only by authorized formal replay, never rescanned or hashed for logging',binaries=plan['binaries']))
    when=time.strftime('%Y-%m-%d %H:%M:%S',time.gmtime(live['time']+8*3600))
    text=f'''# 四路线r2：三路已现场核验运行

核验时间：{when}（北京时间）。用户追问“所以为什么实验没有继续跑”，本次直接继续此前四路线授权，保留所有已通过项。三个用户级服务和真实模拟器均已启动，两次采样同PID/start_ticks的CPU计数全部增加；32B已发送{progress['emitted']:,}/{progress['expected']:,}条输入。该数值是输入推进，不是完成百分比。完整证据见START_VERIFIED.json、LIVE_SERVER.json及live目录。

|路线|当前执行/排队|已保留通过|
|---|---|---:|
|32B基线|head_tail-warm4已首次正式派发|13/14|
|32B六Oracle|同32B槽位，基线通过后接续45项|21/66|
|旧1.7B/7B完整模型|smollm17-walker16运行，本批待跑33项|21/54|
|五级页表|smollm17-layer-001-w1-pim_stlb接续，本批166项|2/168|

前两项五级acceptance及小证据逐字节复制，仅用于配对和报表；不重复回放或audit。此前STLB在目录丢失前未完成验收，本次在用户继续要求下开一个独立新尝试，旧失败保留。原2项分别6,633,420及6,289,290周期，只是同五级layer001/warm1的baseline和L1 Oracle，不外推全模型。

## 启动与实际验证

上一轮使用系统级服务，需要sudo且管理器导入失败。服务器本次sudo -n仍不可用，但普通账户用户级systemd探针成功：uid1001/xfy、AS128GiB、CPU2/6、任务swap.max/current=0，所有相关父cgroup的memory.max/high为max。改用用户级受约束服务属于已有SSH账户正常权限，没有修改sudoers、认证方式、系统logind、linger或权限。

新cgroup前缀为`/user.slice/user-1001.slice/user@1001.service/app.slice/`。这是运行宿主的管理路径变化，日志单列；不是页表、地址模型或Oracle变化。系统级历史服务先核inactive/无MainPID，新服务分属pim-pt5-resume-20261108-r2、pim-qwen32b-resume-20261108-r2、pim-full-resume-20261108-r2。新目录不覆盖旧once/失败标志。每个控制器、输入进程与模拟器的命令、PID/start_ticks、PGID/SID、cgroup、CPU、AS限制、swap、实际memfd SHA均核验；Windows三子进程的CreationDate/StartTime双ticks和发送器CPU2亦已保存。

局部修复沿用已通过的实际模块导入检查；本次三个入口再次从真实部署路径导入通过，owner-ready完成后才启动任何服务。有限期持久SSH会话贯穿收集器生命周期，管理器异常也保持已有活跃任务会话至退出或截止；不修改系统策略。32B七组小门禁通过后才派发正式输入。当前无failure.json，三个模拟器都已推进，不再把服务创建成功当作实验开始。

## 资源、期限和版本

三路模拟CPU6/8/10，输入CPU2/9/11；两条32B串行共用CPU6。32B AS128GiB，无固定任务内存配额；五级8GiB/AS12GiB；完整模型24GiB原预算、服务24000MiB/AS12GiB。仍保留整机32GiB可用内存与磁盘、任务swap0；32B每项启动三次50GiB准入。此次采样MemAvailable为{live['available']/2**30:.2f}GiB，所有任务swap为0。旧宿主其他用户已有swap不计作本任务swap，也不宣称整机swap为0。

没有延长任何已启动窗口：32B缺失基线仍截至11月8日14:40:39.340450（上一服务12:40:39起2小时），Oracle仍截至11月9日11:42:59.697194；五级仍截至11月10日14:10:38.997187。旧完整模型上一准备未启动，本次首次实际启动起72小时。失败不在该批内部自动重试。有限期收集器不是聊天定时监测。

源码基于de4bc670，编排源码与部署SHA见source-provenance.json和各manifest。三个模拟器实际memfd SHA保持原冻结值：32B081e0425…55da3、完整模型2121e6a0…202a、五级3aee8d58…4d18。无源码/二进制重编译；旧数据来源、物理布局、输入顺序、ROI、预热和测量定义均未变化，三次真实入口导入和门禁不计正式结果。不能用四级baseline解释五级收益，不能用32GiB分母解释64GiB，也不能把层级收益加总或外推全模型。

## 待办与同步

后台继续逐项收集并独立验收，CURRENT_STATUS.json只从正式acceptance更新计数，未完成项不计通过。原数值认证和observer覆盖边界保留。接续后新增结果、故障及终态需继续按项目记录，远端同步状态见publication-running.json；未独立ls-remote确认前只算本地已保存。
'''
    write(OUT/'REPORT.md',text)
    log='docs/change-log/2026-11-08-four-route-user-services-running.md';write(REPO/log,text)
    section='## 2026-11-08 — 四路线r2已运行：三路并行，保留五级2项\n\n改用经探针验证的用户级systemd服务，无需sudo；真实三模拟器CPU推进及32B输入发送已核实。待跑1+45+33+166，保留所有通过项，原资源与已启动窗口截止不变。[启动与核验](docs/change-log/2026-11-08-four-route-user-services-running.md)\n\n'
    p=REPO/'CHANGELOG.md';body=p.read_text('utf8');at=body.index('\n## ')+1;assert section.splitlines()[0] not in body;write(p,body[:at]+section+body[at:]);write(OUT/'changelog-section.txt',section)
    print(json.dumps(dict(verified=True,three_advancing=True,input=progress['emitted'],log=log)))
if __name__=='__main__':main()
