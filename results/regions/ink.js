/* Per-region palette constraints. RGB inputs are native-resolution RGBA buffers. */
const RegionInk=(()=>{
 const key=(a,i)=>a[i]*65536+a[i+1]*256+a[i+2]
 const distance=(r,g,b)=>r*r*2+g*g*3+b*b
 const order=[0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5]
 async function readPalette(url,a){
  const response=await fetch(url+'.png?v=455')
  const data=new DataView(await response.arrayBuffer())
  for(let k=8;k+12<=data.byteLength;){
   const len=data.getUint32(k)
   if(data.getUint32(k+4)===0x504c5445&&len<=48&&len%3===0){
    return Array.from({length:len/3},(_,i)=>[0,1,2].map(c=>data.getUint8(k+8+i*3+c)))
   }
   k+=len+12
  }
  return palette(a)
 }
 function palette(a){
  const colors=new Map()
  for(let i=0;i<a.length;i+=4)if(!colors.has(key(a,i)))colors.set(key(a,i),Array.from(a.slice(i,i+3)))
  return [...colors.entries()].sort((a,b)=>a[0]-b[0]).map(x=>x[1])
 }
 function map(p){return new Map(p.map((c,j)=>[key(c,0),j]))}
 // Refit only forbidden pixels to the source, with an ordered pair when it
 // improves the approximation enough to justify its visible contrast.
 function apply(dst,src,w,p,layers){
  const rules=layers.filter(l=>l.ban?.length)
  if(!rules.length)return 0
  const owner=new Uint8Array(dst.length/4),lookup=map(p)
  const allowed=rules.map((l,j)=>{
   for(let i=0;i<owner.length;i++)if(l.mask[i])owner[i]=j+1
   return p.filter((c,k)=>!l.ban.includes(k))
  })
  let count=0
  for(let i=0;i<owner.length;i++){
   const j=owner[i]-1,k=i*4
   if(j<0||!rules[j].ban.includes(lookup.get(key(dst,k))))continue
   const inks=allowed[j],r=src[k],g=src[k+1],b=src[k+2]
   let first,best=Infinity
   for(const c of inks){
    const e=distance(r-c[0],g-c[1],b-c[2])
    if(e<best){best=e;first=c}
   }
   if(!first)continue
   let result=first
   const threshold=(order[((i/w|0)%4)*4+i%4]+.5)/16
   for(const c of inks){
    if(c===first)continue
    const x=c[0]-first[0],y=c[1]-first[1],z=c[2]-first[2],len=distance(x,y,z)
    if(!len)continue
    const t=Math.min(.5,Math.round(16*(2*x*(r-first[0])+3*y*(g-first[1])+z*(b-first[2]))/len)/16)
    if(t<=0)continue
    const e=distance(r-first[0]-t*x,g-first[1]-t*y,b-first[2]-t*z)+.09*t*(1-t)*len
    if(e<best){best=e;result=threshold<t?c:first}
   }
   dst.set(result,k);count++
  }
  return count
 }
 function flood(i,w,seen,ok,put){
  const q=[i];seen[i]=1
  function visit(t){if(!seen[t]&&ok(t)){seen[t]=1;q.push(t)}}
  for(let a=0;a<q.length;a++){
   const u=q[a];put(u)
   if(u%w)visit(u-1);if(u%w<w-1)visit(u+1)
   if(u>=w)visit(u-w);if(u+w<seen.length)visit(u+w)
  }
  return q
 }
 function fill(src,w,m,i,tol){
  const k=i*4
  flood(i,w,new Uint8Array(m.length),u=>Math.max(...[0,1,2].map(j=>Math.abs(src[k+j]-src[4*u+j])))<=tol,u=>m[u]=1)
 }
 function areas(src,w){
  const n=src.length/4,seen=new Uint8Array(n),kind=new Uint8Array(n),found=[]
  for(let i=0;i<n;i++){
   const r=src[i*4],g=src[i*4+1],b=src[i*4+2]
   if(g>89&&b>g-32&&r-b<68&&(b>154||r-b<42)&&b-r<72&&r-g<63&&b-g<72)kind[i]=1
   else if(r>65&&r>g+35&&r>b+13&&b>=g-15)kind[i]=2
   else if(b>60&&b>g+22&&b>=r+7)kind[i]=3
   else if(g>60&&g>r+15&&g>b+8)kind[i]=4
  }
  for(let i=0;i<n;i++)if(kind[i]&&!seen[i]){
   const t=kind[i],q=flood(i,w,seen,j=>kind[j]===t,()=>{})
   if(q.length<Math.max(50,n*.002))continue
   if(t===1&&q.filter(j=>src[4*j+2]>src[4*j]+5).length<q.length*.03)continue
   found.push({t,q,name:['','밝은 천 후보','붉은 계열','보라·파랑 계열','초록 계열'][t]})
  }
  return found.sort((a,b)=>b.q.length-a.q.length).slice(0,10)
 }
 function recommend(src,base,p,m){
  if(!p.length)return []
  const lookup=map(p),used=p.map(()=>0),suspect=p.map(()=>0)
  let n=0
  for(let i=0;i<m.length;i++)if(m[i]){
   const k=i*4,id=lookup.get(key(base,k))
   if(id===undefined)continue
   used[id]++;n++
   const err=p.map(c=>distance(src[k]-c[0],src[k+1]-c[1],src[k+2]-c[2]))
   // Do not suggest banning dark contour inks or true accents.
   const c=p[id],lum=.299*c[0]+.587*c[1]+.114*c[2]
   if(lum>=85&&err[id]>1800&&Math.min(...err)<err[id]*.55)suspect[id]++
  }
  return used.flatMap((u,i)=>u>0&&u<n*.12&&suspect[i]>=u*.63?[i]:[])
 }
 return {readPalette,apply,fill,areas,recommend}
})()
function palettePanel(host,api){
 host.innerHTML=`<style>
 .inks{padding:10px;border:1px solid #554a65;border-radius:10px;background:#201c2c;color:#f6efff;margin:8px 0;font-size:14px}
 .inks summary{cursor:pointer;font-weight:700;padding:4px}.inks button,.inks select{font:inherit;padding:6px;max-width:100%;margin:2px}
 .inks .inkgrid{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:4px;margin:7px 0}
 .inks .inkgrid button{height:39px;padding:0;margin:0;border:1px solid #aaa;border-radius:6px;font-weight:bold}
 .inks .inkgrid button[aria-pressed=true]{border:2px solid #ff877e;background-image:linear-gradient(45deg,transparent 46%,#ff574f 47% 53%,transparent 54%)}
 .inks small{display:block;color:#d0c4df;line-height:1.55}
 .inks output{display:block;color:#ffcf94}
 </style><details class="inks"><summary>영역 편집 · 허용·금지 팔레트</summary>
 <label><input type="checkbox" id="inkOn" autocomplete="off"> 영역별 색 제한 적용</label> <output id="inkStatus"></output>
 <div><select id="inkAreas" aria-label="영역 추천"></select><button id="inkNew">추천 영역 추가</button></div>
 <small>원화의 비슷한 색이 이어진 곳을 찾습니다. 추천 영역은 새 레이어에 추가돼요.</small>
 <div id="inkTools"></div>
 <div><b id="inkName"></b> <button id="inkGuess">금지색 추천</button></div>
 <small>색을 눌러 허용과 금지를 바꾸세요. 빗금은 금지, 숫자는 팔레트 번호입니다.</small>
 <div class="inkgrid" id="inkGrid"></div>
 <button id="inkAllow">모두 허용</button><button id="inkOnly">한 색만 허용</button>
 <output id="inkInfo"></output><small>색을 하나 이상 금지한 영역끼리 겹치면 나중에 추가한 영역이 우선합니다. 원화의 반사광도 후보가 될 수 있어요.</small>
 </details>`
 const el=id=>host.querySelector('#'+id)
 let options=[],lastSrc=null,enabled=false
 function update(){
  const data=api.get()
  if(!data)return
  const {layer,p,src,w}=data
  if(lastSrc!==src){
   lastSrc=src;options=RegionInk.areas(src,w)
   el('inkAreas').replaceChildren(...options.map((a,i)=>new Option(a.name+' · '+a.q.length+' px',i)))
   el('inkNew').disabled=!options.length
  }
  const ban=layer.ban||[]
  el('inkName').textContent=layer.name
  el('inkGuess').textContent=layer.suggested?.length?'추천 금지색 선택 · '+layer.suggested.join(', '):'금지색 추천'
  for(const id of ['inkOn','inkGuess','inkOnly','inkAllow'])el(id).disabled=!p.length
  el('inkOn').checked=enabled
  el('inkGrid').replaceChildren(...p.map((c,i)=>{
   const b=document.createElement('button')
   b.textContent=i;b.style.backgroundColor='rgb('+c+')';b.style.color=c[0]*.3+c[1]*.6+c[2]*.1>135?'#111':'white'
   const label=i+' · #'+c.map(v=>v.toString(16).padStart(2,'0')).join('')+(ban.includes(i)?' 금지':' 허용')
   b.title=label;b.setAttribute('aria-label',label);b.setAttribute('aria-pressed',ban.includes(i))
   b.onclick=()=>set(ban.includes(i)?ban.filter(k=>k!==i):[...ban,i])
   return b
  }))
  el('inkInfo').textContent=ban.length?'금지 '+ban.join(', ')+' · 허용 '+(p.length-ban.length)+'색':'모든 색 허용'
 }
 function set(ban){
  const {layer,p}=api.get()
  if(ban.length>=p.length){el('inkInfo').textContent='최소 한 색은 허용해야 합니다.';return}
  api.before();layer.ban=ban;api.finish()
 }
 function suggest(){
  const {src,base,p,layer}=api.get()
  if(!layer.mask.some(Boolean)){el('inkInfo').textContent='먼저 영역을 지정하세요.';return}
  const ban=RegionInk.recommend(src,base,p,layer.mask)
  if(!ban.length){el('inkInfo').textContent='뚜렷한 이상색이 없어 현재 설정을 유지했어요.';return}
  set(ban)
 }
 el('inkOn').onchange=e=>{enabled=e.target.checked;api.draw()}
 el('inkNew').onclick=()=>{
  const a=options[+el('inkAreas').value]
  if(!a||!api.add(a)){el('inkInfo').textContent='영역 수 제한을 확인해 주세요.';return}
  suggest()
 }
 el('inkGuess').onclick=suggest
 el('inkAllow').onclick=()=>set([])
 const single=document.createElement('select');single.setAttribute('aria-label','단독 허용색')
 el('inkOnly').before(single)
 function refresh(){
  update()
  const data=api.get();if(!data)return
  const old=single.value
  single.replaceChildren(...data.p.map((c,i)=>new Option(i+'번',i)))
  if(old&&data.p[+old])single.value=old
 }
 el('inkOnly').onclick=()=>set(api.get().p.map((_,i)=>i).filter(i=>i!==+single.value))
 return {refresh,reset(){enabled=false;el('inkOn').checked=false},apply(dst,src,w,p,layers){
  const n=enabled?RegionInk.apply(dst,src,w,p,layers):0
  el('inkStatus').textContent=enabled?'적용 중 · '+n+' px 교체':'끔 · 원래 색 유지'
 }}
}

