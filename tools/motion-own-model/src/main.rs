use std::{env,fs,io::{self,Write,Read},path::Path};
const W:usize=64; const H:usize=48; const N:usize=W*H; const T:usize=6;
const K:usize=5; const HID:usize=24;
const LABELS:[&str;K]=["hold","local_motion","global_translation","cut","exposure_flash"];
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
     _=>0.55*hash((x-y/3).div_euclid(7),(y+x/5).div_euclid(11),self.seed)*2.-0.55+0.35*(fx*0.43+fy*0.04).sin()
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
 f
}
fn baseline(f:&[f32])->usize{
 if f[1]<0.027{return 0;}
 if f[4+1]>0.065 && f[68]<0.32&&f[4+1] >f[8+1]*0.55{return 4;}
 if f[70]>=0.60 && f[15*4]>0.20{return 2;}
 if f[1]>0.10 && f[69]<=0.60 && f[3]>0.075 {return 3;}
 1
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
 fn save(&self,path:&Path)->io::Result<()> {let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path)?;writeln!(f,"MOTION-OWN-MLP-V1 {} {} {}",self.mean.len(),HID,K)?;for a in [&self.mean,&self.std,&self.w,&self.b,&self.v,&self.c]{for v in a{write!(f,"{:08x} ",v.to_bits())?;}writeln!(f)?;}Ok(())}
 fn load(path:&Path)->Result<Self,String>{let s=fs::metadata(path).map_err(|e|e.to_string())?;if s.len()>100000{return Err("model too large".into())}let s=fs::read_to_string(path).map_err(|e|e.to_string())?;let mut it=s.split_whitespace();if it.next()!=Some("MOTION-OWN-MLP-V1")||it.next()!=Some("71")||it.next()!=Some("24")||it.next()!=Some("5"){return Err("model header".into());}let mut read=|n:usize|->Result<Vec<f32>,String>{(0..n).map(|_|{let x=it.next().ok_or("short model")?;if x.len()!=8{return Err("bad token".into())}let v=f32::from_bits(u32::from_str_radix(x,16).map_err(|_|"bad float")?);if !v.is_finite()||v.abs()>1000.{return Err("bad weight".into())}Ok(v)}).collect()};let mean=read(71)?;let std=read(71)?;let w=read(71*HID)?;let b=read(HID)?;let v=read(HID*K)?;let c=read(K)?;drop(read);if it.next().is_some()||std.iter().any(|&a|a<0.002){return Err("extra tokens or invalid scale".into())}Ok(Self{mean,std,w,b,v,c})}
}
fn argmax(p:[f32;K])->usize{(0..K).max_by(|&a,&b|p[a].total_cmp(&p[b])).unwrap()}
type Matrix=[[u32;K];K];
fn metrics(name:&str,m:Matrix){let n=m.iter().flatten().sum::<u32>();let correct=(0..K).map(|i|m[i][i]).sum::<u32>();let mut f1=0.;print!("{name} n={n}, correct={correct}, accuracy={:.3}\n",correct as f32/n as f32);for i in 0..K{let tp=m[i][i]as f32;let total=m[i].iter().sum::<u32>()as f32+(0..K).map(|j|m[j][i]).sum::<u32>()as f32;let f=if total>0.{2.*tp/total}else{0.};f1+=f;println!("  {:18} {:?} F1={:.3}",LABELS[i],m[i],f);}println!("  macro-F1={:.4}",f1/K as f32);}
fn spec(split:&str)->(usize,usize,usize,u64){match split{"train"=>(0,4,50,100_000),"dev"=>(4,6,25,200_000),"test"=>(6,8,40,300_000),_=>unreachable!()}}
fn dataset(split:&str,mut raw:Option<&mut fs::File>)->Vec<(Vec<f32>,usize)>{let(a,b,n,offset)=spec(split);let mut all=vec![];for fam in a..b{for i in 0..n{for c in 0..K{let seed=offset+fam as u64*10_000+i as u64*11;let clip=generate(seed,fam,c);if let Some(f)=raw.as_mut(){f.write_all(&clip).expect("write fixture")}all.push((extract(&clip),c));}}}all}
fn evaluate(name:&str,m:&Model,data:&[(Vec<f32>,usize)]){let(mut cm,mut bm)=([[0;K];K],[[0;K];K]);let mut nlow=0;for(x,y)in data{let p=m.predict(x);let j=argmax(p);cm[*y][j]+=1;bm[*y][baseline(x)]+=1;if p[j]<0.60{nlow+=1;}}metrics(&format!("{name}/learned"),cm);metrics(&format!("{name}/heuristic"),bm);println!("  learned softmax <0.60: {nlow} (not calibrated)");}
fn evaluate_ood(m:&Model){for (c,name)in [(5,"monotone_fade (not transient flash)"),(6,"translation+flash (multi-label)"),(7,"second local trajectory"),(8,"textureless_hold (no motion visible)")]{let mut counts=[0u32;K];let mut low=0;for i in 0..40{let f=extract(&generate(900_000+c as u64*10_000+i,6+i as usize%2,c));let p=m.predict(&f);let j=argmax(p);counts[j]+=1;if p[j]<0.6{low+=1;}}println!("challenge {name}: {:?}; softmax<0.60={low}",counts);}}
// v2 training adds independently seeded low-texture holds and actual compressed
// TRAIN clips. v1 held-out (families 6/7) is never read by train-v2.
fn flat_hold(seed:u64)->Clip{
 let mut r=Rng(seed);let base=r.i(25,232)as f32;let slope=r.i(-2,2)as f32/64.;let noise=r.i(0,5);
 let mut out=vec![0;T*N];for t in 0..T{for y in 0..H{for x in 0..W{
 let v=base+((x+2*y) as f32)*slope+(hash(t as i32,0,seed)-0.5)*2.+r.i(-noise,noise)as f32;
 out[t*N+y*W+x]=v.round().clamp(0.,255.)as u8;
 }}}out
}
fn clips_v2(split:&str)->Vec<(Clip,usize)>{
 let (a,b,n,offset,flat)=match split{"train"=>(0,4,50,1_100_000,160),"dev"=>(4,6,25,1_200_000,40),"test"=>(8,10,40,1_400_000,80),_=>unreachable!()};
 let mut all=vec![];for fam in a..b{for i in 0..n{for c in 0..K{all.push((generate(offset+fam as u64*10_000+i as u64*11,fam,c),c));}}}
 // Extra valid static clips form a separate stratum; balanced five-class
 // metrics use only the first base portion, and flat hold tested separately.
 for i in 0..flat{all.push((flat_hold(offset+95_000+i),0));}
 all
}
fn raw_v2(path:&str,which:&str)->Result<(),String>{let data=clips_v2(which);let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path).map_err(|e|e.to_string())?;for(c,_)in data{f.write_all(&c).map_err(|e|e.to_string())?;}Ok(())}
fn decoded_v2(file:&str,clips:&[(Clip,usize)])->Result<Vec<(Vec<f32>,usize)>,String>{let mut f=fs::File::open(file).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=(clips.len()*T*N)as u64{return Err("decoded dataset has wrong byte count".into());}let mut clip=vec![0;T*N];let mut d=Vec::new();for(_,y)in clips{f.read_exact(&mut clip).map_err(|e|e.to_string())?;d.push((extract(&clip),*y));}let mut t=[0];if f.read(&mut t).map_err(|e|e.to_string())?!=0{return Err("extra decoded bytes".into());}Ok(d)}
fn eval_v2(name:&str,m:&Model,data:&[(Vec<f32>,usize)],balanced:usize){evaluate(name,m,&data[..balanced]);let mut counts=[0u32;K];for(x,_)in &data[balanced..]{counts[argmax(m.predict(x))]+=1;}println!("{name}/extra_flat_hold n={} {:?}",data.len()-balanced,counts);}
fn challenge_v2(m:&Model){for (c,name)in [(5,"monotone_fade (out of vocabulary)"),(6,"translation+flash (multi-label)"),(7,"second local trajectory"),(8,"textureless_hold")]{let mut counts=[0u32;K];let mut low=0;for i in 0..40{let f=extract(&generate(1_800_000+c as u64*10_000+i,8+i as usize%2,c));let p=m.predict(&f);let j=argmax(p);counts[j]+=1;if p[j]<0.6{low+=1;}}println!("fresh challenge {name}: {:?}; softmax<0.60={low}",counts);}}
fn run()->Result<(),String>{let a:Vec<_>=env::args().skip(1).collect();match a.first().map(String::as_str){
 Some("train-eval") if a.len()==3=>{let train=dataset("train",None);println!("train n={} train-only z-score: dimension=71, learnable parameters={}",train.len(),71*HID+HID+HID*K+K);let mut m=Model::new(&train);let before=argmax(m.predict(&train[0].0));m.train(&train);m.save(Path::new(&a[1])).map_err(|e|e.to_string())?;println!("model created; first prior argmax={} learned={}",LABELS[before],LABELS[argmax(m.predict(&train[0].0))]);evaluate("train",&m,&train);evaluate("dev",&m,&dataset("dev",None));let mut raw=fs::OpenOptions::new().create_new(true).write(true).open(&a[2]).map_err(|e|e.to_string())?;let test=dataset("test",Some(&mut raw));raw.sync_all().map_err(|e|e.to_string())?;evaluate("held-out",&m,&test);evaluate_ood(&m);}
 Some("eval-decoded") if a.len()==3=>{let m=Model::load(Path::new(&a[1]))?;let(a0,b,n,_)=spec("test");let expected=(b-a0)*n*K*T*N;let mut f=fs::File::open(&a[2]).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=expected as u64{return Err("decoded dataset has wrong byte count".into())}let mut data=vec![];let mut clip=vec![0;T*N];for _ in a0..b{for _ in 0..n{for c in 0..K{f.read_exact(&mut clip).map_err(|e|e.to_string())?;data.push((extract(&clip),c));}}}evaluate("decoded-held-out",&m,&data);}
 Some("make-v2-raw") if a.len()==3 && ["train","dev","test"].contains(&a[1].as_str())=>{raw_v2(&a[2],&a[1])?;}
 Some("train-v2") if a.len()==3=>{
 let clips=clips_v2("train");let mut d:Vec<_>=clips.iter().map(|(c,y)|(extract(c),*y)).collect();
 d.extend(decoded_v2(&a[1],&clips)?);println!("v2 fit raw + H264 decoded train only n={}",d.len());
 let mut m=Model::new(&d);m.train(&d);m.save(Path::new(&a[2])).map_err(|e|e.to_string())?;
 evaluate("v2 train combined",&m,&d);
 let dev:Vec<_>=clips_v2("dev").iter().map(|(c,y)|(extract(c),*y)).collect();eval_v2("v2 dev",&m,&dev,250);
 }
 Some("evaluate-v2") if a.len()==3=>{let m=Model::load(Path::new(&a[1]))?;let clips=clips_v2("test");let d:Vec<_>=clips.iter().map(|(c,y)|(extract(c),*y)).collect();eval_v2("v2 fresh held-out raw",&m,&d,400);let dec=decoded_v2(&a[2],&clips)?;eval_v2("v2 fresh held-out decoded",&m,&dec,400);challenge_v2(&m);}
 Some("infer-raw") if a.len()==3=>{let m=Model::load(Path::new(&a[1]))?;let mut f=fs::File::open(&a[2]).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=(T*N) as u64{return Err("expected exactly 6x64x48 gray8 bytes".into())}let mut c=vec![0;T*N];f.read_exact(&mut c).map_err(|e|e.to_string())?;let mut trailing=[0];if f.read(&mut trailing).map_err(|e|e.to_string())?!=0{return Err("unexpected trailing data".into());}let p=m.predict(&extract(&c));let j=argmax(p);println!("{{\"trust\":\"untrusted_model_hypothesis\",\"label\":\"{}\",\"max_softmax_uncalibrated\":{:.6},\"review_required\":true,\"low_score\":{},\"scores\":[{:.6},{:.6},{:.6},{:.6},{:.6}]}}",LABELS[j],p[j],p[j]<0.6,p[0],p[1],p[2],p[3],p[4]);}
 _=>return Err("usage: train-eval NEW_WEIGHTS NEW_TEST_GRAY | eval-decoded WEIGHTS DECODED_GRAY | make-v2-raw train|dev|test NEW_GRAY | train-v2 TRAIN_DECODED NEW_WEIGHTS | evaluate-v2 WEIGHTS TEST_DECODED | infer-raw WEIGHTS CLIP_GRAY".into())
 }Ok(())}
