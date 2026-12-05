// AudioWorklet: microphone float samples at the context rate -> 16 kHz mono PCM16 frames.
// Posts {pcm: ArrayBuffer (Int16, 20 ms = 320 samples), level: 0..1} to the main thread.

class Pcm16Downsampler extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.target = (options && options.processorOptions && options.processorOptions.targetRate) || 16000;
    this.ratio = sampleRate / this.target; // `sampleRate` is a worklet global
    this.frame = new Int16Array(320);
    this.filled = 0;
    this.pos = 0; // fractional read position into the incoming stream
    this.carry = new Float32Array(0);
    this.peak = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;
    const ch = input[0];
    // Join leftover samples with this block.
    const buf = new Float32Array(this.carry.length + ch.length);
    buf.set(this.carry, 0);
    buf.set(ch, this.carry.length);
    let pos = this.pos;
    while (pos + this.ratio <= buf.length) {
      // Average the source samples that fall into one output sample (simple low-pass).
      const start = Math.floor(pos);
      const end = Math.floor(pos + this.ratio);
      let sum = 0;
      for (let i = start; i < end; i++) sum += buf[i];
      const v = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
      this.peak = Math.max(this.peak, Math.abs(v));
      this.frame[this.filled++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.filled === this.frame.length) {
        const out = this.frame.slice(0);
        this.port.postMessage({ pcm: out.buffer, level: this.peak }, [out.buffer]);
        this.filled = 0;
        this.peak = 0;
      }
      pos += this.ratio;
    }
    const used = Math.floor(pos);
    this.carry = buf.slice(used);
    this.pos = pos - used;
    return true;
  }
}

registerProcessor("pcm16-downsampler", Pcm16Downsampler);
