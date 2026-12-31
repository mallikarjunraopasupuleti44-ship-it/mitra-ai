/**
 * MITRA 7 for Windows — Obsidian Aerospace/Horology Cockpit Application
 */
import { MitraCrystalRenderer } from "/crystal3d.js";
import { MitraVoice } from "/voice.js";

const PAGES = [
  { id: "home", label: "Home", icon: `<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/>` },
  { id: "assistant", label: "Assistant", icon: `<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>` },
  { id: "workspace", label: "Workspace", icon: `<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>` },
  { id: "automation", label: "Automation", icon: `<polyline points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>` },
  { id: "memory", label: "Memory", icon: `<path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>` },
  { id: "learning", label: "Learning", icon: `<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>` },
  { id: "settings", label: "Settings", icon: `<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>` },
];

const LANGUAGES = ["Match me", "English", "Telugu + English", "Telugu"];
const MODES = ["Automatic", "Friend", "Teacher", "Mentor", "Care", "Professional", "Jarvis"];
const TOPICS = ["Java", "Java loops", "Python", "Swift", "Arrays", "Git"];
const GFX_PROFILES = ["cinematic", "ultra", "balanced", "eco"];

// Safe storage wrapper (WebView2 html= / about:blank opaque origins throw SecurityError on localStorage)
const _memStore = {};
function storageGet(key, fallback = null) {
  try {
    const v = window.localStorage.getItem(key);
    return v === null ? fallback : v;
  } catch {
    return Object.prototype.hasOwnProperty.call(_memStore, key) ? _memStore[key] : fallback;
  }
}
function storageSet(key, value) {
  _memStore[key] = String(value);
  try {
    window.localStorage.setItem(key, String(value));
  } catch {}
}

function getQueryParam(name) {
  try {
    return new URLSearchParams(window.location.search || "").get(name);
  } catch {
    return null;
  }
}

const ui = {
  page: "home",
  navOpen: window.innerWidth > 640,
  typing: false,
  holdingTalk: false,
  immersive: false,
  mini: getQueryParam("mode") === "mini",
  activePreset: "orbit",
  showVoiceDiag: false,
  workspaceFilter: "",
  memoryFilter: "",
  selectedTopic: "Java loops",
  fps: 0,
  frameMs: 0,
  telemetry: null,
  permissions: null,
  apps: [],
  sapiVoices: [],
  gfx: loadGfxSettings(),
  accent: storageGet("mitra_accent", "cyan"),
  resultVisibleUntil: 0,
  streamingText: "",
  memorySearchResults: null,
  memoryCategoryFilter: "all",
  proactiveAlerts: [],
};

function loadGfxSettings() {
  const sysReduced = (() => {
    try { return window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches || false; } catch { return false; }
  })();
  let saved = {};
  try { saved = JSON.parse(storageGet("mitra_gfx", "{}") || "{}"); } catch { saved = {}; }
  return {
    quality: saved.quality || "cinematic",
    animationIntensity: saved.animationIntensity ?? 0.85,
    particleDensity: saved.particleDensity ?? 0.85,
    glowStrength: saved.glowStrength ?? 0.88,
    voiceSensitivity: saved.voiceSensitivity ?? 1.0,
    reduceMotion: saved.reduceMotion ?? sysReduced,
    highContrast: saved.highContrast ?? false,
  };
}
function saveGfxSettings() {
  storageSet("mitra_gfx", JSON.stringify(ui.gfx));
  applyGfxToRenderers();
}

let state = {
  turns: [], running: false, currentStage: null, allStages: [],
  activePlan: null, activeStepIndex: 0, activeMissionQuery: "",
  progressFraction: 0, outcomeTime: null, lastRunFailed: false,
  lastVerifiedEvent: "", lastError: "", timeline: [], review: null,
  project: "", projectName: "", selectedFile: null, files: [],
  undoMovesCount: 0, hasCodeRestore: false,
  language: "Match me", mode: "Automatic",
  directApps: true, autoOpen: true, useNotes: true,
  useOllama: false, ollamaModel: "", llmProvider: "ollama", cloudModel: "",
  apiKeys: { available: false, gemini: false, openai: false },
  voiceEngine: { enabled: false, live: false, phase: "off", modelSize: "tiny", language: "auto", ttsBackend: "sapi", level: 0 },
  tasks: [],
  ollama: { available: false, models: [] },
  context: { recentContext: [] }, notes: [], projects: [], aliases: [],
  audit: [], learningRecords: [], reminders: [],
  memories: [], memoryStatus: {}, suggestedPreferences: [],
  screenAwareness: { enabled: false }, proactive: { enabled: true, focusMode: false, history: [] },
  modelManager: { ollamaAvailable: false, profiles: [], installedManifests: [] },
  performance: { profile: "balanced", latencies: {} },
  hardware: {}, approvalHistory: [],
  userName: "", personalityTone: "Balanced", responseLength: "Concise",
  controlMode: "operator",
  executionMode: "background_first",
  connections: [],
  contactMappings: [],
  connectorOps: [],
  backgroundJobs: [],
  headlessBrowser: {},
  version: "7.0", schemaVersion: 2,
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function cardHeaderHtml(title, badgeText, badgeClass = "") {
  return `
    <div class="card-header">
      <span class="card-title-wrap"><span class="accent-bar"></span><span>${esc(title)}</span></span>
      ${badgeText !== undefined && badgeText !== null ? `<span class="card-badge ${badgeClass}">${esc(badgeText)}</span>` : ""}
    </div>
  `;
}

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 4000);
}

const isNativeShell = () => Boolean(window.pywebview?.api);

function getSessionToken() {
  const meta = document.querySelector('meta[name="mitra-session-token"]');
  return meta ? (meta.getAttribute("content") || "") : "";
}

async function api(path, body = null) {
  if (isNativeShell()) {
    const bridge = window.pywebview.api;
    if (path === "/api/health") return bridge.get_health();
    if (path === "/api/state") return bridge.get_state();
    if (path === "/api/telemetry") return bridge.get_telemetry();
    if (path === "/api/permissions") return bridge.get_permissions();
    if (path === "/api/apps") return bridge.get_apps();
    if (path === "/api/voices") return bridge.get_voices();
    if (path === "/api/voice/devices") return bridge.voice_list_devices();
    if (path === "/api/export") return bridge.get_export();
    if (path === "/api/command") return bridge.command(body.text, body.source || "typed");
    if (path === "/api/stop") return bridge.stop();
    if (path === "/api/emergency-stop") return bridge.emergency_stop();
    if (path === "/api/approve") return bridge.approve(Boolean(body.approved), body.edits || {}, body.approvalId || null);
    if (path === "/api/clear") return bridge.clear();
    if (path === "/api/select-file") return bridge.select_file(body.path || null);
    if (path === "/api/pick-folder") return bridge.pick_folder();
    if (path === "/api/preference") return bridge.set_preference(body.key, body.value);
    if (path === "/api/notes") return bridge.save_note(body.text, body.id ?? null);
    if (path === "/api/notes/delete") return bridge.delete_note(body.id);
    if (path === "/api/memory/search") return bridge.memory_search(body.query || "", body.category || null);
    if (path === "/api/memory/add") return bridge.memory_add(body.content || "", body.category || "long_term_fact");
    if (path === "/api/memory/delete") return bridge.memory_delete(body.id);
    if (path === "/api/memory/reset") return bridge.memory_reset(body.category || null);
    if (path === "/api/memory/export") return bridge.memory_export();
    if (path === "/api/feedback/approve") return bridge.feedback_approve(body.id);
    if (path === "/api/feedback/dismiss") return bridge.feedback_dismiss(body.id);
    if (path === "/api/models") return bridge.model_status();
    if (path === "/api/models/unload") return bridge.model_unload(body.tag || "");
    if (path === "/api/screen/status") return bridge.screen_status();
    if (path === "/api/screen/toggle") return bridge.screen_set_enabled(Boolean(body.enabled));
    if (path === "/api/proactive/config") return bridge.proactive_configure(body || {});
    if (path === "/api/profile") return bridge.set_resource_profile(body.profile || "balanced");
    if (path === "/api/control-mode") return bridge.set_control_mode(body.mode || "operator");
    if (path === "/api/execution-mode") return bridge.set_execution_mode(body.mode || "background_first");
    if (path === "/api/connections/connect") return bridge.conn_connect(body.appId, body.accountLabel, body.secrets || {}, body.metadata || {});
    if (path === "/api/connections/disconnect") return bridge.conn_disconnect(body.appId, body.revoke !== false);
    if (path === "/api/connections/contact/add") return bridge.conn_save_contact(body.appId || "whatsapp", body.displayName, body.address, body.note || "");
    if (path === "/api/connections/contact/delete") return bridge.conn_delete_contact(body.id);
    if (path === "/api/background/cancel") return bridge.bg_cancel(body.jobId);
    if (path === "/api/projects") return bridge.save_project(body.alias, body.path);
    if (path === "/api/projects/delete") return bridge.delete_project(body.id);
    if (path === "/api/aliases") return bridge.save_alias(body.phrase, body.command);
    if (path === "/api/aliases/delete") return bridge.delete_alias(body.id);
    if (path === "/api/audit/clear") return bridge.clear_audit();
    if (path === "/api/reminders/delete") return bridge.delete_reminder(body.id);
    if (path === "/api/tasks") return bridge.enqueue_task(body.title, body.goal, body.scheduleCron || "");
    if (path === "/api/tasks/action") return bridge.task_action(body.id, body.action);
    if (path === "/api/secrets") return bridge.set_api_key(body.provider, body.apiKey);
    if (path === "/api/native-voice/toggle") return bridge.toggle_native_voice(Boolean(body.enabled));
    if (path === "/api/native-voice/option") return bridge.set_voice_option(body.key, body.value);
    if (path === "/api/ollama/refresh") return bridge.refresh_ollama();
    if (path === "/api/startup") return bridge.set_startup(Boolean(body.enabled));
    if (path === "/api/speak") return bridge.speak(body.text, body.voice || "", body.rate || 0);
  }
  const tok = getSessionToken();
  const headers = {};
  if (tok) headers["X-MITRA-Token"] = tok;
  const opts = body !== null
    ? { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body) }
    : { method: "GET", headers };
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

async function sendCommand(text, source = "typed") {
  const q = (text || "").trim();
  if (!q) return;
  try {
    await api("/api/command", { text: q, source });
  } catch (err) {
    showToast(err.message);
  }
}

// Live HH:MM Digital Clock
function updateClock() {
  const el = $("topClock");
  if (!el) return;
  const now = new Date();
  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  el.textContent = `${hh}:${mm}`;
}
updateClock();
setInterval(updateClock, 15000);

// Voice Controller
const voice = new MitraVoice({
  onChange: () => {
    syncCrystalState();
    renderHeaderAndDock();
    if (ui.page === "home") renderSystemCoreCard();
    if (ui.page === "settings" && ui.showVoiceDiag) renderSettings();
  },
  onWake: () => {
    mainCrystal?.triggerWakePulse();
    miniCrystal?.triggerWakePulse();
  },
  onNotice: (msg) => showToast(msg),
  onCommand: (text) => sendCommand(text, "voice"),
});

// 3D Crystal Renderers (isolated in try/catch so graphics failures never block cockpit UI)
function createSafeCrystal(canvasId, opts) {
  const canvas = $(canvasId);
  if (!canvas || typeof MitraCrystalRenderer !== "function") return null;
  try {
    return new MitraCrystalRenderer(canvas, opts);
  } catch (err) {
    console.warn(`MITRA WebGL2 init skipped for #${canvasId}:`, err);
    return null;
  }
}

const mainCrystal = createSafeCrystal("crystalCanvas", {
  onStats: ({ fps, frameMs }) => {
    ui.fps = fps;
    ui.frameMs = frameMs;
    if (ui.page === "home") updateTelemetryReadout();
  },
  onTapCore: () => {
    if (!state.review && !state.running) voice.manual();
  },
});
const miniCrystal = createSafeCrystal("miniCrystalCanvas", {
  mini: true,
  onTapCore: () => voice.manual(),
});

function applyGfxToRenderers() {
  document.body.className = `theme-dark accent-${ui.accent}` + (ui.gfx.highContrast ? " high-contrast" : "");
  for (const r of [mainCrystal, miniCrystal]) {
    if (!r || r.failed) continue;
    r.quality = ui.gfx.quality;
    r.animationIntensity = ui.gfx.animationIntensity;
    r.particleDensity = ui.gfx.particleDensity;
    r.glowStrength = ui.gfx.glowStrength;
    r.voiceSensitivity = ui.gfx.voiceSensitivity;
    r.reduceMotion = ui.gfx.reduceMotion;
  }
}
applyGfxToRenderers();

