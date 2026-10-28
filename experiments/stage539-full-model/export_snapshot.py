"""Snapshot small new-stage evidence only. Never traverse old input directories."""
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tarfile

ROOT=Path(__file__).resolve().parent


def main():
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    live=[]
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            c=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
            if str(ROOT) not in c or int(p.name)==os.getpid():continue
            raw=(p/'stat').read_text();f=raw[raw.rfind(')')+2:].split()
            live.append(dict(pid=int(p.name),start_ticks=int(f[19]),pgid=int(f[2]),sid=int(f[3]),
                             user_ticks=int(f[11]),system_ticks=int(f[12]),command=c))
        except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()
         if l.startswith(('MemAvailable:','MemTotal:'))}
    snapshot=dict(time=now,live=live,disk_free=shutil.disk_usage(ROOT).free,**mem,
                  new_storage_bytes=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file()))
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    # Read each file once, hash and archive those exact bytes, including live
    # logs as a timestamped snapshot. Their later growth is not a mismatch.
    data={}
    for p in ROOT.rglob('*'):
        if p.is_file() and p.suffix in ('.json','.jsonl','.cfg','.txt','.py','.cc','.log','.sha256'):
            if p.stat().st_size>16*1024**2:raise ValueError('oversized evidence '+str(p))
            data[str(p.relative_to(ROOT)).replace('\\','/')]=p.read_bytes()
    assert len(data)<3000 and sum(map(len,data.values()))<96*1024**2
    data['LIVE-SNAPSHOT.json']=(json.dumps(snapshot,indent=2)+'\n').encode()
    manifest={n:dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest()) for n,b in data.items()}
    data['SNAPSHOT-MANIFEST.json']=(json.dumps(manifest,indent=2)+'\n').encode()
    archive=ROOT/('evidence-'+stamp+'.tgz')
    with tarfile.open(archive,'x:gz') as t:
        for n,b in sorted(data.items()):
            i=tarfile.TarInfo(n);i.size=len(b);i.mode=0o644;t.addfile(i,io.BytesIO(b))
    print(json.dumps(dict(path=str(archive),bytes=archive.stat().st_size,
                         sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),files=len(manifest),snapshot=snapshot)))


if __name__=='__main__':main()
