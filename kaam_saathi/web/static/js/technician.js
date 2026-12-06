// Kaam-Saathi technician app: one WebSocket session per conversation (/ws/live).
// Live mode: mic audio (16 kHz PCM16) in, reply audio out. Scripted mode: typed text or
// browser speech recognition in, text replies spoken with browser speech synthesis.
import { Mic, Player, Recognizer, SpeechGate, Speaker } from "./audio.js";

const $ = (sel) => document.querySelector(sel);
const app = $("#app");
const convo = $("#convo");
const pttBtn = $("#ptt");
const pttLabel = $("#ptt-label");
const textInput = $("#text-input");
const connEl = $("#conn");
const latencySummary = $("#latency-summary");
const machineSel = $("#machine");
const langSel = $("#speech-lang");
const handsFree = $("#hands-free");
const pttHint = $("#ptt-hint");
const HINT_PTT = pttHint.textContent;
const HINT_HANDS_FREE = "Hands-free: just speak. It keeps listening between questions and keeps the screen on. Speak while Kaam-Saathi is talking to interrupt.";
const forceScripted = $("#force-scripted");
const voiceOut = $("#voice-out");

const TOOL_LABELS = {
  search_knowledge: "Searched plant documents",
  check_spares: "Checked the store",
  get_machine_history: "Read machine history",
  propose_action: "Prepared an action",
  confirm_action: "Confirmed",
  undo_action: "Undo",
  request_escalation: "Sent to a senior engineer",
  get_approval_status: "Checked approval",
};
const STATUS = {
  proposed: ["Proposed", "Say “haan” or “yes” to confirm"],
  waiting_approval: ["Waiting for supervisor", "Sent for approval"],
  confirmed: ["Done", ""],
  approved: ["Approved · done", ""],
  rejected: ["Rejected", ""],
  undone: ["Undone", ""],
  superseded: ["Replaced", "A corrected proposal replaced this one"],
  expired: ["Expired", "Not confirmed within 5 minutes"],
  withdrawn: ["Withdrawn", ""],
  failed: ["Failed", ""],
};
const KIND = {
  create_work_order: "Work order",
  update_work_order: "Update work order",
  close_work_order: "Close work order",
  log_fault: "Log fault",
  reserve_part: "Reserve part",
};
const LANG_NAMES = { hi: "Hindi", "hi-en": "Hinglish", te: "Telugu", "te-en": "Tenglish", ta: "Tamil", "ta-en": "Tanglish", en: "English" };

const state = {
  ws: null,
  ready: null, // Promise resolved on "ready"
  sessionId: null,
  mode: app.dataset.serverMode, // live | scripted (per session after "ready")
  outputRate: 24000,
  user: null, // current user bubble
  agent: null, // current agent bubble
  lineBuf: "",
  lineLang: "en",
  talking: false,
  cards: new Map(),
  photo: null, // last photo sent { blob, url, summary }: kept in the page only, for "Attach"
  attached: new Set(), // work orders the last photo is already attached to
  latencies: [],
  events: [],
  sessionReady: false,
  // Hands-free between sessions (live mode): the phone keeps listening and reconnects on speech.
  resume: { gate: new SpeechGate(), connecting: false, turns: 0, emptyEnds: 0, count: 0 },
};
let wakeLock = null;

const mic = new Mic();
const player = new Player();
const speaker = new Speaker();
const recognizer = new Recognizer();

// Test and debugging hook (read-only view of state).
window.KS = {
  get stops() {
    return player.stops + speaker.stops;
  },
  get sessionId() {
    return state.sessionId;
  },
  get mode() {
    return state.mode;
  },
  events: state.events,
  get wakeLock() {
    return Boolean(wakeLock);
  },
  get resumes() {
    return state.resume.count;
  },
};

// ------------------------------------------------------------------ helpers
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) if (c !== null && c !== undefined) node.append(c);
  return node;
}

function toast(message, level = "info") {
  const t = el("div", { class: `toast toast-${level}`, text: message });
  $("#toasts").append(t);
  setTimeout(() => t.remove(), 6000);
}

