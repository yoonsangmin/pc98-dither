"""Palette grid for character assets. Preserve slot order and avoid collisions."""
import numpy as np
from scipy.optimize import linear_sum_assignment
import json
from pathlib import Path
def grid(p,depth='rgb444'):
 a=np.asarray(p,dtype=np.uint8)
 if depth=='rgb888':return a.copy()
 if depth!='rgb444':raise ValueError(depth)
 rounded=np.rint(a/17).astype('uint8')*17
 if len(np.unique(rounded,axis=0))==len(a):return rounded
 rgb=np.indices((16,16,16)).reshape(3,-1).T*17
 cost=((a[:,None].astype(float)-rgb[None])**2).sum(2)
 cost[np.all(a%17==0,axis=1)]*=1e5
 _,indices=linear_sum_assignment(cost)
 return rgb[indices].astype('uint8')

def default_depth():return "rgb444"
