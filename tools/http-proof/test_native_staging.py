#!/usr/bin/env python3
"""Local synthetic fixture staging, alias rejection and worker environment tests."""
import http.client, json, os, pathlib, re, secrets, selectors, subprocess, tempfile, time, unittest
BINARY=pathlib.Path(os.environ['MOTION_NATIVE_BINARY']).resolve()
V='2026-07-28'; P='io.modelcontextprotocol/'

def fixture(path,w=128):
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc2=size={w}x128:rate=24:duration=1','-an','-c:v','libx264','-pix_fmt','yuv420p',str(path)],check=True)

class Stand:
    def __init__(self,root,stage):
        self.token=secrets.token_urlsafe(32); self.stage=stage
        self.proc=subprocess.Popen([str(BINARY),'--http-proof',str(root)],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','HOME':str(stage),'TMPDIR':str(stage),'MOTION_LOCAL_TOKEN':self.token,'MOTION_TEST_SENTINEL':'synthetic-do-not-inherit'},stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
    def ready(self):
        with selectors.DefaultSelector() as sel:
            sel.register(self.proc.stderr,selectors.EVENT_READ)
            if not sel.select(5):raise AssertionError('startup timed out')
            line=self.proc.stderr.readline()
        m=re.fullmatch(r'MOTION_HTTP_READY http://127\.0\.0\.1:(\d+)/mcp\n',line)
        if m is None: raise AssertionError('server did not start')
        self.port=int(m.group(1));return self
    def close(self):
        if self.proc.poll() is None:self.proc.terminate()
        try:self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(timeout=5)
        self.proc.stderr.close()
    def probe(self):
        o={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'probe_video','arguments':{'path':'sample.mp4'},'_meta':{P+'protocolVersion':V,P+'clientCapabilities':{}}}}
        h={'Host':f'127.0.0.1:{self.port}','Authorization':'Bearer '+self.token,'Accept':'application/json, text/event-stream','Content-Type':'application/json','MCP-Protocol-Version':V,'Mcp-Method':'tools/call','Mcp-Name':'probe_video'}
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
        try:
            c.request('POST','/mcp',json.dumps(o),h);r=c.getresponse();data=json.loads(r.read()); assert r.status==200 and not data['result'].get('isError'),data
            return json.loads(data['result']['content'][0]['text'])
        finally:c.close()

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='motion-staging-test-'); self.addCleanup(self.tmp.cleanup)
        self.base=pathlib.Path(self.tmp.name);self.root=self.base/'root'; self.root.mkdir();self.stage=self.base/'stage';self.stage.mkdir();self.sample=self.root/'sample.mp4'
    def start(self):
        s=Stand(self.root,self.stage);self.addCleanup(s.close);return s.ready()
    def reject_start(self):
        s=Stand(self.root,self.stage);self.addCleanup(s.close)
        try: rc=s.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:self.fail('unsafe fixture admitted or startup hung')
        self.assertNotEqual(rc,0)
        self.assertNotIn('MOTION_HTTP_READY',s.proc.stderr.read())
    def test_hardlink_rejected(self):
        fixture(self.base/'outside.mp4');os.link(self.base/'outside.mp4',self.sample); self.reject_start()
    def test_symlink_rejected(self):
        fixture(self.base/'outside.mp4');self.sample.symlink_to(self.base/'outside.mp4');self.reject_start()
    def test_fifo_rejected_without_blocking(self):
        os.mkfifo(self.sample);self.reject_start()
    def test_oversize_rejected(self):
        self.sample.write_bytes(b'\0'*100001);self.reject_start()
    def test_empty_rejected(self):
        self.sample.touch();self.reject_start()
    def test_extra_entry_rejected(self):
        fixture(self.sample);(self.root/'extra').touch();self.reject_start()
    def test_root_symlink_rejected(self):
        moved=self.base/'moved';self.root.rename(moved);fixture(moved/'sample.mp4');self.root.symlink_to(moved,target_is_directory=True);self.reject_start()
    def test_capture_survives_original_directory_and_file_replacement(self):
        fixture(self.sample,128);s=self.start();a=s.probe();self.assertEqual(a['video']['width'],128)
        old=self.base/'old';self.root.rename(old);self.root.mkdir();fixture(self.sample,192);b=s.probe();self.assertEqual(a,b);self.assertEqual(b['video']['width'],128)
        self.sample.unlink();fixture(self.sample,256);self.assertEqual(a,s.probe());self.assertEqual(list(self.stage.iterdir()),[])
    def test_repeated_worker_stage_cleanup(self):
        fixture(self.sample);s=self.start();rows=[s.probe() for _ in range(10)]
        self.assertTrue(all(x==rows[0] for x in rows))
        self.assertEqual(list(self.stage.iterdir()),[])
if __name__=='__main__':unittest.main(verbosity=2)
