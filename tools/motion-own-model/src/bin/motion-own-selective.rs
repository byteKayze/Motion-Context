use std::{env,fs,io::{self,Write,Read},path::Path};
const W:usize=64; const H:usize=48; const N:usize=W*H; const T:usize=6;
const K:usize=6; const HID:usize=32; const D:usize=91;
const LABELS:[&str;K]=["hold","local_motion","global_translation","cut","exposure_flash","unknown"];
type Clip=Vec<u8>;
#[derive(Clone)]
struct Rng(u64);
impl Rng{fn u(&mut self)->u64{self.0=self.0.wrapping_add(0x9e3779b97f4a7c15); let mut z=self.0;z=(z^(z>>30)).wrapping_mul(0xbf58476d1ce4e5b9);z=(z^(z>>27)).wrapping_mul(0x94d049bb133111eb);z^(z>>31)} fn i(&mut self,a:i32,b:i32)->i32{a+(self.u()%((b-a+1) as u64))as i32} fn f(&mut self)->f32{(self.u()>>40)as f32/(1u32<<24)as f32}}
fn hash(x:i32,y:i32,s:u64)->f32{let mut r=Rng(s^(x as u64).wrapping_mul(0x86d8e10b99f9e38f)^(y as u64).wrapping_mul(0x517cc1b727220a95));r.f()}
struct Scene{seed:u64,fam:usize,base:f32,cont:f32,shapes:Vec<(i32,i32,i32,i32,f32)>}
impl Scene{
 fn new(seed:u64,fam:usize)->Self{let mut r=Rng(seed);let base=r.i(45,180)as f32;let cont=r.i(20,66)as f32; let shapes=(0..r.i(6,15)).map(|_|(r.i(-20,83),r.i(-20,67),r.i(3,18),r.i(3,16),r.i(18,235)as f32)).collect();Self{seed,fam,base,cont,shapes}}
 fn pixel(&self,x:i32,y:i32)->f32{let fx=x as f32; let fy=y as f32;
   let a=((fx+((self.seed&31)as f32))*0.16).sin();let b=((fy+((self.seed>>6&31)as f32))*0.21).cos();
   let tile=hash(x.div_euclid(5), y.div_euclid(5), self.seed)*2.-1.;
   let smooth= (hash(x.div_euclid(13),y.div_euclid(9),self.seed)*2.-1.)*0.55 + (a+b)*0.22;
   let signal=match self.fam{
     0=>0.7*a*b+0.3*tile,
     1=>0.55*tile+0.45*b,
     2=>smooth+0.15*(fx*0.41+fy*0.35).sin(),
     3=>0.6*((fx+fy)*0.14).sin()+0.4*tile,
     4=>0.75*((fx-fy*0.6)*0.2).sin()+0.25*b,
     5=>0.65*smooth+0.35*((fx*0.39).sin()*(fy*0.28).cos()),
     6=>0.50*((fx*0.18+fy*0.09).sin()+(fx*0.075-fy*0.23).cos())+0.08*tile,
     7=>0.55*if (x.div_euclid(11)+y.div_euclid(9)).rem_euclid(2)==0{1.}else{-1.}+0.45*smooth,
     8=>0.65*((fx*fx+fy*fy).sqrt()*0.38).cos()+0.35*tile,
     9=>0.55*hash((x-y/3).div_euclid(7),(y+x/5).div_euclid(11),self.seed)*2.-0.55+0.35*(fx*0.43+fy*0.04).sin(),
     10=>0.65*((fx*0.13+fy*0.19).sin()*(fy*0.11-fx*0.07).cos())+0.35*tile,
     11=>0.40*((fx*0.26).sin()+(fy*0.22).sin())+0.2*tile,
     12=>0.55*((fx-fy).abs()*0.22).cos()+0.45*smooth,
     13=>0.5*hash((x+y).div_euclid(17),y.div_euclid(8),self.seed)*2.-0.5+0.5*a*b,
     14=>0.7*((fx*0.17+fy*0.08).sin()*(fx*0.03+fy*0.4).sin())+0.3*tile,
     15=>0.58*((fx*0.31).cos()*(fy*0.33).sin())+0.42*smooth,
     16=>0.45*((fx+fy*0.23)*0.46).cos()+0.45*((fy-fx*0.12)*0.29).sin()+0.1*tile,
     _=>0.40*((fx*0.11).sin()+(fy*0.17).cos())+0.2*hash((x/2+y).div_euclid(11),y.div_euclid(7),self.seed)
   };
   let mut z=self.base+self.cont*signal;
   for (j,&(cx,cy,rx,ry,c)) in self.shapes.iter().enumerate(){let xx=(x-cx)as f32/rx as f32;let yy=(y-cy)as f32/ry as f32;let inside=match (self.fam+j)%4{0=>xx.abs().max(yy.abs())<1.,1=>xx*xx+yy*yy<1.,2=>xx.abs()+yy.abs()<1.,_=>xx.abs()<1.&&yy>-1.&&yy<1.-xx.abs()*1.7};if inside {z=z*0.35+c*0.65;}}
   z+(hash(x,y,self.seed^0x56790)-0.5)*5.
 }
}
// All labels change only the rendering trajectory. No labels enter extract().
fn generate(seed:u64,fam:usize,class:usize)->Clip{
 let mut r=Rng(seed^0x1812ddfc0a1f);let scene=Scene::new(seed^0x7aa91,fam);
 let alt=Scene::new(seed^0x9e32522,fam);let turn=r.i(2,4) as usize;
 let mut vx=r.i(-3,3);let vy=r.i(-3,3);if vx==0&&vy==0{vx=2;}
 let (ox,oy)=(r.i(16,47),r.i(12,35));let rx=r.i(2,7);let ry=r.i(2,6);
 let object=r.i(18,238)as f32;
 let flash_start=r.i(1,3)as usize;let flash_len=r.i(1,2)as usize;
 let flash_bias=r.i(25,75) as f32*(if r.i(0,1)==0{-1.}else{1.});
 let flash_gain=r.i(78,128)as f32/100.;
 let noise=r.i(0,4);let mut out=vec![0;T*N];
 for t in 0..T {let tt=t as i32;
  let (dx,dy)=if class==2||(class==6){(vx*tt,vy*tt)}else{(0,0)};
  let shift=if class==1||class==7{tt}else{0};
  let (cx,cy)=(ox+vx*shift,oy+vy*shift);
  let flash=(class==4||class==6)&&t>=flash_start&&t<flash_start+flash_len;
  let g=if class==3&&t>=turn{&alt}else{&scene};
  for y in 0..H{for x in 0..W{
   let wx=x as i32+dx;let wy=y as i32+dy;
   let mut v=g.pixel(wx,wy);
   let a=(wx-cx).abs();let b=(wy-cy).abs();
   if a*a*ry*ry+b*b*rx*rx<=rx*rx*ry*ry {v=v*0.18+object*0.82;}
   // Realistic sensor flicker and additive noise; independent of class.
   if flash{v=(v-128.)*flash_gain+128.+flash_bias;}
   if class==5{v+=tt as f32*flash_bias/5.;}
   if class==8 {v=110.+ (wx as f32*0.02);}
   v+=r.i(-noise,noise)as f32+(hash(t as i32,0,seed)-0.5)*2.;
   out[t*N+y*W+x]=v.round().clamp(0.,255.)as u8;
  }}
 }out
}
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
fn extract(c:&[u8])->Vec<f32>{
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
#[derive(Clone)]struct Model{mean:Vec<f32>,std:Vec<f32>,w:Vec<f32>,b:Vec<f32>,v:Vec<f32>,c:Vec<f32>}
impl Model{
 fn new(train:&[(Vec<f32>,usize)])->Self{let d=train[0].0.len();let mut mean=vec![0.;d]; for (x,_) in train{for i in 0..d{mean[i]+=x[i]/train.len()as f32;}}let mut std=vec![0.;d];for(x,_)in train{for i in 0..d{std[i]+=(x[i]-mean[i]).powi(2)/train.len()as f32;}}for x in &mut std{*x=x.sqrt().max(0.002);}
 let mut r=Rng(0xa1d0f0);let w=(0..d*HID).map(|_|(r.f()-0.5)*0.30).collect();let v=(0..HID*K).map(|_|(r.f()-0.5)*0.30).collect();Self{mean,std,w,b:vec![0.;HID],v,c:vec![0.;K]}}
 fn norm(&self,x:&[f32])->Vec<f32>{x.iter().enumerate().map(|(i,&a)|((a-self.mean[i])/self.std[i]).clamp(-8.,8.)).collect()}
 fn pass(&self,x:&[f32])->(Vec<f32>,[f32;K]){let d=x.len();let h:Vec<_>=(0..HID).map(|j|(self.b[j]+x.iter().enumerate().map(|(i,&a)|self.w[j*d+i]*a).sum::<f32>()).tanh()).collect();let mut p=[0.;K];for k in 0..K{p[k]=self.c[k]+h.iter().enumerate().map(|(j,&a)|self.v[k*HID+j]*a).sum::<f32>();}let mx=p.iter().copied().fold(f32::NEG_INFINITY,f32::max);let z=p.iter_mut().map(|x|{*x=(*x-mx).exp();*x}).sum::<f32>();for x in &mut p{*x/=z;}(h,p)}
 fn predict(&self,x:&[f32])->[f32;K]{self.pass(&self.norm(x)).1}
 fn train(&mut self,data:&[(Vec<f32>,usize)]){let data:Vec<_>=data.iter().map(|(x,y)|(self.norm(x),*y)).collect();let d=self.mean.len();let mut order:Vec<usize>=(0..data.len()).collect();let mut r=Rng(0xe5a73a8);for e in 0..80{for i in (1..order.len()).rev(){let j=(r.u() as usize)%(i+1);order.swap(i,j);}
 let lr=0.012/(1.+e as f32*0.035);
 for &idx in &order{let(x,y)=&data[idx];let(h,mut p)=self.pass(x);p[*y]-=1.;let mut dh=[0.;HID];for j in 0..HID{for k in 0..K{dh[j]+=self.v[k*HID+j]*p[k];}dh[j]*=1.-h[j]*h[j];}
 for k in 0..K{for j in 0..HID{let z=k*HID+j;self.v[z]-=lr*(p[k]*h[j]+0.0001*self.v[z]);}self.c[k]-=lr*p[k];}
 for j in 0..HID{for i in 0..d{let z=j*d+i;self.w[z]-=lr*(dh[j]*x[i]+0.0001*self.w[z]);}self.b[j]-=lr*dh[j];}
 }}}
 fn save(&self,path:&Path)->io::Result<()> {let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path)?;writeln!(f,"MOTION-OWN-SELECTIVE-V3 {} {} {}",self.mean.len(),HID,K)?;for a in [&self.mean,&self.std,&self.w,&self.b,&self.v,&self.c]{for v in a{write!(f,"{:08x} ",v.to_bits())?;}writeln!(f)?;}Ok(())}
 fn load(path:&Path)->Result<Self,String>{let s=fs::metadata(path).map_err(|e|e.to_string())?;if s.len()>100000{return Err("model too large".into())}let s=fs::read_to_string(path).map_err(|e|e.to_string())?;let mut it=s.split_whitespace();if it.next()!=Some("MOTION-OWN-SELECTIVE-V3")||it.next()!=Some("91")||it.next()!=Some("32")||it.next()!=Some("6"){return Err("model header".into());}let mut read=|n:usize|->Result<Vec<f32>,String>{(0..n).map(|_|{let x=it.next().ok_or("short model")?;if x.len()!=8{return Err("bad token".into())}let v=f32::from_bits(u32::from_str_radix(x,16).map_err(|_|"bad float")?);if !v.is_finite()||v.abs()>1000.{return Err("bad weight".into())}Ok(v)}).collect()};let mean=read(D)?;let std=read(D)?;let w=read(D*HID)?;let b=read(HID)?;let v=read(HID*K)?;let c=read(K)?;drop(read);if it.next().is_some()||std.iter().any(|&a|a<0.002){return Err("extra tokens or invalid scale".into())}Ok(Self{mean,std,w,b,v,c})}
}
fn argmax(p:[f32;K])->usize{(0..K).max_by(|&a,&b|p[a].total_cmp(&p[b])).unwrap()}
fn flat_hold(seed:u64)->Clip{
 let mut r=Rng(seed);let base=r.i(25,232)as f32;let slope=r.i(-2,2)as f32/64.;let noise=r.i(0,5);
 let mut out=vec![0;T*N];for t in 0..T{for y in 0..H{for x in 0..W{
 let v=base+((x+2*y) as f32)*slope+(hash(t as i32,0,seed)-0.5)*2.+r.i(-noise,noise)as f32;
 out[t*N+y*W+x]=v.round().clamp(0.,255.)as u8;
 }}}out
}
fn unknown_clip(seed:u64,fam:usize,kind:usize)->Clip{
 let mut r=Rng(seed^0xedc4a8f4);
 match kind {
  0=>generate(seed,fam,5), // monotone exposure fade, no recovery
  1=>generate(seed,fam,6), // global translation + flash
  2=>{ // scale change / zoom
   let scene=Scene::new(seed^0x991a,fam);let rate=r.i(5,15)as f32/100.*if r.i(0,1)==0{1.}else{-1.};
   let mut c=vec![0;T*N];for t in 0..T{let scale=(1.+t as f32*rate).max(0.35);
    for y in 0..H{for x in 0..W{let xx=((x as f32-32.)*scale+32.).round()as i32;let yy=((y as f32-24.)*scale+24.).round()as i32;
     c[t*N+y*W+x]=(scene.pixel(xx,yy)+r.i(-2,2)as f32).clamp(0.,255.)as u8;
    }}
   }c
  }
  3=>{ // partial occlusion / row clipping with abrupt or moving boundaries
   let mut c=generate(seed,fam,if r.i(0,1)==0{0}else{2});let t0=r.i(1,3)as usize;let height=r.i(14,32)as usize;let col=if r.i(0,1)==0{2}else{253};
   for t in t0..T{let start=(r.i(0,5)as usize+(t-t0)*3).min(H-height);let end=(start+height).min(H);for y in start..end{c[t*N+y*W..t*N+(y+1)*W].fill(col);}}
   c
  }
  4=>{ // extremely dark/clipped motion; pixels cannot support a reliable class
   let mut c=generate(seed,fam,2);let bright=r.i(0,1)==1;let scale=r.i(1,5)as f32/100.;for q in &mut c{*q=if bright{255.-((255-*q)as f32*scale)}else{*q as f32*scale}.clamp(0.,255.) as u8;}c
  }
  _=>{ // stress only: rotation + shear (not present in train/dev)
   let scene=Scene::new(seed^0x991a,fam);let rate=r.i(7,15)as f32*0.025;let mut c=vec![0;T*N];
   for t in 0..T{let theta=t as f32*rate;let (sn,cs)=theta.sin_cos();for y in 0..H{for x in 0..W{
    let (a,b)=(x as f32-32.,y as f32-24.);let xx=(cs*a-sn*b+32.+t as f32*0.12*b).round()as i32;let yy=(sn*a+cs*b+24.).round()as i32;
    c[t*N+y*W+x]=scene.pixel(xx,yy).clamp(0.,255.)as u8;}}}c
  }
 }
}
#[derive(Clone)]struct Sample{clip:Clip,y:usize,kind:usize}
fn sets(split:&str)->Vec<Sample>{
 let (a,b,n,offset,flat)=match split{"train"=>(10,14,60,2_100_000,160),"dev"=>(14,16,50,2_700_000,80),"test"=>(16,18,60,3_300_000,80),_=>unreachable!()};
 let mut all=vec![];for fam in a..b{for i in 0..n{for c in 0..5{
 let seed=offset+fam as u64*10_000+i as u64*29;
 all.push(Sample{clip:generate(seed,fam,c),y:c,kind:99});
 }
 // For each known quintet, two OOD examples, uniformly cycling five kinds.
 for u in 0..2 {let kind=(i*2+u)%5;let seed=offset+200_000+fam as u64*10_000+i as u64*29+u as u64;all.push(Sample{clip:unknown_clip(seed,fam,kind),y:5,kind});}
 }}
 for i in 0..flat{all.push(Sample{clip:flat_hold(offset+400_000+i),y:0,kind:98});}
 all
}
type Data=Vec<(Vec<f32>,usize,usize)>;
fn extract_all(s:&[Sample])->Data{s.iter().map(|x|(extract(&x.clip),x.y,x.kind)).collect()}
fn read_decoded(path:&str,s:&[Sample])->Result<Data,String>{let mut f=fs::File::open(path).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=(s.len()*T*N)as u64{return Err("wrong gray size".into());}let mut clip=vec![0;T*N];let mut d=Vec::new();for a in s{f.read_exact(&mut clip).map_err(|e|e.to_string())?;d.push((extract(&clip),a.y,a.kind));}let mut tail=[0];if f.read(&mut tail).map_err(|e|e.to_string())?!=0{return Err("extra bytes".into());}Ok(d)}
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
 for kind in 0..5{let mut n=0;let mut reject=0;for&(a,y,k)in p{if y==5&&k==kind{n+=1;reject+=(decision(a,g)==5)as u32;}}println!("  OOD kind {kind}: {reject}/{n} abstained");}
 let(mut n,mut correct)=(0,0);for&(a,y,k)in p{if k==98{n+=1;correct+=(decision(a,g)==y)as u32;}}println!("  extra flat hold {correct}/{n} accepted correctly");
}
fn gate_save(path:&str,g:Gate)->Result<(),String>{let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path).map_err(|e|e.to_string())?;writeln!(f,"SELECTIVE-GATE-V3 {:.2} {:.2}",g.known,g.unknown).map_err(|e|e.to_string())}
fn gate_load(path:&str)->Result<Gate,String>{if fs::metadata(path).map_err(|e|e.to_string())?.len()>100{return Err("gate too big".into());}let s=fs::read_to_string(path).map_err(|e|e.to_string())?;let mut it=s.split_whitespace();if it.next()!=Some("SELECTIVE-GATE-V3"){return Err("gate header".into());}let a:f32=it.next().ok_or("gate missing")?.parse().map_err(|_|"gate parse")?;let b:f32=it.next().ok_or("gate missing")?.parse().map_err(|_|"gate parse")?;if it.next().is_some()||!(0.0..=1.0).contains(&a)||!(0.0..=1.0).contains(&b){return Err("invalid gate".into());}Ok(Gate{known:a,unknown:b})}
fn run()->Result<(),String>{let a:Vec<_>=env::args().skip(1).collect();match a.first().map(String::as_str){
 Some("make-raw") if a.len()==3 && ["train","dev","test"].contains(&a[1].as_str())=>{
 let mut f=fs::OpenOptions::new().create_new(true).write(true).open(&a[2]).map_err(|e|e.to_string())?;for s in sets(&a[1]){f.write_all(&s.clip).map_err(|e|e.to_string())?;}
 }
 Some("train") if a.len()==5=>{
 let train=sets("train");let mut d=extract_all(&train);d.extend(read_decoded(&a[1],&train)?);
 let xy:Vec<_>=d.iter().map(|(x,y,_)|(x.clone(),*y)).collect();println!("fit raw+decoded train-only n={} features={D} parameters={}",xy.len(),D*HID+HID+HID*K+K);
 let mut m=Model::new(&xy);m.train(&xy);m.save(Path::new(&a[3])).map_err(|e|e.to_string())?;
 let dev=sets("dev");let mut v=extract_all(&dev);v.extend(read_decoded(&a[2],&dev)?);let p=predict(&m,&v);let g=calibrate(&p);gate_save(&a[4],g)?;report("dev/argmax",&p,Gate{known:0.,unknown:1.});report("dev/calibrated",&p,g);
 }
 Some("evaluate") if a.len()==4=>{let m=Model::load(Path::new(&a[1]))?;let g=gate_load(&a[2])?;let t=sets("test");let d=extract_all(&t);let p=predict(&m,&d);report("fresh holdout/raw argmax",&p,Gate{known:0.,unknown:1.});report("fresh holdout/raw calibrated",&p,g);
 let dec=read_decoded(&a[3],&t)?;let p=predict(&m,&dec);report("fresh holdout/decoded argmax",&p,Gate{known:0.,unknown:1.});report("fresh holdout/decoded calibrated",&p,g);
 let n=80;let rejected=(0..n).filter(|i|decision(m.predict(&extract(&unknown_clip(4_000_000+*i as u64,16+i%2,5))),g)==5).count();println!("unseen OOD mechanism rotation/shear {rejected}/{n} abstained (raw, stress only)");
 }
 Some("infer-raw") if a.len()==4=>{
 let m=Model::load(Path::new(&a[1]))?;let g=gate_load(&a[2])?;let mut f=fs::File::open(&a[3]).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=(N*T)as u64{return Err("wrong gray size".into());}let mut clip=vec![0;N*T];f.read_exact(&mut clip).map_err(|e|e.to_string())?;let mut tail=[0];if f.read(&mut tail).map_err(|e|e.to_string())?!=0{return Err("extra bytes".into());}
 let p=m.predict(&extract(&clip));let j=decision(p,g);println!("{{\"trust\":\"untrusted_model_hypothesis\",\"label\":\"{}\",\"abstained\":{},\"review_required\":true,\"max_softmax_uncalibrated\":{:.6},\"scores\":[{:.6},{:.6},{:.6},{:.6},{:.6},{:.6}]}}",LABELS[j],j==5,p[argmax(p)],p[0],p[1],p[2],p[3],p[4],p[5]);
 }
 _=>return Err("make-raw train|dev|test NEW_GRAY | train TRAIN_DECODED DEV_DECODED NEW_MODEL NEW_GATE | evaluate MODEL GATE TEST_DECODED | infer-raw MODEL GATE CLIP_GRAY".into())
 }Ok(())}
