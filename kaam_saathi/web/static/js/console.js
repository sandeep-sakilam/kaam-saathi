// Supervisor console: REST snapshots plus a Server-Sent Events feed (/api/console/stream).

const $ = (sel) => document.querySelector(sel);
const LANG_NAMES = { hi: "Hindi", "hi-en": "Hinglish", te: "Telugu", "te-en": "Tenglish", ta: "Tamil", "ta-en": "Tanglish", en: "English" };
const KIND = {
  create_work_order: "Work order",
  update_work_order: "Update work order",
  close_work_order: "Close work order",
  log_fault: "Log fault",
  reserve_part: "Reserve part",
};

const supervisorInput = $("#supervisor");
const windowSel = $("#window");
const feed = $("#feed");
window.KSC = { events: [] }; // test hook

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) if (c !== null && c !== undefined && c !== false) node.append(c);
  return node;
}

function toast(message, level = "info") {
  const t = el("div", { class: `toast toast-${level}`, text: message });
  $("#toasts").append(t);
  setTimeout(() => t.remove(), 5000);
}

function fmtMs(ms) {
  if (ms === null || ms === undefined) return "–";
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
}

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

function setCount(id, n) {
  $(id).textContent = String(n);
}

// ------------------------------------------------------------------ supervisor name
supervisorInput.value = localStorage.getItem("ks.supervisor") || supervisorInput.value;
supervisorInput.addEventListener("change", () => localStorage.setItem("ks.supervisor", supervisorInput.value.trim() || "Shift supervisor"));

// ------------------------------------------------------------------ metrics
async function loadMetrics() {
  const hours = windowSel.value;
  const m = await getJSON(`/api/metrics/summary?hours=${hours}`);
  $("#m-median").textContent = fmtMs(m.latency.median_ms);
  $("#m-median-sub").textContent = m.latency.turns ? `${m.latency.turns} replies · tools ${fmtMs(m.latency.tools_median_ms)} median` : "no replies yet in this window";
  $("#m-p90").textContent = fmtMs(m.latency.p90_ms);
  $("#m-p90-sub").textContent = m.latency.turns ? "90% of replies were faster" : "no replies yet";
  $("#m-actions").textContent = m.actions.completed.toLocaleString("en-IN");
  $("#m-actions-sub").textContent = `${m.actions.proposed} proposed`;
  $("#m-approvals").textContent = m.approvals.pending.toLocaleString("en-IN");
  $("#m-approvals-sub").textContent = `${m.approvals.approved} approved · ${m.approvals.rejected} rejected`;
  $("#m-undo").textContent = m.actions.undone.toLocaleString("en-IN");
  $("#m-sessions").textContent = m.sessions.today.toLocaleString("en-IN");
  $("#m-sessions-sub").textContent = `${m.sessions.live_now} live now · ${m.interruptions} interruptions`;
  const label = windowSel.options[windowSel.selectedIndex].text.toLowerCase();
  $("#langs-window").textContent = label;

  const top = $("#top-faults");
  top.textContent = "";
  const max = Math.max(1, ...m.top_faults.map((f) => f.count));
  for (const f of m.top_faults) {
    top.append(el("li", {},
      el("span", { class: "rank-name", text: `${f.machine_id} ${f.code}` }),
      el("span", { class: "rank-bar", "aria-hidden": "true", style: `--w:${(f.count / max) * 100}%` }),
      el("span", { class: "rank-value", text: `${f.count}` })));
  }
  if (!m.top_faults.length) top.append(el("li", { class: "empty-note", text: "No faults logged." }));

  const langs = $("#languages");
  langs.textContent = "";
  for (const l of m.languages) langs.append(el("li", {}, el("strong", { text: LANG_NAMES[l.code] || l.name }), ` ${l.sessions} ${l.sessions === 1 ? "session" : "sessions"}`));
  if (!m.languages.length) langs.append(el("li", { class: "empty-note", text: "No sessions in this window." }));
}
windowSel.addEventListener("change", () => loadMetrics().catch(() => {}));