function resolveVisualState() {
  if (state.running) return state.activeStepIndex > 0 ? "executing" : "processing";
  if (voice.phase === "error") return "error";
  if (voice.phase === "speaking") return "speaking";
  if (voice.phase === "processing" || voice.phase === "loading") return "processing";
  if (voice.phase === "detected") return "wakeDetected";
  if (voice.phase === "command" || voice.phase === "followUp") return "recording";
  if (voice.phase === "wake") return "wakeListening";
  if (Date.now() < ui.resultVisibleUntil) return state.lastRunFailed ? "error" : "success";
  return "idle";
}

function syncCrystalState() {
  const st = resolveVisualState();
  for (const r of [mainCrystal, miniCrystal]) {
    if (!r || r.failed) continue;
    r.state = st;
    r.progress = state.progressFraction || 0;
    r.micLive = voice.live;
    r.isSpeaking = voice.speaking;
  }
  const statusEl = $("miniStatus");
  if (statusEl) {
    statusEl.textContent = state.running
      ? (state.currentStage || "WORKING").toUpperCase()
      : (voice.partial || (voice.phase !== "off" ? voice.statusLabel : (state.lastVerifiedEvent || "READY"))).toUpperCase();
  }
}

// Continuous audio meter sync into crystal & horizontal voice capsule
function meterLoop() {
  requestAnimationFrame(meterLoop);
  const now = performance.now();
  const lvl = voice.speaking ? (0.35 + 0.30 * Math.abs(Math.sin(now * 0.012))) : voice.level;
  for (const r of [mainCrystal, miniCrystal]) {
    if (!r || r.failed) continue;
    r.micLevel = lvl;
    for (let i = 0; i < 24; i++) {
      r.levels[i] = voice.speaking
        ? Math.max(0.08, 0.55 * Math.abs(Math.sin(now * 0.01 + i * 0.6)))
        : voice.levels[i];
    }
  }
  const bars = document.querySelectorAll("#dockMeter span");
  if (bars.length) {
    const active = voice.live || voice.speaking;
    bars.forEach((b, i) => {
      const v = voice.speaking
        ? Math.abs(Math.sin(now * 0.012 + i * 0.45)) * 0.85
        : (active ? (voice.levels[i % 24] || 0) : 0.06 + 0.04 * Math.abs(Math.sin(now * 0.002 + i * 0.5)));
      b.style.height = `${Math.round(3 + v * 22)}px`;
    });
  }
}
meterLoop();

// PrecisionField ambient star/dot halo behind crystal
function drawPrecisionField() {
  const c = $("precisionField");
  if (!c) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = c.clientWidth, h = c.clientHeight;
  if (w < 10 || h < 10) return;
  c.width = w * dpr; c.height = h * dpr;
  const ctx = c.getContext("2d");
  ctx.scale(dpr, dpr);
  const r = Math.max(40, Math.min(w, h) * 0.43);
  const cx = w / 2, cy = h / 2;

  ctx.clearRect(0, 0, w, h);
  ctx.save();
  ctx.translate(cx, cy);

  // Subtle concentric calibration arcs
  ctx.strokeStyle = "rgba(82, 229, 255, 0.06)";
  ctx.lineWidth = 1;
  for (const mult of [0.85, 1.06, 1.24]) {
    ctx.beginPath();
    ctx.arc(0, 0, r * mult, 0, Math.PI * 2);
    ctx.stroke();
  }

  // Fibonacci dot field
  const alphaBoost = ui.gfx.highContrast ? 0.42 : 0.28;
  for (let i = 1; i <= 260; i++) {
    const ang = i * 2.39996;
    const d = r * (0.68 + (i % 43) / 36);
    const x = Math.cos(ang) * d * 1.18;
    const y = Math.sin(ang) * d * 0.86;
    const sz = i % 13 === 0 ? 1.45 : 0.9;
    ctx.fillStyle = `rgba(82, 229, 255, ${alphaBoost * (i % 11) / 11})`;
    ctx.beginPath();
    ctx.arc(x, y, sz, 0, Math.PI * 2);
    ctx.fill();
  }

  // Horizon optical gleam
  ctx.scale(1, 0.045);
  const hz = ctx.createRadialGradient(0, 0, 0, 0, 0, r * 1.75);
  hz.addColorStop(0, "rgba(82, 229, 255, 0.16)");
  hz.addColorStop(0.5, "rgba(82, 229, 255, 0.04)");
  hz.addColorStop(1, "rgba(82, 229, 255, 0)");
  ctx.fillStyle = hz;
  ctx.beginPath();
  ctx.arc(0, 0, r * 1.75, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}
window.addEventListener("resize", () => { if (ui.page === "home") drawPrecisionField(); });

// Navigation Rail
function renderNavRail() {
  const rail = $("navRail");
  rail.classList.toggle("collapsed", !ui.navOpen || ui.immersive);
  rail.innerHTML = PAGES.filter((p) => p.id !== "settings").map((p) => `
    <button class="icon-btn ${ui.page === p.id ? "selected" : ""}" data-page="${p.id}" title="${p.label}" aria-label="${p.label}">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">${p.icon}</svg>
    </button>
  `).join("");
  rail.querySelectorAll("button").forEach((b) => {
    b.onclick = () => navigate(b.dataset.page);
  });
}

function navigate(pageId) {
  ui.page = pageId;
  ui.immersive = false;
  ui.mini = false;
  updateModeClasses();
  PAGES.forEach((p) => {
    const el = $("page" + p.id.charAt(0).toUpperCase() + p.id.slice(1));
    el?.classList.toggle("hidden", p.id !== pageId);
  });
  $("consoleBar").classList.toggle("hidden", pageId === "home");
  $("btnSettingsTop").classList.toggle("selected", pageId === "settings");
  renderNavRail();
  if (pageId === "home") {
    requestAnimationFrame(drawPrecisionField);
    renderHome();
  } else if (pageId === "assistant") renderAssistant();
  else if (pageId === "workspace") renderWorkspace();
  else if (pageId === "automation") { refreshAutomationData(); renderAutomation(); }
  else if (pageId === "memory") renderMemory();
  else if (pageId === "learning") renderLearning();
  else if (pageId === "settings") { refreshSettingsData(); renderSettings(); }
}

function updateModeClasses() {
  $("app").classList.toggle("hidden", ui.mini);
  $("miniShell").classList.toggle("hidden", !ui.mini);
  $("commandBar").classList.toggle("hidden", ui.immersive);
  $("immersiveBar").classList.toggle("hidden", !ui.immersive);
  const grid = document.querySelector(".cockpit-grid");
  if (grid) grid.classList.toggle("immersive", ui.immersive);
  renderNavRail();
}

function renderHeaderAndDock() {
  // Engine status pill
  const engineText = state.running ? (state.currentStage || "WORKING").toUpperCase() : "READY";
  $("enginePillText").textContent = engineText;

  // ON DEVICE / OLLAMA badge
  const isOllama = Boolean(state.useOllama);
  $("modeBadge").classList.toggle("ollama-on", isOllama);
  $("modeBadgeText").textContent = isOllama ? "OLLAMA" : "ON DEVICE";

  // Wake switch
  const sw = $("btnWakeSwitch");
  sw.classList.toggle("live", voice.live);
  $("wakeSwitchText").textContent = voice.live && voice.phase !== "wake"
    ? "Microphone on"
    : (voice.background ? "Wake listening" : "Microphone off");

  // Issue banner
  const issueBanner = $("issueBanner");
  if (voice.issue && ui.page !== "home") {
    issueBanner.classList.remove("hidden");
    $("issueBannerText").textContent = voice.issue;
  } else {
    issueBanner.classList.add("hidden");
  }

  renderHomeDockAndHud();
}

function parseAuditEntry(text) {
  const raw = String(text || "").trim();
  // Format from backend: "2026-12-29 10:22:15  OK  Wake response — hi"
  const m = raw.match(/^\d{4}-\d{2}-\d{2}\s+(\d{2}:\d{2})(?::\d{2})?\s+(OK|ERR)\s+(.+)$/);
  if (m) {
    return { time: m[1], ok: m[2] === "OK", label: m[3].trim() };
  }
  return { time: "--:--", ok: !raw.includes("ERR"), label: raw };
}

function renderSystemCoreCard() {
  const el = $("cardSystemCore");
  if (!el) return;
  const micState = voice.phase === "loading"
    ? "Starting"
    : (voice.phase === "processing"
      ? "Transcribing"
      : (voice.live
        ? (voice.phase === "command" || voice.phase === "followUp" ? "Listening" : (voice.background ? "Wake ready" : "Active"))
        : (voice.permission === "denied" ? "Denied" : "Off")));
  const isOllama = Boolean(state.useOllama);
  const mm = state.modelManager || {};
  const cachedCount = (mm.installedManifests || []).length;
  const opText = isOllama
    ? (state.ollamaModel || mm.installedReadyModel || "Ollama")
    : (cachedCount ? `Local (${cachedCount} cached)` : "Local only");
  const prof = (state.performance?.profile || "balanced").toUpperCase();
  const cm = (state.controlMode || "operator").toUpperCase();
  el.innerHTML = `
    ${cardHeaderHtml("SYSTEM CORE", isOllama ? "OLLAMA" : prof, isOllama ? "green" : "active")}
    <div class="kv-list">
      <div class="kv-row"><span class="kv-key">Engine Status</span><span class="kv-val cyan">${esc(state.running ? (state.currentStage || "Running") : "Ready")}</span></div>
      <div class="kv-row"><span class="kv-key">Control Mode</span><span class="kv-val ${cm === "AUTONOMOUS" ? "amber" : (cm === "ASSISTANT" ? "" : "green")}">${esc(cm)}</span></div>
      <div class="kv-row"><span class="kv-key">Language</span><span class="kv-val">${esc(state.language)}</span></div>
      <div class="kv-row"><span class="kv-key">Microphone</span><span class="kv-val ${voice.live ? "green" : (voice.permission === "denied" ? "amber" : "")}">${esc(micState)}</span></div>
      <div class="kv-row"><span class="kv-key">Operation</span><span class="kv-val cyan" title="${esc(opText)}">${esc(opText)}</span></div>
    </div>
  `;
}

function renderMissionCard() {
  const el = $("cardMission");
  if (!el) return;
  const badge = state.running ? "RUNNING" : "STANDBY";
  const req = state.activeMissionQuery || "No active request";
  const stage = state.running ? (state.currentStage || "Processing") : (Date.now() < ui.resultVisibleUntil ? (state.lastRunFailed ? "Stopped" : "Verified") : "Idle");
  el.innerHTML = `
    ${cardHeaderHtml("MISSION", badge, state.running ? "active" : "")}
    <div class="mission-query">${esc(req)}</div>
    <div class="kv-row">
      <span class="kv-key">Task Stage</span>
      <span class="kv-val ${state.running ? "cyan" : (state.lastRunFailed && Date.now() < ui.resultVisibleUntil ? "amber" : "")}">${esc(stage)}</span>
    </div>
  `;
}

function renderRecentOpsCard() {
  const el = $("cardRecentOps");
  if (!el) return;
  const entries = (state.audit || []).slice(0, 5);
  const rows = entries.length
    ? entries.map((a) => {
        const p = parseAuditEntry(a.text);
        return `
          <div class="op-item">
            <span class="op-dot ${p.ok ? "" : "err"}"></span>
            <div class="op-content">
              <div class="op-title" title="${esc(p.label)}">${esc(p.label)}</div>
              <div class="op-meta">${p.ok ? "Verified" : "Stopped"} · ${esc(p.time)}</div>
            </div>
          </div>
        `;
      }).join("")
    : `<span class="muted">No recent operations logged.</span>`;
  el.innerHTML = `
    ${cardHeaderHtml("RECENT OPERATIONS", String(state.audit?.length || 0))}
    <div class="card-body-scroll">${rows}</div>
  `;
}

function svgRing(label, valueText, fraction, strokeColor) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(1, Number.isFinite(fraction) ? fraction : 0));
  const offset = c * (1 - clamped);
  return `
    <div class="ring-gauge">
      <div class="ring-svg-wrap">
        <svg viewBox="0 0 64 64" aria-hidden="true">
          <circle class="ring-track" cx="32" cy="32" r="${r}" />
          <circle class="ring-prog" cx="32" cy="32" r="${r}"
                  stroke="${strokeColor}"
                  stroke-dasharray="${c.toFixed(1)}"
                  stroke-dashoffset="${offset.toFixed(1)}" />
        </svg>
        <div class="ring-val">${esc(valueText)}</div>
      </div>
      <span class="ring-label">${esc(label)}</span>
    </div>
  `;
}

