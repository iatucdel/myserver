# KẾ HOẠCH TÍCH HỢP CSDL: PostgreSQL + TimescaleDB (+ pgvector) cho `myserver`

> **Mục tiêu:** Nâng cấp tầng lưu trữ của `myserver` từ file phẳng (`data/conversation_history.json`, `data/rag_*.json/.npy`) và RAM (`SessionRegistry`) lên **1 hệ quản trị CSDL thống nhất (PostgreSQL 16 + TimescaleDB + pgvector)**, phục vụ tốt cả 3 nhóm dữ liệu:
> 1. **Quan hệ & JSONB:** Thiết bị ESP32/STM32, cấu hình 17 kênh đo, lịch sử hội thoại AI, audit log lệnh MCP & xác nhận `0x93`.
> 2. **Chuỗi thời gian (Time-Series):** Dữ liệu cảm biến từ STM32 (Telemetry + Store-and-Forward), tổng hợp sẵn cho biểu đồ Dashboard, nén & tự xóa dữ liệu quá hạn.
> 3. **Vector (Tùy chọn):** Thay thế `rag_embeddings.npy` khi kho datasheet mở rộng.

---

## 1. Kiến trúc tổng thể (Unified Data Layer)

```mermaid
flowchart LR
    ESP32["ESP32-S3 / STM32<br/>(WebSocket + MCP)"] --> API["myserver (FastAPI + asyncpg)"]
    WEB["Web Dashboard<br/>(HTTP + SSE)"] --> API
    API --> PG[("PostgreSQL 16<br/>(1 Container Docker)")]

    subgraph PG_IN ["Bên trong 1 cụm PostgreSQL"]
        REL["Relational + JSONB<br/>devices, channel_configs,<br/>chat_messages, audit_events"]
        TS["TimescaleDB (Hypertable)<br/>sensor_readings<br/>+ Continuous Aggregates"]
        VEC["pgvector (Tùy chọn)<br/>rag_chunks (vector 768)<br/>+ HNSW Index"]
    end

    PG --- REL
    PG --- TS
    PG --- VEC
```

**Nguyên tắc tích hợp an toàn:**
- Dùng biến môi trường `DATABASE_URL`. Nếu chưa cấu hình `DATABASE_URL`, server vẫn fallback về cơ chế JSON/RAM hiện tại để không vỡ luồng chạy local.
- **Không `await INSERT` từng bản ghi cảm biến trong vòng lặp WebSocket (`/f3/v1/`):** đẩy telemetry vào `asyncio.Queue`, background worker gom theo lô (batch 50–200 dòng hoặc mỗi 1–2 giây) rồi ghi bằng `asyncpg.copy_records_to_table()` để bảo toàn độ trễ thấp cho luồng giọng nói Opus 60ms.

---

## 2. Hạ tầng Docker & Thư viện Python

### 2.1. `docker-compose.yml` (1 container có sẵn PostgreSQL 16 + TimescaleDB + pgvector)

```yaml
services:
  db:
    image: timescale/timescaledb-ha:pg16
    container_name: myserver-db
    restart: unless-stopped
    environment:
      POSTGRES_USER: datalogger
      POSTGRES_PASSWORD: change_me_strong_password
      POSTGRES_DB: myserver
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/home/postgres/pgdata/data
      - ./sql/init.sql:/docker-entrypoint-initdb.d/01_init.sql:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U datalogger -d myserver"]
      interval: 5s
      timeout: 5s
      retries: 10

volumes:
  pgdata:
```

### 2.2. Biến môi trường bổ sung trong `.env`

```env
DATABASE_URL=postgresql://datalogger:change_me_strong_password@127.0.0.1:5432/myserver
DB_POOL_MIN=2
DB_POOL_MAX=10
TELEMETRY_BATCH_SIZE=100
TELEMETRY_FLUSH_INTERVAL_S=2.0
```

### 2.3. Thư viện bổ sung vào `requirements.txt`

```text
asyncpg>=0.30.0
# Tùy chọn nếu muốn dùng ORM + migration thay vì SQL thuần:
# sqlalchemy[asyncio]>=2.0.36
# alembic>=1.14.0
# pgvector>=0.3.6
```

---

## 3. Thiết kế Schema SQL (`sql/init.sql`)

