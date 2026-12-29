/**
 * MITRA 6 for Windows — Frontend Cockpit Application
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

const ui = {
  page: "home",
  navOpen: false,
  drawer: null, // null | 'activity' | 'instruments'
  typing: false,
  immersive: false,
  mini: new URLSearchParams(location.search).get("mode") === "mini",
  showVoiceDiag: false,
  workspaceFilter: "",
  memoryFilter: "",
  editingNoteId: null,
  selectedTopic: "Java loops",
  fps: 0,
  telemetry: null,
  permissions: null,
  apps: [],
  sapiVoices: [],
  gfx: loadGfxSettings(),
  accent: localStorage.getItem("mitra_accent") || "cyan",
  resultVisibleUntil: 0,
};

function loadGfxSettings() {
  const sysReduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches || false;
  const saved = JSON.parse(localStorage.getItem("mitra_gfx") || "{}");
  return {
    quality: saved.quality || "ultra",
    animationIntensity: saved.animationIntensity ?? 0.85,
    particleDensity: saved.particleDensity ?? 0.85,
    glowStrength: saved.glowStrength ?? 0.85,
    voiceSensitivity: saved.voiceSensitivity ?? 1.0,
    reduceMotion: saved.reduceMotion ?? sysReduced,
    highContrast: saved.highContrast ?? false,
  };
}
function saveGfxSettings() {
  localStorage.setItem("mitra_gfx", JSON.stringify(ui.gfx));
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
  useOllama: false, ollamaModel: "", ollama: { available: false, models: [] },
  context: { recentContext: [] }, notes: [], projects: [], aliases: [],
  audit: [], learningRecords: [], reminders: [],
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 4000);
}

async function api(path, body = null) {
  const opts = body !== null
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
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

// Voice Controller
const voice = new MitraVoice({
  onChange: () => {
    syncCrystalState();
    renderHeaderAndDock();
    if (ui.page === "settings" && ui.showVoiceDiag) renderSettings();
  },
  onWake: () => {
    mainCrystal?.triggerWakePulse();
    miniCrystal?.triggerWakePulse();
  },
  onCommand: (text) => sendCommand(text, "voice"),
});

// 3D Crystal Renderers
const mainCrystal = new MitraCrystalRenderer($("crystalCanvas"), {
  onFps: (fps) => {
    ui.fps = fps;
    if (ui.drawer === "instruments" && ui.page === "home") renderDrawer();
  },
  onTapCore: () => {
    if (!state.review && !state.running) voice.manual();
  },
});
const miniCrystal = new MitraCrystalRenderer($("miniCrystalCanvas"), {
  mini: true,
  onTapCore: () => voice.manual(),
});

function applyGfxToRenderers() {
  document.body.classList.toggle("high-contrast", ui.gfx.highContrast);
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
      ? (state.currentStage || "Working…")
      : (voice.partial || (voice.phase !== "off" ? voice.statusLabel : (state.lastVerifiedEvent || "Ready")));
  }
}

// Continuous audio meter sync into crystal
function meterLoop() {
  requestAnimationFrame(meterLoop);
  const lvl = voice.speaking ? (0.35 + 0.30 * Math.abs(Math.sin(performance.now() * 0.012))) : voice.level;
  for (const r of [mainCrystal, miniCrystal]) {
    if (!r || r.failed) continue;
    r.micLevel = lvl;
    for (let i = 0; i < 24; i++) {
      r.levels[i] = voice.speaking
        ? Math.max(0.08, 0.55 * Math.abs(Math.sin(performance.now() * 0.01 + i * 0.6)))
        : voice.levels[i];
    }
  }
  const bars = document.querySelectorAll("#dockMeter span");
  bars.forEach((b, i) => {
    const v = voice.speaking ? Math.abs(Math.sin(performance.now() * 0.012 + i * 0.5)) * 0.85 : (voice.levels[i % 24] || 0);
    b.style.height = `${Math.round(4 + v * 26)}px`;
  });
}
meterLoop();

// PrecisionField ambient spiral canvas (ported from Optics.swift)
function drawPrecisionField() {
  const c = $("precisionField");
  if (!c) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = c.clientWidth, h = c.clientHeight;
  if (w < 10 || h < 10) return;
  c.width = w * dpr; c.height = h * dpr;
  const ctx = c.getContext("2d");
  ctx.scale(dpr, dpr);
  const footer = 168;
  const stage = Math.min(h - footer, w * 0.78);
  const r = Math.max(40, stage * 0.447);
  const cx = w / 2, cy = (h - footer) / 2;

  const bg = ctx.createRadialGradient(cx, cy, 0, cx, cy, r * 2.1);
  bg.addColorStop(0, "#04386e");
  bg.addColorStop(0.32, "#051f40");
  bg.addColorStop(0.68, "#051126");
  bg.addColorStop(1, ui.gfx.highContrast ? "#02050d" : "#040a18");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  ctx.save();
  ctx.translate(cx, cy);
  const alphaBoost = ui.gfx.highContrast ? 0.46 : 0.29;
  for (let i = 1; i <= 420; i++) {
    const ang = i * 2.39996;
    const d = r * (0.76 + (i % 47) / 31);
    const x = Math.cos(ang) * d * 1.23;
    const y = Math.sin(ang) * d * 0.73;
    const sz = i % 13 === 0 ? 1.65 : 0.95;
    ctx.fillStyle = `rgba(121,232,255,${alphaBoost * (i % 11) / 11})`;
    ctx.beginPath();
    ctx.arc(x, y, sz, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.scale(1, 0.049);
  const hz = ctx.createRadialGradient(0, 0, 0, 0, 0, r * 1.92);
  hz.addColorStop(0, "rgba(121,232,255,0.22)");
  hz.addColorStop(0.45, "rgba(121,232,255,0.06)");
  hz.addColorStop(1, "rgba(121,232,255,0)");
  ctx.fillStyle = hz;
  ctx.beginPath();
  ctx.arc(0, 0, r * 1.92, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}
window.addEventListener("resize", drawPrecisionField);

// Navigation & Shell
function renderNavRail() {
  const rail = $("navRail");
  rail.classList.toggle("hidden", !ui.navOpen || ui.immersive);
  rail.innerHTML = PAGES.filter((p) => p.id !== "settings").map((p) => `
    <button class="icon-btn ${ui.page === p.id ? "selected" : ""}" data-page="${p.id}" title="${p.label}">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">${p.icon}</svg>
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
    drawPrecisionField();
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
  if (ui.immersive) $("navRail").classList.add("hidden");
}

function renderHeaderAndDock() {
  const sw = $("btnWakeSwitch");
  sw.classList.toggle("live", voice.live);
  $("wakeSwitchText").textContent = voice.live && voice.phase !== "wake"
    ? "Microphone on"
    : (voice.background ? "Wake listening" : "Microphone off");

  const issueBanner = $("issueBanner");
  if (voice.issue && ui.page !== "home") {
    issueBanner.classList.remove("hidden");
    $("issueBannerText").textContent = voice.issue;
  } else {
    issueBanner.classList.add("hidden");
  }

  renderHome();
}

function renderHome() {
  if (ui.page !== "home") return;
  let prompt = "Start a conversation";
  let sub = "Click the crystal to speak once, or press Enable Microphone.";
  if (voice.partial) { prompt = voice.partial; sub = "Listening…"; }
  else if (voice.speaking) { prompt = state.turns.filter((t) => t.author !== "You").slice(-1)[0]?.text.split("\n")[0] || "Speaking…"; sub = "Speaking locally"; }
  else if (state.review) { prompt = state.review.title; sub = "Review the confirmation dialog on screen."; }
  else if (state.running) { prompt = state.activeMissionQuery; sub = state.currentStage || "Processing…"; }
  else if (voice.phase === "error") { prompt = voice.issue; sub = "Check microphone permission or type a command."; }
  else if (voice.phase === "command") { prompt = "I’m listening."; sub = "Say a command in English or Telugu + English."; }
  else if (voice.phase === "followUp") { prompt = "What’s next?"; sub = voice.remaining !== null ? `Listening for ${voice.remaining}s` : "Say continue, quiz me, or a new command."; }
  else if (Date.now() < ui.resultVisibleUntil && state.lastVerifiedEvent) { prompt = state.lastRunFailed ? state.lastError : state.lastVerifiedEvent; sub = state.lastRunFailed ? "Action stopped" : "Verified"; }
  else if (voice.phase === "wake") { prompt = "Ready when you are."; sub = `Say “Hey Mitra” or “Mitra” · ${voice.supported ? "Web Speech ready" : "Keyboard ready"}`; }

  $("homePrompt").textContent = prompt.length > 110 ? prompt.slice(0, 108) + "…" : prompt;
  $("homePrompt").style.color = voice.phase === "error" ? "var(--amber)" : "var(--text)";
  $("homeSubprompt").textContent = sub;

  const dock = $("dockCenter");
  if (ui.typing) {
    if (!$("dockTypeInput")) {
      dock.innerHTML = `<input id="dockTypeInput" class="dock-input" type="text" placeholder="Type a command (e.g. Open Chrome)…" /><button id="dockSendBtn" class="btn btn-primary btn-small">Send</button>`;
      const inp = $("dockTypeInput");
      inp.focus();
      inp.onkeydown = (e) => {
        if (e.key === "Enter") { sendCommand(inp.value); inp.value = ""; ui.typing = false; renderHome(); }
        if (e.key === "Escape") { ui.typing = false; renderHome(); }
      };
      $("dockSendBtn").onclick = () => { sendCommand(inp.value); inp.value = ""; ui.typing = false; renderHome(); };
    }
  } else if (!voice.live || voice.phase === "error" || (!voice.background && voice.phase === "off")) {
    const label = voice.phase === "error" ? "Retry Microphone" : "Enable Microphone";
    dock.innerHTML = `<button id="btnEnableMic" class="primary-pill">🎙 ${label}</button>`;
    $("btnEnableMic").onclick = () => voice.enable();
  } else {
    const bars = Array.from({ length: 14 }, () => `<span></span>`).join("");
    dock.innerHTML = `
      <button id="btnDockMic" class="icon-btn ${voice.phase === "command" ? "selected" : ""}" title="Listen now">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/></svg>
      </button>
      <div id="dockMeter" class="meter-bars" title="Hold to talk">${bars}</div>
      ${voice.phase !== "wake" || state.running ? `<button id="btnDockStop" class="icon-btn" title="Stop">■</button>` : ""}
    `;
    $("btnDockMic").onclick = () => voice.manual();
    const meter = $("dockMeter");
    meter.onpointerdown = () => voice.beginPushToTalk();
    meter.onpointerup = () => voice.finishPushToTalk();
    const stopBtn = $("btnDockStop");
    if (stopBtn) stopBtn.onclick = () => { voice.stop(); api("/api/stop", {}); };
  }

  renderDrawer();
}

function renderScale(title, valText, frac) {
  const ticks = Array.from({ length: 28 }, (_, i) => {
    const on = i < Math.round(28 * Math.min(1, Math.max(0, frac)));
    return `<span class="meter-tick ${i % 5 === 0 ? "tall" : ""} ${on ? "on" : ""}"></span>`;
  }).join("");
  return `<div><div class="drawer-metric"><span class="k">${esc(title)}</span><strong>${esc(valText)}</strong></div><div class="meter-bar-row" style="margin-top:5px">${ticks}</div></div>`;
}

function renderDrawer() {
  const el = $("sideDrawer");
  const showMission = state.running || (Date.now() < ui.resultVisibleUntil && state.lastVerifiedEvent);
  if (!showMission && !ui.drawer) {
    el.classList.add("hidden");
    return;
  }
  el.classList.remove("hidden");
  $("btnActivity").classList.toggle("selected", ui.drawer === "activity");
  $("btnInstruments").classList.toggle("selected", ui.drawer === "instruments");

  if (showMission) {
    const steps = (state.activePlan?.steps || []).map((s, i) => {
      const done = i < Math.round(state.progressFraction * (state.activePlan?.steps.length || 1));
      return `<div class="drawer-metric"><span style="color:${done ? "var(--green)" : "var(--text)"}">${done ? "✓" : (i === state.activeStepIndex && state.running ? "◉" : "○")} ${esc(s.title)}</span></div>`;
    }).join("");
    el.innerHTML = `
      <div class="row-between"><span class="eyebrow">${state.running ? esc(state.currentStage || "WORKING") : (state.lastRunFailed ? "ACTION STOPPED" : "COMPLETED")}</span></div>
      <strong>${esc(state.activeMissionQuery || state.lastVerifiedEvent)}</strong>
      ${steps}
      ${!state.running ? `<p class="muted" style="margin:0">${esc(state.lastRunFailed ? state.lastError : state.lastVerifiedEvent)}</p>` : ""}
    `;
    return;
  }

  if (ui.drawer === "instruments") {
    const t = ui.telemetry || {};
    const sysFrac = (t.systemUsedGiB || 0) / Math.max(1, t.systemTotalGiB || 1);
    el.innerHTML = `
      <span class="eyebrow">INSTRUMENTS</span>
      <div class="row-between" style="align-items:baseline;gap:10px">
        <div style="flex-shrink:0"><span style="font-size:28px;font-weight:500">${ui.fps || "—"}</span> <span class="muted">FPS</span></div>
        <span class="mono v-trunc" title="${esc(t.gpuName || "WebGL2")}">${esc(t.gpuName || "WebGL2")}</span>
      </div>
      <div class="divider"></div>
      ${renderScale("MITRA CPU", `${t.processCPUPercent ?? 0}%`, (t.processCPUPercent || 0) / 100)}
      ${renderScale("System RAM", `${t.systemUsedGiB ?? 0} GB`, sysFrac)}
      ${t.batteryPercent !== null && t.batteryPercent !== undefined ? renderScale("Battery", `${t.batteryPercent}%`, t.batteryPercent / 100) : ""}
      <div class="divider"></div>
      <div class="drawer-metric"><span class="k">Active window</span><span class="v-trunc" title="${esc(state.context?.frontmostExternalApp || "MITRA")}">${esc(state.context?.frontmostExternalApp || "MITRA")}</span></div>
      <div class="drawer-metric"><span class="k">App RAM</span><span>${t.processMemoryMB ?? 0} MB</span></div>
      <div class="drawer-metric"><span class="k">Power</span><span>${esc(t.powerSourceLabel || "AC")}</span></div>
      <div class="drawer-metric"><span class="k">Project</span><span>${esc(state.projectName || "None")}</span></div>
    `;
  } else {
    const items = (state.context?.recentContext || []).slice(0, 6).map((c) => `
      <div class="drawer-metric"><span style="color:${c.status === "error" ? "var(--amber)" : "var(--green)"}">${c.status === "error" ? "!" : "✓"}</span><span style="flex:1">${esc(c.target || c.intent)}</span></div>
    `).join("") || `<span class="muted">No recent actions</span>`;
    el.innerHTML = `
      <strong style="font-size:14px">🛡 On this PC</strong>
      <div class="muted" style="line-height:1.6">
        MITRA Core · Local<br/>
        Microphone · ${voice.live ? "Active" : "Off"}<br/>
        Voice · ${voice.spoken ? "Enabled" : "Muted"}<br/>
        Language · ${esc(state.language)}
      </div>
      <div class="divider"></div>
      <span class="eyebrow">RECENT ACTIVITY</span>
      ${items}
      <button id="btnViewActivity" class="btn btn-secondary btn-small">View activity</button>
    `;
    $("btnViewActivity").onclick = () => navigate("automation");
  }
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
  const body = state.turns.length
    ? state.turns.map(renderTurnCard).join("")
    : `<div class="empty-state">
         <h2>What would you like to do?</h2>
         <div class="row">
           <button class="pill starter" data-cmd="Open Chrome">Open Chrome</button>
           <button class="pill starter" data-cmd="Open WhatsApp">Open WhatsApp</button>
           <button class="pill starter" data-cmd="Naaku Java explain chey">Learn Java (Telugu+EN)</button>
           <button class="pill starter" data-cmd="Open Downloads">Open Downloads</button>
           <button class="pill starter" data-cmd="What can you do">Capabilities</button>
         </div>
       </div>`;
  el.innerHTML = `<div class="page-inner">
    <div class="row-between page-header">
      <div><h1>Conversation</h1><p>English and Telugu + English · Local MITRA Core on Windows</p></div>
      <div class="row">
        ${state.turns.length ? `<button id="btnClearChat" class="btn btn-secondary">New conversation</button>` : ""}
        <button id="btnBackFocus" class="btn btn-secondary">Focus view</button>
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
  $("btnClearChat")?.addEventListener("click", () => api("/api/clear", {}));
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
      <div class="panel-head"><span class="panel-title">Project Workspace</span><span class="badge">${state.project ? "ACTIVE" : "NONE"}</span></div>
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
        <div class="panel-head"><span class="panel-title">Recently Modified Files</span><span class="badge">${filtered.length} FILES</span></div>
        <input id="wsFilter" class="text-input" placeholder="Filter project files…" value="${esc(ui.workspaceFilter)}" />
        <div style="max-height:320px;overflow-y:auto">
          ${filtered.slice(0, 60).map((f) => `<button class="file-item ${state.selectedFile === f.path ? "selected" : ""}" data-path="${esc(f.path)}"><span>${esc(f.rel)}</span></button>`).join("") || `<p class="muted">No matching source files.</p>`}
        </div>
      </div>
    ` : ""}
    <div class="panel">
      <span class="panel-title">Downloads & Folder Operations</span>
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
  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Automation</h1><p>Review requests, Windows readiness, app registry, and action history</p></div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title">Execution Pipeline</span><span class="badge">${state.running ? "ACTIVE" : "READY"}</span></div>
      <div class="stage-strip">${stages}</div>
    </div>
    <div class="panel">
      <span class="panel-title">Windows Readiness</span>
      <div class="list-row"><span>Windows.Media.Ocr (Screen Text)</span><span class="badge ${p.windowsOcr ? "green" : "amber"}">${p.windowsOcr ? "READY" : "CHECK"}</span></div>
      <div class="list-row"><span>Desktop Automation (ctypes / Explorer)</span><span class="badge ${p.desktopAutomation ? "green" : "amber"}">${p.desktopAutomation ? "READY" : "UNAVAILABLE"}</span></div>
      <div class="list-row"><span>Reminders</span><span class="badge green">${esc(p.reminders || "Local SQLite + Toast")}</span></div>
      <div class="list-row"><span>Microphone (Browser Web Speech)</span><span class="badge">${voice.live ? "ACTIVE" : "BROWSER-MANAGED"}</span></div>
    </div>
    <div class="panel">
      <span class="panel-title">Application Registry & Direct Launch</span>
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
      <span class="panel-title">Explicit Approval Tools</span>
      <div class="row">
        <button class="btn btn-secondary" data-cmd="What is visible on my screen?">Read Screen Text…</button>
        <button class="btn btn-secondary" data-cmd="Take a screenshot">Take Screenshot…</button>
        <button class="btn btn-secondary" data-cmd="Remind me to take a break in 30 minutes">Create Reminder…</button>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title">Action History</span><button id="btnClearAudit" class="btn btn-danger btn-small">Clear</button></div>
      <div style="max-height:260px;overflow-y:auto">
        ${(state.audit || []).slice(0, 35).map((a) => `<div class="mono" style="padding:3px 0">${esc(a.text)}</div>`).join("") || `<p class="muted">No actions recorded yet.</p>`}
      </div>
    </div>
  </div>`;
  $("chkDirectApps").onchange = (e) => api("/api/preference", { key: "direct_apps", value: e.target.checked ? "1" : "0" });
  $("chkAutoOpen").onchange = (e) => api("/api/preference", { key: "auto_open", value: e.target.checked ? "1" : "0" });
  $("btnClearAudit").onclick = () => api("/api/audit/clear", {});
  el.querySelectorAll("[data-open-app]").forEach((b) => b.onclick = () => sendCommand(`Open ${b.dataset.openApp}`));
  el.querySelectorAll("[data-cmd]").forEach((b) => b.onclick = () => sendCommand(b.dataset.cmd));
}

// MEMORY PAGE
function renderMemory() {
  const el = $("pageMemory");
  const f = ui.memoryFilter.toLowerCase();
  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Memory</h1><p>Saved project folders, Telugu/English shortcuts, reminders, and local SQLite notes</p></div>
    <input id="memFilter" class="text-input" placeholder="Search notes, folders, and shortcuts…" value="${esc(ui.memoryFilter)}" />

    <div class="panel">
      <div class="panel-head"><span class="panel-title">Saved Project Locations</span><span class="badge">${state.projects.length}</span></div>
      <div class="row">
        <input id="projAlias" class="text-input grow" placeholder="Alias (e.g. main project)" />
        <input id="projPath" class="text-input grow" placeholder="Path (e.g. Documents/Projects)" />
        <button id="btnSaveProj" class="btn btn-primary">Save</button>
      </div>
      ${state.projects.filter((p) => !f || (p.alias + p.path).toLowerCase().includes(f)).map((p) => `
        <div class="list-row">
          <div><strong style="color:var(--accent)">${esc(p.alias)}</strong><div class="mono">${esc(p.path)}</div></div>
          <div class="row">
            <button class="btn btn-secondary btn-small" data-cmd="Open ${esc(p.alias)}">Open</button>
            <button class="btn btn-secondary btn-small" data-active-proj="${esc(p.path)}">Set Active</button>
            <button class="btn btn-danger btn-small" data-del-proj="${p.id}">Delete</button>
          </div>
        </div>
      `).join("")}
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title">Custom Command Shortcuts</span><span class="badge">TELUGU / ENGLISH</span></div>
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
      <div class="panel-head"><span class="panel-title">Reminders</span><span class="badge">${state.reminders.length}</span></div>
      ${state.reminders.map((r) => `
        <div class="list-row"><span>${r.delivered ? "✓" : "⏰"} ${esc(r.title)} <span class="mono">(${esc(r.dueIso.replace("T", " "))})</span></span><button class="btn btn-danger btn-small" data-del-rem="${r.id}">Delete</button></div>
      `).join("") || `<span class="muted">No reminders scheduled.</span>`}
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title">Notes & Preferences</span><a class="btn btn-secondary btn-small" href="/api/export" download="mitra-memory.json" style="text-decoration:none;display:inline-flex;align-items:center">Export JSON</a></div>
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
    renderMemory();
    const inp = $("memFilter");
    if (inp) { inp.focus(); inp.setSelectionRange(pos, pos); }
  };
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
      <span class="panel-title">Choose a topic</span>
      <div class="row">${TOPICS.map((t) => `<button class="pill ${ui.selectedTopic.toLowerCase() === t.toLowerCase() ? "active" : ""}" data-topic="${t}">${t}</button>`).join("")}</div>
      <div class="row">
        <button id="btnStartLesson" class="btn btn-primary">Start Lesson</button>
        <button id="btnQuizTopic" class="btn btn-secondary">Quiz Me</button>
        <button id="btnSaveTopic" class="btn btn-secondary">Save Topic</button>
      </div>
    </div>
    ${lastStudy ? `${renderTurnCard(lastStudy)}<div class="row"><button class="btn btn-secondary" data-cmd="Continue">Continue Lesson</button><button class="btn btn-secondary" data-cmd="Quiz me">Quiz Me</button></div>` : ""}
    <div class="panel">
      <span class="panel-title">Learning Progress</span>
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
    const [tel, perms, voices] = await Promise.all([api("/api/telemetry"), api("/api/permissions"), api("/api/voices")]);
    ui.telemetry = tel;
    ui.permissions = perms;
    ui.sapiVoices = voices.voices || [];
    if (ui.page === "settings") renderSettings();
  } catch {}
}

function renderSettings() {
  const el = $("pageSettings");
  const webVoices = voice.availableVoices;
  const t = ui.telemetry || {};
  const p = ui.permissions || {};
  const ol = state.ollama || { available: false, models: [] };

  el.innerHTML = `<div class="page-inner">
    <div class="page-header"><h1>Settings</h1><p>Voice profiles, 3D crystal graphics, optional local Ollama, and Windows hardware diagnostics</p></div>

    <div class="panel">
      <div class="row-between">
        <span class="panel-title">Voice Diagnostics</span>
        <button id="btnToggleDiag" class="btn btn-secondary btn-small">${ui.showVoiceDiag ? "Hide" : "Expand"}</button>
      </div>
      ${ui.showVoiceDiag ? `
        <div class="mono" style="line-height:1.8">
          Engine: ${voice.supported ? "Web Speech API (Chrome/Edge)" : "Unavailable (use Chrome/Edge)"}<br/>
          Status: ${esc(voice.statusLabel)} · Permission: ${esc(voice.permission)}<br/>
          Device: ${esc(voice.deviceLabel)} · Audio level: ${Math.round(voice.level * 100)}%<br/>
          Last transcript: ${esc(voice.lastTranscript || "(none)")}<br/>
          Windows SAPI voices: ${ui.sapiVoices.map((v) => esc(v.name)).join(", ") || "loading…"}
        </div>
      ` : ""}
    </div>

    <div class="panel">
      <span class="panel-title">Conversation & Optional Local AI</span>
      <div class="toggle-row"><span>Reply language</span><select id="selLang">${LANGUAGES.map((l) => `<option ${state.language === l ? "selected" : ""}>${l}</option>`).join("")}</select></div>
      <div class="toggle-row"><span>Personality style</span><select id="selMode">${MODES.map((m) => `<option ${state.mode === m ? "selected" : ""}>${m}</option>`).join("")}</select></div>
      <div class="divider"></div>
      <div class="row-between">
        <span style="font-size:13.5px">Local Ollama status</span>
        <span class="badge ${ol.available ? "green" : "amber"}">${ol.available ? `DETECTED · ${ol.models.length} MODEL(S)` : "NOT RUNNING"}</span>
      </div>
      <label class="toggle-row">
        <span>Optional local Ollama fallback for open-ended queries</span>
        <input id="chkOllama" type="checkbox" ${state.useOllama ? "checked" : ""} />
      </label>
      ${ol.models?.length ? `<div class="toggle-row"><span>Ollama model</span><select id="selOllamaModel">${ol.models.map((m) => `<option ${state.ollamaModel === m ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></div>` : `<span class="muted">Start Ollama locally to enable optional LLM answers (MITRA Core stays deterministic by default).</span>`}
    </div>

    <div class="panel">
      <span class="panel-title">Voice Synthesis & Listening</span>
      <label class="toggle-row"><span>Speak replies</span><input id="chkSpoken" type="checkbox" ${voice.spoken ? "checked" : ""} /></label>
      <div class="toggle-row"><span>Voice profile</span><select id="selVoice"><option value="">Best Indian English (Auto)</option>${webVoices.map((v) => `<option value="${esc(v.voiceURI)}" ${voice.voiceURI === v.voiceURI ? "selected" : ""}>${esc(v.name)} (${esc(v.lang)})</option>`).join("")}</select></div>
      <div class="toggle-row"><span>Transcription language</span><select id="selRecLang"><option value="en-IN" ${voice.lang === "en-IN" ? "selected" : ""}>English (India)</option><option value="en-US" ${voice.lang === "en-US" ? "selected" : ""}>English (US)</option><option value="te-IN" ${voice.lang === "te-IN" ? "selected" : ""}>Telugu (India)</option></select></div>
      <label class="slider-row"><span>Speaking speed · ${Math.round(voice.rate * 100)}%</span><input id="rngRate" type="range" min="0.7" max="1.4" step="0.05" value="${voice.rate}" /></label>
      <label class="toggle-row"><span>Continuous conversation until Stop</span><input id="chkCont" type="checkbox" ${voice.continuous ? "checked" : ""} /></label>
      <div class="row"><button id="btnTestVoice" class="btn btn-secondary btn-small">Test voice</button></div>
    </div>

    <div class="panel">
      <div class="panel-head"><span class="panel-title">Graphics, 3D Crystal & Performance</span><span class="badge">${esc(ui.gfx.quality.toUpperCase())}</span></div>
      <div class="row">
        ${["ultra", "balanced", "eco"].map((q) => `<button class="pill ${ui.gfx.quality === q ? "active" : ""}" data-gfx="${q}">${q.toUpperCase()}</button>`).join("")}
      </div>
      <label class="slider-row"><span>Animation intensity · ${Math.round(ui.gfx.animationIntensity * 100)}%</span><input id="rngAnim" type="range" min="0.2" max="1" step="0.05" value="${ui.gfx.animationIntensity}" /></label>
      <label class="slider-row"><span>Particle density · ${Math.round(ui.gfx.particleDensity * 100)}%</span><input id="rngPart" type="range" min="0.2" max="1" step="0.05" value="${ui.gfx.particleDensity}" /></label>
      <label class="slider-row"><span>Glow strength · ${Math.round(ui.gfx.glowStrength * 100)}%</span><input id="rngGlow" type="range" min="0.1" max="1" step="0.05" value="${ui.gfx.glowStrength}" /></label>
      <label class="slider-row"><span>Voice visualization sensitivity · ${ui.gfx.voiceSensitivity.toFixed(1)}×</span><input id="rngSens" type="range" min="0.5" max="2" step="0.1" value="${ui.gfx.voiceSensitivity}" /></label>
      <label class="toggle-row"><span>Reduce Motion</span><input id="chkRM" type="checkbox" ${ui.gfx.reduceMotion ? "checked" : ""} /></label>
      <label class="toggle-row"><span>High Contrast Background</span><input id="chkHC" type="checkbox" ${ui.gfx.highContrast ? "checked" : ""} /></label>
    </div>

    <div class="panel">
      <span class="panel-title">Appearance & Windows Hardware</span>
      <div class="toggle-row"><span>Accent color</span><select id="selAccent"><option value="cyan" ${ui.accent === "cyan" ? "selected" : ""}>Cyan / Indigo</option><option value="teal" ${ui.accent === "teal" ? "selected" : ""}>Teal</option><option value="rose" ${ui.accent === "rose" ? "selected" : ""}>Rose</option></select></div>
      <pre class="mono" style="margin:0;white-space:pre-wrap">${esc(t.report || "Loading hardware report…")}</pre>
      <div class="row">
        <button id="btnRefreshHW" class="btn btn-secondary">Refresh status</button>
        <button id="btnStartup" class="btn btn-secondary">${p.startupEnabled ? "Remove from Windows Startup" : "Launch at Windows Login"}</button>
      </div>
    </div>
  </div>`;

  $("btnToggleDiag").onclick = () => { ui.showVoiceDiag = !ui.showVoiceDiag; renderSettings(); };
  $("selLang").onchange = (e) => api("/api/preference", { key: "preferred_language", value: e.target.value });
  $("selMode").onchange = (e) => api("/api/preference", { key: "personality_mode", value: e.target.value });
  $("chkOllama").onchange = (e) => api("/api/preference", { key: "use_ollama", value: e.target.checked ? "1" : "0" });
  $("selOllamaModel")?.addEventListener("change", (e) => api("/api/preference", { key: "ollama_model", value: e.target.value }));
  $("chkSpoken").onchange = (e) => { voice.spoken = e.target.checked; if (!e.target.checked) voice.interruptSpeech(); };
  $("selVoice").onchange = (e) => { voice.voiceURI = e.target.value; };
  $("selRecLang").onchange = (e) => { voice.lang = e.target.value; };
  $("rngRate").oninput = (e) => { voice.rate = parseFloat(e.target.value); };
  $("chkCont").onchange = (e) => { voice.continuous = e.target.checked; };
  $("btnTestVoice").onclick = () => voice.speak("Hey, I am Mitra running locally on Windows.", state.language);
  el.querySelectorAll("[data-gfx]").forEach((b) => b.onclick = () => { ui.gfx.quality = b.dataset.gfx; saveGfxSettings(); renderSettings(); });
  $("rngAnim").oninput = (e) => { ui.gfx.animationIntensity = parseFloat(e.target.value); saveGfxSettings(); };
  $("rngPart").oninput = (e) => { ui.gfx.particleDensity = parseFloat(e.target.value); saveGfxSettings(); };
  $("rngGlow").oninput = (e) => { ui.gfx.glowStrength = parseFloat(e.target.value); saveGfxSettings(); };
  $("rngSens").oninput = (e) => { ui.gfx.voiceSensitivity = parseFloat(e.target.value); saveGfxSettings(); };
  $("chkRM").onchange = (e) => { ui.gfx.reduceMotion = e.target.checked; saveGfxSettings(); };
  $("chkHC").onchange = (e) => { ui.gfx.highContrast = e.target.checked; saveGfxSettings(); };
  $("selAccent").onchange = (e) => { ui.accent = e.target.value; localStorage.setItem("mitra_accent", ui.accent); applyGfxToRenderers(); };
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

$("btnDecline").onclick = () => api("/api/approve", { approved: false });
$("btnApprove").onclick = () => {
  const edits = state.review?.reminder
    ? { reminderTitle: $("remTitleInput").value, reminderDue: $("remDueInput").value }
    : {};
  api("/api/approve", { approved: true, edits });
};

// Global UI bindings
$("btnNavToggle").onclick = () => { ui.navOpen = !ui.navOpen; renderNavRail(); };
$("btnLogoHome").onclick = () => navigate("home");
$("btnSettingsTop").onclick = () => navigate("settings");
$("btnImmSettings").onclick = () => navigate("settings");
$("btnMini").onclick = () => { ui.mini = true; ui.immersive = false; updateModeClasses(); };
$("btnMiniExpand").onclick = () => { ui.mini = false; updateModeClasses(); drawPrecisionField(); };
$("btnMiniMic").onclick = () => voice.manual();
$("btnImmersive").onclick = () => { ui.immersive = true; ui.mini = false; navigate("home"); ui.immersive = true; updateModeClasses(); drawPrecisionField(); };
$("btnExitImmersive").onclick = () => { ui.immersive = false; updateModeClasses(); drawPrecisionField(); };
$("btnWakeSwitch").onclick = () => (voice.background || voice.live ? voice.mute() : voice.enable());
$("btnToggleType").onclick = () => { ui.typing = !ui.typing; renderHome(); };
$("btnActivity").onclick = () => { ui.drawer = ui.drawer === "activity" ? null : "activity"; renderDrawer(); };
$("btnInstruments").onclick = () => { ui.drawer = ui.drawer === "instruments" ? null : "instruments"; if (ui.drawer === "instruments") refreshTelemetry(); renderDrawer(); };
$("btnIssueDiag").onclick = () => { ui.showVoiceDiag = true; navigate("settings"); };

$("btnQuickMenu").onclick = (e) => { e.stopPropagation(); $("quickMenu").classList.toggle("hidden"); $("cameraMenu").classList.add("hidden"); };
$("btnCamera").onclick = (e) => { e.stopPropagation(); $("cameraMenu").classList.toggle("hidden"); $("quickMenu").classList.add("hidden"); };
$("quickMenu").querySelectorAll("button").forEach((b) => b.onclick = () => { $("quickMenu").classList.add("hidden"); sendCommand(b.dataset.cmd); });
$("cameraMenu").querySelectorAll("button").forEach((b) => b.onclick = () => { $("cameraMenu").classList.add("hidden"); mainCrystal?.setPreset(b.dataset.preset); });
document.addEventListener("click", () => { $("quickMenu").classList.add("hidden"); $("cameraMenu").classList.add("hidden"); });

$("consoleForm").onsubmit = (e) => {
  e.preventDefault();
  const inp = $("consoleInput");
  if (inp.value.trim()) { sendCommand(inp.value); inp.value = ""; }
};
$("consoleMic").onclick = () => voice.manual();
$("miniForm").onsubmit = (e) => {
  e.preventDefault();
  const inp = $("miniInput");
  if (inp.value.trim()) { sendCommand(inp.value); inp.value = ""; }
};

// Keyboard Shortcuts (Ctrl+1..7, Ctrl+Alt+M, Escape)
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (state.review) api("/api/approve", { approved: false });
    else if (ui.immersive) { ui.immersive = false; updateModeClasses(); drawPrecisionField(); }
    else if (ui.typing) { ui.typing = false; renderHome(); }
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

// Live Telemetry polling
async function refreshTelemetry() {
  try {
    ui.telemetry = await api("/api/telemetry");
    if (ui.drawer === "instruments") renderDrawer();
  } catch {}
}
setInterval(() => { if (!document.hidden && ui.drawer === "instruments") refreshTelemetry(); }, 2500);

// SSE connection
function connectEvents() {
  const es = new EventSource("/api/events");
  es.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.state) {
        const prevRunning = state.running;
        state = msg.state;
        if (prevRunning && !state.running) {
          ui.resultVisibleUntil = Date.now() + 4500;
          setTimeout(() => { syncCrystalState(); renderHome(); }, 4600);
        }
        syncCrystalState();
        renderApprovalModal();
        renderHeaderAndDock();
        if (ui.page === "assistant") renderAssistant();
        else if (ui.page === "workspace") renderWorkspace();
        else if (ui.page === "automation") renderAutomation();
        else if (ui.page === "memory") renderMemory();
        else if (ui.page === "learning") renderLearning();
        else if (ui.page === "settings") renderSettings();
      }
      if (msg.type === "speak" && msg.text) {
        voice.speak(msg.text, msg.lang || state.language);
      }
      if (msg.type === "navigate" && msg.page) {
        navigate(msg.page);
      }
    } catch {}
  };
  es.onerror = () => {
    es.close();
    setTimeout(connectEvents, 2000);
  };
}

// Initial boot
updateModeClasses();
drawPrecisionField();
refreshTelemetry();
connectEvents();
if (!ui.mini) renderHome();
