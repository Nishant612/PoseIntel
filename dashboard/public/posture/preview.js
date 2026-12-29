"use strict";
const el=id=>document.getElementById(id), video=document.querySelector("video");
const view=el("view"), ctx=view.getContext("2d"), info=el("info"), button=el("play");
const labels=["Hand up","Reading","Writing","Facing forward","Standing","Turning"];
function buffer(w,h){
  const c=document.createElement("canvas"); c.width=w;c.height=h;
  return c.getContext("2d",{willReadFrequently:true});
}
const tile=buffer(32,32), input=buffer(256,256);
function features(j){
  const [nose,left,right,le,re,lw,rw]=j.map(p=>p[2]>=.5?p:null);
  if(!left&&!right)return null;
  const a=left||right,b=right||left;
  const width=left&&right?Math.max(1e-6,Math.hypot(a[0]-b[0],a[1]-b[1])):50;
  const norm=p=>[0,1].map(i=>p?(p[i]-(a[i]+b[i])/2)/width:0);
  function angle(p,q,r){
    if(!p||!q||!r)return 0;
    const x=p[0]-q[0],y=p[1]-q[1],u=r[0]-q[0],v=r[1]-q[1];
    const den=Math.hypot(x,y)*Math.hypot(u,v);
    return den<1e-6?0:Math.acos(Math.max(-1,Math.min(1,(x*u+y*v)/den)))/Math.PI;
  }
  return [...norm(le),...norm(re),...norm(lw),...norm(rw),angle(left,le,lw),
    angle(right,re,rw),norm(lw)[1],norm(rw)[1],...norm(nose),
    ...j.map(p=>p[2]),...j.map(p=>+(p[2]>=.5))].map(x=>Math.min(5,Math.max(-5,x)));
}
function overlap(a,b){
  const w=Math.max(0,Math.min(a.r,b.r)-Math.max(a.x,b.x));
  const h=Math.max(0,Math.min(a.b,b.b)-Math.max(a.y,b.y));
  return w*h/((a.r-a.x)*(a.b-a.y)+(b.r-b.x)*(b.b-b.y)-w*h);
}
let gpu=false,slowFrames=0;
function edge(){
  return Number(el("size").value) || (view.width>view.height ? 256 : 224);
}
el("size").onchange=status;
function status(){
  el("backend").textContent=(gpu?"WebGPU requested for pose":"WASM pose")+" · "+edge()+" px · local analysis";
}
async function cpuPose(){
  gpu=false;
  detector=await ort.InferenceSession.create("./pose.onnx",{executionProviders:["wasm"]});
  status();
}
async function runPose(feeds){
  try{
    const start=performance.now();
    const result=await detector.run(feeds);
    if(gpu && !location.search.includes("gpu=1")){
      slowFrames=performance.now()-start>180 ? slowFrames+1 : 0;
      if(slowFrames>=4){
        // Keep the current output valid until the browser copies it to CPU.
        await result[detector.outputNames[0]].getData();
        const old=detector;
        await cpuPose();
        await old.release().catch(()=>{});
      }
    }
    return result;
  }
  catch(error){
    if(!gpu)throw error;
    await detector.release().catch(()=>{});
    await cpuPose();
    return detector.run(feeds);
  }
}
let detector,head,reading,url,token=0,busy=false;
// Frozen validation parameters. Scores remain in the same six-label order.
function calibrate(z,aux,k,p){
  const low=Math.min(p[10],p[11]),nx=Math.abs(p[12]);
  for(const j of [1,2])z[k+j]=(z[k+j]+aux[k+j])*.5;
  if(low>1.35)z[k+4]+=6;
  if(low>.72 && low<1.16 && p[13]>-.25)z[k+1]+=3;
  if(nx<.13 && p[13]<-.28 && p[14]>.9 && low>-.15 && low<1.15)z[k+3]+=4;
  if(nx>.29 && p[14]>.5 && low>-.25 && low<1.3)z[k+5]+=4;
  for(let j=0;j<6;j++)z[k+j]/=1.45;
}
async function analyze(){
  const W=view.width,H=view.height,g=edge()/Math.max(W,H);
  const w=Math.round(W*g),h=Math.round(H*g),iw=Math.ceil(w/32)*32,ih=Math.ceil(h/32)*32,dx=(iw-w)>>1,dy=(ih-h)>>1;
  ctx.drawImage(video,0,0,W,H);
  input.fillStyle="#727272";input.fillRect(0,0,iw,ih);
  input.drawImage(view,dx,dy,w,h);
  const pixels=input.getImageData(0,0,iw,ih).data,n=iw*ih,x=new Float32Array(3*n);
  for(let i=0;i<n;i++)for(let c=0;c<3;c++)x[c*n+i]=pixels[4*i+c]/255;
  const result=await runPose({images:new ort.Tensor("float32",x,[1,3,ih,iw])});
  const raw=result[detector.outputNames[0]],m=raw.dims[2],boxes=[],keep=[];
  const X=v=>Math.max(0,Math.min(W,(v-dx)/g)),Y=v=>Math.max(0,Math.min(H,(v-dy)/g));
  for(let i=0;i<m;i++){
    const at=k=>raw.data[k*m+i];
    if(at(4)<.25)continue;
    const p=features([0,5,6,7,8,9,10].map(k=>[X(at(5+3*k)),Y(at(6+3*k)),at(7+3*k)]));
    if(!p)continue;
    const box={x:X(at(0)-at(2)/2),r:X(at(0)+at(2)/2),y:Y(at(1)-at(3)/2),b:Y(at(1)+at(3)/2),s:at(4),p};
    if(box.r>box.x&&box.b>box.y)boxes.push(box);
  }
  for(const b of boxes.sort((a,b)=>b.s-a.s)){
    if(!keep.some(a=>overlap(a,b)>.7))keep.push(b);
    if(keep.length===16)break;
  }
  if(!keep.length)return 0;
  const rgb=new Uint8Array(keep.length*3072);
  keep.forEach((b,i)=>{
    const ex=.09*(b.r-b.x),ey=.09*(b.b-b.y),l=Math.max(0,b.x-ex),t=Math.max(0,b.y-ey);
    tile.drawImage(view,l,t,Math.min(W,b.r+ex)-l,Math.min(H,b.b+ey)-t,0,0,32,32);
    const data=tile.getImageData(0,0,32,32).data;
    for(let j=0;j<1024;j++)for(let c=0;c<3;c++)rgb[3072*i+3*j+c]=data[j*4+c];
  });
  const count=keep.length;
  const feeds={pose:new ort.Tensor("float32",Float32Array.from(keep.flatMap(b=>b.p)),[count,28]),
    rgb:new ort.Tensor("uint8",rgb,[count,32,32,3])};
  const z=(await head.run(feeds)).logits.data;
  const aux=(await reading.run(feeds)).logits.data;
  keep.forEach((box,i)=>calibrate(z,aux,i*6,box.p));
  ctx.font="bold "+Math.max(14,W/48)+"px sans-serif";ctx.lineWidth=2;
  keep.forEach((b,i)=>{
    const row=z.slice(i*6,i*6+6),top=Math.max(...row);
    const score=1/row.reduce((s,v)=>s+Math.exp(v-top),0);
    const label=score<.7?"Uncertain":labels[row.indexOf(top)]+" "+Math.round(score*100)+"%";
    ctx.strokeStyle=score<.7?"#ffce84":"#86e7cf";ctx.strokeRect(b.x,b.y,b.r-b.x,b.b-b.y);
    ctx.fillStyle="black";const y=Math.max(W/40,b.y);
    ctx.fillRect(b.x,y-W/40,ctx.measureText(label).width+6,W/36);
    ctx.fillStyle=ctx.strokeStyle;ctx.fillText(label,b.x+2,y);
  });
  return count;
}
function stop(){
  token++;video.pause();button.textContent="Start";
}
function fail(e){stop();info.textContent=String(e);}
el("file").onchange=e=>{
  el("empty").hidden=false;
  stop();button.disabled=true;ctx.clearRect(0,0,view.width,view.height);if(url)URL.revokeObjectURL(url);
  if(!e.target.files.length)return;
  video.src=url=URL.createObjectURL(e.target.files[0]);
};
video.onloadedmetadata=()=>{
  view.width=video.videoWidth;view.height=video.videoHeight;status();button.disabled=!reading;
};
video.onerror=()=>fail("Unsupported video");
video.onended=stop;
document.onvisibilitychange=()=>{if(document.hidden)stop();};
button.onclick=async()=>{
  if(!video.paused){stop();return;}
  try{
    el("empty").hidden=true;const id=++token;await video.play();button.textContent="Pause";
    const start=performance.now();let count=0,lastFrame=-1;
    while(id===token&&!video.paused){
      const t=performance.now();
      if(!busy && video.currentTime!==lastFrame){
        lastFrame=video.currentTime;
        busy=true;let people;
        try{people=await analyze();}finally{busy=false;}
        if(id!==token)return;
        const now=performance.now();
        info.textContent=(++count*1000/(now-start)).toFixed(1)+" FPS · "+Math.round(now-t)+" ms · "+people+" people";
      }
      await new Promise(done=>setTimeout(done,Math.max(5,1000/Number(el("rate").value)-performance.now()+t)));
    }
  }catch(e){fail(e);}
};
(async()=>{
  ort.env.wasm.numThreads=1;
  if(window.isSecureContext && navigator.gpu && !location.search.includes("cpu=1") && (/Android/i.test(navigator.userAgent) || location.search.includes("gpu=1"))){
    try{
      detector=await ort.InferenceSession.create("./pose.onnx",{executionProviders:["webgpu","wasm"]});
      gpu=true;
      status();
    }catch{await cpuPose();}
  }else await cpuPose();
  head=await ort.InferenceSession.create("./behavior21.onnx",{executionProviders:["wasm"]});
  reading=await ort.InferenceSession.create("./reading.onnx",{executionProviders:["wasm"]});
  info.textContent="Ready";button.disabled=!video.videoWidth;
})().catch(fail);


