"""Offline, opaque RGB artwork. No semantic masks or inference. Run from project root."""
import argparse,json,time
from pathlib import Path
import numpy as np,cv2
from scipy.spatial import cKDTree
from PIL import Image
from pg_tiles import tiles
cv2.setNumThreads(3)
def lab(a):
 if not a.size:return a.astype('f')
 return cv2.cvtColor(np.ascontiguousarray(a.reshape(-1,1,3),np.float32)/255,cv2.COLOR_RGB2Lab).reshape(a.shape)
def norm(a):return np.linalg.norm(a,axis=-1)
def palette(rgb,limit):
 # Learn centers on a compressed histogram, temper very frequent colors.
 v=rgb.reshape(-1,3).astype(np.int32)
 code=(v[:,0]>>3)*1024+(v[:,1]>>3)*32+(v[:,2]>>3)
 h=np.bincount(code);ix=h>0
 z=np.stack([np.bincount(code,weights=c)[ix]/h[ix] for c in v.T],1)
 l=lab(z);wt=h[ix]**.79
 centers=[z[wt.argmax()]]
 for k in range(1,limit):
  e,j=cKDTree(lab(np.array(centers))).query(l)
  score=e**2*wt**.55
  if len(centers)>=len(z) or np.max(e)<9 or np.sum(wt[e>9])<wt.sum()*.002:break
  centers.append(z[score.argmax()])
  for _ in range(6):
   e,j=cKDTree(lab(np.array(centers))).query(l)
   centers=[np.average(z[j==i],axis=0,weights=wt[j==i]) if np.any(j==i) else c for i,c in enumerate(centers)]
 p=np.unique(np.rint(centers).astype('uint8'),axis=0)
 p=p[np.argsort(lab(p)[:,0])]
 if p[0].max()<10:p[0]=0
 return p
def blur(a):return cv2.GaussianBlur(a.astype('f'),(0,0),1.15)
def skin_shadow(orig,face):
 """Infer limb-like skin regions from face samples, independent of pose and slot order."""
 light=orig[...,0]
 mask=np.zeros(light.shape,bool)
 if face is None or face.sum()<12:return mask
 ref=np.median(orig[face],axis=0)
 close=norm(orig-ref)<23
 n,labels,stats,_=cv2.connectedComponentsWithStats(close.astype('uint8'))
 # Exclude connected cheeks and neck even when ink splits the face.
 pad=max(1,round(np.ptp(np.where(face)[0])*.6))
 near=cv2.dilate(face.astype('uint8'),np.ones((2*pad+1,2*pad+1),'uint8'))
 excluded=set(np.unique(labels[near>0]))
 for i in range(1,n):
  x,y,w,h,area=stats[i]
  if i in excluded or area<max(40,light.size*.00075) or max(w,h)<1.45*min(w,h):continue
  if min(w,h)<max(5,min(light.shape)*.03):continue
  sl=np.s_[y:y+h,x:x+w]
  part=labels[sl]==i
  v=light[sl]
  lo,hi=np.percentile(v[part],[15,85])
  if lo<ref[0]-13 or hi<ref[0]-3:continue
  # Estimate the dark band in each component separately. Preserve the light
  # side of the edge and skip extended gradients without a flat interior.
  shade=part&(v<=max(ref[0]-2,lo+.55*(hi-lo)))
  def sums(a):return cv2.boxFilter(a.astype('f'),-1,(7,7),normalize=False,borderType=cv2.BORDER_CONSTANT)
  count=sums(shade)
  den=np.maximum(count,1)
  mean=sums(v*shade)/den
  var=sums(v*v*shade)/den-mean*mean
  stable=shade&(count>=9)&(var<2.5**2)&(abs(v-mean)<4)
  mask[sl]|=shade&(cv2.dilate(stable.astype('uint8'),np.ones((5,5),'uint8'))>0)
 return mask

