#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Actual Linux CLI tests + independent decode geometry + native MCP benchmark."""
import copy, hashlib, json, os, select, signal, statistics, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve().parent
BIN=HERE/'target/release/motion-blender'
MAIN=HERE.parent/'motion-context'
NATIVE=MAIN/'target/release/motion-mcp'
sys.path.insert(0,str(MAIN/'tests'))
from protocol_smoke import Wire

def call(*args, expected=0,timeout=75):
    r=subprocess.run([str(BIN),*map(str,args)],capture_output=True,timeout=timeout,text=True)
    assert (r.returncode==0)==(expected==0),(args,r.returncode,r.stdout,r.stderr)
    return json.loads(r.stdout) if expected==0 else r

def write(root,name,p):
    (root/name).write_text(json.dumps(p),encoding='utf-8')

def decode(path,p):
    n=p['duration_ms']*p['fps']//1000
    q=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=time_base,avg_frame_rate:frame=best_effort_timestamp','-of','json',str(path)],timeout=30))
    s=q['streams'][0];a,b=map(int,s['time_base'].split('/'));c,d=map(int,s['avg_frame_rate'].split('/'))
    assert c==p['fps']*d and len(q['frames'])==n
    assert all(int(f['best_effort_timestamp'])*a*p['fps']==i*b for i,f in enumerate(q['frames']))
    raw=subprocess.check_output(['ffmpeg','-v','error','-threads','2','-i',str(path),'-map','0:v:0','-f','rawvideo','-pix_fmt','rgb24','-'],timeout=30)
    a=np.frombuffer(raw,dtype=np.uint8).reshape(-1,p['height'],p['width'],3)
    assert a.shape==(n,p['height'],p['width'],3)
    return a

def test_centroids(a,p):
    errors=[]
    for i,frame in enumerate(a):
        ms=i*1000/p['fps'];l=p['layers'][1]
        t=np.clip(ms/p['duration_ms'],0,1)
        u=4*t**3 if t<.5 else 1-4*(1-t)**3
        expected=np.array([l['x0']+(l['x1']-l['x0'])*u+l['width']/2-.5,l['y0']+(l['y1']-l['y0'])*u+l['height']/2-.5])
        f=frame.astype(np.int16)
        mask=(f[:,:,0]>170)&(f[:,:,1]>120)&(f[:,:,2]<160)&(f[:,:,0]-f[:,:,2]>45)
        yy,xx=np.where(mask);assert len(xx)>500
        error=float(np.linalg.norm(np.array([xx.mean(),yy.mean()])-expected))
        errors.append(error);assert error<1.6,(i,error,expected,(xx.mean(),yy.mean()))
    return max(errors)

def mcp_render(w,p,name):
    native=copy.deepcopy(p);native.pop('samples',None)
    r=w.request('tools/call',{'name':'render_tween','arguments':{'plan':native,'output':name}})['result']
    assert not r.get('isError'),r
    return json.loads(r['content'][0]['text'])

def bad_options(root,base):
    bad=[]
    for field,v in [('width',321),('width',1282),('height',1281),('fps',61),('fps',11),('duration_ms',401),('duration_ms',5001),('samples',5),('samples',True),('samples',4.2),('samples',None),('background','http://x'),('layers',[]),('layers',[base['layers'][0]]*13),('script','__import__("os")'),('blend','evil.blend'),('script_path','evil.py'),('engine','EEVEE')]:
        p=copy.deepcopy(base);p[field]=v;bad.append(p)
    for field,v in [('kind','image'),('kind','file'),('color','#ffffff;touch'),('width',0),('x0',-641),('y1',541),('end_ms',401),('start_ms',400),('scale_to',3.01),('rotation_to_deg',721),('radius',100),('easing','eval'),('image_path','/etc/passwd'),('opacity_to',.5)]:
        p=copy.deepcopy(base);p['layers'][0][field]=v;bad.append(p)
    p=copy.deepcopy(base);p.update(width=1280,height=720,fps=60,duration_ms=2000,samples=16);bad.append(p)
    p=copy.deepcopy(base);p['layers'][1]['width']=36;bad.append(p)
    for i,p in enumerate(bad):
        write(root,'bad.json',p)
        call('validate',root,'bad.json',expected=1)
        call('render',root,'bad.json',f'bad-{i}.mp4',expected=1)
        assert not (root/f'bad-{i}.mp4').exists()
    malformed=['{"width": 320, "width": 321}', '{"width":NaN}', '{"width":1e1000}', '[]', '{}', json.dumps(base)+'\n{}']
    for i,s in enumerate(malformed):
        (root/'bad.json').write_text(s)
        call('validate',root,'bad.json',expected=1)
        call('render',root,'bad.json','malformed.mp4',expected=1)
        assert not (root/'malformed.mp4').exists()
    # Full valid document but duplicate known field, including nested.
    for s in [json.dumps(base).replace('"width": 320','"width": 320,"width": 320',1),json.dumps(base).replace('"kind": "rect"','"kind": "rect","kind": "rect"',1)]:
        (root/'bad.json').write_text(s);call('validate',root,'bad.json',expected=1)
    (root/'bad.json').write_bytes(b' '*65537)
    call('validate',root,'bad.json',expected=1)
    print(f'PASS {len(bad)} typed invalid plans rejected by validate + render, {len(malformed)+3} malformed/duplicate/oversize validation rejects; no partial output.')

