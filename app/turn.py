"""Per-request measurements and write replay protection, scoped to the asyncio task."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import json
import logging
from time import perf_counter
from uuid import uuid4


@dataclass
class Turn:
    policy: str = ""
    output_reply: str = ""
    rag: bool = False
    searches: dict = field(default_factory=dict)
    write_request: str = ""
    allow_direct: bool = False
    writes: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=lambda: {"turn_id": uuid4().hex, "api_calls": []})


voice_output: ContextVar[bool] = ContextVar("voice_output", default=False)
current: ContextVar[Turn | None] = ContextVar("current_turn", default=None)
last_metrics: ContextVar[dict | None] = ContextVar("last_metrics", default=None)


@contextmanager
def measure(name):
    turn = current.get()
    start = perf_counter()
    try:
        yield
    finally:
        if turn:
            total = turn.metrics.get(name, 0) + 1000 * (perf_counter() - start)
            turn.metrics[name] = round(total, 3)


@contextmanager
def request_scope():
    turn = Turn()
    token = current.set(turn)
    turn.metrics["completed"] = False
    try:
        with measure("server_ms"):
            yield turn
            turn.metrics["completed"] = True
    finally:
        current.reset(token)
        last_metrics.set(turn.metrics)
        logging.getLogger(__name__).info("turn_metrics %s", json.dumps(turn.metrics))


def mark(**values):
    turn = current.get()
    if turn:
        turn.metrics.update(values)


async def post(client, url, *, kind, model, **kwargs):
    """Measure every HTTP attempt. Never log credentials, prompts or tool arguments."""
    turn = current.get()
    if turn is None:
        return await client.post(url, **kwargs)
    event = {"kind": kind, "model": model, "status": None}
    turn.metrics["api_calls"].append(event)
    if kind == "llm":
        size = len(json.dumps(kwargs.get("json", {}), ensure_ascii=False))
        turn.metrics["prompt_chars"] = turn.metrics.get("prompt_chars", 0) + size
    start = perf_counter()
    try:
        with measure(kind + "_ms"):
            response = await client.post(url, **kwargs)
        event["status"] = response.status_code
        if kind == "llm" and not response.is_error:
            data = response.json()
            usage = data.get("usageMetadata") or data.get("usage") or {}
            for target, keys in {
                "input_tokens": ("promptTokenCount", "prompt_tokens"),
                "output_tokens": ("candidatesTokenCount", "completion_tokens"),
                "total_tokens": ("totalTokenCount", "total_tokens"),
                "thinking_tokens": ("thoughtsTokenCount",),
                "cached_tokens": ("cachedContentTokenCount",),
            }.items():
                value = next((usage[k] for k in keys if k in usage), None)
                if isinstance(value, int):
                    event[target] = value
                    turn.metrics[target] = turn.metrics.get(target, 0) + value
        return response
    finally:
        event["ms"] = round(1000 * (perf_counter() - start), 3)
