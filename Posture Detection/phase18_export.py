"""Export dynamic YOLOv8n pose to an isolated path and check CPU execution."""
from pathlib import Path
import sys,json,hashlib
import torch
import numpy as np
import onnx
from ultralytics import YOLO
from phase17_runtime import session
from src.engine import Settings


def export(dest):
    dest.mkdir(exist_ok=False)
    torch.set_num_threads(3)
    src=Path(Settings().pose_path)
    model=YOLO(str(src)).model.float().eval().fuse(verbose=False)
    head=model.model[-1]
    head.dynamic=True
    head.export=True
    head.format="onnx"
    path=dest/"pose.onnx"
    dummy=torch.zeros(1,3,384,640)
    torch.onnx.export(model,dummy,str(path),input_names=["images"],output_names=["poses"],
                      dynamic_axes={"images":{0:"batch",2:"height",3:"width"},
                                    "poses":{0:"batch",2:"anchors"}},opset_version=17,dynamo=False)
    onnx.checker.check_model(str(path))
    runner=session(path)
    torch.manual_seed(18)
    audit={}
    with torch.no_grad():
        for n,h,w in [(1,384,640),(2,288,512),(3,384,640),(1,640,384)]:
            x=torch.rand(n,3,h,w)
            ref=model(x).numpy()
            out=runner.run(None,{"images":x.numpy()})[0]
            assert out.shape==ref.shape and out.shape[:2]==(n,56)
            error=abs(ref-out)
            audit[str(list(x.shape))]=[float(error.max()),float(error[:,4].max())]
            assert error.max()<.05 and error[:,4].max()<.001
    print(audit)
    (dest/"export.json").write_text(json.dumps(dict(source=hashlib.sha256(src.read_bytes()).hexdigest(),
        outputs=audit),indent=2))


if __name__=="__main__":
    export(Path(sys.argv[1]))
