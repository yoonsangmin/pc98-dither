"""Pixel Studio kernels and ImageMagick threshold maps on a shared background palette."""
import sys, shutil, xml.etree.ElementTree as ET
from pathlib import Path
from functools import lru_cache
import numpy as np
from scipy.spatial import cKDTree
from restore98 import lab,norm,cv2
sys.path.insert(0,str(Path.cwd()/'tools'))
from sprite_pattern_kernels import select_pixels,pattern_presets
PS={'ps-'+item['id']:item['pattern'] for item in pattern_presets()}
IM=['h4x4a','h6x6a','h4x4o','h6x6o','c5x5b','c6x6w','o3x3']
EXTRA=[*PS,*IM,'broken','broken-r']
@lru_cache(None)
def matrix(name):
 if name.startswith('broken'):
  # stagger diagonal fragments and alternate their gaps
  y,x=np.indices((8,8))
  stripe=(y+x+(y//3)*2)%4
  score=(stripe*64+(x%3==0)*33+((x*11+y*23)%64))
  a=np.argsort(np.argsort(score.ravel(),kind='stable'),kind='stable').reshape(8,8)
  return ((a if name=='broken' else a[:,::-1])+.5)/64
 path=Path('vendor/im/thresholds.xml')
 e=ET.parse(path).find(f".//threshold[@map='{name}']/levels")
 return np.fromstring(e.text,sep=' ').reshape(int(e.get('height')),int(e.get('width')))/int(e.get('divisor'))

def kernel(s,p,plain,mode,tol,vis,mask=None):
 # A continuous coverage field with consistent index orientation, anchored to canvas.
 h,w=plain.shape
 edge=cv2.morphologyEx(s,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8')).max(2)>54
 active=~edge
 if mask is not None:active&=mask
 out=plain.copy();u,v=np.triu_indices(len(p),1)
 if len(u) and active.any():
  L=lab(p);dist=norm((L[u]-L[v])*[1.65,1,1])
  t=np.arange(1,32)[:,None,None]/32
  mix=lab((p[u]*(1-t)+p[v]*t).reshape(-1,3))
  cost=(1.45+.034*dist*np.sqrt(4*t[:,:,0]*(1-t[:,:,0])))*(1.65-.013*vis)
  x=lab(s[active]);err=norm(x-L[plain[active]])
  candidates=err>1.45
  z=x[candidates]
  score,ix=cKDTree(np.c_[mix,cost.ravel()]).query(np.c_[z,np.zeros(len(z))])
  valid=(score+.55<err[candidates])&(norm(z-mix[ix])<=2+.3*tol)
  loc=np.flatnonzero(active)[candidates][valid]
  ix=ix[valid];a,b=u[ix%len(u)],v[ix%len(u)]
  density=np.zeros((h,w),'f');density.flat[loc]=(1+ix//len(u))/32
  chosen=density>0
  if mode in PS:front=select_pixels(density,chosen,PS[mode])
  else:
   grid=matrix(mode);y,x=np.ogrid[:h,:w]
   front=density>grid[y%grid.shape[0],x%grid.shape[1]]
  out.flat[loc]=np.where(front.flat[loc],b,a)
 assert not np.any((out!=plain)&edge)
 return out,dict(changed=int((out!=plain).sum()),brushes={mode:int((out!=plain).sum())},fine=0)
