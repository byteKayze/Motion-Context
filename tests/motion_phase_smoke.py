#!/usr/bin/env python3
"""Independent actual MCP phase report test, synthetic 160² FFV1 CFR/VFR/color fixtures."""
import argparse, json, math, subprocess, tempfile
from pathlib import Path
from protocol_smoke import Wire

P=160; N=P*P
ROI=[.25,.25,.75,.75]; RECT=[40,40,120,120]
SETTINGS=dict(threshold=.1,return_threshold=.01)
CHECKS=0

def check(a,msg):
    global CHECKS
    assert a,msg
    CHECKS+=1

def ff(args,**kw):
    return subprocess.check_output(args,stderr=subprocess.PIPE,timeout=60,**kw)

def encode(root,name,frames,pts=None,fmt='gray'):
    args=['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt',fmt,'-s',f'{P}x{P}','-r','60','-color_range','pc','-i','pipe:0']
    if pts is not None:
        expr=str(pts[-1])
        for i in reversed(range(len(pts)-1)):
            expr=f'if(eq(N,{i}),{pts[i]},{expr})'
        args+=['-vf',f"settb=1/1000,setpts='{expr}'",'-enc_time_base','1:1000','-fps_mode','passthrough']
    args+=['-c:v','ffv1','-pix_fmt',fmt,'-color_range','pc','-threads','1',str(root/name)]
    ff(args,input=b''.join(frames))
    raw=ff(['ffmpeg','-v','error','-i',str(root/name),'-map','0:v:0','-an','-vsync','0','-f','rawvideo','-pix_fmt',fmt,'-threads','1','pipe:1'])
    check(raw==b''.join(frames),f'{name} decoded native sample bytes')
    d=json.loads(ff(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=time_base,avg_frame_rate:frame=best_effort_timestamp','-show_frames','-show_streams','-of','json',str(root/name)]))
    tb=list(map(int,d['streams'][0]['time_base'].split('/')));ticks=[int(r['best_effort_timestamp']) for r in d['frames']]
    check(len(ticks)==len(frames),f'{name} exact frame count')
    if pts is not None: check(tb==[1,1000] and ticks==pts,(ticks,tb,pts))
    else:check(all(abs(t*tb[0]/tb[1]-i/60)<=.00051 for i,t in enumerate(ticks)),(ticks,tb))
    return ticks,tb

def call(w,name,args,error=False):
    r=w.request('tools/call',{'name':name,'arguments':args})['result']
    check(bool(r.get('isError'))==error,(name,args,r))
    return r['content'][0]['text'] if error else json.loads(r['content'][0]['text'])

def frame(val):
    return b''.join(bytes([16])*P if y<40 or y>=120 else bytes([16])*40+bytes([val])*80+bytes([16])*40 for y in range(P))

def sums(a,b,rect):
    x0,y0,x1,y1=rect
    return sum(abs(a[y*P+x]-b[y*P+x]) for y in range(y0,y1) for x in range(x0,x1))

def quantiles(d):
    d=sorted(d)
    if not d:return dict.fromkeys(['min','p25','p50','p95','max'])
    return {'min':d[0],'p25':d[math.ceil(len(d)*.25)-1],'p50':d[math.ceil(len(d)*.5)-1],'p95':d[math.ceil(len(d)*.95)-1],'max':d[-1]}

def same_float(x,y,tag):
    check(x is None and y is None or x is not None and y is not None and abs(x-y)<1e-12,(tag,x,y))

def verify_span(row,from_i,to_i,pts,tb):
    check(row['from_frame_index']==from_i and row['to_frame_index']==to_i,row)
    check(row['from_pts_ticks']==pts[from_i] and row['to_pts_ticks']==pts[to_i],row)
    check(row['pts_span_ticks']==pts[to_i]-pts[from_i],row)
    same_float(row['pts_span_seconds'],(pts[to_i]-pts[from_i])*tb[0]/tb[1],row)

def verify_region(r,frames,pts,tb,rect,cfg):
    den=(rect[2]-rect[0])*(rect[3]-rect[1])*255
    d=[sums(a,b,rect) for a,b in zip(frames,frames[1:])]
    check(r['sampling_pixel_rect']==rect and r['mean_abs_luma_delta_denominator']==den,r)
    check(r['adjacent_abs_luma_diff_sums']==d,(r['adjacent_abs_luma_diff_sums'],d))
    for key,v in quantiles(d).items():same_float(r['delta_stats'][key],None if v is None else v/den,key)
    flags=[x/den>=cfg['threshold'] for x in d]
    active_ticks=sum(pts[i+1]-pts[i] for i,x in enumerate(flags) if x)
    check(r['active_transition_count']==sum(flags) and r['below_threshold_transition_count']==len(flags)-sum(flags),r)
    check(r['active_transition_pts_span_ticks']==active_ticks and r['below_threshold_transition_pts_span_ticks']==pts[-1]-pts[0]-active_ticks,r)
    expected=[]
    for i,yes in enumerate(flags):
        if not expected or expected[-1][0]!=yes:expected.append([yes,i,i+1])
        else:expected[-1][2]=i+1
    check(len(r['runs'])==len(expected),(r['runs'],expected))
    for row,(yes,lo,hi) in zip(r['runs'],expected):
        verify_span(row,lo,hi,pts,tb)
        check(row['kind']==('active_luma_delta' if yes else 'below_threshold_luma_delta'),row)
        check(row['transition_count']==hi-lo and row['first_transition_to_frame_index']==lo+1 and row['last_transition_to_frame_index']==hi,row)
        check(row['touches_window_start']==(lo==0) and row['touches_window_end']==(hi==len(frames)-1),row)
        net=sums(frames[lo],frames[hi],rect)/den
        same_float(row['entry_exit_mean_abs_luma_delta'],net,row)
        check(row['exit_near_entry_luma']==(net<=cfg['return_threshold']),row)
        same_float(row['peak_adjacent_mean_abs_luma_delta'],max(d[lo:hi])/den,row)
        same_float(row['median_adjacent_mean_abs_luma_delta'],quantiles(d[lo:hi])['p50']/den,row)
    single=[i for i in range(1,len(frames)-1) if flags[i-1] and flags[i] and sums(frames[i-1],frames[i+1],rect)/den<=cfg['return_threshold']]
    check([x['middle_frame_index'] for x in r['single_frame_excursion_returns']]==single,r)
    for row,i in zip(r['single_frame_excursion_returns'],single):
        verify_span(row,i-1,i+1,pts,tb)
        check(row['middle_pts_ticks']==pts[i] and row['middle_to_next_pts_ticks']==pts[i+1]-pts[i],row)
        same_float(row['entry_exit_mean_abs_luma_delta'],sums(frames[i-1],frames[i+1],rect)/den,row)
    triples=[]
    for i,(before,hold,after) in enumerate(zip(expected,expected[1:],expected[2:])):
        if before[0] and not hold[0] and after[0] and sums(frames[before[1]],frames[after[2]],rect)/den<=cfg['return_threshold']:
            triples.append((i,before[1],after[2],hold[1],hold[2]))
    check(len(r['bracketed_plateau_returns'])==len(triples),(r['bracketed_plateau_returns'],triples))
    for row,(i,lo,hi,hlo,hhi) in zip(r['bracketed_plateau_returns'],triples):
        verify_span(row,lo,hi,pts,tb);verify_span(row['plateau_span'],hlo,hhi,pts,tb)
        check([row['first_active_run_index'],row['below_threshold_run_index'],row['second_active_run_index']]==[i,i+1,i+2],row)
        same_float(row['entry_exit_mean_abs_luma_delta'],sums(frames[lo],frames[hi],rect)/den,row)

def verify_timing(t,pts,tb):
    gaps=[b-a for a,b in zip(pts,pts[1:])]
    check(t['source_time_base']==tb and t['first_pts_ticks']==pts[0] and t['last_pts_ticks']==pts[-1],t)
    check(t['first_to_last_pts_span_ticks']==pts[-1]-pts[0] and t['observed_adjacent_intervals']==len(gaps),t)
    same_float(t['first_to_last_pts_span_seconds'],(pts[-1]-pts[0])*tb[0]/tb[1],t)
    same_float(t['first_pts_seconds'],pts[0]*tb[0]/tb[1],t)
    same_float(t['last_pts_seconds'],pts[-1]*tb[0]/tb[1],t)
    for k,v in quantiles(gaps).items():
        same_float(t['adjacent_interval_tick_stats'][k],v,k)
        same_float(t['adjacent_interval_seconds_stats'][k],None if v is None else v*tb[0]/tb[1],k)
    check(t['all_adjacent_intervals_same_ticks']==(len(set(gaps))==1 if gaps else None),t)
    same_float(t['observed_intervals_per_second'],len(gaps)*tb[1]/((pts[-1]-pts[0])*tb[0]) if gaps else None,t)

def verify(w,name,frames,pts,tb,start=0,frame_count=50,roi=ROI,cfg=SETTINGS):
    args=dict(path=name,start_ms=start,frame_count=frame_count,roi=roi)
    base=call(w,'scan_timeline',args);out=call(w,'scan_timeline',dict(args,phases=cfg));phase=out.pop('phase_summary')
    check(base==out,'legacy output changed')
    check(not base['frame_rate_resampled'] and [r['source_pts_ticks'] for r in base['frames']]==pts,base)
    check(phase['threshold']==cfg['threshold'] and phase['return_threshold']==cfg['return_threshold'],phase)
    verify_timing(phase['timing'],pts,tb)
    verify_region(phase['global'],frames,pts,tb,[0,0,P,P],cfg)
    rect=base['roi_sampling_pixels']
    if rect==[0,0,P,P]:check(phase['roi'] is None and phase['roi_same_as_global'],phase)
    else:
        check(not phase['roi_same_as_global'],phase)
        verify_region(phase['roi'],frames,pts,tb,rect,cfg)
    return phase

def main():
    ap=argparse.ArgumentParser();ap.add_argument('binary',type=Path);a=ap.parse_args()
    with tempfile.TemporaryDirectory(prefix='mc-phase-') as tmp:
        root=Path(tmp);w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
        try:
            frames=[frame(x) for x in [32,32,200,200,200,32,32,200,32,100,100,150,180,180,180,180]]
            cpts,ctb=encode(root,'cfr.mkv',frames)
            vpts,vtb=encode(root,'vfr.mkv',frames,[0,17,50,73,203,220,236,300,330,430,700,721,738,900,930,950])
            for name,pts,tb in [('cfr.mkv',cpts,ctb),('vfr.mkv',vpts,vtb)]:
                phase=verify(w,name,frames,pts,tb)
                check(phase['roi']['active_transition_count']>phase['global']['active_transition_count'],'ROI missed localized changes')
                check(phase['roi']['single_frame_excursion_returns'][0]['middle_frame_index']==7,'one frame return missed')
                check(phase['roi']['bracketed_plateau_returns'][0]['plateau_span']['from_frame_index']==2 and phase['roi']['bracketed_plateau_returns'][0]['plateau_span']['to_frame_index']==4,'plateau missed')
                check(phase['roi']['runs'][-1]['touches_window_end'],'trailing hold must be marked partial')
            p=verify(w,'vfr.mkv',frames[2:7],vpts[2:7],vtb,start=50,frame_count=5)
            check(not p['roi']['bracketed_plateau_returns'],'truncated window must not invent entry edge')
            p=verify(w,'vfr.mkv',frames[-1:],vpts[-1:],vtb,start=931,frame_count=5)
            check(not p['global']['runs'] and p['timing']['observed_intervals_per_second'] is None,p)
            verify(w,'cfr.mkv',frames,cpts,ctb,roi=[0,0,1,1])
            verify(w,'cfr.mkv',frames,cpts,ctb,cfg=dict(threshold=.1,return_threshold=0))
            # Equal decoded luma, different chroma: intentionally not detected by luma-only phases.
            colors=[bytes([100])*N+bytes([u])*N+bytes([v])*N for u,v in [(30,220),(220,30),(30,220),(220,30)]]
            pts,tb=encode(root,'chroma.mkv',colors,fmt='yuv444p')
            gray=ff(['ffmpeg','-v','error','-i',str(root/'chroma.mkv'),'-map','0:v:0','-vsync','0','-vf','format=gray','-f','rawvideo','-threads','1','pipe:1'])
            gf=[gray[i:i+N] for i in range(0,len(gray),N)];check(len(gf)==len(colors) and len(set(gf))==1,'chroma-only oracle')
            cp=verify(w,'chroma.mkv',gf,pts,tb,roi=[0,0,1,1],cfg=dict(threshold=.000001,return_threshold=0))
            check(cp['global']['active_transition_count']==0,cp)
            ix=call(w,'frame_integrity',dict(path='chroma.mkv',start_ms=0,frame_count=10));check(ix['adjacent_exact_duplicates']==0,'native chroma differences must not be called duplicates')
            # Stress maximal unsmoothed alternating single-frame excursion sequence.
            many=[frame(32 if i%2==0 else 200) for i in range(360)]
            t,b=encode(root,'rapid.mkv',many)
            o=call(w,'scan_timeline',dict(path='rapid.mkv',start_ms=0,frame_count=360,roi=ROI,phases=SETTINGS))
            check(o['decoded_frames']==360 and len(o['phase_summary']['roi']['single_frame_excursion_returns'])==358,o['phase_summary']['timing'])
            check(o['phase_summary']['roi']['active_transition_count']==359,'rapid active edges lost')
            # Validate explicit opt-in settings, exact advertised closed schema.
            tools=w.request('tools/list',{})['result']['tools'];schema=next(t['inputSchema'] for t in tools if t['name']=='scan_timeline')
            check(schema['properties']['phases']['additionalProperties'] is False and 'phases' not in schema['required'],schema)
            import jsonschema
            validator=jsonschema.Draft202012Validator(schema)
            args=dict(path='cfr.mkv',start_ms=0,frame_count=16)
            check(validator.is_valid(args) and validator.is_valid(dict(args,phases=SETTINGS)),schema)
            invalid=[None,[],False,{},dict(threshold=.1),dict(return_threshold=.01),dict(threshold=0,return_threshold=0),dict(threshold=.1,return_threshold=-.1),dict(threshold=1.1,return_threshold=.1),dict(threshold='0.1',return_threshold=.01),dict(SETTINGS,extra=1),dict(threshold=.1,return_threshold=.1),dict(threshold=.1,return_threshold=.2)]
            for c in invalid:call(w,'scan_timeline',dict(args,phases=c),True)
            print(f'PASS {CHECKS} assertions: real CFR 60fps/VFR exact tick oracle, ROI/global raw luma sums & every run, plateau/single-frame returns, partial/one-frame windows, chroma-only counterexample, 360 frames/358 unsmoothed excursions, legacy parity, invalid configuration.')
        finally:w.close()
if __name__=='__main__':main()
