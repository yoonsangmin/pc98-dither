"""Character cel experiment. No model, file name, positional template or target image.

Inputs are the original upload pipeline's sampled RGB, base RGB, face guard,
region rules and RGB444 swatches.  Return indices, not new RGB pixels.
"""
import json
import cv2 as cv
import numpy as np
from scipy.spatial import cKDTree
from cel_guard import protect

def lab(x):
    return cv.cvtColor(np.ascontiguousarray(x.reshape(-1,1,3),np.float32)/255,
                       cv.COLOR_RGB2Lab).reshape(x.shape)

def luma(x):
    return x.astype('f') @ np.array([.299,.587,.114],'f')

def box(a,r=1):
    return cv.boxFilter(a.astype('f'),-1,(2*r+1,)*2,borderType=cv.BORDER_REPLICATE)

def expand(m,r=1):
    return cv.dilate(m.astype('uint8'),np.ones((2*r+1,)*2,'uint8'))>0

def spread(x,r=1):
    v=cv.morphologyEx(x,cv.MORPH_GRADIENT,np.ones((2*r+1,)*2,'uint8'))
    return v.max(-1) if x.ndim==3 else v

def nearest(p,x):
    return cKDTree(lab(p)).query(x)[1].astype('uint8')

def sparse_accent(s,p,face,q):
    """Recover a conspicuous missing face accent, only with a cheap donor."""
    if face.sum()<80 or len(p)<8:return None
    pixels=s[face]
    L=lab(p)
    hsv=cv.cvtColor(pixels[:,None,:],cv.COLOR_RGB2HSV)[:,0,:]
    err=cKDTree(L).query(lab(pixels))[0]
    keep=(hsv[:,1]>=157)&(hsv[:,2]>110)&(err>=24)
    # Do not promote the antialiased skin/ink boundary itself to an accent.
    keep&=(hsv[:,0]<4)|(hsv[:,0]>23)
    # Circular hue window resists a split at the red seam.
    tol=max(6,round(len(pixels)*.0015))
    if keep.sum()<tol:return None
    hues=hsv[:,0].astype(int)
    buckets=np.bincount(hues[keep],weights=err[keep],minlength=180)
    best=np.argmax(sum(np.roll(buckets,i) for i in range(-6,7)))
    mask=keep&(abs((hues-best+90)%180-90)<=7)
    if mask.sum()<tol:return None
    color=np.median(pixels[mask],0)
    if best>=170 or best<=3:
        # A hint of rose makes this red reusable in fabric highlights.
        color=np.maximum(color,[0,28,48])
    color=(np.rint(color/17)*17).astype('uint8')
    if cKDTree(L).query(lab(color))[0]<20:return None
    d,ids=cKDTree(L).query(L,k=2)
    count=np.bincount(q.ravel(),minlength=len(p))
    loss=d[:,1]**2*(count+2*np.bincount(q[face],minlength=len(p)))
    can=(d[:,1]<15)&(count<count[ids[:,1]]*.65)&(count<q.size*.024)
    can&=np.bincount(q[face],minlength=len(p))<face.sum()*.105
    can[[L[:,0].argmin(),L[:,0].argmax()]]=False
    if not can.any():return None
    j=np.argmin(np.where(can,loss,np.inf))
    return int(j),color,int(ids[j,1])

