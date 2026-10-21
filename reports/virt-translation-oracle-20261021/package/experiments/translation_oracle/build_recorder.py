#!/usr/bin/env python3
"""Build a private SIFT writer/recorder against an explicitly supplied Pin kit."""
import argparse,os,resource,shutil,signal,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
S=ROOT/'simulator/sniper'
def limits():
    os.sched_setaffinity(0,{4})
    resource.setrlimit(resource.RLIMIT_AS,(8*1024**3,8*1024**3))
def main(pin,out):
    if shutil.disk_usage(ROOT).free<64*1024**3:raise RuntimeError('64 GiB reserve')
    if not (pin/'pin').is_file():raise RuntimeError('Pin kit missing')
    out.mkdir(parents=True,exist_ok=False)
    for f in (S/'sift/recorder').iterdir():
        if f.is_file() and (f.suffix in ['.cc','.h'] or f.name.startswith('makefile') or f.name=='Makefile'):
            shutil.copy2(f,out/f.name)
    (out/'sift').mkdir();(out/'obj-intel64').mkdir()
    for f in (S/'sift').iterdir():
        if f.suffix in ['.cc','.h']:(out/'sift'/f.name).symlink_to(f)
    (out/'sift/fixed_types.h').symlink_to(S/'common/misc/fixed_types.h')
    # The recorder needs only the writer. New ChampSim readers pull in unrelated
    # replay compression libraries and headers unavailable in PinCRT.
    text=(S/'sift/recorder/sift/makefile.pin').read_text().replace('filter-out siftdump.cc','filter-out siftdump.cc sift_reader.cc')
    text=text.replace('$(CXX)','$(TOOL_CXX)')
    (out/'sift/makefile.pin').write_text(text)
    f=out/'makefile.pin.rules';t=f.read_text()
    start=t.index('sift/sift_reader.h: sift');end=t.index('# Build libsift against PinCRT',start)
    t=t[:start]+t[end:]
    t=t.replace('$(wildcard ../bbv_count.cc)','')
    # Pin 4 supplies a compiler wrapper that selects its private C/C++ runtime.
    # The old recorder rules invoke the host CXX/LINKER directly.
    t=t.replace('$(CXX)','$(TOOL_CXX)').replace('$(LINKER)','$(TOOL_LINKER)')
    t+='\nexport TOOL_CXX\n'
    f.write_text(t)
    for f in out.glob('*.[ch]*'):
        t=f.read_text().replace('../bbv_count.h','bbv_count.h');f.write_text(t)
    with (out/'build.log').open('w') as log:
        q=subprocess.Popen(['make','-j1','PIN_ROOT='+str(pin),'all'],cwd=out,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,preexec_fn=limits)
        try:r=q.wait(timeout=180)
        except subprocess.TimeoutExpired:
            os.killpg(q.pid,signal.SIGTERM)
            try:q.wait(timeout=10)
            except subprocess.TimeoutExpired:os.killpg(q.pid,signal.SIGKILL);q.wait()
            r=-1
    print((out/'build.log').read_text()[-10000:]);raise SystemExit(0 if r==0 else 1)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--pin',type=Path,required=True);a.add_argument('--out',type=Path,required=True)
    v=a.parse_args();main(v.pin.resolve(),v.out.resolve())
