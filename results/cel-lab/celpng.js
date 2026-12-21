/* Save indexed PNG without a canvas color transform.
   A binary transparent background occupies one extra (invisible) table entry. */
(function(host){
 const buf=n=>new Uint8Array(n)
 function u32(n){const b=buf(4);new DataView(b.buffer).setUint32(0,n);return b}
 function cat(...arrays){
   const a=buf(arrays.reduce((n,t)=>n+t.length,0))
   let i=0
   for(const t of arrays){a.set(t,i);i+=t.length}
   return a
 }
 function chunk(id,v){
   const a=cat(new TextEncoder().encode(id),v)
   let crc=-1
   for(let b of a){
     crc^=b
     for(let i=0;i<8;i++)crc=crc&1?(crc>>>1)^0xedb88320:crc>>>1
   }
   return cat(u32(v.length),a,u32(crc^-1))
 }
 function stored(raw){
   const blocks=[Uint8Array.of(120,1)]
   let a=1,b=0
   for(let i=0;i<raw.length;i+=65535){
     const d=raw.subarray(i,i+65535),n=d.length
     blocks.push(Uint8Array.of(+(i+n===raw.length),n,n>>>8,~n,(~n)>>>8),d)
     for(const v of d){a=(a+v)%65521;b=(b+a)%65521}
   }
   return cat(...blocks,u32((b<<16)|a))
 }
 async function png(s,p,result){
   const pal=(p.colors||s.inks).slice()
   const {w,h,alpha}=s
   const transparent=alpha.includes(0)
   if(transparent)pal.push([0,0,0])
   const bits=pal.length<=16?4:8
   const step=1+Math.ceil(w*bits/8),raw=buf(step*h)
   const header=cat(u32(w),u32(h),Uint8Array.of(bits,3,0,0,0))
   for(let y=0,i=0;y<h;y++)for(let x=0;x<w;x++,i++){
      const v=alpha[i]?result.pixels[i]:pal.length-1
      if(bits===8)raw[y*step+1+x]=v
      else raw[y*step+1+(x>>1)]|=v<<(x&1?0:4)
   }
   let packed
   try{
    const stream=new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate'))
    packed=new Uint8Array(await new Response(stream).arrayBuffer())
   }catch{packed=stored(raw)}
   const tr=buf(pal.length).fill(255)
   tr[tr.length-1]=0
   return new Blob([Uint8Array.of(137,80,78,71,13,10,26,10),chunk('IHDR',header),
    chunk('PLTE',Uint8Array.from(pal.flat())),transparent?chunk('tRNS',tr):buf(0),
    chunk('IDAT',packed),chunk('IEND',buf(0))],{type:'image/png'})
 }
 host.celPNG=png
})(globalThis)
