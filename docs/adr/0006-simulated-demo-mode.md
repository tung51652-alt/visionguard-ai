# 0006. Provide a simulated demo without a GPU

## Context

Reviewers rarely have an NVIDIA GPU, Triton, and all six model artifacts
available. They need a reproducible way to see live video, alerts, and the
review workflow on a CPU-only laptop.

## Decision

The demo uses `demo://factory` to render three scripted workers with OpenCV.
`VG_INFERENCE_BACKEND=mock` injects pose, fall, and PPE implementations that
respond to the scene. An inference factory selects the implementations once
per camera. Triton is the default backend.

BoT-SORT assigns track IDs. The zone checker, fall state machine, and PPE
stabilizer process the same inputs they receive in a camera deployment. The
event bus and preview publisher deliver results to FastAPI. PostgreSQL and
the dashboard handle them through the product's regular flow. The alert
sequence demonstrates pipeline behavior with scripted inputs.

The demo project seeds a standard user account and uses its JWT to create the
restricted zone through the product API. The engine receives the zone through
the existing runtime-config poll. Evidence uses the production capture,
encoding, and upload lifecycle. The API stores JPEGs and MP4s in a named
volume and serves them to the dashboard through time-limited links.

## Consequences

`make demo` builds a CPU image with headless OpenCV and starts an isolated
Compose project. The simulation needs no camera, Triton, ONNX artifacts, or
Azure account. The repeatable scene can exercise zone entry, missing PPE,
fall warning, fall escalation, and evidence playback each cycle.
