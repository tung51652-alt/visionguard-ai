# Operational notes

The dashboard and camera page share a live camera component. Each camera and
overlay mode has a binary JPEG WebSocket channel. The API keeps the latest
frame in memory for the REST snapshot fallback. The browser reconnects and
replaces its object URL as each frame arrives. WebSocket authentication puts
the user JWT in the `bearer` subprotocol.

The AI engine publishes raw and annotated previews, up to 10 FPS by default.
Set `WEB_PREVIEW_FPS` or pass `--preview-fps` to select a rate in (0, 30].
The preview worker drops updates while its previous upload is in progress.
Actual throughput depends on inference speed, JPEG encoding, and network
capacity. Frame storage and WebSocket fan-out are local to one API process.

Model toggles are per camera. The web client PATCHes one field at a time and
guards against stale polling responses. The camera process polls for the
latest revision and acknowledges it. Disabling a branch drains its queue and
clears its overlay state. The zone editor uses raw live video as the background
for its normalized polygon.

Fall evidence clips use H.264 with YUV420p and fast start for browser playback.
Encoding pads odd dimensions and writes to a temporary file before replacing
the destination. Older MPEG-4 Part 2 clips retain their original encoding.
PostgreSQL stores object keys and metadata. The API verifies uploaded blobs
before marking evidence ready and signs URLs on demand.

The MVP uses Gmail/password accounts with a fixed USER role, per-camera model
configuration, normalized zones, and alerts with evidence. Camera deletion is
soft so prior alerts retain their camera association. The Reports page was
removed from the MVP UI while the reports API stayed available.

## Local entry points

From the repository root, use `docker compose -f deploy/compose.yml`
for PostgreSQL, Adminer, API, and web. Add `-f deploy/compose.gpu.yml` to start Triton.
The default host ports are 3000 for the web UI, 8080 for the API, 8081 for
Adminer, and 8000–8002 for Triton. Check `/health/ready` on the API before
starting a camera process. Triton serves its readiness endpoints at
`/v2/health/ready` and `/v2/models/{model}/ready`.

Use `visionguard-ai run --camera 1:cam1:0 --show` for the product pipeline.
For API publishing, export `BACKEND_EVENT_URL` and `AI_SERVICE_TOKEN`.
Use `--layer2-models` to select the initial branches and `--evidence` when
the API has Azure configured. Keep Azure credentials on the API side.
Model artifacts are supplied separately. The fall branch reads its original
`weights/fall_model/inference_config.json` alongside the checkout.

Pass `--env-file .env` to Compose when using the repository's environment file.
The CLI takes its defaults from the shell environment and arguments. Start
the required services separately before `run` or `demo track`. For ingest
only, use `visionguard-ai demo ingest --source 0 --show` or repeat
`--camera ID:KEY:SOURCE` for independent camera processes.

## Test layout

Each Python service uses its own `tests/` directory. API event-ingestion
integration tests also import the AI package to exercise the actual event
producer. Run those tests in an environment with both packages installed.
Two fall preprocessing tests load the same inference JSON as the runtime.
