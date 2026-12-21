"""Render a catalog background, independent of the character editor."""
import sys, json, base64, tempfile, contextlib
from pathlib import Path
import numpy as np
from PIL import Image
with contextlib.redirect_stdout(sys.stderr):
 from background_budget import auto,root
 from restore98 import palette,run
 from joint98 import optimize
 from bg_patterns import settings,recover_patterns

 from pg_density import pg_density

def bg_settings(o):
 return settings(dict(o,pattern='pg')) if o.get('pattern')=='pgA' else settings(o)

def paint(s,p,plain,spec,cfg,mask=None):
 use=spec[:2]==('pg',0) and cfg.get('pattern')!='pgA'
 trace={} if use else None
 idx,stats=recover_patterns(s,p,plain,*spec,mask=mask,trace=trace)
 if use:
  tags=np.array(trace['names'])[trace['ids']]
  treated=pg_density(idx,(tags!='')&(tags!='pg14'),region=mask)
  stats.update(densityC=int((treated!=idx).sum()),changed=int((treated!=plain).sum()))
  idx=treated
 return idx,stats

def design(s,limit,mode,tolerance=50):
 p,_=optimize(s,palette(s,limit),'scene',locked=[0])
 if mode=='E':
  # Preserve observed midpoint relationships before a low cap merges them.
  if limit<16:
   full=palette(s,16)
   if limit<len(full)<=6:
    compact,report=auto(s,full,tolerance)
    if len(compact)<=limit:return compact,report
  return auto(s,p,tolerance)
 return p,{}