// Deterministic weighted k-means over a 5-bit histogram. Split large disconnected
// islands, but keep minor flecks with the nearest colour cluster.
// A flat matte can also be visible through enclosed gaps between limbs and props.
function matteMask(src,w,mode){
 const n=src.length/4,out=new Uint8Array(n),counts=new Map()
 if(mode==='off')return out
 const border=i=>i<w||i>=n-w||i%w===0||i%w===w-1
 let total=0,best=0,key=0,clear=0
 for(let i=0;i<n;i++){
  const j=i*4
  if(src[j+3]===0){out[i]=1;clear++}
  if(!border(i))continue
  total++
  if(src[j+3]!==255)continue
  const rgb=src[j]*65536+src[j+1]*256+src[j+2],v=(counts.get(rgb)||0)+1
  counts.set(rgb,v)
  if(v>best){best=v;key=rgb}
 }
 if(clear||best<total*.55)return out
 const r=key>>16,g=key>>8&255,b=key&255,near=new Uint8Array(n),queue=new Int32Array(n)
 for(let i=0;i<n;i++){
  const j=i*4
  near[i]=src[j+3]===255&&Math.max(Math.abs(src[j]-r),Math.abs(src[j+1]-g),Math.abs(src[j+2]-b))<=4
 }
 for(let i=0;i<n;i++)if(near[i]){
  let end=0,edge=false,flat=0,wide=0
  function add(k){if(near[k]){near[k]=0;queue[end++]=k}}
  add(i)
  for(let a=0;a<end;a++){
   const k=queue[a],j=k*4
   if(border(k))edge=true
   if(src[j]===r&&src[j+1]===g&&src[j+2]===b)flat++
   if(k%w) add(k-1)
   if(k%w<w-1)add(k+1)
   if(k>=w)add(k-w)
   if(k+w<n)add(k+w)
   if(k%w>=2&&k%w<w-2&&k>=2*w&&k<n-2*w&&
    [-2,2,-2*w,2*w].every(d=>{const t=j+d*4;return src[t]===r&&src[t+1]===g&&src[t+2]===b}))wide++
  }
  if(edge||mode==='auto'&&end>=Math.max(25,n*.001)&&flat>=end*.8&&wide>=end*.15)
   for(let a=0;a<end;a++)out[queue[a]]=1
 }
 return out
}
function autoZones(src,w,base,p,{limit=12,sensitivity=2,matte='auto'}={}){
 const bg=matteMask(src,w,matte),hasBg=bg.some(Boolean),budget=limit-Number(hasBg)
 const background={name:'배경',mask:bg,ban:[],suggested:[]}
 const size=src.length/4,bins=new Map(),lookup=new Uint16Array(size)
 for(let i=0;i<size;i++){
  const j=4*i,r=src[j],g=src[j+1],b=src[j+2],k=(r>>3)*1024+(g>>3)*32+(b>>3)
  if(bg[i])continue
  lookup[i]=k
  let v=bins.get(k)
  if(!v){v={k,r:0,g:0,b:0,n:0};bins.set(k,v)}
  v.r+=r;v.g+=g;v.b+=b;v.n++
 }
 const pts=[...bins.values()].sort((a,b)=>b.n-a.n)
 for(const t of pts){t.r/=t.n;t.g/=t.n;t.b/=t.n}
 const dist=(a,b)=>2*(a.r-b.r)**2+3*(a.g-b.g)**2+(a.b-b.b)**2
 if(!pts.length)return [background]
 const centers=[pts[0]]
 while(centers.length<Math.max(1,Math.ceil(budget*.65))){
  let best=0,pick=null
  for(const v of pts){
   let d=Infinity
   for(const c of centers)d=Math.min(d,dist(v,c))
   if(d<[0,2600,1400,640][sensitivity])continue
   const score=d*Math.sqrt(v.n)
   if(score>best){pick=v;best=score}
  }
  if(!pick)break
  centers.push(pick)
 }
 const labels=new Uint8Array(32768)
 for(let pass=0;pass<8;pass++){
  const sums=centers.map(()=>({r:0,g:0,b:0,n:0}))
  for(const v of pts){
   let best=Infinity,j=0
   for(let k=0;k<centers.length;k++){const d=dist(v,centers[k]);if(d<best){best=d;j=k}}
   labels[v.k]=j;const a=sums[j];a.r+=v.r*v.n;a.g+=v.g*v.n;a.b+=v.b*v.n;a.n+=v.n
  }
  sums.forEach((a,j)=>{if(a.n)centers[j]={r:a.r/a.n,g:a.g/a.n,b:a.b/a.n}})
 }
 const ids=Uint8Array.from(lookup,k=>labels[k]),seen=bg.slice(),components=[]
 const queue=new Int32Array(size),edge=[0,90,48,24][sensitivity]
 const minArea=Math.max(16,(size-bg.reduce((a,b)=>a+b))*[0,.018,.006,.0015][sensitivity])
 let end=0
 function push(j,k,t){
  if(seen[j]||ids[j]!==t)return
  const u=j*4,v=k*4
  if(Math.max(Math.abs(src[u]-src[v]),Math.abs(src[u+1]-src[v+1]),Math.abs(src[u+2]-src[v+2]))>edge)return
  seen[j]=1;queue[end++]=j
 }
 for(let i=0;i<size;i++)if(!seen[i]){
  const t=ids[i],start=end
  seen[i]=1;queue[end++]=i
  for(let h=start;h<end;h++){
   const j=queue[h]
   if(j%w)push(j-1,j,t)
   if(j%w<w-1)push(j+1,j,t)
   if(j>=w)push(j-w,j,t)
   if(j+w<size)push(j+w,j,t)
  }
  if(end-start>=minArea)components.push({t,q:queue.subarray(start,end)})
 }
 const used=new Set(),colors=centers.slice()
 for(const {t,q} of components.sort((a,b)=>b.q.length-a.q.length)){
  if(used.has(t)&&colors.length<budget){for(const i of q)ids[i]=colors.length;colors.push(centers[t])}
  used.add(t)
 }
 const groups=colors.map(({r,g,b})=>{
  const name=Math.max(r,g,b)<78?'암부':Math.max(r,g,b)-Math.min(r,g,b)<32?'무채색':b>r&&b>g?'보라·파랑':g>r?'초록':g>b+12?'황토·살구':r>g+70?'붉은색':'분홍·연보라'
  return {name:name+' #'+[r,g,b].map(x=>Math.round(x).toString(16).padStart(2,'0')).join(''),mask:new Uint8Array(size),ban:[]}
 })
 for(let i=0;i<size;i++)if(!bg[i])groups[ids[i]].mask[i]=1
 const result=groups.filter(l=>l.mask.some(Boolean)).map(l=>{l.suggested=p.length?RegionInk.recommend(src,base,p,l.mask):[];return l})
 return hasBg?[background,...result]:result
}

