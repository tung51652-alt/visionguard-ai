# Kiến trúc và luồng hoạt động chi tiết của VisionGuard AI

> Tài liệu này mô tả source hiện tại trên nhánh `develop`. Đây là tài liệu kỹ thuật chính để thành viên mới hiểu dữ liệu đi qua hệ thống như thế nào và mỗi lớp chịu trách nhiệm gì.

## 1. Mục tiêu và phạm vi

VisionGuard AI nhận camera USB, video file hoặc RTSP/HTTP; phát hiện và theo dõi người; phân tích PPE, ngã và xâm nhập vùng cấm; sau đó hiển thị cảnh báo, lưu dữ liệu và bằng chứng.

Ba nhóm phân tích hiện có:

- PPE: thiếu mũ, kính, găng tay hoặc áo phản quang.
- Fall: cảnh báo nghi ngờ ngã rồi xác nhận nghiêm trọng nếu người vẫn nằm.
- Restricted Zone: chân người đi vào polygon vùng cấm của camera.

Re-ID xuyên camera, nhiều role, báo cáo nâng cao, email/SMS và quy trình duyệt cảnh báo chưa thuộc runtime MVP.

## 2. Layer là ranh giới logic

Layer không đồng nghĩa với một container. Source hiện tại được chia trách nhiệm như sau:

| Layer | Trách nhiệm | Nơi chạy |
|---|---|---|
| 0 | Mở nguồn, đọc frame, reconnect, giữ frame mới nhất | Process AI của camera |
| 1 | YOLO Pose, decode/NMS và BoT-SORT | Process AI + Triton |
| 2 | PPE, Fall, Zone và trạng thái overlay | Các thread trong process camera |
| 3 | EventBus, evidence, telemetry và preview bridge | Process AI của camera |
| 4 | Ingest event, nghiệp vụ, PostgreSQL và Azure | FastAPI backend |
| 5 | Product REST API và WebSocket gateway | Cùng ứng dụng FastAPI |
| 6 | Giao diện vận hành | React/Nginx |

Layer 4 và 5 hiện ở cùng một backend. Việc đánh số giúp xác định ownership và contract, không bắt buộc tách microservice.

## 3. Sơ đồ tổng thể

```text
USB / video / RTSP / HTTP
          |
          v
+---------------------------+
| L0 Camera ingestion       |
| OpenCV + LatestFrame      |
+---------------------------+
          | CapturedFrame
          v
+---------------------------+       gRPC       +----------------------+
| L1 Pose + tracking        | ----------------> | NVIDIA Triton/ONNX   |
| decode/NMS + BoT-SORT     | <---------------- | shared GPU serving   |
+---------------------------+                  +----------------------+
          | TrackedFrame
          v
+-------------------------------------------------------+
| L2 Safety analytics per camera                        |
| Zone queue/thread | Fall queue/thread | PPE queue/thread |
+-------------------------------------------------------+
          | SafetyEvent + preview/evidence state
          v
+-------------------------------------------------------+
| L3 Integration                                        |
| EventBus | evidence spool/uploader | telemetry/frame  |
+-------------------------------------------------------+
          | internal HTTP + AI_SERVICE_TOKEN
          v
+-------------------------------------------------------+
| L4-5 FastAPI                                          |
| services | PostgreSQL | Azure SAS | REST | WebSocket  |
+-------------------------------------------------------+
          | JWT REST/WS + temporary evidence URL
          v
+---------------------------+
| L6 React product UI       |
+---------------------------+
```

## 4. Hai luồng độc lập

### 4.1 Data plane

```text
frame -> pose -> track -> PPE/Fall/Zone -> event -> database/evidence -> UI
```

Data plane ưu tiên realtime. Frame và task phân tích cũ được phép bỏ khi consumer chậm. Violation đã sinh ra có UUID để backend xử lý idempotent.

### 4.2 Control plane

```text
UI sửa camera/model/zone
 -> backend lưu desired config và tăng revision
 -> AI poll runtime config
 -> runtime áp dụng và ACK revision
 -> UI thấy PENDING/APPLIED/FAILED/OFFLINE
```

Frontend không điều khiển trực tiếp thread AI; AI runtime không đọc PostgreSQL trực tiếp.

## 5. Process và thread

`runner.py` dùng multiprocessing `spawn`: một child process cho mỗi camera.

```text
Parent runner
 |- process cam1
 |   |- capture thread
 |   |- main pose/tracker loop
 |   |- zone, fall, PPE consumer threads
 |   |- event sender thread
 |   |- preview publisher thread
 |   `- evidence capture/uploader threads khi bật
 `- process cam2: state hoàn toàn riêng
```

