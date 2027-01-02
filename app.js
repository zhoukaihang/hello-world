import { openDownloads } from "./library_files.js";
import { macFilter, setupFilter } from "./filter.js";
import { createPlayer } from "./youtube.js";
import { createSpotifyPlayer } from "./spotify.js";
import { isEmbedded, loadAudio, resolveLink, resolvePlayerLink, LinkError } from "./links.js";
import { setupVideoPanel } from "./panel.js";
import { extract, retrieveLink, setupConverter } from "./converter.js";
import { demo, downloadAudio, encode } from "./sound.js";
const $ = (s) => document.querySelector(s),
  id = (s) => $("#" + s);
const icon = (n) =>
  '<svg class="' + n + '"><use href="icons.svg#' + n + '"/></svg>';
document
  .querySelectorAll("[data-i]")
  .forEach((el) => (el.outerHTML = icon(el.dataset.i)));
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const art = (i) => "images/" + (Number.isInteger(i) ? i : 1) + ".jpg";
const artwork = (track) => track.cover && disk
  ? "./api/art/" + encodeURIComponent(track.id) + "?v=" + encodeURIComponent(track.cover)
  : art(track.art);
let storageError;
const disk = await openDownloads().catch((error) => {
  storageError = error;
  return null;
});
const library = disk?.library || JSON.parse(localStorage.cadence || "null") || {
  tracks: [],
  lists: [],
};
// Only retire the generated starter tracks. User imports have UUIDs and
// scanned files have their own stable IDs. Never delete audio on disk.
const starterIds = new Set(library.tracks.filter(t =>
  /^[0-6]$/.test(t.id) && t.seed === Number(t.id) + 1 && t.artist === "Cadence Studio"
  && !t.url && !t.scanned && !t.local).map(t => t.id));
if (starterIds.size) {
  const starters = new Map([["Afterglow", 0], ["Late Nights", 2], ["Slow Mornings", 4]]);
  library.tracks = library.tracks.filter(t => !starterIds.has(t.id));
  library.lists = library.lists.filter(list => {
    const before = list.ids.length;
    list.ids = list.ids.filter(key => !starterIds.has(key));
    const starter = starters.has(list.name) && starters.get(list.name) === list.art;
    return !starter || !before || list.ids.length > 0;
  });
}
const { tracks, lists } = library,
  audio = new Audio(),
  dialog = $("dialog");
function save() {
  try {
    localStorage.cadence = JSON.stringify(library);
  } catch (error) {
    if (!disk) throw error;
  }
  disk?.save(library).catch((error) => toast(error instanceof LinkError
    ? error.message : "Could not sync the library to disk. Changes are in this browser."));
}
const find = (k) => tracks.find((t) => t.id === k);
const fmt = (n) =>
  n
    ? Math.floor(n / 60) + ":" + String(Math.floor(n % 60)).padStart(2, "0")
    : "–:––";
let page = "All Songs",
  current = tracks[0],
  currentEntry,
  queue = [],
  past = [],
  view = [],
  timer,
  objectURL,
  playingBlob,
  serial = 0;
