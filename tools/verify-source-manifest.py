#!/usr/bin/env python3
"""Check exact tracked-source coverage and SHA-256 without invoking repository code."""
import hashlib
import pathlib
import re
import subprocess
import sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()
def verify(root):
    raw = subprocess.check_output(['git','ls-files','-s','-z'],cwd=root)
    tracked = set()
    for rec in raw.split(b'\0'):
        if not rec:
            continue
        meta, name = rec.split(b'\t',1)
        mode, _, stage = meta.split()
        name = name.decode('utf-8','strict')
        if mode not in (b'100644',b'100755') or stage != b'0':
            raise ValueError(f'Unsupported tracked file mode/stage: {name}')
        if name != 'SHA256SUMS':
            tracked.add(name)
    manifest = {}
    for lineno,line in enumerate((root/'SHA256SUMS').read_text(encoding='utf-8').splitlines(),1):
        m = re.fullmatch(r'([0-9a-f]{64})  ([^\r\n]+)', line)
        if not m:
            raise ValueError(f'Invalid manifest line {lineno}')
        digest,name=m.groups()
        p=pathlib.PurePosixPath(name)
        if p.is_absolute() or p.as_posix()!=name or '..' in p.parts or '\\' in name or name in manifest:
            raise ValueError(f'Unsafe or duplicate manifest path at {lineno}')
        manifest[name]=digest
    if set(manifest)!=tracked:
        raise ValueError(f'Manifest coverage mismatch: missing={sorted(tracked-set(manifest))}, extra={sorted(set(manifest)-tracked)}')
    for name,digest in manifest.items():
        p=root/name
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root.resolve()):
            raise ValueError(f'Unsafe or missing tracked file: {name}')
        if sha(p)!=digest:
            raise ValueError(f'SHA mismatch: {name}')
    return len(manifest)
if __name__=='__main__':
    try: print(f'Verified {verify(ROOT)} exact tracked-source SHA-256 entries')
    except (OSError,ValueError,subprocess.CalledProcessError) as e:
        print(f'Source integrity failed: {e}',file=sys.stderr);sys.exit(1)
