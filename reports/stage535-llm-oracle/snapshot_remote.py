"""Read only this campaign's small evidence and verify PID identities live."""
import hashlib,json,os,pathlib,time
BASE=pathlib.Path('/home/xfy/projects/pim-gemv-stack-stage512-20260927')
out=dict(at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),campaigns={})
def read(p):return json.loads(p.read_text())
def identity(row):
    p=pathlib.Path(f"/proc/{row['pid']}")
    try:
        same=p.joinpath('stat').read_text().split(') ',1)[1].split()[19]==row['start_ticks']
        argv=p.joinpath('cmdline').read_text().rstrip('\x00').split('\x00')
        expected=[str(x) for x in row['command']]
        # taskset execs its command without changing PID/start time.
        if expected[:2]==['taskset','-c']:expected=expected[3:]
        return dict(live=same,command_matches=argv==expected,
            pgid=os.getpgid(row['pid']),sid=os.getsid(row['pid']))
    except (FileNotFoundError,ProcessLookupError):return dict(live=False,command_matches=False)
for name in ('stage535-llm-oracle-v1','stage535-full28-w8-m8-v1'):
    root=BASE/name;files={};cases={}
    for filename in ('state.json','launch.json','manifest.json','resources-current.json','layout-identity.json','driver-sha256.json','results.json','replay-progress.json','driver-preflight/verification.json'):
        p=root/filename
        if p.is_file():
            assert p.stat().st_size<2*1024**2;files[filename]=read(p)
    if 'launch.json' in files:files['live_controller_identity']=identity(files['launch.json'])
    for case in ('baseline','pim_l1','pim_stlb','pim_pwc','pte_l1d','pte_l2','pte_llc'):
        folder=root/case if name=='stage535-llm-oracle-v1' else root/'replays'/case
        if not folder.exists():continue
        row={}
        for filename in ('process.json',case+'.process.json','validation.json','results.json','config.json'):
            p=folder/filename
            if p.is_file():row[filename]=read(p)
        for filename in ('process.json',case+'.process.json'):
            if filename in row:row['live_process_identity']=identity(row[filename])
        for filename in ('replay.log',case+'.log'):
            p=folder/filename
            if p.is_file():
                assert p.stat().st_size<2*1024**2
                lines=[s for s in p.read_text().splitlines() if s.startswith('STAGE511_PROGRESS ')]
                row['last_progress']=json.loads(lines[-1].split(' ',1)[1]) if lines else None
                row['progress_records']=len(lines)
        cases[case]=row
    out['campaigns'][name]=dict(files=files,cases=cases)
print(json.dumps(out,indent=2))