def palette_plan(s,p,q,face,alpha):
    pal=p.copy()
    L=lab(p)
    accent=sparse_accent(s,p,face,q)
    if accent:
        j,col,_=accent
        pal[j]=col
    # Cool the printed shadow of a very light, nearly neutral field.  Its
    # actual edges must contain a coherent lower-value band, not isolated AA.
    y=luma(p)
    pale=(y>215)&(np.ptp(p,axis=1)<=47)
    main=pale[q] & (alpha>0)
    # Exclude neutral backdrops that happen to be lighter than the subject.
    ids=np.unique(np.r_[q[0],q[-1],q[:,0],q[:,-1]],return_counts=True)
    for k,n in zip(*ids):
        if n>.28*(q.shape[0]+q.shape[1])*2:main[q==k]=False
    cool=[]
    if main.sum()>=max(128,q.size*.018):
        for j,c in enumerate(p):
            if accent and j==accent[0]:continue
            if not (120<=y[j]<=200 and 0<=int(c[0])-int(c[1])<=57
                    and 0<=int(c[1])-int(c[2])<=47 and np.ptp(c)<=90):continue
            part=(q==j)&(alpha>0)
            if part.sum()<64 or (part&face).sum()>.05*part.sum():continue
            core=part&(box(part)>.55)
            if core.sum()<50:continue
            border=core&expand(main,4)
            if border.sum()<40 or border.sum()<core.sum()*.32:continue
            # Require a substantial contact length relative to the ink area;
            # avoid donating a whole skin or leather ramp to one small patch.
            src=s[core]
            if np.median(src[:,0].astype('f')-src[:,1])>42:continue
            cool.append((border.sum(),int(j)))
        if cool:
            j=max(cool)[1]
            value=float(y[j])
            dst=np.clip(np.rint((value+np.array([24,-8,24]))/17),0,15)*17
            if not np.all(pal==dst,1).any():pal[j]=dst
        else:j=None
    else:j=None
    return pal,accent,j

def tidy(s,q,z,p,lock,allow):
    """Remove quantization specks without cutting continuous one-pixel ink."""
    Y=luma(s)
    L=luma(p)
    z=z.copy()
    counts=np.zeros(z.shape,np.uint8)
    winner=z.copy()
    own=np.zeros_like(z)
    for j in range(len(p)):
        c=np.rint(box(z==j)*9).astype('uint8')
        won=c>counts
        winner[won]=j;counts[won]=c[won]
        own[z==j]=c[z==j]
    # Insist on local agreement on both color and lightness.
    median=cv.medianBlur(Y,3)
    remove=(own<=2)&(counts>=6)&(abs(Y-median)<15)&~lock
    remove&=np.take_along_axis(allow,winner[...,None],2)[...,0]
    z[remove]=winner[remove]
    # Close a dark stroke only when both opposite neighbours support it
    # and it is already a local valley in the source.
    pad=np.pad(z,1,mode='edge')
    lo=L[z].copy(); ink=z.copy()
    for dx,dy in ((1,0),(0,1),(1,1),(-1,1)):
        a=pad[1+dy:1+dy+len(z),1+dx:1+dx+z.shape[1]]
        b=pad[1-dy:1-dy+len(z),1-dx:1-dx+z.shape[1]]
        use=(a==b)&(L[a]+21<lo)&(Y> L[a]-10)&(Y<L[a]+46)&(Y+9<median)
        use&=(L[a]<112)&~lock&np.take_along_axis(allow,a[...,None],2)[...,0]
        ink[use]=a[use];lo[use]=L[a[use]]
    z[:]=ink
    return z

def selector(shape):
    y,x=np.indices(shape)
    return np.array([[0,2],[3,1]],np.uint8)[y%2,x%2]

