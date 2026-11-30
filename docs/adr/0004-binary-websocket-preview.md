# 0004. Push binary JPEG previews over WebSocket

## Context

The original REST snapshot polling refreshed close to 1 FPS. Live monitoring
and drawing zones benefit from updates as frames arrive.

## Decision

The AI engine submits raw and annotated JPEGs to the API at a configurable
rate capped at 10 FPS by default. FastAPI stores the latest frame per camera
and overlay mode and pushes JPEG bytes on `/ws/cameras/{id}`. The dashboard
loads a REST snapshot on startup and uses the authenticated WebSocket for
subsequent updates. Alerts use their own JSON WebSocket channel.

## Consequences

The 10 FPS setting is a target cap. Inference, encoding, upload and network
time determine the observed rate. The camera publisher skips a pair when a
previous upload is in progress. The browser reconnects after a close and
revokes replaced object URLs. The current cache and subscription registry
are local to one API process.

## Alternatives considered

Faster REST polling would increase requests even when the frame has not
changed. HLS or WebRTC could provide a more complete video transport and
would add a streaming protocol to the current JPEG preview path.
