"""Tune a soft pose penalty using validation only, then embed in ONNX."""
from phase20_train import load,evaluate,session,np,Path,sys,json
import onnx
from onnx import helper as h,numpy_helper as nh

def main(root):
    folder=root/'run20'
    source=folder/'augmented.onnx'
    val=load(root,'validation')
    net=session(source)
    def score(data,f):
        return evaluate(data,lambda a,b:f(a.numpy(),b.numpy()))
    best=-1
    for threshold in (-.25,0.,.25):
        for penalty in (0.,1.,2.,4.,6.):
            def run(x,r):
                z=net.run(None,dict(pose=x,rgb=r))[0]
                z[x[:,10:12].min(1)>=threshold,0]-=penalty
                return z
            d=score(val,run)
            value=d['scb']['accuracy']+.4*d['clips']['macro_f1']
            if value>best:
                best,cut,cost,validation=value,threshold,penalty,d
    model=onnx.load(source)
    g=model.graph
    for node in g.node:
        for j,key in enumerate(node.output):
            if key=='logits':node.output[j]='raw_logits'
    for key,x in [('wrist_idx',np.array([10,11],np.int64)),('cut',np.array(cut,'f')),('cost',np.array([[cost,0,0,0,0,0]],'f'))]:
        g.initializer.append(nh.from_array(x,key))
    g.node.extend([h.make_node('Gather',['pose','wrist_idx'],['wrist'],axis=1),
        h.make_node('ReduceMin',['wrist'],['highest'],axes=[1],keepdims=1),
        h.make_node('GreaterOrEqual',['highest','cut'],['down']),
        h.make_node('Cast',['down'],['down_f'],to=1),
        h.make_node('Mul',['down_f','cost'],['delta']),
        h.make_node('Sub',['raw_logits','delta'],['logits'])])
    onnx.checker.check_model(model)
    onnx.save(model,folder/'candidate.onnx')
    final=session(folder/'candidate.onnx')
    def predict(x,r):return final.run(None,dict(pose=x,rgb=r))[0]
    assert score(val,predict)==validation
    report=dict(cut=cut,cost=cost,validation=validation,test=score(load(root,'test'),predict))
    (folder/'candidate.json').write_text(json.dumps(report,indent=2))
    print(cut,cost,[(k,v['accuracy'],v['macro_f1']) for k,v in report['test'].items() if type(v)==dict])

if __name__=='__main__':main(Path(sys.argv[1]))
