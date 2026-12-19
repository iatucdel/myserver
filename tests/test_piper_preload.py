import asyncio
from unittest.mock import Mock

import pytest

from app import tts
from app.main import create_app


def test_startup_preloads_configured_voice(monkeypatch, tmp_path):
    path = tmp_path / "custom.onnx"
    path.touch()
    monkeypatch.setenv("TTS_PROVIDER", "piper")
    monkeypatch.setenv("PIPER_MODEL_PATH", str(path))
    monkeypatch.delenv("PIPER_PRELOAD", raising=False)
    load = Mock()
    monkeypatch.setattr(tts, "_get_piper_voice", load)

    async def run():
        app = create_app()
        async with app.router.lifespan_context(app):
            load.assert_called_once_with(path)

    asyncio.run(run())


@pytest.mark.parametrize("provider,enabled", [("edge", "true"), ("piper", "false")])
def test_skip_piper_preload(monkeypatch, provider, enabled):
    monkeypatch.setenv("TTS_PROVIDER", provider)
    monkeypatch.setenv("PIPER_PRELOAD", enabled)
    resolve = Mock()
    monkeypatch.setattr(tts, "_piper_model_path", resolve)
    asyncio.run(tts.preload_piper())
    resolve.assert_not_called()


def test_missing_model_does_not_block_startup(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("TTS_PROVIDER", "piper")
    monkeypatch.setenv("PIPER_PRELOAD", "true")
    monkeypatch.setenv("PIPER_MODEL_PATH", str(tmp_path / "missing.onnx"))
    asyncio.run(tts.preload_piper())
    assert "Piper preload failed" in caplog.text
