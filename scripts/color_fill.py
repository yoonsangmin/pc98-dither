"""Continuous-tone ordered mixing, using only RGB input and the current palette."""
import numpy as np
import cv2
from restore98 import lab

def mix(rgb,pal,plain,existing,strength=.65,allowed=None):
 out=existing.copy()
 pal=np.asarray(pal,dtype='f')
 l=lab(pal)
 mat=np.array([[0,2],[3,1]])
 for _ in range(2):mat=np.block([[4*mat,4*mat+2],[4*mat+3,4*mat+1]])
 # No requirement for variation. Only keep hard edges out of the fill.
 gradient=cv2.morphologyEx(rgb,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8')).max(2)
 for i,base in enumerate(pal):
  y,x=np.where((plain==i)&(gradient<55))
  if not len(y):continue
  delta=rgb[y,x].astype('f')-base
  err=(delta**2).sum(1)
  best=np.zeros(len(x),'f')
  for j,other in enumerate(pal):
   step=other-base
   length=step@step
   if not (7<l[j,0]-l[i,0]<33 and 900<length<155**2):continue
   # Similar hue with decreasing saturation toward light; reject unrelated inks.
   if l[i,1:]@l[j,1:]<.98*np.linalg.norm(l[i,1:])*np.linalg.norm(l[j,1:]):continue
   if np.linalg.norm(l[j,1:])>np.linalg.norm(l[i,1:])+5:continue
   t=delta@step/length
   improvement=t*t*length
   good=(t>.01)&(t<=.55)&(improvement>.46*err)&(improvement>best)&np.isin(existing[y,x],[i,j])
   if allowed is not None:good&=allowed[y,x,j]
   if not good.any():continue
   ratio=err/(err+((delta-step)**2).sum(1)+1e-6)
   density=np.minimum(.22,np.minimum(t,ratio*strength))
   use=good&(density>=.04)
   yy,xx=y[use],x[use]
   out[yy,xx]=np.where(mat[yy%8,xx%8]/64<density[use],j,i)
   best[use]=improvement[use]
 return out

