from build import OUT,ROOT,sha,save
from run_sw import verify,read
d=OUT/'key-swc'
target=OUT/'key-swc-review.json'
assert not target.exists() and read(d/'receipt.json')['status']=='failed'
assert read(d/'receipt.json')['elf']==sha(OUT/'build-bp/gem5.opt')
r=verify(d,'key','swc',ROOT/'fs-mmap-pwq-20261219-v1/key-b-B8')
assert r['ending_pure']==4 and r['initial_pure']==0 and r['post_residual']==0
save(target,dict(raw_sha256=sha(d/'receipt.json'),checks=r))
print('Supplementary check passed',r['cycles'],r['max_abs_delta_vs_control'],r['ending_pure'])