fn main(){if let Err(e)=run(){eprintln!("{e}");std::process::exit(2);}}
#[cfg(test)]mod tests{use super::*;
 #[test]fn deterministic(){assert_eq!(generate(7,2,1),generate(7,2,1));assert_ne!(generate(7,2,1),generate(8,2,1));}
 #[test]fn split_isolated(){for (x,y)in [("train","dev"),("train","test"),("dev","test")]{let(a,b,_,s)=spec(x);let(c,d,_,z)=spec(y);assert!(b<=c||d<=a);assert_ne!(s,z);}}
 #[test]fn features_finite(){for i in 0..9{let f=extract(&generate(9,i%8,i));assert_eq!(f.len(),71);assert!(f.iter().all(|v|v.is_finite()));}}
 #[test]fn hold(){let clip=vec![128;N*T];let f=extract(&clip);assert!(f.iter().all(|&x|x.abs()<1e-6));assert_eq!(baseline(&f),0);}
 #[test]fn flash_return(){let mut c=vec![40;N*T];c[2*N..3*N].fill(170);let f=extract(&c);assert_eq!(f[3],0.);assert!(f[1]>0.5);assert!(f[4+1]>0.5);}
 #[test]fn translational_alignment(){let c=generate(1398,2,2);let p=pair(&c[..N],&c[N..2*N]);assert!(p[15]>0.3);}
 #[test]fn training_updates(){let a=vec![(vec![0.;71],0),(vec![1.;71],1)];let mut m=Model::new(&a);let w=m.w.clone();let old=m.predict(&a[0].0);m.train(&a);let p=m.predict(&a[0].0);assert_ne!(m.w,w);assert!(p[0]>old[0]);assert!((p.iter().sum::<f32>()-1.).abs()<1e-5);}
}
