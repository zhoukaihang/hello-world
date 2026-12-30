// Spotify's official iFrame API controls the visible player. Load it on play.
let loading;
function loadAPI() {
  if (loading) return loading;
  loading = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const timeout = setTimeout(fail, 12000);
    function cleanUp() {
      clearTimeout(timeout);
      script.onerror = null;
      delete window.onSpotifyIframeApiReady;
    }
    function fail() {
      cleanUp();
      script.remove();
      loading = undefined;
      reject(new Error("Spotify controls unavailable"));
    }
    window.onSpotifyIframeApiReady = (api) => {
      cleanUp();
      resolve(api);
    };
    script.onerror = fail;
    script.src = "https://open.spotify.com/embed/iframe-api/v1";
    document.head.append(script);
  });
  return loading;
}

export function createSpotifyPlayer(container, track, { onState, onEnd, onFallback }) {
  const mount = document.createElement("div");
  container.replaceChildren(mount);
  let controller, timer;
  let closed = false, manual = false, ready = false, played = false;
  let paused = true, time = 0, duration = 0;
  const single = track.spotifyUri.startsWith("spotify:track:");

  function destroy() {
    closed = true;
    clearTimeout(timer);
    controller?.destroy();
    container.replaceChildren();
  }

  // The standard embed still has its own controls if the SDK is blocked.
  function fallback() {
    if (closed || manual) return;
    manual = true;
    clearTimeout(timer);
    controller?.destroy();
    controller = null;
    const frame = document.createElement("iframe");
    frame.src = "https://open.spotify.com/embed" + new URL(track.url).pathname;
    frame.allow = "autoplay; encrypted-media; fullscreen; picture-in-picture";
    frame.title = "Spotify player";
    container.replaceChildren(frame);
    onFallback();
  }

  loadAPI().then((api) => {
    if (closed) return;
    timer = setTimeout(fallback, 15000);
    const options = { uri: track.spotifyUri, width: "100%", height: 352 };
    api.createController(mount, options, (embed) => {
      if (closed || manual) return embed.destroy();
      controller = embed;
      embed.addListener("ready", () => {
        if (closed || manual) return;
        clearTimeout(timer);
        ready = true;
        embed.play();
      });
      embed.addListener("playback_update", ({ data }) => {
        if (closed || manual) return;
        paused = data.isPaused;
        time = data.position / 1000;
        duration = data.duration / 1000;
        if (!paused && !data.isBuffering) played = true;
        onState();
        // Collections manage their own internal queue. Never skip a track
        // just because the user paused or the embed started buffering.
        if (single && played && paused && !data.isBuffering &&
            duration > 0 && time >= duration) onEnd();
      });
    });
  }).catch(fallback);

  return {
    destroy,
    toggle() { if (ready) controller.togglePlay(); },
    seek(seconds) { if (ready) controller.seek(seconds); },
    get time() { return time; },
    get duration() { return duration; },
    get paused() { return paused; },
    get manual() { return manual; },
  };
}
