"""Offline experiments on the approved masters. Run from project root."""
from pathlib import Path
import hashlib,json,io,base64,time
import cv2,numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from restore98 import lab,norm,palette
from bg_patterns import BAYER,tiles

from color_fill import mix
def blur(a,t):return cv2.GaussianBlur(a.astype('f'),(0,0),t)
def near(p,x):return cKDTree(lab(p)).query(x)[1].astype('uint8')
def gray(x):return cv2.cvtColor(x,cv2.COLOR_RGB2GRAY).astype('f')
def rank(x):return (x.ravel().argsort().argsort().reshape(x.shape)+.5)/x.size
def pair(x,p,q,permissions=None):
 # Project onto short local Lab segments and penalize visible contrast.
 l=lab(p);d=x-l[q];base=(d*d).sum(2)
 best=np.zeros_like(base);t=best.copy();other=q.copy()
 for j,c in enumerate(l):
  v=c-l[q];length=(v*v).sum(2)
  a=np.clip((d*v).sum(2)/(length+1e-6),0,.50)
  gain=a*a*length-.048*a*length
  ok=(gain>best)&(gain>base*.23)&(length<56**2)&(length>6**2)
  if permissions is not None:ok&=permissions[...,j]
  best[ok]=gain[ok];other[ok]=j;t[ok]=a[ok]
 return other,t
def pg(t,y,x):
 masks=[(0,np.zeros((1,1),bool))]+[(tiles[i].mean(),tiles[i]) for i in [15,2,7,3,4,5,1]]
 ids=np.argmin(np.abs(t[...,None]-[v for v,_ in masks]),2)
 return np.choose(ids,[m[y%m.shape[0],x%m.shape[1]] for _,m in masks])
