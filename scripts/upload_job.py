"""One upload per CPU worker. No uploaded artwork is written to the project."""
import sys,os,io,json,base64,contextlib,subprocess,traceback
os.environ.update(CUDA_VISIBLE_DEVICES='',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2')
from pathlib import Path
with contextlib.redirect_stdout(sys.stderr):
 import numpy as np,cv2
 from PIL import Image,ImageOps
 from character_sampling import sample
 from restore98 import run,lab,norm,palette
 from character_depth import grid
 from finish_lab import trial,gray,near,blur,pair,pg,rank,BAYER
 from color_fill import mix
 from shade_density import density_b
 from skin_auto import analyse
 from skin_rescreen import match_inks,rescreen
 from rim_light import bridge
 from face_ramp import suppress_weak_glints
 from cloth_spill import cloth_levels

def encode(data):return base64.b64encode(data).decode()
def zones(s,a,p,alpha,opt):
 # Same classifier and recommendation code as the brush editor.
 js=Path('results/regions/ink.js').read_text(encoding='utf8')+"""
const buf=require('fs').readFileSync(0),n=buf.length/8,[w,p,opt]=JSON.parse(process.argv[1])
let zs=autoZones(buf.subarray(0,n*4),w,buf.subarray(n*4),p,opt)
let ids=Buffer.alloc(n)
zs.forEach((l,i)=>l.mask.forEach((v,k)=>{if(v)ids[k]=i}))
console.log(JSON.stringify({ids:ids.toString('base64'),rules:zs.map(l=>[l.name,l.suggested])}))
"""
 args=json.dumps([s.shape[1],p.tolist(),opt])
 out=json.loads(subprocess.check_output(['node','-e',js,args],input=np.dstack((s,alpha)).tobytes()+np.dstack((p[a],alpha)).tobytes(),timeout=30))
 ids=np.frombuffer(base64.b64decode(out['ids']),np.uint8).reshape(a.shape)
 rules=np.ones((len(out['rules']),len(p)),bool)
 for i,(_,ban) in enumerate(out['rules']):rules[i,ban]=False
 return out,rules[ids]

def style(key,s,p,a,q,guard,allow,depth):
 if key=='A':return a.copy()
 if key=='plain' or len(p)<2:return q.copy()
 data=trial('toneB',depth=depth,permissions=allow,live=(s,a,p,q,guard))
 if key in data:return data[key].copy()
 b=data['B']
 Y=gray(s);g=cv2.morphologyEx(Y,cv2.MORPH_GRADIENT,np.ones((3,3),'uint8'))
 if key=='hy':return np.where(g>32,b,a)
 # Derive material roles from the actual swatches instead of wizard slot numbers.
 X=lab(s);l=lab(p);y,x=np.indices(q.shape)
 wine=(l[:,1]>13)&(l[:,2]>-17)&(l[:,0]<68)
 hair=(l[:,2]<-12)&(l[:,0]<65)
 cloth=(l[:,0]>62)&(norm(l[:,1:])<35)
 free=~guard&(Y>14);soft=free&(g<54)
 other,t=pair(X,p,q,allow)
 flat=soft&(g<6)&(abs(Y-blur(Y,3))<2.5)
 dots=pg(.55*t+.45*blur(t,1),y,x)
 Q=np.where(flat,q,np.where(soft&(t>.065),np.where(dots,other,q),a))
 if key=='Q':return Q
 T=Q.copy()
 for family,target,bias in [(wine,[23,16,-29],.23),(cloth,[57,15,-22],.16),(hair,[76,12,-18],.13)]:
  j=int(norm(l-target).argmin())
  if l[j,2]>-4:continue
  v=l[j]-l[q];r=X-l[q]
  t1=np.clip((r*v).sum(2)/((v*v).sum(2)+.001)+bias,0,.375)
  m=soft&family[q]&(g>3)&(norm(r-t1[...,None]*v)<norm(r)+6)&pg(t1,y,x)
  if allow is not None:m&=allow[...,j]
  T[m]=j
 if key=='T':return T
 band=soft&(g>6)&(g<44)&(wine|hair)[q]&(Y<121)
 V=np.where(band&(abs(gray(p[T])-Y)<30)&(blur(band,1.5)>.45),T,a)
 if key=='V':return V
 grain=np.random.default_rng(9816).standard_normal(a.shape).astype('f')
 noise=rank(grain-blur(grain,.9));clump=rank(blur(grain,.72))
 dark=(Y<47)&(g<20)
 if key=='1':
  check=np.where((BAYER[y%4,x%4]+.5)/16<np.round(blur(t,.72)*8)/8,other,q)
  z=np.where(soft&(t>.065)&(Y<208),check,b)
 elif key=='2':
  z=np.where(soft&hair[q],T,V)
  z=np.where(soft&cloth[q]&(g>9)&(Y<191),Q,z)
  z=np.where(free&(data['N']!=a)&(g>36),data['N'],z)
 elif key=='3':
  z=np.where(cloth[q]&(Y>184),a,T)
  z=np.where(soft&wine[q]&(Y>49)&(noise<.34),data['L'],z)
 elif key=='4':
  z=np.where(soft&(clump<.32),Q,data['L'])
  z=np.where(soft&hair[q]&(noise<.45),T,z)
  z=np.where(cloth[q]&(Y>205),a,z)
 else:raise ValueError('Unknown preset')
 return np.where(guard,a,np.where((g>32)&(b!=a),b,np.where(dark,q,z)))

def source_palette(im,alpha,limit,depth,tones,steps,face_pixels):
 # Cluster the unscaled artwork. Transparent pixels cannot donate colors.
 # Bound histogram working memory for very large originals.
 stride=max(1,int(np.ceil(np.sqrt(im.width*im.height/4000000))))
 pixels=np.asarray(im)[::stride,::stride][alpha[::stride,::stride]]
 if not len(pixels):pixels=np.asarray(im)[alpha]
 p=palette(pixels,limit)
 if not len(tones) or limit<6:return grid(p,depth)
 # Adjust nearby warm slots rather than prepend skin inks and truncate the
 # brightest colors. Preserve shared highlights and the darkest outline.
 targets=lab(tones)
 chosen=set()
 for j,amount in [(1,.50),(0,.65),(2,0)]:
  colors=lab(p)
  cost=norm(colors-targets[j])
  ok=(colors[:,1]>0)&(colors[:,2]>0)&(cost<24)
  ok[0]=False
  if j!=2:ok[-1]=False
  if chosen:ok[list(chosen)]=False
  if j==0:ok&=colors[:,0]<targets[1,0]-4
  if j==2:ok&=colors[:,0]>targets[1,0]+4
  if ok.any():
   k=int(np.argmin(np.where(ok,cost,np.inf)))
   chosen.add(k)
   p[k]=np.rint((1-amount)*p[k]+amount*tones[j])
 # Reuse skin-adjacent inks first. Only displace low-cost redundant colors.
 extra=list(np.percentile(face_pixels,[25,75],axis=0))[:steps-3] if steps>3 and len(face_pixels) else []
 for n,c in enumerate([tones[1],tones[0],tones[2],*extra]):
  dist=norm(lab(p)-lab(c))
  admissible=dist<(5 if n>=3 else 18)
  if n in (1,2):
   snapped=lab(grid(p,depth))
   mid=snapped[norm(snapped-targets[1]).argmin(),0]
   admissible&=(snapped[:,0]-mid)*(-1 if n==1 else 1)>4
  if admissible.any():
   chosen.add(int(np.where(admissible,dist,np.inf).argmin()))
   continue
  if dist.min()<3:continue
  if len(p)<limit:
   chosen.add(len(p));p=np.vstack([p,np.rint(c).astype('uint8')]);continue
  from scipy.spatial import cKDTree
  l=lab(p);counts=np.bincount(cKDTree(l).query(lab(pixels[::max(1,len(pixels)//50000)]))[1],minlength=len(p))
  loss=cKDTree(l).query(l,k=2)[0][:,1]**2*counts
  loss[list(chosen|{0,len(p)-1})]=np.inf
  k=int(loss.argmin())
  if np.isfinite(loss[k]):
   chosen.add(k);p[k]=np.rint(c)
 return grid(p,depth)

def face_finish(s,p,q,mask,slots,rim):
 # Keep eye ink and highlights. Stabilize only the connected skin ramp.
 z=q.copy()
 if not slots or not mask.any():return z
 lo,mid,hi=slots
 y=gray(s);v=y[mask]
 smooth=cv2.medianBlur(y,3)
 lum=gray(p[None])[0]
 low=(lum[lo]+lum[mid])/2
 high=max(low+1,np.clip((lum[mid]+lum[hi])/2,*np.percentile(v,[92,96])))
 clean=np.where(abs(smooth-y)<8,smooth,y)
 take=mask&np.isin(q,slots)
 z[take]=np.take(slots,np.searchsorted([low,high],clean[take]))
 if rim:z=bridge(s,mask,z,slots,wide=True)
 return suppress_weak_glints(s,p,z,mask,slots)

def regional_layers(s,p,q,base,skin,face,tones,slots,allow):
 # Generic regions use their two best admissible inks. Skin gets its own
 # measured ramp and shadow-edge rule. Only explicit region overrides use these.
 other,t=pair(lab(s),p,q,allow)
 g=cv2.morphologyEx(gray(s),cv2.MORPH_GRADIENT,np.ones((3,3),'uint8'))
 y,x=np.indices(q.shape)
 order=(BAYER[y%4,x%4]+.5)/16
 result=[encode(base.astype('uint8').tobytes())]
 for strength in (.6,1,1.4):
  z=np.where((g<54)&(t>.045),np.where(order<np.minimum(.5,t*strength),other,q),base)
  if slots:
   body=rescreen(s,base,p,strength,detected=(skin,face,tones))[0]
   z[skin]=body[skin]
  z[face]=base[face]
  result.append(encode(z.astype('uint8').tobytes()))
 return result

def background_indices(s,p,o,mask=None):
 from background_job import bg_settings,paint
 spec=bg_settings(o)
 q=near(p,lab(s))
 if len(p)==1:return q,q.copy()
 if spec[0]=='legacy':
  from joint98 import recover
  _,base=run(Image.fromarray(s),None,fixed=p,mixed_only=True)
  z,_=recover(s,p,q,base,'scene',None)
 else:z,_=paint(s,p,q,spec,o,mask)
 return q,z

def fit_source(im,o,bg):
 width,height=int(o.get('width',640 if bg else 480)),int(o.get('height',400 if bg else 640))
 resize=o.get('resize',True)
 fill=bg and resize and o.get('fill',True)
 scale=min(1,width/im.width,height/im.height) if resize else 1
 size=(width,height) if fill else tuple(round(v*scale) for v in im.size)
 if min(size)<8 or size[0]*size[1]>2400000 or max(size)>4096:raise ValueError('출력은 한 변 8~4096, 전체 240만 픽셀 이하로 설정하세요.')
 opt=dict(method='lanczos' if bg else 'oe',mode='k-centroid',patch=3,thick=3,sharp='none',match=False,weight='current',adaptive=True,mix=85,recover=False)
 opt.update(o.get('sampling',{}));opt['hint']=0
 if opt['method']=='legacy':opt['patch']=4
 visible=np.asarray(im.getchannel('A'))>=128
 rgb=im.convert('RGBa').convert('RGBA').convert('RGB')
 a=im.getchannel('A')
 if fill:
  a=ImageOps.fit(a,size,method=1)
  if opt['method']=='lanczos':small=ImageOps.fit(rgb,size,method=1)
  else:
   ratio=min(rgb.width/width,rgb.height/height)
   cropped=ImageOps.fit(rgb,tuple(max(1,round(v*ratio)) for v in size),method=1)
   small=sample(cropped,size,opt)
 else:
  a=a.resize(size,1)
  small=sample(rgb,size,opt) if scale<1 else rgb
 alpha=(np.asarray(a)>=128).astype('uint8')*255
 if not alpha.any():raise ValueError('불투명한 픽셀이 없습니다.')
 s=np.array(small.resize(size,1))
 if bg and not alpha.all():
  # Transparent margins must not donate black to the scene palette.
  from scipy.ndimage import distance_transform_edt
  idx=distance_transform_edt(alpha==0,return_distances=False,return_indices=True)
  s=s[tuple(idx)]
 return rgb,s,alpha,visible,opt,scale

def process(o):
 raw=base64.b64decode(o['image'].split(',')[-1],validate=True)
 im=Image.open(io.BytesIO(raw),formats=['PNG','JPEG','WEBP'])
 if im.width*im.height>16000000 or max(im.size)>10000:raise ValueError('원화는 1600만 픽셀 이하, 한 변 10000 이하로 선택하세요.')
 im=ImageOps.exif_transpose(im).convert('RGBA')
 orig=im.size
 bg=o.get('preset','character')=='background'
 im,s,alpha,visible,opt,scale=fit_source(im,o,bg)
 h,w=alpha.shape;size=w,h
 skin=np.zeros((h,w),bool);face=skin.copy();slots=[];tones=[]
 note='피부 감지 끔'
 if not bg and o.get('skin',True):
  try:
   pt=o.get('point')
   if pt:pt=[min(d-1,max(0,int(t*d))) for d,t in zip(size,pt)]
   skin,face,tones=analyse(s,pt,o.get('mode','contour'))
   note='얼굴 감지'
   if scale<1 and o.get('soft',True) and opt['method'] in ('oe','hybrid'):
    weak=np.array(sample(im,size,dict(opt,thick=min(1,int(opt['thick'])))))
    # Soften a margin around the detected head, then measure on the actual input.
    radius=max(1,round(np.sqrt(face.sum())*.13))
    expanded=cv2.dilate(face.astype('uint8'),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*radius+1,)*2))
    wt=blur(expanded,max(1,radius*.45))[...,None]
    s=np.rint(s*(1-wt)+weak*wt).astype('uint8')
    try:skin,face,tones=analyse(s,pt,o.get('mode','contour'))
    except ValueError:note+=' · 첫 감지 범위 사용'
  except ValueError:note='얼굴 미감지 · 볼을 직접 지정할 수 있습니다.'
 depth=o.get('depth','rgb444')
 limit=max(2,min(16,int(o.get('limit',10 if bg else 16))))
 mode=o.get('budget','D')
 if bg and mode not in ('D','E'):raise ValueError('배경 팔레트 방식 오류')

 if o.get('palette'):
  p=np.asarray(o['palette'],float)
  if p.ndim!=2 or p.shape[1]!=3 or not 1<=len(p)<=limit or not ((p>=0)&(p<=255)).all():raise ValueError('팔레트를 확인하세요.')
  p=grid(p,depth)
 elif bg:
  from background_job import design,bg_settings
  spec=bg_settings(o)
  p,_=design(s,limit,mode,spec[2])
  p=grid(p,depth)
 else:
  p=source_palette(im,visible,limit,depth,tones,max(3,min(5,int(o.get('steps',3)))),s[skin&face])
 if not bg:
  p=np.unique(p,axis=0);p=p[np.argsort(lab(p)[:,0])]
 if bg and 'regionMask' in o:
  mask=np.frombuffer(base64.b64decode(o['regionMask'],validate=True),np.uint8).reshape(h,w)>0
  _,z=background_indices(s,p,o,mask)
  return dict(indices=encode(z.astype('uint8').tobytes()))
 if len(tones):
  try:slots=match_inks(p,tones)
  except ValueError:note+=' · 피부 3색 분리 불가'
 guard=face if o.get('face',True) else np.zeros_like(face)
 key=o.get('key','hy')
 pristine=None
 def draw(allow):
  nonlocal pristine
  q,a=run(Image.fromarray(s),None,fixed=p,allowed=allow,mixed_only=True)
  if key!='plain':
   if o.get('strength',.65):a=mix(s,p,q,a,float(o.get('strength',.65)),allow)
   if o.get('density',True):a=density_b(a,p)
  z=style(key,s,p,a,q,guard,allow,depth)
  if guard.any():
   clean=face_finish(s,p,q,guard&skin,slots,o.get('rim',True))
   z[guard]=clean[guard]
  pristine=z.copy()
  if slots and key!='plain' and o.get('body',1):
   z=rescreen(s,z,p,float(o.get('body',1)),detected=(skin,face,tones))[0]
  if allow is not None:
   bad=~np.take_along_axis(allow,z[...,None],2)[...,0];z[bad]=q[bad]
   bad_base=~np.take_along_axis(allow,pristine[...,None],2)[...,0]
   pristine[bad_base]=q[bad_base]
  return q,z
 if bg:
  q,z=background_indices(s,p,o)
  pristine=q
  key=o.get('pattern','pg')
  note='배경 · '+mode+' · '+('Pixelglade C' if key=='pg' and not o.get('grid') else key)
 else:q,z=draw(None)
 opt=dict(limit=max(3,min(20,int(o.get('zones',12)))),sensitivity=int(o.get('sense',2)),matte=o.get('matte','off' if bg else 'auto'))
 info,allow=zones(s,z,p,alpha,opt)
 allow[skin|guard]=True
 np.put_along_axis(allow,q[...,None],True,axis=2)
 old=z
 if not bg and key!='plain' and o.get('pre',True) and not allow.all():q,z=draw(allow)
 extra=regional_layers(s,p,q,pristine,skin,face,tones,slots,allow if o.get("pre",True) else None) if key!="plain" else []
 layers=() if bg else cloth_levels(s,z,p,skin,face,slots,skin|face)
 def png(rgb):
  buf=io.BytesIO();Image.fromarray(np.dstack((rgb,alpha))).save(buf,format='PNG')
  return 'data:image/png;base64,'+encode(buf.getvalue())
 return dict(extra=extra,w=w,h=h,orig=orig,p=p.tolist(),src=png(s),layers=[png(p[v]) for v in (z,*layers)],face=encode(guard.tobytes()),zones=info,note=note,delta=int((z!=old).sum()))

if __name__=='__main__':
 try:
  with contextlib.redirect_stdout(sys.stderr):result=process(json.load(sys.stdin))
 except Exception as e:
  traceback.print_exc();result={'error':str(e)[:180] or '입력과 옵션을 확인해 주세요.'}
 print(json.dumps(result))