Process-per-camera cô lập lỗi, tracker, temporal buffer và queue. Các process vẫn dùng chung Triton/GPU. Bộ nhớ không tăng vô hạn vì frame buffer và analysis queues đều bounded.

## 6. Layer 0 - Camera ingestion

### Input

`CameraConfig` gồm `camera_id`, `camera_key`, `source`, width, height, FPS, FourCC và reconnect backoff. Source có thể là index USB, đường dẫn V4L2, file hoặc URL.

Với USB, OpenCV ưu tiên V4L2, đặt MJPG, kích thước, FPS và capture buffer bằng 1. Nên dùng `/dev/v4l/by-id/...` thay `/dev/video0` vì index có thể đổi khi rút/cắm.

### Capture lifecycle

1. Báo `CONNECTING` và mở nguồn.
2. Khi đọc được frame, báo `ONLINE`.
3. Nguồn live lỗi thì báo `OFFLINE`, release, chờ backoff và reconnect.
4. Video file hết thì mặc định báo `EOF` và dừng. Khi dùng `--loop-video`,
   nguồn được mở lại từ đầu và pipeline reset tracker, trạng thái temporal,
   overlay cùng bộ đệm evidence trước khi xử lý vòng mới.
5. Video file được pace theo FPS nguồn để timestamp temporal gần thời gian thật.

### LatestFrameBuffer

Layer 0 dùng mailbox một ô:

```text
capture:  F1 -> F2 -> F3 -> F4
consumer:                   lấy F4
```

Nếu slot chưa được đọc, frame mới overwrite frame cũ. Đây là backpressure realtime: ưu tiên hiện tại thay vì xử lý đủ mọi frame. Fall vẫn dựa vào timestamp và resample, nhưng nếu máy quá tải đến mức cửa sổ không đủ observation thì lần inference được bỏ.

### Output

`CapturedFrame` là dataclass frozen trong RAM:

```text
camera_id, camera_key, captured_at
frame_bgr, frame_width, frame_height
```

`captured_at` là Unix timestamp lúc lấy frame. NumPy BGR array không serialize ra backend.

## 7. Layer 1 - Pose và tracking

Mỗi process camera xử lý Layer 1 đồng bộ; nhiều process camera có thể gọi Triton đồng thời.

### YOLO Pose

1. Letterbox frame về `640x640`.
2. BGR sang RGB, HWC sang CHW.
3. Tạo tensor `(1,3,640,640)` kiểu `UINT8`.
4. Gửi gRPC tới Triton model `yolo_pose`.
5. Decode output `(56,8400)` thành bbox, confidence và 17 COCO keypoint.
6. Lọc confidence, chạy NumPy NMS và đưa tọa độ về frame gốc.

ONNX tự Cast và chia 255 nên client gửi UINT8; payload nhẹ hơn float32 khoảng bốn lần. gRPC chỉ vận chuyển tensor giữa AI và Triton, không dùng để stream camera tới frontend.

### BoT-SORT

Detection được đưa vào `BotSortAdapter`. Track ID có dạng `camera_key-native_id`, ví dụ `cam1-7`. ID chỉ có ý nghĩa trong camera/process hiện tại; cross-camera Re-ID chưa hoạt động trong sản phẩm.

### Output và metric

`TrackedFrame` chứa frame gốc, metadata và tuple người:

```text
persons[]:
  track_id
  bbox_xyxy
  keypoints[17,3]
  detection_confidence
```

Layer 1 đo processing FPS, pose ms, tracker ms, end-to-end ms và số track. Runner bỏ frame trước inference nếu tuổi frame vượt `max_frame_age_ms` mặc định 250 ms.

## 8. Layer 2 - Safety analytics

`Layer2Runtime` fan-out `TrackedFrame` vào ba `DropOldestQueue`, mặc định 32 task/branch. Mỗi queue có consumer thread riêng và metric dispatched/dropped/processed/depth. PPE chậm vì thế không chặn Fall hoặc Zone.

### 8.1 Zone

`ZoneTask` chứa bbox, track, timestamp và kích thước frame. Polygon normalized từ database được đổi về pixel. Điểm đại diện người là bottom-center của bbox, gần vị trí bàn chân.

`cv2.pointPolygonTest` kiểm tra điểm trong polygon. Track phải nằm trong zone 5 frame liên tiếp mới xác nhận. Event chỉ sinh một lần lúc vượt debounce; overlay được cập nhật mỗi frame để trở lại bình thường khi người đi ra.

Output: `RestrictedZoneEvent`, `zone_id`, severity `DANGER`.

### 8.2 PPE

