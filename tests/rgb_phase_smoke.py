#!/usr/bin/env python3
"""Independent actual MCP RGB evidence oracle. All source clips generated synthetically."""
import argparse, json, math, os, shutil, subprocess, tempfile, time
from pathlib import Path
import numpy as np
import jsonschema
from protocol_smoke import Wire
from motion_phase_smoke import encode

P=160;N=P*P
ROI=[.25,.25,.75,.75];RECT=[40,40,120,120]
SETTINGS=dict(threshold=.1,return_threshold=.01)
CHECKS=0

def check(a,msg):
    global CHECKS
    assert a,msg
    CHECKS+=1

def ff(args,**kw):
    return subprocess.check_output(args,stderr=subprocess.PIPE,timeout=60,**kw)

def call(w,args,error=False):
    r=w.request('tools/call',{'name':'scan_timeline','arguments':args})['result']
    check(bool(r.get('isError'))==error,(args,r))
    return r['content'][0]['text'] if error else json.loads(r['content'][0]['text'])

def color_frame(which):
    y=np.full((P,P),100,dtype=np.uint8)
    u=np.full((P,P),128,dtype=np.uint8);v=u.copy()
    u[40:120,40:120]=80 if which!=1 else 170
    v[40:120,40:120]=170 if which!=1 else 80
    if which==2:y[:]=245;u[:]=128;v[:]=128
    return y.tobytes()+u.tobytes()+v.tobytes()

def independent_rgb(root,name,start,count):
    # Separate plain RGB decoder (no paired packing, branch logs, or shared module).
    data=ff(['ffmpeg','-hide_banner','-v','error','-nostats','-nostdin','-copyts','-ss',f'{start/1000:.3f}','-threads','1','-i',str(root/name),'-map','0:v:0','-an','-sn','-dn','-frames:v',str(count),'-vf','scale=160:160,setsar=1,format=rgb24','-filter_threads','1','-fps_mode','passthrough','-threads','1','-f','rawvideo','pipe:1'])
    check(len(data)>0 and len(data)%(N*3)==0,'independent RGB raw bytes')
    return np.frombuffer(data,dtype=np.uint8).reshape((-1,P,P,3))

def percentiles(a,den):
    a=sorted(a)
    if not a:return dict.fromkeys(('min','p25','p50','p95','max'))
    return dict(min=a[0]/den,p25=a[math.ceil(.25*len(a))-1]/den,p50=a[math.ceil(.5*len(a))-1]/den,p95=a[math.ceil(.95*len(a))-1]/den,max=a[-1]/den)

def verify_region(r,rgb,box):
    x0,y0,x1,y1=box;px=(x1-x0)*(y1-y0)
    diff=np.abs(np.diff(rgb[:,y0:y1,x0:x1,:].astype(np.int16),axis=0))
    largest=diff.max(axis=3)
    c=diff.sum(axis=(1,2,3)).tolist();m=largest.sum(axis=(1,2)).tolist();p=(largest>10).sum(axis=(1,2)).tolist()
    check(r['sampling_pixel_rect']==box and r['pixel_count']==px,r)
    check(r['rgb_abs_diff_denominator']==3*px*255 and r['max_channel_abs_diff_denominator']==px*255,r)
    check(r['adjacent_rgb_abs_diff_sums']==c,(r['adjacent_rgb_abs_diff_sums'],c))
    check(r['adjacent_max_channel_abs_diff_sums']==m,(r['adjacent_max_channel_abs_diff_sums'],m))
    check(r['adjacent_changed_pixels_max_channel_gt10']==p,(r['adjacent_changed_pixels_max_channel_gt10'],p))
    for key,nums,den in [('mean_abs_rgb_delta_stats',c,3*px*255),('mean_max_channel_abs_delta_stats',m,px*255),('changed_pixel_fraction_gt10_stats',p,px)]:
        expected=percentiles(nums,den)
        for k,v in expected.items():
            o=r[key][k];check((v is None and o is None) or (v is not None and o is not None and abs(v-o)<1e-12),(key,k,v,o))
    return c,m,p

