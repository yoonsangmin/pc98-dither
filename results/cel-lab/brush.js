/* Shared pixel brush. No DOM or generative services. Coordinates in native pixels. */
(function(host,factory){
  const api=factory()
  if(typeof module==='object' && module.exports) module.exports=api
  else host.CelInk=api
})(globalThis,function(){
 'use strict'
 const fmt='cel-ink-1'
 const screens={
  check:[[0,2],[3,1]],
  fine:[[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]],
  dot:[[14,9,6,12],[8,2,0,5],[7,1,3,10],[13,4,11,15]],
  slash:[[0,5,10,15],[4,9,14,3],[8,13,2,7],[12,1,6,11]]
 }
 const clamp=(n,min,max)=>Math.max(min,Math.min(max,n))
 const byte=n=>Number.isInteger(n)&&n>=0&&n<=255
 const color=c=>Array.isArray(c)&&c.length===3&&c.every(v=>byte(v)&&v%17===0)
 const palette=p=>Array.isArray(p)&&p.length>0&&p.length<=16&&p.every(color)&&new Set(p.map(c=>c.join(','))).size===p.length
 const ink=(n,k)=>Number.isInteger(n)&&n>=0&&n<k
 const valid=(ok,msg)=>{if(!ok) throw Error(msg||'채색 파일 형식을 확인해 주세요.')}
 function empty(scene){
  const {w,h,sha,hash,inks}=scene
  return {format:fmt,w,h,sha,hash,inks,face:true,layers:[]}
 }
 function validate(s,p){
  const {w,h,inks}=s
  valid(p&&p.format===fmt&&Array.isArray(p.layers)&&p.layers.length<=500,'이 편집기에서 저장한 채색 JSON을 선택해 주세요. 최대 500개 레이어입니다.')
  valid(w===p.w&&h===p.h&&s.sha===p.sha&&s.hash===p.hash&&JSON.stringify(p.inks)===JSON.stringify(inks),'원화나 밑그림이 다릅니다. 같은 원화와 버전을 먼저 여세요.')
  valid(palette(inks)&&(!p.colors||(palette(p.colors)&&p.colors.length===inks.length)),'중복이 없는 RGB444 팔레트가 필요합니다.')
  valid(typeof p.face==='boolean')
  const point=q=>Array.isArray(q)&&q.length===2&&q.every(v=>Number.isInteger(v)&&Math.abs(v)<=2048)
  let budget=0,work=0
  for(const l of p.layers){
   valid(l&&typeof l.name==='string'&&l.name.length<=100&&typeof l.on==='boolean')
   valid(['path','area','flood','box'].includes(l.shape)&&['flat','linear','radial','soft','restore','protect','open'].includes(l.mode))
   valid(ink(l.b,inks.length)&&(l.a===-1||ink(l.a,inks.length))&&Object.hasOwn(screens,l.pattern))
   valid([l.lo,l.hi].every(v=>byte(v)&&v<=100)&&byte(l.r)&&l.r<=96)
   valid(l.zone===-1||ink(l.zone,s.names.length))
   valid(Array.isArray(l.clip)&&l.clip.length<=inks.length&&l.clip.every(v=>ink(v,inks.length)))
   valid(Array.isArray(l.axis)&&l.axis.length===2&&l.axis.every(point))
   valid(Array.isArray(l.paths)&&l.paths.length>0&&l.paths.length<=100)
   valid(!l.cuts||(Array.isArray(l.cuts)&&l.cuts.length<=100&&l.cuts.every(c=>c&&Array.isArray(c.points)&&byte(c.r)&&c.r<=96)))
   for(const [i,a] of [...l.paths,...(l.cuts||[]).map(c=>c.points)].entries()){
    const cut=i>=l.paths.length?l.cuts[i-l.paths.length]:null
    valid(Array.isArray(a)&&a.length&&a.every(point))
    valid(cut||l.shape==='path'||(l.shape==='area'?a.length>=3:a.length===(l.shape==='box'?2:1)))
    budget+=a.length
    if(cut||l.shape==='path'){
     const r=cut?cut.r:l.r
     for(let j=0;j<a.length;j++){
      const [x,y]=a[j],[u,v]=a[j-1]||a[j]
      work+=(Math.abs(x-u)+2*r+1)*(Math.abs(y-v)+2*r+1)
     }
    }else if(l.shape==='area')work+=h*a.length
    else work+=w*h
   }
  }
  valid(budget<=80000&&work<=2e8,'한 파일에 붓질이 너무 많습니다. 작업을 나눠 주세요.')
  return p
 }
 function layer(opts={}){
  return Object.assign({name:'새 붓질',on:true,shape:'path',mode:'flat',a:-1,b:0,pattern:'check',
    lo:0,hi:100,r:4,paths:[],axis:[[0,0],[0,32]],zone:-1,clip:[]},opts)
 }
 function tone(pattern,x,y,density){
  const tile=screens[pattern],n=tile.length
  return tile[y%n][x%n]<Math.round(clamp(density,0,100)*n*n/100)
 }
 function engine(s){
  const {w,h,base,alpha,zones,face,inks}=s,n=w*h
  valid(Number.isInteger(w)&&Number.isInteger(h)&&w>0&&h>0&&w<=480&&h<=640&&palette(inks))
  valid([base,alpha,zones,face].every(a=>a&&a.length===n)&&base.every(v=>ink(v,inks.length)))
  const weights=new Uint8Array(n), touched=new Int32Array(n), seen=new Uint8Array(n)
  let cache=new WeakMap(),used=0
  function compile(l,transient){
   if(!transient&&cache.has(l))return cache.get(l)
   let count=0
   const accepts=new Uint8Array(16)
   if(l.clip.length)for(const i of l.clip)accepts[i]=1
   else accepts.fill(1)
   const ok=i=>alpha[i]>0&&(l.zone<0||zones[i]===l.zone)&&accepts[base[i]]
   function put(i,val=255){
    if(!val||weights[i]>=val||!ok(i))return
    if(!weights[i])touched[count++]=i
    weights[i]=val
   }
   function path(a,r=l.r,remove=false){
    const rr=r*r
    const set=remove?i=>{weights[i]=0}:put
    for(let j=0;j<a.length;j++){
     const [x,y]=a[j-1]||a[0],[u,v]=a[j]
     const dx=u-x,dy=v-y,len=dx*dx+dy*dy
     const x1=Math.min(w-1,Math.max(x,u)+r),y1=Math.min(h-1,Math.max(y,v)+r)
     // A one-pixel pen must be continuous even on shallow diagonals.
     if(!r){
      const steps=Math.max(1,Math.abs(dx),Math.abs(dy))
      for(let k=0;k<=steps;k++){
       const ax=Math.round(x+dx*k/steps),ay=Math.round(y+dy*k/steps)
       if(ax>=0&&ax<w&&ay>=0&&ay<h)set(ay*w+ax)
      }
      continue
     }
     for(let b=Math.max(0,Math.min(y,v)-r);b<=y1;b++){
      for(let c=Math.max(0,Math.min(x,u)-r);c<=x1;c++){
       const t=len?clamp(((c-x)*dx+(b-y)*dy)/len,0,1):0
       const dist=(c-x-t*dx)**2+(b-y-t*dy)**2
       if(dist<=rr)set(b*w+c,l.mode==='soft'?1+Math.round(254*(1-Math.sqrt(dist)/r)):255)
      }
     }
    }
   }
   function area(a){
    let low=h,high=0
    for(const [,y] of a){low=Math.min(low,y);high=Math.max(high,y)}
    for(let y=Math.max(0,low);y<Math.min(h,high);y++){
     const hits=[],t=y+.5
     for(let i=0;i<a.length;i++){
      const [x1,y1]=a[i],[x2,y2]=a[(i+1)%a.length]
      if((y1>t)!==(y2>t))hits.push(x1+(x2-x1)*(t-y1)/(y2-y1))
     }
     hits.sort((a,b)=>a-b)
     for(let j=0;j<hits.length-1;j+=2){
      for(let x=Math.max(0,Math.ceil(hits[j]-.5));x<Math.min(w,hits[j+1]-.5);x++)put(y*w+x)
     }
    }
   }
   function flood([[x,y]]){
    if(x<0||x>=w||y<0||y>=h)return
    const start=y*w+x,ink=base[start],q=[start]
    if(!ok(start))return
    seen.fill(0);seen[start]=1
    function push(i){if(!seen[i]&&base[i]===ink&&ok(i)){seen[i]=1;q.push(i)}}
    for(let j=0;j<q.length;j++){
     const i=q[j]
     put(i)
     if(i%w>0)push(i-1)
     if(i%w<w-1)push(i+1)
     if(i>=w)push(i-w)
     if(i<n-w)push(i+w)
    }
   }
   function box([[x,y],[u,v]]){
    for(let b=Math.max(0,Math.min(y,v));b<=Math.min(h-1,Math.max(y,v));b++)
     for(let a=Math.max(0,Math.min(x,u));a<=Math.min(w-1,Math.max(x,u));a++)put(b*w+a)
   }
   for(const line of l.paths)({path,area,flood,box})[l.shape](line)
   if(l.cuts?.length){
    for(const c of l.cuts)path(c.points,c.r,true)
    let kept=0
    for(let j=0;j<count;j++)if(weights[touched[j]])touched[kept++]=touched[j]
    count=kept
   }
   const ix=touched.slice(0,count),value=new Uint8Array(count)
   const [[x0,y0],[x1,y1]]=l.axis,dx=x1-x0,dy=y1-y0,length=Math.max(1,dx*dx+dy*dy)
   for(let k=0;k<count;k++){
    const i=ix[k],x=i%w,y=Math.floor(i/w)
    let t=1
    if(l.mode==='soft')t=(weights[i]-1)/254
    if(l.mode==='linear')t=((x-x0)*dx+(y-y0)*dy)/length
    if(l.mode==='radial')t=Math.sqrt(((x-x0)**2+(y-y0)**2)/length)
    const density=l.lo+(l.hi-l.lo)*clamp(t,0,1)
    value[k]=tone(l.pattern,x,y,density)?l.b:l.a===-1?255:l.a
    weights[i]=0
   }
   const pass={ix,value}
   if(!transient&&used+count<=4000000){cache.set(l,pass);used+=count}
   return pass
  }
  function render(doc,preview=null){
   validate(s,doc)
   const pixels=base.slice(),lock=doc.face?face.slice():new Uint8Array(n)
   const layers=preview?[...doc.layers,preview]:doc.layers
   const info=layers.map(()=>({area:0,changed:0,blocked:0}))
   // A late protective stroke also shields earlier paint. Layer order only
   // affects which masks override each other and which paints cover others.
   for(let phase=0;phase<2;phase++){
    layers.forEach((l,j)=>{
     const mask=l.mode==='protect'||l.mode==='open'
     if(!l.on||mask!==(phase===0))return
     const {ix,value}=compile(l,l===preview)
     const stat=info[j];stat.area=ix.length
     for(let k=0;k<ix.length;k++){
      const i=ix[k]
      if(mask){const v=+(l.mode==='protect');if(!!lock[i]!==!!v)stat.changed++;lock[i]=v;continue}
      if(lock[i]){stat.blocked++;continue}
      const v=l.mode==='restore'?base[i]:value[k]
      if(v!==255&&pixels[i]!==v){pixels[i]=v;stat.changed++}
     }
    })
   }
   let diff=0,onFace=0,protectedCount=0
   const changedInk=inks.map((c,j)=>!!doc.colors&&c.some((v,k)=>v!==doc.colors[j][k]))
   for(let i=0;i<n;i++){
    if(lock[i]){
     protectedCount++
     valid(!changedInk[base[i]],'보호 구역과 공유하는 색입니다. 해당 색을 복원하거나 보호 범위를 조정하세요.')
    }
    if(alpha[i]&&(pixels[i]!==base[i]||changedInk[pixels[i]])){diff++;if(face[i])onFace++}
   }
   return {pixels,lock,info,diff,onFace,protectedCount}
  }
  return {render,compile,reset:()=>{cache=new WeakMap();used=0}}
 }
 function channels(s,doc,rendered){
  const p=doc.colors||s.inks,rgba=new Uint8ClampedArray(s.w*s.h*4)
  for(let i=0,k=0;i<s.base.length;i++,k+=4){
   const c=p[rendered.pixels[i]]
   rgba[k]=c[0];rgba[k+1]=c[1];rgba[k+2]=c[2];rgba[k+3]=s.alpha[i]
  }
  return rgba
 }
 return {fmt,screens,engine,channels,empty,layer,tone,validate}
})
