(() => {
  const TAB_TITLES = {
    overview: ["Tổng quan & Giám sát Cảm biến", "Giám sát ESP32-S3, STM32F407 Datalogger (Zephyr) và trợ lý giọng nói AI"],
    devices: ["Thiết bị ESP32 & MCP Tools", "Danh sách kết nối WebSocket trực tiếp và thực thi MCP JSON-RPC 2.0"],
    chat: ["AI Chat & Lịch sử hội thoại", "Trò chuyện trực tiếp qua Web UI hoặc xem lại hội thoại các thiết bị"],
    docs: ["Quản lý Tài liệu & Hybrid RAG", "Tải lên datasheet, xem trước Markdown và cấu hình tìm kiếm"],
    settings: ["Cấu hình Runtime & Nhật ký Live", "Điều chỉnh giọng đọc TTS, fallback LLM và theo dõi sự kiện realtime"],
  };

  const state = {
    overview: null,
    devices: [],
    selectedDeviceId: "",
    activeChatSession: "web-console",
    events: [],
    pollTimer: null,
    sse: null,
  };

  const $ = (id) => document.getElementById(id);

  async function apiJson(url, options = {}) {
    const resp = await fetch(url, options);
    const text = await resp.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { detail: text };
    }
    if (!resp.ok) {
      throw new Error(data.detail || `HTTP ${resp.status}`);
    }
    return data;
  }

  function formatDuration(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    if (h > 0) return `${h}h ${m}m ${r}s`;
    if (m > 0) return `${m}m ${r}s`;
    return `${r}s`;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");
  }

  // Tab navigation
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
      const [title, sub] = TAB_TITLES[tab] || ["Dashboard", ""];
      $("page-title").textContent = title;
      $("page-subtitle").textContent = sub;
      if (tab === "chat") loadHistorySessions();
      if (tab === "docs") loadDocsList();
    });
  });

  function currentSessionId() {
    return $("global-device-select").value || state.selectedDeviceId || "";
  }

  function renderDeviceSelectors() {
    const devices = state.devices || [];
    const prev = state.selectedDeviceId;
    const validIds = new Set(devices.map((d) => d.session_id));
    if (!validIds.has(state.selectedDeviceId)) {
      state.selectedDeviceId = devices.length ? devices[0].session_id : "";
    }

    const buildOpts = (emptyLabel) => {
      if (!devices.length) return `<option value="">${emptyLabel}</option>`;
      return devices
        .map(
          (d) =>
            `<option value="${escapeHtml(d.session_id)}">${escapeHtml(d.device_id)} (${escapeHtml(
              d.session_id.slice(0, 8)
            )}) · ${d.tool_count} tools</option>`
        )
        .join("");
    };

    $("global-device-select").innerHTML = buildOpts("-- Chưa có ESP32 online --");
    $("mcp-device-select").innerHTML = buildOpts("-- Chưa có ESP32 online --");
    $("chat-mcp-device").innerHTML = `<option value="">Không gắn MCP thiết bị</option>` + (devices.length ? buildOpts("") : "");

    if (state.selectedDeviceId) {
      $("global-device-select").value = state.selectedDeviceId;
      $("mcp-device-select").value = state.selectedDeviceId;
      if (!prev && devices.length) {
        $("chat-mcp-device").value = state.selectedDeviceId;
      }
    }
    renderMcpToolOptions();
  }

  function renderMcpToolOptions() {
    const sid = $("mcp-device-select").value || currentSessionId();
    const dev = state.devices.find((d) => d.session_id === sid);
    const select = $("mcp-tool-select");
    if (!dev || !dev.tools.length) {
      select.innerHTML = `<option value="">-- Không có MCP tool --</option>`;
      $("mcp-tool-desc").textContent = dev ? "Thiết bị chưa bật hoặc chưa có MCP tools." : "Chọn thiết bị để xem danh sách MCP tool.";
      return;
    }
    const prevTool = select.value;
    select.innerHTML = dev.tools
      .map((t) => `<option value="${escapeHtml(t.original_name)}">${escapeHtml(t.original_name)}</option>`)
      .join("");
    if (dev.tools.some((t) => t.original_name === prevTool)) {
      select.value = prevTool;
    }
    updateToolTemplate();
  }

  function updateToolTemplate() {
    const sid = $("mcp-device-select").value || currentSessionId();
    const dev = state.devices.find((d) => d.session_id === sid);
    const toolName = $("mcp-tool-select").value;
    const tool = dev?.tools.find((t) => t.original_name === toolName);
    if (!tool) return;
    $("mcp-tool-desc").textContent = tool.description || tool.original_name;

    const props = tool.input_schema?.properties || {};
    const template = {};
    for (const [key, spec] of Object.entries(props)) {
      if (Array.isArray(spec.enum) && spec.enum.length) template[key] = spec.enum[0];
      else if (spec.type === "integer" || spec.type === "number") template[key] = spec.minimum ?? 50;
      else if (spec.type === "boolean") template[key] = true;
      else template[key] = "";
    }
    $("mcp-args-input").value = JSON.stringify(template, null, 2);
  }

  function renderOverview(data) {
    state.overview = data;
    state.devices = data.devices || [];

    $("sidebar-uptime").textContent = `Uptime: ${formatDuration(data.uptime_s)}`;
    $("kpi-devices").textContent = String(data.active_devices);
    const totalTurns = state.devices.reduce((acc, d) => acc + (d.turn_count || 0), 0);
    $("kpi-devices-meta").textContent = `${totalTurns} lượt hỏi thoại trong phiên`;

    $("kpi-llm").textContent = data.llm.provider.toUpperCase();
    $("kpi-llm-meta").textContent = `${data.llm.model_chain[0] || "--"} · ${data.llm.api_key_count} key`;

    $("kpi-tts").textContent = data.tts.provider.toUpperCase();
    $("kpi-tts-meta").textContent = `Gain ${data.tts.gain}x · Speed ${data.tts.piper_length_scale}`;

    const modeLabel = data.llm.rag_enabled
      ? "Hybrid RAG"
      : data.llm.full_context_docs_enabled
      ? "Full-Context"
      : "Tắt tài liệu";
    $("kpi-docs").textContent = modeLabel;
    $("kpi-docs-meta").textContent = `${data.docs.md_files} file .md · ${data.rag.chunk_count} chunks`;

    $("lan-ip-badge").textContent = `LAN: ${data.lan_ip}`;
    $("ep-ws-url").textContent = data.ws_url;
    $("ep-ota-url").textContent = data.ota_url;

    renderDeviceSelectors();
    renderDevicesTable();
    renderSettingsPanel(data);
  }

  function renderDevicesTable() {
    const tbody = $("devices-tbody");
    $("devices-count-label").textContent = `${state.devices.length} thiết bị`;
    if (!state.devices.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">Chưa có ESP32 nào kết nối tới /datalogger-host/v1/.</td></tr>`;
      return;
    }
    tbody.innerHTML = state.devices
      .map((d) => {
        const mcpBadge = d.mcp_ready
          ? `<span class="badge badge-ok">Ready (${d.tool_count})</span>`
          : d.mcp_enabled
          ? `<span class="badge badge-warn">Đang dò...</span>`
          : `<span class="badge">Tắt</span>`;
        const stmBadge = d.stm32_degraded
          ? `<span class="badge badge-danger">Degraded</span>`
          : `<span class="badge badge-ok">Bình thường</span>`;
        const lastInfo = d.last_stt ? `User: ${d.last_stt}<br>AI: ${d.last_reply}` : "Chưa có";
        return `<tr>
          <td><strong>${escapeHtml(d.device_id)}</strong></td>
          <td><code>${escapeHtml(d.session_id.slice(0, 12))}...</code></td>
          <td>${escapeHtml(d.client_ip)}<br><span class="muted-note">${formatDuration(d.uptime_s)}</span></td>
          <td>${mcpBadge}</td>
          <td>${stmBadge}</td>
          <td class="muted-note">${escapeHtml(lastInfo)}</td>
        </tr>`;
      })
      .join("");
  }

  function renderSettingsPanel(data) {
    $("set-tts-provider").value = data.tts.provider;
    $("set-tts-gain").value = data.tts.gain;
    $("lbl-set-gain").textContent = Number(data.tts.gain).toFixed(2);
    $("set-piper-scale").value = data.tts.piper_length_scale;
    $("lbl-set-scale").textContent = Number(data.tts.piper_length_scale).toFixed(2);
    $("set-full-context").checked = Boolean(data.llm.full_context_docs_enabled);
    $("set-rag-enabled").checked = Boolean(data.llm.rag_enabled);

    $("llm-chain-box").innerHTML = (data.llm.model_chain || [])
      .map((m, i) => `<span class="badge ${i === 0 ? "badge-ok" : ""}">${i + 1}. ${escapeHtml(m)}</span>`)
      .join("");

    const cds = data.llm.cooldowns || [];
    $("llm-cooldowns-box").innerHTML = cds.length
      ? cds
          .map(
            (c) =>
              `<div class="badge badge-warn">${escapeHtml(c.model)} (${escapeHtml(c.key_tag)}): còn ${c.remaining_s}s</div>`
          )
          .join(" ")
      : "Không có model nào đang cooldown.";
  }

  async function refreshOverview() {
    try {
      const data = await apiJson("/api/overview");
      renderOverview(data);
    } catch (err) {
      console.error("Overview error:", err);
    }
  }

  async function invokeMcp(toolName, args = {}, targetBoxId = "quick-control-output") {
    const sid = currentSessionId();
    if (!sid) {
      $(targetBoxId).textContent = "Lỗi: Chưa có thiết bị ESP32 nào đang kết nối.";
      return null;
    }
    try {
      const res = await apiJson(`/api/devices/${encodeURIComponent(sid)}/mcp/call`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tool_name: toolName, arguments: args }),
      });
      if (targetBoxId === "mcp-result-box") {
        $("mcp-elapsed-badge").textContent = `${res.elapsed_ms} ms`;
      }
      $(targetBoxId).textContent = JSON.stringify(res.parsed ?? res.result, null, 2);
      return res;
    } catch (err) {
      $(targetBoxId).textContent = `Lỗi MCP: ${err.message}`;
      return null;
    }
  }

  async function readSensorsNow() {
    const res = await invokeMcp("stm32_read_sensors", {}, "quick-control-output");
    if (!res) return;
    const p = res.parsed || {};
    const ch = p.channels || {};
    $("val-temp").textContent = `${p.temperature_c ?? p.temp ?? "--"} °C`;
    $("val-hum").textContent = `${p.humidity_pct ?? p.hum ?? "--"} %`;
    $("val-volt").textContent = `${p.supply_voltage_v ?? "--"} V`;
    $("val-ph").textContent = `${ch.pH ?? "--"}`;
    $("val-tss").textContent = `${ch.TSS_mgL ?? "--"} mg/L`;
    $("val-flow").textContent = `${ch.Flow_m3h ?? "--"} m³/h`;
    $("val-records").textContent = `${p.records_stored ?? "--"}`;
    $("val-rs485").textContent = p.rs485_ok === false ? "Mất kết nối" : "Ổn định";
    $("sensor-updated-at").textContent = `Cập nhật lúc ${new Date().toLocaleTimeString()} (${res.elapsed_ms} ms)`;
  }

  // Overview & Quick control bindings
  $("global-device-select").addEventListener("change", (e) => {
    state.selectedDeviceId = e.target.value;
    $("mcp-device-select").value = state.selectedDeviceId;
    renderMcpToolOptions();
  });
  $("mcp-device-select").addEventListener("change", renderMcpToolOptions);
  $("mcp-tool-select").addEventListener("change", updateToolTemplate);

  $("btn-refresh-all").addEventListener("click", refreshOverview);
  $("btn-read-sensors").addEventListener("click", readSensorsNow);
  $("chk-auto-poll").addEventListener("change", (e) => {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = e.target.checked ? setInterval(readSensorsNow, 5000) : null;
    if (e.target.checked) readSensorsNow();
  });

  $("rng-volume").addEventListener("input", (e) => ($("lbl-volume").textContent = `${e.target.value}%`));
  $("rng-brightness").addEventListener("input", (e) => ($("lbl-brightness").textContent = `${e.target.value}%`));
  $("btn-set-volume").addEventListener("click", () => invokeMcp("self.board.set_volume", { volume: Number($("rng-volume").value) }));
  $("btn-set-brightness").addEventListener("click", () => invokeMcp("self.board.set_brightness", { brightness: Number($("rng-brightness").value) }));
  $("btn-read-status").addEventListener("click", () => invokeMcp("self.board.get_status", {}));
  $("btn-mute-on").addEventListener("click", () => invokeMcp("self.board.set_mute", { mute: true }));
  $("btn-mute-off").addEventListener("click", () => invokeMcp("self.board.set_mute", { mute: false }));
  $("btn-theme-dark").addEventListener("click", () => invokeMcp("self.screen.set_theme", { theme: "dark" }));
  $("btn-theme-light").addEventListener("click", () => invokeMcp("self.screen.set_theme", { theme: "light" }));
  $("btn-start-log").addEventListener("click", () => invokeMcp("stm32_control_datalogger", { action: "start_log" }));
  $("btn-stop-log").addEventListener("click", () => invokeMcp("stm32_control_datalogger", { action: "stop_log" }));
  $("btn-check-faults").addEventListener("click", () => invokeMcp("stm32_get_faults", {}));
  $("btn-clear-faults").addEventListener("click", () => invokeMcp("stm32_control_datalogger", { action: "clear_faults" }));

  $("btn-run-mcp").addEventListener("click", async () => {
    const sid = $("mcp-device-select").value;
    const toolName = $("mcp-tool-select").value;
    if (!sid || !toolName) return;
    let args = {};
    try {
      args = JSON.parse($("mcp-args-input").value || "{}");
    } catch (err) {
      $("mcp-result-box").textContent = `JSON tham số không hợp lệ: ${err.message}`;
      return;
    }
    state.selectedDeviceId = sid;
    await invokeMcp(toolName, args, "mcp-result-box");
  });

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = $(btn.dataset.copy);
      if (!target) return;
      await navigator.clipboard?.writeText(target.textContent);
      const old = btn.textContent;
      btn.textContent = "Đã chép";
      setTimeout(() => (btn.textContent = old), 1200);
    });
  });

  // Chat & History
  async function loadHistorySessions() {
    try {
      const data = await apiJson("/api/history");
      const list = $("history-session-list");
      const sessions = data.sessions || [];
      if (!sessions.length) {
        list.innerHTML = `<div class="empty-cell">Chưa có lịch sử hội thoại nào.</div>`;
        return;
      }
      list.innerHTML = sessions
        .map(
          (s) => `<button class="history-item ${s.session_id === state.activeChatSession ? "active" : ""}" data-sid="${escapeHtml(
            s.session_id
          )}">
            <div class="h-title">${escapeHtml(s.session_id)} (${s.message_count})</div>
            <div class="h-preview">${escapeHtml(s.preview)}</div>
          </button>`
        )
        .join("");
      list.querySelectorAll(".history-item").forEach((item) => {
        item.addEventListener("click", () => loadChatMessages(item.dataset.sid));
      });
    } catch (err) {
      console.error("Load history failed:", err);
    }
  }

  async function loadChatMessages(sessionId) {
    state.activeChatSession = sessionId || "web-console";
    $("chat-session-label").textContent = `Phiên: ${state.activeChatSession}`;
    const box = $("chat-messages");
    try {
      const data = await apiJson(`/api/history/${encodeURIComponent(state.activeChatSession)}`);
      const msgs = data.messages || [];
      if (!msgs.length) {
        box.innerHTML = `<div class="empty-cell">Phiên "${escapeHtml(state.activeChatSession)}" chưa có tin nhắn nào.</div>`;
      } else {
        box.innerHTML = msgs
          .map(
            (m) => `<div class="chat-bubble ${m.role === "user" ? "user" : "assistant"}">${escapeHtml(
              m.content
            )}<span class="chat-time">${escapeHtml(m.timestamp || "")}</span></div>`
          )
          .join("");
        box.scrollTop = box.scrollHeight;
      }
      loadHistorySessions();
    } catch (err) {
      box.innerHTML = `<div class="empty-cell">Lỗi tải lịch sử: ${escapeHtml(err.message)}</div>`;
    }
  }

  $("btn-refresh-history").addEventListener("click", loadHistorySessions);
  $("btn-clear-history").addEventListener("click", async () => {
    await apiJson(`/api/history/${encodeURIComponent(state.activeChatSession)}`, { method: "DELETE" });
    await loadChatMessages(state.activeChatSession);
  });

  $("chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("chat-input");
    const msg = input.value.trim();
    if (!msg) return;
    input.value = "";
    const btn = $("btn-send-chat");
    btn.disabled = true;
    btn.textContent = "Đang hỏi...";
    try {
      await apiJson("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: state.activeChatSession,
          message: msg,
          device_session_id: $("chat-mcp-device").value || null,
        }),
      });
      await loadChatMessages(state.activeChatSession);
    } catch (err) {
      alert(`Lỗi AI Chat: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "Gửi";
    }
  });

  // Docs & RAG
  async function loadDocsList() {
    try {
      const data = await apiJson("/tools/datasheet");
      const box = $("md-files-list");
      const files = data.md_files || [];
      if (!files.length) {
        box.innerHTML = `<div class="empty-cell">Chưa có file .md nào trong datasheet/md_files/.</div>`;
        return;
      }
      box.innerHTML = files
        .map(
          (f) => `<div class="doc-row">
            <div><strong>${escapeHtml(f.name)}</strong><div class="muted-note">${(f.size_bytes / 1024).toFixed(1)} KB · ${escapeHtml(
            f.modified_at
          )}</div></div>
            <div class="inline-actions">
              <button class="btn btn-sm btn-secondary view-md-btn" data-name="${escapeHtml(f.name)}">Xem</button>
              <button class="btn btn-sm btn-danger del-md-btn" data-name="${escapeHtml(f.name)}">Xóa</button>
            </div>
          </div>`
        )
        .join("");

      box.querySelectorAll(".view-md-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          const res = await apiJson(`/tools/datasheet/md/${encodeURIComponent(b.dataset.name)}`);
          $("md-preview-box").textContent = res.markdown;
        });
      });
      box.querySelectorAll(".del-md-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          await apiJson(`/tools/datasheet/md/${encodeURIComponent(b.dataset.name)}`, { method: "DELETE" });
          loadDocsList();
          refreshOverview();
        });
      });
    } catch (err) {
      console.error("Docs load error:", err);
    }
  }

  $("btn-refresh-docs").addEventListener("click", loadDocsList);
  $("upload-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fileInput = $("doc-file-input");
    if (!fileInput.files.length) return;
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    fd.append("auto_convert", $("chk-auto-convert").checked ? "true" : "false");
    fd.append("overwrite", $("chk-overwrite").checked ? "true" : "false");

    $("upload-status").textContent = "Đang tải lên và xử lý...";
    $("btn-upload-doc").disabled = true;
    try {
      const res = await apiJson("/api/docs/upload", { method: "POST", body: fd });
      $("upload-status").textContent = `Hoàn tất: ${res.status} (${res.filename})`;
      fileInput.value = "";
      loadDocsList();
      refreshOverview();
    } catch (err) {
      $("upload-status").textContent = `Lỗi upload: ${err.message}`;
    } finally {
      $("btn-upload-doc").disabled = false;
    }
  });

  $("btn-reindex-rag").addEventListener("click", async () => {
    $("rag-search-output").textContent = "Đang đánh chỉ mục lại RAG...";
    try {
      const res = await apiJson("/rag/reindex", { method: "POST" });
      $("rag-search-output").textContent = JSON.stringify(res, null, 2);
      refreshOverview();
    } catch (err) {
      $("rag-search-output").textContent = `Lỗi Reindex: ${err.message}`;
    }
  });

  $("btn-search-rag").addEventListener("click", async () => {
    const q = $("rag-query-input").value.trim();
    if (!q) return;
    try {
      const res = await apiJson(`/rag/search?q=${encodeURIComponent(q)}&top_k=4`);
      $("rag-search-output").textContent = JSON.stringify(res.results, null, 2);
    } catch (err) {
      $("rag-search-output").textContent = `Lỗi tìm kiếm: ${err.message}`;
    }
  });

  // Settings & Live SSE Logs
  $("set-tts-gain").addEventListener("input", (e) => ($("lbl-set-gain").textContent = Number(e.target.value).toFixed(2)));
  $("set-piper-scale").addEventListener("input", (e) => ($("lbl-set-scale").textContent = Number(e.target.value).toFixed(2)));

  $("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiJson("/api/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tts_provider: $("set-tts-provider").value,
          tts_gain: Number($("set-tts-gain").value),
          piper_length_scale: Number($("set-piper-scale").value),
          full_context_docs_enabled: $("set-full-context").checked,
          rag_enabled: $("set-rag-enabled").checked,
        }),
      });
      $("settings-save-msg").textContent = `Đã lưu cấu hình lúc ${new Date().toLocaleTimeString()}.`;
      refreshOverview();
    } catch (err) {
      $("settings-save-msg").textContent = `Lỗi lưu: ${err.message}`;
    }
  });

  $("btn-reset-cooldowns").addEventListener("click", async () => {
    await apiJson("/api/llm/reset-cooldowns", { method: "POST" });
    refreshOverview();
  });

  function renderLogs() {
    const filter = $("log-filter-select").value;
    const box = $("log-console");
    const filtered = state.events.filter((ev) => filter === "all" || ev.category === filter);
    box.innerHTML = filtered
      .map(
        (ev) => `<div class="log-line ${escapeHtml(ev.level)}">
          <span class="l-ts">${escapeHtml(ev.timestamp.split("T").pop())}</span>
          <span class="l-cat">[${escapeHtml(ev.category)}]</span>
          <span class="l-msg">${escapeHtml(ev.message)}</span>
        </div>`
      )
      .join("");
    box.scrollTop = box.scrollHeight;
  }

  $("log-filter-select").addEventListener("change", renderLogs);
  $("btn-clear-logs").addEventListener("click", () => {
    state.events = [];
    renderLogs();
  });

  function connectSSE() {
    if (state.sse) state.sse.close();
    const sse = new EventSource("/api/events");
    state.sse = sse;
    sse.onopen = () => {
      $("sse-dot").className = "pulse-dot online";
      $("sse-label").textContent = "SSE Realtime: Online";
    };
    sse.onmessage = (evt) => {
      try {
        const ev = JSON.parse(evt.data);
        if (!state.events.some((x) => x.id === ev.id)) {
          state.events.push(ev);
          if (state.events.length > 200) state.events.shift();
          renderLogs();
        }
        if (["device", "mcp", "voice", "stm32"].includes(ev.category)) {
          refreshOverview();
        }
      } catch {
        // ignore keepalive parse errors
      }
    };
    sse.onerror = () => {
      $("sse-dot").className = "pulse-dot offline";
      $("sse-label").textContent = "Đang kết nối lại SSE...";
    };
  }

  // Boot
  refreshOverview();
  loadChatMessages("web-console");
  connectSSE();
  setInterval(refreshOverview, 5000);
})();
