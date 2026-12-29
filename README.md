# PoseIntel

For the focused classroom monitoring interface, see
[cloud deployment](docs/POSEINTEL_DEPLOYMENT.md) and
[validation results](docs/POSEINTEL_VALIDATION.md).
The cloud setup uses `render.yaml` for the API and database and Vercel for
the dashboard. Historical documentation below remains available for existing users.

PoseIntel turns a recording into a verified object and a reviewable posture summary. An operator registers a recording device, uploads an MP4, checks its integrity and chooses when to run the original posture model.

[Interview guide](INTERVIEW_GUIDE.md) · [Troubleshooting and manual checks](TROUBLESHOOTING.md) · [Historical reports](docs/phases/README.md)

## Workflow

1. Sign in with an organization administrator account. Register a device if you want to track recording provenance. This is a software inventory. “Recently active” means a verified upload within 24 hours. No hardware connection is measured.
2. Choose **Upload video**, select a device and drop an authorized MP4. The browser hashes the file incrementally, then uploads three parts at most in parallel.
3. **Cancel upload** stops transfer while preserving parts. After a refresh, sign in and choose **Resume** in the library. Reselect identical bytes. Closing the browser stops uploads.
4. Wait for **Verified**. Choose **Analyze video**, then **View results**. Details include the file digest, failure reasons and recent activity. The dashboard polls every five seconds during active work in visible tabs.
5. Archive devices to retain associations. Confirming **Delete** removes the object or unfinished session, video, results, part records and video history.

The four inherited classifier labels are `attentive`, `distracted`, `hand_raising` and `writing`. These are predictions from visible geometry. They cannot establish attention, intent or identity. Counts represent person-frame detections. Do not use them for disciplinary decisions. Get permission before uploading footage. This workflow explicitly stores the original in private S3. The older local workflow is available for data that must stay on the machine.

## Architecture

```mermaid
flowchart LR
  B[Browser / Next.js] -->|REST via /api| N[NestJS API]
  B -->|Presigned PUT parts| S[(Private S3)]
  N -->|Prisma| P[(PostgreSQL)]
  N -->|Multipart control and streaming reads| S
  subgraph Backend deployment
    N -->|One temporary MP4| C[Python / OpenCV]
    C --> Y[YOLOv8 Pose]
    Y --> F[14 features and PyTorch classifier]
    F -->|Smoothed counts as JSON| N
  end
```

| Path | Purpose |
|---|---|
| `dashboard/app` | Next.js 16, React 19, TypeScript, Tailwind 4, Recharts, Lucide. `transfer.ts` uses hash-wasm for incremental SHA-256 and XMLHttpRequest for PUT progress. |
| `backend/src` | NestJS 11, existing scrypt and JWT login, validation and organization access. `ingestion/` contains REST handlers, AWS SDK v3 signing, verification and job lifecycle. |
| `backend/prisma` | Prisma 6 schema and migrations. Device, Video, UploadPart and ActivityLog extend the existing PostgreSQL organization model. Results live in Video JSON. |
| `Posture Detection` | `analyze.py` invokes the existing `src/engine.py`, OpenCV, Ultralytics, NumPy and PyTorch checkpoints. Original training, file inference and visualization scripts remain available. |
| `Dockerfile.ingestion` | One Node and Python runtime. No persistent volume, container orchestrator or separate inference server. |

**Existing analysis** opens the earlier dashboard. The original Compose files, FastAPI image API, Redis workers, monitoring and older delivery workflow remain for existing users. Their live worker views require the historical environment. None are required by the upload workflow. Follow this README for the new deployment. The earlier [runbook](docs/DEPLOYMENT.md) applies only to that older stack.

## Configure private storage and PostgreSQL

