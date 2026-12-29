/**
 * MITRA 6 (Windows) — Voice Input, Wake Listening ("Hey Mitra" / "Mitra"),
 * Live Audio Waveform Meter, and Echo-Safe Speech Synthesis.
 * Uses Web Speech API + Web Audio API natively available in Edge & Chrome.
 */

const WAKE_RE = /(?:^|[\s,.!?])(?:(?:hey|hi|ok|okay)\s+)?mith?raa?(?:[\s,.!?]+|$)/i;

export class MitraVoice {
  constructor(callbacks = {}) {
    this.onChange = callbacks.onChange || (() => {});
    this.onCommand = callbacks.onCommand || (() => {});
    this.onWake = callbacks.onWake || (() => {});

    this.SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition || null;
    this.supported = Boolean(this.SpeechRec);
    this.phase = "off"; // off | permission | wake | detected | command | followUp | speaking | error
    this.permission = "prompt"; // prompt | granted | denied
    this.background = false;
    this.live = false;
    this.speaking = false;
    this.spoken = true;
    this.continuous = false;
    this.followUpSeconds = 15;
    this.lang = "en-IN";
    this.rate = 1.0;
    this.voiceURI = "";
    this.partial = "";
    this.lastTranscript = "";
    this.issue = "";
    this.remaining = null;
    this.level = 0;
    this.levels = new Float32Array(24);
    this.deviceLabel = "Default Microphone";

    this._rec = null;
    this._stream = null;
    this._audioCtx = null;
    this._analyser = null;
    this._meterRaf = null;
    this._followTimer = null;
    this._manualMode = false;
    this._pausedForSpeech = false;
  }

  get availableVoices() {
    if (!("speechSynthesis" in window)) return [];
    const list = window.speechSynthesis.getVoices() || [];
    // Prioritize Indian English / English / Telugu voices
    return [...list].sort((a, b) => {
      const score = (v) => (v.lang === "en-IN" ? 0 : v.lang.startsWith("te") ? 1 : v.lang.startsWith("en") ? 2 : 3);
      return score(a) - score(b);
    });
  }

  get statusLabel() {
    const map = {
      off: "Microphone off",
      permission: "Requesting microphone…",
      wake: "Wake listening",
      detected: "Wake detected",
      command: "Listening…",
      followUp: "Listening for follow-up",
      speaking: "Speaking…",
      error: "Microphone issue",
    };
    return map[this.phase] || "Ready";
  }

  _notify() {
    this.onChange();
  }

  async enable() {
    if (!navigator.mediaDevices?.getUserMedia) {
      this.phase = "error";
      this.issue = "Microphone API unavailable in this browser window.";
      this._notify();
      return;
    }
    this.phase = "permission";
    this.issue = "";
    this._notify();
    try {
      this._stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      this.permission = "granted";
      const tracks = this._stream.getAudioTracks();
      if (tracks.length) this.deviceLabel = tracks[0].label || "Default Microphone";
      this._startMeter(this._stream);
      this.live = true;
      this.background = true;
      if (this.supported) {
        this.phase = "wake";
        this._startRecognition();
      } else {
        this.phase = "error";
        this.issue = "Live speech recognition requires Chrome or Edge.";
      }
      this._notify();
    } catch (err) {
      this.permission = err?.name === "NotAllowedError" ? "denied" : "prompt";
      this.phase = "error";
      this.issue = this.permission === "denied"
        ? "Microphone access denied. Allow it in Chrome/Edge site settings."
        : (err?.message || "Could not open microphone.");
      this._notify();
    }
  }

  mute() {
    this.background = false;
    this._manualMode = false;
    this._clearFollowUp();
    this._stopRecognition();
    this._stopMeter();
    if (this._stream) {
      this._stream.getTracks().forEach((t) => t.stop());
      this._stream = null;
    }
    this.live = false;
    this.partial = "";
    this.phase = "off";
    this._notify();
  }

  async manual() {
    if (!this.live) {
      await this.enable();
      if (!this.live) return;
    }
    if (this.phase === "command" || this.phase === "followUp") {
      this._manualMode = false;
      this._clearFollowUp();
      this.phase = this.background ? "wake" : "off";
      this.partial = "";
      this._notify();
      return;
    }
    this._manualMode = true;
    this.partial = "";
    this.phase = "command";
    this._startRecognition();
    this._notify();
  }

  beginPushToTalk() {
    if (!this.live) {
      this.enable().then(() => {
        if (this.live) {
          this._manualMode = true;
          this.phase = "command";
          this._notify();
        }
      });
      return;
    }
    this._manualMode = true;
    this.phase = "command";
    this._notify();
  }

  finishPushToTalk() {
    if (this.partial.trim()) {
      const cmd = this.partial.trim();
      this.partial = "";
      this._manualMode = false;
      this.onCommand(cmd);
    }
  }

  stop() {
    this.interruptSpeech();
    this._clearFollowUp();
    this._manualMode = false;
    this.partial = "";
    this.phase = this.background && this.live ? "wake" : "off";
    this._notify();
  }

