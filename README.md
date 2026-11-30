# VisionGuard AI

> Hệ thống giám sát an toàn công nghiệp theo thời gian thực sử dụng camera, NVIDIA Triton, FastAPI, PostgreSQL, Azure Blob Storage và React.

VisionGuard AI nhận hình ảnh từ camera USB, video file hoặc RTSP/HTTP; phát hiện và theo dõi người; sau đó phân tích PPE, ngã và xâm nhập vùng cấm. Cảnh báo được lưu trong PostgreSQL, phát realtime tới giao diện và có thể đính kèm ảnh/video bằng chứng private trên Azure.

## Mục lục

- [Chức năng và phạm vi](#chức-năng-và-phạm-vi)
- [Kiến trúc hệ thống](#kiến-trúc-hệ-thống)
- [Chạy nhanh](#chạy-nhanh)
- [Yêu cầu môi trường](#yêu-cầu-môi-trường)
- [Cấu hình](#cấu-hình)
- [Chạy các loại nguồn](#chạy-các-loại-nguồn)
- [Sử dụng sản phẩm](#sử-dụng-sản-phẩm)
- [Database và evidence](#database-và-evidence)
- [Kiểm tra hệ thống](#kiểm-tra-hệ-thống)
- [Cấu trúc repository](#cấu-trúc-repository)
- [Xử lý lỗi thường gặp](#xử-lý-lỗi-thường-gặp)
- [Tài liệu kỹ thuật](#tài-liệu-kỹ-thuật)

## Chức năng và phạm vi

### Đã hoạt động trong MVP

| Nhóm | Chức năng |
|---|---|
| Tài khoản | Đăng ký bằng Gmail, đăng nhập JWT, một role `USER` |
| Camera | CRUD camera/video, USB/RTSP/HTTP/video file, một process độc lập mỗi camera |
| Live monitoring | Xem một hoặc nhiều camera, raw/overlay, bbox, track ID, FPS và latency |
| Model control | Bật/tắt PPE, Fall và Zone riêng từng camera, áp dụng nóng bằng revision/ACK |
| PPE | Phát hiện thiếu mũ, kính, găng tay và áo phản quang |
| Fall | `FALL_SUSPECTED` rồi `FALL_DETECTED` nếu người vẫn nằm |
| Restricted Zone | Vẽ polygon, sửa, bật/tắt và phát hiện người đi vào vùng |
| Violation | Lưu, lọc và xem cảnh báo |
| Evidence | PPE/Zone lưu ảnh; Fall nghi ngờ lưu ảnh; Fall critical lưu ảnh và MP4 H.264 |
| Realtime | Camera JPEG và alert qua WebSocket, REST snapshot fallback |
| Data | PostgreSQL lưu nghiệp vụ; Azure Blob lưu binary evidence |

### Chưa thuộc phạm vi hiện tại

- Cross-camera Re-ID và định danh người bền vững.
- Nhiều role/phân quyền chi tiết.
- Reports UI và phân tích thống kê nâng cao.
- Email, SMS và quy trình review/resolve cảnh báo.
- HLS/WebRTC và triển khai backend nhiều replica.

## Kiến trúc hệ thống

```text
Camera / Video / RTSP / HTTP
        |
        v
Layer 0 - OpenCV ingest, reconnect, giữ frame mới nhất
        | CapturedFrame
        v
Layer 1 - YOLO Pose trên Triton + BoT-SORT tracking
        | TrackedFrame
        v
Layer 2 - Zone | Fall | PPE (queue/thread độc lập theo camera)
        | typed SafetyEvent
        v
Layer 3 - EventBus HTTP | evidence uploader | telemetry/preview
        |
        v
Layer 4-5 - FastAPI | PostgreSQL | Azure Blob | REST/WebSocket
        |
        v
Layer 6 - React product UI
```

Mỗi camera chạy trong một Python process riêng và giữ tracker, queue, temporal fall state, model toggle riêng. Tất cả process dùng chung Triton server/GPU. Triton điều phối inference cho YOLO Pose, Fall và PPE qua gRPC.

### Sơ đồ kiến trúc trực quan

[![Sơ đồ kiến trúc tổng thể VisionGuard AI](docs/architecture/visionguard-system-architecture.svg)](docs/architecture/Untitled-2026-08-08-2058.excalidraw)

Nhấn vào hình để mở file Excalidraw nguồn. Giải thích đầy đủ Layer 0-6 nằm trong [tài liệu kiến trúc chi tiết](docs/SYSTEM_ARCHITECTURE_DETAILED.md).

### Thành phần triển khai

| Thành phần | Công nghệ | Vai trò |
|---|---|---|
| AI runner | Python, OpenCV, NumPy, BoT-SORT | Capture, tracking, analytics và event |
| Model server | NVIDIA Triton 24.01, ONNX, gRPC | Dùng chung GPU cho nhiều camera |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic | API, business logic và realtime gateway |
| Database | PostgreSQL 16 | Camera, zone, violation, user và evidence metadata |
| Object storage | Azure Blob Storage, SAS | Ảnh/video bằng chứng private |
| Frontend | React 19, TypeScript, Vite, Nginx | Giao diện vận hành |
| Local orchestration | Docker Compose | PostgreSQL, Adminer, backend, frontend và Triton |

## Chạy nhanh

### 1. Clone và cài Python

```bash
git clone https://github.com/AE-AI-HIT16/Real-Time-Industrial-Safety-AI-Analytics.git
cd Real-Time-Industrial-Safety-AI-Analytics

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt -r requirements-dev.txt
```

### 2. Tạo cấu hình local

```bash
cp .env.example .env
chmod +x run_pipeline_demo.sh
```

Trước lần chạy đầu tiên, bắt buộc chọn một trong hai chế độ evidence:

- Test nhanh, chưa có Azure: sửa `.env` thành `EVIDENCE_ENABLED=0`.
- Chạy đầy đủ: điền `AZURE_STORAGE_CONNECTION_STRING` và đặt `EVIDENCE_ENABLED=1` hoặc giữ `auto`.

`.env.example` đang để `EVIDENCE_ENABLED=auto`; nếu connection string trống, script chủ động dừng để tránh tạo violation nhưng mất bằng chứng.

### 3. Kiểm tra model

Các artifact sau phải tồn tại:

```text
triton_model_repo/yolo_pose/1/model.onnx
triton_model_repo/fall_model/1/model.onnx
triton_model_repo/ppe_head/1/model.onnx
triton_model_repo/ppe_face/1/model.onnx
triton_model_repo/ppe_hand/1/model.onnx
triton_model_repo/ppe_torso/1/model.onnx
```

`osnet_reid` có trong model repository nhưng chưa được nối vào cross-camera Re-ID của MVP.

### 4. Chạy một camera

```bash
./run_pipeline_demo.sh --camera 1:cam1:0 --show
```

Script sẽ:

1. Đọc `.env`.
2. Build/start PostgreSQL, Adminer, backend, frontend và Triton.
3. Chờ backend/PostgreSQL ready.
4. Chờ Triton, `yolo_pose` và `fall_model` ready.
5. Đăng ký camera với backend.
6. Tạo một AI process cho mỗi đối số `--camera`.

Mở `http://localhost:3000/register`, tạo tài khoản rồi vào Dashboard/Cameras.

## Yêu cầu môi trường

Khuyến nghị Ubuntu/Linux vì camera USB dùng V4L2.

| Yêu cầu | Mục đích |
|---|---|
| Python 3.12 + `venv` | AI runner và test |
| Docker Engine + Compose plugin | Chạy service hạ tầng |
| NVIDIA driver + Container Toolkit | Triton truy cập GPU |
| GPU tương thích Triton | Inference realtime |
| Git | Quản lý source |
| `v4l-utils` | Kiểm tra camera USB |
| Node.js 22 | Chỉ cần khi phát triển frontend ngoài Docker |

Kiểm tra nhanh:

```bash
python3 --version
docker --version
docker compose version
nvidia-smi
```

Nếu không có GPU/Triton, backend và frontend vẫn có thể chạy riêng nhưng pipeline AI đầy đủ sẽ không ready.

## Cấu hình

Không commit `.env`, Azure connection string, JWT secret hoặc service token thật.

### Cấu hình local chính

```dotenv
POSTGRES_USER=postgres
POSTGRES_PASSWORD=industrial_safety_dev
POSTGRES_DB=industrial_safety
POSTGRES_PORT=5432

BACKEND_PORT=8080
FRONTEND_PORT=3000
ADMINER_PORT=8081

AI_SERVICE_TOKEN=local-ai-service-token-change-me
JWT_SECRET=local-jwt-secret-change-me
BACKEND_EVENT_URL=http://localhost:8080/api/v1/internal/events

LAYER2_MODELS=zone,fall
RUNTIME_CONFIG_POLL_SECONDS=1
WEB_PREVIEW_FPS=10
```

`LAYER2_MODELS` là cấu hình ban đầu cho camera mới. Với camera đã có trong database, backend giữ cấu hình mong muốn hiện tại.

### Không dùng Azure

```dotenv
EVIDENCE_ENABLED=0
```

Detection, WebSocket và PostgreSQL vẫn hoạt động; evidence không được tạo/upload.

### Dùng Azure Blob Storage

```dotenv
AZURE_STORAGE_CONNECTION_STRING="DefaultEndpointsProtocol=https;AccountName=...;AccountKey=...;EndpointSuffix=core.windows.net"
AZURE_STORAGE_CONTAINER=industrial-safety-evidence
AZURE_STORAGE_CREATE_CONTAINER=true
AZURE_STORAGE_SAS_EXPIRES_SECONDS=900
EVIDENCE_ENABLED=1
```

Container phải để private. Backend giữ account credential và cấp SAS URL ngắn hạn; frontend không nhận connection string.

## Chạy các loại nguồn

Cú pháp chung:

```text
--camera CAMERA_ID:CAMERA_KEY:SOURCE
```

- `CAMERA_ID`: số nguyên dương, duy nhất trong database.
- `CAMERA_KEY`: tên kỹ thuật duy nhất, không chứa dấu `:`.
- `SOURCE`: index USB, đường dẫn V4L2, file tuyệt đối hoặc URL.
- Lặp `--camera` để chạy nhiều camera độc lập.

### Camera USB

```bash
v4l2-ctl --list-devices
ls -l /dev/video* /dev/v4l/by-id/ 2>/dev/null

./run_pipeline_demo.sh --camera 1:usb-cam:0 --show
```

Trong vận hành dài hạn nên dùng đường dẫn ổn định:

```bash
./run_pipeline_demo.sh \
  --camera 1:usb-cam:/dev/v4l/by-id/usb-VENDOR_CAMERA-video-index0 \
  --show
```

### Hai camera

```bash
./run_pipeline_demo.sh \
  --camera 1:laptop-cam:0 \
  --camera 2:usb-cam:2 \
  --show
```

### Video file

```bash
./run_pipeline_demo.sh \
  --camera 1:fall-demo:/absolute/path/to/fall.mp4 \
  --loop-video \
  --show
```

`--loop-video` chỉ áp dụng cho video file. Khi hết file, pipeline mở lại từ
đầu và xóa trạng thái theo thời gian của tracker, fall, PPE, zone, overlay và
bộ đệm evidence. Việc reset này tránh nối nhầm cuối vòng trước với đầu vòng
sau. Không có cờ này, video vẫn báo `EOF` và dừng như mặc định. USB và RTSP
không bị ảnh hưởng bởi cờ này.

### RTSP

```bash
./run_pipeline_demo.sh \
  --camera 1:gate:rtsp://user:password@host/stream \
  --show
```

Bỏ `--show` khi chỉ xem qua web. Phím `q` trong cửa sổ OpenCV hoặc `Ctrl+C` sẽ dừng các camera process.

## Sử dụng sản phẩm

### Địa chỉ dịch vụ

| Thành phần | Địa chỉ |
|---|---|
| Product UI | `http://localhost:3000` |
| Swagger API | `http://localhost:8080/docs` |
| OpenAPI JSON | `http://localhost:8080/api/v1/openapi.json` |
| Backend health | `http://localhost:8080/health` |
| Backend readiness | `http://localhost:8080/health/ready` |
| Adminer | `http://localhost:8081` |
| Triton HTTP | `http://localhost:8000` |
| Triton metrics | `http://localhost:8002/metrics` |

### Lần đầu sử dụng

1. Register bằng Gmail và mật khẩu.
2. Login để nhận JWT.
3. Vào Dashboard để xem camera dạng grid.
4. Vào Cameras để CRUD nguồn, bật/tắt model hoặc vẽ zone.
5. Vào Violations để lọc cảnh báo và xem evidence.

### Bật/tắt model theo camera

UI cập nhật desired config trong backend. Camera process poll khoảng mỗi giây, áp dụng rồi ACK revision:

```text
PENDING -> APPLIED
        `-> FAILED
OFFLINE: lưu cấu hình và áp dụng khi camera trở lại
```

Tắt PPE/Fall/Zone chỉ dừng branch tương ứng. Pose và tracking vẫn chạy nên bbox/ID vẫn có thể xuất hiện. Tắt Zone ẩn polygon nhưng không xóa zone khỏi database.

### Fall state

```text
2/3 dự đoán vượt ngưỡng -> FALL_SUSPECTED / WARNING
vẫn nằm đủ 5 giây       -> FALL_DETECTED / CRITICAL
đứng lại ổn định 2 giây -> NORMAL
```

Warning và critical là hai violation/evidence riêng. Che khuất keypoint hoặc đổi track ID có thể làm xác nhận critical chậm hoặc gián đoạn.

## Database và evidence

### Xem PostgreSQL bằng Adminer

```text
System: PostgreSQL
Server: postgres
Username: giá trị POSTGRES_USER
Password: giá trị POSTGRES_PASSWORD
Database: giá trị POSTGRES_DB
```

Các bảng chính:

| Bảng | Nội dung |
|---|---|
| `users` | Tài khoản |
| `cameras` | Nguồn, trạng thái, model config và telemetry |
| `zones` | Polygon theo camera |
| `violations` | Cảnh báo an toàn |
| `evidence_objects` | Metadata/object key của ảnh/video |
| `system_events` | Camera ONLINE/OFFLINE |

### Evidence lifecycle

```text
PROCESSING -> READY
           `-> FAILED
```

PPE/Zone thường có ảnh; Fall warning có ảnh; Fall critical có ảnh và video. Chỉ evidence `READY` mới xem được. Binary nằm trên Azure; PostgreSQL chỉ giữ metadata và storage key.

Retention mặc định xóa violation quá 3 ngày. Khi đạt 1000 violation, hệ thống giữ 500 bản ghi mới nhất. Có thể thay đổi policy bằng biến môi trường.

## Kiểm tra hệ thống

### Trạng thái container

```bash
docker compose ps
docker compose logs --tail=100 backend triton-server
docker compose exec triton-server nvidia-smi
```

### Health endpoint

```bash
curl --fail http://localhost:8080/health/ready
curl --fail http://localhost:8000/v2/health/ready
curl --fail http://localhost:8000/v2/models/yolo_pose/ready
curl --fail http://localhost:8000/v2/models/fall_model/ready
```

Nếu bật PPE, kiểm tra thêm bốn model:

```bash
for model_name in ppe_head ppe_face ppe_hand ppe_torso; do
  curl --fail "http://localhost:8000/v2/models/${model_name}/ready"
done
```

### Test backend/AI

```bash
PYTHONPATH=. .venv/bin/pytest -q
docker compose config --quiet
```

### Test frontend

```bash
cd frontend
npm ci
npm run lint
npm run build
cd ..
```

## Cấu trúc repository

```text
ai_engine/
  contracts/       dataclass/event contract
  ingest/          Layer 0 và latest-frame buffer
  inference/       Triton gRPC clients
  tracking/        BoT-SORT adapter
  pipeline/        multi-camera orchestration, Layer 1-2
  analytics/       PPE, Fall, Zone
  visualization/   bbox/ID/alert overlay
  events.py        bounded EventBus
  evidence.py      capture, spool và Azure upload

backend/
  api/v1/          product/internal endpoints
  services/        business logic
  models/          Pydantic và SQLAlchemy models
  migrations/      Alembic schema history
  storage.py       Azure Blob/SAS
  ws.py            alert/camera WebSocket

frontend/src/
  pages/           product screens
  components/      live camera/protected route
  services/        typed API client
  hooks/           realtime alerts/theme

triton_model_repo/ ONNX models và config.pbtxt
docs/              kiến trúc, model và technology docs
tests/             Python integration/unit tests
run_pipeline_demo.sh
docker-compose.yml
```

## Dừng và reset

Dừng container nhưng giữ PostgreSQL:

```bash
docker compose down
```

Không dùng `docker compose down -v` nếu cần giữ dữ liệu. Tùy chọn `-v` xóa Docker volume PostgreSQL.

Khi không muốn build lại image:

```bash
docker compose up -d --no-build postgres adminer backend frontend triton-server
```

## Xử lý lỗi thường gặp

### Script báo thiếu Azure connection string

Nguyên nhân: `.env` đang để `EVIDENCE_ENABLED=auto` hoặc `1` nhưng connection string trống.

Giải pháp: điền Azure credential hoặc đặt `EVIDENCE_ENABLED=0` để test không evidence.

### Docker không tải được image

Lỗi DNS/timeout từ `docker.io` hoặc `nvcr.io` không liên quan camera. Kiểm tra mạng/DNS Docker và thử lại; nếu image đã có local, dùng `--no-build`.

### Backend không ready

```bash
docker compose logs --tail=200 backend postgres
curl http://localhost:8080/health/ready
```

Kiểm tra PostgreSQL health và Alembic migration trong log backend.

### Triton hoặc model không ready

```bash
docker compose logs --tail=200 triton-server
nvidia-smi
docker compose exec triton-server nvidia-smi
curl http://localhost:8000/v2/health/ready
```

Kiểm tra NVIDIA Container Toolkit, GPU và model artifact dưới `triton_model_repo/`.

### Không mở được camera

```bash
v4l2-ctl --list-devices
ls -l /dev/video* /dev/v4l/by-id/ 2>/dev/null
fuser /dev/video0
```

Đóng OBS, Chrome, Cheese hoặc process đang giữ thiết bị. Nếu index thay đổi, dùng `/dev/v4l/by-id/`.

### Toggle model không chuyển APPLIED

```bash
docker compose logs --tail=200 backend
```

Kiểm tra camera process còn chạy, `AI_SERVICE_TOKEN` khớp và endpoint runtime config truy cập được. Camera offline sẽ giữ trạng thái `OFFLINE` cho tới khi runner trở lại.

### Có violation nhưng không xem được evidence

Kiểm tra `EVIDENCE_ENABLED`, Azure connection string, backend log và bảng `evidence_objects`. Evidence phải là `READY`; `PROCESSING` hoặc `FAILED` chưa có URL xem hợp lệ.

## Bảo mật khi triển khai

- Thay toàn bộ secret development mặc định.
- Không commit `.env` hoặc Azure connection string.
- Giữ Azure container private và chỉ dùng SAS ngắn hạn.
- Không đưa `AI_SERVICE_TOKEN` vào frontend.
- Hạn chế PostgreSQL, Adminer và backend vào network/interface phù hợp.
- Không ghi RTSP credential thật vào README, log hoặc Git history.

## Tài liệu kỹ thuật

- [Chỉ mục tài liệu](docs/README.md)
- [Kiến trúc và luồng Layer 0-6](docs/SYSTEM_ARCHITECTURE_DETAILED.md)
- [Luồng runtime chi tiết](docs/SYSTEM_FLOW_DETAILED.md)
- [Model và analytics](docs/MODELS_AND_ANALYTICS.md)
- [Technology stack](docs/TECHNOLOGY_STACK.md)
- [Tổng quan ngắn](docs/SYSTEM_OVERVIEW.md)
- [API specification](specs/001-industrial-safety-api/spec.md)
- [Excalidraw source](docs/architecture/Untitled-2026-08-08-2058.excalidraw)
- [Draw.io source](docs/architecture/system-architecture.drawio)

## Quy tắc cập nhật tài liệu

Khi thay đổi event schema, model input/output, database migration, API hoặc biến môi trường, cập nhật README và tài liệu tương ứng trong cùng pull request. Source, migration và test đang chạy là nguồn sự thật cuối cùng.
