import importlib.util,pathlib,zipfile,tempfile,json,hashlib
P=pathlib.Path
ROOT=P(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('ver',ROOT/'tools/verify-release-notices.py');v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
linux=ROOT/'tools/release-notices/linux-x64.zip';windows=ROOT/'tools/release-notices/windows-x64.zip'
lt=ROOT/'tools/release-notices/linux-x64.tree';wt=ROOT/'tools/release-notices/windows-x64.tree'
assert v.verify(linux,lt,'linux-x64')==(88,176)
assert v.verify(windows,wt,'windows-x64')==(90,180)
print('PASS Linux and Windows exact graph')
with zipfile.ZipFile(linux) as z:d={n:z.read(n) for n in z.namelist()}
with tempfile.TemporaryDirectory() as t:
 p=P(t)
 def neg(label,change,extra=None):
  f=p/(label+'.zip');a=d.copy();change(a)
  with zipfile.ZipFile(f,'w',compression=zipfile.ZIP_DEFLATED) as z:
   for k,b in a.items():z.writestr(k,b)
   if extra:z.writestr(*extra)
  try:v.verify(f,lt,'linux-x64')
  except (ValueError,KeyError,zipfile.BadZipFile):print('PASS reject',label)
  else:raise AssertionError(label)
 first=next(k for k in d if k.startswith('notices/'))
 neg('altered',lambda a:a.update({first:b'changed'}))
 neg('missing',lambda a:a.pop(first))
 neg('extra',lambda a:a.update({'extra.txt':b'fake'}))
 neg('traversal',lambda a:a.update({'../escape':b'fake'}))
 neg('wrong-standard-notice',lambda a:a.update({'rust-std/COPYRIGHT-library.html':b'fake'}))
 neg('duplicate',lambda a:None,(first,b'fake'))
 def mod(fn):
  def apply(a):
   j=json.loads(a['MANIFEST.json']);fn(j);a['MANIFEST.json']=json.dumps(j).encode()
  return apply
 neg('wrong-package-checksum',mod(lambda j:j['packages'][0].update(crate_sha256='0'*64)))
 neg('omitted-dependency',mod(lambda j:j['packages'].pop()))
 neg('wrong-platform',mod(lambda j:j.update(platform='windows-x64')))
 try:v.verify(linux,wt,'linux-x64')
 except ValueError:print('PASS reject mismatched Cargo graph')
 else:raise AssertionError('graph mismatch')
