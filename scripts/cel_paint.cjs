/* AI and human brush document renderer. Only local file paths passed on CLI. */
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),cp=require('node:child_process')
const ink=require('../results/cel-lab/brush.js')
const root=path.resolve(__dirname,'..')
const encode=v=>Buffer.from(v).toString('base64')
const digest=v=>crypto.createHash('sha256').update(v).digest('hex')
function raster(p,mode){
  return cp.execFileSync('magick',[p,'-depth','8',mode+':-'],{windowsHide:true,maxBuffer:8000000})
}
function open(dir){
  const proof=JSON.parse(fs.readFileSync(path.join(dir,'proof.json')))
  const {width:w,height:h,palette:inks,sourceSHA:sha,zoneNames:names}=proof
  const data=raster(path.join(dir,'F.png'),'rgba')
  const hash=digest(data)
  if(hash!==proof.variants.F.rgbaSHA)throw Error('밑그림 해시가 바뀌었습니다.')
  const alpha=new Uint8Array(w*h),base=alpha.slice()
  const ids=new Map(inks.map(([r,g,b],i)=>[(r<<16)+(g<<8)+b,i]))
  for(let i=0,j=0;i<w*h;i++,j+=4){
    const k=ids.get(data.readUIntBE(j,3))
    if(k===undefined)throw Error('팔레트 밖 색상')
    alpha[i]=data[j+3];base[i]=k
  }
  const zones=Uint8Array.from(raster(path.join(dir,'zones.png'),'gray'))
  const face=Uint8Array.from(raster(path.join(dir,'face.png'),'gray'),v=>Number(!!v))
  return {w,h,hash,sha,base,alpha,face,zones,inks,names}
}
function pack(s){
  const out={...s}
  for(const k of ['base','alpha','face','zones'])out[k]=encode(s[k])
  return out
}
function unpack(p){
  const s={...p}
  for(const k of ['base','alpha','face','zones'])s[k]=Uint8Array.from(Buffer.from(s[k],'base64'))
  const before=ink.channels(s,ink.empty(s),{pixels:s.base})
  if(digest(before)!==s.hash)throw Error('문서의 밑그림이 달라졌습니다.')
  return s
}
function save(s,p,dest){
  const e=ink.engine(s)
  const out=e.render(p)
  const rgba=ink.channels(s,p,out)
  const summary={width:s.w,height:s.h,sourceSHA:s.sha,baseSHA:s.hash,rgbaSHA:digest(rgba),colors:new Set(out.pixels).size,
     protected:out.protectedCount,faceChanges:out.onFace,changed:out.diff,
     layers:out.info.map((v,i)=>({name:p.layers[i].name,...v}))}
  const metadata=JSON.stringify({dest,w:s.w,h:s.h,inks:p.colors||s.inks,hash:summary.rgbaSHA})
  cp.execFileSync(process.env.CEL_PYTHON||path.join(root,'.venv','Scripts','python.exe'),['-X','utf8','-c',[
    'import sys, json, numpy as np, pathlib',
    'sys.path.insert(0,"scripts")',
    'from cel_proof import export_png',
    'p=json.loads(sys.argv[1])',
    'z,a=np.frombuffer(sys.stdin.buffer.read(),np.uint8).reshape(2,p["h"],p["w"])',
    'out=export_png(pathlib.Path(p["dest"]),z,np.array(p["inks"],np.uint8),a)',
    'assert out==p["hash"]'].join('\n'),metadata],{cwd:root,input:Buffer.concat([out.pixels,s.alpha]),windowsHide:true})
  return summary
}
if(require.main===module){
  const [doc,dest,source]=process.argv.slice(2)
  if(!doc||!dest)throw Error('node scripts/cel_paint.cjs 문서.json 결과.png [밑그림 폴더]')
  const p=JSON.parse(fs.readFileSync(doc))
  const s=p.scene?unpack(p.scene):open(source||path.dirname(doc))
  const report=save(s,p,dest)
  console.log(JSON.stringify(report,null,2))
}
module.exports={ink,open,save,pack,unpack}
