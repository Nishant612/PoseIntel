"""Static QDQ calibration on training examples only. Benchmark full six-logit output."""
import time,onnx
from onnxruntime.quantization import CalibrationDataReader,QuantType,QuantFormat,quantize_static
from phase21_train import training,load,evaluate,session,torch,np,json,sys,Path

class Calibration(CalibrationDataReader):
    def __init__(self,x,r,y,n):
        rng=np.random.default_rng(21)
        ids=np.concatenate([rng.choice(n,384)]+[rng.choice(np.where(y[n:].numpy()==k)[0]+n,64) for k in range(6)])
        self.rows=iter(dict(pose=x[i].numpy(),rgb=r[i].numpy()) for i in ids.reshape(-1,32))

    def get_next(self):
        return next(self.rows,None)

def main(root):
    torch.set_num_threads(2)
    out=root/'run21'
    quantize_static(str(out/'fp32.onnx'),str(out/'int8.onnx'),Calibration(*training(root)),
        quant_format=QuantFormat.QDQ,activation_type=QuantType.QInt8,weight_type=QuantType.QInt8,
        per_channel=True,op_types_to_quantize=['Conv','Gemm','MatMul'])
    onnx.checker.check_model(str(out/'int8.onnx'))
    val,test=load(root,'validation'),load(root,'test')
    report={}
    for path in [root/'run20/candidate.onnx',out/'fp32.onnx',out/'int8.onnx']:
        s=session(path)
        def run(a,b):return s.run(None,dict(pose=a.numpy(),rgb=b.numpy()))[0]
        row=dict(size=path.stat().st_size,validation=evaluate(val,run),test=evaluate(test,run))
        x,r,_=test[0]
        for n in (1,7):
            data=dict(pose=x[:n].numpy(),rgb=r[:n].numpy())
            for _ in range(25):s.run(None,data)
            times=[]
            for _ in range(500):
                t=time.perf_counter()
                s.run(None,data)
                times.append(1000*(time.perf_counter()-t))
            row[str(n)]=np.percentile(times,[50,95]).tolist()
        report[path.stem]=row
        print(path.name,row['size'],row['7'],[(k,round(row['test'][k]['accuracy'],4)) for k in ('scb','legacy','clips')],flush=True)
    (out/'metrics.json').write_text(json.dumps(report,indent=2))

if __name__=='__main__':main(Path(sys.argv[1]))
