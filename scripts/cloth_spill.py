"""Remove only stray skin inks in pale cloth. No pose or palette indices."""
import cv2
import numpy as np
from skin_auto import lab,norm

def clean_cloth(source,indices,palette,skin,face,inks):
    r,g,b=source.astype('f').transpose(2,0,1)
    # Find connected pale cloth with cool shadow support. Leave peach fabric alone.
    pale=(g>89)&(b>g-32)&(r-b<68)&((b>154)|(r-b<42))&(b-r<72)&(r-g<63)&(b-g<72)
    eligible=pale&~skin&~face
    _,labels,stats,_=cv2.connectedComponentsWithStats(eligible.astype('uint8'))
    cool=np.bincount(labels[eligible&(b>r+5)],minlength=len(stats))
    keep=(stats[:,4]>=max(32,indices.size*.0037))&(cool>stats[:,4]*.03)
    cloth=eligible&keep[labels]
    # Include scattered red inks in light fabric, never solid crimson details.
    pr,pg,pb=palette.astype(float).T
    red=(pr-pg>65)&(pr-pb>54)
    warm=red.copy()
    warm[list(inks[:2])]=True
    stray=cloth&warm[indices]&((g>155)|np.isin(indices,inks[:2]))
    out=indices.copy()
    if not stray.any():return out
    # Choose from inks already used by this fold, preserving every other pixel.
    x=lab(source)[stray]
    best=np.full(len(x),np.inf)
    values=indices[stray].copy()
    for j,c in enumerate(lab(palette)):
        if warm[j]:continue
        support=cv2.boxFilter((cloth&(indices==j)).astype('f'),-1,(7,7),normalize=False)[stray]
        err=norm(x-c)
        use=(support>=3)&(err<best)&(err<24)
        best[use]=err[use]
        values[use]=j
    out[stray]=values
    return out

def suggest_cloth(source, indices, palette, skin, face, *, local_limit=1.25):
    """Conservative postpass. Return a proposal only, regardless of dither engine."""
    r,g,b=source.astype('f').transpose(2,0,1)
    pale=(g>89)&(b>g-32)&(r-b<68)&((b>154)|(r-b<42))&(b-r<72)&(r-g<63)&(b-g<72)
    eligible=pale&~skin&~face
    _,labels,stats,_=cv2.connectedComponentsWithStats(eligible.astype('uint8'))
    cool=np.bincount(labels[eligible&(b>r+5)],minlength=len(stats))
    cloth=eligible&(stats[labels,4]>=max(32,indices.size*.0037))&(cool[labels]>stats[labels,4]*.03)
    out=indices.copy()
    if not cloth.any():return out
    src=lab(source)
    colors=lab(palette)
    ink=colors[indices]
    # Compare the chromatic departure and the local color mixture against the master.
    # No skin slot numbers. A true warm stripe, blush or highlight must survive.
    axis=np.array([.6,.8],dtype='f')
    warmth=src[...,1:]@axis
    excess=(ink[...,1:]-src[...,1:])@axis
    def mean(x):return cv2.blur(x.astype('f'),(5,5))
    avg=mean(ink-src)
    detail=warmth-mean(warmth)
    test=cloth&(excess>9)&(warmth<22)&(detail<3)&(avg[...,1:]@axis>local_limit)
    if not test.any():return out
    original=ink[test]
    target=src[test]
    best=norm(original-target)-3
    values=indices[test].copy()
    residual=avg[test]
    for j,c in enumerate(colors):
        freq=mean((cloth&(indices==j)))[test]
        err=norm(target-c)
        # Skip if this dot helps the intended optical mix, even if individually far off.
        improves=norm(residual+(c-original)/25)<norm(residual)-.05
        use=(freq>=.16)&(err<best)&(err<16)&improves
        values[use]=j
        best[use]=err[use]
    out[test]=values
    return out

def cloth_levels(source, indices, palette, skin, face, inks, protected):
    """Nested edits. Strong additionally permits the legacy cloth ramp."""
    low=suggest_cloth(source,indices,palette,skin,face)
    mid=suggest_cloth(source,indices,palette,skin,face,local_limit=0)
    high=clean_cloth(source,indices,palette,skin,face,inks)
    # Even the strong pass must not erase a matching warm source accent.
    delta=lab(palette)[indices]-lab(source)
    keep=(delta[...,1:]@np.array([.6,.8],dtype='f'))<=3
    high[keep]=indices[keep]
    high[mid!=indices]=mid[mid!=indices]
    for z in (low,mid,high):
        z[protected]=indices[protected]
        assert np.array_equal(z[skin|face],indices[skin|face])
    return low,mid,high

