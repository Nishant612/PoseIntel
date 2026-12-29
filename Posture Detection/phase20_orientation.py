"""Optional two-way head orientation probe on annotated boxes only."""
from pathlib import Path
import sys,json,hashlib,zipfile,cv2,numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score

def main(root):
    def descriptor(a):
        dy,dx=np.gradient(a.astype("f"))
        ang=(np.arctan2(dy,dx)*9/np.pi).astype(int)%9
        bins=np.arange(16).reshape(4,4).repeat(8,0).repeat(8,1)*9+ang
        v=np.bincount(bins.flatten(),np.hypot(dx,dy).flatten(),144).reshape(16,9)
        return v/(np.linalg.norm(v,axis=1,keepdims=True)+1)
    used=set()
    splits=[]
    with zipfile.ZipFile(root/'p20/head.zip') as z:
        for part in ('val','train'):
            seen=set()
            rows=[]
            for k in z.namelist():
                if f'/labels/{part}/' not in k or not k.endswith('.txt'):continue
                code=Path(k).stem.split('_')[0]
                image=k.replace('/labels/','/images/')[:-4]+'.jpg'
                a=cv2.imdecode(np.frombuffer(z.read(image),np.uint8),0)
                digest=hashlib.sha256(a).hexdigest()
                if code in used or digest in used or digest in seen:continue
                seen.update([digest,code])
                h,w=a.shape
                for line in z.read(k).decode('utf-8-sig').splitlines():
                    if not line.strip():continue
                    y,x,b,r,t=map(float,line.split())
                    region=a[max(0,int((b-t/2)*h)):int((b+t/2)*h),max(0,int((x-r/2)*w)):int((x+r/2)*w)]
                    if region.size:rows.append((descriptor(cv2.resize(region,(32,32))).flatten(),int(y)))
            used.update(seen)
            splits.append(tuple(map(np.asarray,zip(*rows))))
    (v,t),(x,y)=splits
    m=LogisticRegression(class_weight='balanced',max_iter=400).fit(x,y)
    p=m.predict(v)
    report=dict(train=np.bincount(y).tolist(),validation=np.bincount(t).tolist(),
                accuracy=float((p==t).mean()),balanced=float(balanced_accuracy_score(t,p)))
    print(report)
    np.savez(root/'run20/orientation.npz',coef=m.coef_.astype('f'),bias=m.intercept_.astype('f'))
    (root/'run20/orientation.json').write_text(json.dumps(report))

if __name__=='__main__':main(Path(sys.argv[1]))