// ------------------------------------------------------------------ approvals
function approvalCard(a) {
  const note = el("textarea", { rows: 2, maxlength: 500, placeholder: "Note to the technician (required to reject)", "aria-label": `Note for ${a.action_id}` });
  const decide = async (approve, btns) => {
    if (!approve && !note.value.trim()) {
      note.focus();
      note.classList.add("invalid");
      toast("Give a reason to reject, so the technician knows what to do instead.", "warn");
      return;
    }
    btns.forEach((b) => (b.disabled = true));
    try {
      const res = await fetch(`/api/approvals/${a.id}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approve, decided_by: supervisorInput.value.trim() || "Shift supervisor", note: note.value.trim() }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail && body.detail[0] ? body.detail[0].msg || body.detail : body.detail || res.status);
      if (body.error) toast(`Approved, but it could not be executed: ${body.error}`, "error");
      else toast(`${a.action_id} ${approve ? "approved" : "rejected"}. The technician has been told.`, approve ? "ok" : "warn");
      refresh();
    } catch (err) {
      toast(`Decision failed: ${err.message}`, "error");
      btns.forEach((b) => (b.disabled = false));
    }
  };
  const approveBtn = el("button", { type: "button", class: "btn btn-ok", "data-testid": "approve", text: "Approve" });
  const rejectBtn = el("button", { type: "button", class: "btn btn-bad", "data-testid": "reject", text: "Reject" });
  approveBtn.addEventListener("click", () => decide(true, [approveBtn, rejectBtn]));
  rejectBtn.addEventListener("click", () => decide(false, [approveBtn, rejectBtn]));
  return el("article", { class: "approval", "data-id": a.id, "data-action": a.action_id, "data-testid": "approval" },
    el("header", {},
      el("span", { class: "action-kind", text: `${KIND[a.kind] || a.kind} · ${a.action_id}` }),
      el("span", { class: "when", text: fmtTime(a.created_at) })),
    el("p", { class: "action-summary", text: a.summary }),
    el("p", { class: "action-approval", text: `Why: ${a.reason}` }),
    el("p", { class: "meta", text: `Session ${a.session_id}` }),
    note,
    el("div", { class: "action-buttons" }, approveBtn, rejectBtn));
}

async function loadApprovals() {
  const list = await getJSON("/api/approvals");
  const box = $("#approvals");
  // Keep cards (and any typed note) that are still pending; add new ones.
  const keep = new Set(list.map((a) => String(a.id)));
  for (const card of [...box.querySelectorAll(".approval")]) if (!keep.has(card.dataset.id)) card.remove();
  for (const a of list) if (!box.querySelector(`.approval[data-id="${a.id}"]`)) box.append(approvalCard(a));
  box.querySelector(".empty-note")?.toggleAttribute("hidden", list.length > 0);
  setCount("#c-approvals", list.length);
}

// ------------------------------------------------------------------ captured fixes (K10)
function sideView(title, side, lang) {
  return el("div", { class: "entry-side", lang },
    el("h3", { text: title }),
    side.safety.length ? el("p", { class: "entry-safety", text: `Safety: ${side.safety.join(" ")}` }) : null,
    side.symptoms ? el("p", { text: `Symptoms: ${side.symptoms}` }) : null,
    side.cause ? el("p", { text: `Cause: ${side.cause}` }) : null,
    side.steps.length ? el("ol", {}, ...side.steps.map((x) => el("li", { text: x }))) : null);
}

function captureCard(c) {
  const e = c.entry;
  const machine = el("select", { "aria-label": `Machine for capture ${c.id}`, "data-testid": "capture-machine" },
    el("option", { value: "", text: "Choose machine" }),
    ...MACHINES.map((m) => el("option", { value: m.id, text: m.id, selected: m.id === e.machine_id })));
  const title = el("input", { type: "text", maxlength: 200, value: e.en.title, "aria-label": `English title for capture ${c.id}` });
  const steps = el("textarea", { rows: 4, maxlength: 4000, "aria-label": `English steps for capture ${c.id}, one per line` });
  steps.value = e.en.steps.join("\n");
  const note = el("textarea", { rows: 2, maxlength: 500, placeholder: "Note to the technician (required to reject)", "aria-label": `Note for capture ${c.id}` });
  const decide = async (approve, btns) => {
    if (!approve && !note.value.trim()) {
      note.focus();
      toast("Give a reason to reject.", "warn");
      return;
    }
    const entry = { ...e, machine_id: machine.value, en: { ...e.en, title: title.value.trim(), steps: steps.value.split("\n").map((x) => x.trim()).filter(Boolean) } };
    btns.forEach((b) => (b.disabled = true));
    try {
      const res = await fetch(`/api/captures/${c.id}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approve, reviewed_by: supervisorInput.value.trim() || "Shift supervisor", note: note.value.trim(), entry }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : res.status);
      toast(approve ? `Captured fix #${c.id} approved: it is searchable now.` : `Captured fix #${c.id} rejected.`, approve ? "ok" : "warn");
      refresh("captures");
    } catch (err) {
      toast(`Decision failed: ${err.message}`, "error");
      btns.forEach((b) => (b.disabled = false));
    }
  };
  const ok = el("button", { type: "button", class: "btn btn-ok", "data-testid": "capture-approve", text: "Approve and publish" });
  const bad = el("button", { type: "button", class: "btn btn-bad", "data-testid": "capture-reject", text: "Reject" });
  ok.addEventListener("click", () => decide(true, [ok, bad]));
  bad.addEventListener("click", () => decide(false, [ok, bad]));
  const cols = el("div", { class: "entry-cols" }, sideView("English", e.en, "en"));
  if (c.language !== "en") cols.append(sideView(c.language_name, e.local, c.language.split("-")[0]));
  return el("article", { class: "capture-review", "data-id": c.id, "data-testid": "capture-review" },
    el("header", {}, el("span", { text: `#${c.id} ${e.machine_id || ""} ${e.fault_code || ""} · ${c.speaker_role}, ${c.language_name}` }), el("span", { class: "when", text: fmtTime(c.created_at) })),
    c.warnings.length ? el("ul", { class: "warn-list" }, ...c.warnings.map((w) => el("li", { text: w }))) : null,
    cols,
    el("details", {}, el("summary", { text: "Edit before approving" }),
      el("label", { class: "field" }, el("span", { text: "Machine" }), machine),
      el("label", { class: "field" }, el("span", { text: "English title" }), title),
      el("label", { class: "field" }, el("span", { text: "English steps, one per line" }), steps)),
    note,
    el("div", { class: "action-buttons" }, ok, bad));
}

