const BASE_URL = "http://localhost:8080";
let sessionId = null;
let isLoading = false;
let currentXHR = null;
let selectedKB = { id: "", name: "" };

const msgContainer = document.getElementById("messages");
const msgInput = document.getElementById("msgInput");
const sendBtn = document.getElementById("sendBtn");
const statusDot = document.getElementById("statusDot");
const statusText = document.getElementById("statusText");
const connectBtn = document.getElementById("connectBtn");
const errorBanner = document.getElementById("errorBanner");
const errorText = document.getElementById("errorText");
const kbSelect = document.getElementById("kbSelect");
const clearBtn = document.getElementById("clearBtn");
const emptyState = document.getElementById("emptyState");

const progressBar = document.getElementById("progressBar");
const statsBar = document.getElementById("statsBar");
const statInput = document.getElementById("statInput");
const statOutput = document.getElementById("statOutput");
const statTotal = document.getElementById("statTotal");
const statContext = document.getElementById("statContext");
const contextFill = document.getElementById("contextFill");
const statCompaction = document.getElementById("statCompaction");
const statCompactions = document.getElementById("statCompactions");

function setConnected(connected) {
  statusDot.className = "status-dot " + (connected ? "on" : "off");
  statusText.textContent = connected ? "Connected" : "Disconnected";
  connectBtn.innerHTML = connected
    ? '<span class="material-icons-round" style="font-size:16px">power_settings_new</span> Disconnect'
    : '<span class="material-icons-round" style="font-size:16px">power_settings_new</span> Connect';
  msgInput.disabled = !connected;
  sendBtn.disabled = !connected;
  kbSelect.disabled = !connected;
  clearBtn.disabled = !connected;
}

// --- Knowledge Base ---
async function loadKnowledgeBases() {
  try {
    const res = await fetch(`${BASE_URL}/knowledge-bases`);
    const data = await res.json();
    kbSelect.innerHTML = '<option value="">No Knowledge Base</option>';
    if (data.knowledge_bases) {
      for (const kb of data.knowledge_bases) {
        const opt = document.createElement("option");
        opt.value = kb.id;
        opt.textContent = kb.name || kb.id;
        opt.dataset.name = kb.name || kb.id;
        kbSelect.appendChild(opt);
      }
    }
  } catch (e) { console.error("KB load failed:", e); }
}

kbSelect.addEventListener("change", function () {
  const opt = kbSelect.options[kbSelect.selectedIndex];
  if (opt.value) {
    selectedKB = { id: opt.value, name: opt.dataset.name || opt.textContent };
    addMessage("system", `Knowledge Base selected: ${selectedKB.name}`);
  } else {
    selectedKB = { id: "", name: "" };
    addMessage("system", "Knowledge Base deselected.");
  }
});

// --- Connection ---
async function toggleConnection() {
  if (sessionId) {
    await fetch(`${BASE_URL}/sessions/${sessionId}`, { method: "DELETE" }).catch(() => {});
    sessionId = null;
    setConnected(false);
    addMessage("system", "Disconnected.");
  } else {
    try {
      const res = await fetch(`${BASE_URL}/sessions`, { method: "POST" });
      const data = await res.json();
      sessionId = data.session_id;
      setConnected(true);
      loadKnowledgeBases();
    } catch (e) {
      showError("Failed to connect: " + e.message);
    }
  }
}

// --- Clear Chat ---
function clearChat() {
  msgContainer.innerHTML = '';
  addMessage("system", "Chat cleared.");
}

// --- Sample Prompts ---
function useSample(btn) {
  const text = btn.querySelector("span:last-child").textContent;
  msgInput.value = text;
  msgInput.focus();
}

// --- Messages ---
function hideEmptyState() {
  const es = document.getElementById("emptyState");
  if (es) es.remove();
}

function addMessage(role, content) {
  // Only hide empty state for user/assistant messages, not system
  if (role !== "system") hideEmptyState();
  
  const wrapper = document.createElement("div");
  wrapper.className = "msg-row " + role;

  const label = document.createElement("span");
  label.className = "msg-label";
  const icons = { user: "person", assistant: "smart_toy", system: "info" };
  const names = { user: "You", assistant: "Agent", system: "System" };
  label.innerHTML = `<span class="material-icons-round">${icons[role]}</span> ${names[role]}`;

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble " + role;
  bubble.textContent = content || "Thinking...";
  if (!content) bubble.style.opacity = "0.5";

  wrapper.appendChild(label);
  wrapper.appendChild(bubble);
  msgContainer.appendChild(wrapper);
  msgContainer.scrollTop = msgContainer.scrollHeight;
  return bubble;
}

