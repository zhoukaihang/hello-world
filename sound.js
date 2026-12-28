// Render short original loops locally. No recordings or remote demo files.
export function demo(seed) {
  const rate = 22050,
    length = rate * 24,
    data = new ArrayBuffer(44 + length * 2),
    v = new DataView(data);
  const tag = (offset, str) =>
    [...str].forEach((c, i) => v.setUint8(offset + i, c.charCodeAt()));
  tag(0, "RIFF");
  tag(8, "WAVEfmt ");
  tag(36, "data");
  for (const [k, n] of [
    [4, data.byteLength - 8],
    [16, 16],
    [24, rate],
    [28, rate * 2],
    [40, length * 2],
  ])
    v.setUint32(k, n, true);
  for (const [k, n] of [
    [20, 1],
    [22, 1],
    [32, 2],
    [34, 16],
  ])
    v.setUint16(k, n, true);
  const base = 98 * 2 ** (seed / 12),
    sin = Math.sin;
  for (let i = 0; i < length; i++) {
    const t = i / rate,
      beat = Math.floor(t * 2),
      chord = [0, 5, -2, 3, 0, -4][Math.floor(t / 4)];
    const f = base * 2 ** (chord / 12) * Math.PI * 2;
    const pad =
      (sin(f * t) + sin(f * 1.5 * t) + sin(f * 2.52 * t)) *
      0.12 *
      sin((Math.PI * (t % 4)) / 4);
    const u = t % 0.5,
      note =
        f * [2, 3, 4, 5.04, 6][(beat * 7 + seed * Math.floor(beat / 3)) % 5];
    const bell = 0.27 * sin(note * u) * Math.exp(-7 * u) * Math.min(1, u * 80);
    v.setInt16(
      44 + i * 2,
      31000 *
        (pad + bell + 0.16 * sin(340 * (t % 1)) * Math.exp(-12 * (t % 1))),
      true,
    );
  }
  return new Blob([data], { type: "audio/wav" });
}
export async function encode(blob, signal, bitrate = 192) {
  const { Mp3Encoder } = await import("./vendor/lamejs.js");
  const ctx = new AudioContext({ sampleRate: 44100 });
  try {
    const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
    const channels = Math.min(2, audio.numberOfChannels);
    const encoder = new Mp3Encoder(channels, 44100, bitrate),
      chunks = [];
    for (let i = 0; i < audio.length; i += 1152) {
      signal?.throwIfAborted();
      const frames = Array.from({ length: channels }, (_, c) =>
        Int16Array.from(
          audio.getChannelData(c).subarray(i, i + 1152),
          (x) => 32767 * Math.max(-1, Math.min(1, x)),
        ),
      );
      chunks.push(encoder.encodeBuffer(...frames));
      if (i % (1152 * 120) === 0) await new Promise((r) => setTimeout(r, 0));
    }
    chunks.push(encoder.flush());
    return new Blob(chunks, { type: "audio/mpeg" });
  } finally {
    await ctx.close();
  }
}

export function downloadAudio(blob, title, extension = "mp3") {
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(blob);
  anchor.download = (title || "Cadence") + "." + extension;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 60000);
}
