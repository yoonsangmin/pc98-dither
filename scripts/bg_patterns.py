"""Offline background recovery with the verified Pixelglade brush masks."""
from collections import defaultdict
import numpy as np
from scipy.spatial import cKDTree
from restore98 import lab,norm,cv2
from pg_tiles import tiles
from bg_kernels import EXTRA,kernel

FAMILIES={'auto':range(1,16),'pg':range(1,16),'stripe':range(16,22),'diagonal':range(22,26),'checker':[1,13]}
BAYER=np.array([[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]])
def settings(o):
 mode=o.get('pattern','pg')
 tol=o.get('tolerance',50);vis=o.get('visibility',50)
 size=o.get('grid',0)
 if mode not in [*EXTRA,*FAMILIES,'legacy','bayer','plain',*['pg'+str(i) for i in tiles]]:raise ValueError('pattern')
 if type(size)!=int or size not in (0,2,4):raise ValueError('grid')
 if not all(type(v)==int and 0<=v<=100 for v in [tol,vis]):raise ValueError('slider')
 return mode,size,tol,vis

def library(mode,size):
 if mode=='bayer':return [('b'+str(i),BAYER<i) for i in range(1,16)]
 if mode.startswith('pg') and mode!='pg':return [(mode,tiles[int(mode[2:])])]
 entries=[('pg'+str(i),tiles[i]) for i in FAMILIES[mode]]
 if mode=='auto':
  entries=[(k,t) for k,t in entries if 4%max(t.shape)==0]
  if size!=2:entries+=[('b7',BAYER<7)]
  if size==4:entries.insert(0,('pg1',np.tile(tiles[1],(2,2))))
 if mode in ('pg','auto') and size:entries=[(k,t) for k,t in entries if max(t.shape)==size]
 return entries

def recover_patterns(s,p,plain,mode,size,tol,vis,mask=None,trace=None):
 if mode in EXTRA:return kernel(s,p,plain,mode,tol,vis,mask)
 region=mask
 # Masks repeat on a global grid. Each square contains complete periods.
 h,w=plain.shape
 edge=cv2.morphologyEx(s,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8')).max(2)>54
 out=plain.copy()
 if mode=='plain':return out,dict(changed=0,brushes={},fine=0)
 groups=defaultdict(list)
 for label,t in library(mode,size):
  n=max(t.shape)
  groups[n].append((label,np.tile(t,(n//t.shape[0],n//t.shape[1]))))
 labelmap=np.zeros((h,w),np.uint8);labels=[''];fine=np.zeros((h,w),bool)
 L=lab(p);u,v=np.triu_indices(len(p),1)
 diff=norm((L[u]-L[v])*[1.65,1,1])
 # All color pairs at all densities, including the complement.
 for n,entries in sorted(groups.items()):
  H,W=h//n,w//n
  def block(a):return a[:H*n,:W*n].reshape(H,n,W,n,*a.shape[2:]).swapaxes(1,2)
  valid=~block(edge).any((2,3))
  if region is not None:valid&=block(region).all((2,3))
  if not valid.any() or not len(u):continue
  cells=block(s)[valid].astype('f')
  target=lab(cells.mean((1,2)))
  current=block(out)[valid]
  err=norm(target-lab(p[current].mean((1,2))))
  # Prefer the existing smaller pattern if its residual is low.
  threshold=0.45 if n==min(groups) else 1.5+(100-tol)*.035
  by_density=defaultdict(list)
  for label,mask in entries:
   for m in ((mask,) if mask.mean()==.5 else (mask,~mask)):
    if not any(np.array_equal(m,old) for _,old in by_density[int(m.sum())]):
     by_density[int(m.sum())].append((label,m))
  # Order the masks so a 50% checker wins ties on smooth areas.
  counts=np.array(sorted(by_density))
  t=counts[:,None,None]/(n*n)
  colors=lab((p[u].astype(float)*(1-t)+p[v]*t).reshape(-1,3))
  penalty=(1.45+(.034*diff[None,:])*np.sqrt(4*t[:,:,0]*(1-t[:,:,0])))*(1.65-.013*vis)
  cost,idx=cKDTree(np.c_[colors,penalty.ravel()]).query(np.c_[target,np.zeros(len(err))])
  residual=norm(target-colors[idx])
  # Tolerance limits permitted color mismatch, never accept a net loss.
  prior=err
  if n>min(groups):
   # A previous mix has its own texture cost. Compare both on the same scale.
   prior_ink=block(labelmap)[valid]>0
   values=L[current]*[1.65,1,1]
   scatter=2*norm(values.std((1,2)))
   charge=(1.45+.034*scatter)*(1.65-.013*vis)*prior_ink.mean((1,2))
   prior=np.hypot(err,charge)
  use=(err>threshold)&(cost+.55<prior)&(residual<=2+.3*tol)&(residual<err-.55)
  if not use.any():continue
  y,x=np.where(valid)
  # Pick among equal-density brush shapes using agreement with source detail.
  for j,c in enumerate(counts):
   rows=np.flatnonzero(use&(idx//len(u)==j))
   if not len(rows):continue
   a,b=u[idx[rows]%len(u)],v[idx[rows]%len(u)]
   masks=by_density[c]
   delta=(p[b].astype('f')-p[a])[:,None,None,:]
   detail=((cells[rows]-cells[rows].mean((1,2),keepdims=True))*delta).sum(3)
   affinity=np.stack([(detail*m).mean((1,2)) for _,m in masks],1)
   win=affinity.argmax(1)
   for mi,(name,mask) in enumerate(masks):
    good=win==mi
    if not good.any():continue
    r=rows[good];yy,xx=y[r],x[r]
    if name not in labels:labels.append(name)
    block(out)[yy,xx]=np.where(mask,b[good,None,None],a[good,None,None])
    block(labelmap)[yy,xx]=labels.index(name)
    block(fine)[yy,xx]=n==4 and c%4!=0
 if trace is not None:trace.update(ids=labelmap,names=labels)
 assert np.array_equal(out[edge],plain[edge])
 return out,dict(changed=int((out!=plain).sum()),brushes={labels[i]:int((labelmap==i).sum()) for i in range(1,len(labels)) if (labelmap==i).any()},fine=int(fine.sum()))