Use a dedicated Supabase project. Disable the Data API if unused. In **Connect**, copy the direct PostgreSQL URI or session pooler URI for an IPv4 host. Use the database owner for this demo, URL-encode the password and require TLS (`?sslmode=require`, or `&sslmode=require` if a query already exists). Do not use a Supabase API key. The migration enables row-level security on app tables. Access goes through the backend owner connection and organization checks. [Connection options](https://supabase.com/docs/guides/database/connecting-to-postgres)

Create a dedicated, private general-purpose S3 bucket. Keep Block Public Access enabled, ACLs disabled and default S3 encryption enabled. Use an unversioned demo bucket if delete must remove the original. In **Management**, create an incomplete multipart cleanup rule for `videos/` after seven days. Expired sessions restart from zero. Completed videos remain until deleted. You pay for stored bytes, incomplete parts, requests and applicable transfer. Verification reads the whole object once and analysis reads it again. [Multipart lifecycle](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpu-abort-incomplete-mpu-lifecycle-config.html) · [Pricing](https://aws.amazon.com/s3/pricing/)

Create a dedicated backend IAM identity. Prefer temporary credentials where available. Otherwise issue one restricted key pair, store it only on the backend and rotate it. Replace both occurrences of `YOUR_BUCKET` in this identity policy. Prefix listing distinguishes an expired session from a completed object after a lost response.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect":"Allow",
      "Action":["s3:PutObject","s3:GetObject","s3:DeleteObject","s3:AbortMultipartUpload","s3:ListMultipartUploadParts"],
      "Resource":"arn:aws:s3:::YOUR_BUCKET/videos/*"
    },
    {
      "Effect":"Allow",
      "Action":"s3:ListBucket",
      "Resource":"arn:aws:s3:::YOUR_BUCKET",
      "Condition":{"StringLike":{"s3:prefix":"videos/*"}}
    }
  ]
}
```

In **S3 → Permissions → CORS**, use the actual app origin without a path. Remove the local origin after testing. [S3 CORS fields](https://docs.aws.amazon.com/AmazonS3/latest/userguide/ManageCorsUsing.html)

```json
[{
  "AllowedOrigins":["http://127.0.0.1:3001","https://YOUR-APP.vercel.app"],
  "AllowedMethods":["PUT"],
  "AllowedHeaders":["*"],
  "ExposeHeaders":["ETag"],
  "MaxAgeSeconds":300
}]
```

## Environment

| Variable | Where and value |
|---|---|
| `DATABASE_URL` | Backend and local Prisma commands. Dedicated PostgreSQL connection above. |
| `JWT_SECRET` | Backend only. Generate with `python -c "import secrets; print(secrets.token_hex(32))"` and keep private. |
| `AWS_REGION`, `S3_BUCKET` | Backend. Actual region and bucket name without a URL. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Backend AWS credential pair unless an SDK role is available. Set `AWS_SESSION_TOKEN` as well for temporary credentials. |
| `PRIVATE_DEMO` | Set to `1` to close public registration. A configured bucket also closes registration. |
| `WEB_ORIGIN` | Exact frontend origin allowed by Nest CORS. The browser normally uses the Next proxy. |
| `MAX_VIDEO_MB`, `PART_MB` | Optional integer MiB settings, defaults 2048 and 10. Part range 5–128 MiB. Configure at most 10,000 parts. Final part can be smaller. [S3 limits](https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html) |
| `PYTHON`, `MODEL_DIR` | Optional executable and model folder overrides. Defaults to `python` and `../Posture Detection` from backend. Docker sets the folder. |
| `PORT`, `API_HOST` | Local defaults 3000 and 127.0.0.1. Render supplies PORT, Docker binds 0.0.0.0. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Set both for first startup. Use 12–128 characters. Remove ADMIN_PASSWORD after creation. Keep ADMIN_EMAIL for invitations. Existing passwords remain unchanged. |
| `VIEWER_INVITE_CODE` | Optional shared 16–128 character invitation. Blank disables joining. |
| `API_ORIGIN` | Next.js build environment only. Default `http://127.0.0.1:3000`. Set the HTTPS backend origin without trailing slash or `/v1` on Vercel. |

Keep real credentials outside source control, chat, screenshots and browser variables. On a synced Desktop, prefer environment variables or a private unshared checkout. Git ignores do not prevent OneDrive sync.

## Local setup on Windows

Use Node 24, npm, Python 3.12 x64 and PowerShell 7. Restore both real weights, `Posture Detection/yolov8n-pose.pt` and `Posture Detection/models/posture_classifier.pth`. Use only trusted files. Start from the repository root.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0 torchvision==0.21.0
python -m pip install -r "Posture Detection/requirements-ingestion.txt"
Set-Location backend
npm ci
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Fill the blank entries and save. Use an unshared checkout for a file containing credentials. Existing environment variables override the file. Initialize a fresh database and create the first administrator once. Skip bootstrap if an administrator already exists.

```powershell
npm run build
npm run migrate
node --env-file=.env dist/main.js
```

