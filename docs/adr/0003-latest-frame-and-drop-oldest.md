# 0003. Keep the newest frame and drop stale queued work

## Context

Capture can outpace pose processing, and an analytics branch can fall behind
while other branches have spare capacity. A backlog makes live previews and
alerts reflect old frames.

## Decision

`ingest.frame_buffer.LatestFrameBuffer` gives capture one slot and overwrites
an unread frame. `orchestration.camera_process` rejects frames over the
configured age limit. `analytics.runtime` uses independent bounded queues
for zone, fall and PPE. A full queue discards its oldest pending item before
accepting fresh work.

## Consequences

Memory use stays bounded on the frame and analytics paths. Under load, some
observations are lost. Fall uses timestamps and skips windows with too few
samples. Overwrite counts, branch drops and stale-frame counts expose pressure
in the pipeline.

## Alternatives considered

An unbounded FIFO preserves pending work while letting latency and memory grow.
Blocking the producer when a queue fills allows a slow branch to delay work
for the rest of the camera pipeline.
