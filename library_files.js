import { LinkError } from "./links.js";

// Keep filesystem paths on the local server. The browser sends a track ID
// and, when saving, a suggested display name and the actual MP3 bytes.
const local = ["127.0.0.1", "localhost"].includes(location.hostname);

async function files(action, track, mp3, payload) {
  const headers = { "X-Cadence-Library": "1", "Content-Type": "application/json" };
  if (mp3) {
    headers["Content-Type"] = "audio/mpeg";
    headers["X-Cadence-Id"] = track.id;
    headers["X-Cadence-Title"] = encodeURIComponent(track.title.slice(0, 200));
  }
  const response = await fetch(payload ? "./api/library" : "./api/downloads", {
    method: "POST", headers,
    body: mp3 || JSON.stringify({ action, id: track?.id, ...payload }),
    redirect: "error", cache: "no-store",
    keepalive: action === "save" && JSON.stringify(payload).length < 16000,
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new LinkError(detail.error || "Could not access the Cadence Downloads folder.");
  }
  return response;
}

export async function openDownloads() {
  if (!local) return null;
  const result = await (await files("list")).json();
  const db = async (action, payload = {}) =>
    (await files(action, null, null, payload)).json();
  const state = await db("load");
  let pending = Promise.resolve();
  return {
    library: state.library,
    music: state.music,
    scan: () => db("scan"),
    readSong: (track) => files("read", track, null, {}),
    save(library) {
      // A delayed response must never overwrite a newer edit.
      const snapshot = structuredClone(library);
      const write = pending.then(async () => {
        const result = await db("save", { library: snapshot, revision: state.revision });
        state.revision = result.revision;
      });
      pending = write.catch(() => {});
      return write;
    },
    folder: result.folder,
    entries: result.files,
    reveal: result.canReveal ? () => files("reveal") : null,
    write: async (track, mp3) => (await files("write", track, mp3)).json(),
    read: (track) => files("read", track),
    remove: (track) => files("remove", track),
  };
}
