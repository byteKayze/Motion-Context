#!/usr/bin/env python3
"""Optional manual 2D landmark measurement on a Motion Context review receipt.
No object detector, physical-contact inference, or artistic acceptance.
"""
import argparse, hashlib, json, math, re, struct, sys
from fractions import Fraction
from pathlib import Path
MAX_JSON=4*1024*1024
STATES={'visible','occluded','lost','not_applicable'}
ID=re.compile(r'[A-Za-z0-9_-]{1,48}\Z')
def req(ok,msg):
    if not ok: raise ValueError(msg)
def keys(o,k):
    req(isinstance(o,dict) and set(o)==set(k),'invalid closed schema')
def ident(s):
    req(isinstance(s,str) and ID.fullmatch(s) is not None,'invalid identifier');return s
def num(x,lo,hi):
    req(type(x) in (float,int) and math.isfinite(x) and lo<=x<=hi,'number out of bounds');return float(x)
def load(p):
    req(p.is_file() and not p.is_symlink() and p.stat().st_size<=MAX_JSON,'expected local JSON <=4 MiB')
    def pairs(xs):
        d={}
        for k,v in xs: req(k not in d,'duplicate JSON key');d[k]=v
        return d
    return json.loads(p.read_text(encoding='utf-8'),object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
def file(root,name,cap):
    req(isinstance(name,str) and Path(name).name==name and name not in ('.','..'),'expected simple receipt filename')
    p=root/name;req(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=cap,'receipt artifact missing, linked, or oversized');return p
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def png_size(p):
    with p.open('rb') as f:b=f.read(24)
    req(len(b)==24 and b[:8]==b'\x89PNG\r\n\x1a\n' and b[12:16]==b'IHDR','not a PNG header');return list(struct.unpack('>II',b[16:24]))
def read_receipt(root):
    rp=file(root,'receipt.json',MAX_JSON);r=load(rp)
    req(isinstance(r,dict) and type(r.get('schema')) is int and r['schema']==1 and r.get('technical_status')=='pass','need successful review-gate collect receipt')
    p=r['plan'];w,h,fps,n=(p[k] for k in ('width','height','fps','frames'))
    req(all(type(v) is int for v in (w,h,fps,n)) and 16<=w<=1920 and 16<=h<=1920 and 1<=fps<=120 and 1<=n<=600 and w*h*n<=500_000_000 and n/fps<=30,'unsupported review geometry')
    req(sha(file(root,r['source'],128*1024*1024))==r['source_sha256'],'source bytes changed')
    ck=r.get('checks');req(isinstance(ck,list) and all(isinstance(z,dict) and z.get('pass') is True for z in ck),'technical checks not all passed')
    checks={z['id'] for z in ck};req(len(checks)==len(ck) and {'file_identity','dimensions','fps','display_geometry','native_pts','native_full_decode','unchanged'}<=checks,'missing native-geometry/PTS checks')
    aa=r['anchors'];pa=p['anchors'];req(isinstance(aa,list) and isinstance(pa,list) and 1<=len(aa)==len(pa)<=8,'invalid anchor count')
    planned={ident(a['id']):a for a in pa};req(len(planned)==len(pa),'duplicate planned anchor');byid={}
    for a in aa:
        i=ident(a['id']);req(i not in byid and i in planned,'duplicate or unplanned anchor')
        f=a['frame'];pf=planned[i]['frame'];pts=a.get('source_pts')
        # The pinned collector emits str(actual) after actual == Fraction(frame,fps).
        # Compare the bounded canonical string before parsing any untrusted PTS.
        req(type(f) is int and type(pf) is int and 0<=f<n and f==pf and type(pts) is str and pts==str(Fraction(f,fps)),'anchor PTS/ordinal mismatch')
        req({'anchor:'+i,'anchor_aspect:'+i}<=checks,'missing anchor checks');im=a['image'];path=file(root,im['file'],32*1024*1024)
        req(sha(path)==im['sha256'] and png_size(path)==[w,h] and [im['width'],im['height']]==[w,h],'changed or non-native anchor PNG; no rescaled coordinates')
        byid[i]={'id':i,'frame':f,'source_pts':a['source_pts'],'png_sha256':im['sha256']}
    req(set(byid)==set(planned),'missing anchor');return sha(rp),r['source_sha256'],w,h,byid
def point(raw,w,h):
    req(isinstance(raw,dict) and raw.get('state') in STATES,'invalid landmark state')
    if raw['state']!='visible':keys(raw,{'state'});return None
    keys(raw,{'state','xy','radius_px'});xy=raw['xy'];req(isinstance(xy,list) and len(xy)==2,'xy must contain x,y')
    return complex(num(xy[0],0,w-1),num(xy[1],0,h-1)),num(raw['radius_px'],0.5,64)
def interval(value,error,limit):
    lo=max(0.,value-error);hi=value+error
    return {'distance':value,'lower':lo,'upper':hi,'tolerance':limit,'status':'within_declared_tolerance' if hi<=limit else 'outside_declared_tolerance' if lo>limit else 'indeterminate'}
def registered(p,o,q):
    pos,ep=p;origin,eo=o;ref,eq=q;d=ref-origin;h=pos-origin;L=abs(d);ed=eq+eo;eh=ep+eo
    if L<16 or L<=ed:return None
    # |h_true/d_true-h/d| <= eh/(L-ed) + |h|*ed/(L*(L-ed))
    return h/d,eh/(L-ed)+abs(h)*ed/(L*(L-ed)),L
def analyze(root,ann):
    rh,sh,w,h,anchors=read_receipt(root);a=load(ann)
    keys(a,{'schema','receipt_sha256','source_sha256','author_note','landmarks','frames','queries'})
    req(type(a['schema']) is int and a['schema']==1 and a['receipt_sha256']==rh and a['source_sha256']==sh,'annotations not bound to exact receipt/source')
    req(isinstance(a['author_note'],str) and 1<=len(a['author_note'])<=1024,'manual provenance note required')
    names=a['landmarks'];req(isinstance(names,dict) and 2<=len(names)<=16,'need 2–16 landmark definitions')
    for k,note in names.items():ident(k);req(isinstance(note,str) and 1<=len(note)<=256,'landmark description required')
    frames={};req(isinstance(a['frames'],list) and 1<=len(a['frames'])==len(anchors),'annotate every declared anchor including missing states')
    for f in a['frames']:
        keys(f,{'anchor','shot','landmarks'});i=ident(f['anchor']);req(i in anchors and i not in frames,'invalid or duplicate frame annotation');ident(f['shot'])
        req(isinstance(f['landmarks'],dict) and set(f['landmarks'])==set(names),'every landmark needs explicit state')
        frames[i]={'shot':f['shot'],'marks':{k:point(v,w,h) for k,v in f['landmarks'].items()},'states':{k:v['state'] for k,v in f['landmarks'].items()}}
    req(set(frames)==set(anchors),'missing frame annotation')
    order=sorted(frames,key=lambda i:anchors[i]['frame']);req(len({anchors[i]['frame'] for i in order})==len(order),'ambiguous repeated frame ordinals')
    queries=a['queries'];req(isinstance(queries,list) and 1<=len(queries)<=128,'bounded queries required');ids=set();results=[]
    for q in queries:
        req(isinstance(q,dict),'query object required');kind=q.get('kind');qid=ident(q.get('id'));req(qid not in ids,'duplicate query');ids.add(qid)
        if kind=='gap':
            keys(q,{'kind','id','anchor','a','b','max_px'});i=q['anchor'];x=q['a'];y=q['b'];limit=num(q['max_px'],0,128)
            req(i in frames and x in names and y in names and x!=y,'invalid gap points/anchor')
            marks=frames[i]['marks'];r={'id':qid,'kind':kind,'anchors':[anchors[i]],'landmarks':[x,y],'unit':'native_screen_px','tolerance':limit}
            if marks[x] is None or marks[y] is None:r.update(status='unobserved',reason='landmark not visible',states=[frames[i]['states'][x],frames[i]['states'][y]])
            else:r.update(interval(abs(marks[x][0]-marks[y][0]),marks[x][1]+marks[y][1],limit))
        elif kind=='registered_shift':
            keys(q,{'kind','id','from','to','target','origin','axis','max_relative'});start=q['from'];end=q['to'];k=[q['target'],q['origin'],q['axis']];limit=num(q['max_relative'],0,10)
            req(start in frames and end in frames and order.index(start)<order.index(end) and len(set(k))==3 and all(i in names for i in k),'invalid registered shift points/anchors')
            span=order[order.index(start):order.index(end)+1];r={'id':qid,'kind':kind,'anchors':[anchors[start],anchors[end]],'landmarks':k,'unit':'reference_axis_length','tolerance':limit,'elapsed_s':str(Fraction(anchors[end]['source_pts'])-Fraction(anchors[start]['source_pts']))}
            if len({frames[i]['shot'] for i in span})!=1:r.update(status='not_comparable',reason='declared hard cut / shot change')
            elif any(frames[i]['marks'][p] is None for i in span for p in k):r.update(status='unobserved',reason='landmark lost/occluded/not applicable at a declared anchor')
            else:
                left=registered(*(frames[start]['marks'][p] for p in k));right=registered(*(frames[end]['marks'][p] for p in k))
                if left is None or right is None:r.update(status='not_comparable',reason='reference axis too short or uncertain')
                else:r.update(interval(abs(right[0]-left[0]),right[1]+left[1],limit),registered_from=[left[0].real,left[0].imag],registered_to=[right[0].real,right[0].imag],reference_length_px=[left[2],right[2]])
        else:raise ValueError('unknown query kind')
        results.append(r)
    return {'schema':1,'scope':'manual 2D landmarks only; diagnostic measurements, not semantic/physical/creative acceptance','source_sha256':sh,'receipt_sha256':rh,'annotations_sha256':sha(ann),'native_dimensions':[w,h],'author_note':a['author_note'],'results':results,'limitations':['uncertainty bounds assume annotator radius covers true mark; not calibrated probability','visible point gap is not closest-object distance or 3D contact','registered shift assumes shared in-plane similarity reference; no 3D/camera tracking','only declared anchors observed; cannot exclude between-anchor cut, loss, contact or motion','no prediction/tracking/automatic quality verdict']}
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--dir',required=True,type=Path);ap.add_argument('--annotations',required=True,type=Path);ap.add_argument('--out',required=True,type=Path);a=ap.parse_args()
    try:
        r=analyze(a.dir.resolve(),a.annotations)
        with a.out.open('x',encoding='utf-8') as f:json.dump(r,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
        print(json.dumps({'measurements':len(r['results']),'statuses':{s:sum(q['status']==s for q in r['results']) for s in sorted({q['status'] for q in r['results']})}},ensure_ascii=False));return 0
    except (ValueError,TypeError,KeyError,OSError,OverflowError,ZeroDivisionError) as err:print('landmark evidence rejected:',err,file=sys.stderr);return 2
if __name__=='__main__':sys.exit(main())
