"""Build reproducible challenge inputs with the unmodified character preset."""
import sys, base64, io, json, hashlib, time
from pathlib import Path
import upload_job as u
from upload_job import np,Image
RAW=Path('.runtime/cel-lab-inputs')
sources={'mage': Path('results/retro90s/muted/ae8.png'),
         'paint': Path('results/tones3/fade.png'),
         'traveler':Path('results/anima50/raw/07.png'),
         'knight':Path('results/anima50/raw/32.png'),
         'portrait':Path('results/anima50/raw/06.png')}
sources.update({k:Path('results/retro90s/muted')/(k+'.png') for k in ['ae6','ae9','ae1','wai9']})
sources.update({p.stem:p for p in sorted(Path('results/retro90s/cast30').glob('*.png'))})
def image(data):
 return np.array(Image.open(io.BytesIO(base64.b64decode(data.split(',')[-1]))).convert('RGBA'))
def unpack(r):
 src=image(r['src'])
 a=image(r['layers'][0])
 f=np.frombuffer(base64.b64decode(r['face']),bool).reshape(a.shape[:2])
 z=np.frombuffer(base64.b64decode(r['zones']['ids']),np.uint8).reshape(f.shape)
 return dict(s=src[:,:,:3],alpha=a[:,:,3],base=a[:,:,:3],p=np.array(r['p'],np.uint8),face=f,
             zones=z,rules=np.array(json.dumps(r['zones']['rules'],ensure_ascii=False)),note=np.array(r['note']))
def build(key,force=False):
 RAW.mkdir(parents=True,exist_ok=True)
 path=RAW/(key+'.npz')
 raw=sources[key].read_bytes()
 sha=hashlib.sha256(raw).hexdigest()
 if path.exists() and not force:
  with np.load(path) as f:
   if str(f['sha'])==sha:return
 t=time.monotonic()
 o=unpack(u.process(dict(image=u.encode(raw))))
 if key=='mage':assert np.array_equal(o['base'],np.array(Image.open('results/retro90s/muted/ae8-out.png').convert('RGB')))
 np.savez(path,**o,sha=sha)
 print(key, o['base'].shape, len(o['p']), int(o['face'].sum()),str(o['note']),round(time.monotonic()-t,2),flush=True)
if __name__=='__main__':
 for key in ([k for k in sys.argv[1:] if not k.startswith('--')] or sources):
  build(key,'--force' in sys.argv)
