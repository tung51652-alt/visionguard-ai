# Technology stack

## 1. Runtime and deployment

| Technology | Role |
|---|---|
| Python 3.12 | AI engine, API, workers, and research tooling |
| Docker and Compose | Builds the API and web images and runs PostgreSQL, Adminer, and optional Triton |
| Nginx | Serves the web build on port 80 and proxies REST and WebSocket requests |
| NVIDIA Triton Server 24.01 | Serves model definitions from `models/triton/` over HTTP and gRPC |
| NVIDIA GPU runtime | Gives the optional Triton service access to the host GPU |

Compose waits for a healthy PostgreSQL before starting the API, and for a healthy
API before starting the web service. The PostgreSQL volume persists across restarts.

## 2. Camera and video processing

| Technology | Role |
|---|---|
| OpenCV | Opens, reads, and reconnects camera and video sources. Handles resizing, color conversion, and crops. |
| NumPy | Handles tensors, boxes, keypoints, NMS, pose normalization, interpolation, motion features, and polygon math |
| BoT-SORT via BoxMOT | Tracks detections and assigns camera-local IDs |
| Python threads and bounded queues | Keep zone, fall, and PPE consumers independent and discard old work under load |

## 3. Inference and research

| Technology or model | Role |
|---|---|
| YOLO Pose ONNX (`yolo_pose`) | Detects people and 17 COCO keypoints |
| Triton gRPC client | Sends tensors to inference models and receives their outputs |
| Compact Temporal Transformer ONNX (`fall_model`) | Classifies pose and velocity sequences for falls |
| PPE classifiers | Classify head, face, hand, and torso crops |
| PyTorch, Keras, and ONNX export tools | Produce model artifacts for Triton from the research workspace |

Triton shares inference capacity across cameras. The camera processes keep
preprocessing, decode, temporal state, tracking, and event decisions.

## 4. API and persistence

| Technology | Role |
|---|---|
| FastAPI | REST routes, internal ingestion, health endpoints, and WebSocket connections |
| Uvicorn | ASGI server for the API |
| Pydantic v2 | Validates request, response, event, and configuration data |
| SQLAlchemy 2 | Database models, sessions, and queries |
| Alembic | Versioned schema migrations |
| psycopg2-binary | PostgreSQL driver |
| bcrypt and JWT | Password hashing and token-based user authentication |
| PostgreSQL 16 | Stores users, cameras, zones, violations, system events, evidence metadata, and telemetry |
| Adminer | Local database administration UI |
| Azure Blob Storage SDK | Creates containers and SAS URLs, verifies objects, and manages private evidence |
| Retention worker | Applies the configured age and capacity limits to violations and their evidence |

PostgreSQL stores evidence metadata and status. Azure Blob Storage stores the bytes.
Signed URLs give the uploader and browser temporary access.

## 5. Web

| Technology | Role |
|---|---|
| React 19 and TypeScript | Dashboard, cameras, violations, model controls, settings, help, and authentication |
| Vite | Development server and production bundler |
| React Router | Page routing, protected routes, and layouts |
| CSS Modules | Component styles, responsive layouts, and theme |
| `useAlertsRealtime` | Realtime events and REST resynchronization |
| Fetch API | Typed REST calls with authentication |

## 6. Protocols and configuration

Camera inputs can be USB, video files, RTSP, or HTTP. The browser talks to the
API over REST and WebSocket. AI inference uses Triton gRPC (8001). Triton also
exposes HTTP (8000) and metrics (8002). The API uses the PostgreSQL protocol
(5432) and Azure Blob HTTPS with SAS. Default host ports are 3000 for web,
8080 for API, and 8081 for Adminer.

The API reads database, authentication, Azure, and retention settings from its
environment. The MVP runs its queue and WebSocket fan-out in process.
