# Phase 1 decisions

1. Preserve the feature order, MLP parameter names and trained artifacts. Moving the class out of Train.py lets inference load weights without training dependencies. Train still exports PostureClassifier.
2. Keep slot-based voting for output parity. Adding association needs crossing and occlusion fixtures and an explicit accuracy evaluation. Never reuse an engine across independent videos.
3. Prefer source FPS with a 30 FPS fallback for invalid metadata. Preserve sampled-frame repetition and initial omission. Stride 1 avoids both effects at higher compute cost.
4. Inject model callables so filtering and state can be tested without GPU or video. Keep OpenCV rendering outside prediction.
5. Compare raw rendered frames before compression. A separate encode and decode check covers the file path. No optimization or model retraining was attempted.

## Phase 2 decisions

- Use one organization per account and globally unique normalized email for unambiguous login. A role change takes effect at the next authenticated request. Store salted scrypt hashes. JWTs carry the user ID, issuer, audience and expiry.
- Enforce tenant scope in queries and database relationships. Reject camera deletion when history depends on it. Source aliases keep credentials and URLs outside the API.
- Keep the two APIs on loopback. Compose runs the database only. The Python service uses existing local checkpoints and a separate service key. No images or user passwords belong in Git.
- Use isolated phase2_test schema fixtures and exercise real PostgreSQL with Supertest. Test timing is separate from performance benchmarking.

## Phase 3 decisions

- Use capture and consumer threads for native OpenCV I/O and shared PyTorch inference. Available RAM was under 1 GB during setup. Multiple independent model processes would add memory pressure. Calls to the shared model are serialized. Lock fairness is not guaranteed.
- Keep separate Engine instances for slot voting and share only detector and classifier callables. Continuity across disconnections is deliberately discarded.
- Keep live source configuration local and independent of the public inventory. The trusted operator API accepts aliases only. Metadata is transient. No raw recording or event publication.
- Replay at source cadence to exercise overload. Favor a single pending sample and stride 8 for the two-camera example based on the measured trial.

## Phase 4 decisions

- Use a per-process SQLite outbox so a disconnected Redis server does not stall camera capture. A publisher restart can replay a UUID after an ambiguous network result. The source of truth for completed effects is PostgreSQL.
- Journal UUIDs and compare validated payloads in the same transaction that writes existing domain records. Both storage and analytics can receive behavior first. Aggregate increments require an atomic transition of the counted flag.
- Use the pending list as the retry queue. Check ownership inside the Lua operation that moves exhausted failures and acknowledges them. Trim conservatively against all group boundaries. A stalled group can delay trimming.
- Keep manual bindings separate from secrets and operator-approved video paths. Durable stream publishing is optional. Use a distinct blank example template to avoid changing existing local configuration.

## Phase 5 decisions

- Run the scheduling loop as a backend command with the existing Prisma client. Redis owns short-lived membership and leases. PostgreSQL sequences keep generation numbers increasing beyond a Redis restart. Assignment token gaps are harmless.
- Use minimum fractional capacity among compatible workers. Preserve valid leases rather than migrating state when a replica joins. Worker TTL is shorter than the lease to avoid assigning work to a silent replica. The worker renews an existing lease only upon an exact ownership match.
- Fence at publication and check the historical allocation at projection. Messages accepted while a lease was valid remain durable. Obsolete unpublished messages are fenced even when this sacrifices local backlog recovery. Legacy manual messages remain valid only against manual sessions.
- Load the detector and classifier once per replica. Reuse the native-model lock and one smoother per camera. A short CPU trial favored pairs in aggregate, but cross-stream wait time and tail latency were not measured. Leave batching disabled.
- A replacement starts a new session and loses votes, frame position and detection-slot history. Do not infer continuity of identity after takeover.

## Phase 10 delivery

- Keep host development on loopback. Enable container binding only through API_HOST and compile the internal Next proxy in the standalone build.
- Use a separate migration image and gate startup on a successful schema update. Runtime replicas cannot race to migrate.
- Use one API image for three commands and share the worker base with FastAPI. Keep trusted model layers private and mount media read-only.
- Require an explicit workflow dispatch to a dedicated production runner after both jobs succeed. Release tags identify revisions. Rebuilds are not byte-identical and rollback depends on retained images and schema compatibility.