function zoneControls(host,canvas,api){
 host.innerHTML=`<div style="margin:6px 0"><b>색상 클러스터</b> <span id="clCount"></span>
 <div><label>배경 <select id="clMatte"><option value="auto">자동 · 내부 틈 포함</option><option value="edge">바깥만</option><option value="off">분리 끔</option></select></label></div>
 <div><label>영역 상한 <input id="clLimit" type="number" min="3" max="20" value="12" style="width:46px"></label>
 <label>민감도 <select id="clSense"><option value="1">낮음</option><option value="2" selected>중간</option><option value="3">높음</option></select></label></div>
 <small>설정 변경 후 다시 분류를 누르세요. 단색 배경과 투명 배경을 감지합니다.</small>
 <div><select aria-label="현재 클러스터" id="clCurrent"></select> <button id="clReset">다시 분류</button></div>
 <div><select id="clMerge" aria-label="합칠 영역"></select><button id="clJoin">현재에 병합</button></div>
 <div><select aria-label="클러스터 도구" id="clTool"><option value="">기존 도구</option><option value="pick">그림에서 영역 선택</option><option value="move">경계 수정 붓</option><option value="split">분할 붓</option><option value="erase">분할 지우개</option></select> <label>반경 <input type="range" min="1" max="36" value="7" style="width:80px" id="clSize"><span id="clRadius">7</span></label></div>
 <div><button id="clCommit">분할 확정</button><button id="clCancel">취소</button> <button id="clUndo">되돌리기</button></div>
 <small>‘다시 분류’는 수동 영역을 초기화합니다. 병합은 현재 영역의 설정을 따릅니다. 경계 수정 붓은 칠한 픽셀을 현재 영역으로 옮깁니다. 분할 붓으로 현재 영역 안을 칠하고 확정하세요.</small>
 <output id="clMsg" aria-live="polite"></output></div>`
 const el=id=>host.querySelector('#'+id),tool=el('clTool'),msg=el('clMsg')
 let draft=null,last=null,owner=null
 function cancel(){draft=null;last=null;owner=null;el('clCommit').disabled=el('clCancel').disabled=true;msg.textContent=''}
 function refresh(){
  const d=api.get();if(!d)return
  if(owner&&owner!==d.zones[d.active])cancel()
  const opts=d.zones.map((l,i)=>(i+1)+' · '+l.name)
  el('clCount').textContent=d.zones.length+'개 · 선택 '+d.zones[d.active].mask.reduce((a,b)=>a+b,0).toLocaleString()+' px'
  el('clCurrent').replaceChildren(...opts.map((s,i)=>new Option(s,i)));el('clCurrent').value=d.active
  el('clMerge').replaceChildren(...opts.flatMap((s,i)=>i===d.active?[]:[new Option(s,i)]))
  el('clJoin').disabled=d.zones.length<2
 }
 function choose(i){cancel();api.select(i);api.show();refresh();api.draw()}
 el('clCurrent').onchange=e=>choose(+e.target.value)
 el('clSize').oninput=e=>el('clRadius').textContent=e.target.value
 el('clJoin').onclick=()=>{
  const {zones,active}=api.get(),k=+el('clMerge').value
  if(k===active||!zones[k])return
  cancel();api.before()
  const m=zones[active].mask
  for(let i=0;i<m.length;i++)m[i]|=zones[k].mask[i]
  zones[active].suggested=[];zones.splice(k,1);api.select(active-(k<active?1:0));api.show();api.finish()
 }
 el('clReset').onclick=()=>{const limit=Math.min(20,Math.max(3,Math.round(+el('clLimit').value||12)))
  el('clLimit').value=limit
  cancel();api.reset({limit,sensitivity:+el('clSense').value,matte:el('clMatte').value});tool.value='';api.show();api.draw()}
 el('clUndo').onclick=()=>{cancel();api.undo();refresh();api.draw()}
 el('clCancel').onclick=()=>{cancel();api.draw()}
 el('clCommit').onclick=()=>{
  if(!draft)return
  const {zones,active}=api.get(),l=zones[active]
  if(zones.length>=24){msg.textContent='영역 24개까지 가능합니다.';return}
  if(!draft.some(Boolean)||!l.mask.some((v,i)=>v&&!draft[i])){msg.textContent='현재 영역의 일부만 칠해 주세요.';return}
  api.before()
  const copy={...l,suggested:[],name:l.name+' 분할',ban:[...(l.ban||[])],mask:draft}
  for(let i=0;i<draft.length;i++)if(draft[i])l.mask[i]=0
  l.suggested=[];zones.splice(active+1,0,copy);cancel();tool.value='pick';api.select(active+1);api.show();api.finish()
 }
 tool.onchange=()=>{if(!['split','erase'].includes(tool.value))cancel();if(tool.value)api.show();api.draw()}
 function paint(e){
  const {zones,active,w}=api.get(),m=zones[active].mask,[x,y,W,H]=api.crop(),r=canvas.getBoundingClientRect()
  const X=Math.floor(x+(e.clientX-r.left)*W/r.width),Y=Math.floor(y+(e.clientY-r.top)*H/r.height)
  if(X<x||X>=x+W||Y<y||Y>=y+H)return
  if(tool.value==='pick'){
   for(let j=zones.length-1;j>=0;j--)if(zones[j].mask[Y*w+X]){choose(j);return}
   return
  }
  const [a=X,b=Y]=last,R=+el('clSize').value,n=Math.max(1,Math.ceil(Math.hypot(a-X,b-Y)/R))
  for(let k=1;k<=n;k++){
   const cx=Math.round(a+(X-a)*k/n),cy=Math.round(b+(Y-b)*k/n)
   for(let v=Math.max(y,cy-R);v<=Math.min(y+H-1,cy+R);v++)for(let u=Math.max(x,cx-R);u<=Math.min(x+W-1,cx+R);u++){
    if((cx-u)**2+(cy-v)**2>R*R)continue
    const i=v*w+u
    if(tool.value==='move'){for(const l of zones)l.mask[i]=0;m[i]=1}
    else if(m[i])draft[i]=tool.value==='split'?1:0
   }
  }
  last=[X,Y];api.draw()
 }
 canvas.addEventListener('pointerdown',e=>{
  if(!tool.value||!api.get()||!e.isPrimary)return
  e.preventDefault();e.stopImmediatePropagation();api.show()
  if(tool.value==='pick'){paint(e);return}
  const d=api.get()
  if(tool.value==='move')api.before()
  else{
   owner=d.zones[d.active];draft??=new Uint8Array(owner.mask.length)
   el('clCommit').disabled=el('clCancel').disabled=false
  }
  last=[];canvas.setPointerCapture(e.pointerId);paint(e)
 },true)
 canvas.addEventListener('pointermove',e=>{if(last&&e.isPrimary){e.stopImmediatePropagation();paint(e)}},true)
 function end(){if(!last)return;last=null;if(tool.value==='move'){for(const l of api.get().zones)l.suggested=[];api.finish()}}
 canvas.addEventListener('lostpointercapture',end)
 cancel()
 return {refresh,clear(){cancel();tool.value=''},overlay(data){
  if(!draft)return
  let n=0
  for(let i=0;i<draft.length;i++)if(draft[i]){data.set([255,158,49],i*4);n++}
  msg.textContent='주황색 분할 선택 '+n+' px'
 }}
}