def paths(root,p):
    write(root,'plan.json',p);(root/'nested').mkdir()
    (root/'badlink.json').symlink_to(root/'plan.json')
    (root/'outside').symlink_to(root/'nested',target_is_directory=True)
    (root/'nested'/'link.json').symlink_to(root/'plan.json')
    os.mkfifo(root/'fifo.json')
    input_cases=['/etc/passwd','../plan.json','nested/../plan.json','./plan.json','badlink.json','outside/link.json','fifo.json','nested','plan%4d.json','plan.json/','missing.json']
    for filename in input_cases:call('validate',root,filename,expected=1)
    output_cases=['/tmp/blender-out.mp4','../out.mp4','nested/../out.mp4','./out.mp4','outside/out.mp4','missing/out.mp4','x%04d.mp4','out.mov','nested/']
    for filename in output_cases:call('render',root,'plan.json',filename,expected=1)
    old=b'user original'
    (root/'exists.mp4').write_bytes(old)
    (root/'link.mp4').symlink_to(root/'exists.mp4')
    for f in ['exists.mp4','link.mp4']:call('render',root,'plan.json',f,expected=1)
    assert (root/'exists.mp4').read_bytes()==old and (root/'link.mp4').is_symlink()
    assert not (root/'nested'/'out.mp4').exists()
    assert not list(root.glob('.motion-blender-*'))
    print(f'PASS {len(input_cases)+len(output_cases)+2} traversal/absolute/symlink/non-regular/incorrect extension/no-overwrite rejects.')

