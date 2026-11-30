# Deployment

Run from the repository root. Copy [.env.example](../.env.example) to `.env`.
Compose starts PostgreSQL, Adminer, the API and the web app. The API image
applies Alembic migrations before starting Uvicorn. PostgreSQL data lives in
a named volume.

```sh
make up
make logs
```

| Service | Default host port |
|---|---:|
| Web dashboard | 3000 |
| API | 8080 |
| Adminer | 8081 |
| PostgreSQL | 5432 |
| Triton HTTP, gRPC and metrics (GPU setup) | 8000, 8001 and 8002 |

The base service ports bind to loopback. Nginx serves the web build and proxies
`/api/` and `/ws/` to FastAPI. The API exposes `/health` for liveness and
`/health/ready` for database connectivity. Use one API worker in the current
deployment because recent frames and WebSocket subscriptions live in that
worker's memory.

## Run the simulated demo

Run `make demo` and open [http://localhost:3000](http://localhost:3000).
Sign in with `visionguard.demo@gmail.com` and `visionguard-demo`, then open
`demo-factory`. The scene loops every 36 simulated seconds and raises
missing-helmet and restricted-zone alerts, followed by a fall warning and
escalation. The engine automatically registers the camera and creates its zone.

The `visionguard-demo` Compose project uses its own PostgreSQL volume and
the same default host ports as the base project. Stop the base or GPU stack
before starting it, or assign distinct ports. Runtime memory limits are
384 MiB each for PostgreSQL and the API, 64 MiB each for the web app and
Adminer, and 1 GiB for the engine. The engine is limited to 1.5 CPUs.

Set `DEMO_USER_EMAIL` and `DEMO_USER_PASSWORD` before the first startup
to choose different credentials. The API requires a Gmail address and
seeds only a missing account. Existing accounts retain their passwords.
The base deployment leaves demo seeding disabled.

Open **Violations** and select **View** once evidence is ready. Zone and PPE
alerts include a JPEG, and a detected fall includes a JPEG and a seekable MP4.
The API stores these files in the demo's `demo_evidence` named volume.
The volume persists across `make demo-down` and subsequent demo runs.

Use `make demo-down` to stop the stack and `make build-ai` to build only the
CPU engine image. [Demo design](adr/0006-simulated-demo-mode.md)

## Run camera inference

1. Use a host with an NVIDIA GPU and NVIDIA Container Toolkit. Provision the
   six ONNX files with the model downloader. [Model artifacts](../models/README.md)
2. Run `make up-gpu`. The extra Compose file starts Triton and mounts
   `models/triton/`. Check `http://localhost:8000/v2/health/ready` and, if
   needed, `/v2/models/{model}/ready`.
3. Set `VG_BACKEND_EVENT_URL=http://localhost:8080/api/v1/internal/events` in
   the root `.env` and match the API's `AI_SERVICE_TOKEN`. Launch the AI
   engine on the host after installing it with `make setup`.

```sh
make run ARGS='--camera 1:gate:0 --camera 2:loading-dock:/path/to/video.mp4'
```

Use a USB index, a stable Linux device path under `/dev/v4l/by-id/`, a file,
or an RTSP or HTTP stream as the source. Each `--camera` takes a unique ID and
key. Add `--show` on a desktop to see the OpenCV overlay and press `q` to stop.
Use `--loop-video` to replay file sources. If a camera was created in the
dashboard, use its saved ID and key for the host process.

### Run the engine in the GPU stack

The optional `engine` profile builds the AI image with CUDA PyTorch
and connects to Triton at `triton-server:8001`. Set `VG_GPU_CAMERA` to the
camera spec and launch the profile.

```sh
VG_GPU_CAMERA='1:gate:rtsp://camera.example/stream' COMPOSE_PROFILES=engine make up-gpu
```

For USB input, uncomment the `devices` and `group_add` entries in
[`deploy/compose.gpu.yml`](../deploy/compose.gpu.yml) and use
`VG_GPU_CAMERA=1:gate:/dev/video0`. Set `VG_VIDEO_GID` to the group ID
reported by `stat -c %g /dev/video0` on the host. For file input, mount the file into
the container and put its container path in the camera spec. The image
uses headless OpenCV. Set `TORCH_INDEX_URL` to select a different PyTorch
wheel index. The GPU passthrough setting in the override controls whether
the engine can also access a GPU. Triton has its own GPU reservation.

## Enable evidence

Configure a private Azure Blob Storage container and
`AZURE_STORAGE_CONNECTION_STRING` on the API. The API can create the container
in Compose if `AZURE_STORAGE_CREATE_CONTAINER` is enabled. Set
`VG_EVIDENCE_ENABLED=true` for the host engine and give it a writable
`VG_EVIDENCE_SPOOL_DIR`. The API signs temporary URLs. The engine uploads
directly to Azure, so both the host engine and API need access to the storage
endpoint. Events and previews can run with the default evidence setting of
`false`.

For local evidence, set `EVIDENCE_STORAGE=local`. Give the API a writable,
persistent directory at `EVIDENCE_LOCAL_DIR` (default
`/var/lib/visionguard/evidence`). Set `EVIDENCE_LOCAL_UPLOAD_BASE_URL` to
the API origin reachable by the engine. It defaults to `http://localhost:8080`
for a host engine and is `http://api:8080` in the demo. The API signs
local links with `JWT_SECRET`. Nginx proxies relative download links from
the dashboard and passes MP4 byte-range requests. The maximum local object
size is 50 MiB.

Set `EVIDENCE_STORAGE=azure` to select Azure explicitly. Leaving it unset
uses Azure when configured and leaves evidence storage unavailable when
Azure credentials are absent.

Replace local JWT and service token secrets for shared deployments. Keep
`.env`, storage credentials and camera source credentials out of Git.
The default retention policy removes violations older than three days and
prunes to the newest 500 when the remaining count reaches 1,000. The worker
runs hourly by default and deletes evidence from the active storage backend.

## Troubleshooting

- If a camera stays offline, check the host process log and confirm that the
  device or stream can be opened.
- If a camera stays pending, compare the API and engine tokens and check the
  runtime-config poll and acknowledgment logs.
- If inference fails, confirm that Triton loaded all models and that the
  engine can reach its gRPC port.
- If evidence is unavailable, check the API's storage settings, the evidence
  status and the engine spool. Only ready objects receive read URLs.

Use `make down` to stop the Compose stack.