// The native Mac window can run without service worker or Cache Storage access.
async function macOfflineStore() {
  const db = await new Promise((resolve, reject) => {
    const request = indexedDB.open("cadence-offline", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("songs");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  function transaction(mode, operation) {
    return new Promise((resolve, reject) => {
      const tx = db.transaction("songs", mode);
      const request = operation(tx.objectStore("songs"));
      tx.oncomplete = () => resolve(request.result);
      tx.onabort = () => reject(tx.error);
    });
  }
  return {
    async match(key) {
      const song = await transaction("readonly", (store) => store.get(key));
      if (song)
        return new Response(song.data, {
          headers: { "Content-Type": song.type },
        });
    },
    async put(key, response) {
      const type = response.headers.get("Content-Type") || "audio/mpeg";
      const data = await response.arrayBuffer();
      return transaction("readwrite", (store) =>
        store.put({ data, type }, key),
      );
    },
    delete: (key) => transaction("readwrite", (store) => store.delete(key)),
  };
}
const cache = macFilter
  ? await macOfflineStore()
  : await caches.open("cadence-offline");
const key = (t) => new URL("offline/" + t.id, location.href).href;

const diskIds = new Set();
for (const item of disk?.entries || []) {
  if (/^[0-6]$/.test(item.id) && !find(item.id)) continue;
  diskIds.add(item.id);
  // A new browser profile can still see and play the files on this computer.
  let track = find(item.id);
  if (!track) {
    track = { ...make(item.title), id: item.id, local: true };
    tracks.push(track);
  }
  applyTags(track, item, false);
}
for (const t of tracks)
  t.offline = t.scanned || isEmbedded(t) ? false : diskIds.has(t.id) || !!(await cache.match(key(t)));

function applyTags(track, tags, useTitle) {
  if (useTitle && tags.title) track.title = tags.title;
  for (const field of ["album", "artist", "duration", "cover"])
    if (tags[field]) track[field] = tags[field];
}

let scanning = false;
let sourceFilter = "all";
let localMatches = new Map();
const failedVideos = new Set();
async function rescan(manual = false) {
  if (scanning || !disk) return;
  scanning = true;
  if (manual) toast("Scanning the music folder…");
  try {
    const { files, skipped } = await disk.scan();
    const byId = new Map(tracks.filter(t => t.scanned).map(t => [t.id, t]));
    for (const entry of files) {
      let track = byId.get(entry.id);
      if (!track) {
        track = { ...make(entry.title), id: entry.id, local: true, scanned: true };
        tracks.push(track);
      }
      Object.assign(track, { title: entry.title, artist: entry.artist || "Local file",
        album: entry.album || "Music folder", duration: entry.duration, cover: entry.cover,
        offline: true });
      byId.delete(entry.id);
    }
    // Retain favorites and playlist positions if a drive is disconnected.
    for (const missing of byId.values()) missing.offline = false;
    render();
    if (manual || skipped)
      toast(files.length + " songs in Music folder" + (skipped ? " • " + skipped + " skipped" : ""));
  } catch (error) {
    toast(error.message || "Could not scan the music folder.");
  } finally {
    scanning = false;
  }
}

async function offlineCopy(t) {
  if (t.scanned && disk) return disk.readSong(t);
  const cached = await cache.match(key(t));
  if (cached || !diskIds.has(t.id)) return cached;
  return disk.read(t);
}

async function removeCopy(t) {
  if (diskIds.has(t.id)) {
    await disk.remove(t);
    diskIds.delete(t.id);
  }
  await cache.delete(key(t));
  t.offline = false;
}
function toast(s, track) {
  const o = $("output");
  o.textContent = s;
  if (track)
    button(o, icon("play") + "Play now", () => {
      o.hidden = true;
      playList([track]);
    });
  o.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (o.hidden = true), 4500);
}
function button(parent, html, fn, title = "", cls = "") {
  const b = document.createElement("button");
  b.innerHTML = html;
  b.title = title;
  b.className = cls;
  b.onclick = fn;
  parent.append(b);
  return b;
}
function go(p) {
  cancelLookup();
  page = p;
  sourceFilter = "all";
  showConverter(false);
  id("search").value = "";
  render();
  window.scrollTo(0, 0);
}
function showConverter(open) {
  id("collection").hidden = open;
  id("converter").hidden = !open;
}
function openConverter() {
  cancelLookup();
  refreshConverter();
  showConverter(true);
  id("search").value = "";
  render();
  window.scrollTo(0, 0);
  id("openConverter").focus({ preventScroll: true });
}
function song(t, label = "") {
  return (
    '<img loading="lazy" alt="" src="' +
    artwork(t) +
    '"><b>' +
    esc(t.customTitle ? t.title : t.recordingTitle || t.title) +
    "<em>" +
    (label ? '<span class="compactSource">' + esc(label) + ' · </span>' : '') +
    esc(t.customTitle ? t.artist : t.recordingArtist || t.artist) +
    "</em></b>"
  );
}
function heart(el, t) {
  button(
    el,
    icon("heart"),
    () => {
      t.liked = !t.liked;
      save();
      render();
    },
    t.liked ? "Unlike" : "Like",
    t.liked ? "liked" : "",
  );
}
function searchLibrary(query) {
  const playlists = lists.filter((l) => normalizedTitle(l.name).includes(query));
  const words = query.split(" ");
  const songs = tracks.filter(t => {
    if (t.scanned && !t.offline) return false;
    const text = normalizedTitle([t.title, t.album, t.artist, t.searchTitle,
      t.chartTitle, t.chartArtist, t.recordingTitle, t.recordingArtist, t.soundtrack].join(" "));
    return words.every(word => text.includes(word));
  });
  const preview = !songs.length && playlists.length === 1 ? playlists[0] : null;
  return { playlists, songs, preview };
}
// One selection rule for the source badges, playback, search and direct check.
// Manual choices remain references so moving an album never changes playlist order.
function indexLocalRecordings() {
  const byCredit = new Map(), byVideo = new Map(), byId = new Map();
  const pair = (title, artist) => JSON.stringify([normalizedTitle(title), normalizedTitle(artist)]);
  for (const t of tracks) {
    if (!t.offline || isEmbedded(t)) continue;
    byId.set(t.id, t);
    if (t.local && t.linkedVideoId) byVideo.set(t.linkedVideoId, t);
    if (!normalizedTitle(t.title)) continue;
    const add = (title, artist) => {
      const key = pair(title, artist);
      if (byCredit.get(key) !== t) byCredit.set(key, byCredit.has(key) ? null : t);
    };
    if (t.artist === "Local file") {
      // Only accept a two-part filename when tags are absent.
      const parts = t.title.split(/\s+[-–—]\s+/);
      if (parts.length === 2 && parts.every(p => normalizedTitle(p))) {
        add(parts[0], parts[1]);
        add(parts[1], parts[0]);
      }
    } else if (normalizedTitle(t.artist)) add(t.title, t.artist);
  }
  const result = new Map(byId);
  for (const t of tracks) {
    if (!t.videoId) continue;
    const chosen = t.audioId ? byId.get(t.audioId) : byVideo.get(t.videoId);
    if (chosen) result.set(t.id, chosen);
    if (chosen || t.audioId) continue;
    const file = byCredit.get(pair(...recordingCredits(t)));
    if (!file) continue;
    if (t.soundtrack && /piano collections/i.test(t.soundtrack) !== /piano collections/i.test(file.album))
      continue;
    if (t.duration && file.duration && (file.duration < t.duration * .8 || file.duration > t.duration * 1.25))
      continue;
    result.set(t.id, file);
  }
  return result;
}

// The CSV contains unverified track identifiers, never media or arbitrary URLs.
// Only materialize an alternative when the listener explicitly chooses it.
function hasSpotifyMatch(t) {
  return t.videoId && /^[a-zA-Z0-9]{22}$/.test(t.spotifyId || "");
}

function spotifyVersion(t) {
  const spotifyUri = "spotify:track:" + t.spotifyId;
  const existing = tracks.find(track => track.spotifyUri === spotifyUri);
  if (existing) return existing;
  const [title, artist] = recordingCredits(t);
  const track = {
    ...make(title || t.title, "https://open.spotify.com/track/" + t.spotifyId),
    spotifyUri, artist: artist || "Spotify", album: t.soundtrack || "Spotify",
  };
  tracks.push(track);
  return track;
}

function offerSpotifyPlaylist(items) {
  const name = page.name + " · Spotify";
  modal("Spotify matches");
  const note = document.createElement("p");
  note.textContent = items.length + " suggested track links in playlist order. " +
    "Open a separate Cadence playlist to try them in the Spotify player. " +
    "Some versions may differ or only play a preview. This won’t change your Spotify account.";
  dialog.append(note);
  action("Open Spotify playlist", () => {
    const ids = items.map(t => spotifyVersion(t).id);
    let list = lists.find(l => l.name === name && l.ids.length === ids.length &&
      l.ids.every((key, i) => key === ids[i]));
    if (!list) {
      list = {name, ids, art: page.art};
      lists.push(list);
      save();
    }
    selectIfIdle(find(ids[0]));
    go(list);
  }, "music");
}

function showSources(items) {
  const videos = items.filter(t => t.videoId);
  const local = items.filter(t => localMatches.has(t.id));
  const links = videos.filter(t => !localMatches.has(t.id));
  id("sources").hidden = !videos.length && sourceFilter === "all";
  if (id("sources").hidden) return items;
  const alternate = videos.filter(hasSpotifyMatch);
  const spotify = id("spotifyMatches");
  spotify.hidden = !alternate.length || !page.ids || !!id("search").value || sourceFilter === "local";
  spotify.querySelector("span").textContent = alternate.length;
  spotify.onclick = () => offerSpotifyPlaylist(alternate);
  const counts = {all: items.length, local: local.length, youtube: links.length};
  for (const tab of id("sourceTabs").children) {
    tab.setAttribute("aria-pressed", tab.dataset.source === sourceFilter);
    tab.querySelector("span").textContent = counts[tab.dataset.source];
  }
  id("sourceHint").textContent = sourceFilter === "local"
    ? "Play and Shuffle use only files on this device."
    : "Cadence uses your file when matched. Other links need YouTube and may not play here.";
  id("matchMusic").hidden = !disk;
  return sourceFilter === "local" ? local : sourceFilter === "youtube" ? links : items;
}

for (const tab of id("sourceTabs").children) tab.onclick = () => {
  sourceFilter = tab.dataset.source;
  render();
};
id("matchMusic").onclick = () => purchasedMusic(true);

function sourceName(t) {
  if (localMatches.has(t.id)) return "Local";
  if (t.audioId || t.scanned) return "File missing";
  if (failedVideos.has(t.videoId)) return "YouTube error";
  if (t.videoId || t.playlistId) return "YouTube";
  if (t.spotifyUri) return "Spotify";
  if (t.seed) return "Built-in";
  return t.catalog ? "Catalog" : "Link";
}

function render() {
  const converting = !id("converter").hidden;
  for (const n of ["library", "lists", "tracks", "current"])
    id(n).replaceChildren();
  for (const [name, i] of [
    ["All Songs", "music"],
    ["Favorites", "heart"],
    ...(disk ? [["Music folder", "music"]] : []),
    ["Downloads", "arrow-down-to-line"],
  ])
    button(
      id("library"),
      icon(i) + name,
      () => go(name),
      "",
      !converting && page === name ? "active" : "",
    );
  const tab = button(
    id("library"),
    icon("convert") + "Converter",
    openConverter,
    "Extract audio",
    converting ? "active" : "",
  );
  tab.id = "openConverter";
  tab.setAttribute("aria-controls", "converter");
  if (converting) tab.setAttribute("aria-current", "page");
  lists.forEach((l) =>
    button(
      id("lists"),
      '<img alt="" src="' +
        art(l.art) +
        '">' +
        '<span class="list-name">' +
        esc(l.name) +
        "</span>",
      () => go(l),
      "",
      !converting && page === l ? "active" : "",
    ),
  );
  const q = normalizedTitle(id("search").value);
  id("songTools").hidden = !q;
  const matches = id("playlistMatches");
  matches.replaceChildren();
  const results = q ? searchLibrary(q) : null;
  const matchingLists = sourceFilter === "local" ? [] : results?.playlists || [];
  matches.hidden = !matchingLists.length;
  for (const list of matchingLists) {
    const row = document.createElement("div");
    button(row, icon("list-end") + esc(list.name), () => go(list), "Open " + list.name);
    const play = button(row, icon("play") + "Play", () => playPlaylist(list),
      "Play playlist " + list.name);
    play.disabled = !list.ids.length;
    matches.append(row);
  }
  const location = id("downloadFolder");
  location.hidden = !!q || !["Downloads", "Music folder"].includes(page);
  if (!location.hidden && page === "Music folder") {
    location.textContent = "Scanned on launch · " + disk.music;
    button(location, "Rescan", () => rescan(true));
    button(location, "Import folder", () => importFolder());
  } else if (!location.hidden) {
    location.textContent = disk
      ? "MP3 folder · " + disk.folder
      : "Browser storage · Open Cadence with its local server to save MP3 files to disk.";
    if (disk?.reveal)
      button(location, "Show in Finder", () =>
        disk.reveal().catch((err) => toast(err.message)));
  }
  view = q
    ? results.preview ? results.preview.ids.map(find) : results.songs
    : page.ids
      ? page.ids.map(find)
      : tracks.filter((t) =>
          page === "Music folder" ? t.scanned && t.offline :
          page === "Favorites"
            ? t.liked
            : page === "Downloads"
              ? t.offline && !t.scanned
              : !t.scanned || t.offline,
        );
  localMatches = indexLocalRecordings();
  // A search for a song can return both the playlist link and its audio file.
  // Keep the local copy in Downloads, but don't queue it twice in search.
  if (q && !results.preview) {
    const files = new Set(view.filter(t => t.videoId).map(t => localMatches.get(t.id)));
    view = view.filter(t => !files.has(t));
  }
  view = showSources(view);
  const showSource = !id("sources").hidden;
  const welcome = !converting && !q && page === "All Songs" && !view.length;
  id("welcome").hidden = !welcome;
  id("collection").classList.toggle("searching", !!q);
  id("collection").classList.toggle("empty", welcome ||
    (!!q && !view.length && !matchingLists.length && !showSource));
  $("h1").textContent = q ? "In your library" : page.name || page;
  scheduleSearch(q && sourceFilter === "all" ? id("search").value.trim() : "");
  id("kind").textContent = q ? "Search" : page.ids ? "Playlist" : "Library";
  id("cover").src = view[0]?.cover && !q ? artwork(view[0]) : art(q ? 7 : (page.art ?? 4));
  const videoList = view.length > 0 && view.every(t => t.videoId);
  const unit = videoList && sourceFilter !== "local" ? "link" : "song";
  const duration = view.every(t => t.duration) ? view.reduce((sum, t) => sum + t.duration, 0) : 0;
  const time = duration >= 3600
    ? Math.floor(duration / 3600) + " h " + Math.floor(duration % 3600 / 60) + " min"
    : fmt(duration);
  id("meta").textContent = view.length === 1 && view[0].playlistId
    ? "YouTube playlist • Load on play"
    : view.length + " " + unit + (view.length === 1 ? "" : "s")
      + (duration ? " • " + time + (videoList ? " listed" : " total") : "");
  if (view.length && view.every(t => t.spotifyUri))
    id("meta").textContent = view.length + " Spotify " + (view.length === 1 ? "link" : "links") +
      " • Previews may apply";
  if (matchingLists.length) {
    const count = matchingLists.length;
    id("meta").textContent = count + (count === 1 ? " playlist" : " playlists")
      + " • " + id("meta").textContent;
  }
  $(".heading .album").textContent = showSource ? "Playback" : page === "Downloads" && !q ? "Storage" : "Album";
  id("playAll").disabled = id("shuffle").disabled = !view.length;
  if (!view.length)
    id("tracks").innerHTML = sourceFilter === "local"
      ? "<p>No matching files here yet. Add local music or select All to connect a file to a song.</p>"
      : sourceFilter === "youtube" ? "<p>All video links have local matches.</p>" : q
      ? "<p>No matching songs in your library.</p>"
      : page === "Music folder"
        ? "<p>Place music files in the folder above, then select Rescan. Import folder copies music into Downloads.</p>"
      : page === "Downloads"
        ? "<p>Choose Download MP3 from a song’s menu to listen offline.</p>"
        : "<p>No songs here yet.</p>";
  view.forEach((t, i) => {
    const r = document.createElement("div");
    const active = current === t || (currentEntry === t && localMatches.get(t.id) === current);
    r.className = "row" + (active ? " active" : "");
    r.innerHTML =
      "<span>" + (active ? icon("audio-lines") : i + 1) + "</span>";
    const label = showSource ? sourceName(t) : "";
    const play = button(r, song(t, label), () => playList(view, i), "Play " + t.title, "song");
    if (showSource) play.setAttribute("aria-label",
      "Play " + (t.recordingTitle || t.title) + " · " + (t.recordingArtist || t.artist) + " · " + label);
    if (showSource && t.videoId) {
      const choice = button(r, icon(localMatches.has(t.id) ? "music" : "link") + esc(label),
        () => chooseSource(t), "Playback options for " + t.title, "album trackSource");
      choice.classList.toggle("onDevice", localMatches.has(t.id));
      choice.setAttribute("aria-haspopup", "dialog");
      choice.setAttribute("aria-label", label + " · Playback options for " + (t.recordingTitle || t.title));
    } else {
      const album = document.createElement("span");
      album.className = "album";
      album.textContent = showSource ? label : t.scanned && !t.offline ? "File unavailable" : page === "Downloads" && !q
        ? diskIds.has(t.id) ? "MP3 on disk" : "Browser copy"
        : t.album;
      r.append(album);
    }
    heart(r, t);
    const time = document.createElement("span");
    time.textContent = fmt(t.duration);
    r.append(time);
    button(r, icon("ellipsis"), () => menu(t), "Options for " + t.title);
    id("tracks").append(r);
  });
  current ||= tracks[0];
  if (current) {
    id("current").innerHTML = song(current);
    heart(id("current"), current);
  } else {
    id("current").innerHTML = icon("music") + "Nothing playing";
  }
  syncControls();
}
function playPlaylist(list) {
  go(list);
  playList(view);
}
function playList(arr, i = 0) {
  if (!arr.length) return toast("Add a song first");
  // Snapshot the local queue so a later rescan cannot fall through to a player.
  if (sourceFilter === "local" && arr.every(t => localMatches.has(t.id)))
    arr = arr.map(t => localMatches.get(t.id));
  queue = arr.slice(i + 1);
  start(arr[i]);
}
let request,
  player,
  clock,
  loading = false;
function syncControls() {
  id("volume").disabled = id("mute").disabled = !!player && !!current?.spotifyUri;
  id("toggle").disabled = id("seek").disabled = !current || !!player?.manual;
  const paused = player ? player.paused : audio.paused;
  id("toggle").innerHTML = icon(paused ? "play" : "pause");
  id("toggle").title = loading ? "Cancel loading" : paused ? "Play" : "Pause";
  id("toggle").classList.toggle("loading", loading);
  id("total").textContent = fmt(player?.duration || current?.duration);
  if (loading) id("current").querySelector("em").textContent = "Loading audio…";
  if (player) panel.update(current);
}

function release() {
  cancelLookup();
  serial++;
  request?.abort();
  request = null;
  loading = false;
  clearInterval(clock);
  player?.destroy();
  player = null;
  panel.clear();
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  if (objectURL) URL.revokeObjectURL(objectURL);
  objectURL = null;
  playingBlob = null;
  showTime();
}
function stop() {
  release();
  render();
}
function finish() {
  if (queue.length) start(queue.shift());
  else stop();
}
// A link is a lookup key. Only the user's saved export supplies audio.
function savedVideo(videoId) {
  if (!videoId) return null;
  return tracks.findLast((t) => t.local && t.offline && t.linkedVideoId === videoId);
}
const panel = setupVideoPanel({
  savedVideo,
  play: playVideoLink,
  stopVideo: () => {
    if (player) stop();
  },
  source,
});
const refreshConverter = setupConverter({
  savedVideo,
  source,
  playVideo: playVideoLink,
  playTrack: (track) => playList([track]),
  async saveTrack(title, blob, artist, videoId, bitrate) {
    const track = make(title);
    if (artist) track.artist = artist;
    if (videoId) {
      track.linkedVideoId = videoId;
      track.mp3Bitrate = bitrate;
    }
    track.local = true;
    await store(track, blob);
    tracks.push(track);
    try {
      save();
    } catch (error) {
      tracks.splice(tracks.indexOf(track), 1);
      await removeCopy(track);
      throw error;
    }
    selectIfIdle(track);
    render();
    return track;
  },
});
if (["127.0.0.1", "localhost"].includes(location.hostname)) {
  await setupFilter(modal);
}
id("retryVideo").onclick = () => start(current, false, null, true);
id("skipVideo").onclick = () => id("next").click();
id("connectVideo").onclick = () => replaceVideo(null, current, true);
id("videoQueue").onclick = () => enqueue(current);
id("videoSave").onclick = () => choosePlaylist(current);
id("videoLibrary").onclick = () => {
  modal("Saved links");
  const videos = tracks.filter(isEmbedded);
  if (!videos.length) {
    dialog.insertAdjacentHTML(
      "beforeend",
      "<p>Links you play here will appear in this list.</p>",
    );
  }
  for (const video of videos) action(video.title, () => start(video), "play");
};

function openLinkedPlaylist(entry) {
  // Reuse the expanded list as well as playlists still awaiting their first play.
  let list = lists.find(l => l.playlistId === entry.playlistId);
  if (!list?.ids.length) {
    let track = tracks.find(t => t.playlistId === entry.playlistId);
    if (!track) {
      track = { ...make(entry.title, entry.url), ...entry };
      tracks.push(track);
    }
    if (!list) {
      list = { name: entry.title, playlistId: entry.playlistId, art: track.art };
      lists.push(list);
    }
    list.ids = [track.id];
    save();
  }
  selectIfIdle(find(list.ids[0]));
  go(list);
  return list;
}

function playVideoLink(entry) {
  if (entry.playlistId) {
    const list = openLinkedPlaylist(entry);
    playList(list.ids.map(find));
    return;
  }
  let track = tracks.find(t => t.url === entry.url && isEmbedded(t));
  const local = localMatches.get(track?.id) || (!track?.audioId && savedVideo(entry.videoId));
  if (local) {
    start(local);
    toast("Playing your saved MP3");
    return;
  }
  if (!track) {
    track = { ...make(entry.title, entry.url), ...entry };
    tracks.push(track);
    save();
  } else if (entry.customTitle) {
    Object.assign(track, { title: entry.title, artist: entry.artist, customTitle: true });
    save();
  }
  start(track);
}
window.addEventListener("pagehide", release);
window.addEventListener("pageshow", (e) => {
  if (e.persisted) render();
});

// An imported YouTube playlist starts as one reference. Once playback begins,
// the official player may provide the ordered IDs without needing an API key.
function expandPlaylist(group, ids) {
  if (
    !group.playlistId ||
    !ids.length ||
    ids.length > 300 ||
    !ids.every((v) => /^[\w-]{11}$/.test(v))
  )
    return [];
  const items = ids.map((videoId, i) => ({
    ...make(
      "YouTube · " + videoId,
      "https://www.youtube.com/watch?v=" + videoId,
    ),
    artist: "YouTube",
    videoId,
    art: (i % 7) + 1,
    album: group.title,
  }));
  const index = tracks.indexOf(group);
  if (index < 0) return [];
  items[0].id = group.id;
  items[0].liked = group.liked;
  tracks.splice(index, 1, ...items);
  queue = queue.flatMap((entry) => (entry === group ? items : [entry]));
  past = past.map((entry) => (entry === group ? items[0] : entry));
  for (const list of lists) {
    const at = list.ids.indexOf(group.id);
    if (at !== -1) list.ids.splice(at, 1, ...items.map((t) => t.id));
  }
  current = items[0];
  save();
  render();
  return items;
}

function openVideo(t, token) {
  panel.open(t);
  if (t.spotifyUri) {
    player = createSpotifyPlayer(id("video"), t, {
      onState: syncControls,
      onEnd: finish,
      onFallback() {
        panel.manual();
        syncControls();
      },
    });
    syncControls();
    clock = setInterval(showTime, 300);
    return;
  }
  let items = [];
  player = createPlayer(id("video"), t, {
    onPlaylist(ids) {
      if (token === serial) items = expandPlaylist(t, ids);
    },
    onState() {
      if (token !== serial || !player) return;
      const info = player.info;
      const item =
        items.find((entry) => entry.videoId === info.video_id) || current;
      if (item.videoId && item.videoId === info.video_id) {
        current = item;
        if (info.title && !item.customTitle) item.title = info.title;
        if (info.author && !item.customTitle) item.artist = info.author;
        if (Number.isFinite(player.duration) && player.duration > 0)
          item.duration = player.duration;
        save();
        render();
      }
      syncControls();
    },
    onEnd() {
      if (token === serial) finish();
    },
    onError(message) {
      if (token !== serial) return;
      const index = items.indexOf(current);
      if (index >= 0) queue.unshift(...items.slice(index + 1));
      if (current.videoId) failedVideos.add(current.videoId);
      stop();
      panel.error(message + (queue.length ? " Press Next to skip this entry." : ""), current, queue.length);
    },
  });
  player.volume(audio.volume, audio.muted);
  clock = setInterval(showTime, 300);
}

async function start(t, remember = true, prepared = null, useVideo = false) {
  const entry = t;
  if (t.videoId && !useVideo) {
    const local = localMatches.get(t.id);
    if (local) t = local;
    else if (t.audioId) return chooseSource(t);
  }
  if (t.videoId) failedVideos.delete(t.videoId);
  if (!isEmbedded(t) && !id("videoDetails").hidden) id("closeVideo").click();
  $("output").hidden = true;
  if (remember && current && current !== t) past.push(current);
  release();
  const token = serial;
  current = t;
  currentEntry = entry;
  if (isEmbedded(t)) {
    render();
    openVideo(t, token);
    return;
  }
  request = new AbortController();
  const { signal } = request;
  loading = !!t.scanned || (!!t.url && !t.offline && !prepared);
  render();
  try {
    const cached = t.offline ? await offlineCopy(t) : null;
    let blob = prepared || (cached && await cached.blob());
    if (!blob && t.catalog) blob = await catalogAudio(t, signal);
    else if (!blob && t.seed) blob = demo(t.seed);
    else if (!blob && t.url) blob = await loadAudio(t.url, signal);
    if (token !== serial) return;
    if (!blob && !t.url)
      throw new LinkError(t.scanned ? "File unavailable. Check the music folder and rescan."
        : "Local copy missing. Import the file again.");
    playingBlob = blob;
    audio.src = blob ? (objectURL = URL.createObjectURL(blob)) : t.url;
    loading = false;
    render();
    await audio.play();
  } catch (err) {
    if (token !== serial) return;
    if (err.name === "NotAllowedError") {
      toast("Press Play to start the prepared song.");
      return;
    }
    stop();
    toast(
      err instanceof LinkError
        ? err.message
        : "Cannot play this source. Check the link or media format.",
    );
  }
}
function shuffle(arr) {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}
id("playAll").onclick = () => playList(view);
id("shuffle").onclick = () => playList(shuffle(view));
id("random").onclick = () => {
  queue = shuffle(queue.length ? queue : view.filter((t) => t !== current));
  toast("Shuffled " + queue.length + " upcoming songs");
};
id("toggle").onclick = () => {
  if (player) return player.toggle();
  if (loading) return stop();
  if (!audio.src) {
    if (sourceFilter === "local") return playList(view, Math.max(0, view.indexOf(current)));
    if (queue.length) return start(current);
    return playList(
      view.includes(current) ? view : [current],
      Math.max(0, view.indexOf(current)),
    );
  }
  if (audio.paused) audio.play().catch(() => start(current));
  else audio.pause();
};
id("next").onclick = () => {
  if (player?.next?.()) return;
  if (queue.length) return start(queue.shift());
  if (!player && !loading && !audio.src && view.length > 1)
    return playList(view, 1);
  toast("Queue is empty");
};
audio.onended = finish;
id("prev").onclick = () => {
  if (player && player.time <= 3 && player.previous?.()) return;
  if ((player?.time ?? audio.currentTime) > 3 || !past.length) {
    if (player) player.seek(0);
    else audio.currentTime = 0;
  } else {
    queue.unshift(current);
    start(past.pop(), false);
  }
};
audio.onplay = audio.onpause = syncControls;
audio.onloadedmetadata = () => {
  if (current && Number.isFinite(audio.duration)) {
    current.duration = audio.duration;
    save();
    render();
  }
};
function paint(el) {
  el.style.setProperty("--p", el.value + "%");
}
function showTime() {
  const time = player?.time ?? audio.currentTime;
  const duration = player?.duration ?? audio.duration;
  id("elapsed").textContent = time ? fmt(time) : "0:00";
  id("seek").value = duration ? (100 * time) / duration : 0;
  paint(id("seek"));
}
audio.ontimeupdate = showTime;
id("seek").oninput = (e) => {
  const progress = e.target.value / 100;
  if (player) player.seek(player.duration * progress);
  else if (isFinite(audio.duration))
    audio.currentTime = audio.duration * progress;
};
id("volume").oninput = () => {
  audio.volume = id("volume").value / 100;
  player?.volume?.(audio.volume, audio.muted);
  paint(id("volume"));
};
id("volume").oninput();
id("mute").onclick = () => {
  audio.muted = !audio.muted;
  player?.volume?.(audio.volume, audio.muted);
  id("mute").innerHTML = icon(audio.muted ? "volume-x" : "volume-2");
};
let lookup;
function cancelLookup() {
  lookup?.abort();
  lookup = null;
  id("songNotice").textContent = "";
  id("findSong").removeAttribute("aria-busy");
}

function normalizedTitle(title) {
  return title.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

async function catalogRequest(route, title, signal, selection, catalog) {
  const response = await fetch("./api/" + route, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, selection, catalog }),
    cache: "no-store",
    redirect: "error",
    signal,
  });
  const mime = route === "song" ? "audio/mpeg" : "application/json";
  if (!response.ok || !response.headers.get("Content-Type")?.startsWith(mime)) {
    const detail = await response.json().catch(() => ({}));
    throw new LinkError(detail.error || "Start the Cadence server to use song search.");
  }
  return response;
}

