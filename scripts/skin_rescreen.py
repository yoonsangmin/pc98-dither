"""Automatic skin rescreen on the approved 16-ink character render."""
from pathlib import Path
import json
import numpy as np,cv2
from PIL import Image
from skin_auto import analyse,lab,norm
from bg_patterns import BAYER

def match_inks(p,tones):
 inks=lab(p); targets=lab(tones)
 mid=int(norm(inks-targets[1]).argmin())
 # Match distinct inks in brightness order. The closest highlight may be the base ink.
 def select(j,sign):
  cost=norm(inks-targets[j])
  ok=(inks[:,0]-inks[mid,0])*sign>4
  if not ok.any() or cost[ok].min()>28:raise ValueError('Palette needs a separate skin tone')
  return int(np.where(ok,cost,np.inf).argmin())
 lo,hi=select(0,-1),select(2,1)
 return lo,mid,hi

def rescreen(s,z,p,strength=1,mode="contour",detected=None):
 mask,face,tones=analyse(s,mode=mode) if detected is None else detected
 lo,mid,hi=match_inks(p,tones)
 inks=lab(p); targets=lab(tones)
 y,x=np.indices(z.shape); screen=(BAYER[y%4,x%4]+.5)/16
 X=lab(s)
 body=mask&~face&np.isin(z,[lo,mid,hi])
 # Smooth within warm components only, keeping the two sides of cast shadows separate.
 L=X[...,0]
 lower=L<(targets[0,0]+targets[1,0])*.5
 def avg(m):
  def g(v):return cv2.GaussianBlur(v.astype('f'),(0,0),.85)
  return g(m*L)/np.maximum(1e-6,g(m))
 val=.55*L+.45*np.where(lower,avg(body&lower),avg(body&~lower))
 d=val-inks[mid,0]
 amount=np.clip(np.where(d<0,-d/(inks[mid,0]-inks[lo,0]),d/(inks[hi,0]-inks[mid,0])),0,1)
 # Vary only the transition width. Preserve quiet fills and genuine glints.
 weight=np.clip((amount-.5)*strength+.5,0,1)
 if strength>1:weight=np.where((amount<.45)&(d>0),weight*.65,weight)
 weight=np.where(amount<.095,0,np.where(amount>.855,1,weight))
 other=np.where(d<0,lo,hi)
 out=z.copy()
 out[body]=np.where(screen<weight,other,mid)[body]
 # No raised rim at high-contrast boundaries inside the old deep shadow.
 edge=cv2.morphologyEx(L,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8'))>18
 out[body&(lower|edge)&(z==lo)]=lo
 return out,face,body,[lo,mid,hi]
