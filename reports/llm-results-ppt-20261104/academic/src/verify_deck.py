"""Check the delivered OOXML against the frozen report evidence, without rerunning experiments."""
from pathlib import Path
import datetime
import hashlib
import json
import re
import zipfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
PPT=ROOT/'output/PIM地址翻译_实验结果与miss规律_简洁学术版_20261104.pptx'
D=json.loads((ROOT.parent/'data/evidence.json').read_text(encoding='utf8'))
NS={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','c':'http://schemas.openxmlformats.org/drawingml/2006/chart'}
checks=[]
def check(name,condition):
    assert condition,name
    checks.append(name)
with zipfile.ZipFile(PPT) as z:
    check('zip_crc',z.testzip() is None)
    slides=[n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml',n)]
    notes=[n for n in z.namelist() if re.fullmatch(r'ppt/notesSlides/notesSlide\d+\.xml',n)]
    check('19_slides_and_notes',len(slides)==len(notes)==19)
    text={i:'\n'.join(n.text or '' for n in ET.fromstring(z.read(f'ppt/slides/slide{i}.xml')).findall('.//a:t',NS)) for i in range(1,20)}
    for i in range(1,20):
        check(f'slide_{i}_source_notes',b'C:/pim_gemv/' in z.read(f'ppt/notesSlides/notesSlide{i}.xml'))
    charts=[ET.fromstring(z.read(f'ppt/slides/charts/chart{i}.xml')) for i in range(1,4)]
    actual=[[list(map(float,[v.text for v in ser.findall('./c:val/c:numRef/c:numCache/c:pt/c:v',NS)])) for ser in ch.findall('.//c:ser',NS)] for ch in charts]
    expected=[]
    for model in ('smollm17','qwen7b'):
        cs=D['capacity'][model]
        values=[next(r['reduction'] for r in cs if r['config']==config) for config in ('128 / 1536','256 / 1536')]
        values.append(D['conflict']['results'][model]['cases']['fa256']['cycle_saving_percent']/100)
        expected.append(values)
    check('chart_capacity_dimensions',list(map(len,actual[0]))==[3,3])
    # FA values were copied at six decimals in percentage units; allow 0.000001 percentage point.
    check('chart_capacity_source_values',all(abs(a-b)<1e-8 for aa,bb in zip(actual[0],expected) for a,b in zip(aa,bb)))
    expected=[[next(r['save_vs_base_pct']/100 for r in D['queue']['rows'] if r['model']==model and r['mode']==mode) for mode in ('l16','s16','w16','mem16','io4')] for model in ('smollm17','qwen7b')]
    check('chart_queue_dimensions',list(map(len,actual[1]))==[5,5])
    check('chart_queue_source_values',all(abs(a-b)<1e-9 for aa,bb in zip(actual[1],expected) for a,b in zip(aa,bb)))
    check('chart_24_walk_sequence',actual[2]==[[v for r in D['patterns']['qwen7b']['example'] for v in r['pte_lines']]])
    check('three_embedded_workbooks',len([n for n in z.namelist() if n.startswith('ppt/embeddings/') and n.endswith('.xlsx')])==3)
    for r in D['queue']['rows']:
        if r['model']=='qwen7b' and r['mode'] in ('l16','s16','w16'):
            check('queue_table_'+r['mode'],f"{r['cycles']:,}" in text[7])
    for model in ('smollm17','qwen7b'):
        counts=D['conflict']['results'][model]['cases']['base']['counts']['1']
        check('first_walk_'+model, f"{counts['first_walk']:,} / {counts['rewalk']:,}" in text[4])
        for mode in ('pim_l1','pim_stlb','pc_role_stride'):
            check('layer_oracle_'+model+mode,f"{100*D['layer_oracles'][model][mode]['reduction']:.3f}%" in text[17])
    for r in D['full_oracles']:
        if r[1]!='baseline':check('full_oracle_'+r[0]+r[1],f"{float(r[4].strip('%')):.3f}%" in text[17])
    for r in D['paired_pages'][:4]:check('paired_cycles_'+r[0]+r[2],r[3] in text[16])
    for r in D['science']:
        for j in (2,3,4):check('science_'+r[0]+str(j),f"{float(r[j].strip('%').replace('−','-')):.3f}%".replace('-','−') in text[18])
    for m in ('smollm17','qwen7b'):
        r=D['patterns'][m]
        check('same_region_'+m,f"{100*r['same_region_fraction']:.2f}%" in text[13])
        check('back_region_'+m,f"{100*r['back_one_fraction_of_changes']:.2f}%" in text[13])
    check('negative_science_retained','−0.288%' in text[18] and '−0.112%' in text[18])
    check('sampling_fail_retained','未通过' in text[17] and '0.095927' in text[17])
    check('descriptive_not_predictor_accuracy','不是在线预测准确率' in text[11])

# A restyle must preserve every native table cell and every plotted numeric series.
OLD=ROOT.parent/'output/PIM地址翻译_实验结果与miss规律_汇报版_20261104.pptx'
with zipfile.ZipFile(OLD) as before, zipfile.ZipFile(PPT) as after:
    for i in range(1,20):
        part=f'ppt/slides/slide{i}.xml'
        extract=lambda zz:[[t.text or '' for t in tbl.findall('.//a:t',NS)] for tbl in ET.fromstring(zz.read(part)).findall('.//a:tbl',NS)]
        check(f'unchanged_table_cells_{i}',extract(before)==extract(after))
    for i in range(1,4):
        part=f'ppt/slides/charts/chart{i}.xml'
        extract=lambda zz:[[t.text for t in ser.findall('./c:val/c:numRef/c:numCache/c:pt/c:v',NS)] for ser in ET.fromstring(zz.read(part)).findall('.//c:ser',NS)]
        check(f'unchanged_chart_values_{i}',extract(before)==extract(after))

receipt=json.loads((ROOT/'build/final-validation.json').read_text(encoding='utf8'))
digest=hashlib.sha256(PPT.read_bytes()).hexdigest()
check('final_receipt_exact_sha',digest==receipt['finalSha256'])
check('package_layout_native_gates',receipt['packageIntegrity']['status']=='pass' and receipt['presentationLayout']['findingCount']==0 and receipt['nativeChartValidation']['passed'])
check('all_final_images',all((ROOT/f'build/final-rendered/slide-{i}.png').is_file() for i in range(1,20)))
result=dict(created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),pptx=PPT.name,
            bytes=PPT.stat().st_size,sha256=digest,slide_count=19,native_tables=16,native_charts=3,
            embedded_workbooks=3,checks_passed=len(checks),checks=checks,
            visual_review=dict(reviewed_slides=list(range(1,20)),all_slides_redesigned=True),
            boundary='OOXML, artifact-tool import/render and evidence-value verification; no native PowerPoint application opening claimed.')
(ROOT/'validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps({k:v for k,v in result.items() if k not in ('checks','visual_review')},ensure_ascii=False))
