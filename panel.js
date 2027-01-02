import { resolveLink, isEmbed, LinkError } from "./links.js";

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

export function setupVideoPanel({ play, stopVideo }) {
  const panel = id("videoPanel");
  const toggle = id("openVideoPanel");
  const link = id("videoLink");
  const submit = id("playVideo");
  const message = id("videoStatus");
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
