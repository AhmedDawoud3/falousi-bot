/**
 * Browser 16 kHz mono PCM WAV audio recorder.
 * Azure MAI-Transcribe-2 rejects WebM/MP4 containers, so recording raw Float32 PCM
 * and downsampling + packing RIFF WAV in-browser ensures deterministic transcription.
 */

const TARGET_SAMPLE_RATE = 16000;

type WebkitWindow = Window & typeof globalThis & { webkitAudioContext?: typeof AudioContext };

export function supportsMicRecording(): boolean {
  return Boolean(
    typeof navigator !== "undefined" &&
      typeof navigator.mediaDevices?.getUserMedia === "function" &&
      typeof window !== "undefined" &&
      (typeof window.AudioContext === "function" ||
        typeof (window as WebkitWindow).webkitAudioContext === "function"),
  );
}

function downsample(
  samples: Float32Array,
  sourceRate: number,
  targetRate = TARGET_SAMPLE_RATE,
): Float32Array {
  if (sourceRate === targetRate) return samples;
  const ratio = sourceRate / targetRate;
  const outputLength = Math.max(1, Math.round(samples.length / ratio));
  const result = new Float32Array(outputLength);
  for (let i = 0; i < outputLength; i += 1) {
    const start = Math.floor(i * ratio);
    const end = Math.min(samples.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j += 1) {
      sum += samples[j];
      count += 1;
    }
    result[i] = count > 0 ? sum / count : 0;
  }
  return result;
}

export function encodePcmWav(chunks: Float32Array[], sourceSampleRate: number): Blob {
  let totalLength = 0;
  for (const chunk of chunks) totalLength += chunk.length;

  const merged = new Float32Array(totalLength);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.length;
  }

  const resampled = downsample(merged, sourceSampleRate, TARGET_SAMPLE_RATE);
  const dataBytes = resampled.length * 2;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);

  const writeAscii = (pos: number, text: string) => {
    for (let i = 0; i < text.length; i += 1) {
      view.setUint8(pos + i, text.charCodeAt(i));
    }
  };

  writeAscii(0, "RIFF");
  view.setUint32(4, 36 + dataBytes, true);
  writeAscii(8, "WAVE");
  writeAscii(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, TARGET_SAMPLE_RATE, true);
  view.setUint32(28, TARGET_SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeAscii(36, "data");
  view.setUint32(40, dataBytes, true);

  let sampleOffset = 44;
  for (let i = 0; i < resampled.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, resampled[i]));
    view.setInt16(sampleOffset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    sampleOffset += 2;
  }

  return new Blob([buffer], { type: "audio/wav" });
}

export interface WavRecorderHandle {
  stop: () => Promise<{ blob: Blob; seconds: number }>;
  cancel: () => Promise<void>;
}

export async function startWavRecording({
  onTick,
}: {
  onTick?: (seconds: number) => void;
} = {}): Promise<WavRecorderHandle> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
    },
  });

  const AudioCtx = window.AudioContext || (window as WebkitWindow).webkitAudioContext;
  if (!AudioCtx) throw new Error("AudioContext unavailable");
  const context = new AudioCtx();
  const source = context.createMediaStreamSource(stream);
  const processor = context.createScriptProcessor(4096, 1, 1);
  const chunks: Float32Array[] = [];
  const startedAt = Date.now();
  let stopped = false;

  processor.onaudioprocess = (event) => {
    if (stopped) return;
    const channelData = event.inputBuffer.getChannelData(0);
    chunks.push(new Float32Array(channelData));
  };

  source.connect(processor);
  processor.connect(context.destination);

  const timer = onTick
    ? setInterval(() => {
        onTick(Math.max(0, Math.round((Date.now() - startedAt) / 1000)));
      }, 250)
    : null;

  const cleanup = async () => {
    if (stopped) return;
    stopped = true;
    if (timer) clearInterval(timer);
    try {
      processor.disconnect();
      source.disconnect();
    } catch {
      // ignore disconnect errors
    }
    for (const track of stream.getTracks()) track.stop();
    try {
      await context.close();
    } catch {
      // ignore close errors
    }
  };

  return {
    async stop() {
      const seconds = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
      const rate = context.sampleRate || 44100;
      await cleanup();
      return { blob: encodePcmWav(chunks, rate), seconds };
    },
    async cancel() {
      await cleanup();
    },
  };
}
