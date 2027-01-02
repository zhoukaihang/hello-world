import { LinkError, isEmbed, resolveLink } from "./links.js";
import { filtering } from "./filter.js";
import { downloadAudio, encode } from "./sound.js";

const id = (name) => document.getElementById(name);
const size = (blob) =>
  blob.size < 1048576
    ? Math.ceil(blob.size / 1024) + " KB"
    : (blob.size / 1048576).toFixed(1) + " MB";

// Never upload a file to a remote or redirected URL.
async function hasServer(signal) {
  if (!["127.0.0.1", "localhost"].includes(location.hostname)) return false;
  const check = await fetch("./api/status", {
    signal,
    cache: "no-store",
    redirect: "error",
  });
  return check.ok && (await check.json().catch(() => null))?.cadence === true;
}

async function extract({
  file,
  track,
  format,
  number,
  bitrate,
  signal,
  source,
}) {
  if (file && !file.size)
    throw new LinkError("That file is empty. Choose another file.");
  if (file?.size > 128 * 1048576)
    throw new LinkError("Choose a file up to 128 MiB.");
  if (!(await hasServer(signal))) {
    if (format !== "mp3" || number !== "1")
      throw new LinkError(
        "Open the Cadence app for other formats and audio tracks.",
      );
    return file
      ? encode(file, signal, bitrate)
      : source(track, signal, bitrate);
  }
  const response = await fetch("./api/extract", {
    method: "POST",
    headers: {
      "Content-Type": file ? "application/octet-stream" : "application/json",
      "X-Cadence-Format": format,
      "X-Cadence-Track": number,
      "X-Cadence-Bitrate": String(bitrate),
    },
    body: file || JSON.stringify({ url: track.url, filterAds: filtering() }),
    signal,
    redirect: "error",
    cache: "no-store",
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new LinkError(
      detail.error || "Could not extract audio. Restart Cadence and try again.",
    );
  }
  if (format === "tracks") return (await response.json()).tracks;
  if (!response.headers.get("content-type")?.startsWith("audio/"))
    throw new LinkError("Restart Cadence and try again.");
  return response.blob();
}

function drawWave() {
  const svg = id("converterWave");
  for (let line = 0; line < 30; line++) {
    const offset = line / 29;
    const path = document.createElementNS(svg.namespaceURI, "path");
    const a = offset * 50;
    path.setAttribute(
      "d",
      "M0 80 C65 80 68 " +
        (130 - a) +
        " 124 80 " +
        "S183 " +
        (100 + a) +
        " 225 " +
        (44 + a) +
        " S286 " +
        (143 - a) +
        " 333 " +
        (66 - a / 2) +
        " S390 86 440 80",
    );
    svg.append(path);
  }
}

export function setupConverter({ source, saveTrack, playVideo, playTrack }) {
  drawWave();
  const form = id("convertForm");
  const link = id("convertLink");
  const file = id("convertFile");
  const format = id("convertFormat");
  const stream = id("convertStream");
  const play = id("convertPlay");
  const discard = id("convertDiscard");
  const rate = id("convertRate");
  const select = id("convertTrack");
  const save = id("convertSave");
  const message = id("convertStatus");
  let local = false,
    inputFile,
    playlist,
    video,
    result,
    request;

  function status(text = "", error = false) {
    message.textContent = text;
    message.classList.toggle("error", error);
  }

  function refreshActions() {
    if (result?.saved && !result.saved.offline) {
      result.saved = null;
      status(
        "Removed from your library. The extracted audio is still available here.",
      );
    }
    const saved = !!result?.saved?.offline;
    save.disabled = !!request || saved;
    save.querySelector("span").textContent = saved
      ? "In Library"
      : "Download to Library";
    play.hidden = !saved;
    id("convertStart").hidden = !!request || !!result;
    discard.disabled = !!request;
  }

  function resetInput() {
    stream.replaceChildren(
      new Option("First track", "1"),
      new Option("Find tracks…", "list"),
    );
    resetOutput();
  }

  function resetOutput() {
    result = video = null;
    id("converted").hidden = id("convertWatch").hidden = true;
    refreshActions();
    status();
  }

  function updateLink() {
    resetInput();
    playlist = null;
    select.replaceChildren();
    id("convertSelection").hidden = true;
    id("linkHint").hidden = false;
    id("convertPaste").hidden = !!link.value;
    id("convertClear").hidden = !link.value;
  }

  function mode(isFile) {
    if (isFile === local) return;
    resetInput();
    local = isFile;
    id("linkSource").hidden = local;
    id("fileSource").hidden = !local;
    id("convertRemote").setAttribute("aria-pressed", String(!local));
    id("convertLocal").setAttribute("aria-pressed", String(local));
  }

  function choose(item) {
    if (!item || request) return;
    mode(true);
    resetInput();
    inputFile = item;
    id("convertFileName").textContent = item.name;
    id("convertFileSize").textContent = size(item) + " · Choose another file";
  }

  function busy(value) {
    for (const element of form.elements)
      if (element !== id("convertCancel")) element.disabled = value;
    refreshActions();
    id("convertCancel").hidden = !value;
    form.setAttribute("aria-busy", String(value));
  }

  function cancel() {
    request?.abort();
    request = null;
    busy(false);
    status("Conversion cancelled.");
  }

  async function getTrack(signal) {
    if (playlist) return playlist[Number(select.value)];
    status("Checking link…");
    const { kind, tracks } = await resolveLink(link.value, signal);
    signal.throwIfAborted();
    if (kind !== "playlist" || isEmbed(tracks[0])) return tracks[0];

    playlist = tracks;
    select.add(new Option("Choose a track", ""));
    tracks.forEach((item, i) =>
      select.add(new Option(i + 1 + ". " + item.title, String(i))),
    );
    id("convertSelection").hidden = false;
    id("linkHint").hidden = true;
    status("Choose a track to convert from this playlist.");
    return null;
  }

  function ready(blob, name, artist) {
    const title =
      name
        .replace(/\.mp3$/i, "")
        .replace(/[\\/:*?"<>|\x00-\x1f]/g, "-")
        .trim()
        .slice(0, 120) || "Cadence";
    const extension = format.value === "original" ? "mka" : format.value;
    result = { blob, title, extension, artist };
    id("convertName").textContent = title + "." + extension;
    id("convertInfo").textContent =
      (id("convertQuality").hidden ? "" : rate.value + " kbps · ") + size(blob);
    id("convertDownload").querySelector("span").textContent =
      "Save " + extension.toUpperCase() + " file";
    id("converted").hidden = false;
    refreshActions();
    status("Audio ready. Save a file or download it to your library.");
    const card = id("converted");
    if (
      !id("converter").hidden &&
      card.getBoundingClientRect().bottom > window.innerHeight - 112
    )
      card.scrollIntoView({ block: "nearest" });
  }

  async function storeResult(signal) {
    status("Saving for offline playback…");
    // The original stream may not play in WebKit. Convert the already
    // extracted track locally without requesting the source again.
    const blob =
      result.extension === "mka"
        ? await extract({
            file: result.blob,
            format: "mp3",
            number: "1",
            bitrate: 192,
            signal,
          })
        : result.blob;
    signal.throwIfAborted();
    id("convertCancel").hidden = true;
    try {
      result.saved = await saveTrack(result.title, blob, result.artist);
      status("Saved for offline playback in Library → Downloads.");
    } catch {
      throw new LinkError(
        "Could not save to the library. Check available storage.",
      );
    }
  }

  async function run(action) {
    if (
      request ||
      (action === "extract" && result) ||
      (action === "save" && result?.saved?.offline)
    )
      return;
    if (local && !inputFile) {
      file.focus();
      return status("Choose an audio or video file first.", true);
    }
    if (!local && !link.value.trim()) {
      link.focus();
      return status("Paste an audio or video link first.", true);
    }
    if (!local && playlist && !select.value) {
      select.focus();
      return status("Choose a track from the playlist.", true);
    }
    request = new AbortController();
    const { signal } = request;
    busy(true);
    try {
      if (result && action === "save") return await storeResult(signal);
      resetOutput();
      const track = local ? null : await getTrack(signal);
      signal.throwIfAborted();
      if (!local && !track) return;
      if (track && isEmbed(track)) {
        video = track;
        id("convertWatch").hidden = false;
        status(
          "YouTube and Spotify support playback only. To convert your own file, choose Local file.",
        );
        return;
      }
      const listing = action === "list";
      status(listing ? "Finding audio tracks…" : "Extracting audio…");
      const data = await extract({
        file: local ? inputFile : null,
        track,
        source,
        signal,
        format: listing ? "tracks" : format.value,
        number: stream.value,
        bitrate: Number(rate.value),
      });
      signal.throwIfAborted();
      if (listing) {
        stream.replaceChildren(
          ...data.map(
            ({ number, language, codec }) =>
              new Option(
                [number, language, codec].filter(Boolean).join(" · "),
                String(number),
              ),
          ),
        );
        status(
          data.length === 1
            ? "One audio track found."
            : "Choose the audio track you want to extract.",
        );
        return;
      }
      ready(
        data,
        local ? inputFile.name.replace(/\.[^.]+$/, "") : track.title,
        local ? null : track.artist || new URL(track.url).hostname,
      );
      if (action === "save") await storeResult(signal);
    } catch (error) {
      if (!signal.aborted)
        status(
          error instanceof LinkError
            ? error.message
            : "Could not extract this source. Check that it contains a readable audio track.",
          true,
        );
    } finally {
      if (!signal.aborted) {
        request = null;
        busy(false);
      }
    }
  }

  form.onsubmit = (event) => {
    event.preventDefault();
    run(event.submitter === save ? "save" : "extract");
  };
  id("convertLocal").onclick = () => mode(true);
  id("convertRemote").onclick = () => mode(false);
  id("convertCancel").onclick = cancel;
  id("convertWatch").onclick = () => playVideo(video);
  id("convertDownload").onclick = () =>
    downloadAudio(result.blob, result.title, result.extension);
  discard.onclick = resetOutput;
  play.onclick = () => playTrack(result.saved);
  link.oninput = updateLink;
  select.onchange = resetInput;
  rate.onchange = resetOutput;
  format.onchange = () => {
    id("convertQuality").hidden = !["mp3", "m4a"].includes(format.value);
    id("originalHint").hidden = format.value !== "original";
    resetOutput();
  };
  stream.onchange = () => {
    if (stream.value !== "list") return resetOutput();
    stream.value = "1";
    run("list");
  };
  file.onchange = () => choose(file.files[0]);
  id("convertClear").onclick = () => {
    link.value = "";
    updateLink();
    link.focus();
  };
  id("convertPaste").onclick = async () => {
    link.focus();
    try {
      const text = await navigator.clipboard.readText();
      if (request || local || link.value) return;
      link.value = text.trim();
      updateLink();
    } catch {
      if (!request && !local && !link.value)
        status("Use the Paste command in the link field.");
    }
  };
  form.ondragover = (e) => {
    if (!e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    if (!request) form.classList.add("dragging");
  };
  form.ondragleave = (e) => {
    if (!form.contains(e.relatedTarget)) form.classList.remove("dragging");
  };
  form.ondrop = (e) => {
    e.preventDefault();
    form.classList.remove("dragging");
    if (request) return;
    if (e.dataTransfer.files.length > 1)
      return status("Drop one file at a time.", true);
    choose(e.dataTransfer.files[0]);
  };
  window.addEventListener("pagehide", () => {
    if (request) cancel();
    resetOutput();
  });
  return refreshActions;
}
