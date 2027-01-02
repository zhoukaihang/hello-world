import { macFilter, setupFilter } from "./filter.js";
import { createPlayer } from "./youtube.js";
import { createPlayer as createSpotifyPlayer } from "./spotify.js";
import { loadAudio, resolveLink, isEmbed, LinkError } from "./links.js";
import { setupVideoPanel } from "./panel.js";
import { setupConverter } from "./converter.js";
import { parsePlaylist } from "./csv.js";
import { fetchPlaylist } from "./ytapi.js";
import { search, album } from "./archive.js";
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
const art = (i) => "images/" + i + ".jpg";
const songs = [
  "Golden Hour",
  "Night Drive",
  "Slow Burn",
  "Into the Blue",
  "Velvet Sky",
  "Last Light",
  "Drift Away",
];
const library = JSON.parse(localStorage.cadence || "null") || {
  tracks: songs.map((title, i) => ({
    title,
    id: String(i),
    seed: i + 1,
    art: i + 1,
    artist: "Cadence Studio",
    album: "Afterglow",
    duration: 24,
  })),
  lists: [
    { name: "Afterglow", art: 0, ids: songs.map((_, i) => String(i)) },
    { name: "Late Nights", art: 2, ids: ["1", "4", "6"] },
    { name: "Slow Mornings", art: 4, ids: ["0", "3", "5"] },
  ],
};
const { tracks, lists } = library,
  audio = new Audio(),
  dialog = $("dialog");
const save = () => (localStorage.cadence = JSON.stringify(library));
const find = (k) => tracks.find((t) => t.id === k);
const fmt = (n) =>
  n
    ? Math.floor(n / 60) + ":" + String(Math.floor(n % 60)).padStart(2, "0")
    : "–:––";