function renderTelemetryCard() {
  const el = $("cardTelemetry");
  if (!el) return;
  const t = ui.telemetry || {};
  const cpuPct = Number(t.processCPUPercent ?? 0);
  const memUsed = Number(t.systemUsedGiB ?? 0);
  const memTotal = Math.max(1, Number(t.systemTotalGiB ?? 1));
  const batt = t.batteryPercent;
  const battText = batt !== null && batt !== undefined ? `${Math.round(batt)}%` : "AC";
  const battFrac = batt !== null && batt !== undefined ? batt / 100 : 1;
  const memText = `${Math.round(memUsed)}G`;
  const gfxStr = `${ui.fps || "—"} FPS · ${ui.frameMs || "—"} ms`;
  const appMem = t.processMemoryMB !== undefined ? `${t.processMemoryMB} MB` : "—";

  el.innerHTML = `
    ${cardHeaderHtml("TELEMETRY", ui.gfx.quality.toUpperCase(), "active")}
    <div class="ring-gauges">
      ${svgRing("CPU", `${Math.round(cpuPct)}%`, cpuPct / 100, cpuPct > 60 ? "#ffbe72" : "#52e5ff")}
      ${svgRing("MEMORY", memText, memUsed / memTotal, "#347cff")}
      ${svgRing("BATTERY", battText, battFrac, "#3ee8b5")}
    </div>
    <div class="kv-list">
      <div class="kv-row"><span class="kv-key">Graphics</span><span class="kv-val" id="telGfxVal">${esc(gfxStr)}</span></div>
      <div class="kv-row"><span class="kv-key">App Memory</span><span class="kv-val">${esc(appMem)}</span></div>
    </div>
  `;
}

function updateTelemetryReadout() {
  const g = $("telGfxVal");
  if (g) g.textContent = `${ui.fps || "—"} FPS · ${ui.frameMs || "—"} ms`;
}

function renderActiveTaskCard() {
  const el = $("cardActiveTask");
  if (!el) return;
  const steps = state.activePlan?.steps || [];
  const active = Boolean(state.running && steps.length);
  const badge = active ? "ACTIVE" : "READY";
  let body = `<span class="muted">No active multi-step plan queued.</span>`;
  if (steps.length) {
    const pct = Math.round((state.progressFraction || 0) * 100);
    const list = steps.slice(0, 6).map((s, i) => {
      const done = !state.running && !state.lastRunFailed ? true : i < state.activeStepIndex;
      const cur = state.running && i === state.activeStepIndex;
      const icon = done ? "✓" : (cur ? "◉" : "○");
      const cls = done ? "green-text" : (cur ? "cyan-text" : "muted");
      return `<div class="step-row"><span class="step-icon ${cls}">${icon}</span><span class="step-title" title="${esc(s.title)}">${esc(s.title)}</span></div>`;
    }).join("");
    body = `
      <div class="plan-progress"><span style="width:${pct}%"></span></div>
      <div>${list}</div>
    `;
  }
  el.innerHTML = `
    ${cardHeaderHtml("ACTIVE TASK", badge, active ? "active" : "")}
    ${body}
  `;
}

function renderContextCard() {
  const el = $("cardContext");
  if (!el) return;
  const ctx = state.context || {};
  const studyTopic = (state.learningRecords && state.learningRecords.length)
    ? state.learningRecords[0].topic
    : (ctx.activeLessonTopic || "Unset");
  el.innerHTML = `
    ${cardHeaderHtml("CONTEXT", (state.mode || "AUTOMATIC").toUpperCase())}
    <div class="kv-list">
      <div class="kv-row"><span class="kv-key">Active App</span><span class="kv-val" title="${esc(ctx.frontmostExternalApp || "MITRA")}">${esc(ctx.frontmostExternalApp || "MITRA")}</span></div>
      <div class="kv-row"><span class="kv-key">Last Opened</span><span class="kv-val" title="${esc(ctx.lastOpenedApp || "None")}">${esc(ctx.lastOpenedApp || "None")}</span></div>
      <div class="kv-row"><span class="kv-key">Project</span><span class="kv-val" title="${esc(state.project || "")}">${esc(state.projectName || "Unset")}</span></div>
      <div class="kv-row"><span class="kv-key">Study Topic</span><span class="kv-val cyan">${esc(studyTopic)}</span></div>
    </div>
  `;
}

function renderHomeDockAndHud() {
  if (ui.page !== "home") return;
  let prompt = "Ready";
  if (voice.partial) prompt = voice.partial;
  else if (voice.speaking) prompt = state.turns.filter((t) => t.author !== "You").slice(-1)[0]?.text.split("\n")[0] || "Speaking…";
  else if (state.review) prompt = state.review.title;
  else if (state.running) prompt = state.activeMissionQuery || state.currentStage || "Processing…";
  else if (voice.phase === "error") prompt = voice.issue || "Microphone issue";
  else if (voice.phase === "loading") prompt = voice.partial || "Starting microphone…";
  else if (voice.phase === "processing") prompt = voice.partial || "Transcribing…";
  else if (voice.phase === "command") prompt = "Listening…";
  else if (voice.phase === "followUp") prompt = voice.remaining !== null ? `Listening · ${voice.remaining}s` : "What’s next?";
  else if (Date.now() < ui.resultVisibleUntil && state.lastVerifiedEvent) prompt = state.lastRunFailed ? state.lastError : state.lastVerifiedEvent;
  else if (voice.phase === "wake") prompt = "Standby · Say “Hey Mitra”";

  $("homePrompt").textContent = prompt.length > 52 ? prompt.slice(0, 50) + "…" : prompt;
  $("homePrompt").style.color = voice.phase === "error" ? "var(--amber)" : "var(--text)";
  $("homeSubprompt").textContent = `${state.mode} · ${state.language}`;

  // Mic button state
  const micBtn = $("btnDockMic");
  if (micBtn) {
    micBtn.classList.toggle("live", voice.live || voice.speaking);
  }

  // Dock center: inline command input OR horizontal audio meter capsule
  const dock = $("dockCenter");
  if (ui.typing) {
    if (!$("dockTypeInput")) {
      dock.innerHTML = `<input id="dockTypeInput" class="dock-input" type="text" placeholder="Type a command (e.g. Open Chrome, Explain Java)…" /><button id="dockSendBtn" class="btn btn-primary btn-small">Send</button>`;
      const inp = $("dockTypeInput");
      inp.focus();
      inp.onkeydown = (e) => {
        if (e.key === "Enter") { sendCommand(inp.value); inp.value = ""; ui.typing = false; renderHomeDockAndHud(); }
        if (e.key === "Escape") { ui.typing = false; renderHomeDockAndHud(); }
      };
      $("dockSendBtn").onclick = () => { sendCommand(inp.value); inp.value = ""; ui.typing = false; renderHomeDockAndHud(); };
    }
  } else {
    const labelText = voice.phase === "processing"
      ? "PROCESSING"
      : (voice.phase === "loading"
        ? "STARTING"
        : (voice.live
          ? (voice.phase === "command" || voice.phase === "followUp" ? "LISTENING" : (voice.speaking ? "SPEAKING" : (voice.phase === "wake" ? "WAKE READY" : "MIC ON")))
          : "MIC OFF"));
    const bars = Array.from({ length: 24 }, () => `<span></span>`).join("");
    dock.innerHTML = `
      <span class="dock-status-label ${voice.live || voice.speaking ? "live" : ""}">
        <span class="live-dot ${voice.live || voice.speaking ? "" : "muted"}"></span>${esc(labelText)}
      </span>
      <div id="dockMeter" class="meter-bars ${voice.live || voice.speaking ? "live" : ""}" title="Audio level">${bars}</div>
      ${state.running ? `<button id="btnDockStop" class="dock-pill-btn" title="Stop active workflow">Stop</button>` : ""}
    `;
    $("btnDockStop")?.addEventListener("click", () => { voice.stop(); api("/api/stop", {}); });
  }

  // Camera preset buttons active highlight
  document.querySelectorAll(".preset-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.preset === ui.activePreset);
  });
}

function renderHome() {
  if (ui.page !== "home") return;
  renderSystemCoreCard();
  renderMissionCard();
  renderRecentOpsCard();
  renderTelemetryCard();
  renderActiveTaskCard();
  renderContextCard();
  renderHomeDockAndHud();
}

// Rich text formatting with ```code``` blocks
function formatTurnText(text) {
  const parts = String(text || "").split("```");
  return parts.map((chunk, i) => {
    if (i % 2 === 1) return `<pre class="code-block">${esc(chunk.replace(/^\w*\n/, "").trim())}</pre>`;
    return esc(chunk.replace(/^\n+/, "").replace(/\n+$/, ""));
  }).join("");
}

function renderTurnCard(turn) {
  const isUser = turn.author === "You";
  const isErr = turn.author === "Notice" || turn.badge === "ERROR";
  const isVer = turn.author === "Result" || turn.badge === "VERIFIED";
  const cls = isUser ? "user" : (isErr ? "error" : (isVer ? "verified" : ""));
  const bCls = isErr ? "red" : (isVer ? "green" : "");
  return `
    <article class="turn-card ${cls}">
      <div class="row-between">
        <div class="row">
          <span class="turn-author">${esc(turn.author)}</span>
          ${turn.badge ? `<span class="badge ${bCls}">${esc(turn.badge)}</span>` : ""}
        </div>
        <div class="row">
          <span class="mono">${esc(turn.timestamp || "")}</span>
          <button class="btn btn-secondary btn-small copy-turn" data-text="${esc(turn.text)}">Copy</button>
        </div>
      </div>
      <div class="turn-body">${formatTurnText(turn.text)}</div>
    </article>
  `;
}

// ASSISTANT PAGE
function renderAssistant() {
  const el = $("pageAssistant");
  const screenOn = Boolean(state.screenAwareness?.enabled);
  const streamHtml = ui.streamingText
    ? `<article id="streamingBubble" class="turn-card streaming-card"><div class="row-between"><span class="turn-author">Mitra (Streaming)</span><span class="badge active">LIVE</span></div><div class="turn-body" id="streamingBody">${formatTurnText(ui.streamingText)}</div></article>`
    : "";
  const body = state.turns.length
    ? state.turns.map(renderTurnCard).join("") + streamHtml
    : (streamHtml || `<div class="empty-state">
         <h2>What would you like to do?</h2>
         <div class="row">
           <button class="pill starter" data-cmd="Open Edge">Open Edge</button>
           <button class="pill starter" data-cmd="Open WhatsApp">Open WhatsApp</button>
           <button class="pill starter" data-cmd="Naaku Java explain chey">Learn Java (Telugu+EN)</button>
           <button class="pill starter" data-cmd="Open Downloads">Open Downloads</button>
           <button class="pill starter" data-cmd="What can you do">Capabilities</button>
         </div>
       </div>`);
  el.innerHTML = `<div class="page-inner">
    <div class="row-between page-header">
      <div><h1>Conversation</h1><p>English and Telugu + English · Local MITRA 7 Core on Windows</p></div>
      <div class="row">
        <span class="badge ${screenOn ? "green" : ""}" title="Opt-in screen awareness state">SCREEN: ${screenOn ? "ON" : "OFF"}</span>
        <button id="btnAsstStop" class="btn btn-danger btn-small" title="Cancel speech and running tasks immediately">Stop</button>
        ${state.turns.length ? `<button id="btnClearChat" class="btn btn-secondary btn-small">New conversation</button>` : ""}
        <button id="btnBackFocus" class="btn btn-secondary btn-small">Cockpit</button>
      </div>
    </div>
    ${body}
  </div>`;
  el.querySelectorAll(".starter").forEach((b) => b.onclick = () => sendCommand(b.dataset.cmd));
  el.querySelectorAll(".copy-turn").forEach((b) => b.onclick = () => {
    navigator.clipboard?.writeText(b.dataset.text);
    b.textContent = "Copied";
    setTimeout(() => (b.textContent = "Copy"), 1100);
  });
  $("btnAsstStop")?.addEventListener("click", () => { ui.streamingText = ""; voice.stop(); api("/api/emergency-stop", {}); showToast("Emergency stop triggered."); });
  $("btnClearChat")?.addEventListener("click", () => { ui.streamingText = ""; api("/api/clear", {}); });
  $("btnBackFocus")?.addEventListener("click", () => navigate("home"));
  el.scrollTop = el.scrollHeight;
}