def run(path,d,limit=16,restore=1,texture=.45,protect=None,fixed=None,anchors=None,joint=None,face=None,allowed=None,mixed_only=False):
 t=time.time()
 if not mixed_only:d.mkdir(exist_ok=True,parents=True)
 im=path if mixed_only else Image.open(path)
 if im.convert('RGBA').getchannel('A').getextrema()!=(255,255):raise ValueError('opaque sources only')
 rgb=np.array(im.convert('RGB'));h,w=rgb.shape[:2]
 p=palette(rgb,limit) if fixed is None else np.asarray(fixed,dtype=np.uint8);assert 1<=len(p)<=limit;L=lab(p)
 orig=lab(rgb);_,q=cKDTree(L).query(orig,workers=4);q=q.astype('uint8')
 if allowed is not None:
  assert allowed.shape==(h,w,len(p)) and allowed.dtype==bool and allowed.any(axis=2).all()
  bad=~np.take_along_axis(allowed,q[...,None],2)[...,0]
  if bad.any():
   costs=norm(orig[bad][:,None,:]-L)
   q[bad]=np.where(allowed[bad],costs,np.inf).argmin(1)
 soft=cv2.bilateralFilter(rgb,7,27,3)
 edge=cv2.morphologyEx(rgb,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8')).max(2)>54
 variation=cv2.morphologyEx(soft,cv2.MORPH_GRADIENT,np.ones((9,9),'uint8')).max(2)
 flat=variation<9
 block=flat|edge|(q==0)
 if protect:
  mask=np.asarray(Image.open(protect).convert('L'));assert mask.shape==q.shape
  block|=mask>127
 # All 4 pixels must be eligible. Score real original and quantized cell averages.
 hh,ww=h//2,w//2
 def cell(a):return a[:hh*2,:ww*2].reshape(hh,2,ww,2,*a.shape[2:])
 ok=~cell(block).any((1,3))
 y,x=np.where(ok);y*=2;x*=2
 if mixed_only and not len(x):return q,q.copy()
 target=lab(cell(rgb).mean((1,3))[ok]);plain=lab(cell(p[q]).mean((1,3))[ok])
 err=norm(target-plain)
 hue=(np.degrees(np.arctan2(L[:,2],L[:,1]))+360)%360
 chrom=norm(L[:,1:])
 families=[];opposite=[]
 for a in range(1,len(p)):
  for b in range(a+1,len(p)):
   delta=abs((hue[a]-hue[b]+180)%360-180)
   dist=norm(L[a]-L[b])
   if dist>93:continue
   if delta<=40 or max(chrom[a],chrom[b])<25 or (min(chrom[a],chrom[b])<9 and max(chrom[a],chrom[b])<40):
    families.extend((a,b,r) for r in [1,2,3])
   elif delta>=60 and min(chrom[a],chrom[b])>=10:opposite.append((a,b,2))
 if anchors is not None:
  groups,pairs=anchors
  cells=cell(groups).transpose(0,2,1,3)[ok]
  region=cells.max((1,2))
  uniform=cells.min((1,2))==region
  for u,v in pairs:
   u,v=sorted((int(u),int(v)))
   if (u,v,2) not in families:families.extend((u,v,r) for r in [1,2,3])
 # Every pixel in the 2x2 stamp must admit its assigned ink.
 if allowed is not None:
  permissions=[allowed[y+dy,x+dx] for dy,dx in [(0,0),(1,1),(1,0),(0,1)]]
 # Error threshold and chroma guard are independent of the decorative pass.
 def choose(options,cross=False):
  best=np.full(len(x),1e4);pick=np.zeros(len(x),int)
  if not options:return q.copy(),best,{},np.zeros(len(x),int)
  a,b,r=np.array(options).T
  mixes=lab((p[a].astype(float)*(4-r[:,None])+p[b].astype(float)*r[:,None])/4)
  # Candidate pairs must stay near the local color; restrict normal ramps to the local cluster.
  anchor=cKDTree(L).query(target)[1]
  for i,(u,v,k) in enumerate(options):
   e=norm(target-mixes[i])
   good=(e<best)&(e<=err*(.67 if cross else .84))&((err-e)*restore> (4 if cross else 1.8))
   if allowed is not None:
    for rank,perm in enumerate(permissions):good&=perm[:,v if k>rank else u]
   if cross:good&=(e<10)&(np.abs(target[:,0]-mixes[i,0])<7)
   else:good&=((anchor==u)|(anchor==v))
   if anchors is not None:
    # Only allow the material's own pair at intermediate tones. Compare to actual plain output.
    allow=region==0
    if not cross:
     for j,pair in enumerate(pairs,1):
      if sorted(pair)!=[u,v]:
       if j==1 or not set(pair).intersection((u,v)) or norm(L[u]-L[v])>45:continue
      if j==1 and norm(L[u]-L[v])>40:continue
      axis=L[v]-L[u]
      t=((target-L[u])@axis)/max(float(axis@axis),1e-6)
      allow|=(region==j)&uniform&(t>.16)&(t<.84)&(err-e>(3 if j==1 else 2))&(e<err*.72)
    good&=allow
   best[good]=e[good];pick[good]=i
  use=best<1e4
  out=q.copy();a,b,r=a[pick],b[pick],r[pick]
  for dy,dx,rank in [(0,0,0),(1,1,1),(1,0,2),(0,1,3)]:
   out[y[use]+dy,x[use]+dx]=np.where(r[use]>rank,b[use],a[use])
  return out,best,{str(options[i]):int(n) for i,n in zip(*np.unique(pick[use],return_counts=True))},pick
 same,e1,f,_=choose(families);alt,e2,g,pick=choose(opposite,True)
 take=(e2+2<e1)&(e2<1e4)
 mixed=same.copy()
 for dy in range(2):
  for dx in range(2):
   yy,xx=y[take]+dy,x[take]+dx;mixed[yy,xx]=alt[yy,xx]
 if mixed_only:return q,mixed
 joint_report=None
 if joint:
  from joint98 import recover
  if joint=='scene-pg':
   from bg_patterns import recover_patterns
   mixed,joint_report=recover_patterns(rgb,p,q,'pg',0,50,50)
  else:
   mixed,joint_report=recover(rgb,p,q,mixed,joint,anchors)
  # Flat fills and the darkest palette slot are eligible in the new pass only.
  block=edge.copy()
  if protect:
   mixed[mask>127]=q[mask>127]
   block=block|(mask>127)
 # Texture layer adds sparse grain only to untouched cells, never substitutes recovery.
 yy,xx=np.indices(q.shape)
 textureOnly=q.copy()
 brush=tiles[2];stamp=brush[yy%len(brush),xx%brush.shape[1]]
 occupied=np.zeros(q.shape,bool)
 cell(occupied)[:]=(cell(mixed!=q).any((1,3)))[:,None,:,None]
 for a in range(1,len(p)):
  choices=[u for u,v,k in families if v==a and k==2 and norm(L[u]-L[a])<52]
  if not choices:continue
  b=min(choices,key=lambda u:norm(L[u]-L[a]))
  sel=(q==a)&~flat&~block&~occupied&stamp&(variation>12)&(variation*texture>12)
  if anchors is not None:sel&=groups==0
  if allowed is not None:sel&=allowed[:,:,b]
  textureOnly[sel]=b
 if face is not None and not joint:
  # Face palette scoring must always see the original shared-slot usage.
  Image.fromarray(mixed).save(d/'face-reference.png')
  guard=skin_shadow(orig,face)
  for layer in (mixed,same,textureOnly):layer[guard]=q[guard]
 combined=np.where(textureOnly!=q,textureOnly,mixed)
 report=dict(source=str(path),size=[w,h],palette=p.tolist(),max_colors=limit,restore=restore,texture=texture,eligible=len(x),cross_cells=int(take.sum()),family_candidates=f,cross_candidates=g,cross_used={str(opposite[i]):int(n) for i,n in zip(*np.unique(pick[take],return_counts=True))},cross_xy=[[int(x[i]),int(y[i])] for i in np.flatnonzero(take)[:12]],outputs={})
 if joint:report["joint"]=joint_report
 src=lab(blur(rgb));active=~block
 for name,idx in [('plain',q),('family',same),('cross',mixed),('texture',textureOnly),('both',combined)]:
  im=Image.fromarray(idx);im.putpalette(p.tobytes());file=d/(name+'.png');im.save(file,bits=4)
  with Image.open(file) as test:
   assert test.size==(w,h) and test.mode=='P' and np.array_equal(np.array(test.convert('RGB')),p[idx])
   colors=len(test.convert('RGB').getcolors());assert colors<=limit
  assert not np.any((idx!=q)&block)
  diff=norm(src-lab(blur(p[idx])))
  report['outputs'][name]=dict(colors=colors,changed=int((idx!=q).sum()),mean_blurred_de76=float(diff[active].mean()) if active.any() else 0)
 report['seconds']=round(time.time()-t,2)
 (d/'report.json').write_text(json.dumps(report,indent=2))
 print(d,len(p),report['cross_cells'],report['outputs']['both'],report['seconds'],flush=True)
