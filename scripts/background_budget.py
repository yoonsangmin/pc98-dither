"""Background-only A-E experiment. Run from repository root."""
from pathlib import Path
import json, shutil
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
from restore98 import run, palette, blur, norm, lab
from joint98 import optimize,book,geometry
root=Path('results/regions')
fee=.145 # cost per slot in sampled score units
def auto(s,p,tolerance=50):
 tile,ok=geometry(s,'scene',None)
 mix=tile(s).mean((1,3))[ok][::5]
 fixed=tile(s).transpose(0,2,1,3,4)[~ok].reshape(-1,3)[::9]
 z=np.c_[lab(mix),np.zeros(len(mix))]
 f=lab(fixed)
 def score(q):
  mixerr=book(q,'scene')[0].query(z)[0]
  direct=cKDTree(lab(q)).query(f)[0]
  return float((ok.mean()*mixerr.mean() if len(mixerr) else 0)+(1.3*(1-ok.mean())*direct.mean() if len(direct) else 0)+fee*tolerance/50*len(q)),direct
 L=lab(p)
 locks=sorted(set(map(int,[L[:,0].argmin(),L[:,0].argmax(),L[:,2].argmax(),L[:,2].argmin()])))
 # On sparse inputs locking every extreme would prevent any joint substitution.
 # Protect high contrast details through the edge loss instead.
 if len(p)<=6:locks=[]
 keep={tuple(p[i]) for i in locks}
 q=p.copy();log=[]
 while len(q)>max(2,len(locks)):
  start=score(q)[0]
  trials=[(score(np.delete(q,i,0))[0],i) for i,c in enumerate(q) if tuple(c) not in keep]
  best,i=min(trials)
  if best>=start:break
  log.append(dict(drop=q[i].tolist(),before=start,after=best))
  q=np.delete(q,i,0)
 # Reinvest in high-error edge colors only if worth the extra slot.
 while len(fixed) and len(q)<len(p):
  start,err=score(q)
  samples=fixed[err>=np.percentile(err,85)]
  bins,count=np.unique(samples//24,axis=0,return_counts=True)
  choices=[np.median(samples[((samples//24)==b).all(1)],0).round().astype('uint8') for b in bins[np.argsort(-count)[:24]]]
  choices+=list(p)
  best,i=min((score(np.vstack([q,c]))[0],i) for i,c in enumerate(choices))
  if best>=start:break
  q=np.vstack([q,choices[i]])
  log.append(dict(add=choices[i].tolist(),before=start,after=best))
 assert keep<=set(map(tuple,q))
 from shared_inks import reduce_shared
 q,shared=reduce_shared(s,q,keep,tolerance)
 assert keep<=set(map(tuple,q))
 return q,dict(start=len(p),saved=len(p)-len(q),shared=shared,protected=p[locks].tolist(),fee=fee,steps=log)
