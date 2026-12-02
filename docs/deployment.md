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

## Run camera inference

1. Use a host with an NVIDIA GPU and NVIDIA Container Toolkit. Provision the
   six ONNX files with `make models`. [Model artifacts](../models/README.md)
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

Open the dashboard and register with a Gmail address ending in `@gmail.com`.
Sign in to view the camera and configure its analytics and zones.
[http://localhost:3000](http://localhost:3000)

### Run the engine in the GPU stack

The optional `engine` profile builds the AI image with CPU PyTorch for tracking
and connects to Triton at `triton-server:8001`. Set `VG_GPU_CAMERA` to the
camera spec and launch the profile. To build just the engine image, run
`make build-ai`.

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

Set `VG_EVIDENCE_ENABLED=true` and give the engine a writable spool directory.
For a host run, set `VG_EVIDENCE_SPOOL_DIR` to override the default. Events
and previews also run with the default evidence setting of `false`.

Compose defaults to `EVIDENCE_STORAGE=auto`. It selects Azure when
`AZURE_STORAGE_CONNECTION_STRING` is set and local disk otherwise. Set
`EVIDENCE_STORAGE=local` to explicitly keep evidence on disk. Compose mounts
the `evidence_data` named volume at `EVIDENCE_LOCAL_DIR`, which defaults to
`/var/lib/visionguard/evidence`. For a standalone API, give it a writable,
persistent directory at that path or set `EVIDENCE_LOCAL_DIR`.

For local uploads, `EVIDENCE_LOCAL_UPLOAD_BASE_URL` must be an API origin
reachable by the engine. Compose defaults to `http://localhost:8080` using
the published `BACKEND_PORT`. If you use the `engine` profile, set
`EVIDENCE_LOCAL_UPLOAD_BASE_URL=http://api:8080` in `.env` before starting
the stack. The API signs local links with `JWT_SECRET`. Nginx proxies relative
download links and passes MP4 byte-range requests. The maximum local object
size is 50 MiB.

For Azure evidence, configure a private Blob Storage container and set
`AZURE_STORAGE_CONNECTION_STRING`. You can explicitly select Azure with
`EVIDENCE_STORAGE=azure`. The API can create the container when
`AZURE_STORAGE_CREATE_CONTAINER` is enabled. Both the API and engine need
access to the storage endpoint. A standalone API with `EVIDENCE_STORAGE`
unset uses Azure when configured.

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
