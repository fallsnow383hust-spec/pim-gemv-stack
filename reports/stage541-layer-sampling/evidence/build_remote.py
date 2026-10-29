"""Recompile only the host reader object, link immutable Stage537 objects."""
import difflib
import json
import os
from pathlib import Path
import resource
import shlex
import subprocess
from reader_patch import patch,FROZEN_RUNNER_SHA
from remote_common import ROOT,SERVER,write_json,sha,bounded_command,executable_fd,stamp

def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_AS,(12*1024**3,12*1024**3))
    os.sched_setaffinity(0,{2})
    old=SERVER/'stage537-scale-pilot-v1'
    source=old/'source/native/champsim_stage3/runner.cc'
    assert sha(source)==FROZEN_RUNNER_SHA
    raw=source.read_bytes();new=patch(raw)
    changed=ROOT/'runner.cc';changed.write_text(new)
    (ROOT/'reader.patch').write_text(''.join(difflib.unified_diff(raw.decode().splitlines(True),new.splitlines(True),
        fromfile='frozen/runner.cc',tofile='stage541/runner.cc')))
    cmds=subprocess.run(['ninja','-C',str(old/'release'),'-t','commands','pim_ooo'],capture_output=True,text=True,check=True).stdout.splitlines()
    compile=shlex.split(next(s for s in cmds if ' -c ' in s and s.endswith('/runner.cc')))
    for flag,value in [('-MT',str(ROOT/'runner.o')),('-MF',str(ROOT/'runner.o.d')),('-o',str(ROOT/'runner.o')),('-c',str(changed))]:
        compile[compile.index(flag)+1]=value
    bounded_command('compile-reader',compile,900,cwd=str(old/'release'))
    raw_link=next(s for s in cmds if ' -o pim_ooo ' in s)
    assert raw_link.startswith(': && ') and raw_link.endswith(' && :')
    link=shlex.split(raw_link[5:-5])
    for i,v in enumerate(link):
        if v=='CMakeFiles/pim_ooo.dir/runner.cc.o':link[i]=str(ROOT/'runner.o')
        elif v.startswith('-Wl,--dependency-file='):link[i]='-Wl,--dependency-file='+str(ROOT/'link.d')
    link[link.index('-o')+1]=str(ROOT/'pim_ooo-stream')
    bounded_command('link-reader',link,120,cwd=str(old/'release'))
    fd=executable_fd(ROOT/'pim_ooo-stream')
    try:bounded_command('self-test',[f'/proc/self/fd/{fd}','--self-test'],180,pass_fds=(fd,))
    finally:os.close(fd)
    write_json(ROOT/'build.json',dict(status='compiled_self_tests_passed_trace_equivalence_pending',time=stamp(),
        original_runner_sha256=FROZEN_RUNNER_SHA,runner_sha256=sha(changed),binary_sha256=sha(ROOT/'pim_ooo-stream'),
        original_binary_sha256=sha(old/'release/pim_ooo'),patch_sha256=sha(ROOT/'reader.patch'),
        persistent_server_files_created=0,hardware_model_modified=False))

if __name__=='__main__':
    try:main()
    except BaseException as exc:
        write_json(ROOT/'build-failure.json',dict(time=stamp(),error=repr(exc)));raise
