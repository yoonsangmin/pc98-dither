"""Pixelglade coverage adjustment for complete paired brush cells."""
import cv2,numpy as np
from bg_patterns import library

def pg_density(idx,allow,sigma=3,region=None):
 # Keep 3x3 brushes untouched, use complete 4x4 periods for 2x2 and 4x4 brushes.
 # Leave flat cells, contours and multi-color details alone.
 h,w=idx.shape;h-=h%4;w-=w%4
 def cells(a):return a[:h,:w].reshape(h//4,4,w//4,4).swapaxes(1,2).reshape(h//4,w//4,16)
 block=cells(idx);lo=block.min(2);hi=block.max(2)
 valid=(lo!=hi)&cells(allow).all(2)&((block==lo[:,:,None])|(block==hi[:,:,None])).all(2)
 masks=[]
 for name,t in library('pg',0):
  if 4%max(t.shape):continue
  u=np.tile(t,(4//t.shape[0],4//t.shape[1])).ravel().astype(bool)
  masks.extend([u,~u])
 bank=np.stack(masks)
 out=idx.copy();yy,xx=np.indices((4,4)).reshape(2,-1)
 for i,j in np.unique(np.stack((lo[valid],hi[valid]),1),axis=0):
  y,x=np.where(valid&(lo==i)&(hi==j))
  # Each pair has its own density field. Reject foreign-color neighborhoods.
  def blur(a):return cv2.GaussianBlur(a.astype('f'),(0,0),sigma)
  support_mask=(idx==i)|(idx==j)
  if region is not None:support_mask &= region
  support=blur(support_mask)
  coverage=blur((idx==j)&support_mask)/np.maximum(support,1e-6)
  target=cells(coverage)[y,x].mean(1)
  current=block[y,x]==j
  orig=current.mean(1)
  # Prefer existing phase and brush when density is already close.
  dist=abs(target[:,None]-bank.mean(1))
  score=dist+.09*(current[:,None,:]!=bank).mean(2)
  pick=score.argmin(1)
  use=(score.min(1)+.025<abs(target-orig))&(cells(support)[y,x].mean(1)>.7)
  out[4*y[use,None]+yy,4*x[use,None]+xx]=np.where(bank[pick[use]],j,i)
 assert np.array_equal(idx[~allow],out[~allow])
 return out

