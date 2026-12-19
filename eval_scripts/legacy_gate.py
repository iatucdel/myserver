"""Historical regex baseline for Group 3 only. Never used by the server."""
import os
from app.mcp_client import DeviceMCPClient
from app.rag import rag_store
import re
from enum import Enum

from app.dialogue import channels, fold


class Intent(str, Enum):
    MANUAL = "manual"
    READ = "device_read"
    DIAGNOSE = "diagnose"
    COMPARE = "mixed"
    CONTROL = "control"
    CHAT = "chat"
    AUTO = "auto"


def classify(message: str) -> Intent:
    q = " ".join(fold(message).split())
    if re.fullmatch(r"(?:xin chao|chao ban|hello|cam on(?: ban)?|ok)[.!? ]*", q):
        return Intent.CHAT

    def has(pattern: str) -> bool:
        return bool(re.search(r"\b(?:" + pattern + r")\b", q))

    # Prefer explicit read-only / explanatory wording over embedded action verbs.
    explain = has(r"huong dan|chi giai thich|cach (?:bat|tat|cau hinh|dat)|neu bat|neu tat|gia su")
    negative = has(r"khong (?:duoc |can |tu )?(?:bat|tat|ghi|doi|chinh|dat|thay doi|cau hinh)|chi (?:doc|kiem tra|xem)")
    negative |= bool(re.search(r"\bđừng\b", message.lower()))
    live = has(
        r"hien tai|hien gio|bay gio|thuc te|thoi gian thuc|tren thiet bi|dang (?:bat|tat|do|dung|chay|bao|duoc)"
        r"|dang co (?:loi|canh bao)|(?<!de )doc (?:lai |giup toi )?(?:cau hinh|cam bien|trang thai|du lieu|nhiet do|loi|gia tri)"
        r"|kiem tra (?:lai|trang thai|pin|loi|cau hinh)|trang thai (?:bo mach|thiet bi|kenh|ch\d+)"
        r"|(?:nhiet do|do am|am luong|do sang|muc pin) (?:la )?bao nhieu"
    )
    manual = has(
        r"mac dinh|datasheet|tai lieu|thong so|so do|chan nao|noi chan|dau noi|cam bien gi"
        r"|loai cam bien|phan cung|gpio|cong thuc|he so|do phan giai|toi da|toi thieu"
        r"|nguyen ly|y nghia|ma loi|0x[0-9a-f]+|giao thuc|baud|driver|xung dot"
        r"|liet ke|so sanh|hieu chuan|scale_a|offset_b|adc|rs485|modbus|uart|spi1"
        r"|cam bien analog|chan de ket noi|giao tiep|phan biet|khac nhau|ngo ra so|ban phim|flash sector"
        r"|kenh nao|dung chung|ngoai vi|bien tro|so serial|co che|duong truyen|kenh \d+ dung"
    )
    diagnosis = has(r"chan doan|tai sao|nguyen nhan|khac phuc|su co|bi loi|bao loi|loi phan cung")
    if not (negative or explain) and re.match(
        r"^(?:(?:hay|vui long|toi muon|lam on|giup toi|ban hay|cho toi|thoi)[ ,]+)*"
        r"(?:bat|tat|chinh|tang|giam|dat|doi|thay doi|xoa|ghi|reset|khoi dong lai|ap dung|luu|de xuat)\b", q
    ) and not has(r"duoc khong|la gi|the nao|tai sao"):
        return Intent.CONTROL
    if not (negative or explain or live) and re.match(
        r"^(?:hay |toi muon |vui long )?cau hinh (?:kenh|ch|ai)\s*\d+\b", q
    ) and not ("?" in q or has(r"mac dinh|ra sao|the nao|la gi")):
        # Configuration may need calibration data, even when only a channel is named.
        return Intent.AUTO
    if explain and not live:
        return Intent.MANUAL
    if diagnosis and (live or has(r"tram (?:bao|bi)|kiem tra loi|thiet bi (?:bao|bi)")):
        return Intent.DIAGNOSE
    if live:
        if has(r"mac dinh|so sanh|doi chieu|vuot nguong|theo tai lieu"):
            return Intent.COMPARE
        return Intent.READ
    if negative:
        return Intent.MANUAL if manual and not has(r"kiem tra|doc|xem") else Intent.READ
    if manual or has(r"khac phuc|nguyen nhan"):
        return Intent.MANUAL
    return Intent.AUTO


_RAG_HINT_TERMS = (
    "hướng dẫn",
    "tài liệu",
    "datasheet",
    "sơ đồ",
    "chân",
    "rs485",
    "modbus",
    "zephyr",
    "bkit",
    "stm32f407",
    "datalogger",
    "mã lỗi",
    "lỗi",
    "thông số",
    "điện áp",
    "nguồn",
    "uart",
    "spi",
    "i2c",
    "fsmc",
    "lcd",
    "bàn phím",
    "keypad",
    "74hc165",
    "fsm",
    "menu",
    "mã pin",
    "lockout",
    "flash",
    "sector",
    "nvs",
    "hiệu chuẩn",
    "calib",
    "ngưỡng",
    "chống dội",
    "baud",
    "thanh ghi",
    "register",
    "khắc phục",
    "cách dùng",
    "cách kết nối",
    "cách đấu",
    "là gì",
)

_DEVICE_CONTROL_HINTS = (
    "âm lượng",
    "độ sáng",
    "tắt tiếng",
    "tắt loa",
    "bật loa",
    "chế độ ngủ",
    "nhiệt độ",
    "độ ẩm",
    "giao diện",
    "theme",
    "wifi",
    "khởi động lại",
    "reset",
)


async def _should_use_rag(message: str, mcp_client: DeviceMCPClient | None) -> bool:
    """Skip expensive embedding calls for short greetings or pure device-control queries."""
    intent = classify(message)
    if intent in (Intent.MANUAL, Intent.COMPARE, Intent.DIAGNOSE):
        return True
    if intent in (Intent.READ, Intent.CHAT, Intent.CONTROL):
        return False
    cleaned = message.strip().lower()
    if len(cleaned) < 8:
        return bool(re.fullmatch(r"(?:ch|ai|kênh)\s*\d+|p[a-k]\d{1,2}|0x[\da-f]+", cleaned.rstrip("?")))

    gating_enabled = os.getenv("RAG_GATING", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    if not gating_enabled or mcp_client is None or not mcp_client.tools:
        return True

    if any(term in cleaned for term in _RAG_HINT_TERMS):
        return True

    if any(term in cleaned for term in _DEVICE_CONTROL_HINTS):
        return False

    try:
        lex_max = await rag_store.max_lexical_score(message)
        return lex_max >= 0.15
    except Exception:
        return True


