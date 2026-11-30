# VisionGuard API notes

FastAPI exposes OpenAPI at `/api/v1/openapi.json` and Swagger UI at `/docs`.
The product API uses a user JWT issued at login. MVP accounts
use Gmail and a password and have the fixed `USER` role. Internal endpoints
use a separate bearer token configured as `AI_SERVICE_TOKEN`.

## Product routes

All HTTP paths in this table are under `/api/v1`.

| Resource | Operations |
|---|---|
| `/auth` | Register, sign in, and retrieve the current user |
| `/cameras` | List, create, read, update, and soft-delete cameras or video sources |
| `/cameras/{id}/models` | PATCH individual zone, fall, and PPE toggles |
| `/cameras/{id}/telemetry` | Read processing FPS, latency, and last frame time |
| `/cameras/{id}/stream?overlay=true\|false` | Read the latest JPEG for the selected overlay mode |
| `/zones` | Manage per-camera normalized polygon zones |
| `/violations` | List, filter, and read violations |
| `/violations/{id}/presigned-url` | Read temporary URLs for ready evidence |
| `/reports/summary` | Read aggregate counts |

## Internal routes

All paths in this table are under `/api/v1/internal`.

| Method and path | Purpose |
|---|---|
| `PUT /cameras/{id}` | Register a camera runtime |
| `GET /cameras/{id}/runtime-config` | Fetch the desired revision, model toggles, and active zone polygons |
| `POST /cameras/{id}/runtime-config/ack` | Record whether the runtime applied the revision |
| `POST /cameras/{id}/telemetry` | Publish FPS, latency, and last frame time |
| `POST /cameras/{id}/frame?overlay=true\|false` | Publish one JPEG for the selected overlay mode |
| `POST /events` | Ingest a typed safety event |
| `POST /camera-status` | Ingest a camera status event |
| `POST /events/{event_id}/evidence/{presign\|complete\|fail}` | Manage uploads for an ingested event |

Safety event payloads include an event UUID, camera and track IDs, detection
time, violation type, and severity. The UUID lets the API handle delivery
retries idempotently. Camera status has its own event type and table.

| Safety event | Type-specific field | Severity | Evidence |
|---|---|---|---|
| `PPE_VIOLATION` | `violation_codes` | `DANGER` | JPEG |
| `FALL_SUSPECTED` | `confidence` | `WARNING` | JPEG |
| `FALL_DETECTED` | `confidence` | `CRITICAL` | JPEG and MP4 |
| `RESTRICTED_ZONE` | `zone_id` | `DANGER` | JPEG |

Evidence moves from `PROCESSING` to `READY` after the API verifies the blob, or
to `FAILED` when an upload fails. PostgreSQL stores keys and metadata, and the
API generates temporary SAS URLs for uploads and viewing.

## Realtime

Use the WebSocket subprotocols `['bearer', token]` for authentication.
`/ws/alerts` sends JSON envelopes with `message_id`, `event_category`,
`occurred_at`, and `data`. `/ws/cameras/{id}?overlay=true|false` sends
binary JPEG frames. The snapshot endpoint backs up camera streaming. The
browser refreshes its REST data after reconnecting to the alerts channel.
