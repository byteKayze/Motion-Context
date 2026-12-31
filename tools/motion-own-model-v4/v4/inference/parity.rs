mod transfer_inference;
use std::io::Read;
fn main(){
 let args=std::env::args().skip(1).collect::<Vec<_>>();let mut f=std::fs::File::open(&args[0]).unwrap();
 let mut c=[0u8;transfer_inference::RAW_BYTES];let n=if args.len()==1{140}else{1};
 for _ in 0..n{
  f.read_exact(&mut c).unwrap();let q=transfer_inference::predict_gray6_v4(&c).unwrap();
  println!("{} {} {} {} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6}",q.label,q.abstained,q.review_required,q.trust,q.max_softmax_uncalibrated,q.scores[0],q.scores[1],q.scores[2],q.scores[3],q.scores[4],q.scores[5]);
  if args.len()>1{
    let p=args[1..].iter().map(|x|x.parse::<i64>().unwrap()).collect::<Vec<_>>();
    match transfer_inference::predict_timed_gray6_v4(&c,&p).unwrap(){
      transfer_inference::TimedPrediction::InRange(q)=>println!("timed {} {}",q.label,q.abstained),
      transfer_inference::TimedPrediction::CadenceAbstention{label,reason,..}=>println!("timed {} true {}",label,reason)
    }
  }
 }
}
