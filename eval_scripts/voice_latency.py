"""Run from project root with python -m eval_scripts.voice_latency OUTPUT_DIR."""
import asyncio
import json
import os
import sys
import time
import wave
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import uvicorn
from fastapi import WebSocket

import app.llm as llm
import app.main as main
import benchmark as bench
from app.turn import last_metrics


async def measure(folder, index, sample, port, stats, reset):
    path = f"voice_eval/recordings/rec_{sample:03}.wav"
    pcm, seconds = bench.load_pcm16_16k(path)
    marks = {}
    audio = bytearray()
    send_json, send_bytes = WebSocket.send_json, WebSocket.send_bytes
    receive = bench.ESP32WSClient.receive_loop
    chat = bench.ws_mod.chat_with_memory
    turn = {}

    async def control(ws, data, *args, **kwargs):
        if data.get("reason") == "utterance_completed":
            marks["vad"] = time.perf_counter()
        return await send_json(ws, data, *args, **kwargs)

    async def binary(ws, data):
        await send_bytes(ws, data)
        marks.setdefault("first", time.perf_counter())
        marks["last"] = time.perf_counter()

    async def capture(client, message, callback):
        def save(chunk):
            callback(chunk)
            audio.extend(chunk)
        marks["rate"] = client.server_sample_rate
        await receive(client, message, save)

    async def answer(*args, **kwargs):
        result = await chat(*args, **kwargs)
        marks["reply"] = time.perf_counter()
        turn.update(last_metrics.get() or {})
        return result

    url = f"127.0.0.1:{port}"
    with (patch.object(WebSocket, "send_json", control),
          patch.object(WebSocket, "send_bytes", binary),
          patch.object(bench.ESP32WSClient, "receive_loop", capture),
          patch.object(bench.ws_mod, "chat_with_memory", answer)):
        m = await bench.benchmark_single_run(
            index, path, pcm, seconds, f"ws://{url}/datalogger-host/v1/",
            f"http://{url}", stats, reset, realtime=True)
    if not audio or not m.stt_text or m.t_first_audio_recv_s is None:
        raise ValueError("Incomplete audio turn")
    with wave.open(str(folder / f"{index:02}.wav"), "wb") as out:
        out.setparams((1, 2, marks["rate"], 0, "NONE", "NONE"))
        out.writeframes(audio)
    return dict(asdict(m), turn=turn, sample=sample,
                server_first_s=marks["first"] - marks["vad"],
                server_last_s=marks["last"] - marks["vad"],
                reply_to_first_s=marks["first"] - marks["reply"],
                ttfa_s=m.post_speech_to_first_audio_s,
                vad_tail_s=m.vad_tail_wait_s,
                end_to_last_s=m.t_last_audio_recv_s - m.t_speech_end_s)


async def run(folder):
    folder.mkdir(parents=True, exist_ok=False)
    settings = {
        "stt": os.getenv("STT_PROVIDER", "phowhisper"),
        "groq_model": os.getenv("GROQ_ASR_MODEL", "whisper-large-v3-turbo"),
        "tts": os.getenv("TTS_PROVIDER", bench.tts_mod.DEFAULT_TTS_PROVIDER),
    }
    (folder / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf8")
    port = bench.find_free_port()
    server = uvicorn.Server(uvicorn.Config(bench.create_app(), host="127.0.0.1",
                            port=port, log_level="warning", ws="websockets-sansio"))
    memory = llm.ConversationMemory(file_path=None)
    with patch.object(llm, "memory", memory), patch.object(main, "memory", memory):
        task = asyncio.create_task(server.serve())
        try:
            while not server.started:
                if task.done():
                    raise RuntimeError("Server startup failed")
                await asyncio.sleep(.05)
            with bench.instrument_server_pipeline() as (stats, reset):
                for i, sample in enumerate([5, 2, 4, 2, 4, 5, 4, 5, 2], 1):
                    try:
                        row = await measure(folder, i, sample, port, stats, reset)
                    except Exception as exc:
                        row = dict(run_index=i, sample=sample, error=type(exc).__name__)
                    (folder / f"{i:02}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2), encoding="utf8")
                    print(i, sample, row.get("ttfa_s", row.get("error")))
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1])))