let MACHINES = [];
async function loadCaptures() {
  if (!MACHINES.length) MACHINES = await getJSON("/api/machines").catch(() => []);
  const list = await getJSON("/api/captures");
  const pendingList = list.filter((c) => c.status === "pending");
  const box = $("#captures");
  const keep = new Set(pendingList.map((c) => String(c.id)));
  for (const card of [...box.querySelectorAll(".capture-review")]) if (!keep.has(card.dataset.id)) card.remove();
  for (const c of pendingList) if (!box.querySelector(`.capture-review[data-id="${c.id}"]`)) box.append(captureCard(c));
  box.querySelector(".empty-note")?.toggleAttribute("hidden", pendingList.length > 0);
  setCount("#c-captures", pendingList.length);
  const done = $("#captures-done");
  done.replaceChildren(...list.filter((c) => c.status === "approved").slice(0, 5).map((c) =>
    el("li", {}, el("a", { href: c.card_url, "data-testid": "capture-card-link", text: `Fix card #${c.id}: ${c.entry.en.title}` }))));
}

// ------------------------------------------------------------------ escalations
async function loadEscalations() {
  const list = await getJSON("/api/escalations");
  const box = $("#escalations");
  box.querySelectorAll(".escalation").forEach((n) => n.remove());
  for (const e of list) {
    const ack = el("button", { type: "button", class: "btn", "data-testid": "ack", text: "Acknowledge" });
    ack.addEventListener("click", async () => {
      ack.disabled = true;
      const res = await fetch(`/api/escalations/${e.id}/ack`, { method: "POST" });
      if (res.ok) toast(`Escalation #${e.id} acknowledged.`, "ok");
      refresh();
    });
    box.append(el("article", { class: "escalation", "data-testid": "escalation" },
      el("header", {}, el("strong", { text: `#${e.id} ${e.machine_id || ""}` }), el("span", { class: "when", text: fmtTime(e.created_at) })),
      el("p", { text: e.reason }),
      e.summary ? el("p", { class: "meta", text: e.summary }) : null,
      el("div", { class: "action-buttons" }, ack)));
  }
  box.querySelector(".empty-note")?.toggleAttribute("hidden", list.length > 0);
  setCount("#c-escalations", list.length);
}