function scrollDown() {
  convo.scrollTop = convo.scrollHeight;
}

function setConn(stateName, text) {
  connEl.dataset.state = stateName;
  connEl.textContent = text;
}

function fmtSeconds(ms) {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

function median(xs) {
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

function isScripted() {
  return state.mode !== "live";
}

// ------------------------------------------------------------------ session
function connect() {
  if (state.ws && state.ws.readyState <= 1) return state.ready;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/live`);
  ws.binaryType = "arraybuffer";
  state.ws = ws;
  setConn("connecting", "Connecting…");
  state.ready = new Promise((resolve, reject) => {
    ws.onopen = () => {
      const wantScripted = forceScripted && forceScripted.checked;
      ws.send(JSON.stringify({ type: "start", mode: wantScripted ? "scripted" : "live", machine_id: machineSel.value || null }));
    };
    ws.onmessage = (e) => {
      if (typeof e.data !== "string") {
        if (!isScripted()) player.play(e.data, state.outputRate);
        return;
      }
      const msg = JSON.parse(e.data);
      if (msg.type === "ready") resolve(msg);
      handle(msg);
    };
    ws.onerror = () => reject(new Error("connection failed"));
    ws.onclose = () => {
      if (state.ws === ws) {
        state.ws = null;
        state.sessionReady = false;
        stopTalking(true);
        if (handsFree.checked) setConn("idle", "Hands-free: listening");
        else setConn("idle", "Not connected");
      }
      reject(new Error("closed"));
    };
  });
  state.ready.catch(() => {});
  return state.ready;
}

function send(obj) {
  if (state.ws && state.ws.readyState === 1) state.ws.send(JSON.stringify(obj));
}

async function sendText(text) {
  text = (text || "").trim();
  if (!text) return;
  bargeIn();
  try {
    await connect();
  } catch (_) {
    toast("Could not connect to the server. Check the network and try again.", "error");
    return;
  }
  send({ type: "text", text });
}

/** Stop reply playback; tell the server if something was playing. */
function bargeIn() {
  const busy = player.playing || speaker.playing || (state.agent && !state.agent.dataset.done);
  state.lineBuf = ""; // never speak the rest of a reply that was cut off
  if (player.playing) player.stop();
  if (speaker.playing) speaker.stop();
  if (busy && state.ws) send({ type: "interrupt" });
}

// ------------------------------------------------------------------ rendering
function hideEmpty() {
  const empty = $("#empty");
  if (empty) empty.remove();
}

function userBubble(lang) {
  if (!state.user) {
    hideEmpty();
    closeAgent();
    state.user = el("article", { class: "msg msg-user", "data-testid": "msg-user" },
      el("div", { class: "msg-head" }, el("span", { class: "who", text: "You" }), el("span", { class: "lang" })),
      el("div", { class: "text" }));
    convo.append(state.user);
  }
  if (lang) state.user.querySelector(".lang").textContent = LANG_NAMES[lang] || lang;
  return state.user;
}

function agentBubble() {
  if (!state.agent) {
    hideEmpty();
    state.user = null;
    state.agent = el("article", { class: "msg msg-agent", "data-testid": "msg-agent" },
      el("div", { class: "msg-head" }, el("span", { class: "who", text: "Kaam-Saathi" }),
        el("span", { class: "latency", "data-testid": "latency-badge", hidden: true })),
      el("ul", { class: "tools", "aria-label": "Steps taken" }),
      el("div", { class: "text" }),
      el("div", { class: "cites", "aria-label": "Sources" }));
    convo.append(state.agent);
  }
  return state.agent;
}

function closeAgent() {
  if (state.agent) {
    state.agent.dataset.done = "1";
    flushLine();
  }
  state.agent = null;
}

function flushLine() {
  if (state.lineBuf.trim() && isScripted()) speaker.say(state.lineBuf, state.lineLang);
  state.lineBuf = "";
}

function addTool(name, args) {
  const label = TOOL_LABELS[name] || name;
  let detail = "";
  if (name === "search_knowledge") detail = args.query_en || args.query || "";
  else if (name === "check_spares") detail = args.part_query || "";
  else if (name === "propose_action") detail = KIND[args.kind] || args.kind || "";
  agentBubble().querySelector(".tools").append(el("li", { "data-tool": name }, label, detail ? el("span", { class: "tool-detail", text: ` · ${detail}` }) : null));
  scrollDown();
}

function addCitations(msg) {
  const box = agentBubble().querySelector(".cites");
  box.textContent = "";
  if (!msg.found) {
    box.append(el("span", { class: "no-source", text: "Nothing relevant found in the plant's documents" }));
    return;
  }
  for (const p of msg.passages) {
    const chip = el("button", {
      type: "button",
      class: `cite cite-${p.type}${p.safety ? " cite-safety" : ""}`,
      "data-id": p.id,
      "data-testid": "citation",
      title: `Open source: ${p.cite}`,
      onclick: () => openPassage(p.id),
    }, p.safety ? el("span", { class: "cite-icon", "aria-hidden": "true", text: "⚠" }) : null, p.cite);
    box.append(chip);
  }
}

function agentText(msg) {
  const bubble = agentBubble();
  const t = bubble.querySelector(".text");
  t.textContent += msg.text;
  if (msg.speak) {
    state.lineLang = msg.language || state.lineLang;
    state.lineBuf += msg.text;
    if (msg.text.includes("\n")) flushLine();
  }
  scrollDown();
}

function systemNote(text, kind = "info") {
  hideEmpty();
  convo.append(el("p", { class: `sys sys-${kind}`, text }));
  scrollDown();
}

// ------------------------------------------------------------------ photos (K09)
const MAX_SIDE = 1280;

/** Camera photos are downscaled to at most 1280 px JPEG before sending (sample photos are not). */
async function shrink(file) {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size < 400_000) return file;
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
    if (scale === 1 && file.size < 1_500_000) return file;
    const canvas = el("canvas", { width: Math.round(bmp.width * scale), height: Math.round(bmp.height * scale) });
    canvas.getContext("2d").drawImage(bmp, 0, 0, canvas.width, canvas.height);
    return await new Promise((res) => canvas.toBlob((b) => res(b || file), "image/jpeg", 0.85));
  } catch (_) {
    return file;
  }
}

function toBase64(blob) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] || "");
    r.onerror = () => reject(r.error);
    r.readAsDataURL(blob);
  });
}

async function sendPhoto(blob) {
  if (!blob || blob.size === 0) return;
  if (blob.size > 6 * 1024 * 1024) {
    toast("That photo is too large (max 6 MB).", "error");
    return;
  }
  bargeIn();
  try {
    await connect();
  } catch (_) {
    toast("Could not connect to the server. Check the network and try again.", "error");
    return;
  }
  if (state.photo) URL.revokeObjectURL(state.photo.url);
  state.photo = { blob, url: URL.createObjectURL(blob), summary: "" };
  state.attached = new Set();
  closeAgent();
  state.user = null;
  const bubble = userBubble(null);
  bubble.classList.add("msg-photo");
  bubble.querySelector(".text").append(
    el("img", { src: state.photo.url, alt: "Photo you sent", "data-testid": "photo-thumb" }));
  state.user = null;
  scrollDown();
  send({ type: "image", mime: blob.type || "image/jpeg", data: await toBase64(blob) });
}

function visionCard(r) {
  hideEmpty();
  const read = r.status === "read";
  const facts = [];
  if (r.error_codes && r.error_codes.length) facts.push(["Error", r.error_codes.join(", ")]);
  if (r.machine_id) facts.push(["Machine", r.machine_id]);
  if (r.model) facts.push(["Model", r.model]);
  if (r.serial) facts.push(["Serial", r.serial]);
  if (r.part_hint) facts.push(["Part", r.part_hint]);
  const card = el("article", { class: `vision vision-${read ? "read" : "unread"}`, "data-testid": "vision-card" },
    el("header", {}, el("span", { class: "action-kind", text: "Photo read" }),
      el("span", { class: "vision-src", text: r.source && r.source.startsWith("gemini") ? "Gemini vision" : "demo reader" })),
    facts.length
      ? el("dl", {}, ...facts.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })]))
      : null,
    r.display_text ? el("p", { class: "vision-text", text: `“${r.display_text}”` }) : null,
    r.message ? el("p", { class: "action-hint", text: r.message }) : null,
    read && (r.machine_id || (r.error_codes || []).length)
      ? el("p", { class: "action-hint", text: "Kaam-Saathi checks this with you before searching." }) : null);
  if (state.photo) state.photo.summary = [r.error_codes && r.error_codes[0], r.machine_id].filter(Boolean).join(" on ");
  convo.append(card);
  scrollDown();
}

async function attachPhoto(woRef, button) {
  const id = String(woRef).replace(/^WO-/, "");
  if (!state.photo || !/^\d+$/.test(id)) return;
  button.disabled = true;
  const caption = state.photo.summary ? `Photo: ${state.photo.summary}` : "Photo from the technician";
  const q = new URLSearchParams({ caption, session_id: state.sessionId || "" });
  try {
    const res = await fetch(`/api/work-orders/${id}/photos?${q}`, {
      method: "POST", body: state.photo.blob, headers: { "Content-Type": state.photo.blob.type || "image/jpeg" },
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || res.statusText);
    state.attached.add(woRef);
    button.replaceWith(el("span", { class: "attached", "data-testid": "photo-attached", text: `Photo attached to ${woRef}` }));
  } catch (err) {
    button.disabled = false;
    toast(`Could not attach the photo: ${err.message}`, "error");
  }
}

// ------------------------------------------------------------------ action cards
function upsertCard(a) {
  let card = state.cards.get(a.id);
  if (!card) {
    hideEmpty();
    card = el("article", { class: "action", "data-id": a.id, "data-testid": "action-card" });
    state.cards.set(a.id, card);
    convo.append(card);
  }
  card.dataset.status = a.status;
  card.dataset.undoUntil = a.undo_until || "";
  const [label, hint] = STATUS[a.status] || [a.status, ""];
  const result = a.result || {};
  const facts = [];
  if (result.work_order) facts.push(result.work_order);
  if (result.reserved && result.reserved.length) facts.push(`Reserved ${result.reserved.map((r) => r.part_id).join(", ")}`);
  if (result.fault_id) facts.push(`Fault #${result.fault_id}`);
  card.textContent = "";
  const parts = [
    el("header", {},
      el("span", { class: "action-kind", text: `${KIND[a.kind] || a.kind} · ${a.id}` }),
      el("span", { class: `status status-${a.status}`, "data-testid": "action-status", text: label })),
    el("p", { class: "action-summary", text: a.summary }),
    a.needs_approval && ["proposed", "waiting_approval"].includes(a.status)
      ? el("p", { class: "action-approval", text: `Needs supervisor approval: ${a.approval_reason}` }) : null,
    facts.length ? el("p", { class: "action-result", text: facts.join(" · ") }) : null,
    hint ? el("p", { class: "action-hint", text: hint }) : null,
  ];
  card.append(...parts.filter(Boolean));
  const buttons = el("div", { class: "action-buttons" });
  if (a.status === "proposed") {
    buttons.append(
      el("button", { type: "button", class: "btn btn-primary", text: "Yes, confirm", onclick: () => sendText("haan") }),
      el("button", { type: "button", class: "btn", text: "No", onclick: () => sendText("nahi") }));
  }
  if (a.status === "waiting_approval" || a.undo_until) {
    buttons.append(el("button", {
      type: "button",
      class: "btn btn-undo",
      "data-testid": "undo",
      text: a.status === "waiting_approval" ? "Withdraw" : "Undo",
      onclick: (e) => {
        e.currentTarget.disabled = true;
        bargeIn();
        send({ type: "undo", action_id: a.id });
      },
    }));
  }
  const wo = result.work_order;
  if (wo && state.photo && ["confirmed", "approved"].includes(a.status)) {
    if (state.attached.has(wo)) buttons.append(el("span", { class: "attached", text: `Photo attached to ${wo}` }));
    else {
      buttons.append(el("button", {
        type: "button", class: "btn", "data-testid": "attach-photo", text: `Attach photo to ${wo}`,
        onclick: (e) => attachPhoto(wo, e.currentTarget),
      }));
    }
  }
  if (buttons.childElementCount) card.append(buttons);
  tickUndo();
  scrollDown();
}

function tickUndo() {
  const now = Date.now();
  for (const card of state.cards.values()) {
    const btn = card.querySelector(".btn-undo");
    if (!btn || card.dataset.status === "waiting_approval") continue;
    const until = Date.parse(card.dataset.undoUntil || "");
    if (!until || until <= now) {
      btn.remove();
      continue;
    }
    const left = Math.ceil((until - now) / 1000);
    btn.textContent = `Undo (${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")})`;
  }
}
setInterval(tickUndo, 1000);

// ------------------------------------------------------------------ server messages
function handle(msg) {
  state.events.push(msg.type);
  switch (msg.type) {
    case "ready":
      state.sessionId = msg.session_id;
      state.mode = msg.mode;
      state.sessionReady = true;
      state.resume.turns = 0;
      state.outputRate = msg.output_rate || 24000;
      setConn("on", msg.mode === "live" ? `Live · ${msg.model}` : "Scripted demo");
      break;
    case "mode":
      state.mode = msg.mode;
      setConn("on", "Scripted demo");
      $("#mode-pill").textContent = msg.message || "Scripted demo";
      $("#mode-pill").className = "pill pill-scripted";
      mic.sending = false;
      toast(msg.message || "Switched to scripted demo mode.", "warn");
      break;
    case "limit":
      state.mode = "scripted";
      setConn("on", "Scripted demo");
      $("#mode-pill").textContent = "Live limit reached: scripted demo";
      $("#mode-pill").className = "pill pill-scripted";
      systemNote(msg.message, "warn");
      toast("Live voice limit reached: switched to the scripted demo.", "warn");
      break;
    case "transcript":
      if (msg.role === "user") {
        const b = userBubble(msg.language);
        const t = b.querySelector(".text");
        t.textContent = msg.delta === false ? msg.text : t.textContent + msg.text;
        if (msg.final && !msg.delta) state.user = null;
        scrollDown();
      } else agentText(msg);
      break;
    case "tool_call":
      addTool(msg.name, msg.args || {});
      break;
    case "tool_result":
      if (msg.ok === false && msg.error) {
        if (msg.source === "button") toast(msg.error, "error");
        else if (state.agent) state.agent.querySelector(".tools").append(el("li", { class: "tool-error", text: msg.error }));
      }
      break;
    case "citations":
      addCitations(msg);
      break;
    case "action":
      upsertCard(msg.action);
      break;
    case "approval_decided": {
      const ap = msg.approval || {};
      toast(`Supervisor ${ap.decided_by || ""} ${ap.status === "approved" ? "approved" : "rejected"} ${ap.action_id}${ap.note ? `: ${ap.note}` : ""}`, ap.status === "approved" ? "ok" : "warn");
      break;
    }
    case "escalation":
      if (msg.escalation.status === "acknowledged") {
        systemNote(`A senior engineer acknowledged your request #${msg.escalation.id}. They will call you.`);
        toast("Senior engineer is on it.", "ok");
      } else systemNote(`Sent to the senior engineer queue (#${msg.escalation.id}). They will call back.`);
      break;
    case "interrupted":
      player.stop();
      speaker.stop();
      {
        // The reply being cut off: the open one, or the last one if a new utterance closed it.
        const target = state.agent || [...convo.querySelectorAll(".msg-agent")].pop();
        state.lineBuf = "";
        if (target && !target.classList.contains("interrupted")) {
          target.classList.add("interrupted");
          target.querySelector(".msg-head").append(el("span", { class: "tag-interrupted", "data-testid": "interrupted", text: "interrupted" }));
        }
        if (state.agent) closeAgent();
      }
      break;
    case "latency": {
      const bubble = state.agent || [...convo.querySelectorAll(".msg-agent")].pop();
      if (bubble) {
        const b = bubble.querySelector(".latency");
        b.hidden = false;
        b.textContent = fmtSeconds(msg.turn_ms);
        b.title = `First reply ${msg.turn_ms} ms after you finished; tools ${msg.tools_ms} ms (${msg.tool_calls} calls)`;
      }
      state.latencies.push(msg.turn_ms);
      latencySummary.hidden = false;
      latencySummary.textContent = `Median ${fmtSeconds(median(state.latencies))} · ${state.latencies.length} ${state.latencies.length === 1 ? "reply" : "replies"}`;
      break;
    }
    case "turn_complete":
      state.resume.turns += 1;
      closeAgent();
      state.user = null;
      scrollDown();
      break;
    case "vision":
      visionCard(msg.reading || {});
      break;
    case "notice":
      toast(msg.message, msg.level === "warn" ? "warn" : "info");
      break;
    case "session_end": {
      const why = { silence: "no speech for a while", "time limit": "the 10-minute limit was reached" }[msg.reason] || msg.reason;
      if (handsFree.checked) {
        // A live session opened by noise, with nobody asking anything, counts as empty.
        const r = state.resume;
        r.emptyEnds = !isScripted() && msg.reason === "silence" && r.turns === 0 ? r.emptyEnds + 1 : 0;
        if (r.emptyEnds >= 3) {
          systemNote(`Session ended (${why}). Hands-free is now off: it kept waking up on noise without a question. Switch it on again when you need it.`, "warn");
          handsFreeOff();
        } else systemNote(`Session ended (${why}). Hands-free is still listening: just ask your next question.`);
      } else systemNote(`Session ended (${why}). Press talk or type to start a new one.`);
      closeAgent();
      if (state.ws) state.ws.close();
      break;
    }
    default:
      break;
  }
}

// ------------------------------------------------------------------ talking
async function startTalking() {
  if (state.talking) return;
  state.talking = true;
  pttBtn.setAttribute("aria-pressed", "true");
  pttBtn.classList.add("active");
  pttLabel.textContent = "Listening… release to send";
  player.unlock();
  bargeIn();
  try {
    await connect();
  } catch (_) {
    toast("Could not connect to the server.", "error");
    stopTalking(true);
    return;
  }
  if (!state.talking) return;
  if (!isScripted()) {
    try {
      await mic.start();
      mic.sending = state.talking || handsFree.checked;
    } catch (err) {
      toast(`Microphone: ${err.message}`, "error");
      stopTalking(true);
    }
    return;
  }
  if (!recognizer.start(langSel.value, handsFree.checked)) {
    toast("Voice input needs Chrome, Edge or Safari. Type your message instead.", "warn");
    stopTalking(true);
    textInput.focus();
  }
}

function stopTalking(silent = false) {
  const was = state.talking;
  state.talking = false;
  pttBtn.setAttribute("aria-pressed", "false");
  pttBtn.classList.remove("active");
  pttLabel.textContent = handsFree.checked ? "Hands-free on" : "Hold to talk";
  if (!was || silent) return;
  if (!isScripted()) {
    if (!handsFree.checked) {
      mic.sending = false;
      send({ type: "audio_end" });
    }
  } else if (!handsFree.checked) recognizer.stop();
}

recognizer.onInterim = (text) => {
  textInput.value = text;
};
recognizer.onFinal = (text) => {
  textInput.value = "";
  sendText(text);
};
recognizer.onEnd = (continuous) => {
  if (continuous && handsFree.checked && isScripted()) recognizer.start(langSel.value, true);
};
mic.onFrame = (buf) => {
  const gate = state.resume.gate;
  if (handsFree.checked && !isScripted() && (gate.triggered || !state.ws || !state.sessionReady)) {
    resumeOnSpeech(buf);
    return;
  }
  if (state.ws && state.ws.readyState === 1) state.ws.send(buf);
};

/** Hands-free, live mode, no session open: keep listening locally, reconnect when spoken to. */
function resumeOnSpeech(buf) {
  const r = state.resume;
  if (!r.gate.push(buf) || r.connecting) return;
  r.connecting = true;
  r.count += 1;
  setConn("connecting", "Heard you, connecting…");
  connect()
    .then(() => {
      for (const frame of r.gate.drain()) state.ws.send(frame); // the question's first words
    })
    .catch(() => {
      r.gate.reset();
      setConn("idle", "Hands-free: listening");
      toast("Could not reconnect. Check the network; hands-free keeps listening.", "error");
    })
    .finally(() => {
      r.connecting = false;
    });
}

/** Keep the screen on while hands-free is on, so the phone does not lock mid-job. */
async function keepAwake(on) {
  try {
    if (on && !wakeLock && "wakeLock" in navigator && document.visibilityState === "visible") {
      const lock = await navigator.wakeLock.request("screen");
      wakeLock = lock;
      lock.addEventListener("release", () => {
        if (wakeLock === lock) wakeLock = null;
      });
    } else if (!on && wakeLock) {
      const lock = wakeLock;
      wakeLock = null;
      await lock.release();
    }
  } catch (_) {
    wakeLock = null; // refused (battery saver, no HTTPS): the screen may still sleep
  }
}
document.addEventListener("visibilitychange", () => {
  if (handsFree.checked && document.visibilityState === "visible") keepAwake(true);
});
mic.onLevel = (level) => {
  pttBtn.style.setProperty("--level", Math.min(1, level * 2.5).toFixed(2));
};

pttBtn.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  if (handsFree.checked) return;
  pttBtn.setPointerCapture(e.pointerId);
  startTalking();
});
for (const ev of ["pointerup", "pointercancel"]) pttBtn.addEventListener(ev, () => stopTalking());
pttBtn.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && !e.repeat) {
    e.preventDefault();
    startTalking();
  }
});
pttBtn.addEventListener("keyup", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    stopTalking();
  }
});
// Hold space anywhere except in form fields.
document.addEventListener("keydown", (e) => {
  if (e.code !== "Space" || e.repeat || e.target.closest("input, textarea, select, button, dialog")) return;
  e.preventDefault();
  startTalking();
});
document.addEventListener("keyup", (e) => {
  if (e.code !== "Space" || e.target.closest("input, textarea, select, button, dialog")) return;
  e.preventDefault();
  stopTalking();
});

