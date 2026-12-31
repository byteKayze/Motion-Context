#!/usr/bin/env python3
"""Actual authorized synthetic editorial sources, exact boundary/decode checks."""
import argparse, json, subprocess, tempfile
from pathlib import Path
from protocol_smoke import Wire

def result(w,tool,args,error=False):
    r=w.request('tools/call',{'name':tool,'arguments':args})['result']
    assert bool(r.get('isError'))==error,r
    return json.loads(r['content'][0]['text']) if not error else None

def run(exe):
    with tempfile.TemporaryDirectory(prefix='motion-cut-') as name:
        d=Path(name)
        for file,color,size in [('red.mp4','red','320x180'),('blue.mp4','blue','180x320')]:
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'color={color}:size={size}:rate=24:duration=2','-f','lavfi','-i','sine=frequency=400:duration=2','-c:v','libx264','-c:a','aac','-shortest',str(d/file)],check=True,timeout=30)
        w=Wire(exe,d,'legacy');w.initialize()
        try:
            args={'width':320,'height':180,'fps':24,'output':'edit.mp4','clips':[{'path':'blue.mp4','start_ms':500,'duration_ms':500},{'path':'red.mp4','start_ms':1000,'duration_ms':500},{'path':'blue.mp4','start_ms':0,'duration_ms':500}]}
            r=result(w,'render_cut_plan',args); assert r['frames']==36 and r['duration_ms']==1500,r
            p=d/'edit.mp4';raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-f','rawvideo','-pix_fmt','rgb24','-'],timeout=20)
            n=320*180*3;assert len(raw)==36*n
            for i in range(36):
                def pixel(x,y):
                    off=i*n+(y*320+x)*3;return raw[off:off+3]
                center=pixel(160,90);corner=pixel(0,0)
                if 12<=i<24: assert center[0]>200 and center[1]<40 and center[2]<40 and corner[0]>200,(i,center,corner)
                else: assert center[2]>200 and center[0]<40 and center[1]<40 and max(corner)<12,(i,center,corner)
            assert r['probe']['audio'] is None
            old=p.read_bytes();result(w,'render_cut_plan',args,True);assert p.read_bytes()==old
            for change in ({'output':'bad.mp4','clips':[{'path':'../red.mp4','start_ms':0,'duration_ms':500}]},{'output':'bad.mp4','clips':[{'path':'red.mp4','start_ms':1800,'duration_ms':500}]},{'output':'bad.mp4','clips':[{'path':'red.mp4','start_ms':0,'duration_ms':111}]}):
                result(w,'render_cut_plan',dict(args,**change),True);assert not (d/'bad.mp4').exists()
            print('PASS cut: 36/36 actual RGB frames, exact cuts at frame 12 and 24, portrait contain bars, silent, overwrite and 3 invalid inputs rejected')
            plan={'width':320,'height':180,'fps':24,'duration_ms':1000,'background':'#000000','layers':[{'kind':'rect','color':'#ffffff','width':18,'height':18,'x0':30,'y0':80,'x1':270,'y1':80,'start_ms':0,'end_ms':1000,'easing':'cubic_bezier','bezier':[.22,1,.36,1]}]}
            result(w,'render_tween',{'plan':plan,'output':'bezier.mp4'})
            raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(d/'bezier.mp4'),'-f','rawvideo','-pix_fmt','rgb24','-'],timeout=20);assert len(raw)==24*n
            # Independent dense lookup approximation; x monotone, CSS curve .22/1/.36/1.
            table=[]
            for k in range(10001):
                t=k/10000;u=1-t;table.append((3*u*u*t*.22+3*u*t*t*.36+t**3,3*u*u*t+3*u*t*t+t**3))
            for i in range(24):
                target=i/24;_,y=min(table,key=lambda pair:abs(pair[0]-target));expect=30+240*y+8.5
                pixels=[x for x in range(320) if min(raw[i*n+(89*320+x)*3:i*n+(89*320+x)*3+3])>128];actual=sum(pixels)/len(pixels);assert abs(expect-actual)<1.1,(i,expect,actual)
            result(w,'validate_tween_plan',{'plan':{**plan,'layers':[{**plan['layers'][0],'bezier':[2,1,.36,1]}]}},True)
            print('PASS custom cubic Bézier: 24/24 real decoded centroid samples vs independent dense parametric oracle; out-of-bound controls rejected')
        finally:w.close()
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('binary',type=Path);run(a.parse_args().binary.resolve())