// ------------------------------------------------------------------ sessions, work orders, faults
async function loadLive() {
  const list = await getJSON("/api/sessions/active");
  const box = $("#live");
  box.querySelectorAll(".live").forEach((n) => n.remove());
  for (const s of list) {
    box.append(el("article", { class: "live", "data-testid": "live-session" },
      el("strong", { text: s.id }),
      el("span", { class: `pill ${s.mode === "live" ? "pill-live" : "pill-scripted"}`, text: s.mode === "live" ? "Live" : "Scripted" }),
      el("span", { class: "meta", text: [s.channel, s.machine_id, (s.languages || []).map((l) => LANG_NAMES[l] || l).join(", "), `${s.turns} turns`].filter(Boolean).join(" · ") })));
  }
  box.querySelector(".empty-note")?.toggleAttribute("hidden", list.length > 0);
  setCount("#c-live", list.length);
}

async function loadWorkOrders() {
  const list = await getJSON("/api/work-orders");
  const body = $("#wo-body");
  body.textContent = "";
  for (const w of list) {
    body.append(el("tr", { "data-testid": "wo-row" },
      el("th", { scope: "row", text: w.ref }),
      el("td", { text: w.machine_id }),
      el("td", { text: w.fault_code || "–" }),
      el("td", {}, w.title, ...(w.photos || []).map((p, i) => el("a", {
        class: "wo-photo", href: p.url, target: "_blank", rel: "noopener", "data-testid": "wo-photo",
        title: p.caption || "Photo", text: ` 📷${w.photos.length > 1 ? i + 1 : ""}` }))),
      el("td", {}, el("span", { class: `prio prio-${w.priority}`, text: w.priority })),
      el("td", { text: w.status.replace("_", " ") }),
      el("td", { text: fmtTime(w.created_at) })));
  }
  if (!list.length) body.append(el("tr", {}, el("td", { colspan: 7, class: "empty-note", text: "No open work orders." })));
  setCount("#c-wo", list.length);
}

async function loadFaults() {
  const list = await getJSON("/api/faults?limit=8");
  const body = $("#fault-body");
  body.textContent = "";
  for (const f of list) {
    body.append(el("tr", {},
      el("th", { scope: "row", text: f.machine_id }),
      el("td", { text: f.code || "–" }),
      el("td", { text: f.symptoms || "" }),
      el("td", { text: fmtTime(f.created_at) })));
  }
}

const loaders = {
  metrics: loadMetrics,
  approvals: loadApprovals,
  escalations: loadEscalations,
  captures: loadCaptures,
  live: loadLive,
  workOrders: loadWorkOrders,
  faults: loadFaults,
};

let pending = new Set(Object.keys(loaders));
let timer = null;
function refresh(...which) {
  for (const w of which.length ? which : Object.keys(loaders)) pending.add(w);
  clearTimeout(timer);
  timer = setTimeout(async () => {
    const now = pending;
    pending = new Set();
    await Promise.all([...now].map((k) => loaders[k]().catch((err) => console.warn(err))));
    document.body.dataset.loaded = "1";
  }, 150);
}

