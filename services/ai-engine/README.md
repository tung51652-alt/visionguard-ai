# VisionGuard AI engine

Captures camera frames, calls Triton for model inference, tracks people with
BoT-SORT, and runs zone, fall and PPE analytics. It can send events, telemetry,
JPEG previews and optional evidence to the VisionGuard API.

From the repository root, activate a Python 3.12 environment and install the
engine. Start Triton with the model artifacts loaded, then run the camera
pipeline. Add `--show` for a desktop OpenCV window. Press `q` to stop it.

```sh
python -m pip install -e 'services/ai-engine[dev]'
python -m visionguard_ai run --camera 1:gate:0 --show
```

For capture alone, run `python -m visionguard_ai demo ingest --source 0 --show`.
For inference and analytics, `demo track` accepts the same pipeline flags
as `run`.

## Simulated factory

Use `make demo` from the repository root to start the CPU-only engine and
dashboard. For a host run with BoxMOT installed, opt in to mock inference.

```sh
VG_INFERENCE_BACKEND=mock VG_LAYER2_MODELS=zone,fall,ppe \
  visionguard-ai run --camera 1:demo-factory:demo://factory
```

The source renders a looping scene and supplies the timing used by mock pose
inference. The mock fall and PPE detectors consume the regular features and
crops. The engine still tracks people and generates events through the
production analytics. `VG_INFERENCE_BACKEND` defaults to `triton`.

To publish the host demo to an API, set `VG_BACKEND_EVENT_URL` and the service
token. Set both `VG_DEMO_USER_EMAIL` and `VG_DEMO_USER_PASSWORD` to have the
engine sign in to an existing API account and create the factory zone if
missing. The Compose demo supplies the credentials and enables API account
seeding. [Deployment guide](../../docs/deployment.md#run-the-simulated-demo)

`make build-ai` builds the multi-stage, non-root image with headless OpenCV.
The CPU PyTorch wheel index is the default. The GPU override supplies
`TORCH_INDEX_URL` for CUDA wheels. Use the web preview with the container
and reserve `--show` for a desktop OpenCV installation.

The CLI reads `VG_` settings from the environment and `.env` in the working
directory. `VG_TRITON_URL` defaults to `localhost:8001`. Set
`VG_BACKEND_EVENT_URL` and a token that matches the API's `AI_SERVICE_TOKEN`
to enable publishing. The engine accepts that token name and supports
`VG_AI_SERVICE_TOKEN` as an override. `VG_PREVIEW_FPS` sets the preview cap.
`VG_EVIDENCE_ENABLED` and `VG_EVIDENCE_SPOOL_DIR` control optional evidence.
The engine spools evidence locally until it uploads to the API-configured
storage backend.
CLI flags override settings. [Full settings example](../../.env.example)

The older `BACKEND_EVENT_URL`, `RUNTIME_CONFIG_POLL_SECONDS`,
`WEB_PREVIEW_FPS`, `EVIDENCE_ENABLED` and `EVIDENCE_SPOOL_DIR` names also work.

```sh
(cd services/ai-engine && python -m pytest)
(cd services/ai-engine && python -m pytest tests/unit)
```

[Model artifacts](../../models/README.md) · [Deployment](../../docs/deployment.md)