function savedRecording(url) {
  return tracks.find((t) => t.catalog && t.offline && t.url === url);
}

async function fetchRecording(title, signal, selection) {
  const response = await catalogRequest("song", title, signal, selection);
  const item = JSON.parse(response.headers.get("X-Cadence-Song"));
  if (!item?.url || (selection && selection !== item.url))
    throw new LinkError("The recording changed. Search again.");
  const mp3 = await response.blob();
  signal?.throwIfAborted();
  const previous = tracks.find((t) => t.catalog && t.url === item.url);
  const track = previous || {
    ...make(item.title, item.url),
    artist: item.artist || "Wikimedia Commons",
    album: (item.excerpt ? "Excerpt · " : "") + (item.album || item.catalog || item.license),
    catalog: true,
    searchTitle: title,
  };
  return { track, mp3 };
}

async function catalogAudio(track, signal) {
  if (track === current && playingBlob) return playingBlob;
  return (await fetchRecording(track.searchTitle || track.title, signal, track.url)).mp3;
}

async function useRecording(title, signal, selection, download) {
  const previous = selection && tracks.find((t) => t.catalog && t.url === selection);
  if (previous?.offline) return { track: previous };
  const { track, mp3 } = previous
    ? { track: previous, mp3: await catalogAudio(previous, signal) }
    : await fetchRecording(title, signal, selection);
  signal.throwIfAborted();
  const isNew = !find(track.id);
  if (download && !track.offline) {
    await store(track, mp3);
    try {
      signal.throwIfAborted();
      if (isNew) tracks.push(track);
      save();
    } catch (error) {
      if (isNew && tracks.at(-1) === track) tracks.pop();
      await removeCopy(track);
      throw error;
    }
  } else if (isNew) {
    tracks.push(track);
    save();
  }
  return { track, mp3 };
}

