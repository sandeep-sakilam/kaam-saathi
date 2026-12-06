// Microphone capture (16 kHz PCM16), reply audio playback with barge-in, and the
// browser's speech synthesis / recognition for scripted demo mode.

const SPEECH_LANG = { hi: "hi-IN", "hi-en": "en-IN", te: "te-IN", "te-en": "en-IN", ta: "ta-IN", "ta-en": "en-IN", en: "en-IN" };

export class Mic {
  constructor() {
    this.ctx = null;
    this.stream = null;
    this.node = null;
    this.sending = false;
    this.onFrame = null; // (ArrayBuffer) => void
    this.onLevel = null; // (0..1) => void
  }

  get open() {
    return Boolean(this.stream);
  }

  async start() {
    if (this.stream) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error("This browser cannot open the microphone (it needs HTTPS or localhost).");
    }
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, noiseSuppression: true, echoCancellation: true, autoGainControl: true },
    });
    this.ctx = new AudioContext();
    await this.ctx.audioWorklet.addModule("/static/js/pcm-worklet.js");
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.node = new AudioWorkletNode(this.ctx, "pcm16-downsampler", { processorOptions: { targetRate: 16000 } });
    this.node.port.onmessage = (e) => {
      if (this.onLevel) this.onLevel(e.data.level);
      if (this.sending && this.onFrame) this.onFrame(e.data.pcm);
    };
    src.connect(this.node);
  }

  stop() {
    this.sending = false;
    if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
    if (this.ctx) this.ctx.close().catch(() => {});
    this.stream = null;
    this.ctx = null;
    this.node = null;
  }
}

/** RMS of a PCM16 frame (ArrayBuffer), on the same scale as the server's SPEECH_RMS. */
export function rms(buf) {
  const a = new Int16Array(buf);
  if (!a.length) return 0;
  let sum = 0;
  for (let i = 0; i < a.length; i++) sum += a[i] * a[i];
  return Math.sqrt(sum / a.length);
}

/**
 * Hands-free between live sessions: the microphone stays open on the phone, nothing is sent,
 * and the last ~1.5 s of audio is kept. `push` returns true once someone has been speaking
 * for about 0.2 s; from then on every frame is kept (up to ~10 s) until `drain`, so the
 * question's first words reach the new session while it connects.
 */
export class SpeechGate {
  constructor({ threshold = 500, minFrames = 10, preRollFrames = 75, maxFrames = 500 } = {}) {
    this.threshold = threshold; // PCM16 RMS, as the server's voice-activity check
    this.minFrames = minFrames; // 20 ms frames of voice before it counts as speech
    this.preRollFrames = preRollFrames;
    this.maxFrames = maxFrames;
    this.reset();
  }

  reset() {
    this.frames = [];
    this.voiced = 0;
    this.triggered = false;
  }

  push(pcm) {
    this.frames.push(pcm);
    const cap = this.triggered ? this.maxFrames : this.preRollFrames;
    while (this.frames.length > cap) this.frames.shift();
    if (this.triggered) return false;
    this.voiced = rms(pcm) > this.threshold ? this.voiced + 1 : Math.max(0, this.voiced - 1);
    if (this.voiced >= this.minFrames) {
      this.triggered = true;
      return true;
    }
    return false;
  }

  drain() {
    const frames = this.frames;
    this.reset();
    return frames;
  }
}

export class Player {
  constructor() {
    this.ctx = null;
    this.next = 0;
    this.sources = new Set();
    this.stops = 0;
  }

  unlock() {
    if (!this.ctx) this.ctx = new AudioContext();
    if (this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
  }

  get playing() {
    return this.sources.size > 0;
  }

  play(buffer, rate) {
    this.unlock();
    const pcm = new Int16Array(buffer);
    if (!pcm.length) return;
    const audio = this.ctx.createBuffer(1, pcm.length, rate || 24000);
    const ch = audio.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 0x8000;
    const src = this.ctx.createBufferSource();
    src.buffer = audio;
    src.connect(this.ctx.destination);
    const now = this.ctx.currentTime;
    if (this.next < now + 0.02) this.next = now + 0.05; // small jitter buffer
    src.start(this.next);
    this.next += audio.duration;
    this.sources.add(src);
    src.onended = () => this.sources.delete(src);
  }

  /** Barge-in: stop what is playing and drop everything queued. */
  stop() {
    this.stops++;
    for (const s of this.sources) {
      try {
        s.stop();
      } catch (_) {
        /* already stopped */
      }
    }
    this.sources.clear();
    this.next = 0;
  }
}

/** Scripted mode: speak reply lines with the browser's speech synthesis. */
export class Speaker {
  constructor() {
    this.enabled = true;
    this.stops = 0;
    this.speaking = false;
    this.synth = "speechSynthesis" in window ? window.speechSynthesis : null;
  }

  voiceFor(lang) {
    if (!this.synth) return null;
    const voices = this.synth.getVoices();
    const want = SPEECH_LANG[lang] || "en-IN";
    return (
      voices.find((v) => v.lang === want) ||
      voices.find((v) => v.lang && v.lang.startsWith(want.slice(0, 2))) ||
      null
    );
  }

  say(text, lang) {
    if (!this.enabled || !this.synth || !text.trim()) return;
    const u = new SpeechSynthesisUtterance(text.replace(/[()]/g, " "));
    u.lang = SPEECH_LANG[lang] || "en-IN";
    const voice = this.voiceFor(lang);
    if (voice) u.voice = voice;
    u.rate = 1.02;
    u.onstart = () => (this.speaking = true);
    u.onend = () => (this.speaking = this.synth.pending || this.synth.speaking);
    this.synth.speak(u);
  }

  get playing() {
    return Boolean(this.synth && (this.synth.speaking || this.synth.pending));
  }

  stop() {
    this.stops++;
    this.speaking = false;
    if (this.synth) this.synth.cancel();
  }
}

/** Scripted mode: browser speech recognition (Chrome, Edge, Safari), push-to-talk. */
export class Recognizer {
  constructor() {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition;
    this.supported = Boolean(R);
    this.R = R;
    this.rec = null;
    this.onInterim = null;
    this.onFinal = null;
    this.onEnd = null;
    this.continuous = false;
  }

  start(lang, continuous = false) {
    if (!this.supported) return false;
    this.stop();
    const rec = new this.R();
    rec.lang = lang;
    rec.interimResults = true;
    rec.continuous = continuous;
    rec.maxAlternatives = 1;
    let finalText = "";
    rec.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) {
          finalText += r[0].transcript;
          if (continuous && this.onFinal) {
            this.onFinal(finalText.trim());
            finalText = "";
          }
        } else interim += r[0].transcript;
      }
      if (this.onInterim) this.onInterim((finalText + interim).trim());
    };
    rec.onend = () => {
      if (!continuous && finalText.trim() && this.onFinal) this.onFinal(finalText.trim());
      if (this.rec === rec) this.rec = null;
      if (this.onEnd) this.onEnd(continuous);
    };
    rec.onerror = () => {};
    this.rec = rec;
    this.continuous = continuous;
    rec.start();
    return true;
  }

  stop() {
    if (this.rec) {
      try {
        this.rec.stop();
      } catch (_) {
        /* not started */
      }
    }
  }
}
