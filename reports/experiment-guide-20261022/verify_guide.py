"""Check source hashes, DOCX structure, numeric examples, and rendered pages."""
from pathlib import Path
from zipfile import ZipFile
from lxml import etree
from pypdf import PdfReader
import json, hashlib

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
QA=ROOT/'.tmp/experiment-guide-20261022'
DOCX=HERE/'地址翻译实验结果与代码导读.docx'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
index=json.loads((HERE/'evidence-index.json').read_text(encoding='utf-8'))
for item in index['source_files']:
    assert digest(ROOT/item['path'])==item['sha256'],item['path']
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'm':'http://schemas.openxmlformats.org/officeDocument/2006/math'}
with ZipFile(DOCX) as z:
    assert z.testzip() is None
    xml=etree.fromstring(z.read('word/document.xml'))
    styles=etree.fromstring(z.read('word/styles.xml'))
    text=''.join(xml.xpath('//w:t/text()',namespaces=ns))
    assert '99.314%' in text and '99.114%' in text
    assert '1826.153' in text and '24.414240' in text
    assert '0.00003278' in text and '-2.464%' in text
    assert not any(s in text for s in ['turn52view','TODO','TBD'])
    tables=len(xml.xpath('//w:tbl',namespaces=ns))
    equations=len(xml.xpath('//m:oMath',namespaces=ns))
    headings=len(xml.xpath('//w:pStyle[@w:val="Heading1"]',namespaces=ns))
    images=len([x for x in z.namelist() if x.startswith('word/media/')])
    assert (tables,equations,headings,images)==(23,4,27,4)
    assert not styles.xpath('//w:style[@w:styleId="Title"]//w:pBdr',namespaces=ns)
pdf=PdfReader(QA/'guide-qa.pdf')
pages=list((QA/'verified').glob('page-*.png'))
assert len(pdf.pages)==len(pages)==28
assert min(len(x.extract_text()) for x in pdf.pages)>400
checks={'source_hashes_verified':len(index['source_files']),
        'docx_bytes':DOCX.stat().st_size,'docx_sha256':digest(DOCX),
        'pages':28,'tables':tables,'editable_omml_equations':equations,
        'chapters':headings,'flow_figures':images,
        'text_characters':len(text),
        'numeric_examples':index['numeric_checks'],
        'render_method':'Microsoft Word hidden COM export and bundled Poppler PNG rendering at 110 dpi',
        'packaged_renderer_attempt':'Failed: no LibreOffice soffice.exe available; Windows temporary-directory cleanup also denied under sandbox',
        'visual_review':'All 28 pages inspected individually. After final edits, pages 9,16,27 reinspected; other 25 PNG SHA256 values unchanged.',
        'rendered_page_sha256':{p.name:digest(p) for p in sorted(pages)}}
(HERE/'QA.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
selected=['地址翻译实验结果与代码导读.docx','build_guide.py','render_word.ps1','verify_guide.py','evidence-index.json','QA.json','README.md']
manifest={name:{'bytes':(HERE/name).stat().st_size,'sha256':digest(HERE/name)} for name in selected}
(HERE/'SHA256.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:v for k,v in checks.items() if k not in ('rendered_page_sha256','numeric_examples')},ensure_ascii=False))