For the current Windows installation use `node --env-file="$env:LOCALAPPDATA/PoseIntel/backend.env" dist/main.js` instead. Edit that same private file and enter ADMIN_EMAIL and ADMIN_PASSWORD before the first start. Quote passwords containing #. Each new admin email with a password creates a separate organization. Changing this setting never resets an existing password.

To invite viewers, set VIEWER_INVITE_CODE to a random value generated with `python -c "import secrets; print(secrets.token_hex(24))"` and restart. Register uses POST /v1/auth/join. Anyone with the code can create a viewer and see the organization's records. Email ownership is not verified. Share only the code with trusted recipients. Clear or rotate it and restart after use. Existing viewers retain access.

From a second PowerShell in the repository root:

```powershell
Set-Location dashboard
npm ci
npm run dev
```

Open http://127.0.0.1:3001 and sign in. Check http://127.0.0.1:3000/health/ready. For a local production build run `npm run build` then `npm start` in dashboard after stopping dev.

For offline file analysis from the root use `python "Posture Detection/analyze.py" "Posture Detection/data/raw_videos/classroom_video.mp4"`. For an annotated video use `python "Posture Detection/src/Inference.py" --headless --output "Posture Detection/output/demo.local.mp4"`.

## REST API

The frontend rewrites `/api/*` to `/v1/*`. Send `Authorization: Bearer <token>` after login. Reads are organization-scoped. Writes require ADMIN. Detail includes upload status, history, checksum and results.

| Method and backend route | Purpose |
|---|---|
| POST `/v1/auth/login` | Email and password, one-hour access token in memory |
| POST `/v1/uploads/initiate` | Filename, MIME, size, SHA-256, optional deviceId and requestId |
| POST `/v1/uploads/:id/presign` and `/parts` | Sign one part number for ten minutes, then acknowledge number and ETag |
| POST `/v1/uploads/:id/resume` | Check size and digest and rebuild progress from S3 |
| POST `/v1/uploads/:id/abort` | PAUSED preserves parts, FAILED records failure, RETRY records another attempt |
| POST `/v1/uploads/:id/complete` | Reconcile and finalize, then verify asynchronously |
| GET `/v1/videos` | search, status, deviceId and page, ten records per page |
| GET or DELETE `/v1/videos/:id` | Details or permanent cleanup |
| POST `/v1/videos/:id/analyze` | Accept one ready job or return conflict |
| GET or POST `/v1/devices`, PATCH or DELETE `/v1/devices/:id` | List, register, update full editable fields or archive |
| GET `/v1/dashboard` | Counts, activity, upload limits and user capabilities |
| GET `/health/live` and `/health/ready` | Process and database checks outside the API prefix |

## Cloud deployment

