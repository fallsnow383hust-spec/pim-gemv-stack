"""Read-only post-run /proc identity audit; never signal or restart a process."""
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]/'reports/stage540-sampled-traces'
CODE=r'''
import datetime,json,os,shutil,sys
from pathlib import Path
jobs=json.load(sys.stdin);rows=[]
for old in jobs:
    p=Path('/proc')/str(old['pid'])
    row={'original':old}
    try:
        stat=(p/'stat').read_text().split(') ',1)[1].split()
        now=dict(pid=old['pid'],start_ticks=int(stat[19]),pgid=os.getpgid(old['pid']),sid=os.getsid(old['pid']),
                 command=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode())
        row['same_process_present']=now==old
        row['pid_reused_for_other_process']=now!=old
    except (FileNotFoundError,ProcessLookupError):
        row['same_process_present']=False;row['pid_reused_for_other_process']=False
    rows.append(row)
mem=next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))
print(json.dumps(dict(time=datetime.datetime.now(datetime.timezone.utc).isoformat(),
 status='passed' if not any(x['same_process_present'] for x in rows) else 'residual_detected',
 processes=rows,available_memory_bytes=mem,disk_free_bytes=shutil.disk_usage('/home/xfy/projects').free)))
'''


def main():
    rows=json.loads((ROOT/'replay-validation.json').read_text())['validated']
    jobs=[json.loads((ROOT/'runs'/r['directory']/'response.json').read_text())['process_identity'] for r in rows]
    command="python3 -B -c 'exec(bytes.fromhex(\""+CODE.encode().hex()+"\"))'"
    argv=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15',
          '-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server',command]
    result=subprocess.run(argv,input=json.dumps(jobs).encode(),capture_output=True,timeout=30)
    if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace'))
    data=json.loads(result.stdout)
    (ROOT/'process-audit-final.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    assert data['status']=='passed'
    print(json.dumps(dict(status=data['status'],processes=len(jobs),free_gib=data['disk_free_bytes']/2**30,
                         available_gib=data['available_memory_bytes']/2**30)))


if __name__=='__main__':main()