function handsFreeOff() {
  handsFree.checked = false;
  handsFree.dispatchEvent(new Event("change"));
}

handsFree.addEventListener("change", async () => {
  if (handsFree.checked) {
    pttLabel.textContent = "Hands-free on";
    pttBtn.classList.add("hands-free");
    pttHint.textContent = HINT_HANDS_FREE;
    state.resume.emptyEnds = 0;
    keepAwake(true);
    player.unlock();
    try {
      await connect();
    } catch (_) {
      toast("Could not connect to the server. Check the network and switch hands-free on again.", "error");
      handsFreeOff();
      return;
    }
    if (!isScripted()) {
      try {
        await mic.start();
        mic.sending = true;
      } catch (err) {
        toast(`Microphone: ${err.message}`, "error");
        handsFreeOff();
      }
    } else if (!recognizer.start(langSel.value, true)) {
      toast("Hands-free voice input needs Chrome, Edge or Safari.", "warn");
      handsFreeOff();
    }
  } else {
    pttBtn.classList.remove("hands-free");
    pttLabel.textContent = "Hold to talk";
    pttHint.textContent = HINT_PTT;
    state.resume.gate.reset();
    keepAwake(false);
    if (!state.ws) setConn("idle", "Not connected");
    if (!isScripted()) {
      mic.sending = false;
      send({ type: "audio_end" });
    } else recognizer.stop();
  }
});