// WORKSPACE PAGE
function renderWorkspace() {
  const el = $("pageWorkspace");
  const filtered = (state.files || []).filter((f) => !ui.workspaceFilter || f.rel.toLowerCase().includes(ui.workspaceFilter.toLowerCase()));
  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Workspace</h1><p>Project files, folder automation, and safe git operations</p></div>
    <div class="panel ${state.project ? "highlighted" : ""}">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Project Workspace</span><span class="badge">${state.project ? "ACTIVE" : "NONE"}</span></div>
      <div class="row-between">
        <span class="mono" style="word-break:break-all">${esc(state.project || "Choose a trusted local project folder.")}</span>
        <div class="row">
          <button id="btnPickFolder" class="btn btn-primary">Choose Folder…</button>
          ${state.project ? `<button id="btnForgetProj" class="btn btn-secondary">Forget</button>` : ""}
        </div>
      </div>
      ${state.project ? `
        <div class="row">
          <button class="btn btn-secondary" data-cmd="Open my project">Open in Explorer</button>
          <button class="btn btn-secondary" data-cmd="Run it">Run Check</button>
          <button class="btn btn-secondary" data-cmd="Explain selected file" ${!state.selectedFile ? "disabled" : ""}>Inspect File</button>
          <button class="btn btn-secondary" data-cmd="git status">Git Status</button>
          <button class="btn btn-secondary" data-cmd="Undo code edit" ${!state.hasCodeRestore ? "disabled" : ""}>Undo Edit</button>
        </div>
      ` : ""}
    </div>
    ${state.project ? `
      <div class="panel">
        <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Recently Modified Files</span><span class="badge">${filtered.length} FILES</span></div>
        <input id="wsFilter" class="text-input" placeholder="Filter project files…" value="${esc(ui.workspaceFilter)}" />
        <div style="max-height:320px;overflow-y:auto">
          ${filtered.slice(0, 60).map((f) => `<button class="file-item ${state.selectedFile === f.path ? "selected" : ""}" data-path="${esc(f.path)}"><span>${esc(f.rel)}</span></button>`).join("") || `<p class="muted">No matching source files.</p>`}
        </div>
      </div>
    ` : ""}
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Downloads & Folder Operations</span></div>
      <div class="row">
        <button class="btn btn-secondary" data-cmd="Organize Downloads">Organize Downloads…</button>
        <button class="btn btn-secondary" data-cmd="Undo moves" ${state.undoMovesCount ? "" : "disabled"}>Undo ${state.undoMovesCount} Move Batch(es)</button>
        <span class="muted">Non-destructive moves into PDFs, Images, Documents, Archives</span>
      </div>
    </div>
  </div>`;
  $("btnPickFolder").onclick = async () => {
    try { await api("/api/pick-folder", {}); } catch (e) { showToast(e.message); }
  };
  $("btnForgetProj")?.addEventListener("click", () => api("/api/preference", { key: "active_project", value: "" }));
  $("wsFilter")?.addEventListener("input", (e) => {
    const pos = e.target.selectionStart;
    ui.workspaceFilter = e.target.value;
    renderWorkspace();
    const inp = $("wsFilter");
    if (inp) { inp.focus(); inp.setSelectionRange(pos, pos); }
  });
  el.querySelectorAll("[data-cmd]").forEach((b) => b.onclick = () => sendCommand(b.dataset.cmd));
  el.querySelectorAll(".file-item").forEach((b) => b.onclick = () => api("/api/select-file", { path: state.selectedFile === b.dataset.path ? null : b.dataset.path }));
}

// AUTOMATION PAGE
async function refreshAutomationData() {
  try {
    const [apps, perms] = await Promise.all([api("/api/apps"), api("/api/permissions")]);
    ui.apps = apps.apps || [];
    ui.permissions = perms;
    if (ui.page === "automation") renderAutomation();
  } catch {}
}

function renderAutomation() {
  const el = $("pageAutomation");
  const p = ui.permissions || {};
  const stages = (state.allStages || []).map((s) => `<span class="stage-pill ${state.currentStage === s ? "active" : ""}">${esc(s)}</span>`).join("");
  const tasksHtml = (state.tasks || []).map((t) => {
    const bCls = t.status === "completed" ? "green" : (t.status === "running" || t.status === "queued" ? "active" : (t.status === "waiting_approval" || t.status === "paused" ? "amber" : "red"));
    return `
      <div class="task-card-row">
        <div class="row-between">
          <strong>#${t.id} ${esc(t.title)}</strong>
          <span class="badge ${bCls}">${esc(t.status.replace("_", " ").toUpperCase())}</span>
        </div>
        <div class="mono">${esc(t.goal)}${t.scheduleCron ? ` · cron: ${esc(t.scheduleCron)}` : ""}</div>
        ${t.resultSummary ? `<div class="muted">${esc(t.resultSummary)}</div>` : ""}
        <div class="row">
          ${t.status === "running" || t.status === "queued" ? `<button class="btn btn-secondary btn-small" data-task-act="pause" data-tid="${t.id}">Pause</button>` : ""}
          ${t.status === "paused" ? `<button class="btn btn-secondary btn-small" data-task-act="resume" data-tid="${t.id}">Resume</button>` : ""}
          ${t.status === "failed" ? `<button class="btn btn-secondary btn-small" data-task-act="retry" data-tid="${t.id}">Retry</button>` : ""}
          ${t.status === "running" || t.status === "queued" || t.status === "waiting_approval" ? `<button class="btn btn-danger btn-small" data-task-act="cancel" data-tid="${t.id}">Cancel</button>` : ""}
          <button class="btn btn-danger btn-small" data-task-act="delete" data-tid="${t.id}">Delete</button>
        </div>
      </div>
    `;
  }).join("") || `<span class="muted">No autonomous tasks queued yet. Assign a multi-step goal above.</span>`;

  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Automation</h1><p>Autonomous task queue, Windows readiness, app registry, and action history</p></div>
    <div class="panel highlighted">
      <div class="panel-head">
        <span class="panel-title"><span class="accent-bar"></span>Autonomous Task Queue</span>
        <div class="row">
          <span class="badge">${(state.tasks || []).length} TASKS</span>
          <button id="btnAutoStopAll" class="btn btn-danger btn-small" title="Emergency stop all running tasks and speech">Emergency Stop</button>
        </div>
      </div>
      <div class="row">
        <input id="taskTitleIn" class="text-input grow" placeholder="Task title (e.g. Laptop Comparison)" />
        <input id="taskCronIn" class="text-input" style="width:150px" placeholder="Cron (optional)" title="5-field cron, e.g. 0 9 * * *" />
      </div>
      <div class="row">
        <input id="taskGoalIn" class="text-input grow" placeholder="Goal (e.g. Research top 5 AI laptops, write Desktop/laptops.md)" />
        <button id="btnAssignTask" class="btn btn-primary">Queue Task</button>
      </div>
      <div style="display:flex;flex-direction:column;gap:8px;max-height:280px;overflow-y:auto">${tasksHtml}</div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Execution Pipeline</span><span class="badge">${state.running ? "ACTIVE" : "READY"}</span></div>
      <div class="stage-strip">${stages}</div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Windows Readiness</span></div>
      <div class="list-row"><span>Windows.Media.Ocr (Screen Text)</span><span class="badge ${p.windowsOcr ? "green" : "amber"}">${p.windowsOcr ? "READY" : "CHECK"}</span></div>
      <div class="list-row"><span>Desktop Automation (ctypes / Explorer)</span><span class="badge ${p.desktopAutomation ? "green" : "amber"}">${p.desktopAutomation ? "READY" : "UNAVAILABLE"}</span></div>
      <div class="list-row"><span>Reminders</span><span class="badge green">${esc(p.reminders || "Local SQLite + Toast")}</span></div>
      <div class="list-row"><span>Microphone</span><span class="badge">${voice.isNative ? (voice.live ? "NATIVE LIVE" : "NATIVE OFFLINE") : (voice.live ? "BROWSER LIVE" : "BROWSER-MANAGED")}</span></div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Application Registry & Direct Launch</span></div>
      <label class="toggle-row"><span>Open listed apps without asking</span><input id="chkDirectApps" type="checkbox" ${state.directApps ? "checked" : ""} /></label>
      <label class="toggle-row"><span>Open standard folders without asking</span><input id="chkAutoOpen" type="checkbox" ${state.autoOpen ? "checked" : ""} /></label>
      <div class="app-grid">
        ${(ui.apps || []).map((a) => `
          <div class="app-tile">
            <span style="color:${a.installed ? "var(--text)" : "var(--text-2)"}">${esc(a.name)}</span>
            ${a.installed ? `<button class="btn btn-secondary btn-small" data-open-app="${esc(a.name)}">Open</button>` : `<span class="mono">Absent</span>`}
          </div>
        `).join("")}
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Explicit Approval Tools</span></div>
      <div class="row">
        <button class="btn btn-secondary" data-cmd="What is visible on my screen?">Read Screen Text…</button>
        <button class="btn btn-secondary" data-cmd="Take a screenshot">Take Screenshot…</button>
        <button class="btn btn-secondary" data-cmd="Remind me to take a break in 30 minutes">Create Reminder…</button>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Approval History</span><span class="badge">${(state.approvalHistory || []).length}</span></div>
      <div style="max-height:180px;overflow-y:auto">
        ${(state.approvalHistory || []).slice(0, 15).map((h) => `<div class="list-row"><span class="mono" style="word-break:break-word">${esc(h.title || h.action)} (${esc(h.taskId || "interactive")})</span><span class="badge ${h.status === "approved" ? "green" : (h.status === "declined" || h.status === "cancelled" ? "red" : "amber")}">${esc(String(h.status || "pending").toUpperCase())}</span></div>`).join("") || `<span class="muted">No task-bound approval records yet.</span>`}
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Action History</span><button id="btnClearAudit" class="btn btn-danger btn-small">Clear</button></div>
      <div style="max-height:260px;overflow-y:auto">
        ${(state.audit || []).slice(0, 35).map((a) => `<div class="mono" style="padding:3px 0">${esc(a.text)}</div>`).join("") || `<p class="muted">No actions recorded yet.</p>`}
      </div>
    </div>
  </div>`;
  $("chkDirectApps").onchange = (e) => api("/api/preference", { key: "direct_apps", value: e.target.checked ? "1" : "0" });
  $("chkAutoOpen").onchange = (e) => api("/api/preference", { key: "auto_open", value: e.target.checked ? "1" : "0" });
  $("btnAssignTask").onclick = async () => {
    const title = $("taskTitleIn").value.trim() || $("taskGoalIn").value.trim().slice(0, 60);
    const goal = $("taskGoalIn").value.trim();
    const cron = $("taskCronIn").value.trim();
    if (!goal) { showToast("Enter a task goal first."); return; }
    try {
      await api("/api/tasks", { title, goal, scheduleCron: cron });
      $("taskTitleIn").value = ""; $("taskGoalIn").value = ""; $("taskCronIn").value = "";
    } catch (e) { showToast(e.message); }
  };
  el.querySelectorAll("[data-task-act]").forEach((b) => b.onclick = () => api("/api/tasks/action", { id: Number(b.dataset.tid), action: b.dataset.taskAct }));
  $("btnAutoStopAll")?.addEventListener("click", () => { voice.stop(); api("/api/emergency-stop", {}); showToast("Emergency stop triggered."); });
  $("btnClearAudit").onclick = () => api("/api/audit/clear", {});
  el.querySelectorAll("[data-open-app]").forEach((b) => b.onclick = () => sendCommand(`Open ${b.dataset.openApp}`));
  el.querySelectorAll("[data-cmd]").forEach((b) => b.onclick = () => sendCommand(b.dataset.cmd));
}

// MEMORY PAGE
const MEM_CATEGORIES = ["all", "short_term", "long_term_fact", "preference", "task_project", "procedural", "routine"];

