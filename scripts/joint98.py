"""Mixture-aware palette search and 2x2 recovery, opaque RGB only."""
import numpy as np
from scipy.spatial import cKDTree
from restore98 import lab,norm,cv2

def book(p,kind):
 p=np.asarray(p,float)
 a,b=np.triu_indices(len(p),1)
 a,b=np.repeat(a,3),np.repeat(b,3)
 t=np.tile([.25,.5,.75],len(a)//3)
 d=lab(p)[a]-lab(p)[b]
 # Luminance jumps are more conspicuous than chroma differences.
 rough=norm(d*[1.65,1,1])*np.sqrt(4*t*(1-t))
 ok=np.ones(len(t),bool) if kind=='scene' else (rough<78)&(a!=0)
 a,b,t,rough=[v[ok] for v in [a,b,t,rough]]
 rgb=p[a]+(p[b]-p[a])*t[:,None]
 penalty=1.45+rough*(.034 if kind=='scene' else .081)
 points=np.c_[lab(np.vstack([p,rgb])),np.r_[np.zeros(len(p)),penalty]]
 return cKDTree(points),a,b,t

def geometry(s,kind,policy):
 h,w=s.shape[:2];H,W=h//2,w//2
 def tile(f):return f[:H*2,:W*2].reshape(H,2,W,2,*f.shape[2:])
 edge=cv2.morphologyEx(s,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8')).max(2)>54
 if kind=='cloth':
  groups=policy[0]
  edge|=(groups!=3)&(groups!=4)
  ok=tile(groups).min((1,3))==tile(groups).max((1,3))
 else:ok=np.ones((H,W),bool)
 ok&=~tile(edge).any((1,3))
 return tile,ok

def optimize(s,p,kind,policy=None,locked=(),steps=4):
 p=np.array(p,'uint8');tile,ok=geometry(s,kind,policy)
 if not ok.any() or len(p)<2:return p,[]
 # Small deterministic sample of cell targets plus non-mixable pixels.
 def sample(x,n):return x[::max(1,(len(x)+n-1)//n)]
 rgb=sample(tile(s).mean((1,3))[ok],700)
 z=np.c_[lab(rgb),np.zeros(len(rgb))]
 other=sample(tile(s).transpose(0,2,1,3,4)[~ok].reshape(-1,3),600)
 fixed=lab(other)
 weight=(1-ok.mean())*(2 if kind=='cloth' else 1)
 free=sorted(set(range(len(p)))-set(locked))
 def score(q):
  tree,*_=book(q,kind)
  error=tree.query(z)[0]
  extra=cKDTree(lab(q)).query(fixed)[0].mean() if len(fixed) else 0
  return float(error.mean()*ok.mean()+extra*weight),error
 initial,errors=score(p);history=[]
 for step in range(steps):
  best=initial;winner=None
  # Solve unknown endpoint c from target=(c+known)/2. Use only image-derived candidates.
  targets=rgb[np.argsort(errors)[::-1][:100]]
  _,ix=np.unique(targets.astype(int)//24,axis=0,return_index=True)
  targets=targets[np.sort(ix)[:12]]
  reverse=2*targets[:,None]-p
  reverse=reverse[((reverse>=0)&(reverse<=255)).all(2)]
  candidates=np.unique(np.rint(np.vstack([targets,sample(reverse,18)])).astype('uint8'),axis=0)
  def attempt(ids,colors):
   nonlocal best,winner
   q=p.copy();q[list(ids)]=colors
   if len(set(map(tuple,q)))!=len(p):return
   cost,err=score(q)
   if cost<best-1e-5:
    best=cost;winner=(q,err,ids)
  for i in free:
   for c in candidates:attempt([i],c)
  if kind=='scene' and step==0 and len(p)<=6 and len(free)>=2:
   # Test pairs inferred simultaneously from observed midpoints around each locked color.
   from itertools import combinations
   for anchor in locked:
    observed,counts=np.unique(rgb,axis=0,return_counts=True)
    inv=2*observed[np.argsort(-counts)[:12]]-p[anchor]
    inv=inv[((inv>=-1)&(inv<=256)).all(1)]
    inv=np.clip(np.rint(inv),0,255).astype('uint8')
    inv[inv==1]=0
    inv[inv==254]=255
    for pair in combinations(inv,2):
     for ids in combinations(free,2):attempt(list(ids),pair)
  if winner is None or initial-best<.002:break
  p,errors,ids=winner
  history.append(dict(slots=ids,colors=p[ids].tolist(),before=initial,after=best))
  initial=best
 return p,history

def recover(s,p,q,base,kind,policy):
 tile,ok=geometry(s,kind,policy)
 out=base.copy()
 if not ok.any():return out,dict(cells=0,patterns=0,coverage={})
 # Inside eligible cells replace the previous pass, never stack two patterns.
 dest=tile(out).transpose(0,2,1,3)
 dest[ok]=tile(q).transpose(0,2,1,3)[ok]
 target=lab(tile(s).mean((1,3))[ok])
 err=norm(target-lab(tile(p[q]).mean((1,3))[ok]))
 tree,a,b,t=book(p,kind)
 cost,idx=tree.query(np.c_[target,np.zeros(len(target))])
 use=(idx>=len(p))&(cost+.55<err)
 ix=idx[use]-len(p)
 u,v=a[ix],b[ix]
 ranks=np.array([[0,3],[2,1]])
 y,x=np.where(ok)
 dest[y[use],x[use]]=np.where(ranks<4*t[ix,None,None],v[:,None,None],u[:,None,None])
 coverage={str(i):int(len(np.unique(ix[(u==i)|(v==i)]))) for i in range(len(p))}
 return out,dict(cells=int(use.sum()),patterns=len(np.unique(ix)),coverage=coverage,
  checker=int((t[ix]==.5).sum()),wide=int((norm(lab(p)[u]-lab(p)[v])>93).sum()))

def cloth_palette(s,p,policy):
 locked={0,*policy[1].ravel().tolist()}
 locked.update(i for i,(r,g,b) in enumerate(p.astype(int)) if g>r-20 and g>b+24)
 return optimize(s,p,'cloth',policy,locked)

