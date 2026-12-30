from pathlib import Path
import csv
def draw(p):
 rows=list(csv.DictReader((p/'slots.csv').open()))
 vals=list(csv.DictReader((p/'results.csv').open()))
 svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1050 523" width="1050" height="523" role="img" aria-label="Qwen full and retry occupancy histogram plus matched Oracle throughput differences">',
 '<rect width="1050" height="523" fill="#f7fafc"/><g font-family="DejaVu Sans,Arial,sans-serif" fill="#142b43">']
 def label(x,y,t,n=13,align='start',color='#142b43',weight=400):
  svg.append(f'<text x="{x}" y="{y}" font-size="{n}" text-anchor="{align}" fill="{color}" font-weight="{weight}">{t}</text>')
 def bar(x,y,w,h,c):
  svg.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{c}"/>')
 navy='#235985';red='#bf482b';green='#0b7b78'
 label(33,39,'Where do the 16 STLB MSHRs go?',24,weight=700)
 label(33,66,'Qwen  /  H8 + DP  /  slots whose next recorded demand is at least 23,000 cycles away',14)
 label(33,103,'All full cycles',14,color=navy,weight=700);label(185,103,'Demand retry cycles',14,color=red,weight=700)
 for y in range(0,61,10):
  yy=409-4.5*y;bar(70,yy,540,1,'#dce6ef');label(60,yy+4,str(y)+'%',12,'end')
 for r in rows:
  i=int(r['far_slots']);j=int(r['sample']=='retry');val=float(r['percent'])
  x=75+31.5*i+12*j
  if val>0:bar(x,409-4.5*val,10,4.5*val,[navy,red][j])
  if val>15:label(x+5,400-4.5*val,f'{val:.1f}%',12,'middle',[navy,red][j],700)
  if not j:label(x+11,430,i,12,'middle')
 label(340,460,'Far-future slots per sampled cycle',14,'middle')
 bar(632,88,1,383,'#d0dde9')
 label(659,105,'Full-layer throughput change',17,weight=700)
 label(659,127,'A vs H8 + DP     B and C vs E4',13)
 scale=max(3,max(abs(float(r['throughput_pct'])) for r in vals))
 for w,k in enumerate(('qwen','moe')):
  base=160+157*w
  label(660,base,['Qwen','Mixtral'][w],15,weight=700)
  bar(904,base+6,1,106,'#8a9ba9')
  for i,a in enumerate(('oa','ob','oc')):
   v=float(next(r['throughput_pct'] for r in vals if r['workload']==k and r['arm']==a))
   y=base+15+35*i;dx=v*110/scale
   label(661,y+13,a[1].upper(),14,weight=700);label(766,y+13,f'{v:+.2f}%',14,'end')
   bar(904+min(0,dx),y,abs(dx),17,green if v>=0 else red)
 label(904,460,'0%',12,'middle')
 label(34,500,'Native gem5 FS   /   Linux 5.4   /   file mmap   /   3.5 GHz   /   8–16–4   /   one measured layer each',13,color='#526c83')
 svg.append('</g></svg>')
 (p/'stripes.svg').write_text('\n'.join(svg)+'\n',encoding='utf8',newline='\n')
if __name__=='__main__':draw(Path('verified'))