// The main field searches the bundled indexes only. Typing never sends a
// title to a third-party service or starts a transfer of audio.
let searchSession;
function scheduleSearch(title) {
  if (title.includes("://") || normalizedTitle(title).length < 2) title = "";
  if ((searchSession?.title || "") === title) {
    searchSession?.updates.forEach(update => update());
    return;
  }
  clearTimeout(searchSession?.timer);
  searchSession?.controller.abort();
  searchSession = null;
  const container = id("discovery");
  container.replaceChildren();
  container.hidden = !title;
  if (!title) return;
  container.textContent = "Searching recordings…";
  // Surface short lists of personal matches before the catalog.
  const localFirst = view.length <= 3 && (view.some(t => t.offline) || !id("playlistMatches").hidden);
  if (localFirst) id("collection").after(container);
  else id("collection").before(container);
  const session = { title, controller: new AbortController(), updates: [] };
  searchSession = session;
  session.timer = setTimeout(() => searchChoices(session), 200);
}

function searchChoices(session) {
  clearTimeout(session.timer);
  const { title, controller: { signal } } = session;
  async function read(route, catalog) {
    const result = await catalogRequest(route, title, signal, undefined, catalog);
    return result.json();
  }
  session.results ||= Promise.allSettled([read("recordings", "Indexed"), read("popular")])
    .then(([free, charts]) => {
      if (signal.aborted) return;
      const recordings = free.value?.recordings || [];
      const songs = charts.value?.songs || [];
      const release = soundtrackRelease(title);
      const incomplete = !!(free.reason || charts.reason);
      showChoices(session, recordings, songs, release, incomplete);
      return { recordings, songs, release, incomplete };
    });
  return session.results;
}

function showChoices(session, recordings, songs, release, incomplete) {
  const { title, controller: { signal } } = session;
  const container = id("discovery");
  container.replaceChildren();
  container.hidden = false;
  function group(text) {
    const heading = document.createElement("h2");
    heading.textContent = text;
    const list = document.createElement("ul");
    list.className = "recordingList";
    container.append(heading, list);
    return list;
  }
  function message(text) {
    const p = document.createElement("p");
    p.textContent = text;
    container.append(p);
  }
  function listing(list, title, subtitle) {
    const row = document.createElement("li");
    row.innerHTML = "<div><b>" + esc(title) + "</b><span>" + esc(subtitle) + "</span></div>";
    const actions = document.createElement("div");
    actions.className = "recordingActions";
    row.append(actions);
    list.append(row);
    return actions;
  }
  const status = id("songNotice");
  if (incomplete) message("Some search results are unavailable. Your local library still works.");
  if (recordings.length) {
    const results = group("Free recordings");
    const busy = pending => {
      session.busy = pending;
      for (const control of results.querySelectorAll("button")) control.disabled = pending;
      results.setAttribute("aria-busy", String(pending));
    };
    const report = error => {
      if (!signal.aborted) status.textContent = error instanceof LinkError
        ? error.message : "Could not load this recording. Check your connection and storage.";
    };
    for (const item of recordings) {
      const match = showMatch(item, title, { results, status, signal, busy, report, inline: true });
      session.updates.push(match.update);
      if (recordings.length === 1) session.play = match.play;
    }
  }
  if (release) {
    const actions = listing(group("Soundtrack"), release[0], "Import an album you own to play it here.");
    const link = document.createElement("a");
    link.href = release[1];
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.innerHTML = "View release " + icon("external-link");
    actions.append(link);
    if (disk) button(actions, icon("plus") + "Import album", () => importFolder());
  }
  if (songs.length) {
    const results = group("Chart listings");
    const exact = songs.filter(s => normalizedTitle(s.title) === normalizedTitle(title));
    for (const item of (exact.length ? exact : songs).slice(0, 4)) {
      const match = chartMatch(item);
      const actions = listing(results, item.title, item.artist + (match?.offline
        ? " · In your library" : " · No MP3 included"));
      if (match?.offline) {
        button(actions, icon("play") + "Play", () => playList([match]));
      } else {
        button(actions, "Find release", () => findPurchase(item));
        button(actions, icon("plus") + "Add file", () => addRecording(item));
      }
    }
  }
  if (!recordings.length && !songs.length && !release && !incomplete) {
    message("No matches in the built-in catalogs. Try More recordings to search online.");
    button(container, "Find a release", () => findPurchase());
  }
}

