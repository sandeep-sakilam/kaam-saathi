// Capture a fix (K10): dictate or record an explanation, have it written up, send for review.

const $ = (sel) => document.querySelector(sel);
const app = $("#capture-app");
const live = app.dataset.serverMode === "live";
const text = $("#cap-text");
const status = $("#cap-status");
const mic = $("#cap-mic");
const langSel = $("#cap-lang");

const SAMPLE =
  "IM-4 pe M-220 aa raha tha, hydraulic oil ka temperature 60 degree se upar ja raha tha. " +
  "Oil level theek tha, asli problem cooling water ka Y-strainer choke tha, flow kam tha. " +
  "Pehle machine ka lock-out tag-out karo, pump motor ka isolator off karke tag lagao. " +
  "Phir oil cooler ka cooling water inlet valve band karo. " +
  "Y-strainer ka cap kholo, mesh nikaal ke saaf karo, gasket check karo. " +
  "Mesh wapas lagao, valve dheere se kholo aur leak check karo. " +
  "Machine chalao aur 20 minute oil temperature dekho, 50 degree se neeche aana chahiye. " +
  "Koi spare nahi laga, bas strainer ka gasket badla.";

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

function say(message) {
  status.textContent = message;
}

// ------------------------------------------------------------------ voice input
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognizer = null;
let recorder = null;
let chunks = [];

function setListening(on) {
  mic.setAttribute("aria-pressed", on ? "true" : "false");
  mic.textContent = on ? "■ Stop" : "🎙 Start speaking";
}

async function startRecording() {
  // With a Gemini key: record audio and let Gemini transcribe it (any language, mixed speech).
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  recorder = new MediaRecorder(stream);
  chunks = [];
  recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  recorder.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop());
    const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
    say("Transcribing with Gemini…");
    try {
      const res = await fetch(`/api/captures/transcribe?language=${encodeURIComponent(langSel.value)}`, {
        method: "POST",
        headers: { "Content-Type": blob.type.split(";")[0] },
        body: blob,
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || res.status);
      text.value = (text.value ? text.value + " " : "") + body.transcript;
      say("Check the transcript, then press “Write it up”.");
    } catch (err) {
      say(`Could not transcribe: ${err.message}. You can type instead.`);
    }
  };
  recorder.start();
  setListening(true);
  say("Recording… press Stop when you have finished.");
}

function startDictation() {
  recognizer = new Recognition();
  recognizer.lang = langSel.selectedOptions[0].dataset.speech || "hi-IN";
  recognizer.continuous = true;
  recognizer.interimResults = false;
  recognizer.onresult = (e) => {
    for (let i = e.resultIndex; i < e.results.length; i++) {
      if (e.results[i].isFinal) text.value = (text.value ? text.value + " " : "") + e.results[i][0].transcript.trim();
    }
  };
  recognizer.onend = () => {
    setListening(false);
    recognizer = null;
  };
  recognizer.onerror = (e) => say(`Dictation stopped (${e.error}). You can type instead.`);
  recognizer.start();
  setListening(true);
  say("Listening… speak, then press Stop.");
}

mic.addEventListener("click", async () => {
  if (recorder && recorder.state === "recording") {
    recorder.stop();
    setListening(false);
    return;
  }
  if (recognizer) {
    recognizer.stop();
    return;
  }
  try {
    if (live && window.MediaRecorder && navigator.mediaDevices) await startRecording();
    else if (Recognition) startDictation();
    else say("This browser has no speech input here. Please type the explanation.");
  } catch (err) {
    setListening(false);
    say(`Microphone not available (${err.message}). Please type the explanation.`);
  }
});

$("#cap-sample").addEventListener("click", () => {
  text.value = SAMPLE;
  langSel.value = "hi-en";
  $("#cap-machine").value = "IM-4";
  say("Sample loaded: a senior technician explaining an IM-4 M-220 fix in Hinglish.");
});

// ------------------------------------------------------------------ write-up
function sideView(title, s, lang) {
  return el("div", { class: "entry-side", lang },
    el("h3", { text: title }),
    el("p", {}, el("strong", { text: s.title || "(no title)" })),
    s.safety.length ? el("p", { class: "entry-safety", text: `Safety: ${s.safety.join(" ")}` }) : null,
    s.symptoms ? el("p", { text: `Symptoms: ${s.symptoms}` }) : null,
    s.cause ? el("p", { text: `Cause: ${s.cause}` }) : null,
    s.steps.length ? el("ol", {}, ...s.steps.map((x) => el("li", { text: x }))) : null,
    s.note ? el("p", { class: "hint", text: s.note }) : null);
}

export function entryView(c) {
  const e = c.entry;
  const box = el("div", {});
  box.append(el("p", { class: "meta", text: `${e.machine_id || "machine not set"}${e.fault_code ? " · " + e.fault_code : ""} · ${c.language_name} · ${c.speaker_role}${e.parts.length ? " · parts: " + e.parts.join(", ") : ""}` }));
  if (c.warnings.length) box.append(el("ul", { class: "warn-list" }, ...c.warnings.map((w) => el("li", { text: w }))));
  const cols = el("div", { class: "entry-cols" }, sideView("English", e.en, "en"));
  if (c.language !== "en") cols.append(sideView(c.language_name, e.local, c.language.split("-")[0]));
  box.append(cols);
  return box;
}

$("#cap-send").addEventListener("click", async (ev) => {
  const btn = ev.currentTarget;
  const transcript = text.value.trim();
  if (transcript.length < 10) {
    text.focus();
    toast("Say or type the explanation first.", "warn");
    return;
  }
  btn.disabled = true;
  say("Writing it up…");
  try {
    const res = await fetch("/api/captures", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        transcript,
        language: langSel.value,
        machine_id: $("#cap-machine").value || null,
        speaker_role: $("#cap-role").value.trim() || "senior technician",
      }),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : res.status);
    $("#cap-entry").replaceChildren(entryView(body));
    $("#cap-result").hidden = false;
    $("#cap-state").textContent = "waiting for review";
    app.dataset.captureId = body.id;
    say(`Sent to the supervisor for review (capture #${body.id}).`);
    toast("Sent for review. Thank you for sharing the fix.", "ok");
  } catch (err) {
    say(`Could not write it up: ${err.message}`);
  } finally {
    btn.disabled = false;
  }
});
