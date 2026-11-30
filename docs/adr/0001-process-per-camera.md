# 0001. Run each camera in its own process

## Context

Camera inputs can reconnect independently or replay files. Tracking and fall
detection both rely on state tied to one camera timeline.

## Decision

`orchestration.supervisor` starts one process per camera with the
multiprocessing `spawn` context. `camera_process` owns the capture thread,
tracker, analytics and delivery workers for its camera. The parent shares a
stop signal across children and joins them before terminating any that remain.

## Consequences

A blocked source or failed child can leave other children running. Track IDs
and temporal buffers follow the lifetime of their camera process. Each
process consumes its own memory and the supervisor does not restart an exited
child automatically. Model inference is shared through Triton.

## Alternatives considered

A thread per camera would reduce process overhead while sharing a failure
domain and Python state. A separate container per camera would provide
isolation but move camera assignment and lifecycle into deployment tooling.
