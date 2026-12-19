# Audit of b7881afbd36f00f2144c6a85af07d43bc886d9cd

The repository includes local YOLOv8n pose weights, a PyTorch state dictionary, training history, data and an annotated example. No automated tests were present. Importing src.Inference raised ImportError because config omitted OUTPUT_FPS. The model path depended on the working directory. The dependency list omitted direct torch and torchvision requirements. Tracked Python 3.12 bytecode and old script names in messages remain upstream debt.

Keypoints.py and Inference.py independently converted poses. YOLO emits 17 landmarks. The configuration selects nine, including two hips unused by FeatureExtraction.py. Shoulders anchor eight normalized elbow/wrist coordinates, two elbow angles, two wrist heights and two nose offsets. Both shoulders missing discards a pose. A single shoulder uses a 50-pixel fallback. Other missing values become zero. These conventions are part of the checkpoint contract.

Dataset.py, Label.py and Train.py form the offline path. The MLP uses 14 → 256 → 128 → 4, ReLU and dropout. Inference accepts scores ≥0.7 and votes over ten accepted observations per slot. The displayed confidence belongs to the current prediction even when the vote selects another class. The displayed people count includes accepted estimates only.

Neither video path calls a tracking algorithm. Indexing each detection array cannot preserve identities across crossings, disappearance or reordered detections. The synchronous loop couples decoding, compute, display and output. There is no source isolation, bounded ingestion, failover or distributed storage. No independent accuracy evaluation was performed.