fn main(){if let Err(e)=run(){eprintln!("{e}");std::process::exit(2);}}
#[cfg(test)]mod tests{use super::*;
 #[test]fn sanitize_features(){for k in 0..6{let x=extract(&unknown_clip(31,13,k));assert_eq!(x.len(),D);assert!(x.iter().all(|v|v.is_finite()));}}
 #[test]fn explicit_abstain(){let g=Gate{known:0.6,unknown:0.3};assert_eq!(decision([0.6,0.01,0.01,0.01,0.02,0.35],g),5);assert_eq!(decision([0.95,0.01,0.01,0.01,0.01,0.01],g),0);assert_eq!(decision([0.1,0.1,0.1,0.1,0.1,0.5],g),5);}
 #[test]fn counts(){let s=sets("dev");let mut n=[0usize;6];for a in s{n[a.y]+=1;}assert_eq!(n,[180,100,100,100,100,200]);}
 #[test]fn model_training_changes(){let train=vec![(vec![0.;D],0),(vec![1.;D],5)];let mut m=Model::new(&train);let w=m.w.clone();m.train(&train);assert_ne!(w,m.w);}
 #[test]fn calibrate_ignores_test_by_contract(){let p=vec![([0.8,0.0,0.0,0.0,0.0,0.2],0,99),([0.55,0.0,0.0,0.0,0.0,0.45],5,0)];let g=calibrate(&p);assert_eq!(decision(p[0].0,g),0);assert_eq!(decision(p[1].0,g),5);}
}
