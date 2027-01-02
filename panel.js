import { resolveLink, isEmbed, LinkError } from "./links.js";
import { downloadAudio, encode } from "./sound.js";

const id = (name) => document.getElementById(name);

function status(el, message = "", error = false) {
  el.textContent = message;
  el.classList.toggle("error", error);
}

function isYouTube(url) {
  const host = new URL(url).hostname.toLowerCase().replace(/\.$/, "");
  return /(^|\.)(youtube\.com|youtube-nocookie\.com|youtu\.be)$/.test(host);
}

function isSpotify(url) {
  return new URL(url).hostname.toLowerCase() === "open.spotify.com";
}

// An explicit source is always required. The player and its URL are never
// passed to the MP3 converter, even when an embedded video is playing.
function setupConverter(source) {
  const file = id("mp3File");
  const link = id("mp3Link");
  const submit = id("downloadMP3");
  const message = id("mp3Status");
  let request;

  function update() {
    const busy = !!request;
    file.disabled = busy || !link.hidden;
    link.disabled = busy || link.hidden;
    id("useFile").disabled = id("useLink").disabled = busy;
    id("fileName").textContent = file.files[0]?.name || "Choose a video";
    submit.disabled =
      busy || !(link.hidden ? file.files.length : link.value.trim());
    submit.querySelector("span").textContent = busy
      ? "Converting…"
      : "Download MP3";
  }
  function selectFile(local) {
    id("useFile").setAttribute("aria-pressed", String(local));
    id("useLink").setAttribute("aria-pressed", String(!local));
    id("filePick").hidden = !local;
    link.hidden = local;
    status(message);
    update();
    if (!local) link.focus();
  }
  id("useFile").onclick = () => selectFile(true);
  id("useLink").onclick = () => selectFile(false);
  file.onchange = link.oninput = () => {
    status(message);
    update();
  };
  id("mp3Form").onsubmit = async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const fileSource = link.hidden;
    request = new AbortController();
    const { signal } = request;
    update();
    status(message, "Preparing audio…");
    try {
      let input, title;
      if (fileSource) {
        input = file.files[0];
        title = input.name.replace(/\.[^.]+$/, "");
      } else {
        if (isYouTube(link.value) || isSpotify(link.value))
          throw new LinkError(
            "YouTube and Spotify are for playback only. Choose your own file or a direct media link.",
          );
        const result = await resolveLink(link.value, signal);
        const [track] = result.tracks;
        if (result.kind !== "track" || isEmbed(track))
          throw new LinkError(
            "Use a direct link to a single audio or video file.",
          );
        title = track.title;
        input = await source(track, signal);
      }
      const mp3 =
        input.type === "audio/mpeg" ? input : await encode(input, signal);
      signal.throwIfAborted();
      downloadAudio(mp3, title);
      status(message, "MP3 download started.");
    } catch (error) {
      if (!signal.aborted)
        status(
          message,
          error instanceof LinkError
            ? error.message
            : "Could not read the audio. Try a different file or format.",
          true,
        );
    } finally {
      if (!signal.aborted) {
        request = null;
        update();
      }
    }
  };
  return () => {
    request?.abort();
    request = null;
    file.value = link.value = "";
    selectFile(true);
  };
}

export function setupVideoPanel({ play, stopVideo, source }) {
  const panel = id("videoPanel");
  const toggle = id("openVideoPanel");
  const link = id("videoLink");
  const submit = id("playVideo");
  const message = id("videoStatus");
  const resetConverter = setupConverter(source);
  let pending;

  // A phone-width panel covers the library. Keep keyboard navigation on the
  // visible controls, including the shared playback bar.
  const phone = matchMedia("(max-width: 500px)");
  function syncFocus() {
    for (const el of document.querySelectorAll("body > main, body > aside"))
      el.inert = phone.matches && !panel.hidden;
  }
  phone.addEventListener("change", syncFocus);

  function show() {
    panel.hidden = false;
    syncFocus();
    toggle.setAttribute("aria-expanded", "true");
    panel.scrollTop = 0;
  }
  function close() {
    pending?.abort();
    pending = null;
    link.disabled = submit.disabled = false;
    stopVideo();
    resetConverter();
    panel.hidden = true;
    syncFocus();
    status(message);
    toggle.setAttribute("aria-expanded", "false");
    toggle.focus({ preventScroll: true });
  }
  id("closeVideo").onclick = close;
  toggle.onclick = () => {
    if (!panel.hidden) return close();
    show();
    link.focus();
  };
  document.addEventListener("keydown", (event) => {
    if (
      event.key === "Escape" &&
      !panel.hidden &&
      !document.querySelector("dialog[open]")
    )
      close();
  });
  id("videoForm").onsubmit = async (event) => {
    event.preventDefault();
    if (pending) return;
    pending = new AbortController();
    const { signal } = pending;
    link.disabled = submit.disabled = true;
    status(message, "Opening link…");
    try {
      if (!isYouTube(link.value) && !isSpotify(link.value))
        throw new LinkError("Paste a YouTube or Spotify link.");
      const { tracks } = await resolveLink(link.value, signal);
      if (signal.aborted) return;
      const [entry] = tracks;
      if (!isEmbed(entry))
        throw new LinkError("This link cannot be played here.");
      play(entry);
      link.value = "";
      status(message);
    } catch (error) {
      if (!signal.aborted)
        status(
          message,
          error instanceof LinkError
            ? error.message
            : "Could not open this link.",
          true,
        );
    } finally {
      if (!signal.aborted) {
        link.disabled = submit.disabled = false;
        pending = null;
      }
    }
  };
  link.oninput = () => status(message);

  return {
    open(track) {
      show();
      status(message);
      const service = track.spotifyUri ? "Spotify" : "YouTube";
      id("panelHeading").lastChild.textContent = service;
      id("videoStage").classList.toggle("spotify", !!track.spotifyUri);
      id("videoPanel").classList.toggle("spotify", !!track.spotifyUri);
      id("spotifyNote").hidden = !track.spotifyUri;
      id("videoSource").title = "Open on " + service;
      id("videoSource").setAttribute("aria-label", "Open on " + service);
      id("video").hidden = id("videoDetails").hidden = false;
      id("videoEmpty").hidden = true;
      this.update(track);
    },
    update(track) {
      id("videoTitle").textContent = track.title;
      id("videoSource").href = track.url;
    },
    clear() {
      id("videoStage").classList.remove("spotify");
      id("videoPanel").classList.remove("spotify");
      id("spotifyNote").hidden = true;
      id("video").hidden = id("videoDetails").hidden = true;
      id("videoEmpty").hidden = false;
    },
    error(text) {
      status(message, text, true);
    },
  };
}
