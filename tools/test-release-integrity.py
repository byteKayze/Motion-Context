#!/usr/bin/env python3
"""Synthetic release package regression checks; no user data or real upload."""
import hashlib
import pathlib
import struct
import subprocess
import sys
import tempfile
import zipfile
import tarfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def check(cond,label):
    if not cond: raise AssertionError(label)
    print("PASS",label)
def run(platform,binary,out):
    return subprocess.run([sys.executable,str(ROOT/'tools/package-download.py'),'--platform',platform,'--binary',str(binary),'--output',str(out),'--notice-bundle',str(ROOT/'tools/release-notices'/f'{platform}.zip'),'--notice-tree',str(ROOT/'tools/release-notices'/f'{platform}.tree')],capture_output=True,timeout=60)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pe_fixture(machine=0x8664):
    # Format-only fixture: not runnable, not a release.
    b=bytearray(512);b[:2]=b'MZ';struct.pack_into('<I',b,60,128)
    b[128:132]=b'PE\x00\x00';struct.pack_into('<HH',b,132,machine,1)
    struct.pack_into('<HH',b,148,112,2);struct.pack_into('<H',b,152,0x20b)
    return bytes(b)
with tempfile.TemporaryDirectory(prefix='motion-package-test-') as name:
    root=pathlib.Path(name)
    # Use the actual host's /bin/sh as a test-only ELF64 input on Linux.
    # On Windows the PE fixture is parser-only; real release binary smoke is separate in CI.
    fake=root/'fake';fake.write_text('not a binary')
    p=run('linux-x64',fake,root/'bad');check(p.returncode!=0 and not (root/'bad').exists(),'reject non-ELF before publishing')
    wrong=root/'wrong.exe';wrong.write_bytes(pe_fixture(0x14c))
    p=run('windows-x64',wrong,root/'bad-pe');check(p.returncode!=0 and not (root/'bad-pe').exists(),'reject non-x64 PE')
    pe=root/'format-fixture.exe';pe.write_bytes(pe_fixture())
    p=run('linux-x64',pe,root/'bad-platform');check(p.returncode!=0,'reject wrong binary platform')
    for title,platform,source,suffix in [('PE-format fixture','windows-x64',pe,'.zip')]+([('actual Linux ELF-format fixture','linux-x64',pathlib.Path('/bin/sh').resolve(),'.tar.gz')] if sys.platform.startswith('linux') else []):
        a,b=root/(platform+'-a'),root/(platform+'-b')
        for out in (a,b):check(run(platform,source,out).returncode==0,title+' archive success')
        archive=next(a.glob('*'+suffix))
        other=b/archive.name
        check(digest(archive)==digest(other),title+' byte reproducibility')
        sidecar=archive.with_suffix(archive.suffix+'.sha256')
        check(sidecar.read_text().split()[0]==digest(archive),title+' sidecar matches')
        old=digest(archive)
        check(run(platform,source,a).returncode!=0 and digest(archive)==old,title+' no overwrite')
        if suffix=='.zip':
            with zipfile.ZipFile(archive) as z:check(z.testzip() is None and len(z.namelist())==7,title+' CRC/members')
        else:
            with tarfile.open(archive) as t:check(all(m.isfile() for m in t.getmembers()) and len(t.getmembers())==7,title+' regular members')
print('Synthetic fixture assertions completed; PE is not native Windows execution.')
