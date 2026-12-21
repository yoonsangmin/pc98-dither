"""Reconnect short gaps in face rim highlights, using existing palette indices only."""
import numpy as np
import cv2
from heapq import heappush,heappop

def bridge(s,mask,idx,tones,wide=False):
 out=idx.copy()
 if len(tones)<3 or not mask.any():return out
 x,y,w,h=cv2.boundingRect(mask.astype('uint8'))
 sl=np.s_[y:y+h,x:x+w]
 rgb=s[sl].astype(float); light=rgb@[.299,.587,.114]
 face=mask[sl]&(light>118)&(rgb[:,:,0]>158)&(rgb[:,:,1]>=92)&(rgb[:,:,2]>=48)
 n,cc,stats,_=cv2.connectedComponentsWithStats(face.astype('uint8'))
 if n<2:return out
 face=cc==1+np.argmax(stats[1:,4])
 if face.sum()<80:return out
 scale=max(.6,min(h/58,w/66))
 hi=tones[-1];mid=tones[-2]
 bright=(idx[sl]==hi)&face
 # Consider only the outer lower cheeks. Do not cross the mouth, eye or ink.
 yy,xx=np.indices(face.shape)
 left=face.argmax(1)[:,None];right=w-1-face[:,::-1].argmax(1)[:,None]
 side=np.minimum(xx-left,right-xx)<=round(5*scale)
 side&=(yy>=h*.53)&(yy<=h*.89)
 anchors=bright&side
 count,labels,areas,_=cv2.connectedComponentsWithStats(anchors.astype('uint8'))
 if count<3:return out
 base=np.median(light[face])
 threshold=max(base+5,np.percentile(light[anchors],25)-9)
 valid=side&face&(idx[sl]==mid)&(light>=threshold)
 limit=max(3,round(6*scale))
 edges=[]
 for i in range(1,count):
  if areas[i,4]<2:continue
  queue=[(0.,int(r),int(c),()) for r,c in zip(*np.where(labels==i))]
  seen=set()
  while queue:
   cost,r,c,path=heappop(queue)
   if (r,c) in seen:continue
   seen.add((r,c))
   j=labels[r,c]
   if j and j!=i:
    if j>i and areas[j,4]>=2:edges.append((cost,i,j,path))
    continue
   for dr in (-1,0,1):
    for dc in (-1,0,1):
     rr,cc=r+dr,c+dc
     if not (0<=rr<h and 0<=cc<w) or (rr,cc) in seen:continue
     if labels[rr,cc] and labels[rr,cc]!=i:
      heappush(queue,(cost,rr,cc,path))
     elif valid[rr,cc] and len(path)<limit:
      step=1+.24*abs(dr*dc)+max(0,threshold+9-light[rr,cc])*.035+.12*min(cc-left[rr,0],right[rr,0]-cc)
      heappush(queue,(cost+step,rr,cc,path+((rr,cc),)))
 # Keep the shortest set of links, avoiding loops.
 groups=list(range(count))
 add=np.zeros_like(valid)
 for _,i,j,path in sorted(edges):
  if groups[i]==groups[j]:continue
  old=groups[j];groups=[groups[i] if g==old else g for g in groups]
  for r,c in path:add[r,c]=True
 if wide:
  # Restore width along the edge, bounded by adjacent rows of the same stroke.
  around=cv2.dilate(add.astype('uint8'),np.ones((3,3),'uint8'))>0
  line=anchors|add
  above=cv2.dilate(line.astype('uint8'),np.ones((1,5),'uint8'))>0
  for r in range(1,h-1):
   near=around[r]&valid[r]
   for c in np.flatnonzero(near):
    lo=max(0,c-3);end=min(w,c+4)
    points=np.flatnonzero(line[r,lo:end])+lo
    if not len(points):continue
    if points.min()<c<points.max() or (above[r-1,c] and above[r+1,c] and len(points)<3 and np.min(abs(points-c))==1 and light[r,c]>=threshold+3):
     add[r,c]=True
 out[sl][add]=hi
 return out