PPE mặc định chỉ chạy một lần mỗi 2 giây cho cùng track:

1. Cắt bbox người và đổi keypoint sang tọa độ crop.
2. Tạo crop head, face, hand, torso.
3. Resize `128x128`, RGB, chuẩn hóa FP32.
4. Gọi bốn Triton model qua gRPC.
5. Yêu cầu hai observation giống nhau trước khi thay stable state.
6. Chỉ tạo event khi trạng thái vi phạm ổn định thay đổi.

| Crop/model | Mapping vi phạm |
|---|---|
| `ppe_head` | class 1 = no helmet |
| `ppe_face` | class 1 = no glasses |
| `ppe_hand` | class 1 = no gloves |
| `ppe_torso` | class 0 = no vest |

Output: `PPEViolationEvent`, severity `DANGER`, với các code `NO_HELMET`, `NO_GLASSES`, `NO_GLOVES`, `NO_VEST`.

### 8.3 Fall

Fall dùng chuỗi pose chứ không kết luận từ một ảnh.

#### Block 1: temporal buffer

Mỗi track giữ keypoint theo timestamp. Cửa sổ inference dài 1 giây, retention 3 giây và cần ít nhất 8 observation thật.

#### Block 2: preprocessing

Pose `(17,3)` được lọc theo confidence 0.2, chuẩn hóa tâm hông/scale torso, nội suy điểm thiếu, resample thành 60 mốc và ghép 51 pose feature với 34 velocity. Tensor cuối là `(60,85)`.

Preprocessing phải khớp notebook huấn luyện; thay đổi mà không retrain sẽ gây model drift.

#### Block 3: Transformer inference

Tensor `(1,60,85)` FP32 được gửi tới Triton `fall_model`. Compact Temporal Transformer trả `fall_probability`.

Threshold hiện là 0.05 để ưu tiên recall theo F2. Nó không nên được hiểu là “xác suất 5% thì chắc chắn ngã”; quyết định còn có debounce và state machine. Ghi chú model cho biết vẫn cần field test trên dữ liệu công trường thật.

#### Block 4: incident state machine

- Tối đa khoảng 0.25 giây một inference/track.
- Cần ít nhất 2 trong 3 dự đoán gần nhất vượt threshold.
- Sau debounce tạo `FALL_SUSPECTED`, severity `WARNING`.
- Heuristic kiểm tra torso nghiêng hơn 60 độ; cần 3 pose hợp lệ và tỷ lệ down vote ít nhất 0.6.
- Vẫn nằm đủ 5 giây thì tạo `FALL_DETECTED`, severity `CRITICAL`.
- Đứng lại ổn định 2 giây thì incident về `NORMAL`.
- Cooldown theo track là 30 giây.

Warning và critical là hai event riêng. Che khuất keypoint, góc camera xấu hoặc tracker đổi ID có thể làm temporal state không đủ để xác nhận.

### 8.4 Hot toggle

Mỗi branch có epoch. Khi model toggle đổi:

- tăng epoch để bỏ kết quả task cũ;
- tắt branch thì clear queue và overlay state;
- tắt PPE xóa sampling/stabilizer state;
- bật lại Fall tạo processor/temporal state mới;
- tắt Zone ẩn polygon nhưng không xóa zone database.

## 9. Overlay và live preview

Overlay state chỉ phục vụ hiển thị, không phải record database. UI có thể chọn raw hoặc annotated frame; overlay toggle không tắt model.

- Xanh: bình thường.
- Cam: PPE hoặc zone.
- Đỏ: fall.
- Không vẽ skeleton để giảm rối.
- Góc hình hiển thị FPS, pose/tracker time, latency và stale drops.

AI encode hai JPEG raw/annotated chất lượng 78. Preview publisher có một worker; nếu request trước chưa xong, update mới bị bỏ để main inference không đứng. Web preview mặc định tối đa 10 FPS.

## 10. Layer 3 - Event và integration

### Contract

`ai_engine/contracts/event_schema.py` là nguồn sự thật. Message nội bộ (`CapturedFrame`, `TrackedFrame`, `FallTask`, `ZoneTask`, `PpeTask`) chứa NumPy và không gửi JSON.

External safety event có `event_id`, camera, track, detected time, type, severity và evidence status. PPE thêm codes; Fall thêm confidence; Zone thêm zone ID. Camera status là event vận hành riêng, không ghi thành safety violation.

UUID `event_id` unique giúp backend chống insert trùng. Timestamp biểu diễn lúc camera quan sát, không phải lúc backend nhận request.

### EventBus

