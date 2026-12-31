#!/usr/bin/env python3
"""Independent real MCP QA: generated pixel-exact grayscale fixtures and diagnostic PCM (no reference media)."""
import argparse, hashlib, json, math, sys, tempfile, subprocess
from pathlib import Path
from PIL import Image
import numpy as np
PROJECT=Path(__file__).resolve().parents[1]/'project'
sys.path.insert(0,str(PROJECT/'tests'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_smoke import Wire

def run(args,**kw):
    return subprocess.check_output(args,stderr=subprocess.PIPE,**kw)

def call(w,name,args,error=False):
    reply=w.request('tools/call',{'name':name,'arguments':args})
    r=reply.get('result')
    assert r is not None,reply
    assert bool(r.get('isError'))==error,(name,args,r)
    return json.loads(r['content'][0]['text']) if not error else r['content'][0]['text']

def source(root,n,r):
    expected=np.zeros((14,n,n),dtype=np.uint8)
    expected[:]=16 # dark field, no entire-frame near-white
    q=n//4;s=n-q
    expected[:,q:s,q:s]=64
    expected[2:5,q:s,q:s]=255 # wash of THREE real frames
    expected[7,q:s,q:s]=255 # one-frame flash
    expected[9:11,q:s,q:s]=0 # two-frame near-black
    # One native pixel changed in otherwise identical final frames; exact hashes must differ.
    expected[12,q+3,q+3]=65;expected[13]=expected[12]
    name=f'roi-{n}-{r}.mkv'; p=root/name
    run(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt','gray','-s',f'{n}x{n}','-r',str(r),'-i','pipe:0','-c:v','ffv1','-pix_fmt','gray','-color_range','pc','-threads','1',str(p)],input=expected.tobytes())
    data=json.loads(run(['ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_streams','-show_entries','stream=time_base,pix_fmt:frame=best_effort_timestamp,best_effort_timestamp_time','-of','json',str(p)]))
    tb=list(map(int,data['streams'][0]['time_base'].split('/')));pts=[int(x['best_effort_timestamp']) for x in data['frames']]
    assert len(pts)==len(expected) and all(abs(t*tb[0]/tb[1]-i/r)<=.00051 for i,t in enumerate(pts)),(pts,tb)
    assert expected.tobytes()==run(['ffmpeg','-v','error','-i',str(p),'-map','0:v:0','-an','-f','rawvideo','-pix_fmt','gray','-threads','1','pipe:1'])
    return name,expected,tb,pts

def scan_test(w,name,a,tb,pts):
    base=dict(path=name,start_ms=0,frame_count=50)
    roi=[.25,.25,.75,.75];n=a.shape[-1]
    out=call(w,'scan_timeline',dict(base,roi=roi))
    assert out['decoded_frames']==len(a) and not out['frame_rate_resampled']
    assert out['roi_sampling_pixels']==[40,40,120,120]
    assert out['roi_normalized']==roi
    assert [f['source_pts_ticks'] for f in out['frames']]==pts
    assert all(f['source_time_base']==tb for f in out['frames'])
    runs=[(r['kind'],r['first_index'],r['last_index'],r['frame_count']) for r in out['exposure_candidates']]
    assert runs==[('near_white_roi',2,4,3),('near_white_roi',7,7,1),('near_black_roi',9,10,2)],runs
    q=n//4;s=n-q
    # Known pixel levels: border=16, ROI=64/255/0, exact interior ground-truth.
    # Bilinear downscale boundary may smear <= 1px where n=320; check tolerance <.03.
    for i,f in enumerate(out['frames']):
        expect=a[i,q:s,q:s].mean()/255
        assert abs(f['roi_mean_luma']-expect)<.03,(i,f,expect)
        if i:
            d=np.abs(a[i].astype(np.int16)-a[i-1].astype(np.int16))
            assert abs(f['global_luma_delta']-d.mean()/255)<.01,(i,f)
            assert abs(f['roi_luma_delta']-d[q:s,q:s].mean()/255)<.03,(i,f)
        else:
            assert f['global_luma_delta'] is None and f['roi_luma_delta'] is None
    # Global ROI cannot mistake the localized wash for a whole-frame white flash.
    whole=call(w,'scan_timeline',base)
    assert whole['exposure_candidates']==[],whole['exposure_candidates']
    # Select a 2-frame window inside original 3-frame exposure; both edge flags.
    ms=math.ceil(pts[2]*tb[0]*1000/tb[1])
    inner=call(w,'scan_timeline',dict(base,start_ms=ms,frame_count=2,roi=roi))
    rr=inner['exposure_candidates'][0]
    assert rr['frame_count']==2 and rr['extends_to_window_start'] and rr['extends_to_window_end'],rr
    assert inner['frames'][0]['source_pts_ticks']==pts[2]
    # Tiny ROI is rounded outward; malformed/reversed/out-of-bounds denied.
    tiny=call(w,'scan_timeline',dict(base,frame_count=1,roi=[.25,.25,.250001,.250001]))
    assert tiny['roi_sampling_pixels']==[40,40,41,41]
    for bad in ([.75,.25,.25,.75],[0,0,1.1,1],[0,0,1],[.5,.5,.5,1]):
        call(w,'scan_timeline',dict(base,roi=bad),True)
    print(f'PASS {name}: independent per-pixel exposure truth, 14 PTS, ROI bounds, per-frame deltas, 3/1/2 frame exposure runs, partial window edges.')

def integrity_test(w,name,a,tb,pts):
    o=call(w,'frame_integrity',dict(path=name,start_ms=0,frame_count=40))
    assert o['decoded_frames']==len(a) and o['short_window'] and not o['fps_resampling']
    assert o['source_time_base']==tb and o['source_pixel_format']=='gray'
    assert [f['source_pts_ticks'] for f in o['frames']]==pts
    expected_hashes=[hashlib.sha256(f.tobytes()).hexdigest() for f in a]
    assert [f['sha256'] for f in o['frames']]==expected_hashes
    e=[None]+[x==y for x,y in zip(expected_hashes,expected_hashes[1:])]
    assert [f['same_as_previous'] for f in o['frames']]==e
    assert o['adjacent_exact_duplicates']==e.count(True)
    assert all(f['rawvideo_byte_count']==a.shape[1]*a.shape[2] for f in o['frames'])
    assert o['frames'][11]['sha256']!=o['frames'][12]['sha256']
    ms=math.ceil(pts[12]*tb[0]*1000/tb[1])
    part=call(w,'frame_integrity',dict(path=name,start_ms=ms,frame_count=5))
    assert [f['source_pts_ticks'] for f in part['frames']]==pts[12:]
    assert part['short_window'] and part['frames'][0]['same_as_previous'] is None and part['adjacent_exact_duplicates']==1
    print(f'PASS {name}: 14 independently generated SHA-256 + native bytes + PTS; {e.count(True)} exact adjacent duplicates, one-pixel difference detected, EOF partial window.')

def export_test(w,root,name,a,tb,pts):
    selection=[0,2,4,7,9,10,11,12]
    times=[math.ceil(pts[i]*tb[0]*1000/tb[1]) for i in selection]
    outdir=name.replace('.mkv','-export')
    base=dict(path=name,times_ms=times,output_dir=outdir,max_size=1920)
    out=call(w,'export_vision_frames',base)
    assert out['frame_count']==len(selection)
    manifest=json.loads((root/out['manifest']).read_text());proof=json.loads((root/out['provenance']).read_text())
    assert manifest['schema']==1 and [manifest['time_base_num'],manifest['time_base_den']]==tb
    assert [p['pts'] for p in manifest['frames']]==[pts[i] for i in selection]
    assert proof['source_sha256']==hashlib.sha256((root/name).read_bytes()).hexdigest()
    for i,m,g in zip(selection,manifest['frames'],proof['frames']):
        png=root/m['png']
        assert hashlib.sha256(png.read_bytes()).hexdigest()==g['sha256']
        actual=np.array(Image.open(png).convert('RGB'))
        assert actual.shape==(a.shape[1],a.shape[2],3)
        assert np.array_equal(actual,np.repeat(a[i,:,:,None],3,axis=2)),(i,actual.min(),actual.max())
    call(w,'export_vision_frames',base,True)
    # Different millisecond requests resolving to same decoded frame are refused; no folder created.
    bad=dict(base,output_dir='bad-'+outdir,times_ms=[1,2])
    call(w,'export_vision_frames',bad,True)
    assert not (root/bad['output_dir']).exists()
    print(f'PASS {name}: 8 full-detail PNGs exact pixel oracle, PTS and provenance SHA; duplicate PTS/overwrite fail.')

def audio_fixture(root):
    # Diagnostic nonmusical 12 kHz sine, intersample peaks deliberately larger than sampled peaks.
    # PCM stereo antiphase verifies no downmix cancellation.
    name='diagnostic.mkv'
    seconds=2.5
    n=int(48000*seconds)
    t=np.arange(n,dtype=np.float64)/48000
    tone=(.90*np.sin(2*np.pi*12000*t+np.pi/4)).astype('<f4')
    stereo=np.stack((tone,-tone),axis=1).astype('<f4')
    path=root/'diagnostic.raw';path.write_bytes(stereo.tobytes())
    run(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','color=c=black:s=64x64:r=10:d=4','-itsoffset','0.500','-f','f32le','-ar','48000','-ac','2','-i',str(path),'-map','0:v:0','-map','1:a:0','-c:v','ffv1','-c:a','pcm_f32le','-threads','1',str(root/name)])
    return name,tone

def audio_test(w,root,noaudio):
    name,tone=audio_fixture(root)
    def f(start,dur):
        return call(w,'audio_loudness',dict(path=name,start_ms=start,duration_ms=dur))
    v=f(0,4000)
    assert v['decoded_samples_per_channel']==120000 and v['source_channel_count']==2 and v['source_sample_rate_hz']==48000
    assert v['audio_start_minus_video_start_ms']==500
    expected_db=20*math.log10(np.max(np.abs(tone)))
    assert abs(v['sample_peak_dbfs']-expected_db)<.11,(v,expected_db)
    assert v['true_peak_dbtp']>v['sample_peak_dbfs']+1.5,v
    assert -30<v['integrated_lufs']<5,v # broad gate; do not claim independent BS.1770 reference measurement
    no=f(0,400)
    assert no['audio_present'] and no['decoded_samples_per_channel']==0 and no['analysis_status']=='no_decoded_audio_in_window',no
    for key in ['sample_peak_dbfs','true_peak_dbtp','integrated_lufs','loudness_range_lu']:
        assert no[key] is None
    short=f(600,200)
    assert short['decoded_samples_per_channel']==9600 and short['integrated_lufs'] is None
    partial=f(2500,1000)
    # Independent byte-count oracle, not parser of ebur128/astats text. MKV 1ms timestamp
    # quantization can legitimately shift a decoded boundary by <= 48 samples at 48 kHz.
    actual_bytes=run(['ffmpeg','-v','error','-ss','2.500','-t','1.000','-i',str(root/name),'-map','0:a:0','-af','atrim=start=0:end=1.000','-c:a','pcm_f32le','-f','f32le','-'])
    assert len(actual_bytes)%8==0
    decoded_oracle=len(actual_bytes)//8
    assert partial['decoded_samples_per_channel']==decoded_oracle and abs(decoded_oracle-24000)<=48,(partial,decoded_oracle)
    print(f'MKV partial audio actual raw byte-count oracle: {decoded_oracle} samples/channel; nominal 24000 due to 1ms packet timestamps.')
    none=call(w,'audio_loudness',dict(path=noaudio,start_ms=0,duration_ms=200))
    assert not none['audio_present'] and none['integrated_lufs'] is None
    print(f'PASS audio_loudness real MCP: analytical diagnostic sample peak {expected_db:.4f}dBFS vs measured {v["sample_peak_dbfs"]}; true peak {v["true_peak_dbtp"]}, LUFS {v["integrated_lufs"]}; antiphase, exact 500ms audio offset/sample counts; empty/short/no audio safe.')

def main():
    p=argparse.ArgumentParser();p.add_argument('binary',type=Path);p.add_argument('--era',choices=['legacy','inline'],default='legacy');a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='mc-advanced-mcp-') as d:
        root=Path(d);wire=Wire(a.binary.resolve(),root,a.era);wire.initialize()
        try:
            t=wire.request('tools/list',{})['result']['tools']
            assert {x['name'] for x in t}>={'scan_timeline','frame_integrity','export_vision_frames','audio_loudness'}
            print(f'Actual tools/list: {len(t)}')
            for n,r in [(160,24),(320,60)]:
                name,expected,tb,pts=source(root,n,r)
                scan_test(wire,name,expected,tb,pts)
                integrity_test(wire,name,expected,tb,pts)
                export_test(wire,root,name,expected,tb,pts)
                if n==160: silent=name
            audio_test(wire,root,silent)
        finally:wire.close()
if __name__=='__main__':main()
