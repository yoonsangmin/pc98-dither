"""Indexed shadow coverage smoothing. Production preset B takes no masks or seeds."""
import cv2,numpy as np
from restore98 import lab
def smooth(idx,palette,sigma,levels,seeds=None):
 # Infer coverage from the actual indexed artwork. No mixing across islands.
 colors=lab(palette)
 out=idx.copy();claimed=np.zeros(idx.shape,bool)
 pat=np.array([[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]])
 selected=np.zeros_like(claimed)
 for i,u in enumerate(colors):
  for j,v in enumerate(colors):
   if not (0<u[0]<v[0]<36 and np.linalg.norm(u-v)<35):continue
   mask=np.isin(idx,[i,j])
   n,labels,stats,_=cv2.connectedComponentsWithStats(mask.astype('uint8'))
   for k,(x,y,bw,bh,count) in enumerate(stats[1:],1):
    if count<350 or min(bw,bh)<12:continue
    if seeds and not any(labels[q,p]==k for p,q in seeds):continue
    sl=np.s_[y:y+bh,x:x+bw]
    m=labels[sl]==k
    if min(np.sum(m&(idx[sl]==i)),np.sum(m&(idx[sl]==j)))<10:continue
    selected[sl]|=m
    # Keep silhouette, fine lines and hard transitions. A 1px opening
    # removes tendrils without disturbing the phase of the pattern.
    ok=cv2.erode(m.astype('uint8'),np.ones((3,3),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0)>0
    ok&=~claimed[sl]
    def blur(z):return cv2.GaussianBlur(z.astype('f'),(0,0),sigma,borderType=cv2.BORDER_CONSTANT)
    density=blur(m&(idx[sl]==i))/np.maximum(blur(m),1e-6)
    density=np.round(density*levels)/levels
    yy,xx=np.ogrid[y:y+bh,x:x+bw]
    stamp=pat[yy%4,xx%4]
    out[sl][ok]=np.where(density[ok]*16>stamp[ok],i,j)
    claimed[sl]|=ok
 return out,selected

def density_b(idx,palette):
 return smooth(idx,palette,3,16)[0]