  interruptSpeech() {
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch {}
    }
    this.speaking = false;
    this._pausedForSpeech = false;
  }

  speak(text, preferredLang = "") {
    if (!this.spoken || !text || !("speechSynthesis" in window)) return;
    this.interruptSpeech();
    const utter = new SpeechSynthesisUtterance(text);
    const voices = this.availableVoices;
    let picked = voices.find((v) => v.voiceURI === this.voiceURI);
    if (!picked) {
      if (preferredLang === "Telugu") {
        picked = voices.find((v) => v.lang.startsWith("te")) || voices.find((v) => v.lang === "en-IN");
      } else {
        picked = voices.find((v) => v.lang === "en-IN") || voices.find((v) => v.lang.startsWith("en"));
      }
    }
    if (picked) utter.voice = picked;
    utter.rate = Math.max(0.7, Math.min(1.5, this.rate));
    utter.onstart = () => {
      this.speaking = true;
      this._pausedForSpeech = true;
      this.phase = "speaking";
      this._stopRecognition();
      this._notify();
    };
    const finish = () => {
      this.speaking = false;
      this._pausedForSpeech = false;
      if (this.background && this.live) {
        if (this.continuous) {
          this.phase = "command";
          this._startRecognition();
        } else {
          this._enterFollowUp();
          this._startRecognition();
        }
      } else {
        this.phase = "off";
      }
      this._notify();
    };
    utter.onend = finish;
    utter.onerror = finish;
    window.speechSynthesis.speak(utter);
  }

  _enterFollowUp() {
    this._clearFollowUp();
    this.phase = "followUp";
    this.remaining = this.followUpSeconds;
    this._followTimer = setInterval(() => {
      if (this.remaining === null) return;
      this.remaining -= 1;
      if (this.remaining <= 0) {
        this._clearFollowUp();
        this.phase = this.background && this.live ? "wake" : "off";
      }
      this._notify();
    }, 1000);
  }

  _clearFollowUp() {
    if (this._followTimer) {
      clearInterval(this._followTimer);
      this._followTimer = null;
    }
    this.remaining = null;
  }

  _startRecognition() {
    if (!this.supported || this._rec || this._pausedForSpeech) return;
    try {
      const rec = new this.SpeechRec();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = this.lang || "en-IN";
      rec.onresult = (ev) => {
        let interim = "";
        let finalText = "";
        for (let i = ev.resultIndex; i < ev.results.length; i++) {
          const r = ev.results[i];
          const txt = r[0]?.transcript || "";
          if (r.isFinal) finalText += txt + " ";
          else interim += txt;
        }
        if (interim.trim()) {
          if (this.phase === "command" || this.phase === "followUp" || this._manualMode) {
            this.partial = interim.trim();
            this._notify();
          } else if (WAKE_RE.test(interim)) {
            this.phase = "detected";
            this.onWake();
            this._notify();
          }
        }
        const cleaned = finalText.trim();
        if (!cleaned) return;
        this.lastTranscript = cleaned;
        this.partial = "";

        if (this.phase === "command" || this.phase === "followUp" || this._manualMode) {
          this._clearFollowUp();
          this._manualMode = false;
          this.phase = this.background ? "wake" : "off";
          this.onCommand(cleaned);
          this._notify();
          return;
        }
        if (WAKE_RE.test(cleaned)) {
          this.onWake();
          const after = cleaned.replace(WAKE_RE, "").trim();
          if (after) {
            this.onCommand(after);
          } else {
            this.phase = "command";
            this._manualMode = true;
          }
          this._notify();
        }
      };
      rec.onerror = (ev) => {
        if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
          this.permission = "denied";
          this.phase = "error";
          this.issue = "Speech recognition permission denied.";
          this.background = false;
          this._notify();
        } else if (ev.error !== "no-speech" && ev.error !== "aborted") {
          this.issue = `Voice notice: ${ev.error}`;
          this._notify();
        }
      };
      rec.onend = () => {
        this._rec = null;
        if (this.background && this.live && !this._pausedForSpeech) {
          setTimeout(() => this._startRecognition(), 250);
        }
      };
      this._rec = rec;
      rec.start();
    } catch (e) {
      this._rec = null;
    }
  }

  _stopRecognition() {
    if (this._rec) {
      try { this._rec.onend = null; this._rec.stop(); } catch {}
      this._rec = null;
    }
  }

  _startMeter(stream) {
    this._stopMeter();
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      this._audioCtx = new AC();
      const src = this._audioCtx.createMediaStreamSource(stream);
      this._analyser = this._audioCtx.createAnalyser();
      this._analyser.fftSize = 64;
      src.connect(this._analyser);
      const buf = new Uint8Array(this._analyser.frequencyBinCount);
      const tick = () => {
        this._meterRaf = requestAnimationFrame(tick);
        if (!this._analyser) return;
        this._analyser.getByteFrequencyData(buf);
        let sum = 0;
        for (let i = 0; i < this.levels.length; i++) {
          const val = (buf[i % buf.length] || 0) / 255;
          this.levels[i] = this.levels[i] * 0.65 + val * 0.35;
          sum += val;
        }
        this.level = sum / this.levels.length;
      };
      tick();
    } catch {}
  }

  _stopMeter() {
    if (this._meterRaf) cancelAnimationFrame(this._meterRaf);
    this._meterRaf = null;
    if (this._audioCtx) {
      try { this._audioCtx.close(); } catch {}
      this._audioCtx = null;
    }
    this._analyser = null;
    this.level = 0;
    this.levels.fill(0);
  }
}
