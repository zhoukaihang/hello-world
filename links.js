import { filtering } from "./filter.js";
// A plain static host can still play direct links and read CORS-enabled M3U files.
// Never fall back to a browser request after the backend rejects a link.
export class LinkError extends Error {}

export function isEmbedded(track) {
  return !!(track?.videoId || track?.playlistId || track?.spotifyUri);
}

export function isPlayerHost(host) {
  return /^(?:(?:www\.|m\.|music\.)?youtube\.com|(?:www\.)?(?:youtube-nocookie\.com|youtu\.be)|open\.spotify\.com)$/.test(host);
}

// Only send recognized player links from the panel and bulk playlist field.
export async function resolvePlayerLink(raw, signal) {
  let host;
  try {
    host = new URL(raw).hostname.toLowerCase().replace(/\.$/, "");
  } catch {
    throw new LinkError("Paste a complete YouTube or Spotify URL.");
  }
  if (["spotify.link", "spotify.app.link"].includes(host))
    throw new LinkError("Open the short link and copy its full open.spotify.com URL.");
  if (!isPlayerHost(host))
    throw new LinkError("Paste a YouTube or Spotify link.");
  const result = await resolveLink(raw, signal);
  const [entry] = result.tracks;
  if (!isEmbedded(entry)) throw new LinkError("Unsupported player link.");
  return entry;
}

async function post(route, url, signal, bitrate) {
  let response;
  try {
    response = await fetch("./api/" + route, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, filterAds: filtering(), bitrate }),
      cache: "no-store",
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new LinkError(
      "Cannot reach Cadence. Check your connection and start python3 server.py.",
    );
  }
  if ([404, 405, 501].includes(response.status)) return null;
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new LinkError(detail.error || "Cadence could not load this link.");
  }
  return response;
}

export async function loadAudio(url, signal, bitrate) {
  const response = await post("audio", url, signal, bitrate);
  if (!response) return null;
  if (!response.headers.get("content-type")?.startsWith("audio/mpeg"))
    throw new LinkError(
      "Open Cadence using python3 server.py to load this track.",
    );
  return response.blob();
}

function http(raw, base) {
  const url = new URL(raw, base);
  if (
    !["http:", "https:"].includes(url.protocol) ||
    url.username ||
    url.password
  )
    throw new LinkError("Enter an HTTP or HTTPS link without login details.");
  return url.href;
}

function filename(url) {
  return (
    decodeURIComponent(new URL(url).pathname.split("/").pop()).replace(
      /\.[^.]+$/,
      "",
    ) || "Untitled"
  );
}

async function staticLink(url, signal) {
  const path = new URL(url).pathname;
  if (!/\.m3u8?$/i.test(path)) {
    if (
      !/\.(mp3|m4a|aac|oga|ogg|opus|flac|wav|webm|mp4|m4v|mov|mkv|avi)$/i.test(
        path,
      )
    )
      throw new LinkError(
        "Web pages and playlists need the Cadence backend. Run python3 server.py and open the address it prints.",
      );
    return { kind: "track", tracks: [{ title: filename(url), url }] };
  }
  const response = await fetch(url, {
    cache: "no-store",
    credentials: "omit",
    signal,
  });
  if (!response.ok) throw new LinkError("Could not open this M3U playlist.");
  const text = await response.text();
  if (/#EXT-X-|<html|<!doctype/i.test(text))
    throw new LinkError("Use an M3U playlist of individual files.");
  const tracks = [];
  let title = "";
  for (let line of text.split(/\r?\n/)) {
    line = line.trim();
    if (line.startsWith("#EXTINF:")) title = line.slice(line.indexOf(",") + 1);
    if (!line || line.startsWith("#")) continue;
    const src = http(line, response.url);
    if (
      new URL(src).origin === location.origin &&
      new URL(response.url).origin !== location.origin
    )
      throw new LinkError("External playlists cannot link to this site.");
    tracks.push({ title: title || filename(src), url: src });
    title = "";
  }
  if (!tracks.length) throw new LinkError("This playlist has no songs.");
  return { kind: "playlist", title: filename(url), tracks };
}

export function mediaURL(raw) {
  try {
    return http(raw.trim());
  } catch {
    throw new LinkError(
      "Paste a complete link starting with https:// or http://.",
    );
  }
}

export async function resolveLink(raw, signal) {
  const url = mediaURL(raw);
  const response = await post("resolve", url, signal);
  return response ? response.json() : staticLink(url, signal);
}
