"""Package an already verified tree. Does not build or change test results."""
from pathlib import Path as P
import tarfile,gzip,sys,os,hashlib
root=P(__file__).resolve().parents[1];target=P(sys.argv[1]).resolve();top='YunX-0.10.0';exclude={'.cache','.git','__pycache__','build','proofs','local'}
def files(p):
    for f in sorted(p.iterdir(),key=lambda x:x.name):
        if f.name in exclude or f.name.startswith(('.yunx-test-','build-')):continue
        yield f
        if not f.is_symlink() and f.is_dir():yield from files(f)
def digest(f):
    with f.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
for x in ('evidence/arch/session.json','evidence/arch/tier2.json','evidence/receipt.json','arch-x86_64/bin/yunx'):assert (root/x).is_file()
assert not target.is_relative_to(root)
manifest=root/'SHA256SUMS';tree=root/'TREE.txt';tree.touch();manifest.touch()
allfiles=list(files(root));tree.write_text(top+'/\n'+'\n'.join(str(f.relative_to(root))+(' -> '+os.readlink(f) if f.is_symlink() else '/' if f.is_dir() else '') for f in allfiles)+'\n');manifest.write_text(''.join(digest(f)+'  '+str(f.relative_to(root))+'\n' for f in allfiles if f.is_file() and f!=manifest))
with target.open('xb') as raw,gzip.GzipFile(filename='',fileobj=raw,mode='wb',compresslevel=9,mtime=0) as gz,tarfile.open(fileobj=gz,mode='w|',format=tarfile.PAX_FORMAT) as t:
    for f in [root,*allfiles]:
        i=t.gettarinfo(str(f),top+'/'+str(f.relative_to(root)) if f!=root else top);i.mtime=0;i.uid=i.gid=0;i.uname=i.gname='';i.pax_headers={};i.mode=0o755 if i.isdir() or f.stat().st_mode&0o111 else 0o644
        if i.isreg():
            with f.open('rb') as s:t.addfile(i,s)
        else:t.addfile(i)
print(digest(target),target.name)
