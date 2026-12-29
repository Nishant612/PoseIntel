"""Add independent clips to training, leaving Phase 20 caches untouched."""
from phase20_data import Path,Detector,Buckets,features,tile,hashlib,zipfile,cv2,np,json
import sys

def read(path):
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        frames={i:cv2.imdecode(np.frombuffer(z.read(k),np.uint8),1) for i,k in enumerate(names)}
    return names[0].split('/'),frames,{hashlib.sha256(a).digest() for a in frames.values()}

def build(root,device):
    out=root/'run21'
    out.mkdir(exist_ok=True)
    det=Detector(root/'run20/pose.onnx',320)
    if device>=0:det.net=Buckets(root/'run20/pose.onnx',device)
    codes=set()
    hashes=set()
    for part in ('test','validation','train'):
        cache=np.load(root/f'run20/{part}_clips.npz')
        for path in cache['paths']:
            parts,_,digests=read(root/path)
            hashes.update(digests)
            if part!='train':codes.add(parts[3].split('_')[0].lower())
    rows={k:list(cache[k]) for k in cache.files}
    manifest=[]
    for path in sorted((root/'p21').glob('mid*.zip')):
        parts,frames,digests=read(path)
        if parts[2] not in ('ID1','ID2') or parts[3].split('_')[0].lower() in codes or hashes&digests:continue
        hashes.update(digests)
        y={'Looking_Forward':3,'Turning_Around':5}[parts[1]]
        x=np.zeros((6,28),'f')
        rgb=np.zeros((6,32,32,3),'uint8')
        valid=np.zeros(6,bool)
        for i,poses in det(frames).items():
            if not poses:continue
            p=max(poses,key=lambda p:p.score*np.prod(p.box[2:]-p.box[:2]))
            try:x[i]=features(p.points)
            except ValueError:continue
            rgb[i]=tile(frames[i],p.box)
            valid[i]=True
        for key,value in dict(x=x,rgb=rgb,valid=valid,y=y,paths=str(path.relative_to(root))).items():
            rows[key].append(value)
        manifest.append('/'.join(parts))
    print(np.bincount(rows['y']),flush=True)
    np.savez(out/'train_clips.npz',**rows)
    (out/'added.json').write_text(json.dumps(manifest,indent=2))

if __name__=='__main__':build(Path(sys.argv[1]),int(sys.argv[2]))