def bands(s,q,z,p,face,alpha,allow,*,width=4,cloth=None):
    """Rank compatible ink pairs on a common boundary. Attach screen phase
    to the image, not to each individual patch. Edges without broad support
    on both sides are kept solid."""
    contrast=luma(p)
    labp=lab(p)
    L=luma(s)
    chrom=np.linalg.norm(labp[:,1:],axis=1)
    hue=np.degrees(np.arctan2(labp[:,2],labp[:,1]))
    visible=alpha>0
    free=visible & ~face & (L>=19)
    screen=selector(q.shape)
    out=z.copy()
    # Source nearest swatch, excluding fragile one-pixel line details.
    core=np.zeros(q.shape,bool)
    support=[]
    for i in range(len(p)):
        m=(q==i)&visible
        solid=box(m)
        core|=m&(solid>.59)
        support.append(box((solid>.56)&m,width))
    active=free&core
    score=np.zeros(q.shape,'f')
    chosen=np.zeros(q.shape,'uint8')
    rank=np.zeros(q.shape,'uint8')
    for a in range(len(p)):
        for b in range(a+1,len(p)):
            i,j=(a,b) if contrast[a]<contrast[b] else (b,a)
            dy=contrast[j]-contrast[i]
            if dy<9 or dy>98 or contrast[i]<14:continue
            gap=abs((hue[i]-hue[j]+180)%360-180)
            pale=(contrast[j]>205 and chrom[j]<23 and chrom[i]<39)
            if i==cloth and not pale:continue
            if not pale and gap>42 and max(chrom[i],chrom[j])>=23:continue
            if not pale and abs(chrom[i]-chrom[j])>40:continue
            d,e=support[i],support[j]
            m=active&((q==i)|(q==j))&(d>.067)&(e>.067)&((d+e)>.72)&allow[...,i]&allow[...,j]
            if not m.any():continue
            # A true step remains mostly solid. A gradual transition can
            # occupy a wider strip. Use the native source to weight both.
            t=(L-contrast[i])/dy
            avg=e/np.maximum(.01,d+e)
            ratio=.86*avg+.14*np.clip(t,0,1)
            k=np.clip(np.rint(ratio*4),0,4).astype('uint8')
            benefit=np.minimum(d,e)*(d+e)
            m&=(k>0)&(k<4)&(benefit>score)
            score[m]=benefit[m]
            chosen[m]=np.where(screen[m]<k[m],j,i)
            rank[m]=k[m]
    out[rank>0]=chosen[rank>0]
    return out,rank

def paired_folds(q,p,cloth,allow,lock):
    """Admit only the two adjacent colors of a continuous cloth fold.
    User-defined exclusions are applied after this automatic rule."""
    if cloth is None:return
    pale=(luma(p)>215)&(np.ptp(p,axis=1)<=47)
    for i in np.flatnonzero(pale):
        light=(q==i)&~lock
        shade=(q==cloth)&~lock
        contact=(expand(light,2)&shade)|(expand(shade,2)&light)
        _,cc,st,_=cv.connectedComponentsWithStats(expand(contact).astype('uint8'))
        ok=(st[:,4]>60)&(st[:,2:4].max(1)>12)
        ok[0]=False
        ok=expand(ok[cc],4)&(light|shade)
        allow[ok,i]=True
        allow[ok,cloth]=True

def bevel(q,z,p,s,lock,alpha,allow,rank,width):
    """One-sided grazing light on large opaque colored silhouettes.
    Never infer a new swatch. Skip neutral backgrounds, skin-like ramps,
    small details and incoherent patches."""
    old=z.copy()
    h,w=q.shape
    y,x=np.indices(q.shape)
    screen=selector(q.shape)
    L=luma(p)
    hsv=cv.cvtColor(p[:,None],cv.COLOR_RGB2HSV)[:,0].astype('f')
    scale=max(.5,min(h,w)/427)
    size=max(3,round(width*scale*2.5))
    dark=(luma(s)<22)|(alpha==0)
    wide=box(dark,3)>.75
    for i,(hue,sat,v) in enumerate(hsv):
        if not (sat>73 and 56<v<212) or 3<hue<31:continue
        m=(q==i)&~lock
        if m.sum()<q.size*.004:continue
        diff=abs((hsv[:,0]-hue+90)%180-90)
        valid=(L>L[i]+12)&(L<L[i]+103)&(diff<=15)&(hsv[:,1]>64)
        if not valid.any():continue
        j=np.argmin(np.where(valid,abs(L-L[i]-34)+diff*2,np.inf))
        _,ids,st,_=cv.connectedComponentsWithStats(m.astype('uint8'))
        ok=(st[:,4]>=q.size*.002)&(st[:,2:4].min(1)>size)
        ok[0]=False
        body=ok[ids]&m
        if not body.any():continue
        # Look upstream along the incoming light, only at silhouettes.
        k=cv.GaussianBlur(wide.astype('f'),(0,0),max(1,size*.32))
        shadow=k[np.maximum(0,y-size),np.maximum(0,x-size)]
        inner=cv.distanceTransform(body.astype('uint8'),cv.DIST_L2,5)
        t=np.clip(.9-inner/(size*1.45),0,1)
        weight=np.rint(np.clip(t*(shadow*1.32),0,1)*4).astype('uint8')
        active=(weight>0)&body&(inner>1)&(rank==0)&(z==i)&(box(m)>.75)&allow[...,j]
        # Isolated dots don't read as a band.
        active&=box(active,2)>.32
        z[active&(screen<weight)]=j
        rank[active&(weight<4)]=weight[active&(weight<4)]
    return z!=old

