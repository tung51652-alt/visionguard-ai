# Tổng quan hệ thống Industrial Safety AI

Tài liệu này mô tả luồng chạy hiện tại từ camera đến giao diện, các tầng xử lý, event, database và lưu trữ bằng chứng. Đây là tài liệu onboarding cho người làm backend, frontend/UI và API.

## 1. Luồng tổng thể

```text
Camera/video/RTSP
  -> Layer 0: đọc frame, giữ frame mới nhất, reconnect
  -> Layer 1: YOLO Pose trên Triton + BoT-SORT tạo người và track_id
  -> Layer 2: PPE / Fall / Zone chạy các nhánh độc lập
  -> EventBus: gửi event và yêu cầu bằng chứng
  -> FastAPI: API, xác thực, lưu trạng thái
  -> PostgreSQL: metadata và lịch sử vi phạm
  -> Azure Blob Storage: ảnh/video bằng chứng
  -> React UI: camera trực tiếp, bbox, cảnh báo và bằng chứng
```

## 2. Khởi động và các cổng

Khởi động stack bằng Docker Compose, sau đó chạy AI runner trên host:

```bash
docker compose up -d
./run_pipeline_demo.sh --camera 1:cam1:0 --show
```

| Thành phần | Cổng | Vai trò |
|---|---:|---|
| Frontend/Nginx | 3000 | Giao diện React |
| FastAPI | 8080 | API và WebSocket |
| Adminer | 8081 | Xem PostgreSQL |
| PostgreSQL | 5432 | Database |
| Triton HTTP | 8000 | Inference |
| Triton gRPC | 8001 | Inference hiệu năng cao |
| Triton metrics | 8002 | Metrics |

## 3. Layer 0 – ingest

Layer 0 dùng OpenCV/V4L2 để đọc camera USB, video hoặc RTSP. Mỗi camera chạy worker/process riêng. `LatestFrameBuffer` chỉ giữ frame gần nhất; khi model xử lý chậm, frame cũ bị bỏ để giảm latency thay vì làm queue tăng vô hạn. Worker tự reconnect khi camera mất kết nối.

Nên dùng đường dẫn ổn định như `/dev/v4l/by-id/...` thay cho index `/dev/video0`, vì index có thể đổi khi cắm nhiều camera.

## 4. Layer 1 – pose và tracking

Pose client resize/letterbox frame rồi gửi tensor vào model `yolo_pose` trên Triton. Kết quả gồm bounding box, confidence và 17 keypoint COCO. BoT-SORT dùng các detection theo thời gian để tạo `track_id` ổn định.

Đầu ra chính là `TrackedFrame`: camera_id, captured_at, frame và danh sách person (track_id, bbox, keypoints, confidence). Cross-camera ReID hiện chưa bật; track_id chỉ có ý nghĩa trong camera đó.

## 5. Layer 2 – phân tích

TrackedFrame được fan-out vào các queue bounded độc lập để PPE, fall và zone không chặn lẫn nhau. Queue có giới hạn và ưu tiên dữ liệu mới.

### Zone

Zone nhận bbox và polygon chuẩn hóa, sau đó kiểm tra người có nằm trong vùng cấm hay không. Event chứa `camera_id`, `track_id`, `zone_id`, `capture_at` và trạng thái vi phạm. Tắt zone sẽ dừng kiểm tra và ẩn polygon trên overlay; polygon vẫn được giữ trong database.

### Fall

Fall dùng chuỗi keypoint theo thời gian. Keypoint được chuẩn hóa, nội suy/resample và ghép thành đặc trưng 60x85 (tọa độ, confidence và velocity). Tensor được gửi tới Triton `fall_model`, sau đó bộ debounce/cooldown tránh cảnh báo nhấp nháy. Event chứa confidence và thời điểm phát hiện. Khi bật lại model, temporal state được reset.

### PPE

