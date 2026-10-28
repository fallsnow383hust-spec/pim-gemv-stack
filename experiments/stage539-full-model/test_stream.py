"""Independent element-address/page-set and timestamp-LRU reference gates."""
import collections
import json
from pathlib import Path
import subprocess
import tempfile
from model_inventory import write_inventory, VECTOR, ALIGN, build


class Reference:
    def __init__(self,sets,ways):
        self.sets=[{} for _ in range(sets)];self.ways=ways;self.age=0
    def find(self,page):
        self.age+=1;s=self.sets[page%len(self.sets)]
        if page in s:s[page]=self.age;return True
        return False
    def insert(self,page):
        s=self.sets[page%len(self.sets)];self.age+=1
        if len(s)==self.ways:del s[min(s,key=s.get)]
        s[page]=self.age


def reference(rows,layout,shift):
    l1=Reference(16,4);l2=Reference(256,6);out=[]
    for token in range(2):
        for a in rows:
            c=collections.Counter();m,n=a['m'],a['n']
            for b in range(0,n,128):
                for i in range(0,m,32):
                    for slot in range(4):
                        o=b+32*slot
                        # Independent set dedup; addresses use the explicit
                        # row/column element equations, not C++ first+stride.
                        addrs=([a['base']+2*((i+j)*n+o) for j in range(32)] if layout=='row'
                               else [a['base']+2*((o+j)*m+i) for j in range(32)])
                        pages=list(dict.fromkeys(x//4096 for x in addrs))
                        c['matrix_requests']+=len(pages)
                        pages.append((a['vector']+2*i)//4096);c['vector_requests']+=1
                        for page4k in pages:
                            page=page4k>>(shift-12);c['requests']+=1
                            if not l1.find(page):
                                c['l1_misses']+=1
                                if not l2.find(page):c['stlb_misses']+=1;l2.insert(page)
                                l1.insert(page)
                        c['pim_instructions']+=1
            out.append(dict(token=token,matrix=a['name'],layer=a['layer'],**{k:c[k] for k in (
                'pim_instructions','requests','matrix_requests','vector_requests','l1_misses','stlb_misses')}))
    return out


def main(binary,root):
    tests=[]
    # Matrices exceed STLB collectively, remain distinct, and repeat only
    # AFTER the intervening matrix. Also exercise same-page dedup in small N.
    rows=[dict(name='a',layer=0,m=1024,n=4096,base=2**32,vector=VECTOR),
          dict(name='b',layer=1,m=1024,n=4096,base=2**32+10*ALIGN,vector=VECTOR),
          dict(name='c',layer=2,m=128,n=256,base=2**32+20*ALIGN,vector=VECTOR+ALIGN)]
    directory=root/'functional-tests';directory.mkdir(exist_ok=False)
    p=directory/'matrices.txt';write_inventory(p,rows)
    for layout in ('row','column'):
        for shift in (12,21):
            out=directory/f'{layout}-{shift}.jsonl'
            subprocess.run([str(binary),str(p),layout,str(shift),'2',str(out)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60)
            actual=[json.loads(l) for l in out.read_text().splitlines()]
            expected=reference(rows,layout,shift)
            assert actual==expected,(layout,shift,actual,expected)
            # No reset across tokens; no aliasing the two matrices.
            if shift==12:assert actual[3]['stlb_misses']>0
            tests.append(dict(layout=layout,page_shift=shift,status='passed',records=len(actual)))
    # Small geometry covers every element exactly once, independently of layout.
    for row in (True,False):
        seen=set();m,n=64,256
        for b in range(0,n,128):
            for i in range(0,m,32):
                for slot in range(4):
                    for di in range(32):
                        for dj in range(32):
                            r,c=i+di,b+slot*32+dj
                            off=r*n+c if row else c*m+r
                            assert off not in seen;seen.add(off)
        assert seen==set(range(m*n))
    result=dict(status='passed',independent_reference_cases=tests,element_coverage_cases=2)
    (root/'functional-test-results.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    import sys
    main(Path(sys.argv[1]),Path(sys.argv[2]))