from character_depth import grid
def trial(k,folder=None,tag=None,depth="rgb888",permissions=None,live=None):
 start=time.time()
 s,a,p,q,guard=live
 mage=True;h,w=a.shape
 rng=np.random.default_rng(9816)
 y,x=np.indices(a.shape);X=lab(s);l=lab(p)
 old=p[a];Y=gray(s);pl=gray(p[None])[0]
 face=guard.copy()

 void=(s.max(2)<6) if mage else np.zeros_like(face)
 free=~(face|void)
 grad=cv2.morphologyEx(Y,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8'))
 edge=grad>62
 data={}
 def save(key,z,ink=p):
  if live is not None:
   data[key]=z
   return
 save('A',a);save('plain',q)
 # Fine dark ridges and interrupted ink, sampled along four axes.
 ridge=np.zeros_like(Y);gap=a.copy();score=np.zeros_like(Y)
 for d in [(0,1),(1,0),(1,1),(1,-1)]:
  def shifts(v):return [np.roll(v,(n*d[0],n*d[1]),(0,1)) for n in (-1,1)]
  ridge=np.maximum(ridge,np.minimum(*shifts(Y))-Y)
  i,j=shifts(a);u,v=shifts(Y);c=pl[a]-pl[i]
  ok=(i==j)&(c>17)&(c<125)&(Y<pl[a]-4)&(abs(u-v)<38)&(np.maximum(u,v)<Y+10)&(c>score)
  score[ok]=c[ok];gap[ok]=i[ok]
 valid=free&(x>0)&(y>0)&(x<w-1)&(y<h-1)
 z=near(p,X-np.stack([np.minimum(17,ridge*.68),Y*0,Y*0],2))
 b=np.where(valid&(ridge>6)&(pl[z]<pl[a])&(pl[a]>Y-4),z,a);save('B',b)
 c=np.where(valid&(score>0)&(ridge>2),gap,a)
 for kernel in [np.ones((1,3),'uint8'),np.ones((3,1),'uint8')]:
  thin=cv2.morphologyEx(Y,cv2.MORPH_BLACKHAT,kernel)
  take=valid&(thin>12)&(pl[a]-Y>13)&(pl[z]<pl[a])&(pl[a]-pl[z]<80)
  c[take]=z[take]
 save('C',c)
 # D: one additional shade for a chromatic family with high residual error.
 hue=cv2.cvtColor(s,cv2.COLOR_RGB2HSV)
 focus=(hue[:,:,0]>=115)&(hue[:,:,0]<148) if mage else (hue[:,:,0]>=85)&(hue[:,:,0]<130)
 focus&=free&(hue[:,:,1]>45)&(Y>24)
 delta=norm(X-l[q]);use=focus&(delta>np.percentile(delta[focus],70)) if focus.any() else focus
 hist=np.bincount(a.ravel(),minlength=len(p))
 locked=set(a[face|void].tolist())|{int(pl.argmax()),int(pl.argmin())}
 # Keep isolated hue accents such as green enamel.
 chroma=l[:,1:]
 unit=chroma/np.maximum(1,norm(chroma))[:,None]
 rare={i for i in range(len(p)) if norm(chroma[i])>12 and (unit@unit[i]>.87).sum()==1}
 if len(locked|rare)<len(p):locked.update(rare)
 cost=cKDTree(l).query(l,k=2)[0][:,1]**2*hist
 donor=min((i for i in range(len(p)) if i not in locked),key=lambda i:cost[i],default=None)
 if live is not None or not use.any():donor=None
 if donor is not None:
  cand=palette(s[use],5);new=cand[np.argmax([np.maximum(0,delta[use]**2-norm(X[use]-v)**2).sum() for v in lab(cand)])]
 dp=p.copy()
 if donor is not None:dp[donor]=new
 dp=grid(dp,depth)
 dq=near(dp,X);d=np.where((a==donor)|(focus&(dq==donor)),dq,a)
 if donor is None:d=a.copy()
 if live is not None:
  # Preserve the uploaded palette. Use its best two-ink interpolation for purple shadows.
  alt,ratio=pair(X,p,q,permissions)
  d=np.where(focus&~edge&(((BAYER[y%4,x%4]+.5)/16)<ratio),alt,a)
 save('D',d,dp)
 # E: cool shared shadows with face slots held unchanged.
 ep=p.copy()
 for i,col in enumerate(p):
  if i not in locked and 10<pl[i]<137:
   ep[i]=np.rint(col*.79+np.array([49,31,108])*.21)
 # Cool dark shared slots through spatial mixing when a face also uses them.
 target=old.astype('f')*.71+np.array([45,30,117])*.29
 ep=grid(ep,depth) if live is None else p
 cool,ct=pair(lab(target),ep,a,permissions)
 shade=free&(pl[a]>10)&(pl[a]<128)&(s[...,2].astype(float)>s[...,1]*.56)
 shift=shade&((BAYER[y%4,x%4]+.5)/16<ct)
 tint=np.where(shift,cool,a)
 save('E',tint,ep)
 other,t=pair(X,p,q,permissions)
 random=rng.random(a.shape);noise=rng.standard_normal(a.shape).astype('f')
 blue=rank(noise-blur(noise,.83))
 cluster=rank(blur(noise,.76))
 low=blur(noise,6);low/=max(low.std(),1e-6)
 order=(BAYER[y%4,x%4]+.5)/16
 smooth=free&~edge&(t>.045)
 def tex(mask):
  return np.where(smooth,np.where(mask,other,q),a)
 local=blur(abs(Y-blur(Y,1.4)),2)
 # Classify by local contrast and orientation, without semantic model.
 gx=cv2.Sobel(Y,-1,1,0);gy=cv2.Sobel(Y,-1,0,1)
 grain=np.where(blur(gx*gx,2)>blur(gy*gy,2),rank(cv2.GaussianBlur(noise,(1,5),0)),rank(cv2.GaussianBlur(noise,(5,1),0)))
 mat=np.where(local<2,pg(t,y,x),np.where(local<6,grain<t,blue<t))
 save('grid',tex(order<t));save('F',tex(mat))
 jitter=np.where(random<.26,blue,order)
 save('G',tex(jitter<t));save('H',tex(blue<t));save('I',tex(cluster<t))
 # Scatter neighboring light ink along soft shade transitions.
 yy,xx=np.clip(y+rng.integers(-2,3,a.shape),0,h-1),np.clip(x+rng.integers(-2,3,a.shape),0,w-1)
 adj=a[yy,xx];ld=pl[adj]-pl[a]
 scatter=free&~edge&(grad>4)&(abs(ld)>6)&(abs(ld)<79)&(norm(X-l[adj])<delta+26)&(random<np.where(ld>15,.38,.19))
 if permissions is not None:scatter&=permissions[y,x,adj]
 j=np.where(scatter,adj,a);save('J',j)
 multi=np.where(random<.49,cluster,blue)
 density=np.clip(t*(1+np.clip(low,-2,2)*.25),0,.5)
 save('K',tex(multi<density))
 # Combine controlled grain and preserve fine strokes last.
 composite=tex(np.where(local<2,jitter<density,np.where(random<.5,mat,multi<density)))
 composite[scatter]=j[scatter]
 composite[c!=a]=c[c!=a];composite[b!=a]=b[b!=a]
 combined=np.where(shift&(composite==a),tint,composite)
 if donor is not None:combined=np.where((combined==donor)|(focus&(dq==donor)&(combined==a)),dq,combined)
 lp=ep.copy()
 if donor is not None:lp[donor]=new
 save('L',combined,grid(lp,depth))
 # M: compare local averages at normal display distance; accept coherent patches only.
 def err(rgb):return norm(lab(blur(rgb,1.1))-lab(blur(s,1.1)))
 gain=blur(err(old)-err(p[composite]),1.6)
 m=np.where((gain>.35)&(ridge<7),composite,a)
 m[(b!=a)&(pl[a]-Y>10)]=b[(b!=a)&(pl[a]-Y>10)]
 save('M',m)
 # N: keep flat fills, scatter fine lights only on bands flanking local peaks.
 crest=Y-blur(Y,3.2)
 spec=free&(crest>4)&(crest<44)&(grad>7)&(grad<83)&(pl[other]>pl[q])&(t>.055)
 n=a.copy()
 n[spec]=np.where(blue[spec]<np.minimum(.48,t[spec]*1.28),other[spec],q[spec])
 hairline=valid&(ridge>9)&(pl[a]>Y+7)&(pl[b]<pl[a])&(grad<113)
 n[hairline]=b[hairline]
 save('N',n)
 return data
