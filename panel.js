import { isEmbedded, resolvePlayerLink, LinkError } from "./links.js";
import { downloadAudio } from "./sound.js";
import { extract, retrieveLink } from "./converter.js";

const id = (name) => document.getElementById(name);

function status(el, message = "", error = false) {
  el.textContent = message;
  el.classList.toggle("error", error);
}

// A saved video association can reuse only its user-provided local MP3.
function setupConverter(source, savedVideo) {
  const rate = id("mp3Rate");
  const file = id("mp3File");
  const link = id("mp3Link");
  const submit = id("downloadMP3");
  const message = id("mp3Status");
  let request;

  function update() {
    const busy = !!request;
    rate.disabled = busy;
    file.disabled = busy || !link.hidden;
    link.disabled = busy || link.hidden;
    id("useFile").disabled = id("useLink").disabled = busy;
    id("fileName").textContent = file.files[0]?.name || "Choose audio or video";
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
      let track, title, mp3;
      const input = fileSource ? file.files[0] : null;
      if (input) {
        title = input.name.replace(/\.[^.]+$/, "");
      } else {
        const result = await retrieveLink(link.value, signal, { bitrate: Number(rate.value) });
        [track] = result.tracks;
        const saved = savedVideo(track.videoId);
        if (saved) {
          title = saved.title;
          mp3 = await source(saved, signal);
          rate.value = String(saved.mp3Bitrate);
        } else if (isEmbedded(track)) {
          throw new LinkError(track.spotifyUri
            ? "Spotify supports playback only."
            : "For YouTube, attach your own video export in Library → Converter.");
        } else if (result.kind !== "track") {
          throw new LinkError("Choose a single audio or video file.");
        } else {
          title = track.title;
          mp3 = result.data;
        }
      }
      if (!mp3) {
        mp3 = await extract({
          file: input, track, source, signal,
          format: "mp3", number: "1", bitrate: Number(rate.value),
        });
      }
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

export function setupVideoPanel({ play, stopVideo, source, savedVideo }) {
  const panel = id("videoPanel");
  const toggle = id("openVideoPanel");
  const link = id("videoLink");
  const submit = id("playVideo");
  const message = id("videoStatus");
  const resetConverter = setupConverter(source, savedVideo);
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
      const entry = await resolvePlayerLink(link.value, signal);
      if (signal.aborted) return;
      status(message);
      play(entry);
      link.value = "";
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
  link.oninput = (event) => {
    status(message);
    // Only the dedicated Play link field starts playback on paste.
    if (event.inputType === "insertFromPaste" && link.validity.valid)
      link.form.requestSubmit();
  };

  return {
    open(track) {
      show();
      id("video").classList.toggle("spotify", !!track.spotifyUri);
      status(
        message,
        track.spotifyUri
          ? "If needed, press Play in Spotify. Playback may be limited to a preview."
          : "",
      );
      id("video").hidden = id("videoDetails").hidden = false;
      id("videoEmpty").hidden = true;
      this.update(track);
    },
    update(track) {
      id("videoTitle").textContent = track.title;
      id("videoSource").href = track.url;
    },
    clear() {
      id("recovery").hidden = true;
      id("videoStage").hidden = false;
      id("video").classList.remove("spotify");
      status(message);
      id("video").hidden = id("videoDetails").hidden = true;
      id("videoEmpty").hidden = false;
    },
    manual() {
      status(message, "Use Spotify’s controls below or open the original link.");
    },
    error(text, track, remaining) {
      status(message, text, true);
      if (track?.videoId || track?.playlistId) {
        this.update(track);
        id("videoStage").hidden = true;
        id("recovery").hidden = id("videoDetails").hidden = false;
        id("connectVideo").hidden = !track.videoId;
        id("skipVideo").hidden = !remaining;
      }
    },
  };
}
