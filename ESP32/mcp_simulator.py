from dataclasses import dataclass, field
import json
import random
import time
from typing import Any, Callable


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
        "description": "Read real-time temperature, humidity, power supply, and industrial analog/RS485 sensor channels from STM32F407 Datalogger (Zephyr)",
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
                        "start_log",
                        "stop_log",
                        "set_interval",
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
                "unit_type": {"type": "string"},
                "calib_type": {"type": "string"},
                "scale_a": {"type": "string"},
                "offset_b": {"type": "string"},
                "modbus_slave_id": {"type": "integer"},
                "modbus_fc": {"type": "integer", "enum": [3, 4]},
                "modbus_reg_addr": {"type": "integer"},
                "modbus_reg_count": {"type": "integer", "enum": [1, 2]},
                "modbus_data_type": {"type": "integer"},
                "modbus_byte_swap": {"type": "integer"},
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
    started_at: float = field(default_factory=time.monotonic)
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
            "channels_config": {
                1: {
                    "channel_id": 1,
                    "is_enabled": True,
                    "interface_mode": "adc",
                    "sample_interval_ms": 1000,
                    "metric_type": "temperature",
                    "unit_type": "C",
                    "calib_type": "linear",
                    "adc": {"scale_a": "100.0", "offset_b": "0.0"},
                    "alarm_low": "0.0",
                    "alarm_high": "50.0",
                    "alarm_hysteresis": "1.0",
                }
            },
        }
    )

    def _uptime_s(self) -> int:
        return int(time.monotonic() - self.started_at)

    def format_state_summary(self) -> str:
        s = self.state
        return (
            f"Board(vol={s['volume']}%, bright={s['brightness']}%, mute={s['muted']}, "
            f"theme={s['theme']}, sleep={s['sleep_mode']}, bat={s['battery_pct']}%, "
            f"wifi={s['wifi_ssid']} {s['wifi_rssi']}dBm) | "
            f"STM32(T={s['temp_c']}C, H={s['humidity_pct']}%, V={s['supply_voltage_v']}V, "
            f"pH={s['ph']}, TSS={s['tss_mgl']}mg/L, Flow={s['flow_m3h']}m3/h, "
            f"log={s['logging_active']}/{s['interval_s']}s, records={s['records_stored']}, "
            f"faults={s['faults']})"
        )

    def toggle_simulated_fault(self) -> tuple[bool, dict[str, Any]]:
        """Toggle a simulated RS485/UART fault and return (fault_active, recovery_payload)."""
        if self.state["faults"]:
            self.state["faults"] = []
            self.state["rs485_ok"] = True
            self.log("[ESP32 STATE] Đã xóa lỗi giả lập STM32 (rs485_ok=True, faults=[])")
            return False, {}

        self.state["faults"] = [
            {
                "code": "E04_RS485_TIMEOUT",
                "severity": "warning",
                "detail": "Không nhận được phản hồi RS485 trên USART3 (PC10/PC11)",
            }
        ]
        self.state["rs485_ok"] = False
        self.log("[ESP32 STATE] Đã chèn lỗi giả lập STM32: E04_RS485_TIMEOUT")
        return True, {"stm32_recovery": "STM32 UART/RS485 timeout, đang phục hồi kết nối"}

    def resolve_pending_proposal(self, accepted: bool) -> dict[str, Any] | None:
        """Simulate ENTER (accepted=True) or BACK (accepted=False) for pending 0x13 proposal."""
        proposal = self.state.get("last_proposal")
        if not isinstance(proposal, dict) or proposal.get("status") != "PENDING":
            self.log("[ESP32 STATE] Không có proposal 0x13 nào đang chờ xác nhận.")
            return None
        ch_id = int(proposal["channel_id"])
        seq_id = int(self.state.get("config_version", 1)) + 20
        if accepted:
            self.state["channels_config"][ch_id] = proposal["config"]
            self.state["config_version"] += 1
            proposal["status"] = "ACCEPTED"
            self.log(f"[ESP32 STATE] STM32 CH{ch_id} proposal ACCEPTED (0x93)")
        else:
            proposal["status"] = "REJECTED"
            self.log(f"[ESP32 STATE] STM32 CH{ch_id} proposal REJECTED (0x93)")
        return {
            "stm32_proposal_result": {
                "channel_id": ch_id,
                "sequence_id": seq_id,
                "accepted": accepted,
                "status_code": 0 if accepted else 1,
                "message": "ACCEPTED" if accepted else "REJECTED",
            }
        }

    def _sample_live_sensors(self) -> dict[str, Any]:
        """Apply slight realistic drift to simulated STM32 telemetry on each read."""
        s = self.state
        s["temp_c"] = round(max(15.0, min(60.0, s["temp_c"] + random.uniform(-0.2, 0.2))), 1)
        s["humidity_pct"] = round(max(20.0, min(95.0, s["humidity_pct"] + random.uniform(-0.3, 0.3))), 1)
        s["ph"] = round(max(4.0, min(10.0, s["ph"] + random.uniform(-0.03, 0.03))), 2)
        s["tss_mgl"] = round(max(0.0, s["tss_mgl"] + random.uniform(-0.4, 0.4)), 1)
        s["flow_m3h"] = round(max(0.0, s["flow_m3h"] + random.uniform(-0.5, 0.5)), 1)
        if s["logging_active"]:
            s["records_stored"] += 1
        return {
            "temperature_c": s["temp_c"],
            "humidity_pct": s["humidity_pct"],
            "supply_voltage_v": s["supply_voltage_v"],
            "channels": {
                "pH": s["ph"],
                "TSS_mgL": s["tss_mgl"],
                "Flow_m3h": s["flow_m3h"],
            },
            "rs485_ok": s["rs485_ok"],
            "logging_active": s["logging_active"],
            "interval_s": s["interval_s"],
            "records_stored": s["records_stored"],
            "uptime_s": self._uptime_s(),
        }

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
            args = params.get("arguments") or {}
            self.log(
                f"\n[ESP32 MCP <-] tools/call (id={req_id}) name={tool_name} "
                f"args={json.dumps(args, ensure_ascii=False)}"
            )
            out, is_error = self._dispatch_tool(tool_name, args)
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

        if tool_name == "stm32_read_sensors":
            data = self._sample_live_sensors()
            self.log(
                f"[ESP32 STATE] STM32 telemetry: T={data['temperature_c']}C, "
                f"H={data['humidity_pct']}%, pH={data['channels']['pH']}, "
                f"TSS={data['channels']['TSS_mgL']}mg/L, Flow={data['channels']['Flow_m3h']}m3/h"
            )
            return data, False

        if tool_name == "stm32_get_faults":
            return {"fault_count": len(s["faults"]), "faults": s["faults"], "rs485_ok": s["rs485_ok"]}, False

        if tool_name == "stm32_config_channel":
            ch_id = int(args.get("channel_id", 0))
            if ch_id < 1 or ch_id > 17:
                return f"Invalid channel_id: {ch_id} (allowed 1..17)", True
            apply_mode = str(args.get("apply_mode", "proposal")).strip().lower()
            interface_mode = str(args.get("interface_mode", "adc")).strip().lower()
            cfg = {
                "channel_id": ch_id,
                "is_enabled": bool(args.get("is_enabled", True)),
                "interface_mode": interface_mode,
                "sample_interval_ms": max(50, min(60000, int(args.get("sample_interval_ms", 1000)))),
                "metric_type": str(args.get("metric_type", "voltage")),
                "unit_type": str(args.get("unit_type", "V")),
                "calib_type": str(args.get("calib_type", "auto")),
                "alarm_low": str(args.get("alarm_low", "0.0")),
                "alarm_high": str(args.get("alarm_high", "0.0")),
                "alarm_hysteresis": str(args.get("alarm_hysteresis", "0.0")),
            }
            if interface_mode == "rs485":
                cfg["modbus"] = {
                    "slave_id": int(args.get("modbus_slave_id", 1)),
                    "function_code": int(args.get("modbus_fc", 3)),
                    "register_addr": int(args.get("modbus_reg_addr", 0)),
                    "reg_count": int(args.get("modbus_reg_count", 1)),
                    "data_type": int(args.get("modbus_data_type", 0)),
                    "byte_swap_mode": int(args.get("modbus_byte_swap", 0)),
                    "scale_factor": str(args.get("modbus_scale", "1.0")),
                }
            else:
                cfg["adc"] = {
                    "scale_a": str(args.get("scale_a", "1.0")),
                    "offset_b": str(args.get("offset_b", "0.0")),
                }

            if apply_mode == "direct":
                s["channels_config"][ch_id] = cfg
                s["config_version"] += 1
                self.log(f"[ESP32 STATE] STM32 CH{ch_id} applied directly (0x10)")
                return {
                    "success": True,
                    "applied": True,
                    "pending_confirmation": False,
                    "channel_id": ch_id,
                    "flush_nvs": bool(args.get("flush_nvs", True)),
                    "config": cfg,
                }, False

            s["last_proposal"] = {"channel_id": ch_id, "status": "PENDING", "config": cfg}
            self.log(f"[ESP32 STATE] STM32 CH{ch_id} proposal sent to LCD (0x13, pending ENTER/BACK)")
            return {
                "success": True,
                "applied": False,
                "pending_confirmation": True,
                "channel_id": ch_id,
                "message": "Proposal displayed on STM32 LCD; waiting for ENTER/BACK confirmation (up to 60s).",
            }, False

        if tool_name == "stm32_get_channel_config":
            ch_id = int(args.get("channel_id", 0))
            if ch_id < 1 or ch_id > 18:
                return f"Invalid channel_id: {ch_id}", True
            cfg = s["channels_config"].get(ch_id)
            if cfg is None:
                return {
                    "channel_id": ch_id,
                    "is_enabled": False,
                    "interface_mode": "disabled",
                    "sample_interval_ms": 1000,
                }, False
            return cfg, False

        if tool_name == "stm32_set_pin":
            current_pin = str(args.get("current_pin", ""))
            new_pin = str(args.get("new_pin", ""))
            if current_pin != s["pin"]:
                return {"success": False, "error": "Current PIN mismatch"}, True
            if not (new_pin.isdigit() and 4 <= len(new_pin) <= 6):
                return {"success": False, "error": "new_pin must be 4-6 digits"}, True
            s["pin"] = new_pin
            self.log("[ESP32 STATE] STM32 menu PIN updated")
            return {"success": True, "source": 1, "status": 0}, False

        if tool_name == "stm32_control_datalogger":
            action = str(args.get("action", "")).strip().lower()
            extra: dict[str, Any] = {}
            if action == "ping":
                self.log("[ESP32 STATE] STM32 ping OK")
            elif action == "read_channel":
                ch_id = int(args.get("param_int", 1))
                extra = {"channel_id": ch_id, "status": 1, "value": s["temp_c"] if ch_id == 1 else 0.0}
            elif action == "start_log":
                s["logging_active"] = True
                self.log("[ESP32 STATE] STM32 logging_active: True")
            elif action == "stop_log":
                s["logging_active"] = False
                self.log("[ESP32 STATE] STM32 logging_active: False")
            elif action == "set_logging":
                s["logging_active"] = bool(int(args.get("param_int", 1)))
                self.log(f"[ESP32 STATE] STM32 logging_active: {s['logging_active']}")
            elif action == "set_backlight":
                s["stm32_backlight"] = bool(int(args.get("param_int", 1)))
                self.log(f"[ESP32 STATE] STM32 backlight: {s['stm32_backlight']}")
            elif action == "set_interval":
                old_int = s["interval_s"]
                new_int = max(1, int(args.get("param_int", old_int)))
                s["interval_s"] = new_int
                self.log(f"[ESP32 STATE] STM32 interval_s: {old_int}s -> {new_int}s")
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
                s["faults"] = []
                s["rs485_ok"] = True
                self.log(f"[ESP32 STATE] STM32 reset_mcu executed (count={s['mcu_reset_count']})")
            elif action == "disable_channel":
                ch_id = int(args.get("param_int", 0))
                if ch_id == 18:
                    return "Cannot disable CH18 (ESP32 UART link)", True
                if ch_id in s["channels_config"]:
                    s["channels_config"][ch_id]["is_enabled"] = False
                s["config_version"] += 1
            elif action == "get_channel_config":
                ch_id = int(args.get("param_int", 1))
                extra = {"channel_id": ch_id, "config": s["channels_config"].get(ch_id)}
            elif action == "factory_reset":
                s["channels_config"] = {}
                s["config_version"] += 1
            elif action == "get_config_version":
                extra = {
                    "config_version": s["config_version"],
                    "active_channels_count": sum(
                        1 for c in s["channels_config"].values() if c.get("is_enabled")
                    ),
                }
            elif action == "flush_config_nvs":
                extra = {"flushed": True}
            elif action == "set_output":
                ch_id = int(args.get("param_int", 12))
                if ch_id not in (12, 13, 14):
                    return f"Invalid output channel_id: {ch_id}", True
                val_str = str(args.get("param_str", "0")).strip().lower()
                s["outputs"][ch_id] = val_str in ("1", "on", "true")
                extra = {"channel_id": ch_id, "state": s["outputs"][ch_id]}
            elif action == "get_output_state":
                ch_id = int(args.get("param_int", 12))
                if ch_id not in (12, 13, 14):
                    return f"Invalid output channel_id: {ch_id}", True
                extra = {"channel_id": ch_id, "state": s["outputs"].get(ch_id, False)}
            else:
                return f"Unsupported STM32 action: {action}", True
            resp = {
                "ok": True,
                "status": 3,
                "result_code": 0,
                "action": action,
                "logging_active": s["logging_active"],
                "stm32_backlight": s["stm32_backlight"],
                "interval_s": s["interval_s"],
                "fault_count": len(s["faults"]),
                "mcu_reset_count": s["mcu_reset_count"],
            }
            resp.update(extra)
            return resp, False

        return f"Unknown MCP tool: {tool_name}", True
