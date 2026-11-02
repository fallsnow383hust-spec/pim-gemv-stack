"""Sequential fixed-revision downloads. Resume only this task's new partials."""
import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path
from local_common import ROOT, REPORT, GIB, guard, save, single_cpu


def main():
    import msvcrt
    lock = (REPORT/'downloads.lock').open('a+b')
    lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    single_cpu(); guard()
    meta = json.loads((ROOT/'reports/qwen32b-capture-readiness-20261102/official-metadata.json').read_text(encoding='utf-8'))
    shards = [f for f in meta['sources']['tree']['files'] if f['path'].endswith('.safetensors')]
    assert len(shards) == 17 and sum(f['size'] for f in shards) == 65527841856
    target = REPORT/'downloads'; target.mkdir(exist_ok=True)
    state_path = REPORT/'download-state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else dict(started=time.time(), completed={}, events=[])
    state.pop('failure',None);state.pop('ended',None)
    state.update(status='running', pid=os.getpid(), revision=meta['revision'])
    last_checkpoint = 0
    try:
        for item in shards:
            name, size, expected = item['path'], item['size'], item['lfs']['oid']
            p, part = target/name, target/(name+'.part')
            if name in state['completed']:
                assert p.is_file() and p.stat().st_size == size
                assert state['completed'][name]['sha256'] == expected
                continue
            assert not p.exists(), 'complete file lacks this task receipt'
            stalled = 0
            attempt = 0
            while stalled < 3:
                attempt += 1
                guard()
                digest = hashlib.sha256()
                offset = part.stat().st_size if part.exists() else 0
                start_offset = offset
                assert offset <= size
                # Only new, owned partials are re-read after interrupted transfer.
                if offset:
                    with part.open('rb') as f:
                        while b := f.read(8*1024*1024): digest.update(b); guard()
                state.update(current=name, current_bytes=offset, current_size=size, attempt=attempt)
                save('download-state.json', state)
                try:
                    url=f"https://huggingface.co/Qwen/Qwen2.5-32B-Instruct/resolve/{meta['revision']}/{name}"
                    with part.open('ab') as f:
                        while offset < size:
                            # Short explicit byte ranges avoid CDN connections that dribble
                            # a few bytes per second indefinitely after an initial fast burst.
                            end=min(size,offset+64*1024*1024)-1
                            request=urllib.request.Request(url,headers={'Range':f'bytes={offset}-{end}','Cache-Control':'no-cache'})
                            with urllib.request.urlopen(request, timeout=30) as response:
                                expected_range=f'bytes {offset}-{end}/{size}'
                                assert response.status==206 and response.headers['Content-Range']==expected_range,'unexpected HTTP range'
                                speed_start=time.time();speed_offset=offset
                                while offset<=end:
                                    b=response.read1(min(1024*1024,end-offset+1))
                                    if not b:raise OSError('HTTP body ended early; retain partial and resume')
                                    assert offset+len(b)<=end+1,'unexpected range payload size'
                                    f.write(b);digest.update(b);offset+=len(b)
                                    if time.time()-last_checkpoint>=5:
                                        r=guard();state.update(current_bytes=offset,resource=r,updated=time.time())
                                        used=sum(x.stat().st_size for x in target.iterdir() if x.is_file())
                                        assert used<=136*GIB,'local preparation storage cap'
                                        save('download-state.json',state);last_checkpoint=time.time()
                                    if time.time()-speed_start>=20:
                                        if offset-speed_offset<1024*1024:raise OSError('HTTP low-speed window; reconnect exact remaining range')
                                        speed_start=time.time();speed_offset=offset
                            f.flush()
                        os.fsync(f.fileno())
                    if offset != size: raise OSError('HTTP body ended early; retain partial and resume')
                    assert digest.hexdigest() == expected, 'official LFS SHA256 mismatch'
                    part.rename(p)
                    state['completed'][name] = dict(bytes=size, sha256=expected, verified_at=time.time())
                    save('download-state.json', state)
                    break
                except (OSError, TimeoutError) as e:
                    state.update(current_bytes=offset,updated=time.time())
                    state['events'].append(dict(at=time.time(), file=name, error=type(e).__name__+': '+str(e), bytes=offset))
                    save('download-state.json', state)
                    # A transfer which made verified-length progress is recoverable.
                    # Still stop after three consecutive zero-progress failures or total deadline.
                    stalled = stalled+1 if offset==start_offset else 0
                    if stalled >= 3: raise
                    time.sleep(2)
        state.update(status='complete', ended=time.time(), resource=guard())
        save('download-state.json', state)
    except BaseException as e:
        state.update(status='failed', failure=repr(e), ended=time.time())
        save('download-state.json', state)
        raise
    finally:
        lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1); lock.close()


if __name__=='__main__': main()