def fine_marks(s,z,p,face):
    """Recover short subdued ink marks that had collapsed into single dots.
    Stay within flat warm planes, away from the edge of a face or an eye."""
    if not face.any(): return
    y=luma(s)
    contrast=box(y,2)-y
    yy=luma(p)
    mid=cv.medianBlur(y,5)
    inside=(box(face,2)>.995)&(cv.erode(y,np.ones((5,5),'uint8'))>77)
    skin=(s[...,0].astype(float)-s[...,1]>17)&(mid>115)
    seed=inside&skin&(contrast>24)&(contrast<70)&(yy[z]<mid-16)
    if not seed.any():return
    dark=cv.erode(np.where(seed,yy[z],255).astype('f'),np.ones((1,3),'uint8'))
    line=inside&skin&(mid-y>8)&(mid-y<23)&(dark<mid-20)&(yy[z]>mid-10)
    # A single isolated luma dip may have acquired a bright halo below it.
    glare=expand(seed)&inside&skin&(yy[z]>mid+23)&(abs(y-mid)<6)
    for i in range(len(p)):
        if (line&(dark==yy[i])).any():z[line&(dark==yy[i])]=i
    if glare.any():z[glare]=nearest(p,lab(s[glare]))

def calculate(inputs,width=4):
    s,p,a,face,alpha=[inputs[k] for k in ('s','p','base','face','alpha')]
    face,method=protect(s,face)
    x=lab(s)
    q=nearest(p,x)
    z=nearest(p,lab(a))
    lock=face|(alpha==0)
    original=inputs['face']
    rules=json.loads(str(inputs['rules']))
    perm=np.ones((len(rules),len(p)),bool)
    for r,(_,ban) in enumerate(rules):perm[r,ban]=False
    allow=perm[inputs['zones']]
    np.put_along_axis(allow,q[...,None],True,2)
    allow[face]=True
    # Preserve all legacy marks on the face. Suppress coverage in flat
    # interiors and break up old low-contrast texture in quiet shadow planes.
    quiet=(spread(cv.bilateralFilter(s,5,28,2),3)<23)&~(lock|original)
    B=np.where(quiet,q,z)
    alt,accent,cloth=palette_plan(s,p,q,face,alpha)
    paired_folds(q,p,cloth,allow,lock)
    C,rank=bands(s,q,B,p,face|original,alpha,allow,width=width,cloth=cloth)
    D=tidy(s,q,B,p,lock|original,allow)
    E=B.copy()
    # New guards cover previously unprotected features. Do not lock legacy
    # dither speckles into the newly protected flat skin.
    E[face&~original]=q[face&~original]
    if accent:
        j,col,old=accent
        E[E==j]=old
        fix=(nearest(alt,x)==j)&face
        E[fix]=j
        allow[...,j]=face
    fine_marks(s,E,alt,face)
    # Keep fine lines from the cleanup pass. Start interiors from a solid
    # field; only the new band generator can add pattern.
    q2=q.copy()
    if accent:q2[q==j]=old
    np.put_along_axis(allow,q2[...,None],True,2)
    F=tidy(s,q2,q2,alt,lock,allow)
    F[lock]=E[lock]
    F,bandsF=bands(s,q2,F,alt,face,alpha,allow,width=width,cloth=cloth)
    H=F.copy()
    light_rank=bandsF.copy()
    glow=bevel(q2,H,alt,s,lock,alpha,perm[inputs['zones']],light_rank,width)
    return dict(A=z,B=B,C=C,D=D,E=E,F=F,P=q,old=p,p=alt,band=bandsF,bandC=rank,face=face,method=method,
                H=H,glow=glow,light_rank=light_rank,accent=accent[0] if accent else None,cloth=cloth)
