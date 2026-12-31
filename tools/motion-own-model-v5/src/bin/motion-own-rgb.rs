#[path="../../inference/selective_inference.rs"] mod v3;
#[path="../../v4/inference/transfer_inference.rs"] mod v4;
use std::{env,fs,io::{self,Write,Read},path::Path};
const W:usize=64; const H:usize=48; const N:usize=W*H; const T:usize=6;
const K:usize=7; const HID:usize=44; const D:usize=189;
const LABELS:[&str;K]=["hold","local_motion","global_translation","cut","exposure_flash","chroma_change","unknown"];
#[derive(Clone)]
struct Rng(u64);
impl Rng{fn u(&mut self)->u64{self.0=self.0.wrapping_add(0x9e3779b97f4a7c15); let mut z=self.0;z=(z^(z>>30)).wrapping_mul(0xbf58476d1ce4e5b9);z=(z^(z>>27)).wrapping_mul(0x94d049bb133111eb);z^(z>>31)} fn i(&mut self,a:i32,b:i32)->i32{a+(self.u()%((b-a+1) as u64))as i32} fn f(&mut self)->f32{(self.u()>>40)as f32/(1u32<<24)as f32}}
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

fn gray_features(c:&[u8])->Vec<f32>{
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
 debug_assert_eq!(f.len(),113);f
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
 fn save(&self,path:&Path)->io::Result<()> {let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path)?;writeln!(f,"MOTION-OWN-RGB-V5 {} {} {}",self.mean.len(),HID,K)?;for a in [&self.mean,&self.std,&self.w,&self.b,&self.v,&self.c]{for v in a{write!(f,"{:08x} ",v.to_bits())?;}writeln!(f)?;}Ok(())}
 fn load(path:&Path)->Result<Self,String>{let s=fs::metadata(path).map_err(|e|e.to_string())?;if s.len()>160000{return Err("model too large".into())}let s=fs::read_to_string(path).map_err(|e|e.to_string())?;let mut it=s.split_whitespace();if it.next()!=Some("MOTION-OWN-RGB-V5")||it.next()!=Some("189")||it.next()!=Some("44")||it.next()!=Some("7"){return Err("model header".into());}let mut read=|n:usize|->Result<Vec<f32>,String>{(0..n).map(|_|{let x=it.next().ok_or("short model")?;if x.len()!=8{return Err("bad token".into())}let v=f32::from_bits(u32::from_str_radix(x,16).map_err(|_|"bad float")?);if !v.is_finite()||v.abs()>1000.{return Err("bad weight".into())}Ok(v)}).collect()};let mean=read(D)?;let std=read(D)?;let w=read(D*HID)?;let b=read(HID)?;let v=read(HID*K)?;let c=read(K)?;drop(read);if it.next().is_some()||std.iter().any(|&a|a<0.002){return Err("extra tokens or invalid scale".into())}Ok(Self{mean,std,w,b,v,c})}
}
fn argmax(p:[f32;K])->usize{(0..K).max_by(|&a,&b|p[a].total_cmp(&p[b])).unwrap()}
const RGB_BYTES:usize=T*N*3;
pub fn gray_from_rgb(c:&[u8])->Vec<u8>{c.chunks_exact(3).map(|p|((299*p[0]as u32+587*p[1]as u32+114*p[2]as u32+500)/1000)as u8).collect()}
fn rgb_pair(a:&[u8],b:&[u8],ga:&[u8],gb:&[u8])->[f32;10]{
 let mut m=0.;let mut ch=0.;let mut frac=0.;let mut cf=0.;let mut ld=0.;let mut co=0.;let mut spread=0.;let mut mean=[0.;3];let mut sat=0.;let mut px=0.;
 for i in 0..N{let (j,k)=(i*3,i*3);let dr=b[k]as f32-a[j]as f32;let dg=b[k+1]as f32-a[j+1]as f32;let db=b[k+2]as f32-a[j+2]as f32;
 let max=dr.abs().max(dg.abs()).max(db.abs());let l=(gb[i]as f32-ga[i]as f32).abs();let c=(dr-dg).abs().max((db-dg).abs());m+=max;ch+=c;ld+=l;frac+=if max>6.{1.}else{0.};cf+=if c>8.{1.}else{0.};co+=if c>8.&&l<4.{1.}else{0.};spread+=(dr-dg).abs()+(db-dg).abs();mean[0]+=dr;mean[1]+=dg;mean[2]+=db;
 let sa=(a[j]as f32).max(a[j+1]as f32).max(a[j+2]as f32)-(a[j]as f32).min(a[j+1]as f32).min(a[j+2]as f32);
 let sb=(b[k]as f32).max(b[k+1]as f32).max(b[k+2]as f32)-(b[k]as f32).min(b[k+1]as f32).min(b[k+2]as f32);
 sat+=(sb-sa).abs();px+=if max>8. && c<4.{1.}else{0.};
 }
 let n=N as f32;[m/n/255.,ch/n/510.,frac/n,cf/n,ld/n/255.,co/n,spread/n/1020.,(mean[0]-mean[1]).abs().max((mean[2]-mean[1]).abs())/n/510.,sat/n/255.,px/n]
}
// Global alignment computed against common valid 12-patch crop with
// exposure-offset invariant squared residual. No optical-flow claim.
fn alignment(a:&[u8],b:&[u8],radius:i32)->[f32;12]{
 let centers_x=[16i32,27,37,48];let centers_y=[15i32,24,33];let mut patches=vec![];
 for cy in centers_y{for cx in centers_x{let mut va=vec![];let mut pos=vec![];
  for yy in (-4..=4).step_by(2){for xx in (-4..=4).step_by(2){let i=((cy+yy)as usize)*W+(cx+xx)as usize;va.push(a[i]as f32);pos.push((cx+xx,cy+yy));}}
  let mu=va.iter().sum::<f32>()/va.len()as f32;let std=(va.iter().map(|x|(x-mu).powi(2)).sum::<f32>()/va.len()as f32).sqrt();
  if std>2.0{patches.push((va,pos,std));}
 }}
 let n=patches.len();if n==0{return [0.;12];}
 let side=(radius*2+1)as usize;let total=side*side;let zero=(radius as usize)*side+radius as usize;
 let mut costs=vec![vec![0f32;total];n];let mut totals=vec![0f32;total];let mut best=vec![0usize;n];
 for (pi,(v,pos,std))in patches.iter().enumerate(){for dy in -radius..=radius{for dx in -radius..=radius{
   let idx=((dy+radius)as usize)*side+(dx+radius)as usize;
   let(mut sum,mut sq)=(0f32,0f32);for j in 0..v.len(){let (x,y)=pos[j];let d=b[(y+dy)as usize*W+(x+dx)as usize]as f32-v[j];sum+=d;sq+=d*d;}
   let k=v.len()as f32;let rm=(sq/k-(sum/k)*(sum/k)).max(0.).sqrt();
   let cost=rm/(std+2.);costs[pi][idx]=cost;totals[idx]+=cost;
 } }
 best[pi]=(0..total).min_by(|&i,&j|costs[pi][i].total_cmp(&costs[pi][j]).then_with(||{
  let md=|u:usize|((u%side)as i32-radius).abs()+((u/side)as i32-radius).abs();md(i).cmp(&md(j))
 })).unwrap();
 }
 let vec2=|i:usize|((i%side)as i32-radius,(i/side)as i32-radius);
 let dist=|i:usize,j:usize|{let (x,y)=vec2(i);let (a,b)=vec2(j);(x-a).abs()+(y-b).abs()};
 let common=(0..total).min_by(|&i,&j|totals[i].total_cmp(&totals[j]).then_with(||dist(i,zero).cmp(&dist(j,zero)))).unwrap();
 let (mut active,mut consensus,mut coherent_gain,mut still,mut residual,mut max_gain,mut mean_gain)=(0f32,0f32,0f32,0f32,0f32,0f32,0f32);
 for i in 0..n{let base=costs[i][zero];let best_cost=costs[i][best[i]];let gain=(base-best_cost).max(0.)/(base+0.02);
  if base>0.065{active+=1.}
  if base<0.035||dist(best[i],zero)==0{still+=1.}
  if common!=zero&&dist(best[i],common)<=2&&gain>0.1{consensus+=1.}
  if common!=zero&&(base-costs[i][common])/(base+0.02)>0.10{coherent_gain+=1.}
  residual+=costs[i][common];max_gain=max_gain.max(gain);mean_gain+=gain;
 }
 let (cx,cy)=vec2(common);let d=(cx.abs()+cy.abs())as f32/(2.*radius as f32);
 let mut modal=0usize;for &v in &best{if dist(v,zero)>0{modal=modal.max(best.iter().filter(|&&w|dist(v,w)<=1).count());}}
 let n=n as f32;
 [n/12.,active/n,still/n,consensus/n,coherent_gain/n,d,(totals[zero]-totals[common]).max(0.)/(totals[zero]+0.02),residual/n,mean_gain/n,max_gain,modal as f32/n,totals[zero]/n]
}
fn extract(c:&[u8])->Vec<f32>{
 assert_eq!(c.len(),RGB_BYTES);let g=gray_from_rgb(c);let mut f=gray_features(&g);
 let p:Vec<_>=(0..T-1).map(|t|rgb_pair(&c[t*N*3..(t+1)*N*3],&c[(t+1)*N*3..(t+2)*N*3],&g[t*N..(t+1)*N],&g[(t+1)*N..(t+2)*N])).collect();
 let q=rgb_pair(&c[..N*3],&c[(T-1)*N*3..],&g[..N],&g[(T-1)*N..]);
 for i in 0..10{let v=p.iter().map(|r|r[i]).collect::<Vec<_>>();f.push(v.iter().sum::<f32>()/(T-1)as f32);f.push(v.iter().copied().fold(0.,f32::max));f.push(quantile(v,0.5));f.push(q[i]);}
 for (a,b,r) in [(0,2,6),(2,4,6),(0,5,10)]{f.extend(alignment(&g[a*N..(a+1)*N],&g[b*N..(b+1)*N],r));}
 debug_assert_eq!(f.len(),D);f
}
#[derive(Clone,Copy)]struct Gate{known:f32,unknown:f32}
fn decision(p:[f32;K],g:Gate)->usize{let j=argmax(p);if j==6||p[j]<g.known||p[6]>=g.unknown{6}else{j}}
type Matrix=[[u32;K];K];
fn matrix(p:&[([f32;K],usize)],g:Gate)->Matrix{let mut m=[[0;K];K];for&(a,y)in p{m[y][decision(a,g)]+=1;}m}
fn div(a:f32,b:f32)->f32{if b==0.{0.}else{a/b}}
fn scores(m:&Matrix)->(f32,f32,f32,f32,f32){let known=(0..6).map(|i|m[i].iter().sum::<u32>()).sum::<u32>()as f32;let accepted=(0..6).map(|i|m[i][..6].iter().sum::<u32>()).sum::<u32>()as f32;let correct=(0..6).map(|i|m[i][i]).sum::<u32>()as f32;let mut f1=0.;for i in 0..K{let tp=m[i][i]as f32;let total=(m[i].iter().sum::<u32>()+(0..K).map(|j|m[j][i]).sum::<u32>())as f32;f1+=div(2.*tp,total);}let ur=div(m[6][6]as f32,m[6].iter().sum::<u32>()as f32);let prec=div(m[6][6]as f32,(0..K).map(|i|m[i][6]).sum::<u32>()as f32);(f1/K as f32,ur,div(accepted,known),div(correct,accepted),prec)}
fn calibrate(dev:&[([f32;K],usize)])->Gate{let mut best=f32::NEG_INFINITY;let mut chosen=Gate{known:0.,unknown:1.};for i in 0..20{for j in 1..=20{let g=Gate{known:i as f32*0.05,unknown:j as f32*0.05};let(f1,u,c,_,_)=scores(&matrix(dev,g));let rank=f1+if u>=0.8&&c>=0.9{2.}else{0.};if rank>best+0.000001{best=rank;chosen=g;}}}chosen}
fn report(name:&str,p:&[([f32;K],usize)],g:Gate){let m=matrix(p,g);println!("{name} n={} gate known>={:.2}, unknown<{:.2}",p.len(),g.known,g.unknown);for i in 0..K{println!("  {:18} {:?}",LABELS[i],m[i]);}let(f,u,c,a,pr)=scores(&m);println!("  macro-F1={:.4} OOD recall={:.4} known coverage={:.4} accepted known accuracy={:.4} abstain precision={:.4}",f,u,c,a,pr);}
fn gate_save(path:&str,g:Gate)->Result<(),String>{let mut f=fs::OpenOptions::new().create_new(true).write(true).open(path).map_err(|e|e.to_string())?;writeln!(f,"RGB-GATE-V5 {:.2} {:.2}",g.known,g.unknown).map_err(|e|e.to_string())}
fn gate_load(path:&str)->Result<Gate,String>{if fs::metadata(path).map_err(|e|e.to_string())?.len()>100{return Err("gate too big".into());}let s=fs::read_to_string(path).map_err(|e|e.to_string())?;let mut it=s.split_whitespace();if it.next()!=Some("RGB-GATE-V5"){return Err("gate header".into());}let a:f32=it.next().ok_or("gate missing")?.parse().map_err(|_|"gate parse")?;let b:f32=it.next().ok_or("gate missing")?.parse().map_err(|_|"gate parse")?;if it.next().is_some()||!(0.0..=1.0).contains(&a)||!(0.0..=1.0).contains(&b){return Err("invalid gate".into());}Ok(Gate{known:a,unknown:b})}
fn read_data(path:&str,n:usize)->Result<Vec<(Vec<f32>,usize)>,String>{let mut f=fs::File::open(path).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=(n*RGB_BYTES)as u64{return Err(format!("RGB data size mismatch: {path}"));}let mut x=vec![];let mut c=vec![0;RGB_BYTES];for i in 0..n{f.read_exact(&mut c).map_err(|e|e.to_string())?;x.push((extract(&c),i%K));}let mut tail=[0];if f.read(&mut tail).map_err(|e|e.to_string())?!=0{return Err("trailing bytes".into());}Ok(x)}
fn predict_all(m:&Model,d:&[(Vec<f32>,usize)])->Vec<([f32;K],usize)>{d.iter().map(|(x,y)|(m.predict(x),*y)).collect()}
fn run()->Result<(),String>{let a:Vec<_>=env::args().skip(1).collect();match a.first().map(String::as_str){
 Some("train") if a.len()==9=>{let mut d=Vec::new();for p in &a[1..4]{d.extend(read_data(p,6*18*7)?);}println!("fit n={} features={D} parameters={}",d.len(),D*HID+HID+HID*K+K);let mut m=Model::new(&d);m.train(&d);m.save(Path::new(&a[7])).map_err(|e|e.to_string())?;
 let mut v=vec![];for p in &a[4..7]{v.extend(read_data(p,2*14*7)?);}let p=predict_all(&m,&v);let g=calibrate(&p);gate_save(&a[8],g)?;report("dev/argmax",&p,Gate{known:0.,unknown:1.});report("dev/frozen",&p,g);}
 Some("infer") if a.len()==4=>{let m=Model::load(Path::new(&a[1]))?;let g=gate_load(&a[2])?;let mut f=fs::File::open(&a[3]).map_err(|e|e.to_string())?;if f.metadata().map_err(|e|e.to_string())?.len()!=RGB_BYTES as u64{return Err("expected exact RGB6 bytes".into());}let mut c=vec![0;RGB_BYTES];f.read_exact(&mut c).map_err(|e|e.to_string())?;let mut tail=[0];if f.read(&mut tail).map_err(|e|e.to_string())?!=0{return Err("trailing bytes".into());}let p=m.predict(&extract(&c));let j=decision(p,g);
 let gray=gray_from_rgb(&c);let v3=v3::predict_gray6(&gray)?;let v4=v4::predict_gray6_v4(&gray)?;
 println!("{{\"trust\":\"untrusted_model_hypothesis\",\"review_required\":true,\"v5_label\":\"{}\",\"v5_abstained\":{},\"v5_max_softmax_uncalibrated\":{:.6},\"v5_scores\":[{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6}],\"v3_label\":\"{}\",\"v3_abstained\":{},\"v3_score\":{:.6},\"v4_label\":\"{}\",\"v4_abstained\":{},\"v4_score\":{:.6}}}",LABELS[j],j==6,p[argmax(p)],p[0],p[1],p[2],p[3],p[4],p[5],p[6],v3.label,v3.abstained,v3.max_softmax_uncalibrated,v4.label,v4.abstained,v4.max_softmax_uncalibrated);}
 _=>return Err("train TRAIN_RAW TRAIN_18 TRAIN_32 DEV_RAW DEV_18 DEV_32 NEW_MODEL NEW_GATE | infer MODEL GATE RGB6_FILE".into())
 }Ok(())}