function updateMessage(bubble, content) {
  bubble.textContent = content;
  bubble.style.opacity = "1";
  msgContainer.scrollTop = msgContainer.scrollHeight;
}

function showError(msg) {
  errorText.textContent = msg;
  errorBanner.style.display = "flex";
  setTimeout(() => { errorBanner.style.display = "none"; }, 8000);
}
function dismissError() { errorBanner.style.display = "none"; }

function updateStats(usage) {
  statInput.textContent = usage.total_session_input.toLocaleString();
  statOutput.textContent = usage.total_session_output.toLocaleString();
  statTotal.textContent = usage.total_session_tokens.toLocaleString();
  const pct = usage.context_usage_pct || 0;
  statContext.textContent = pct + "%";
  contextFill.style.width = Math.min(pct, 100) + "%";
  // Color: green < 50%, yellow 50-75%, red > 75%
  if (pct > 75) contextFill.style.background = "var(--red)";
  else if (pct > 50) contextFill.style.background = "#f59e0b";
  else contextFill.style.background = "var(--green)";
  if (usage.compactions > 0) {
    statCompaction.style.display = "flex";
    statCompactions.textContent = usage.compactions;
  }
}

function showProgress() { progressBar.style.display = "flex"; }
function hideProgress() { progressBar.style.display = "none"; }

async function fetchStats() {
  if (!sessionId) return;
  try {
    const res = await fetch(`${BASE_URL}/stats/${sessionId}`);
    const data = await res.json();
    if (data.total_tokens !== undefined) {
      updateStats({
        total_session_input: data.total_input_tokens || 0,
        total_session_output: data.total_output_tokens || 0,
        total_session_tokens: data.total_tokens || 0,
        request_count: data.request_count || 0,
        compactions: data.compactions || 0,
        context_usage_pct: data.total_input_tokens ? Math.round(data.total_input_tokens / 2000) : 0,
      });
    }
  } catch {}
}

function parseSSEChunk(rawText, bubble) {
  const events = rawText.split(/\n\n/);
  for (const block of events) {
    if (!block.trim()) continue;
    let eventType = "message", eventData = "";
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) eventType = line.slice(6).trim();
      else if (line.startsWith("data:")) eventData = line.slice(5).trim();
    }
    if (!eventData) continue;
    try {
      const parsed = JSON.parse(eventData);
      if (eventType === "token" && parsed.accumulated) updateMessage(bubble, parsed.accumulated);
      else if (eventType === "text" && parsed.content) updateMessage(bubble, parsed.content);
      else if (eventType === "usage") updateStats(parsed);
      else if (eventType === "compaction") addMessage("system", parsed.message);
      else if (eventType === "error" && parsed.error) showError(parsed.error);
    } catch {}
  }
}

function sendMessage() {
  const text = msgInput.value.trim();
  if (!text || !sessionId || isLoading) return;
  msgInput.value = "";

  addMessage("user", text);
  const bubble = addMessage("assistant", "");

  isLoading = true;
  showProgress();
  sendBtn.innerHTML = '<span class="material-icons-round">stop</span>';
  sendBtn.classList.add("stop");
  sendBtn.onclick = stopGeneration;
  msgInput.disabled = true;

  const xhr = new XMLHttpRequest();
  currentXHR = xhr;
  let lastIndex = 0;

  xhr.open("POST", `${BASE_URL}/chat/${sessionId}`);
  xhr.setRequestHeader("Content-Type", "application/json");
  xhr.setRequestHeader("Accept", "text/event-stream");

  xhr.onprogress = function () {
    const newData = xhr.responseText.substring(lastIndex);
    lastIndex = xhr.responseText.length;
    if (newData) parseSSEChunk(newData, bubble);
  };
  xhr.onload = function () {
    const remaining = xhr.responseText.substring(lastIndex);
    if (remaining) parseSSEChunk(remaining, bubble);
    // Fallback: fetch stats directly in case SSE usage event was missed
    fetchStats();
    finishLoading();
  };
  xhr.onerror = function () {
    showError("Request failed");
    updateMessage(bubble, "Error: request failed");
    finishLoading();
  };
  xhr.ontimeout = function () { showError("Request timed out"); finishLoading(); };
  xhr.timeout = 300000;

  const payload = { message: text };
  if (selectedKB.id) { payload.kb_id = selectedKB.id; payload.kb_name = selectedKB.name; }
  xhr.send(JSON.stringify(payload));
}

