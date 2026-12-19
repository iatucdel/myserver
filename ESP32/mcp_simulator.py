from dataclasses import dataclass, field
import json
import math
import random
import time
from typing import Any, Callable


# Alias order follows ESP32 stm32_mcp_tools.cc and STM32 channel_config.h.
MODES = ("disabled", "adc adc_single", "din digital_in", "pulse pulse_counter pulse_count", "dout output out_control",
         "i2c", "rs485 modbus", "rs232", "uart")
METRICS = ("none", "temp temperature", "humidity", "current current_4_20ma", "voltage volt", "ph",
           "soil soil_moisture", "pressure", "pulse pulse_counter pulse_count", "digital digital_state")
UNITS = ("c degc celsius", "rh %rh percent_rh", "ma milliamp", "v volt", "ph", "bar", "ppm", "raw")
CALIB = ("none", "linear", "modbus modbus_rtu")
DTYPES = ("int16", "uint16", "float32", "int32", "uint32")
SWAPS = ("abcd", "cdab", "badc", "dcba")
UNIT_ALIASES = " ".join(UNITS).split()


def enum_fields(key, value, groups):
    for index, group in enumerate(groups):
        if str(value).lower() in group.split():
            return {key: index, key + "_name": group.split()[0]}
    raise ValueError("Invalid " + key)


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Expected finite number")
    return result


def channel_config(args):
    ch = args["channel_id"]
    mode = enum_fields("interface_mode", args.get("interface_mode", "adc"), MODES)
    allowed = ({1} if ch <= 7 else {2, 3} if ch <= 9 else {2} if ch <= 11 else
               {4} if ch <= 14 else {15: {6}, 16: {7}, 17: {5}}[ch])
    if mode["interface_mode"] not in allowed | {0}:
        raise ValueError("Unsupported interface_mode for channel")
    calib = args.get("calib_type", "auto").lower()
    if calib == "auto":
        calib = {1: "linear", 6: "modbus"}.get(mode["interface_mode"], "none")
    cfg = {"channel_id": ch, "is_enabled": args.get("is_enabled", True),
           "sample_interval_ms": args.get("sample_interval_ms", 1000),
           **mode, **enum_fields("metric_type", args.get("metric_type", "voltage"), METRICS),
           **enum_fields("unit_type", args.get("unit_type", "v"), UNITS),
           **enum_fields("calib_type", calib, CALIB)}
    for key in ("alarm_low", "alarm_high", "alarm_hysteresis"):
        cfg[key] = number(args.get(key, 0))
    if cfg["calib_type"] == 2:
        cfg["modbus"] = {
            "slave_id": args.get("modbus_slave_id", 1), "function_code": args.get("modbus_fc", 3),
            "register_addr": args.get("modbus_reg_addr", 0), "reg_count": args.get("modbus_reg_count", 1),
            **enum_fields("data_type", args.get("modbus_data_type", "int16"), DTYPES),
            **enum_fields("byte_swap_mode", args.get("modbus_byte_swap", "abcd"), SWAPS),
            "scale_factor": number(args.get("modbus_scale", 1))}
        mb = cfg["modbus"]
        mb["byte_swap_name"] = mb.pop("byte_swap_mode_name")
    else:
        cfg["adc"] = {"scale_a": number(args.get("scale_a", 1)), "offset_b": number(args.get("offset_b", 0)),
                      "raw_min_mv": 0, "raw_max_mv": 3300}
    return cfg


def profile_channels(profile):
    if profile not in ("bkit", "water"):
        raise ValueError("Expected bkit or water")
    configs = {1: channel_config(dict(channel_id=1, metric_type="temperature", unit_type="c", scale_a=100))}
    if profile == "water":
        # Synthetic external sensors, not the BKIT wiring or additional writable firmware enums.
        for ch, metric, unit, name in [(2, "humidity", "%rh", "Độ ẩm"), (3, "ph", "ph", "pH nước"),
                                       (5, "TSS", "mg/L", "Chất rắn lơ lửng"), (6, "flow", "m³/h", "Lưu lượng")]:
            if ch < 5:
                cfg = channel_config(dict(channel_id=ch, metric_type=metric, unit_type=unit))
            else:
                cfg = channel_config(dict(channel_id=ch, metric_type="none", unit_type="raw"))
                cfg.update(custom_metric=metric, custom_unit=unit)
            configs[ch] = dict(cfg, channel_name=name)
    return configs