def verify(w,root,name,pts,tb,start=0,count=50,roi=ROI,settings=SETTINGS):
    args=dict(path=name,start_ms=start,frame_count=count,roi=roi)
    legacy=call(w,args)
    gray=call(w,dict(args,phases=settings))
    false=call(w,dict(args,phases=dict(settings,rgb=False)))
    out=call(w,dict(args,phases=dict(settings,rgb=True)))
    evidence=out['phase_summary'].pop('rgb_evidence')
    check(false==gray and gray==out,'RGB or explicit false changed legacy gray result')
    phase=gray.pop('phase_summary');check(gray==legacy,'gray phases changed default result')
    check([f['source_pts_ticks'] for f in legacy['frames']]==pts and all(f['source_time_base']==tb for f in legacy['frames']),'PTS mismatch')
    check(phase['timing']['first_pts_ticks']==pts[0] and phase['timing']['last_pts_ticks']==pts[-1],'phase time endpoints')
    rgb=independent_rgb(root,name,start,count);check(len(rgb)==len(pts),'independent RGB frame count')
    verify_region(evidence['global'],rgb,[0,0,P,P])
    rect=legacy['roi_sampling_pixels']
    if rect==[0,0,P,P]:check(evidence['roi'] is None and evidence['roi_same_as_global'],'global ROI alias')
    else:
        check(not evidence['roi_same_as_global'],'incorrect ROI alias')
        verify_region(evidence['roi'],rgb,rect)
    check(evidence['changed_pixel_count_max_channel_threshold']==10 and 'strictly greater' in evidence['threshold_comparison'],evidence)
    return evidence,legacy,phase

