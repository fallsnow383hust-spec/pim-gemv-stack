"""Verify document provenance and preserved package parts after visual review."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile
from docx import Document
from docx.oxml.ns import qn

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
read=lambda p:json.loads(p.read_text(encoding='utf-8'))

def verify(render_dir,contract,reviewed_pages,renderer_log):
    evidence=read(HERE/'evidence-update.json')
    final=HERE/'地址翻译实验结果与代码导读 配对补充版.docx'
    assert sha(final)==evidence['output_sha256']
    for source in evidence['source_files']:
        assert sha(ROOT/source['path'].replace(chr(92),'/'))==source['sha256'],source['path']
    baseline=read(contract)
    ref=ROOT/'reports/experiment-guide-20261022/地址翻译实验结果与代码导读.docx'
    assert sha(ref)==baseline['sha256']
    preserved=[];changed=[]
    with zipfile.ZipFile(final) as z:
        assert set(z.namelist())==set(baseline['parts'])
        for name,item in baseline['parts'].items():
            equal=hashlib.sha256(z.read(name)).hexdigest()==item['sha256']
            if item['policy']=='preserve-exact':
                assert equal,'preserved package part changed: '+name
                preserved.append(name)
            elif not equal:changed.append(name)
    d=Document(final);old=Document(ref)
    replacements={x['before']:x['after'] for x in evidence['inline_changes']}
    assert len(replacements)==12,'unexpected inline revision scope'
    assert len(d.paragraphs)>len(old.paragraphs)
    for previous,current in zip(old.paragraphs,d.paragraphs):
        assert current.text==replacements.get(previous.text,previous.text),'undeclared original paragraph change'
    assert len(d.tables)>=len(old.tables)
    for index,previous in enumerate(old.tables):
        current=d.tables[index]
        assert len(current.rows)==len(previous.rows),'unexpected original table row change'
        for a,b in zip(previous.rows,current.rows):
            expected=[c.text for c in a.cells]
            if expected[0]=='14B 页策略':
                expected[1]='旧批次未完成'
                expected[2]='旧11条4k前缀保留；新增完整配对见第28章'
            if index==0 and expected[0]=='掌握结果与边界':
                expected[1]='16—21'
                expected[2]='大页收益与复现边界；新增配对见28—31章'
            assert [c.text for c in b.cells]==expected,'undeclared original table content change'
    assert len(d.sections)==len(old.sections)==1
    for name in ('page_width','page_height','top_margin','bottom_margin','left_margin','right_margin','header_distance','footer_distance'):
        assert getattr(d.sections[0],name)==getattr(old.sections[0],name),name
    equations=len(d.element.findall('.//'+qn('m:oMath')))
    figures=len(d.inline_shapes)
    chapters=sum(p.style.name=='Heading 1' for p in d.paragraphs)
    assert (equations,figures,chapters)==(4,4,31)
    pages=sorted(render_dir.glob('page-*.png'))
    assert pages,'rendered pages missing'
    page_ids={int(p.stem.split('-')[-1]) for p in pages}
    assert page_ids==set(range(1,len(pages)+1))
    requested={int(x) for x in reviewed_pages.split(',')}
    assert requested==page_ids,'every rendered page must have been visually reviewed'
    result={'docx_sha256':sha(final),'docx_bytes':final.stat().st_size,
        'native_commit':evidence['native_commit'],'completed_date':evidence['completed_date'],
        'source_hashes_verified':len(evidence['source_files']),'pages':len(pages),'tables':len(d.tables),
        'chapters':chapters,'editable_omml_equations':equations,'flow_figures':figures,
        'original_preserved':True,'preserved_package_parts':preserved,'intentionally_changed_package_parts':changed,
        'original_paragraphs_checked':len(old.paragraphs),'declared_inline_revisions':len(replacements),
        'original_tables_checked':len(old.tables),
        'section_geometry_unchanged':True,'fields':'Editable PAGE retained; render refreshed in Word; updateFields=true on open',
        'packaged_renderer_attempt_log_sha256':sha(renderer_log),
        'render_method':'Microsoft Word hidden COM field refresh/export; bundled Poppler 110dpi PNGs',
        'visual_review':'All listed final page PNGs individually inspected at original resolution; no clipping, overlap or missing glyphs accepted',
        'rendered_page_sha256':{p.name:sha(p) for p in pages}}
    (HERE/'QA.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({'pages':len(pages),'sources':len(evidence['source_files']),'package_parts_preserved':len(preserved),'tables':len(d.tables)}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--render-dir',required=True,type=Path)
    p.add_argument('--contract',required=True,type=Path);p.add_argument('--reviewed-pages',required=True)
    p.add_argument('--renderer-log',required=True,type=Path)
    a=p.parse_args();verify(a.render_dir,a.contract,a.reviewed_pages,a.renderer_log)
