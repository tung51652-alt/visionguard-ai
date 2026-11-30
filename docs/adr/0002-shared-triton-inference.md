# 0002. Serve inference through shared Triton

## Context

Every camera needs pose inference. Enabled cameras can also submit fall
sequences and PPE crops. Loading model runtimes independently in each
camera process would duplicate GPU resources.

## Decision

Serve versioned ONNX models through one Triton gRPC endpoint. Pose, fall and
PPE clients build tensors in the camera process. Triton owns the model
instances and uses dynamic batching as configured in each `config.pbtxt`.
BoT-SORT, zone checks and incident state stay local to each camera.

## Consequences

Camera processes share GPU inference capacity while keeping their own
tracking context. Triton readiness and gRPC availability affect every
camera using the endpoint. Tensor names, dtypes, shapes and the exported
graph must agree. Pose preprocessing sends UINT8 data, with normalization
in the ONNX graph.

## Alternatives considered

Embedding model inference in each camera worker would simplify setup and
duplicate runtime state on the GPU. A custom inference broker could
centralize model loading but would also need its own scheduling, model
lifecycle and health endpoints.
