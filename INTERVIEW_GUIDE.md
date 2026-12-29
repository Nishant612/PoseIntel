# Explaining PoseIntel in an interview

## 30 seconds

“I extended my existing posture detection project into a video ingestion platform. An operator can link an MP4 to a recording device, resume an interrupted upload and verify its contents before analysis. I kept the existing Next.js dashboard and NestJS API. The browser uploads directly to private S3, PostgreSQL tracks progress, and the backend runs the original Python model one recording at a time.”

## One minute

“My starting point was a working computer vision model. My engineering problem was how to get a large recording from an operator to that model reliably. I split the file into parts and let the browser send up to three directly to storage. The API authorizes each part and remembers progress. After a disconnect the operator selects the file again. I check its SHA-256 and reconcile the parts with storage.

“After completion the backend reads the object as a stream and compares its size and digest. Only verified recordings can be analyzed. Operators see failures, device history and results in the dashboard. The deployment design uses one frontend, one backend, PostgreSQL and S3. I tested the application locally with PostgreSQL, simulated storage and the real model separately. Live AWS behavior still needs a cloud test.”

## Three-minute technical walkthrough

“Imagine an operator brings back a 95 MiB video from a mobile camera. They sign in and choose that device from inventory. The browser validates the file, then feeds one MiB at a time into a SHA-256 implementation. This keeps memory bounded. Hashing first costs one extra file read but lets me detect duplicates before paying for an upload.

“The API gets the organization from a verified token. It validates the device and creates one database row with a random storage key. A unique organization and checksum constraint prevents two matching recordings from being registered concurrently. The S3 multipart ID and our own video ID have different jobs. The first belongs to a storage session and can expire. The second is the stable reference in our UI.

“With the default chunk size we send nine ten-MiB parts and a five-MiB final part. Three browser loops share an index. Each gets a temporary signed URL and uploads one part. The browser reports its opaque ETag to Nest. The API stores acknowledgements under a composite key and recalculates progress. If part six reaches S3 but its acknowledgement is lost, resuming calls ListParts. The browser can skip part six even though our database had missed it.

“Completion claims a state transition before calling S3. The backend checks part sizes, finalizes in order and returns while verification runs. I hash the reconstructed object independently. I never interpret a multipart ETag as a file digest. A mismatch blocks analysis. A temporary read failure can be retried without uploading all the bytes again.

“When an operator requests analysis, I check organization, verification and job state. Only one analysis runs in the API instance. I stream the video into private temporary storage, checking the content again, then call the original Python pipeline. It samples frames, detects joints, normalizes 14 features, classifies each detection and smooths predictions. The child returns counts. I store JSON in PostgreSQL and remove the temporary directory.

“The dashboard uses database counts and polls only during active work in visible tabs. If the process dies, restart recovery flags interrupted work for a human retry. This approach fits a small private demo. For higher demand I would measure queue delay, upload volume and model memory before adding infrastructure.”

## Read the code in this order

