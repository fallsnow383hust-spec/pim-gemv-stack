"""Throughput and empirical CDF panels without additional dependencies."""
import csv,gzip,sys
from pathlib import Path
def chart(d):
    with (d/'results.csv').open() as f:
        perf={(r['workload'],r['mode']):float(r['throughput_pct']) for r in csv.DictReader(f)}
    colors=['#12685e','#ce5c22','#365696','#894b8b']
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1020 660" width="1020" height="660">',
         '<rect width="1020" height="660" fill="white"/>','<g font-family="Segoe UI,Arial,sans-serif" fill="#132f40">']
    def text(x,y,t,size=14,c='#132f40',a='start'):
        svg.append(f'<text x="{x}" y="{y}" fill="{c}" font-size="{size}" text-anchor="{a}">{t}</text>')
    def path(pts,col='#d5e0e5',w=1,dash=0):
        values=' '.join(f'{x:.1f},{y:.1f}' for x,y in pts)
        dashstr=' stroke-dasharray="6,5"' if dash else ''
        svg.append(f'<polyline points="{values}" fill="none" stroke="{col}" stroke-width="{w}"{dashstr}/>')
    text(35,32,'Ideal line sensitivity and observed request timing',24)
    text(35,57,'Throughput gain vs. H8 + DP (%)     |     Solid line = ideal delay sweep     |     Dashed line = measured W16',16)
    for i,k in enumerate(('qwen','moe')):
        left=66+497*i
        text(left,89,['Qwen-32B','Mixtral'][i],19,colors[i])
        X=lambda x:left+410*x/256
        Y=lambda y:274-55*y
        for y in [0,1,2,3]:
            path([(left,Y(y)),(left+410,Y(y))])
            text(left-12,Y(y)+4,str(y),13,a='end')
        path([(left,Y(perf[k,'w16'])),(left+410,Y(perf[k,'w16']))],colors[i],2,1)
        pts=[]
        for delay in [0,32,64,128,192,256]:
            x=X(delay);y=Y(perf[k,'line'+str(delay)])
            pts.append((x,y))
            text(x,294,str(delay),13,a='middle')
            svg.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{colors[i]}"/>')
        path(pts,colors[i],2.5)
        text(left+205,316,'Modeled delay (cycles)',14,a='middle')
    text(35,355,'Empirical CDF for W16 requests that start a new L2 miss and lead the first normal leaf read',17)
    curves=[('dp_to_leaf','DP to leaf'),('send_to_fill','Send to L2 ready'),('dram_queue','DRAM queue'),('slack','Leaf minus ready')]
    for i,(_,label) in enumerate(curves):
        x=55+i*244
        path([(x,379),(x+25,379)],colors[i],3)
        text(x+32,384,label,15)
    with gzip.open(d/'cdf.csv.gz','rt') as f:
        data=[r for r in csv.DictReader(f) if r['mode']=='w16' and r['scope']=='led']
    for i,k in enumerate(('qwen','moe')):
        left=66+497*i
        X=lambda x:left+410*(x+400)/1200
        Y=lambda y:592-180*y
        for y in [0,0.25,0.5,0.75,1]:
            path([(left,Y(y)),(left+410,Y(y))]);text(left-10,Y(y)+4,f'{y:g}',13,a='end')
        for x in range(-400,801,200):text(X(x),611,str(x),13,a='middle')
        path([(X(0),412),(X(0),592)],'#839aa6',1,1)
        for j,(metric,_) in enumerate(curves):
            vals=[(float(r['cycles']),float(r['cdf'])) for r in data if r['workload']==k and r['metric']==metric]
            y=0;pts=[]
            for x,v in vals:
                if x < -400:y=v;continue
                if x>800:break
                if not pts:pts=[(left,Y(y))]
                pts.extend([(X(x),Y(y)),(X(x),Y(v))]);y=v
            pts.append((left+410,Y(y)));path(pts,colors[j],2)
        text(left+205,639,'Cycles (full tails in cdf.csv.gz)',14,a='middle')
    svg+=['</g>','</svg>']
    (d/'timing.svg').write_text('\n'.join(svg)+'\n',newline='\n')
if __name__=='__main__':chart(Path(sys.argv[1]))