$("#stop").addEventListener("click", () => {
  player.stop();
  speaker.stop();
  send({ type: "interrupt" });
});

voiceOut.addEventListener("change", () => {
  speaker.enabled = voiceOut.checked;
  if (!voiceOut.checked) speaker.stop();
});

$("#text-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = textInput.value;
  textInput.value = "";
  sendText(text);
});

for (const chip of document.querySelectorAll("[data-say]")) {
  chip.addEventListener("click", () => sendText(chip.dataset.say));
}

for (const chip of document.querySelectorAll("[data-photo]")) {
  chip.addEventListener("click", async () => {
    try {
      const res = await fetch(chip.dataset.photo);
      await sendPhoto(await res.blob());
    } catch (_) {
      toast("Could not load the sample photo.", "error");
    }
  });
}

$("#photo-input").addEventListener("change", async (e) => {
  const file = e.target.files && e.target.files[0];
  e.target.value = "";
  if (file) await sendPhoto(await shrink(file));
});

// ------------------------------------------------------------------ machines, reset
async function loadMachines() {
  try {
    const res = await fetch("/api/machines");
    const machines = await res.json();
    for (const m of machines) machineSel.append(el("option", { value: m.id, text: `${m.id} · ${m.name}` }));
  } catch (_) {
    /* the selector stays on auto-detect */
  }
}
machineSel.addEventListener("change", () => send({ type: "machine", machine_id: machineSel.value || null }));