def generic_fixture(root,name,pixfmt,range_,size,source_data,framecount=5):
    # Actual decode variants and non-160² source scale, not fake frame injection.
    w,h=size
    ff(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt',pixfmt,'-s',f'{w}x{h}','-r','60','-color_range',range_,'-i','pipe:0','-c:v','ffv1','-pix_fmt',pixfmt,'-color_range',range_,'-threads','1',str(root/name)],input=source_data)
    meta=json.loads(ff(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=time_base,pix_fmt:frame=best_effort_timestamp','-show_frames','-show_streams','-of','json',str(root/name)]))
    tb=list(map(int,meta['streams'][0]['time_base'].split('/')));pts=[int(x['best_effort_timestamp']) for x in meta['frames']]
    check(len(pts)==framecount and meta['streams'][0]['pix_fmt']==pixfmt,(name,meta['streams'][0]['pix_fmt'],len(pts)))
    return pts,tb

def run_tests(w,root):
    frames=[color_frame(i) for i in [0,0,1,1,0,2,0,0]]
    variants=[('cfr-color.mkv',None),('vfr-color.mkv',[0,17,50,73,203,220,236,300])]
    for name,p in variants:
        pts,tb=encode(root,name,frames,pts=p,fmt='yuv444p')
        evidence,legacy,phase=verify(w,root,name,pts,tb)
        s=evidence['global'];r=evidence['roi']
        check(s['adjacent_changed_pixels_max_channel_gt10'][0]==0 and s['adjacent_changed_pixels_max_channel_gt10'][-1]==0,'static frames')
        # Pure equal-Y chroma switch affects exactly the 80×80 ROI. Must not
        # spuriously alter luma evidence or be declared a semantic motion class.
        check(legacy['frames'][2]['global_luma_delta']==0 and legacy['frames'][2]['roi_luma_delta']==0,legacy['frames'][2])
        check(s['adjacent_changed_pixels_max_channel_gt10'][1]==6400 and r['adjacent_changed_pixels_max_channel_gt10'][1]==6400,(s,r))
        check(s['adjacent_rgb_abs_diff_sums'][1]>0 and s['adjacent_max_channel_abs_diff_sums'][1]>0,s)
        check(s['adjacent_changed_pixels_max_channel_gt10'][4]==N and legacy['frames'][5]['global_luma_delta']>.4,'luma flash should also affect RGB')
        check(phase['global']['active_transition_count']==2,'chroma-only edges must not be added to luma phases')
        if p:
            verify(w,root,name,pts[2:6],tb,start=50,count=4)
            verify(w,root,name,pts[2:3],tb,start=50,count=1,roi=[0,0,1,1])
    # Test distinct source pixel formats, range flags, asymmetric spatial scale.
    for fmt,rng,mult,dtype in [('yuv420p','tv',1.5,np.uint8),('yuv420p','pc',1.5,np.uint8),('gray','pc',1,np.uint8),('yuv444p10le','tv',3,np.dtype('<u2')),('bgr0','pc',4,np.uint8)]:
        width,height=192,96;n=int(width*height*mult)
        if dtype==np.dtype('<u2'):
            # Keep source word values within 10 bit; nonconstant surfaces.
            samples=[((np.arange(n,dtype=np.uint32)*31+i*81)%1024).astype(dtype).tobytes() for i in [0,0,1,2,0]]
        else:
            samples=[((np.arange(n,dtype=np.uint32)*13+i*29)%256).astype(dtype).tobytes() for i in [0,0,1,2,0]]
        name=f'{fmt}-{rng}.mkv';pts,tb=generic_fixture(root,name,fmt,rng,(width,height),b''.join(samples))
        verify(w,root,name,pts,tb)
    # Non-FFV1 realistic H.264 B-frame reordered display order and 60fps source.
    name='h264.mp4'
    ff(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=60:duration=1','-c:v','libx264','-preset','fast','-threads','1','-pix_fmt','yuv420p','-bf','3',str(root/name)])
    meta=json.loads(ff(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=time_base:frame=best_effort_timestamp','-show_frames','-show_streams','-of','json',str(root/name)]))
    tb=list(map(int,meta['streams'][0]['time_base'].split('/')));pts=[int(x['best_effort_timestamp']) for x in meta['frames']]
    check(len(pts)==60,'60fps H.264 frames');verify(w,root,name,pts,tb,count=60)
    # Maximum 360 native frames and bounded serialized result.
    many=[frames[0],frames[2]]*180;pts,tb=encode(root,'rapid-color.mkv',many,fmt='yuv444p')
    ev,_,phase=verify(w,root,'rapid-color.mkv',pts,tb,count=360,roi=ROI)
    check(ev['roi']['adjacent_changed_pixels_max_channel_gt10']==[6400]*359,'rapid isoluminant transitions lost')
    check(phase['global']['active_transition_count']==0 and len(ev['global']['adjacent_rgb_abs_diff_sums'])==359,'gray hold vs color evidence')
    check(len(json.dumps(ev))<50000,'unexpectedly large RGB evidence result')
    # Validate advertised schema and runtime handling of missing/false/invalid RGB.
    tools=w.request('tools/list',{})['result']['tools'];schema=next(t['inputSchema'] for t in tools if t['name']=='scan_timeline')
    v=jsonschema.Draft202012Validator(schema);args=dict(path='cfr-color.mkv',start_ms=0,frame_count=8)
    for flag in [True,False]:check(v.is_valid(dict(args,phases=dict(SETTINGS,rgb=flag))),schema)
    for flag in [None,0,1,'true',[],{}]:
        bad=dict(args,phases=dict(SETTINGS,rgb=flag));check(not v.is_valid(bad),bad);call(w,bad,True)
    call(w,dict(args,rgb=True),True)
    return name

def main():
    p=argparse.ArgumentParser();p.add_argument('binary',type=Path);a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='mc-rgb-evidence-') as d:
        root=Path(d);wire=Wire(a.binary.resolve(),root,'legacy');wire.initialize()
        try:run_tests(wire,root)
        finally:wire.close()
    print(f'PASS {CHECKS} assertions: actual CFR/VFR equal-luma chroma changes, static/luma flashes, every RGB/maximum/count sum and quantile independently decoded, full/limited 420 and 10-bit/gray/BGR0 scales, H264 B frames, 360 frames and 359 unsmoothed chroma changes, partial/single-frame/legacy/default-false parity and invalid flags.')
if __name__=='__main__':main()