EventBus có queue RAM bounded mặc định 200 và sender thread. HTTP transport dùng Bearer `AI_SERVICE_TOKEN`, timeout, exponential backoff và retry lỗi mạng/408/425/429/5xx. Nếu đầy, critical event có thể loại một event cũ để được ưu tiên.

Đây chưa phải durable broker như Kafka/RabbitMQ; process chết đột ngột vẫn có thể mất event chưa gửi.

### Telemetry và camera status

ONLINE/OFFLINE được gửi khi ingest đổi trạng thái. Runner gửi FPS, latency và last frame khoảng mỗi 2 giây.

## 11. Evidence

`EvidenceCapture` nằm ngoài hot path, lấy mẫu khoảng 8 FPS, giữ 5 giây trước event và queue frame hai slot.

- PPE/Zone/Fall suspected: JPEG gần timestamp event.
- Fall detected: JPEG cộng MP4 có khoảng 5 giây trước và 5 giây sau.
- MP4 dùng H.264, `yuv420p`, faststart để trình duyệt phát được.

File và `.job.json` được giữ tại local spool. Sau restart, uploader có thể đọc manifest và thử lại.

```text
AI -> backend presign
AI <- SAS write URL ngắn hạn
AI -> Azure Blob PUT trực tiếp
AI -> backend complete/fail
backend -> HEAD verify -> READY/FAILED
```

PostgreSQL chỉ giữ metadata/object key; bytes nằm trên Azure. Frontend xin SAS read URL khi mở evidence. Azure account key không được đưa cho AI client/frontend.

## 12. Layer 4 - Backend và persistence

FastAPI nhận internal request bằng service token, validate Pydantic schema, gọi service, commit PostgreSQL rồi broadcast WebSocket.

Internal endpoints gồm đăng ký camera runtime, lấy/ACK config, telemetry, JPEG frame, safety event, camera status và evidence presign/complete/fail.

Các bảng chính:

| Bảng | Vai trò |
|---|---|
| `users` | Gmail, password hash, một role USER |
| `cameras` | Source, status, desired/applied model config, revision, telemetry |
| `zones` | Polygon JSON theo camera |
| `violations` | Event, track, loại, severity, confidence/zone/codes |
| `evidence_objects` | Blob key, kind, content type, size, ETag, status |
| `system_events` | Lịch sử ONLINE/OFFLINE |

Camera/zone dùng soft delete. `event_id` unique; evidence unique theo `(violation_id, kind)`. Retention mặc định xóa violation quá 3 ngày; khi đạt 1000 thì giữ 500 bản ghi mới nhất.

## 13. Layer 5 - Product API và WebSocket

Đăng ký lưu Gmail/password hash; đăng nhập trả JWT. Chỉ có một role `USER`.

Product REST API:

- Cameras CRUD, model toggle, telemetry, snapshot.
- Zones CRUD theo camera.
- Violations list/filter/detail và evidence URL.
- Health/readiness và Swagger/OpenAPI.

Realtime:

- `/ws/cameras/{camera_id}?overlay=true|false`: JPEG bytes.
- `/ws/alerts`: safety/config/evidence event envelope.

WebSocket xác thực JWT qua subprotocol. Latest frame nằm trong RAM backend và REST snapshot là fallback. Đây chưa phải HLS/WebRTC và chưa sẵn sàng cho nhiều backend replica vì frame store/connection manager chưa shared.

## 14. Layer 6 - React UI

Frontend dùng React 19, TypeScript, Vite, React Router, CSS Modules và Nginx.

1. Register/Login và nhận JWT.
2. ProtectedRoute bảo vệ màn nghiệp vụ.
3. Dashboard xem một hoặc nhiều camera.
4. CameraLiveFrame nhận JPEG WebSocket.
5. Overlay bật/tắt toàn bộ; model toggle riêng theo camera.
6. Cameras page CRUD nguồn và vẽ zone trên raw live frame.
7. Violations page lọc event và xem evidence qua SAS URL.
8. Alerts WebSocket cập nhật trạng thái gần realtime.

Frontend không gọi Triton/PostgreSQL/Azure bằng credential gốc.

## 15. Ví dụ end-to-end: thiếu mũ

```text
1. OpenCV tạo CapturedFrame.
2. Triton YOLO Pose trả người/keypoint.
3. BoT-SORT gán cam1-7.
4. Layer 2 tạo PpeTask.
5. PPE xác nhận no_helmet qua hai observation.
6. Tạo PPEViolationEvent UUID.
7. EventBus POST internal FastAPI.
8. Backend insert violation và broadcast alert.
9. Evidence tạo ảnh, xin SAS và PUT Azure.
10. Backend verify READY.
11. UI xin SAS read URL và hiển thị ảnh.
```

