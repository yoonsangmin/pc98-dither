"""Build the offline version of the comparison. Run from the project root."""
import os,sys,time,json,hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from cel_finish import calculate,lab,nearest,luma,spread
root=Path('results/cel-lab')
cache=Path('.runtime/cel-lab-inputs')
def export_png(file,z,p,alpha):
    assert len(p)<=16 and z.max()<len(p) and not (p%17).any()
    assert len(np.unique(p,axis=0))==len(p)
    if alpha.min()==255:
        pic=Image.fromarray(z)
        pic.putpalette(p.tobytes())
        pic.save(file,bits=4)
    else:
        pic=Image.fromarray(np.dstack((p[z],alpha)))
        pic.save(file)
    with Image.open(file) as verify:
        check=np.array(verify.convert('RGBA'))
        assert np.array_equal(check,np.dstack((p[z],alpha)))
    return hashlib.sha256(check.tobytes()).hexdigest()

def proof(name,publish=True):
    t=time.monotonic()
    with np.load(cache/(name+'.npz')) as pack: a=dict(pack)
    d=calculate(a)
    face=d['face']
    old=d['old']
    p=d['p']
    assert np.array_equal(old[d['A']],a['base'])
    assert all(np.array_equal(old[d[k][face]],a['base'][face]) for k in 'BCD')
    assert np.array_equal(p[d['F'][face]],p[d['E'][face]])
    assert np.array_equal(d['H'][face],d['F'][face])
    assert not np.any(d['band'][face])
    area=a['alpha']>0
    height,width=a['s'].shape[:2]
    metrics=dict(width=width,height=height,face=int(face.sum()),guard=d['method'],legacyFace=int(a['face'].sum()),note=str(a['note']),
                 colors=len(p),accent=d['accent'],cloth=d['cloth'],sourceSHA=str(a['sha']),
                 band=int((d['band']>0).sum()),bandFace=int((face&(d['band']>0)).sum()),
                 dithered=int(((d['F']!=d['E'])&(d['band']>0)).sum()),
                 palette=p.tolist(),original=old.tolist(),variants={})
    if publish:
        dest=root/name
        dest.mkdir(parents=True,exist_ok=True)
        for tag,v in [('src',np.dstack((a['s'],a['alpha']))),('face',face.astype('uint8')*255),('band',(d['band']*85)),('zones',a['zones'])]:
            Image.fromarray(v).save(dest/(tag+'.png'))
        metrics['zoneNames']=[r[0] for r in json.loads(str(a['rules']))]
    for tag in 'PABCDEFH':
        z=d[tag]; inks=p if tag in 'EFH' else old
        assert not (inks%17).any() and z.max()<len(inks)<=16
        rgb=inks[z]
        diff=(rgb!=a['base']).any(2)
        row=dict(colors=int(len(np.unique(z[area]))),diff=int(diff.sum()),face=int((face&diff).sum()))
        if publish:row['rgbaSHA']=export_png(dest/(tag+'.png'),z,inks,a['alpha'])
        metrics['variants'][tag]=row
    if publish:
        (dest/'proof.json').write_text(json.dumps(metrics,indent=2,ensure_ascii=False),encoding='utf8')
    print(name,metrics['note'],'face',metrics['face'],'accent',d['accent'],'cool',d['cloth'],'bands',metrics['band'],'changed',[r['diff'] for r in metrics['variants'].values()],round(time.monotonic()-t,2),flush=True)
    return metrics
if __name__=='__main__':
    if '--audit' in sys.argv:
        measures={f.stem:proof(f.stem,False) for f in sorted(cache.glob('*.npz'))}
        Path('evidence/cel-lab').mkdir(parents=True,exist_ok=True)
        Path('evidence/cel-lab/checks.json').write_text(json.dumps(measures,indent=2,ensure_ascii=False),encoding='utf8')
    else:
        for key in sys.argv[1:] or ['mage']:proof(key)
