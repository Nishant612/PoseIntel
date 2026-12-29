"""Train and export a small RGB + pose student. Paths relative to data root."""
import sys,json,copy
from pathlib import Path
import numpy as np
import torch
from torch import nn
from sklearn.metrics import f1_score,confusion_matrix
from phase17_runtime import session

class Student(nn.Module):
    def __init__(self,x):
        super().__init__()
        self.register_buffer('mu',x.mean(0))
        self.register_buffer('scale',x.std(0).clamp_min(.05))
        layers=[]
        for a,b in [(3,12),(12,24),(24,32)]:
            layers.extend([nn.Conv2d(a,b,3,2,1,bias=False),nn.BatchNorm2d(b),nn.ReLU()])
        self.rgb=nn.Sequential(*layers,nn.AvgPool2d(2),nn.Flatten())
        self.pose=nn.Sequential(nn.Linear(28,64),nn.ReLU())
        self.head=nn.Sequential(nn.Dropout(.2),nn.Linear(192,64),nn.ReLU(),nn.Linear(64,6))

    def forward(self,pose,rgb):
        a=self.pose(((pose-self.mu)/self.scale).clamp(-5,5))
        b=self.rgb(rgb.permute(0,3,1,2).float()/127.5-1)
        return self.head(torch.cat([a,b],1))

def load(root,part):
    d=np.load(root/f'run14/{part}.npz')
    c=np.load(root/f'run20/{part}_clips.npz')
    mask=c['valid']
    x=np.concatenate([d['X'],c['x'][mask]]).astype('f')
    r=np.concatenate([np.load(root/f'run20/{part}.npy'),c['rgb'][mask]])
    y=np.concatenate([d['y'],np.repeat(c['y'],mask.sum(1))]).astype('int64')
    return tuple(map(torch.from_numpy,(x,r,y))),len(d['y']),c

def score(y,p):
    return dict(n=len(y),accuracy=float(np.mean(y==p)),macro_f1=float(f1_score(y,p,labels=np.unique(y),average='macro')),
                matrix=confusion_matrix(y,p,labels=range(-1,6)).tolist())

@torch.no_grad()
def evaluate(data,predict):
    (x,r,y),n,c=data
    z=np.concatenate([predict(a,b) for a,b in zip(x.split(256),r.split(256))])
    v=c['valid']
    probs=np.zeros((*v.shape,6))
    probs[v]=torch.from_numpy(z[n:]).softmax(1).numpy()
    pred=probs.sum(1).argmax(1)
    pred[~v.any(1)]=-1
    old=c['y']<3
    return dict(scb=score(y[:n].numpy(),z[:n].argmax(1)),legacy=score(c['y'][old],pred[old]),
                clips=score(c['y'],pred),counts=np.bincount(c['y']).tolist(),visible=int(v.sum()))

def main(root,augmented=True):
    torch.manual_seed(21 if augmented else 20)
    torch.set_num_threads(3)
    (x,r,y),n,c=load(root,'train')
    val=load(root,'validation')
    net=Student(x)
    opt=torch.optim.AdamW(net.parameters(),lr=.003)
    weights=torch.ones(len(y))
    weights[n:]=n*(.85 if augmented else .35)/torch.bincount(y[n:])[y[n:]]/6
    best=-1
    for epoch in range(10 if augmented else 15):
        net.train()
        for i in torch.multinomial(weights,256*100,True).split(256):
            if augmented:
                batch=r[i].float()
                batch[:128]=batch[:128].flip(2)
                batch=(batch*(.8+.4*torch.rand(len(i),1,1,1))).clamp(0,255)
                logits=net(x[i]+.025*torch.randn_like(x[i]),batch)
            else:
                logits=net(x[i],r[i])
            loss=nn.functional.cross_entropy(logits,y[i],label_smoothing=.03)
            opt.zero_grad()
            loss.backward()
            opt.step()
        net.eval()
        metrics=evaluate(val,lambda a,b:net(a,b).numpy())
        value=metrics['scb']['accuracy']+.4*metrics['clips']['macro_f1']
        print(epoch,round(value,4),flush=True)
        if value>best:
            best,state,chosen,validation=value,copy.deepcopy(net.state_dict()),epoch,metrics
    net.load_state_dict(state)
    path=root/'run20'/('augmented.onnx' if augmented else 'mobile.onnx')
    torch.onnx.export(net,(x[:2],r[:2]),str(path),opset_version=17,dynamo=False,
        input_names=['pose','rgb'],output_names=['logits'],dynamic_axes={k:{0:'batch'} for k in ('pose','rgb','logits')})
    s=session(path)
    def run(a,b):return s.run(None,dict(pose=a.numpy(),rgb=b.numpy()))[0]
    np.testing.assert_allclose(run(x[:12],r[:12]),net(x[:12],r[:12]).detach().numpy(),atol=1e-4)
    result=dict(train_counts=np.bincount(c['y']).tolist(),epoch=chosen,validation=validation,
                test=evaluate(load(root,'test'),run))
    path.with_suffix('.json').write_text(json.dumps(result,indent=2))

if __name__=='__main__':main(Path(sys.argv[1]),'--baseline' not in sys.argv)

