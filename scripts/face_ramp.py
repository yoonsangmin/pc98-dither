"""Allocate skin tones within the existing palette. Face masks are supplied separately."""
import numpy as np
from restore98 import lab,norm

def ramp(s,p,idx,mask,levels=3,donors=(),locked=(),auto=True):
 if type(levels)!=int or levels not in (3,4,5):raise ValueError('face levels')
 if any(type(i)!=int or not 0<=i<len(p) for i in [*donors,*locked]):raise ValueError('slot')
 p=np.asarray(p,dtype=np.uint8)
 q=p.copy()
 used=np.bincount(idx.ravel(),minlength=len(p))
 colors=p.astype(float)
 r,g,b=colors.T
 luma=np.array([.299,.587,.114])
 light=colors@luma
 # Reserve cool cloth and hair ramps, green accents, extremes, and the main red.
 red=(r>g*2)&(r>b*1.9)&(r>=55)&(b>=g*.48)
 protected=set(locked)|{0,int(light.argmax())}|set(np.where((b>=r-5)|(g>=r))[0])
 if red.any():protected.add(int(np.argmax(used*red)))
 info=dict(requested=levels,tones=[],moves=[],protected=[],outside=0)
 remap=np.arange(len(p),dtype='uint8')
 skin=mask&((s@luma)>118)&(s[:,:,0]>158)&(s[:,:,1]>=92)&(s[:,:,2]>=48)
 if skin.sum()<48:
  info['reason']='mask'
  return q,idx,remap,info
 f=s[skin].astype(float);y=f@luma
 # Derive distinct light, mid and shadow bands without using the eyes as skin.
 def band(lo,hi):
  a,z=np.percentile(y,[lo,hi]);pixels=f[(y>=a)&(y<=z)]
  return np.rint(np.median(pixels,0) if len(pixels) else f[np.argmin(abs(y-a))])
 targets=[band(97,100),band(45,80),band(12,23)]
 if levels>=4:targets.append(band(1,5))
 if levels>=5:targets.append(band(26,37))
 warm=(r>g+12)&(g>b+5)&(g>55)
 ids=[]
 for n,target in enumerate(targets[:3]):
  ok=warm.copy()
  if n==0:ok|=(light>195)&(r>=b-8)
  if n==0:ok&=light>targets[1]@luma+9
  if n==1:ok&=light<light[ids[0]]-8 if ids else True
  if n==2:ok&=light<light[ids[-1]]-10 if ids else True
  choices=np.flatnonzero(ok)
  if not len(choices):break
  ids.append(int(choices[np.argmin(norm(lab(p[choices])-lab(target)))]))
 if len(ids)<3:
  info['reason']='palette'
  return q,idx,remap,info
 protected.update(ids)
 # Never spend a color on a near duplicate. Prefer reusing a suitable dark brown.
 for target in targets[3:]:
  options=np.flatnonzero(warm)
  closest=int(options[np.argmin(norm(lab(p[options])-lab(target)))])
  if remap[closest]==closest and closest not in ids and norm(lab(p[closest])-lab(target))<16 and min(abs(light[closest]-q[ids]@luma))>=8:
   ids.append(closest);protected.add(closest);continue
  if min(abs(target@luma-q[ids]@luma))<7:
   # Split the widest remaining occupied skin interval.
   t=np.sort(q[ids]@luma)
   possible=[(int(((y>a+5)&(y<b-5)).sum())*(b-a),a,b) for a,b in zip(t,t[1:]) if b-a>=18]
   if not possible:continue
   _,lo,hi=max(possible)
   region=f[(y>=lo+8)&(y<=hi-8)]
   if len(region)<4:continue
   target=np.rint(np.median(region,0))
  def candidate(i,explicit):
   if i in protected or remap[i]!=i:return None
   if not red[i] and used[i]:return None
   neighbors=[j for j in range(len(p)) if j!=i and remap[j]==j and red[j]==red[i] and (red[i] or warm[j]==warm[i])]
   if not neighbors:return None
   dist=norm(lab(p[neighbors])-lab(p[i]))
   j=neighbors[int(dist.argmin())]
   if used[i] and (dist.min()>42 or (not explicit and (dist.min()>30 or used[i]>idx.size*.06))):return None
   return (float(dist.min())**2*int(used[i]),i,j)
  choices=[v for i in donors if (v:=candidate(i,True))]
  if not choices and auto:choices=sorted(v for i in range(len(p)) if (v:=candidate(i,False)))
  if not choices:continue
  _,i,j=choices[0]
  if (q==target).all(1).any() or min(abs(target@luma-q[ids]@luma))<7:continue
  q[i]=target;remap[i]=j;protected.update([i,j]);ids.append(i)
  info['moves'].append(dict(slot=i,to=j,old=p[i].tolist(),new=q[i].tolist(),pixels=int(((idx==i)&~mask).sum())))
 ids=sorted(ids,key=lambda i:float(q[i]@luma))
 # Luminance transitions use real skin samples, including the nose highlight.
 values=q[ids]@luma
 cuts=(values[1:]+values[:-1])/2
 cuts[-1]=np.clip(cuts[-1],np.percentile(y,92),np.percentile(y,96))
 # Suppress tiny isolated tone changes on flat cheeks.
 import cv2
 smooth=cv2.medianBlur((s@luma).astype("float32"),3)[skin]
 assigned=np.take(ids,np.searchsorted(cuts,np.where(abs(smooth-y)<8,smooth,y)))
 # Reject unused steps instead of spending a palette entry on them.
 if not all(i in assigned for i in ids):
  if levels>3:
   q,x,remap,info=ramp(s,p,idx,mask,levels-1,donors,locked,auto)
   info['requested']=levels
   return q,x,remap,info
  info['reason']='flat';info['moves']=[]
  return p,idx,np.arange(len(p),dtype='uint8'),info
 out=remap[idx];out[skin]=assigned
 info.update(tones=ids,protected=sorted(map(int,protected)),outside=int(((out!=idx)&~mask).sum()))
 assert len(np.unique(q,axis=0))==len(q)<=16
 return q,out,remap,info


def suppress_weak_glints(s,p,idx,mask,tones):
 """Reject a whole highlight island only if its source lacks contrast.
 Work on skin slots only. Leave connected bright rims and pin lights intact.
 """
 import cv2
 if len(tones)<3:return idx.copy()
 mid,hi=tones[-2:]
 base=mask&(idx==mid)
 if base.sum()<40:return idx.copy()
 lum=np.array([.299,.587,.114])
 y=s@lum
 step=(p[hi].astype(float)-p[mid])@lum
 floor=np.median(y[base])
 threshold=max(7.,step*.30)
 out=idx.copy()
 _,labels,stats,_=cv2.connectedComponentsWithStats((mask&(idx==hi)).astype('uint8'))
 for i,(x,y0,w,h,count) in enumerate(stats[1:],1):
  if count<2 or count>base.sum()*.06:continue
  group=labels==i
  around=cv2.dilate(group.astype('uint8'),np.ones((5,5),'uint8')).astype(bool)&base
  if around.sum()<5:continue
  peak=y[group].max()
  if peak < min(floor,np.median(y[around]))+threshold:
   out[group]=mid
 return out
