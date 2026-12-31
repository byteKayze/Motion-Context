#[path="../../inference/selective_inference.rs"] mod v3;
use std::{env,fs,io::{self,Write,Read},path::Path};
const W:usize=64; const H:usize=48; const N:usize=W*H; const T:usize=6;
const K:usize=6; const HID:usize=36; const D:usize=113;
const LABELS:[&str;K]=["hold","local_motion","global_translation","cut","exposure_flash","unknown"];
type Clip=Vec<u8>;
#[derive(Clone)]
struct Rng(u64);
impl Rng{fn u(&mut self)->u64{self.0=self.0.wrapping_add(0x9e3779b97f4a7c15); let mut z=self.0;z=(z^(z>>30)).wrapping_mul(0xbf58476d1ce4e5b9);z=(z^(z>>27)).wrapping_mul(0x94d049bb133111eb);z^(z>>31)} fn i(&mut self,a:i32,b:i32)->i32{a+(self.u()%((b-a+1) as u64))as i32} fn f(&mut self)->f32{(self.u()>>40)as f32/(1u32<<24)as f32}}
fn hash(x:i32,y:i32,s:u64)->f32{let mut r=Rng(s^(x as u64).wrapping_mul(0x86d8e10b99f9e38f)^(y as u64).wrapping_mul(0x517cc1b727220a95));r.f()}
fn quantile(mut v:Vec<f32>,q:f32)->f32{v.sort_by(|a,b|a.total_cmp(b));v[((v.len()-1)as f32*q).round()as usize]}
fn pair(a:&[u8],b:&[u8])->[f32;17]{
 let mut ad=0.;let mut sum=0.; let mut changed=0.;let mut pos=0f32;let mut neg=0f32;let mut ah=[0i32;16];let mut bh=ah;
 let mut sq=0.;let mut tiles=[0f32;12];let mut atiles=[0f32;12];
 for i in 0..N{let d=b[i]as f32-a[i]as f32;let v=d.abs();ad+=v;sum+=d;sq+=d*d;changed+=if v>12.{1.}else{0.};pos+=if d>12.{1.}else{0.};neg+=if d< -12.{1.}else{0.};ah[a[i]as usize/16]+=1;bh[b[i]as usize/16]+=1;let tile=(i/W/16)*4+(i%W/16);tiles[tile]+=v;atiles[tile]+=d;}
 let mean=sum/N as f32;
 let mut hist=0;for i in 0..16{hist+=(ah[i]-bh[i]).abs()}
 // Exposure-centered shift cost across identical crop for every dx/dy.
 let mut best=f32::INFINITY;let mut best_dx=0i32;let mut best_dy=0i32;let mut base=0.;
 for dy in -4i32..=4{for dx in -4i32..=4{
   let mut s=0f32;let mut ss=0f32;let mut n=0f32;
   for y in (5..H-5).step_by(2){for x in (5..W-5).step_by(2){
      let i=y*W+x;let j=((y as i32+dy) as usize)*W+(x as i32+dx)as usize;
      let d=b[j] as f32-a[i] as f32;
      s+=d;ss+=d*d;n+=1.;
   }}
   let cost=(ss/n-(s/n)*(s/n)).max(0.).sqrt();
   if dx==0&&dy==0{base=cost;}
   if cost<best-0.00001 || (cost-best).abs()<0.00001&&dx.abs()+dy.abs()<best_dx.abs()+best_dy.abs() {best=cost;best_dx=dx;best_dy=dy;}
 }}
 let tv:Vec<f32>=tiles.iter().map(|x|x/256.).collect();
 let mut am=0.;for x in atiles{am+=x.abs()/256.;}
 [
  ad/N as f32/255.,mean.abs()/255.,(sq/N as f32-mean*mean).max(0.).sqrt()/255.,
  changed/N as f32,pos.max(neg)/N as f32,(pos-neg).abs()/(pos+neg+1.),
  hist as f32/(2.*N as f32),quantile(tv.clone(),0.9)/255.,quantile(tv.clone(),0.5)/255.,
  quantile(tv.clone(),0.1)/255.,(quantile(tv.clone(),0.9)-quantile(tv,0.1))/255.,
  am/12./255.,base/255.,best/255.,(base-best).max(0.)/255.,
  (base-best).max(0.)/(base+1.),(best_dx.abs()+best_dy.abs()) as f32/8.
 ]
}
fn extract_base(c:&[u8])->Vec<f32>{
 assert_eq!(c.len(),N*T);let p:Vec<[f32;17]>=(0..T-1).map(|t|pair(&c[t*N..(t+1)*N],&c[(t+1)*N..(t+2)*N])).collect();
 let endpoints=pair(&c[..N],&c[(T-1)*N..]);let mut f=Vec::new();
 for i in 0..17{let v=p.iter().map(|x|x[i]).collect::<Vec<_>>();f.push(v.iter().sum::<f32>()/(T-1)as f32);f.push(v.iter().copied().fold(0.,f32::max));f.push(quantile(v.clone(),0.5));f.push(endpoints[i]);}
 // First/last difference versus maximum jump, and number of eventful pair boundaries.
 f.push(endpoints[0]/(p.iter().map(|x|x[0]).fold(0.,f32::max)+0.001));
 f.push(p.iter().filter(|x|x[0]>0.025).count()as f32/(T-1)as f32);
 f.push(p.iter().filter(|x|x[15]>0.25 && x[16]>0.01).count()as f32/(T-1)as f32);
 // Additional observed appearance evidence, no class/seed input.
 let mut stats=vec![];
 for frame in c.chunks_exact(N){
  let mut sum=0.;let mut sq=0.;let mut low=0.;let mut high=0.;let mut ed=0.;
  for (i,&v) in frame.iter().enumerate(){let v=v as f32;sum+=v;sq+=v*v;low+=if v<7.{1.}else{0.};high+=if v>248.{1.}else{0.};if i%W>0{ed+=(v-frame[i-1]as f32).abs();}}
  let mu=sum/N as f32;stats.push([mu/255.,(sq/N as f32-mu*mu).max(0.).sqrt()/255.,low/N as f32,high/N as f32,ed/(N-W/2)as f32/255.]);
 }
 for j in 0..5{let a=stats.iter().map(|x|x[j]).collect::<Vec<_>>();f.push(a.iter().sum::<f32>()/T as f32);f.push(a.iter().copied().fold(f32::INFINITY,f32::min));f.push(a.iter().copied().fold(0.,f32::max));f.push(a[T-1]-a[0]);}
 f
}

