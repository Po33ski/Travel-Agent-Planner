import { encodeWav, mixToMono, pickRecordingType } from "./audio.ts";

function text(view: DataView, offset: number, length: number): string {
  return String.fromCharCode(...Array.from({ length }, (_, i) => view.getUint8(offset + i)));
}

describe("encodeWav", () => {
  it("writes a RIFF header for 16 kHz, mono, PCM 16-bit", () => {
    const view = new DataView(encodeWav(new Float32Array(16000), 16000));
    expect(view.byteLength).toBe(44 + 32000);
    expect(text(view, 0, 4)).toBe("RIFF");
    expect(view.getUint32(4, true)).toBe(36 + 32000);
    expect(text(view, 8, 8)).toBe("WAVEfmt ");
    expect(view.getUint16(20, true)).toBe(1); // PCM
    expect(view.getUint16(22, true)).toBe(1); // mono
    expect(view.getUint32(24, true)).toBe(16000);
    expect(view.getUint32(28, true)).toBe(32000);
    expect(view.getUint16(32, true)).toBe(2);
    expect(view.getUint16(34, true)).toBe(16);
    expect(text(view, 36, 4)).toBe("data");
    expect(view.getUint32(40, true)).toBe(32000);
  });

  it("scales the samples to 16 bits and clips louder ones", () => {
    const view = new DataView(encodeWav(Float32Array.from([0, 1, -1, 0.5, 2, -3]), 16000));
    const samples = Array.from({ length: 6 }, (_, i) => view.getInt16(44 + i * 2, true));
    expect(samples).toEqual([0, 32767, -32768, 16383, 32767, -32768]);
  });
});

describe("mixToMono", () => {
  it("keeps one channel and averages two", () => {
    const left = Float32Array.from([1, 0.5]);
    expect(mixToMono([left])).toBe(left);
    expect(Array.from(mixToMono([left, Float32Array.from([0, -0.5])]))).toEqual([0.5, 0]);
  });
});

describe("pickRecordingType", () => {
  it("prefers Opus, takes MP4 on Safari, and leaves the choice to the browser otherwise", () => {
    expect(pickRecordingType(() => true)).toBe("audio/webm;codecs=opus");
    expect(pickRecordingType((type) => type === "audio/mp4")).toBe("audio/mp4");
    expect(pickRecordingType(() => false)).toBeUndefined();
  });
});