SIMULATED_MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "self.get_device_status",
        "description": "Get overall ESP32-S3 device status (speaker, screen, battery, network, chip temp)",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "self.board.get_status",
        "description": "Get detailed Waveshare AMOLED board status (brightness, volume, mute, theme, sleep mode, battery, PMIC temp)",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "self.board.set_brightness",
        "description": "Set ESP32 AMOLED screen brightness (5-100) and persist to NVS",
        "inputSchema": {
            "type": "object",
            "properties": {
                "brightness": {"type": "integer", "minimum": 5, "maximum": 100}
            },
            "required": ["brightness"],
        },
    },
    {
        "name": "self.board.set_volume",
        "description": "Set ESP32 speaker volume (0-100)",
        "inputSchema": {
            "type": "object",
            "properties": {
                "volume": {"type": "integer", "minimum": 0, "maximum": 100}
            },
            "required": ["volume"],
        },
    },
    {
        "name": "self.board.set_mute",
        "description": "Mute or unmute ESP32 speaker",
        "inputSchema": {
            "type": "object",
            "properties": {"mute": {"type": "boolean"}},
            "required": ["mute"],
        },
    },
    {
        "name": "self.screen.set_theme",
        "description": "Set ESP32 AMOLED UI theme (light or dark)",
        "inputSchema": {
            "type": "object",
            "properties": {
                "theme": {"type": "string", "enum": ["light", "dark"]}
            },
            "required": ["theme"],
        },
    },
    {
        "name": "self.board.set_sleep_mode",
        "description": "Enable or disable ESP32 sleep mode",
        "inputSchema": {
            "type": "object",
            "properties": {"enable": {"type": "boolean"}},
            "required": ["enable"],
        },
    },
    {
        "name": "self.system.reconfigure_wifi",
        "description": "Reboot ESP32 into Wi-Fi provisioning AP mode (requires user confirmation)",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "stm32_read_sensors",
        "description": "Read all active sensor channels and their latest values, including pH, temperature and industrial sensors.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "stm32_get_faults",
        "description": "Read active hardware and communication fault codes from STM32 Datalogger",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "stm32_control_datalogger",
        "description": "Control STM32 Datalogger (ping, read_channel, set_logging, clear_faults, set_backlight, inject_fault, reset_mcu, disable_channel, get_channel_config, factory_reset, get_config_version, flush_config_nvs, set_output, get_output_state)",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "ping",
                        "read_channel",
                        "set_logging",
                        "clear_faults",
                        "set_backlight",
                        "inject_fault",
                        "reset_mcu",
                        "disable_channel",
                        "get_channel_config",
                        "factory_reset",
                        "get_config_version",
                        "flush_config_nvs",
                        "set_output",
                        "get_output_state",
                    ],
                },
                "param_int": {"type": "integer", "minimum": 0, "maximum": 65535},
                "param_float": {"type": "string"},
                "param_str": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "stm32_config_channel",
        "description": "Configure or re-enable STM32 channel (CH1..CH17) using 0x13 proposal (default) or 0x10 direct mode",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel_id": {"type": "integer", "minimum": 1, "maximum": 17},
                "apply_mode": {"type": "string", "enum": ["proposal", "direct"]},
                "flush_nvs": {"type": "boolean"},
                "is_enabled": {"type": "boolean"},
                "interface_mode": {"type": "string"},
                "sample_interval_ms": {"type": "integer", "minimum": 50, "maximum": 60000},
                "metric_type": {"type": "string"},
                "unit_type": {"type": "string", "enum": UNIT_ALIASES},
                "calib_type": {"type": "string"},
                "scale_a": {"type": "string"},
                "offset_b": {"type": "string"},
                "modbus_slave_id": {"type": "integer", "minimum": 1, "maximum": 247},
                "modbus_fc": {"type": "integer", "enum": [3, 4]},
                "modbus_reg_addr": {"type": "integer", "minimum": 0, "maximum": 65535},
                "modbus_reg_count": {"type": "integer", "enum": [1, 2]},
                "modbus_data_type": {"type": "string"},
                "modbus_byte_swap": {"type": "string"},
                "modbus_scale": {"type": "string"},
                "alarm_low": {"type": "string"},
                "alarm_high": {"type": "string"},
                "alarm_hysteresis": {"type": "string"},
            },
            "required": ["channel_id"],
        },
    },
    {
        "name": "stm32_get_channel_config",
        "description": "Read detailed channel configuration (0x12/0x92) for STM32 channel 1..18",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel_id": {"type": "integer", "minimum": 1, "maximum": 18}
            },
            "required": ["channel_id"],
        },
    },
    {
        "name": "stm32_set_pin",
        "description": "Change STM32 HMI menu PIN remotely (requires user confirmation)",
        "inputSchema": {
            "type": "object",
            "properties": {
                "current_pin": {"type": "string"},
                "new_pin": {"type": "string"},
            },
            "required": ["current_pin", "new_pin"],
        },
    },
]


