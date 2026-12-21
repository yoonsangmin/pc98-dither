"""Character sampling before palette reduction. Pixel Studio worker, no native quantization."""
import sys,json,tempfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from PIL import Image
sk=Path.cwd()
sys.path[:0]=[str(sk/'tools'),str(sk/'tools/pixel_studio')]
from pixeloe_options import REVISION,MODERN_MODES,LEGACY_MODES
from sampling import hybrid_weights,prepare_snapper

def sample(im,size,o):
 method=o['method']
 if method=='snapper':
  with tempfile.TemporaryDirectory() as temp:
   _,small,grid,_=prepare_snapper(im.convert('RGBA'),dict(width=size[0],height=size[1],sampling='nearest'),
    dict(snapper=dict(hint=int(o.get('hint',0)),recover_lines=bool(o.get('recover')))),
    SimpleNamespace(path=sk/'vendor/pixel-snapper/grid-access.exe'),Path(temp))
   return small.convert('RGB')
 if method not in ('legacy','oe','hybrid'):
  return im.resize(size,dict(lanczos=1,bicubic=3,nearest=0,box=4,bilinear=2,hamming=5)[method])
 import torch
 from pixeloe_worker import modern_image,legacy
 torch.set_num_threads(4);torch.manual_seed(42)
 opt={'engine': 'modern', 'patch_size': 3, 'mode': 'k-centroid', 'thickness': 1, 'color_matching': False, 'mix': 0.85, 'adaptive': True, 'legacy': {'contrast': 1.0, 'saturation': 1.0, 'quantizer': 'none', 'colors': 32, 'weighted': False}, 'modern': {'weight_mapping': 'current', 'weight_normalize': 'global', 'sharpen': 'none', 'sharpen_factor': 0.5, 'quantizer': 'none', 'quant_stage': 'pipeline', 'colors': 32, 'dither': 'none', 'backend': 'torch', 'device': 'cpu', 'dtype': 'float32'}, 'slang': {'local_stats': 'lattice', 'stat_padding': 'zero', 'colorfix_blur': 'exact', 'blur_impl': 'lowrank', 'blur_rank': 1, 'adapter': '', 'cpu_isa': 'slang', 'cpu_threads': 0}}
 old=method=='legacy'
 assert o['mode'] in (LEGACY_MODES if old else MODERN_MODES) and o['sharp'] in ['none','unsharp','laplacian']
 patch=int(o['patch']);thick=int(o['thick']);mix=float(o['mix'])/100
 assert 2<=patch<=4 and 0<=thick<=4 and 0<=mix<=1
 mapping=o.get('weight','current')
 assert mapping in ['current','contrast_ratio','contrast_gated']
 opt.update(thickness=thick,mode=o['mode'],color_matching=bool(o['match']),patch_size=patch)
 opt['modern'].update(sharpen=o['sharp'],weight_mapping=mapping,quantizer='none',dither='none')
 opt['legacy'].update(quantizer='none')
 # Legacy is isolated by the one-request-per-interpreter job runner.
 vendor=str(sk/'vendor/legacy' if old else sk/'vendor/pixeloe/modern/src')
 if vendor not in sys.path:sys.path.insert(0,vendor)
 with torch.inference_mode():
  if old:
   import cv2
   cv2.setRNGSeed(42)
   small,_=legacy(im,size,patch,opt,dict(artifact='native',target='auto'))
  else:small,_=modern_image(im,size,patch,opt,dict(artifact='native'),REVISION)
 if method=='hybrid':
  wt=hybrid_weights(im.convert('RGBA'),size,mix)[...,None] if o['adaptive'] else mix
  small=Image.fromarray(np.rint(np.asarray(im.resize(size,3))*(1-wt)+np.asarray(small)*wt).astype('uint8'))
 return small