async function downloadJsonExport() {
  try {
    const data = await api("/api/memory/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "mitra7-memory.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast("Memory exported.");
  } catch (e) {
    showToast(e.message || "Export failed.");
  }
}

function renderMemory() {
  const el = $("pageMemory");
  const f = ui.memoryFilter.toLowerCase();
  const cat = ui.memoryCategoryFilter || "all";
  const semList = ui.memorySearchResults !== null ? ui.memorySearchResults : (state.memories || []);
  const shownSem = semList.filter((m) => (cat === "all" || m.category === cat) && (!f || String(m.content || "").toLowerCase().includes(f)));
  const memStat = state.memoryStatus || {};
  const suggested = state.suggestedPreferences || [];

  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Memory</h1><p>6-category semantic long-term memory (${esc(memStat.embeddingModel || "local-ngram-v1")}), projects, shortcuts, and reminders</p></div>
    <div class="row">
      <input id="memFilter" class="text-input grow" placeholder="Filter or semantically search memories…" value="${esc(ui.memoryFilter)}" />
      <button id="btnSemSearch" class="btn btn-secondary">Semantic Search</button>
      ${ui.memorySearchResults !== null ? `<button id="btnSemClear" class="btn btn-secondary btn-small">Reset Filter</button>` : ""}
    </div>

    ${suggested.length ? `
    <div class="panel highlighted">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Suggested Preferences (Unconfirmed)</span><span class="badge amber">${suggested.length}</span></div>
      ${suggested.map((s) => `
        <div class="list-row">
          <div><span>${esc(s.content)}</span><div class="mono">Confidence: ${Math.round((s.confidence || 0) * 100)}% · Inferred (not treated as confirmed fact)</div></div>
          <div class="row">
            <button class="btn btn-primary btn-small" data-fb-approve="${s.id}">Approve</button>
            <button class="btn btn-danger btn-small" data-fb-dismiss="${s.id}">Dismiss</button>
          </div>
        </div>
      `).join("")}
    </div>` : ""}

    <div class="panel">
      <div class="panel-head">
        <span class="panel-title"><span class="accent-bar"></span>Semantic Long-Term Memory</span>
        <div class="row">
          <span class="badge">${(state.memories || []).length} RECORDS</span>
          <button id="btnExportMem" class="btn btn-secondary btn-small">Export JSON</button>
          <button id="btnResetMem" class="btn btn-danger btn-small">Reset All</button>
        </div>
      </div>
      <div class="row">
        <input id="semContent" class="text-input grow" placeholder="Remember a fact or preference (e.g. I prefer short Telugu explanations)…" />
        <select id="semCategory">${MEM_CATEGORIES.filter((c) => c !== "all").map((c) => `<option value="${c}">${c.replace(/_/g, " ")}</option>`).join("")}</select>
        <button id="btnSemAdd" class="btn btn-primary">Remember</button>
      </div>
      <div class="row">${MEM_CATEGORIES.map((c) => `<button class="pill ${cat === c ? "active" : ""}" data-mem-cat="${c}">${c === "all" ? "ALL" : c.replace(/_/g, " ")}</button>`).join("")}</div>
      <div style="max-height:260px;overflow-y:auto">
        ${shownSem.map((m) => `
          <div class="list-row">
            <div style="min-width:0">
              <div class="row" style="gap:6px"><span class="cat-tag">${esc(m.category)}</span>${m.score !== undefined ? `<span class="mono">score ${Number(m.score).toFixed(2)}</span>` : ""}<span>${esc(m.content)}</span></div>
              <div class="mono">${esc(m.source || "user")} · ${m.confirmed ? "confirmed" : "inferred"}</div>
            </div>
            <button class="btn btn-danger btn-small" data-del-sem="${m.id}">Forget</button>
          </div>
        `).join("") || `<span class="muted">No memories in this view.</span>`}
      </div>
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Saved Project Locations</span><span class="badge">${state.projects.length}</span></div>
      <div class="row">
        <input id="projAlias" class="text-input grow" placeholder="Alias (e.g. main project)" />
        <input id="projPath" class="text-input grow" placeholder="Path (e.g. Documents/Projects)" />
        <button id="btnSaveProj" class="btn btn-primary">Save</button>
      </div>
      ${state.projects.filter((p) => !f || (p.alias + p.path).toLowerCase().includes(f)).map((p) => `
        <div class="list-row">
          <div><strong class="cyan-text">${esc(p.alias)}</strong><div class="mono">${esc(p.path)}</div></div>
          <div class="row">
            <button class="btn btn-secondary btn-small" data-cmd="Open ${esc(p.alias)}">Open</button>
            <button class="btn btn-secondary btn-small" data-active-proj="${esc(p.path)}">Set Active</button>
            <button class="btn btn-danger btn-small" data-del-proj="${p.id}">Delete</button>
          </div>
        </div>
      `).join("")}
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Custom Command Shortcuts</span><span class="badge">TELUGU / ENGLISH</span></div>
      <div class="row">
        <input id="aliasPhrase" class="text-input grow" placeholder="Phrase (e.g. work mode)" />
        <input id="aliasCmd" class="text-input grow" placeholder="Command (e.g. Open VS Code)" />
        <button id="btnSaveAlias" class="btn btn-primary">Save</button>
      </div>
      ${state.aliases.filter((a) => !f || (a.phrase + a.command).toLowerCase().includes(f)).map((a) => `
        <div class="list-row"><span>"${esc(a.phrase)}" → ${esc(a.command)}</span><button class="btn btn-danger btn-small" data-del-alias="${a.id}">Delete</button></div>
      `).join("")}
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Reminders</span><span class="badge">${state.reminders.length}</span></div>
      ${state.reminders.map((r) => `
        <div class="list-row"><span>${r.delivered ? "✓" : "⏰"} ${esc(r.title)} <span class="mono">(${esc(r.dueIso.replace("T", " "))})</span></span><button class="btn btn-danger btn-small" data-del-rem="${r.id}">Delete</button></div>
      `).join("") || `<span class="muted">No reminders scheduled.</span>`}
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Legacy Notes (MITRA 6 Compatible)</span></div>
      <div class="row">
        <input id="noteInput" class="text-input grow" placeholder="Add a non-sensitive preference or study goal…" />
        <button id="btnSaveNote" class="btn btn-primary">Save Note</button>
      </div>
      ${state.notes.filter((n) => !f || n.text.toLowerCase().includes(f)).map((n) => `
        <div class="list-row"><span>${esc(n.text)}</span><button class="btn btn-danger btn-small" data-del-note="${n.id}">Forget</button></div>
      `).join("")}
    </div>
  </div>`;

  $("memFilter").oninput = (e) => {
    const pos = e.target.selectionStart;
    ui.memoryFilter = e.target.value;
    ui.memorySearchResults = null;
    renderMemory();
    const inp = $("memFilter");
    if (inp) { inp.focus(); inp.setSelectionRange(pos, pos); }
  };
  $("btnSemSearch").onclick = async () => {
    const q = ui.memoryFilter.trim();
    if (!q) { ui.memorySearchResults = null; renderMemory(); return; }
    try {
      const res = await api("/api/memory/search", { query: q, category: ui.memoryCategoryFilter === "all" ? null : ui.memoryCategoryFilter });
      ui.memorySearchResults = res.results || [];
      renderMemory();
    } catch (e) { showToast(e.message); }
  };
  $("btnSemClear")?.addEventListener("click", () => { ui.memorySearchResults = null; ui.memoryFilter = ""; renderMemory(); });
  $("btnSemAdd").onclick = async () => {
    const txt = $("semContent").value.trim();
    if (!txt) return;
    try {
      await api("/api/memory/add", { content: txt, category: $("semCategory").value });
      $("semContent").value = "";
      ui.memorySearchResults = null;
      showToast("Saved to semantic memory.");
    } catch (e) { showToast(e.message); }
  };
  $("btnExportMem").onclick = downloadJsonExport;
  $("btnResetMem").onclick = async () => {
    if (!confirm("Delete ALL saved semantic memories and embeddings? This cannot be undone.")) return;
    try { await api("/api/memory/reset", {}); ui.memorySearchResults = null; showToast("Semantic memory cleared."); } catch (e) { showToast(e.message); }
  };
  el.querySelectorAll("[data-mem-cat]").forEach((b) => b.onclick = () => { ui.memoryCategoryFilter = b.dataset.memCat; ui.memorySearchResults = null; renderMemory(); });
  el.querySelectorAll("[data-del-sem]").forEach((b) => b.onclick = () => { ui.memorySearchResults = null; api("/api/memory/delete", { id: Number(b.dataset.delSem) }); });
  el.querySelectorAll("[data-fb-approve]").forEach((b) => b.onclick = () => api("/api/feedback/approve", { id: Number(b.dataset.fbApprove) }));
  el.querySelectorAll("[data-fb-dismiss]").forEach((b) => b.onclick = () => api("/api/feedback/dismiss", { id: Number(b.dataset.fbDismiss) }));
  $("btnSaveProj").onclick = () => api("/api/projects", { alias: $("projAlias").value, path: $("projPath").value }).catch((e) => showToast(e.message));
  $("btnSaveAlias").onclick = () => api("/api/aliases", { phrase: $("aliasPhrase").value, command: $("aliasCmd").value }).catch((e) => showToast(e.message));
  $("btnSaveNote").onclick = () => api("/api/notes", { text: $("noteInput").value }).catch((e) => showToast(e.message));
  el.querySelectorAll("[data-del-proj]").forEach((b) => b.onclick = () => api("/api/projects/delete", { id: b.dataset.delProj }));
  el.querySelectorAll("[data-del-alias]").forEach((b) => b.onclick = () => api("/api/aliases/delete", { id: b.dataset.delAlias }));
  el.querySelectorAll("[data-del-note]").forEach((b) => b.onclick = () => api("/api/notes/delete", { id: b.dataset.delNote }));
  el.querySelectorAll("[data-del-rem]").forEach((b) => b.onclick = () => api("/api/reminders/delete", { id: b.dataset.delRem }));
  el.querySelectorAll("[data-active-proj]").forEach((b) => b.onclick = () => api("/api/preference", { key: "active_project", value: b.dataset.activeProj }));
  el.querySelectorAll("[data-cmd]").forEach((b) => b.onclick = () => sendCommand(b.dataset.cmd));
}

// LEARNING PAGE
function renderLearning() {
  const el = $("pageLearning");
  const lastStudy = [...state.turns].reverse().find((t) => t.author === "Mitra Study");
  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Learning</h1><p>Offline coding curriculum in English and Telugu + English</p></div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Choose a Topic</span></div>
      <div class="row">${TOPICS.map((t) => `<button class="pill ${ui.selectedTopic.toLowerCase() === t.toLowerCase() ? "active" : ""}" data-topic="${t}">${t}</button>`).join("")}</div>
      <div class="row">
        <button id="btnStartLesson" class="btn btn-primary">Start Lesson</button>
        <button id="btnQuizTopic" class="btn btn-secondary">Quiz Me</button>
        <button id="btnSaveTopic" class="btn btn-secondary">Save Topic</button>
      </div>
    </div>
    ${lastStudy ? `${renderTurnCard(lastStudy)}<div class="row"><button class="btn btn-secondary" data-cmd="Continue">Continue Lesson</button><button class="btn btn-secondary" data-cmd="Quiz me">Quiz Me</button></div>` : ""}
    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Learning Progress</span></div>
      ${(state.learningRecords || []).map((l) => `
        <div class="list-row"><span>${esc(l.topic)} · Step ${l.stepIndex + 1}</span><button class="btn btn-secondary btn-small" data-cmd="Explain ${esc(l.topic)}">Continue</button></div>
      `).join("") || `<span class="muted">Start a lesson above to track progress locally in SQLite.</span>`}
    </div>
  </div>`;
  el.querySelectorAll("[data-topic]").forEach((b) => b.onclick = () => { ui.selectedTopic = b.dataset.topic; renderLearning(); });
  $("btnStartLesson").onclick = () => { api("/api/preference", { key: "personality_mode", value: "Teacher" }); sendCommand(`Explain ${ui.selectedTopic}`); };
  $("btnQuizTopic").onclick = () => { api("/api/preference", { key: "personality_mode", value: "Teacher" }); sendCommand(`Quiz me on ${ui.selectedTopic}`); };
  $("btnSaveTopic").onclick = () => api("/api/notes", { text: `Study: ${ui.selectedTopic}` }).catch((e) => showToast(e.message));
  el.querySelectorAll("[data-cmd]").forEach((b) => b.onclick = () => sendCommand(b.dataset.cmd));
}

// SETTINGS PAGE
async function refreshSettingsData() {
  try {
    const [tel, perms, voices, devs] = await Promise.all([
      api("/api/telemetry"),
      api("/api/permissions"),
      api("/api/voices"),
      api("/api/voice/devices").catch(() => ({ devices: [], selected: "auto" })),
    ]);
    ui.telemetry = tel;
    ui.permissions = perms;
    ui.sapiVoices = voices.voices || [];
    ui.micDevices = devs.devices || [];
    if (devs.selected !== undefined) voice.selectedDevice = String(devs.selected || "auto");
    if (ui.page === "settings") renderSettings();
  } catch {}
}

function renderSettings() {
  const el = $("pageSettings");
  const webVoices = voice.availableVoices;
  const t = ui.telemetry || {};
  const p = ui.permissions || {};
  const ol = state.ollama || { available: false, models: [] };
  const mm = state.modelManager || { ollamaAvailable: false, profiles: [], installedManifests: [] };
  const hw = state.hardware || {};
  const perf = state.performance || { profile: "balanced", latencies: {} };
  const scr = state.screenAwareness || { enabled: false };
  const pro = state.proactive || { enabled: true, focusMode: false };
  const ve = state.voiceEngine || {};
  const ttsProv = ve.ttsProviders || {};
  const ww = ve.wakeWord || {};
  const modelOpts = [...new Set([...(ol.models || []), ...(mm.installedManifests || [])])];

  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Settings</h1><p>MITRA 7 local AI models, voice, screen awareness, proactive intelligence, privacy, and diagnostics</p></div>

    <div class="panel highlighted">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Computer Control Mode &amp; Resource Profile</span><span class="badge active">${esc((state.controlMode || "operator").toUpperCase())} · ${esc((perf.profile || "balanced").toUpperCase())}</span></div>
      <div class="row">
        <span class="muted">Control Mode:</span>
        ${["assistant", "operator", "autonomous"].map((cm) => `<button class="pill ${(state.controlMode || "operator") === cm ? "active" : ""}" data-cmode="${cm}">${cm.toUpperCase()}</button>`).join("")}
      </div>
      <div class="mono">Assistant = answer/suggest only · Operator = low-risk OS control (asks before multi-step) · Autonomous = bounded multi-step plans (never bypasses Permission Engine).</div>
      <div class="row">
        <span class="muted">Execution Mode:</span>
        ${[
          ["background_first", "BACKGROUND FIRST"],
          ["background_only", "BACKGROUND ONLY"],
          ["interactive", "INTERACTIVE"],
        ].map(([k, lbl]) => `<button class="pill ${(state.executionMode || "background_first") === k ? "active" : ""}" data-emode="${k}">${lbl}</button>`).join("")}
      </div>
      <div class="mono">Background First = Official API / OS API / hidden subprocess / headless browser first (never silently opens windows).</div>
      <div class="row">
        <span class="muted">Hardware Profile:</span>
        ${["eco", "balanced", "performance"].map((pr) => `<button class="pill ${(perf.profile || "balanced") === pr ? "active" : ""}" data-rprof="${pr}">${pr.toUpperCase()}</button>`).join("")}
      </div>
      <div class="diag-grid">
        <div class="diag-tile"><span class="k">CPU</span><span class="v">${esc(hw.cpuName || "Detecting…")}</span></div>
        <div class="diag-tile"><span class="k">RAM (Avail / Total)</span><span class="v">${hw.availableRamGiB ?? "—"} / ${hw.totalRamGiB ?? "—"} GiB</span></div>
        <div class="diag-tile"><span class="k">GPU</span><span class="v">${esc(hw.gpuName || "—")}</span></div>
        <div class="diag-tile"><span class="k">Disk Free</span><span class="v">${hw.diskFreeGiB ?? "—"} GiB</span></div>
      </div>
      ${Object.keys(perf.latencies || {}).length ? `<div class="mono">Measured latencies: ${Object.entries(perf.latencies).map(([k, v]) => `${esc(k)} avg ${v.avgMs}ms (p95 ${v.p95Ms}ms)`).join(" · ")}</div>` : `<span class="muted">Run a command to record live latency metrics.</span>`}
    </div>

    <div class="panel">
      <div class="panel-head">
        <span class="panel-title"><span class="accent-bar"></span>Voice Diagnostics</span>
        <button id="btnToggleDiag" class="btn btn-secondary btn-small">${ui.showVoiceDiag ? "Hide" : "Expand"}</button>
      </div>
      ${ui.showVoiceDiag ? `
        <div class="mono" style="line-height:1.8">
          FSM State: ${esc(ve.voiceState || voice.voiceState || "IDLE")} · Engine: ${esc(voice.engineLabel || (voice.supported ? "Web Speech API (Chrome/Edge)" : "Unavailable"))}<br/>
          Status: ${esc(voice.statusLabel)} · Permission: ${esc(voice.permission)}<br/>
          Wake detector: ${esc(ww.mode || "transcript")} (custom ONNX model: ${ww.customModelLoaded ? "YES" : "NO — using transcript wake"})<br/>
          Device: ${esc(voice.deviceLabel)} · Meter: <span id="diagLevel">${Math.round(voice.level * 100)}%</span><br/>
          Raw RMS: <span id="diagRms">${(voice.rawRms || 0).toFixed(5)}</span> · Peak: <span id="diagPeak">${(voice.peak || 0).toFixed(5)}</span> · Noise floor: <span id="diagNoise">${(voice.noiseFloor || 0).toFixed(5)}</span> · VAD threshold: <span id="diagVad">${(voice.vadThreshold || 0).toFixed(5)}</span><br/>
          Last transcript: ${esc(voice.lastTranscript || "(none)")}<br/>
          Windows SAPI voices: ${ui.sapiVoices.map((v) => esc(v.name)).join(", ") || "loading…"}
        </div>
      ` : ""}
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Local AI Model Manager &amp; Personality</span><span class="badge ${ol.available ? "green" : "amber"}">${ol.available ? "OLLAMA LIVE" : "OLLAMA OFFLINE"}</span></div>
      <div class="toggle-row"><span>Your preferred name</span><input id="inpUserName" class="text-input" style="width:190px" placeholder="Optional" value="${esc(state.userName || "")}" /></div>
      <div class="toggle-row"><span>Reply language</span><select id="selLang">${LANGUAGES.map((l) => `<option ${state.language === l ? "selected" : ""}>${l}</option>`).join("")}</select></div>
      <div class="toggle-row"><span>Personality style</span><select id="selMode">${MODES.map((m) => `<option ${state.mode === m ? "selected" : ""}>${m}</option>`).join("")}</select></div>
      <div class="toggle-row"><span>Communication tone</span><select id="selTone">${["Balanced", "Formal", "Casual"].map((tn) => `<option ${(state.personalityTone || "Balanced") === tn ? "selected" : ""}>${tn}</option>`).join("")}</select></div>
      <div class="toggle-row"><span>Response length</span><select id="selRespLen">${["Concise", "Detailed"].map((rl) => `<option ${(state.responseLength || "Concise") === rl ? "selected" : ""}>${rl}</option>`).join("")}</select></div>
      <div class="divider"></div>
      <div class="mono">${esc(mm.reason || "Recommended Qwen3 model is selected based on available RAM.")}</div>
      <div class="row">
        ${(mm.profiles || []).map((mp) => `<span class="badge ${mp.installed ? "green" : ""}">${esc(mp.tag)} ${mp.installed ? "CACHED" : `(~${mp.approxSizeGiB}G)`}</span>`).join("")}
      </div>
      <div class="row">
        <button id="btnUnloadModel" class="btn btn-secondary btn-small">Unload Active Model</button>
        <span class="muted">Zero cloud fallback — local Ollama failures stay local.</span>
      </div>
      <div class="toggle-row"><span>Agent LLM Provider</span><select id="selProvider"><option value="ollama" ${state.llmProvider === "ollama" ? "selected" : ""}>Local Ollama (Default)</option><option value="gemini" ${state.llmProvider === "gemini" ? "selected" : ""}>Gemini (Opt-in Credential Manager)</option><option value="openai" ${state.llmProvider === "openai" ? "selected" : ""}>OpenAI (Opt-in Credential Manager)</option></select></div>
      <label class="toggle-row">
        <span>Enable local Ollama reasoning for open-ended queries</span>
        <input id="chkOllama" type="checkbox" ${state.useOllama ? "checked" : ""} />
      </label>
      ${modelOpts.length ? `<div class="toggle-row"><span>Ollama model</span><select id="selOllamaModel">${modelOpts.map((m) => `<option ${state.ollamaModel === m ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></div>` : `<span class="muted">Start Ollama locally to enable optional LLM answers (MITRA Core stays deterministic by default).</span>`}
      <div class="divider"></div>
      <div class="row">
        <span class="muted">Optional Cloud Keys (Windows Credential Manager, never SQLite):</span>
        <span class="badge ${state.apiKeys?.gemini ? "green" : ""}">Gemini: ${state.apiKeys?.gemini ? "SET" : "UNSET"}</span>
        <span class="badge ${state.apiKeys?.openai ? "green" : ""}">OpenAI: ${state.apiKeys?.openai ? "SET" : "UNSET"}</span>
      </div>
      <div class="row">
        <select id="selKeyProv"><option value="gemini">Gemini</option><option value="openai">OpenAI</option></select>
        <input id="keyInput" type="password" class="text-input grow" placeholder="Paste API key (empty clears key)" />
        <button id="btnSaveKey" class="btn btn-secondary btn-small">Save Key</button>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Connected Applications (API-First, Keyring Stored)</span><span class="badge">${(state.connections || []).filter((c) => c.connected).length} CONNECTED</span></div>
      <div class="mono">Credentials are stored strictly in Windows Credential Manager (never SQLite or logs). Headless Playwright Chromium: ${state.headlessBrowser?.chromiumInstalled ? "READY" : "NOT INSTALLED"}.</div>
      <div style="display:flex;flex-direction:column;gap:8px">
        ${(state.connections || []).map((c) => `
          <div class="task-card-row">
            <div class="row-between">
              <div><strong>${esc(c.name)}</strong> <span class="cat-tag">${esc(c.kind)}</span></div>
              <span class="badge ${c.connected ? "green" : ""}">${c.connected ? "CONNECTED" : "DISCONNECTED"}</span>
            </div>
            <div class="mono">${esc(c.officialApiNote || "")}</div>
            <div class="mono">Capabilities: ${esc((c.capabilities || []).join(", "))}${c.accountLabel ? ` · Account: ${esc(c.accountLabel)}` : ""}</div>
            <div class="row">
              ${c.connected
                ? `<button class="btn btn-secondary btn-small" data-conn-disc="${esc(c.id)}">Disconnect</button><button class="btn btn-danger btn-small" data-conn-revoke="${esc(c.id)}">Revoke Access</button>`
                : `<button class="btn btn-primary btn-small" data-conn-open="${esc(c.id)}" data-conn-fields="${esc((c.requiredFields || []).join(","))}">Connect…</button>`}
            </div>
          </div>
        `).join("")}
      </div>
      <div class="divider"></div>
      <div class="panel-title"><span class="accent-bar"></span>Approved WhatsApp Contact Mappings</div>
      <div class="row">
        <input id="waMapName" class="text-input grow" placeholder="Name (e.g. Sathvika)" />
        <input id="waMapPhone" class="text-input grow" placeholder="E.164 phone (e.g. +919876543210)" />
        <button id="btnAddWaMap" class="btn btn-secondary btn-small">Save Contact</button>
      </div>
      ${(state.contactMappings || []).map((m) => `
        <div class="list-row">
          <span class="mono">${esc(m.appId)} · <strong>${esc(m.displayName)}</strong> → ${esc(m.address)}</span>
          <button class="btn btn-danger btn-small" data-del-cmap="${m.id}">Remove</button>
        </div>
      `).join("") || `<span class="muted">No contact mappings saved yet. Duplicate names trigger clarification automatically.</span>`}
      ${(state.connectorOps || []).length ? `
        <div class="divider"></div>
        <div class="panel-title"><span class="accent-bar"></span>Recent Authorized Operations</div>
        <div style="max-height:130px;overflow-y:auto">
          ${(state.connectorOps || []).slice(0, 12).map((o) => `<div class="mono">${esc(o.appId)} · ${esc(o.operation)} [${esc(o.status)}] — ${esc(o.detail)}</div>`).join("")}
        </div>` : ""}
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Screen Awareness &amp; Proactive Intelligence</span></div>
      <label class="toggle-row"><span>Opt-in Screen Awareness (pauses on lock screen, password titles &amp; excluded apps)</span><input id="chkScreenAware" type="checkbox" ${scr.enabled ? "checked" : ""} /></label>
      <div class="mono">Monitors: ${scr.monitors ?? 1} · Windows OCR: ${scr.windowsOcr ? "READY" : "N/A"} · Tesseract: ${scr.tesseract?.available ? `READY (Telugu: ${scr.tesseract?.hasTelugu ? "YES" : "NO"})` : "Not installed"}</div>
      <div class="divider"></div>
      <label class="toggle-row"><span>Proactive Intelligence notifications (battery, RAM, disk, reminders, stalled tasks)</span><input id="chkProactive" type="checkbox" ${pro.enabled ? "checked" : ""} /></label>
      <label class="toggle-row"><span>Focus Mode (suppress non-critical alerts)</span><input id="chkFocusMode" type="checkbox" ${pro.focusMode ? "checked" : ""} /></label>
      <div class="mono">Quiet hours: ${esc(pro.quietHours || "23:00–07:00")} · Cooldown: ${pro.cooldownSeconds ?? 900}s · Alerts logged: ${(pro.history || []).length}</div>
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Voice Synthesis &amp; Offline Native Voice</span></div>
      <div class="toggle-row"><span>Microphone Input</span><select id="selMicDevice">${(ui.micDevices?.length ? ui.micDevices : [{ id: "auto", label: "Auto (best live microphone)" }]).map((d) => `<option value="${esc(d.id)}" ${String(voice.selectedDevice || "auto") === String(d.id) ? "selected" : ""}>${esc(d.label || d.name)}</option>`).join("")}</select></div>
      <label class="toggle-row"><span>Native offline voice engine (faster-whisper + tray wake word)</span><input id="chkNativeVoice" type="checkbox" ${ve.enabled ? "checked" : ""} /></label>
      <div class="toggle-row"><span>STT Provider</span><select id="selSttProv"><option value="auto" ${(ve.sttProvider || "auto") === "auto" ? "selected" : ""}>Auto (offline local)</option><option value="faster-whisper" ${ve.sttProvider === "faster-whisper" ? "selected" : ""}>Faster-Whisper</option><option value="indic-conformer" ${ve.sttProvider === "indic-conformer" ? "selected" : ""}>IndicConformer (optional Telugu)</option><option value="windows-sapi" ${ve.sttProvider === "windows-sapi" ? "selected" : ""}>Windows SAPI</option></select></div>
      <div class="toggle-row"><span>Whisper model size</span><select id="selWhisperModel"><option value="auto" ${(ve.modelSize || "auto") === "auto" ? "selected" : ""}>auto (fastest cached)</option><option value="base.en" ${ve.modelSize === "base.en" ? "selected" : ""}>base.en (fast English)</option><option value="tiny" ${ve.modelSize === "tiny" ? "selected" : ""}>tiny (multilingual)</option><option value="base" ${ve.modelSize === "base" ? "selected" : ""}>base (multilingual)</option><option value="small" ${ve.modelSize === "small" ? "selected" : ""}>small (multilingual)</option></select></div>
      <div class="toggle-row"><span>TTS Backend</span><select id="selTts"><option value="sapi" ${ve.ttsBackend === "sapi" ? "selected" : ""}>Windows SAPI (Offline)</option><option value="kokoro" ${ve.ttsBackend === "kokoro" ? "selected" : ""}>Kokoro TTS (Local optional)</option><option value="indic_parler" ${ve.ttsBackend === "indic_parler" ? "selected" : ""}>Indic Parler-TTS (Telugu optional)</option><option value="edge" ${ve.ttsBackend === "edge" ? "selected" : ""}>edge-tts (Online opt-in)</option></select></div>
      ${ttsProv.teluguGuidance ? `<div class="notice-line">${esc(ttsProv.teluguGuidance)}</div>` : ""}
      <label class="slider-row"><span>Mic / Wake sensitivity · ${(ve.sensitivity ?? 1.0).toFixed(1)}×</span><input id="rngMicSens" type="range" min="0.4" max="2.0" step="0.1" value="${ve.sensitivity ?? 1.0}" /></label>
      <label class="slider-row"><span>Native TTS speed · ${ve.ttsRate ?? 0}</span><input id="rngTtsRate" type="range" min="-5" max="5" step="1" value="${ve.ttsRate ?? 0}" /></label>
      <label class="slider-row"><span>Native TTS volume · ${ve.ttsVolume ?? 100}%</span><input id="rngTtsVol" type="range" min="0" max="100" step="5" value="${ve.ttsVolume ?? 100}" /></label>
      <div class="divider"></div>
      <label class="toggle-row"><span>Speak replies</span><input id="chkSpoken" type="checkbox" ${voice.spoken ? "checked" : ""} /></label>
      <div class="toggle-row"><span>Voice profile</span><select id="selVoice"><option value="">Best Indian English (Auto)</option>${webVoices.map((v) => `<option value="${esc(v.voiceURI)}" ${voice.voiceURI === v.voiceURI ? "selected" : ""}>${esc(v.name)} (${esc(v.lang)})</option>`).join("")}</select></div>
      <div class="toggle-row"><span>Transcription language</span><select id="selRecLang"><option value="en-IN" ${voice.lang === "en-IN" ? "selected" : ""}>English (India)</option><option value="en-US" ${voice.lang === "en-US" ? "selected" : ""}>English (US)</option><option value="te-IN" ${voice.lang === "te-IN" ? "selected" : ""}>Telugu (India)</option></select></div>
      <label class="slider-row"><span>Speaking speed · ${Math.round(voice.rate * 100)}%</span><input id="rngRate" type="range" min="0.7" max="1.4" step="0.05" value="${voice.rate}" /></label>
      <label class="toggle-row"><span>Continuous conversation until Stop</span><input id="chkCont" type="checkbox" ${voice.continuous ? "checked" : ""} /></label>
      <div class="row"><button id="btnTestVoice" class="btn btn-secondary btn-small">Test voice</button></div>
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Graphics, 3D Crystal & Performance</span><span class="badge">${esc(ui.gfx.quality.toUpperCase())}</span></div>
      <div class="row">
        ${GFX_PROFILES.map((q) => `<button class="pill ${ui.gfx.quality === q ? "active" : ""}" data-gfx="${q}">${q.toUpperCase()}</button>`).join("")}
      </div>
      <label class="slider-row"><span>Animation intensity · ${Math.round(ui.gfx.animationIntensity * 100)}%</span><input id="rngAnim" type="range" min="0.2" max="1" step="0.05" value="${ui.gfx.animationIntensity}" /></label>
      <label class="slider-row"><span>Particle density · ${Math.round(ui.gfx.particleDensity * 100)}%</span><input id="rngPart" type="range" min="0.2" max="1" step="0.05" value="${ui.gfx.particleDensity}" /></label>
      <label class="slider-row"><span>Glow strength · ${Math.round(ui.gfx.glowStrength * 100)}%</span><input id="rngGlow" type="range" min="0.1" max="1" step="0.05" value="${ui.gfx.glowStrength}" /></label>
      <label class="slider-row"><span>Voice visualization sensitivity · ${ui.gfx.voiceSensitivity.toFixed(1)}×</span><input id="rngSens" type="range" min="0.5" max="2" step="0.1" value="${ui.gfx.voiceSensitivity}" /></label>
      <label class="toggle-row"><span>Reduce Motion</span><input id="chkRM" type="checkbox" ${ui.gfx.reduceMotion ? "checked" : ""} /></label>
      <label class="toggle-row"><span>High Contrast Background</span><input id="chkHC" type="checkbox" ${ui.gfx.highContrast ? "checked" : ""} /></label>
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent-bar"></span>Appearance, Privacy &amp; Windows Hardware</span></div>
      <div class="toggle-row"><span>Accent color</span><select id="selAccent"><option value="cyan" ${ui.accent === "cyan" ? "selected" : ""}>Ice Cyan</option><option value="teal" ${ui.accent === "teal" ? "selected" : ""}>Teal</option><option value="rose" ${ui.accent === "rose" ? "selected" : ""}>Rose</option></select></div>
      <div class="mono">Local storage: SQLite schema v${state.schemaVersion || 2} (unencrypted local DB; API keys protected by Windows Credential Manager + DPAPI helpers; zero hidden telemetry).</div>
      <pre class="mono" style="margin:0;white-space:pre-wrap">${esc(t.report || "Loading hardware report…")}</pre>
      <div class="row">
        <button id="btnRefreshHW" class="btn btn-secondary">Refresh status</button>
        <button id="btnStartup" class="btn btn-secondary">${p.startupEnabled ? "Remove from Windows Startup" : "Launch at Windows Login"}</button>
      </div>
    </div>
  </div>`;

  el.querySelectorAll("[data-cmode]").forEach((b) => b.onclick = () => api("/api/control-mode", { mode: b.dataset.cmode }));
  el.querySelectorAll("[data-cmode]").forEach((b) => b.onclick = () => api("/api/control-mode", { mode: b.dataset.cmode }));
  el.querySelectorAll("[data-emode]").forEach((b) => b.onclick = () => api("/api/execution-mode", { mode: b.dataset.emode }));
  el.querySelectorAll("[data-conn-open]").forEach((b) => b.onclick = async () => {
    const appId = b.dataset.connOpen;
    const fields = (b.dataset.connFields || "access_token").split(",").filter(Boolean);
    const label = prompt(`Account label for ${appId} (display name only):`, appId);
    if (!label) return;
    const secrets = {};
    for (const f of fields) {
      const val = prompt(`Enter ${f} for ${appId} (stored in Windows Credential Manager, never SQLite):`, "");
      if (!val) return;
      secrets[f] = val.trim();
    }
    try {
      await api("/api/connections/connect", { appId, accountLabel: label, secrets });
      showToast(`${appId} connected securely in Windows Credential Manager.`);
    } catch (e) { showToast(e.message); }
  });
  el.querySelectorAll("[data-conn-disc]").forEach((b) => b.onclick = () => api("/api/connections/disconnect", { appId: b.dataset.connDisc, revoke: false }));
  el.querySelectorAll("[data-conn-revoke]").forEach((b) => b.onclick = () => api("/api/connections/disconnect", { appId: b.dataset.connRevoke, revoke: true }));
  $("btnAddWaMap")?.addEventListener("click", async () => {
    const name = $("waMapName").value.trim();
    const addr = $("waMapPhone").value.trim();
    if (!name || !addr) { showToast("Enter both name and phone number."); return; }
    try { await api("/api/connections/contact/add", { appId: "whatsapp", displayName: name, address: addr }); $("waMapName").value = ""; $("waMapPhone").value = ""; } catch (e) { showToast(e.message); }
  });
  el.querySelectorAll("[data-del-cmap]").forEach((b) => b.onclick = () => api("/api/connections/contact/delete", { id: Number(b.dataset.delCmap) }));
  el.querySelectorAll("[data-rprof]").forEach((b) => b.onclick = () => api("/api/profile", { profile: b.dataset.rprof }));
  $("btnToggleDiag").onclick = () => { ui.showVoiceDiag = !ui.showVoiceDiag; renderSettings(); };
  $("inpUserName")?.addEventListener("change", (e) => api("/api/preference", { key: "user_name", value: e.target.value.trim() }));
  $("selLang").onchange = (e) => api("/api/preference", { key: "preferred_language", value: e.target.value });
  $("selMode").onchange = (e) => api("/api/preference", { key: "personality_mode", value: e.target.value });
  $("selTone")?.addEventListener("change", (e) => api("/api/preference", { key: "personality_tone", value: e.target.value }));
  $("selRespLen")?.addEventListener("change", (e) => api("/api/preference", { key: "response_length", value: e.target.value }));
  $("btnUnloadModel")?.addEventListener("click", async () => {
    try { await api("/api/models/unload", { tag: state.ollamaModel || "" }); showToast("Requested Ollama model unload."); } catch (e) { showToast(e.message); }
  });
  $("chkScreenAware")?.addEventListener("change", (e) => api("/api/screen/toggle", { enabled: e.target.checked }));
  $("chkProactive")?.addEventListener("change", (e) => api("/api/preference", { key: "proactive_enabled", value: e.target.checked ? "1" : "0" }));
  $("chkFocusMode")?.addEventListener("change", (e) => api("/api/preference", { key: "focus_mode", value: e.target.checked ? "1" : "0" }));
  $("selProvider").onchange = (e) => api("/api/preference", { key: "llm_provider", value: e.target.value });
  $("btnSaveKey").onclick = async () => {
    try {
      await api("/api/secrets", { provider: $("selKeyProv").value, apiKey: $("keyInput").value });
      $("keyInput").value = "";
      showToast("API key updated in Windows Credential Manager.");
    } catch (e) { showToast(e.message); }
  };
  $("selMicDevice")?.addEventListener("change", async (e) => {
    const devId = e.target.value;
    try {
      const snap = isNativeShell() && window.pywebview?.api?.voice_set_device
        ? await window.pywebview.api.voice_set_device(devId)
        : await api("/api/voice/device", { deviceId: devId });
      voice.applyNativeState(snap);
      showToast("Microphone input updated.");
    } catch (err) { showToast(err.message); }
  });
  $("chkNativeVoice").onchange = (e) => api("/api/native-voice/toggle", { enabled: e.target.checked }).catch((err) => showToast(err.message));
  $("selSttProv")?.addEventListener("change", (e) => api("/api/native-voice/option", { key: "stt_provider", value: e.target.value }));
  $("selWhisperModel").onchange = (e) => api("/api/native-voice/option", { key: "model_size", value: e.target.value });
  $("selTts").onchange = (e) => api("/api/native-voice/option", { key: "tts_backend", value: e.target.value });
  $("rngMicSens")?.addEventListener("change", (e) => api("/api/native-voice/option", { key: "sensitivity", value: parseFloat(e.target.value) }));
  $("rngTtsRate")?.addEventListener("change", (e) => api("/api/native-voice/option", { key: "tts_rate", value: parseInt(e.target.value, 10) }));
  $("rngTtsVol")?.addEventListener("change", (e) => api("/api/native-voice/option", { key: "tts_volume", value: parseInt(e.target.value, 10) }));
  $("chkOllama").onchange = (e) => api("/api/preference", { key: "use_ollama", value: e.target.checked ? "1" : "0" });
  $("selOllamaModel")?.addEventListener("change", (e) => api("/api/preference", { key: "ollama_model", value: e.target.value }));
  $("chkSpoken").onchange = (e) => {
    voice.spoken = e.target.checked;
    if (isNativeShell()) api("/api/native-voice/option", { key: "spoken", value: e.target.checked ? "1" : "0" }).catch(() => {});
    if (!e.target.checked) voice.interruptSpeech();
  };
  $("selVoice").onchange = (e) => { voice.voiceURI = e.target.value; };
  $("selRecLang").onchange = (e) => {
    voice.lang = e.target.value;
    if (isNativeShell()) api("/api/native-voice/option", { key: "language", value: e.target.value }).catch(() => {});
  };
  $("rngRate").oninput = (e) => { voice.rate = parseFloat(e.target.value); };
  $("chkCont").onchange = (e) => { voice.continuous = e.target.checked; };
  $("btnTestVoice").onclick = () => voice.speak("Hey, I am Mitra 7 running locally on Windows.", state.language);
  el.querySelectorAll("[data-gfx]").forEach((b) => b.onclick = () => { ui.gfx.quality = b.dataset.gfx; saveGfxSettings(); renderSettings(); });
  $("rngAnim").oninput = (e) => { ui.gfx.animationIntensity = parseFloat(e.target.value); saveGfxSettings(); };
  $("rngPart").oninput = (e) => { ui.gfx.particleDensity = parseFloat(e.target.value); saveGfxSettings(); };
  $("rngGlow").oninput = (e) => { ui.gfx.glowStrength = parseFloat(e.target.value); saveGfxSettings(); };
  $("rngSens").oninput = (e) => { ui.gfx.voiceSensitivity = parseFloat(e.target.value); saveGfxSettings(); };
  $("chkRM").onchange = (e) => { ui.gfx.reduceMotion = e.target.checked; saveGfxSettings(); };
  $("chkHC").onchange = (e) => { ui.gfx.highContrast = e.target.checked; saveGfxSettings(); };
  $("selAccent")?.addEventListener("change", (e) => { ui.accent = e.target.value; storageSet("mitra_accent", ui.accent); applyGfxToRenderers(); });
  $("btnRefreshHW").onclick = () => { refreshSettingsData(); api("/api/ollama/refresh", {}); };
  $("btnStartup").onclick = async () => {
    const res = await api("/api/startup", { enabled: !p.startupEnabled });
    ui.permissions = { ...p, startupEnabled: res.enabled };
    renderSettings();
  };
}

// Approval Modal
function renderApprovalModal() {
  const r = state.review;
  const ov = $("approvalOverlay");
  if (!r) { ov.classList.add("hidden"); return; }
  ov.classList.remove("hidden");
  $("approvalTitle").textContent = r.title;
  $("approvalDetail").textContent = r.detail;
  $("btnApprove").textContent = r.approveLabel || "Approve";
  const wa = Boolean(r.whatsAppRecipient && r.whatsAppMessage);
  $("approvalWaPreview").classList.toggle("hidden", !wa);
  if (wa) {
    $("approvalWaRecipient").textContent = r.whatsAppRecipient;
    $("approvalWaMessage").textContent = `“${r.whatsAppMessage}”`;
  }
  $("approvalReminderFields").classList.toggle("hidden", !r.reminder);
  if (r.reminder) {
    $("remTitleInput").value = r.reminderTitle || "";
    $("remDueInput").value = r.reminderDue || "";
  }
}

function bindClick(id, fn) {
  const el = $(id);
  if (el) el.onclick = fn;
}

bindClick("btnDecline", () => api("/api/approve", { approved: false, approvalId: state.review?.id || null }));
bindClick("btnApprove", () => {
  const edits = state.review?.reminder
    ? { reminderTitle: $("remTitleInput")?.value || "", reminderDue: $("remDueInput")?.value || "" }
    : {};
  api("/api/approve", { approved: true, edits, approvalId: state.review?.id || null });
});

// Global UI bindings (guarded against missing optional elements)
bindClick("btnNavToggle", () => { ui.navOpen = !ui.navOpen; renderNavRail(); setTimeout(drawPrecisionField, 30); });
bindClick("btnLogoHome", () => navigate("home"));
bindClick("btnSettingsTop", () => navigate("settings"));
bindClick("btnImmSettings", () => navigate("settings"));
bindClick("btnMini", () => {
  if (isNativeShell()) window.pywebview.api.win_set_mini_mode(true);
  ui.mini = true; ui.immersive = false; updateModeClasses();
});
bindClick("btnMiniExpand", () => {
  if (isNativeShell()) window.pywebview.api.win_set_mini_mode(false);
  ui.mini = false; updateModeClasses(); requestAnimationFrame(drawPrecisionField);
});
bindClick("btnMiniMic", () => voice.manual());
bindClick("btnImmersive", () => { navigate("home"); ui.immersive = true; updateModeClasses(); requestAnimationFrame(drawPrecisionField); });
bindClick("btnExitImmersive", () => { ui.immersive = false; updateModeClasses(); requestAnimationFrame(drawPrecisionField); });
bindClick("btnWakeSwitch", () => (voice.background ? voice.mute() : voice.enable()));
bindClick("btnDockMic", () => voice.manual());
bindClick("btnToggleType", () => { ui.typing = !ui.typing; renderHomeDockAndHud(); });
bindClick("btnActivity", () => navigate("automation"));
bindClick("btnIssueDiag", () => { ui.showVoiceDiag = true; navigate("settings"); });

// Hold-to-talk button
const holdBtn = $("btnHoldTalk");
if (holdBtn) {
  holdBtn.addEventListener("pointerdown", () => {
    ui.holdingTalk = true;
    holdBtn.classList.add("active");
    voice.beginPushToTalk();
  });
  const endHold = () => {
    if (!ui.holdingTalk) return;
    ui.holdingTalk = false;
    holdBtn.classList.remove("active");
    voice.finishPushToTalk();
  };
  holdBtn.addEventListener("pointerup", endHold);
  holdBtn.addEventListener("pointerleave", endHold);
}

// Quick-Action Strip & Camera Preset Segmented Bar
document.querySelectorAll("[data-quick-cmd]").forEach((b) => {
  b.onclick = () => sendCommand(b.dataset.quickCmd);
});
document.querySelectorAll(".preset-btn").forEach((b) => {
  b.onclick = () => {
    ui.activePreset = b.dataset.preset;
    mainCrystal?.setPreset(ui.activePreset);
    document.querySelectorAll(".preset-btn").forEach((p) => p.classList.toggle("active", p === b));
  };
});

// Persistent Console & Mini Input
const consoleForm = $("consoleForm");
if (consoleForm) {
  consoleForm.onsubmit = (e) => {
    e.preventDefault();
    const inp = $("consoleInput");
    if (inp && inp.value.trim()) { sendCommand(inp.value); inp.value = ""; }
  };
}
bindClick("consoleMic", () => voice.manual());
const miniForm = $("miniForm");
if (miniForm) {
  miniForm.onsubmit = (e) => {
    e.preventDefault();
    const inp = $("miniInput");
    if (inp && inp.value.trim()) { sendCommand(inp.value); inp.value = ""; }
  };
}

// Keyboard Shortcuts (Ctrl+1..7, Ctrl+Alt+M, Escape)
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (state.review) api("/api/approve", { approved: false, approvalId: state.review?.id || null });
    else if (ui.immersive) { ui.immersive = false; updateModeClasses(); requestAnimationFrame(drawPrecisionField); }
    else if (ui.typing) { ui.typing = false; renderHomeDockAndHud(); }
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.altKey && e.key.toLowerCase() === "m") {
    e.preventDefault();
    voice.manual();
    return;
  }
  if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key >= "1" && e.key <= "7") {
    e.preventDefault();
    navigate(PAGES[Number(e.key) - 1].id);
  }
});

