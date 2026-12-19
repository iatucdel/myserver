"""Per-connection channel metadata. Never cache measurements or infer units from IDs."""
import asyncio
import json
import math
import time

from app import turn


def decode(raw):
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def valid_id(ch):
    return type(ch) is int and 1 <= ch <= 18


class ChannelRegistry:
    def __init__(self, ttl=60):
        self.ttl = ttl
        self._entries = {}
        self.epoch = 0
        self._lock = asyncio.Lock()
        self._stamp = None
        self._seen_at = 0

    def clear(self):
        self.epoch += 1
        self._entries.clear()
        self._stamp = None

    def snapshot(self):
        now = time.monotonic()
        return {ch: meta for ch, (expiry, meta) in self._entries.items() if expiry > now}

    def remember(self, ch, cfg):
        if not valid_id(ch):
            return
        self._entries.pop(ch, None)
        if (cfg.get("error") or cfg.get("success", True) is not True
                or not valid_id(cfg.get("channel_id")) or cfg["channel_id"] != ch
                or type(cfg.get("is_enabled")) is not bool):
            return
        meta = {"enabled": cfg["is_enabled"]}
        for key, fields in {
            "name": ("channel_name", "name"),
            "metric": ("custom_metric", "metric_type_name", "metric_type"),
            "unit": ("custom_unit", "unit_type_name", "unit_type"),
        }.items():
            for field in fields:
                value = cfg.get(field)
                if isinstance(value, str) and value.strip().lower() not in ("", "unknown", "none"):
                    meta[key] = value.strip()[:80]
                    break
        if meta["enabled"] and not (meta.get("metric") and meta.get("unit")):
            return
        self._entries[ch] = (time.monotonic() + self.ttl, meta)

    async def enrich(self, data, fetch):
        rows = data.get("channels")
        if not isinstance(rows, list):
            return data  # legacy devices without per-channel telemetry
        # Firmware aliases CH1/CH4 to fixed quantities even after reconfiguration.
        for alias in ("temperature", "humidity", "current_loop_mA", "temperature_c", "humidity_pct"):
            data.pop(alias, None)
        if data.get("link_state", 3) not in (3, 4) or data.get("error") or data.get("success") is False:
            return {"error": "STM32 chưa trực tuyến hoặc đọc thất bại", "link_state": data.get("link_state")}
        rows = [r for r in rows[:18] if isinstance(r, dict) and valid_id(r.get("channel_id"))]
        data["channels"] = rows
        epoch = self.epoch
        async with self._lock:
            if epoch != self.epoch:
                return {"error": "Cấu hình vừa thay đổi."}
            # timestamp_sec is STM32 uptime at packet creation, not wall time.
            stamp = data.get("timestamp_sec")
            if type(stamp) is int:
                if self._stamp is not None and stamp < self._stamp:
                    self.clear()
                    epoch = self.epoch
                if stamp != self._stamp:
                    self._stamp, self._seen_at = stamp, time.monotonic()
                elif time.monotonic() - self._seen_at >= 10:
                    return {"error": "Gói đo STM32 không cập nhật."}
            for row in rows:
                ch = row["channel_id"]
                value = row.get("value")
                if (type(row.get("status")) is not int or row["status"] != 1
                        or type(value) not in (int, float) or not math.isfinite(value)):
                    row.pop("value", None)
                    row["unavailable"] = True
                    continue
                if ch not in self.snapshot() and fetch:
                    cfg = await fetch(ch)
                    if epoch != self.epoch:
                        return {"error": "Cấu hình vừa thay đổi, cần đọc lại dữ liệu."}
                    if ch not in self.snapshot():
                        self.remember(ch, cfg)
                meta = self.snapshot().get(ch, {})
                row.update(meta)
                if not meta.get("enabled") or not meta.get("metric") or not meta.get("unit"):
                    row.pop("value", None)
                    row["unavailable"] = True
            turn.mark(registry_size=len(self.snapshot()))
        return data


def complete_config(current, requested):
    """ESP32 replaces a full config. Preserve omitted fields for an existing channel."""
    if (current.get("success", True) is not True or current.get("error")
            or not valid_id(current.get("channel_id")) or current["channel_id"] != requested["channel_id"]
            or type(current.get("is_enabled")) is not bool):
        raise ValueError("Không xác minh được cấu hình hiện tại. Chưa gửi thay đổi.")
    mode = current.get("interface_mode_name", current.get("interface_mode"))
    if not current["is_enabled"] and mode == "disabled":
        return requested
    if not isinstance(mode, str) or not mode or mode == "unknown":
        raise ValueError("Thiếu thông tin giao tiếp của kênh. Chưa gửi thay đổi.")
    if str(requested.get("interface_mode", mode)).lower() != mode:
        raise ValueError("Cần kiểm tra lại cấu hình khi chuyển giao tiếp của kênh.")
    merged = {k: current[k] for k in ("is_enabled", "sample_interval_ms", "alarm_low",
                                      "alarm_high", "alarm_hysteresis") if k in current}
    for key in ("interface_mode", "metric_type", "unit_type", "calib_type"):
        value = current.get(key + "_name", current.get(key))
        if isinstance(value, str) and value != "unknown":
            merged[key] = value
    if mode in ("rs485", "modbus"):
        mb = current.get("modbus") or {}
        for key, field in {"slave_id": "slave_id", "fc": "function_code", "reg_addr": "register_addr",
                           "reg_count": "reg_count", "data_type": "data_type_name",
                           "byte_swap": "byte_swap_name", "scale": "scale_factor"}.items():
            if field in mb:
                merged["modbus_" + key] = mb[field]
    else:
        adc = current.get("adc") or {}
        merged.update({key: adc[key] for key in ("scale_a", "offset_b") if key in adc})
    merged.update(requested)
    required = {"interface_mode", "metric_type", "unit_type", "calib_type", "sample_interval_ms",
                "alarm_low", "alarm_high", "alarm_hysteresis"}
    if mode == "adc":
        required.update({"scale_a", "offset_b"})
    if mode in ("rs485", "modbus"):
        required.update({"modbus_" + k for k in ("slave_id", "fc", "reg_addr", "reg_count",
                                                  "data_type", "byte_swap", "scale")})
    if required - merged.keys():
        raise ValueError("Cấu hình đọc về không đầy đủ. Chưa gửi thay đổi.")
    return merged
