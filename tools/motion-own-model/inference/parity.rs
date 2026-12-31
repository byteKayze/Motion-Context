mod selective_inference;
use std::io::Read;
fn main(){
 let p=std::env::args().nth(1).expect("gray dataset");let mut f=std::fs::File::open(p).unwrap();
 let mut c=[0u8;selective_inference::RAW_BYTES];for _ in 0..140{
  f.read_exact(&mut c).unwrap();let q=selective_inference::predict_gray6(&c).unwrap();
  println!("{} {} {} {} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6}",q.label,q.abstained,q.review_required,q.trust,q.max_softmax_uncalibrated,q.scores[0],q.scores[1],q.scores[2],q.scores[3],q.scores[4],q.scores[5]);
 }
}
