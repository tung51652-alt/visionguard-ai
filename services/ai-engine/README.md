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
as `run).

The CLI reads `VG_` settings from the environment and `.env` in the working
directory. `VG_TRITON_URL` defaults to `localhost:8001`. Set
`VG_BACKEND_EVENT_URL` and a token that matches the API's `AI_SERVICE_TOKEN`
to enable publishing. The engine accepts that token name and supports
`VG_AI_SERVICE_TOKEN` as an override. `VG_PREVIEW_FPS` sets the preview cap.
`VG_EVIDENCE_ENABLED` and `VG_EVIDENCE_SPOOL_DIR` control optional evidence.
CLI flags override settings. [Full settings example](../../.env.example)

The older `BACKEND_EVENT_URL`, `RUNTIME_CONFIG_POLL_SECONDS`,
`WEB_PREVIEW_FPS`, `EVIDENCE_ENABLED` and `EVIDENCE_SPOOL_DIR` names also work.

```sh
(cd services/ai-engine && python -m pytest)
(cd services/ai-engine && python -m pytest tests/unit)
```

[Model artifacts](../../models/README.md) · [Deployment](../../docs/deployment.md)