```sql
-- Bật extension
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

-- =========================================================
-- NHÓM 1: QUAN HỆ & JSONB (Thiết bị, Cấu hình, Chat, Audit)
-- =========================================================

CREATE TABLE IF NOT EXISTS devices (
    device_id       TEXT PRIMARY KEY,
    client_ip       INET,
    firmware_ver    TEXT,
    stm32_degraded  BOOLEAN NOT NULL DEFAULT FALSE,
    last_seen_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    meta_json       JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS channel_configs (
    device_id       TEXT NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    channel_id      SMALLINT NOT NULL CHECK (channel_id BETWEEN 1 AND 17),
    sensor_type     TEXT,
    unit            TEXT,
    scale_a         DOUBLE PRECISION,
    offset_b        DOUBLE PRECISION,
    alarm_low       DOUBLE PRECISION,
    alarm_high      DOUBLE PRECISION,
    alarm_hyst      DOUBLE PRECISION,
    sample_ms       INTEGER CHECK (sample_ms IS NULL OR sample_ms BETWEEN 50 AND 60000),
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (device_id, channel_id)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id              BIGSERIAL PRIMARY KEY,
    memory_key      TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content         TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_chat_memory_time
    ON chat_messages (memory_key, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_events (
    id              BIGSERIAL PRIMARY KEY,
    device_id       TEXT,
    session_id      TEXT,
    category        TEXT NOT NULL,     -- device | mcp | stm32 | voice | chat | docs | system
    level           TEXT NOT NULL DEFAULT 'info',
    message         TEXT NOT NULL,
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_dev_time
    ON audit_events (device_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_category_time
    ON audit_events (category, created_at DESC);

-- =========================================================
-- NHÓM 2: TIMESCALEDB (Dữ liệu cảm biến chuỗi thời gian)
-- =========================================================

CREATE TABLE IF NOT EXISTS sensor_readings (
    recorded_at     TIMESTAMPTZ NOT NULL,
    device_id       TEXT NOT NULL,
    channel_id      SMALLINT NOT NULL CHECK (channel_id BETWEEN 1 AND 17),
    value           DOUBLE PRECISION,
    raw_value       DOUBLE PRECISION,
    fault_code      INTEGER NOT NULL DEFAULT 0
);

SELECT create_hypertable(
    'sensor_readings',
    by_range('recorded_at', INTERVAL '1 day'),
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_readings_dev_ch_time
    ON sensor_readings (device_id, channel_id, recorded_at DESC);

-- Continuous Aggregate 5 phút phục vụ biểu đồ Web Dashboard
CREATE MATERIALIZED VIEW IF NOT EXISTS sensor_readings_5m
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('5 minutes', recorded_at) AS bucket,
    device_id,
    channel_id,
    AVG(value)      AS avg_val,
    MIN(value)      AS min_val,
    MAX(value)      AS max_val,
    MAX(fault_code) AS max_fault
FROM sensor_readings
GROUP BY bucket, device_id, channel_id
WITH NO DATA;

SELECT add_continuous_aggregate_policy(
    'sensor_readings_5m',
    start_offset      => INTERVAL '1 day',
    end_offset        => INTERVAL '1 minute',
    schedule_interval => INTERVAL '5 minutes',
    if_not_exists     => TRUE
);

-- Nén dữ liệu cũ hơn 7 ngày (giảm ~80-90% dung lượng)
ALTER TABLE sensor_readings SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'device_id, channel_id',
    timescaledb.compress_orderby = 'recorded_at DESC'
);
SELECT add_compression_policy('sensor_readings', INTERVAL '7 days', if_not_exists => TRUE);

-- Tự xóa dữ liệu raw cũ hơn 180 ngày
SELECT add_retention_policy('sensor_readings', INTERVAL '180 days', if_not_exists => TRUE);

-- =========================================================
-- NHÓM 3: PGVECTOR (Tùy chọn thay thế rag_embeddings.npy)
-- =========================================================

CREATE TABLE IF NOT EXISTS rag_chunks (
    id              BIGSERIAL PRIMARY KEY,
    source_file     TEXT NOT NULL,
    heading         TEXT NOT NULL DEFAULT '',
    content         TEXT NOT NULL,
    embedding       vector(768),
    tsv             TSVECTOR GENERATED ALWAYS AS (
                        to_tsvector('simple', coalesce(heading, '') || ' ' || content)
                    ) STORED,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_rag_embedding_hnsw
    ON rag_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_rag_tsv_gin
    ON rag_chunks USING gin (tsv);
```

---

## 4. Lộ trình hiện thực từng bước trong `myserver`