1. Use a private repository. Review tracked videos, training data, logs and credentials before pushing. Include the new migration, both actual weights and all application source including existing untracked source dependencies. The Docker allowlist excludes sample footage. Keep historical delivery automations separate.
2. Set up Supabase and S3 as above. From local `backend` run `npm ci`, `npm run build` and `npm run migrate` against that database. Bootstrap once. Repeat migration deployment before future schema releases.
3. Create a [Render Docker web service](https://render.com/docs/docker) from the repository root. Set Docker context `.` and Dockerfile path `./Dockerfile.ingestion`. Use one instance and the image command `node dist/main.js`. Set the backend secrets, private mode and origin. Use `/health/ready` as health check. Test the URL before connecting Vercel. No persistent disk is required.
4. Import the same repo into [Vercel](https://vercel.com/docs/monorepos). Choose root `dashboard`, Next.js, Node 24, `npm ci` and `npm run build`. Set `API_ORIGIN` to Render's HTTPS origin. Deploy. Redeploy after changing this value because rewrites are built at build time.
5. Copy the stable Vercel origin into Render `WEB_ORIGIN` and S3 CORS. Restart Render with no active jobs. Follow the [manual test](TROUBLESHOOTING.md#manual-cloud-check). No cloud resources are created by these files.

## Verification and limits

- For backend tests use a disposable PostgreSQL database with `?schema=phase2_test`. From backend set `$env:DATABASE_URL` to that URI, clear inherited cloud settings, run `npm run migrate`, `npm run build` and `npm test`. The test runner creates sample records. Never point it at the deployment.
- In dashboard run `npm run build` then `npm test -- --workers=1` with Chrome installed and port 3001 free. Browser fixtures mock HTTP. Backend tests use database transactions and simulated storage. Live AWS validation is separate.
- In `Posture Detection` install `python -m pip install -r requirements-dev.txt` for historical tests and run `python -B -m pytest`. Some older integration tests require Redis.
- The Python child loads one model pair per analysis. In one local Windows CPU run the 365-frame sample produced 182 sampled frames and about 428 MiB peak sampled Python RSS at 100 ms intervals. This excludes Node, Prisma, OS, Docker and other services. Start sizing trials around 2 vCPU and 2 GiB RAM with scratch space above the file limit. Measure on the target host. A 512 MiB deployment is risky. Free-tier operation is unverified.
- One backend instance, one analysis at a time, one-hour child timeout. Busy requests get a conflict. Avoid overlapping deployments. Interrupted jobs require manual retry. A hard kill can leave temporary files until the host cleans them. No durable queue. Concurrent verification streams consume bandwidth.
- MP4 header and size checks are preliminary. Decoding depends on OpenCV/FFmpeg. Maximum frame area is 3840 × 2160 pixels. Hash agreement cannot guarantee decodability, provenance or safe content. Restrict uploads to trusted operators. Results are summaries without frame-level playback.
- The success rate uses verified divided by verified plus failed, excluding unfinished sessions. Storage sums recorded sizes for finalized objects, including failed verification until deletion. It excludes incomplete parts, prior versions and unrelated bucket objects. The seven-day chart uses retained video creation dates in UTC.
- The earlier camera, session and event APIs stay available. Existing distributed operations, their performance reports and older warnings belong to a different execution path. No production SLA, free-plan guarantee or live AWS deployment is claimed.


## Phase 21 — optional six-class classroom model

SQ now supports a second classifier in the existing Python Engine.load, analyze.py and live_preview.py paths. The original posture_classifier.pth, YOLO weights, Phase 20 checkpoint, API and dashboard defaults remain unchanged. The six observable labels have their own ID mapping. Never interpret a posture as a mental state. Do not feed these IDs into the legacy four-label API.

### Run locally

From Posture Detection, use the SQ Python environment with ONNX Runtime installed (tested with CPU onnxruntime 1.32.0). The classifier lives at models/phase21/behavior21.onnx. The commands below select the experimental model for a local recording or camera. Omit --phase21 to use the original model. In Python call Engine.load(Settings(image_size=320), phase21=True) and predict(frame) with BGR pixels. Create a separate engine per stream and reset on reconnect.

~~~powershell
python analyze.py "classroom.mp4" --playback --phase21
python live_preview.py --camera 0 --phase21
~~~

The model reuses the normal YOLO pose detector, session tracking and occlusion assessment. It batches 28 pose features and 32×32 RGB crops, blends 40% current probabilities with 60% previous per-track probabilities, and applies the configured confidence gate (default 0.70). Predictions with insufficient pose evidence are skipped. The recording path retains its existing stride. Six-way scores are uncalibrated. Keep this option experimental while coverage and reading accuracy remain low.

### Comparison with Phase 20

| Measure | Phase 20 | Phase 21 FP32 | Phase 21 raw INT8 | Phase 21 selected INT8 |
|---|---:|---:|---:|---:|
| Six-class clip accuracy, 98 clips | 60.20% | 59.18% | 55.10% | 76.53% |
| Clip macro F1 | 0.6504 | 0.6345 | 0.5360 | 0.7063 |
| Facing forward, 32 clips | 5 | 3 | 4 | 24 |
| Legacy 21 clips correct | 19 | 18 | 16 | 16 |
| SCB matched-person accuracy, 4,125 rows | 75.05% | 70.86% | 70.88% | 70.74% |
| SCB macro F1 | 0.6225 | 0.6433 | 0.6430 | 0.6323 |
| Classifier bytes | 101,585 | 101,252 | 41,503 | 42,489 |
| CPU median classifier ms, batch 1 | 0.169 | 0.145 | 0.221 | 0.299 |
| CPU median classifier ms, batch 7 | 0.345 | 0.302 | 0.566 | 0.648 |

| Output ID and label | Phase 20 correct | Phase 21 correct |
|---|---:|---:|
| 0 hand_raising | 7/7 | 7/7 |
| 1 reading | 6/7 | 3/7 |
| 2 writing | 6/7 | 6/7 |
| 3 looking_forward | 5/32 | 24/32 |
| 4 standing | 11/13 | 8/13 |
| 5 turning_around | 24/32 | 27/32 |

Phase 21 gained 16.33 percentage points on six-class clips. Classifier storage fell 58.17%. The browser pose graph alone is still 13,250,236 bytes. Only the classifier convolution and dense layers use static per-channel weight INT8 QDQ. Inputs, geometric corrections and pose inference retain their original types. The smaller classifier was slower on this CPU. Timings use 25 warmups then 500 calls, with the same batch sizes on cached features.

### Data, training and evaluation

Downloaded 64 more six-frame excerpts from [Classroom Student Behaviors](https://www.kaggle.com/datasets/phamluhuynhmai/classroom-student-behaviors), 13 facing forward and 51 turning. Additional clips were restricted to ID1 and ID2, excluding validation/test recording prefixes and decoded-frame duplicates. Phase 20 validation and test clips were kept fixed. Training now includes 239 clips (45, 47, 47, 19, 15 and 66 in label order) plus 20,094 SCB matches. Validation includes 52 clips and 3,678 SCB rows. Quantization calibration used 768 training samples only. The first training launch preceded cache completion and was rerun after extraction.

Trained a small CNN and pose MLP for 14 epochs with balanced sampling, image augmentation and pose noise. Validation selected epoch 12 (zero-based). Raw quantization reduced accuracy. Validation selected a one-logit hand penalty when both wrist heights are at least −0.15 and a five-logit forward bonus for a visible centered nose above the shoulders and lowered wrists. The exact normalized thresholds are in phase21_select.py. Missing keypoints, side views and class overlap can invalidate these cues. Selected validation clip accuracy was 67.31%.

Clip results average six frame probabilities on the frozen Phase 20 pose and crop caches, with no confidence filtering. SCB measures classification on matched poses, excluding misses. These development tests have been inspected across iterations and the clips have one test subject. They do not establish live accuracy. Validate on new people and crowded scenes before deployment. The 90% at 30 FPS goal remains open.

### Integrated replay and Android preview

On 30 predecoded classroom frames after six warmups using the same 320-pixel Python YOLO engine, tracker and threshold, Phase 20 achieved 16.88 FPS and 6.8 accepted predictions per frame. Phase 21 achieved 17.30 FPS and 3.3 accepted predictions per frame. This short CPU replay is separate from Phase 20 DirectML measurements. The lower accepted count is a significant coverage regression. A 36-frame MP4 also passed through the Phase 21 analyzer with playback timeline output.

The SQ-Phase21 archive includes a self-contained web directory. Serve only that directory on trusted HTTPS for Android Chrome. On a desktop, run the following from the extracted archive and open http://localhost:8080. Select a local video and start at a 6 FPS limit. No frames are uploaded.

~~~powershell
python -m http.server 8080 --bind 127.0.0.1 --directory web
~~~

The preview requests WebGPU for the FP32 pose graph in a secure browser context. It retries with WebAssembly if initialization or inference fails. Append ?cpu=1 to force WASM. INT8 classification runs on WASM. The preview uses a 256-pixel long edge and at most 16 people without the Python tracker or smoothing. Desktop headless Chrome smoke tests reported seven boxes in both modes, 7.2 FPS forced WASM and 1.2 FPS WebGPU-requested over short startup-inclusive runs. GPU node placement and sustained acceleration are unverified. No physical Android device or SDK was available. This is a browser integration, not a native APK or NNAPI benchmark.

### Reproduction and checks

With the existing Phase 20 work directory, run fetch21.py from its parent after creating work/p21. It relies on work/p16/index.zip and work/run20/manifest.json. Then run phase21_data.py ROOT 1 (use -1 for CPU), phase21_train.py ROOT, phase21_quantize.py ROOT and phase21_select.py ROOT. ROOT denotes the work directory. Use the Phase 17 training dependencies and DirectML only for adapter 1 extraction. Outputs stay under run21. The supplied web assets use ONNX Runtime Web 1.22.0. See the archive results folder for confusion matrices, timing percentiles and the additional clip manifest. No classroom media is distributed.

The Python suite passed 81 tests with one local Redis skip. Original production checkpoint hashes were verified unchanged. Existing service consumers continue to use their original label contract.


## Phase 22 — website posture detection

Open **Video library → Local posture preview** in the dashboard. Choose a local video and press Start. The preview runs in a separate tab at /posture/index.html. The browser loads bundled ONNX Runtime Web and model files from the site. It does not upload the selected video or save predictions. The dashboard link and static files are included in the dashboard container build. The existing recording analysis, API, database, Python defaults and checkpoints are unchanged.

**Auto is the default.** It uses a 256-pixel long edge for landscape video and 224 otherwise. Choose Crowded if people are missed, or Fast if playback lags. The FPS limit caps analysis attempts. The displayed FPS counts processed frames. The preview samples the current frame, skips duplicate timestamps and draws up to 16 boxes. These are single-frame estimates. Six-frame averaging below is an evaluation method only.

### Measured results

| Website mode | Correct clips | Clip accuracy | Frame accuracy | Classroom FPS | Mean boxes per frame |
|---|---:|---:|---:|---:|---:|
| Phase 21 at 256 | 65/98 | 66.33% | 65.14% | 8.23 | 7.00 |
| Phase 22 Auto | 86/98 | 87.76% | 87.76% | 8.03 | 7.00 |
| Phase 22 Fast at 224 | 86/98 | 87.76% | 87.76% | 11.10 | 4.06 |
| Phase 22 Crowded at 256 | 87/98 | 88.78% | 88.10% | Same input size as Auto on this replay | 7.00 |

Auto improved by 21.43 percentage points over the rerun of the Phase 21 website. The previously published Phase 21 score of 76.53% used a different 320-pixel cached Python protocol. On that same cached protocol the Phase 22 rules scored 89/98 (90.82%). On the larger SCB test of 4,125 matched poses, accuracy **fell from 70.74% to 68.58%**. The 80% goal was met on these short clips only. Do not assume 80% accuracy across classrooms or 30 FPS on phones.

| Correct clips by label | Phase 21 web | Phase 22 Auto |
|---|---:|---:|
| Hand raising | 7/7 | 7/7 |
| Reading | 3/7 | 7/7 |
| Writing | 5/7 | 6/7 |
| Facing forward | 25/32 | 31/32 |
| Standing | 4/13 | 12/13 |
| Turning around | 21/32 | 23/32 |

### How the comparison was run

- Accuracy used 98 existing held-out six-frame excerpts (588 frames) from Classroom Student Behaviors. Chrome ran the actual canvas, YOLO and pose preprocessing at both resolutions. Evaluation used the highest-scoring eligible person, replayed the crops and pose features through WASM heads in batches of 12, and averaged probabilities per clip before thresholding. Auto used original frame orientation. The 52 validation clips were used for rule selection and temperature fitting. The test set has one held-out subject and was reused across development phases. It is not an independent deployment audit.
- Speed used a separate unlabeled seven-person classroom video in desktop headless Chrome at a 390-pixel viewport. WASM CPU, 30 FPS limit, 2.6 seconds of warmup and approximately 7.5 seconds timed. The runs completed 62, 61 and 84 predictions for Phase 21, Auto and Fast respectively. Crowded uses the identical 256 path as Auto on this landscape video. Counts are boxes, not verified person recall. Fast reduced computation but missed people. No combined live accuracy and speed guarantee was established.
- Phase 22 keeps the YOLO weights unchanged. It reduces input pixels in Fast mode, combines Phase 21 INT8 and Phase 20 classifier scores for reading and writing, and adjusts logits using normalized wrist height, visible nose position and shoulder geometry. There was no new neural-network training. Occluded joints and unusual seating can confuse these rules. No prediction establishes a person's attention or intent.
- Temperature scaling used T = 1.45, fitted on validation frame negative log likelihood. With the 0.70 display gate, Auto retained 79.93% of frames and was correct on 96.81% of those retained. Overall accuracy above includes uncertain frames. Before temperature scaling the corresponding figures were 88.78% and 93.30%. Ten-bin expected calibration error was 0.1178 for Phase 21 web and 0.0483 for Auto. Auto without scaling scored 0.0344, so scaling made the gate more conservative but worsened that held-out calibration measure.
- On Android browsers with WebGPU in a secure context, the page requests GPU pose execution. It falls back to WASM on failure or four consecutive pose runs above 180 ms in automatic mode. Use the CPU or GPU link to compare on a device. The heads use WASM. Physical Android acceleration, battery impact and native NNAPI were not tested. This website-only change adds no Android app.
- Verification passed for dashboard TypeScript, local Chrome video playback, mode changes, pause and 390-pixel layout. The Python posture suite passed 81 tests with one Redis-dependent skip. The dashboard container and physical Android devices were not tested.
