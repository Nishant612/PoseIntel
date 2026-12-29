from phase20_data import *

def extract(root,device=-1):
    det=Detector(root/'run19/pose.onnx',320)
    if device>=0:
        det.net=Buckets(root/'run19/pose.onnx',device)
    splits=json.loads((root/'run16/report.json').read_text())['video_indices']
    rows=[]
    for phase in (16,17,20):
        for f in sorted((root/f'p{phase}').glob('mid*.zip')):
            i=int(f.stem[3:])
            if phase==16 and not any(i in v for v in splits.values()):continue
            with zipfile.ZipFile(f) as z:
                _,label,subject,clip,_=z.namelist()[0].split('/')
            if phase==20:
                y=3+['Looking_Forward','Standing','Turning_Around'].index(label)
                part={'ID4':'test','ID3':'validation'}.get(subject,'train')
            else:
                y=int(np.load(root/f'features{phase}/{i:03}.npz')['y'])
                part=next((k for k,v in splits.items() if phase==16 and i in v),'train')
            rows.append((part,clip.split('_')[0].lower(),subject,f,y))
    used=set()
    for part in ('test','validation','train'):
        current=set()
        data=[]
        for split,code,subject,f,y in rows:
            if part!=split or code in used or subject in used:continue
            with zipfile.ZipFile(f) as z:
                frames={i:cv2.imdecode(np.frombuffer(z.read(k),np.uint8),1) for i,k in enumerate(z.namelist())}
            hashes={hashlib.sha256(x).hexdigest() for x in frames.values()}
            if hashes & used:continue
            current.update(hashes|{code,subject})
            poses=det(frames)
            x=np.zeros((6,28),np.float32)
            rgb=np.zeros((6,32,32,3),np.uint8)
            valid=np.zeros(6,bool)
            for i,pp in poses.items():
                if not pp:continue
                p=max(pp,key=lambda p:p.score*np.prod(p.box[2:]-p.box[:2]))
                try:x[i]=features(p.points)
                except ValueError:continue
                rgb[i]=tile(frames[i],p.box)
                valid[i]=True
            data.append((x,rgb,valid,y,str(f.relative_to(root))))
        used.update(current)
        x,rgb,valid,y,paths=map(np.asarray,zip(*data))
        print(part,np.bincount(y),valid.sum(),len(y),flush=True)
        np.savez(root/f'run20/{part}_clips.npz',x=x,rgb=rgb,valid=valid,y=y,paths=paths)

if __name__=='__main__':
    import sys
    extract(Path(sys.argv[1]),int(sys.argv[2]))