if (forceScripted) {
  forceScripted.addEventListener("change", () => {
    if (state.ws) state.ws.close();
    state.mode = forceScripted.checked ? "scripted" : "live";
    toast(forceScripted.checked ? "Scripted demo: the next message starts a scripted session." : "Live mode: the next message starts a Gemini Live session.");
  });
}

$("#reset").addEventListener("click", async () => {
  const btn = $("#reset");
  btn.disabled = true;
  try {
    const res = await fetch("/api/demo/reset", { method: "POST" });
    if (!res.ok) throw new Error(String(res.status));
    if (state.ws) state.ws.close();
    player.stop();
    speaker.stop();
    convo.querySelectorAll(".msg, .action, .sys").forEach((n) => n.remove());
    state.cards.clear();
    state.latencies.length = 0;
    latencySummary.hidden = true;
    state.user = state.agent = null;
    toast("Demo data reset.", "ok");
  } catch (err) {
    toast(`Reset failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

// ------------------------------------------------------------------ passage dialog
const dialog = $("#passage");
let openId = null;

async function openPassage(id) {
  openId = id;
  $("#passage-title").textContent = "Loading…";
  $("#passage-meta").textContent = "";
  $("#passage-text").textContent = "";
  $("#passage-translation").hidden = true;
  if (!dialog.open) dialog.showModal();
  try {
    const res = await fetch(`/api/knowledge/passages/${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error(String(res.status));
    const p = await res.json();
    $("#passage-title").textContent = p.cite;
    $("#passage-meta").textContent = [p.type, p.language_name ? `original language: ${p.language_name}` : "", p.machine_id, p.safety ? "safety" : ""].filter(Boolean).join(" · ");
    $("#passage-text").textContent = p.text;
    $("#passage-text").lang = (p.language || "en").split("-")[0];
  } catch (err) {
    $("#passage-title").textContent = "Source unavailable";
    $("#passage-text").textContent = `Could not load this passage (${err.message}).`;
  }
}

$("#translate").addEventListener("click", async () => {
  if (!openId) return;
  const to = $("#translate-to").value;
  const out = $("#passage-translation");
  out.hidden = false;
  out.textContent = "Translating…";
  try {
    const res = await fetch(`/api/knowledge/passages/${encodeURIComponent(openId)}?translate_to=${to}`);
    const p = await res.json();
    out.textContent = p.translation;
    out.lang = to;
  } catch (err) {
    out.textContent = `Translation failed (${err.message}).`;
  }
});

dialog.addEventListener("click", (e) => {
  if (e.target === dialog) dialog.close(); // click on the backdrop
});

loadMachines();
