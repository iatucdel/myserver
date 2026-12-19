"""Reconstruct references from this session's user turns, never from device state."""
import re
from dataclasses import dataclass
from unicodedata import normalize, combining


def fold(text: str) -> str:
    text = normalize("NFD", text.lower().strip().replace("đ", "d"))
    return "".join(c for c in text if not combining(c))


CHANNEL = re.compile(r"\b(?:kenh|ch|channel|ai)\s*0*(\d{1,3})\b")
SUBJECT = re.compile(r"\b(?:0x[\da-f]+|lm35|acs712(?:-5b)?|tmp36|rs485|rs232|modbus(?: rtu)?|i2c|spi1|uart|p[a-k]\d{1,2})\b")
FOLLOW = re.compile(
    r"^(?:con |the |vay |no |chan nao|he so|gioi han|toc do|khac phuc|cach sua|"
    r"nguyen nhan|tai sao|sua the nao|cong thuc|dau noi|hai kenh|so sanh hai|"
    r"scale_a|offset_b|alarm_low|alarm_high)|\b(?:cua no|kenh do|loi nay|loi do|"
    r"ca hai|vua roi|cam bien nay|giao thuc nay)\b"
)
WRITE = re.compile(r"^(?:(?:hay|vui long|giup toi|lam on|toi muon)\s+)*(?:bat|tat|doi|dat|chinh|xoa|ghi|tang|giam|cau hinh|reset)\b")
REFERENCE = re.compile(r"\b(?:no|kenh do|kenh nay|kenh kia|vua roi|kenh truoc)\b")


def requests_direct(message: str) -> bool:
    """Only explicit commands opt out of proposal mode, not quotes or questions."""
    q = fold(message)
    return bool(
        re.match(r"^(?:(?:hay|vui long|giup toi|toi muon)\s+)*(?:ap dung|ghi|luu|cau hinh) (?:ngay|truc tiep)\b", q)
        and not re.search(r"\b(?:khong ghi|khong luu|khong ap dung|dung ghi|dung luu|thoi|huy|duoc khong)\b", q)
        and "?" not in message
    )


def channels(text: str) -> tuple[str, ...]:
    ids = CHANNEL.findall(text)
    ids.extend(re.findall(r"\b(?:kenh|ch)\s*\d+\s+(?:va|voi)\s+(\d+)\b", text))
    return tuple(dict.fromkeys("CH" + n for n in ids))


@dataclass(frozen=True)
class SessionContext:
    targets: tuple[str, ...] = ()
    topic: str = ""
    recent: tuple[str, ...] = ()

    @classmethod
    def from_history(cls, history: list[dict[str, str]] | None):
        # Deriving this from ConversationMemory also respects clear/reset and session isolation.
        state = cls()
        users = [m["content"] for m in history or [] if m["role"] == "user"]
        for text in users[-4:]:
            q = fold(text)
            if WRITE.search(q):
                state = cls()
                continue
            ids = channels(q)
            targets = ids or tuple(dict.fromkeys(x.upper() for x in SUBJECT.findall(q)))
            if targets:
                recent = tuple(dict.fromkeys(state.recent + ids))[-2:] if ids else ()
                state = cls(targets, text, recent)
            elif state.targets and FOLLOW.search(q):
                state = cls(state.targets, state.resolve(text), state.recent)
            else:
                state = cls()
        return state

    def ambiguous_write(self, message: str) -> bool:
        q = fold(message)
        return bool(WRITE.search(q) and REFERENCE.search(q) and not channels(q)
                    and (len(self.targets) > 1 or (len(self.recent) > 1 and "vua roi" in q)))

    def resolve(self, message: str) -> str:
        q = fold(message)
        if not self.targets or WRITE.search(q) or not FOLLOW.search(q):
            return message
        if re.search(r"\b(?:ca hai|hai kenh|hai cai)\b", q) and len(self.recent) == 2 and not channels(q):
            return message + " " + " ".join(self.recent)
        if len(self.targets) != 1:
            return message
        new = channels(q)
        if new or SUBJECT.search(q):
            if (self.targets[0].startswith("CH") and len(new) == 1
                    and re.fullmatch(r"(?:con|the|vay) (?:kenh|ch|ai)\s*\d+(?: thi sao)?[?.!]*", q)):
                topic = re.sub(r"\b(?:kênh|kenh|ch|channel|ai)\s*\d+\b", "", self.topic, flags=re.I)
                return topic.strip() + " " + new[0]
            return message
        return message + " " + self.targets[0]


def contextual_query(message: str, history: list[dict[str, str]] | None) -> str:
    return SessionContext.from_history(history).resolve(message)
