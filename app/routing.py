"""Authorization only. The model selects evidence and tools."""
import re
from decimal import Decimal, InvalidOperation

from app.dialogue import fold, channels

READ_TOOLS = frozenset({
    "self.board.get_status", "self.get_device_status",
    "stm32_read_sensors", "stm32_get_faults", "stm32_get_channel_config",
})
READ_ACTIONS = frozenset({
    "ping", "read_channel", "get_channel_config", "get_config_version", "get_output_state",
})


def is_read(name: str, args: dict) -> bool:
    return name in READ_TOOLS or (
        name == "stm32_control_datalogger" and str(args.get("action")) in READ_ACTIONS
    )


def write_request(message):
    """Fail closed for explanations, negation, conditions and questions."""
    q = fold(message)
    if "?" in q or re.search(r"\b(khong|dung ghi|dung doi|chi doc|chi xem|huong dan|neu|gia su|giai thich|la gi|the nao|tai sao)\b", q) or "đừng" in message.lower():
        return ""
    if re.match(r"^(?:(?:hay|vui long|giup toi|toi muon|lam on|ban hay|xac nhan)[ ,]+)*(?:bat|tat|dat|doi|thay doi|chinh|tang|giam|cau hinh|de xuat|ghi|luu|ap dung|xoa|reset|khoi dong lai|am luong|chuyen)\b", q):
        return q
    return ""


def permit_write(q, name, args):
    if not q:
        return False
    if name == "stm32_config_channel":
        return channels(q) == (f"CH{args.get('channel_id')}",) and bool(
            re.search(r"\b(cau hinh|de xuat|chu ky|nguong|hieu chuan|lay mau|he so|ap dung|ghi|luu)\b", q))
    if "de xuat" in q:
        return False
    if name == "stm32_control_datalogger":
        action = args.get("action")
        if not isinstance(action, str):
            return False
        on = bool(re.search(r"\bbat\b", q))
        off = bool(re.search(r"\btat\b", q))
        if action in ("disable_channel", "set_output"):
            if channels(q) != (f"CH{args.get('param_int')}",):
                return False
            output = bool(re.search(r"\b(output|relay|ro le|ngo ra)\b", q))
            if action == "disable_channel":
                return off and not on and not output
            # ESP32 ORs param_float > 0.5 with param_str. Never allow conflicting overrides.
            if str(args.get("param_float", "0")) not in ("0", "0.0"):
                return False
            state = str(args.get("param_str", ""))
            return output and on != off and state in (("1", "on", "ON", "true") if on else ("0", "off", "false"))
        if action in ("set_logging", "set_backlight"):
            if on == off or args.get("param_int") != int(on):
                return False
        target = {"set_logging": "ghi du lieu|ghi log|log|logging", "clear_faults": "xoa (?:cac )?loi",
                  "set_backlight": "den nen|backlight", "flush_config_nvs": "nvs",
                  "factory_reset": "khoi phuc mac dinh|nha may|factory reset",
                  "reset_mcu": "reset|khoi dong lai"}.get(action)
        if action in ("factory_reset", "reset_mcu") and "xac nhan" not in q:
            return False
        if action == "reset_mcu" and re.search("mac dinh|nha may|factory", q):
            return False
    else:
        if name in ("stm32_set_pin", "self.system.reconfigure_wifi") and "xac nhan" not in q:
            return False
        target = {"stm32_set_pin": "pin", "self.system.reconfigure_wifi": "wifi|wi-fi",
                  "self.board.set_brightness": "do sang", "self.screen.set_brightness": "do sang",
                  "self.board.set_volume": "am luong|loa", "self.board.set_mute": "tieng|mute|loa",
                  "self.screen.set_theme": "giao dien|theme", "self.board.sleep": "ngu|thuc",
                  "self.board.set_sleep_mode": "ngu|thuc"}.get(name)
    return bool(target and re.search(r"\b(?:" + target + r")\b", q))


def requested_interval(q):
    """Return milliseconds, None when omitted, or -1 for ambiguous/fractional ms."""
    if not re.search(r"\b(chu ky|lay mau|sample_interval_ms|interval)\b", q):
        return None
    values = re.findall(r"(?<![\w.,])([-+]?\d+(?:[.,]\d+)?)\s*(ms|mili giay|s|giay|phut)\b", q)
    if not values:
        return None
    if len(values) != 1:
        return -1
    number, unit = values[0]
    value = Decimal(number.replace(",", ".")) * {"s":1000, "giay":1000, "phut":60000}.get(unit, 1)
    return int(value) if value == value.to_integral_value() and 0 <= value <= 60000 else -1


def config_mismatch(q, args, current):
    """Compare the requested patch with the user's numbers before merging defaults."""
    interval = requested_interval(q)
    if interval is not None and args.get("sample_interval_ms") != interval:
        return "Chu kỳ đề xuất khác yêu cầu."
    if "sample_interval_ms" in args and interval is None and args["sample_interval_ms"] != current.get("sample_interval_ms"):
        return "Cần nêu rõ chu kỳ và đơn vị."
    for key, label in (("alarm_low", "thap|duoi|alarm_low"), ("alarm_high", "cao|tren|alarm_high"),
                       ("alarm_hysteresis", "do tre|hysteresis|alarm_hysteresis")):
        match = re.search(r"\b(?:" + label + r")\s*(?:la|thanh|=|:)?\s*(-?\d+(?:[.,]\d+)?)", q)
        try:
            if match:
                if Decimal(str(args.get(key))) != Decimal(match[1].replace(",", ".")):
                    return "Ngưỡng đề xuất khác yêu cầu."
            elif key in args and Decimal(str(args[key])) != Decimal(str(current.get(key, 0))):
                return "Không tự đổi ngưỡng ngoài yêu cầu."
        except InvalidOperation:
            return "Không xác minh được ngưỡng."
    return ""


def normalize_output(args) -> bool:
    """Canonicalize explicit binary states only. Never resolve conflicting fields."""
    raw = str(args.get("param_str", "")).lower()
    num = str(args.get("param_float", ""))
    if num not in ("", "0", "0.0", "1", "1.0"):
        return False
    if raw and raw not in ("on", "true", "1", "off", "false", "0"):
        return False
    if not raw and not num:
        return False
    on = raw in ("on", "true", "1") if raw else num in ("1", "1.0")
    if raw and num and on != (num in ("1", "1.0")):
        return False
    args.pop("param_float", None)
    args["param_str"] = "on" if on else "off"
    return True
