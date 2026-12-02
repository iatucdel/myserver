import asyncio
import json
import logging
import os
import time
import uuid
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.llm import chat_with_memory
from app.opus_codec import OpusDecoder
from app.stt import transcribe_pcm16
from app.tts import split_sentences_for_tts, text_to_opus_packets
from app.voice_stream import F3VADSegmenter

logger = logging.getLogger(__name__)
router = APIRouter(tags=["esp32-ws"])

DEFAULT_IDLE_TIMEOUT_MS = int(os.getenv("IDLE_TIMEOUT_MS", "5000"))
DEFAULT_TTS_ENABLED = os.getenv("TTS_ENABLED", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
TTS_SAMPLE_RATE = 24000
TTS_FRAME_DURATION_MS = 60
TTS_PRE_BUFFER_COUNT = 2


async def _wait_abortable(abort_event: asyncio.Event, delay_s: float) -> bool:
    """Sleep up to delay_s; return True if abort_event fired early."""
    if delay_s <= 0:
        return abort_event.is_set()
    try:
        await asyncio.wait_for(abort_event.wait(), timeout=delay_s)
        return True
    except asyncio.TimeoutError:
        return False


async def _synthesize_tts_abortable(text: str, abort_event: asyncio.Event) -> list[bytes]:
    """Synthesize TTS Opus packets unless abort_event is triggered first."""
    tts_task = asyncio.create_task(
        text_to_opus_packets(
            text,
            target_sample_rate=TTS_SAMPLE_RATE,
            frame_duration_ms=TTS_FRAME_DURATION_MS,
        )
    )
    abort_task = asyncio.create_task(abort_event.wait())
    done, pending = await asyncio.wait(
        {tts_task, abort_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    if abort_task in done and abort_event.is_set():
        return []
    return await tts_task


async def send_opus_audio_stream(
    websocket: WebSocket,
    opus_packets: list[bytes],
    abort_event: asyncio.Event,
    frame_duration_ms: int = TTS_FRAME_DURATION_MS,
    pre_buffer_count: int = TTS_PRE_BUFFER_COUNT,
    drain_tail: bool = True,
) -> bool:
    """Send 60ms Opus packets with initial pre-buffer + monotonic rate pacing."""
    if not opus_packets or abort_event.is_set():
        return not abort_event.is_set()

    interval_s = frame_duration_ms / 1000.0
    pace_origin: float | None = None

    for idx, packet in enumerate(opus_packets):
        if abort_event.is_set():
            return False

        if idx >= pre_buffer_count:
            if pace_origin is None:
                pace_origin = time.monotonic()
            target_time = pace_origin + (idx - pre_buffer_count + 1) * interval_s
            wait_s = target_time - time.monotonic()
            if await _wait_abortable(abort_event, wait_s):
                return False

        await websocket.send_bytes(packet)

    if drain_tail:
        drain_frames = min(len(opus_packets), pre_buffer_count + 1)
        if await _wait_abortable(abort_event, drain_frames * interval_s):
            return False
    return True


async def _queue_get_abortable(
    queue: asyncio.Queue[tuple[str, list[bytes]] | None],
    abort_event: asyncio.Event,
) -> tuple[str, list[bytes]] | None:
    """Wait for the next synthesized sentence or return None immediately on abort."""
    if abort_event.is_set():
        return None
    get_task = asyncio.create_task(queue.get())
    abort_task = asyncio.create_task(abort_event.wait())
    done, pending = await asyncio.wait(
        {get_task, abort_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    if abort_task in done and abort_event.is_set():
        return None
    return await get_task


async def stream_reply_as_tts_sentences(
    websocket: WebSocket,
    session_id: str,
    reply: str,
    tts_enabled: bool,
    abort_event: asyncio.Event,
) -> None:
    """Synthesize and stream an LLM reply sentence-by-sentence with background prefetch."""
    sentences = split_sentences_for_tts(reply)
    if not sentences and reply.strip():
        sentences = [reply.strip()]

    await websocket.send_json({"type": "tts", "state": "start", "session_id": session_id})

    if not tts_enabled or not sentences or abort_event.is_set():
        if sentences and not abort_event.is_set():
            await websocket.send_json(
                {
                    "type": "tts",
                    "state": "sentence_start",
                    "text": reply,
                    "session_id": session_id,
                }
            )
        await websocket.send_json({"type": "tts", "state": "stop", "session_id": session_id})
        return

    sentence_queue: asyncio.Queue[tuple[str, list[bytes]] | None] = asyncio.Queue(maxsize=1)

    async def _producer() -> None:
        try:
            for idx, sentence in enumerate(sentences, start=1):
                if abort_event.is_set():
                    break
                try:
                    t_tts = time.perf_counter()
                    opus_packets = await _synthesize_tts_abortable(sentence, abort_event)
                    if opus_packets and not abort_event.is_set():
                        logger.info(
                            "Session %s | TTS sentence %d/%d synthesized %d packets in %.2fs",
                            session_id,
                            idx,
                            len(sentences),
                            len(opus_packets),
                            time.perf_counter() - t_tts,
                        )
                except Exception as tts_err:
                    logger.warning(
                        "TTS error in session %s sentence %d/%d (falling back to text-only): %s",
                        session_id,
                        idx,
                        len(sentences),
                        tts_err,
                    )
                    opus_packets = []

                if abort_event.is_set():
                    break
                await sentence_queue.put((sentence, opus_packets))
        finally:
            if not abort_event.is_set():
                await sentence_queue.put(None)

    producer_task = asyncio.create_task(_producer())
    has_sent_audio = False
    total_packets_sent = 0

    try:
        while not abort_event.is_set():
            item = await _queue_get_abortable(sentence_queue, abort_event)
            if item is None:
                break
            sentence, opus_packets = item
            await websocket.send_json(
                {
                    "type": "tts",
                    "state": "sentence_start",
                    "text": sentence,
                    "session_id": session_id,
                }
            )
            if opus_packets and not abort_event.is_set():
                pre_buf = TTS_PRE_BUFFER_COUNT if not has_sent_audio else 0
                ok = await send_opus_audio_stream(
                    websocket,
                    opus_packets,
                    abort_event,
                    pre_buffer_count=pre_buf,
                    drain_tail=False,
                )
                has_sent_audio = True
                total_packets_sent += len(opus_packets)
                if not ok:
                    break
    finally:
        if not producer_task.done():
            producer_task.cancel()
        try:
            await producer_task
        except asyncio.CancelledError:
            pass

    if has_sent_audio and not abort_event.is_set():
        drain_frames = min(total_packets_sent, TTS_PRE_BUFFER_COUNT + 1)
        await _wait_abortable(abort_event, drain_frames * (TTS_FRAME_DURATION_MS / 1000.0))

    await websocket.send_json({"type": "tts", "state": "stop", "session_id": session_id})


@router.websocket("/f3/v1/")
async def f3_ws_endpoint(websocket: WebSocket) -> None:
    """Server-side WebSocket communication layer for ESP32 audio streaming."""
    await websocket.accept()
    session_id = str(uuid.uuid4())
    device_id = websocket.headers.get("device-id", "unknown")
    logger.info("ESP32 connected: session=%s device=%s", session_id, device_id)

    sample_rate_in = 16000
    frame_duration_ms = 60
    idle_timeout_ms = DEFAULT_IDLE_TIMEOUT_MS

    decoder = OpusDecoder(sample_rate=sample_rate_in)
    segmenter = F3VADSegmenter()
    utterance_queue: asyncio.Queue[bytes] = asyncio.Queue()
    tts_abort_event = asyncio.Event()

    is_listening = False
    listen_mode = "auto"
    manual_buffer = bytearray()
    idle_silence_ms = 0
    processing_count = 0
    tts_enabled = DEFAULT_TTS_ENABLED

    async def stop_listening_from_server(reason: str) -> None:
        """Return server listening state to idle and notify ESP32 to stop mic."""
        nonlocal is_listening, idle_silence_ms
        is_listening = False
        idle_silence_ms = 0
        segmenter.reset_audio_states()
        await websocket.send_json(
            {
                "type": "listen",
                "state": "stop",
                "reason": reason,
                "session_id": session_id,
            }
        )

    async def stt_worker() -> None:
        """Process completed utterances asynchronously so WebSocket receive never blocks."""
        nonlocal processing_count, idle_silence_ms
        while True:
            utterance_pcm = await utterance_queue.get()
            try:
                duration_s = len(utterance_pcm) / (sample_rate_in * 2)
                t0 = time.perf_counter()
                text = await transcribe_pcm16(utterance_pcm, sample_rate=sample_rate_in)
                elapsed = time.perf_counter() - t0
                logger.info(
                    "Session %s | %.2fs audio | STT %.2fs | text=%r",
                    session_id,
                    duration_s,
                    elapsed,
                    text,
                )
                if text:
                    await websocket.send_json(
                        {
                            "type": "stt",
                            "text": text,
                            "session_id": session_id,
                        }
                    )

                    reply, history_len = await chat_with_memory(session_id, text)
                    logger.info(
                        "Session %s | LLM reply (history=%d): %r",
                        session_id,
                        history_len,
                        reply,
                    )
                    tts_abort_event.clear()
                    await stream_reply_as_tts_sentences(
                        websocket=websocket,
                        session_id=session_id,
                        reply=reply,
                        tts_enabled=tts_enabled,
                        abort_event=tts_abort_event,
                    )
                else:
                    await websocket.send_json(
                        {"type": "stt", "text": "", "session_id": session_id}
                    )
            except Exception as e:
                logger.error("STT/LLM error in session %s: %s", session_id, e)
                try:
                    await websocket.send_json(
                        {"type": "error", "message": str(e), "session_id": session_id}
                    )
                except Exception:
                    pass
            finally:
                processing_count = max(0, processing_count - 1)
                idle_silence_ms = 0
                utterance_queue.task_done()

    worker_task = asyncio.create_task(stt_worker())

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break

            if "text" in message and message["text"] is not None:
                data = json.loads(message["text"])
                msg_type = data.get("type")

                if msg_type == "hello":
                    client_audio = data.get("audio_params", {})
                    sample_rate_in = int(client_audio.get("sample_rate", 16000))
                    frame_duration_ms = int(client_audio.get("frame_duration", 60))
                    decoder = OpusDecoder(sample_rate=sample_rate_in)

                    await websocket.send_json(
                        {
                            "type": "hello",
                            "version": 1,
                            "transport": "websocket",
                            "session_id": session_id,
                            "audio_params": {
                                "format": "opus",
                                "sample_rate": 24000,
                                "channels": 1,
                                "frame_duration": 60,
                            },
                        }
                    )
                    logger.info("Sent hello ACK to session=%s", session_id)

                elif msg_type == "listen":
                    state = data.get("state")
                    listen_mode = data.get("mode", listen_mode)
                    if state == "start":
                        tts_abort_event.set()
                        segmenter.reset_audio_states()
                        manual_buffer.clear()
                        idle_silence_ms = 0
                        is_listening = True
                        logger.info("Listening started (mode=%s)", listen_mode)
                    elif state == "stop":
                        is_listening = False
                        idle_silence_ms = 0
                        if listen_mode == "manual" and manual_buffer:
                            processing_count += 1
                            await utterance_queue.put(bytes(manual_buffer))
                            manual_buffer.clear()
                        logger.info("Listening stopped by client")
                    elif state == "detect":
                        logger.info("Wake word detected: %r", data.get("text", ""))

                elif msg_type == "abort":
                    tts_abort_event.set()
                    logger.info("Session %s | TTS aborted by client", session_id)

            elif "bytes" in message and message["bytes"] is not None and is_listening:
                pcm_frame = decoder.decode_packet(message["bytes"])
                if not pcm_frame:
                    continue
                if listen_mode == "manual":
                    manual_buffer.extend(pcm_frame)
                else:
                    completed = segmenter.process_frame(pcm_frame)
                    if completed:
                        processing_count += 1
                        logger.info(
                            "Session %s | Utterance captured -> stop listening",
                            session_id,
                        )
                        await stop_listening_from_server("utterance_completed")
                        await utterance_queue.put(completed)
                    elif segmenter.is_active or processing_count > 0:
                        idle_silence_ms = 0
                    else:
                        idle_silence_ms += frame_duration_ms
                        if idle_silence_ms >= idle_timeout_ms:
                            logger.info(
                                "Session %s | Long silence (>=%dms) -> stop listening",
                                session_id,
                                idle_timeout_ms,
                            )
                            await stop_listening_from_server("idle_timeout")

    except WebSocketDisconnect:
        logger.info("ESP32 disconnected: session=%s", session_id)
    finally:
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass
