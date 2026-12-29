from pathlib import Path
import json,time,sys,cv2,numpy as np
from phase20_runtime import Mobile,session
from phase19_runtime import Accelerated

def bench(root,device):
    out=root/'run20'
    result={}
    for name in ('classroom','classvision','intel'):
        cap=cv2.VideoCapture(str(root/(name+'.mp4')))
        frames=[cap.read()[1] for _ in range(66)]
        cap.release()
        assert all(f is not None for f in frames)
        for size in (512,320,416):
            if size==512:
                model=Accelerated(root/'run19',device,size)
                model.head=session(root/'run19/recovery.onnx')
            else:model=Mobile(out,device,size)
            times=[]
            people=[]
            for f in frames:
                start=time.perf_counter()
                pred=model.update({0:f})
                times.append(time.perf_counter()-start)
                people.append(len(pred))
            row=dict(fps=1/np.mean(times[6:]),p95_ms=1000*np.percentile(times[6:],95),people=np.mean(people[6:]))
            result[name+str(size)]=row
            print(name,size,*[round(v,2) for v in row.values()],flush=True)
            del model
    (out/f'bench{device}.json').write_text(json.dumps(result,indent=2))

if __name__=='__main__':bench(Path(sys.argv[1]),int(sys.argv[2]))
