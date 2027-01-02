// List every video in a public or unlisted playlist with the official
// YouTube Data API, using the listener's own API key.
import { LinkError } from "./links.js";

export async function fetchPlaylist(playlistId, key, signal, onProgress) {
  const tracks = [],
    seen = new Set();
  let token = "",
    skipped = 0;
  do {
    const query = new URLSearchParams({
      part: "snippet",
      maxResults: "50",
      playlistId,
      key,
      ...(token && { pageToken: token }),
    });
    const response = await fetch(
      "https://www.googleapis.com/youtube/v3/playlistItems?" + query,
      { cache: "no-store", credentials: "omit", signal },
    );
    const page = await response.json().catch(() => ({}));
    if (!response.ok)
      throw new LinkError(
        "YouTube could not list this playlist. Check the API key and that the playlist is not private, or clear the key to use YouTube’s player.",
      );
    for (const { snippet = {} } of page.items || []) {
      const videoId = snippet.resourceId?.videoId;
      // Deleted and private videos have no owner.
      if (
        !/^[\w-]{11}$/.test(videoId) ||
        !snippet.videoOwnerChannelTitle ||
        seen.has(videoId)
      ) {
        skipped++;
        continue;
      }
      seen.add(videoId);
      tracks.push({
        videoId,
        url: "https://www.youtube.com/watch?v=" + videoId,
        title: String(snippet.title).slice(0, 160),
        artist: snippet.videoOwnerChannelTitle.replace(/ - Topic$/, ""),
      });
    }
    token = page.nextPageToken;
    onProgress(tracks.length);
  } while (token && tracks.length < 5000);
  if (!tracks.length) throw new LinkError("This playlist has no playable videos.");
  return { title: "YouTube playlist", playlistId, tracks, skipped };
}
