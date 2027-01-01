#!/usr/bin/env python3
"""Synthetic tracked-tree integrity tests; never touches real repository files."""
import hashlib
import pathlib
import subprocess
import tempfile
import importlib.util
spec=importlib.util.spec_from_file_location('verify',pathlib.Path(__file__).with_name('verify-source-manifest.py'))
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
def check(b,label):
    assert b,label
    print('PASS',label)
with tempfile.TemporaryDirectory(prefix='source-integrity-test-') as name:
    root=pathlib.Path(name)
    def git(*args):subprocess.run(['git',*args],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    git('init','-q')
    a=root/'a.txt';a.write_text('fixture')
    digest=hashlib.sha256(a.read_bytes()).hexdigest()
    manifest=root/'SHA256SUMS';valid=f'{digest}  a.txt\n';manifest.write_text(valid)
    git('add','a.txt','SHA256SUMS')
    check(mod.verify(root)==1,'complete exact tracked tree')
    def bad(text,label):
        manifest.write_text(text)
        try:mod.verify(root)
        except ValueError:check(True,label)
        else:raise AssertionError(label)
        finally:manifest.write_text(valid)
    bad('','missing tracked path')
    bad(valid+valid,'duplicate path')
    bad(valid+f'{digest}  extra.txt\n','extra path')
    bad(f'{digest}  ../escape\n','traversal rejected')
    bad(f'{digest}  /absolute\n','absolute path rejected')
    bad(f'{digest}  a\\txt\n','backslash path rejected')
    bad(f'{"0"*64}  a.txt\n','bad checksum')
    bad('malformed\n','malformed line')
    a.write_text('modified')
    try:mod.verify(root)
    except ValueError:check(True,'detect working-tree mutation')
    else:raise AssertionError('mutation')
    a.write_text('fixture')
    (root/'untracked.txt').write_text('not in package')
    check(mod.verify(root)==1,'untracked QA files not treated as tracked source')
    a.unlink()
    try:mod.verify(root)
    except ValueError:check(True,'missing file fails')
    else:raise AssertionError('missing file')
    a.write_text('fixture')
    check(mod.verify(root)==1,'valid restored tree')
