"""Preserve the verified empty first capture before registering a new attempt."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT=Path('/tmp/pim-qwen72b-sampled-20261117')
ARCHIVE=ROOT/'failed-20261117-1906'
NAMES=('capture','stream','timing')


def main():
    if Path.cwd()!=ROOT or ROOT.is_symlink() or ROOT.stat().st_uid!=os.getuid():
        raise ValueError('unexpected workspace')
    if subprocess.check_output(['findmnt','-no','FSTYPE','-T',str(ROOT)],text=True).strip()!='tmpfs':
        raise ValueError('not the private tmpfs')
    ongoing={}
    for n in NAMES:
        name='pim-qwen72b-sampled-'+n+'-20261117.service'
        props=dict(s.split('=',1) for s in subprocess.check_output(
            ['systemctl','--user','show',name,'-p','ActiveState','-p','Result','-p','MemoryPeak','-p','InvocationID'],text=True).splitlines())
        if props['ActiveState'] not in ('inactive','failed'):raise ValueError('first attempt is still active')
        ongoing[n]=props
    if not ARCHIVE.exists():ARCHIVE.mkdir(mode=0o700)
    def prior(name):
        new=ARCHIVE/name
        return new if new.exists() else ROOT/name
    cap=prior('capture')
    error=json.loads(prior('capture-failure.json').read_bytes())
    if 'Pin exit -7' not in error['traceback'] or (cap/'capture.json').is_file() or (cap/'markers.jsonl').stat().st_size!=0:
        raise ValueError('expected the failed pre-ROI attempt with no accepted result')
    if any(prior('timing').glob('*/*/accepted.json')):raise ValueError('found accepted timing output')
    if (ROOT/'attempt-r2.json').exists():raise ValueError('second attempt already prepared')
    for item in ('capture','timing','capture-failure.json','stream-ready.json','stream-failure.json'):
        old=ROOT/item
        if not old.exists():continue
        dest=ARCHIVE/item
        if old.is_symlink() or old.resolve().parent!=ROOT or dest.exists():raise ValueError('unexpected archive entry')
        old.rename(dest)
    meta=dict(status='first_attempt_preserved',time=time.strftime('%Y-%m-%dT%H:%M:%S%z'),units=ongoing,
              error=error,markers_bytes=(ARCHIVE/'capture/markers.jsonl').stat().st_size,
              compressor=json.loads((ARCHIVE/'capture/stream.json').read_bytes()),
              native_log_sha256=hashlib.sha256((ARCHIVE/'capture/pin.log').read_bytes()).hexdigest())
    (ROOT/'attempt-r2.json').write_text(json.dumps(meta,indent=2)+'\n')


if __name__=='__main__':main()