function stopGeneration() {
  if (currentXHR) currentXHR.abort();
  finishLoading();
}

function finishLoading() {
  isLoading = false;
  currentXHR = null;
  hideProgress();
  sendBtn.innerHTML = '<span class="material-icons-round">send</span>';
  sendBtn.classList.remove("stop");
  sendBtn.onclick = sendMessage;
  msgInput.disabled = false;
  msgInput.focus();
}

// Auto-connect
toggleConnection();

// --- Settings ---
let settingsOpen = false;

function toggleSettings() {
  settingsOpen = !settingsOpen;
  document.getElementById("settingsPanel").style.display = settingsOpen ? "flex" : "none";
  document.getElementById("settingsOverlay").style.display = settingsOpen ? "block" : "none";
  if (settingsOpen) loadSettings();
}

async function loadSettings() {
  try {
    const res = await fetch(`${BASE_URL}/config`);
    const cfg = await res.json();
    document.getElementById("cfg-aws-region").value = (cfg.aws || {}).region || "";
    document.getElementById("cfg-aws-account").value = (cfg.aws || {}).account_id || "";
    document.getElementById("cfg-reasoning-model").value = (cfg.models || {}).reasoning_model_id || "";
    document.getElementById("cfg-vision-model").value = (cfg.models || {}).vision_model_id || "";
    document.getElementById("cfg-kb-model-arn").value = (cfg.models || {}).kb_model_arn || "";
    document.getElementById("cfg-max-tokens").value = (cfg.agent || {}).max_tokens || 32768;
    document.getElementById("cfg-thinking-budget").value = (cfg.agent || {}).thinking_budget_tokens || 10000;
    document.getElementById("cfg-read-timeout").value = (cfg.agent || {}).read_timeout || 120;
    document.getElementById("cfg-connect-timeout").value = (cfg.agent || {}).connect_timeout || 10;
    document.getElementById("cfg-max-retries").value = (cfg.agent || {}).max_retries || 2;
    document.getElementById("cfg-workspace-root").value = (cfg.workspace || {}).root || "~/agent-workspace";
    document.getElementById("cfg-server-host").value = (cfg.server || {}).host || "0.0.0.0";
    document.getElementById("cfg-server-port").value = (cfg.server || {}).port || 8080;
  } catch (e) { showError("Failed to load settings: " + e.message); }
}

async function saveSettings() {
  const cfg = {
    aws: { region: document.getElementById("cfg-aws-region").value, account_id: document.getElementById("cfg-aws-account").value },
    models: {
      reasoning_model_id: document.getElementById("cfg-reasoning-model").value,
      vision_model_id: document.getElementById("cfg-vision-model").value,
      kb_model_arn: document.getElementById("cfg-kb-model-arn").value,
    },
    agent: {
      max_tokens: parseInt(document.getElementById("cfg-max-tokens").value) || 32768,
      thinking_budget_tokens: parseInt(document.getElementById("cfg-thinking-budget").value) || 10000,
      read_timeout: parseInt(document.getElementById("cfg-read-timeout").value) || 120,
      connect_timeout: parseInt(document.getElementById("cfg-connect-timeout").value) || 10,
      max_retries: parseInt(document.getElementById("cfg-max-retries").value) || 2,
    },
    workspace: { root: document.getElementById("cfg-workspace-root").value },
    server: {
      host: document.getElementById("cfg-server-host").value,
      port: parseInt(document.getElementById("cfg-server-port").value) || 8080,
    },
  };
  try {
    const res = await fetch(`${BASE_URL}/config`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cfg),
    });
    const data = await res.json();
    if (data.status === "saved") {
      toggleSettings();
      addMessage("system", "Settings saved. Restart the app to apply changes.");
    } else {
      showError(data.error || "Failed to save");
    }
  } catch (e) { showError("Failed to save settings: " + e.message); }
}