fn extract(c:&[u8])->Vec<f32>{
 let mut f=extract_base(c);
 let mut hist=[0usize;256];for &x in c{hist[x as usize]+=1;}
 let percentile=|p:usize|{let target=c.len()*p/100;let mut n=0;for (i,&h) in hist.iter().enumerate(){n+=h;if n>target{return i as f32;}}255.};
 let lo=percentile(5);let hi=percentile(95);let span=hi-lo;
 // A shared contrast stretch across all six frames preserves temporal exposure shifts.
 // Limit gain to 8x so sensor noise does not become arbitrary extreme motion.
 let gain=(180./span.max(1.)).min(8.);let mid=(lo+hi)/2.;
 let nc:Vec<u8>=c.iter().map(|&x|((x as f32-mid)*gain+128.).round().clamp(0.,255.)as u8).collect();
 let q=extract_base(&nc);for i in [0,1,2,3,4,5,7,8,9,10,12,13,32,35,48,49,60,61,62,70]{f.push(q[i]);}
 f.push(span/255.);f.push(mid/255.);
 debug_assert_eq!(f.len(),D);f
}
#[derive(Clone)]struct Model{mean:Vec<f32>,std:Vec<f32>,w:Vec<f32>,b:Vec<f32>,v:Vec<f32>,c:Vec<f32>}
impl Model{
 fn new(train:&[(Vec<f32>,usize)])->Self{let d=train[0].0.len();let mut mean=vec![0.;d]; for (x,_) in train{for i in 0..d{mean[i]+=x[i]/train.len()as f32;}}let mut std=vec![0.;d];for(x,_)in train{for i in 0..d{std[i]+=(x[i]-mean[i]).powi(2)/train.len()as f32;}}for x in &mut std{*x=x.sqrt().max(0.002);}
 let mut r=Rng(0xa1d0f0);let w=(0..d*HID).map(|_|(r.f()-0.5)*0.30).collect();let v=(0..HID*K).map(|_|(r.f()-0.5)*0.30).collect();Self{mean,std,w,b:vec![0.;HID],v,c:vec![0.;K]}}
 fn norm(&self,x:&[f32])->Vec<f32>{x.iter().enumerate().map(|(i,&a)|((a-self.mean[i])/self.std[i]).clamp(-8.,8.)).collect()}
 fn pass(&self,x:&[f32])->(Vec<f32>,[f32;K]){let d=x.len();let h:Vec<_>=(0..HID).map(|j|(self.b[j]+x.iter().enumerate().map(|(i,&a)|self.w[j*d+i]*a).sum::<f32>()).tanh()).collect();let mut p=[0.;K];for k in 0..K{p[k]=self.c[k]+h.iter().enumerate().map(|(j,&a)|self.v[k*HID+j]*a).sum::<f32>();}let mx=p.iter().copied().fold(f32::NEG_INFINITY,f32::max);let z=p.iter_mut().map(|x|{*x=(*x-mx).exp();*x}).sum::<f32>();for x in &mut p{*x/=z;}(h,p)}
 fn predict(&self,x:&[f32])->[f32;K]{self.pass(&self.norm(x)).1}
 fn train(&mut self,data:&[(Vec<f32>,usize)]){let data:Vec<_>=data.iter().map(|(x,y)|(self.norm(x),*y)).collect();let d=self.mean.len();let mut order:Vec<usize>=(0..data.len()).collect();let mut r=Rng(0xe5a73a8);for e in 0..60{for i in (1..order.len()).rev(){let j=(r.u() as usize)%(i+1);order.swap(i,j);}
 let lr=0.012/(1.+e as f32*0.035);
 for &idx in &order{let(x,y)=&data[idx];let(h,mut p)=self.pass(x);p[*y]-=1.;let mut dh=[0.;HID];for j in 0..HID{for k in 0..K{dh[j]+=self.v[k*HID+j]*p[k];}dh[j]*=1.-h[j]*h[j];}
 for k in 0..K{for j in 0..HID{let z=k*HID+j;self.v[z]-=lr*(p[k]*h[j]+0.0001*self.v[z]);}self.c[k]-=lr*p[k];}
 for j in 0..HID{for i in 0..d{let z=j*d+i;self.w[z]-=lr*(dh[j]*x[i]+0.0001*self.w[z]);}self.b[j]-=lr*dh[j];}
 }}}
 fn save(&self,path:&Path)->io::Result<()> {let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path)?;writeln!(f,"MOTION-OWN-TRANSFER-V4 {} {} {}",self.mean.len(),HID,K)?;for a in [&self.mean,&self.std,&self.w,&self.b,&self.v,&self.c]{for v in a{write!(f,"{:08x} ",v.to_bits())?;}writeln!(f)?;}Ok(())}
 fn load(path:&Path)->Result<Self,String>{let s=fs::metadata(path).map_err(|e|e.to_string())?;if s.len()>100000{return Err("model too large".into())}let s=fs::read_to_string(path).map_err(|e|e.to_string())?;let mut it=s.split_whitespace();if it.next()!=Some("MOTION-OWN-TRANSFER-V4")||it.next()!=Some("113")||it.next()!=Some("36")||it.next()!=Some("6"){return Err("model header".into());}let mut read=|n:usize|->Result<Vec<f32>,String>{(0..n).map(|_|{let x=it.next().ok_or("short model")?;if x.len()!=8{return Err("bad token".into())}let v=f32::from_bits(u32::from_str_radix(x,16).map_err(|_|"bad float")?);if !v.is_finite()||v.abs()>1000.{return Err("bad weight".into())}Ok(v)}).collect()};let mean=read(D)?;let std=read(D)?;let w=read(D*HID)?;let b=read(HID)?;let v=read(HID*K)?;let c=read(K)?;drop(read);if it.next().is_some()||std.iter().any(|&a|a<0.002){return Err("extra tokens or invalid scale".into())}Ok(Self{mean,std,w,b,v,c})}
}
fn argmax(p:[f32;K])->usize{(0..K).max_by(|&a,&b|p[a].total_cmp(&p[b])).unwrap()}
#[derive(Clone,Copy)]struct Gate{known:f32,unknown:f32}
fn decision(p:[f32;K],g:Gate)->usize{let j=argmax(p);if j==5||p[j]<g.known||p[5]>=g.unknown{5}else{j}}
type Matrix=[[u32;K];K];
fn matrix(p:&[([f32;K],usize,usize)],g:Gate)->Matrix {let mut m=[[0;K];K];for&(a,y,_)in p{m[y][decision(a,g)]+=1;}m}
fn div(a:f32,b:f32)->f32{if b==0.{0.}else{a/b}}
fn scores(m:&Matrix)->(f32,f32,f32,f32,f32){
 let known=(0..5).map(|i|m[i].iter().sum::<u32>()).sum::<u32>()as f32;
 let accepted=(0..5).map(|i|m[i][..5].iter().sum::<u32>()).sum::<u32>()as f32;
 let known_correct=(0..5).map(|i|m[i][i]).sum::<u32>()as f32;
 let mut f1=0.;for i in 0..K{let tp=m[i][i]as f32;let total=(m[i].iter().sum::<u32>()+(0..K).map(|j|m[j][i]).sum::<u32>())as f32;f1+=div(2.*tp,total);}
 let ur=div(m[5][5]as f32,m[5].iter().sum::<u32>()as f32);let prec=div(m[5][5]as f32,(0..K).map(|i|m[i][5]).sum::<u32>()as f32);
 (f1/K as f32,ur,div(accepted,known),div(known_correct,accepted),prec)
}
fn predict(m:&Model,d:&Data)->Vec<([f32;K],usize,usize)>{d.iter().map(|(x,y,k)|(m.predict(x),*y,*k)).collect()}
fn calibrate(dev:&[([f32;K],usize,usize)])->Gate {
 let mut chosen=Gate{known:0.,unknown:1.};let mut best=f32::NEG_INFINITY;
 // Fixed grid; select max dev macro-F1 with >=80% unknown recall and
 // >=90% known coverage preferentially. If none meets both, maximize F1 and report failure.
 for i in 0..20 {for j in 1..=20 {let g=Gate{known:i as f32*0.05,unknown:j as f32*0.05};let(f1,u,c,_,_)=scores(&matrix(dev,g));let rank=f1+if u>=0.8&&c>=0.9{2.}else{0.};if rank>best+0.000001{best=rank;chosen=g;}}}
 chosen
}
fn report(name:&str,p:&[([f32;K],usize,usize)],g:Gate){
 let m=matrix(p,g);println!("{name} n={} gate known>={:.2}, unknown<{:.2}",p.len(),g.known,g.unknown);
 for i in 0..K{println!("  {:18} {:?}",LABELS[i],m[i]);}
 let (f1,u,c,a,prec)=scores(&m);println!("  macro-F1={:.4} OOD abstention recall={:.4} known coverage={:.4} accepted known accuracy={:.4} abstain precision={:.4}",f1,u,c,a,prec);
 for kind in 0..6{let mut n=0;let mut reject=0;for&(a,y,k)in p{if y==5&&k==kind{n+=1;reject+=(decision(a,g)==5)as u32;}}println!("  OOD kind {kind}: {reject}/{n} abstained");}
 let(mut n,mut correct)=(0,0);for&(a,y,k)in p{if k==98{n+=1;correct+=(decision(a,g)==y)as u32;}}println!("  extra flat hold {correct}/{n} accepted correctly");
}
fn gate_save(path:&str,g:Gate)->Result<(),String>{let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path).map_err(|e|e.to_string())?;writeln!(f,"TRANSFER-GATE-V4 {:.2} {:.2}",g.known,g.unknown).map_err(|e|e.to_string())}
fn gate_load(path:&str)->Result<Gate,String>{if fs::metadata(path).map_err(|e|e.to_string())?.len()>100{return Err("gate too big".into());}let s=fs::read_to_string(path).map_err(|e|e.to_string())?;let mut it=s.split_whitespace();if it.next()!=Some("TRANSFER-GATE-V4"){return Err("gate header".into());}let a:f32=it.next().ok_or("gate missing")?.parse().map_err(|_|"gate parse")?;let b:f32=it.next().ok_or("gate missing")?.parse().map_err(|_|"gate parse")?;if it.next().is_some()||!(0.0..=1.0).contains(&a)||!(0.0..=1.0).contains(&b){return Err("invalid gate".into());}Ok(Gate{known:a,unknown:b})}
const WW:usize=128;const HH:usize=96;const HI:usize=WW*HH*T;
#[derive(Clone,Copy)]struct Shape{x:f32,y:f32,w:f32,h:f32,tone:f32,kind:u8}
struct Art{fam:usize,seed:u64,shapes:Vec<Shape>,bg:f32,contrast:f32,lightx:f32,lighty:f32,phase:f32}
impl Art{
 fn new(seed:u64,fam:usize,low:bool)->Self{let mut r=Rng(seed);
 let bg=if low{r.i(8,28)}else{r.i(60,186)}as f32;let contrast=if low{r.i(12,40)}else{r.i(35,100)}as f32;
 let shapes=(0..12).map(|j|Shape{x:r.i(-8,72)as f32,y:r.i(-8,56)as f32,w:r.i(3,14)as f32,h:r.i(4,17)as f32,tone:(r.f()*2.-1.)*contrast,kind:((fam+j)%5)as u8}).collect();
 Self{fam,seed,shapes,bg,contrast,lightx:r.i(5,60)as f32,lighty:r.i(4,42)as f32,phase:r.f()*6.28}
 }
 fn backdrop(&self,x:f32,y:f32)->f32{
 let dx=(x-self.lightx)/35.;let dy=(y-self.lighty)/28.;
 let radial=(1.-dx*dx-dy*dy).max(-0.4);
 let t=(x*0.17+y*0.1+self.phase).sin();let u=(y*0.31-x*0.08+self.phase).cos();
 let mosaic=hash((x/5.).floor()as i32,(y/5.).floor()as i32,self.seed)*2.-1.;
 let grain=hash((x*2.).floor()as i32,(y*2.).floor()as i32,self.seed^0xdead)*2.-1.;
 let pattern=match self.fam {
 20=>0.4*(x*0.27).sin()+0.3*u,
 21=>0.5*(y*0.25).cos()+0.2*mosaic,
 22=>0.45*t*u+0.2*(x*0.9).sin(),
 23=>0.4*mosaic+0.25*(x*0.4+y*0.43).cos(),
 24=>0.5*((x-self.lightx).abs()*0.13).cos()+0.2*u,
 25=>0.4*((x*0.29).cos()*(y*0.19).sin())+0.3*mosaic,
 26=>0.6*((x*0.1+y*0.3+self.phase).sin()*(x*0.35-y*0.1).cos()),
 _=>0.5*((x*x+y*y).sqrt()*0.24+self.phase).cos()+0.2*mosaic
 };
 let mut v=self.bg+self.contrast*(pattern*0.4+radial*0.2+grain*0.035);
 // Procedural overlapping semi-opaque layers: smooth outlines, paper shapes,
 // softly lit silhouettes, arches and faceted props. All original geometry.
 for s in &self.shapes {let a=(x-s.x)/s.w;let b=(y-s.y)/s.h;let d=match s.kind{
 0=>a.abs().max(b.abs())-1.,1=>(a*a+b*b).sqrt()-1.,2=>a.abs()+b.abs()-1.,
 3=>a.abs().max((b+0.35).abs()*0.8)-1.+0.25*(a.abs().max(b)).powi(2),
 _=>a.abs().max((b+0.2).abs())-0.7+0.2*(a+b).sin()
 };
 let alpha=(0.5-d*8.).clamp(0.,1.);if alpha>0.{let tone=self.bg+s.tone*(0.6+0.35*(a*0.5-b*0.5).clamp(-1.,1.));v=v*(1.-alpha*0.75)+tone*alpha*0.75;}}
 v
 }
}
// Original character/prop silhouette: layered geometry and smooth shaded
// edges. No semantic asset or downloaded image.
fn prop(x:f32,y:f32,cx:f32,cy:f32,size:f32,tone:f32,style:usize)->(f32,f32){
 let a=(x-cx)/size;let b=(y-cy)/size;
 let head=((a*1.1).powi(2)+((b+0.72)*1.6).powi(2)).sqrt()-0.55;
 let body=(a.abs()*1.25).max((b-0.08).abs()*0.80)-0.58;
 let limb=((a.abs()-0.50).abs()*4.1).max((b-0.06).abs()*1.5)-0.64;
 let base=if style%3==0{head.min(body).min(limb)}else if style%3==1{(a*a+b*b).sqrt()-0.91}else{a.abs().max(b.abs())-0.82};
 let alpha=(0.5-base*9.).clamp(0.,1.);
 let shade=(tone+(a-b)*7.-(if base> -0.07{8.}else{0.})).clamp(0.,255.);
 (alpha,shade)
}
fn render(seed:u64,fam:usize,label:usize,kind:usize)->Vec<u8>{
 let mut r=Rng(seed^0x4d713dc2);let low=(seed/29)%4==0;
 let scene=Art::new(seed^0x37a4,fam,low);let alt=Art::new(seed^0x852ac,fam,low);
 let dir=r.f()*6.283185;let magnitude=if seed%3==0{r.i(8,22)as f32/10.}else{r.i(24,75)as f32/10.};
 let vx=dir.cos()*magnitude;let vy=dir.sin()*magnitude;
 let cx=r.i(15,49)as f32;let cy=r.i(15,36)as f32;let sz=r.i(3,10)as f32;
 let mut tone=scene.bg+scene.contrast*if r.i(0,1)==0{0.75}else{-0.75};if low{tone=tone.max(3.)}
 let flash_start=r.i(1,3)as usize;let flash_len=r.i(1,2)as usize;let flash_sign=if low||r.i(0,1)==1{1.}else{-1.};
 let flash_amp=flash_sign*if low{r.i(10,30)as f32}else{r.i(24,78)as f32};
 let cut_t=r.i(2,4)as usize;let sensor=r.i(0,4)as f32;let mut c=vec![0u8;HI];
 for t in 0..T {
 let frac=t as f32/(T-1)as f32;let easing=if seed%2==0{frac*frac*(3.-2.*frac)}else{frac};
 let cam=label==2||(label==5&&(kind==1||kind==4||kind==5));
 let local=label==1||(label==5&&kind==5);
 let flash=(label==4||(label==5&&kind==1))&&t>=flash_start&&t<flash_start+flash_len;
 let (dx,dy)=if cam{(vx*easing,vy*easing)}else{(0.,0.)};
 let (px,py)=if local{(cx+vx*easing,cy+vy*easing)}else{(cx,cy)};
 let g=if label==3&&t>=cut_t{&alt}else{&scene};
 let zoom=if label==5&&kind==2{1.+(if seed%2==0{0.30}else{-0.27})*easing}else{1.};
 let angle=if label==5&&kind==6{0.55*easing}else{0.};let (sn,cs)=angle.sin_cos();
 let split=r.i(13,30)as f32;
 for yy in 0..HH{for xx in 0..WW{
 let x=xx as f32*0.5;let y=yy as f32*0.5;
 let qx=(x-32.)*zoom;let qy=(y-24.)*zoom;
 let wx=cs*qx-sn*qy+32.+dx;let wy=sn*qx+cs*qy+24.+dy;
 let mut v=g.backdrop(wx,wy);
 let (alpha,value)=prop(wx,wy,px,py,sz,tone,fam);v=v*(1.-alpha)+value*alpha;
 // Second layer of foreground accents, static except compound/parallax clips.
 let par=if label==5&&kind==5{easing*8.}else{0.};let (a,b)=prop(wx,wy,55.-par,39.,4.,(g.bg+g.contrast*0.4).clamp(0.,255.),fam+1);v=v*(1.-a*0.45)+b*a*0.45;
 if flash{v+=flash_amp;}
 if label==5{match kind{
 0=>v+=flash_amp*easing, // prolonged exposure ramp
 3=>if t>=2&&y>split+(t as f32-2.)*2.{v=if seed%2==0{0.}else{250.};},
 4=>v=if seed%2==0{v*0.018}else{255.-(255.-v)*0.018}, // insufficient signal
 _=>{}
 }}
 v+=(r.f()-0.5)*sensor+(hash(t as i32,0,seed^0x497)-0.5)*1.3;
 c[t*WW*HH+yy*WW+xx]=v.round().clamp(0.,255.)as u8;
 }}
 }c
}
fn flat(seed:u64)->Vec<u8>{
 let mut r=Rng(seed);let base=if seed%4==0{r.i(9,24)}else{r.i(35,223)}as f32;let mut out=vec![0;HI];let noise=r.i(0,5)as f32;let slope=r.i(-3,3)as f32/128.;
 for t in 0..T{for y in 0..HH{for x in 0..WW{out[t*WW*HH+y*WW+x]=(base+(x+2*y)as f32*slope+(r.f()-0.5)*noise).round().clamp(0.,255.)as u8;}}}out
}
#[derive(Clone,Copy)]struct Spec{seed:u64,fam:usize,label:usize,kind:usize}
type Data=Vec<(Vec<f32>,usize,usize)>;
fn specs(split:&str)->Vec<Spec>{let(a,b,n,offset,flat)=match split{"train"=>(20,24,36,5_100_000,80),"dev"=>(24,26,30,6_100_000,40),"test"=>(26,28,40,7_100_000,48),_=>unreachable!()};
 let mut all=vec![];for fam in a..b{for i in 0..n{for c in 0..5{all.push(Spec{seed:offset+fam as u64*10_000+i as u64*29,fam,label:c,kind:99});}
 for u in 0..2{let kind=(i*2+u)%6;all.push(Spec{seed:offset+300_000+fam as u64*10_000+i as u64*29+u as u64,fam,label:5,kind});}
 }}
 for i in 0..flat{all.push(Spec{seed:offset+700_000+i,fam:a,label:0,kind:98});}all
}
fn read_gray(path:&str,s:&[Spec])->Result<Vec<Vec<u8>>,String>{let mut f=fs::File::open(path).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=(s.len()*T*N)as u64{return Err(format!("wrong gray size for {path}"));}let mut rows=vec![];for _ in s{let mut c=vec![0;T*N];f.read_exact(&mut c).map_err(|e|e.to_string())?;rows.push(c);}let mut tail=[0];if f.read(&mut tail).map_err(|e|e.to_string())?!=0{return Err("extra bytes".into());}Ok(rows)}
fn features(rows:&[Vec<u8>],s:&[Spec])->Data{rows.iter().zip(s).map(|(c,a)|(extract(c),a.label,a.kind)).collect()}
fn v3_pred(rows:&[Vec<u8>],s:&[Spec])->Vec<([f32;K],usize,usize)>{rows.iter().zip(s).map(|(c,a)|{let q=v3::predict_gray6(c).expect("frozen v3");let mut p=q.scores;if q.abstained{p=[0.,0.,0.,0.,0.,1.];} (p,a.label,a.kind)}).collect()}
fn report_dark(name:&str,p:&[([f32;K],usize,usize)],s:&[Spec],g:Gate){let d:Vec<_>=p.iter().zip(s).filter(|(_,a)|a.label<5&&a.kind==99&&(a.seed/29)%4==0).map(|(a,_)|*a).collect();let accept=d.iter().filter(|(p,_,_)|decision(*p,g)!=5).count();let correct=d.iter().filter(|(p,y,_)|decision(*p,g)==*y).count();println!("{name} low-light known: accepted {accept}/{} correct {correct}/{}",d.len(),d.len());}
fn run()->Result<(),String>{let a:Vec<_>=env::args().skip(1).collect();match a.first().map(String::as_str){
 Some("make-hi") if a.len()==3 && ["train","dev","test"].contains(&a[1].as_str())=>{
 let mut f=fs::OpenOptions::new().create_new(true).write(true).open(&a[2]).map_err(|e|e.to_string())?;for s in specs(&a[1]){let c=if s.kind==98{flat(s.seed)}else{render(s.seed,s.fam,s.label,s.kind)};f.write_all(&c).map_err(|e|e.to_string())?;}
 }
 Some("train") if a.len()==11=>{
 let train=specs("train");let mut d=Vec::new();for path in &a[1..5]{d.extend(features(&read_gray(path,&train)?,&train));}
 let xy:Vec<_>=d.iter().map(|(x,y,_)|(x.clone(),*y)).collect();println!("fit four views train only n={} features={D} parameters={}",xy.len(),D*HID+HID+HID*K+K);
 let mut m=Model::new(&xy);m.train(&xy);m.save(Path::new(&a[9])).map_err(|e|e.to_string())?;
 let dev=specs("dev");let mut v=Vec::new();for path in &a[5..9]{v.extend(features(&read_gray(path,&dev)?,&dev));}
 let p=predict(&m,&v);let g=calibrate(&p);gate_save(&a[10],g)?;report("dev/argmax",&p,Gate{known:0.,unknown:1.});report("dev/calibrated",&p,g);
 }
 Some("evaluate") if a.len()==7=>{let m=Model::load(Path::new(&a[1]))?;let g=gate_load(&a[2])?;let t=specs("test");
 for(j,path)in a[3..7].iter().enumerate(){let rows=read_gray(path,&t)?;let p=predict(&m,&features(&rows,&t));let version=["raw_area","CRF18","CRF30","CRF40"][j];report(&format!("v4/{version}"),&p,g);report_dark(&format!("v4/{version}"),&p,&t,g);let old=v3_pred(&rows,&t);let og=Gate{known:0.,unknown:1.};report(&format!("v3/{version}"),&old,og);report_dark(&format!("v3/{version}"),&old,&t,og);}
 }
 Some("infer-raw") if a.len()==4=>{let m=Model::load(Path::new(&a[1]))?;let g=gate_load(&a[2])?;let mut f=fs::File::open(&a[3]).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=(T*N)as u64{return Err("wrong gray size".into());}let mut c=vec![0;T*N];f.read_exact(&mut c).map_err(|e|e.to_string())?;let mut tail=[0];if f.read(&mut tail).map_err(|e|e.to_string())?!=0{return Err("extra bytes".into());}let p=m.predict(&extract(&c));let j=decision(p,g);println!("{{\"trust\":\"untrusted_model_hypothesis\",\"label\":\"{}\",\"abstained\":{},\"review_required\":true,\"max_softmax_uncalibrated\":{:.6},\"scores\":[{:.6},{:.6},{:.6},{:.6},{:.6},{:.6}]}}",LABELS[j],j==5,p[argmax(p)],p[0],p[1],p[2],p[3],p[4],p[5]);}
 _=>return Err("make-hi train|dev|test NEW_GRAY | train TRAIN_RAW TRAIN_18 TRAIN_30 TRAIN_40 DEV_RAW DEV_18 DEV_30 DEV_40 NEW_MODEL NEW_GATE | evaluate MODEL GATE TEST_RAW TEST_18 TEST_30 TEST_40 | infer-raw MODEL GATE CLIP_GRAY".into())
 }Ok(())}
fn main(){if let Err(e)=run(){eprintln!("{e}");std::process::exit(2);}}
#[cfg(test)]mod tests{use super::*;
 #[test]fn dimensions(){let a=vec![10;T*N];let f=extract(&a);assert_eq!(f.len(),D);assert!(f.iter().all(|v|v.is_finite()));}
 #[test]fn disjoint_specs(){let a=specs("train");let b=specs("dev");let c=specs("test");for x in &a{assert!(!b.iter().chain(&c).any(|y|y.seed==x.seed||y.fam==x.fam));}for x in &b{assert!(!c.iter().any(|y|y.seed==x.seed||y.fam==x.fam));}}
 #[test]fn finite_scene(){let c=render(700193,26,1,99);assert_eq!(c.len(),HI);assert_ne!(&c[..WW*HH],&c[WW*HH..2*WW*HH]);}
 #[test]fn model_training_changes(){let train=vec![(vec![0.;D],0),(vec![1.;D],5)];let mut m=Model::new(&train);let w=m.w.clone();m.train(&train);assert_ne!(w,m.w);}
}
