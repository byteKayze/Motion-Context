mod rgb_inference;
fn main(){
 let a=std::env::args().skip(1).collect::<Vec<_>>();
 let c=std::fs::read(&a[0]).expect("RGB");let pts=a[1..].iter().map(|x|x.parse::<i64>().unwrap()).collect::<Vec<_>>();
 match rgb_inference::predict_timed_rgb6_v5(&c,&pts).unwrap(){
  rgb_inference::TimedPrediction::InRange(q)=>println!("{} {} {} {} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6}",q.label,q.abstained,q.review_required,q.trust,q.max_softmax_uncalibrated,q.scores[0],q.scores[1],q.scores[2],q.scores[3],q.scores[4],q.scores[5],q.scores[6]),
  rgb_inference::TimedPrediction::CadenceAbstention{label,reason,..}=>println!("{} true {}",label,reason)
 }
}
