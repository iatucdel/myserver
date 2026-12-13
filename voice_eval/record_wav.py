import argparse
import math
from pathlib import Path
import sys
import threading
import wave

import numpy as np
import sounddevice as sd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SAMPLE_RATE = 16000
CHANNELS = 1
DEFAULT_OUT_DIR = Path("voice_eval/recordings")


def list_input_devices() -> None:
    devices = sd.query_devices()
    default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
    print("Danh sach micro (Input devices):")
    for idx, dev in enumerate(devices):
        if int(dev.get("max_input_channels", 0)) <= 0:
            continue
        mark = " * (default)" if idx == default_in else ""
        print(f"  [{idx}] {dev['name']} ({int(dev['default_samplerate'])} Hz){mark}")


def next_auto_path(out_dir: Path, prefix: str = "rec") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    idx = 1
    while True:
        candidate = out_dir / f"{prefix}_{idx:03d}.wav"
        if not candidate.exists():
            return candidate
        idx += 1


def save_wav_pcm16(path: Path, audio: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(audio, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


def record_clip(device: int | None = None) -> np.ndarray | None:
    cmd = input("\nNhan Enter de BAT DAU thu (hoac go 'q' de thoat): ").strip().lower()
    if cmd == "q":
        return None

    chunks: list[np.ndarray] = []
    stop_event = threading.Event()

    def _callback(indata: np.ndarray, frames: int, time_info, status) -> None:
        if not stop_event.is_set():
            chunks.append(indata.copy())

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16",
        device=device,
        callback=_callback,
    ):
        input("  [Dang thu...] Noi tu do, xong nhan Enter de DUNG.")
        stop_event.set()

    if not chunks:
        return np.zeros((0,), dtype=np.int16)
    return np.concatenate(chunks, axis=0).reshape(-1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Free-form 16kHz PCM16 WAV voice recorder")
    parser.add_argument("--dir", default=str(DEFAULT_OUT_DIR), help="Output directory (default: voice_eval/recordings)")
    parser.add_argument("--prefix", default="rec", help="Auto filename prefix, e.g. rec -> rec_001.wav")
    parser.add_argument("--out", default=None, help="Record a single specific WAV file path and exit")
    parser.add_argument("--devices", action="store_true", help="List microphone input devices and exit")
    parser.add_argument("--device", type=int, default=None, help="Microphone device index")
    args = parser.parse_args()

    if args.devices:
        list_input_devices()
        return

    out_dir = Path(args.dir)
    print("=== THU AM TU DO (16kHz, mono, 16-bit PCM) ===")
    print(f"Thu muc luu: {Path(args.out).parent if args.out else out_dir}")

    saved_count = 0
    while True:
        audio = record_clip(device=args.device)
        if audio is None:
            break

        dur = len(audio) / SAMPLE_RATE
        if dur < 0.3:
            print("  [!] File qua ngan (< 0.3s), da bo qua.")
            continue

        peak = int(np.max(np.abs(audio.astype(np.int32))))
        rms = float(np.sqrt(np.mean(np.square(audio.astype(np.float64)))))
        dbfs = round(20.0 * math.log10(rms / 32768.0), 1) if rms > 0 else -96.0
        default_target = Path(args.out) if args.out else next_auto_path(out_dir, args.prefix)
        print(f"  -> Da thu {dur:.2f}s | {dbfs} dBFS | Peak={peak}/32767")

        while True:
            choice = input(
                f"  Nhan Enter luu '{default_target.name}' (hoac nhap ten file moi | 'p' nghe lai | 'r' bo/thu lai | 'q' thoat): "
            ).strip()
            low = choice.lower()
            if low == "p":
                sd.play(audio, SAMPLE_RATE)
                sd.wait()
                continue
            if low == "r":
                print("  [Bo bản thu nay]")
                break
            if low == "q":
                print(f"\nKet thuc. Da luu {saved_count} file WAV.")
                return

            if choice == "":
                target = default_target
            else:
                name = choice if choice.lower().endswith(".wav") else f"{choice}.wav"
                target = (default_target.parent / name) if ("/" not in name and "\\" not in name) else Path(name)

            save_wav_pcm16(target, audio)
            saved_count += 1
            print(f"  [OK] Da luu: {target}")
            if args.out:
                return
            break

    print(f"\nKet thuc. Da luu {saved_count} file WAV.")


if __name__ == "__main__":
    main()
