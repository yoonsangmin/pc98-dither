import base64,io,zipfile,hashlib,json,xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np,cv2
from PIL import Image,ImageDraw,ImageFont
tiles={};stats={}
for i,t in enumerate(ET.fromstring(Path('vendor/pixelglade/user.aseprite-brushes').read_bytes()).findall('brush/image'),1):
 w,h=int(t.get('width')),int(t.get('height'))
 raw=base64.b64decode(t.text.replace('=','A')+'===')[:4*w*h]
 a=np.frombuffer(raw,np.uint8).reshape(h,w,4)[:,:,3]
 assert np.isin(a,[0,255]).all()
 tiles[i]=a>0
