"""Select bounded geometric corrections on frozen validation data."""
from phase21_train import load,evaluate,session,torch,np,json,sys,Path
import onnx,itertools,time
from onnx import helper as h,numpy_helper as nh

def cues(x,limit):
    high=x[:,10:12].min(1)
    forward=(abs(x[:,12])<limit)&(x[:,13]<-.27)&(high>.25)&(high<1.27)&(x[:,14]>.90)
    return (high>=-.15),forward

def main(root):
    torch.set_num_threads(2)
    out=root/'run21'
    data=load(root,'validation')
    (x,r,y),n,c=data
    x=x.numpy()
    net=session(out/'int8.onnx')
    z=net.run(None,dict(pose=x,rgb=r.numpy()))[0]
    best=-1
    for limit,cost,bonus in itertools.product((.08,.15,.23), (0,1,2,3), (0,1,2,3,4,5)):
        a,b=cues(x,limit)
        v=z.copy()
        v[:,0]-=cost*a
        v[:,3]+=bonus*b
        it=iter(v)
        d=evaluate(data,lambda x,r:np.array([next(it) for _ in x]))
        value=d['clips']['macro_f1']+.5*d['scb']['macro_f1']+.25*d['legacy']['accuracy']
        if value>best:best,params,ref=value,(limit,cost,bonus),v
    limit,cost,bonus=params
    model=onnx.load(out/'int8.onnx')
    g=model.graph
    for node in g.node:
        for j,key in enumerate(node.output):
            if key=='logits':node.output[j]='base21'
    def const(k,v,dtype='f'):
        g.initializer.append(nh.from_array(np.array(v,dtype),k))
        return k
    def op(k,kind,*args,**kwargs):
        g.node.append(h.make_node(kind,list(args),[k],**kwargs))
        return k
    def pick(k,idx):return op(k,'Gather','pose',const(k+'_idx',idx,np.int64),axis=1)
    w=op('w','ReduceMin',pick('wrists',[10,11]),axes=[1],keepdims=1)
    down=op('down21','GreaterOrEqual',w,const('min21',-.15))
    masks=[op('center','Less',op('offset','Abs',pick('nx',[12])),const('limit',limit)),
           op('up','Less',pick('ny',[13]),const('upper',-.27)),
           op('lo','Greater',w,const('low',.25)),op('hi','Less',w,const('high',1.27)),
           op('visible','Greater',pick('conf',[14]),const('vis',.90))]
    f=masks[0]
    for i,m in enumerate(masks[1:]):f=op('and'+str(i),'And',f,m)
    def shift(k,mask,vec):
        return op(k,'Mul',op(k+'f','Cast',mask,to=1),const(k+'vec',[vec]))
    op('logits','Add',op('stage','Add','base21',shift('pen',down,[-cost,0,0,0,0,0])),shift('bonus',f,[0,0,0,bonus,0,0]))
    onnx.checker.check_model(model)
    path=out/'behavior21.onnx'
    onnx.save(model,path)
    s=session(path)
    def run(x,r):return s.run(None,dict(pose=x.numpy(),rgb=r.numpy()))[0]
    np.testing.assert_allclose(run(torch.tensor(x),r),ref,atol=.0001)
    row=dict(params=params,size=path.stat().st_size,validation=evaluate(data,run),test=evaluate(load(root,'test'),run))
    for n in (1,7):
        times=[]
        inputs=dict(pose=x[:n],rgb=r[:n].numpy())
        for _ in range(525):
            t=time.perf_counter()
            s.run(None,inputs)
            times.append(1000*(time.perf_counter()-t))
        row[str(n)]=np.percentile(times[25:],[50,95]).tolist()
    (out/'selected.json').write_text(json.dumps(row,indent=2))
    print(params,row['test']['clips']['matrix'],row['test']['scb']['accuracy'],row['test']['clips']['accuracy'])

if __name__=='__main__':main(Path(sys.argv[1]))
