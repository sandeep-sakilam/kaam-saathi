// Knowledge admin (K11): upload, preview, delete, re-index and source health.

const $ = (sel) => document.querySelector(sel);
const TYPE_NAMES = { manual: "Manual", sop: "SOP", ticket: "Ticket", wiki: "Wiki", chat: "Chat", captured: "Captured fix" };
window.KSA = { loaded: 0 }; // test hook

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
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

function fmtTime(iso) {
  if (!iso) return "not yet";
  const d = new Date(iso);
  return d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`);
  return body;
}

// ------------------------------------------------------------------ health
async function loadHealth() {
  const h = await api("/api/sources/health");
  $("#h-sources").textContent = h.sources;
  $("#h-uploaded").textContent = `${h.uploaded} uploaded`;
  $("#h-chunks").textContent = h.chunks;
  $("#h-embedded").textContent = h.embedding_model ? `${h.embedded} with embeddings` : "keyword search (no embeddings)";
  $("#h-last").textContent = fmtTime(h.last_indexed_at);
  $("#h-retriever").textContent = `retriever: ${h.retriever}`;
  $("#h-problems").textContent = h.problems.length;
  $("#h-mix").textContent =
    "By type: " + Object.entries(h.by_type).map(([t, n]) => `${TYPE_NAMES[t] || t} ${n}`).join(", ") +
    ". By language: " + Object.entries(h.by_language).map(([l, n]) => `${l} ${n}`).join(", ") + ".";
}

// ------------------------------------------------------------------ sources
async function preview(id) {
  const s = await api(`/api/sources/${encodeURIComponent(id)}`);
  $("#pv-title").textContent = s.label;
  $("#pv-meta").textContent = `${TYPE_NAMES[s.type] || s.type} · ${s.language_name}${s.machine_id ? " · " + s.machine_id : ""} · ${s.chunks} passages · indexed ${fmtTime(s.indexed_at)}${s.meta.filename ? " · " + s.meta.filename : ""}`;
  $("#pv-chunks").replaceChildren(...s.passages.map((p) =>
    el("li", { "data-testid": "preview-passage" },
      el("strong", { text: p.cite }), p.anchor && p.anchor !== p.cite ? el("span", { class: "meta", text: ` · ${p.anchor}` }) : null,
      p.safety ? el("span", { class: "tag", text: "safety" }) : null,
      p.instruction_like ? el("span", { class: "flag", text: " · instruction-like text, cut out for the model" }) : null,
      el("p", { text: p.text }))));
  $("#preview").showModal();
}

async function remove(s, btn) {
  if (!window.confirm(`Delete “${s.label}” and its ${s.chunks} passages? The agent will no longer find it.`)) return;
  btn.disabled = true;
  try {
    await api(`/api/sources/${encodeURIComponent(s.id)}`, { method: "DELETE" });
    toast(`Deleted ${s.label}.`, "ok");
    await loadAll();
  } catch (err) {
    toast(`Delete failed: ${err.message}`, "error");
    btn.disabled = false;
  }
}

async function reindex(s, btn) {
  btn.disabled = true;
  try {
    const r = await api(`/api/sources/${encodeURIComponent(s.id)}/reindex`, { method: "POST" });
    toast(`${s.label}: ${r.chunks} passages indexed.`, "ok");
    await loadAll();
  } catch (err) {
    toast(`Re-index failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
}

async function loadSources() {
  const list = await api("/api/sources");
  $("#c-sources").textContent = list.length;
  $("#sources-body").replaceChildren(...list.map((s) => {
    const pv = el("button", { type: "button", class: "btn", "data-testid": "source-preview-btn", text: "Preview", "aria-label": `Preview ${s.label}` });
    const rx = el("button", { type: "button", class: "btn", text: "Re-index", "aria-label": `Re-index ${s.label}` });
    const del = el("button", { type: "button", class: "btn btn-bad", "data-testid": "source-delete", text: "Delete", "aria-label": `Delete ${s.label}` });
    pv.addEventListener("click", () => preview(s.id).catch((e) => toast(e.message, "error")));
    rx.addEventListener("click", () => reindex(s, rx));
    del.addEventListener("click", () => remove(s, del));
    return el("tr", { "data-id": s.id, "data-testid": "source-row" },
      el("th", { scope: "row" }, s.label,
        s.uploaded ? el("span", { class: "tag", text: "uploaded" }) : null,
        s.instruction_like ? el("span", { class: "tag tag-warn", text: "flagged" }) : null),
      el("td", { text: TYPE_NAMES[s.type] || s.type }),
      el("td", { text: s.language_name }),
      el("td", { text: s.machine_id || "–" }),
      el("td", { class: "num", text: String(s.chunks) }),
      el("td", { text: fmtTime(s.indexed_at) }),
      el("td", {}, el("div", { class: "src-actions" }, pv, rx, del)));
  }));
}

async function loadAll() {
  await Promise.all([loadHealth(), loadSources()]);
  window.KSA.loaded += 1;
  document.body.dataset.loaded = "1";
}

// ------------------------------------------------------------------ upload
const typeSel = $("#up-type");
function syncType() {
  $("#up-seniors-field").hidden = typeSel.value !== "chat";
}
typeSel.addEventListener("change", syncType);
syncType();

$("#upload").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.currentTarget;
  const btn = $("#up-send");
  const status = $("#up-status");
  btn.disabled = true;
  status.textContent = "Uploading and indexing…";
  try {
    const s = await api("/api/sources", { method: "POST", body: new FormData(form) });
    status.textContent = `Indexed “${s.label}”: ${s.chunks} passages, searchable now.${s.instruction_like ? " Some instruction-like text was found and is cut out for the model." : ""}`;
    toast(`Uploaded ${s.label}.`, "ok");
    form.reset();
    syncType();
    await loadAll();
    await preview(s.id);
  } catch (err) {
    status.textContent = `Upload failed: ${err.message}`;
  } finally {
    btn.disabled = false;
  }
});

$("#reindex-all").addEventListener("click", async (ev) => {
  const btn = ev.currentTarget;
  btn.disabled = true;
  try {
    const r = await api("/api/sources/reindex", { method: "POST" });
    toast(`Re-indexed every source: ${r.chunks} passages in ${r.seconds} s.`, "ok");
    await loadAll();
  } catch (err) {
    toast(`Re-index failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

loadAll().catch((err) => toast(`Could not load sources: ${err.message}`, "error"));
