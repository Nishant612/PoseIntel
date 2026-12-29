from phase20_train import Student,load,evaluate,torch,nn,copy,session,np,Path,sys,json
from torch.nn import functional as F

def training(root):
    (x,r,y),n,_=load(root,'train')
    c=np.load(root/'run21/train_clips.npz')
    v=c['valid']
    return (torch.cat((x[:n],torch.tensor(c['x'][v]))),
            torch.cat((r[:n],torch.tensor(c['rgb'][v]))),
            torch.cat((y[:n],torch.tensor(np.repeat(c['y'],v.sum(1)),dtype=torch.long))),n)

def main(root):
    torch.manual_seed(210)
    torch.set_num_threads(3)
    x,r,y,n=training(root)
    val=load(root,'validation')
    net=Student(x)
    opt=torch.optim.AdamW(net.parameters(),lr=.003)
    weights=torch.ones(len(y))
    weights[:n]=(n/3/torch.bincount(y[:n])[y[:n]]).sqrt()
    weights[n:]=n/6/torch.bincount(y[n:])[y[n:]]
    best=-1
    for epoch in range(14):
        net.train()
        if epoch==9:opt.param_groups[0]['lr']=.0006
        for i in torch.multinomial(weights,256*90,True).split(256):
            rgb=r[i].float()
            rgb[:128]=rgb[:128].flip(2)
            rgb[:64]=rgb[:64].mean(3,keepdim=True)
            rgb=(rgb*(.7+.6*torch.rand(len(i),1,1,1))).clamp(0,255)
            logits=net(x[i]+.035*torch.randn_like(x[i]),rgb)
            loss=F.cross_entropy(logits,y[i],label_smoothing=.025)
            opt.zero_grad()
            loss.backward()
            opt.step()
        net.eval()
        metrics=evaluate(val,lambda a,b:net(a,b).numpy())
        value=metrics['clips']['macro_f1']+.5*metrics['scb']['macro_f1']+.25*metrics['legacy']['accuracy']
        print(epoch,round(value,4),flush=True)
        if value>best:
            best,state,chosen=value,copy.deepcopy(net.state_dict()),epoch
    net.load_state_dict(state)
    path=root/'run21/fp32.onnx'
    torch.onnx.export(net,(x[:2],r[:2]),str(path),opset_version=17,dynamo=False,
        input_names=['pose','rgb'],output_names=['logits'],dynamic_axes={k:{0:'batch'} for k in ('pose','rgb','logits')})
    s=session(path)
    np.testing.assert_allclose(s.run(None,dict(pose=x[:12].numpy(),rgb=r[:12].numpy()))[0],
                               net(x[:12],r[:12]).detach().numpy(),atol=1e-4)
    print('selected',chosen)

if __name__=='__main__':main(Path(sys.argv[1]))
