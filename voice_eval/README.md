# Thu âm tự do & Nhận diện STT ra JSON (`voice_eval/`)

Không cần kịch bản cố định: bạn nói tự do bất kỳ câu nào, lưu thành `.wav` (16kHz, mono, 16-bit PCM), sau đó chạy STT để trích nội dung ra file JSON.

## 1. Thu âm tự do nhiều file liên tiếp

```powershell
.\.venv\Scripts\python.exe voice_eval\record_wav.py
```

- **Enter** → bắt đầu thu → nói tự do → **Enter** → dừng thu.
- **Enter** lần nữa để lưu tự động (`rec_001.wav`, `rec_002.wav`, ... trong `voice_eval/recordings/`), hoặc gõ tên file tùy ý (ví dụ `q1_sensor`), `p` nghe lại, `r` bỏ/thu lại, `q` thoát.
- Nếu muốn lưu thẳng vào `data/`: thêm `--dir data`. Xem danh sách micro: `--devices` / chọn micro `--device <số>`.

## 2. Chạy STT nhận diện nội dung & lưu vào JSON

```powershell
.\.venv\Scripts\python.exe voice_eval\transcribe_and_label.py
```

- Tự quét toàn bộ `.wav` trong `voice_eval/recordings/` và `data/` (hoặc truyền đường dẫn thư mục/file cụ thể).
- In nội dung STT nhận diện được ra màn hình và lưu vào **`voice_eval/transcripts.json`** (gồm đường dẫn file, thời lượng, thời gian STT `ms`, nhãn gợi ý và văn bản `text`).
- Đổi nhanh backend STT nếu cần: `--provider groq` hoặc `--provider phowhisper`.
