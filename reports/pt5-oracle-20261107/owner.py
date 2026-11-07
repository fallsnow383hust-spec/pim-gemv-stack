"""Wait for the one collector, verify terminal server exit, then publish task logs."""
import json
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime,timedelta,timezone
from collector import ROOT,SERVER,remote,save,HIDDEN,report
from publish import main as publish


def main():
    with (ROOT/'owner.once').open('x') as f:f.write(str(time.time()))
    with (ROOT/'collector.stdout.log').open('xb') as out,(ROOT/'collector.stderr.log').open('xb') as err:
        p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/'collector.py')],stdout=out,stderr=err,creationflags=HIDDEN)
        save(ROOT/'collector-launch.json',dict(pid=p.pid,time=time.time(),argv=[sys.executable,'-B','-X','utf8',str(ROOT/'collector.py')]))
        rc=p.wait()
    save(ROOT/'collector-exit.json',dict(pid=p.pid,returncode=rc,wait_completed=True,time=time.time()))
    # The collector is an owned, reaped child; it cannot be mistaken for a reused PID.
    exit_receipt=None
    for _ in range(210):
        try:
            exit_receipt=remote("""import pathlib,subprocess,json
r=pathlib.Path(%r)
u=subprocess.run(['systemctl','show','pim-pt5-oracle-20261107.service','--property=ActiveState,SubState,MainPID,ControlGroup'],capture_output=True,text=True)
unit=dict(s.split('=',1) for s in u.stdout.splitlines() if '=' in s)
workers=[]
for q in pathlib.Path('/proc').iterdir():
 if not q.name.isdigit():continue
 try:
  command=(q/'cmdline').read_bytes()
  if str(r).encode() in command:workers.append(dict(pid=int(q.name),command=command.replace(bytes([0]),b' ').decode(),stat=(q/'stat').read_text()))
 except (FileNotFoundError,PermissionError,ProcessLookupError):pass
j=subprocess.run(['journalctl','-u','pim-pt5-oracle-20261107.service','-n','60','--no-pager','-o','short-iso'],capture_output=True,text=True)
print(json.dumps(dict(unit=unit,workers=workers,state=json.loads((r/'state.json').read_text()) if (r/'state.json').exists() else None,failure=json.loads((r/'failure.json').read_text()) if (r/'failure.json').exists() else None,journal=dict(returncode=j.returncode,stdout=j.stdout,stderr=j.stderr))))
"""%SERVER)
            save(ROOT/'server-terminal-exit.json',exit_receipt)
            if not exit_receipt['workers'] and exit_receipt['unit'].get('MainPID','0')=='0' and exit_receipt['unit'].get('ActiveState') in ('inactive','failed'):break
        except Exception as exc:save(ROOT/'exit-check-failure.json',dict(time=time.time(),error=repr(exc)))
        time.sleep(10)
    count=report()
    complete=bool(exit_receipt and exit_receipt.get('state') and exit_receipt['state'].get('status')=='complete' and count==168 and rc==0 and not exit_receipt['workers'])
    state='全部完成并验收' if complete else '停止或收尾待核验；失败证据保留，不自动重跑'
    now=datetime.now(timezone(timedelta(hours=8)));date=now.strftime('%Y-%m-%d')
    body=f'''# 五级页表六种Oracle终态记录\n\n记录时间：{now.isoformat()}。状态：{state}，已验收{count}/168。\n\n定义、来源、版本、参数和资源边界继承准备日志及manifest.json；没有修改实验定义或增加case。新五级baseline仅与自身同窗口Oracle配对，四级旧结果保留。\n\n逐项周期、收益和边界见reports/pt5-oracle-20261107/RESULTS.md；每项原始output、计数、输入SHA、资源和acceptance在accepted。Windows收集进程真实wait退出码{rc}；服务器退出状态见server-terminal-exit.json。未确认的退出不能写成无残留。\n\n本记录通过独立codex/pt5-oracle-20261107工作树普通commit/push；同步结果以publication-terminal.json独立ls-remote回执为准。\n'''
    rel=f'docs/change-log/{date}-pt5-six-oracles-terminal.md'
    path=Path('C:/pim_gemv')/rel;path.write_text(body,encoding='utf8');save(ROOT/'terminal-log-path.json',dict(path=rel))
    (ROOT/'changelog-terminal.txt').write_text(f'## {date} · 五级页表六种Oracle终态\n\n{state}，验收{count}/168。保留失败及退出证据，不自动重跑。[终态日志]({rel})\n',encoding='utf8')
    publish('terminal')


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        save(ROOT/'owner-failure.json',dict(time=time.time(),error=repr(exc)))
        raise