id("findSong").onsubmit = async (event) => {
  event.preventDefault();
  const title = id("search").value.trim();
  const query = normalizedTitle(title);
  if (!query || lookup || searchSession?.busy) return;
  if (sourceFilter === "local") {
    if (view.length) return playList(view);
    id("songNotice").textContent = "No local matches. Select All to use a link.";
    return;
  }
  if (/^https?:\/\//i.test(title)) {
    lookup = new AbortController();
    const { signal } = lookup;
    id("findSong").setAttribute("aria-busy", "true");
    id("songNotice").textContent = "Opening player…";
    try {
      const entry = await resolvePlayerLink(title, signal);
      if (signal.aborted) return;
      cancelLookup();
      queue = [];
      if (!entry.playlistId) go("All Songs");
      playVideoLink(entry);
    } catch (error) {
      if (signal.aborted) return;
      cancelLookup();
      id("songNotice").textContent = error instanceof LinkError
        ? error.message : "Could not open this link.";
    }
    return;
  }
  const playlist = lists.find((l) => normalizedTitle(l.name) === query);
  if (playlist) return playPlaylist(playlist);
  const available = tracks.filter((t) => t.offline || t.seed || t.url);
  const exact = available.filter((t) =>
    [t.title, t.artist + " " + t.title, t.title + " " + t.artist,
      t.recordingTitle || "", t.recordingArtist ? t.recordingTitle + " " + t.recordingArtist : "",
      t.recordingArtist ? t.recordingArtist + " " + t.recordingTitle : "", t.chartTitle || "", t.chartTitle ? t.chartArtist + " " + t.chartTitle : ""]
      .some((name) => normalizedTitle(name) === query));
  const videos = available.filter(t => t.videoId && videoSongTitle(t) === query);
  const local = exact.find((t) => t.offline) || exact.find((t) => localMatches.has(t.id)) || exact[0]
    || (videos.length === 1 && videos[0]);
  if (exact.filter(t => t.offline && !isEmbedded(t)).length > 1) {
    id("songNotice").textContent = "Choose a saved version in your library.";
    return;
  }
  if (local && (local.offline || !local.catalog)) {
    // An immediate Enter on a saved recording needs no catalog request.
    // Leave the search and the current filtered list in place.
    if (searchSession && !searchSession.results) {
      clearTimeout(searchSession.timer);
      id("discovery").hidden = true;
    }
    return playList([local]);
  }
  if (videos.length > 1) {
    id("songNotice").textContent = "Several videos match. Choose a version below.";
    return;
  }
  const { preview } = searchLibrary(query);
  if (preview) return playPlaylist(preview);

  if (!searchSession) {
    if (local) return playList([local]);
    id("songNotice").textContent = "Type at least two characters to search the catalogs.";
    return;
  }
  const choices = await searchChoices(searchSession);
  if (!choices || lookup || title !== id("search").value.trim()) return;
  const { recordings, songs, release, incomplete } = choices;
  const notice = id("songNotice");
  // A shared song name does not establish the artist. Keep the current
  // music playing until the listener picks the recording they meant.
  if (songs.length || release || recordings.length > 1) {
    notice.textContent = recordings.length ? "Choose the artist and recording below." : "";
    return;
  }
  const saved = local || available.find(t => t.searchTitle && normalizedTitle(t.searchTitle) === query);
  if (saved) return playList([saved]);
  if (incomplete) return;
  if (searchSession.play) return searchSession.play();
  lookup = new AbortController();
  const { signal } = lookup;
  id("findSong").setAttribute("aria-busy", "true");
  notice.textContent = "Looking for a free recording…";
  try {
    const { track, mp3 } = await useRecording(title, signal);
    signal.throwIfAborted();
    lookup = null;
    notice.textContent = "";
    queue = [];
    id("findSong").removeAttribute("aria-busy");
    start(track, true, mp3);
  } catch (error) {
    if (signal.aborted) return;
    cancelLookup();
    notice.textContent = error instanceof LinkError
      ? error.message
      : "Could not find or save this recording. Check your connection and storage.";
  }
};
document.addEventListener("keydown", event => {
  if (dialog.open || !(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "f") return;
  event.preventDefault();
  id("search").focus();
  id("search").select();
});

id("search").oninput = () => {
  if (sourceFilter !== "local") sourceFilter = "all";
  cancelLookup();
  showConverter(false);
  render();
};
let modalRequest;
dialog.addEventListener("close", () => {
  // A menu action can reopen the dialog before its old close event arrives.
  if (!dialog.open) modalRequest?.abort();
});
function modal(title) {
  modalRequest?.abort();
  modalRequest = new AbortController();
  dialog.innerHTML = "";
  button(dialog, icon("x"), () => dialog.close(), "Close", "close");
  const h = document.createElement("h2");
  h.textContent = title;
  dialog.append(h);
  if (!dialog.open) dialog.showModal();
}
function action(label, fn, i = "plus") {
  button(dialog, icon(i) + esc(label), () => {
    dialog.close();
    fn();
  });
}
function input(placeholder, type = "text") {
  const el = document.createElement("input");
  el.type = type;
  el.placeholder = placeholder;
  dialog.append(el);
  return el;
}
// Common player titles include a channel prefix or a video-format suffix.
function videoSongTitle(t) {
  const name = normalizedTitle(t.title);
  if (t.customTitle) return name;
  const artist = normalizedTitle(t.artist).replace(/(?: ?vevo| topic)$/, "");
  const title = name.replace(/ (?:official )?(?:music video|audio|video|lyric video|lyrics)$/, "");
  return artist && title.startsWith(artist + " ") ? title.slice(artist.length + 1) : title;
}

// Only match a named artist and title. A shared title alone is ambiguous.
function chartMatch(item) {
  const title = normalizedTitle(item.title);
  const artist = normalizedTitle(item.artist);
  function matches(t) {
    if (t.chartTitle && normalizedTitle(t.chartTitle) === title &&
        normalizedTitle(t.chartArtist) === artist) return true;
    const song = t.videoId ? videoSongTitle(t) : normalizedTitle(t.title);
    const credit = normalizedTitle(t.artist).replace(/(?: ?vevo| topic)$/, "");
    return song === artist + " " + title || (song === title && credit === artist);
  }
  const video = tracks.find(t => t.videoId && matches(t));
  return localMatches.get(video?.id) || tracks.find(t => t.offline && !isEmbedded(t) && matches(t)) || video;
}

async function importAudio(file, title, artist) {
  const t = make(title || file.name.replace(/\.[^.]+$/, ""));
  t.local = true;
  t.customTitle = !!title;
  const mp3 = file.type === "audio/mpeg" && /\.mp3$/i.test(file.name)
    ? file
    : await extract({ file, format: "mp3", number: "1", bitrate: 192 });
  await store(t, mp3);
  if (artist) t.artist = artist;
  return t;
}

function addRecording(item) {
  const file = document.createElement("input");
  file.type = "file";
  file.accept = "audio/*";
  file.onchange = async () => {
    if (!file.files[0]) return;
    if (dialog.open) dialog.close();
    toast("Saving your recording…");
    try {
      const track = await importAudio(file.files[0], item.title, item.artist);
      tracks.push(track);
      save();
      go("Downloads");
      playList([track]);
    } catch (error) {
      toast(error instanceof LinkError ? error.message : "Could not import this recording.");
    }
  };
  file.click();
}

function chooseChartSource(item) {
  modal(item.title);
  const { signal } = modalRequest;
  const help = document.createElement("p");
  help.textContent = item.artist + " · Paste a YouTube video link to play here.";
  dialog.append(help);
  const field = input("YouTube video URL", "url");
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  dialog.append(status);
  const play = button(dialog, icon("play") + "Play YouTube video", async () => {
    play.disabled = true;
    try {
      const entry = await resolvePlayerLink(field.value.trim(), signal);
      if (signal.aborted) return;
      if (!entry.videoId)
        throw new LinkError("Choose one YouTube video without a playlist parameter.");
      dialog.close();
      go("All Songs");
      queue = [];
      playVideoLink({ ...entry, title: item.title, artist: item.artist, customTitle: true });
    } catch (error) {
      if (signal.aborted) return;
      status.textContent = error instanceof LinkError ? error.message : "Could not open this video.";
      play.disabled = false;
    }
  }, "", "primary");
  field.onkeydown = e => { if (e.key === "Enter") play.click(); };
  field.focus();
}

function showMatch(item, title, { results, status, signal, busy, report, inline }) {
  const row = document.createElement("li");
  const info = document.createElement("div");
  const name = document.createElement("a");
  name.textContent = item.title;
  name.title = item.sourcePage ? "View the recording credit and license" : "View recording on Wikimedia Commons";
  name.href = item.sourcePage || "https://commons.wikimedia.org/wiki/" + encodeURIComponent(item.fileName);
  name.target = "_blank";
  name.rel = "noopener noreferrer";
  const details = document.createElement("span");
  const size = item.size < 1048576
    ? Math.ceil(item.size / 1024) + " KB" : (item.size / 1048576).toFixed(1) + " MB";
  const credit = [...new Set([item.artist, item.catalog || "Wikimedia Commons",
    item.excerpt ? "Excerpt" : item.short ? "Short or loop" : null].filter(Boolean))].join(" · ") + " · ";
  info.append(name, details);
  row.append(info);
  const actions = document.createElement("div");
  actions.className = "recordingActions";
  row.append(actions);
  async function choose(download) {
    busy(true);
    status.className = "";
    status.textContent = (download ? "Saving " : "Preparing ") + item.title + "…";
    try {
      const { track, mp3 } = await useRecording(title, signal, item.url, download);
      if (signal.aborted) return;
      if (!download) {
        if (!inline) {
          dialog.close();
          go(track.offline ? "Downloads" : "All Songs");
        }
        queue = [];
        start(track, true, mp3);
        return;
      }
      update();
      render();
      status.textContent = disk ? "MP3 saved to Downloads." : "Saved in this browser.";
    } catch (error) {
      report(error);
    } finally {
      if (!signal.aborted) busy(false);
    }
  }
  const play = button(actions, icon("play") + "Play", () => choose(false));
  play.setAttribute("aria-label", "Play " + item.title);
  const download = button(actions, icon("arrow-down-to-line") + "Download", () => choose(true));
  download.setAttribute("aria-label", "Download " + item.title);
  function update() {
    const saved = !!savedRecording(item.url);
    download.hidden = saved;
    row.classList.toggle("saved", saved);
    details.textContent = credit + item.license + " · " + (saved ? "Downloaded" : size);
  }
  update();
  results.append(row);
  return { update, play: () => choose(false) };
}

function browseRecordings(initial = "") {
  cancelLookup();
  modal("Find recordings");
  let searchTimer, searchRequest;
  const { signal } = modalRequest;
  dialog.insertAdjacentHTML("beforeend", `
    <p id="catalogHint"></p>
    <label id="catalogFilter">Source
      <select id="catalogSource">
        <option value="">All free recordings</option>
        <option>Vocal classics</option>
        <option>Popular songs</option>
        <option>FreePD</option>
        <option>OpenGameArt</option>
        <option>Free Music Archive</option>
        <option>Chosic</option>
        <option>Freesound</option>
        <option>Wikimedia Commons</option>
        <option>librosa</option>
      </select>
    </label>
    <form id="catalogSearch">
      <input type="search" placeholder="Title, artist or genre" aria-label="Recording title" maxlength="160" required />
      <button class="primary">Search</button>
    </form>
    <p id="catalogStatus" role="status"></p>
    <ul id="recordings" class="recordingList"></ul>
  `);
  const form = id("catalogSearch");
  const catalog = id("catalogSource");
  const field = form.querySelector("input");
  const popular = () => catalog.value === "Popular songs";
  const browsable = () => popular() || ["Vocal classics", "Free Music Archive", "Chosic", "Freesound"].includes(catalog.value);
  const status = id("catalogStatus");
  const results = id("recordings");
  const busy = (pending) => {
    for (const control of dialog.querySelectorAll("#catalogSource, #catalogSearch > *, #recordings button"))
      control.disabled = pending;
    results.setAttribute("aria-busy", String(pending));
  };
  function report(error) {
    if (signal.aborted) return;
    status.className = "error";
    status.textContent = error instanceof LinkError
      ? error.message : "Could not load recordings. Check your connection and storage.";
  }
  function showChartSong(item) {
    const row = document.createElement("li");
    const info = document.createElement("div");
    const name = document.createElement("b");
    name.textContent = item.title;
    const credit = document.createElement("span");
    credit.textContent = [item.artist, item.usPeak && "US #" + item.usPeak,
      item.globalPeak && "Spotify Global #" + item.globalPeak,
      ...Object.entries(item.regionalPeaks || {}).map(([region, peak]) => region + " #" + peak),
    ].filter(Boolean).join(" · ");
    info.append(name, credit);
    const actions = document.createElement("div");
    actions.className = "chartActions";
    const match = chartMatch(item);
    if (match) button(actions, icon("play") + (match.offline ? "Play local" : "Play via YouTube"), () => {
      dialog.close();
      go("All Songs");
      playList([match]);
    });
    if (!match?.offline) button(actions, "Add file", () => addRecording(item));
    button(actions, "Link YouTube", () => chooseChartSource(item));
    const more = document.createElement("details");
    more.innerHTML = "<summary>External links</summary>";
    actions.append(more);
    function link(label, href) {
      const a = document.createElement("a");
      a.href = href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = label + " ";
      a.insertAdjacentHTML("beforeend", icon("external-link"));
      more.append(a);
    }
    const term = encodeURIComponent(item.title + " " + item.artist);
    if (item.spotifyId)
      link("Spotify track", "https://open.spotify.com/track/" + item.spotifyId);
    else link("Search Spotify", "https://open.spotify.com/search/" + term);
    link("Search Apple Music", "https://music.apple.com/us/search?term=" + term);
    row.append(info, actions);
    results.append(row);
  }
  form.onsubmit = async (event) => {
    event.preventDefault();
    const title = field.value.trim();
    clearTimeout(searchTimer);
    if ((!title && !browsable()) || field.disabled || signal.aborted) return;
    searchRequest?.abort();
    searchRequest = new AbortController();
    const { signal: querySignal } = searchRequest;
    results.replaceChildren();
    status.className = "";
    status.textContent = popular() ? "Searching charts…" : "Searching for free recordings…";
    results.setAttribute("aria-busy", "true");
    try {
      const response = await catalogRequest(popular() ? "popular" : "recordings",
        title, querySignal, undefined, catalog.value || undefined);
      const { recordings, notice, songs, count } = await response.json();
      if (signal.aborted || querySignal.aborted) return;
      if (songs) {
        status.textContent = !count ? "No chart match. Try another song or artist."
          : count > songs.length ? "Showing " + songs.length + " of " + count + " matches"
          : count + (count === 1 ? " match" : " matches");
        songs.forEach(showChartSong);
        return;
      }
      status.textContent = recordings.length
        ? recordings.length + (recordings.length === 1 ? " recording" : " recordings")
        : "No public-domain or CC0 matches. Try a shorter title.";
      if (notice) status.textContent += " · " + notice;
      let offset = 0;
      function showMore() {
        const end = Math.min(recordings.length, offset + 30);
        while (offset < end) {
          const item = recordings[offset++];
          showMatch(item, title || item.title, { results, status, signal, busy, report });
        }
        if (offset < recordings.length) {
          const next = button(results, "Show more recordings", () => {
            next.remove();
            showMore();
          });
        }
      }
      showMore();
    } catch (error) {
      if (!querySignal.aborted) report(error);
    } finally {
      if (!querySignal.aborted) results.setAttribute("aria-busy", "false");
    }
  };
  field.onkeydown = (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      dialog.close();
    }
  };
  function cancelSearch() {
    clearTimeout(searchTimer);
    searchRequest?.abort();
    results.setAttribute("aria-busy", "false");
  }
  signal.addEventListener("abort", cancelSearch, { once: true });
  field.oninput = () => {
    cancelSearch();
    if (browsable() || field.value.trim().length >= 3)
      searchTimer = setTimeout(() => form.requestSubmit(), 450);
    results.replaceChildren();
    status.textContent = "";
  };
  catalog.onchange = () => {
    cancelSearch();
    results.replaceChildren();
    field.required = !browsable();
    field.placeholder = popular() ? "Song or artist" : "Title, artist or genre";
    dialog.querySelector("h2").textContent = popular() ? "Popular songs" : "Find recordings";
    id("catalogHint").textContent = popular()
      ? "Chart listings have no MP3. Add your own audio file or play a saved match."
      : "Search public-domain and CC0 audio. Play a recording or save a 192 kbps MP3.";
    status.textContent = "";
    field.focus();
    if (field.value.trim() || browsable()) form.requestSubmit();
  };
  field.value = id("search").value.trim();
  catalog.value = initial;
  catalog.onchange();
}
id("browseRecordings").onclick = () => browseRecordings();
id("browsePopular").onclick = () => browseRecordings("Popular songs");

