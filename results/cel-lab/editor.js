/* Studio UI. Layers are immutable after every edit so pixel masks can be cached. */
'use strict'
const $=id=>document.getElementById(id),ink=CelInk,clamp=(v,a,b)=>Math.max(a,Math.min(b,v))
const cv=$('scene'),ctx=cv.getContext('2d'),ov=$('overlay'),pen=ov.getContext('2d'),view=$('view')
const media=matchMedia('(max-width:900px)')
let s,doc,initial,renderer,rendered,selected=-1,draft,tool='path',slot='b',extend=false,baseBuffers={},id,importSession=false
let undo=[],redo=[],zoom=1,dx=0,dy=0,autoFit=true,gesture=null,held=false,mask=false,grid=false,space=false
let toastTimer,tick=0,loadVersion=0,activePane='tool',cursor,override,points=new Map(),saved=false,loading=false
let showArea=false,cutSize=5
const modes={soft:'부드러운 붓',flat:'일정한 밀도',linear:'방향 혼색',radial:'원형 혼색',protect:'보호',open:'보호 해제',restore:'밑그림 복원'}
const tools={path:'드래그해서 칠하세요. 한 획이 한 레이어가 됩니다.',box:'맞은편 꼭짓점까지 끌어 사각형을 채우세요.',area:'영역을 둘러 그리고 손을 떼면 채워집니다.',flood:'밑그림에서 연결된 같은 색을 채웁니다.',axis:'시작점부터 끝점까지 끌어 무늬의 방향과 길이를 정하세요.',move:'선택한 레이어를 드래그해 위치를 바꾸세요.',pick:'화면을 누르면 칠한 결과의 색을 가져옵니다.',zone:'화면을 눌러 자동 분류된 영역 하나를 고르세요.',clip:'누른 위치의 밑그림 색만 허용합니다.',pan:'끌어서 이동하세요. 맞춤으로 되돌릴 수 있습니다.',erase:'이전의 붓질을 가리고 그 자리에 F를 복원합니다.'}
const titles={mage:'마법사',traveler:'등불 여행자',portrait:'기도하는 수녀',knight:'푸른 머리 기사',ae6:'마법사 2',paint:'이전 채색'}
tools.pencil='색 B로 한 픽셀씩 그립니다. 끊어진 선과 작은 장식에 쓰세요.'
const isMask=l=>['protect','open'].includes(l.mode)
const groups={light:'빛과 혼색',ink:'선·장식',legs:'다리 명암',manual:'내 붓질'}
const hex=c=>'#'+c.map(x=>x.toString(16).padStart(2,'0')).join('')
const item=()=>selected>=0?doc.layers[selected]:draft
const colors=()=>doc.colors||s.inks
const maxZoom=20
function notify(msg,delay=3200){
 clearTimeout(toastTimer);$('notice').textContent=msg;$('notice').hidden=false
 toastTimer=setTimeout(()=>$('notice').hidden=true,delay)
}
function setPane(v){
 activePane=v
 const small=media.matches
 $('left').classList.toggle('mobhide',small&&(v==='layers'||v==='full'))
 $('right').classList.toggle('mobhide',small&&v!=='layers')
 for(const k of ['paint','mask','tool'])$(k+'Panel').classList.toggle('mobhide',small&&v!==k)
 for(const el of $('mobile').querySelectorAll('[data-pane]'))el.classList.toggle('on',el.dataset.pane===v)
 if(small)$('left').scrollTop=0
}
function chooseTool(t){
 if(!doc)return
 showArea=false
 if(['move','axis'].includes(t)&&selected<0){notify('먼저 레이어 이름을 눌러 선택하세요.');return}
 if(t==='axis'&&['open','protect','restore'].includes(item().mode)){notify('색을 칠한 레이어에서 방향을 바꿀 수 있어요.');return}
 if(!['path','box','area','flood'].includes(t)||(extend&&t!==item().shape))extend=false
 if(t==='pencil'){
   const {b,zone,clip}=item()
   fresh();draft={...draft,b,zone,clip,mode:'flat',hi:100,r:0};slot='b'
 }else if(tool==='pencil'&&t==='path'){draft={...draft,mode:'soft',hi:75,r:9}}
 if(t==='erase'){fresh();draft.mode='restore';sync()}
 if(['area','box','flood'].includes(t)&&selected<0&&draft.mode==='soft')draft.mode='flat'
 if(tool==='erase'&&t!=='erase'&&draft.mode==='restore')draft.mode=t==='path'?'soft':'flat'
 if(['area','box','flood','path'].includes(t)&&selected>=0&&!extend){
    const last=item();fresh();draft={...draft,a:last.a,b:last.b,hi:last.hi,lo:last.lo,clip:last.clip,zone:last.zone,
      mode:!['protect','open','restore'].includes(last.mode)&&t==='path'?'soft':'flat',r:last.r,pattern:last.pattern}
 }
 tool=t
 if(['path','pencil','area','box','flood','erase'].includes(t))$('viewMenu').value='result'
 sync();paint()
}
function fresh(){
 selected=-1;extend=false;tool='path';showArea=false
 draft=ink.layer({name:'붓질',mode:'soft',r:9,b:Math.min(10,s.inks.length-1),hi:75})
 if(doc){sync();paint()}
}
function uiButton(label,fn,cls=''){
 const b=document.createElement('button');b.textContent=label;b.className=cls;b.onclick=fn;return b
}
function storageKey(asset=s,kind=id){
 return 'cel-ink-doc1/'+(kind==='custom'?'upload/':'example/')+asset.sha+'/'+asset.hash
}
function persist(){
 if(importSession){
  $('storage').textContent='작업 파일을 열었습니다. 변경한 내용은 작업 저장으로 내려받으세요.'
  return
 }
 try{
  localStorage.setItem(storageKey(),JSON.stringify(doc));saved=true
 }catch{saved=false}
 $('storage').textContent=saved?(id==='custom'?'이 브라우저에 붓질 저장됨 · 원화를 다시 열면 복구됩니다.':'이 브라우저에 붓질 저장됨 · 다른 기기에서는 작업 JSON을 여세요.'):'저장 공간 부족 · 작업 JSON을 저장하세요.'
}
function change(next,sel=selected,update=true){
 const prev=doc
 try{
  const out=renderer.render(next)
  if(undo.length>=80)undo.shift()
  undo.push({doc:prev,selected});redo=[]
  doc=next;rendered=out;selected=sel;override=null
  if(selected<0&&['move','axis','cut'].includes(tool)){tool='path';extend=false;showArea=false}
  persist()
  if(update)sync()
  else stats()
  paint();return true
 }catch(e){notify(e.message);sync();return false}
}
function historyStep(from,to){
 if(!from.length||loading)return
 const a=from.pop();to.push({doc,selected})
 doc=a.doc;selected=a.selected
 tool=selected>=0?'move':'path';extend=false;gesture=null;override=null;showArea=false
 rendered=renderer.render(doc);persist();sync();paint()
}
function patch(delta,full=true){
 if(selected===-1){draft={...draft,...delta};syncSettings();paint();return}
 const layers=doc.layers.slice()
 layers[selected]={...item(),...delta}
 return change({...doc,layers},selected,full)
}
function toggle(k){
 const layers=doc.layers.slice();layers[k]={...layers[k],on:!layers[k].on}
 change({...doc,layers})
}
function select(k){
 if(k<0||k>=doc.layers.length)return
 selected=k;extend=false;tool='move';showArea=false
 $('viewMenu').value='result'
 if(isMask(item()))mask=true
 sync();setPane('tool');paint()
}
function shift(d){
 const k=selected+d
 if(selected===-1||k<0||k>=doc.layers.length)return
 const a=doc.layers.slice()
 ;[a[selected],a[k]]=[a[k],a[selected]]
 change({...doc,layers:a},k)
}
function list(){
 const el=$('layers'),y=el.scrollTop,children=[]
 for(let k=doc.layers.length-1;k>=0;k--){
  const l=doc.layers[k],stat=rendered.info[k]
  const row=document.createElement('div')
  row.className='entry'+(k===selected?' selected':'')+(l.on?'':' off')
  const eye=uiButton(l.on?'●':'○',()=>toggle(k),'eye')
  eye.setAttribute('aria-label',l.name+(l.on?' 숨기기':' 보이기'))
  const text=uiButton('',()=>select(k),'title')
  const b=document.createElement('strong'),n=document.createElement('small')
  b.textContent=l.name||'이름 없는 레이어'
  n.textContent=modes[l.mode]+' · '+(l.on?stat.changed.toLocaleString()+' px':'꺼짐')
  text.append(b,n)
  const chip=document.createElement('span');chip.className='chip';chip.style.background=isMask(l)?'#78dacf':hex(colors()[l.b])
  row.append(eye,chip,text);children.push(row)
 }
 if(!children.length){const p=document.createElement('section');p.textContent='붓을 그으면 여기에 추가됩니다.';children.push(p)}
 el.replaceChildren(...children);el.scrollTop=y
 $('count').textContent=doc.layers.length
 $('higher').disabled=selected<0||selected>=doc.layers.length-1;$('lower').disabled=selected<1
 $('master').disabled=!doc.layers.some(l=>!isMask(l))
 $('master').textContent=doc.layers.some(l=>l.on&&!isMask(l))?'모두 숨김':'모두 표시'
 const bar=$('groupBar');bar.replaceChildren()
 for(const [key,name] of Object.entries(groups)){
   const matches=l=>!isMask(l)&&(l.group||'manual')===key
   if(!doc.layers.some(matches))continue
   const on=doc.layers.some(l=>matches(l)&&l.on)
   const button=uiButton(name,()=>change({...doc,layers:doc.layers.map(l=>matches(l)?{...l,on:!on}:l)}))
   button.dataset.group=key;button.setAttribute('aria-pressed',on);bar.append(button)
 }
 bar.hidden=!bar.childElementCount
}
function stats(){
 $('undo').disabled=undo.length===0;$('redo').disabled=redo.length===0
 $('size').textContent=s.w+' × '+s.h+' · '+s.inks.length+'색'
 $('changed').textContent='Δ '+rendered.diff.toLocaleString()+' px'
 const state=rendered.onFace?'얼굴 안 '+rendered.onFace+' px 변경':s.face.includes(1)?'얼굴 변화 0 px':'얼굴 자동 감지 보류'
 $('status').textContent='F 대비 '+rendered.diff.toLocaleString()+' px · '+state
 if(selected>=0){
  const a=rendered.info[selected]
  $('status').textContent=!item().on?'이 레이어는 꺼져 있습니다.':('범위 '+a.area.toLocaleString()+' · 보호 '+a.blocked.toLocaleString()+' · 변경 '+a.changed.toLocaleString()+' px')
 }
}
function swatch(k,clip=false){
 const col=colors()[k]
 const b=uiButton('',()=>{
  if(clip){
   const ar=item().clip.slice(),i=ar.indexOf(k)
   if(i<0)ar.push(k);else ar.splice(i,1)
   patch({clip:ar})
  }else patch({[slot]:k})
 })
 b.style.background=hex(col);b.title=k+' · '+hex(col)
 b.setAttribute('aria-label',(clip?'허용색 ':'팔레트 ')+k)
 const t=document.createElement('span');t.textContent=k;b.append(t)
 b.classList.toggle('on',clip?item().clip.includes(k):item()[slot]===k)
 return b
}
function shade(){
 const l=item(),p=colors(),c=$('shade').getContext('2d'),back=p[l.a]||p[l.clip[0]]||p[0]
 for(let y=0;y<16;y++)for(let x=0;x<120;x++){
  const amount=l.mode==='flat'?l.hi:l.lo+(l.hi-l.lo)*x/119
  c.fillStyle=hex(ink.tone(l.pattern,x,y,amount)?p[l.b]:back);c.fillRect(x,y,1,1)
 }
 const n=ink.screens[l.pattern].length**2,steps=Array.from({length:n+1},(_,i)=>i*100/n)
 const nearest=v=>steps[Math.round(v*n/100)]
 $('density').textContent='실제 비율 '+(l.mode==='flat'?'':nearest(l.lo)+' → ')+nearest(l.hi)+'% · '+n+'칸 기준'
}
function syncSettings(){
 const l=item()
 for(const k of ['mode','r','pattern','lo','hi','name','zone'])$(k).value=l[k]
 $('guard').checked=doc.face
 $('guardDesc').textContent=({confirmed:'눈 위치와 자동 마스크 일치',legacy:'기존 자동 마스크 · 위치 확인 권장',paired:'눈 위치로 추정 · 위치 확인 권장',review:'자동 감지 보류 · 보호 범위를 직접 그려 주세요.'})[s.guard]||'보호 마스크 확인'
 $('guardDesc').textContent+=' · 현재 보호 '+rendered.protectedCount.toLocaleString()+' px'
 for(const k of ['lo','hi','r'])$(k+'Val').value=k==='r'?(2*l.r+1)+' px':l[k]+'%'
 $('loTitle').textContent=l.mode==='soft'?'바깥':'시작'
 $('hiTitle').textContent=l.mode==='soft'?'중심':l.mode==='flat'?'밀도':'끝'
 $('lo').parentElement.hidden=l.mode==='flat'
 $('r').disabled=selected>=0&&l.shape!=='path'&&tool!=='cut'
 if(tool==='cut'){$('r').value=cutSize;$('rVal').value=(cutSize*2+1)+' px'}
 const noColor=['open','protect','restore'].includes(l.mode)
 $('hi').disabled=$('lo').disabled=$('pattern').disabled=noColor
 $('guide').textContent=extend?'기존 레이어와 같은 도구로 범위를 더 그리세요.':tool==='cut'?'이 레이어에서만 붓으로 덜어 내세요. 아래 레이어가 보입니다.':tools[tool]
 for(const b of $('tools').children)b.classList.toggle('on',b.dataset.tool===tool)
 $('hand').classList.toggle('on',tool==='pan')
 $('getZone').classList.toggle('on',tool==='zone')
 $('getInk').classList.toggle('on',tool==='clip')
 $('title').textContent=selected<0?'새 붓질':'레이어 수정'
 $('editline').hidden=selected<0
 $('morePaint').classList.toggle('on',extend)
 $('cut').classList.toggle('on',tool==='cut')
 $('showArea').classList.toggle('on',showArea)
 $('unCut').hidden=!l.cuts?.length
 $('fresh').disabled=false
 const p=colors(),k=l[slot]
 for(const key of ['a','b']){
  const el=$(key),idx=l[key],mark=document.createElement('i')
  mark.style.background=idx===-1?'repeating-conic-gradient(#999 0 25%,#444 0 50%) 50% / 9px 9px':hex(p[idx])
  el.replaceChildren(mark,document.createTextNode(key.toUpperCase()+' '+(idx===-1?'밑색':idx)));el.classList.toggle('on',slot===key)
 }
 $('pickRGB').disabled=$('resetRGB').disabled=k===-1
 $('pickRGB').value=hex(p[k]||p[0]);$('hex').textContent=k<0?'밑색':hex(p[k])
 $('swatches').replaceChildren(...p.map((_,i)=>swatch(i)))
 $('clips').replaceChildren(...p.map((_,i)=>swatch(i,true)))
 $('clipInfo').textContent=l.clip.length?'선택한 색 번호 '+l.clip.join(', '):'현재 모든 색을 허용합니다. 색을 누르면 해당 색만 칠합니다.'
 $('btnMask').classList.toggle('on',mask);$('btnGrid').classList.toggle('on',grid)
 if(!noColor)shade()
 else $('shade').getContext('2d').clearRect(0,0,120,16)
}
function sync(){stats();syncSettings();list()}
function pack(scene){
 const obj={...scene}
 for(const k of ['base','face','alpha','zones','band']){
  if(!scene[k])continue
  let str=''
  for(let j=0;j<scene[k].length;j+=12288)str+=String.fromCharCode(...scene[k].subarray(j,j+12288))
  obj[k]=btoa(str)
 }
 return obj
}
function unpack(o){
 const scene={...o}
 if(!Number.isInteger(o.w)||!Number.isInteger(o.h)||o.w<1||o.w>480||o.h<1||o.h>640||!Array.isArray(o.names)||o.names.length>30||!o.names.every(x=>typeof x==='string'&&x.length<100)||![o.hash,o.sha].every(k=>/^[0-9a-f]{64}$/.test(k)))throw Error('알 수 없는 밑그림입니다.')
 for(const k of ['base','face','alpha','zones','band']){
  if(k==='band'&&!o[k])continue
  if(typeof o[k]!=='string'||o[k].length>420000)throw Error('영역 데이터가 올바르지 않습니다.')
  scene[k]=Uint8Array.from(atob(o[k]),c=>c.charCodeAt(0))
  if(scene[k].length!==scene.w*scene.h)throw Error('그림과 마스크 크기가 다릅니다.')
 }
 if(!scene.face.every(v=>v<=1)||!scene.alpha.every(v=>v===255||v===0)||!scene.zones.every(v=>v<scene.names.length))throw Error('올바르지 않은 마스크입니다.')
 return scene
}
async function getJSON(path){
 const r=await fetch(path,{cache:'no-store'})
 if(!r.ok)throw Error('자료를 열지 못했습니다. '+r.status)
 return r.json()
}
async function imageBytes(url,w,h){
 const img=new Image();img.src=url;await img.decode()
 const c=document.createElement('canvas');c.width=w;c.height=h
 const g=c.getContext('2d');g.drawImage(img,0,0,w,h)
 return g.getImageData(0,0,w,h).data
}
async function example(name){
 const root=name+'/',m=await getJSON(root+'proof.json')
 const w=m.width,h=m.height,inks=m.palette
 const [f,face,zones,band,prior,lit,original,doc0]=await Promise.all([...['F','face','zones','band','A','H','src'].map(k=>imageBytes(root+k+'.png?v=4',w,h)),
  ['mage','traveler','portrait'].includes(name)?getJSON(root+'paint.json'):null])
 const data={w,h,sha:m.sourceSHA,hash:m.variants.F.rgbaSHA,inks,names:m.zoneNames,guard:m.guard}
 const indices=new Map(inks.map((v,i)=>[v.join(','),i]))
 for(const k of ['base','alpha','zones','face','band'])data[k]=new Uint8Array(w*h)
 for(let i=0,j=0;i<w*h;i++,j+=4){
  const k=indices.get([f[j],f[j+1],f[j+2]].join(','))
  if(k==null&&f[j+3])throw Error('밑그림의 팔레트를 확인하세요.')
  data.base[i]=k||0;data.face[i]=+!!face[j];data.zones[i]=zones[j];data.band[i]=Math.round(band[j]/85);data.alpha[i]=f[j+3]
 }
 return {scene:data,prior,lit,original,initial:doc0||ink.empty(data)}
}
function start(data,name,imported){
 const cur=data.scene
 const e=ink.engine(cur)
 let p=imported||data.initial||ink.empty(cur)
 let out=e.render(p)
 if(!imported){
  try{
   const record=localStorage.getItem(storageKey(cur,name))
   if(record){const prev=JSON.parse(record);out=e.render(prev);p=prev}
  }catch{notify('저장된 파일을 읽지 못해 예제로 시작합니다.')}
 }
 id=name;s=cur;renderer=e;doc=p;initial=data.initial||ink.empty(cur);rendered=out;selected=-1;undo=[];redo=[]
 importSession=!!imported
 baseBuffers={original:data.original,prior:data.prior,lit:data.lit,base:ink.channels(s,ink.empty(s),{pixels:s.base})}
 const selector=$('subject')
 selector.querySelector('[value="custom"]')?.remove()
 if(name==='custom')selector.add(new Option('내 원화','custom'))
 selector.value=name
 $('compare').href='compare.html?id='+(name==='custom'?'mage':name)
 $('compare').hidden=name==='custom'
 $('reset').textContent=name==='custom'?'붓질 초기화':'예제 복원'
 $('viewMenu').value='result'
 for(const o of $('viewMenu').options)o.disabled=o.value==='band'?!s.band:['original','prior','lit'].includes(o.value)&&!baseBuffers[o.value]
 $('zone').replaceChildren(new Option('전체 영역',-1),...s.names.map((v,i)=>new Option((i+1)+' · '+v,i)))
 cv.width=s.w;cv.height=s.h;gesture=null;points.clear();mask=false;held=false;override=null;cursor=null;slot='b'
 autoFit=true;dx=dy=0;setPane('tool');fresh();fitView();persist()
 if(name!=='custom')history.replaceState(null,'','?id='+name)
 else history.replaceState(null,'',location.pathname)
}
async function loadingTask(label,run){
 if(loading)return
 loading=true
 const version=++loadVersion
 $('status').textContent=label
 $('subject').disabled=$('upload').disabled=$('importJSON').disabled=true
 $('left').inert=$('right').inert=true
 try{const next=await run();if(version===loadVersion)next()}
 catch(e){notify(e.message,5800);if(s){$('subject').value=id;stats()}else $('status').textContent=e.message}
 finally{loading=false;$('subject').disabled=$('upload').disabled=$('importJSON').disabled=false;$('left').inert=$('right').inert=false}
}
function load(name){
 return loadingTask('예제를 여는 중…',async()=>{const data=await example(name);return ()=>start(data,name)})
}
function readFile(file){
 return new Promise((ok,fail)=>{const reader=new FileReader();reader.onload=()=>ok(reader.result);reader.onerror=()=>fail(Error('파일을 열 수 없습니다.'));reader.readAsDataURL(file)})
}
async function upload(file){
 if(!file)return
 if(file.size>23000000){notify('23 MB 이하의 PNG, JPG, WebP 파일을 선택하세요.');return}
 await loadingTask('이 PC에서 축소 · 영역 분류 · 16색 채색 중…',async()=>{
  const image=await readFile(file)
  const res=await fetch('render',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image})})
  if(!res.ok)throw Error(res.status===429?'다른 그림 처리 중입니다. 잠시 후 다시 시도하세요.':'서버가 그림을 열지 못했습니다. '+res.status)
  const d=await res.json()
  if(d.error)throw Error(d.error)
  const scene=unpack({...d.scene,band:d.band})
  const [prior,original,lit]=await Promise.all([d.prior,d.original,d.lit].map(k=>imageBytes(k,scene.w,scene.h)))
  return ()=>start({scene,prior,original,lit},'custom')
 })
}
function download(blob,file){
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=file;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
function importFile(file){
 if(!file)return
 return loadingTask('작업 파일을 여는 중…',async()=>{
  if(file.size>12000000)throw Error('작업 파일이 너무 큽니다.')
  const obj=JSON.parse(await file.text()),{scene,...p}=obj
  if(scene&&(!s||s.sha!==p.sha||s.hash!==p.hash)){
   const next=unpack(scene)
   return ()=>start({scene:next},'custom',p)
  }
  if(!s)throw Error('이 작업의 밑그림을 먼저 여세요.')
  return ()=>{if(change(p,-1)){fresh();notify('레이어를 불러왔습니다.')}}
 })
}
function fitView(){
 if(!s)return
 if(autoFit)zoom=Math.min((view.clientWidth-18)/s.w,(view.clientHeight-16)/s.h,3)
 const w=s.w*zoom,h=s.h*zoom
 const W=view.clientWidth,H=view.clientHeight
 dx=clamp(dx,-Math.max(0,(W+w)/2-50),Math.max(0,(W+w)/2-50))
 dy=clamp(dy,-Math.max(0,(H+h)/2-50),Math.max(0,(H+h)/2-50))
 const x=Math.round((W-w)/2+dx),y=Math.round((H-h)/2+dy)
 Object.assign(cv.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'})
 $('fit').textContent=(autoFit?'맞춤 ':'')+Math.round(zoom*100)+'%'
 drawOverlay()
}
function rezoom(v,x=0,y=0){
 if(!s)return
 const old=zoom
 zoom=clamp(v,.20,maxZoom);autoFit=false
 dx=x-(x-dx)*zoom/old;dy=y-(y-dy)*zoom/old
 fitView()
}
function drawOverlay(){
 if(!s)return
 const d=window.devicePixelRatio||1,w=view.clientWidth,h=view.clientHeight
 if(ov.width!==Math.round(w*d)||ov.height!==Math.round(h*d)){ov.width=Math.round(w*d);ov.height=Math.round(h*d)}
 pen.setTransform(d,0,0,d,0,0);pen.clearRect(0,0,w,h)
 const x=cv.offsetLeft,y=cv.offsetTop
 pen.translate(x,y)
 if(grid&&zoom>=5){
  pen.strokeStyle='#b3bddd44';pen.lineWidth=.6;pen.beginPath()
  for(let i=0;i<=s.w;i++){pen.moveTo(i*zoom,0);pen.lineTo(i*zoom,s.h*zoom)}
  for(let j=0;j<=s.h;j++){pen.moveTo(0,j*zoom);pen.lineTo(s.w*zoom,j*zoom)}
  pen.stroke()
 }
 const pt=([a,b])=>[(a+.5)*zoom,(b+.5)*zoom]
 pen.lineWidth=1.25;pen.strokeStyle='#89f9e9'
 if(!held&&gesture?.kind==='draw'&&['box','area','path'].includes(gesture.shape)){
  const a=gesture.ps
  pen.beginPath()
  if(gesture.shape==='box'){
   const [u,v]=a[0],[c,b]=a.at(-1);pen.rect(u*zoom,v*zoom,(c-u)*zoom,(b-v)*zoom)
  }else{pen.moveTo(...pt(a[0]));for(const p of a)pen.lineTo(...pt(p));if(gesture.shape==='area')pen.closePath()}
  pen.stroke()
 }
 if(!held&&tool==='axis'&&selected>=0){
   const a=(gesture?.kind==='axis'?[gesture.from,gesture.to]:item().axis).map(pt)
   pen.setLineDash([5,3]);pen.beginPath();pen.moveTo(...a[0]);pen.lineTo(...a[1]);pen.stroke();pen.setLineDash([])
   for(const q of a){pen.beginPath();pen.arc(...q,3.5,0,7);pen.fillStyle='#fbd0a7';pen.fill()}
 }
 if(cursor&&!held&&!space&&['path','erase','cut','pencil'].includes(tool)&&$('viewMenu').value==='result'){
   const c=pt(cursor)
   pen.beginPath();pen.arc(...c,((tool==='cut'?cutSize:item().r)+.5)*zoom,0,7);pen.lineWidth=2;pen.strokeStyle='#090a12';pen.stroke()
   pen.strokeStyle='#fff';pen.lineWidth=1;pen.stroke()
 }
}
function paint(out=override||rendered){
 if(!doc)return
 const mode=held?'base':$('viewMenu').value
 const rgba=baseBuffers[mode]?baseBuffers[mode].slice():ink.channels(s,doc,out)
 if((mask&&!held)||['zones','band','diff'].includes(mode)){
  for(let i=0,k=0;i<s.base.length;i++,k+=4){
   if(!s.alpha[i])continue
   let tint,wt=.72
   if(mode==='zones'){
    const u=(s.zones[i]*137.5)%360/180*Math.PI
    tint=[0,2,4].map(t=>Math.round(140+105*Math.sin(u+t)))
    if(item().zone>=0&&s.zones[i]!==item().zone){tint=[12,12,19];wt=.88}
   }
   if(mode==='band'){tint=s.band[i]?[255,70+60*s.band[i],116]:[13,13,19];wt=s.band[i] ? .89 : .71}
   if(mode==='diff'){const src=baseBuffers.base;const same=rgba[k]===src[k]&&rgba[k+1]===src[k+1]&&rgba[k+2]===src[k+2];tint=same?[12,12,16]:[250,154,96];wt=.74}
   if(mask&&!held&&out.lock[i]){tint=[61,238,209];wt=.62}
   if(tint)for(let j=0;j<3;j++)rgba[k+j]=Math.round(rgba[k+j]*(1-wt)+tint[j]*wt)
  }
 }
 if(showArea&&selected>=0&&mode==='result'){
  const l=gesture&&gesture.kind!=='pan'&&gesture.kind!=='pinch'&&gesture.kind!=='draw'?altered(gesture):item()
  for(const i of renderer.compile(l,!!gesture).ix){
   const k=i*4
   rgba[k]=rgba[k]*.4+(out.lock[i]?144:34);rgba[k+1]=rgba[k+1]*.4+123;rgba[k+2]=rgba[k+2]*.4+130
  }
 }
 ctx.putImageData(new ImageData(rgba,s.w,s.h),0,0)
 view.style.cursor=space||tool==='pan'?'grab':tool==='move'?'move':'crosshair'
 drawOverlay()
}
function later(){
 if(tick)return
 tick=requestAnimationFrame(()=>{tick=0;preview()})
}
function pathFor(g){
 if(g.shape==='flood')return [g.ps[0]]
 if(g.shape==='box')return [g.ps[0],g.ps.at(-1)]
 return g.ps
}
function stroke(g){
 const l=item()
 const line=pathFor(g)
 const paths=extend&&selected>=0?[...l.paths,line]:[line]
 const mode=g.shape!=='path'&&l.mode==='soft'?'flat':l.mode
 let axis=l.axis
 if(!extend){
  const bounds=line.reduce(([a,b,c,d],[x,y])=>[Math.min(a,x),Math.min(b,y),Math.max(c,x),Math.max(d,y)],[s.w,s.h,0,0])
  const [x,y,u,v]=bounds
  axis=mode==='radial'?[[Math.floor((x+u)/2),Math.floor((y+v)/2)],[u,v]]:[line[0],line.at(-1)]
  if((axis[0][0]-axis[1][0])**2+(axis[0][1]-axis[1][1])**2<16)axis=[[x,y],[x,Math.max(y+8,v)]]
 }
 const name=extend?l.name:({protect:'보호 영역',open:'보호 해제',restore:'부분 복원'})[mode]||({path:'붓질',area:'올가미',box:'사각형',flood:'채우기'})[g.shape]+' '+(doc.layers.length+1)
 return {...l,mode,shape:g.shape,paths,axis,name,on:true}
}
function altered(g){
 if(g.kind==='draw')return stroke(g)
 const l=item()
 if(g.kind==='cut')return {...l,cuts:[...(l.cuts||[]),{r:cutSize,points:g.ps}]}
 if(g.kind==='axis')return {...l,mode:l.mode==='radial'?'radial':'linear',axis:[g.from,g.to]}
 const move=([a,b])=>[clamp(a+g.to[0]-g.from[0],-2048,2048),clamp(b+g.to[1]-g.from[1],-2048,2048)]
 return {...l,axis:l.axis.map(move),paths:l.paths.map(arr=>arr.map(move)),cuts:l.cuts?.map(c=>({...c,points:c.points.map(move)}))}
}
function preview(){
 if(!gesture||!doc){drawOverlay();return}
 const g=gesture
 if(g.kind==='pan'||g.kind==='pinch')return
 if(g.kind==='draw'&&g.shape==='area'&&g.ps.length<3){drawOverlay();return}
 const l=altered(g)
 if(g.kind==='draw'&&!extend){try{override=renderer.render(doc,l)}catch{override=null}}
 else{
  const layers=doc.layers.slice();layers[selected]=l
  try{override=renderer.render({...doc,layers})}catch{override=null}
 }
 paint()
}
function point(e){
 const r=cv.getBoundingClientRect()
 return [Math.floor((e.clientX-r.left)*s.w/r.width),Math.floor((e.clientY-r.top)*s.h/r.height)]
}
function center(e){
 const r=view.getBoundingClientRect()
 return [e.clientX-r.left-r.width/2,e.clientY-r.top-r.height/2]
}
function initGesture(e){
 if(!doc||loading||e.button===2)return
 e.preventDefault();view.setPointerCapture(e.pointerId)
 points.set(e.pointerId,center(e))
 if(points.size>1){
  const [a,b]=[...points.values()]
  override=null;gesture={kind:'pinch',x:(a[0]+b[0])/2,y:(a[1]+b[1])/2,
   size:Math.max(1,Math.hypot(a[0]-b[0],a[1]-b[1])),dx,dy,zoom}
  paint();return
 }
 const [x,y]=point(e),i=y*s.w+x
 const inCanvas=x>=0&&y>=0&&x<s.w&&y<s.h
 if(!inCanvas||space||e.button===1||tool==='pan'){
  gesture={kind:'pan',x:e.clientX,y:e.clientY,dx,dy};return
 }
 if(['pick','zone','clip'].includes(tool)){
  const key=tool
  if(key==='pick')patch({[slot]:rendered.pixels[i]})
  if(key==='zone')patch({zone:s.zones[i]})
  if(key==='clip')patch({clip:[s.base[i]]})
  notify(key==='pick'?'선택한 색 '+rendered.pixels[i]:key==='zone'?s.names[s.zones[i]]:'밑그림 색 '+s.base[i]+'만 허용',1900)
  tool=selected<0?'path':'move';$('viewMenu').value='result';sync();paint();return
 }
 if($('viewMenu').value!=='result'){
  $('viewMenu').value='result';paint();notify('채색 화면으로 돌아왔습니다. 이제 그릴 수 있어요.');return
 }
 if(['move','axis'].includes(tool)){
  if(selected<0)return
  gesture={kind:tool,from:[x,y],to:[x,y]};drawOverlay();return
 }
 gesture={kind:tool==='cut'?'cut':'draw',shape:['erase','cut','pencil'].includes(tool)?'path':tool,ps:[[x,y]]};later()
}
function drag(e){
 if(!s)return
 const [x,y]=point(e)
 if(points.has(e.pointerId))points.set(e.pointerId,center(e))
 cursor=[x,y]
 if(x>=0&&y>=0&&x<s.w&&y<s.h)$('xy').textContent=x+', '+y+' · #'+rendered.pixels[y*s.w+x]
 const g=gesture
 if(!g){drawOverlay();return}
 if(g.kind==='pinch'){
  if(points.size<2)return
  const [a,b]=[...points.values()]
  const scale=clamp(g.zoom*Math.hypot(a[0]-b[0],a[1]-b[1])/g.size,.2,maxZoom)
  dx=(a[0]+b[0])/2+(g.dx-g.x)*scale/g.zoom;dy=(a[1]+b[1])/2+(g.dy-g.y)*scale/g.zoom
  zoom=scale;autoFit=false;fitView();return
 }
 if(g.kind==='pan'){dx=g.dx+e.clientX-g.x;dy=g.dy+e.clientY-g.y;autoFit=false;fitView();return}
 const next=[clamp(x,0,s.w-1),clamp(y,0,s.h-1)]
 if(g.kind==='draw'||g.kind==='cut'){
  const [u,v]=g.ps.at(-1)
  if(x===u&&y===v)return
  if(g.shape==='box')g.ps[1]=next
  else if(g.shape!=='flood'&&g.ps.length<4000){
   if(g.ps.length>1){
    const [a,b]=g.ps.at(-2)
    if((u-a)*(y-v)===(v-b)*(x-u)&&(u-a)*(x-u)+(v-b)*(y-v)>0)g.ps.pop()
   }
   g.ps.push(next)
  }
 }else g.to=next
 later()
}
function stop(e,abort=false){
 if(gesture&&e&&e.type==='pointerup'&&points.size===1)drag(e)
 if(e)points.delete(e.pointerId);else points.clear()
 const g=gesture;gesture=null;override=null;cursor=null
 if(!g||abort||g.kind==='pinch'||g.kind==='pan'){paint();return}
 if(g.kind==='draw'&&g.shape==='area'&&g.ps.length<3){notify('먼저 바꿀 영역을 둘러 그리세요.');paint();return}
 if((g.kind==='axis'||g.kind==='move')&&g.from[0]===g.to[0]&&g.from[1]===g.to[1]){paint();return}
 const l=altered(g)
 if(g.kind==='draw'&&!extend){
  const sel=doc.layers.length
  if(change({...doc,layers:[...doc.layers,l]},-1)){
   const info=rendered.info[sel]
   if(!info.changed)notify(info.blocked?'보호된 영역입니다.':'변경된 픽셀이 없습니다. 허용색과 범위를 확인하세요.')
   if(isMask(l)){mask=true;syncSettings()}
   if(['linear','radial'].includes(l.mode)){selected=sel;tool='axis';sync();notify('원하는 방향으로 한 번 더 그어 조절하세요.',2200)}
   $('layers').scrollTop=0
  }
 }else{
  const more=extend
  extend=false
  if(more)tool='move'
  patch(l)
 }
 paint()
}
view.addEventListener('pointerdown',initGesture)
view.addEventListener('pointermove',drag)
view.addEventListener('pointerup',e=>stop(e))
view.addEventListener('pointercancel',e=>stop(e,true))
view.addEventListener('pointerleave',()=>{cursor=null;drawOverlay()})
view.addEventListener('wheel',e=>{e.preventDefault();rezoom(zoom*(e.deltaY>0?.8:1.25),...center(e))},{passive:false})
view.oncontextmenu=e=>e.preventDefault()
new ResizeObserver(fitView).observe(view)
window.addEventListener('resize',()=>{fitView()})
media.addEventListener('change',()=>setPane(activePane))
$('plus').onclick=()=>rezoom(Math.max(1,Math.floor(zoom)+1))
$('minus').onclick=()=>rezoom(zoom<=1?zoom*.8:Math.ceil(zoom)-1)
$('fit').onclick=()=>{autoFit=true;dx=dy=0;fitView()}
$('hold').onpointerdown=e=>{e.currentTarget.setPointerCapture(e.pointerId);held=true;paint()}
$('hold').onlostpointercapture=()=>{held=false;paint()}
$('hold').oncontextmenu=e=>e.preventDefault()
$('viewMenu').onchange=()=>paint()
$('btnMask').onclick=()=>{if(!doc)return;mask=!mask;syncSettings();paint()}
$('btnGrid').onclick=()=>{if(!doc)return;grid=!grid;if(grid&&zoom<5)rezoom(5);syncSettings();drawOverlay()}
$('subject').onchange=e=>{if(e.target.value!=='custom')load(e.target.value)}
$('upload').onchange=e=>{upload(e.target.files[0]);e.target.value=''}
$('importJSON').onchange=e=>{importFile(e.target.files[0]);e.target.value=''}
$('exportJSON').onclick=()=>{if(doc)download(new Blob([JSON.stringify({...doc,scene:pack(s)})],{type:'application/json'}),id+'-paint.json')}
$('exportPNG').onclick=async()=>{if(doc)download(await celPNG(s,doc,rendered),id+'-paint.png')}
$('undo').onclick=()=>historyStep(undo,redo)
$('redo').onclick=()=>historyStep(redo,undo)
$('help').onclick=()=>$('manual').showModal()
$('close').onclick=()=>$('manual').close()
$('fresh').onclick=()=>{fresh();$('viewMenu').value='result';paint()}
$('lower').onclick=()=>shift(-1)
$('higher').onclick=()=>shift(1)
$('master').onclick=()=>{
 const on=!doc.layers.some(l=>l.on&&!isMask(l))
 change({...doc,layers:doc.layers.map(l=>isMask(l)?l:{...l,on})})
}
$('reset').onclick=()=>{if(change(initial,-1)){fresh();notify('초기 상태입니다. 취소를 누르면 되돌릴 수 있어요.')}}
$('del').onclick=()=>{if(selected>=0&&change({...doc,layers:doc.layers.filter((_,i)=>i!==selected)},-1))fresh()}
$('name').onchange=e=>patch({name:e.target.value.trim()||'붓질'})
$('morePaint').onclick=()=>{extend=!extend;tool=extend?item().shape:'move';syncSettings();paint()}
$('cut').onclick=()=>{extend=false;tool=tool==='cut'?'move':'cut';$('viewMenu').value='result';syncSettings();paint()}
$('showArea').onclick=()=>{showArea=!showArea;$('viewMenu').value='result';syncSettings();paint()}
$('unCut').onclick=()=>patch({cuts:[]})
$('guard').onchange=e=>change({...doc,face:e.target.checked})
for(const id of ['protect','unprotect'])$(id).onclick=()=>{
 fresh();mask=true;draft.mode=id==='protect'?'protect':'open';$('viewMenu').value='result'
 syncSettings();paint();notify(id==='protect'?'보호할 영역을 그리세요.':'보호를 해제할 영역을 그리세요.')
}
$('getZone').onclick=()=>{$('viewMenu').value='zones';chooseTool('zone')}
$('getInk').onclick=()=>{$('viewMenu').value='base';chooseTool('clip')}
$('allInk').onclick=()=>patch({clip:[]})
$('zone').onchange=e=>patch({zone:Number(e.target.value)})
$('under').onclick=()=>{slot='b';patch({a:-1})}
$('swap').onclick=()=>{
 const l=item()
 if(l.a<0){notify('A를 누르고 바탕색을 고른 뒤 교환하세요.');return}
 patch({a:l.b,b:l.a})
}
for(const k of ['a','b'])$(k).onclick=()=>{slot=k;syncSettings()}
for(const k of ['mode','pattern'])$(k).onchange=e=>{
 const v=e.target.value
 if(tool==='pencil'&&k==='mode'&&v!=='flat')tool='path'
 if(v==='soft'&&((selected>=0&&item().shape!=='path')||(selected<0&&['area','flood','box'].includes(tool)))){notify('가장자리 옅게는 붓에서 쓸 수 있어요.');syncSettings();return}
 if(k==='mode'&&['open','protect'].includes(v))mask=true
 patch({[k]:v})
 if(k==='mode'&&selected>=0&&['linear','radial'].includes(v))chooseTool('axis')
 if(k==='mode'&&tool==='erase'&&v!=='restore')chooseTool('path')
}
for(const k of ['r','lo','hi']){
 $(k).oninput=e=>{
  const v=Number(e.target.value)
  if(tool==='pencil'&&((k==='r'&&v>0)||(k==='hi'&&v<100)))tool='path'
  $(k+'Val').value=k==='r'?v*2+1+' px':v+'%'
  if(k==='r'&&tool==='cut'){cutSize=v;drawOverlay();return}
  if(selected<0){draft={...draft,[k]:v};shade();drawOverlay();return}
  const layers=doc.layers.slice();layers[selected]={...item(),[k]:v}
  try{override=renderer.render({...doc,layers});paint()}catch{override=null}
 }
 $(k).onchange=e=>{override=null;if(k==='r'&&tool==='cut')return;patch({[k]:Number(e.target.value)})}
}
function newColor(v){
 const pal=colors().slice(),k=item()[slot]
 if(k<0)return
 pal[k]=v
 change({...doc,colors:pal})
}
$('pickRGB').onchange=e=>newColor(e.target.value.slice(1).match(/../g).map(k=>17*Math.round(parseInt(k,16)/17)))
$('resetRGB').onclick=()=>newColor(s.inks[item()[slot]])
for(const b of $('tools').children)b.onclick=()=>chooseTool(b.dataset.tool)
for(const b of $('mobile').querySelectorAll('[data-pane]'))b.onclick=()=>setPane(activePane===b.dataset.pane?'full':b.dataset.pane)
$('hand').onclick=()=>{
 if(tool==='pan')chooseTool(selected>=0?'move':'path')
 else chooseTool('pan')
}
window.addEventListener('keydown',e=>{
 if(!s||e.target.matches('input,select,textarea')||$('manual').open)return
 if(e.code==='Space'){space=true;e.preventDefault();paint()}
 if((e.ctrlKey||e.metaKey)&&e.code==='KeyZ'){e.preventDefault();$(e.shiftKey?'redo':'undo').click()}
 if(e.code==='Escape'){stop(null,true);fresh()}
 if(e.code==='KeyB')chooseTool('path')
 if(e.code==='KeyI')chooseTool('pick')
})
window.addEventListener('keyup',e=>{if(e.code==='Space'){space=false;paint()}})
window.addEventListener('blur',()=>{space=false;held=false;if(gesture)stop(null,true)})
const requested=new URLSearchParams(location.search).get('id')
$('subject').hidden=true; $('compare').hidden=true; notify('원화 또는 작업 JSON을 열어 주세요.')

