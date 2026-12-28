from run import run,verify,OUT,ROOT,save,read,sha
p=OUT/'key-all'
assert not (p/'recheck.json').exists() and not (p/'result.json').exists()
old=read(p/'receipt.json')
assert old['status']=='failed' and old['error'].startswith('AssertionError')
x=verify(p,'key','all',ROOT/'fs-mmap-pwq-20261219-v1/key-b-B8')
assert x['ideal_roi_residual']==1 and not x['ideal_post_residual']
save(p/'recheck.json',dict(elf=old['elf'],status='verified',original=sha(p/'receipt.json'),
   reason='ROI cut one pending read; zero residual in post-validation stats',stats=sha(p/'stats.txt')))
for a in ('w16','w12','stress'):run('key',a)