| Step | Open | Trace or explain |
|---|---|---|
| 1 | [Schema](backend/prisma/schema.prisma) | Organization → Device → Video → UploadPart and ActivityLog. A video can have no device. The composite device relation enforces same-organization assignment. |
| 2 | [Authentication](backend/src/auth.ts) and [API startup](backend/src/main.ts) | `Access.canActivate` verifies token signature, issuer, audience and expiry. It reloads the user. `Org` scopes queries. `Admin` restricts writes. `createApp` installs validation and error handling. |
| 3 | [Dashboard](dashboard/app/operations.tsx) and [proxy](dashboard/next.config.mjs) | `Operations` stores selected page and filters. Next rewrites small JSON requests. The JWT stays in React memory. |
| 4 | [Browser transfer](dashboard/app/transfer.ts) | `transfer` hashes, starts or resumes, and runs three `lane` calls. `put` handles progress and abort. `retry` waits 2, 4 and 8 seconds. |
| 5 | [Upload controller](backend/src/ingestion/uploads.ts) | `start` detects duplicates. `part` serializes updates on a video row. `claim` checks the state and timestamp. `resume` rebuilds part records. `complete` hands off to verification. |
| 6 | [Object storage](backend/src/ingestion/storage.ts) | `sign` binds key, upload, number and expected length. `list` follows pagination markers and checks for a finalized key if the session disappeared. |
| 7 | [Integrity](backend/src/ingestion/integrity.ts) | `verifiedStream` counts and hashes bytes while streaming to a discard sink or temporary file. It also checks the MP4 header. |
| 8 | [Jobs](backend/src/ingestion/jobs.ts) and [Python bridge](backend/src/ingestion/analyze.ts) | `check` updates device activity on successful verification. `start` claims a job. `processVideo` records the result. `analyze` limits child runtime and validates JSON. `onModuleInit` handles interrupted jobs. |
| 9 | [Video runner](Posture%20Detection/analyze.py), [engine](Posture%20Detection/src/engine.py), [features](Posture%20Detection/src/FeatureExtraction.py), [classifier](Posture%20Detection/src/classification.py) | `analyze` reads sequentially. `Engine.predict` uses `extract_features` and confidence filtering. The 14 → 256 → 128 → 4 network uses saved PyTorch weights in evaluation mode. |
| 10 | [Library](backend/src/ingestion/library.ts), [charts](dashboard/app/summary.tsx), [records](dashboard/app/recordings.tsx), [inventory](dashboard/app/inventory.tsx) | `metrics` groups retained videos by status and UTC creation date. `videos` applies organization, device, status, search and pagination. |
| 11 | [API tests](backend/test/ingestion.test.js), [SDK tests](backend/test/storage.test.js), [browser tests](dashboard/ingestion.spec.ts) | Explain which boundaries use real PostgreSQL, which use mock data and what still needs AWS. |
| 12 | [Docker image](Dockerfile.ingestion) and [deployment](README.md#cloud-deployment) | Vercel builds Next.js. Render runs Node and a local Python child. Supabase holds durable metadata. S3 holds video bytes. |

## Design choices

- **Next.js and React** already supported login, admin actions and responsive pages. Recharts was already installed. A separate SPA would duplicate them.
- **NestJS and TypeScript** preserve guards, request validation, the REST API and error conventions. Prisma supplies migrations, typed relations and transactions. PostgreSQL enforces uniqueness across concurrent requests.
- **Private S3** handles partial writes and large media. The SDK signs requests. hash-wasm supplies an incremental browser hash where a one-shot digest would need the complete input.
- **OpenCV, YOLOv8-Pose and PyTorch** reuse the trained pipeline. The features include normalized elbow and wrist positions, two elbow angles, two wrist-raise measures and nose coordinates. Missing shoulder information can prevent an estimate. Smoothing is slot-based and can mix people when their detection order changes.
- **Polling and a single Python child** avoid a second backend deployment. A new child loads fresh weights and smoothing state for each job. This trades startup cost for simple isolation. The earlier live camera system is separate.

## Failure scenarios to demonstrate

| Event | Current behavior | Operator response |
|---|---|---|
| Internet disconnects | Selected transient errors get three retries. Offline failures may prevent the failure update itself. | Reconnect and resume. A stale uploading row is resumable. |
| Browser closes | The transfer stops. S3 retains uploaded parts until aborted or expired. | Sign in, reselect identical bytes and resume. |
| Backend restarts | Starting, completing and verifying sessions and processing jobs are marked failed on configured startup. Normal uploads retain their session. | Resume or retry manually. Avoid deployments while jobs run. |
| S3 unavailable | Requests fail or verification records a read failure. | Check region, permissions and service health. Retry verification from the library. |
| PostgreSQL unavailable | Readiness fails and progress updates may be lost. | Restore database connectivity, restart if state was stranded and reconcile with S3. |
| Same recording twice | Within one organization, an existing checksum wins. Simultaneous requests also face a unique constraint. | Use the existing row. Another organization has a separate namespace. |
| Corrupted recording | Digest, length or header mismatch produces INTEGRITY_FAILED. A matching but undecodable file may instead fail processing. | Check the source, retry upload or export a valid MP4. |
| Several users upload | Each browser has its own three lanes. Writes to the same video serialize. Shared API rate limits still apply. | Avoid resuming the same file in two tabs. A busy analyzer returns 409. |
| Model crashes | A child failure records FAILED and cleans up. A whole-host crash requires restart recovery. | Check memory, codec and weights. Retry after correction. |
| 1,000 devices | The inventory is software only and currently fetched as one list. One analysis slot limits throughput. | First measure active recordings per hour, file sizes, backlog and utilization. |

## 25 interview questions

1. **What was your contribution?** I added the recording lifecycle around an existing trained posture pipeline, including ingestion, verification, inventory, persistence and an operator UI.
2. **Why upload directly to S3?** The API can authorize the transfer without proxying every video byte or tying up a long HTTP request.
3. **What is a presigned URL?** A temporary authorization to make a specific request. Anyone holding it can use it within its scope and lifetime, so I avoid logging it.
4. **What is the difference between a key and an upload ID?** The key identifies the object. The multipart ID selects one unfinished write to it.
5. **What determines part count?** Round file size divided by chunk size up. A 21 MiB file with 10 MiB chunks needs three parts.
6. **Why three parallel uploads?** It allows overlap while bounding concurrent network work. It is a starting configuration, not a measured optimum.
7. **What is an ETag used for?** S3 uses each ETag with its part number when completing the object. It does not provide the original whole-file SHA-256.
8. **What survives a refresh?** Metadata in PostgreSQL and stored parts in S3. The user must provide the local file again.
9. **Why compare hashes instead of filenames?** Different bytes can have the same name. Matching names do not prove identity.
10. **What if a PUT succeeds but its response is lost?** The client may replace the same part on retry. Resumption reconciles the latest ETag through ListParts.
11. **Which failures are retried?** Network failures, timeouts, throttling and selected temporary server responses. Validation errors stop. An expired signed request can get a fresh URL.
12. **How do you prevent double completion?** A conditional update claims COMPLETING. Requests observing completion or verification return state. A concurrent loser can get a conflict.
13. **Why verify again on download?** It protects analysis against changed bytes after initial verification. The extra read is already needed to run inference.
14. **What does the checksum prove?** Agreement with the client-supplied bytes. It does not prove who recorded them, whether the client was honest or whether every frame decodes.
15. **How do you keep organizations separate?** The guard derives organization from the authenticated user. Every record lookup checks that organization. Keys are generated server-side.
16. **What prevents duplicate processing?** A READY check, a conditional job update and one process-local slot. Completed jobs are excluded.
17. **Why use a child process?** CPU-heavy Python work can run independently of the Node event loop. Both still share host resources.
18. **How does pose become a prediction?** YOLO detects joints. Shoulder-relative geometry reduces dependence on position and scale. A small neural network classifies the 14 features.
19. **Can the model determine attention?** No. A posture label is a fallible estimate of appearance. Slot counts do not identify unique people.
20. **How is progress computed?** The UI adds bytes currently in flight to confirmed bytes. The database tracks acknowledged part sizes. Reconciliation corrects incomplete records.
21. **How is success measured?** Eight verified, two failed and three paused give 80% over ten terminal uploads. Paused transfers are excluded.
22. **What does device activity mean?** Time of the latest associated successful verification. The device never sends a heartbeat.
23. **Why separate upload and job states?** A verified recording can have a failed analysis. Retrying inference should not force another upload.
24. **How would you troubleshoot a stalled recording?** Check the detail timeline, readiness, last confirmed part, CORS and storage permissions. Then isolate model failures with the local runner.
25. **What changes at larger scale?** First paginate device reads and measure database queries and analysis duration. If backlog persists, design a durable claim with leases before adding more processing capacity.

## What is implemented and what is future work

Today the system uses one backend, manual processing, organization-scoped records, a managed-database-compatible schema and a private S3 adapter. It has no live hardware integration or automatic cloud provisioning. Future options include a paginated inventory, per-organization quotas and durable multi-instance job coordination. None should be described as deployed features.

## Resume bullets

- Extended a YOLOv8-Pose and PyTorch posture pipeline with a NestJS video analysis workflow and persisted recording-level results.
- Implemented browser multipart uploads with S3 presigning, bounded concurrency and SHA-256 verification. Tested resumption and missing-part selection with simulated storage.
- Built a Next.js operations dashboard and device inventory with organization-scoped PostgreSQL metrics, searchable history and failure details.
- Tested database migrations, tenant isolation, duplicate prevention, recovery and responsive upload flows using Prisma, Jest and Playwright.

## Local verification record

On the Windows development machine the Nest build and Next production build completed. Jest passed 32 tests with 13 historical Redis-dependent cases skipped. Playwright passed six tests including 390 px and 1366 px layouts. Pytest passed 34 with one Redis test skipped on the isolated rerun. An earlier concurrent run timed out on the simulated webcam reconnect test. The full original sample produced 182 sampled frames out of 365. Live AWS, Docker image build, hosted deployment and load capacity remain unverified.
