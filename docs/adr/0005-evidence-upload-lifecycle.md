# 0005. Presign, upload, and complete evidence

## Context

Events are small and need prompt delivery. Evidence images and video clips
take longer to encode and transfer. Storage credentials are held by the API.

## Decision

The engine publishes the event and spools evidence in a separate worker.
The uploader requests a presigned upload for the event UUID, then PUTs each
object to its temporary upload URL. It calls the API's completion endpoint
with object IDs and sizes. The API verifies the stored objects before marking
evidence ready. Authorized viewers request temporary read URLs.

## Storage backends

- Azure Blob Storage uses SAS URLs for direct uploads and downloads. It is
  the default when the API has Azure credentials.
- Local file storage uses the same API lifecycle. The engine PUTs bytes to
  an engine-reachable API origin. The browser downloads from the dashboard's
  origin through Nginx. Both links have an expiration and an HMAC signature
  scoped to the operation and object. Local uploads are capped at 50 MiB
  per object. MP4 downloads support byte ranges.

## Consequences

PostgreSQL tracks the event, object keys and evidence lifecycle. The uploader
retries transient errors, including a missing event during presign, and reloads
pending manifests on startup. Failed jobs retain local spool files. Retention
removes stored objects from the active backend. Azure deployments need API
connectivity to Azure for object verification. Local deployments need a
persistent, writable evidence directory on the API host.

## Alternatives considered

For Azure, proxying media through the API would add large uploads to the API
data path. Giving the engine Azure account credentials would distribute
long-lived secrets and move object authorization out of the API.