function create(t) {
  modal("New playlist");
  const name = input("Playlist name");
  name.focus();
  const links = document.createElement("textarea");
  links.rows = 4;
  links.placeholder = "Optional • Paste YouTube or Spotify links, one per line";
  links.setAttribute("aria-label", "Playlist links");
  dialog.append(links);
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  dialog.append(status);
  const controller = modalRequest;
  const submit = button(dialog, icon("plus") + "Create playlist", async () => {
    if (!name.value.trim()) {
      status.textContent = "Enter a playlist name.";
      return name.focus();
    }
    const urls = links.value.split(/\r?\n/).map((url) => url.trim()).filter(Boolean);
    if (urls.length > 300) {
      status.textContent = "Paste up to 300 links at a time.";
      return;
    }
    submit.disabled = name.disabled = links.disabled = true;
    const additions = [];
    const ids = new Set(t ? [t.id] : []);
    const byUrl = new Map(tracks.map((track) => [track.url, track]));
    try {
      for (const [index, url] of urls.entries()) {
        status.textContent = `Checking link ${index + 1} of ${urls.length}…`;
        const entry = await resolvePlayerLink(url, controller.signal);
        controller.signal.throwIfAborted();
        if (!byUrl.has(entry.url)) {
          const track = { ...make(entry.title, entry.url), ...entry };
          additions.push(track);
          byUrl.set(track.url, track);
        }
        ids.add(byUrl.get(entry.url).id);
      }
      const list = {
        name: name.value.trim(),
        art: (lists.length % 7) + 1,
        ids: [...ids],
      };
      tracks.push(...additions);
      lists.push(list);
      try {
        save();
      } catch (error) {
        lists.pop();
        tracks.splice(tracks.length - additions.length);
        throw error;
      }
      dialog.close();
      go(list);
    } catch (error) {
      if (controller.signal.aborted) return;
      status.className = "error";
      status.textContent = error instanceof LinkError
        ? status.textContent + " " + error.message
        : "Could not save the playlist. Check your connection and browser storage.";
      submit.disabled = name.disabled = links.disabled = false;
    }
  });
}
// Keep the original playlist intact. Only local files or an indexed recording
// can enter this queue, even if the CSV also contains a player link.
async function checkDirect(list) {
  modal("Direct audio");
  const { signal } = modalRequest;
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  status.textContent = "Checking saved files and recording catalogs…";
  dialog.append(status);
  const items = list.ids.map(find);
  const entries = items.map(recordingCredits);
  const files = items.map(t => localMatches.get(t.id));
  let matches = [], warning = "";
  try {
    const response = await fetch("./api/direct-matches", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({entries}), signal, redirect: "error",
    });
    if (!response.ok) throw new Error();
    matches = (await response.json()).matches;
  } catch {
    warning = " Catalog lookup unavailable. Only local files were checked.";
  }
  if (signal.aborted) return;
  const playable = [];
  items.forEach((t, i) => {
    if (files[i]) playable.push(files[i]);
    else if (matches[i]) {
      const m = matches[i];
      playable.push(savedRecording(m.url) || tracks.find(s => s.catalog && s.url === m.url) ||
        {...make(m.title, m.url), artist: m.artist, catalog: true, album: m.catalog});
    }
  });
  const count = playable.filter(t => t.offline).length;
  status.textContent = playable.length + " of " + items.length + " matched · " + count +
    " local · " + (playable.length - count) + " catalog. No YouTube or Spotify playback." + warning;
  if (playable.length) {
    action("Play matches", () => {
      for (const t of playable) if (!find(t.id)) tracks.push(t);
      save();
      playList(playable);
    }, "play");
    const names = document.createElement("ol");
    for (const t of playable) {
      const li = document.createElement("li");
      li.textContent = t.title + " · " + t.artist + " · " + (t.offline ? "Local" : t.album);
      names.append(li);
    }
    dialog.append(names);
  } else {
    const hint = document.createElement("p");
    hint.textContent = "No exact title and artist matches found. Add recordings or rescan your Music folder, then check again.";
    dialog.append(hint);
    if (disk) action("Import purchased music", () => purchasedMusic(true), "music");
    action("Find free recordings", () => browseRecordings(), "search");
  }
}

id("create").onclick = () => create();
id("options").onclick = () => {
  modal("Playlist options");
  if (page.ids?.length) action("Check direct audio", () => checkDirect(page), "music");
  action("New playlist", () => create());
  action("Import music", add);
  if (page.ids)
    action("Add songs from library", () => {
      modal("Add a song");
      tracks
        .filter((t) => !page.ids.includes(t.id))
        .forEach((t) =>
          action(t.title, () => {
            page.ids.push(t.id);
            save();
            go(page);
          }),
        );
      if (!dialog.querySelector("button:not(.close)"))
        action("Import new music", add);
    });
};
id("queue").onclick = () => {
  modal("Up next");
  if (!queue.length)
    dialog.insertAdjacentHTML(
      "beforeend",
      "<p>Use a song’s menu to add it to the queue.</p>",
    );
  queue.forEach((t, i) =>
    action(t.title, () => start(queue.splice(i, 1)[0]), "play"),
  );
  if (queue.length) action("Clear queue", () => (queue = []), "trash-2");
};
async function source(t, signal, bitrate) {
  if (isEmbedded(t))
    throw new LinkError("YouTube and Spotify are for playback only.");
  const cached = t.id ? await offlineCopy(t) : null;
  if (cached) return cached.blob();
  if (t.catalog) return catalogAudio(t, signal);
  if (t.seed) return demo(t.seed);
  if (t.local) throw new LinkError("Saved file missing. Import it again.");
  const prepared = await loadAudio(t.url, signal, bitrate);
  if (prepared) return prepared;
  const res = await fetch(t.url, {
    cache: "no-store",
    credentials: "omit",
    signal,
  });
  if (!res.ok || res.headers.get("content-type")?.includes("text/html"))
    throw Error();
  const raw = await res.blob();
  return bitrate ? encode(raw, signal, bitrate) : raw;
}
async function store(t, blob) {
  if (disk && !diskIds.has(t.id)) {
    const mp3 = blob.type === "audio/mpeg" ? blob
      : await extract({ file: blob, format: "mp3", number: "1", bitrate: 192 });
    const { tags } = await disk.write(t, mp3);
    applyTags(t, tags, t.local && !t.customTitle);
    diskIds.add(t.id);
  }
  try {
    await cache.put(key(t), new Response(blob));
  } catch (error) {
    if (!diskIds.has(t.id)) throw error;
  }
  t.offline = true;
}
async function convert(t, offline) {
  toast("Preparing audio…");
  try {
    const remote = t.url && !t.offline && !t.local && !t.catalog;
    const blob = remote
      ? await extract({ track: t, format: "mp3", number: "1", bitrate: 192, source })
      : await source(t);
    const mp3 = blob.type === "audio/mpeg" ? blob : await encode(blob);
    if (offline) {
      await store(t, mp3);
      save();
      render();
      toast(disk ? "Saved for offline playback in Downloads" : "Saved for offline playback in this browser");
    } else {
      downloadAudio(mp3, t.title);
      toast("MP3 ready");
    }
  } catch (err) {
    toast(
      err instanceof LinkError
        ? err.message
        : "Could not convert this source. Check the format and available storage.",
    );
  }
}
function enqueue(t) {
  queue.push(t);
  toast("Added to queue");
}
function choosePlaylist(t) {
  modal("Choose playlist");
  action("New playlist", () => create(t));
  for (const list of lists) {
    if (list.ids.includes(t.id)) continue;
    action(list.name, () => {
      list.ids.push(t.id);
      save();
      render();
      toast("Added to " + list.name);
    });
  }
}
function chooseSource(t) {
  modal(t.recordingTitle || t.title);
  const local = localMatches.get(t.id);
  const info = document.createElement("p");
  info.textContent = local
    ? (t.audioId ? "Connected file" : "Local match") + " · " + local.title + " · " + local.artist
    : t.audioId ? "Connected file missing. Reconnect the drive and rescan or choose another file."
    : "This entry has a YouTube link. Connect a recording to play it locally.";
  dialog.append(info);
  if (local) action("Play local file", () => playList([local]), "play");
  action(local ? "Change local file" : "Connect a file", () => replaceVideo(null, t), "music");
  if (t.audioId) action("Disconnect file", () => {
    delete t.audioId;
    save();
    render();
    toast("File disconnected. Automatic matching resumed.");
  }, "x");
  if (hasSpotifyMatch(t)) action("Try Spotify in Cadence", () => {
    const alternate = spotifyVersion(t);
    save();
    playList([alternate]);
  }, "play");
  action("Play via YouTube", () => {
    queue = [];
    start(t, true, null, true);
  }, "play");
  action("Find a release", () => findPurchase(t), "search");
  const original = document.createElement("a");
  original.className = "releaseLink";
  original.href = "https://www.youtube.com/watch?v=" + encodeURIComponent(t.videoId);
  original.target = "_blank";
  original.rel = "noopener noreferrer";
  original.textContent = "Open original on YouTube ↗";
  dialog.append(original);
}