### Bước 1: Dựng hạ tầng DB & module kết nối `app/db.py`
- [ ] Tạo `docker-compose.yml` và `sql/init.sql` theo mục 2 và 3.
- [ ] Chạy `docker compose up -d` và xác nhận `timescaledb` + `vector` hoạt động.
- [ ] Tạo `app/db.py`:
  - Quản lý `asyncpg.Pool` (`init_db()`, `close_db()`, `get_pool()`).
  - Hàm helper CRUD bất đồng bộ cho `devices`, `channel_configs`, `chat_messages`, `audit_events`.
  - Background worker `TelemetryWriter` dùng `asyncio.Queue` + `copy_records_to_table()` để ghi lô `sensor_readings`.
- [ ] Gắn `await init_db()` và `await close_db()` vào `lifespan()` trong `app/main.py` (cùng chỗ với `close_http_client()`).

### Bước 2: Chuyển `ConversationMemory` và `SessionRegistry` sang PostgreSQL
- [ ] `app/llm.py`:
  - Giữ nguyên interface `ConversationMemory`, thêm backend PostgreSQL (`chat_messages`) đọc 20 tin nhắn gần nhất theo `memory_key` và ghi append không cần ghi đè file JSON.
  - Viết script nhỏ import dữ liệu cũ từ `data/conversation_history.json` (nếu có).
- [ ] `app/runtime.py`:
  - Khi `session_registry.register()` / `unregister()` / `emit()` được gọi: cập nhật bảng `devices` và đẩy sự kiện vào hàng đợi ghi bảng `audit_events` (vẫn giữ ring buffer RAM cho SSE đẩy tức thì lên Web UI).
  - Ghi nhận đầy đủ các sự kiện quan trọng: `stm32_config_channel`, `0x93` proposal accepted/rejected, `STM32 recovery`.

### Bước 3: Bổ sung API Telemetry & Lưu dữ liệu cảm biến vào TimescaleDB
- [ ] Tạo router `app/telemetry_api.py` (hoặc mở rộng `app/dashboard_api.py`):
  - `POST /api/telemetry/ingest`: nhận bản ghi cảm biến (hỗ trợ cả bản ghi đơn lẻ và mảng Store-and-Forward từ SD Card ESP32/STM32).
  - `GET /api/telemetry/history`: truy vấn lịch sử theo `device_id`, `channel_id`, `from`, `to` (tự chọn bảng `sensor_readings` nếu khoảng thời gian < 6h, chọn `sensor_readings_5m` nếu dài hơn để vẽ biểu đồ nhanh).
- [ ] (Tùy chọn) Khi AI gọi MCP tool `stm32_read_sensors` trong `app/llm.py` / `app/ws_server.py`, parse kết quả JSON trả về và đẩy vào `TelemetryWriter` để lưu lịch sử.
- [ ] Cập nhật Web Dashboard (`app/web/index.html`, `app/web/app.js`) thêm biểu đồ lịch sử cảm biến và bộ lọc thời gian.

### Bước 4: (Tùy chọn) Chuyển Hybrid RAG sang `pgvector`
- [ ] Trong `app/rag.py`: thêm backend `PgVectorRAGStore` dùng `rag_chunks` (cosine distance `<=>` kết hợp `ts_rank` trên cột `tsv`).
- [ ] Chuyển đổi bằng biến môi trường `RAG_BACKEND=file|pgvector` để so sánh hiệu năng trước khi bỏ hẳn file `.npy`.

### Bước 5: Kiểm thử & Nghiệm thu
- [ ] Viết pytest (`tests/test_phase5_database.py`):
  - Kiểm tra upsert `devices`, append/list/clear `chat_messages`, ghi `audit_events`.
  - Kiểm tra batch insert 1.000 dòng `sensor_readings` vào hypertable và truy vấn `sensor_readings_5m`.
  - Kiểm tra chạy song song WebSocket Voice + ghi Telemetry liên tục không gây lag frame Opus 60ms.
- [ ] Kiểm tra restart server (`uvicorn`) xác nhận không mất lịch sử chat và không mất log sự kiện/lỗi STM32.

---

## 5. Ghi chú cho báo cáo ĐATN
- **Tối ưu tài nguyên:** 1 container duy nhất xử lý cả Relational, Time-Series và Vector.
- **Tính toàn vẹn công nghiệp (ACID):** Audit log cấu hình kênh và xác nhận 2 bước (`0x93`) được lưu bền vững, chống mất dữ liệu khi sự cố nguồn.
- **Hiệu năng mở rộng:** Continuous Aggregates + Compression Policy giúp Dashboard vẽ biểu đồ dài hạn nhanh và tiết kiệm ~80–90% dung lượng lưu trữ.
