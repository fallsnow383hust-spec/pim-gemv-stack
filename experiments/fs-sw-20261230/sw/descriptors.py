"""Export only unordered [start,end) and stride per independently invoked projection."""
from build import ROOT,OUT,headroom,sha
import struct,json
def descriptors(k):
 d=ROOT/'fs-dual-20261230-v2'/(k+'-e4')
 assert json.loads((d/'receipt.json').read_bytes())['status']=='verified'
 plans={'qwen':[40,8,8,40,216,216,40], 'moe':[32,8,8,32,112,112,32,112,112,32],'key':[8]}
 cmd={};order=[]
 with (d/'events.log').open('rb') as f:
  for buf in iter(lambda:f.read(48*65536),b''):
   for code,t,a,b,c,h in struct.iter_unpack('<6Q',buf):
    if code==97:cmd[a]=b,c,h
    elif code==99:order.append(cmd.pop(a))
 desc=set();i=0
 for width in plans[k]*2:
  base,s,v0=order[i]
  assert base%64==0 and s%2048==0
  for stripe in range(width):
   for row in range(s//64):
    for block in range(4):
     assert order[i]==(base+(stripe*128+block*32)*s+64*row,s,v0+64*row),(k,i,width)
     i+=1
  desc.add((base,base+width*128*s,s))
 assert i==len(order)
 desc=sorted(desc)
 assert all(a[1]<=b[0] for a,b in zip(desc,desc[1:]))
 p=OUT/(k+'.desc')
 text=''.join('%d %d %d\n'%r for r in desc)
 if p.exists():assert text==p.read_text()
 else:p.write_text(text)
 print(k,plans[k],len(desc),sha(p))
if __name__=='__main__':
 for k in ('key','qwen','moe'):
  assert headroom()
  descriptors(k)
