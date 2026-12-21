'use strict';
(()=>{
 const msg=t=>$('localMsg').textContent=t
 const check=id=>$(id).checked,num=id=>Number($(id).value)
 const local=$('localOpen').onclick
 let live=false,point=null,picking=false
 const methods={oe:'R0 · PixelOE',hybrid:'PixelOE + Bicubic',legacy:'PixelOE Legacy · 패치 4',snapper:'Pixel Snapper',lanczos:'Lanczos',bicubic:'Bicubic',nearest:'Nearest',box:'Box',bilinear:'Bilinear',hamming:'Hamming'}
 for(const [k,name] of Object.entries(methods))$('sampler').add(new Option(name,k))
 function modes(){
  const method=$('sampler').value,old=method==='legacy',modern=method==='oe'||method==='hybrid'
  if(old)$('patch').value=4
  for(const id of ['patch','oeMode','thick','match'])$(id).disabled=!modern&&!old
  $('patch').disabled=old||!modern
  for(const id of ['weight','sharp','soft'])$(id).disabled=!modern
  for(const id of ['oeMix','adaptive'])$(id).disabled=method!=='hybrid'
  $('recover').disabled=method!=='snapper'
  $('oeMode').replaceChildren(...('k-centroid contrast nearest bicubic '+(old?'center':'lanczos nearest-exact bilinear area')).split(' ').map(v=>new Option(v,v)))
 }
 modes();$('sampler').onchange=modes
 const scene=()=>$('preset').value==='background'
 extraPatterns($('bgPattern'))
 for(let i=1;i<=25;i++)$('bgPattern').add(new Option('Pixelglade '+i,'pg'+i))
 $('zonePattern').innerHTML='<option value="">전체 설정 따르기</option>'+$('bgPattern').innerHTML
 for(const id of ['bgTol','bgVis','zoneVis'])$(id).oninput=()=>$(id).nextElementSibling.value=$(id).value
 function gridUI(){$('bgGrid').disabled=!['auto','pg','pgA'].includes($('bgPattern').value)}
 $('bgPattern').onchange=gridUI
 $('resize').onchange=()=>{$('fill').disabled=!check('resize')}
 function presetUI(){
  const bg=scene()
  document.body.classList.toggle('scene',bg)
  document.body.classList.toggle('waitImage',bg&&!state?.background)
  $('presetHint').textContent=bg?'기본값 · 640×400 · RGB444 D 10색 · Pixelglade C':'기본값 · R0 480×640 이내 · RGB444 16색 · 기본 혼합'
  $('uw').value=bg?640:480;$('uh').value=bg?400:640
  $('cap').value=bg?10:16;$('sampler').value=bg?'lanczos':'oe'
  $('depth').value='rgb444'
  $('matte').value=bg?'off':'auto'
  $('skin').checked=$('finalFace').checked=$('preMix').checked=!bg
  $('swatches').replaceChildren();$('fixed').disabled=true
  $('fill').disabled=false;gridUI()
  for(const id of ['bgTol','bgVis'])$(id).oninput()
  $('zoneResult').textContent=''
  $('zoneTool').options[0].textContent=bg?'영역 도구 끔':'의상 보정 붓'
  $('localMsg').textContent=''
 }
 presetUI()
 if(location.search==='?hybrid')$('preMix').checked=false
 $('preset').onchange=()=>{$('uploadPanel').open=true;$('defaults').onclick()}

 if(['#upload','#scene'].includes(location.hash)){$('uploadPanel').open=true;$('zoom').value='전신';render()}
 function direct(){
  $('baseLabel').style.display=check('direct')?'block':'none'
  for(const id of ['upSettings','analysisOptions'])$(id).hidden=check('direct')
  $('localOpen').textContent=check('direct')?'직접 열기':'다시 계산'
 }
 $('direct').onchange=direct

 $('defaults').onclick=()=>{
  for(const e of $('uploadPanel').querySelectorAll('input,select')){
   if(e.type==='checkbox')e.checked=e.defaultChecked
   else if(e.tagName==='SELECT')e.selectedIndex=Math.max(0,[...e.options].findIndex(v=>v.defaultSelected))
   else if(e.type==='number'||e.type==='range')e.value=e.defaultValue
  }
  presetUI();modes();direct();point=null;picking=false
  $('variant').value='hy'
  if($('localSrc').files.length)run()
  else if(!scene()){live=false;start()}
 }
 $('point').onclick=()=>{
  if(!state?.uploadFace)return msg('먼저 원화를 불러오세요.')
  $('left').selectedIndex=1;render();picking=true;msg('왼쪽 그림의 볼 피부를 누른 뒤 다시 계산하세요.')
 }
 $('unpoint').onclick=()=>{point=null;picking=false;msg('자동 얼굴 감지 · 다시 계산하세요.')}
 $('before').onclick=e=>{
  if(!picking)return
  const r=$('before').getBoundingClientRect(),[x,y,W,H]=crops[$('zoom').selectedIndex]
  point=[(x+(e.clientX-r.left)*W/r.width)/w,(y+(e.clientY-r.top)*H/r.height)/h]
  picking=false;msg('볼 지정 완료 · 다시 계산하세요.')
 }
 function settings(){
  for(const input of $('uploadPanel').querySelectorAll('input[type=number]'))if(!input.disabled&&(!input.value||!input.checkValidity()))throw Error('숫자 설정을 확인하세요. '+input.min+'~'+input.max)
  return {preset:$('preset').value,budget:$('budget').value,pattern:$('bgPattern').value,
   grid:$('bgGrid').disabled?0:num('bgGrid'),visibility:num('bgVis'),tolerance:num('bgTol'),fill:check('fill'),key:$('variant').value,resize:check('resize'),width:num('uw'),height:num('uh'),depth:$('depth').value,limit:num('cap'),
   sampling:{method:$('sampler').value,mode:$('oeMode').value,thick:num('thick'),patch:num('patch'),match:check('match'),sharp:$('sharp').value,weight:$('weight').value,mix:num('oeMix'),adaptive:check('adaptive'),recover:check('recover')},
   palette:check('fixed')?[...$('swatches').children].map(el=>el.value.slice(1).match(/../g).map(v=>parseInt(v,16))):null,
   soft:check('soft'),skin:check('skin'),point,mode:$('faceMode').value,steps:num('steps'),rim:check('rim'),body:num('bodyMix'),strength:num('strength'),density:check('density'),
   zones:num('zones'),sense:num('sense'),matte:$('matte').value,pre:check('preMix'),face:check('finalFace')}
 }
 const bytes=b=>Uint8Array.from(atob(b),c=>c.charCodeAt(0))
 async function decode(url){
  const im=new Image();im.src=url;await im.decode()
  const c=document.createElement('canvas');c.width=im.width;c.height=im.height
  const ctx=c.getContext('2d');ctx.drawImage(im,0,0);return ctx.getImageData(0,0,c.width,c.height)
 }
 async function run(){
  const file=$('localSrc').files[0]
  if(!file)return msg('원화를 선택하세요.')
  if(check('direct')){await local();if($('variant').value==='local')live=false;return}
  live=true;const ticket=++seq
  $('variant').querySelector('[value=local]')?.remove()
  if(!$('variant').value)$('variant').value='hy'
  const controls=['preset','variant','preMix','finalFace','localOpen','defaults','localSrc','direct','upSettings','analysisOptions','inkPanel','exportZones','importZones','after','before','levels']
  for(const id of controls)$(id).inert=true
  $('save').disabled=true;drag=false;zoneDrag=null
  msg('축소 · 색 분석 · 디더링 중…')
  $('processHint').textContent='계산 중에는 이전 그림이 보입니다.'
  try{
   if(file.size>23000000)throw Error('23 MB 이하 이미지를 선택하세요.')
   const opt=settings()
   const image=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('파일 읽기 실패'));r.readAsDataURL(file)})
   const res=await fetch('../regions/upload',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...opt,image})})
   if(!res.ok)throw Error(res.status===429?'다른 작업 처리 중입니다. 잠시 후 다시 계산하세요.':'서버 오류 '+res.status)
   const d=await res.json();if(d.error)throw Error(d.error)
   const [s,...layers]=await Promise.all([d.src,...d.layers].map(decode))
   if(ticket!==seq)return
   const a=layers[0],spots=[],ranks=[],ids=bytes(d.zones.ids),uploadFace=bytes(d.face)
   const zones=d.zones.rules.map(([name,suggested],j)=>({name,suggested,mask:ids.map(i=>+(i===j)),ban:[]}))
   for(let i=0;i<a.data.length;i+=4){
    if(!a.data[i+3])continue
    const rank=layers.findIndex((v,k)=>k>0&&[0,1,2].some(j=>a.data[i+j]!==v.data[i+j]))
    if(rank>0){spots.push(i);ranks.push(rank)}
   }
   w=d.w;h=d.h
   document.body.classList.remove('waitImage')
   state={background:scene(),config:opt,source:d.src,extra:d.extra.map(bytes),uploadFace,palette:d.p,zones,active:0,stack:[],a,s,layers,spots,ranks,level:0,on:new Uint8Array(spots.length).fill(1),history:[]}
   crops=[[0,0,w,h]]
   const names=['전체']
   for(let y=0;y<3;y++)for(let x=0;x<2;x++){
    crops.push([Math.floor(x*w/2),Math.floor(y*h/3),Math.ceil(w/2),Math.ceil(h/3)])
    names.push(['상단','중앙','하단'][y]+(x?' 오른쪽':' 왼쪽'))
   }
   $('zoom').replaceChildren(...names.map(v=>new Option(v,v)))
   $('swatches').replaceChildren(...d.p.map((c,i)=>{
    const el=document.createElement('input');el.type='color';el.title='색 '+(i+1)
    el.value='#'+c.map(x=>x.toString(16).padStart(2,'0')).join('')
    el.oninput=()=>{$('fixed').checked=true};return el
   }))
   $('showGuard').checked=false;$('fixed').disabled=false;$('zoneShow').checked=false;$('zoneTool').value='off';$('left').selectedIndex=1
   $('clLimit').value=opt.zones;$('clSense').value=opt.sense;$('clMatte').value=opt.matte
   toolUI();clusters.clear();inkPanel.reset();zoneUI();levels.forEach(b=>b.disabled=false);level(0)
   $('dimensions').textContent=d.orig.join('×')+' → '+w+'×'+h+' · '+opt.depth.toUpperCase()+' · '+d.p.length+'색'
   msg($('dimensions').textContent+' · '+zones.length+'영역 · '+d.note)
   $('processHint').textContent=scene()?'배경 · 아래 영역 편집에서 패턴과 허용색을 따로 설정할 수 있습니다.':'내 원화 · 사전 혼색 제한으로 바뀐 픽셀 '+d.delta+'개. 아래 수동 영역 편집은 후처리입니다.'
   $('zoneResult').textContent='';$('save').disabled=false
  }catch(e){msg('처리 실패 · '+e.message);$('processHint').textContent='표시된 그림은 이전 결과입니다. 다시 계산하세요.'}
  finally{
   controls.forEach(id=>$(id).inert=false)
   $('preMix').disabled=$('variant').value==='plain';$('finalFace').disabled=false
  }
 }
 $('zoneApply').onclick=async()=>{
  if(!state?.background)return
  const layer=currentZone(),pattern=$('zonePattern').value,visibility=num('zoneVis')
  const notice=t=>$('zoneResult').textContent=t
  if(!pattern){
   zoneRemember();delete layer.tile;delete layer.pattern;delete layer.visibility
   zoneUI();render();notice('전체 설정 복원');return
  }
  if(!layer.mask.some(Boolean))return notice('영역을 먼저 그리세요.')
  const locked=['uploadPanel','preset','workbench']
  try{
   locked.forEach(id=>$(id).inert=true);notice('영역 계산 중…')
   const payload={...state.config,pattern,visibility,grid:0,image:state.source,resize:false,
     regionMask:byteString(layer.mask),palette:state.palette}
   const response=await fetch('../regions/upload',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
   if(!response.ok)throw Error('서버 오류 '+response.status)
   const result=await response.json()
   if(result.error)throw Error(result.error)
   const tile=bytes(result.indices)
   if(tile.length!==w*h||tile.some(i=>i>=state.palette.length))throw Error('영역 계산 오류')
   zoneRemember();Object.assign(layer,{tile,pattern,visibility,blend:-1})
   $('zoneShow').checked=false;zoneUI();render();notice('적용 완료')
  }catch(e){notice(e.message)}finally{locked.forEach(id=>$(id).inert=false)}
 }
 $('localOpen').onclick=run
 $('localSrc').onchange=()=>{
  point=null;picking=false;$('fixed').checked=false
  if(!check('direct')&&$('localSrc').files.length)run()
 }
 $('variant').onchange=()=>live?run():undefined
 $('preMix').onchange=()=>live?run():undefined
 $('finalFace').onchange=()=>live?run():render()
 if(location.hash==='#scene'){
  $('preset').value='background';$('preset').onchange()
 }
})()
