// Read a YouTube playlist exported as CSV. Only the listed columns are used.
function rows(text) {
  const out = [];
  let row = [],
    field = "",
    quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') field += c;
      else if (text[i + 1] === '"') field += text[++i];
      else quoted = false;
    } else if (c === '"') quoted = true;
    else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n") {
      row.push(field.replace(/\r$/, ""));
      out.push(row);
      row = [];
      field = "";
    } else field += c;
  }
  if (field || row.length) out.push([...row, field]);
  return out;
}

export function parsePlaylist(text) {
  const [head = [], ...body] = rows(text.replace(/^\uFEFF/, ""));
  const column = (name) => head.indexOf(name);
  if (column("Video ID") < 0) return null;
  const read = (row, name) => (row[column(name)] || "").trim();
  const seen = new Set(),
    tracks = [];
  let skipped = 0;
  for (const row of body) {
    const videoId = read(row, "Video ID");
    if (!videoId) continue;
    if (
      !/^[\w-]{11}$/.test(videoId) ||
      read(row, "Availability Status") === "unavailable" ||
      seen.has(videoId)
    ) {
      skipped++;
      continue;
    }
    seen.add(videoId);
    const duration = read(row, "Duration")
      .split(":")
      .reduce((total, part) => total * 60 + Number(part), 0);
    tracks.push({
      videoId,
      url: "https://www.youtube.com/watch?v=" + videoId,
      title: read(row, "Video Title").slice(0, 160) || "YouTube · " + videoId,
      artist: read(row, "Channel Name").replace(/ - Topic$/, "") || "YouTube",
      ...(duration > 0 && { duration }),
    });
  }
  const first = body[0] || [];
  return {
    title: read(first, "Playlist Title") || "Imported playlist",
    playlistId: read(first, "Playlist ID"),
    tracks,
    skipped,
  };
}
