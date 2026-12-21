"""Estimate warm skin from one full-body illustration. No learned detector."""
import numpy as np, cv2
from scipy.spatial import cKDTree
from restore98 import lab,norm,palette

def contour_guard(s,component,skin,circle,u,v,b):
 # Trace the lower boundary at the dark ink between the jaw and neck.
 h,w=skin.shape
 y,x=np.indices((h,w))
 L=cv2.cvtColor(s,cv2.COLOR_RGB2GRAY).astype('f')
 step=max(2,round(b*.055))
 upper=np.roll(L,step,axis=0)
 drop=upper-L
 band=(y>=v+.53*b)&(y<=v+1.04*b)&(abs(x-u-(b-1)/2)<.32*b)
 valid=band&np.roll(component,step,axis=0)&(drop>22)
 score=np.where(valid,np.minimum(drop,65)-(y-v)*35/b,-100)
 bottom=score.argmax(0)
 ok=valid.any(0)
 if ok.sum()<b*.13: return circle
 # A sloping chin may end away from the centre of the face.
 jaw=int(np.percentile(bottom[ok],80))+max(1,round(.035*b))
 if jaw>=h-1:return circle
 core=component&circle&(y<jaw)
 # Permit a connected extension beyond the search circle, but no separate hand.
 _,ids=cv2.connectedComponents((component&(y<jaw)).astype('uint8'))
 counts=np.bincount(ids[core])
 if len(counts)<2:return circle
 main=ids==(1+counts[1:].argmax())
 if main.sum()<.10*b*b:return circle
 # Follow the ink up either side of the chin, suppress single-column outliers.
 boundary=np.minimum(np.where(ok,bottom,jaw),jaw).astype('float32')
 boundary=cv2.medianBlur(boundary[None,:],5)[0]
 main &= y<boundary
 if main.sum()<.10*b*b:return circle
 # Include the bright rim beside skin, then bridge open eye sockets.
 pad=max(1,round(.15*b))
 near=cv2.dilate(main.astype('uint8'),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*pad+1,)*2))>0
 bright=(s.min(2)>148)&(s.max(2)-s.min(2)<95)
 rim=near&bright&circle&(y<boundary)&(y>v+.14*b)
 close=cv2.dilate(main.astype("uint8"),np.ones((5,5),"uint8"))>0
 ears=skin&circle&close&(y<v+.61*b)&(y>=v+.2*b)
 hull=cv2.convexHull(cv2.findNonZero((main|rim|ears).astype('uint8')))
 guard=cv2.fillConvexPoly(np.zeros_like(ids,'uint8'),hull,1)
 filled=cv2.dilate(guard,np.ones((3,3),'uint8')).astype(bool)&(y<=jaw)
 return filled if filled.sum()<circle.sum() else circle

def analyse(s,point=None,mode='contour'):
 h,w=s.shape[:2];y,x=np.indices((h,w))
 hue,sat,val=cv2.split(cv2.cvtColor(s,cv2.COLOR_RGB2HSV))
 warm=(hue>=3)&(hue<=17)&(sat>38)&(val>76)
 opened=cv2.morphologyEx(warm.astype('uint8'),cv2.MORPH_OPEN,np.ones((3,3),'uint8'))
 _,cc,stats,_=cv2.connectedComponentsWithStats(opened)
 candidates=[]
 for i,(u,v,b,d,n) in enumerate(stats[1:],1):
  if point is not None:
   if cc[point[1],point[0]]==i:candidates.append((1,i))
   continue
  if not (.045*h<b<.23*h and .04*h<d<.25*h and v<.34*h and .45<b/d<1.85):continue
  # White/bright eye marks adjacent to dark ink on both sides.
  eyes=(val[v:v+int(b*.8),u:u+b]>183)&(sat[v:v+int(b*.8),u:u+b]<86)
  eyes[:int(b*.14)]=False
  left=eyes[:,:int(b*.40)];right=eyes[:,int(b*.60):]
  evidence=min(left.sum(),right.sum())
  if evidence and abs(np.where(left)[0].mean()-np.where(right)[0].mean())>b*.18:continue
  if evidence<2:continue
  candidates.append((n**.5*(1-v/h)*min(1,evidence/(b*.15)),i))
 if not candidates:raise ValueError('No reliable warm face. Supply a cheek sample or review manually.')
 _,i=max(candidates);u,v,b,d,_=stats[i]
 region=(cc==i)&(y<v+b*.85)&(abs(x-u-b*.5)<b*.40)
 if region.sum()<25:raise ValueError('Insufficient skin sample')
 ref=np.median(s[region],0)
 X=lab(s);C=lab(ref)
 dl=X[:,:,0]-C[0];dc=norm(X[:,:,1:]-C[1:])
 # Require major connected regions to contain pixels close to face tone.
 seed=(norm(X-C)<8)&warm
 allowed=(dc<17)&(dl>-19)&(dl<15)&(hue<=18)&(hue>=1)
 _,parts,st,_=cv2.connectedComponentsWithStats(allowed.astype('uint8'))
 count=np.bincount(parts[seed&allowed],minlength=len(st))
 good=(count>=max(6,b*b*.008))&(count>=st[:,4]*.10)
 good[0]=False
 mask=good[parts]
 face=((x-u-b*.5)**2+(y-v-b*.46)**2<(.61*b)**2)
 if (mask&face).sum()<25:raise ValueError('Weak segmentation')
 if mode=='contour':face=contour_guard(s,cc==i,mask,face,u,v,b)
 elif mode!='circle':raise ValueError(mode)
 def sample(lo,hi):
  l,r=np.percentile(dl[mask],[lo,hi])
  return np.median(s[mask&(dl>=l)&(dl<=r)],0)
 tones=np.rint([sample(3,9),ref,sample(97,100)]).astype('uint8')
 return mask,face,tones

from character_depth import grid,default_depth
def render(s,point=None,depth=None):
 mask,face,tones=analyse(s,point)
 # Merge indistinguishable shades, reserve unique skin inks before quantization.
 inks=[tones[1]]
 for c in tones[::2]:
  if min(norm(lab(c)-lab(np.array(inks))))>=3:inks.append(c)
 for c in palette(s[~mask],16-len(inks)):
  if min(norm(lab(c)-lab(np.array(inks))))>=2:inks.append(c)
 p=grid(inks,depth or default_depth())
 slots,skin=skin_indices(s,mask,tones,p)
 z=cKDTree(lab(p)).query(lab(s))[1].astype('uint8')
 z[mask]=skin
 return mask,face,tones,p,z,slots

def skin_indices(s,mask,tones,p):
 """Map skin to this image's palette, independently of its slot order."""
 slots=cKDTree(lab(p)).query(lab(tones))[1]
 return slots,slots[cKDTree(lab(tones)).query(lab(s[mask]))[1]]

