from pathlib import Path
import numpy as np, cv2, zipfile, json, hashlib
from phase18_runtime import features,crop,Detector
from phase19_runtime import Buckets

def tile(img,box):
    return cv2.resize(crop(img,box),(32,32),interpolation=cv2.INTER_AREA)

def prepare(root):
    out=root/'run20'
    out.mkdir(exist_ok=True)
    with zipfile.ZipFile(root/'scb.zip') as z:
        for part in ('train','validation','test'):
            dest=out/(part+'.npy')
            if dest.exists(): continue
            names=np.load(root/'run14'/(part+'.npz'))['image']
            boxes=np.load(root/'visual15'/(part+'.npy'),mmap_mode='r')[:,:4]
            tiles=np.empty((len(names),32,32,3),np.uint8)
            last=None
            for i in names.argsort():
                if names[i]!=last:
                    last=names[i]
                    img=cv2.imdecode(np.frombuffer(z.read(last),np.uint8),1)
                tiles[i]=tile(img,boxes[i])
            np.save(dest,tiles)
            print(part,tiles.shape,tiles.mean(),flush=True)

if __name__=='__main__':
    import sys
    prepare(Path(sys.argv[1]))
