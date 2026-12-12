import logging
import os
import socket
import time
from typing import Any
from fastapi import APIRouter, Request, Response

logger = logging.getLogger(__name__)
router = APIRouter(tags=["datalogger-host-ota"])

DEFAULT_TIMEZONE_OFFSET_MINUTES = 420  # UTC+7 (Vietnam)


def _detect_lan_ip() -> str:
    """Best-effort detection of the laptop's outbound LAN IPv4 address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _resolve_ws_url(request: Request) -> str:
    """Build the WebSocket URL reachable by an ESP32 on the LAN."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).lower()
    ws_scheme = "wss" if proto == "https" else "ws"

    server_port = int(os.getenv("SERVER_PORT", "8000"))
    public_ip = os.getenv("SERVER_PUBLIC_IP", "auto").strip()
    host_header = request.headers.get("host", "").strip()

    if public_ip and public_ip.lower() != "auto":
        netloc = public_ip if ":" in public_ip else f"{public_ip}:{server_port}"
    elif host_header and not host_header.startswith(("127.0.0.1", "localhost", "0.0.0.0", "testserver")):
        netloc = host_header
    else:
        lan_ip = _detect_lan_ip()
        port = host_header.split(":", 1)[1] if ":" in host_header else str(server_port)
        netloc = f"{lan_ip}:{port}"

    return f"{ws_scheme}://{netloc}/datalogger-host/v1/"


def _extract_device_version(request: Request, body: dict[str, Any]) -> str:
    """Extract firmware version from request headers or JSON payload."""
    for header in ("device-version", "firmware-version", "app-version", "application-version"):
        value = request.headers.get(header, "").strip()
        if value:
            return value
    app_info = body.get("application")
    if isinstance(app_info, dict):
        ver = app_info.get("version")
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    return "0.0.0"


def _build_ota_payload(request: Request, device_version: str = "0.0.0") -> dict[str, Any]:
    """Build Datalogger Host OTA JSON response pointing ESP32 to the local WebSocket server."""
    tz_offset = int(os.getenv("TIMEZONE_OFFSET_MINUTES", str(DEFAULT_TIMEZONE_OFFSET_MINUTES)))
    return {
        "server_time": {
            "timestamp": int(time.time() * 1000),
            "timezone_offset": tz_offset,
        },
        "firmware": {
            "version": device_version,
            "url": "",
        },
        "websocket": {
            "url": _resolve_ws_url(request),
            "token": "",
            "version": 1,
        },
    }


@router.get("/datalogger-host/ota/")
@router.get("/datalogger-host/ota")
async def ota_get(request: Request) -> dict[str, Any]:
    """Health/info endpoint and GET OTA fallback returning WebSocket bootstrap config."""
    payload = _build_ota_payload(request)
    logger.info("OTA GET from %s -> ws=%s", request.client.host if request.client else "unknown", payload["websocket"]["url"])
    return payload


@router.post("/datalogger-host/ota/")
@router.post("/datalogger-host/ota")
async def ota_post(request: Request) -> dict[str, Any]:
    """Handle ESP32 startup OTA check and return local WebSocket connection config."""
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}

    device_id = request.headers.get("device-id", "unknown")
    client_id = request.headers.get("client-id", "unknown")
    device_version = _extract_device_version(request, body)
    payload = _build_ota_payload(request, device_version=device_version)

    logger.info(
        "OTA POST device=%s client=%s ver=%s -> ws=%s",
        device_id,
        client_id,
        device_version,
        payload["websocket"]["url"],
    )
    return payload


@router.options("/datalogger-host/ota/")
@router.options("/datalogger-host/ota")
async def ota_options() -> Response:
    """Respond to CORS preflight requests."""
    return Response(
        status_code=200,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "*",
        },
    )