## 16. Ví dụ control plane: tắt Fall camera 2

```text
1. UI PATCH /api/v1/cameras/2/models.
2. Backend tăng config_revision và đặt PENDING.
3. Process camera 2 poll sau khoảng một giây.
4. Runtime tăng fall epoch, clear queue/state.
5. AI ACK applied_revision.
6. Backend đặt APPLIED và broadcast.
7. Camera khác không thay đổi.
```

Nếu camera offline, desired config vẫn được giữ và áp dụng khi runtime trở lại.

## 17. Cổng và protocol

| Port | Thành phần |
|---:|---|
| 3000 | React/Nginx HTTP |
| 5432 | PostgreSQL, bind localhost |
| 8080 | FastAPI REST/WebSocket, bind localhost |
| 8081 | Adminer, bind localhost |
| 8000 | Triton HTTP |
| 8001 | Triton gRPC |
| 8002 | Triton metrics |

AI runner chạy trên host để truy cập camera/OpenCV; các service hạ tầng chạy Docker Compose.

## 18. File map

```text
ai_engine/contracts/event_schema.py   contract giữa layer
ai_engine/ingest/                     Layer 0
ai_engine/inference/pose_client.py    YOLO Pose gRPC
ai_engine/tracking/                   BoT-SORT
ai_engine/pipeline/                   orchestration Layer 1-2
ai_engine/analytics/                  PPE, Fall, Zone
ai_engine/events.py                   EventBus
ai_engine/evidence.py                 evidence/spool/upload
ai_engine/visualization/              overlay

backend/api/v1/endpoints/             REST/internal API
backend/services/                     business rules
backend/models/db/                    SQLAlchemy tables
backend/models/schemas/               Pydantic contracts
backend/storage.py                    Azure/SAS
backend/ws.py                         WebSocket
backend/migrations/                   Alembic

frontend/src/pages/                   product screens
frontend/src/services/                typed REST client
frontend/src/hooks/                   alert realtime
frontend/src/components/              live camera

triton_model_repo/                    ONNX + config.pbtxt
docker-compose.yml                    service topology
run_pipeline_demo.sh                  startup/test entry
```

## 19. Backpressure và lỗi

| Tình huống | Hành vi |
|---|---|
| Capture nhanh hơn pose | Overwrite frame cũ |
| Frame quá cũ | Bỏ trước inference |
| Branch phân tích chậm | Drop-oldest task |
| Backend chậm | Event sender tách thread và retry |
| Preview chậm | Bỏ preview update |
| Camera live mất | Backoff và reconnect |
| Triton lỗi | Log và thử frame sau |
| Evidence upload lỗi | Giữ spool để retry |

Frame/task được phép drop có chủ đích; event durability hiện vẫn bị giới hạn vì chưa có external broker.

## 20. Điểm cần thận trọng

- Track ID không phải danh tính người.
- Fall phụ thuộc keypoint; che khuất và đổi ID làm đứt temporal state.
- Không chỉnh threshold Fall riêng lẻ nếu chưa đánh giá lại debounce và dữ liệu.
- Class mapping torso PPE ngược ba model còn lại.
- JPEG/WebSocket chưa tối ưu cho nhiều camera/người xem.
- Frame store và WS manager in-memory chưa phù hợp nhiều backend replica.
- Secret development phải thay khi deploy; Azure container phải private.
- Reports backend còn tồn tại nhưng reports UI không nằm trong MVP.

## 21. Thứ tự đọc code

1. `README.md` và tài liệu này.
2. `event_schema.py` để hiểu contract.
3. `camera_stream.py` -> `layer1_processor.py` -> `layer2_runtime.py`.
4. Branch tương ứng trong `analytics/`.
5. `events.py` và `evidence.py`.
6. Internal endpoint -> service -> database model.
7. Frontend service -> page -> WebSocket hook.

Khi đổi schema phải cập nhật đồng thời AI dataclass, backend Pydantic/SQLAlchemy/Alembic, TypeScript type, test và tài liệu.

## 22. Nguồn sự thật

- Message/event: `ai_engine/contracts/event_schema.py`.
- Camera runtime: `ai_engine/pipeline/runner.py`.
- Model IO: `triton_model_repo/*/config.pbtxt`.
- Database: SQLAlchemy model và Alembic migration.
- API: FastAPI route/Pydantic/OpenAPI.
- Product scope: `specs/001-industrial-safety-api/spec.md`.

Nếu tài liệu và source khác nhau, source cùng migration/test đang chạy là căn cứ cuối; tài liệu cần được sửa trong cùng thay đổi để tránh drift.