let page = lists[0],
  current = tracks[0],
  queue = [],
  context = [],
  repeat = "off",
  past = [],
  view = [],
  timer,
  objectURL,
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
for (const t of tracks) t.offline = !!(await cache.match(key(t)));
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
  page = p;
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
  refreshConverter();
  showConverter(true);
  id("search").value = "";
  render();
  window.scrollTo(0, 0);
  id("openConverter").focus({ preventScroll: true });
}
function song(t) {
  return (
    '<img alt="" src="' +
    art(t.art) +
    '"><b>' +
    esc(t.title) +
    "<em>" +
    esc(t.artist) +
    (t.offline ? " • ✓ Saved" : "") +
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
function render() {
  const converting = !id("converter").hidden;
  for (const n of ["library", "lists", "tracks", "current"])
    id(n).replaceChildren();
  for (const [name, i] of [
    ["All Songs", "music"],
    ["Favorites", "heart"],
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
  const q = id("search").value.trim().toLowerCase();
  view = q
    ? tracks.filter((t) =>
        [t.title, t.album, t.artist].join(" ").toLowerCase().includes(q),
      )
    : page.ids
      ? page.ids.map(find)
      : tracks.filter((t) =>
          page === "Favorites"
            ? t.liked
            : page === "Downloads"
              ? t.offline
              : true,
        );
  $("h1").textContent = q ? "Search results" : page.name || page;
  id("kind").textContent = q ? "Search" : page.ids ? "Playlist" : "Library";
  id("cover").src = art(q ? 7 : (page.art ?? 4));
  id("meta").textContent =
    view.length === 1 && view[0].playlistId
      ? "YouTube playlist • Load on play"
      : view.length === 1 && /^spotify:(playlist|album|show):/.test(view[0].spotifyUri)
        ? "Spotify " + view[0].spotifyUri.split(":")[1] + " • Load on play"
      : view.length +
        " song" +
        (view.length === 1 ? "" : "s") +
        (view.length && view.every((t) => t.duration)
          ? "  •  " + fmt(view.reduce((a, t) => a + t.duration, 0)) + " total"
          : "") +
        (view.some((t) => t.offline)
          ? "  •  " + view.filter((t) => ready(t)).length + " play offline"
          : "");
  if (!view.length) id("tracks").innerHTML = "<p>No songs here yet.</p>";
  view.forEach((t, i) => {
    const r = document.createElement("div");
    r.className = "row" + (current === t ? " active" : "");
    r.innerHTML =
      "<span>" + (current === t ? icon("audio-lines") : i + 1) + "</span>";
    button(r, song(t), () => playList(view, i), "Play " + t.title, "song");
    const album = document.createElement("span");
    album.className = "album";
    album.textContent = t.album;
    r.append(album);
    heart(r, t);
    const time = document.createElement("span");
    time.textContent = fmt(t.duration);
    r.append(time);
    button(r, icon("ellipsis"), () => menu(t), "Options for " + t.title);
    id("tracks").append(r);
  });
  id("current").innerHTML = song(current);
  heart(id("current"), current);
  syncControls();
}
function playList(arr, i = 0) {
  if (!arr.length) return toast("Add a song first");
  context = arr.slice();
  queue = arr.slice(i + 1);
  start(arr[i]);
}
let request,
  player,
  clock,
  loading = false;
function syncControls() {
  const paused = player ? player.paused : audio.paused;
  id("toggle").innerHTML = icon(paused ? "play" : "pause");
  id("toggle").title = loading ? "Cancel loading" : paused ? "Play" : "Pause";
  id("toggle").classList.toggle("loading", loading);
  id("total").textContent = fmt(player?.duration || current.duration);
  if (loading) id("current").querySelector("em").textContent = "Loading audio…";
  if (player) panel.update(current);
  // Spotify's embed offers no volume control.
  id("volume").disabled = id("mute").disabled = !!(player && current.spotifyUri);
}

function release() {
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
  showTime();
}
function stop() {
  release();
  render();
}
function finish() {
  if (repeat === "one") start(current, false);
  else if (queue.length) start(queue.shift());
  else if (repeat === "all" && context.includes(current)) playList(context);
  else stop();
}
id("repeat").onclick = () => {
  repeat = { off: "all", all: "one", one: "off" }[repeat];
  const button = id("repeat");
  button.classList.toggle("on", repeat !== "off");
  button.classList.toggle("one", repeat === "one");
  button.title = "Repeat: " + repeat;
  button.setAttribute("aria-label", button.title);
};
const panel = setupVideoPanel({
  play: playVideoLink,
  stopVideo: () => {
    if (player) stop();
  },
});
const refreshConverter = setupConverter({
  source,
  playVideo: playVideoLink,
  playTrack: (track) => playList([track]),
  async saveTrack(title, blob, artist) {
    const track = make(title);
    if (artist) track.artist = artist;
    track.local = true;
    await store(track, blob);
    tracks.push(track);
    try {
      save();
    } catch (error) {
      tracks.splice(tracks.indexOf(track), 1);
      await cache.delete(key(track));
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
id("videoQueue").onclick = () => enqueue(current);
id("videoSave").onclick = () => choosePlaylist(current);
id("videoLibrary").onclick = () => {
  modal("Saved links");
  const videos = tracks.filter(isEmbed);
  if (!videos.length) {
    dialog.insertAdjacentHTML(
      "beforeend",
      "<p>Links you open here will appear in this list.</p>",
    );
  }
  for (const video of videos) action(video.title, () => start(video), "play");
};

function playVideoLink(entry) {
  // Reuse an existing reference. An expanded playlist is stored as a list of
  // individual videos, so reopening it does not duplicate the whole list.
  if (entry.playlistId) {
    const list = lists.find(
      (l) => l.playlistId === entry.playlistId && l.ids.length,
    );
    if (list) {
      go(list);
      playList(list.ids.map(find));
      return;
    }
  }
  let track = tracks.find(
    (t) => t.url === entry.url && isEmbed(t),
  );
  if (!track) {
    track = { ...make(entry.title, entry.url), ...entry };
    tracks.push(track);
    if (
      entry.playlistId ||
      /^spotify:(playlist|album|show):/.test(entry.spotifyUri)
    ) {
      const list = {
        name: entry.title,
        playlistId: entry.playlistId,
        ids: [track.id],
        art: track.art,
      };
      lists.push(list);
      go(list);
    }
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
  context = context.flatMap((entry) => (entry === group ? items : [entry]));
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
  let items = [];
  const create = t.spotifyUri ? createSpotifyPlayer : createPlayer;
  player = create(id("video"), t, {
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
        if (info.author) item.artist = info.author;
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
    onError(message, skippable) {
      if (token !== serial) return;
      // One blocked or removed video should not end the whole playlist.
      const at = items.indexOf(current);
      const upcoming = [...(at < 0 ? [] : items.slice(at + 1)), ...queue];
      if (skippable && upcoming.length) {
        const skipped = current.title;
        queue = upcoming.slice(1);
        start(upcoming[0]);
        toast("Skipped unplayable video: " + skipped);
        return;
      }
      stop();
      panel.error(message);
    },
  });
  player.volume(audio.volume, audio.muted);
  clock = setInterval(showTime, 300);
}

// Road trips: songs that play without a connection.
const ready = (t) => !isEmbed(t) && (t.offline || t.seed);
function skip(reason) {
  let i = queue.findIndex(ready);
  if (i < 0 && repeat === "all") {
    queue = context.filter((t) => ready(t) && t !== current);
    i = queue.length ? 0 : -1;
  }
  if (i < 0) {
    stop();
    return toast(reason);
  }
  toast("Skipped " + current.title + ". Playing a saved song.");
  start(queue.splice(i, 1)[0]);
}
async function start(t, remember = true) {
  $("output").hidden = true;
  if (remember && current !== t) past.push(current);
  release();
  const token = serial;
  current = t;
  if ("mediaSession" in navigator)
    navigator.mediaSession.metadata = new MediaMetadata({
      title: t.title,
      artist: t.artist || "",
    });
  if (!navigator.onLine && !ready(t))
    return skip("No signal, and no saved songs are queued.");
  if (isEmbed(t)) {
    render();
    openVideo(t, token);
    return;
  }
  request = new AbortController();
  const { signal } = request;
  loading = !!t.url && !t.offline;
  render();
  // Weak signal: don't wait forever when a saved song is available.
  const slow = setTimeout(() => {
    if (token === serial && !ready(t) && queue.some(ready))
      skip("Connection too slow.");
  }, 20000);
  try {
    const cached = t.offline ? await cache.match(key(t)) : null;
    const blob = cached
      ? await cached.blob()
      : t.seed
        ? demo(t.seed)
        : t.url
          ? await loadAudio(t.url, signal)
          : null;
    if (token !== serial) return;
    if (!blob && !t.url)
      throw new LinkError("Local copy missing. Import the file again.");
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
    skip(
      err instanceof LinkError
        ? err.message
        : "Cannot play this source. Check the link or media format.",
    );
  } finally {
    clearTimeout(slow);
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
  if (player?.next()) return;
  if (queue.length) return start(queue.shift());
  if (repeat === "all" && context.includes(current)) return playList(context);
  if (!player && !loading && !audio.src && view.length > 1)
    return playList(view, 1);
  toast("Queue is empty");
};
audio.onended = finish;
// A stream that drops partway through.
audio.onerror = () => {
  if (!loading && current && !ready(current) && audio.currentTime > 0)
    skip("Lost the connection.");
};
// Lock screen, headphone and car controls.
if ("mediaSession" in navigator)
  for (const [action, button] of [
    ["play", "toggle"],
    ["pause", "toggle"],
    ["previoustrack", "prev"],
    ["nexttrack", "next"],
  ])
    navigator.mediaSession.setActionHandler(action, () => id(button).click());
addEventListener("offline", () => toast("No signal. Unsaved songs will be skipped."));
id("prev").onclick = () => {
  if (player && player.time <= 3 && player.previous()) return;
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
  if (Number.isFinite(audio.duration)) {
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
  player?.volume(audio.volume, audio.muted);
  paint(id("volume"));
};
id("volume").oninput();
id("mute").onclick = () => {
  audio.muted = !audio.muted;
  player?.volume(audio.volume, audio.muted);
  id("mute").innerHTML = icon(audio.muted ? "volume-x" : "volume-2");
};
id("search").oninput = () => {
  showConverter(false);
  render();
};
function modal(title) {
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
function create(t) {
  modal("New playlist");
  const name = input("Playlist name");
  name.focus();
  action("Create playlist", () => {
    if (!name.value.trim()) return toast("Enter a playlist name");
    const l = {
      name: name.value.trim(),
      art: (lists.length % 7) + 1,
      ids: t ? [t.id] : [],
    };
    lists.push(l);
    save();
    go(l);
  });
}
id("create").onclick = () => create();
id("options").onclick = () => {
  modal("Playlist options");
  action("New playlist", () => create());
  action("Add music", add);
  if (view.some((t) => !isEmbed(t) && !t.offline))
    action("Save all as MP3 for offline", () => saveAll(view), "arrow-down-to-line");
  if (page.ids) {
    const list = page;
    action("Rename playlist", () => rename(list), "settings-2");
    action("Delete playlist", () => remove(list), "trash-2");
  }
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
function rename(list) {
  modal("Rename playlist");
  const name = input("Playlist name");
  name.value = list.name;
  name.select();
  action("Save name", () => {
    if (!name.value.trim()) return toast("Enter a playlist name");
    list.name = name.value.trim();
    save();
    render();
  }, "check");
}
function remove(list) {
  if (!confirm("Delete " + list.name + "? Its songs stay under All Songs.")) return;
  lists.splice(lists.indexOf(list), 1);
  save();
  go("All Songs");
}
let saving = false;
async function saveAll(songs) {
  if (saving) return toast("Already saving songs");
  saving = true;
  const wanted = songs.filter((t) => !isEmbed(t) && !t.offline);
  const skipped = songs.filter(isEmbed).length;
  let saved = 0,
    full = false;
  for (const [i, t] of wanted.entries()) {
    toast("Saving " + (i + 1) + " of " + wanted.length + "…");
    try {
      const blob = await source(t);
      await store(t, blob.type === "audio/mpeg" ? blob : await encode(blob));
      saved++;
      save();
      render();
    } catch (err) {
      // No point trying the rest once storage is full.
      if ((full = err.name === "QuotaExceededError")) break;
    }
  }
  saving = false;
  toast(
    "Saved " + saved + " of " + wanted.length + " songs" +
      (full
        ? ". Storage is full. Free some space"
        : saved < wanted.length
          ? ". Run it again with better signal"
          : "") +
      (skipped ? ". YouTube and Spotify can’t be saved" : ""),
  );
}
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
  if (isEmbed(t))
    throw new LinkError("YouTube and Spotify are for playback only.");
  const cached = t.id ? await cache.match(key(t)) : null;
  if (cached) return cached.blob();
  if (t.seed) return demo(t.seed);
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
  // Ask the browser not to evict saved songs when space runs low.
  await navigator.storage?.persist?.().catch(() => {});
  await cache.put(key(t), new Response(blob));
  t.offline = true;
}
async function convert(t, offline) {
  toast("Preparing audio…");
  try {
    const blob = await source(t);
    const mp3 = blob.type === "audio/mpeg" ? blob : await encode(blob);
    if (offline) {
      await store(t, mp3);
      save();
      render();
      toast("Saved for offline playback");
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
function menu(t) {
  modal(t.title);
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
  if (t.offline)
    action(
      t.local ? "Delete local song" : "Remove offline copy",
      async () => {
        if (
          t.local &&
          !confirm("Delete this imported file from Cadence and all playlists?")
        )
          return;
        await cache.delete(key(t));
        t.offline = false;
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
  else if (!isEmbed(t))
    action("Save offline", () => convert(t, true), "arrow-down-to-line");
  if (!isEmbed(t))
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
function add() {
  modal("Add music");
  dialog.insertAdjacentHTML(
    "beforeend",
    "<p>YouTube, Spotify, audio, video, playlist or podcast links.</p>",
  );
  const link = document.createElement("textarea");
  link.placeholder = "Paste one link, or several on separate lines";
  dialog.append(link);
  // With a key, one playlist link lists every song. Without one, YouTube's
  // player loads the playlist and stops at about 200.
  const apiKey = input("YouTube API key (lists every song)", "password");
  apiKey.value = localStorage.cadenceYouTubeKey || "";
  apiKey.setAttribute("aria-label", "YouTube API key");
  apiKey.autocomplete = "off";
  apiKey.hidden = true;
  link.oninput = () => (apiKey.hidden = !/youtu.*[?&]list=/.test(link.value));
  const name = input("Song or playlist name (optional)");
  link.setAttribute("aria-label", "Links");
  name.maxLength = 120;
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  dialog.append(status);
  const controller = new AbortController();
  const { signal } = controller;
  dialog.addEventListener("close", () => controller.abort(), { once: true });
  function setBusy(busy) {
    for (const control of [link, apiKey, name, file, addLink])
      control.disabled = busy;
  }
  async function resolveAll() {
    const links = link.value.split(/\s+/).filter(Boolean);
    if (links.length < 2) return resolveLink(links[0] || "", signal);
    const found = [];
    let failed = 0;
    for (const [i, url] of links.entries()) {
      status.textContent = "Checking link " + (i + 1) + " of " + links.length + "…";
      try {
        found.push(...(await resolveLink(url, signal)).tracks);
      } catch (error) {
        if (signal.aborted) throw error;
        failed++;
      }
    }
    if (!found.length) throw new LinkError("None of these links could be loaded.");
    return { kind: "playlist", title: "My mix", tracks: found, failed };
  }
  const submit = async () => {
    status.className = "";
    status.textContent = "Checking link…";
    setBusy(true);
    try {
      const result = await resolveAll();
      if (signal.aborted) return;
      const title = name.value.trim();
      const playlistId = result.tracks.length === 1 && result.tracks[0].playlistId;
      const key = apiKey.value.trim();
      if (!apiKey.hidden) localStorage.cadenceYouTubeKey = key;
      if (playlistId && key) {
        const full = await fetchPlaylist(playlistId, key, signal, (count) => {
          status.textContent = "Found " + count + " songs…";
        });
        if (signal.aborted) return;
        dialog.close();
        saveList(full, title);
        return;
      }
      const items = result.tracks.map((entry, i) => ({
        ...make(entry.title, entry.url),
        ...entry,
        art: ((tracks.length + i) % 7) + 1,
      }));
      if (result.kind === "playlist") {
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
        else if (items[0].spotifyUri && items.length === 1)
          toast("Press Play to open this in Spotify’s player.");
        else
          toast(
            "Imported " + items.length + " song links" +
              (result.failed ? ", " + result.failed + " failed" : ""),
          );
      } else {
        const [item] = items;
        if (title) {
          item.title = title;
          item.customTitle = true;
        }
        dialog.close();
        insert(item);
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
    icon("plus") + "Add",
    submit,
    "",
    "primary",
  );
  link.onkeydown = name.onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !addLink.disabled) {
      if (e.target === link && !e.metaKey && !e.ctrlKey && link.value.includes("\n")) return;
      e.preventDefault();
      submit();
    }
  };
  button(dialog, icon("search") + "Find free music", findMusic);
  link.focus();
  dialog.insertAdjacentHTML(
    "beforeend",
    "<p class='local'>Or choose audio, video or playlist CSV files.</p>",
  );
  const file = input("", "file");
  file.accept = "audio/*,video/*,.csv";
  file.multiple = true;
  file.onchange = async () => {
    const files = [...file.files];
    const f = files[0];
    if (!f) return;
    dialog.close();
    if (files.length > 1) return importFiles(files, name.value.trim());
    if (/\.csv$/i.test(f.name)) return importCSV(f, name.value.trim());
    toast("Importing audio…");
    try {
      const t = make(name.value.trim() || f.name.replace(/\.[^.]+$/, ""));
      t.local = true;
      await store(t, f.type === "audio/mpeg" ? f : await encode(f));
      insert(t);
    } catch {
      toast("Import failed. Check browser storage and media format.");
    }
  };
}
async function importFiles(files, title) {
  const list = { name: title || "My files", art: 6, ids: [] };
  let failed = 0;
  for (const [i, f] of files.entries()) {
    toast("Importing " + (i + 1) + " of " + files.length + "…");
    try {
      const t = make(f.name.replace(/\.[^.]+$/, ""));
      t.local = true;
      t.album = list.name;
      await store(t, f.type === "audio/mpeg" ? f : await encode(f));
      tracks.push(t);
      list.ids.push(t.id);
      save();
    } catch {
      failed++;
    }
  }
  if (!list.ids.length) return toast("Import failed. Check the files.");
  lists.push(list);
  save();
  selectIfIdle(find(list.ids[0]));
  go(list);
  toast(
    "Imported " + list.ids.length + " files" +
      (failed ? ", " + failed + " failed" : ""),
  );
}
function findMusic() {
  modal("Find free music");
  const words = input("Artist, title or style", "search");
  words.setAttribute("aria-label", "Search free music");
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const results = document.createElement("div");
  const controller = new AbortController();
  const { signal } = controller;
  dialog.addEventListener("close", () => controller.abort(), { once: true });
  async function run(work) {
    status.className = "";
    status.textContent = "Loading…";
    try {
      await work();
    } catch (error) {
      if (signal.aborted) return;
      status.className = "error";
      status.textContent =
        error instanceof LinkError ? error.message : "Something went wrong.";
    }
  }
  const go = () =>
    run(async () => {
      const found = await search(words.value, signal);
      results.replaceChildren();
      status.textContent = found.length
        ? "Choose an album to add. Check its licence before sharing."
        : "Nothing found. Try other words.";
      for (const item of found)
        button(
          results,
          icon("plus") +
            esc(item.title + " · " + item.artist + " · " + item.license),
          () =>
            run(async () => {
              const found = await album(item, signal);
              if (signal.aborted) return;
              dialog.close();
              addAlbum(found);
            }),
        );
    });
  button(dialog, icon("search") + "Search", go, "", "primary");
  words.onkeydown = (e) => {
    if (e.key === "Enter") go();
  };
  dialog.append(status, results);
  dialog.insertAdjacentHTML(
    "beforeend",
    "<p>More free music: " +
      [
        ["Free Music Archive", "https://freemusicarchive.org/"],
        ["Jamendo", "https://www.jamendo.com/"],
        ["Bandcamp", "https://bandcamp.com/"],
      ]
        .map(
          ([label, url]) =>
            `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`,
        )
        .join(" · ") +
      "</p>",
  );
  words.focus();
}
function addAlbum(result) {
  const list = { name: result.title, art: 6, ids: [] };
  for (const entry of result.tracks) {
    const t = { ...make(entry.title, entry.url), ...entry, album: result.title };
    tracks.push(t);
    list.ids.push(t.id);
  }
  lists.push(list);
  save();
  selectIfIdle(find(list.ids[0]));
  go(list);
  toast("Added " + list.ids.length + " songs");
}
async function importCSV(file, title) {
  try {
    const result = parsePlaylist(await file.text());
    if (!result?.tracks.length)
      return toast("This CSV has no playable YouTube videos.");
    saveList(result, title);
  } catch {
    toast("Could not import this CSV. Check the file and browser storage.");
  }
}
function saveList(result, title) {
  const ids = result.tracks.map((entry, i) => {
    let t = tracks.find((old) => old.url === entry.url);
    if (!t) {
      t = { ...make(entry.title, entry.url), ...entry };
      t.art = (i % 7) + 1;
      t.album = title || result.title;
      tracks.push(t);
    }
    return t.id;
  });
  const list = {
    name: title || result.title,
    playlistId: result.playlistId,
    art: 6,
    ids,
  };
  lists.push(list);
  save();
  selectIfIdle(find(ids[0]));
  go(list);
  toast(
    "Imported " +
      ids.length +
      " songs" +
      (result.skipped ? ", skipped " + result.skipped : ""),
  );
}
id("add").onclick = add;
render();
if (!macFilter && "serviceWorker" in navigator)
  navigator.serviceWorker.register("./sw.js");
