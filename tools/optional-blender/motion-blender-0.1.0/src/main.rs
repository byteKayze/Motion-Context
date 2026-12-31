// SPDX-License-Identifier: GPL-3.0-or-later
//! Standalone Linux adapter; no arbitrary script, blend file, asset, or shell input.
use serde::{Deserialize, Serialize};
use serde_json::{Value,json};
use std::ffi::OsStr;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::os::unix::process::CommandExt;
use std::path::{Component, Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool,AtomicU64,Ordering};
use std::thread;
use std::time::{Duration,Instant};

type R<T>=Result<T,String>;
const DRIVER:&str=include_str!("driver.py");
const PLAN_MAX:u64=64*1024;
const PIXEL_SAMPLE_MAX:u64=160_000_000;
const OUTPUT_MAX:u64=64*1024*1024;
const TIME_LIMIT:Duration=Duration::from_secs(60);
static CANCEL:AtomicBool=AtomicBool::new(false);
static SEQ:AtomicU64=AtomicU64::new(0);

#[derive(Debug,Clone,Copy,Serialize,Deserialize)]
#[serde(rename_all="snake_case")]
enum Kind { Rect,Circle }
#[derive(Debug,Clone,Copy,Serialize,Deserialize)]
#[serde(rename_all="snake_case")]
enum Ease { Linear,CubicIn,CubicOut,CubicInOut,QuintOut }
fn one()->f64{1.0}
fn samples_default()->u64{4}
#[derive(Debug,Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
struct Layer{
 kind:Kind,color:String,width:f64,height:f64,x0:f64,y0:f64,x1:f64,y1:f64,start_ms:u64,end_ms:u64,easing:Ease,
 #[serde(default)]radius:f64,
 #[serde(default="one")]scale_from:f64,
 #[serde(default="one")]scale_to:f64,
 #[serde(default)]rotation_from_deg:f64,
 #[serde(default)]rotation_to_deg:f64,
}
#[derive(Debug,Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
struct Plan{
 width:u64,height:u64,fps:u64,duration_ms:u64,background:String,layers:Vec<Layer>,
 #[serde(default="samples_default")]samples:u64,
}
fn bounds(v:f64,lo:f64,hi:f64)->bool{v.is_finite()&&v>=lo&&v<=hi}
fn hex(s:&str)->bool{s.len()==7&&s.starts_with('#')&&s.as_bytes()[1..].iter().all(u8::is_ascii_hexdigit)}
impl Plan{
 fn frames(&self)->u64{self.duration_ms*self.fps/1000}
 fn validate(&self)->R<()>{
  if !(64..=1280).contains(&self.width)||!(64..=1280).contains(&self.height)||self.width%2!=0||self.height%2!=0||self.width*self.height>1280*720{return Err("even canvas 64..1280, at most 921600 pixels".into())}
  if !(12..=60).contains(&self.fps)||!(100..=5000).contains(&self.duration_ms)||self.duration_ms*self.fps%1000!=0||!(1..=120).contains(&self.frames()){return Err("12..60fps, 100..5000ms, exact 1..120 frames required".into())}
  if ![4,8,16].contains(&self.samples)||self.width*self.height*self.frames()*self.samples>PIXEL_SAMPLE_MAX{return Err("samples must be 4/8/16 and plan <=160M pixel-samples".into())}
  if !hex(&self.background)||!(1..=12).contains(&self.layers.len()){return Err("background #RRGGBB and 1..12 layers required".into())}
  let (w,h)=(self.width as f64,self.height as f64);
  for x in &self.layers{
   if !hex(&x.color)||!bounds(x.width,1.,2.*w)||!bounds(x.height,1.,2.*h)||!bounds(x.radius,0.,x.width.min(x.height)/2.)||
    !bounds(x.x0,-2.*w,3.*w)||!bounds(x.x1,-2.*w,3.*w)||!bounds(x.y0,-2.*h,3.*h)||!bounds(x.y1,-2.*h,3.*h)||
    !bounds(x.scale_from,0.1,3.)||!bounds(x.scale_to,0.1,3.)||!bounds(x.rotation_from_deg,-720.,720.)||!bounds(x.rotation_to_deg,-720.,720.)||
    x.start_ms>=x.end_ms||x.end_ms>self.duration_ms{return Err("invalid bounded layer geometry/pose/time/color".into())}
   if matches!(x.kind,Kind::Circle)&&((x.width-x.height).abs()>1e-6||x.radius!=0.){return Err("circle requires equal width/height and radius omitted/zero".into())}
  }
  Ok(())
 }
}
fn check_cancel()->R<()>{if CANCEL.load(Ordering::Relaxed){Err("render cancelled".into())}else{Ok(())}}
extern "C" fn handle_signal(_:libc::c_int){CANCEL.store(true,Ordering::Relaxed);}
fn signals()->R<()>{
 // Only an atomic flag is set in the signal handler; cleanup occurs in main.
 unsafe {
  if libc::signal(libc::SIGINT,handle_signal as *const () as libc::sighandler_t)==libc::SIG_ERR||
     libc::signal(libc::SIGTERM,handle_signal as *const () as libc::sighandler_t)==libc::SIG_ERR{return Err("could not install interrupt handler".into())}
 }
 Ok(())
}
fn relative<'a>(p:&'a Path,extension:&str)->R<Vec<&'a OsStr>> {
 if p.as_os_str().is_empty()||p.extension()!=Some(OsStr::new(extension)){return Err(format!("explicit relative .{extension} path required"))}
 let mut parts=Vec::new();
 // Reject textual dot segments before Path::components normalizes them.
 let p_text=p.to_str().ok_or("path must be UTF-8")?;
 if p_text.contains('\\')||p_text.contains(':')||p_text.contains('%')||p_text.split('/').any(|s|s.is_empty()||s=="."||s==".."||s.chars().any(char::is_control)){return Err("unsafe path component".into())}
 for c in p.components(){match c{Component::Normal(s)=>parts.push(s),_=>return Err("unsafe path component".into())}}
 if parts.is_empty(){return Err("empty path".into())}
 Ok(parts)
}
fn safe_path(root:&Path,rel:&Path,extension:&str,dest:bool)->R<PathBuf> {
 let parts=relative(rel,extension)?;
 let mut path=root.to_path_buf();
 for (i,c) in parts.iter().enumerate(){
  path.push(c);
  let final_part=i+1==parts.len();
  match fs::symlink_metadata(&path){
   Ok(metadata)=>{
    if metadata.file_type().is_symlink(){return Err("symlink path rejected".into())}
    if final_part{
     if dest{return Err("output already exists (never overwrite)".into())}
     if !metadata.is_file(){return Err("input must be a regular file".into())}
    }else if !metadata.is_dir(){return Err("path parent is not a directory".into())}
   }
   Err(e) if final_part&&dest&&e.kind()==std::io::ErrorKind::NotFound=>(),
   Err(_)=>return Err("path unavailable".into())
  }
 }
 Ok(path)
}
fn read_plan(path:&Path)->R<Plan>{
 // O_NOFOLLOW protects final path element; authorized root must not be
 // concurrently restructured by an adversary (see README).
 let f=OpenOptions::new().read(true).custom_flags(libc::O_NOFOLLOW|libc::O_NONBLOCK).open(path).map_err(|e|format!("input open: {e}"))?;
 if !f.metadata().map_err(|e|e.to_string())?.is_file(){return Err("input not regular".into())}
 let mut raw=Vec::new();f.take(PLAN_MAX+1).read_to_end(&mut raw).map_err(|e|format!("input read: {e}"))?;
 if raw.len()as u64>PLAN_MAX{return Err("plan exceeds 64KiB".into())}
 let p:Plan=serde_json::from_slice(&raw).map_err(|e|format!("strict JSON: {e}"))?;
 p.validate()?;Ok(p)
}
struct Temp(PathBuf);
impl Temp{
 fn new(parent:&Path)->R<Self>{
  for _ in 0..64{
   let path=parent.join(format!(".motion-blender-{}-{}",std::process::id(),SEQ.fetch_add(1,Ordering::Relaxed)));
   match fs::DirBuilder::new().mode(0o700).create(&path){
    Ok(())=>return Ok(Self(path)),
    Err(e) if e.kind()==std::io::ErrorKind::AlreadyExists=>continue,
    Err(e)=>return Err(format!("temp directory: {e}"))
   }
  }
  Err("could not allocate private directory".into())
 }
}
impl Drop for Temp{fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}
fn write_new(path:&Path,data:&[u8])->R<()>{
 let mut f=OpenOptions::new().create_new(true).write(true).mode(0o600).open(path).map_err(|e|e.to_string())?;
 f.write_all(data).map_err(|e|e.to_string())
}
fn drain(mut pipe:impl Read)->Vec<u8>{
 let mut out=Vec::new();let mut b=[0u8;4096];
 loop{match pipe.read(&mut b){
  Ok(0)|Err(_)=>break,
  Ok(n)=>{out.extend_from_slice(&b[..n]);if out.len()>16384{out.drain(..out.len()-16384);}}
 }}
 out
}
fn process(temp:&Path,exe:&str,args:&[&OsStr],deadline:Instant)->R<Vec<u8>>{
 check_cancel()?;
 if Instant::now()>=deadline{return Err("render timed out".into())}
 let mut child=Command::new(exe).args(args).current_dir(temp)
  .env_clear().env("PATH","/usr/bin:/bin").env("HOME",temp).env("TMPDIR",temp)
  .env("XDG_CONFIG_HOME",temp.join("config")).env("XDG_CACHE_HOME",temp.join("cache"))
  .env("BLENDER_USER_CONFIG",temp.join("config")).env("BLENDER_USER_SCRIPTS",temp.join("scripts"))
  .env("BLENDER_USER_DATAFILES",temp.join("datafiles"))
  .env("OMP_NUM_THREADS","2").env("OPENBLAS_NUM_THREADS","2").env("MKL_NUM_THREADS","2")
  .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped())
  .process_group(0).spawn().map_err(|e|format!("{exe}: {e}"))?;
 eprintln!("started {} pid={}", Path::new(exe).file_name().unwrap_or_default().to_string_lossy(), child.id());
 let out=child.stdout.take().unwrap();let err=child.stderr.take().unwrap();
 let a=thread::spawn(move||drain(out));let b=thread::spawn(move||drain(err));
 let status=loop{
  match child.try_wait(){Ok(Some(s))=>break Ok(s),Ok(None)=>(),Err(e)=>break Err(format!("child wait: {e}"))}
  if CANCEL.load(Ordering::Relaxed)||Instant::now()>=deadline{
   break Err(if CANCEL.load(Ordering::Relaxed){"render cancelled".into()}else{"render timed out".into()})
  }
  thread::sleep(Duration::from_millis(10));
 };
 if status.is_err(){
  // Child has a new process group. Kill only that group, then reap.
  unsafe{libc::kill(-(child.id() as i32),libc::SIGKILL);}
  let _=child.wait();
 }
 let out=a.join().map_err(|_|"stdout reader failed")?;
 let stderr=b.join().map_err(|_|"stderr reader failed")?;
 if !status?.success(){
  let detail=if stderr.is_empty(){&out}else{&stderr};
  let detail=String::from_utf8_lossy(detail);
  return Err(format!("{exe} failed: {}",detail.chars().rev().take(500).collect::<String>().chars().rev().collect::<String>()));
 }
 Ok(out)
}
fn args<'a>(v:&[&'a str])->Vec<&'a OsStr>{v.iter().copied().map(OsStr::new).collect()}
fn render(p:&Plan,dest:&Path)->R<Value>{
 let start=Instant::now();let deadline=start+TIME_LIMIT;
 let temp=Temp::new(dest.parent().ok_or("output parent")?)?;
 let t=&temp.0;
 let plan=t.join("plan.json");let script=t.join("driver.py");let frames=t.join("frames");
 fs::create_dir(&frames).map_err(|e|e.to_string())?;
 write_new(&plan,&serde_json::to_vec(p).map_err(|e|e.to_string())?)?;
 write_new(&script,DRIVER.as_bytes())?;
 // No caller-supplied flags, interpreter, script or paths in the Blender plan.
 let mut a=args(&["--background","--factory-startup","--disable-autoexec","--offline-mode","--threads","2","--python-exit-code","17","--python"]);
 a.extend([script.as_os_str(),OsStr::new("--"),plan.as_os_str(),frames.as_os_str()]);
 process(t,"/usr/bin/blender",&a,deadline)?;
 let blender_seconds=start.elapsed().as_secs_f64();
 for i in 0..p.frames(){
  let path=frames.join(format!("frame{i:04}.png"));
  let meta=fs::symlink_metadata(path).map_err(|_|"missing Blender frame")?;
  if !meta.is_file()||meta.len()==0||meta.len()>8*1024*1024{return Err("invalid Blender frame".into())}
 }
 if fs::read_dir(&frames).map_err(|e|e.to_string())?.count()!=p.frames()as usize{return Err("unexpected frame count".into())}
 let mp4=t.join("render.mp4");let pattern=frames.join("frame%04d.png");
 let fps=p.fps.to_string();let n=p.frames().to_string();
 let mut a=args(&["-hide_banner","-loglevel","error","-nostdin","-n","-protocol_whitelist","file,pipe","-threads","2","-framerate",&fps,"-start_number","0","-i"]);
 a.push(pattern.as_os_str());
 a.extend(args(&["-map","0:v:0","-frames:v",&n,"-an","-c:v","libx264","-preset","fast","-crf","18","-pix_fmt","yuv420p","-threads","2","-filter_threads","2","-map_metadata","-1","-movflags","+faststart"]));
 a.push(mp4.as_os_str());
 process(t,"/usr/bin/ffmpeg",&a,deadline)?;
 let size=fs::metadata(&mp4).map_err(|_|"missing encoded output")?.len();
 if size==0||size>OUTPUT_MAX{return Err("invalid output size".into())}
 let mut a=args(&["-v","error","-protocol_whitelist","file,pipe","-threads","2","-count_frames","-show_entries","stream=codec_type,width,height,avg_frame_rate,nb_read_frames:format=duration","-of","json","-i"]);
 a.push(mp4.as_os_str());
 let raw=process(t,"/usr/bin/ffprobe",&a,deadline)?;
 let v:Value=serde_json::from_slice(&raw).map_err(|e|format!("probe JSON: {e}"))?;
 let stream=v["streams"].as_array().filter(|a|a.len()==1).ok_or("expected exactly one silent video stream")?;
 let s=&stream[0];let fps_ok=s["avg_frame_rate"].as_str().and_then(|f| f.split_once('/')).and_then(|(a,b)|Some((a.parse::<u64>().ok()?,b.parse::<u64>().ok()?))).is_some_and(|(a,b)|b>0&&a==p.fps*b);
 let duration=v["format"]["duration"].as_str().and_then(|s|s.parse::<f64>().ok()).filter(|x|x.is_finite()).ok_or("invalid duration")?;
 if s["codec_type"]!="video"||s["width"].as_u64()!=Some(p.width)||s["height"].as_u64()!=Some(p.height)||!fps_ok||s["nb_read_frames"].as_str().and_then(|x|x.parse::<u64>().ok())!=Some(p.frames())||(duration-p.duration_ms as f64/1000.).abs()>0.002{return Err("encoded output does not match plan".into())}
 check_cancel()?;
 fs::hard_link(&mp4,dest).map_err(|e|format!("atomic output create failed; existing output untouched: {e}"))?;
 Ok(json!({"backend":"Blender Cycles CPU / silent opaque shape scene","samples":p.samples,"threads":2,"width":p.width,"height":p.height,"fps":p.fps,"frames":p.frames(),"duration_ms":p.duration_ms,"size_bytes":size,"blender_seconds":blender_seconds,"total_seconds":start.elapsed().as_secs_f64(),"no_overwrite":true}))
}
fn cli()->R<()> {
 signals()?;
 let argv:Vec<_>=std::env::args_os().skip(1).collect();
 if argv.len()==1&&argv[0]=="--help"{
  println!("motion-blender validate ROOT PLAN.json\nmotion-blender render ROOT PLAN.json OUT.mp4");return Ok(())
 }
 if !(argv.len()==3&&argv[0]=="validate"||argv.len()==4&&argv[0]=="render"){return Err("usage: motion-blender validate ROOT PLAN.json | render ROOT PLAN.json OUT.mp4".into())}
 let root=fs::canonicalize(Path::new(&argv[1])).map_err(|_|"root unavailable")?;
 if root.to_str().is_none_or(|s|s.contains('%')){return Err("root must be UTF-8 without % (image sequence patterns)".into())}
 if !root.is_dir(){return Err("root is not directory".into())}
 let path=safe_path(&root,Path::new(&argv[2]),"json",false)?;
 let p=read_plan(&path)?;
 let out=if argv[0]=="validate"{
  json!({"valid":true,"width":p.width,"height":p.height,"fps":p.fps,"frames":p.frames(),"duration_ms":p.duration_ms,"samples":p.samples,"pixel_samples":p.width*p.height*p.frames()*p.samples})
 }else{
  let dest=safe_path(&root,Path::new(&argv[3]),"mp4",true)?;
  render(&p,&dest)?
 };
 println!("{out}");Ok(())
}
fn main(){if let Err(e)=cli(){eprintln!("{e}");std::process::exit(if CANCEL.load(Ordering::Relaxed){130}else{1})}}

#[cfg(test)]
mod tests {
 use super::*;

 #[test]
 fn subprocess_deadline_reaps() {
  let temp=Temp::new(Path::new("/tmp")).unwrap();
  let start=Instant::now();
  let result=process(&temp.0,"/usr/bin/sleep",&[OsStr::new("10")],start+Duration::from_millis(100));
  assert_eq!(result.unwrap_err(),"render timed out");
  assert!(start.elapsed()<Duration::from_secs(2));
 }

 #[test]
 fn strict_bounds_and_no_unknown_inputs(){
  let s=include_str!("../demo/compare.json");
  let p:Plan=serde_json::from_str(s).unwrap();
  p.validate().unwrap();
  let v=s.replacen("\"samples\": 4","\"samples\": 4,\"samples\": 4",1);
  assert!(serde_json::from_str::<Plan>(&v).is_err());
  assert!(relative(Path::new("x/../y.mp4"),"mp4").is_err());
  assert!(relative(Path::new("x%04d/y.mp4"),"mp4").is_err());
 }
}