// A connection follows the video across searches and playlists. Replacing an
// entry remains an explicit separate option that only affects one playlist.
function replaceVideo(list, video, resume = false) {
  modal(list ? "Use a local recording" : "Connect a file");
  const { signal } = modalRequest;
  const note = document.createElement("p");
  note.textContent = list
    ? "Replace “" + video.title + "” in this playlist. The original link stays in Saved links."
    : "Choose your recording for “" + (video.recordingTitle || video.title) +
      "”. A new file is saved in Downloads. The video link stays in your library.";
  dialog.append(note);
  const file = input("", "file");
  file.accept = "audio/*";
  file.setAttribute("aria-label", "Import a recording");
  function replace(track) {
    if (!list) {
      video.audioId = track.id;
      save();
      render();
      if (resume && current === video && !player) {
        id("closeVideo").click();
        start(video);
      } else toast("File connected", track);
      return;
    }
    const index = list.ids.indexOf(video.id);
    if (index < 0) return;
    list.ids[index] = track.id;
    save();
    render();
    toast("Updated playlist. Press Play to use the new order.");
  }
  file.onchange = async () => {
    if (!file.files[0]) return;
    for (const el of dialog.querySelectorAll("input, button:not(.close)")) el.disabled = true;
    note.textContent = "Saving recording…";
    try {
      const track = await importAudio(file.files[0]);
      tracks.push(track);
      if (signal.aborted) {
        save();
        render();
        return;
      }
      dialog.close();
      replace(track);
    } catch (error) {
      if (signal.aborted) return;
      note.textContent = error instanceof LinkError ? error.message : "Could not save this recording.";
      file.value = "";
      for (const el of dialog.querySelectorAll("input, button")) el.disabled = false;
    }
  };
  const local = tracks.filter(t => t.offline && !isEmbedded(t));
  if (!local.length) return;
  const search = input("Filter local songs", "search");
  search.setAttribute("aria-label", "Filter local songs");
  const wanted = normalizedTitle(recordingCredits(video)[0]);
  const rank = t => normalizedTitle(t.title) === wanted ? 0 :
    normalizedTitle(t.title).includes(wanted) ? 1 : 2;
  local.sort((a, b) => rank(a) - rank(b));
  const results = document.createElement("div");
  dialog.append(results);
  search.oninput = () => {
    const query = normalizedTitle(search.value);
    results.replaceChildren();
    for (const t of local.filter(t => normalizedTitle(t.title + " " + t.artist).includes(query)).slice(0, 50))
      button(results, esc([t.title, t.artist, t.album, fmt(t.duration)].join(" · ")), () => {
        dialog.close();
        replace(t);
      });
  };
  search.oninput();
}

function menu(t) {
  modal(t.title);
  if (t.videoId) action("Playback options", () => chooseSource(t), "music");
  action(
    "Play next",
    () => {
      queue.unshift(t);
      toast("Playing next");
    },
    "skip-forward",
  );
  action("Add to queue", () => enqueue(t), "list-end");
  action("Add to playlist", () => choosePlaylist(t));
  if (t.videoId) action("Find a release", () => findPurchase(t), "search");
  if (t.videoId && page.ids && !id("search").value)
    action("Use a local recording", () => replaceVideo(page, t), "music");
  if (t.spotifyUri)
    action("Rename link", () => {
      modal("Rename link");
      const name = input("Song or playlist name");
      name.maxLength = 120;
      name.value = t.title;
      name.select();
      action("Save name", () => {
        if (!name.value.trim()) return;
        t.title = name.value.trim();
        save();
        render();
      });
    });
  if (t.url)
    action(
      "View source link",
      () => {
        modal("Source link");
        const field = input("Source URL");
        field.readOnly = true;
        field.value = t.url;
        field.select();
      },
      "link",
    );
  if (t.offline && !t.scanned)
    action(
      t.local ? "Delete local song" : "Remove offline copy",
      async () => {
        const warning = diskIds.has(t.id)
          ? "Delete this MP3 from the shared Cadence Downloads folder and this browser?"
          : "Delete this imported file from Cadence?";
        if ((t.local || diskIds.has(t.id)) &&
            !confirm(warning + (t.local ? " It will also be removed from your shared playlists." : ""))) return;
        try {
          await removeCopy(t);
        } catch {
          return toast("Could not remove the download. Check access to the Cadence folder.");
        }
        if (t.local) {
          tracks.splice(tracks.indexOf(t), 1);
          lists.forEach((l) => (l.ids = l.ids.filter((k) => k !== t.id)));
          queue = queue.filter((x) => x !== t);
          past = past.filter((x) => x !== t);
          if (current === t) {
            release();
            current = tracks[0];
          }
        }
        save();
        render();
      },
      "trash-2",
    );
  if (!t.scanned && !isEmbedded(t) && (!t.offline || (disk && !diskIds.has(t.id))))
    action("Download MP3", () => convert(t, true), "arrow-down-to-line");
  if (!isEmbedded(t))
    action("Export MP3", () => convert(t, false), "arrow-down-to-line");
  if (page.ids && !id("search").value)
    action(
      "Remove from playlist",
      () => {
        page.ids = page.ids.filter((k) => k !== t.id);
        save();
        render();
      },
      "x",
    );
}
function make(title, url) {
  return {
    title,
    url,
    id: crypto.randomUUID(),
    artist: url ? new URL(url).hostname : "Local file",
    art: (tracks.length % 7) + 1,
    album: "Imported",
  };
}
function selectIfIdle(t) {
  if (!audio.src && !player && !loading && !queue.length) current = t;
}
function insert(t) {
  tracks.push(t);
  selectIfIdle(t);
  if (id("converter").hidden && page.ids && !id("search").value) {
    page.ids.push(t.id);
    go(page);
  } else go("All Songs");
  save();
  id("tracks").lastElementChild?.scrollIntoView({ block: "center" });
  toast("Added " + t.title, t);
}
function recordingCredits(t) {
  if (t.recordingTitle) return [t.recordingTitle, t.recordingArtist || t.chartArtist || ""];
  return [t.chartTitle || (t.videoId ? videoSongTitle(t) : t.title),
    t.recordingArtist || t.chartArtist || t.artist.replace(/ - Topic$/i, "")];
}

function soundtrackRelease(title) {
  const game = normalizedTitle(title).replace(/ (ost|soundtrack)$/, "");
  if (game === "omori")
    return ["OMORI OST on Bandcamp", "https://omori.bandcamp.com/album/omori-ost"];
  if (game === "undertale")
    return ["UNDERTALE Soundtrack on Bandcamp", "https://tobyfox.bandcamp.com/album/undertale-soundtrack"];
  if (/^deltarune\b/.test(game))
    return ["Toby Fox on Bandcamp", "https://tobyfox.bandcamp.com/music"];
  if (game === "doki doki literature club")
    return ["DDLC Fan Pack", "https://ddlc.moe/"];
}

function findPurchase(t) {
  modal("Find a release");
  const {signal} = modalRequest;
  const term = input("Song, artist or soundtrack");
  term.maxLength = 180;
  term.value = t ? recordingCredits(t).join(" ").trim().slice(0, 180) : id("search").value;
  const region = document.createElement("select");
  region.setAttribute("aria-label", "Store country");
  for (const country of ["SG","US","JP","TW","HK","GB","AU","CA"])
    region.add(new Option(country, country));
  dialog.append(region);
  const note = document.createElement("p");
  note.setAttribute("role", "status");
  note.textContent = "These links open external services. Check the recording, region and plan. Import DRM-free purchases for local playback.";
  const links = document.createElement("div");
  const results = document.createElement("div");
  function link(parent, text, href) {
    const a = document.createElement("a");
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = text;
    a.className = "releaseLink";
    parent.append(a);
  }
  const search = button(dialog, "Search iTunes Store", async () => {
    if (!term.value.trim()) return term.focus();
    search.disabled = term.disabled = region.disabled = true;
    results.replaceChildren();
    note.textContent = "Checking store listings…";
    try {
      const response = await fetch("./api/store-search", {method:"POST", redirect:"error",
        headers:{"Content-Type":"application/json"}, signal,
        body:JSON.stringify({term:term.value.trim(), country:region.value})});
      const data = await response.json();
      if (signal.aborted) return;
      if (!response.ok) throw new LinkError(data.error);
      note.textContent = data.results.length
        ? "Possible listings. Check the artist, version and purchase options in the store."
        : "No listings found. Try another title or region.";
      for (const row of data.results)
        link(results, row.trackName + " · " + row.artistName + " · " + row.collectionName, row.trackViewUrl);
    } catch(error) {
      if (!signal.aborted) note.textContent = error instanceof LinkError ? error.message : "Store lookup unavailable.";
    } finally {
      search.disabled = term.disabled = region.disabled = false;
    }
  }, "", "primary");
  const services = document.createElement("div");
  services.className = "serviceSearches";
  function refresh() {
    links.replaceChildren();
    services.replaceChildren();
    results.replaceChildren();
    if (!term.value.trim()) return;
    const query = encodeURIComponent(term.value.trim());
    const original = t && term.value === recordingCredits(t).join(" ").trim();
    const game = original && t.soundtrack ? t.soundtrack : term.value.trim();
    const keywords = encodeURIComponent(original && !t.recordingArtist && t.soundtrack
      ? term.value.trim() + " " + t.soundtrack : term.value.trim());
    link(services, "Deezer ↗", "https://www.deezer.com/search/" + keywords);
    link(services, "SoundCloud ↗", "https://soundcloud.com/search/sounds?q=" + keywords);
    link(services, "Apple Music ↗", "https://music.apple.com/" + region.value.toLowerCase() + "/search?term=" + keywords);
    if (original && hasSpotifyMatch(t))
      link(services, "Spotify track ↗", "https://open.spotify.com/track/" + t.spotifyId);
    else link(services, "Spotify ↗", "https://open.spotify.com/search/" + keywords);
    const release = soundtrackRelease(game);
    if (release) link(links, release[0] + " ↗", release[1]);
    link(links, "Search Bandcamp ↗", "https://bandcamp.com/search?q=" + query);
    link(links, "Search Steam soundtracks ↗", "https://store.steampowered.com/search/?term=" + encodeURIComponent(game) + "&category1=990");
  }
  term.oninput = region.onchange = refresh;
  term.onkeydown = e => { if (e.key === "Enter") search.click(); };
  dialog.append(note, links, services);
  if (disk) action("Import purchased music", purchasedMusic, "music");
  dialog.append(results);
  refresh();
  term.focus();
}

function purchasedMusic(stay = false) {
  modal("Import purchased music");
  dialog.insertAdjacentHTML("beforeend", `
    <p>Choose downloaded iTunes Store purchases, Steam soundtracks or unpacked Bandcamp albums. Only choose music files you own or have permission to use.</p>
    <p>MP3 files are copied. Cadence converts unprotected M4A, FLAC, WAV, AIFF, AAC, Ogg and Opus files to MP3 for Downloads. Originals stay in place. Subscription caches and protected files are unsupported.</p>`);
  action("Choose music files", () => importFolder(false, stay), "music");
  action("Choose album folder", () => importFolder(true, stay), "plus");
}

async function preparePurchase(file) {
  if (/\.mp3$/i.test(file.name)) {
    return {mp3: file.slice(0, file.size, "audio/mpeg"), tags: {}};
  }
  const response = await fetch("./api/convert", {
    method: "POST", redirect: "error", cache: "no-store", body: file,
    headers: {"Content-Type": "application/octet-stream", "X-Cadence-Import": "1",
      "X-Cadence-Bitrate": "256"},
  });
  if (!response.ok || !response.headers.get("Content-Type")?.startsWith("audio/mpeg"))
    throw new LinkError("Could not read this audio file.");
  return {mp3: await response.blob(), tags: JSON.parse(response.headers.get("X-Cadence-Song") || "{}")};
}

