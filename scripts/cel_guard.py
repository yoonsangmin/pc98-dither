"""Secondary face guard check. A matched pair of small specular spots must
have dark surroundings and a warm central cheek plane; otherwise abstain."""
import numpy as np
import cv2 as cv

def eyes(s):
    h,w=s.shape[:2]
    y0=int(h*.40)
    if y0<16:return None
    src=s[:y0]
    l=cv.cvtColor(src,cv.COLOR_RGB2GRAY)
    hue,sat,v=cv.cvtColor(src,cv.COLOR_RGB2HSV).transpose(2,0,1)
    warm=(hue<21)&(hue>=1)&(sat>=21)&(sat<213)&(v>87)
    _,cc,stats,centres=cv.connectedComponentsWithStats(((l>182)&(sat<89)).astype('uint8'))
    spots=[]
    scale=min(h,w)/427
    dark=(l<79)
    def box(a,x,y,rx,ry):
        b=a[max(0,round(y-ry)):round(y+ry+1),max(0,round(x-rx)):round(x+rx+1)]
        return float(b.mean()) if b.size else 0.
    for (_,_,b,d,n),(x,y) in zip(stats[1:],centres[1:]):
        if not (.09*w<x<.91*w and h*.030<y<y0*.89 and 2<=n<=125*scale**2 and max(b,d)<=18*scale):continue
        if min(d,b)<.2*max(d,b):continue
        k=box(dark,x,y,max(b,4*scale),max(d,4*scale))
        if k<.15:continue
        spots.append((x,y,n,k))
    if not 2<=len(spots)<460:return None
    proposals=[]
    # Only a narrow range of eye separations is credible at standing scale.
    spots.sort()
    for i,(x,y,n,k) in enumerate(spots):
        for xx,yy,m,k2 in spots[i+1:]:
            d=xx-x
            if d>h*.114:break
            if d<h*.029 or abs(y-yy)>d*.21 or max(n,m)>min(n,m)*3.6:continue
            u=(xx+x)/2;v=(yy+y)/2
            if max(n,m)>d*d*.11:continue
            a=box(warm,u,v+.26*d,d*.29,d*.35)
            b=box(warm,u,v+.52*d,d*.48,d*.18)
            if min(a,b)<.36:continue
            # Symmetry plus chromatic evidence. Eye reflections retain a
            # dark pupil surround where flat clothing buttons usually don't.
            score=.85*a+.66*b+.6*min(k,k2)+.19*min(n,m)/max(n,m)-abs(y-yy)/d
            score-=.5*abs(u-w*.5)/w+.28*v/h
            proposals.append((score,u,v,d))
    return max(proposals) if proposals else None

def protect(s,original):
    h,w=original.shape
    eye=eyes(s)
    if eye is None or eye[0]<1.46:
        return original.copy(),'legacy' if original.any() else 'review'
    score,u,v,d=eye
    if original.any():
        y,x=np.nonzero(original)
        if abs(v-y.mean())>max(d*2.3,np.ptp(y)*1.4) or abs(u-x.mean())>d*1.6:
            return original.copy(),'legacy'
        close=(abs(u-x.mean())<d*.42 and abs(v-y.mean())<d*.45 and 1.30*d<np.ptp(x)<3.9*d)
        if close:return original.copy(),'confirmed'
        if score<1.58 and original[round(v),round(u)]:return original.copy(),'legacy'
    # Approximate cheek and jaw extent from the eye line, deliberately keep
    # the mask conservative above the brows and below the jaw.
    hull=np.array([[-1.08,-.15],[-.74,-.53],[.74,-.53],[1.08,-.15],[1.01,.4],
                   [.63,.78],[0,1.05],[-.63,.78],[-1.01,.4]])
    guard=cv.fillConvexPoly(np.zeros((h,w),'uint8'),np.rint(hull*d+[u,v]).astype('int32'),1)>0
    return guard,'paired'
