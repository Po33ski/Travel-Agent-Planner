/**
 * The browser's recording turned into the WAV that Azure AI Speech's REST API for short audio takes: mono,
 * PCM 16-bit, 16 kHz (the sample rate comes from GET /api/v1/speech/config).
 *
 * MediaRecorder records WebM/Opus (Chrome, Edge, Firefox) or MP4/AAC (Safari), which that API does not take. The
 * browser decodes its own recording with decodeAudioData on an OfflineAudioContext at the target sample rate, which
 * also resamples it; the channels are mixed to mono and written as 16-bit PCM. No library, no worklet file.
 */

/** Recording formats to ask MediaRecorder for, best first; the browser's default when none is supported. */
const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm"];

export function pickRecordingType(isSupported: (type: string) => boolean): string | undefined {
  return RECORDING_TYPES.find((type) => isSupported(type));
}

/** True when this browser can record and convert a recording (HTTPS or localhost only). */
export function canRecordAudio(): boolean {
  return (
    typeof window !== "undefined" &&
    window.isSecureContext &&
    typeof navigator.mediaDevices?.getUserMedia === "function" &&
    typeof MediaRecorder !== "undefined" &&
    typeof OfflineAudioContext !== "undefined"
  );
}

/** The average of the channels (all of the same length). */
export function mixToMono(channels: Float32Array[]): Float32Array {
  const [first] = channels;
  if (!first) return new Float32Array(0);
  if (channels.length === 1) return first;
  const mono = new Float32Array(first.length);
  for (const channel of channels) {
    channel.forEach((value, index) => {
      mono[index] = (mono[index] ?? 0) + value / channels.length;
    });
  }
  return mono;
}

/** A WAV file (RIFF, PCM 16-bit, mono) of `samples` in -1…1; louder values are clipped. */
export function encodeWav(samples: Float32Array, sampleRate: number): ArrayBuffer {
  const bytesPerSample = 2;
  const dataSize = samples.length * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buffer);
  const ascii = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  };

  ascii(0, "RIFF");
  view.setUint32(4, 36 + dataSize, true);
  ascii(8, "WAVE");
  ascii(12, "fmt ");
  view.setUint32(16, 16, true); // size of the fmt chunk
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * bytesPerSample, true); // bytes per second
  view.setUint16(32, bytesPerSample, true); // bytes per frame
  view.setUint16(34, 16, true); // bits per sample
  ascii(36, "data");
  view.setUint32(40, dataSize, true);

  samples.forEach((value, index) => {
    const sample = Math.max(-1, Math.min(1, value));
    view.setInt16(44 + index * bytesPerSample, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  });
  return buffer;
}

export interface SpeechWav {
  wav: Blob;
  durationSeconds: number;
}

/**
 * The recording as WAV for dictation, cut to `maxSeconds` (the stop of the recorder can come a moment late).
 * Rejects when the browser cannot decode its own recording.
 */
export async function toSpeechWav(recording: Blob, sampleRate: number, maxSeconds: number): Promise<SpeechWav> {
  const context = new OfflineAudioContext(1, 1, sampleRate);
  const decoded = await context.decodeAudioData(await recording.arrayBuffer());
  const channels = Array.from({ length: decoded.numberOfChannels }, (_, index) => decoded.getChannelData(index));
  const samples = mixToMono(channels).subarray(0, Math.floor(maxSeconds * sampleRate));
  return {
    wav: new Blob([encodeWav(samples, sampleRate)], { type: "audio/wav" }),
    durationSeconds: samples.length / sampleRate,
  };
}
