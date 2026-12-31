#!/usr/bin/env python3
"""Experimental pair comparison. NEVER a release gate or human aesthetics score."""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image
from train import features
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("first",type=Path);p.add_argument("second",type=Path);p.add_argument("--weights",type=Path,default=Path(__file__).with_name("weights.json"));a=p.parse_args()
 def image(path):
  if path.is_symlink() or not path.is_file() or path.suffix.lower()!=".png" or path.stat().st_size>8*1024*1024:raise ValueError("bounded local PNG only")
  with Image.open(path) as im:
   if im.width*im.height>8_294_400:raise ValueError("pixel cap")
   return im.convert("RGB")
 a1,a2=image(a.first),image(a.second)
 w=json.loads(a.weights.read_text());f=features(a1)-features(a2)
 margin=float(((f-np.array(w["mean"]))/np.array(w["scale"]))@np.array(w["coef"])+w["intercept"])
 t=w["threshold"];label="unknown" if t is None or abs(margin)<t else ("first" if margin>0 else "second")
 print(json.dumps({"experimental_relative_preference":label,"margin":margin,"threshold":t,"release_gate":"disabled","review_required":True,"note":"Synthetic layout perturbations only; held-out generalization RED. Not human aesthetics or semantic evaluation."}))
if __name__=="__main__":main()
