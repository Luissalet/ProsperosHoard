// voice-mic.js — the part of voice.js that runs in the audio thread: the microphone as mono 16 kHz blocks of 20 ms with their level.
const RATE = 16000;
const BLOCK = 320;

class HoardMic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Int16Array(BLOCK); this.used = 0; this.power = 0; this.step = sampleRate / RATE; this.phase = 0; this.sum = 0; this.count = 0; this.open = true;
    this.port.onmessage = () => { this.open = false; };
  }
  push(value) {
    const v = Math.max(-1, Math.min(1, value)); this.power += v * v; this.block[this.used++] = v < 0 ? v * 32768 : v * 32767;
    if (this.used < BLOCK) return;
    this.port.postMessage({ pcm: this.block, level: Math.sqrt(this.power / BLOCK) }, [this.block.buffer]);
    this.block = new Int16Array(BLOCK); this.used = 0; this.power = 0;
  }
  process(inputs) {
    if (!this.open) return false;
    const channels = inputs[0]; if (!channels || !channels.length) return true;
    for (let i = 0; i < channels[0].length; i += 1) {
      let value = 0; for (const c of channels) value += c[i];
      this.sum += value / channels.length; this.count += 1; this.phase += 1;                      // the mean of every sample that falls in one of ours
      if (this.phase >= this.step) { this.push(this.sum / this.count); this.phase -= this.step; this.sum = 0; this.count = 0; }
    }
    return true;
  }
}
registerProcessor('hoard-mic', HoardMic);