// Live Telemetry polling (drives the 3 SVG ring gauges on Home)
async function refreshTelemetry() {
  try {
    ui.telemetry = await api("/api/telemetry");
    if (ui.page === "home") renderTelemetryCard();
  } catch {}
}
setInterval(() => { if (!document.hidden && ui.page === "home") refreshTelemetry(); }, 2500);

// Unified Event Dispatcher (works for both pywebview native bridge & browser SSE dev mode)
function handleServerEvent(msg) {
  if (!msg) return;
  if (msg.type === "voice_level") {
    voice.applyNativeLevel(msg.level, msg.levels, msg.rawRms, msg.peak);
    if (ui.page === "settings" && ui.showVoiceDiag) {
      const dl = $("diagLevel"), dr = $("diagRms"), dp = $("diagPeak"), dn = $("diagNoise"), dv = $("diagVad");
      if (dl) dl.textContent = `${Math.round(voice.level * 100)}%`;
      if (dr) dr.textContent = (voice.rawRms || 0).toFixed(5);
      if (dp) dp.textContent = (voice.peak || 0).toFixed(5);
      if (dn) dn.textContent = (voice.noiseFloor || 0).toFixed(5);
      if (dv) dv.textContent = (voice.vadThreshold || 0).toFixed(5);
    }
    return;
  }
  if (msg.type === "voice_state" && msg.voice) {
    voice.applyNativeState(msg.voice);
    return;
  }
  if (msg.type === "wake") {
    mainCrystal?.triggerWakePulse();
    miniCrystal?.triggerWakePulse();
    return;
  }
  if (msg.type === "set_mini") {
    ui.mini = Boolean(msg.mini);
    updateModeClasses();
    if (!ui.mini) requestAnimationFrame(drawPrecisionField);
    return;
  }
  if (msg.type === "hotkey_listen") {
    voice.manual();
    return;
  }
  if (msg.type === "ai_token") {
    ui.streamingText = String(msg.text || (ui.streamingText + (msg.token || "")));
    if (ui.page === "assistant") {
      const sb = $("streamingBody");
      if (sb) { sb.innerHTML = formatTurnText(ui.streamingText); $("pageAssistant").scrollTop = $("pageAssistant").scrollHeight; }
      else renderAssistant();
    }
    return;
  }
  if (msg.type === "proactive_alert" && msg.alert) {
    ui.proactiveAlerts.unshift(msg.alert);
    ui.proactiveAlerts = ui.proactiveAlerts.slice(0, 20);
    showToast(`${msg.alert.title}: ${msg.alert.message}`);
    return;
  }
  if (msg.state) {
    const prevRunning = state.running;
    state = msg.state;
    if (prevRunning && !state.running) {
      ui.streamingText = "";
      ui.resultVisibleUntil = Date.now() + 4500;
      setTimeout(() => { syncCrystalState(); renderHome(); }, 4600);
    }
    syncCrystalState();
    renderApprovalModal();
    renderHeaderAndDock();
    if (ui.page === "home") renderHome();
    else if (ui.page === "assistant") renderAssistant();
    else if (ui.page === "workspace") renderWorkspace();
    else if (ui.page === "automation") renderAutomation();
    else if (ui.page === "memory") renderMemory();
    else if (ui.page === "learning") renderLearning();
    else if (ui.page === "settings") renderSettings();
  }
  if (msg.type === "speak" && msg.text) {
    if (!isNativeShell()) voice.speak(msg.text, msg.lang || state.language);
  }
  if (msg.type === "navigate" && msg.page) {
    navigate(msg.page);
  }
}
window.__mitraNativeEvent = handleServerEvent;

