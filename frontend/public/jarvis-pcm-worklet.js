class JarvisPcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buffer = new Float32Array(2048);
    this._offset = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;
    const channel = input[0];
    for (let i = 0; i < channel.length; i++) {
      this._buffer[this._offset++] = channel[i];
      if (this._offset >= this._buffer.length) {
        const out = this._buffer;
        let sum = 0;
        for (let j = 0; j < out.length; j++) sum += out[j] * out[j];
        const rms = Math.sqrt(sum / out.length);
        this.port.postMessage({ pcm: out, rms }, [out.buffer]);
        this._buffer = new Float32Array(2048);
        this._offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('jarvis-pcm-processor', JarvisPcmProcessor);
