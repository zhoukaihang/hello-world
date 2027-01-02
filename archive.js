// Search the Internet Archive for audio that lists a Creative Commons or
// public domain licence.
import { LinkError } from "./links.js";

async function read(url, signal) {
  try {
    const response = await fetch(url, {
      cache: "no-store",
      credentials: "omit",
      signal,
    });
    if (response.ok) return await response.json();
  } catch (error) {
    if (signal?.aborted) throw error;
  }
  throw new LinkError("Could not reach the Internet Archive. Try again.");
}

function license(url = "") {
  if (/publicdomain/.test(url)) return "Public domain";
  const match = /licenses\/([a-z-]+)/.exec(url);
  return match ? "CC " + match[1].toUpperCase() : "Creative Commons";
}
const first = (value) => String([value].flat()[0] || "");

export async function search(words, signal) {
  // Keep only words so that input cannot change the query's filters.
  const clean = words.replace(/[^\p{L}\p{N}\s]/gu, " ").trim().toLowerCase();
  if (!clean) throw new LinkError("Type an artist, title or style.");
  const query = new URLSearchParams({
    q: `(${clean}) AND mediatype:audio AND licenseurl:*creativecommons*`,
    rows: "20",
    output: "json",
  });
  for (const field of ["identifier", "title", "creator", "licenseurl"])
    query.append("fl[]", field);
  query.append("sort[]", "downloads desc");
  const data = await read(
    "https://archive.org/advancedsearch.php?" + query,
    signal,
  );
  return (data.response?.docs || []).map((doc) => ({
    id: doc.identifier,
    title: first(doc.title) || doc.identifier,
    artist: first(doc.creator) || "Unknown artist",
    license: license(first(doc.licenseurl)),
  }));
}

export async function album(item, signal) {
  const id = encodeURIComponent(item.id);
  const data = await read("https://archive.org/metadata/" + id, signal);
  const tracks = (data.files || [])
    .filter((file) => /\.mp3$/i.test(file.name) && file.private !== "true")
    .slice(0, 300)
    .map((file) => ({
      title: first(file.title) || file.name.replace(/^.*\/|\.mp3$/gi, ""),
      artist: first(file.creator) || item.artist,
      url:
        `https://archive.org/download/${id}/` +
        file.name.split("/").map(encodeURIComponent).join("/"),
    }));
  if (!tracks.length) throw new LinkError("This item has no MP3 files.");
  return { title: item.title, tracks };
}
