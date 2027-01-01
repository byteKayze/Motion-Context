#!/usr/bin/env python3
"""Check a prebuilt offline notice ZIP against Cargo's selected graph and lock."""
import hashlib,json,pathlib,re,sys,tomllib,zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
STD_SHA='6ff267b906703be75054cd9148037ad347f3afa78f189108e60bd9933a0e3766'
MAX_FILE=8*1024*1024
def digest(b):return hashlib.sha256(b).hexdigest()
def graph(path):
    out=set();root=0
    for line in path.read_text().splitlines():
        if line.startswith('motion-mcp v') and ' (' in line and not line.endswith('(proc-macro)'):
            root+=1;continue
        m=re.fullmatch(r'([A-Za-z0-9_-]+) v([0-9A-Za-z.+-]+)(?: \(proc-macro\))?(?: \(\*\))?',line)
        if not m:raise ValueError('invalid Cargo tree output')
        out.add(m.groups())
    if root!=1 or not out:raise ValueError('missing/ambiguous graph root')
    return out
def verify(bundle,tree,platform,lock=ROOT/'Cargo.lock'):
    expect=graph(tree)
    registry={(x['name'],x['version']):x['checksum'] for x in tomllib.loads(lock.read_text())['package'] if x.get('source')=='registry+https://github.com/rust-lang/crates.io-index'}
    if not expect.issubset(registry):raise ValueError('dependency absent from lock')
    with zipfile.ZipFile(bundle) as z:
        names={}
        total=0
        for m in z.infolist():
            p=pathlib.PurePosixPath(m.filename)
            if (m.is_dir() or p.is_absolute() or '..' in p.parts or p.as_posix()!=m.filename or '\\' in m.filename or m.filename in names or m.file_size>MAX_FILE or (m.external_attr>>16)&0o170000 not in (0,0o100000)):
                raise ValueError('invalid notice bundle member')
            total+=m.file_size
            if total>32*1024*1024:raise ValueError('notice bundle too large')
            names[m.filename]=m
        raw=z.read('MANIFEST.json');doc=json.loads(raw)
        if doc['schema']!=1 or doc['platform']!=platform or doc['rust']!='1.101.0':raise ValueError('wrong target/toolchain')
        packages={};files={'rust-std/COPYRIGHT-library.html':STD_SHA}
        for p in doc['packages']:
            k=p['name'],p['version']
            if k in packages or k not in expect or p['crate_sha256']!=registry[k] or not (p['license'] or p['license_file']) or not p['notice_files']:raise ValueError('invalid notice package')
            packages[k]=p
            for f in p['notice_files']:
                key=f'notices/{k[0]}-{k[1]}/{f["path"]}'
                if key in files or key not in names or names[key].file_size!=f['size']:raise ValueError('bad notice file metadata')
                files[key]=f['sha256']
        if set(packages)!=expect or doc['files']!=files or set(names)!=set(files)|{'MANIFEST.json'}:raise ValueError('notice coverage mismatch')
        for path,h in files.items():
            if digest(z.read(path))!=h:raise ValueError('notice hash mismatch')
    return len(packages),len(files)
if __name__=='__main__':
    try:print('Verified release notices:',*verify(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]),sys.argv[3]))
    except (OSError,ValueError,KeyError,zipfile.BadZipFile) as e:print('Invalid release notices:',e,file=sys.stderr);sys.exit(1)
