"""Generate a standalone SVG from the eight formal measurements."""
from pathlib import Path
import csv,sys
root=Path(sys.argv[1])
data=list(csv.DictReader((root/'summary.csv').open()))
s=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 652" width="1160" height="652" role="img" aria-labelledby="title"><title id="title">Throughput gain and cold-line readiness on Qwen and Mixtral</title>',
'<style>text{font-family:Arial,"Microsoft YaHei",sans-serif;fill:#173047;font-variant-numeric:tabular-nums} .muted{fill:#496778}</style>']
def rect(x,y,w,h,c,rx=0):
 s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{c}" rx="{rx}"/>')
def txt(x,y,v,size=15,bold=False,anchor="start",color="#18304a"):
 s.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" style="fill:{color}" font-weight="{700 if bold else 400}">{v}</text>')
rect(0,0,1160,652,'#f5f8fc')
txt(38,49,'完整翻译保持 D32，比较末级 PTE 预热深度',26,True)
txt(38,78,'gem5 FS   /   3.5 GHz   /   H8 + 统一历史 DP   /   文件映射   /   8 · 16 · 4',16,color='#557086')
for x,h in [(200,'吞吐提升  ·  相对 H8 + DP'),(649,'基线冷行  ·  发射前覆盖及就绪占比')]:txt(x,125,h,17,True)
for j,k in enumerate(['qwen','moe']):
 y=140+202*j
 rect(24,y,1112,190,'#ffffff',12)
 txt(43,y+29,'Qwen2.5-32B' if j==0 else 'Mixtral-8x7B',17,True)
 for i,d in enumerate([r for r in data if r['workload']==k and r['arm']!='h8']):
  top=y+47+34*i
  txt(44,top+15,['E1   理想 32','E2   理想 64','E3   真实 32','E4   真实 64'][i],15,i%2==1)
  c='#3965ad' if i<2 else '#087e72'
  val=float(d['gain']);width=abs(val)*80
  x=215
  rect(x,top,320,19,'#e9eff5',3)
  rect(x if val>=0 else x-width,top,width,19,c,3)
  txt(609,top+15,f'{val:+.2f}%',16,True,'end',c)
  a,b=[int(d[f])/int(d['cold']) for f in ['early','new_timely']]
  rect(650,top,304,19,'#e9eff5',3)
  rect(650,top,304*a,19,'#b0c8d8',3)
  rect(650,top,304*b,19,'#19506d',3)
  txt(1107,top+15,f'{a:.1%}  /  {b:.1%}',15,True,'end')
txt(37,574,'浅色与深色合计表示早于首次 Walker 末级发射的覆盖率，深色表示届时已就绪的比例。',15,True)
txt(37,601,'分母为同一存档下 H8 + DP 的 LLC 缺失物理 PTE 行。真实组只将本次新分配且仍驻留的及时填入计入深色。',14,color='#496778')
txt(37,627,'理想组固定等待 200 核周期，真实组使用 8 项 PT-Base 表与每项 64 位 Bitmap。',14,color='#496778')
(root/'dual.svg').write_text(''.join(s)+'</svg>\n',encoding='utf8',newline='\n')
