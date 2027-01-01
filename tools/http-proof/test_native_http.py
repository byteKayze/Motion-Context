#!/usr/bin/env python3
"""Actual native Rust MCP HTTP proof, synthetic silent sample only."""
import base64,concurrent.futures,hashlib,http.client,json,os,pathlib,re,secrets,selectors,subprocess,tempfile,time,unittest
BINARY=pathlib.Path(os.environ['MOTION_NATIVE_BINARY']).resolve()
V="2026-07-28";P="io.modelcontextprotocol/"
class Proof(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory(prefix='native-http-proof-')
  root=pathlib.Path(cls.tmp.name)
  subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=128x128:rate=24:duration=1','-an','-c:v','libx264','-pix_fmt','yuv420p',str(root/'sample.mp4')],check=True)
  cls.sha=hashlib.sha256((root/'sample.mp4').read_bytes()).hexdigest()
  cls.token=secrets.token_urlsafe(32)
  cls.proc=subprocess.Popen([str(BINARY),'--http-proof',str(root)],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','HOME':cls.tmp.name,'MOTION_LOCAL_TOKEN':cls.token},stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
  with selectors.DefaultSelector() as sel:
   sel.register(cls.proc.stderr,selectors.EVENT_READ)
   if not sel.select(10):raise RuntimeError('server did not start')
   line=cls.proc.stderr.readline()
  match=re.fullmatch(r'MOTION_HTTP_READY http://127\.0\.0\.1:(\d+)/mcp\n',line)
  if not match:raise RuntimeError('server startup error')
  cls.port=int(match.group(1));cls.authority=f'127.0.0.1:{cls.port}'
 @classmethod
 def tearDownClass(cls):
  cls.proc.terminate()
  try:cls.proc.wait(timeout=5)
  except subprocess.TimeoutExpired:cls.proc.kill();cls.proc.wait()
  cls.proc.stderr.close()
  root=pathlib.Path(cls.tmp.name)
  assert sorted(x.name for x in root.iterdir())==['sample.mp4']
  assert hashlib.sha256((root/'sample.mp4').read_bytes()).hexdigest()==cls.sha
  cls.tmp.cleanup()
 def request(self,m='server/discover',i=1,p=None,headers=None,version=V,method='POST',raw=None):
  meta={P+'protocolVersion':version,P+'clientCapabilities':{},P+'clientInfo':{'name':'native-tester','version':'1'}}
  q={'_meta':meta};q.update(p or {})
  h={'Host':self.authority,'Authorization':'Bearer '+self.token,'Accept':'application/json, text/event-stream','Content-Type':'application/json','MCP-Protocol-Version':version,'Mcp-Method':m}
  if m=='tools/call':h['Mcp-Name']=q.get('name','')
  for k,v in (headers or {}).items():
   if v is None:h.pop(k,None)
   else:h[k]=v
  o={'jsonrpc':'2.0','method':m,'params':q,'id':i}
  body=raw if raw is not None else json.dumps(o).encode()
  c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
  c.request(method,'/mcp',body,h);r=c.getresponse();b=r.read()
  try:x=json.loads(b) if b else None
  except ValueError:x=None
  out=(r.status,dict(r.getheaders()),x);c.close();return out
 def call(self,name,args,**kw):return self.request('tools/call',p={'name':name,'arguments':args},**kw)
 def complete(self,r):
  self.assertEqual(r[0],200,r);self.assertIsNotNone(r[2],r)
  x=r[2]['result'];self.assertEqual(x['resultType'],'complete');return x
 def reject(self,r):
  self.assertTrue(r[0]>=400 or (r[2] is not None and ('error' in r[2] or r[2].get('result',{}).get('isError'))),r)
 def test_discover(self):
  x=self.complete(self.request());self.assertEqual(x['supportedVersions'],[V]);self.assertIn('tools',x['capabilities'])
 def test_list_stateless(self):
  for _ in range(2):
   r=self.request('tools/list',i=1);x=self.complete(r);self.assertEqual({t['name'] for t in x['tools']},{'probe_video','search_motion_knowledge'})
   self.assertFalse(any(k.lower()=='mcp-session-id' for k in r[1]))
 def test_native_tool_calls(self):
  a=self.complete(self.call('probe_video',{'path':'sample.mp4'}));x=json.loads(a['content'][0]['text']);self.assertEqual((x['video']['width'],x['video']['avg_fps'],x['duration_s'],x['audio']),(128,24,1,None))
  b=self.complete(self.call('search_motion_knowledge',{'query':'easing'}));self.assertGreater(len(b['content'][0]['text']),100)
 def test_path_tool_denials(self):
  for path in ('../sample.mp4','/etc/passwd','https://example.invalid/x','file:///etc/passwd','sample.mp4\0'):
   self.reject(self.call('probe_video',{'path':path}))
  self.reject(self.call('render_tween',{}));self.reject(self.call('probe_video',{'path':'sample.mp4','exec':'id'}));self.reject(self.call('search_motion_knowledge',{'query':'a'*257}))
 def test_method_headers(self):
  for h in ({'Mcp-Method':None},{'Mcp-Method':'tools/list'},{'MCP-Protocol-Version':None},{'MCP-Protocol-Version':'2025-11-25'}):
   self.reject(self.request(headers=h))
  for h in ({'Mcp-Name':None},{'Mcp-Name':'search_motion_knowledge'},{'Mcp-Name':'=?base64?!!!?='}):
   self.reject(self.call('probe_video',{'path':'sample.mp4'},headers=h))
  h='=?base64?'+base64.b64encode(b'probe_video').decode()+'?='
  self.complete(self.call('probe_video',{'path':'sample.mp4'},headers={'Mcp-Name':h}))
 def test_origin_host_auth(self):
  self.assertEqual(self.request(headers={'Authorization':'Bearer wrong'})[0],401)
  self.assertEqual(self.request(headers={'Host':'evil.invalid'})[0],403)
  self.assertEqual(self.request(headers={'Origin':'https://evil.invalid'})[0],403)
  self.complete(self.request(headers={'Origin':'http://'+self.authority}))
 def test_body_and_session(self):
  self.assertEqual(self.request(raw=b' '*8193)[0],413)
  self.reject(self.request(raw=b'[]'))
  self.reject(self.request(headers={'Mcp-Session-Id':'legacy'}))
  self.assertEqual(self.request(method='GET')[0],405)
  self.assertEqual(self.request(method='DELETE')[0],405)
 def test_unsupported_version_and_method(self):
  self.reject(self.request(version='1900-01-01'))
  self.reject(self.request('tools/list',version='2025-11-25'))
  self.reject(self.request('resources/read',p={'uri':'file:///etc/passwd'},headers={'Mcp-Name':'file:///etc/passwd'}))
  self.reject(self.request('ping'))
 def test_duplicate_mirrors(self):
    body=json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/list','params':{'_meta':{P+'protocolVersion':V,P+'clientCapabilities':{}}}}).encode()
    c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
    c.putrequest('POST','/mcp',skip_host=True)
    for k,v in [('Host',self.authority),('Authorization','Bearer '+self.token),('Accept','application/json, text/event-stream'),('Content-Type','application/json'),('Content-Length',str(len(body))),('MCP-Protocol-Version',V),('Mcp-Method','tools/list'),('Mcp-Method','tools/call')]:c.putheader(k,v)
    c.endheaders(body);r=c.getresponse();self.assertEqual(r.status,400);r.read();c.close()
    self.assertEqual(self.request(headers={'Mcp-Param-Path':'sample.mp4'})[0],400)
 def test_bounded_admission(self):
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        rows=list(pool.map(lambda i:self.call('probe_video',{'path':'sample.mp4'},i=i+50),range(24)))
    ok=0
    for r in rows:
        if r[0]==200 and r[2] and 'result' in r[2] and not r[2]['result'].get('isError'):ok+=1
        else:self.assertTrue(r[0]==429 or (r[2] and ('error' in r[2] or r[2].get('result',{}).get('isError'))),r)
    self.assertGreater(ok,0)
    self.complete(self.call('probe_video',{'path':'sample.mp4'},i=100))
 def test_repeat_latency(self):
  a=[]
  for i in range(1,21):
   t=time.perf_counter();self.complete(self.call('probe_video',{'path':'sample.mp4'},i=i));a.append((time.perf_counter()-t)*1000)
  a.sort();print(f'NATIVE 20 probes median {(a[9]+a[10])/2:.2f}ms p95 {a[18]:.2f}ms')
if __name__=='__main__':unittest.main(verbosity=2)