PPE cắt các vùng đầu, mặt, tay và torso rồi gọi các model Triton tương ứng (`ppe_head`, `ppe_face`, `ppe_hand`, `ppe_torso`). Kết quả được tổng hợp thành cờ `no_helmet`, `no_glasses`, `no_gloves`, `no_vest` và ổn định qua nhiều frame.

## 6. Overlay và trạng thái người

Overlay có thể bật/tắt toàn bộ. Mỗi người hiển thị bbox và ID; không vẽ skeleton để giảm rối. Màu xanh là an toàn, cam là PPE/zone, đỏ là fall. Màu đỏ được giữ ổn định cho tới khi trạng thái an toàn trở lại. FPS, latency và thời điểm nhận frame hiển thị ở góc màn hình.

## 7. Bật/tắt model theo camera

UI gọi `PATCH /api/v1/cameras/{id}/models`. Backend lưu desired config và `config_revision` vào PostgreSQL. AI runner poll khoảng một giây, áp dụng cấu hình, drain queue và xóa state/overlay cũ; sau đó gửi revision đã áp dụng. Các cờ hiện có: `zone_enabled`, `fall_enabled`, `ppe_enabled`.

## 8. EventBus và backend

AI runner không ghi trực tiếp vào database. Nó gửi event qua internal EventBus tới FastAPI. FastAPI xác thực request người dùng bằng JWT; request nội bộ của AI dùng `AI_SERVICE_TOKEN`. Các nhóm event gồm camera status/telemetry, PPE violation, fall detection, restricted-zone violation và evidence lifecycle.

## 9. Bằng chứng

`EvidenceCapture` chạy bất đồng bộ: tạo record PROCESSING, lấy frame hoặc đoạn video, xin upload URL/SAS từ backend, upload lên Azure Blob, verify rồi chuyển READY. PPE và zone thường lưu JPEG; fall lưu JPEG kèm MP4 H.264. PostgreSQL chỉ lưu metadata và storage key; URL tải được tạo khi cần.

## 10. Database và Azure

PostgreSQL lưu users, cameras, zones, violations, evidence_objects, system_events và migration version. Camera được soft-delete. Azure Blob Storage lưu nội dung ảnh/video; connection string hoặc credential nằm trong `.env`, không commit vào Git.

## 11. Frontend

Frontend dùng React + TypeScript + Vite, phục vụ qua Nginx. Các màn chính: Login/Register, Dashboard camera, Cameras, Violations, Settings và Help. Live view nhận JPEG qua WebSocket và có REST fallback; cảnh báo nhận qua WebSocket. Reports/analytics nâng cao để phase 2.

## 12. Công nghệ

| Nhóm | Công nghệ |
|---|---|
| Capture | Python, OpenCV, V4L2, NumPy |
| AI serving | NVIDIA Triton, ONNX, YOLO Pose |
| Tracking | BoT-SORT |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Data | PostgreSQL |
| Object storage | Azure Blob Storage |
| UI | React, TypeScript, Vite, Nginx |
| Vận hành | Docker Compose, JWT, WebSocket |

## 13. Giới hạn hiện tại

- Chưa có cross-camera ReID.
- Chưa có phân quyền nhiều role.
- Chưa có báo cáo/analytics nâng cao, email/SMS và quy trình review.
- Live stream hiện là JPEG/WebSocket, chưa phải HLS/WebRTC.
- Frame buffer và runtime state chủ yếu ở process AI; chưa tối ưu cho nhiều replica.

## 14. File quan trọng

- `ai_engine/pipeline/`: runner, Layer 0 và Layer 2 runtime.
- `ai_engine/inference/`: client gọi Triton.
- `ai_engine/events/` và `ai_engine/constracts/event_schema.py`: event contract.
- `backend/app/`: API, database, event bus và evidence.
- `frontend/src/`: màn hình, live view, zone editor và model controls.
- `docker-compose.yml`, `.env.example`, `run_pipeline_demo.sh`: vận hành local.
- `docs/PRODUCT_PIPELINE.md`: pipeline/event chi tiết; tài liệu này là bản tổng quan thống nhất.