def cancellation_and_race(root,p):
    long=copy.deepcopy(p);long.update(width=1280,height=720,fps=30,duration_ms=1000,samples=4)
    for l in long['layers']:l['end_ms']=1000
    write(root,'long.json',long)
    proc=subprocess.Popen([str(BIN),'render',str(root),'long.json','cancel.mp4'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    def child_pid():
        ready,_,_=select.select([proc.stderr],[],[],3)
        assert ready,'no process start receipt'
        line=proc.stderr.readline().strip()
        assert line.startswith('started blender pid='),(line,proc.poll())
        return int(line.rsplit('=',1)[1])
    pid=child_pid();proc.send_signal(signal.SIGTERM)
    o,e=proc.communicate(timeout=10)
    assert proc.returncode==130 and 'cancelled' in e,(proc.returncode,o,e)
    assert not (root/'cancel.mp4').exists() and not list(root.glob('.motion-blender-*'))
    try:os.kill(pid,0)
    except ProcessLookupError:pass
    else:raise AssertionError('cancelled Blender PID still alive')
    # Simulate another writer creating output after preflight but before publish.
    proc=subprocess.Popen([str(BIN),'render',str(root),'plan.json','race.mp4'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    child_pid();(root/'race.mp4').write_bytes(b'concurrent unrelated output')
    o,e=proc.communicate(timeout=30)
    assert proc.returncode!=0 and 'atomic output create failed' in e,(o,e)
    assert (root/'race.mp4').read_bytes()==b'concurrent unrelated output' and not list(root.glob('.motion-blender-*'))
    print('PASS actual active Blender cancel (SIGTERM, exit130, child reaped, no partial/temp); atomic late output race rejected preserving existing bytes.')

def test_order_and_environment(root):
    # Both files are synthetic markers; the adapter must not execute either.
    evil=root/'untrusted-env';evil.mkdir()
    scripts=evil/'startup';scripts.mkdir()
    marker=root/'unexpected-user-script.txt'
    payload=f"from pathlib import Path\nPath({str(marker)!r}).write_text('unexpected')\n"
    (evil/'sitecustomize.py').write_text(payload)
    (scripts/'startup.py').write_text(payload)
    p={'width':100,'height':100,'fps':30,'duration_ms':100,'background':'#202020','samples':4,
       'layers':[dict(kind='rect',color='#606060',width=60,height=60,x0=20,y0=20,x1=20,y1=20,start_ms=0,end_ms=100,easing='linear'),
                 dict(kind='rect',color='#c0c0c0',width=40,height=40,x0=30,y0=30,x1=30,y1=30,start_ms=0,end_ms=100,easing='linear')]}
    write(root,'layers.json',p)
    env=os.environ.copy();env['PYTHONPATH']=str(evil);env['BLENDER_USER_SCRIPTS']=str(evil);env['XDG_CONFIG_HOME']=str(evil)
    result=subprocess.run([str(BIN),'render',str(root),'layers.json','order.mp4'],capture_output=True,env=env,text=True,timeout=10)
    assert result.returncode==0,(result.stdout,result.stderr)
    assert not marker.exists()
    a=decode(root/'order.mp4',p)
    for x,y,value in [(5,5,32),(25,25,96),(50,50,192)]:
        assert np.max(np.abs(a[:,y,x].astype(int)-value))<=3,(x,y,a[:,y,x])
    print('PASS 3 decoded layered frames: front/back/background correct; synthetic PYTHONPATH/user startup marker not executed.')
 
def main():
    p=json.loads((HERE/'demo'/'compare.json').read_text())
    with tempfile.TemporaryDirectory(prefix='motion-blender-qa-') as name:
        root=Path(name)
        bad_options(root,p);paths(root,p);cancellation_and_race(root,p);test_order_and_environment(root)
        w=Wire(NATIVE,root,'legacy');w.initialize()
        try:
            times={0:[],4:[],16:[]}
            results={}
            for i,s in enumerate([0,4,16,16,4,0,4,0,16]):
                name=f'bench-{i}.mp4';q=copy.deepcopy(p)
                if s:q['samples']=s;write(root,'trial.json',q)
                t=time.monotonic()
                if s:r=call('render',root,'trial.json',name)
                else:r=mcp_render(w,p,name)
                times[s].append(time.monotonic()-t)
                a=decode(root/name,p);results[s]=a
                if s:assert test_centroids(a,p)<1.6
            print('PASS actual encoded 9×12 frames, each exact PTS, geometry centroid oracle on all 72 Blender frames.')
            for s in (4,16):
                f=results[s].astype(float);g=results[0].astype(float)
                mae=np.abs(f-g).mean();mse=((f-g)**2).mean();psnr=10*np.log10(255**2/max(mse,1e-12))
                print(f'Blender n={s} vs native: MAE={mae:.3f} RGB bytes, PSNR={psnr:.2f} dB, max centroid={test_centroids(results[s],p):.3f}px.')
                assert mae<7 and psnr>25
            print('Median end-to-end rendering incl encoding/validation: '+', '.join(f'{s or "native"}: {statistics.median(v):.3f}s (runs '+', '.join(f'{x:.3f}' for x in v)+')' for s,v in times.items()))
            # Portrait verifies orthographic sensor-fit avoids stretched axes.
            q=copy.deepcopy(p);q.update(width=180,height=320,samples=4)
            q['layers'][0].update(x0=15,x1=15,y0=215,y1=215)
            q['layers'][1].update(x0=15,y0=30,x1=120,y1=265)
            q['layers'][2].update(x0=100,x1=100,y0=60,y1=60)
            write(root,'portrait.json',q);call('render',root,'portrait.json','portrait.mp4')
            a=decode(root/'portrait.mp4',q);e=test_centroids(a,q)
            print(f'PASS portrait 180×320: 12/12 exact native PTS and centroid max {e:.3f}px.')
        finally:w.close()

if __name__=='__main__':main()
