from pathlib import Path
src=Path('src/main.rs').read_text()
s=src[:src.index('fn baseline(')]
s=s.replace('const K:usize=5; const HID:usize=24;','const K:usize=6; const HID:usize=32; const D:usize=91;')
s=s.replace('"cut","exposure_flash"]','"cut","exposure_flash","unknown"]')
s=s.replace('_=>0.55*hash((x-y/3).div_euclid(7),(y+x/5).div_euclid(11),self.seed)*2.-0.55+0.35*(fx*0.43+fy*0.04).sin()', '''9=>0.55*hash((x-y/3).div_euclid(7),(y+x/5).div_euclid(11),self.seed)*2.-0.55+0.35*(fx*0.43+fy*0.04).sin(),
     10=>0.65*((fx*0.13+fy*0.19).sin()*(fy*0.11-fx*0.07).cos())+0.35*tile,
     11=>0.40*((fx*0.26).sin()+(fy*0.22).sin())+0.2*tile,
     12=>0.55*((fx-fy).abs()*0.22).cos()+0.45*smooth,
     13=>0.5*hash((x+y).div_euclid(17),y.div_euclid(8),self.seed)*2.-0.5+0.5*a*b,
     14=>0.7*((fx*0.17+fy*0.08).sin()*(fx*0.03+fy*0.4).sin())+0.3*tile,
     15=>0.58*((fx*0.31).cos()*(fy*0.33).sin())+0.42*smooth,
     16=>0.45*((fx+fy*0.23)*0.46).cos()+0.45*((fy-fx*0.12)*0.29).sin()+0.1*tile,
     _=>0.40*((fx*0.11).sin()+(fy*0.17).cos())+0.2*hash((x/2+y).div_euclid(11),y.div_euclid(7),self.seed)''')
s=s.replace('f.push(p.iter().filter(|x|x[15]>0.25 && x[16]>0.01).count()as f32/(T-1)as f32);\n f','''f.push(p.iter().filter(|x|x[15]>0.25 && x[16]>0.01).count()as f32/(T-1)as f32);
 // Additional observed appearance evidence, no class/seed input.
 let mut stats=vec![];
 for frame in c.chunks_exact(N){
  let mut sum=0.;let mut sq=0.;let mut low=0.;let mut high=0.;let mut ed=0.;
  for (i,&v) in frame.iter().enumerate(){let v=v as f32;sum+=v;sq+=v*v;low+=if v<7.{1.}else{0.};high+=if v>248.{1.}else{0.};if i%W>0{ed+=(v-frame[i-1]as f32).abs();}}
  let mu=sum/N as f32;stats.push([mu/255.,(sq/N as f32-mu*mu).max(0.).sqrt()/255.,low/N as f32,high/N as f32,ed/(N-W/2)as f32/255.]);
 }
 for j in 0..5{let a=stats.iter().map(|x|x[j]).collect::<Vec<_>>();f.push(a.iter().sum::<f32>()/T as f32);f.push(a.iter().copied().fold(f32::INFINITY,f32::min));f.push(a.iter().copied().fold(0.,f32::max));f.push(a[T-1]-a[0]);}
 f''')
# Keep actual build distinct, v1/v2 exact source remains unchanged.
m=src[src.index('#[derive(Clone)]struct Model'):src.index('type Matrix=')]
m=m.replace('MOTION-OWN-MLP-V1','MOTION-OWN-SELECTIVE-V3').replace('Some("71")','Some("91")').replace('Some("24")','Some("32")').replace('Some("5")','Some("6")').replace('read(71)','read(D)').replace('read(71*HID)','read(D*HID)')
flat=src[src.index('fn flat_hold('):src.index('fn clips_v2(')]
Path('src/bin/motion-own-selective.rs').write_text(s+m+flat)
