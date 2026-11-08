"""Read-only failure close and local documentation. Never restarts a task."""
import json
from pathlib import Path
import time
from prepare import OUT,REPO,SOURCE,REMOTE,remote,read,write,sha

def main():
    evidence=remote('''import pathlib,os,json,subprocess,time
r=pathlib.Path(%r);out=dict(time=time.time(),units={},workers=[],files={})
for name in ['pim-pt5-resume-20261108.service','pim-qwen32b-resume-20261108.service','pim-full-resume-20261108.service']:
 p=subprocess.run(['systemctl','show',name,'-p','ActiveState','-p','MainPID','-p','ControlGroup','-p','InvocationID'],capture_output=True,text=True,check=True)
 out['units'][name]=dict(s.split('=',1) for s in p.stdout.splitlines())
for name in ['launch-failure.json','pt5-start.json','thirtytwo-start.json','full-start.json','thirtytwo/failure.json','thirtytwo/activation-window.json','thirtytwo/completed.json']:
 p=r/name;out['files'][name]=json.loads(p.read_bytes()) if p.exists() else None
for p in pathlib.Path('/proc').iterdir():
 if not p.name.isdigit() or int(p.name) in (os.getpid(),os.getppid()):continue
 try:
  argv=(p/'cmdline').read_bytes().split(bytes([0]));cg=(p/'cgroup').read_text()
  if any(x.startswith(b'/') and any(v in x for v in [str(r).encode(),b'pim-pt5-resume-20261108',b'pim-full-resume-20261108']) for x in argv) or any(v in cg for v in ['pim-pt5-resume-20261108.service','pim-qwen32b-resume-20261108.service','pim-full-resume-20261108.service']):
   out['workers'].append(dict(pid=int(p.name),argv=[v.decode(errors='replace') for v in argv],stat=(p/'stat').read_text(),cgroup=cg))
 except (FileNotFoundError,PermissionError,ProcessLookupError):pass
out['pt5_root_exists']=pathlib.Path('/dev/shm/pim-pt5-resume-20261108-v1').exists()
out['full_root_exists']=pathlib.Path('/dev/shm/pim-full-resume-20261108-v1').exists()
out['thirtytwo_run_directories']=[p.name for p in (r/'thirtytwo/runs').glob('*') if p.is_dir()]
out['all_inactive']=not out['workers'] and all(u['MainPID']=='0' and u['ActiveState'] in ('inactive','failed') for u in out['units'].values())
print(json.dumps(out))
'''%REMOTE)
    incident=OUT/'failure-20261108-1301';write(incident/'server-exit.json',evidence)
    assert evidence['all_inactive'] and not evidence['thirtytwo_run_directories']
    accepted=[]
    for p in sorted((OUT/'pt5/accepted').glob('*/acceptance.json')):
        row=read(p);accepted.append(dict(case=p.parent.name,receipt_sha256=sha(p),metrics=row['metrics'],input_sha256=row['input_sha256']))
    assert len(accepted)==2
    write(incident/'accepted-index.json',accepted)
    status=dict(time=time.time(),status='failed_closed_no_automatic_retry',formal_running=0,
        baseline=dict(accepted=13,total=14,new_started=0),oracle=dict(accepted=21,total=66,new_started=0),
        full=dict(accepted=21,total=54,new_started=0),pt5=dict(accepted=2,total=168,last_unaccepted_case='smollm17-layer-001-w1-pim_stlb',remaining_unaccepted=166),
        startup_fix='validator import path corrected; three real entry imports pass; owner-ready gate added before authentication; bounded session preserved on future owner failure',
        evidence='failure-20261108-1301/server-exit.json',next_action='Review a new continuation after this failed attempt; preserve accepted cases and original deadlines; do not rerun START_AUTHENTICATED.cmd',
        publication='local_saved_github_unsynced')
    write(OUT/'CURRENT_STATUS.json',status)
    log='docs/change-log/2026-11-08-four-route-startup-failure.md'
    body='''# 2026-11-08：四路线启动故障收尾；五级2项通过

用户在准备交付后问“在做嘛？”。只读检查发现用户已于12:39运行认证入口，五级服务已实际启动；旧CURRENT_STATUS仍停在待认证，已更正，不能再以旧摘要回答现场状态。

## 现场与正式结果

13:01及本次独立复核：五级、32B、完整模型三个新服务均inactive/MainPID0，服务器及Windows匹配工作进程为空；五级与旧完整模型tmpfs目录不存在。32B没有runs子目录、没有正式发送器或新baseline/Oracle结果。基线仍13/14、Oracle仍21/66、旧完整模型仍21/54。退出证据见reports/four-route-resume-20261108/failure-20261108-1301。

五级本地保存2/168项独立验收：SmolLM2-1.7B layer-001/warm1新baseline为6,633,420周期，L1 Oracle为6,289,290周期，周期减少5.187822%，加速比1.054717。两项输入SHA均549698cfc42ae1f205106bbcec0258b5e130ce6b5decd102375606b3d7ad9552。结果已在原运行中独立验收，本次只读取小回执/指标及摘要，没有重做audit或回放。最后可见case为pim_stlb，未见完整验收，不算通过；临时目录丢失，无法恢复其完整退出/资源证据。其余165项未见派发证据。

## 原因、修复与验证

这是本次启动脚本问题：full/collector_new.py导入client→common→validate_case时，冻结validate_case.py实际在bundle子目录，但入口未加入该搜索路径。完整模型收集器立即退出；owner查询已退出子进程的CIM身份又报错，导致owner提前结束，32B发送器从未启动。32B控制器等待发送器10分钟后自行失败；启动器等待基线launch超时；五级收集器后来报告tmpfs目录不存在并退出。会话保持由已退出owner持有，因此未能保护整个批次；目录被谁删除仍没有系统日志证明，不把这个判断扩展为确定的系统根因。

保留旧owner/auth/收集入口、stderr、检查点和失败回执后，修正完整模型bundle导入路径；认证前实际导入五级collector、完整模型collector、32B sender，三者全部通过，取代仅编译语法的不足。新增owner-ready握手，收集器未就绪不启动远端服务；管理进程后续失败时，若已有工作子进程/服务仍活动，保持原有界SSH会话到退出或硬截止，不因此自动派发/重试。源码及部署副本均修正，没有再次启动任何服务或模型case。旧owner.once等失败标志完整保留，旧认证入口因此不能直接再次使用。

源码基于本次准备提交df017d6f4edc130391505921914b38f84bda9b1f；本次新源码SHA见failure-20261108-1301/fix-source-sha.json。冻结32B/full/PT5二进制分别仍为081e0425…55da3、2121e6a0…202a、3aee8d58…4d18。数据来源及元数据继承原manifest，不扫描/hash大trace/GGUF。新导入检查是启动回归检查，不是正式性能实验。

## 边界与待办

保留2项五级结果，不自动重跑末次未验收项，不恢复旧服务或重置原Oracle/五级截止。下一次接续必须在新记录中明确保留两项、末次未验收case如何处理以及剩余截止；当前无活动实验或定时监测。五级收益只与自己的同窗口新baseline比较，不能与旧四级、旧完整模型或32B分母混用，不外推全模型。旧16条工作区CHANGELOG片段及其他任务改动保留。

本次准备分支之前GitHub预检两次失败，仍本地已保存、GitHub未同步；本次普通提交及补推结果以publication-failure-close.json为准，未独立核验成功前不声称远端完成。
'''
    write(REPO/log,body)
    lead='## 2026-11-08：启动失败已停止，五级2/168保留\n\n三服务已现场核实退出；32B及旧完整模型没有新正式case。完整模型收集器导入路径已修正，三入口实际导入通过；旧认证入口不可重复使用。[故障、修复及边界](../../docs/change-log/2026-11-08-four-route-startup-failure.md)\n\n'
    report=OUT/'REPORT.md';text=report.read_text('utf8');write(report,text.split('\n',1)[0]+'\n\n'+lead+text.split('\n',1)[1].lstrip())
    section='## 2026-11-08 — 四路线启动故障收尾：五级2/168，其余无新正式项\n\n收集器缺少bundle导入路径导致管理进程退出，32B等发送器超时；三服务均已停止。已修复并通过真实导入检查，保留2项和失败证据，不自动重跑。[故障与修复](docs/change-log/2026-11-08-four-route-startup-failure.md)\n\n'
    p=REPO/'CHANGELOG.md';text=p.read_text('utf8');at=text.index('\n## ')+1;write(p,text[:at]+section+text[at:])
    write(incident/'changelog-section.txt',section)
    write(incident/'fix-source-sha.json',{p.relative_to(REPO).as_posix():sha(p) for p in [SOURCE/'collector_full.py',SOURCE/'owner.py',SOURCE/'auth.py',OUT/'full/collector_new.py',OUT/'owner.py',OUT/'auth.py']})
    print(json.dumps(dict(status=status['status'],pt5_accepted=2,formal_running=0,all_services_inactive=True,log=log)))
if __name__=='__main__':main()