@dataclass
class ESP32MCPSimulator:
    """Simulated ESP32-S3 + STM32F407 Datalogger (Zephyr) state and MCP JSON-RPC responder."""

    log: Callable[[str], None] = print
    profile: str = "bkit"
    seed: int | None = None
    clock: Callable[[], float] = time.monotonic
    started_at: float = field(init=False)
    online: bool = True
    state: dict[str, Any] = field(
        default_factory=lambda: {
            # ESP32-S3 Board
            "volume": 65,
            "brightness": 80,
            "muted": False,
            "theme": "dark",
            "sleep_mode": False,
            "battery_pct": 92,
            "chip_temp_c": 41.2,
            "wifi_ssid": "DATALOGGER_LAB",
            "wifi_rssi": -54,
            "wifi_reconfig_pending": False,
            # STM32F407 Datalogger (Zephyr)
            "temp_c": 28.4,
            "humidity_pct": 62.5,
            "supply_voltage_v": 24.1,
            "ph": 7.12,
            "tss_mgl": 18.5,
            "flow_m3h": 42.3,
            "rs485_ok": True,
            "logging_active": True,
            "stm32_backlight": True,
            "interval_s": 5,
            "records_stored": 1248,
            "mcu_reset_count": 0,
            "faults": [],
            "config_version": 1,
            "pin": "0000",
            "outputs": {12: False, 13: False, 14: False},
            "last_proposal": None,
        }
    )

    def __post_init__(self):
        self.started_at = self.clock()
        self.rng = random.Random(self.seed)
        self.state.setdefault("channels_config", profile_channels(self.profile))
        self.state.setdefault("sensor_sources", {1: "temp_c"} if self.profile == "bkit" else
                              {1: "temp_c", 2: "humidity_pct", 3: "ph", 5: "tss_mgl", 6: "flow_m3h"})
        self._samples = {}
        self._seq = 0
        self._events = []

    def _apply(self, config):
        ch = config["channel_id"]
        previous = self.state["channels_config"].get(ch, {})
        if previous.get("channel_name") and all(previous[k] == config[k] for k in ("metric_type", "unit_type")):
            for field in ("channel_name", "custom_metric", "custom_unit"):
                if field in previous:
                    config[field] = previous[field]
        self.state["channels_config"][ch] = config
        self._samples.pop(ch, None)
        self.state["config_version"] += 1

    def _uptime_s(self) -> int:
        return int(self.clock() - self.started_at)

    def format_state_summary(self) -> str:
        s = self.state
        return (
            f"Board(vol={s['volume']}%, bright={s['brightness']}%, mute={s['muted']}, "
            f"theme={s['theme']}, sleep={s['sleep_mode']}, bat={s['battery_pct']}%, "
            f"wifi={s['wifi_ssid']} {s['wifi_rssi']}dBm) | "
            f"STM32(profile={self.profile}, online={self.online}, "
            f"active={[ch for ch, cfg in s['channels_config'].items() if cfg['is_enabled']]}, "
            f"log={s['logging_active']}, faults={s['faults']})"
        )

    def toggle_simulated_fault(self):
        # Sensor bus timeout does not disconnect the ESP32-to-STM32 link.
        s = self.state
        active = not any(f.get("code") == 0x1003 for f in s["faults"])
        s["faults"] = [f for f in s["faults"] if f.get("code") != 0x1003]
        if active:
            s["faults"].append({"code": 0x1003, "code_hex": "0x1003", "severity": "WARNING"})
        s["rs485_ok"] = not active
        self.log(f"[ESP32 STATE] FAULT_SENSOR_TIMEOUT={active}")
        return active, {}

    def _expire(self):
        p = self.state["last_proposal"]
        if p and p["status"] == "PENDING" and self.clock() >= p["deadline"]:
            self._events.append(self._finish(p, "TIMEOUT", 0x16))

    def poll_event(self):
        self._expire()
        if self.online and self._events:
            return self._events.pop(0)
        return None

    def _finish(self, proposal, status, code):
        proposal.update(status=status, status_code=code)
        if code == 0:
            self._apply(proposal["config"])
        return {"stm32_proposal_result": {
            "channel_id": proposal["channel_id"], "sequence_id": proposal["sequence_id"],
            "accepted": code == 0, "status_code": code, "message": status}}

    def resolve_pending_proposal(self, accepted: bool):
        self._expire()
        if not self.online:
            return None
        p = self.state["last_proposal"]
        if not p or p["status"] != "PENDING":
            return self.poll_event()
        return self._finish(p, "ACCEPTED" if accepted else "REJECTED", 0 if accepted else 0x15)

    def _sample(self, ch, cfg):
        s = self.state
        if ch == 15 and not s["rs485_ok"]:
            return 3, 0
        if cfg["interface_mode_name"] == "dout":
            return 1, int(s["outputs"][ch])
        source = s["sensor_sources"].get(ch)
        if not source or source not in s:
            return 3, 0  # no connected sensor in this scenario
        now = self.clock()
        cached = self._samples.get(ch)
        if cached and now - cached[0] < cfg["sample_interval_ms"] / 1000:
            return 1, cached[1]
        value = number(s[source])
        if ch == 1:
            adc = cfg.get("adc", {})
            value = (value + self.rng.uniform(-0.2, 0.2)) / 100
            value = value * adc.get("scale_a", 1) + adc.get("offset_b", 0)
        elif self.profile == "water" and ch in (2, 3, 5, 6):
            if not cfg.get("channel_name"):
                return 3, 0
            value += self.rng.uniform(-0.02, 0.02)
        value = round(value, 3)
        self._samples[ch] = (now, value)
        return 1, value

    def _sample_live_sensors(self):
        s = self.state
        rows = []
        for ch, cfg in sorted(s["channels_config"].items()):
            if cfg["is_enabled"]:
                status, value = self._sample(ch, cfg)
                rows.append({"channel_id": ch, "status": status, "value": value})
        values = {r["channel_id"]: r["value"] for r in rows}
        data = {"link_state": 3, "timestamp_sec": self._uptime_s(), "logging_state": int(s["logging_active"]),
                "active_channel_count": len(rows), "active_fault_count": len(s["faults"]),
                "temperature": values.get(1, 0), "humidity": 0, "current_loop_mA": values.get(4, 0),
                "channels": rows, "faults": s["faults"]}
        p = s["last_proposal"]
        if p:
            data["last_proposal"] = {"channel_id": p["channel_id"], "sequence_id": p["sequence_id"],
                                     "pending": p["status"] == "PENDING", "accepted": p["status"] == "ACCEPTED",
                                     "message": p["status"], "status_code": p.get("status_code", 0)}
        return data

    def handle_request(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Process incoming JSON-RPC 2.0 MCP request from server and return response payload."""
        req_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}
        if req_id is None or not method:
            return None

        if method == "initialize":
            self.log(f"\n[ESP32 MCP <-] initialize (id={req_id})")
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "esp32-s3-datalogger-sim", "version": "1.1.0"},
                },
            }
            self.log("[ESP32 MCP ->] initialize OK (server=esp32-s3-datalogger-sim)")
            return resp

        if method == "tools/list":
            cursor = params.get("cursor", "")
            self.log(f"[ESP32 MCP <-] tools/list (id={req_id}, cursor={cursor!r})")
            self.log(f"[ESP32 MCP ->] trả về {len(SIMULATED_MCP_TOOLS)} tools")
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": SIMULATED_MCP_TOOLS, "nextCursor": ""},
            }

        if method == "tools/call":
            tool_name = str(params.get("name", ""))
            args = params.get("arguments", {})
            self._expire()
            self.log(f"[ESP32 MCP <-] tools/call (id={req_id}) name={tool_name}")
            try:
                self._validate(tool_name, args)
                out, is_error = self._dispatch_tool(tool_name, args)
            except (TypeError, ValueError, OverflowError) as exc:
                out, is_error = str(exc), True
            out_text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
            self.log(f"[ESP32 MCP ->] result (id={req_id}, isError={is_error}): {out_text}")
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": out_text}],
                    "isError": is_error,
                },
            }

        self.log(f"\n[ESP32 MCP <-] unknown method={method!r} (id={req_id})")
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    @staticmethod
    def _validate(name, args):
        tool = next((t for t in SIMULATED_MCP_TOOLS if t["name"] == name), None)
        if not tool or not isinstance(args, dict):
            raise ValueError("Unknown tool or invalid arguments")
        schema = tool["inputSchema"]
        for key in schema.get("required", []):
            if key not in args:
                raise ValueError("Missing " + key)
        for key, value in args.items():
            prop = schema.get("properties", {}).get(key)
            if not prop or type(value) != {"integer": int, "string": str, "boolean": bool}.get(prop["type"]):
                raise ValueError("Invalid field " + key)
            if "enum" in prop and (value.lower() if key == "unit_type" else value) not in prop["enum"]:
                raise ValueError("Invalid " + key)
            if type(value) is int and not prop.get("minimum", value) <= value <= prop.get("maximum", value):
                raise ValueError("Out of range " + key)

    def _dispatch_tool(self, tool_name: str, args: dict[str, Any]) -> tuple[Any, bool]:
        s = self.state

        if tool_name in ("self.get_device_status", "self.board.get_status"):
            return (
                {
                    "audio_speaker": {"volume": s["volume"], "muted": s["muted"]},
                    "screen": {"brightness": s["brightness"], "theme": s["theme"]},
                    "battery": {"percent": s["battery_pct"], "charging": True},
                    "network": {"wifi_ssid": s["wifi_ssid"], "rssi_dbm": s["wifi_rssi"]},
                    "sleep_mode": s["sleep_mode"],
                    "chip_temp_c": s["chip_temp_c"],
                    "uptime_s": self._uptime_s(),
                },
                False,
            )

        if tool_name in ("self.board.set_volume", "self.audio_speaker.set_volume"):
            old_val = s["volume"]
            new_val = max(0, min(100, int(args.get("volume", old_val))))
            s["volume"] = new_val
            self.log(f"[ESP32 STATE] volume: {old_val}% -> {new_val}%")
            return {"ok": True, "volume": new_val}, False

        if tool_name in ("self.board.set_brightness", "self.screen.set_brightness"):
            old_val = s["brightness"]
            new_val = max(5, min(100, int(args.get("brightness", old_val))))
            s["brightness"] = new_val
            self.log(f"[ESP32 STATE] brightness: {old_val}% -> {new_val}%")
            return {"ok": True, "brightness": new_val}, False

        if tool_name == "self.board.set_mute":
            old_val = s["muted"]
            new_val = bool(args.get("mute", not old_val))
            s["muted"] = new_val
            self.log(f"[ESP32 STATE] muted: {old_val} -> {new_val}")
            return {"ok": True, "muted": new_val}, False

        if tool_name == "self.screen.set_theme":
            old_val = s["theme"]
            new_val = str(args.get("theme", old_val)).lower()
            if new_val not in ("light", "dark"):
                return f"Invalid theme: {new_val} (expected 'light' or 'dark')", True
            s["theme"] = new_val
            self.log(f"[ESP32 STATE] theme: {old_val} -> {new_val}")
            return {"ok": True, "theme": new_val}, False

        if tool_name in ("self.board.set_sleep_mode", "self.board.sleep"):
            old_val = s["sleep_mode"]
            if "wake" in args:
                new_val = not bool(args["wake"])
            else:
                new_val = bool(args.get("enable", True))
            s["sleep_mode"] = new_val
            self.log(f"[ESP32 STATE] sleep_mode: {old_val} -> {new_val}")
            return {"ok": True, "sleep_mode": new_val}, False

        if tool_name == "self.system.reconfigure_wifi":
            s["wifi_reconfig_pending"] = True
            self.log("[ESP32 STATE] wifi_reconfig_pending=True (giả lập vào chế độ cấu hình Wi-Fi AP)")
            return {"ok": True, "status": "entering_wifi_config_ap"}, False

        self._seq = (self._seq + 1) % 256
        if not self.online:
            if tool_name == "stm32_read_sensors":
                return {"link_state": 5, "active_channel_count": 0, "channels": []}, False
            return {"success": False, "status": 6, "result_msg": "STM32 offline"}, True
        if tool_name == "stm32_read_sensors":
            return self._sample_live_sensors(), False

        if tool_name == "stm32_get_faults":
            return {"fault_count": len(s["faults"]), "faults": s["faults"]}, False

        if tool_name == "stm32_config_channel":
            ch_id = args["channel_id"]
            mode = args.get("apply_mode", "proposal")
            p = s["last_proposal"]
            if p and p["status"] == "PENDING":
                return {"success": False, "status": 4, "result_code": 6, "error": "Busy"}, True
            cfg = channel_config(args)
            if ch_id in (7, 8) and cfg["is_enabled"] and s["channels_config"].get(15-ch_id, {}).get("is_enabled"):
                return {"success": False, "result_code": 0x10, "error": "PA5 pin conflict"}, True
            reply = {"success": True, "apply_mode": mode, "channel_id": ch_id, "sequence_id": self._seq,
                     "pending_confirmation": mode == "proposal", "applied": mode == "direct"}
            if mode == "direct":
                self._apply(cfg)
                reply.update(status=3, result_code=0, result_msg="Applied", nvs_flushed=args.get("flush_nvs", True))
            else:
                s["last_proposal"] = {"channel_id": ch_id, "status": "PENDING", "config": cfg,
                                      "sequence_id": self._seq, "deadline": self.clock() + 60}
                reply.update(status_code=0, message="Proposal sent to STM32 LCD. Waiting up to 60s for ENTER or BACK.")
            return reply, False

        if tool_name == "stm32_get_channel_config":
            ch_id = args["channel_id"]
            cfg = s["channels_config"].get(ch_id)
            if not cfg:
                cfg = {"channel_id": ch_id, "is_enabled": False, "interface_mode": 0,
                       "interface_mode_name": "disabled", "sample_interval_ms": 0, "metric_type": 0,
                       "metric_type_name": "none", "unit_type": 0, "unit_type_name": "c",
                       "calib_type": 0, "calib_type_name": "none"}
            return dict(cfg, success=True, sequence_id=self._seq), False

        if tool_name == "stm32_set_pin":
            current_pin = str(args.get("current_pin", ""))
            new_pin = str(args.get("new_pin", ""))
            if current_pin != s["pin"]:
                return {"success": False, "error": "Current PIN mismatch"}, True
            if not (new_pin.isdigit() and 4 <= len(new_pin) <= 6):
                return {"success": False, "error": "new_pin must be 4-6 digits"}, True
            s["pin"] = new_pin
            self.log("[ESP32 STATE] STM32 menu PIN updated")
            return {"success": True, "sequence_id": self._seq, "status": 2,
                    "result_code": 0, "result_msg": "PIN updated"}, False

        if tool_name == "stm32_control_datalogger":
            action = str(args.get("action", "")).strip().lower()
            ch_id = args.get("param_int", 0)
            resp = {"success": True, "sequence_id": self._seq, "status": 2, "result_code": 0, "result_msg": "OK"}
            if action == "ping":
                resp["result_msg"] = "PONG"
            elif action == "read_channel":
                cfg = s["channels_config"].get(ch_id)
                if not cfg or not cfg["is_enabled"]:
                    return "No active channel", True
                status, value = self._sample(ch_id, cfg)
                resp.update(result_code=status, result_msg=f"CH{ch_id}={value:.2f} ST={status}")
            elif action in ("set_logging", "set_backlight"):
                if ch_id not in (0, 1):
                    return "Expected 0 or 1", True
                if action == "set_logging":
                    interval = number(args.get("param_float", 0))
                    s["interval_s"] = int(interval) / 1000 if interval > 0 else 1
                s["logging_active" if action == "set_logging" else "stm32_backlight"] = bool(ch_id)
            elif action == "clear_faults":
                s["faults"] = []
                s["rs485_ok"] = True
                self.log("[ESP32 STATE] STM32 faults cleared (rs485_ok=True)")
            elif action == "inject_fault":
                code = int(args.get("param_int", 4097))
                op = str(args.get("param_str", "set")).strip().lower()
                if op == "clear":
                    s["faults"] = [f for f in s["faults"] if f.get("code") != code]
                else:
                    s["faults"].append({"code": code, "code_hex": hex(code), "severity": "CRITICAL"})
            elif action == "reset_mcu":
                s["mcu_reset_count"] += 1
                s["last_proposal"] = None
                self.started_at = self.clock()
                self._samples.clear()
                s["faults"] = []
                s["rs485_ok"] = True
                self.log(f"[ESP32 STATE] STM32 reset_mcu executed (count={s['mcu_reset_count']})")
            elif action == "disable_channel":
                ch_id = int(args.get("param_int", 0))
                if not 1 <= ch_id <= 17:
                    return "Invalid or reserved channel", True
                if ch_id in s["channels_config"]:
                    s["channels_config"][ch_id]["is_enabled"] = False
                s["config_version"] += 1
            elif action == "get_channel_config":
                if not 1 <= ch_id <= 18:
                    return "Invalid channel", True
                resp["result_msg"] = f"CH{ch_id} CONFIG"
            elif action == "factory_reset":
                s["channels_config"] = profile_channels("bkit")
                s["last_proposal"] = None
                self._samples.clear()
                s["config_version"] += 1
            elif action == "get_config_version":
                count = sum(c["is_enabled"] for c in s["channels_config"].values())
                version = s["config_version"]
                resp.update(result_code=version, result_msg=f"VER={version} ACT={count} DIRTY=0")
            elif action == "flush_config_nvs":
                resp["result_msg"] = "Flushed"
            elif action in ("set_output", "get_output_state"):
                if ch_id not in s["outputs"]:
                    return "Invalid output channel", True
                if action == "set_output":
                    s["outputs"][ch_id] = (number(args.get("param_float", 0)) > 0.5 or
                                           args.get("param_str") in ("1", "on", "ON", "true"))
                else:
                    value = int(s["outputs"][ch_id])
                    resp.update(result_code=value, result_msg=f"CH{ch_id} OUT={value}")
            else:
                return f"Unsupported STM32 action: {action}", True
            return resp, False

        return f"Unknown MCP tool: {tool_name}", True
