"""Recover shared endpoints from observed mixtures. No preset RGB anchors."""
import itertools
import numpy as np
from scipy.spatial import cKDTree
from joint98 import book,lab,norm,geometry

def proposals(p,locked):
 # Three observed midpoints m,n,o imply endpoints m+n-o, m+o-n, n+o-m.
 # Also invert mixtures around one retained endpoint at several coverage levels.
 c=p.astype(float)
 free=[i for i in range(len(c)) if tuple(p[i]) not in locked]
 seen=set()
 for i,j,k in itertools.combinations(free,3):
  rest=np.delete(p,[i,j,k],axis=0)
  if not len(rest):continue
  mids=c[[i,j,k]]
  triangle=mids.sum(0)-2*mids
  for anchor in rest:
   if norm(triangle-anchor).min()>14:continue
   trial=np.delete(triangle,norm(triangle-anchor).argmin(),axis=0)
   # A rounded 8-bit midpoint can be one step off at the gamut boundary.
   trial[trial<=1]=np.minimum(trial[trial<=1],0)
   trial[trial>=254]=np.maximum(trial[trial>=254],255)
   if trial.min()<-3 or trial.max()>258:continue
   q=np.vstack([rest,np.clip(trial,0,255).round().astype('uint8')])
   if len(np.unique(q,axis=0))!=len(q):continue
   key=q.tobytes()
   if key not in seen:
    seen.add(key);yield q
 # Replace two tones by a single shared endpoint if both can be reconstructed.
 for i,j in itertools.combinations(free,2):
  rest=np.delete(p,[i,j],axis=0)
  if not len(rest):continue
  def invert(v):
   z=(rest+(v-rest)*np.array([2,4/3,4])[:,None,None]).reshape(-1,3)
   return z[((z>=-2)&(z<=257)).all(1)]
  a,b=invert(c[i]),invert(c[j])
  if not len(a) or not len(b):continue
  gaps=norm(a[:,None]-b)
  u,v=np.unravel_index(gaps.argmin(),gaps.shape)
  if gaps[u,v]>6:continue
  new=np.clip((a[u]+b[v])/2,0,255).round().astype('uint8')
  if not (rest==new).all(1).any():yield np.vstack([rest,new])

def reduce_shared(s,p,protected,tolerance=50):
 tile,ok=geometry(s,'scene',None)
 if not ok.any() or len(p)<3:return p,[]
 def sample(a):return a[::max(1,(len(a)+1999)//2000)]
 targets=lab(sample(tile(s).mean((1,3))[ok]))
 edges=lab(sample(tile(s).transpose(0,2,1,3,4)[~ok].reshape(-1,3)))
 def cost(q):
  tree,*_=book(q,'scene')
  # Estimate recoverable colors with the same visibility threshold as rendering.
  e,idx=tree.query(np.c_[targets,np.zeros(len(targets))])
  direct=cKDTree(lab(q))
  raw=direct.query(targets)[0]
  mixed=(idx>=len(q))&(e+.55<raw)
  approx=norm(tree.data[idx,:3]-targets)+.12*tree.data[idx,3]
  value=np.where(mixed,approx,raw).mean()*ok.mean()
  if len(edges):value+=1.3*(1-ok.mean())*direct.query(edges)[0].mean()
  return float(value)
 q=p.copy();base=cost(q);log=[]
 while len(q)>2:
  best=None
  for trial in proposals(q,protected):
   val=cost(trial)
   if best is None or val<best[0]:best=val,trial
  if best is None or best[0]>base+2.5*tolerance/50 or best[0]>cost(q)+2.25*tolerance/50:break
  val,nxt=best
  log.append(dict(removed=[c.tolist() for c in q if not (c==nxt).all(1).any()],
                  inferred=[c.tolist() for c in nxt if not (c==q).all(1).any()],cost=val))
  q=nxt
 return q,log