// ------------------------------------------------------------------ live feed
function feedLine(msg) {
  const a = msg.action || {};
  const ap = msg.approval || {};
  switch (msg.type) {
    case "session_start":
      return ["session", `Session ${msg.session.id} started (${msg.session.mode === "live" ? "Gemini Live" : "scripted"}, ${msg.session.channel})`];
    case "session_end":
      return ["session", `Session ${msg.session_id} ended: ${msg.summary.reason} · ${msg.summary.turns} turns${msg.summary.median_latency_ms !== null ? ` · median ${fmtMs(msg.summary.median_latency_ms)}` : ""}`];
    case "turn":
      return ["turn", `${msg.session_id}: “${msg.user || "…"}” → reply in ${fmtMs(msg.latency_ms)}${msg.language ? ` · ${LANG_NAMES[msg.language] || msg.language}` : ""}${msg.interrupted ? " · interrupted" : ""}`];
    case "action":
      return ["action", `${a.id} ${a.status.replace("_", " ")}: ${a.summary}`];
    case "approval":
      return ["approval", `Approval needed for ${ap.action_id}: ${ap.reason}`];
    case "approval_decided":
      return ["approval", `${ap.action_id} ${ap.status} by ${ap.decided_by}${ap.note ? `: “${ap.note}”` : ""}`];
    case "approval_withdrawn":
      return ["approval", `Technician withdrew the approval request for ${msg.action_id}`];
    case "escalation":
      return ["escalation", `Escalation #${msg.escalation.id} ${msg.escalation.status}: ${msg.escalation.reason}`];
    case "photo_attached":
      return ["action", `Photo attached to ${msg.work_order}`];
    case "photo":
      return ["turn", `${msg.session_id}: photo read: ${msg.summary}`];
    case "work_order":
      return ["action", `Work order WO-${msg.work_order_id} changed`];
    case "fault":
      return ["action", `Fault #${msg.fault_id} logged`];
    case "capture":
      return ["approval", `Captured fix #${msg.capture.id} from a ${msg.capture.speaker_role} waits for review`];
    case "capture_decided":
      return ["approval", `Captured fix #${msg.capture.id} ${msg.capture.status} by ${msg.capture.reviewed_by}`];
    default:
      return null;
  }
}

const REFRESH = {
  session_start: ["live", "metrics"],
  session_end: ["live", "metrics"],
  turn: ["live", "metrics"],
  action: ["metrics", "workOrders"],
  approval: ["approvals", "metrics"],
  approval_decided: ["approvals", "metrics", "workOrders"],
  approval_withdrawn: ["approvals", "metrics"],
  escalation: ["escalations", "metrics"],
  work_order: ["workOrders"],
  photo_attached: ["workOrders"],
  fault: ["faults", "metrics"],
  capture: ["captures"],
  capture_decided: ["captures"],
};

function onMessage(msg) {
  window.KSC.events.push(msg.type);
  const line = feedLine(msg);
  if (line) {
    const [kind, text] = line;
    const time = new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    feed.prepend(el("li", { class: `feed-${kind}` }, el("time", { text: time }), el("span", { text })));
    while (feed.childElementCount > 40) feed.lastElementChild.remove();
  }
  if (REFRESH[msg.type]) refresh(...REFRESH[msg.type]);
}

function connectFeed() {
  const state = $("#feed-state");
  const es = new EventSource("/api/console/stream");
  es.onopen = () => {
    state.dataset.state = "on";
    state.textContent = "Live updates on";
  };
  es.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === "hello") {
      state.dataset.state = "on";
      state.textContent = "Live updates on";
      refresh();
      return;
    }
    onMessage(msg);
  };
  es.onerror = () => {
    state.dataset.state = "connecting";
    state.textContent = "Reconnecting…"; // EventSource retries by itself
  };
}

refresh();
connectFeed();
setInterval(() => refresh("metrics", "live"), 30000);
