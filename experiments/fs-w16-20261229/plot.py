"""Offline comparison of three W16 mechanisms, same scale and baseline."""
import csv,sys,math
from pathlib import Path

def draw(folder):
    with (folder/'results.csv').open() as f:
        rows={(r['workload'],r['arm']):r for r in csv.DictReader(f)}
    a=['w16','ideal','lossless']
    values=[float(rows[k,n]['throughput_pct']) for k in ('qwen','moe') for n in a]
    lo=min(0,math.floor(min(values)*2)/2)
    hi=math.ceil(max(values)*2)/2
    def x(v):return 222+(v-lo)*548/(hi-lo)
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 458" width="900" height="458" role="img" aria-label="W16 throughput relative to matched H8 plus DP">',
         '<rect width="900" height="458" fill="#ffffff"/>',
         '<g font-family="Segoe UI,Arial,sans-serif" fill="#182c45">']
    def label(X,Y,text,size=16,weight=400,anchor="start"):
        svg.append(f'<text x="{X:.1f}" y="{Y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{text}</text>')
    label(24,36,'W16 throughput gain over H8 + DP',24,700)
    label(24,62,'Full decoder layer   /   File-backed weights   /   8 PT bases   /   16 STLB MSHRs',15)
    for j in range(int(lo*2),int(hi*2)+1):
        p=x(j/2)
        c='#7891a2' if j==0 else '#dbe3ec'
        svg.append(f'<path d="M{p:.1f} 105V428" stroke="{c}" />')
        label(p,95,f'{j/2:.1f}%',14,400,'middle')
    for i,(k,workload) in enumerate([('qwen','Qwen-32B'),('moe','Mixtral')]):
        y=124+166*i
        label(24,y,workload,19,700)
        for t,(arm,name,c) in enumerate(zip(a,['W16 real','W16 ideal (VPN)','Lossless issue'],['#365888','#a45324','#087968'])):
            v=float(rows[k,arm]['throughput_pct'])
            start,end=sorted([x(0),x(v)])
            y0=y+16+t*39
            label(24,y0+17,name)
            svg.append(f'<rect x="{start:.1f}" y="{y0}" width="{end-start:.1f}" height="23" rx="3" fill="{c}"/>')
            label(end+9,y0+17,f'{v:+.3f}%',16,600)
    svg.extend(['</g>','</svg>'])
    return '\n'.join(svg)+'\n'

if __name__=='__main__':
    d=Path(sys.argv[1])
    (d/'w16.svg').write_text(draw(d),encoding='utf8',newline='\n')