let _nativeBound = false;
function connectEvents() {
  if (isNativeShell()) {
    $("nativeWinControls")?.classList.remove("hidden");
    if (!_nativeBound) {
      _nativeBound = true;
      bindClick("btnWinMin", () => window.pywebview.api.win_minimize());
      bindClick("btnWinMax", () => window.pywebview.api.win_toggle_maximize());
      bindClick("btnWinClose", () => window.pywebview.api.win_hide_to_tray());
    }
    api("/api/state").then((st) => handleServerEvent({ type: "state", state: st })).catch(() => {});
    if (window.pywebview?.api?.voice_status) {
      window.pywebview.api.voice_status().then((vs) => voice.applyNativeState(vs)).catch(() => {});
    }
    refreshTelemetry();
    return;
  }
  // Only open EventSource when served over http(s) (never on about:blank / file:// opaque origins)
  if (window.location.protocol !== "http:" && window.location.protocol !== "https:") return;
  const tok = getSessionToken();
  const sseUrl = tok ? `/api/events?token=${encodeURIComponent(tok)}` : "/api/events";
  const es = new EventSource(sseUrl);
  es.onmessage = (ev) => {
    try { handleServerEvent(JSON.parse(ev.data)); } catch {}
  };
  es.onerror = () => {
    es.close();
    setTimeout(connectEvents, 2000);
  };
}

// Initial boot — render clock, nav rail, all 6 cards, and ambient field immediately
updateClock();
updateModeClasses();
renderHeaderAndDock();
renderHome();
requestAnimationFrame(drawPrecisionField);
window.__mitraBootOk = true;
window.addEventListener("pywebviewready", () => {
  connectEvents();
});
if (isNativeShell()) {
  connectEvents();
} else if (window.location.protocol === "http:" || window.location.protocol === "https:") {
  refreshTelemetry();
  connectEvents();
}
