# Contracts and persistence

Use the [API guide](API.md), [event runbook](EVENTS.md) and [Prisma schema](../backend/prisma/schema.prisma) for full details. The shipped demo exposes machine-readable Nest OpenAPI at http://127.0.0.1:3300/docs-json and FastAPI at http://127.0.0.1:8300/openapi.json.

|Caller|Operation|Boundary|
|---|---|---|
|Browser|POST /api/auth/register or /api/auth/login|Next forwards to Nest /v1. Registration takes organization, email and password. Login omits organization. Use accessToken as Bearer.|
|Tenant|GET /v1/organization, /v1/cameras, /v1/sessions, /v1/workers, /v1/events, /v1/alerts|The token resolves to the current tenant. Lists use page starting at 1 and limit up to 100. Expect arrays ordered by newest creation and ID.|
|Administrator|POST /v1/cameras|Example body {"name":"Classroom","kind":"FILE","source":"north"}. A camera record alone does not schedule processing. Add its ID to the pool allowlist.|
|Operator|POST /v1/predict on FastAPI|Raw JPEG and X-Inference-Key. Returns per-image estimates. This separate service has no worker leases. The overlay leaves manual stream aliases unset.|
|Probes|Nest /health/live and /health/ready, FastAPI /health and /ready|Failure of the database can fail Nest readiness. FastAPI checks its key before loading a model.|

## Redis Streams v1

The stream defaults to poseintel:v1. A body field holds a JSON object. Required common fields are v equal to 1, UUIDs id, orgId and workerId, timestamp at with offset and a type discriminator. traceparent is optional. Source events require alias and sessionId. Scheduled events also carry cameraId and a positive fence. Refer to [the strict validator](../backend/src/projection.ts) for exact allowed fields.

|Type|Additional data|
|---|---|
|worker|state online or offline|
|camera|state opening, running, paused, reconnecting, stopped, ended or failed|
|behavior|Positive sequence, nonnegative trackId, label and confidence between 0 and 1|
|alert|behaviorId and message of 1–500 characters|

Labels attentive, distracted, hand_raising and writing are legacy model estimates. They cannot establish mental state. Detection slots may switch and expire with the session. Do not interpret them as identity. Raw images never belong in this contract.

## Data relationships

~~~mermaid
erDiagram
  Organization ||--o{ User : authorizes
  Organization ||--o{ Camera : owns
  Organization ||--o{ Worker : registers
  Camera ||--o{ Session : captures
  Worker ||--o{ Session : serves
  Session ||--o| Allocation : fences
  Session ||--o{ BehaviorEvent : emits
  BehaviorEvent ||--o{ Alert : references
  Organization ||--o{ StreamMessage : journals
  Organization ||--o{ BehaviorCount : aggregates
~~~

Organization-scoped indexes support time-ordered reads and session lookup. PostgreSQL generates the allocation fence. The unique session association binds historical events to their assignment. Consumer groups storage, analytics and alerts commit their projections before acknowledgement. Replay tests verify duplicate suppression and conflicting payload rejection. The transaction journal retains tombstones after configured expiry. See [migration history](../backend/prisma/migrations) before restoring a database.