fn main(){if let Err(e)=run(){eprintln!("{e}");std::process::exit(2);}}
#[cfg(test)]mod tests{use super::*;
 #[test]fn shape(){let a=vec![0;RGB_BYTES];let f=extract(&a);assert_eq!(f.len(),D);assert!(f.iter().all(|x|x.is_finite()));}
 #[test]fn chroma_visible_in_rgb(){let mut c=vec![0;RGB_BYTES];for (i,p)in c.chunks_exact_mut(3).enumerate(){p.copy_from_slice(if i<N*3{&[220,64,100]}else{&[40,147,140]});}let g=gray_from_rgb(&c);assert!((g[0]as i32-g[N*5]as i32).abs()<=1);let f=extract(&c);assert!(f[113+3]>0.3);assert!(f[113+5*4+3]>0.9);}
 #[test]fn alignment_translation(){let a:Vec<u8>=(0..N).map(|i|((i%W*17+i/W*29+(i%W*i/W)%71)%251)as u8).collect();let mut b=vec![0;N];for y in 0..H{for x in 3..W{b[y*W+x]=a[y*W+x-3];}}let x=alignment(&a,&b,6);assert!(x[3]>0.7);assert!(x[4]>0.7);assert!(x[6]>0.8);}
 #[test]fn train_changes(){let t=vec![(vec![0.;D],0),(vec![1.;D],5)];let mut m=Model::new(&t);let w=m.w.clone();m.train(&t);assert_ne!(w,m.w);}
}