function importFolder(folder = true, stay = false) {
  if (!disk) return toast("Open Cadence with its local server to import music.");
  const picker = document.createElement("input");
  picker.type = "file";
  picker.webkitdirectory = folder === true;
  picker.multiple = true;
  const extensions = ".mp3,.m4a,.flac,.wav,.aif,.aiff,.aac,.ogg,.opus";
  if (!picker.webkitdirectory) picker.accept = extensions;
  picker.onchange = async () => {
    const files = Array.from(picker.files).filter(f =>
      extensions.split(",").some(ext => f.name.toLowerCase().endsWith(ext)));
    if (!files.length) return toast("No supported music files selected.");
    const known = new Set(tracks.filter(t => t.offline).map(t => t.importHash));
    let added = 0, duplicates = 0;
    for (const [i, file] of files.entries()) {
      toast("Importing " + (i + 1) + " of " + files.length + "…");
      if (!file.size || file.size > 128 * 1024 * 1024) continue;
      try {
        const hash = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
        const importHash = Array.from(new Uint8Array(hash)).join(".");
        if (known.has(importHash)) {
          duplicates++;
          continue;
        }
        const {mp3, tags} = await preparePurchase(file);
        const track = {...make(tags.title || file.name.replace(/\.[^.]+$/, "")), local: true, importHash};
        applyTags(track, tags, true);
        await store(track, mp3);
        tracks.push(track);
        known.add(importHash);
        added++;
      } catch (error) {
        console.warn("Could not import an audio file", error.message);
      }
    }
    if (added) save();
    if (stay) render();
    else go("Downloads");
    toast(added + " imported • " + duplicates + " duplicates • " +
      (files.length - added - duplicates) + " skipped");
  };
  picker.click();
}


// Import a snapshot, leaving existing live playlists and custom names intact.
function importPlaylistCSV(bundled = false, open = false) {
  modal("Import playlist CSV");
  const { signal } = modalRequest;
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  status.textContent = "Choose a YouTube export with Video ID and Video Title columns. Cadence imports links and song details only.";
  dialog.append(status);
  const file = input("", "file");
  file.accept = ".csv,text/csv";
  file.setAttribute("aria-label", "Playlist CSV");
  file.hidden = bundled;
  const submit = button(dialog, "Add playlist", null, "", "primary");
  submit.disabled = true;
  async function preview(source) {
    submit.disabled = file.disabled = true;
    status.textContent = "Reading playlist…";
    try {
      const blob = await source;
      if (!blob || blob.size > 8388608) throw new LinkError("Choose a CSV up to 8 MiB.");
      const response = await fetch("./api/playlist-csv", {
        method: "POST", headers: { "Content-Type": "text/csv" },
        body: blob, signal, redirect: "error",
      });
      const data = await response.json();
      if (!response.ok) throw new LinkError(data.error);
      if (signal.aborted) return;
      status.textContent = data.name + " · " + data.entries.length + " links · " + data.skipped +
        " unavailable, duplicate or invalid rows skipped. Links contain no audio. Cadence checks your music for local matches.";
      submit.disabled = false;
      submit.onclick = () => {
        if (open) {
          const existing = lists.find(l => l.bundled === data.name);
          if (existing) {
            const suggestions = new Map(data.entries.map(e => [e.videoId, e.spotifyId]));
            let changed = false;
            for (const key of existing.ids) {
              const track = find(key);
              if (suggestions.get(track.videoId) && !track.spotifyId) {
                track.spotifyId = suggestions.get(track.videoId);
                changed = true;
              }
            }
            if (changed) save();
            dialog.close();
            if (existing.ids.length) selectIfIdle(find(existing.ids[0]));
            go(existing);
            return;
          }
        }
        const byId = new Map(tracks.filter(t => t.videoId).map(t => [t.videoId, t]));
        const ids = data.entries.map(entry => {
          let track = byId.get(entry.videoId);
          if (!track) {
            track = { ...make(entry.title, entry.url), ...entry, album: data.name };
            tracks.push(track);
          } else if (!track.customTitle) {
            Object.assign(track, entry);
          }
          for (const key of ["recordingTitle", "recordingArtist", "soundtrack", "spotifyId"])
            if (entry[key]) track[key] = entry[key];
          if (entry.chartTitle) {
            track.chartTitle = entry.chartTitle;
            track.chartArtist = entry.chartArtist;
          }
          return track.id;
        });
        let list = lists.find(l => l.name.toLowerCase() === data.name.toLowerCase() && l.ids.length === ids.length &&
          l.ids.every((id, i) => id === ids[i]));
        if (!list) {
          list = {name: data.name, ids, art: find(ids[0]).art};
          lists.push(list);
        }
        if (bundled) list.bundled = data.name;
        save();
        dialog.close();
        selectIfIdle(find(ids[0]));
        go(list);
      };
      if (open) submit.onclick();
    } catch (error) {
      if (!signal.aborted) status.textContent = error instanceof LinkError
        ? error.message : "Could not read the playlist. Open Cadence with the local server.";
    } finally {
      file.disabled = false;
    }
  }
  file.onchange = () => {
    submit.disabled = true;
    if (file.files[0]) preview(file.files[0]);
  };
  if (bundled) preview(fetch("./library.csv", {signal, redirect: "error"}).then(r => {
    if (!r.ok) throw new LinkError("No playlist CSV included with this copy.");
    return r.blob();
  }));
}

function add() {
  modal("Add music");
  const browse = button(dialog, icon("search") + "Find free recordings", () => browseRecordings());
  const charts = button(dialog, icon("music") + "Popular songs", () => browseRecordings("Popular songs"));
  action("Find a release", () => findPurchase(), "search");
  if (disk) action("Import music folder", () => importFolder(), "music");
  if (disk) action("Import playlist CSV", () => importPlaylistCSV(), "list-end");
  if (disk) action("Import purchased music", purchasedMusic, "music");
  dialog.insertAdjacentHTML(
    "beforeend",
    "<p>Paste a Spotify or YouTube link, media page, audio or video file URL, M3U or PLS playlist, or podcast feed.</p>",
  );
  const link = input("Video or playlist URL", "url"),
    name = input("Song or playlist name (optional)");
  link.setAttribute("aria-label", "Video or playlist URL");
  name.maxLength = 120;
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  dialog.append(status);
  const { signal } = modalRequest;
  function setBusy(busy) {
    for (const control of [link, name, file, addLink, exportLink, browse, charts])
      control.disabled = busy;
  }
  const submit = async (exportOnly) => {
    status.className = "";
    status.textContent = exportOnly ? "Retrieving and converting media…" : "Checking link…";
    setBusy(true);
    try {
      const result = exportOnly
        ? await retrieveLink(link.value, signal)
        : await resolveLink(link.value, signal);
      if (signal.aborted) return;
      const title = name.value.trim();
      const items = result.tracks.map((entry, i) => ({
        ...make(entry.title, entry.url),
        ...entry,
        art: ((tracks.length + i) % 7) + 1,
      }));
      if (result.kind === "playlist") {
        if (exportOnly)
          throw new LinkError(
            "Import the playlist to choose an individual song.",
          );
        const list = {
          name: title || result.title,
          ids: items.map((t) => t.id),
          art: 6,
        };
        if (items.length === 1 && items[0].playlistId)
          list.playlistId = items[0].playlistId;
        for (const item of items) item.album = list.name;
        tracks.push(...items);
        lists.push(list);
        save();
        selectIfIdle(items[0]);
        go(list);
        dialog.close();
        if (items[0].playlistId)
          toast(
            "Press Play to open this playlist in YouTube’s embedded player.",
          );
        else toast("Imported " + items.length + " song links");
      } else {
        const [item] = items;
        if (title) {
          item.title = title;
          item.customTitle = true;
        }
        const saved = savedVideo(item.videoId);
        if (exportOnly && isEmbedded(item) && !saved)
          throw new LinkError(
            item.videoId
              ? "Open Converter and attach your exported file for this YouTube link."
              : "Spotify plays online. Choose Import link to add this item.",
          );
        dialog.close();
        if (result.data) downloadAudio(result.data, item.title);
        else if (exportOnly) await convert(saved || item, false);
        else insert(item);
      }
    } catch (error) {
      if (signal.aborted) return;
      status.className = "error";
      status.textContent =
        error instanceof LinkError
          ? error.message
          : "Could not import. Check the link, network access and available browser storage.";
      setBusy(false);
      link.focus();
    }
  };
  const addLink = button(
    dialog,
    icon("link") + "Import link",
    () => submit(false),
    "",
    "primary",
  );
  const exportLink = button(
    dialog,
    icon("arrow-down-to-line") + "Convert link to MP3",
    () => submit(true),
  );
  link.onkeydown = name.onkeydown = (e) => {
    if (e.key === "Enter" && !addLink.disabled) submit(false);
  };
  link.focus();
  dialog.insertAdjacentHTML(
    "beforeend",
    "<p>Use media you have permission to play or convert. YouTube and Spotify use their own online players.</p><p class='local'>Import a local file to save an offline copy.</p>",
  );
  const file = input("", "file");
  file.onchange = async () => {
    const f = file.files[0];
    if (!f) return;
    dialog.close();
    toast("Importing audio…");
    try {
      const t = await importAudio(f, name.value.trim());
      insert(t);
    } catch (error) {
      toast(error instanceof LinkError ? error.message :
        "Import failed. Check browser storage and media format.");
    }
  };
}
id("add").onclick = id("importBtn").onclick = add;
id("importMusic").onclick = () => disk ? importFolder(false) : add();
id("exploreMusic").onclick = () => browseRecordings("Freesound");
render();
if (storageError) toast("Disk storage unavailable. Using this browser only.");
if (starterIds.size || (disk && !disk.library)) save();
if (disk) rescan();

// A launcher can select a playlist. Only a user gesture starts the player.
function selectLinkedPlaylist() {
  if (location.hash === "#listen") {
    history.replaceState(null, "", location.pathname + location.search);
    importPlaylistCSV(true, true);
    return;
  }
  if (location.hash === "#playlist-csv") {
    history.replaceState(null, "", location.pathname + location.search);
    importPlaylistCSV(true);
    return;
  }
  const playlistId = new URLSearchParams(location.hash.slice(1)).get("playlist");
  if (!playlistId || !/^[\w-]{2,128}$/.test(playlistId)) return;
  history.replaceState(null, "", location.pathname + location.search);
  openLinkedPlaylist({
    playlistId,
    title: "My YouTube playlist",
    artist: "YouTube",
    url: "https://www.youtube.com/playlist?list=" + playlistId,
  });
}
window.addEventListener("hashchange", selectLinkedPlaylist);
selectLinkedPlaylist();
if (!macFilter && "serviceWorker" in navigator)
  navigator.serviceWorker.register("./sw.js");
