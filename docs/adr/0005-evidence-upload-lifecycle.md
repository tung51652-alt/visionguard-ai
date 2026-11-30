# 0005. Presign, upload, and complete evidence

## Context

Events are small and need prompt delivery. Evidence images and video clips
take longer to encode and transfer. Storage credentials are held by the API.

## Decision

The engine publishes the event and spools evidence in a separate worker.
The uploader requests a presigned upload for the event UUID, then PUTs each
object directly to Azure Blob Storage using a temporary SAS URL. It calls
the API's completion endpoint with object IDs and sizes. The API verifies
the blob properties before marking evidence ready. Authorized viewers
request a temporary SAS read URL.

## Consequences

Media bytes travel directly to storage. PostgreSQL tracks the event,
object keys and evidence lifecycle. The uploader retries transient errors,
including a missing event during presign, and reloads pending manifests on
startup. Failed jobs retain local files. The API requires connectivity to
Azure to verify uploads and sign access.

## Alternatives considered

Proxying media through the API would simplify the client flow while adding
large uploads to the API data path. Giving the engine Azure account
credentials would permit direct uploads but distribute long-lived secrets
and move object authorization out of the API.
