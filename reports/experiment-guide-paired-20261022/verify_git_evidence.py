"""Verify published small-file manifests against actual committed Git bytes."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile

p=argparse.ArgumentParser();p.add_argument('archive',type=Path);p.add_argument('--commit',required=True);p.add_argument('--out',type=Path,required=True)
a=p.parse_args();checks=[]
with zipfile.ZipFile(a.archive) as z:
    names=z.namelist()
    assert len(names)==len(set(names)), 'duplicate ZIP member'
    for name in names:
        if not name.endswith('/SHA256.json'):continue
        base=PurePosixPath(name).parent
        manifest=json.loads(z.read(name))
        for rel,digest in manifest.items():
            rel=rel.replace('\\','/')
            assert not PurePosixPath(rel).is_absolute() and '..' not in PurePosixPath(rel).parts
            member=str(base/rel)
            assert hashlib.sha256(z.read(member)).hexdigest()==digest,member
        checks.append({'manifest':name,'files':len(manifest)})
    assert len(checks)>=10,'missing paired result or historical/failure manifest'
result={'passed':True,'commit':a.commit,'archive_sha256':hashlib.sha256(a.archive.read_bytes()).hexdigest(),
        'manifests':checks,'verified_file_entries':sum(x['files'] for x in checks),
        'scope':'Only small published paired experiment evidence; no model or large trace reads'}
a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
print(json.dumps({'manifests':len(checks),'file_entries':result['verified_file_entries'],'commit':a.commit}))
